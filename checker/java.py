"""軽量 Java ソースパーサ。

完全な AST は構築せず、正規表現 + 括弧/ブレース照合によるヒューリスティック解析で
ルールエンジンに必要な情報を抽出する。

- コメントと文字列リテラルの中身を空白化した masked テキスト (位置・行数は元のまま)
- クラス / メソッド (アノテーション・パラメータ付き) の抽出
- try 範囲 (catch する例外型付き)
- スケジューラ (runTask 系) の同期/非同期ラムダ範囲
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# 制御構文など「メソッド定義ではない」識別子
_CONTROL_KEYWORDS = {
    "if", "for", "while", "switch", "catch", "return", "new", "do",
    "else", "try", "synchronized", "assert", "throw", "case", "default",
    "break", "continue", "super", "this",
}

_WORD_CHAR = lambda c: c.isalnum() or c in "_$"   # noqa: E731


def mask_source(text: str) -> str:
    """コメント・文字列・文字リテラルの中身を空白に置き換えたテキストを返す。

    - 改行は保持する (行番号・桁位置が元テキストと一致する)
    - 文字列リテラルは引用符 ('\"' / \"'\") だけ残し中身を空白化する
      → `"xxx" == s` のような文字列比較を検出可能にするため
    """
    out = list(text)
    n = len(text)
    i = 0
    state = "NORMAL"  # NORMAL / LINE / BLOCK / STR / CHAR
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if state == "NORMAL":
            if c == "/" and nxt == "/":
                out[i] = out[i + 1] = " "
                i += 2
                state = "LINE"
                continue
            if c == "/" and nxt == "*":
                out[i] = out[i + 1] = " "
                i += 2
                state = "BLOCK"
                continue
            if c == '"':
                state = "STR"
                i += 1
                continue
            if c == "'":
                state = "CHAR"
                i += 1
                continue
            i += 1
        elif state == "LINE":
            if c == "\n":
                state = "NORMAL"
            else:
                out[i] = " "
            i += 1
        elif state == "BLOCK":
            if c == "*" and nxt == "/":
                out[i] = out[i + 1] = " "
                i += 2
                state = "NORMAL"
                continue
            if c != "\n":
                out[i] = " "
            i += 1
        else:  # STR / CHAR
            quote = '"' if state == "STR" else "'"
            if c == "\\":
                out[i] = " "
                if i + 1 < n and text[i + 1] != "\n":
                    out[i + 1] = " "
                i += 2
                continue
            if c == quote:
                state = "NORMAL"
                i += 1
                continue
            if c == "\n":  # 未閉鎖リテラル: 解析を続行
                state = "NORMAL"
                i += 1
                continue
            out[i] = " "
            i += 1
    return "".join(out)


def match_brace(masked: str, open_idx: int) -> int | None:
    """open_idx の '{' に対応する '}' の位置を返す。"""
    depth = 0
    for i in range(open_idx, len(masked)):
        c = masked[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
    return None


def match_paren(masked: str, open_idx: int) -> int | None:
    """open_idx の '(' に対応する ')' の位置を返す。文字列は空白化済み。"""
    depth = 0
    for i in range(open_idx, len(masked)):
        c = masked[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
    return None


@dataclass
class MethodInfo:
    name: str
    params: str                       # 仮引数の生テキスト
    annotations: list                 # アノテーション名のリスト
    header_pos: int                   # メソッド名の出現位置
    body_start: int                   # '{' の直後
    body_end: int                     # 対応する '}' の位置
    class_name: str = ""

    @property
    def span(self) -> tuple:
        return (self.body_start, self.body_end)


@dataclass
class ClassInfo:
    name: str
    kind: str                         # class / interface / enum
    header_pos: int
    body_start: int
    body_end: int

    @property
    def span(self) -> tuple:
        return (self.body_start, self.body_end)


@dataclass
class TryRegion:
    body_start: int
    body_end: int
    catch_types: list = field(default_factory=list)   # catch する例外型名


@dataclass
class SchedulerRegion:
    start: int
    end: int
    method: str          # runTask などの呼び名
    is_async: bool


class JavaSource:
    """解析済み Java ソース 1 ファイル分。"""

    def __init__(self, path: Path, text: str):
        self.path = path
        self.text = text
        self.masked = mask_source(text)
        self.lines = text.splitlines()
        self.imports: list[tuple[str, int]] = []
        self.classes: list[ClassInfo] = []
        self.methods: list[MethodInfo] = []
        self.try_regions: list[TryRegion] = []
        self.scheduler_regions: list[SchedulerRegion] = []
        self._parse_imports()
        self._parse_classes()
        self._parse_methods()
        self._parse_try_regions()
        self._parse_scheduler_regions()

    # ------------------------------------------------------------------
    # 基本ユーティリティ
    # ------------------------------------------------------------------
    def line_of(self, pos: int) -> int:
        """文字オフセット → 1 始まりの行番号。"""
        return self.masked.count("\n", 0, pos) + 1

    def line_text(self, line: int) -> str:
        if 1 <= line <= len(self.lines):
            return self.lines[line - 1]
        return ""

    def snippet(self, line: int, context: int = 2) -> str:
        """対象行の前後 context 行を含むスニペット (レポート用の生テキスト)。"""
        lo = max(1, line - context)
        hi = min(len(self.lines), line + context)
        return "\n".join(self.lines[lo - 1 : hi])

    def enclosing_class(self, pos: int) -> ClassInfo | None:
        for c in self.classes:
            if c.body_start <= pos < c.body_end:
                return c
        return None

    def method_at(self, pos: int) -> MethodInfo | None:
        best = None
        for m in self.methods:
            if m.body_start <= pos < m.body_end:
                if best is None or (m.body_end - m.body_start) < (best.body_end - best.body_start):
                    best = m
        return best

    # ------------------------------------------------------------------
    # 呼び出し検索ユーティリティ
    # ------------------------------------------------------------------
    def iter_calls(self, name: str, region: tuple | None = None):
        """`name(` 形式の呼び出しを探し、(呼び出し位置, 引数圏始点, 引数圏終点) を yield。

        引数圏は対応する括弧の内側。文字列は空白化済みなので安全。
        name 末尾の '(' はあってもなくてもよい。
        """
        name = name.rstrip("(")
        pat = re.compile(r"(?<![\w$])" + re.escape(name) + r"\s*\(")
        text = self.masked
        start = region[0] if region else 0
        end = region[1] if region else len(text)
        for m in pat.finditer(text, start, end):
            open_paren = m.end() - 1
            close = match_paren(text, open_paren)
            if close is None:
                continue
            yield m.start(), open_paren + 1, close

    def args_text(self, arg_start: int, arg_end: int) -> str:
        """引数圏の元テキスト (マスクされていない) を返す。"""
        return self.text[arg_start:arg_end]

    def receiver_chain(self, call_pos: int) -> str:
        """呼び出し名の直前にあるドット連鎖を返す。例: "player.getInventory()"."""
        text = self.masked
        i = call_pos - 1
        while i >= 0 and text[i].isspace():
            i -= 1
        parts: list[str] = []
        if i < 0 or text[i] != ".":
            return ""
        i -= 1   # 呼び出し名に隣接する '.' を読み飛ばす
        while True:
            while i >= 0 and text[i].isspace():
                i -= 1
            if i < 0:
                break
            if text[i] == ")":
                depth = 0
                k = i
                while k >= 0:
                    if text[k] == ")":
                        depth += 1
                    elif text[k] == "(":
                        depth -= 1
                        if depth == 0:
                            break
                    k -= 1
                j = k - 1
                while j >= 0 and _WORD_CHAR(text[j]):
                    j -= 1
                parts.append(text[j + 1 : i + 1])
                i = j
            elif _WORD_CHAR(text[i]):
                j = i
                while j >= 0 and _WORD_CHAR(text[j]):
                    j -= 1
                parts.append(text[j + 1 : i + 1])
                i = j
            else:
                break
            while i >= 0 and text[i].isspace():
                i -= 1
            if i >= 0 and text[i] == ".":
                i -= 1
                continue
            break
        return ".".join(reversed(parts))

    def _expr_start(self, call_pos: int) -> int:
        """呼び出しを含む式 (レシーバー連鎖を含む) の開始位置を返す。"""
        text = self.masked
        i = call_pos - 1
        while i >= 0 and text[i].isspace():
            i -= 1
        if i < 0 or text[i] != ".":
            return call_pos   # レシーバーなし
        i -= 1   # 呼び出し名に隣接する '.' を読み飛ばす
        while True:
            while i >= 0 and text[i].isspace():
                i -= 1
            if i < 0:
                return 0
            c = text[i]
            if c == ")":
                depth = 0
                k = i
                while k >= 0:
                    if text[k] == ")":
                        depth += 1
                    elif text[k] == "(":
                        depth -= 1
                        if depth == 0:
                            break
                    k -= 1
                j = k - 1
                while j >= 0 and _WORD_CHAR(text[j]):
                    j -= 1
                i = j
            elif _WORD_CHAR(c):
                j = i
                while j >= 0 and _WORD_CHAR(text[j]):
                    j -= 1
                i = j
            else:
                return i + 1
            while i >= 0 and text[i].isspace():
                i -= 1
            if i >= 0 and text[i] == ".":
                i -= 1
                continue
            return i + 1

    def is_assigned(self, pos: int) -> bool:
        """pos 位置の呼び出し (レシーバー連鎖を含む) が代入の右辺かどうか。"""
        start = self._expr_start(pos)
        i = start - 1
        while i >= 0 and self.masked[i].isspace():
            i -= 1
        if i < 0 or self.masked[i] != "=":
            return False
        j = i - 1
        while j >= 0 and self.masked[j].isspace():
            j -= 1
        if j >= 0 and self.masked[j] in "=!<>+-*/%&|^":
            return False
        return True

    def lhs_var(self, call_pos: int) -> str | None:
        """呼び出しが代入の右辺の場合、左辺の変数名を返す。"""
        if not self.is_assigned(call_pos):
            return None
        start = self._expr_start(call_pos)
        i = start - 1
        while i >= 0 and self.masked[i].isspace():
            i -= 1
        if i < 0 or self.masked[i] != "=":
            return None
        i -= 1
        while i >= 0 and self.masked[i].isspace():
            i -= 1
        j = i
        while j >= 0 and _WORD_CHAR(self.masked[j]):
            j -= 1
        if j == i:
            return None
        return self.masked[j + 1 : i + 1]

    def event_param_vars(self) -> set:
        """イベントハンドラの仮引数変数名 (event.getPlayer() の誤検知除去用)。"""
        out: set[str] = set()
        for m in self.methods:
            for pm in re.finditer(r"([A-Za-z_$][\w$.]*Event)\s+(\w+)", m.params):
                out.add(pm.group(2))
        return out

    def in_region(self, pos: int, regions: list) -> bool:
        return any(r[0] <= pos < r[1] for r in regions)

    def in_try(self, pos: int, *type_names: str) -> bool:
        """pos が try ブロック内で、かつ catch が type_names (または Exception 系) を捕捉する場合 True。"""
        for t in self.try_regions:
            if t.body_start <= pos < t.body_end:
                if not type_names:
                    return True
                caught = set(t.catch_types)
                if caught & set(type_names):
                    return True
                if caught & {"Exception", "RuntimeException", "Throwable"}:
                    return True
        return False

    def in_try_resources(self, pos: int) -> bool:
        """pos が try-with-resources の資源宣言部 `try (...)` の内側か。"""
        text = self.masked
        for m in re.finditer(r"(?<![\w$])try\s*\(", text):
            open_paren = m.end() - 1
            close = match_paren(text, open_paren)
            if close is None:
                continue
            if open_paren + 1 <= pos < close:
                return True
        return False

    def in_scheduler(self, pos: int, *, async_: bool | None = None) -> bool:
        """スケジューラ登録されたラムダ/匿名クラス内か。

        async_=True なら非同期タスク内のみ、False なら同期タスク内のみ。
        """
        for r in self.scheduler_regions:
            if r.start <= pos < r.end:
                if async_ is None or r.is_async == async_:
                    return True
        return False

    def event_handlers(self, *event_names: str) -> list:
        """指定イベントを受ける @EventHandler メソッドを返す。"""
        out = []
        for m in self.methods:
            if "EventHandler" not in m.annotations:
                continue
            for ev in event_names:
                if re.search(r"\b" + re.escape(ev) + r"\b", m.params):
                    out.append(m)
                    break
        return out

    # ------------------------------------------------------------------
    # 解析
    # ------------------------------------------------------------------
    def _parse_imports(self) -> None:
        for m in re.finditer(r"(?<![\w$])import\s+(?:static\s+)?([\w.$*]+)\s*;", self.masked):
            self.imports.append((m.group(1), m.start()))

    def _parse_classes(self) -> None:
        for m in re.finditer(r"\b(class|interface|enum)\s+([A-Za-z_$][\w$]*)", self.masked):
            brace = self.masked.find("{", m.end())
            if brace == -1:
                continue
            if ";" in self.masked[m.end() : brace]:
                continue
            end = match_brace(self.masked, brace)
            if end is None:
                continue
            self.classes.append(ClassInfo(m.group(2), m.group(1), m.start(), brace + 1, end))

    _METHOD_NAME_RE = re.compile(r"(?<![\w$])([A-Za-z_$][\w$]*)\s*\(")

    def _parse_methods(self) -> None:
        text = self.masked
        for m in self._METHOD_NAME_RE.finditer(text):
            name = m.group(1)
            if name in _CONTROL_KEYWORDS:
                continue
            open_paren = m.end() - 1
            close = match_paren(text, open_paren)
            if close is None:
                continue
            k = close + 1
            n = len(text)
            while k < n and text[k].isspace():
                k += 1
            if text.startswith("throws", k):
                brace = text.find("{", k)
                if brace == -1 or ";" in text[k:brace]:
                    continue
                k = brace
            if k >= n or text[k] != "{":
                continue
            # 手前の非空白文字が戻り値型・修飾子であること
            p = m.start() - 1
            while p >= 0 and text[p].isspace():
                p -= 1
            if p < 0 or not (text[p].isalnum() or text[p] in "_$>] )"):
                continue
            # new Hoge(...) { の匿名クラスは除外
            q = p
            word_chars = []
            while q >= 0 and _WORD_CHAR(text[q]):
                word_chars.append(text[q])
                q -= 1
            if "".join(reversed(word_chars)) == "new":
                continue
            body_end = match_brace(text, k)
            if body_end is None:
                continue
            params = text[open_paren + 1 : close]
            anns = self._annotations_before(m.start(), text)
            method = MethodInfo(name, params, anns, m.start(), k + 1, body_end)
            cls = self.enclosing_class(m.start())
            method.class_name = cls.name if cls else ""
            self.methods.append(method)

    @staticmethod
    def _annotations_before(name_pos: int, text: str) -> list:
        """メソッド名の直前に付いているアノテーション名を抽出する。

        メソッドヘッダより前の、直近の ';', '{', '}' までの間にある @Xxx を対象とする
        (アノテーション引数に ';' は書けないため、この方法で安全に抽出できる)。
        """
        i = name_pos - 1
        while i >= 0 and text[i] not in ";{}":
            i -= 1
        prefix = text[i + 1 : name_pos]
        return re.findall(r"@([\w.$]+)", prefix)

    def _parse_try_regions(self) -> None:
        text = self.masked
        for m in re.finditer(r"(?<![\w$])try\s*", text):
            k = m.end()
            n = len(text)
            while k < n and text[k].isspace():
                k += 1
            if k < n and text[k] == "(":
                close = match_paren(text, k)
                if close is None:
                    continue
                k = close + 1
                while k < n and text[k].isspace():
                    k += 1
            if k >= n or text[k] != "{":
                continue
            try_body_end = match_brace(text, k)
            if try_body_end is None:
                continue
            # 続く catch 節から補足型を収集
            catch_types: list[str] = []
            rest_start = try_body_end + 1
            while True:
                cm = re.compile(r"(?<![\w$])catch\s*\(").search(text, rest_start)
                if not cm:
                    break
                close = match_paren(text, cm.end() - 1)
                if close is None:
                    break
                clause = text[cm.end() : close]
                for part in clause.split("|"):
                    toks = part.strip().split()
                    if toks:
                        catch_types.append(toks[0].split(".")[-1])
                nb = close + 1
                while nb < n and text[nb].isspace():
                    nb += 1
                if nb >= n or text[nb] != "{":
                    break
                end = match_brace(text, nb)
                if end is None:
                    break
                rest_start = end + 1
            self.try_regions.append(TryRegion(k + 1, try_body_end, catch_types))

    _SCHEDULER_CALLS = {
        "runTask": False,
        "runTaskAsynchronously": True,
        "runTaskLater": False,
        "runTaskLaterAsynchronously": True,
        "runTaskTimer": False,
        "runTaskTimerAsynchronously": True,
        "scheduleSyncDelayedTask": False,
        "scheduleAsyncDelayedTask": True,
        "scheduleSyncRepeatingTask": False,
        "scheduleAsyncRepeatingTask": True,
    }

    def _parse_scheduler_regions(self) -> None:
        text = self.masked
        for name, is_async in self._SCHEDULER_CALLS.items():
            for start, arg_start, arg_end in self.iter_calls(name):
                region_text = text[arg_start:arg_end]
                regions = self._lambda_regions(region_text, arg_start)
                for s, e in regions:
                    self.scheduler_regions.append(SchedulerRegion(s, e, name, is_async))

    @staticmethod
    def _lambda_regions(region_text: str, offset: int) -> list:
        """スケジューラ引数圏内のラムダ `-> {...}` / `-> 式` / 匿名クラスの範囲を返す。"""
        out = []
        for m in re.finditer(r"->\s*\{", region_text):
            end = match_brace(region_text, m.end() - 1)
            if end is None:
                end = len(region_text) - 1
            out.append((offset + m.end(), offset + end))
        if not out:
            m = re.search(r"->\s*(?!\{)", region_text)
            if m:
                out.append((offset + m.end(), offset + len(region_text) - 1))
        for m in re.finditer(r"new\s+[\w.$]+\s*\(\s*\)\s*\{", region_text):
            end = match_brace(region_text, m.end() - 1)
            if end is None:
                end = len(region_text) - 1
            out.append((offset + m.end(), offset + end))
        return out
