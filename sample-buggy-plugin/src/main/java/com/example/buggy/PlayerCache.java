package com.example.buggy;

import java.util.HashMap;
import java.util.UUID;
import net.minecraft.server.v1_20_R1.EntityPlayer;
import org.bukkit.Bukkit;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.player.PlayerJoinEvent;
import org.bukkit.plugin.Plugin;

/**
 * デバッグ検証用: プレイヤーキャッシュ。
 * メモリリーク・非推奨 API・例外握り潰しを仕込んである。
 */
public class PlayerCache implements Listener {

    // MEM001: static コレクションに Player を保持し、退出時に解放しない
    private static final HashMap<UUID, Player> CACHE = new HashMap<>();

    private final Plugin plugin;

    public PlayerCache(Plugin plugin) {
        this.plugin = plugin;
    }

    @EventHandler
    public void onJoin(PlayerJoinEvent event) {
        Player player = event.getPlayer();
        CACHE.put(player.getUniqueId(), player);

        // MEM002: タスクを保持せずに繰り返し登録 (reload で多重化)
        Bukkit.getScheduler().runTaskTimer(plugin, () -> {
            CACHE.get(player.getUniqueId()).sendMessage("tick!");
        }, 20L, 20L);
    }

    public void saveAll() {
        try {
            for (Player p : CACHE.values()) {
                // DEP001: 非推奨 API
                plugin.getLogger().info("save: " + p.getInventory().getItemInHand());
            }
        } catch (Exception e) {
            // EXC008: 広すぎる catch
            // EXC002: printStackTrace
            e.printStackTrace();
        }
    }
}
