# 部品とライブラリの対応

更新: 2026-11-29 (メインコネクタ JST PUD と電源のコネクタ JST XA、CAN の RXD の 220 pF を追加)。2026-11-27 に、外部用 3.3 V のトラッキング LDO と UART2 の抵抗を追加。2026-12-21 に、この基板 (`pcb/hat-v1/`) に載らない部品 (2026-10 の最初の基板だけの部品など) を表から外した

選定した部品ごとに、発注型番、KiCad のシンボル、フットプリントをまとめる。「照合」は、フットプリントのランド寸法とピン番号をメーカーの図面と突き合わせたかどうか。

`hat:` はこのリポジトリの `pcb/lib/` にあるライブラリ (`hat.kicad_sym` と `hat.pretty/`)、それ以外は KiCad 10 の標準ライブラリ。`hat.kicad_sym` のシンボルは `pcb/tools/gen_symbols.py` がピン表から生成する (手で編集しない)。

2026-10 の最初の基板 (2026-12-21 に消した。git のタグ `before-reorg-2026-12-21` に残る) だけで使った部品は、このファイルの最後の節。

## IC

| 部品 | 発注型番 | シンボル | フットプリント | 照合 |
|---|---|---|---|---|
| 降圧 | LM61460AASQRJRRQ1 | `hat:LM61460` | `hat:Texas_RJR0014A_VQFN-HR-14_4.0x3.5mm` | 済 (TI 図面 4223976/H の輪郭と一致) |
| 理想ダイオード制御 | LM74700QDBVRQ1 | `Power_Management:LM74700` | `Package_TO_SOT_SMD:SOT-23-6` | 未 |
| 逆接保護 MOSFET | onsemi NVTFS5C670NLTAG (C900529。2026-12-20 に回路図の型番を替えた。それまでの Diodes DMT6007LFG-7 は JLC に在庫が無い。DMT6008LFG はゲート耐圧 ±12 V で不可) | `Transistor_FET:DMT6008LFG` (S = 1〜3、G = 4、D = 5) | `hat:onsemi_WDFN-8_3.3x3.3mm_P0.65mm_CASE511AB` (自作。2026-12-21。onsemi の外形図 98AON30561E の推奨ランド。それまでの `Package_SON:Diodes_PowerDI3333-8` との違い: ドレインの左右に耳 0.55 × 0.57 mm、ドレインの上の辺が 0.10 mm ソース寄り、1〜4 番は 0.66 mm 長。耳の上下の位置は、図の中心を全高 3.60 mm の真ん中とみなして決めた。`pcb/tools/gen_footprints.py` で作る) | 済 |
| 3.3V LDO | TPS7A8101DRB | `hat:TPS7A8101DRB` | `Package_DFN_QFN:Texas_DRB0008A` | 済 |
| 電流制限スイッチ | TPS2553DBVR | `hat:TPS2553DBV` | `Package_TO_SOT_SMD:SOT-23-6` | 未 |
| CAN トランシーバ | TCAN1044AVDDFRQ1 | `hat:TCAN1044AV` | `Package_TO_SOT_SMD:Texas_DDF0008A_SOT-8_1.6x2.9mm_P0.65mm` | 済 (TI 図面 4222047/E と同一) |
| CAN 用 TVS | ESD2CANFD24DBZRQ1 | `Power_Protection:NUP2105L` (1・2 = 信号線、3 = GND) | `Package_TO_SOT_SMD:SOT-23` | 済 (ピン配置) |
| スイッチ入力 | TIC12400QDCPRQ1 | `hat:TIC12400-Q1` | `Package_SO:HTSSOP-38-1EP_4.4x9.7mm_P0.5mm_EP2.74x4.75mm_ThermalVias` | 済 |
| GNSS | ZED-X20P | `RF_GPS:ZED-F9P` (ピン互換) | `hat:ublox_ZED-X20P` (自作。2026-12-21。KiCad 標準の `RF_GPS:ublox_ZED` をもとに、u-blox の手引き UBXDOC-963802114-12901 R05 の表 71・72 に合わせた: 長い辺の列の銅の中心を 7.50 → 7.45 mm、ペーストの開口は別に置いて、まわりのピン 1.55 × 0.75 mm (短い辺の列は中心を 0.05 mm 外)、中央の GND 1.05 mm 角。`pcb/tools/gen_footprints.py` で作る) | 済 (表 71・72 と寸法を照合) |
| V_USB 用 LDO | TPS7A2033PDBVR | `Regulator_Linear:TPS7A20xxxDBV` | `Package_TO_SOT_SMD:SOT-23-5` | 未 |
| USB の ESD 保護 | TPD2E2U06DRLR | `Power_Protection:TPD2E2U06DRL` | `Package_TO_SOT_SMD:SOT-553` | 未 |
| RTC | RV-3032-C7-32.768kHz-2.5ppm-TA-QA (RV-3028-C7 の在庫が無いので替えた。2026-11-19) | `hat:RV-3032-C7` (`gen_symbols.py` が KiCad の RV-3028-C7 の記号を写し、ピン番号だけ付け替える) | `hat:MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm_Recommended` (自作。2026-12-21。メーカーの推奨のパッド 0.8 × 0.5 mm、列の中心間 1.2 mm。標準の `Package_SON:MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm` は 0.95 × 0.65 mm、1.3 mm で、隣との間隔が 0.25 mm だった。`pcb/tools/gen_footprints.py`) | 未 (ピン番号はデータシートのブロック図と照合済み。ランドは未照合) |
| ADC (2026-11-23 から IC を直接載せる) | ADS8688AIDBTR (C2670630。JLC の実装用の在庫 40 個、$12.6)。ALARM を使わないので ADS8688IDBTR (C527390。在庫 2760 個、$9.2) でも同じ基板で動く | `hat:ADS8688A` (ピン番号はデータシート SBAS680 の DBT のピン表。KiCad 標準の `Analog_ADC:ADS8688` と同じ番号) | `Package_SO:TSSOP-38_4.4x9.7mm_P0.5mm` | 未 (ランドは KiCad 標準。TI の図面 MPDS368 との照合が残る) |

## 受動部品・保護部品

| 部品 | 発注型番 | フットプリント | 照合 |
|---|---|---|---|
| ヒューズ | 0452004.MRL (4 A) | `Fuse:Fuse_Littelfuse-NANO2-451_453` | 済 |
| 12V 入力 TVS | SMBJ24CA (代替 TPSMB2616CA) | `Diode_SMD:D_SMB` | 未 |
| 入力 EMI フィルタ | BLM31KN121SH1 (120 Ω / 100 MHz、6 A、9 mΩ) | `Inductor_SMD:L_1206_3216Metric` | 未 |
| 5V → 降圧入力のショットキー | PMEG4010EH (40 V、1 A) | `Diode_SMD:D_SOD-123F` | 未 |
| 入力の電解コンデンサ | 47 µF 50 V、6.3×7.7 mm (型番は未選定) | `Capacitor_SMD:CP_Elec_6.3x7.7` | 未 |
| アンテナ給電のトランジスタ | BC857B ×2 | `Package_TO_SOT_SMD:SOT-23` | 未 |
| インダクタ 4.7 µH | Coilcraft XAL6060-472MEC (C7421717。2026-12-20 に回路図の型番を替えた。それまでの Würth 74439346047 は JLC に在庫が無い)。次点 Bourns SRP6050CA-4R7M (C2047081) | `Inductor_SMD:L_Wuerth_XHMI-6060` (Würth 用の標準フットプリントのまま。XAL6060 も同じパッドに載る) | 済 |
| バックアップ電池 | MS621T-FL11E | `hat:Battery_Seiko_MS621T-FL11E_HandSolder` (1 = +、2 = −) | 済 (カタログの端子図から作成。推奨ランドは非公開) |
| 充電用ショットキー | BAS70H | `Diode_SMD:D_SOD-123F` | 未 |
| アンテナのバイアス用インダクタ | LQG15HS47NJ02 | `Inductor_SMD:L_0402_1005Metric` | 未 |
| フェライトビーズ | BLM15HB121SH1 | `Inductor_SMD:L_0402_1005Metric` | 未 |
| スイッチ入力の ESD 用コンデンサ | 15 nF 50 V X7R、0402 (型番は未選定。例: GRM155R71H153KA12) | `Capacitor_SMD:C_0402_1005Metric` | 未 |

APPS 用の抵抗 (2026-12-16): R605・R606 は 47 kΩ 1 % 0402 (品番は未定)。

ADC のまわりの部品 (モジュールをやめて直接載せた分。2026-11-23)。在庫は JLC の実装用の数で、JLCPCB の部品の一覧 (2026-11-22 付け。KiCad の MCP サーバーの
`download_jlcpcb_database` で取り込んだもの) から読んだ。同じ日に jlcsearch の検索で見た数は LCSC (通販) の在庫に近く、実装用の数とは合わなかった
(ADS8688IDBTR 7444 と 2760、YC124-FR-071KL 8015 と 8)。

| 部品 | 発注型番 (LCSC の番号) | JLC の実装用の在庫 | フットプリント | 照合 |
|---|---|---|---|---|
| 入力の 1 kΩ (4 素子のアレイ ×4) | 4D02WGF1001TCE (C2769475、1 %)。代替は 5 % の YC124-JR-071KL (C326869) か 4D02WGJ0102TCE (C25726)。1 % の YC124-FR-071KL は在庫 8 個で使えない | 46835 (代替 154693・133727) | `Resistor_SMD:R_Array_Convex_4x0402` | 未 |
| 入力の 10 nF ×8 (C0G、0402) | GRM1555CYA103JE01D (C1518210、村田、35 V、±5 %)。代替 CGA0402C0G103J250GT (C36911359、HRE、25 V) | 5340 (代替 2305)。0402 の C0G の 10 nF で在庫があるのはこの 2 品だけ | `Capacitor_SMD:C_0402_1005Metric` | 未 |
| REFCAP の 22 µF | CL21A226MAQNNNE (C45783、25 V X5R、0805、Basic) | 3360923 | `Capacitor_SMD:C_0805_2012Metric` | 未 |
| REFIO のコンデンサ (2026-11-26 から 22 µF 0805。REFCAP の 22 µF と同じ品 CL21A226MAQNNNE。右は前の 10 µF の品) | CL10A106MA8NRNC (C96446、25 V X5R、0603、Basic)。モジュールでは GRT188R61E106ME13D だった | 4819523 | `Capacitor_SMD:C_0603_1608Metric` | 未 |
| AVDD・DVDD の 10 µF | CL05A106MP5NUNC (C315248、10 V X5R、0402) | 415202 | `Capacitor_SMD:C_0402_1005Metric` | 未 |
| AVDD・REFCAP の 1 µF | CL05A105KA5NQNC (C52923、25 V X5R、0402、Basic) | 7514754 | `Capacitor_SMD:C_0402_1005Metric` | 未 |
| AVDD のフェライトビーズ | BLM15AG601SN1D (C76884、600 Ω / 100 MHz、300 mA、0.52 Ω) | 1305141 | `Inductor_SMD:L_0402_1005Metric` | 未 |
| SDO の 22 Ω | 0402WGF220JTCE (C25092、Basic) | 4043005 | `Resistor_SMD:R_0402_1005Metric` | 未 |

## コネクタ

| 部品 | 発注型番 | シンボル | フットプリント | 照合 |
|---|---|---|---|---|
| USB-C (2026-12-03) | GCT USB4105-GF-A-120 (横向き。JLC C5184243。2026-12-21 に USB4105-GF-A (C3020560、外装の脚 0.95 mm) から替えた: JLC に在庫が無く、脚の長さだけ違う -120 (脚 1.20 mm、同じランド。GCT の図面の品番の表) は jlcsearch で 5,366 個。-060 (脚 0.60 mm、C3025063) は 3,005 個) | `Connector:USB_C_Receptacle_USB2.0_16P` | `hat:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal_Tight` (標準ライブラリの写し。GND のパッド 4 つを 0.1 mm 短くした) | 済 |
| USB ハブ | WCH CH334P (JLC C5373042、46,801 個) | `hat:CH334P` (データシート V2.91 の図 1-1) | `Package_DFN_QFN:WCH_QFN-16-1EP_3x3mm_P0.5mm_EP1.8x1.8mm` | 済 (外形は 5.1 節: 3.0 mm 角、底のパッド 1.75 mm) |
| ハブの水晶 | 12 MHz、負荷容量 12 pF、3225 (YXC XL2EL89COI-111YLC-12M、JLC C5280578、36,025 個) | `Device:Crystal_GND24` | `Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm` | 未 (品のデータシートは読んでいない) |
| USB → UART 2 本 | WCH CH342F (JLC C2841530、1,785 個) | `hat:CH342F` (データシート 1E の 4 章) | `Package_DFN_QFN:QFN-24-1EP_4x4mm_P0.5mm_EP2.6x2.6mm` | 未 (データシートに外形図が無い。KiCad が同じ WCH の CH9102F に割り当てているものを使った) |
| ハブ・UART 変換の電源の抵抗 R520 | 2.2 Ω、0402 (JLC C2906903 など) | `Device:R` | `Resistor_SMD:R_0402_1005Metric` | - |
| GNSS アンテナ (2026-12-22 に、縁に挟む Samtec SMA-J-P-H-ST-EM1 から替えた) | Hirose U.FL-R-SMT-1(80) (JLC C88374) | `Connector:Conn_Coaxial` | `Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical` (標準ライブラリ) | 未 (Hirose の図面を開けず、ランドの寸法は照合していない。「No conductive traces in this area」の注記があることだけ検索で確かめ、本体の下の部品面は銅箔を置かない範囲にした) |
| DEBIX の J2 の相手 (J1) | Samtec SQT-120-01-L-D (2×20、2.0 mm ピッチのソケット、樹脂の高さ 6.35 mm。2026-12-22 に決めた。理由は `docs/mechanical.md`)。手はんだ | `Connector_Generic:Conn_02x20_Odd_Even` | `Connector_PinSocket_2.00mm:PinSocket_2x20_P2.00mm_Vertical` | 未 |

2026-11-26 から足した部品 (LVDS の貫通ソケットまわり、保護、コネクタの入れ替え)。在庫と型番は未確認のものを含む。

| 部品 | 発注型番 | フットプリント | 照合 |
|---|---|---|---|
| LVDS の貫通ソケット J5 | Samtec SQT-109-03-L-D (2 × 9、2.0 mm、樹脂 6.35 mm、ピン 5.28 mm)。Samtec の直販で買う (2026-12-22 に決めた。1 個 $3.01。Mouser にも在庫 40 個・¥500)。Digi-Key は 989 個からの取り寄せなので、いったん 2 × 10 の SQT-110-03-L-D から 2 本を抜く案にしたが、直販と Mouser で買えると分かって同じ日に戻した。手はんだ | `hat:PinSocket_2x09_P2.00mm_PassThrough` | 未 (樹脂の高さと足の長さは Samtec のカタログ F-226。ピンの位置は J10 の外形から計算) |
| J5 に挿すケーブル | Samtec TCSD-09 (2 × 9 の 2.0 mm IDC ソケット付きのフラットケーブル、18 芯。両端ソケットは TCSD-09-D-<長さ>-01-F-N)。2026-12-22 に、Samtec の直販で買う予定にした (1 本 $8.4〜11.7。Digi-Key は取り寄せで納期 5〜8 週、Mouser は 11 週)。挿入の深さは 2.87〜3.17 mm (カタログ F-226) で、J5 のピン (HAT の上に 3.68 mm) は奥に当たって 0.5 mm ほど浮く。ロックは無いので、ケーブルを近くで固定する。長さは未定 | — | 未 |
| SPI の直列抵抗 RN1 | 33 Ω × 4、0402 × 4 のアレイ (型番は未選定。例: 4D02WGJ0330TCE) | `Resistor_SMD:R_Array_Convex_4x0402` | 未 |
| 保護の直列抵抗 (2026-11-26) | 1 kΩ 0402: R5〜R9 (新規)、R302・R402 (0 Ω から変更)。ほかの 1 kΩ と同じ品 | `Resistor_SMD:R_0402_1005Metric` | 未 |
| トラッキング LDO (2026-11-27) | Infineon TLE4250-2G (C976300。JLC の実装用の在庫 6,443 個、$0.60。2026-11-26 に確認)。外部用 3.3 V の U203 | `hat:TLE4250-2G` (ピン番号はデータシート Rev. 1.0 の 3.2 節) | `hat:Infineon_PG-SCT595-5` (自作。データシートの図 3・図 4 から。5 番は幅 1.2 mm の足で、1 番と 2 番の向かいにまたがるので、標準の SOT-23-5 のランドでは足の半分しか載らない。ランドは幅 0.5 / 0.75 / 1.3 mm、長さ 1.1 mm) | 未 (実物との照合) |
| UART2 の保護の抵抗 (2026-11-27) | 1 kΩ 0402: R519 (新規)、R515 (100 Ω から変更)。10 kΩ 0402: R516 (1 kΩ から変更)。2026-11-30 に R515 を 100 Ω、R516 を 1 kΩ へ戻した (ZED の内部のプルアップで Low にならないため)。C208 は 4.7 µF 25 V 0603 (型番は未選定) | `Resistor_SMD:R_0402_1005Metric` | 未 |
| センサ用 5 V の理想ダイオード (2026-11-28) | U204: LM74700QDBVRQ1 (入力の U101 と同じ品)。Q201: AO3404A (C30010、30 V、VGS ±20 V、25 mΩ。JLC の実装用の在庫 15,171 個、$0.12。2026-11-26 に確認)。C209・C210: 100 nF 50 V 0402 (C107 と同じ品) | `Power_Management:LM74700`、`Transistor_FET:AO3400A` (1 G、2 S、3 D) | `Package_TO_SOT_SMD:SOT-23-6`、`Package_TO_SOT_SMD:SOT-23`、`Capacitor_SMD:C_0402_1005Metric` | 未 |
| メインコネクタ J901 (2026-11-29) | JST B40B-PUDSS (PUD、2.0 mm、2 × 20、挿入、上向き)。相手側: ハウジング PUDP-40V-S、端子 SPUD-001T-P0.5 (AWG 26〜22) か SPUD-002T-P0.5 (AWG 28〜24)。1 ピン 3 A (AWG 22)。手はんだ | `hat:JST_PUD_B40B-PUDSS_2x20_P2.00mm_Vertical_Tight` (KiCad 標準の写し。外形の西の余白だけ 0.25 mm) | 未 (JST の図面との照合が残る) |
| 電源のコネクタ J902 (2026-11-29) | JST B02B-XASK-1 (XA、2.5 mm、2 ピン、挿入、上向き、ボス無し。ボス付きの B02B-XASK-1-A は基板に位置決めの穴が要る)。相手側: ハウジング XAP-02V-1、端子 SXA-001T-P0.6 (AWG 28〜22) か SXA-01T-P0.6 (AWG 24〜20)。3 A (AWG 22・20)。ロック付き。手はんだ。はじめは XH の B2B-XH-A にして、同じ日に替えた | `Connector_JST:JST_XA_B02B-XASK-1_1x02_P2.50mm_Vertical` | 未 |
| CAN2 の分岐のコネクタ J903 (2026-12-20) | JST BM04B-GHS-TBT (GH、1.25 mm、4 ピン、面実装、上向き、ロック付き、1 A。JLC C161692)。相手は GHR-04V-S + SSHL-002T-P0.2 (AWG 30〜26。圧着済みのケーブルが売られている)。記号は `Connector_Generic_MountingPin:Conn_01x04_MountingPin`。面実装なので実装を頼める | `Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical` | 済 |
| CAN の RXD の並列コンデンサ C304・C404 (2026-11-29) | 220 pF 50 V C0G 0402。GCM1555C1H221JA16D (C126503、村田、JLC の実装用の在庫 8,742 個。2026-11-29 に手元の JLC の部品データベースで確認)。代替 TCC0402COG221J500AT (C2994655、49,569 個)。2026-12-21 の Codex のレビューでは、JLC の商品ページの表示が C126503 は 0、C2994655 は 43,182 だった (手元のデータベースの在庫の数は 11-29 から変わっておらず、古い見込み)。同じ日に jlcsearch で引き直して C126503 は 0、C2994655 は 43,150 だったので、**C2994655 (CCTC TCC0402COG221J500AT) で発注する**。基本部品には無い | `Capacitor_SMD:C_0402_1005Metric` | 未 |
| 降圧の入力 C105 | 4.7 µF 50 V、**0805** (GRM21BZ71H475KE15L、C437557、X7R。2026-12-22 に選んだ。C104 は 1206 のまま) | `Capacitor_SMD:C_0805_2012Metric` | 未 |
| 降圧の入力 C107 | 100 nF 50 V、**0402** (例: CL05B104KB54PNC、C307331、基本部品。C106 は 0603 のまま) | `Capacitor_SMD:C_0402_1005Metric` | 未 |

## コネクタの相手側 (ハーネス)

| コネクタ | ハウジング | 端子 | 適合電線 |
|---|---|---|---|
| メイン J901 (JST PUD) | PUDP-40V-S | SPUD-001T-P0.5 / SPUD-002T-P0.5 | AWG 26〜22 / AWG 28〜24。1 ピン 3 A (AWG 22) |
| 電源 J902 (JST XA) | XAP-02V-1 | SXA-001T-P0.6 / SXA-01T-P0.6 | AWG 28〜22 / AWG 24〜20。3 A (AWG 22・20) |
| CAN2 の分岐 J903 (JST GH) | GHR-04V-S | SSHL-002T-P0.2 | AWG 30〜26。1 A。圧着済みのケーブルが売られている |

## 注意点

- **TPS7A8101**: 標準の `VSON-8-1EP_3x3mm...EP1.65x2.4mm` は別の品種向けで、放熱パッドが合わない。`Texas_DRB0008A` を使う。
- **MS621T**: リフロー不可。フットプリントにペースト層は無く、部品配置ファイルからも除外してある。− 側のタブは電池の下を通るので、その下に露出した銅箔やビアを置かない。
- **NVTFS5C670NL (Q101)**: フットプリントのドレインは 5 番だけ (6〜8 番は無い)。

## 2026-10 の最初の基板だけで使った部品

この基板には載っていない。フットプリントとシンボルのうち自作の物 (`hat:ADS8688A_Module`、`hat_modules:ADS8688A_Module`、`hat:USB_C_Receptacle_GCT_USB4145-03-xxxx-C_16P_TopMnt_Vertical`) は、最初の基板と一緒に消した。

| 部品 | 発注型番 | シンボル | フットプリント | 照合 | この基板では |
|---|---|---|---|---|---|
| メインコネクタ | Harwin G125-MV15005L1P | `Connector_Generic:Conn_02x25_Top_Bottom` | `Connector_Harwin:Harwin_Gecko-G125-MVX5005L1X_2x25_P1.25mm_Vertical` | 済 | JST PUD の J901 (2026-11-29) |
| GNSS USB | GCT USB4145-03-0230-C | `Connector:USB_C_Receptacle_USB2.0_16P` | `hat:USB_C_Receptacle_GCT_USB4145-03-xxxx-C_16P_TopMnt_Vertical` | 済 (GCT 図面 rev A2 の寸法から作成) | 横向きの USB4105 (2026-12-03) |
| ADC モジュール | (自作モジュール) | `hat_modules:ADS8688A_Module` | `hat:ADS8688A_Module` | 済 (Altium の PcbLib と全パッド一致) | ADS8688AIDBTR を直接載せる (2026-11-23) |
| デバッグ UART | 1×6、1.27 mm ピッチのピンヘッダ | `Connector_Generic:Conn_01x06` | `Connector_PinHeader_1.27mm:PinHeader_1x06_P1.27mm_Vertical` | 未 | 無い。コンソール 2 本は USB の UART 変換 CH342F へ (2026-12-03) |

- **Gecko の相手側**: ハウジング G125-2045096L0、端子 G125-0010005 (26 AWG) / G125-0020005 (28〜32 AWG)。26〜32 AWG、1 端子 2 A (全ピン通電時)。圧着には専用工具が必要 (圧着 Z125-900、ポジショナ Z125-901、抜き差し Z125-902)。ラッチの耐久は 100 回。
- **Gecko のラッチ用スロット**: 標準フットプリントではめっき無し。ラッチの爪は位置決めだけで、はんだ固定にはならない。
- **USB4145 のシェル**: パッド名は `SH` (KiCad のシンボルと同じ)。固定脚 4 本を基板に貫通させてはんだ付けする。型番末尾 0230 は脚の長さ 2.3 mm で、1.6 mm 厚の基板を貫通する。固定脚のスロット幅 0.6 mm は基板メーカーの加工可否を確認する。
- **逆接保護 MOSFET とインダクタ**: DMT6007LFG-7 と Würth 74439346047 だった (どちらも JLC に在庫が無く、2026-12-20 に替えた。上の表)。
