"""検知結果のレンダリング (ターミナル / JSON / Markdown)。"""

from __future__ import annotations

import json
import sys

from .finding import Category, Finding, ScanResult, Severity

# ---------------------------------------------------------------------------
# ANSI カラー
# ---------------------------------------------------------------------------
_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"
_RED = "\033[31m"
_GREEN = "\033[32m"
_YELLOW = "\033[33m"
_CYAN = "\033[36m"
_MAGENTA = "\033[35m"
_GRAY = "\033[90m"


class Painter:
    """カラー有効/無効を切り替えられる ANSI ペインター。"""

    def __init__(self, enabled: bool):
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        return f"{code}{text}{_RESET}" if self.enabled else text

    def bold(self, t): return self._wrap(_BOLD, t)
    def dim(self, t): return self._wrap(_DIM, t)
    def gray(self, t): return self._wrap(_GRAY, t)
    def red(self, t): return self._wrap(_RED, t)
    def green(self, t): return self._wrap(_GREEN, t)
    def yellow(self, t): return self._wrap(_YELLOW, t)
    def cyan(self, t): return self._wrap(_CYAN, t)
    def magenta(self, t): return self._wrap(_MAGENTA, t)

    def severity(self, sev: Severity) -> str:
        label = f"[{sev.label}]"
        return {
            Severity.CRITICAL: self.red(self.bold(label)),
            Severity.WARNING: self.yellow(label),
            Severity.INFO: self.cyan(label),
        }[sev]


def use_color(stream) -> bool:
    if not hasattr(stream, "isatty") or not stream.isatty():
        return False
    import os

    return os.environ.get("NO_COLOR") is None and os.environ.get("TERM") != "dumb"


# ---------------------------------------------------------------------------
# ターミナル出力
# ---------------------------------------------------------------------------
def render_terminal(result: ScanResult, *, color: bool | None = None,
                    quiet: bool = False, version: str = "") -> str:
    p = Painter(color if color is not None else use_color(sys.stdout))
    W = 66
    out: list[str] = []
    out.append(p.bold("=" * W))
    out.append(p.bold(f" Minecraft Plugin Checker {version}".rstrip()))
    target = result.root
    plugs = ", ".join(info.get("name") or "?" for info in result.plugin_ymls) or None
    out.append(f" 対象          : {target}")
    out.append(f" Java ファイル : {len(result.files)} 件"
               + (f"  (plugin.yml 検出: {plugs})" if plugs else ""))
    if result.errors:
        out.append(p.red(f" 解析エラー   : {len(result.errors)} 件"))
    out.append(p.bold("=" * W))
    out.append("")

    counts = {s: 0 for s in Severity}
    for f in result.findings:
        counts[f.severity] += 1

    if not result.findings:
        out.append(p.green(p.bold(" ✔ 検知項目はありませんでした。現時点で知られているパターンの問題は見つかりません。")))
        out.append("")
        out.append(p.gray("  ※ 静的解析は網羅を保証しません。実機テストも併用してください。"))
        out.append("")
        return "\n".join(out)

    sev_parts = []
    if counts[Severity.CRITICAL]:
        sev_parts.append(p.red(p.bold(f"致命的 {counts[Severity.CRITICAL]}")))
    if counts[Severity.WARNING]:
        sev_parts.append(p.yellow(f"警告 {counts[Severity.WARNING]}"))
    if counts[Severity.INFO]:
        sev_parts.append(p.cyan(f"提案 {counts[Severity.INFO]}"))
    out.append(f" 検知合計 {p.bold(str(len(result.findings)))} 件  ({' / '.join(sev_parts)})"
               f"   {p.magenta('リスクスコア ' + str(result.score()))}")
    out.append("")

    by_cat = result.by_category()
    for cat in Category:
        items = by_cat.get(cat) or []
        if not items:
            continue
        out.append(p.bold(f"■ {cat.label} ({len(items)} 件)").ljust(0))
        out.append(p.gray("-" * (W - 2)))
        if quiet:
            for f in items:
                out.append(f"  {p.severity(f.severity)} {f.rule_id}  {f.file}:{f.line}  {f.title}")
            out.append("")
            continue
        for f in items:
            out.append(f"  {p.severity(f.severity)} {p.bold(f.rule_id)}  "
                       f"{p.cyan(f.file)}:{p.yellow(str(f.line))}")
            out.append(f"    {p.bold(f.title)}")
            if f.detail:
                out.append(f"    {f.detail}")
            out.append(p.gray("    ─┬─"))
            for ln in f.snippet.splitlines():
                marked = ln.startswith(">")
                body = p.bold(ln) if marked else p.gray(ln)
                out.append(f"      {body}")
            out.append(p.gray("    ─┴─"))
            hint = f.hint if len(f.hint) <= 240 else f.hint[:237] + "..."
            out.append(f"    {p.magenta('ヒント')}: {hint}")
            out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# JSON 出力
# ---------------------------------------------------------------------------
def render_json(result: ScanResult, version: str = "") -> str:
    def finding_dict(f: Finding) -> dict:
        return {
            "rule_id": f.rule_id,
            "category": f.category.value,
            "category_label": f.category.label,
            "severity": f.severity.value,
            "severity_label": f.severity.label,
            "title": f.title,
            "detail": f.detail,
            "hint": f.hint,
            "file": f.file,
            "line": f.line,
            "snippet": f.snippet,
        }

    counts = {s.value: 0 for s in Severity}
    for f in result.findings:
        counts[f.severity.value] += 1

    return json.dumps(
        {
            "tool": "minecraft-plugin-checker",
            "version": version,
            "root": result.root,
            "scanned_files": result.files,
            "plugin_ymls": result.plugin_ymls,
            "duration_ms": result.duration_ms,
            "summary": {
                "total": len(result.findings),
                "score": result.score(),
                "by_severity": counts,
            },
            "errors": [{"file": e[0], "message": e[1]} for e in result.errors],
            "findings": [finding_dict(f) for f in result.findings],
        },
        ensure_ascii=False,
        indent=2,
    )


# ---------------------------------------------------------------------------
# Markdown 出力
# ---------------------------------------------------------------------------
def render_markdown(result: ScanResult, version: str = "") -> str:
    out: list[str] = []
    out.append("# Minecraft Plugin Checker レポート")
    out.append("")
    out.append(f"- 対象: `{result.root}`")
    out.append(f"- Java ファイル数: {len(result.files)}")
    if result.plugin_ymls:
        names = ", ".join(i.get("name") or "?" for i in result.plugin_ymls)
        out.append(f"- 検出した plugin.yml: {names}")
    out.append(f"- 検知件数: {len(result.findings)} (リスクスコア {result.score()})")
    out.append("")

    if not result.findings:
        out.append("> ✅ 検知項目はありませんでした。")
        return "\n".join(out)

    counts = {s: 0 for s in Severity}
    for f in result.findings:
        counts[f.severity] += 1
    out.append("| 致命的 | 警告 | 提案 | 合計 |")
    out.append("|---:|---:|---:|---:|")
    out.append(f"| {counts[Severity.CRITICAL]} | {counts[Severity.WARNING]} | "
               f"{counts[Severity.INFO]} | {len(result.findings)} |")
    out.append("")

    by_cat = result.by_category()
    for cat in Category:
        items = by_cat.get(cat) or []
        if not items:
            continue
        out.append(f"## {cat.label}")
        out.append("")
        for f in items:
            out.append(f"### [{f.severity.label}] {f.rule_id} — {f.title}")
            out.append("")
            out.append(f"`{f.file}:{f.line}`")
            out.append("")
            if f.detail:
                out.append(f.detail)
                out.append("")
            out.append("```java")
            out.append(f.snippet)
            out.append("```")
            out.append("")
            out.append(f"> **ヒント**: {f.hint}")
            out.append("")
    return "\n".join(out)
