"""非同期・スレッド安全性に関する検出ルール。"""

from __future__ import annotations

import re

from ..finding import Category, Severity
from ..java import JavaSource, match_brace, match_paren
from . import rule

# メインスレッドから呼ぶべき Bukkit API (非同期で呼ぶと例外やデータ破損)
_ASYNC_UNSAFE = (
    "getInventory(", "addItem(", "setItem(", "removeItem(", "setContents(",
    "dropItem(", "dropItemNaturally(", "teleport(", "openInventory(",
    "closeInventory(", "setHealth(", "setFoodLevel(", "setVelocity(",
    "getBlockAt(", "setType(", "setBlock(", "createExplosion(", "playSound(",
    "setGameMode(", "updateInventory(", "setItemMeta(", "getEntity(",
    "setTime(", "strikeLightning(", "setStorm(", "setWeather(",
    "setExp(", "setLevel(", "getNearbyEntities(", "spawnParticle(", "spawn(",
)


def _body(source: JavaSource, method) -> str:
    return source.masked[method.body_start : method.body_end]


# ---------------------------------------------------------------------------
@rule(
    "THR001",
    Category.THREADING,
    Severity.CRITICAL,
    "非同期イベント内でメインスレッド専用 API を呼んでいる",
    "AsyncPlayerChatEvent 等の非同期イベントはメインスレッド外で発生します。ここで getInventory() "
    "や teleport() などを呼ぶと IllegalStateException やデータ破損・増殖の原因になります。"
    "Bukkit.getScheduler().runTask(plugin, () -> { ... }) でメインスレッドに戻してから処理してください。",
)
def thr001_async_event_unsafe_api(source: JavaSource, emitter, meta):
    for method in source.methods:
        if "EventHandler" not in method.annotations:
            continue
        ev = re.search(r"(Async\w*Event)\s+\w+", method.params)
        if not ev:
            continue
        for name in _ASYNC_UNSAFE:
            for pos, _a, _b in source.iter_calls(name, method.span):
                if source.in_scheduler(pos):
                    continue   # すでにスケジューラ内なら後続ルールに任せる
                chain = source.receiver_chain(pos)
                emitter.emit(meta, source.line_of(pos),
                             f"{ev.group(1)} ハンドラ内で {chain + '.' if chain else ''}{name.rstrip('(')}()"
                             " がメインスレッド外から呼ばれる可能性があります")
                break   # ハンドラごとに 1 件にまとめる


# ---------------------------------------------------------------------------
@rule(
    "THR002",
    Category.THREADING,
    Severity.CRITICAL,
    "非同期タスク内でメインスレッド専用 API を呼んでいる",
    "runTaskAsynchronously 等の非同期タスク内で getInventory()/teleport()/world 操作などを呼ぶと"
    "IllegalStateException や ConcurrentModificationException、データ破損・増殖の原因になります。"
    "DB 通信などは非同期で、Bukkit API 操作は runTask でメインスレッドに戻して実行してください。",
)
def thr002_async_task_unsafe_api(source: JavaSource, emitter, meta):
    seen_lines: set[tuple] = set()
    for region in source.scheduler_regions:
        if not region.is_async:
            continue
        for name in _ASYNC_UNSAFE:
            for pos, _a, _b in source.iter_calls(name, (region.start, region.end)):
                line = source.line_of(pos)
                if (name, line) in seen_lines:
                    continue
                seen_lines.add((name, line))
                chain = source.receiver_chain(pos)
                emitter.emit(meta, line,
                             f"{region.method}(...) の非同期タスク内で "
                             f"{chain + '.' if chain else ''}{name.rstrip('(')}() が呼ばれています")


# ---------------------------------------------------------------------------
@rule(
    "THR003",
    Category.THREADING,
    Severity.WARNING,
    "メインスレッドでの Thread.sleep (サーバーフリーズ)",
    "メインスレッドで Thread.sleep() を呼ぶと、その間サーバー全体 (すべてのプレイヤーの処理) が"
    "停止します。待ち時間が必要ならスケジューラの runTaskLater を使うか、非同期タスク内で"
    "sleep してください。",
)
def thr003_sleep_on_main(source: JavaSource, emitter, meta):
    for pos, _a, _b in source.iter_calls("sleep("):
        if source.in_scheduler(pos, async_=True):
            continue
        chain = source.receiver_chain(pos)
        if chain and chain.split(".")[-1] != "Thread":
            continue
        emitter.emit(meta, source.line_of(pos),
                     "Thread.sleep() が (非同期でない文脈で) 呼ばれています")


# ---------------------------------------------------------------------------
@rule(
    "THR004",
    Category.THREADING,
    Severity.WARNING,
    "抜け道のない while(true) / for(;;) ループ",
    "break / return / throw を含まない無限ループは、メインスレッドならサーバーフリーズ、"
    "非同期でもタスクが完了しないまま CPU を食い潰します。終了条件を確認してください。",
)
def thr004_infinite_loop(source: JavaSource, emitter, meta):
    text = source.masked
    candidates: list[tuple[int, int]] = []
    for m in re.finditer(r"(?<![\w$])while\s*\(\s*(?:true|Boolean\.TRUE)\s*\)", text):
        candidates.append((m.end() - 1, m.end()))
    for m in re.finditer(r"(?<![\w$])for\s*\(\s*;\s*;\s*\)", text):
        candidates.append((m.end() - 1, m.end()))
    for _open, after in candidates:
        k = after
        while k < len(text) and text[k].isspace():
            k += 1
        if k >= len(text) or text[k] != "{":
            continue
        end = match_brace(text, k)
        if end is None:
            continue
        body = text[k + 1 : end]
        if re.search(r"(?<![\w$])(break|return|throw)\b", body):
            continue
        emitter.emit(meta, source.line_of(_open),
                     "ループ本体に break/return/throw がありません (無限ループの可能性)")
