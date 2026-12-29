# debix-imx8mp-vehicle-io-hat

学生フォーミュラの車両に載せる、DEBIX Infinity (NXP i.MX 8M Plus) 用の拡張基板 (HAT)。CAN、GNSS、アナログ入力、スイッチ入力、RTC を 1 枚にまとめ、車両の 12 V から DEBIX にも給電する。

回路図も基板も、Python の表から KiCad のファイルを生成している。

| 部品面 | 裏面 |
|---|---|
| ![部品面](docs/img/hat-top.png) | ![裏面](docs/img/hat-bottom.png) |

## 状態

- 版は v1。2026-12-23 に JLCPCB に発注した (基板 5 枚、うち 2 枚は実装つき)。
- 実物での動作確認はまだしていない。

## 機能

| ブロック | 内容 | 主な部品 |
|---|---|---|
| 電源入力 | 車両の 12 V → 5.1 V (6 A)。ヒューズ、TVS、逆接保護つき。DEBIX へも給電する | LM61460-Q1、LM74700-Q1 |
| 3.3 V | 基板の中の 3.3 V (1 A)。外へ出すセンサ用 5 V と外部用 3.3 V は別に作る | TPS7A8101、TPS2553、TLE4250-2G |
| CAN ×2 | CAN FD 対応のトランシーバ。終端 (スプリット終端) ははんだジャンパで外せる。コントローラは SoC の FlexCAN | TCAN1044AV-Q1 |
| GNSS | 多周波の RTK 受信機。SPI (既定) か UART。アンテナ (U.FL) に 3.3 V を給電する。バックアップ電池つき | u-blox ZED-X20P |
| ADC | 8 ch、16 bit。入力ごとに RC フィルタ | ADS8688A |
| スイッチ入力 | GND に落とすスイッチを 19 本 | TIC12400-Q1 |
| RTC | 温度補償つき、I2C。バックアップ電池つき | RV-3032-C7 |
| USB-C | ハブを通して、GNSS の USB と、コンソール 2 本 (Linux と M7) の UART 変換につながる | CH334P、CH342F |

仕様と、そう決めた理由は [docs/spec.md](docs/spec.md)。

## 基板

| 項目 | 値 |
|---|---|
| 外形 | 65 × 56 mm、厚さ 1.6 mm |
| 層 | 4 層 (部品面 / GND / 信号と電源の幹線 / 裏面) |
| 線幅・間隔 | 信号 0.15 mm、間隔 0.15 mm |
| ビア | 外径 0.5 mm、穴 0.25 mm |
| 取り付け | M2.5 の穴 4 つ (58 × 49 mm)。DEBIX の上に 9 mm のスタンドオフで載せる |
| 設計ツール | KiCad 10 |

寸法と DEBIX との位置関係は [docs/mechanical.md](docs/mechanical.md)。

## 配線

3 層を重ねた図。赤が部品面、緑が内層 2、青が裏面。GND のベタは抜いて描いてある (内層 1 は全面が GND)。目盛りは mm で、部品面から見て左下が原点。部品の輪郭は、部品面が実線、裏面が破線。

![配線の全体](docs/img/route-all.png)

| 部品面 | 内層 2 | 裏面 |
|---|---|---|
| ![部品面](docs/img/route-f.png) | ![内層 2](docs/img/route-in2.png) | ![裏面](docs/img/route-b.png) |

配置と配線の考え方は [docs/design-hat-v1.md](docs/design-hat-v1.md)。

## コネクタ

| 番号 | 用途 | 型番 |
|---|---|---|
| J901 | メイン (ADC 8 本、CAN ×2、スイッチ 19 本、センサ用 5 V、外部用 3.3 V) | JST PUD 40 ピン B40B-PUDSS |
| J902 | 12 V 入力 | JST XA 2 ピン B02B-XASK-1 |
| J903 | CAN2 の分岐 (+12 V、GND、CAN2_L、CAN2_H) | JST GH 4 ピン BM04B-GHS-TBT |
| J502 | GNSS のアンテナ | U.FL (Hirose U.FL-R-SMT-1) |
| J501 | USB-C | GCT USB4105-GF-A-120 |
| J1 | DEBIX の J2 (2×20、2.0 mm) に挿すソケット | Samtec SQT-120-01-L-D |
| J5 | DEBIX の J10 (LVDS) の 1〜18 番を上へ通すソケット | Samtec SQT-109-03-L-D |

- メインコネクタのピン配置は [docs/spec.md](docs/spec.md) の 3.8 節。
- DEBIX の側のピンの対応は [docs/pinmap-debix.md](docs/pinmap-debix.md)。

## LVDS の液晶の基板

HAT とは別に、LVDS の液晶をつなぐ基板が `pcb/lvds/` にある。HAT の J5 に挿す D-sub の基板と、液晶の側の変換基板を、DE-15 の延長ケーブルでつなぐ。

| 基板 | 内容 |
|---|---|
| [pcb/lvds/header-to-dsub-v2](pcb/lvds/header-to-dsub-v2) | DEBIX の側。HAT の J5 のピンに直に挿し、箱の壁の DE-15 メスに出す。HAT の 5.0 mm 上に置く。69.8 × 30.0 mm、2 層。DEBIX の USB-A に挿す小基板をつないだ 1 枚で発注して割る。未発注 |
| [pcb/lvds/dsub-to-lcd-v1](pcb/lvds/dsub-to-lcd-v1) | 液晶の側。DE-15 オス → Riverdi の液晶の FPC。3.3 V とバックライトの電源。58 × 21 mm、2 層 |

![LVDS D-sub 基板 v2](pcb/lvds/header-to-dsub-v2/img/board-top.png)

## 開き方

生成した KiCad のファイルがリポジトリに入っているので、見るだけなら KiCad 10 で `pcb/hat-v1/board/hat.kicad_pro` を開く。

## 作り直し方

回路図と基板は手で編集しない。表を直して生成し直す。KiCad 10 (`kicad-cli` と `pcbnew` の Python) と google-chrome (図を作るときだけ) が要る。

```sh
python3 pcb/tools/build_sch.py    # 回路図。ERC と、接続表との照合
python3 pcb/tools/build_pcb.py    # 白紙から基板。配置 → 配線 → GND のベタ → DRC
python3 pcb/tools/fab.py          # 製造と実装に出すデータ (out/hat-v1/fab/)
```

- `build_sch.py` と `build_pcb.py` は、動かすと生成物を上書きする。
- 同じ表からは、毎回同じファイルができる。

| 場所 | 中身 |
|---|---|
| `pcb/hat-v1/blocks/` | ブロックごとの回路・配置・配線の表 (1 ファイル = 回路図のシート 1 枚) |
| `pcb/hat-v1/floorplan.py` | ブロックの割り付けと、位置の決まっている部品 |
| `pcb/hat-v1/trunks.py` | ブロックのあいだの幹線 |
| `pcb/hat-v1/spec_table.py` | 仕様書から書いた接続表 (回路図との照合に使う) |
| `pcb/hat-v1/fab/parts.csv` | 発注型番と LCSC の番号 |
| `pcb/hat-v1/board/` | 生成した回路図と基板 |
| `pcb/tools/` | 生成・検証・図の道具 |
| `pcb/lib/` | 記号、自作のフットプリント、3D モデル |

## 製造

- JLCPCB の 4 層 (JLC04161H-7628) に合わせてある。
- `fab.py` が、ガーバーの zip、部品表 `bom.csv`、配置 `cpl.csv`、自分で付ける部品の一覧 `hand.csv` を出す。
- 自分ではんだ付けする部品は、挿入部品のコネクタ (J1、J5、J901、J902) と、リフローできないバックアップ電池 (BT501、BT801)。

## 文書

| ファイル | 内容 |
|---|---|
| [docs/spec.md](docs/spec.md) | 仕様と、決めたことの理由 |
| [docs/pinmap-debix.md](docs/pinmap-debix.md) | DEBIX のピンとの対応 |
| [docs/parts.md](docs/parts.md) | 部品と、KiCad の記号・フットプリントの対応 |
| [docs/mechanical.md](docs/mechanical.md) | 寸法、取り付け、高さ |
| [docs/design-hat-v1.md](docs/design-hat-v1.md) | 配置・配線・発注の記録 |
