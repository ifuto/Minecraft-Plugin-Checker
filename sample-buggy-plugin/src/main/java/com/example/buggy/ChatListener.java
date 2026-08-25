package com.example.buggy;

import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.player.AsyncPlayerChatEvent;
import org.bukkit.inventory.ItemStack;
import org.bukkit.Material;

/**
 * デバッグ検証用: チャットイベント。
 * 非同期イベント内でのメインスレッド専用 API 呼び出しを仕込んである。
 */
public class ChatListener implements Listener {

    @EventHandler
    public void onChat(AsyncPlayerChatEvent event) {
        Player player = event.getPlayer();

        // OTH001: ロガーではなく標準出力
        System.out.println("chat: " + event.getMessage());

        if (event.getMessage().equals(" present")) {
            // THR001: 非同期イベント内でインベントリ操作 → IllegalStateException / 増殖の温床
            player.getInventory().addItem(new ItemStack(Material.COOKIE));
        }
    }
}
