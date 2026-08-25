package com.example.buggy;

import org.bukkit.Bukkit;
import org.bukkit.Material;
import org.bukkit.command.Command;
import org.bukkit.command.CommandExecutor;
import org.bukkit.command.CommandSender;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.entity.PlayerDeathEvent;
import org.bukkit.event.inventory.InventoryClickEvent;
import org.bukkit.event.inventory.InventoryDragEvent;
import org.bukkit.event.player.AsyncPlayerChatEvent;
import org.bukkit.event.player.PlayerDropItemEvent;
import org.bukkit.event.player.PlayerMoveEvent;
import org.bukkit.event.player.PlayerQuitEvent;
import org.bukkit.inventory.ItemStack;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

/**
 * デバッグ検証用: 「正しい実装」の見本。
 * ここで検知されてしまうのは誤検知 (false positive) なので要調整。
 */
public class GoodListener implements CommandExecutor, Listener {

    private final Map<UUID, Double> balances = new HashMap<>();

    @Override
    public boolean onCommand(CommandSender sender, Command command, String label, String[] args) {
        // 正: 送り主の種別チェック
        if (!(sender instanceof Player)) {
            sender.sendMessage("ゲーム内から実行してください");
            return true;
        }
        Player player = (Player) sender;

        // 正: 引数長チェック
        if (args.length < 2) {
            player.sendMessage("/good <player> <amount>");
            return true;
        }

        // 正: パースは try-catch
        int amount;
        try {
            amount = Integer.parseInt(args[1]);
        } catch (NumberFormatException e) {
            player.sendMessage("数量は数値で指定してください");
            return true;
        }

        // 正: null チェック
        Player target = Bukkit.getPlayer(args[0]);
        if (target == null) {
            player.sendMessage("そのプレイヤーはオフラインです");
            return true;
        }

        // 正: removeItem の戻り値を確認
        var leftover = player.getInventory().removeItem(new ItemStack(Material.DIAMOND, amount));
        if (!leftover.isEmpty()) {
            player.sendMessage("ダイヤが足りません");
            return true;
        }

        // 正: addItem のこぼれはドロップで救済
        var overflow = target.getInventory().addItem(new ItemStack(Material.EMERALD, amount));
        if (!overflow.isEmpty()) {
            overflow.values().forEach(item -> target.getWorld().dropItemNaturally(target.getLocation(), item));
        }
        return true;
    }

    @EventHandler
    public void onClick(InventoryClickEvent event) {
        // 正: クリックはキャンセルし、操作は次ティックに遅らせる
        event.setCancelled(true);
        Bukkit.getScheduler().runTask(Bukkit.getPluginManager().getPlugin("Sample"), () -> {
            event.getWhoClicked().openInventory(event.getInventory());
        });
    }

    @EventHandler
    public void onDrag(InventoryDragEvent event) {
        // 正: ドラッグも防御
        event.setCancelled(true);
    }

    @EventHandler
    public void onDrop(PlayerDropItemEvent event) {
        // 正: 報酬を渡すならキャンセルし、こぼれも救済する
        if (event.getItemDrop().getItemStack().getType() == Material.DIAMOND) {
            event.setCancelled(true);
            var overflow = event.getPlayer().getInventory().addItem(new ItemStack(Material.EMERALD));
            if (!overflow.isEmpty()) {
                overflow.values().forEach(item ->
                        event.getPlayer().getWorld().dropItemNaturally(event.getPlayer().getLocation(), item));
            }
        }
    }

    @EventHandler
    public void onDeath(PlayerDeathEvent event) {
        // 正: drops をクリアしてから独自ドロップ
        event.getDrops().clear();
        event.getDrops().add(new ItemStack(Material.GOLDEN_APPLE));
    }

    @EventHandler
    public void onQuit(PlayerQuitEvent event) {
        // 正: 退出時に解放
        balances.remove(event.getPlayer().getUniqueId());
    }

    @EventHandler
    public void onMove(PlayerMoveEvent event) {
        // 正: ブロック変更時のみ処理
        if (!event.getFrom().getBlock().equals(event.getTo().getBlock())) {
            event.getPlayer().sendMessage("ブロックをまたぎました");
        }
    }

    @EventHandler
    public void onChat(AsyncPlayerChatEvent event) {
        // 正: メインスレッド API は runTask 経由、こぼれも救済
        if ("cookie".equals(event.getMessage())) {
            Bukkit.getScheduler().runTask(Bukkit.getPluginManager().getPlugin("Sample"), () -> {
                var overflow = event.getPlayer().getInventory().addItem(new ItemStack(Material.COOKIE));
                overflow.values().forEach(item ->
                        event.getPlayer().getWorld().dropItemNaturally(event.getPlayer().getLocation(), item));
            });
        }
    }
}
