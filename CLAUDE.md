# debix-hat

FSAE 車両用の HAT を 2 種類作る: DEBIX Infinity (i.MX8MP) 版と Raspberry Pi 5 版。CAN ×2、GNSS (ZED-X20P)、ADC モジュール、スイッチ入力 19 本、RTC (DEBIX 版のみ)。回路図も基板もスクリプトで生成する。

一般的な PCB の知識と手順は個人用 skill `pcb-design` (`~/.claude/skills/pcb-design/`) にある。このファイルはこのリポジトリ固有の決まり。

## 構成

| 場所 | 中身 |
|---|---|
| `common/` | 両版で共通のシート (電源 3.3V、CAN、GNSS、ADC、スイッチ入力、RTC、メインコネクタ) |
| `debix/`、`rpi5/` | 最上位の回路図と基板。`<名前>.fixed.txt` は固定した線・ビアの UUID |
| `lib/` | `hat.kicad_sym`・`hat_modules.kicad_sym` (生成物)、`hat.pretty/` (自作フットプリント)、`3d/` |
| `tools/` | 生成・配線・検証のスクリプト (下の表) |
| `docs/` | `spec.md` (仕様と決めたことの理由)、`parts.md` (部品とライブラリの対応)、`pinmap-*.md`、`mechanical.md` |
| `mech/` | DEBIX と Pi 5 の 3D データから取った座標 |
| `out/` | 生成した図や DRC の結果 (git に入れない) |
| `v2/` | DEBIX 版をブロックごとの進め方で作り直した別の設計 (道具も別。`v2/README.md`)。`debix/` と `tools/` とは独立。回路はほぼ同じで、違いは 11 個: ADC はモジュールをやめて ADS8688A を直接載せた (2026-11-23)。LVDS のヘッダ J10 の 1〜18 番を貫通させるソケット J5 を足した。SPI の直列抵抗 R1〜R4 をアレイ RN1 にした。SBC のピンに保護の直列 1 kΩ を足した (R5〜R9、R302・R402。CAN の RXD の 1 kΩ には 2026-11-29 に並列の 220 pF)。ZED の RESET にプルアップ R518 を足した (4 つとも 2026-11-26)。外へ出す線の 12 V 対策を入れた (外部用 3.3 V はトラッキング LDO TLE4250-2G、UART2 の TXD に直列 1 kΩ。2026-11-27。センサ用 5 V は理想ダイオード LM74700 + AO3404A。2026-11-28)。メインコネクタを JST PUD の 40 ピン (B40B-PUDSS) に替え、12 V の入力は別の 2 ピン (JST XA)、GNSS の UART2 と予備の GPIO3_IO20 はテストパッドだけにした (2026-11-29。ピンの並びは `v2/README.md`)。USB-C を南の辺の横向き (USB4105) に替え、その先に USB ハブ CH334P を置いて、ZED の USB と、コンソール 2 本の UART 変換 CH342F を 1 つの口にまとめた (2026-12-03。デバッグ UART のピンヘッダ J3 は無くした)。取付穴 4 つを GND のパッド付きにした (2026-12-16)。ADC の ch0 に 47 kΩ のプルダウン、ch1 にセンサ用 5 V への 47 kΩ のプルアップを足した (APPS 用。2026-12-16)。CAN2 のバスと 12 V を別の 4 ピン (JST PH、面実装。J903) にも出した (外に足す CAN のノード用。2026-12-20) |

要件の出どころ (ほかのリポジトリ) は `docs/spec.md` の 7 章。

## 生成の流れ

```sh
python3 tools/gen_symbols.py                 # lib/*.kicad_sym (ピン表を変えたときだけ)
python3 tools/build_schematics.py [debix]    # 回路図。最後に ERC とピンの照合
python3 tools/check_netlist.py debix         # 仕様の接続表との照合
python3 tools/sync_board.py debix/debix-hat.kicad_sch debix/debix-hat.kicad_pcb
python3 tools/build_board.py debix           # 外形・層・ルール・配置 (表が正)
python3 tools/route_board.py debix           # 配線をやり直す (固定配線 → 経路探索 → Freerouting → 仕上げ)
python3 tools/route_board.py debix --report  # DRC (エラー)・回路図との食い違い・未接続
```

- `build_board.py` は今ある `.kicad_pcb` を読む (ネットリストは読まない)。回路図を変えたら、先に `sync_board.py`。
- `route_board.py` は基板ファイルを上書きする。試すときはリポジトリのコピー (scratchpad など) で。
- 部分的な手直し: `--gloss` (今の配線に仕上げだけ)、`--finish` (今の配線を残して足りない所だけ)、`--no-autoroute` (固定配線までで止める。表が全部引けるかの確認に使う)。

## 確認

- 回路図: `build_schematics.py --check` で ERC 0 とピンの照合 0。`check_netlist.py debix` / `rpi5` で 0。
- 基板: `route_board.py debix --report` で DRC エラー 0、未接続 0、食い違い 0。`kicad-cli pcb drc --severity-all` では部品の属性の食い違いの警告が多数出る (既知)。合否はエラーの数で見る。
- 白紙から作り直せるか: コピーで `sync_board` → `build_board` → `route_board --no-autoroute` を流し、固定配線が全部引けて (failed が空)、自動配線に残る接続が変更前と同じか少ないこと。
- 数字の比較: `python3 tools/board_metrics.py out/old.kicad_pcb debix/debix-hat.kicad_pcb` (ビア、長さ、折れ返し、モジュール下、内層 2 と裏面の重なり、GND のビアが近くに無い信号ビア)。修正前は `git show HEAD~1:debix/debix-hat.kicad_pcb > out/old.kicad_pcb`。
- 製造先の下限: `python3 tools/dfm_drc.py debix/debix-hat.kicad_pcb` (JLCPCB・PCBGOGO の値をルールにした DRC。今は `dfm_via_ring_gogo` と `dfm_track_4mil` が出る。理由は `docs/spec.md` 4.5 節)。

## 図

- 層ごとの図: `python3 tools/render.py <pcb> <出力先> x0 y0 x1 y1 --scale 70 --highlight 'NET=札,...' --label-refs '正規表現' --label-size 0.42`。範囲は 4 つの別の引数で (zsh は変数の中の空白で分割しない)。google-chrome (ヘッドレス) を使う。
- 修正前後の比較: `python3 tools/compare_boards.py <spec.json> out/<名前>.png` (書式は docstring)。
- 強調は層の色のまま、実際の線幅 +0.1 mm 以下。太い印で下や脇の線を隠さない。
- 全体の 3D: `kicad-cli pcb render debix/debix-hat.kicad_pcb -o out/top.png --side top -w 2000 -h 1700 --quality high --floor`。

## 決まり

- `lib/*.kicad_sym` は手で編集しない。`tools/gen_symbols.py` の `PARTS` (標準の記号の写しは `COPIES`) を直して再生成する。
- `build_schematics.py` はシートを毎回作り直す (UUID も変わるので差分が大きいのは正常)。回路図の部品番号はシートごとに百の位 (電源 1xx … RTC 8xx、メインコネクタ 9xx、Pi 5 の CAN コントローラ 10xx)。基板は部品番号で対応づけるので、既存の番号は変えない。
- 回路図は IC のまわりを線で結び、ラベルはシートの中で離れた所とシートをまたぐ信号だけ。
- 配置は `build_board.py` の `ANCHORS`、配線は `route_board.py` の表 (`debix_routes`、`debix_late_routes` など) が正。基板ファイルを手で直したら、その内容を表に戻す。
- 配線は経由点を決めて表に書く。Freerouting に任せるのは、表とスクリプトのルータで引けなかった残りだけ。配置を動かして通り道を作るのはかまわない。
- 座標は基板座標 (部品面から見て左下が原点、mm)。KiCad 上の座標とは `x_kicad = x + 100`、`y_kicad = 106 − y`。
- ビアは 0.5 / 0.25 mm、間隔 0.15 mm、信号 0.15 mm。同じネットのパッドとも 0.1 mm 空ける (`copper.via_ok`)。信号のビアの 1 mm 以内に GND のビア。
- 部品・仕様を変えたら `docs/spec.md` (決めた理由も) と `docs/parts.md` を直す。日付を書く。
- Pi 5 版は別のリポジトリ `~/Projects/kart/rpi5-vehicle-io-hat` で、`v2/` の進め方で作り直している (2026-11-26 から)。ここの `rpi5/` は 10 月の基板のまま残してあり、DEBIX 版の最近の変更を反映していない。両方に関わる変更では、Pi 5 版 (新しいリポジトリ) をどうするかを報告に書く。

## コミット

- 区切りのいい所でコミットしてよい (都度聞かない)。push は聞いてから。
- `lvds-adapter/` と `rpi5/rpi5-hat.kicad_dru` はコミットに入れない (`git add -A` を使わない)。
