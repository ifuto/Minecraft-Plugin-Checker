"""パフォーマンスに関する検出ルール。"""

from __future__ import annotations

from ..finding import Category, Severity
from ..java import JavaSource
from . import rule


@rule(
    "PRF001",
    Category.PERFORMANCE,
    Severity.INFO,
    "PlayerMoveEvent でのブロック変更チェックなし",
    "PlayerMoveEvent は視点が変わっただけでも発火する、最も高頻度なイベントです。ハンドラ内で毎回"
    "重い処理をするとサーバーが遅くなります。getFrom().getBlock().equals(getTo().getBlock()) で"
    "ブロック位置が変わったときだけ処理するのが定石です。",
)
def prf001_move_event_without_block_check(source: JavaSource, emitter, meta):
    for method in source.event_handlers("PlayerMoveEvent"):
        body = source.masked[method.body_start : method.body_end]
        if "getBlock" in body:
            continue
        emitter.emit(meta, source.line_of(method.header_pos),
                     "PlayerMoveEvent ハンドラにブロック変更チェックがありません")
