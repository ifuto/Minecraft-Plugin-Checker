package com.example.buggy;

import java.io.FileInputStream;
import java.io.IOException;
import org.bukkit.Location;
import org.bukkit.command.Command;
import org.bukkit.command.CommandExecutor;
import org.bukkit.command.CommandSender;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.player.PlayerMoveEvent;

/**
 * デバッグ検証用: ワープコマンド。
 * ロジックバグ・リソースリークを仕込んである。
 */
public class WarpCommand implements CommandExecutor, Listener {

    @Override
    public boolean onCommand(CommandSender sender, Command command, String label, String[] args) {
        if (args.length < 1) {
            sender.sendMessage("/warp <x,y,z>");
            return true;
        }

        // EXC007: split 結果の長さチェックなし
        String[] pos = args[0].split(",");
        double x = Double.parseDouble(pos[0]);
        double y = Double.parseDouble(pos[1]);
        double z = Double.parseDouble(pos[2]);

        Player player = (Player) sender;

        // LOG004: 条件式が代入になっている
        boolean ok = false;
        if (ok = true) {
            player.teleport(new Location(player.getWorld(), x, y, z));
        }

        // LOG003: if の直後の誤ったセミコロン
        if (x < 0);
        {
            player.sendMessage("負の座標にワープしました");
        }

        // EXC009: ストリームを閉じていない
        try {
            FileInputStream in = new FileInputStream("warps.bin");
            in.read();
        } catch (IOException e) {
            e.printStackTrace();
        }
        return true;
    }

    // LOG002: 変数側が左の equals
    @EventHandler
    public void onMove(PlayerMoveEvent event) {
        // PRF001: ブロック変更チェックなし
        if (event.getPlayer().getDisplayName().equals("admin")) {
            return;
        }
    }
}
