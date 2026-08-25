"""ロジック不具合 (予期しない動作) の検出ルール。"""

from __future__ import annotations

import re

from ..java import JavaSource, match_paren
from . import rule
from ..finding import Category, Severity


def _strip_nested(text: str) -> str:
    """括弧で囲まれた部分を空白に置き換えたテキストを返す (トップレベルの演算子検査用)。"""
    out = list(text)
    depth = 0
    for i, c in enumerate(text):
        if c == "(":
            depth += 1
            out[i] = " "
        elif c == ")":
            depth -= 1
            out[i] = " "
        elif depth > 0:
            out[i] = " "
    return "".join(out)


def _iter_control_headers(source: JavaSource, keywords=("if", "while")):
    """if/while の条件部 (括弧内) を yield する。"""
    text = source.masked
    for kw in keywords:
        for m in re.finditer(rf"(?<![\w$]){kw}\s*\(", text):
            open_paren = m.end() - 1
            close = match_paren(text, open_paren)
            if close is None:
                continue
            yield kw, m.start(), open_paren + 1, close


# ---------------------------------------------------------------------------
@rule(
    "LOG001",
    Category.LOGIC,
    Severity.WARNING,
    "文字列を == / != で比較している",
    "Java の文字列は参照比較のため、== は多くの場合 false を返します (特にコンフィグ値や"
    "コマンド引数)。equals() または equalsIgnoreCase() を使ってください。",
)
def log001_string_eqeq(source: JavaSource, emitter, meta):
    text = source.masked
    seen: set[int] = set()
    for m in re.finditer(r"(==|!=)\s*\"|\"\s*(==|!=)", text):
        line = source.line_of(m.start())
        if line in seen:
            continue
        seen.add(line)
        emitter.emit(meta, line, "文字列リテラルに対して == / != を使用しています")


# ---------------------------------------------------------------------------
@rule(
    "LOG002",
    Category.LOGIC,
    Severity.INFO,
    "変数.equals(\"定数\") は定数を左にすると安全",
    "変数側が null の可能性がある場合、変数.equals(\"...\") は NullPointerException になります。"
    "\"定数\".equals(変数) の順にすると null セーフになります。",
)
def log002_equals_order(source: JavaSource, emitter, meta):
    text = source.masked
    seen: set[int] = set()
    for m in re.finditer(r"(?<![\w$])([\w$]+)(?:\s*\(\s*\))?\s*\.\s*equals\s*\(\s*\"", text):
        line = source.line_of(m.start())
        if line in seen:
            continue
        seen.add(line)
        var = m.group(1)
        emitter.emit(meta, line, f"{var}(...).equals(\"...\") — 定数を左側にすると NPE を防げます")


# ---------------------------------------------------------------------------
@rule(
    "LOG003",
    Category.LOGIC,
    Severity.WARNING,
    "if/for/while の直後に誤ったセミコロン (空文)",
    "if (x > 0); のように条件の直後に ; を付けると、意図したブロックは常に実行されてしまいます。"
    "字面では気づきにくい致命的なロジックバグの定石です。余分なセミコロンを削除してください。",
)
def log003_stray_semicolon(source: JavaSource, emitter, meta):
    text = source.masked
    for kw in ("if", "for", "while"):
        for m in re.finditer(rf"(?<![\w$]){kw}\s*\(", text):
            open_paren = m.end() - 1
            close = match_paren(text, open_paren)
            if close is None:
                continue
            k = close + 1
            while k < len(text) and text[k].isspace():
                k += 1
            if k < len(text) and text[k] == ";":
                emitter.emit(meta, source.line_of(m.start()),
                             f"{kw} (...) の直後に ';' があり、本体が空文になっています")


# ---------------------------------------------------------------------------
@rule(
    "LOG004",
    Category.LOGIC,
    Severity.WARNING,
    "条件式が代入になっている (if (x = y))",
    "if (ok = true) のような代入は常に true と評価され、条件として機能しません。"
    "比較の == または明示的な boolean 式に修正してください。",
)
def log004_assign_condition(source: JavaSource, emitter, meta):
    for kw, head, a, b in _iter_control_headers(source):
        cond = source.masked[a:b]
        top = _strip_nested(cond)
        if re.search(r"(?<![=!<>+\-*/%&|^])=(?!=)", top):
            # トップレベルに比較演算子がない場合のみ (代入結果を比較する正当なイディオムを除外)
            if not re.search(r"(==|!=|<=|>=|<|>|instanceof|&&|\|\|)", top):
                emitter.emit(meta, source.line_of(head),
                             f"{kw} の条件式が代入 (=) になっています")
