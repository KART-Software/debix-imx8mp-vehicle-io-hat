# Raspberry Pi 5 版 ピンマップ

更新: 2026-10-05

Raspberry Pi 5 の 40 ピンヘッダ (2.54 mm ピッチ) と HAT 上の回路の対応。

出典:
- SPI3 が GPIO5〜7 (CS は GPIO4)、SPI1 が GPIO19〜21、SPI0 が GPIO9〜11、UART0 が GPIO14/15 であること: `raspberrypi/linux` rpi-6.6.y の `rp1.dtsi` と `spi3-1cs-pi5-overlay.dts`
- 各 SPI の MISO / MOSI / SCLK の割り当て: RP1 ペリフェラルのデータシート (機能選択表)。SPI3 の MOSI = GPIO6、MISO = GPIO5 は、SPI0・SPI1 と同じ並びからの推定

## 全ピン

| ピン | Pi 信号 | HAT での接続先 |
|---|---|---|
| 1 | 3.3V | ID EEPROM の電源のみ |
| 2 | 5V | 5V 降圧出力 (Pi へ給電) |
| 3 | GPIO2 (SDA1) | 余り (メインコネクタ) |
| 4 | 5V | 5V 降圧出力 (Pi へ給電) |
| 5 | GPIO3 (SCL1) | 余り (メインコネクタ) |
| 6 | GND | GND |
| 7 | GPIO4 (SPI3 CE0) | GNSS CS |
| 8 | GPIO14 (TXD0) | GNSS RXD2 (JP3 で RXD1 に切替) |
| 9 | GND | GND |
| 10 | GPIO15 (RXD0) | GNSS TXD2 (JP2 で TXD1 に切替) |
| 11 | GPIO17 (SPI1 CE1) | CAN1 CS |
| 12 | GPIO18 (SPI1 CE0) | CAN0 CS |
| 13 | GPIO27 | GNSS RESET |
| 14 | GND | GND |
| 15 | GPIO22 | GNSS EXTINT |
| 16 | GPIO23 | GNSS TIMEPULSE (PPS) |
| 17 | 3.3V | 未接続 |
| 18 | GPIO24 | CAN1 INT |
| 19 | GPIO10 (SPI0 MOSI) | ADC SDI、スイッチ IC SI |
| 20 | GND | GND |
| 21 | GPIO9 (SPI0 MISO) | ADC SDO、スイッチ IC SO |
| 22 | GPIO25 | CAN0 INT |
| 23 | GPIO11 (SPI0 SCLK) | ADC SCLK、スイッチ IC SCLK |
| 24 | GPIO8 (SPI0 CE0) | ADC CS |
| 25 | GND | GND |
| 26 | GPIO7 (SPI3 SCLK) | GNSS CLK |
| 27 | GPIO0 (ID_SD) | ID EEPROM |
| 28 | GPIO1 (ID_SC) | ID EEPROM |
| 29 | GPIO5 (SPI3 MISO) | GNSS MISO |
| 30 | GND | GND |
| 31 | GPIO6 (SPI3 MOSI) | GNSS MOSI (JP4 で切り離し) |
| 32 | GPIO12 | 余り (メインコネクタ) |
| 33 | GPIO13 | スイッチ IC INT |
| 34 | GND | GND |
| 35 | GPIO19 (SPI1 MISO) | CAN0・CAN1 SDO |
| 36 | GPIO16 | 余り (メインコネクタ) |
| 37 | GPIO26 | スイッチ IC CS |
| 38 | GPIO20 (SPI1 MOSI) | CAN0・CAN1 SDI |
| 39 | GND | GND |
| 40 | GPIO21 (SPI1 SCLK) | CAN0・CAN1 SCK |

余りは GPIO2、GPIO3、GPIO12、GPIO16 の 4 本。GPIO2・GPIO3 は I2C1 として外付け機器に使える。

## バスの割り当て

| バス | デバイス | 備考 |
|---|---|---|
| SPI0 | ADC (CS = GPIO8)、スイッチ IC (CS = GPIO26) | どちらも SPI モード 1 |
| SPI1 | CAN0 (CS = GPIO18、INT = GPIO25)、CAN1 (CS = GPIO17、INT = GPIO24) | MCP2518FD ×2 |
| SPI3 | GNSS (CS = GPIO4) | SPI0 の CE1 (GPIO7) は使わない |
| UART0 | GNSS | ジャンパで ZED の UART2 か UART1 |

- CAN トランシーバの STB はジャンパで常時動作に固定する (DEBIX 版と同じ)。MCP2518FD の XSTBY は、Raspberry Pi のカーネルが rpi-7.0.y まで駆動しないため使わない。
- MCP2518FD は 40 MHz の発振器 1 個を 2 個で共用する。
- SPI0 の CE1 と SPI3 の SCLK がどちらも GPIO7 なので、`dtoverlay=spi0-1cs` を指定する。
- RP1 の SPI は Linux ドライバ (`spi_dw`) で SPI モード 1 に対応している。
- CAN0 INT を GPIO25 にしたのは、既存の `kmm-yocto/kas/rpi5.yml` の設定と同じにするため。
- RTC は載せない (Pi 5 本体に RTC がある)。

## ジャンパ

| ジャンパ | 既定 | 切替後 |
|---|---|---|
| JP1: ZED D_SEL (47 番) と GND | 閉 (SPI モード) | 開 (UART モード) |
| JP2: GPIO15 (RXD0) のつなぎ先 | ZED TXD2 (27 番) | ZED TXD1 (42 番) |
| JP3: GPIO14 (TXD0) のつなぎ先 | ZED RXD2 (26 番) | ZED RXD1 (43 番) |
| JP4: GPIO6 (SPI3 MOSI) と ZED 43 番 | 閉 | 開 (UART モード時) |
| CAN 終端 (ch0 / ch1) | 閉 (120 Ω あり) | 開 |

## 未確認の点

- 5V ピン 2 本の電流定格は公式資料に記載が無い (HAT+ 仕様には 3 A と 5 A の給電クラスがあるだけ)
- ID EEPROM の `current_supply` による給電能力の申告は、仕様書 PDF には無く、公式ツール (eeptools) とブートローダのリリースノートに基づく。実機では未確認
