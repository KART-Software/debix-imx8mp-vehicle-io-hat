# HAT 仕様書 (DEBIX Infinity 版 / Raspberry Pi 5 版)

更新: 2026-10-05

学生フォーミュラ車両の前方ユニットに載せる拡張基板の仕様。`DEBIX_iMX8MP_HAT_design.md` (初期メモ) を出発点に、その後の検討で決めた内容をまとめる。初期メモと食い違う箇所は本書が優先する (差分は末尾)。

ピンの対応は別紙: [pinmap-debix.md](pinmap-debix.md)、[pinmap-rpi5.md](pinmap-rpi5.md)

## 1. 概要

| 項目 | 内容 |
|---|---|
| 基板 | DEBIX Infinity 用と Raspberry Pi 5 用の 2 種類 |
| 設計方針 | 共通回路は同じ回路図シートを両基板で共有し、ホスト接続部だけ別にする |
| 外形 | 最大 85×56 mm (DEBIX 本体と同寸) まで。4 層基板を想定 |
| 設計ツール | KiCad 10 |
| 役割分担 (DEBIX) | センサ・CAN・スイッチは M コア (Zephyr)、GPS は A コア (Linux)。方針は `~/Projects/kart/kart-soft-docs/README.md` |

## 2. 構成

```
共通シート
  power_in    12V 入力 → ヒューズ → 逆接保護 → TVS → 5V 降圧 → ホストの 5V
  power_3v3   5V → 3.3V (LDO)
  can_phy ×2  CAN トランシーバ + TVS + 終端
  gnss        ZED-X20P、アンテナ、SPI/UART 切替、USB、バックアップ電池
  adc         ADS8688A モジュール
  sw_in       スイッチ入力 IC
  main_conn   メインコネクタ
  rtc         RTC + バックアップ電池 (DEBIX 版のみ使用)

ホスト別シート
  debix/      J2 (2.0 mm ピッチ)、デバッグ UART 端子、PPS 切替ジャンパ
  rpi5/       40 ピン (2.54 mm ピッチ)、ID EEPROM、CAN コントローラ ×2
```

## 3. ブロック別仕様

### 3.1 電源入力 (12V → 5V)

| 項目 | 内容 |
|---|---|
| 入力 | 車両の 12V。専用の 2 ピンコネクタ |
| ヒューズ | Littelfuse Nano2 (451 / 453 シリーズ、6.1×2.7 mm) を直付け。32 V で 300 A まで遮断 |
| ヒューズ定格 | DEBIX 版 3〜4 A、Pi 5 版 5 A を目安 (未確定) |
| 逆接保護 | TI LM74700-Q1 (理想ダイオード制御 IC) + N-ch MOSFET |
| 過電圧保護 | TVS。クランプ電圧が降圧 IC の耐圧 42 V に収まるもの (型番未選定) |
| 降圧 | TI LM61460-Q1 (入力 3〜36 V、出力 6 A、低 EMI)。出力は 5.1 V に設定 (HAT+ 仕様の推奨値。配線の電圧降下も補える) |
| 昇降圧 | 使わない。クランキング時も降圧で足りる前提 |
| 5V の行き先 | ホストのヘッダ (SBC へ給電)、3.3V LDO、センサ用 5V 出力、CAN トランシーバ、ADC モジュール |
| 保護後 12V の行き先 | 降圧 IC、スイッチ入力 IC |

入力電流の見積もり (降圧効率 90 %、HAT 自身 1.5 W と仮定):

| | SBC の最大消費 | 12 V 時 | 9 V 時 |
|---|---|---|---|
| DEBIX (5V 3A 定格) | 15 W | 1.5 A | 2.0 A |
| Pi 5 (5V 5A 定格) | 25 W | 2.5 A | 3.3 A |

USB-C と同時に給電した場合、車体配線への逆流は入力側の理想ダイオードで止まる。5V 出力側の扱い (降圧 IC の軽負荷モード設定か、出力側の逆流防止) は回路設計時に決める。

### 3.2 3.3V

| 項目 | 内容 |
|---|---|
| 生成 | HAT 上の LDO で 5V から作る。DEBIX の J2 には 3.3V ピンが無い。Pi 5 版もヘッダの 3.3V は使わない (ID EEPROM を除く) |
| 負荷 | GNSS、スイッチ入力 IC のロジック、CAN トランシーバの VIO、ADC モジュールのデジタル電源、RTC、外部への 3.3V 出力 |
| 容量 | 平均は 0.2〜0.3 A の見込みだが、GNSS が瞬間的に 250 mA を引く (データシートの電源設計用ピーク値)。LDO は 1 A 級、放熱パッド付きの小型パッケージ (型番未選定) |
| GNSS への配線 | LDO から ZED の VCC までの直列抵抗を 0.2 Ω 以下にする (マニュアルの指定)。直列にフェライトビーズや抵抗を入れない |

### 3.3 CAN (2 チャネル)

| 項目 | 内容 |
|---|---|
| トランシーバ | TI TCAN1044AVDDFRQ1 (VCC 5 V、VIO 3.3 V、バス端子 ±58 V 耐圧、CAN FD 対応) |
| 保護 | TI ESD2CANFD24-Q1 (SOT-23、2.5 pF) をコネクタ直近に 1 個。PESD2CANFD24V-T、SM24CANB-02HTG と同じピン配置 (1・2 番が信号線、3 番が GND) であることをデータシートで確認済みで、載せ替え可能。KiCad 標準の `Power_Protection:NUP2105L` シンボルを流用できる |
| コモンモードチョーク | なし |
| 終端 | 120 Ω + はんだジャンパ。既定は閉 (終端あり) |
| スプリット終端 | 60 Ω + 60 Ω + 4.7 nF。面積に余裕があれば採用 (その場合ジャンパは 2 個) |
| STB | 両基板ともジャンパで常時動作に固定。MCP2518FD の XSTBY 出力には頼らない (Raspberry Pi のカーネルは rpi-7.0.y まで XSTBY を駆動せず、標準オーバーレイにも設定項目が無い) |
| コネクタの端子 | CANH、CANL のみ。電源と GND は出さない |
| コントローラ | DEBIX 版は SoC 内蔵の FlexCAN1 / FlexCAN2。Pi 5 版は MCP2518FD ×2 (VDFN-14、SPI モード 0)。40 MHz の発振器 1 個を両方の OSC1 に入れる (片方の CLKO をもう片方に渡す構成は Linux ドライバでは使えない) |
| 通信 | 現在は 1 Mbps の Classic CAN 2.0 (`kart-can/can.yaml`)。将来 CAN FD を使う可能性あり |

### 3.4 GNSS

| 項目 | 内容 |
|---|---|
| モジュール | u-blox ZED-X20P。ピン名は ZED-F9P と同じで、KiCad 標準の `RF_GPS:ZED-F9P` シンボルと `RF_GPS:ublox_ZED` フットプリントを使える |
| 電源 | 3.3V (定格 2.7〜3.6 V)。追尾時 平均 65 mA、電源設計用のピーク 250 mA |
| アンテナ | SMA。アクティブアンテナ必須 (モジュール外で 17〜40 dB の利得が必要) |
| アンテナ給電 | HAT の 3.3V から、マニュアル図 21 の電流制限回路 (60 mA 制限) を通して給電。下記参照 |
| ホスト接続 | SPI を主、UART を補助。はんだジャンパで UART 主体に切替可能 |
| TIMEPULSE | ホストへ。DEBIX 版は M コア用と Linux 用の 2 本に分岐 |
| EXTINT、RESET_N | ホストの GPIO へ。RESET_N にはコンデンサを付けない (起動のたびにリセットがかかるため)。RESET_N は BBR と RTC も消すので復旧用 |
| SAFEBOOT_N | テストパッド (ファーム更新と復旧用) |
| 使わないピン | ANT_DETECT、ANT_OFF、ANT_SHORT_N、TX_READY、GEOFENCE_STAT、RTK_STAT と予約ピンは開放 |
| USB | 垂直実装の USB-C レセプタクル (サービスポート)。マニュアル図 24 の回路: D+/D− に直列 27 Ω、コネクタ側に ESD 保護、VBUS → 3.3V LDO → V_USB (3.0〜3.6 V)。LDO の EN は ZED の VCC につなぎ、V_USB に 100 kΩ のプルダウン |
| UART2 | ホストに加えてメインコネクタにも出す |
| バックアップ | Seiko MS414GE (充電式、直径 4.8 mm、2.0 mAh)。3.3V からダイオードと抵抗で充電。V_BCKP の定格は 1.4〜5.5 V、消費 26 µA で、保持は計算上 約 77 時間 |

インターフェース切替 (ZED は 42〜45 番ピンを SPI と UART1 + I2C で共用し、D_SEL で起動時に選ぶ):

| ジャンパ | SPI モード (既定) | UART モード |
|---|---|---|
| JP1: D_SEL (47 番) と GND | 閉 | 開 |
| JP2: ホスト UART RX のつなぎ先 | TXD2 (27 番) | TXD1 (42 番) |
| JP3: ホスト UART TX のつなぎ先 | RXD2 (26 番) | RXD1 (43 番) |
| JP4: ホスト SPI MOSI と 43 番 | 閉 | 開 |

- CS・CLK・MISO はホスト SPI に常時接続
- SPI はモード 0。最大クロックは負荷容量しだいで 7〜12 MHz (データシートの波形図は 5.33 MHz)。CS の High 時間は 511 ns 以上
- UART1・UART2 とも既定は 38400 bps、最大 8 Mbps。UART2 は既定で UBX / NMEA の出力が無効だが、設定で有効にできる
- D_SEL は開放で内部プルアップ (UART モード)

アンテナ給電回路 (インテグレーションマニュアル R05 図 21、表 65):

```
3.3V ─ FB1 ─┬─ R17 (10Ω) ─┬─ T6 (PNP) ─┬─ L4 ─── RF ライン (SMA ⇔ RF_IN)
            │             │            │
           C21           T7 のベース   C14
          (100nF)                     (10nF)
```

| 部品 | 値 |
|---|---|
| FB1 | BLM15HB121SH1 (フェライトビーズ) |
| R17 | 10 Ω (電流検出。60 mA で制限がかかる) |
| R18 | 220 Ω |
| R7 | 2.2 kΩ |
| T6、T7 | PNP トランジスタ (マニュアルに型番の指定なし) |
| C21 | 100 nF |
| C14 | 10 nF |
| L4 | LQG15HS47NJ02 (47 nH。GNSS 帯で 500 Ω 以上) |

VCC_RF ピンから 10 Ω 経由で給電する最小構成 (図 22) は採らない。アンテナケーブルが短絡すると約 270 mA が流れ続け、抵抗が約 0.7 W 発熱し、3.3V の電源にも負担がかかるため。VCC_RF の定格も 50 mA まで。

配置の制約 (同マニュアル 4.7 節): モジュール周囲の禁止領域は 23×17.4 mm、RF 配線は 50 Ω のコプレーナ線路で GND ビアで囲む、VCC の 2 ピンは 1 つの大きなパッドにまとめる、発熱部品や振動源から離す。

### 3.5 ADC

| 項目 | 内容 |
|---|---|
| モジュール | ADS8688A キャステレーションモジュール (20×20 mm、`github.com/ORyomei/ads8688a-module`)。8 ch、16 bit |
| 電源 | 5V (アナログ)、3.3V (デジタル) |
| ホスト接続 | SPI (モード 1)。スイッチ入力 IC とバスを共有 |
| RST | ホストにつながない。プルアップ固定 (リセットは SPI コマンド) |
| ALARM、DAISY | テストパッド |
| 入力 | AIN_xP と AIN_xGND の 8 対をメインコネクタへ直結。入力保護は HAT 側に置かない (モジュール側にある) |
| ホスト側の直列抵抗 | SCLK・SDI・CS に付ける (モジュールの README の推奨) |

### 3.6 スイッチ入力

| 項目 | 内容 |
|---|---|
| IC | TI TIC12400-Q1 (24 入力、HTSSOP-38)。暫定採用で、設計を進めながら見直す。フットプリントは KiCad 標準の `HTSSOP-38-1EP_4.4x9.7mm_P0.5mm_EP2.74x4.75mm_ThermalVias` が TI の推奨ランド (放熱パッド 2.9×4.7 mm) に最も近い |
| スイッチの接続 | すべて GND に落とす方式。IC が電流を供給するので外付けプルアップは不要 |
| GND | 全スイッチ共通で 1 本 |
| 入力の本数 | 先に決めない。配置の最後に、メインコネクタへ出せるだけ出す (最大 24 本) |
| 入力ごとの部品 | 15 nF と 10〜33 Ω (ESD 保護) |
| IC まわりの部品 | VS に 100 nF (50 V)、VDD に 100 nF〜1 µF、CAP_A・CAP_D に各 100 nF、CAP_Pre に 1 µF、INT にプルアップ、RESET は GND 直結、裏面パッドは GND |
| 電源 | VS は保護後の 12V (4.5〜35 V)、VDD は 3.3V |
| ホスト接続 | SPI (最大 4 MHz、32 bit、パリティ付き)。ADC と同じバスに CS と INT の 2 本を追加 |
| 応答 | コンパレータ 1 入力あたり 18 µs。24 入力で 1 巡 約 0.43 ms |
| ウェッティング電流 | 0〜15 mA。レジスタで入力ごとに設定 (ファーム側で決める) |

想定するスイッチ (`kart-soft-docs`): シフトパドル上下、ローンチコントロール、オートシフト、セル、ETC モード選択。

### 3.7 RTC (DEBIX 版のみ)

| 項目 | 内容 |
|---|---|
| IC | Micro Crystal RV-3028-C7 (I2C、アドレス 0x52) |
| バックアップ | Seiko MS414GE。IC 内蔵のトリクル充電で充電 (経路のショットキーで約 3.05 V)。外付け部品なし |
| INT | ホストの GPIO へ |
| CLKOUT、EVI | テストパッド |

Pi 5 版には載せない (本体に RTC がある)。GNSS と RTC のバックアップは分離している。GNSS は RTC の約 700 倍の電流を使うため、共通にすると保管中に RTC も止まる。

MS414GE はリフロー不可で、実装後に手はんだで取り付ける。

### 3.8 コネクタ

| コネクタ | 端子 | 備考 |
|---|---|---|
| 12V 入力 | +12V、GND | Molex Nano-Fit 2 極 (2.5 mm ピッチ、1 極 6.5 A) を暫定採用。メインコネクタに統合しても良い |
| メイン | 下表 | Harwin Gecko G125 の 50 ピン (1.25 mm ピッチ、2 列、ラッチ付き、1 ピン 2 A) を暫定採用。面積を見ながら柔軟に見直す |
| GNSS アンテナ | RF | SMA |
| GNSS USB | USB 2.0 | 垂直実装の USB-C。GCT USB4120 か USB4145 (どちらも 16 接点) |
| デバッグ UART (DEBIX 版) | Linux コンソール、M7 コンソール | 面積優先。パッドか小型ピンヘッダ |

メインコネクタの端子:

| グループ | 端子 | 本数 |
|---|---|---|
| CAN | CAN1H、CAN1L、CAN2H、CAN2L | 4 |
| ADC 入力 | AIN_0P〜7P、AIN_0GND〜7GND | 16 |
| 電源出力 | +5V、+3.3V、GND | 3 |
| スイッチ入力 | IN0〜 (出せるだけ)、共通 GND 1 本 | 最大 25 |
| GNSS UART2 | TXD2、RXD2 | 2 |
| 余りピン | DEBIX: GPIO3_IO20、ONOFF、SYS_nRST / Pi 5: GPIO2、GPIO3、GPIO12、GPIO16 | 3 / 4 |

- 外に出る端子は極力メインコネクタ 1 個にまとめる。配線や面積が苦しければ分けて良い
- 50 ピンの場合、スイッチ入力以外の固定ぶんは DEBIX 版 29 本、Pi 5 版 30 本。スイッチ入力は 20 本も要らないので、空いたピンに 12V 入力 (+12V と GND を複数ピンずつ) を入れる構成も選べる
- +5V と +3.3V の出力には電流制限を入れ、外部で短絡しても SBC の電源を巻き込まないようにする
- 表示 LED は載せない

## 4. まだ決まっていないもの

| 項目 | 状態 |
|---|---|
| 製造・実装の方法 | 後で決める (LM61460-Q1 は QFN のため、自分で実装するならリフローが前提) |
| コネクタの最終型番、12V 入力をメインコネクタに統合するか | 暫定案は 3.8 節。配置のときに面積を見て確定する |
| 12V 入力の TVS、MOSFET、インダクタ、ヒューズ定格 | データシートを確認して選定する |
| 3.3V LDO、電流制限つきスイッチの型番 | 同上 |
| スプリット終端の採否、スイッチ入力の本数 | 配置の最後に面積を見て決める |
| MS414GE の端子形状ごとの型番、深い放電での寿命、動作温度 | データシートで確認する |

## 4.1 設計上の注意点

| 項目 | 内容 |
|---|---|
| DEBIX の J2 の電流容量 | J2 は 1 ピン 1.5 A 定格 (部品図 PD.011.0029)。5V は 6・8 番の 2 本だけなので、J2 経由の給電は **3.0 A が定格上限で余裕が無い**。GND は 4 本ある |
| Pi 5 への給電 (HAT+ 仕様) | 電源を供給する HAT は「電流を流し出すだけで、吸い込まない」「USB-C 給電と同時に使われても壊れない」ことが必須。5V が出ていて 3.3V が無い状態にも耐えること |
| Pi 5 の ID EEPROM | CAT24C32、アドレス 0x50、ID_SD / ID_SC に 3.9 kΩ のプルアップ、WP は 1 kΩ で 3.3V に上げてテストパッドに出す。給電能力は EEPROM に `current_supply` (mA) で申告する (ブートローダ 2025-03-19 以降) |
| 85×56 mm に広げる場合の高さ | SBC 上の背の高い部品 (USB・LAN コネクタなど) と干渉しないか、3D データで確認が必要。J2 のピンは基板面から約 5.9 mm しかない |
| Pi 5 の SPI | SPI0 の CE1 と SPI3 の SCLK がどちらも GPIO7。`dtoverlay=spi0-1cs` で SPI0 に GPIO7 を手放させる |

## 5. ソフト側への影響

基板に合わせて必要になる変更。詳細は各ピンマップを参照。

| 対象 | 内容 |
|---|---|
| kmm-yocto (DEBIX の DTS) | ECSPI2 を有効化し、`cs-gpios` を GPIO1_IO11 にする。UART3、I2C4 を有効化。RV-3028、`pps-gpio` を追加 |
| kmm-yocto (DEBIX の DTS) | GPIO5 を出力に使わない、GPIO3 で割り込みを使わない |
| data-logger-zephyr | TIC12400-Q1 のドライバ (自作)。ADC と同じ ECSPI1 を共有するため、16 kHz の ADC 転送の合間に読む調整が要る |
| data-logger-zephyr | PPS を GPIO3_IO21 で受ける。ADC のリセットは SPI コマンドで行う |
| Pi 5 | `dtoverlay=spi1-2cs`、`dtoverlay=mcp251xfd,spi1-0,oscillator=40000000,interrupt=25`、`dtoverlay=mcp251xfd,spi1-1,oscillator=40000000,interrupt=24` (現在の `kas/rpi5.yml` は MCP2515 前提)。ほかに SPI3、`spi0-1cs`、`pps-gpio` |

## 6. 初期メモからの変更点

| 初期メモ | 本書 |
|---|---|
| 3.3V は DEBIX からもらう | J2 に 3.3V ピンが無いため、HAT 上の LDO で作る |
| CAN の TVS は SM24CANB-02HTG | 将来の CAN FD に備え、低容量の ESD2CANFD24-Q1 |
| CAN にコモンモードチョークのフットプリント | 置かない |
| GNSS と RTC のバックアップを共通レールにする | 分離し、それぞれ MS414GE |
| GNSS は D_SEL を LOW に固定 (SPI 専用) | はんだジャンパで SPI / UART を切替 |
| GNSS の USB は必要なら検討 | 垂直 USB-C のサービスポートを載せる |
| 電源入力の保護は HAT 内か外部か未定 | HAT に 12V 入力、ヒューズ、逆接保護、5V 降圧を載せ、SBC にも給電 |
| (記載なし) | コックピットスイッチ入力 (TIC12400-Q1) を追加 |
| (記載なし) | Raspberry Pi 5 版を追加 |
| GNSS は F9 / X20 系の載せ替えを意識 | ZED-X20P で設計 (フットプリントは ZED 共通) |

## 7. 参照資料

| 資料 | 場所 |
|---|---|
| システム全体の方針 | `~/Projects/kart/kart-soft-docs/README.md` |
| CAN の仕様 | `~/Projects/kart/kart-can/can.yaml`、`docs/can-spec.md` |
| DEBIX Infinity のマニュアル・回路図 | `~/Projects/my/imx8mp-emb-eval/docs/vendor/` |
| DEBIX の Linux DTS、M7 の検討記録 | `~/Projects/kart/kmm-yocto/meta-kart/recipes-kernel-imx/linux/files/`、`docs/imx8mp-debix-bringup/` |
| M コアのファーム | `~/Projects/kart/data-logger-zephyr/` |
| ADC モジュール | `github.com/ORyomei/ads8688a-module` |
| DEBIX の 3D データ、J2 の部品図 | `github.com/debix-tech/debix-infinity` の `Design_Files/` |
