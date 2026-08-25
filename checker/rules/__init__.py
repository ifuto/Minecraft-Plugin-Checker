"""ルールエンジン: ルール登録デコレータと実行器。"""

from __future__ import annotations

from ..finding import Category, Finding, RuleMeta, Severity
from ..java import JavaSource


class Emitter:
    """ルールから検知結果を発行するためのヘルパー。"""

    def __init__(self, source: JavaSource, rel_path: str):
        self.source = source
        self.rel = rel_path
        self.findings: list[Finding] = []

    def format_snippet(self, line: int, context: int = 2) -> str:
        """行番号付きスニペット。対象行は '>' でマークする。"""
        src = self.source
        lo = max(1, line - context)
        hi = min(len(src.lines), line + context)
        width = len(str(hi))
        out = []
        for n in range(lo, hi + 1):
            mark = ">" if n == line else " "
            out.append(f"{mark} {str(n).rjust(width)} | {src.line_text(n)}")
        return "\n".join(out)

    def emit(self, meta: RuleMeta, line: int, detail: str = "", context: int = 2,
             severity: Severity | None = None):
        self.findings.append(
            Finding(
                rule_id=meta.rule_id,
                category=meta.category,
                severity=severity or meta.severity,
                title=meta.title,
                detail=detail,
                hint=meta.description,
                file=self.rel,
                line=line,
                snippet=self.format_snippet(line, context),
            )
        )


_REGISTRY: list[tuple[RuleMeta, object]] = []


def rule(rule_id: str, category: Category, severity: Severity, title: str, description: str):
    """ルール関数を登録するデコレータ。関数シグネチャ: fn(source, emitter, meta)。"""

    def deco(fn):
        meta = RuleMeta(rule_id, category, severity, title, description)
        _REGISTRY.append((meta, fn))
        return fn

    return deco


def _ensure_loaded() -> None:
    from . import duplication, exceptions, logic, memory, misc, performance, threading  # noqa: F401


def all_rules() -> list[tuple[RuleMeta, object]]:
    _ensure_loaded()
    return list(_REGISTRY)


def run_all(source: JavaSource, rel_path: str) -> list:
    """1 ファイルに全ルールを適用する。ツール自体はルールの例外で落ちない。"""
    _ensure_loaded()
    emitter = Emitter(source, rel_path)
    for meta, fn in _REGISTRY:
        try:
            fn(source, emitter, meta)
        except Exception:  # noqa: BLE001 — 解析は続行
            pass
    return emitter.findings
