# DEBIX i.MX8MP 汎用 HAT 設計メモ

設計を始める前 (2026-10) に書いた最初のメモで、経緯を残すために置いてある。今の内容は `docs/spec.md` が正で、食い違う所は `docs/spec.md` の 6 章にまとめてある。

更新: 2026-10-05

## 1. 目的

DEBIX i.MX8M Plus 系 SBC 向けの汎用 HAT として、以下を1枚に統合する。

-   CAN ×2
-   GNSS（u-blox ZED-F9 / ZED-X20 系を想定）
-   ADC（ADS8688A モジュール）
-   RTC
-   将来的な車両データロガー / 制御用途を想定
-   絶縁は基本的に不要
-   GNSS は高精度・高更新レートを活かせる構成とする

------------------------------------------------------------------------

## 2. CAN

### 2.1 CAN コントローラ

i.MX8MP 内蔵 CAN コントローラを2ch使用する。

外付け CAN コントローラは置かず、HAT 側には CAN
トランシーバと保護回路を実装する。

### 2.2 CAN トランシーバ

採用候補:

-   **TCAN1044AVDDFRQ1 ×2**
-   TI TCAN1044A-Q1
-   DDF = SOT-23-THIN-8

電源:

-   VCC = 5 V
-   VIO = 3.3 V（DEBIX I/O 電圧）
-   GND = 共通

VIO はトランシーバから出る電源ではなく、外部から入力するロジック電源。

### 2.3 MCU 接続

基本:

``` text
i.MX8MP                TCAN1044AV

CAN_TX  -------------> TXD
CAN_RX  <------------- RXD
GPIO    -------------> STB

3.3V    -------------> VIO
5V      -------------> VCC
GND     -------------- GND
```

TXD/RXD は基本的に直結可能。

必要なら 22～47 Ω 程度のシリーズ抵抗用フットプリントを設け、通常は 0 Ω
または DNP とする。

### 2.4 デカップリング

各 TCAN1044AV の近傍:

-   VCC-GND: 100 nF
-   VIO-GND: 100 nF

5 V 電源入口側に共有バルク:

-   1～4.7 µF 程度

### 2.5 CAN バス保護

各 CAN ch に TVS を1個配置。

候補:

-   **Littelfuse SM24CANB-02HTG**

配置:

``` text
Connector
   |
   +--- TVS --- GND
   |
  CMC (optional)
   |
TCAN1044AV
```

TVS は CANH/CANL に対するサージ・ESD保護。

CMC（Common Mode
Choke）はコモンモードノイズ低減用。必須ではないため、フットプリントだけ設けて
DNP 運用も可能。

### 2.6 終端

各 CAN ch 独立で切替可能にする。

候補:

-   120 Ω 単純終端
-   Split termination
    -   60 Ω
    -   60 Ω
    -   中点から 4.7 nF 程度で GND

ジャンパ / DIP / 0 Ω 等で有効・無効を切替可能にする。

### 2.7 TCAN1044AV DDF フットプリント

TI 推奨 land pattern を優先する。

目安:

-   Pad: 約 1.05 × 0.45 mm
-   Pitch: 0.65 mm
-   X center: ±1.30 mm
-   Y center: ±0.975 / ±0.325 mm

Altium Footprint Wizard の自動生成形状より、TI datasheet / package
drawing の推奨 land pattern を基準に手修正する。

------------------------------------------------------------------------

## 3. ADC

別途設計済みの **ADS8688A モジュール**を HAT 上に搭載する想定。

主な仕様:

-   ADS8688A
-   8 ch
-   16 bit
-   SPI
-   20 × 20 mm キャステレーションモジュール
-   5 V / 3.3 V 入力
-   AIN RC:
    -   1 kΩ series
    -   1 nF AIN_P-AIN_GND
-   SDO にシリーズ抵抗
-   AVDD / DVDD に FB + デカップリング
-   AGND / DGND はモジュール内で分離し、外部側で統合する設計方針

想定処理例:

``` text
ADS8688A
16 kHz sampling
    |
16 sample average
    |
1 kHz control/data
```

GNSS 用 SPI と同じコントローラを共有するか、i.MX8MP の別 SPI
を使用するかは DEBIX の最終ピンアサインで決定する。

------------------------------------------------------------------------

## 4. RTC

### 4.1 RTC 候補

**Micro Crystal RV-3028-C7**

理由:

-   I²C
-   水晶内蔵
-   非常に低いバックアップ電流
-   バックアップ電源自動切替
-   Linux RTC として扱いやすい
-   UNIX time counter
-   工場校正済み

インターネット接続および GNSS 搭載機なので、高価な温度補償 RTC
は必須ではない。

### 4.2 接続

最低限:

``` text
RV-3028-C7

VDD      -> 3.3V
VBACKUP  -> Backup rail
VSS      -> GND
SDA      -> i.MX8MP I2C
SCL      -> i.MX8MP I2C
```

オプション:

-   INT -\> GPIO
-   CLKOUT -\> NC または test pad
-   EVI -\> NC または test pad

Linux を RTC の owner とする。

RTOS 等を併用する場合も、複数 OS が独立して RTC
を書き換えないようにし、基本的に Linux から時刻を配布する。

------------------------------------------------------------------------

## 5. GNSS

### 5.1 対象モジュール

ZED 系の共通 HAT を意識する。

主候補:

  Module     用途                       DR/IMU 特徴
  ---------- ------------------------ -------- -----------------
  ZED-F9P    高精度 RTK                     No 定番 F9
  ZED-F9R    高精度 DR                     Yes GNSS + IMU
  ZED-F9K    Automotive DR                 Yes 車載向け
  ZED-X20P   All-band 高精度測位            No 最大 25 Hz GNSS
  ZED-X20D   Position + Heading             No Dual antenna
  ZED-X20K   All-band Automotive DR        Yes X20 世代 DR

X20 系は F9 系と同じ ZED form factor を採用しており、特に F9P → X20P は
pin-to-pin migration を意識した設計になっている。

ただし全 ZED-F9 / X20 variant
が完全に同一機能・同一ピン用途とは限らないため、最終 BOM ごとに pin
compatibility を確認する。

### 5.2 X20P と X20D

**X20P**

-   1 antenna
-   高精度 position
-   RTK / PPP / PPP-RTK
-   最大 25 Hz GNSS navigation
-   IMU/DRなし

**X20D**

-   2 antenna
-   Position + absolute heading
-   停止中でも heading を取得可能
-   IMU/DRではなく GNSS carrier phase による heading

車両に前後または左右にアンテナを配置すると、車体 heading
を直接計測できる。

### 5.3 GNSS 更新レート

重要なのは「GNSSそのものの測位レート」と「IMU補間後の navigation output
rate」を区別すること。

代表例:

-   ZED-F9P: 最大約 5 Hz GNSS
-   ZED-F9R: GNSS主体は低レート、高レート出力は DR / sensor fusion
-   ZED-X20P: 最大 **25 Hz**
-   ZED-X20D: 高レート position + dual-antenna heading
-   X20K/F9R/F9K: 高レート navigation output の一部は IMU/DR 融合

データロガーとして生の GNSS 測位を高レート取得するなら X20 世代が有利。

------------------------------------------------------------------------

## 6. ZED-X20P ホストインターフェース

### 6.1 UART

25 Hz の NAV-PVT 程度なら UART で十分。

例:

``` text
100 byte/message × 25 Hz
≈ 2.5 kB/s
```

UART の候補 baud:

-   460800
-   921600
-   より高速な設定も可能

ただし RAWX / SFRBX / NAV-SAT / NAV-SIG / debug
等を大量に有効化すると帯域が増える。

### 6.2 SPI

汎用 HAT としては **SPI をメイン GNSS
インターフェースにする方向を優先**する。

理由:

-   X20P の最大性能を活かしやすい
-   RAW GNSS 等を大量に取得しても帯域に余裕を持たせられる
-   組み込み用途では host polling 自体は問題ではない

構成:

``` text
i.MX8MP                    ZED-X20P

SPI_SCLK  ---------------> SCK
SPI_MOSI  ---------------> SDI
SPI_MISO  <--------------- SDO
SPI_CS    ---------------> CS

D_SEL -------------------- LOW
```

X20P は SPI Peripheral、i.MX8MP は SPI Controller。

### 6.3 UART2 を補助経路として残す

SPI をメインにしても UART2 は独立して使用可能。

推奨:

``` text
ZED-X20P
   |
   +-- SPI ------ i.MX8MP SPI
   |              Main GNSS data
   |
   +-- UART2 ---- i.MX8MP UART
   |              Debug / auxiliary / corrections
   |
   +-- TIMEPULSE -> GPIO / PPS
   |
   +-- EXTINT <--- GPIO
```

これにより、GNSS の高帯域通信と UART の扱いやすさを両立する。

### 6.4 I²C

ZED-X20P の I²C は外部センサ接続用 Master ではない。

X20P 自身が I²C Peripheral となり、

-   UBX
-   NMEA
-   RTCM

等をホストと通信するためのホストインターフェース。

今回の HAT では SPI + UART2 を使うため、GNSS 用 I²C の優先度は低い。

### 6.5 USB

X20P は USB も持つ。

帯域面では有力だが、恒常的な車載 HAT のメイン通信経路としては SPI/UART
の方を優先する。

USB は必要なら test / service 用として検討する。

------------------------------------------------------------------------

## 7. ZED-X20P その他の配線

### 電源

``` text
VCC      -> 3.3V
V_BCKP   -> shared backup rail
GND      -> GND plane
```

VCC の複数電源ピンはすべて接続する。

### 制御・時刻同期

``` text
TIMEPULSE -> i.MX8MP GPIO / PPS
EXTINT    <- i.MX8MP GPIO
RESET_N   <- i.MX8MP GPIO
SAFEBOOT_N -> 通常未使用
```

**TIMEPULSE は必ずホスト側へ配線しておく。**

CAN / ADC / GNSS を同一時間軸でログするため、PPS
をハードウェアタイムスタンプに利用できる構成が望ましい。

### RF

``` text
ZED RF_IN
    |
  50 Ω
    |
 u.FL / SMA
    |
GNSS antenna
```

X20P の all-band 性能を活かすため、アンテナおよび RF
経路も対応帯域を考慮する。

アクティブアンテナを使用する場合は VCC_RF / antenna supervision 周辺を
u-blox の reference design に従って設計する。

------------------------------------------------------------------------

## 8. SparkFun GNSS Flex pHAT からの参考点

SparkFun の ZED-X20P + IM19 GNSS Flex pHAT は、汎用 SBC
接続を重視して以下を外部へ出している。

-   UART1
-   UART2
-   I²C
-   USB
-   TIMEPULSE
-   EXTINT

SPI は主インターフェースとして採用していない。

ただし SparkFun は Raspberry Pi / Jetson / Pixhawk / PC
等への幅広い接続性を優先した製品であり、今回の DEBIX 専用 HAT
とは設計目的が異なる。

今回の HAT では、

**SPI main + UART2 auxiliary + PPS**

を有力構成とする。

------------------------------------------------------------------------

## 9. GNSS / RTC 共通バックアップ電源

RTC と GNSS の V_BCKP を共通化することを検討。

対象例:

-   RV-3028-C7
-   ZED-X20P
-   ZED-F9P/F9R 等

概ね 3 V 付近の共通バックアップ rail を作れる可能性が高いが、採用する
GNSS variant ごとに V_BCKP 範囲を確認する。

重要:

RTC のバックアップ電流は非常に小さいが、GNSS の V_BCKP は数十 µA
級になるため、バックアップ時間はほぼ GNSS が決める。

例:

``` text
GNSS backup current ≈ 30～50 µA
RTC backup current  ≈ 数十 nA
```

そのため RTC 単独なら supercap でも長時間保持できるが、GNSS と共有すると
1 F 程度でも保持時間は時間単位になる。

概算:

``` text
t = C × ΔV / I

C = 1 F
ΔV = 1.35 V
I = 45 µA

t ≈ 8.3 h
```

数日～数週間保持したい場合は rechargeable coin cell / primary coin cell
の方が現実的。

候補:

-   CR1220: primary, 約35 mAh級
-   ML1220: rechargeable
-   その他 ML 系 rechargeable coin cell

一次電池を使用する場合は充電・逆流が発生しないようにする。

GNSS と RTC を共有する場合、RV-3028 内蔵 trickle charger に GNSS
のバックアップまで依存させず、専用の backup rail / charge strategy
を用意する方向。

------------------------------------------------------------------------

## 10. 現時点の推奨ブロック構成

``` text
                         DEBIX i.MX8MP
                              |
          +-------------------+-------------------+
          |                   |                   |
       FDCAN1               FDCAN2              SPI
          |                   |                   |
    TCAN1044AV          TCAN1044AV          +----+-----+
          |                   |              |          |
      TVS / CMC           TVS / CMC      ADS8688A   ZED-X20x
          |                   |           module       |
        CAN1                CAN2                       +-- UART2
                                                       +-- PPS
                                                       +-- EXTINT
                                                       +-- RESET

                         I2C
                          |
                      RV-3028-C7

                Shared ~3V backup rail
                    |             |
                  RTC           GNSS
```

------------------------------------------------------------------------

## 11. 現時点での設計方針

1.  CAN は TCAN1044AVDDFRQ1 ×2。
2.  CAN 各chに TVS、CMC は optional footprint。
3.  ADS8688A は既設計のキャステレーションモジュールを使用。
4.  RTC は RV-3028-C7。
5.  GNSS footprint は ZED-F9 / ZED-X20 系の載せ替えを意識。
6.  GNSS の本命は ZED-X20 系。
7.  高レート生 GNSS 測位が重要なら X20P。
8.  Dual antenna heading が必要なら X20D。
9.  DR が必要なら X20K/F9R/F9K を検討。
10. GNSS-host のメイン通信は **SPI を優先**。
11. **UART2 を補助通信として残す**。
12. **TIMEPULSE/PPS は必ず i.MX8MP へ接続**。
13. GNSS I²C は優先度低。
14. RTC と GNSS の backup rail 共通化を検討。
15. バックアップ電源は GNSS の数十 µA 負荷を基準に設計する。

------------------------------------------------------------------------

## 12. 次に決める項目

-   DEBIX の実際の HAT connector pin assignment
-   ADS8688A と GNSS に割り当てる SPI controller
-   ZED-F9P/F9R/F9K/X20P/X20D/X20K の pin compatibility 表
-   最終 GNSS module
-   GNSS RF connector と active antenna 電源回路
-   GNSS/RTC backup rail の電池方式
-   CAN connector / termination switching
-   5 V / 3.3 V power tree
-   車載入力電源保護を HAT 内に持つか外部にするか
