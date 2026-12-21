# DEBIX Infinity 版 ピンマップ

更新: 2026-10-05 (2026-12-21: 今の設計 `pcb/hat-v1/` の回路に合わせて、接続先・ジャンパの番号・直列抵抗を書き直した)

DEBIX Infinity (EMB-IMX8MP-06) の 40 ピンヘッダ J2 と HAT 上の回路の対応。J2 は 2.0 mm ピッチで、信号は 3.3 V。HAT の側の回路は `pcb/hat-v1/blocks/host.py` (ヘッダ)、`pcb/hat-v1/blocks/gnss.py`、`pcb/hat-v1/blocks/can.py`、`pcb/hat-v1/blocks/main_conn.py` が正。

出典:
- J2 の信号名: DEBIX Infinity User Manual v1.11 表 9 (`~/Projects/my/imx8mp-emb-eval/docs/vendor/`)
- パッドの代替機能: `imx8mp-pinfunc.h` (`~/Projects/my/imx8mp-emb-eval/bsp/linux-nxp-debix/`)
- M コア側の現状: `~/Projects/kart/data-logger-zephyr/apps/*/boards/imx8mp_evk_mimx8ml8_m7.overlay`

## ほかの DEBIX の i.MX 8M Plus の基板 (2026-12-21 に調べた)

- **Model A:** J2 の 40 ピンは Infinity と全部同じ並び (DEBIX の「Model A GPIO Instruction Manual」の表 1、`debix.io/Software/blog_info/id/60.html`。6・8 番の名前だけ `VDD_5V` で、役目は同じ 5 V の入力)。
- **Model B:** Model A の部品を広い温度範囲の品に替えた基板で、40 ピンのヘッダも同じとされている。ピンごとの表では確かめていない。
- **SOM A と I/O ボード:** J2 の割り当ては別の表 (reduced GPIO function list) で、確かめていない。
- 確かめたのはピンの並びだけ。Infinity 以外では、裏面の部品の高さ (`docs/mechanical.md`) と取付穴は確かめていない。
- プロジェクトの名前を `debix-imx8mp-vehicle-io-hat` にしたのは、この並びが i.MX 8M Plus の DEBIX で共通だから。

## J2 全ピン

「担当」は、その信号を扱うコア。M = Cortex-M7 (Zephyr)、Linux = Cortex-A53。

| ピン | DEBIX 信号 | HAT での接続先 | 担当 | 方向 |
|---|---|---|---|---|
| 1 | POE_VA1 | 未接続 | | |
| 2 | POE_VA2 | 未接続 | | |
| 3 | POE_VB1 | 未接続 | | |
| 4 | POE_VB2 | 未接続 | | |
| 5 | GND | GND | | |
| 6 | VDD5V_IN | 5V 降圧出力 (SBC へ給電) | | |
| 7 | GND | GND | | |
| 8 | VDD5V_IN | 5V 降圧出力 (SBC へ給電) | | |
| 9 | UART2_RXD | Linux コンソール: USB の UART 変換 U505 の UART1 の TXD から (直列 1 kΩ の R522。100 kΩ のプルアップ R523) | Linux | 入力 |
| 10 | ONOFF | 直列 1 kΩ (R6) を通ってメインコネクタの 40 番 (電源ボタン用) | | |
| 11 | UART2_TXD | Linux コンソール: U505 の UART1 の RXD へ (直列 4.7 kΩ の R525) | Linux | 出力 |
| 12 | SYS_nRST | 直列 1 kΩ (R7) を通ってメインコネクタの 39 番 (リセットボタン用) | | |
| 13 | UART3_RXD | 直列 1 kΩ (R5) を通って GNSS TXD2 (JP502 で TXD1 に切替) | Linux | 入力 |
| 14 | ECSPI1_SS0 (GPIO5_IO09) | ADC CS (直列 33 Ω のアレイ RN1) | M | 出力 |
| 15 | UART3_TXD | GNSS RXD2 (直列 1 kΩ の R516 を通る。JP503 で RXD1 に切替) | Linux | 出力 |
| 16 | ECSPI1_MOSI | ADC SDI、スイッチ IC SI (RN1) | M | 出力 |
| 17 | UART4_RXD | M7 コンソール: U505 の UART0 の TXD から (直列 1 kΩ の R521。100 kΩ のプルアップ R524) | M | 入力 |
| 18 | ECSPI1_MISO | ADC SDO、スイッチ IC SO | M | 入力 |
| 19 | UART4_TXD | ジャンパ JP1 を通る。既定は M7 コンソール: U505 の UART0 の RXD へ (直列 4.7 kΩ の R526)。JP1 を切り替えると GNSS TIMEPULSE | M | 出力 |
| 20 | ECSPI1_SCLK | ADC SCLK、スイッチ IC SCLK (RN1) | M | 出力 |
| 21 | I2C4_SCL | RTC SCL | Linux | |
| 22 | ECSPI2_SS0 → GPIO5_IO13 | スイッチ IC CS (RN1) | M | 出力 |
| 23 | I2C4_SDA | RTC SDA | Linux | |
| 24 | ECSPI2_MOSI | GNSS MOSI (JP504 で切り離し) | Linux | 出力 |
| 25 | I2C6_SCL → GPIO3_IO19 | スイッチ IC INT | M | 入力 (割り込み) |
| 26 | ECSPI2_MISO | GNSS MISO | Linux | 入力 |
| 27 | I2C6_SDA → GPIO3_IO20 | 余り。直列 1 kΩ (R8) を通って基板のテストパッド TP1 まで (メインコネクタには出さない) | | |
| 28 | ECSPI2_SCLK | GNSS CLK | Linux | 出力 |
| 29 | GPIO1_IO11 | GNSS CS | Linux | 出力 |
| 30 | GPIO1_IO12 | GNSS RESET (HAT 側に 10 kΩ のプルアップ R518) | Linux | 出力 |
| 31 | CAN1_TXD | CAN ch1 トランシーバ TXD | M | 出力 |
| 32 | GPIO1_IO13 | GNSS EXTINT | Linux | 出力 |
| 33 | CAN1_RXD | CAN ch1 トランシーバ RXD (直列 1 kΩ の R302 と並列の 220 pF) | M | 入力 |
| 34 | GPIO5_IO03 | RTC INT | Linux | 入力 (割り込み) |
| 35 | CAN2_TXD | CAN ch2 トランシーバ TXD | M (現 DTS は Linux) | 出力 |
| 36 | GPIO5_IO04 | GNSS TIMEPULSE (Linux 用 PPS。直列 1 kΩ の R9 を通る)。ジャンパ JP2 で切り離せる。LVDS 液晶を使うときは J4 からバックライト EN として取り出す | Linux | 入力 (割り込み) |
| 37 | CAN2_RXD | CAN ch2 トランシーバ RXD (直列 1 kΩ の R402 と並列の 220 pF) | M (現 DTS は Linux) | 入力 |
| 38 | GPIO3_IO21 | GNSS TIMEPULSE (M コア用 PPS。R9 を通る)。ジャンパ JP3 で切り離せる。LVDS 液晶を使うときは J4 からバックライト PWM として取り出す | M | 入力 (割り込み) |
| 39 | GND | GND | | |
| 40 | GND | GND | | |

余りは 27 番の 1 本 (テストパッド TP1)。

コンソールの 4 本 (9・11・17・19 番) は、2026-12-03 から USB-C の先の UART 変換 (CH342F) につながっている。それまではデバッグ UART のピンヘッダ J3 に出していた。メインコネクタは 2026-11-29 から JST PUD の 40 ピンで、ピンの並びは `docs/spec.md` 3.8 節。

## GPIO バンクの使い分け

i.MX8MP の GPIO は 32 本ごとのバンク (GPIO1〜GPIO5) で、出力レジスタと割り込みレジスタをバンク単位で共有する。2 つのコアが同じバンクを触ると次の問題が起きる。

- Linux の GPIO ドライバ (`gpio-mxc` + `gpio-mmio`) は、バンクの出力値を自前の控えから丸ごと書き戻す。同じバンクに M コアの出力ピンがあると、Linux が別のピンを動かした瞬間に M コアのピンが古い値で上書きされる。
- 割り込みもバンク単位でまとめて通知されるため、両方のコアが同じバンクで割り込みを使うと取り合いになる。

このため、バンクごとに次のように役割を固定した。

| バンク | J2 上のピン | M コア | Linux |
|---|---|---|---|
| GPIO1 | 29, 30, 32 | 使わない | 出力 (GNSS CS / RESET / EXTINT)。基板内では PMIC の割り込みにも使用中 |
| GPIO3 | 25, 27, 38 | 入力と割り込み (スイッチ IC INT、PPS) | 割り込みは使わない。ステータス LED (GPIO3_IO16) の出力のみ |
| GPIO5 | 14, 22, 34, 36 | 出力 (ADC CS、スイッチ IC CS) | 入力と割り込みのみ (RTC INT、PPS) |

要点:

- **GNSS の CS を ECSPI2_SS0 パッド (22 番) ではなく GPIO1_IO11 (29 番) に置いた。** 22 番は GPIO5 バンクにあり、Linux がここを出力として動かすと、同じバンクにある M コアの ADC CS (GPIO5_IO09、既存ファームで使用中) を壊すため。
- 空いた 22 番は M コアの出力 (スイッチ IC CS) に使う。M コアの出力は GPIO5 に、M コアの割り込みは GPIO3 にまとまる。
- 既存の M コアファーム (ADC CS = GPIO5_IO09) は変更不要。

## ソフト側で守ること

| 対象 | 内容 |
|---|---|
| Linux の DTS | ECSPI2 の `cs-gpios` を `<&gpio1 11 GPIO_ACTIVE_LOW>` にする。pinctrl に ECSPI2_SS0 パッドを含めない |
| Linux の DTS | GPIO5 のピンを出力として使わない。GPIO3 で割り込みを使わない |
| Linux の運用 | M コア起動後に GPIO5 のピンを新たに要求しない。Linux は方向レジスタも控えから書き戻すため、M コアの CS ピンが入力に戻るおそれがある。心配なら GPIO5_IO09 と GPIO5_IO13 を DTS で出力として hog しておく |
| M コア | GPIO1 を触らない。GPIO5 で割り込みを使わない |
| M コア | IOMUX で 22 番を GPIO5_IO13、25 番を GPIO3_IO19、38 番を GPIO3_IO21 に設定する |

基板側の保険として、CS 線 (ADC、スイッチ IC、GNSS) にはすべてプルアップを付け、ホストのピンが入力状態になっても各デバイスが非選択になるようにする。

## ジャンパ

はんだジャンパ。基板を加工するときはこの表を使う (`pcb/hat-v1/blocks/host.py`、`pcb/hat-v1/blocks/gnss.py`、`pcb/hat-v1/blocks/can.py`)。2026-10 の最初の基板 (2026-12-21 に消した。git のタグ `before-reorg-2026-12-21` に残る) では GNSS の 4 個が JP1〜JP4 だったが、今の JP1〜JP3 は別の役目 (コンソールと PPS) なので、古い図や写真の番号で加工しない。

| ジャンパ | 出荷時 | 変えるとき |
|---|---|---|
| JP1 (3 端子): J2 の 19 番のつなぎ先 | 1–2 を接続 = M7 のコンソールの TX (UART4_TXD) | PPS を M7 の入力 (GPT1_CAPTURE1) にするときだけ、1–2 を切って 2–3 をつなぐ。先に 19 番を入力にしておく |
| JP2・JP3: PPS を J2 の 36 番・38 番へ | 両方とも閉 (PPS は直列 1 kΩ の R9 を通ってから 2 本に分かれるので、36 番と 38 番は抵抗なしでつながっている) | 36 番・38 番を出力 (LVDS のバックライトなど) に使う前に、両方とも切る。J4 は実装しないが、銅箔はつながっている |
| JP501: ZED の D_SEL (47 番) と GND | 閉 = SPI | UART1 を使うときは開く |
| JP504: ECSPI2_MOSI と ZED の 43 番 | 閉 | UART1 を使うときは開く (ECSPI2 を止めてから) |
| JP502・JP503 (3 端子): UART3 の RXD・TXD のつなぎ先 | 1–2 を接続 = ZED の TXD2・RXD2 (27・26 番) | UART1 にするときは 1–2 を切って 2–3 をつなぐ (ZED の 42・43 番)。前のつなぎを残さない |
| JP303・JP403: CAN1・CAN2 の STB | 閉 = 常時動作 | 開 = スタンバイ |
| JP301・JP302、JP401・JP402: CAN1・CAN2 の終端 | 閉 (60.4 Ω × 2 と 4.7 nF) | バスの途中に置くときは、その系統の 2 個を両方とも開く |

## GPT 機能に切り替えられるピン

`imx8mp-pinfunc.h` で確認したもの。ハードウェアでのタイムスタンプに使える。

| ピン | 既定の用途 | GPT 機能 |
|---|---|---|
| 19 | M7 コンソール TX | GPT1_CAPTURE1 (PPS 切替ジャンパ JP1 の行き先) |
| 13 | GNSS UART 受信 | GPT1_CAPTURE2 |
| 17 | M7 コンソール RX | GPT1_COMPARE1 |
| 34 | RTC INT | GPT1_COMPARE1 |
| 36 | Linux 用 PPS | GPT1_COMPARE2 |

GNSS EXTINT は GPIO1_IO13 (32 番) に置いたため、GPT コンペア出力では駆動できない。

## 未確認の点

- ECSPI2 の信号が J2 の 24・26・28 番に実際に出ているか (マニュアルと回路図では出ている。実機で要確認)
- J2 からの 5V 給電で DEBIX が正常に起動するか (マニュアルには給電可能と記載。実機で要確認)

## J2 の電流容量

J2 は PH40876A (2.0 mm ピッチ、0.5 mm 角ピン) で、定格は 1 ピン 1.5 A (`github.com/debix-tech/debix-infinity` の部品図 PD.011.0029)。5V は 6・8 番の 2 本だけなので、J2 経由で DEBIX に給電できるのは 3.0 A までで、これが定格の上限になる。GND は 5・7・39・40 番の 4 本。ピンの先端は基板面から約 5.9 mm。

相手側のソケットは KiCad 標準の `Connector_PinSocket_2.00mm:PinSocket_2x20_P2.00mm_Vertical` を HAT の裏面に付ける。
