package com.example.buggy;

import org.bukkit.Location;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.entity.PlayerDeathEvent;
import org.bukkit.inventory.ItemStack;

/**
 * デバッグ検証用: 死亡時ドロップ。
 * 二重ドロップによる増殖を仕込んである。
 */
public class DeathDropListener implements Listener {

    @EventHandler
    public void onDeath(PlayerDeathEvent event) {
        Player player = event.getEntity();
        Location loc = player.getLocation();

        // DUP004: getDrops() をクリアせずに手動ドロップ → vanilla ドロップと二重化
        player.getWorld().dropItemNaturally(loc, new ItemStack(org.bukkit.Material.GOLDEN_APPLE));

        // 入賞アイテムも落とす
        for (ItemStack item : event.getDrops()) {
            player.getWorld().dropItem(loc, item);
        }
    }
}
