package com.example.buggy;

import org.bukkit.Bukkit;
import org.bukkit.Material;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.inventory.InventoryClickEvent;
import org.bukkit.inventory.Inventory;
import org.bukkit.inventory.ItemStack;

/**
 * デバッグ検証用: 自作 GUI のリスナー。
 * クリックイベントでの直接操作による増殖バグを仕込んである。
 */
public class GuiListener implements Listener {

    private Inventory menu;

    public void openMenu(Player player) {
        menu = Bukkit.createInventory(player, 27, "報酬メニュー");
        menu.setItem(13, new ItemStack(Material.DIAMOND));
        player.openInventory(menu);
    }

    @EventHandler
    public void onClick(InventoryClickEvent event) {
        // DUP001: キャンセルせずにインベントリを直接操作
        Player player = (Player) event.getWhoClicked();

        if (event.getCurrentItem() == null) {
            return;
        }

        if (event.getCurrentItem().getType() == Material.DIAMOND) {
            // LOG001: 文字列を == で比較
            if (player.getDisplayName() == "VIP") {
                // DUP006: 原本スロットを消さずに複製して渡す
                player.getInventory().addItem(event.getCurrentItem());
            }
            // DUP001: 直接 setItem で内容を書き換え
            event.getInventory().setItem(event.getSlot(), new ItemStack(Material.AIR));
        }
        // DUP007: InventoryDragEvent のハンドラがない
    }
}
