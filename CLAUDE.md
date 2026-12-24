# debix-imx8mp-vehicle-io-hat

FSAE 車両用の、DEBIX Infinity (i.MX8MP) に載せる HAT。CAN ×2、GNSS (ZED-X20P)、ADC (ADS8688A)、スイッチ入力 19 本、RTC、USB ハブとコンソールの UART 変換。4 層 65 × 56 mm。回路図も基板も、表からスクリプトで生成する。

一般的な PCB の知識と手順は個人用 skill `pcb-design` (`~/.claude/skills/pcb-design/`) にある。このファイルはこのリポジトリ固有の決まり。

## 構成

基板に関わる物は全部 `pcb/` の下にある。

| 場所 | 中身 |
|---|---|
| `pcb/hat-v1/` | **今の設計。** `blocks/` (1 ファイル = 回路図のシート 1 枚 = 基板のブロック 1 つ。回路・配置・配線の表)、`floorplan.py` (割り付けと固定の部品、設計の名前 `NAME`・`TITLE`)、`trunks.py` (ブロックのあいだの幹線)、`spec_table.py` (仕様から書いた接続表)、`fab/parts.csv` (発注型番と LCSC の番号)、`board/` (生成した回路図と基板 `hat.kicad_*`) |
| `pcb/lvds/` | LVDS の液晶をつなぐ基板。`dsub-to-lcd-v1/` (パネルの側: DE-15 オス → Riverdi の液晶の FPC。3.3 V とバックライトの電源。58 × 21 mm、2 層) と `header-to-dsub-v2/` (DEBIX の側: HAT の J5 のピンに直に挿す → 横向きの DE-15 メス。HAT の 5.0 mm 上に置く、69.8 × 30.0 mm、2 層。座標は HAT の基板座標。USB の小基板 (基板の舌を USB-A のオスにする。寸法は `usb_plug.py`) をつないだ 1 枚で発注して割る)、`header-to-dsub-v1/` (v2 の前の形: J10 のフラットケーブル → 縦向きの DE-15 メス。47.7 × 19.6 mm、2 層。作っていないが残してある)。HAT とは別の基板で、それぞれ自分の生成スクリプトを持つ (`design.py`・`gen_sch.py`・`gen_pcb.py`、`./build.sh`、確認だけなら `./build.sh --check`)。`pcb/tools/` は使わない (`header-to-dsub-v2` がシルクのロゴに `logo.py` を借りるのだけが例外)。説明はそれぞれの `README.md`。`header-to-dsub-v1`・`header-to-dsub-v2` はピンの割り当てを `dsub-to-lcd-v1/design.py` から読む |
| `box/` | 箱。`box-v1/` (今の設計。寸法の表 `params.py`、中身の組み立て `stack.py`。説明は `README.md`)、`tools/` (STEP の読み込み、図)。build123d を使う (`~/.venvs/cad`)。基板の道具 `pcb/tools/` とは別 |
| `pcb/tools/` | 生成・検証・図の道具 (設計をまたいで共通。場所の決まりは `paths.py`) |
| `pcb/lib/` | `hat.kicad_sym` (生成物)、`hat.pretty/` (自作フットプリント)、`3d/`、`logo/` (シルクに入れるロゴの画像。置く位置は `floorplan.py` の `LOGOS`) |
| `docs/` | 文書: `spec.md` (仕様と決めたことの理由)、`parts.md` (部品とライブラリの対応)、`pinmap-debix.md`、`mechanical.md`、`design-hat-v1.md` (この設計の記録)、`box-v1.md` (箱の記録) |
| `pcb/hat-v1/mech/` | DEBIX の 3D データから取った座標 |
| `out/` | 生成した図や DRC の結果 (git に入れない) |
| `local/` | 外部のレビューの結果、`3d/` に DEBIX の公式の 3D データ (git に入れない) |

- `pcb/` の下は設計ごとのディレクトリ (`<基板>-v<番号>`。LVDS の 2 枚は `pcb/lvds/` にまとめてある)。新しい版は `pcb/hat-v2/`、ほかの基板はその名前で足す。道具には環境変数 `PCB_DESIGN=hat-v2` のように渡す (既定は `hat-v1`)。
- 2026-10 に作った最初の基板と古い道具は 2026-12-21 に消した。git のタグ `before-reorg-2026-12-21` に残っている。今の設計は、2026-11-20 からそれをブロックごとの進め方で作り直した物 (経緯は `docs/design-hat-v1.md`)。
- 要件の出どころ (ほかのリポジトリ) は `docs/spec.md` の 7 章。

## 生成の流れ

```sh
python3 pcb/tools/gen_symbols.py                    # pcb/lib/hat.kicad_sym (ピン表を変えたときだけ)
python3 pcb/tools/gen_footprints.py pcb/lib/hat.pretty   # メーカーの推奨寸法の自作フットプリント (変えたときだけ)
python3 pcb/tools/gen_models.py                     # pcb/lib/3d の簡易モデル (VRML と同じ形の STEP。変えたときだけ)
python3 pcb/tools/build_sch.py                      # 回路図。ERC と照合 3 つ
python3 pcb/tools/build_pcb.py                      # 白紙から基板 (配置 → ブロックの配線 → 幹線 → GND のベタ → 仕上げ → DRC)
python3 pcb/tools/build_pcb.py --block can1         # ブロック単体の基板と DRC (out/hat-v1/blocks/)
python3 pcb/tools/fab.py                            # 製造と実装に出すデータ (out/hat-v1/fab/: ガーバーの zip、bom.csv、cpl.csv、hand.csv)。点検つき
```

- `build_sch.py` と `build_pcb.py` は生成物を上書きする。引数を確かめるだけのつもりで動かさない (`--help` でもビルドが走る)。
- 回路図も基板も毎回白紙から作る。UUID は名前から決まるので、同じ表からは同じファイルができる。

## 確認

- 回路図: `build_sch.py` で ERC 0、照合 2 (ブロックに書いた意図とネットリスト) 0、照合 3 (`spec_table.py` の接続表とネットリスト) 0。
- 基板: `build_pcb.py` の最後の行で DRC エラー 0、回路図との食い違い 0、未接続 0。`python3 pcb/tools/check.py` で DRC だけやり直せる。
- 作り直して同じ結果か: `build_pcb.py` を 2 回流して `cmp`。
- 高さ: `python3 pcb/tools/heights.py` (SBC の部品との干渉)。
- 製造先の下限: `python3 pcb/tools/dfm_drc.py pcb/hat-v1/board/hat.kicad_pcb` (JLCPCB・PCBGOGO の値をルールにした DRC。`dfm_via_ring_gogo` と `dfm_track_4mil` が出るのは既知。理由は `docs/spec.md` 4.5 節)。
- 数字の比較: `python3 pcb/tools/board_metrics.py out/old.kicad_pcb pcb/hat-v1/board/hat.kicad_pcb` (ビア、長さ、折れ返し、モジュール下、内層 2 と裏面の重なり、GND のビアが近くに無い信号ビア)。修正前は `git show HEAD~1:pcb/hat-v1/board/hat.kicad_pcb > out/old.kicad_pcb`。

## 図

- 層ごとの図: `python3 pcb/tools/render.py <pcb> <出力先> x0 y0 x1 y1 --scale 70 --highlight 'NET=札,...' --label-refs '正規表現' --label-size 0.42`。範囲は 4 つの別の引数で (zsh は変数の中の空白で分割しない)。google-chrome (ヘッドレス) を使う。
- 修正前後の比較: `python3 pcb/tools/compare_boards.py <spec.json> out/<名前>.png` (書式は docstring)。
- 強調は層の色のまま、実際の線幅 +0.1 mm 以下。太い印で下や脇の線を隠さない。
- 全体の 3D: `kicad-cli pcb render pcb/hat-v1/board/hat.kicad_pcb -o out/top.png --side top -w 2000 -h 1700 --quality high --floor`。
- 部品つきの STEP (箱の設計用。原点は基板の左下): `kicad-cli pcb export step pcb/hat-v1/board/hat.kicad_pcb -o out/hat-v1/3d/hat.step -f --subst-models --no-dnp --user-origin 100x106mm`。`--subst-models` で自作の簡易モデルは `pcb/lib/3d/*.step` が使われる。

## 決まり

- 配置と配線の正は表 (`pcb/hat-v1/blocks/*.py` の `PLACE`・`ROUTES`、`floorplan.py` の `FIXED`、`trunks.py`)。基板ファイルを KiCad で直したら、その内容を表に戻す。
- 配線は経由点を決めて表に書く。自動配線に任せるのは、表で引けなかった残りだけ。
- 回路図は IC のまわりを線で結び、ラベルはシートの中で離れた所とシートをまたぐ信号だけ。
- `pcb/lib/hat.kicad_sym` は手で編集しない。`pcb/tools/gen_symbols.py` の `PARTS` (標準の記号の写しは `COPIES`) を直して再生成する。メーカーの推奨寸法に合わせたフットプリントは `gen_footprints.py`。
- 回路を変えたら、`pcb/hat-v1/spec_table.py` (接続表) も仕様書とデータシートから書き足す。`blocks/` の表を写さない (別々に書くから照合になる)。
- 部品番号はシートごとに百の位 (電源 1xx … RTC 8xx、メインコネクタ 9xx)。既存の番号は変えない。
- 座標は基板座標 (部品面から見て左下が原点、mm)。KiCad 上の座標とは `x_kicad = x + 100`、`y_kicad = 106 − y`。
- ビアは 0.5 / 0.25 mm、間隔 0.15 mm、信号 0.15 mm。信号のビアの 1 mm 以内に GND のビア。
- 発注型番と LCSC の番号は `pcb/hat-v1/fab/parts.csv` (値とフットプリントで引く)。部品を足したら行を足す。列 `rot`・`at` は JLC の部品の向きと原点の差で、極性のある部品を足したら JLC の配置の画面で確かめて入れる。
- 部品・仕様を変えたら `docs/spec.md` (決めた理由も) と `docs/parts.md`、`docs/design-hat-v1.md` を直す。日付を書く。

## コミット

- 区切りのいい所でコミットしてよい (都度聞かない)。push は聞いてから。
- `local/` はコミットに入れない (`git add -A` を使わない)。
