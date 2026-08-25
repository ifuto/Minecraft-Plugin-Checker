# Minecraft Plugin Checker

Minecraft (Bukkit / Spigot / Paper) プラグインの **Java ソースコードを多角的に静的解析**し、
増殖バグ・例外処理の漏れ・予期しない動作などの「実機で再現する前に直したいバグ」を検出する CLI ツールです。

Python 製・**依存ライブラリゼロ** (標準ライブラリのみ) なので、Java プラグインのソースがある場所ならどこでも
すぐ実行できます。

```
$ ./mcchecker /path/to/your-plugin
==================================================================
 Minecraft Plugin Checker 1.0.0
 対象          : /path/to/your-plugin
 Java ファイル : 9 件  (plugin.yml 検出: SampleBuggyPlugin)
==================================================================

 検知合計 42 件  (致命的 9 / 警告 22 / 提案 11)   リスクスコア 189

■ 増殖バグ (12 件)
----------------------------------------------------------------
  [致命的] DUP002  DupeShopCommand.java:43
    removeItem() の戻り値が無視されている
    呼び出し: player.getInventory().removeItem() の結果が捨てられています
    ─┬─
        41 |
        42 |             // DUP002: removeItem の戻り値 (削除しきれなかった分) を無視 → 実質無償
      > 43 |             player.getInventory().removeItem(cost);
    ─┴─
    ヒント: Inventory.removeItem() は「削除できなかったアイテムと個数」を HashMap で返します。…
```

## 検出できること (多角的な観点)

| 観点 | 例 |
|---|---|
| 🔁 **増殖 (Dupe) バグ** | `removeItem()` の戻り値無視による実質無償購入、クリックイベントでの直接インベントリ操作、死亡時の二重ドロップ、`getCurrentItem()` の複製渡し、ドロップイベントのキャンセル漏れ |
| 💥 **例外処理** | 空の catch、`parseInt` の try-catch 忘れ、`getPlayer()` の null チェック不足、`args[0]` の長さチェック不足、コンソール実行時の `(Player) sender` キャスト |
| ⚠️ **予期しない動作** | 非同期イベント/タスクからのメインスレッド専用 API 呼び出し、メインスレッドでの `Thread.sleep`、抜け道のない `while(true)`、文字列の `==` 比較、`if (x = true)`、if 直後の `;` |
| 🧠 **メモリリーク** | static コレクションへの Player 残留、キャンセル不能な繰り返しタスク、閉じられないストリーム |
| 🐌 **パフォーマンス** | `PlayerMoveEvent` のブロック変更チェック不足 |
| 🕰 **非推奨 API** | `getItemInHand()` などの deprecated API、NMS / CraftBukkit 内部 API の import |

## セットアップ

要件: **Python 3.9 以上** (依存パッケージなし)

```bash
git clone https://github.com/ifuto/Minecraft-Plugin-Checker.git
cd Minecraft-Plugin-Checker

# 任意: パスを通す
export PATH="$PWD:$PATH"
```

## 使い方

**プラグインのソースコードがある場所で実行するだけ**です。

```bash
# カレントディレクトリのソースを解析
./mcchecker .

# 特定のプラグインプロジェクトを解析
./mcchecker ~/MyPlugin/src

# python -m でも実行可 (リポジリ直下で)
python3 -m checker ~/MyPlugin

# 全ルールの一覧を表示
./mcchecker --list-rules
```

### オプション

| オプション | 説明 |
|---|---|
| `path` | 解析対象ディレクトリ / `.java` ファイル (既定: `.`) |
| `--severity {critical,warning,info,all}` | 表示する最低重大度 (既定: `all`) |
| `--category a,b,...` | カテゴリ絞り込み (`duplication,exception,threading,memory,logic,performance,deprecated,other`) |
| `--exclude GLOB` | 除外パターン (複数回可。`target/`, `build/`, `.git/` 等は既定で除外) |
| `--json FILE` | JSON レポートを書き出し (`-` で標準出力。CI 連携向け) |
| `--md FILE` | Markdown レポートを書き出し |
| `--quiet` | 詳細 (スニペット/ヒント) を省いた一覧表示 |
| `--no-color` | ANSI カラー無効化 |
| `--list-rules` | ルールカタログを表示 |
| `--version` | バージョン表示 |

### 終了コード (CI 向け)

| コード | 意味 |
|---|---|
| `0` | 検知なし (または解析対象が空) |
| `1` | 検知あり |
| `2` | 使用法エラー (パスが存在しない等) |

GitHub Actions 例:

```yaml
- name: Plugin check
  run: |
    git clone https://github.com/ifuto/Minecraft-Plugin-Checker.git ../checker
    ../checker/mcchecker ./src --severity warning --md report.md || exit 1
```

## ルールカタログ (30 ルール)

### 増殖バグ (duplication)

| ID | 重大度 | 検出内容 |
|---|---|---|
| DUP001 | 警告〜致命的 | `InventoryClickEvent` 内での直接インベントリ操作 (キャンセル+次ティック実行が定石。キャンセルなしなら致命的) |
| DUP002 | 致命的 | `removeItem()` の戻り値無視 → 支払い不足のまま報酬が出る実質無償バグ |
| DUP003 | 警告 | `addItem()` の戻り値無視 → 満杯時にアイテムが静かに消える |
| DUP004 | 致命的 | `PlayerDeathEvent` で `getDrops().clear()` なしの `dropItem()` / `setKeepInventory(true)` 中の drops 追加 → 二重ドロップ |
| DUP005 | 致命的 | `PlayerDropItemEvent` で報酬付与時に `setCancelled(true)` 忘れ |
| DUP006 | 致命的 | `getCurrentItem()` / `getCursor()` を原本スロットに残したまま `addItem()` 等で複製 |
| DUP007 | 提案 | クリックは防御しているが `InventoryDragEvent` (ドラッグ) が未対応 |

### 例外処理 (exception)

| ID | 重大度 | 検出内容 |
|---|---|---|
| EXC001 | 警告 | 空の catch ブロック (例外の握り潰し) |
| EXC002 | 提案 | `printStackTrace()` によるログ出力 (logger を使うべき) |
| EXC003 | 警告 | `Integer.parseInt` 等が try-catch なしで呼ばれている |
| EXC004 | 警告 | `Bukkit.getPlayer()` の結果が null チェックされずに使用される |
| EXC005 | 警告 | `onCommand` で `args.length` チェックなしの `args[n]` アクセス |
| EXC006 | 警告 | `sender` の `instanceof` チェックなしの `(Player)` キャスト (コンソール実行で落ちる) |
| EXC007 | 警告 | `split()` 結果の長さチェックなしの添字アクセス |
| EXC008 | 提案 | `catch (Exception)` / `catch (Throwable)` など広すぎる捕捉 |
| EXC009 | 警告 | `FileInputStream` 等が try-with-resources/close なしで使用される |

### 非同期/スレッド (threading)

| ID | 重大度 | 検出内容 |
|---|---|---|
| THR001 | 致命的 | `AsyncPlayerChatEvent` 等の非同期イベント内でメインスレッド専用 API 呼び出し |
| THR002 | 致命的 | `runTaskAsynchronously` 内でメインスレッド専用 API 呼び出し |
| THR003 | 警告 | メインスレッドでの `Thread.sleep()` (サーバー全体がフリーズ) |
| THR004 | 警告 | break/return/throw のない `while(true)` / `for(;;)` |

### メモリリーク (memory)

| ID | 重大度 | 検出内容 |
|---|---|---|
| MEM001 | 警告 | static コレクションに Player/UUID を保持し `PlayerQuitEvent` で解放していない |
| MEM002 | 提案 | `runTaskTimer` 等のタスクを保持せずキャンセル不能に登録 (reload で多重化) |

### ロジック不具合 (logic)

| ID | 重大度 | 検出内容 |
|---|---|---|
| LOG001 | 警告 | 文字列を `==` / `!=` で比較 |
| LOG002 | 提案 | 変数側が左の `.equals("定数")` (定数を左にすると NPE 安全) |
| LOG003 | 警告 | `if (...)` 等の直後の誤ったセミコロン (空文) |
| LOG004 | 警告 | 条件式が代入になっている (`if (ok = true)`) |

### パフォーマンス / 非推奨 API / その他

| ID | 重大度 | 検出内容 |
|---|---|---|
| PRF001 | 提案 | `PlayerMoveEvent` ハンドラにブロック変更チェックがない |
| DEP001 | 提案 | `getItemInHand()` などの非推奨 API |
| DEP002 | 警告 | NMS (`net.minecraft.server.*`) / CraftBukkit 内部 API の import |
| OTH001 | 提案 | `System.out.println` による出力 (logger を使うべき) |

## サンプルバグプラグイン (同梱)

`sample-buggy-plugin/` に意図的にバグを仕込んだプラグインがあり、ツールの動作確認に使えます。

```bash
./mcchecker sample-buggy-plugin
```

| ファイル | 仕込んであるバグ |
|---|---|
| `DupeShopCommand.java` | removeItem/addItem 戻り値無視、args・parseInt・getPlayer の例外処理漏れ |
| `GuiListener.java` | クリックイベント直接操作、currentItem 複製、`==` 文字列比較、ドラッグ未対応 |
| `DeathDropListener.java` | 死亡時二重ドロップ |
| `DropRewardListener.java` | ドロップ報酬のキャンセル漏れ |
| `ChatListener.java` | 非同期イベント内でのインベントリ操作 |
| `AsyncSaveTask.java` | 非同期タスクでのテレポート、Thread.sleep、無限ループ、空 catch |
| `PlayerCache.java` | static Player キャッシュ、多重タスク、非推奨 API、NMS import |
| `WarpCommand.java` | split 添字、`if (x = true)`、`if (x);`、リソースリーク |
| `GoodListener.java` | **正しい実装の見本** (ここで検知される場合は誤検知) |

## 仕組み

1. `.java` ファイルを読み込み、コメント・文字列リテラルの中身を (位置を保ったまま) 空白化
2. 正規表現 + 括弧/ブレース照合による軽量解析でクラス・メソッド・`@EventHandler`・try 範囲・
   スケジューラ (同期/非同期) ラムダ範囲を抽出
3. 30 個のルールが各観点からパターン照合し、重大度つきで検知
4. ターミナル (カラー) / JSON / Markdown でレポート出力

完全な Java コンパイラではなくヒューリスティック解析のため、**誤検知・検知漏れはあり得ます**
(静的解析の限界)。検知結果は「要注意箇所の洗い出し」として扱い、修正判断は人が行ってください。

## 開発

```bash
# テスト (21 件: 全ルールの発火と GoodListener の誤検知ゼロを検証)
python3 -m unittest discover -s tests -v
```

ルールの追加は `checker/rules/` にカテゴリ別モジュールから `@rule` デコレータで登録するだけです。

## ライセンス

MIT
