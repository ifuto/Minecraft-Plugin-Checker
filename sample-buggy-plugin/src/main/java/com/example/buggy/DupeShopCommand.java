package com.example.buggy;

import org.bukkit.Bukkit;
import org.bukkit.Material;
import org.bukkit.command.Command;
import org.bukkit.command.CommandExecutor;
import org.bukkit.command.CommandSender;
import org.bukkit.entity.Player;
import org.bukkit.inventory.ItemStack;
import org.bukkit.plugin.java.JavaPlugin;

/**
 * デバッグ検証用: ショップコマンド。
 * 意図的に増殖バグと例外処理の問題を仕込んである。
 */
public class DupeShopCommand implements CommandExecutor {

    private final JavaPlugin plugin;

    public DupeShopCommand(JavaPlugin plugin) {
        this.plugin = plugin;
    }

    @Override
    public boolean onCommand(CommandSender sender, Command command, String label, String[] args) {
        // EXC006: コンソール実行を考慮せずにキャスト
        Player player = (Player) sender;

        // EXC005: args.length を確認せず args[0] にアクセス
        String sub = args[0];

        if (sub.equals("buy")) {
            // EXC003: parseInt が try-catch されていない
            int amount = Integer.parseInt(args[1]);

            // EXC004: 取得結果の null チェックなし
            Player target = Bukkit.getPlayer(args[2]);

            ItemStack cost = new ItemStack(Material.DIAMOND, amount * 3);
            ItemStack reward = new ItemStack(Material.EMERALD, amount);

            // DUP002: removeItem の戻り値 (削除しきれなかった分) を無視 → 実質無償
            player.getInventory().removeItem(cost);

            // DUP003: addItem の戻り値 (入りきらなかった分) を無視 → 満杯時に消失
            target.getInventory().addItem(reward);

            target.sendMessage("購入が完了しました");
        }
        return true;
    }
}
