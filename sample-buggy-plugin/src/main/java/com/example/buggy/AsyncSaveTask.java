package com.example.buggy;

import org.bukkit.Bukkit;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.player.PlayerJoinEvent;
import org.bukkit.plugin.Plugin;

/**
 * デバッグ検証用: 非同期タスク。
 * 非同期タスク内での Bukkit API 呼び出しと、メインスレッドの阻塞を仕込んである。
 */
public class AsyncSaveTask implements Listener {

    private final Plugin plugin;

    public AsyncSaveTask(Plugin plugin) {
        this.plugin = plugin;
    }

    @EventHandler
    public void onJoin(PlayerJoinEvent event) {
        Player player = event.getPlayer();

        // THR002: 非同期タスク内でテレポート (メインスレッド専用)
        Bukkit.getScheduler().runTaskAsynchronously(plugin, () -> {
            player.teleport(player.getWorld().getSpawnLocation());
        });

        // THR003: メインスレッドでの Thread.sleep → サーバーフリーズ
        try {
            Thread.sleep(3000);
        } catch (InterruptedException e) {
            // EXC001: 空の catch
        }

        // THR004: 抜け道のない無限ループ
        while (true) {
            Bukkit.broadcastMessage("welcome!");
        }
    }
}
