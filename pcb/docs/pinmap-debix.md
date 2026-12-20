# DEBIX Infinity 版 ピンマップ

> **名前について (2026-12-21):** この文書の「v2」は、今の設計 `pcb/v1/` のこと (2026-11-20 から 12-21 まで `v2/` と呼んでいた)。「旧版」「今の基板 (`debix/`)」「`pcb/tools/route_board.py`」などは、2026-12-21 に消した 10 月の最初の基板とその道具のことで、git のタグ `before-reorg-2026-12-21` に残っている。

更新: 2026-10-05 (2026-11-29: v2 の注記を足した。2026-12-21: v2 のジャンパの表を足した)

**v2 (`v2/`、2026-11-29):** メインコネクタを JST PUD の 40 ピンに替えた。ONOFF (10 番) は 40 番、SYS_nRST (12 番) は 39 番へ出る (どちらも直列 1 kΩ)。予備の GPIO3_IO20 (27 番) はコネクタへ出さず、基板のテストパッド TP1 まで。下の表は今の基板 (`debix/`) のもの。

**v2 のジャンパは番号が違う (2026-12-21)。** 下の「ジャンパ」の表の JP1〜JP4 は旧版 `debix/` の番号で、v2 では JP1〜JP3 は別の役目 (コンソールと PPS) になっている。v2 の基板を加工するときは次の表を使う (`pcb/v1/blocks/host.py`、`pcb/v1/blocks/gnss.py`、`pcb/v1/blocks/can.py`)。

| v2 のジャンパ | 出荷時 | 変えるとき |
|---|---|---|
| JP1 (3 端子): J2 の 19 番のつなぎ先 | 1–2 を接続 = M7 のコンソールの TX (UART4_TXD) | PPS を M7 の入力 (GPT1_CAPTURE1) にするときだけ、1–2 を切って 2–3 をつなぐ。先に 19 番を入力にしておく |
| JP2・JP3: PPS を J2 の 36 番・38 番へ | 両方とも閉 (PPS は直列 1 kΩ の R9 を通ってから 2 本に分かれるので、36 番と 38 番は抵抗なしでつながっている) | 36 番・38 番を出力 (LVDS のバックライトなど) に使う前に、両方とも切る。J4 は実装しないが、銅箔はつながっている |
| JP501: ZED の D_SEL (47 番) と GND | 閉 = SPI | UART1 を使うときは開く |
| JP504: ECSPI2_MOSI と ZED の 43 番 | 閉 | UART1 を使うときは開く (ECSPI2 を止めてから) |
| JP502・JP503 (3 端子): UART3 の RXD・TXD のつなぎ先 | 1–2 を接続 = ZED の TXD2・RXD2 (27・26 番) | UART1 にするときは 1–2 を切って 2–3 をつなぐ (ZED の 42・43 番)。前のつなぎを残さない |
| JP303・JP403: CAN1・CAN2 の STB | 閉 = 常時動作 | 開 = スタンバイ |
| JP301・JP302、JP401・JP402: CAN1・CAN2 の終端 | 閉 (60.4 Ω × 2 と 4.7 nF) | バスの途中に置くときは、その系統の 2 個を両方とも開く |

DEBIX Infinity (EMB-IMX8MP-06) の 40 ピンヘッダ J2 と HAT 上の回路の対応。J2 は 2.0 mm ピッチで、信号は 3.3 V。

出典:
- J2 の信号名: DEBIX Infinity User Manual v1.11 表 9 (`~/Projects/my/imx8mp-emb-eval/docs/vendor/`)
- パッドの代替機能: `imx8mp-pinfunc.h` (`~/Projects/my/imx8mp-emb-eval/bsp/linux-nxp-debix/`)
- M コア側の現状: `~/Projects/kart/data-logger-zephyr/apps/*/boards/imx8mp_evk_mimx8ml8_m7.overlay`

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
| 9 | UART2_RXD | デバッグ端子 (Linux コンソール) | Linux | 入力 |
| 10 | ONOFF | メインコネクタ (電源ボタン用) | | |
| 11 | UART2_TXD | デバッグ端子 (Linux コンソール) | Linux | 出力 |
| 12 | SYS_nRST | メインコネクタ (リセットボタン用) | | |
| 13 | UART3_RXD | GNSS TXD2 (JP2 で TXD1 に切替) | Linux | 入力 |
| 14 | ECSPI1_SS0 (GPIO5_IO09) | ADC CS | M | 出力 |
| 15 | UART3_TXD | GNSS RXD2 (JP3 で RXD1 に切替) | Linux | 出力 |
| 16 | ECSPI1_MOSI | ADC SDI、スイッチ IC SI | M | 出力 |
| 17 | UART4_RXD | デバッグ端子 (M7 コンソール) | M | 入力 |
| 18 | ECSPI1_MISO | ADC SDO、スイッチ IC SO | M | 入力 |
| 19 | UART4_TXD | デバッグ端子 (M7 コンソール)。ジャンパで GNSS TIMEPULSE に切替 | M | 出力 |
| 20 | ECSPI1_SCLK | ADC SCLK、スイッチ IC SCLK | M | 出力 |
| 21 | I2C4_SCL | RTC SCL | Linux | |
| 22 | ECSPI2_SS0 → GPIO5_IO13 | スイッチ IC CS | M | 出力 |
| 23 | I2C4_SDA | RTC SDA | Linux | |
| 24 | ECSPI2_MOSI | GNSS MOSI (JP4 で切り離し) | Linux | 出力 |
| 25 | I2C6_SCL → GPIO3_IO19 | スイッチ IC INT | M | 入力 (割り込み) |
| 26 | ECSPI2_MISO | GNSS MISO | Linux | 入力 |
| 27 | I2C6_SDA → GPIO3_IO20 | 余り (メインコネクタ) | | |
| 28 | ECSPI2_SCLK | GNSS CLK | Linux | 出力 |
| 29 | GPIO1_IO11 | GNSS CS | Linux | 出力 |
| 30 | GPIO1_IO12 | GNSS RESET | Linux | 出力 |
| 31 | CAN1_TXD | CAN ch1 トランシーバ TXD | M | 出力 |
| 32 | GPIO1_IO13 | GNSS EXTINT | Linux | 出力 |
| 33 | CAN1_RXD | CAN ch1 トランシーバ RXD | M | 入力 |
| 34 | GPIO5_IO03 | RTC INT | Linux | 入力 (割り込み) |
| 35 | CAN2_TXD | CAN ch2 トランシーバ TXD | M (現 DTS は Linux) | 出力 |
| 36 | GPIO5_IO04 | GNSS TIMEPULSE (Linux 用 PPS)。ジャンパ JP2 で切り離せる。LVDS 液晶を使うときは J4 からバックライト ENとして取り出す | Linux | 入力 (割り込み) |
| 37 | CAN2_RXD | CAN ch2 トランシーバ RXD | M (現 DTS は Linux) | 入力 |
| 38 | GPIO3_IO21 | GNSS TIMEPULSE (M コア用 PPS)。ジャンパ JP3 で切り離せる。LVDS 液晶を使うときは J4 からバックライト PWMとして取り出す | M | 入力 (割り込み) |
| 39 | GND | GND | | |
| 40 | GND | GND | | |

余りは 27 番の 1 本。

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

| ジャンパ | 既定 | 切替後 |
|---|---|---|
| JP1: ZED D_SEL (47 番) と GND | 閉 (SPI モード) | 開 (UART モード) |
| JP2: UART3_RXD のつなぎ先 | ZED TXD2 (27 番) | ZED TXD1 (42 番) |
| JP3: UART3_TXD のつなぎ先 | ZED RXD2 (26 番) | ZED RXD1 (43 番) |
| JP4: ECSPI2_MOSI と ZED 43 番 | 閉 | 開 (UART モード時) |
| PPS 切替: J2 19 番のつなぎ先 | M7 コンソール TX | GNSS TIMEPULSE (GPT1_CAPTURE1) |
| CAN STB (ch1 / ch2) | 常時動作 | スタンバイ |
| CAN 終端 (ch1 / ch2) | 閉 (120 Ω あり) | 開 |

## GPT 機能に切り替えられるピン

`imx8mp-pinfunc.h` で確認したもの。ハードウェアでのタイムスタンプに使える。

| ピン | 既定の用途 | GPT 機能 |
|---|---|---|
| 19 | M7 コンソール TX | GPT1_CAPTURE1 (PPS 切替ジャンパの行き先) |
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
