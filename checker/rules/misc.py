"""非推奨 API・内部 API 使用などの検出ルール。"""

from __future__ import annotations

import re

from ..finding import Category, Severity
from ..java import JavaSource
from . import rule

_DEPRECATED_CALLS = {
    "getItemInHand(": "PlayerInventory#getItemInHand は 1.9 で分割 API (getItemInMainHand) に置き換わりました",
    "setItemInHand(": "PlayerInventory#setItemInHand は 1.9 で分割 API (setItemInMainHand) に置き換わりました",
    "getMaxHealth(": "Damageable#getMaxHealth は attribute ベースの API に置き換わりました",
    "setMaxHealth(": "Damageable#setMaxHealth は attribute ベースの API に置き換わりました",
    "setTexturePack(": "Player#setTexturePack は setResourcePack に置き換わりました",
    "scheduleAsyncDelayedTask(": "Scheduler#scheduleAsyncDelayedTask は runTaskAsynchronously に置き換わりました",
    "scheduleAsyncRepeatingTask(": "Scheduler#scheduleAsyncRepeatingTask は runTaskTimerAsynchronously に置き換わりました",
}


# ---------------------------------------------------------------------------
@rule(
    "DEP001",
    Category.DEPRECATED,
    Severity.INFO,
    "非推奨 (deprecated) API の使用",
    "非推奨 API は将来のバージョンで削除されます。移行先 API への置き換えを推奨します。",
)
def dep001_deprecated_api(source: JavaSource, emitter, meta):
    for name, note in _DEPRECATED_CALLS.items():
        for pos, _a, _b in source.iter_calls(name.rstrip("(")):
            emitter.emit(meta, source.line_of(pos), note)


# ---------------------------------------------------------------------------
@rule(
    "DEP002",
    Category.DEPRECATED,
    Severity.WARNING,
    "NMS / CraftBukkit 内部 API の使用",
    "net.minecraft.server.* や org.bukkit.craftbukkit.* の内部 API はバージョンごとにシグネチャが"
    "変わる非公開 API です。アップデートのたびに動かなくなるため、Bukkit/Paper の公開 API や"
    "PacketEvents などのライブラリへの移行を検討してください。",
)
def dep002_nms_import(source: JavaSource, emitter, meta):
    for imported, pos in source.imports:
        if imported.startswith("net.minecraft.server.") or imported.startswith("org.bukkit.craftbukkit."):
            emitter.emit(meta, source.line_of(pos), f"import {imported};")


# ---------------------------------------------------------------------------
@rule(
    "OTH001",
    Category.OTHER,
    Severity.INFO,
    "System.out.println による出力",
    "System.out.println はプラグイン名やログレベルなしでコンソールに出力するため、ログ管理が"
    "困難になります。plugin.getLogger().info(...) / warning(...) を使ってください。",
)
def oth001_system_out(source: JavaSource, emitter, meta):
    for name in ("System.out.println(", "System.err.println(", "System.out.print(", "System.err.print("):
        start = 0
        text = source.masked
        while True:
            idx = text.find(name, start)
            if idx == -1:
                break
            # System が単語として現れているか
            if idx == 0 or not (text[idx - 1].isalnum() or text[idx - 1] in "_$"):
                emitter.emit(meta, source.line_of(idx), f"{name.rstrip('(')} を使用しています")
            start = idx + 1
