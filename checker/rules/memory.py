"""メモリリーク・リソースに関する検出ルール。"""

from __future__ import annotations

import re

from ..finding import Category, Severity
from ..java import JavaSource
from . import rule

_COLLECTION_TYPES = (
    "Map", "HashMap", "TreeMap", "LinkedHashMap", "ConcurrentHashMap",
    "Hashtable", "Set", "HashSet", "TreeSet", "LinkedHashSet",
    "List", "ArrayList", "LinkedList", "Collection", "Vector",
)

_FIELD_RE = re.compile(
    r"(?<![\w$])static\s+(?:final\s+)?[\w.<>\[\], ]*?\b(" + "|".join(_COLLECTION_TYPES) +
    r")\s*<([^;=]*)>\s*(\w+)\s*(?:=|;)"
)


def _has_quit_cleanup(source: JavaSource) -> bool:
    for m in source.event_handlers("PlayerQuitEvent", "PlayerKickEvent"):
        body = source.masked[m.body_start : m.body_end]
        if re.search(r"\.\s*(remove|clear)\s*\(", body):
            return True
    return False


# ---------------------------------------------------------------------------
@rule(
    "MEM001",
    Category.MEMORY,
    Severity.WARNING,
    "static コレクションに Player/UUID を溜め込んでいる (退出時の解放なし)",
    "static な Map や Set に Player オブジェクトを保持すると、プレイヤーがログアウトしても参照が"
    "残りメモリリークになります。再ログインで別の Player インスタンスが入り、古いデータが効かなくなる"
    "予期しないバグの原因にもなります。UUID をキーにし、PlayerQuitEvent で remove してください。",
)
def mem001_static_player_collection(source: JavaSource, emitter, meta):
    if _has_quit_cleanup(source):
        return
    for m in _FIELD_RE.finditer(source.masked):
        generics = m.group(2)
        var = m.group(3)
        if not re.search(r"\b(Player|UUID|OfflinePlayer)\b", generics):
            continue
        has_player = re.search(r"\b(Player|OfflinePlayer)\b", generics)
        emitter.emit(
            meta, source.line_of(m.start()),
            f"static フィールド {var} (<{generics.strip()}>) が PlayerQuitEvent で解放されていません",
            severity=Severity.WARNING if has_player else Severity.INFO,
        )


# ---------------------------------------------------------------------------
@rule(
    "MEM002",
    Category.MEMORY,
    Severity.INFO,
    "繰り返しタスクがキャンセル手段なしで登録されている",
    "runTaskTimer / scheduleSyncRepeatingTask を結果を保持せずに登録すると、再読み込み (reload) や"
    "状態遷移後に止めることができず、同じ処理が多重起動します。「多重付与 = 増殖バグ」の温床に"
    "なるため、BukkitTask を保持し onDisable や状態変更時に cancel() してください。",
)
def mem002_repeating_task_not_kept(source: JavaSource, emitter, meta):
    if re.search(r"cancelTask|cancelTasks", source.masked):
        return
    for name in ("runTaskTimer(", "runTaskTimerAsynchronously(",
                 "scheduleSyncRepeatingTask(", "scheduleAsyncRepeatingTask("):
        for pos, _a, _b in source.iter_calls(name):
            if source.is_assigned(pos):
                continue
            emitter.emit(meta, source.line_of(pos),
                         f"{name.rstrip('(')}(...) の戻り値 (BukkitTask) が保持されていません")
