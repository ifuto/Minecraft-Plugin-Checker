package com.example.buggy;

import org.bukkit.Material;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.player.PlayerDropItemEvent;
import org.bukkit.inventory.ItemStack;

/**
 * デバッグ検証用: 捨てたら報酬。
 * キャンセル忘れによる増殖を仕込んである。
 */
public class DropRewardListener implements Listener {

    @EventHandler
    public void onDrop(PlayerDropItemEvent event) {
        Player player = event.getPlayer();
        if (event.getItemDrop().getItemStack().getType() == Material.DIAMOND) {
            // DUP005: イベントをキャンセルしないので投げたダイヤも残ったまま増殖
            player.getInventory().addItem(new ItemStack(Material.EMERALD, 2));
        }
    }
}
