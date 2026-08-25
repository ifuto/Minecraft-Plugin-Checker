"""増殖 (Duplication) バグの検出ルール。"""

from __future__ import annotations

import re

from ..finding import Category, Severity
from ..java import JavaSource
from . import rule


def _body(source: JavaSource, method) -> str:
    return source.masked[method.body_start : method.body_end]


# ---------------------------------------------------------------------------
@rule(
    "DUP001",
    Category.DUPLICATION,
    Severity.WARNING,
    "クリックイベント内での直接インベントリ操作",
    "InventoryClickEvent はクライアント予測が残っている状態で発生します。イベント内で直接 "
    "setItem/addItem 等を呼ぶとサーバーとクライアントのインベントリがズレて増殖の原因になります。"
    "event.setCancelled(true) でキャンセルした上で、Bukkit.getScheduler().runTask(...) で次ティックに"
    "処理を遅らせるのが安全な定石です。",
)
def dup001_click_direct_mutation(source: JavaSource, emitter, meta):
    RISKY = (
        "setItem(", "addItem(", "removeItem(", "setContents(", "openInventory(",
        "closeInventory(", "updateInventory(", "setItemInMainHand(", "setItemInOffHand(",
    )
    handlers = source.event_handlers("InventoryClickEvent", "InventoryDragEvent",
                                     "InventoryCreativeEvent", "InventoryMoveItemEvent",
                                     "InventoryInteractEvent")
    for method in handlers:
        body_text = _body(source, method)
        cancelled = "setCancelled" in body_text
        for name in RISKY:
            for pos, _a, _b in source.iter_calls(name, method.span):
                if source.in_scheduler(pos):   # 遅延実行なら安全
                    continue
                chain = source.receiver_chain(pos)
                if chain.startswith("event.") and "setCurrentItem" in chain:
                    continue  # event.setCurrentItem() はイベント用の適切な API
                sev = Severity.CRITICAL if not cancelled else meta.severity
                emitter.emit(meta, source.line_of(pos),
                             f"呼び出し: {chain}.{name.rstrip('(')}() をイベントハンドラ内で直接実行",
                             severity=sev)
        # clear() はレシーバー名で絞る (誤検知対策)
        for pos, _a, _b in source.iter_calls("clear(", method.span):
            if source.in_scheduler(pos):
                continue
            chain = source.receiver_chain(pos)
            if re.search(r"inv|nventor", chain, re.IGNORECASE):
                sev = Severity.CRITICAL if not cancelled else meta.severity
                emitter.emit(meta, source.line_of(pos),
                             f"呼び出し: {chain}.clear() をイベントハンドラ内で直接実行",
                             severity=sev)


# ---------------------------------------------------------------------------
@rule(
    "DUP002",
    Category.DUPLICATION,
    Severity.CRITICAL,
    "removeItem() の戻り値が無視されている",
    "Inventory.removeItem() は「削除できなかったアイテムと個数」を HashMap で返します。インベントリに"
    "足りなければ一部しか削除されません。ショップや交換処理で戻り値を無視すると、支払いが足りないのに"
    "報酬がもらえる増殖バグの典型になります。戻り値を受け取り、空でなければ処理を中止しましょう。",
)
def dup002_removeitem_ignored(source: JavaSource, emitter, meta):
    for name in ("removeItem(", "removeItemAnySlot("):
        for pos, _a, _b in source.iter_calls(name):
            if source.is_assigned(pos):
                continue
            emitter.emit(meta, source.line_of(pos),
                         f"呼び出し: {source.receiver_chain(pos)}.{name.rstrip('(')}() の結果が捨てられています")


# ---------------------------------------------------------------------------
@rule(
    "DUP003",
    Category.DUPLICATION,
    Severity.WARNING,
    "addItem() の戻り値が無視されている (満杯時のこぼれ)",
    "Inventory.addItem() は、インベントリが満杯で入らなかったアイテムを HashMap で返します。"
    "戻り値を無視すると満杯時にアイテムが静かに消えます。「もらったはずなのに手元に無い」"
    "クレームや、こぼれた分の二重扱いによる増殖トラブルの温床です。入りきらなかった分は"
    "足元にドロップする等の処理を推奨します。",
)
def dup003_additem_ignored(source: JavaSource, emitter, meta):
    for pos, _a, _b in source.iter_calls("addItem("):
        if source.is_assigned(pos):
            continue
        emitter.emit(meta, source.line_of(pos),
                     f"呼び出し: {source.receiver_chain(pos)}.addItem() の結果が捨てられています")


# ---------------------------------------------------------------------------
@rule(
    "DUP004",
    Category.DUPLICATION,
    Severity.CRITICAL,
    "死亡時にドロップが二重になる可能性",
    "PlayerDeathEvent では event.getDrops() が実際に落下するアイテム一覧です。ここを操作せずに "
    "world.dropItem() で手動落下させると、vanilla のドロップと二重に落ちて増殖します。手動ドロップする"
    "なら先に event.getDrops().clear() を呼んでください。また setKeepInventory(true) 中に getDrops() への"
    "追加は「インベントリに残ったまま更に落ちる」二重化になります。",
)
def dup004_death_double_drop(source: JavaSource, emitter, meta):
    for method in source.event_handlers("PlayerDeathEvent"):
        body_text = _body(source, method)
        drops_cleared = re.search(r"getDrops\s*\(\s*\)\s*\.\s*clear\s*\(", body_text)
        keep_true = re.search(r"setKeepInventory\s*\(\s*true\s*\)", body_text)
        for name in ("dropItem(", "dropItemNaturally("):
            for pos, _a, _b in source.iter_calls(name, method.span):
                if not drops_cleared:
                    emitter.emit(meta, source.line_of(pos),
                                 f"PlayerDeathEvent 内で {name.rstrip('(')}() を呼んでいますが getDrops().clear() がありません")
        if keep_true and re.search(r"getDrops\s*\(\s*\)\s*\.\s*add", body_text):
            emitter.emit(meta, source.line_of(method.header_pos),
                         "setKeepInventory(true) 中に getDrops() へ追加するとアイテムが二重になります")


# ---------------------------------------------------------------------------
@rule(
    "DUP005",
    Category.DUPLICATION,
    Severity.CRITICAL,
    "ドロップイベントで報酬付与時にキャンセルしていない",
    "PlayerDropItemEvent 内で addItem() 等の報酬付与を行う場合、event.setCancelled(true) しないと"
    "ドロップされたアイテムもそのまま残るため増殖します。報酬を渡すならイベントをキャンセルするか、"
    "event.getItemDrop().remove() で落下物を消してください。",
)
def dup005_drop_reward_no_cancel(source: JavaSource, emitter, meta):
    for method in source.event_handlers("PlayerDropItemEvent"):
        body_text = _body(source, method)
        if "setCancelled" in body_text:
            continue
        if re.search(r"getItemDrop\s*\(\s*\)\s*\.\s*remove\s*\(", body_text):
            continue
        hit = None
        for name in ("addItem(", "setItem(", "dropItem("):
            for pos, _a, _b in source.iter_calls(name, method.span):
                hit = (pos, name)
                break
            if hit:
                break
        if hit:
            pos, name = hit
            emitter.emit(meta, source.line_of(pos),
                         f"{method.name} 内で {name.rstrip('(')}() を呼んでいますが setCancelled(true) がありません")


# ---------------------------------------------------------------------------
@rule(
    "DUP006",
    Category.DUPLICATION,
    Severity.CRITICAL,
    "クリック対象アイテムを消さずに複製して渡している",
    "event.getCurrentItem() / getCursor() の ItemStack を addItem() 等で別枠に渡すと、原本スロットに"
    "アイテムが残ったまま複製が発生します (増殖バグの定石)。渡す場合は event.setCurrentItem(null) で"
    "原本を除去するか、setAmount(0) で消してください。",
)
def dup006_give_current_item(source: JavaSource, emitter, meta):
    for method in source.event_handlers("InventoryClickEvent", "InventoryDragEvent",
                                        "InventoryCreativeEvent"):
        body_text = _body(source, method)
        cleared = bool(re.search(r"setCurrentItem\s*\(\s*null", body_text)) \
            or bool(re.search(r"setAmount\s*\(\s*0\s*\)", body_text))
        if cleared:
            continue
        hit = None
        for name in ("addItem(", "setItem("):
            for pos, a, b in source.iter_calls(name, method.span):
                args = source.masked[a:b]
                if "getCurrentItem(" in args or "getCursor(" in args:
                    hit = (pos, name)
                    break
            if hit:
                break
        if hit:
            pos, name = hit
            emitter.emit(meta, source.line_of(pos),
                         f"{name.rstrip('(')}() の引数に getCurrentItem()/getCursor() を直接渡しています")


# ---------------------------------------------------------------------------
@rule(
    "DUP007",
    Category.DUPLICATION,
    Severity.INFO,
    "クリックは防御しているがドラッグ操作の考慮がない",
    "InventoryClickEvent をキャンセルして GUI を守っていても、InventoryDragEvent は別イベントのため"
    "素通しになります。ドラッグでアイテムを入れられると意図しない搬入・増殖の原因になります。"
    "同一リスナーで InventoryDragEvent もキャンセル/検証してください。",
)
def dup007_no_drag_handler(source: JavaSource, emitter, meta):
    click_handlers = source.event_handlers("InventoryClickEvent")
    if not click_handlers or source.event_handlers("InventoryDragEvent"):
        return
    if not re.search(r"createInventory\s*\(", source.masked):
        return   # 自作 GUI を扱うクラスのみ
    m = click_handlers[0]
    emitter.emit(meta, source.line_of(m.header_pos),
                 f"{m.class_name} は InventoryClickEvent を処理しますが InventoryDragEvent の処理がありません")
