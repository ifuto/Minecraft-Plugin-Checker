"""検知結果 (Finding) と重大度・カテゴリの定義."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Severity(Enum):
    """検知の重大度."""

    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"

    @property
    def label(self) -> str:
        return {
            Severity.CRITICAL: "致命的",
            Severity.WARNING: "警告",
            Severity.INFO: "提案",
        }[self]

    @property
    def weight(self) -> int:
        return {Severity.CRITICAL: 10, Severity.WARNING: 4, Severity.INFO: 1}[self]

    @property
    def order(self) -> int:
        return {Severity.CRITICAL: 0, Severity.WARNING: 1, Severity.INFO: 2}[self]


class Category(Enum):
    """検知カテゴリ (多角的な観点)."""

    DUPLICATION = "duplication"    # 増殖バグ
    EXCEPTION = "exception"        # 例外処理
    THREADING = "threading"        # 非同期 / スレッド安全性
    MEMORY = "memory"              # メモリリーク / リソース
    LOGIC = "logic"                # ロジック不具合 (予期しない動作)
    PERFORMANCE = "performance"    # パフォーマンス
    DEPRECATED = "deprecated"      # 非推奨 API
    OTHER = "other"                # その他

    @property
    def label(self) -> str:
        return {
            Category.DUPLICATION: "増殖バグ",
            Category.EXCEPTION: "例外処理",
            Category.THREADING: "非同期/スレッド",
            Category.MEMORY: "メモリリーク",
            Category.LOGIC: "ロジック不具合",
            Category.PERFORMANCE: "パフォーマンス",
            Category.DEPRECATED: "非推奨API",
            Category.OTHER: "その他",
        }[self]

    @property
    def order(self) -> int:
        return list(Category).index(self)


@dataclass
class Finding:
    """1 件の検知結果."""

    rule_id: str
    category: Category
    severity: Severity
    title: str                     # 短い見出し (日本語)
    detail: str                    # 詳細説明 (日本語)
    hint: str                      # 修正のヒント
    file: str                      # ルート相対パス
    line: int                      # 1 始まりの行番号
    snippet: str = ""              # 周辺コード (レンダリング済みテキスト)
    end_line: int = 0              # 対象範囲の終端行 (0 の場合は line と同じ)

    def key(self) -> tuple:
        return (self.rule_id, self.file, self.line)


@dataclass
class RuleMeta:
    """ルールのメタ情報 (--list-rules やレポート用)."""

    rule_id: str
    category: Category
    severity: Severity
    title: str
    description: str


@dataclass
class ScanResult:
    """スキャン全体の結果."""

    root: str
    files: list = field(default_factory=list)          # 解析したファイルパス (相対)
    findings: list = field(default_factory=list)        # list[Finding]
    plugin_ymls: list = field(default_factory=list)     # 検出した plugin.yml の情報
    errors: list = field(default_factory=list)          # 解析エラー [(file, message)]
    duration_ms: int = 0

    def by_category(self) -> dict:
        out: dict = {c: [] for c in Category}
        for f in self.findings:
            out[f.category].append(f)
        for c in out:
            out[c].sort(key=lambda f: (f.severity.order, f.file, f.line))
        return out

    def score(self) -> int:
        return sum(f.severity.weight for f in self.findings)
