"""コマンドラインインターフェース。"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import sys
import time
from pathlib import Path

from . import __version__
from .finding import Category, Finding, ScanResult, Severity
from .java import JavaSource
from .report import render_json, render_markdown, render_terminal, use_color

# デフォルトで除外するディレクトリ名
DEFAULT_EXCLUDED_DIRS = {
    ".git", ".gradle", ".idea", ".mvn", "target", "build", "out", "bin",
    "node_modules", "dist", ".venv", "venv", "__pycache__", ".arena", ".cache",
}

MAX_FILE_BYTES = 2 * 1024 * 1024


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="minecraft-plugin-checker",
        description="Minecraft (Bukkit/Spigot/Paper) プラグインの Java ソースを多角的に静的解析し、"
                    "増殖バグ・例外処理漏れ・予期しない動作などを検出します。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "例:\n"
            "  %(prog)s .                        # カレントディレクトリのソースを解析\n"
            "  %(prog)s ~/MyPlugin/src           # 特定ディレクトリを解析\n"
            "  %(prog)s . --severity critical    # 致命的のみ表示\n"
            "  %(prog)s . --md report.md --json report.json\n"
        ),
    )
    parser.add_argument("path", nargs="?", default=".",
                        help="解析対象のディレクトリ (または .java ファイル)。既定: カレントディレクトリ")
    parser.add_argument("--severity", choices=["critical", "warning", "info", "all"], default="all",
                        help="表示する最低重大度 (critical / warning / info / all)。既定: all")
    parser.add_argument("--category", default="",
                        help="表示するカテゴリの絞り込み (カンマ区切り: duplication,exception,...)")
    parser.add_argument("--exclude", action="append", default=[],
                        help="除外するファイル/ディレクトリの glob パターン (複数回可)")
    parser.add_argument("--json", metavar="FILE", help="JSON レポートを FILE に書き出す (- で標準出力)")
    parser.add_argument("--md", metavar="FILE", help="Markdown レポートを FILE に書き出す")
    parser.add_argument("--quiet", action="store_true", help="詳細表示を省き、一覧のみ出力")
    parser.add_argument("--no-color", action="store_true", help="ANSI カラーを無効化")
    parser.add_argument("--list-rules", action="store_true", help="全ルールの一覧を表示して終了")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


# ---------------------------------------------------------------------------
def list_rules() -> str:
    from .rules import all_rules

    metas = [meta for meta, _ in all_rules()]
    by_cat: dict = {}
    for meta in metas:
        by_cat.setdefault(meta.category, []).append(meta)
    out = [f"Minecraft Plugin Checker v{__version__} — ルールカタログ ({len(metas)} ルール)", ""]
    for cat in Category:
        items = by_cat.get(cat)
        if not items:
            continue
        out.append(f"■ {cat.label} ({cat.value})")
        for meta in items:
            sev = meta.severity.label
            out.append(f"  {meta.rule_id:<8} [{sev}] {meta.title}")
        out.append("")
    return "\n".join(out)


# ---------------------------------------------------------------------------
def collect_java_files(root: Path, excludes: list) -> list:
    if root.is_file():
        return [root] if root.suffix == ".java" else []
    files = []
    for path in sorted(root.rglob("*.java")):
        parts = set(path.parts)
        if parts & DEFAULT_EXCLUDED_DIRS:
            continue
        rel = path.relative_to(root).as_posix()
        if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(path.as_posix(), pat)
               for pat in excludes):
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
        except OSError:
            continue
        files.append(path)
    return files


def read_plugin_ymls(root: Path) -> list:
    out = []
    if root.is_file():
        return out
    for path in sorted(root.rglob("plugin.yml")):
        parts = set(path.parts)
        if parts & DEFAULT_EXCLUDED_DIRS:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")[:65536]
        except OSError:
            continue
        info = {"file": path.relative_to(root).as_posix()}
        m = re.search(r"^name:\s*(\S+)", text, re.M)
        if m:
            info["name"] = m.group(1)
        m = re.search(r"^main:\s*(\S+)", text, re.M)
        if m:
            info["main"] = m.group(1)
        m = re.search(r"^api-version:\s*(\S+)", text, re.M)
        if m:
            info["api-version"] = m.group(1)
        out.append(info)
    return out


_SEV_ORDER = [Severity.CRITICAL, Severity.WARNING, Severity.INFO]


def scan(root: Path, excludes: list) -> ScanResult:
    from .rules import run_all

    started = time.perf_counter()
    result = ScanResult(root=str(root))
    files = collect_java_files(root, excludes)
    result.plugin_ymls = read_plugin_ymls(root)

    for path in files:
        rel = path.relative_to(root).as_posix() if not path.is_file() else path.name
        if root.is_file():
            rel = path.name
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            result.errors.append((rel, f"読み込み失敗: {e}"))
            continue
        if "\x00" in text:
            continue
        try:
            source = JavaSource(path, text)
        except Exception as e:  # noqa: BLE001
            result.errors.append((rel, f"解析失敗: {e}"))
            continue
        try:
            findings = run_all(source, rel)
        except Exception as e:  # noqa: BLE001
            result.errors.append((rel, f"ルール実行失敗: {e}"))
            continue
        result.files.append(rel)
        result.findings.extend(findings)

    # 同一 (ルール, ファイル, 行) の重複を排除
    seen: set = set()
    unique: list[Finding] = []
    for f in result.findings:
        k = f.key()
        if k in seen:
            continue
        seen.add(k)
        unique.append(f)
    result.findings = unique
    result.findings.sort(key=lambda f: (f.category.order, f.severity.order, f.file, f.line))
    result.duration_ms = int((time.perf_counter() - started) * 1000)
    return result


def apply_filters(result: ScanResult, severity: str, category: str) -> ScanResult:
    min_sev = {"critical": [Severity.CRITICAL],
               "warning": [Severity.CRITICAL, Severity.WARNING],
               "info": list(Severity),
               "all": list(Severity)}[severity]
    cats = None
    if category:
        wanted = [c.strip() for c in category.split(",") if c.strip()]
        cats = {Category(c) for c in wanted if c in Category._value2member_map_}
    result.findings = [
        f for f in result.findings
        if f.severity in min_sev and (cats is None or f.category in cats)
    ]
    return result


# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_rules:
        print(list_rules())
        return 0

    root = Path(args.path).expanduser().resolve()
    if not root.exists():
        print(f"エラー: 対象が存在しません: {root}", file=sys.stderr)
        return 2

    result = scan(root, args.exclude)
    result = apply_filters(result, args.severity, args.category)

    color = (not args.no_color) and use_color(sys.stdout) and not args.quiet
    if args.json == "-":
        # 標準出力を汚さないよう、JSON パイプラインモードではターミナル出力を抑制
        print(render_json(result, __version__))
        return 1 if result.findings else 0
    output = render_terminal(result, color=color, quiet=args.quiet, version=__version__)
    print(output)

    if args.json:
        payload = render_json(result, __version__)
        if args.json == "-":
            print(payload)
        else:
            Path(args.json).write_text(payload, encoding="utf-8")
            print(f"JSON レポートを書き出しました: {args.json}", file=sys.stderr)
    if args.md:
        Path(args.md).write_text(render_markdown(result, __version__), encoding="utf-8")
        print(f"Markdown レポートを書き出しました: {args.md}", file=sys.stderr)

    # 終了コード: 検知があれば 1、なければ 0 (解析エラーのみは 0)
    return 1 if result.findings else 0


if __name__ == "__main__":
    sys.exit(main())
