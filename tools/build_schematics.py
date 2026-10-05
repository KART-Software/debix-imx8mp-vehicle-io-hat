#!/usr/bin/env python3
"""回路図を生成する。

    python3 tools/build_schematics.py            # 両方
    python3 tools/build_schematics.py debix      # DEBIX 版だけ
    python3 tools/build_schematics.py --check    # 作り直さず、ERC と照合だけ

共通シートは common/ に、最上位は debix/ と rpi5/ に書き出す。生成のたびに
シートを作り直し、最後に ERC を実行して、ネットリストがこのスクリプトの指定と
全ピンで一致するかを確かめる。回路の内容は docs/spec.md と docs/pinmap-*.md に
対応する。仕様との照合は tools/check_netlist.py で行う。

部品番号はシートごとに百の位で分ける (電源入力 1xx、3.3V 2xx、CAN 3xx/4xx、
GNSS 5xx、ADC 6xx、スイッチ入力 7xx、RTC 8xx、メインコネクタ 9xx)。基板側は
部品番号で部品を対応づけるので、既存の番号は変えない。
"""
import sys
from collections import defaultdict
from pathlib import Path

from netlist import export_netlist, read_netlist
from schlib import Mcp, Project, Sheet

ROOT = Path(__file__).resolve().parent.parent
COMMON = ROOT / "common"

# フットプリント
C0402 = "Capacitor_SMD:C_0402_1005Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
C1210 = "Capacitor_SMD:C_1210_3225Metric"
R0402 = "Resistor_SMD:R_0402_1005Metric"
R0603 = "Resistor_SMD:R_0603_1608Metric"
L0402 = "Inductor_SMD:L_0402_1005Metric"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
JP2 = "Jumper:SolderJumper-2_P1.3mm_Bridged_RoundedPad1.0x1.5mm"
JP3 = "Jumper:SolderJumper-3_P1.3mm_Bridged12_RoundedPad1.0x1.5mm"
TP = "TestPoint:TestPoint_Pad_D1.0mm"
BATT = "hat:Battery_Seiko_MS621T-FL11E_HandSolder"


def cap(s, ref, value, at, a, b, fp=C0402):
    s.part("Device:C", ref, value, fp, at, {1: a, 2: b})


def res(s, ref, value, at, a, b, fp=R0402, rot=0):
    s.part("Device:R", ref, value, fp, at, {1: a, 2: b}, rot=rot)


def testpoint(s, ref, name, at, net):
    s.part("Connector:TestPoint", ref, name, TP, at, {1: net})


def add_ports(s, ports):
    for name, shape, *_ in ports:
        s.port(name, shape)


# --- 電源入力: 12V → ヒューズ → 逆接保護 → TVS → 5.1V 降圧 --------------------

def power_in(directory, fuse_value):
    """ヒューズの定格が基板ごとに違うので、このシートだけは各プロジェクトのディレクトリに作る。"""
    s = Sheet(directory / "power_in.kicad_sch", 1)
    s.text("12V input: fuse, reverse-polarity protection (ideal diode), TVS, 5.1 V buck", (30, 14), 2.5)

    # 入力コネクタとヒューズ
    s.part("Connector_Generic:Conn_01x02", "J101", "12V_IN",
           "Connector_Molex:Molex_Nano-Fit_105309-xx02_1x02_P2.50mm_Vertical", (40, 40),
           {1: "VIN_RAW", 2: "GND"})
    s.part("Device:Fuse", "F101", fuse_value, "Fuse:Fuse_Littelfuse-NANO2-451_453", (60, 30),
           {1: "VIN_RAW", 2: "VIN_FUSED"}, rot=90)
    s.part("Device:D_TVS", "D101", "SMBJ24CA", "Diode_SMD:D_SMB", (72, 44),
           {1: "VIN_FUSED", 2: "GND"}, rot=90)

    # 理想ダイオード (LM74700 + N-ch MOSFET)。ソースが入力側、ドレインが出力側。
    s.part("Transistor_FET:DMT6008LFG", "Q101", "DMT6007LFG-7", "Package_SON:Diodes_PowerDI3333-8",
           (96, 30), {1: "VIN_FUSED", 2: "VIN_FUSED", 3: "VIN_FUSED", 4: "IDEAL_GATE", 5: "+12V"}, rot=90)
    s.part("Power_Management:LM74700", "U101", "LM74700QDBVRQ1", "Package_TO_SOT_SMD:SOT-23-6",
           (96, 56), {1: "IDEAL_VCAP", 2: "GND", 3: "VIN_FUSED", 4: "+12V", 5: "IDEAL_GATE", 6: "VIN_FUSED"})
    cap(s, "C101", "22n 50V", (84, 70), "VIN_FUSED", "GND", C0603)
    cap(s, "C102", "100n 50V", (108, 70), "IDEAL_VCAP", "VIN_FUSED", C0603)
    s.part("Device:C_Polarized", "C103", "47u 50V", "Capacitor_SMD:CP_Elec_6.3x7.7", (124, 44),
           {1: "+12V", 2: "GND"})

    # 降圧 LM61460 (400 kHz、5.1 V)
    s.part("hat:LM61460", "U102", "LM61460AASQRJRRQ1", "hat:Texas_RJR0014A_VQFN-HR-14_4.0x3.5mm",
           (176, 60), {8: "+12V", 12: "+12V", 7: "BUCK_EN", 6: "BUCK_RT", 1: "+5V",
                       10: "BUCK_SW", 14: "BUCK_CBOOT", 13: "BUCK_RBOOT", 4: "BUCK_FB",
                       5: "BUCK_PGOOD", 2: "BUCK_VCC", 3: "GND", 9: "GND", 11: "GND"})
    cap(s, "C104", "4.7u 50V", (140, 30), "+12V", "GND", C1206)
    cap(s, "C105", "4.7u 50V", (150, 30), "+12V", "GND", C1206)
    cap(s, "C106", "100n 50V", (160, 30), "+12V", "GND", C0603)
    cap(s, "C107", "100n 50V", (170, 30), "+12V", "GND", C0603)
    res(s, "R101", "100k", (140, 56), "+12V", "BUCK_EN")          # EN の分圧: 約 6.5 V で起動
    res(s, "R102", "24.3k", (140, 72), "BUCK_EN", "GND")
    res(s, "R103", "33.2k", (152, 78), "BUCK_RT", "GND")          # 400 kHz
    cap(s, "C108", "100n", (152, 94), "+5V", "GND")               # BIAS
    cap(s, "C109", "1u", (200, 86), "BUCK_VCC", "GND")
    res(s, "R104", "0", (204, 44), "BUCK_RBOOT", "BUCK_CBOOT", rot=90)   # 0〜100 Ω で立ち上がりを調整
    cap(s, "C110", "100n", (216, 52), "BUCK_CBOOT", "BUCK_SW")
    s.part("Device:L", "L101", "4.7u", "Inductor_SMD:L_Wuerth_XHMI-6060", (232, 40),
           {1: "BUCK_SW", 2: "+5V"}, rot=90)
    res(s, "R105", "100k", (228, 62), "+5V", "BUCK_FB")           # 5.1 V = 1.0 V x (1 + 100k/24.3k)
    res(s, "R107", "24.3k", (228, 78), "BUCK_FB", "GND")
    res(s, "R106", "1k", (240, 62), "+5V", "BUCK_FF")             # フィードフォワード 22 pF + 1 kΩ
    cap(s, "C111", "22p", (240, 78), "BUCK_FF", "BUCK_FB")
    res(s, "R108", "100k", (252, 62), "+5V", "BUCK_PGOOD")
    testpoint(s, "TP101", "PGOOD", (252, 78), "BUCK_PGOOD")
    cap(s, "C112", "47u 10V", (264, 44), "+5V", "GND", C1210)
    cap(s, "C113", "47u 10V", (274, 44), "+5V", "GND", C1210)
    cap(s, "C114", "47u 10V", (284, 44), "+5V", "GND", C1210)
    cap(s, "C115", "100n", (294, 44), "+5V", "GND")
    # 12V が無いまま 5V が外から入った場合に、降圧 IC の内蔵ダイオードを迂回させる
    s.part("Device:D_Schottky", "D102", "PMEG4010", "Diode_SMD:D_SOD-123F", (204, 20),
           {1: "+12V", 2: "+5V"})

    s.power("+12V", (120, 100))
    s.power("+5V", (132, 100))
    s.power("GND", (144, 112))
    s.flag("+12V", (120, 112))
    s.flag("+5V", (132, 112))
    s.flag("GND", (156, 112))
    s.flag("VIN_RAW", (40, 56))
    s.flag("VIN_FUSED", (60, 56))
    s.paper = "A3"
    return s, []


# --- 3.3V LDO と、外部向け電源出力の電流制限 -----------------------------------

def power_3v3():
    s = Sheet(COMMON / "power_3v3.kicad_sch", 2)
    s.text("3.3 V LDO and current-limited supply outputs for the main connector", (30, 14), 2.5)
    s.part("hat:TPS7A8101DRB", "U201", "TPS7A8101DRB", "Package_DFN_QFN:Texas_DRB0008A", (80, 50),
           {8: "+5V", 7: "+5V", 5: "+5V", 6: "LDO_NR", 1: "+3V3", 2: "+3V3", 3: "LDO_FB", 4: "GND", 9: "GND"})
    cap(s, "C201", "10u", (52, 44), "+5V", "GND", C0805)
    cap(s, "C202", "470n", (60, 66), "LDO_NR", "GND")
    res(s, "R201", "30.9k", (108, 44), "+3V3", "LDO_FB")          # 3.27 V = 0.8 V x (1 + 30.9k/10k)
    res(s, "R202", "10k", (108, 60), "LDO_FB", "GND")
    cap(s, "C203", "470n", (120, 44), "+3V3", "LDO_FB")
    cap(s, "C204", "10u", (132, 44), "+3V3", "GND", C0805)

    # センサ用 5V 出力 (約 0.52 A で制限)
    s.part("hat:TPS2553DBV", "U202", "TPS2553DBVR", "Package_TO_SOT_SMD:SOT-23-6", (80, 100),
           {1: "+5V", 3: "+5V", 5: "ILIM_5V", 6: "+5V_SENS", 4: "FAULT_5V", 2: "GND"})
    cap(s, "C205", "100n", (52, 96), "+5V", "GND")
    res(s, "R203", "49.9k", (60, 112), "ILIM_5V", "GND")
    cap(s, "C206", "4.7u", (108, 96), "+5V_SENS", "GND", C0603)
    res(s, "R205", "100k", (120, 96), "+3V3", "FAULT_5V")
    testpoint(s, "TP201", "FAULT_5V", (120, 110), "FAULT_5V")

    # 外部向け 3.3V 出力 (約 0.27 A で制限)
    s.part("hat:TPS2553DBV", "U203", "TPS2553DBVR", "Package_TO_SOT_SMD:SOT-23-6", (176, 100),
           {1: "+3V3", 3: "+3V3", 5: "ILIM_3V3", 6: "+3V3_EXT", 4: "FAULT_3V3", 2: "GND"})
    cap(s, "C207", "100n", (148, 96), "+3V3", "GND")
    res(s, "R204", "100k", (156, 112), "ILIM_3V3", "GND")
    cap(s, "C208", "4.7u", (204, 96), "+3V3_EXT", "GND", C0603)
    res(s, "R206", "100k", (216, 96), "+3V3", "FAULT_3V3")
    testpoint(s, "TP202", "FAULT_3V3", (216, 110), "FAULT_3V3")

    s.power("+5V", (40, 30))
    s.power("+3V3", (150, 30))
    s.power("GND", (40, 124))
    ports = [("+5V_SENS", "output", "R", "+5V_SENS"), ("+3V3_EXT", "output", "R", "+3V3_EXT")]
    add_ports(s, ports)
    return s, ports


# --- CAN: トランシーバ、ESD 保護、切替式の終端 ---------------------------------

def can_phy(ch):
    n = 2 + ch                                    # 部品番号の百の位 (ch1 → 3xx、ch2 → 4xx)
    s = Sheet(COMMON / f"can{ch}.kicad_sch", n)
    r = lambda prefix, k: f"{prefix}{n}{k:02d}"
    s.text(f"CAN ch{ch}: transceiver, ESD protection, switchable split termination", (50, 14), 2.5)
    s.part("hat:TCAN1044AV", r("U", 1), "TCAN1044AVDDFRQ1",
           "Package_TO_SOT_SMD:Texas_DDF0008A_SOT-8_1.6x2.9mm_P0.65mm", (120, 80),
           {1: "TXD_T", 4: "RXD_T", 8: "STB", 7: "CANH", 6: "CANL", 3: "+5V", 5: "+3V3", 2: "GND"})
    res(s, r("R", 1), "0", (88, 72), "TXD", "TXD_T", rot=90)
    res(s, r("R", 2), "0", (88, 84), "RXD", "RXD_T", rot=90)
    cap(s, r("C", 1), "100n", (112, 50), "+5V", "GND")
    cap(s, r("C", 2), "100n", (128, 50), "+3V3", "GND")
    # STB は内部プルアップ。ジャンパで GND に落として常時動作にする。
    s.part("Jumper:SolderJumper_2_Bridged", r("JP", 3), "STB", JP2, (96, 104), {1: "STB", 2: "GND"})
    s.part("Power_Protection:NUP2105L", r("D", 1), "ESD2CANFD24-Q1", SOT23, (184, 80),
           {1: "CANH", 2: "CANL", 3: "GND"})
    # 終端: 60.4 Ω x2 + 中点に 4.7 nF。コンデンサを実装しなければ単純な 120 Ω 終端。
    s.part("Jumper:SolderJumper_2_Bridged", r("JP", 1), "TERM", JP2, (144, 100), {1: "CANH", 2: "TERM_H"})
    res(s, r("R", 3), "60.4", (156, 106), "TERM_H", "TERM_MID")
    res(s, r("R", 4), "60.4", (156, 120), "TERM_MID", "TERM_L")
    s.part("Jumper:SolderJumper_2_Bridged", r("JP", 2), "TERM", JP2, (144, 126), {1: "TERM_L", 2: "CANL"})
    cap(s, r("C", 3), "4.7n", (172, 113), "TERM_MID", "GND")
    s.power("+5V", (52, 50))
    s.power("+3V3", (64, 50))
    s.power("GND", (58, 124))
    ports = [("TXD", "input", "L", f"CAN{ch}_TXD"), ("RXD", "output", "L", f"CAN{ch}_RXD"),
             ("CANH", "bidirectional", "R", f"CAN{ch}_H"), ("CANL", "bidirectional", "R", f"CAN{ch}_L")]
    add_ports(s, ports)
    return s, ports


# --- GNSS: ZED-X20P ---------------------------------------------------------

def gnss():
    s = Sheet(COMMON / "gnss.kicad_sch", 5)
    s.paper = "A3"
    s.text("GNSS: u-blox ZED-X20P, antenna feed with 60 mA limiter, SPI/UART selection, USB service port",
           (50, 14), 2.5)
    s.part("RF_GPS:ZED-F9P", "U501", "ZED-X20P", "RF_GPS:ublox_ZED", (150, 90), {
        1: "GND", 3: "GND", 12: "GND", 14: "GND", 32: "GND", 37: "GND", 41: "GND", 48: "GND", 55: "GND",
        2: "RF", 33: "+3V3", 34: "+3V3", 36: "VBCKP", 38: "V_USB", 39: "USB_DM", 40: "USB_DP",
        42: "ZED_P42", 43: "ZED_P43", 44: "ZED_CS", 45: "ZED_CLK", 47: "D_SEL",
        26: "ZED_RXD2", 27: "UART2_TXD", 49: "GNSS_RESET", 50: "SAFEBOOT", 51: "EXTINT", 53: "TIMEPULSE"})
    s.nc("U501", 4, 5, 6, 7, 19, 20, 46)
    cap(s, "C501", "10u", (100, 40), "+3V3", "GND", C0805)       # VCC。直列素子は入れない
    cap(s, "C502", "100n", (110, 40), "+3V3", "GND")
    testpoint(s, "TP501", "SAFEBOOT", (196, 140), "SAFEBOOT")

    # アンテナと給電 (インテグレーションマニュアル R05 図 21: 60 mA 制限)
    s.part("Connector:Conn_Coaxial", "J502", "SMA", "Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-EM1_EdgeMount",
           (48, 82), {1: "RF", 2: "GND"})
    s.part("Device:L", "L501", "LQG15HS47NJ02", L0402, (68, 96), {1: "ANT_A", 2: "RF"})
    cap(s, "C506", "10n", (56, 108), "ANT_A", "GND")
    s.part("Device:FerriteBead", "FB501", "BLM15HB121SH1", L0402, (40, 132), {1: "+3V3", 2: "ANT_S"}, rot=90)
    cap(s, "C505", "100n", (52, 140), "ANT_S", "GND")
    res(s, "R507", "10", (64, 126), "ANT_S", "ANT_E", rot=90)     # 電流検出
    res(s, "R508", "220", (64, 140), "ANT_S", "ANT_T7E", rot=90)
    s.part("Transistor_BJT:BC857", "Q502", "BC857", SOT23, (84, 144), {1: "ANT_E", 2: "ANT_T7E", 3: "ANT_B"})
    s.part("Transistor_BJT:BC857", "Q501", "BC857", SOT23, (84, 122), {1: "ANT_B", 2: "ANT_E", 3: "ANT_A"})
    res(s, "R509", "2.2k", (100, 150), "ANT_B", "GND")

    # バックアップ電池 (3.3V から充電)
    s.part("Device:D_Schottky", "D501", "BAS70H", "Diode_SMD:D_SOD-123F", (196, 40), {2: "+3V3", 1: "VBCKP_CHG"})
    res(s, "R501", "1k", (210, 40), "VBCKP_CHG", "VBCKP", rot=90)
    s.part("Device:Battery_Cell", "BT501", "MS621T-FL11E", BATT, (224, 50), {1: "VBCKP", 2: "GND"})

    # インターフェース切替 (既定は SPI + UART2)
    s.part("Jumper:SolderJumper_2_Bridged", "JP501", "D_SEL", JP2, (196, 70), {1: "D_SEL", 2: "GND"})
    s.part("Jumper:SolderJumper_3_Bridged12", "JP502", "UART_RX", JP3, (232, 84),
           {1: "UART2_TXD", 2: "UART_RX", 3: "ZED_P42"})
    s.part("Jumper:SolderJumper_3_Bridged12", "JP503", "UART_TX", JP3, (232, 100),
           {1: "ZED_RXD2", 2: "UART_TX", 3: "ZED_P43"})
    s.part("Jumper:SolderJumper_2_Bridged", "JP504", "MOSI", JP2, (232, 116), {1: "SPI_MOSI_R", 2: "ZED_P43"})
    res(s, "R510", "33", (260, 84), "ZED_P42", "SPI_MISO", rot=90)
    res(s, "R511", "33", (260, 116), "SPI_MOSI", "SPI_MOSI_R", rot=90)
    res(s, "R512", "33", (260, 128), "SPI_CS", "ZED_CS", rot=90)
    res(s, "R513", "33", (260, 140), "SPI_CLK", "ZED_CLK", rot=90)
    res(s, "R514", "10k", (276, 128), "+3V3", "SPI_CS")           # ホストが入力状態でも非選択を保つ
    res(s, "R515", "1k", (232, 132), "UART2_RXD", "ZED_RXD2", rot=90)   # 外部機器側。ホストの TX と衝突させない

    # USB サービスポート (同マニュアル図 24)
    s.part("Connector:USB_C_Receptacle_USB2.0_16P", "J501", "USB4145-03-0230-C",
           "hat:USB_C_Receptacle_GCT_USB4145-03-xxxx-C_16P_TopMnt_Vertical", (60, 180),
           {"A1": "GND", "B1": "GND", "A12": "GND", "B12": "GND", "SH": "GND",
            "A4": "VBUS", "B4": "VBUS", "A9": "VBUS", "B9": "VBUS",
            "A5": "USB_CC1", "B5": "USB_CC2", "A6": "USB_CONN_DP", "B6": "USB_CONN_DP",
            "A7": "USB_CONN_DM", "B7": "USB_CONN_DM"})
    s.nc("J501", "A8", "B8")
    res(s, "R503", "5.1k", (100, 176), "USB_CC1", "GND")
    res(s, "R504", "5.1k", (110, 176), "USB_CC2", "GND")
    s.part("Power_Protection:TPD2E2U06DRL", "U503", "TPD2E2U06DRLR", "Package_TO_SOT_SMD:SOT-553",
           (130, 190), {3: "USB_CONN_DP", 5: "USB_CONN_DM", 4: "GND"})
    s.nc("U503", 1, 2)
    res(s, "R505", "27", (156, 180), "USB_CONN_DP", "USB_DP", rot=90)
    res(s, "R506", "27", (156, 192), "USB_CONN_DM", "USB_DM", rot=90)
    s.part("Regulator_Linear:TPS7A20xxxDBV", "U502", "TPS7A2033PDBVR", "Package_TO_SOT_SMD:SOT-23-5",
           (196, 184), {1: "VBUS", 2: "GND", 3: "+3V3", 5: "V_USB"})   # EN は受信機の VCC から
    cap(s, "C503", "1u", (176, 200), "VBUS", "GND")
    cap(s, "C504", "1u", (216, 200), "V_USB", "GND")
    res(s, "R502", "100k", (226, 200), "V_USB", "GND")

    s.power("+3V3", (120, 30))
    s.power("GND", (120, 210))
    s.flag("VBUS", (100, 196))
    s.flag("VBCKP", (240, 40))
    ports = [("SPI_CS", "input", "L", "GNSS_SPI_CS"), ("SPI_CLK", "input", "L", "GNSS_SPI_CLK"),
             ("SPI_MOSI", "input", "L", "GNSS_SPI_MOSI"), ("SPI_MISO", "output", "L", "GNSS_SPI_MISO"),
             ("UART_TX", "input", "L", "GNSS_UART_TX"), ("UART_RX", "output", "L", "GNSS_UART_RX"),
             ("GNSS_RESET", "input", "L", "GNSS_RESET"), ("EXTINT", "input", "L", "GNSS_EXTINT"),
             ("TIMEPULSE", "output", "L", "GNSS_PPS"),
             ("UART2_TXD", "output", "R", "UART2_TXD"), ("UART2_RXD", "input", "R", "UART2_RXD")]
    add_ports(s, ports)
    return s, ports


# --- ADC モジュール -----------------------------------------------------------

def adc():
    s = Sheet(COMMON / "adc.kicad_sch", 6)
    s.text("ADC: ADS8688A castellated module (pin names follow the physical module)", (50, 14), 2.5)
    nets = {31: "+5V", 32: "+5V", 17: "+3V3", 18: "+3V3",
            19: "GND", 20: "GND", 28: "GND", 29: "GND", 30: "GND", 33: "GND", 34: "GND", 35: "GND", 36: "GND",
            23: "ADC_CS", 24: "SPI_SCLK", 26: "SPI_MOSI", 22: "SPI_MISO",
            25: "ADC_RST", 27: "ADC_DAISY", 21: "ADC_ALARM"}
    analog = {5: "AIN_0P", 6: "AIN_0GND", 8: "AIN_1P", 7: "AIN_1GND", 9: "AIN_2P", 10: "AIN_2GND",
              12: "AIN_3P", 11: "AIN_3GND", 14: "AIN_4P", 13: "AIN_4GND", 16: "AIN_5P", 15: "AIN_5GND",
              1: "AIN_6P", 2: "AIN_6GND", 3: "AIN_7P", 4: "AIN_7GND"}
    s.part("hat_modules:ADS8688A_Module", "U601", "ADS8688A_Module", "hat:ADS8688A_Module", (130, 90),
           {**nets, **analog})
    cap(s, "C601", "10u", (90, 40), "+5V", "GND", C0805)
    cap(s, "C602", "1u", (170, 40), "+3V3", "GND")
    res(s, "R601", "10k", (190, 60), "+3V3", "ADC_CS")           # ホストが入力状態でも非選択を保つ
    res(s, "R602", "10k", (200, 60), "+3V3", "ADC_RST")          # RST/PD は High 固定 (リセットは SPI コマンド)
    res(s, "R603", "10k", (190, 110), "ADC_DAISY", "GND")
    testpoint(s, "TP601", "ALARM", (200, 110), "ADC_ALARM")
    s.power("+5V", (100, 30))
    s.power("+3V3", (160, 30))
    s.power("GND", (130, 150))
    ports = [("ADC_CS", "input", "L", "ADC_CS"), ("SPI_SCLK", "input", "L", "MSPI_SCLK"),
             ("SPI_MOSI", "input", "L", "MSPI_MOSI"), ("SPI_MISO", "output", "L", "MSPI_MISO")]
    ports += [(name, "passive", "R", name) for name in
              sorted(analog.values(), key=lambda v: (int(v[4]), v[5:] != "P"))]
    add_ports(s, ports)
    return s, ports


# --- スイッチ入力: TIC12400-Q1 -------------------------------------------------

SW_COUNT = 19        # メインコネクタに出す本数 (IC は 24 入力)


def sw_in():
    s = Sheet(COMMON / "sw_in.kicad_sch", 7)
    s.paper = "A3"
    s.text("Switch inputs: TIC12400-Q1 (switches to GND; wetting current supplied by the IC)", (50, 14), 2.5)
    in_pin = {0: 13, 1: 14, 2: 25, 3: 26, 4: 27, 5: 29, 6: 30, 7: 31, 8: 32, 9: 33, 10: 34, 11: 35,
              12: 36, 13: 1, 14: 2, 15: 3, 16: 4, 17: 5, 18: 6, 19: 7, 20: 8, 21: 10, 22: 11, 23: 12}
    nets = {37: "+12V", 38: "+12V", 19: "+3V3", 9: "GND", 28: "GND", 39: "GND", 21: "GND",
            15: "SW_CS", 16: "SPI_SCLK", 17: "SPI_MOSI", 18: "SPI_MISO", 24: "SW_INT",
            20: "CAP_A", 23: "CAP_D", 22: "CAP_PRE"}
    for i in range(SW_COUNT):
        nets[in_pin[i]] = f"IN{i}"
    s.part("hat:TIC12400-Q1", "U701", "TIC12400QDCPRQ1",
           "Package_SO:HTSSOP-38-1EP_4.4x9.7mm_P0.5mm_EP2.74x4.75mm_ThermalVias", (200, 100), nets)
    s.nc("U701", *[in_pin[i] for i in range(SW_COUNT, 24)])
    # 入力ごとの ESD 保護。データシートの ESD 定格 (ISO 10605 接触 ±8 kV) は「15 nF + 33 Ω」を
    # 外付けした条件なので、コネクタ側に 15 nF、IC との間に 33 Ω を置く。
    for i in range(SW_COUNT):
        col, row = divmod(i, 10)
        x, y = 76 + 44 * col, 36 + 14 * row
        res(s, f"R{711 + i}", "33", (x, y), f"SW{i}", f"IN{i}", rot=90)
        cap(s, f"C{711 + i}", "15n 50V", (x - 16, y + 4), f"SW{i}", "GND", C0603)
    cap(s, "C701", "100n 50V", (240, 40), "+12V", "GND", C0603)
    cap(s, "C702", "1u", (252, 40), "+3V3", "GND")
    cap(s, "C703", "100n", (264, 100), "CAP_A", "GND")
    cap(s, "C704", "100n", (274, 100), "CAP_D", "GND")
    cap(s, "C705", "1u", (284, 100), "CAP_PRE", "GND")
    res(s, "R701", "10k", (264, 60), "+3V3", "SW_INT")           # INT はオープンドレイン
    res(s, "R702", "10k", (274, 60), "+3V3", "SW_CS")            # ホストが入力状態でも非選択を保つ
    s.power("+12V", (240, 26))
    s.power("+3V3", (260, 26))
    s.power("GND", (250, 150))
    ports = [("SW_CS", "input", "L", "SW_CS"), ("SPI_SCLK", "input", "L", "MSPI_SCLK"),
             ("SPI_MOSI", "input", "L", "MSPI_MOSI"), ("SPI_MISO", "output", "L", "MSPI_MISO"),
             ("SW_INT", "output", "L", "SW_INT")]
    ports += [(f"SW{i}", "passive", "R", f"SW{i}") for i in range(SW_COUNT)]
    add_ports(s, ports)
    return s, ports


# --- RTC (DEBIX 版のみ) --------------------------------------------------------

def rtc():
    s = Sheet(COMMON / "rtc.kicad_sch", 8)
    s.text("RTC: RV-3028-C7 with rechargeable backup cell (trickle charge set in the RTC)", (50, 14), 2.5)
    s.part("Timer_RTC:RV-3028-C7", "U801", "RV-3028-C7", "Package_SON:MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm",
           (120, 80), {7: "+3V3", 5: "GND", 3: "I2C_SCL", 4: "I2C_SDA", 2: "RTC_INT",
                       6: "RTC_VBAT", 1: "RTC_CLKOUT", 8: "RTC_EVI"})
    cap(s, "C801", "100n", (90, 50), "+3V3", "GND")
    cap(s, "C802", "100n", (150, 100), "RTC_VBAT", "GND")
    res(s, "R801", "470", (164, 86), "RTC_VBAT", "RTC_CELL", rot=90)
    s.part("Device:Battery_Cell", "BT801", "MS621T-FL11E", BATT, (180, 96), {1: "RTC_CELL", 2: "GND"})
    res(s, "R802", "10k", (150, 50), "+3V3", "RTC_INT")          # INT はオープンドレイン
    res(s, "R803", "4.7k", (160, 50), "+3V3", "I2C_SCL")
    res(s, "R804", "4.7k", (170, 50), "+3V3", "I2C_SDA")
    res(s, "R805", "10k", (90, 110), "RTC_EVI", "GND")           # 未使用の入力は固定
    testpoint(s, "TP801", "CLKOUT", (90, 96), "RTC_CLKOUT")
    s.power("+3V3", (110, 36))
    s.power("GND", (120, 124))
    s.flag("RTC_VBAT", (164, 104))
    ports = [("I2C_SCL", "input", "L", "I2C_SCL"), ("I2C_SDA", "bidirectional", "L", "I2C_SDA"),
             ("RTC_INT", "output", "L", "RTC_INT")]
    add_ports(s, ports)
    return s, ports


# --- メインコネクタ (Harwin Gecko 2x25) -----------------------------------------

def main_conn():
    """ピン n (1〜25) の真下が n + 25。アナログは P を上段、GND センスを下段の同じ列に置く。"""
    s = Sheet(COMMON / "main_conn.kicad_sch", 9)
    s.paper = "A3"
    s.text("Main connector: Harwin Gecko G125, 2x25 (pin n sits above pin n+25)", (50, 14), 2.5)
    pins = {}
    for ch in range(8):
        pins[1 + ch] = f"AIN_{ch}P"
        pins[26 + ch] = f"AIN_{ch}GND"
    pins.update({9: "+5V_SENS", 34: "GND", 10: "+3V3_EXT", 35: "GND",
                 11: "CAN1_H", 36: "CAN1_L", 12: "CAN2_H", 37: "CAN2_L",
                 13: "UART2_TXD", 38: "UART2_RXD",
                 14: "SPARE0", 39: "SPARE1", 15: "SPARE2", 40: "SPARE3", 16: "GND"})
    free = [41, 17, 42, 18, 43, 19, 44, 20, 45, 21, 46, 22, 47, 23, 48, 24, 49, 25, 50]
    for i, p in enumerate(free[:SW_COUNT]):
        pins[p] = f"SW{i}"
    s.part("Connector_Generic:Conn_02x25_Top_Bottom", "J901", "G125-MV15005L1P",
           "Connector_Harwin:Harwin_Gecko-G125-MVX5005L1X_2x25_P1.25mm_Vertical", (150, 100), pins)
    s.power("GND", (150, 170))
    names = [v for v in pins.values() if v != "GND"]
    ports = [(n, "passive", "L", n) for n in names]
    add_ports(s, ports)
    return s, ports


# --- DEBIX 版の最上位 -----------------------------------------------------------

def common_sheets():
    return [power_3v3(), can_phy(1), can_phy(2), gnss(), adc(), sw_in(), main_conn()]


def debix():
    p = Project(ROOT / "debix", "debix-hat")
    sheets = [power_in(p.dir, "4A (0452004.MRL)")] + common_sheets() + [rtc()]
    p.paper = "A3"
    p.text("DEBIX Infinity HAT - top level (J1 mates with the DEBIX J2 header, same pin numbers)", (30, 16), 3)
    layout = {"power_in": (30, 28), "power_3v3": (30, 40), "can1": (30, 54), "can2": (30, 68),
              "rtc": (30, 82), "gnss": (100, 28), "adc": (100, 56), "sw_in": (170, 28),
              "main_conn": (250, 28)}
    # DEBIX の余りピンは 3 本。メインコネクタの 4 本目 (40 番) は未接続。
    spare = {"SPARE0": "GPIO3_IO20", "SPARE1": "ONOFF", "SPARE2": "SYS_nRST", "SPARE3": None}
    for sheet, ports in sheets:
        name = sheet.path.stem
        ports = [(port, shape, side, spare.get(net, net)) for port, shape, side, net in ports]
        p.block(sheet.path, name.upper(), layout[name], ports)

    j2 = {1: None, 2: None, 3: None, 4: None,                       # PoE の電圧が出ているので未接続
          5: "GND", 7: "GND", 39: "GND", 40: "GND", 6: "+5V", 8: "+5V",
          9: "LNX_RXD", 11: "LNX_TXD", 10: "ONOFF", 12: "SYS_nRST",
          13: "GNSS_UART_RX", 15: "GNSS_UART_TX",
          14: "J2_ADC_CS", 16: "J2_MSPI_MOSI", 18: "MSPI_MISO", 20: "J2_MSPI_SCLK",
          17: "M7_RXD", 19: "J2_UART4_TXD",
          21: "I2C_SCL", 23: "I2C_SDA",
          22: "J2_SW_CS", 24: "GNSS_SPI_MOSI", 26: "GNSS_SPI_MISO", 28: "GNSS_SPI_CLK",
          25: "SW_INT", 27: "GPIO3_IO20",
          29: "GNSS_SPI_CS", 30: "GNSS_RESET", 32: "GNSS_EXTINT",
          31: "CAN1_TXD", 33: "CAN1_RXD", 35: "CAN2_TXD", 37: "CAN2_RXD",
          34: "RTC_INT", 36: "GNSS_PPS", 38: "GNSS_PPS"}
    p.part("Connector_Generic:Conn_02x20_Odd_Even", "J1", "DEBIX_J2",
           "Connector_PinSocket_2.00mm:PinSocket_2x20_P2.00mm_Vertical", (70, 170), j2)
    # ADC とスイッチ IC で共有する SPI の直列抵抗 (駆動側であるホストの近くに置く)
    for i, (ref, a, b) in enumerate([("R1", "J2_MSPI_SCLK", "MSPI_SCLK"), ("R2", "J2_MSPI_MOSI", "MSPI_MOSI"),
                                     ("R3", "J2_ADC_CS", "ADC_CS"), ("R4", "J2_SW_CS", "SW_CS")]):
        res(p, ref, "33", (124, 154 + 8 * i), a, b, rot=90)
    # J2 19 番: 既定は M7 コンソールの TX。切り替えると GNSS TIMEPULSE (GPT1_CAPTURE1)
    p.part("Jumper:SolderJumper_3_Bridged12", "JP1", "J2_19", JP3, (164, 160),
           {1: "M7_TXD", 2: "J2_UART4_TXD", 3: "GNSS_PPS"})
    p.part("Connector_Generic:Conn_01x06", "J3", "DEBUG_UART",
           "Connector_PinHeader_1.27mm:PinHeader_1x06_P1.27mm_Vertical", (204, 164),
           {1: "GND", 2: "LNX_TXD", 3: "LNX_RXD", 4: "GND", 5: "M7_TXD", 6: "M7_RXD"})
    p.power("+5V", (110, 196))
    p.power("GND", (124, 196))
    return p, sheets


TARGETS = {"debix": debix}


RAILS = {"+12V", "+5V", "+3V3", "GND"}


def verify(project, sheets):
    """生成した回路図が、このスクリプトで指定した接続と全ピンで一致するかを調べる。

    「同じネット名を付けたピンは同じネット、違う名前なら違うネット」を、kicad-cli が
    書き出したネットリストで確かめる。部品の回転やラベルの置きまちがいで、指定と
    違う場所につながった場合を見つけるためのもの。
    """
    _, pad_net = read_netlist(export_netlist(project.top))
    expected = {}

    def add(canvas, scope, port_map):
        for part in canvas.parts:
            if part["reference"].startswith("#"):
                continue
            for pin, net in part["nets"].items():
                key = net if net in RAILS else port_map.get(net, (scope, net))
                expected[(part["reference"], pin)] = key

    add(project, "top", {})
    by_path = {sheet.path: sheet for sheet, _ in sheets}
    for path, title, _, pins, _ in project.blocks:
        port_map = {port: ("top", net) if net is not None else (title, port) for port, _, _, net in pins}
        add(by_path[path], title, port_map)

    by_key, by_net, problems = defaultdict(set), defaultdict(set), []
    for pad, key in expected.items():
        if pad not in pad_net:
            problems.append(f"{pad[0]}.{pad[1]} がネットリストに無い")
            continue
        by_key[key].add(pad_net[pad])
        by_net[pad_net[pad]].add(key)
    problems += [f"{key} が複数のネットに分かれている: {sorted(nets)}" for key, nets in by_key.items() if len(nets) > 1]
    problems += [f"ネット {net} に別々の信号がつながっている: {sorted(map(str, keys))}"
                 for net, keys in by_net.items() if len(keys) > 1]
    problems += [f"{ref}.{pin} が指定に無いネット {net} につながっている"
                 for (ref, pin), net in pad_net.items()
                 if (ref, pin) not in expected and not net.startswith("unconnected-")]
    print(f"{project.name}: 指定 {len(expected)} ピンをネットリストと照合、問題 {len(problems)} 件")
    for line in problems[:40]:
        print("   ", line)
    return not problems


def main():
    names = [a for a in sys.argv[1:] if not a.startswith("--")] or list(TARGETS)
    designs = [TARGETS[name]() for name in names]
    if "--check" not in sys.argv:
        m = Mcp()
        try:
            built = set()
            for project, sheets in designs:
                for sheet, _ in sheets:
                    if sheet.path not in built:      # 共通シートは 1 回だけ作る
                        sheet.build(m)
                        built.add(sheet.path)
                project.build(m)
        finally:
            m.close()
    ok = True
    for project, sheets in designs:
        count, body = project.erc()
        print(f"{project.name}: ERC messages = {count}")
        for line in body.splitlines():
            if line.startswith("[") or line.strip().startswith("@("):
                print("   ", line.strip()[:170])
        ok &= count == 0
        ok &= verify(project, sheets)
        project.export_pdf(ROOT / "out" / f"{project.name}.pdf")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
