# 部品とライブラリの対応

更新: 2026-11-23 (v2 の ADC の部品を追加)

選定した部品ごとに、発注型番、KiCad のシンボル、フットプリントをまとめる。「照合」は、フットプリントのランド寸法とピン番号をメーカーの図面と突き合わせたかどうか。

`hat:` と `hat_modules:` はこのリポジトリの `lib/` にあるライブラリ、それ以外は KiCad 10 の標準ライブラリ。`lib/` のシンボルはどちらも `tools/gen_symbols.py` がピン表から生成する (手で編集しない)。

## IC

| 部品 | 発注型番 | シンボル | フットプリント | 照合 |
|---|---|---|---|---|
| 降圧 | LM61460AASQRJRRQ1 | `hat:LM61460` | `hat:Texas_RJR0014A_VQFN-HR-14_4.0x3.5mm` | 済 (TI 図面 4223976/H の輪郭と一致) |
| 理想ダイオード制御 | LM74700QDBVRQ1 | `Power_Management:LM74700` | `Package_TO_SOT_SMD:SOT-23-6` | 未 |
| 逆接保護 MOSFET | DMT6007LFG-7 (JLC に在庫が無いので NVTFS5C670NLTAG に替える。DMT6008LFG はゲート耐圧 ±12 V で不可) | `Transistor_FET:DMT6008LFG` (S = 1〜3、G = 4、D = 5) | `Package_SON:Diodes_PowerDI3333-8` | 済 |
| 3.3V LDO | TPS7A8101DRB | `hat:TPS7A8101DRB` | `Package_DFN_QFN:Texas_DRB0008A` | 済 |
| 電流制限スイッチ | TPS2553DBVR | `hat:TPS2553DBV` | `Package_TO_SOT_SMD:SOT-23-6` | 未 |
| CAN トランシーバ | TCAN1044AVDDFRQ1 | `hat:TCAN1044AV` | `Package_TO_SOT_SMD:Texas_DDF0008A_SOT-8_1.6x2.9mm_P0.65mm` | 済 (TI 図面 4222047/E と同一) |
| CAN 用 TVS | ESD2CANFD24DBZRQ1 | `Power_Protection:NUP2105L` (1・2 = 信号線、3 = GND) | `Package_TO_SOT_SMD:SOT-23` | 済 (ピン配置) |
| スイッチ入力 | TIC12400QDCPRQ1 | `hat:TIC12400-Q1` | `Package_SO:HTSSOP-38-1EP_4.4x9.7mm_P0.5mm_EP2.74x4.75mm_ThermalVias` | 済 |
| GNSS | ZED-X20P | `RF_GPS:ZED-F9P` (ピン互換) | `RF_GPS:ublox_ZED` | 未 (マニュアルの推奨寸法との照合が残る) |
| V_USB 用 LDO | TPS7A2033PDBVR | `Regulator_Linear:TPS7A20xxxDBV` | `Package_TO_SOT_SMD:SOT-23-5` | 未 |
| USB の ESD 保護 | TPD2E2U06DRLR | `Power_Protection:TPD2E2U06DRL` | `Package_TO_SOT_SMD:SOT-553` | 未 |
| RTC (DEBIX 版) | RV-3032-C7-32.768kHz-2.5ppm-TA-QA (RV-3028-C7 の在庫が無いので替えた。2026-11-19) | `hat:RV-3032-C7` (`gen_symbols.py` が KiCad の RV-3028-C7 の記号を写し、ピン番号だけ付け替える) | `Package_SON:MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm` | 未 (ピン番号はデータシートのブロック図と照合済み。ランドは未照合) |
| CAN コントローラ (Pi 5 版) | MCP2518FDT-E/QBB | `hat:MCP2518FD_QBB` (ピン番号は標準の `Interface_CAN_LIN:MCP2518FD-xQBB` と同じ。配線しやすいピン並びにしたもの) | `Package_DFN_QFN:DFN-14-1EP_3x4.5mm_P0.65mm_EP1.65x4.25mm` | 未 |
| 40 MHz 発振器 (Pi 5 版) | SiT8924BA-22-33E-40.000000 | `Oscillator:SiT8008xx-2x-xxE` | `Oscillator:Oscillator_SMD_SiT_PQFN-4Pin_3.2x2.5mm` | 済 |
| ID EEPROM (Pi 5 版) | CAT24C32YI-GT3 | `Memory_EEPROM:CAT24C256` (ピン互換) | `Package_SO:TSSOP-8_4.4x3mm_P0.65mm` | 未 |
| ADC モジュール | (自作モジュール) | `hat_modules:ADS8688A_Module` | `hat:ADS8688A_Module` | 済 (Altium の PcbLib と全パッド一致) |
| ADC (v2 だけ。2026-11-23) | ADS8688AIDBTR (C2670630。JLC・LCSC とも在庫 31 個、$14.4)。ALARM を使わないので ADS8688IDBTR (C527390。JLC 7444 個 / LCSC 7338 個、$9.2〜9.5) でも同じ基板で動く | `hat:ADS8688A` (ピン番号はデータシート SBAS680 の DBT のピン表。KiCad 標準の `Analog_ADC:ADS8688` と同じ番号) | `Package_SO:TSSOP-38_4.4x9.7mm_P0.5mm` | 未 (ランドは KiCad 標準。TI の図面 MPDS368 との照合が残る) |

## 受動部品・保護部品

| 部品 | 発注型番 | フットプリント | 照合 |
|---|---|---|---|
| ヒューズ | 0452004.MRL (DEBIX 版) / 0452005.MRL (Pi 5 版) | `Fuse:Fuse_Littelfuse-NANO2-451_453` | 済 |
| 12V 入力 TVS | SMBJ24CA (代替 TPSMB2616CA) | `Diode_SMD:D_SMB` | 未 |
| 入力 EMI フィルタ | BLM31KN121SH1 (120 Ω / 100 MHz、6 A、9 mΩ) | `Inductor_SMD:L_1206_3216Metric` | 未 |
| 5V → 降圧入力のショットキー | PMEG4010EH (40 V、1 A) | `Diode_SMD:D_SOD-123F` | 未 |
| 入力の電解コンデンサ | 47 µF 50 V、6.3×7.7 mm (型番は未選定) | `Capacitor_SMD:CP_Elec_6.3x7.7` | 未 |
| アンテナ給電のトランジスタ | BC857B ×2 | `Package_TO_SOT_SMD:SOT-23` | 未 |
| インダクタ 4.7 µH | 74439346047 (JLC に在庫が無いので XAL6060-472MEC、次点 SRP6050CA-4R7M に替える) | `Inductor_SMD:L_Wuerth_XHMI-6060` | 済 |
| バックアップ電池 | MS621T-FL11E | `hat:Battery_Seiko_MS621T-FL11E_HandSolder` (1 = +、2 = −) | 済 (カタログの端子図から作成。推奨ランドは非公開) |
| 充電用ショットキー | BAS70H | `Diode_SMD:D_SOD-123F` | 未 |
| アンテナのバイアス用インダクタ | LQG15HS47NJ02 | `Inductor_SMD:L_0402_1005Metric` | 未 |
| フェライトビーズ | BLM15HB121SH1 | `Inductor_SMD:L_0402_1005Metric` | 未 |
| スイッチ入力の ESD 用コンデンサ | 15 nF 50 V X7R、0402 (型番は未選定。例: GRM155R71H153KA12) | `Capacitor_SMD:C_0402_1005Metric` | 未 |

v2 の ADC (モジュールをやめて直接載せた分。2026-11-23)。在庫は同じ日に見た数。「JLC」は実装用の在庫 (jlcsearch の検索)、「LCSC」は通販の在庫
(LCSC の製品ページ)。jlcsearch に数字が無い部品は LCSC の在庫だけを書いた (JLC の実装用の在庫は未確認)。

| 部品 | 発注型番 (LCSC の番号) | 在庫 | フットプリント | 照合 |
|---|---|---|---|---|
| 入力の 1 kΩ (4 素子のアレイ ×4) | 4D02WGF1001TCE (C2769475、1 %)。代替 YC124-FR-071KL (C728712) | JLC 45392 / LCSC 45350。代替は JLC 8015 | `Resistor_SMD:R_Array_Convex_4x0402` | 未 |
| 入力の 10 nF ×8 (C0G、0402) | CGA0402C0G103J250GT (C36911359、HRE、25 V、±5 %)。代替 GRM1555CYA103JE01D (C1518210、村田、35 V) | JLC 8805 / LCSC 8805。代替は LCSC 8840 (JLC は未確認) | `Capacitor_SMD:C_0402_1005Metric` | 未 |
| REFCAP の 22 µF | CL21A226MAQNNNE (C45783、25 V X5R、0805、JLC の Basic) | LCSC 223280 | `Capacitor_SMD:C_0805_2012Metric` | 未 |
| REFIO の 10 µF | CL10A106MA8NRNC (C96446、25 V X5R、0603)。モジュールは GRT188R61E106ME13D (検索に出ない) | LCSC 546760 | `Capacitor_SMD:C_0603_1608Metric` | 未 |
| AVDD・DVDD の 10 µF | CL05A106MP5NUNC (C315248、10 V X5R、0402) | LCSC 758680 | `Capacitor_SMD:C_0402_1005Metric` | 未 |
| AVDD・REFCAP の 1 µF | CL05A105KA5NQNC (C52923、25 V X5R、0402、JLC の Basic) | LCSC 361500 | `Capacitor_SMD:C_0402_1005Metric` | 未 |
| AVDD のフェライトビーズ | BLM15AG601SN1D (C76884、600 Ω / 100 MHz、300 mA、0.52 Ω) | JLC 617176 / LCSC 576700 | `Inductor_SMD:L_0402_1005Metric` | 未 |
| SDO の 22 Ω | 0402WGF220JTCE (C25092、JLC の Basic) | LCSC 2374900 | `Resistor_SMD:R_0402_1005Metric` | 未 |

10 nF の C0G は 0603 だと LCSC の在庫が 0 だった (CC0603JRNPO9BN103、GRM1885C1H103JA01D)。0402 のほうが手に入る。

## コネクタ

| 部品 | 発注型番 | シンボル | フットプリント | 照合 |
|---|---|---|---|---|
| メイン | Harwin G125-MV15005L1P | `Connector_Generic:Conn_02x25_Top_Bottom` | `Connector_Harwin:Harwin_Gecko-G125-MVX5005L1X_2x25_P1.25mm_Vertical` | 済 |
| GNSS USB | GCT USB4145-03-0230-C | `Connector:USB_C_Receptacle_USB2.0_16P` | `hat:USB_C_Receptacle_GCT_USB4145-03-xxxx-C_16P_TopMnt_Vertical` | 済 (GCT 図面 rev A2 の寸法から作成) |
| GNSS アンテナ (基板端) | Samtec SMA-J-P-H-ST-EM1 | `Connector:Conn_Coaxial` | `Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-EM1_EdgeMount` | 済 |
| GNSS アンテナ (垂直) | Würth 60312002114503 | `Connector:Conn_Coaxial` | `Connector_Coaxial:SMA_Wurth_60312002114503_Vertical` | 済 |
| DEBIX の J2 の相手 | 2×20、2.0 mm ピッチのソケット | `Connector_Generic:Conn_02x20_Odd_Even` | `Connector_PinSocket_2.00mm:PinSocket_2x20_P2.00mm_Vertical` | 未 |
| デバッグ UART (DEBIX 版) | 1×6、1.27 mm ピッチのピンヘッダ | `Connector_Generic:Conn_01x06` | `Connector_PinHeader_1.27mm:PinHeader_1x06_P1.27mm_Vertical` | 未 |
| Pi 5 の 40 ピンの相手 | 2×20、2.54 mm ピッチのソケット | `Connector_Generic:Conn_02x20_Odd_Even` | `Connector_PinSocket_2.54mm:PinSocket_2x20_P2.54mm_Vertical` | 未 |

## コネクタの相手側 (ハーネス)

| コネクタ | ハウジング | 端子 | 適合電線 |
|---|---|---|---|
| メイン (Gecko) | G125-2045096L0 | G125-0010005 (26 AWG) / G125-0020005 (28〜32 AWG) | 26〜32 AWG。1 端子 2 A (全ピン通電時) |

Gecko の圧着には専用工具が必要 (圧着 Z125-900、ポジショナ Z125-901、抜き差し Z125-902)。ラッチの耐久は 100 回。

## 注意点

- **USB-C のシェル**: パッド名は `SH` (KiCad のシンボルと同じ)。固定脚 4 本を基板に貫通させてはんだ付けする。型番末尾 0230 は脚の長さ 2.3 mm で、1.6 mm 厚の基板を貫通する。固定脚のスロット幅 0.6 mm は基板メーカーの加工可否を確認する。
- **TPS7A8101**: 標準の `VSON-8-1EP_3x3mm...EP1.65x2.4mm` は別の品種向けで、放熱パッドが合わない。`Texas_DRB0008A` を使う。
- **MS621T**: リフロー不可。フットプリントにペースト層は無く、部品配置ファイルからも除外してある。− 側のタブは電池の下を通るので、その下に露出した銅箔やビアを置かない。
- **Gecko のラッチ用スロット**: 標準フットプリントではめっき無し。ラッチの爪は位置決めだけで、はんだ固定にはならない。
- **DMT6007LFG**: フットプリントのドレインはパッド 5 の 1 個だけ (6〜8 番は無い)。
