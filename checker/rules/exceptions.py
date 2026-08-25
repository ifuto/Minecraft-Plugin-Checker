"""例外処理に関する検出ルール。"""

from __future__ import annotations

import re

from ..finding import Category, Severity
from ..java import JavaSource, match_brace, match_paren
from . import rule

_PARSE_CALLS = (
    ("Integer.parseInt", "parseInt"),
    ("Integer.valueOf", "valueOf"),
    ("Long.parseLong", "parseLong"),
    ("Double.parseDouble", "parseDouble"),
    ("Float.parseFloat", "parseFloat"),
    ("Short.parseShort", "parseShort"),
    ("Byte.parseByte", "parseByte"),
)


def _body(source: JavaSource, method) -> str:
    return source.masked[method.body_start : method.body_end]


# ---------------------------------------------------------------------------
@rule(
    "EXC001",
    Category.EXCEPTION,
    Severity.WARNING,
    "空の catch ブロック (例外の握り潰し)",
    "例外を捕捉して何もしないと、増殖やデータ破損の原因になった例外が完全に隠されます。"
    "最低限 getLogger().warning(...) 等でログを残すか、再スローしてください。",
)
def exc001_empty_catch(source: JavaSource, emitter, meta):
    text = source.masked
    for m in re.finditer(r"(?<![\w$])catch\s*\(", text):
        close = match_paren(text, m.end() - 1)
        if close is None:
            continue
        k = close + 1
        while k < len(text) and text[k].isspace():
            k += 1
        if k >= len(text) or text[k] != "{":
            continue
        end = match_brace(text, k)
        if end is None:
            continue
        if not text[k + 1 : end].strip():
            emitter.emit(meta, source.line_of(m.start()), "catch 節の中身が空です")


# ---------------------------------------------------------------------------
@rule(
    "EXC002",
    Category.EXCEPTION,
    Severity.INFO,
    "printStackTrace() によるログ出力",
    "printStackTrace() はサーバーコンソールの標準エラーに直接書き込むため、ログファイルのフォーマット"
    "が崩れ、プラグイン名が出ないため調査しづらくなります。plugin.getLogger().warning(..., e) や "
    "getLogger().log(Level.WARNING, \"...\", e) を使ってください。",
)
def exc002_print_stacktrace(source: JavaSource, emitter, meta):
    for pos, _a, _b in source.iter_calls("printStackTrace("):
        emitter.emit(meta, source.line_of(pos), "スタックトレースが logger を経由せず出力されています")


# ---------------------------------------------------------------------------
@rule(
    "EXC003",
    Category.EXCEPTION,
    Severity.WARNING,
    "数値パースが try-catch されていない (NumberFormatException)",
    "Integer.parseInt などは引数が数値でないとき NumberFormatException を投げます。コマンド引数や"
    "コンフィグ値など外部入力をパースするときは try-catch し、失敗時に使用法を表示するのが定石です。",
)
def exc003_parse_without_try(source: JavaSource, emitter, meta):
    for full, short in _PARSE_CALLS:
        owner = full.split(".")[0]
        for pos, a, b in source.iter_calls(short):
            chain = source.receiver_chain(pos)
            if chain and chain.split(".")[-1] != owner:
                continue   # 別クラスの同名メソッド
            if source.in_try(pos, "NumberFormatException"):
                continue
            raw = source.text[a:b].strip()
            if re.fullmatch(r"-?\d+", raw):
                continue   # 定数は安全
            method = source.method_at(pos)
            emitter.emit(meta, source.line_of(pos),
                         f"{full}(...) が try-catch なしで呼ばれています"
                         + (f" ({method.name})" if method else ""))


# ---------------------------------------------------------------------------
@rule(
    "EXC004",
    Category.EXCEPTION,
    Severity.WARNING,
    "getPlayer() の結果が null チェックされていない (NPE)",
    "Bukkit.getPlayer(name) は該当プレイヤーがオンラインでないとき null を返します。チェックなしに"
    "メソッドを呼ぶと NullPointerException でコマンドが崩壊します。if (p == null) { sender.sendMessage"
    "(\"オフラインです\"); return; } を先に入れてください。",
)
def exc004_getplayer_no_nullcheck(source: JavaSource, emitter, meta):
    event_vars = source.event_param_vars()
    for name in ("getPlayer(", "getPlayerExact("):
        for pos, _a, close in source.iter_calls(name):
            chain = source.receiver_chain(pos)
            last = chain.split(".")[-1] if chain else ""
            if last in event_vars:
                continue   # event.getPlayer() は null を返さない
            method = source.method_at(pos)
            scope_end = method.body_end if method else len(source.masked)
            var = source.lhs_var(pos)
            rest = source.masked[close:scope_end]
            if var:
                if not re.search(rf"\b{re.escape(var)}\s*\.", rest):
                    continue   # その後使われていない
                checked = (
                    re.search(rf"\b{re.escape(var)}\s*(?:==|!=)\s*null", rest)
                    or re.search(rf"null\s*(?:==|!=)\s*{re.escape(var)}\b", rest)
                    or re.search(rf"requireNonNull\s*\(\s*{re.escape(var)}\b", rest)
                    or re.search(rf"Optional\.ofNullable\s*\(\s*{re.escape(var)}\b", rest)
                )
                if checked:
                    continue
                emitter.emit(meta, source.line_of(pos),
                             f"変数 {var} は getPlayer 系の結果ですが、null チェック後に使用されていません")
            elif re.match(r"\s*\.", source.masked[close : close + 8]):
                emitter.emit(meta, source.line_of(pos),
                             "getPlayer(...).xxx() と直接チェーンしています (null の可能性)")


# ---------------------------------------------------------------------------
def _command_methods(source: JavaSource) -> list:
    out = []
    for m in source.methods:
        if m.name == "onCommand" or (
            "CommandSender" in m.params and re.search(r"String\s*\[\]", m.params)
        ):
            out.append(m)
    return out


@rule(
    "EXC005",
    Category.EXCEPTION,
    Severity.WARNING,
    "コマンド引数の長さチェックなしで args[n] にアクセス",
    "onCommand で args.length を確認せず args[0] 等へアクセスすると、引数不足時に"
    "ArrayIndexOutOfBoundsException でコマンドが落ちます。最初に if (args.length < N) で"
    "使用法を表示して return してください。",
)
def exc005_args_without_length_check(source: JavaSource, emitter, meta):
    for method in _command_methods(source):
        pm = re.search(r"String\s*\[\]\s*(\w+)", method.params)
        if not pm:
            continue
        args = pm.group(1)
        body_text = _body(source, method)
        if re.search(rf"\b{re.escape(args)}\s*\.\s*length", body_text):
            continue
        usage = re.search(rf"\b{re.escape(args)}\s*\[\s*\d+\s*\]", body_text)
        if usage:
            emitter.emit(meta, source.line_of(method.body_start + usage.start()),
                         f"{args}[N] にアクセスしていますが {args}.length のチェックがありません")


# ---------------------------------------------------------------------------
@rule(
    "EXC006",
    Category.EXCEPTION,
    Severity.WARNING,
    "sender を Player にキャストしているが instanceof チェックがない",
    "コマンドはコンソールやコマンドブロックからも実行できます。instanceof チェックなしの "
    "(Player) sender キャストは ClassCastException で落ちます。if (!(sender instanceof Player)) "
   "{ sender.sendMessage(\"ゲーム内から実行してください\"); return; } を先に入れてください。",
)
def exc006_cast_sender(source: JavaSource, emitter, meta):
    for method in _command_methods(source):
        body_text = _body(source, method)
        pm = re.search(r"\(\s*(?:final\s+)?CommandSender\s+(\w+)", method.params)
        sender = pm.group(1) if pm else "sender"
        if not re.search(rf"\(\s*Player\s*\)\s*{re.escape(sender)}\b", body_text):
            continue
        if re.search(rf"{re.escape(sender)}\s+instanceof\s+Player", body_text):
            continue
        line = source.line_of(method.header_pos)
        emitter.emit(meta, line, f"{method.name} 内で ({sender} を instanceof チェックなしに Player へキャストしています")


# ---------------------------------------------------------------------------
@rule(
    "EXC007",
    Category.EXCEPTION,
    Severity.WARNING,
    "split() の結果を長さチェックなしに添字アクセス",
    "String.split() は区切りが見つからないと要素数 1 の配列を返すだけです。parts[1] 等へのアクセスは"
    "ArrayIndexOutOfBoundsException の典型的な発生源です。parts.length を確認してからアクセスしてください。",
)
def exc007_split_index(source: JavaSource, emitter, meta):
    decl_re = re.compile(
        r"(?<![\w$])(?:final\s+)?String\s*\[\]\s*(\w+)\s*=\s*[\w.$\s\[\]]+\.\s*split\s*\("
    )
    for m in decl_re.finditer(source.masked):
        var = m.group(1)
        scope = source.method_at(m.start())
        scope_end = scope.body_end if scope else len(source.masked)
        rest = source.masked[m.end() : scope_end]
        if re.search(rf"\b{re.escape(var)}\s*\.\s*length", rest):
            continue
        usage = re.search(rf"\b{re.escape(var)}\s*\[\s*\d+\s*\]", rest)
        if usage:
            emitter.emit(meta, source.line_of(m.end() + usage.start()),
                         f"{var}[N] にアクセスしていますが {var}.length のチェックがありません")


# ---------------------------------------------------------------------------
@rule(
    "EXC008",
    Category.EXCEPTION,
    Severity.INFO,
    "広すぎる catch (Exception / Throwable)",
    "catch (Exception e) は本来捕捉すべきでないバグ (NPE など) まで飲み込み、原因の特定を困難にします。"
    "特に Throwable は OutOfMemoryError まで捕捉します。捕捉する例外型を具体的に指定してください。",
)
def exc008_broad_catch(source: JavaSource, emitter, meta):
    text = source.masked
    for m in re.finditer(r"(?<![\w$])catch\s*\(\s*(Exception|Throwable)\b", text):
        emitter.emit(meta, source.line_of(m.start()), f"catch ({m.group(1)}) は広すぎます")


# ---------------------------------------------------------------------------
_RESOURCE_CTORS = (
    "FileInputStream(", "FileOutputStream(", "FileReader(", "FileWriter(",
    "RandomAccessFile(",
)


@rule(
    "EXC009",
    Category.EXCEPTION,
    Severity.WARNING,
    "ストリーム/リーダーが閉じられていない可能性",
    "new FileInputStream(...) 等を try-with-resources や finally による close() なしで使うと、"
    "ファイルハンドルが漏れ続けます (リソースリーク)。try (var in = new FileInputStream(f)) { ... } "
    "形式を推奨します。",
)
def exc009_unclosed_resource(source: JavaSource, emitter, meta):
    for name in _RESOURCE_CTORS:
        for pos, _a, _b in source.iter_calls(name):
            if source.in_try_resources(pos):
                continue
            if source.in_try(pos):
                # try 内で後段に .close( があるか簡易確認
                for t in source.try_regions:
                    if t.body_start <= pos < t.body_end:
                        seg = source.masked[t.body_start : t.body_end]
                        if ".close(" in seg:
                            break
                else:
                    emitter.emit(meta, source.line_of(pos),
                                 f"{name.rstrip('(')} が try-with-resources でも close() でも保護されていません")
                continue
            emitter.emit(meta, source.line_of(pos),
                         f"{name.rstrip('(')} が try-with-resources でも close() でも保護されていません")
