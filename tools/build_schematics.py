#!/usr/bin/env python3
"""回路図を生成する。

    python3 tools/build_schematics.py                  # 両方
    python3 tools/build_schematics.py debix            # DEBIX 版だけ
    python3 tools/build_schematics.py --check          # 作り直さず、ERC と照合だけ
    python3 tools/build_schematics.py --sheet gnss     # そのシートだけ作って out/sheet-gnss.pdf に出す

共通シートは common/ に、最上位は debix/ と rpi5/ に書き出す。生成のたびに
シートを作り直し、最後に ERC を実行して、ネットリストがこのスクリプトの指定と
全ピンで一致するかを確かめる。回路の内容は docs/spec.md と docs/pinmap-*.md に
対応する。仕様との照合は tools/check_netlist.py で行う。

描き方: IC のまわりの部品 (パスコン、分圧、プルアップ、直列抵抗、保護) は線で結ぶ。
シートの中で離れた場所どうしと、シートをまたぐ信号だけをラベルにする。名前が「_」で
始まるネットは、線で結んだだけで名前を付けない (ラベルを出さない) 局所的なネット。

部品番号はシートごとに百の位で分ける (電源入力 1xx、3.3V 2xx、CAN 3xx/4xx、
GNSS 5xx、ADC 6xx、スイッチ入力 7xx、RTC 8xx、メインコネクタ 9xx、Pi 5 版の
CAN コントローラ 10xx)。基板側は部品番号で部品を対応づけるので、既存の番号は変えない。
"""
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from netlist import export_netlist, read_netlist
from schlib import RAILS, Mcp, Project, Pt, Sheet

ROOT = Path(__file__).resolve().parent.parent
COMMON = ROOT / "common"

# フットプリント
C0402 = "Capacitor_SMD:C_0402_1005Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
C1210 = "Capacitor_SMD:C_1210_3225Metric"
R0402 = "Resistor_SMD:R_0402_1005Metric"
L0402 = "Inductor_SMD:L_0402_1005Metric"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
SOD123F = "Diode_SMD:D_SOD-123F"
JP2 = "Jumper:SolderJumper-2_P1.3mm_Bridged_RoundedPad1.0x1.5mm"
JP3 = "Jumper:SolderJumper-3_P1.3mm_Bridged12_RoundedPad1.0x1.5mm"
TP = "TestPoint:TestPoint_Pad_D1.0mm"
TP_TIGHT = "hat:TestPoint_Pad_D1.0mm_Tight"
BATT = "hat:Battery_Seiko_MS621T-FL11E_HandSolder"

JUMPER2 = "Jumper:SolderJumper_2_Bridged"
JUMPER3 = "Jumper:SolderJumper_3_Bridged12"
BJT = "Transistor_BJT:BC857"

# 2 ピン部品を「1 番ピンから 2 番ピンへ向かう向き」で置くための回転角。
ROT_FROM_TOP = {"down": 0, "right": 90, "up": 180, "left": 270}     # 1 番ピンが上 (R、C、L など)
ROT_FROM_LEFT = {"right": 0, "up": 90, "left": 180, "down": 270}    # 1 番ピンが左 (ダイオード、ジャンパ)
PIN1_LEFT = {"Device:D_Schottky", "Device:D_TVS", "Device:D_Zener", JUMPER2}


def two(s, symbol, ref, value, fp, at, a, b, d="down"):
    """2 ピン部品を、1 番ピン (ネット a) を at に置き、d の向きに 2 番ピン (ネット b) が来るように置く。

    2 番ピンの位置を返す。
    """
    table = ROT_FROM_LEFT if symbol in PIN1_LEFT else ROT_FROM_TOP
    s.part(symbol, ref, value, fp, at, {1: a, 2: b}, rot=table[d], pin=1)
    return s.pin(ref, 2)


def cap(s, ref, value, at, a, b, d="down", fp=C0402):
    return two(s, "Device:C", ref, value, fp, at, a, b, d)


def res(s, ref, value, at, a, b, d="down", fp=R0402):
    return two(s, "Device:R", ref, value, fp, at, a, b, d)


def testpoint(s, ref, name, at, net, fp=TP):
    s.part("Connector:TestPoint", ref, name, fp, at, {1: net})


def fields_left(s, *refs):
    """縦向きの部品の文字を左側に出す。"""
    for ref in refs:
        s.place_fields(ref, reference=(-3.05, -1.27, "right"), value=(-3.05, 1.27, "right"))


def fields_above(s, *refs):
    for ref in refs:
        s.place_fields(ref, reference=(0, -4.6, None), value=(0, -2.54, None))


def fields_below(s, *refs):
    for ref in refs:
        s.place_fields(ref, reference=(0, 2.54, None), value=(0, 4.6, None))


# --- 電源入力: 12V → ヒューズ → TVS → 逆接保護 → 入力フィルタ → 5.1V 降圧 ---------

def power_in(directory, fuse_value):
    """ヒューズの定格が基板ごとに違うので、このシートだけは各プロジェクトのディレクトリに作る。"""
    s = Sheet(directory / "power_in.kicad_sch", 1)
    s.paper = "A3"
    s.text("12V input: fuse, TVS, reverse-polarity protection (ideal diode), input filter, 5.1 V buck", (22, 14), 2.5)
    Y = 40                                             # 電源の幹線

    # 12V はメインコネクタから入る (1〜3 番)。ヒューズ、TVS
    s.port("VIN_12V", "passive", at=(22, Y))
    two(s, "Device:Fuse", "F101", fuse_value, "Fuse:Fuse_Littelfuse-NANO2-451_453", (36, Y),
        "VIN_12V", "VIN_FUSED", "right")
    s.wire((22, Y), "F101.1")
    s.wire((26, 50), (26, 52))
    s.power("GND", (26, 52))
    s.wire((26, 50), (32, 50))
    s.flag("GND", (32, 50))
    two(s, "Device:D_TVS", "D101", "SMBJ24CA", "Diode_SMD:D_SMB", (50, Y), "VIN_FUSED", "GND", "down")
    s.flag("VIN_FUSED", (56, Y))

    # 理想ダイオード (LM74700 + N-ch MOSFET)。ソースが入力側、ドレインが出力側。
    s.part("Transistor_FET:DMT6008LFG", "Q101", "DMT6007LFG-7", "Package_SON:Diodes_PowerDI3333-8",
           (78, 42), {1: "VIN_FUSED", 2: "VIN_FUSED", 3: "VIN_FUSED", 4: "_GATE", 5: "+12V"},
           rot=90, mirror="y")
    s.wire("F101.2", "Q101.1")
    s.part("Power_Management:LM74700", "U101", "LM74700QDBVRQ1", "Package_TO_SOT_SMD:SOT-23-6",
           (78, 62), {1: "_VCAP", 2: "GND", 3: "VIN_FUSED", 4: "+12V", 5: "_GATE", 6: "VIN_FUSED"})
    s.place_fields("U101", reference=(11.4, -1.27, "left"), value=(11.4, 1.27, "left"))
    s.wire("U101.6", (72, Y))                          # ANODE
    s.wire("U101.5", "Q101.4")                         # GATE
    s.wire("U101.4", (84, Y))                          # CATHODE
    s.wire((60, Y), (60, 66), "U101.3")                # EN は ANODE と同じ電位
    cap(s, "C102", "100n 50V", (68, 64), "_VCAP", "VIN_FUSED", "left", C0603)
    s.wire("C102.2", (60, 64))
    fields_above(s, "C102")
    s.wire((60, 66), (60, 68))
    cap(s, "C101", "22n 50V", (60, 68), "VIN_FUSED", "GND", "down", C0603)

    # 保護後の 12V と入力 EMI フィルタ。C103 と降圧側のセラミックで π 型になる。不要なら 0 Ω に載せ替える。
    two(s, "Device:FerriteBead", "FB101", "BLM31KN121SH1", "Inductor_SMD:L_1206_3216Metric", (106, Y),
        "+12V", "BUCK_VIN", "right")
    s.place_fields("FB101", reference=(0, -6.4, None), value=(0, -4.4, None))
    s.wire("Q101.5", "FB101.1")
    s.power("+12V", (88, Y))
    two(s, "Device:C_Polarized", "C103", "47u 50V", "Capacitor_SMD:CP_Elec_6.3x7.7", (92, Y), "+12V", "GND")
    s.flag("+12V", (96, Y))

    # 降圧 LM61460 (400 kHz、5.1 V)
    s.part("hat:LM61460", "U102", "LM61460AASQRJRRQ1", "hat:Texas_RJR0014A_VQFN-HR-14_4.0x3.5mm",
           (200, 52), {8: "BUCK_VIN", 12: "BUCK_VIN", 7: "BUCK_EN", 6: "_RT", 1: "+5V",
                       10: "BUCK_SW", 14: "_CBOOT", 13: "_RBOOT", 4: "BUCK_FB",
                       5: "BUCK_PGOOD", 2: "_VCC", 3: "GND", 9: "GND", 11: "GND"})
    s.wire("FB101.2", "U102.8")
    s.flag("BUCK_VIN", (122, Y))
    cap(s, "C104", "4.7u 50V", (128, Y), "BUCK_VIN", "GND", fp=C1206)
    cap(s, "C105", "4.7u 50V", (140, Y), "BUCK_VIN", "GND", fp=C1206)
    cap(s, "C106", "100n 50V", (152, Y), "BUCK_VIN", "GND", fp=C0603)
    cap(s, "C107", "100n 50V", (164, Y), "BUCK_VIN", "GND", fp=C0603)
    # 12V が無いまま 5V が外から入った場合に、降圧 IC の内蔵ダイオードを迂回させる (5V → 降圧の入力)
    two(s, "Device:D_Schottky", "D102", "PMEG4010EH", SOD123F, (146, Y), "BUCK_VIN", "+5V", "up")
    s.wire("U102.12", (188, 42), (188, Y))
    s.wire((182, Y), (182, 42))
    res(s, "R101", "100k", (182, 42), "BUCK_VIN", "BUCK_EN")          # EN の分圧: 約 6.5 V で起動
    res(s, "R102", "24.3k", (182, 48), "BUCK_EN", "GND")
    fields_left(s, "R101", "R102")
    s.wire((182, 48), "U102.7")
    s.wire("U102.1", (170, 60))                                       # BIAS は 5V 出力から
    s.power("+5V", (170, 60))
    cap(s, "C108", "100n", (176, 60), "+5V", "GND")
    s.wire("U102.6", (186, 64), (186, 66))
    res(s, "R103", "33.2k", (186, 66), "_RT", "GND")                  # 400 kHz
    fields_left(s, "R103")
    s.wire("U102.3", "U102.11")
    s.wire("U102.9", (200, 76))
    s.power("GND", (200, 76))

    # スイッチノード、ブートストラップ
    two(s, "Device:L", "L101", "4.7u", "Inductor_SMD:L_Wuerth_XHMI-6060", (234, Y), "BUCK_SW", "+5V", "right")
    s.wire("U102.10", "L101.1")
    cap(s, "C110", "100n", (222, 44), "_CBOOT", "BUCK_SW", "right")
    s.wire("U102.14", "C110.1")
    s.wire("C110.2", (228, Y))
    res(s, "R104", "0", (214, 50), "_RBOOT", "_CBOOT", "up")          # 0〜100 Ω で立ち上がりを調整
    s.wire("U102.13", "R104.1")

    # PGOOD、帰還 (5.1 V = 1.0 V x (1 + 100k/24.3k))、フィードフォワード (1 kΩ + 22 pF)
    res(s, "R108", "100k", (236, 50), "+5V", "BUCK_PGOOD")
    s.wire("U102.5", (250, 56))
    testpoint(s, "TP101", "PGOOD", (250, 56), "BUCK_PGOOD")
    res(s, "R105", "100k", (262, 54), "+5V", "BUCK_FB")
    res(s, "R107", "24.3k", (262, 60), "BUCK_FB", "GND")
    s.wire("U102.4", (262, 60))
    res(s, "R106", "1k", (272, 48), "+5V", "_FF")
    cap(s, "C111", "22p", (272, 54), "_FF", "BUCK_FB")
    s.wire("C111.2", (272, 60), (262, 60))
    s.wire("U102.2", (216, 64))
    cap(s, "C109", "1u", (216, 64), "_VCC", "GND")

    # 5V 出力
    s.wire("L101.2", (313, Y))
    s.power("+5V", (246, Y))
    s.flag("+5V", (256, Y))
    cap(s, "C112", "47u 10V", (280, Y), "+5V", "GND", fp=C1210)
    cap(s, "C113", "47u 10V", (291, Y), "+5V", "GND", fp=C1210)
    cap(s, "C114", "47u 10V", (302, Y), "+5V", "GND", fp=C1210)
    cap(s, "C115", "100n", (313, Y), "+5V", "GND")
    return s, [("VIN_12V", "passive", "L", "VIN_12V")]


# --- 3.3V LDO と、外部向け電源出力の電流制限 -----------------------------------

def power_3v3():
    s = Sheet(COMMON / "power_3v3.kicad_sch", 2)
    s.text("3.3 V LDO and current-limited supply outputs for the main connector", (30, 14), 2.5)

    # LDO。出力 3.27 V = 0.8 V x (1 + 30.9k/10k)
    s.part("hat:TPS7A8101DRB", "U201", "TPS7A8101DRB", "Package_DFN_QFN:Texas_DRB0008A", (80, 52),
           {8: "+5V", 7: "+5V", 5: "+5V", 6: "_NR", 1: "+3V3", 2: "+3V3", 3: "_FB", 4: "GND", 9: "GND"})
    s.wire("U201.8", (56, 46))
    s.power("+5V", (56, 46))
    s.wire("U201.7", (70, 48), (70, 46))
    s.wire("U201.5", (68, 52), (68, 46))
    cap(s, "C201", "10u", (62, 46), "+5V", "GND", fp=C0805)
    s.wire("U201.6", (66, 58))
    cap(s, "C202", "470n", (66, 58), "_NR", "GND")
    s.wire("U201.1", (128, 46))
    s.power("+3V3", (128, 46))
    s.wire("U201.2", (90, 48), (90, 46))
    s.wire((98, 46), (98, 48))
    res(s, "R201", "30.9k", (98, 48), "+3V3", "_FB")
    res(s, "R202", "10k", (98, 54), "_FB", "GND")
    s.wire((110, 46), (110, 48))
    cap(s, "C203", "470n", (110, 48), "+3V3", "_FB")
    s.wire("U201.3", (110, 54))
    cap(s, "C204", "10u", (120, 46), "+3V3", "GND", fp=C0805)
    s.wire("U201.4", "U201.9")
    s.power("GND", "U201.4")

    # 電流制限スイッチ: センサ用 5V (約 0.52 A) と外部向け 3.3V (約 0.27 A)
    for ref, x, rail, out, ilim, n in (("U202", 80, "+5V", "+5V_SENS", "49.9k", 0),
                                       ("U203", 170, "+3V3", "+3V3_EXT", "100k", 1)):
        c_in, c_out, r_ilim, r_fault, tp = (f"C{205 + 2 * n}", f"C{206 + 2 * n}", f"R{203 + n}",
                                            f"R{205 + n}", f"TP{201 + n}")
        s.part("hat:TPS2553DBV", ref, "TPS2553DBVR", "Package_TO_SOT_SMD:SOT-23-6", (x, 104),
               {1: rail, 3: rail, 5: f"_ILIM{n}", 6: out, 4: f"_FAULT{n}", 2: "GND"})
        s.wire(f"{ref}.1", (x - 28, 100))
        s.power(rail, (x - 28, 100))
        cap(s, c_in, "100n", (x - 22, 100), rail, "GND")
        s.wire(f"{ref}.3", (x - 14, 104), (x - 14, 100))
        s.wire(f"{ref}.5", (x - 16, 110), (x - 16, 112))
        res(s, r_ilim, ilim, (x - 16, 112), f"_ILIM{n}", "GND")
        fields_left(s, r_ilim)
        res(s, r_fault, "100k", (x + 18, 94), "+3V3", f"_FAULT{n}")
        s.wire(f"{ref}.4", (x + 30, 100))
        # TP202 (3.3V 側) は基板で周囲がきついので、コートヤードの小さいパッド
        testpoint(s, tp, "FAULT_5V" if n == 0 else "FAULT_3V3", (x + 30, 100), f"_FAULT{n}",
                  fp=TP_TIGHT if tp == "TP202" else TP)
        s.wire(f"{ref}.6", (x + 34, 106))
        cap(s, c_out, "4.7u", (x + 24, 106), out, "GND", fp=C0603)
        s.port(out, "output", at=(x + 34, 106), angle=0)
    ports = [("+5V_SENS", "output", "R", "+5V_SENS"), ("+3V3_EXT", "output", "R", "+3V3_EXT")]
    return s, ports


# --- CAN: トランシーバ、ESD 保護、切替式の終端 ---------------------------------

def can_phy(ch):
    n = 2 + ch                                    # 部品番号の百の位 (ch1 → 3xx、ch2 → 4xx)
    s = Sheet(COMMON / f"can{ch}.kicad_sch", n)
    r = lambda prefix, k: f"{prefix}{n}{k:02d}"
    u = r("U", 1)
    s.text(f"CAN ch{ch}: transceiver, ESD protection, switchable split termination", (30, 14), 2.5)
    s.part("hat:TCAN1044AV", u, "TCAN1044AVDDFRQ1",
           "Package_TO_SOT_SMD:Texas_DDF0008A_SOT-8_1.6x2.9mm_P0.65mm", (120, 82),
           {1: "_TXD", 4: "_RXD", 8: "_STB", 7: "CANH", 6: "CANL", 3: "+5V", 5: "+3V3", 2: "GND"})

    # ホスト側。直列 0 Ω は波形調整用の予備。
    res(s, r("R", 1), "0", (100, 78), "TXD", "_TXD", "right")
    s.wire(f"{r('R', 1)}.2", f"{u}.1")
    s.wire(f"{r('R', 1)}.1", (92, 78))
    s.port("TXD", "input", at=(92, 78))
    res(s, r("R", 2), "0", (100, 82), "RXD", "_RXD", "right")
    s.wire(f"{r('R', 2)}.2", f"{u}.4")
    s.wire(f"{r('R', 2)}.1", (92, 82))
    s.port("RXD", "output", at=(92, 82))
    fields_above(s, r("R", 1))
    fields_below(s, r("R", 2))
    # STB は内部プルアップ。ジャンパで GND に落として常時動作にする。
    two(s, JUMPER2, r("JP", 3), "STB", JP2, (104, 88), "_STB", "GND", "left")
    s.wire(f"{r('JP', 3)}.1", f"{u}.8")
    fields_below(s, r("JP", 3))

    # 電源
    s.wire(f"{u}.3", (116, 58))
    s.power("+5V", (116, 58))
    s.wire((116, 60), (106, 60))
    cap(s, r("C", 1), "100n", (106, 60), "+5V", "GND")
    s.wire(f"{u}.5", (124, 58))
    s.power("+3V3", (124, 58))
    s.wire((124, 60), (134, 60))
    cap(s, r("C", 2), "100n", (134, 60), "+3V3", "GND")

    # バス側。終端: 60.4 Ω x2 + 中点に 4.7 nF。コンデンサを実装しなければ単純な 120 Ω 終端。
    s.wire(f"{u}.7", (138, 78), (138, 70), (200, 70))
    s.port("CANH", "bidirectional", at=(200, 70), angle=0)
    s.wire(f"{u}.6", (136, 82), (136, 98), (200, 98))
    s.port("CANL", "bidirectional", at=(200, 98), angle=0)
    two(s, JUMPER2, r("JP", 1), "TERM", JP2, (152, 70), "CANH", "_TH", "down")
    res(s, r("R", 3), "60.4", (152, 78), "_TH", "_TM")
    res(s, r("R", 4), "60.4", (152, 84), "_TM", "_TL")
    two(s, JUMPER2, r("JP", 2), "TERM", JP2, (152, 90), "_TL", "CANL", "down")
    s.wire((152, 84), (164, 84))
    cap(s, r("C", 3), "4.7n", (164, 84), "_TM", "GND")
    s.part("Power_Protection:NUP2105L", r("D", 1), "ESD2CANFD24-Q1", SOT23, (182, 84),
           {1: "CANH", 2: "CANL", 3: "GND"}, rot=270)
    s.wire(f"{r('D', 1)}.1", (194, 82), (194, 70))
    s.wire(f"{r('D', 1)}.2", (194, 86), (194, 98))
    s.place_fields(r("D", 1), reference=(0, -9.0, None), value=(0, -6.9, None))
    ports = [("TXD", "input", "L", f"CAN{ch}_TXD"), ("RXD", "output", "L", f"CAN{ch}_RXD"),
             ("CANH", "bidirectional", "R", f"CAN{ch}_H"), ("CANL", "bidirectional", "R", f"CAN{ch}_L")]
    return s, ports


# --- GNSS: ZED-X20P ---------------------------------------------------------

def gnss():
    s = Sheet(COMMON / "gnss.kicad_sch", 5)
    s.paper = "A3"
    s.text("GNSS: u-blox ZED-X20P, antenna feed with 60 mA limiter, SPI/UART selection, USB service port",
           (24, 14), 2.5)
    s.part("RF_GPS:ZED-F9P", "U501", "ZED-X20P", "RF_GPS:ublox_ZED", (150, 92), {
        1: "GND", 3: "GND", 12: "GND", 14: "GND", 32: "GND", 37: "GND", 41: "GND", 48: "GND", 55: "GND",
        2: "RF", 33: "+3V3", 34: "+3V3", 36: "VBCKP", 38: "V_USB", 39: "USB_DM", 40: "USB_DP",
        42: "ZED_P42", 43: "ZED_P43", 44: "ZED_CS", 45: "ZED_CLK", 47: "_D_SEL",
        26: "ZED_RXD2", 27: "UART2_TXD", 49: "GNSS_RESET", 50: "_SAFEBOOT", 51: "EXTINT", 53: "TIMEPULSE",
        4: None, 5: None, 6: None, 7: None, 19: None, 20: None, 46: None})

    # 電源。VCC に直列素子は入れない。
    s.wire("U501.34", (146, 58), (118, 58))
    s.power("+3V3", (118, 58))
    cap(s, "C501", "10u", (124, 58), "+3V3", "GND", fp=C0805)
    cap(s, "C502", "100n", (134, 58), "+3V3", "GND")
    s.wire("U501.38", (150, 64), (160, 64))
    s.label((160, 64), "V_USB")

    # バックアップ電池 (3.3V からショットキーと 1 kΩ で充電)
    s.wire("U501.36", (148, 52), (184, 52))
    s.flag("VBCKP", (164, 52))
    s.part("Device:Battery_Cell", "BT501", "MS621T-FL11E", BATT, (172, 52), {1: "VBCKP", 2: "GND"}, pin=1)
    res(s, "R501", "1k", (190, 52), "_CHG", "VBCKP", "left")
    two(s, "Device:D_Schottky", "D501", "BAS70H", SOD123F, (194, 52), "_CHG", "+3V3", "right")
    s.wire("R501.1", "D501.1")
    # 36 番の直近に 100 nF (電池は 16 mm 先で、手はんだで付けるまでは 1 kΩ だけで支えている。RTC 側と揃える)
    cap(s, "C507", "100n", (154, 52), "VBCKP", "GND")

    # ホストへ直接出す信号
    s.wire("U501.53", (168, 100))
    s.port("TIMEPULSE", "output", at=(168, 100), angle=0)
    s.wire("U501.51", (132, 100))
    s.port("EXTINT", "input", at=(132, 100))
    s.wire("U501.49", (132, 106))
    s.port("GNSS_RESET", "input", at=(132, 106))
    s.wire("U501.50", (116, 104))
    testpoint(s, "TP501", "SAFEBOOT", (116, 104), "_SAFEBOOT")
    s.place_fields("TP501", reference=(-2.0, -2.4, "right"), value=(-2.0, -0.4, "right"))
    # D_SEL: ジャンパを閉じると GND (SPI)、開くと内部プルアップ (UART + I2C)
    two(s, JUMPER2, "JP501", "D_SEL", JP2, (116, 108), "_D_SEL", "GND", "left")
    s.wire("U501.47", "JP501.1")
    fields_below(s, "JP501")

    # アンテナと給電 (インテグレーションマニュアル R05 図 21: 60 mA で制限)
    s.part("Connector:Conn_Coaxial", "J502", "SMA", "Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-EM1_EdgeMount",
           (296, 88), {1: "RF", 2: "GND"}, pin=1)
    s.wire("U501.2", "J502.1")
    s.place_fields("J502", reference=(0, -6.0, None), value=(0, -4.0, None))
    two(s, "Device:FerriteBead", "FB501", "BLM15HB121SH1", L0402, (214, 130), "+3V3", "_ANT_S", "right")
    s.wire("FB501.2", (234, 130))
    s.place_fields("FB501", reference=(0, 3.8, None), value=(0, 5.8, None))
    cap(s, "C505", "100n", (226, 130), "_ANT_S", "GND")
    res(s, "R507", "10", (234, 130), "_ANT_S", "_ANT_E", "right")     # 電流検出: 10 Ω x 60 mA = 0.6 V
    s.part(BJT, "Q501", "BC857B", SOT23, (250, 128), {1: "_ANT_B", 2: "_ANT_E", 3: "ANT_A"}, rot=270)
    s.wire("R507.2", "Q501.2")
    s.part(BJT, "Q502", "BC857B", SOT23, (248, 118), {1: "_ANT_E", 2: "_ANT_T7E", 3: "_ANT_B"},
           rot=180, mirror="y")
    s.wire("Q502.3", "Q501.1")
    s.wire((242, 130), (242, 118), "Q502.1")
    s.wire((230, 130), (230, 110), (238, 110))
    res(s, "R508", "220", (238, 110), "_ANT_S", "_ANT_T7E", "right")
    s.wire("R508.2", (250, 110), "Q502.2")
    s.wire("Q502.3", (256, 122))
    res(s, "R509", "2.2k", (256, 122), "_ANT_B", "GND", "right")
    s.wire("Q501.3", (272, 130))
    cap(s, "C506", "10n", (264, 130), "ANT_A", "GND")
    two(s, "Device:L", "L501", "LQG15HS47NJ02", L0402, (272, 130), "ANT_A", "RF", "up")
    s.wire("L501.2", (272, 88))
    s.place_fields("Q501", reference=(0, 6.5, None), value=(0, 8.6, None))
    s.place_fields("Q502", reference=(4.5, -4.2, "left"), value=(4.5, -2.2, "left"))

    # インターフェース切替 (既定は SPI + UART2)。ZED の 42・43 番は SPI と UART1 で共用。
    s.wire((30, 72), (44, 72))
    s.port("SPI_CS", "input", at=(30, 72))
    res(s, "R514", "10k", (38, 66), "+3V3", "SPI_CS")                # ホストが入力状態でも非選択を保つ
    res(s, "R512", "33", (44, 72), "SPI_CS", "ZED_CS", "right")
    s.wire((30, 78), (44, 78))
    s.port("SPI_CLK", "input", at=(30, 78))
    res(s, "R513", "33", (44, 78), "SPI_CLK", "ZED_CLK", "right")
    s.wire((30, 84), (36, 84))
    s.port("SPI_MOSI", "input", at=(30, 84))
    res(s, "R511", "33", (36, 84), "SPI_MOSI", "_MOSI_R", "right")
    two(s, JUMPER2, "JP504", "MOSI", JP2, (48, 84), "_MOSI_R", "ZED_P43", "right")
    s.wire("R511.2", "JP504.1")
    res(s, "R510", "33", (50, 90), "ZED_P42", "SPI_MISO", "left")
    s.wire("R510.2", (30, 90))
    s.port("SPI_MISO", "output", at=(30, 90))
    s.part(JUMPER3, "JP502", "UART_RX", JP3, (60, 102), {1: "UART2_TXD", 2: "UART_RX", 3: "ZED_P42"})
    s.wire("JP502.2", (60, 108), (30, 108))
    s.port("UART_RX", "output", at=(30, 108))
    s.part(JUMPER3, "JP503", "UART_TX", JP3, (60, 118), {1: "_HOST_RXD2", 2: "UART_TX", 3: "ZED_P43"})
    s.wire("JP503.2", (60, 124), (30, 124))
    s.port("UART_TX", "input", at=(30, 124))
    # ZED の RXD2 にはホストの TX と外部機器 (メインコネクタ) の両方が来る。ホスト側を 1 kΩ、
    # 外部側を 100 Ω にして、両方が駆動したときは外部機器が勝つようにする。
    res(s, "R516", "1k", (52, 118), "_HOST_RXD2", "ZED_RXD2", "left")
    s.wire("JP503.1", "R516.1")
    s.wire((30, 132), (44, 132))
    s.port("UART2_RXD", "input", at=(30, 132))
    res(s, "R515", "100", (44, 132), "UART2_RXD", "ZED_RXD2", "right")
    s.wire((30, 138), (38, 138))
    s.label((38, 138), "UART2_TXD")
    s.port("UART2_TXD", "output", at=(30, 138))

    # USB サービスポート (同マニュアル図 24)
    s.part("Connector:USB_C_Receptacle_USB2.0_16P", "J501", "USB4145-03-0230-C",
           "hat:USB_C_Receptacle_GCT_USB4145-03-xxxx-C_16P_TopMnt_Vertical", (60, 176),
           {"A1": "GND", "B1": "GND", "A12": "GND", "B12": "GND", "SH": "GND",
            "A4": "VBUS", "B4": "VBUS", "A9": "VBUS", "B9": "VBUS",
            "A5": "_CC1", "B5": "_CC2", "A6": "_DP", "B6": "_DP", "A7": "_DM", "B7": "_DM",
            "A8": None, "B8": None})
    s.part("Regulator_Linear:TPS7A20xxxDBV", "U502", "TPS7A2033PDBVR", "Package_TO_SOT_SMD:SOT-23-5",
           (130, 158), {1: "VBUS_F", 2: "GND", 3: "+3V3", 5: "V_USB"})     # EN は受信機の VCC から
    # VBUS: コネクタ側に TVS (ESD)、そのあと直列 10 Ω で LDO の入力のセラミックへ。電気の来ているケーブルを挿すと、
    # ケーブルのインダクタンスとセラミックだけの入力が共振して 5V の 2 倍近くまで跳ね上がり、LDO の入力の
    # 絶対最大定格 (6.5 V) を超えうる。10 Ω で共振を抑える (負荷は ZED の USB 回路だけで、電圧降下は小さい)
    s.wire("J501.A4", (76, 164), (76, 156), (88, 156))
    s.flag("VBUS", (80, 156))
    two(s, "Device:D_Zener", "D502", "SMF5.0A", SOD123F, (84, 156), "VBUS", "GND", "down")
    s.place_fields("D502", reference=(2.2, 1.6, "right"), value=(2.2, 3.6, "right"))
    res(s, "R517", "10", (88, 156), "VBUS", "VBUS_F", "right")
    s.wire("R517.2", "U502.1")
    s.flag("VBUS_F", (100, 156))
    s.label((104, 156), "VBUS_F")
    cap(s, "C503", "1u", (108, 156), "VBUS_F", "GND")
    s.wire("U502.3", (120, 158), (120, 164), (116, 164))
    s.power("+3V3", (116, 164))
    s.wire("U502.5", (162, 156))
    s.label((162, 156), "V_USB")
    cap(s, "C504", "1u", (144, 156), "V_USB", "GND")
    res(s, "R502", "100k", (154, 156), "V_USB", "GND")
    s.wire("J501.A5", (92, 168))
    res(s, "R503", "5.1k", (92, 168), "_CC1", "GND", "right")
    fields_above(s, "R503")
    res(s, "R504", "5.1k", "J501.B5", "_CC2", "GND", "right")
    s.place_fields("R504", reference=(13.5, 2.2, "left"), value=(13.5, 4.2, "left"))
    # D- (上の線) と D+ (下の線)。コネクタ側に ESD 保護、そのあと直列 27 Ω を通って ZED へ。
    s.part("Power_Protection:TPD2E2U06DRL", "U503", "TPD2E2U06DRLR", "Package_TO_SOT_SMD:SOT-553",
           (120, 176), {3: "_DM", 5: "_DP", 4: "GND", 1: None, 2: None})
    s.place_fields("U503", reference=(8.5, 6.6, "left"), value=(8.5, 8.7, "left"))
    s.wire("J501.A7", "U503.3")
    s.wire("J501.B7", (76, 176), (76, 174))
    res(s, "R506", "27", (106, 174), "_DM", "USB_DM", "up")
    s.wire("J501.A6", (76, 178), (76, 180))
    s.wire("J501.B6", (110, 180), (110, 178), "U503.5")
    s.wire((90, 180), (90, 182))
    res(s, "R505", "27", (90, 182), "_DP", "USB_DP")

    ports = [("SPI_CS", "input", "L", "GNSS_SPI_CS"), ("SPI_CLK", "input", "L", "GNSS_SPI_CLK"),
             ("SPI_MOSI", "input", "L", "GNSS_SPI_MOSI"), ("SPI_MISO", "output", "L", "GNSS_SPI_MISO"),
             ("UART_TX", "input", "L", "GNSS_UART_TX"), ("UART_RX", "output", "L", "GNSS_UART_RX"),
             ("GNSS_RESET", "input", "L", "GNSS_RESET"), ("EXTINT", "input", "L", "GNSS_EXTINT"),
             ("TIMEPULSE", "output", "L", "GNSS_PPS"),
             ("UART2_TXD", "output", "R", "UART2_TXD"), ("UART2_RXD", "input", "R", "UART2_RXD")]
    return s, ports


# --- ADC モジュール -----------------------------------------------------------

def adc():
    s = Sheet(COMMON / "adc.kicad_sch", 6)
    s.text("ADC: ADS8688A castellated module (pin names follow the physical module)", (30, 14), 2.5)
    s.text("AIN_xGND (the sense returns) are tied to GND right at the module: all sensors share the common ground",
           (30, 20), 1.5)
    nets = {31: "+5V", 32: "+5V", 17: "+3V3", 18: "+3V3",
            19: "GND", 20: "GND", 28: "GND", 29: "GND", 30: "GND", 33: "GND", 34: "GND", 35: "GND", 36: "GND",
            23: "ADC_CS", 24: "SPI_SCLK", 26: "SPI_MOSI", 22: "SPI_MISO",
            25: "_RST", 27: "_DAISY", 21: "_ALARM"}
    ain_p = {0: 5, 1: 8, 2: 9, 3: 12, 4: 14, 5: 16, 6: 1, 7: 3}         # チャネル → AIN_xP のピン
    ain_gnd = {0: 6, 1: 7, 2: 10, 3: 11, 4: 13, 5: 15, 6: 2, 7: 4}      # チャネル → AIN_xGND のピン
    nets.update({pin: f"AIN_{ch}P" for ch, pin in ain_p.items()})
    nets.update({pin: "GND" for pin in ain_gnd.values()})
    s.part("hat_modules:ADS8688A_Module", "U601", "ADS8688A_Module", "hat:ADS8688A_Module", (120, 86), nets)
    s.place_fields("U601", reference=(17.0, 33.0, "left"), value=(17.0, 35.1, "left"))

    # 電源
    s.wire("U601.31", (114, 54))
    s.wire("U601.32", (116, 60), (114, 60))
    s.power("+5V", (114, 54))
    s.wire((114, 56), (104, 56))
    cap(s, "C601", "10u", (104, 56), "+5V", "GND", fp=C0805)
    s.wire("U601.17", (124, 54))
    s.wire("U601.18", (126, 60), (124, 60))
    s.power("+3V3", (124, 54))
    s.wire((124, 56), (166, 56))
    cap(s, "C602", "1u", (148, 56), "+3V3", "GND")
    s.wire("U601.19", "U601.36")
    s.power("GND", "U601.30")

    # ホスト側
    s.wire("U601.23", (148, 72))
    s.port("ADC_CS", "input", at=(148, 72), angle=0)
    s.wire((140, 56), (140, 66))
    res(s, "R601", "10k", (140, 66), "+3V3", "ADC_CS")              # ホストが入力状態でも非選択を保つ
    for pin, name, shape in ((24, "SPI_SCLK", "input"), (26, "SPI_MOSI", "input"), (22, "SPI_MISO", "output")):
        end = s.stub(f"U601.{pin}", 4)
        s.port(name, shape, at=end, angle=0)
    s.wire((166, 56), (166, 80))
    res(s, "R602", "10k", (166, 80), "+3V3", "_RST")                # RST/PD は High 固定 (リセットは SPI コマンド)
    s.wire("U601.25", (166, 86))
    s.wire("U601.27", (152, 92))
    res(s, "R603", "10k", (144, 92), "_DAISY", "GND")               # 単独で使うときは DAISY を GND へ
    testpoint(s, "TP602", "DAISY", (152, 92), "_DAISY")
    s.wire("U601.21", (138, 100))
    testpoint(s, "TP601", "ALARM", (138, 100), "_ALARM")
    s.place_fields("TP601", reference=(2.0, 1.4, "left"), value=(2.0, 3.4, "left"))

    # アナログ入力。AIN_xP はメインコネクタへ直結 (入力フィルタと保護はモジュール側にある)。
    # AIN_xGND はモジュールを出たところで GND に落とす (センサは共通 GND)。
    ports = [("ADC_CS", "input", "L", "ADC_CS"), ("SPI_SCLK", "input", "L", "MSPI_SCLK"),
             ("SPI_MOSI", "input", "L", "MSPI_MOSI"), ("SPI_MISO", "output", "L", "MSPI_MISO")]
    for ch in range(8):
        s.port(f"AIN_{ch}P", "passive", at=s.stub(f"U601.{ain_p[ch]}", 4))
        ports.append((f"AIN_{ch}P", "passive", "R", f"AIN_{ch}P"))
        s.wire(f"U601.{ain_gnd[ch]}", s.pin(f"U601.{ain_gnd[ch]}").at_x(90))
    bottom = s.pin(f"U601.{ain_gnd[7]}").at_x(90).down(4)
    s.wire(s.pin(f"U601.{ain_gnd[0]}").at_x(90), bottom)
    s.power("GND", bottom)
    return s, ports


# --- スイッチ入力: TIC12400-Q1 -------------------------------------------------

SW_COUNT = 19        # メインコネクタに出す本数 (IC は 24 入力)


def sw_in():
    s = Sheet(COMMON / "sw_in.kicad_sch", 7)
    s.paper = "A3"
    s.text("Switch inputs: TIC12400-Q1 (switches to GND; wetting current supplied by the IC)", (30, 14), 2.5)
    in_pin = {0: 13, 1: 14, 2: 25, 3: 26, 4: 27, 5: 29, 6: 30, 7: 31, 8: 32, 9: 33, 10: 34, 11: 35,
              12: 36, 13: 1, 14: 2, 15: 3, 16: 4, 17: 5, 18: 6, 19: 7, 20: 8, 21: 10, 22: 11, 23: 12}
    nets = {37: "+12V", 38: "+12V", 19: "+3V3", 9: "GND", 28: "GND", 39: "GND", 21: "GND",
            15: "SW_CS", 16: "SPI_SCLK", 17: "SPI_MOSI", 18: "SPI_MISO", 24: "SW_INT",
            20: "_CAP_A", 23: "_CAP_D", 22: "_CAP_PRE"}
    for i in range(24):
        nets[in_pin[i]] = f"IN{i}" if i < SW_COUNT else None
    s.part("hat:TIC12400-Q1", "U701", "TIC12400QDCPRQ1",
           "Package_SO:HTSSOP-38-1EP_4.4x9.7mm_P0.5mm_EP2.74x4.75mm_ThermalVias", (220, 110), nets)
    s.place_fields("U701", reference=(12.0, 43.5, "left"), value=(12.0, 45.6, "left"))

    # 入力ごとの ESD 保護。データシートの ESD 定格 (ISO 10605 接触 ±8 kV) は「15 nF + 33 Ω」を
    # 外付けした条件なので、コネクタ側に 15 nF、IC との間に 33 Ω を置く。IC へは INn のラベルでつなぐ。
    ports = [("SW_CS", "input", "L", "SW_CS"), ("SPI_SCLK", "input", "L", "MSPI_SCLK"),
             ("SPI_MOSI", "input", "L", "MSPI_MOSI"), ("SPI_MISO", "output", "L", "MSPI_MISO"),
             ("SW_INT", "output", "L", "SW_INT")]
    for i in range(SW_COUNT):
        col, row = divmod(i, 10)
        a = Pt(44 + 56 * col, 36 + 16 * row)
        s.wire(a, a.right(14))
        s.port(f"SW{i}", "passive", at=a)
        # 0402: 外側の列のぶんはメインコネクタのピンの脇 (裏面) に置くので、1.25 mm ピッチに収まる大きさにする
        cap(s, f"C{711 + i}", "15n 50V", a.right(6), f"SW{i}", "GND")
        res(s, f"R{711 + i}", "33", a.right(14), f"SW{i}", f"IN{i}", "right")
        fields_above(s, f"R{711 + i}")
        ports.append((f"SW{i}", "passive", "R", f"SW{i}"))

    # 電源。VS は保護後の 12V。
    s.wire("U701.37", "U701.38")
    s.wire("U701.37", (216, 68))
    s.power("+12V", (216, 68))
    s.wire((216, 72), (206, 72))
    cap(s, "C701", "100n 50V", (206, 72), "+12V", "GND", fp=C0603)
    fields_left(s, "C701")
    s.wire("U701.19", (224, 72), (260, 72))
    s.wire((224, 72), (224, 68))
    s.power("+3V3", (224, 68))
    cap(s, "C702", "1u", (232, 72), "+3V3", "GND")
    s.wire("U701.9", "U701.21")                                     # RESET は GND 固定
    s.power("GND", "U701.39")

    # ホスト側。INT はオープンドレイン。CS はホストが入力状態でも非選択を保つ。
    s.wire((242, 72), (242, 82))
    res(s, "R701", "10k", (242, 82), "+3V3", "SW_INT")
    s.wire("U701.24", (248, 88))
    s.port("SW_INT", "output", at=(248, 88), angle=0)
    s.wire((260, 72), (260, 86))
    res(s, "R702", "10k", (260, 86), "+3V3", "SW_CS")
    s.wire("U701.15", (266, 92))
    s.port("SW_CS", "input", at=(266, 92), angle=0)
    for pin, name, shape in ((16, "SPI_SCLK", "input"), (17, "SPI_MOSI", "input"), (18, "SPI_MISO", "output")):
        end = s.stub(f"U701.{pin}", 4)
        s.port(name, shape, at=end, angle=0)
    # 内部レギュレータのコンデンサ
    s.wire("U701.20", (262, 106))
    cap(s, "C703", "100n", (262, 106), "_CAP_A", "GND")
    s.wire("U701.23", (250, 110))
    cap(s, "C704", "100n", (250, 110), "_CAP_D", "GND")
    s.wire("U701.22", (238, 114))
    cap(s, "C705", "1u", (238, 114), "_CAP_PRE", "GND")
    return s, ports


# --- RTC (DEBIX 版のみ) --------------------------------------------------------

def rtc():
    s = Sheet(COMMON / "rtc.kicad_sch", 8)
    s.text("RTC: RV-3032-C7 with rechargeable backup cell (trickle charge set in the RTC)", (30, 14), 2.5)
    # RV-3028-C7 の在庫が無いので RV-3032-C7 (同じ外形、ピン配置は VSS 以外すべて違う。2026-11-19)
    s.part("hat:RV-3032-C7", "U801", "RV-3032-C7", "Package_SON:MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm",
           (120, 80), {6: "+3V3", 5: "GND", 8: "I2C_SCL", 2: "I2C_SDA", 3: "RTC_INT",
                       1: "RTC_VBAT", 7: "_CLKOUT", 4: "_EVI"})
    s.place_fields("U801", reference=(13.5, 9.0, "left"), value=(13.5, 11.1, "left"))

    # 電源と I2C のプルアップ (DEBIX 側にプルアップがあれば実装しない)
    s.wire("U801.6", (118, 62), (72, 62))
    s.power("+3V3", (72, 62))
    cap(s, "C801", "100n", (110, 62), "+3V3", "GND")
    s.wire((102, 62), (102, 70))
    res(s, "R803", "4.7k", (102, 70), "+3V3", "I2C_SCL")
    s.wire("U801.8", (96, 76))
    s.port("I2C_SCL", "input", at=(96, 76))
    s.wire((78, 62), (78, 72))
    res(s, "R804", "4.7k", (78, 72), "+3V3", "I2C_SDA")
    s.wire("U801.2", (72, 78))
    s.port("I2C_SDA", "bidirectional", at=(72, 78))

    # バックアップ電池。充電は RTC 内蔵のトリクル充電。
    s.wire("U801.1", (120, 56), (136, 56))
    s.flag("RTC_VBAT", (125, 56))
    cap(s, "C802", "100n", (130, 56), "RTC_VBAT", "GND")
    s.wire((136, 56), (146, 56))
    res(s, "R801", "470", (146, 56), "RTC_VBAT", "_CELL", "right")
    s.wire("R801.2", (160, 56))
    s.part("Device:Battery_Cell", "BT801", "MS621T-FL11E", BATT, (160, 56), {1: "_CELL", 2: "GND"}, pin=1)

    # INT はオープンドレイン
    res(s, "R802", "10k", (144, 72), "+3V3", "RTC_INT")
    s.wire("U801.3", (150, 78))
    s.port("RTC_INT", "output", at=(150, 78), angle=0)
    s.wire("U801.7", (136, 82))
    testpoint(s, "TP801", "CLKOUT", (136, 82), "_CLKOUT")
    s.place_fields("TP801", reference=(2.0, 1.4, "left"), value=(2.0, 3.4, "left"))
    s.wire("U801.4", (98, 82))
    res(s, "R805", "10k", (104, 82), "_EVI", "GND")                 # 未使用の入力は固定
    testpoint(s, "TP802", "EVI", (98, 82), "_EVI")
    s.place_fields("TP802", reference=(-2.0, 1.4, "right"), value=(-2.0, 3.4, "right"))
    ports = [("I2C_SCL", "input", "L", "I2C_SCL"), ("I2C_SDA", "bidirectional", "L", "I2C_SDA"),
             ("RTC_INT", "output", "L", "RTC_INT")]
    return s, ports


# --- メインコネクタ (Harwin Gecko 2x25) -----------------------------------------

def main_conn():
    """ピン n (1〜25) の真下が n + 25。左端の 3 列 (6 ピン) は 12V 入力とその GND。"""
    s = Sheet(COMMON / "main_conn.kicad_sch", 9)
    s.text("Main connector: Harwin Gecko G125, 2x25 (pin n sits above pin n+25)", (30, 14), 2.5)
    s.text("12 V input: pins 1-3 in parallel (2 A per contact), return on pins 26-28. Wire all three pairs.",
           (30, 20), 1.5)
    # UART2 は 12V 入力のすぐ下 (基板の上の縁に近く、ホストのヘッダへ短く出られる)。電源出力 (5・6 番) は電流制限 IC の
    # 真横で CAN の北。予備ピンは CAN の南 (2026-10-14: 電源出力を CAN の南に置くと、IC への線が CAN の対の通り道を横切る)
    pins = {1: "VIN_12V", 2: "VIN_12V", 3: "VIN_12V", 26: "GND", 27: "GND", 28: "GND",
            4: "UART2_TXD", 29: "UART2_RXD",
            5: "+5V_SENS", 30: "GND", 6: "+3V3_EXT", 31: "GND",
            7: "CAN1_H", 32: "CAN1_L", 8: "CAN2_H", 33: "CAN2_L",
            9: "SPARE0", 34: "SPARE1", 10: "SPARE2", 35: "SPARE3",
            15: "GND", 40: "GND",                              # アナログ入力の GND 戻り (センサは共通 GND)
            16: "GND"}
    for ch in range(4):
        pins[11 + ch] = f"AIN_{ch}P"                           # 上段 11〜14: AIN_0P〜AIN_3P
        pins[36 + ch] = f"AIN_{ch + 4}P"                       # 下段 36〜39: AIN_4P〜AIN_7P
    free = [41, 17, 42, 18, 43, 19, 44, 20, 45, 21, 46, 22, 47, 23, 48, 24, 49, 25, 50]
    for i, p in enumerate(free[:SW_COUNT]):
        pins[p] = f"SW{i}"
    assert sorted(pins) == list(range(1, 51))
    s.part("Connector_Generic:Conn_02x25_Top_Bottom", "J901", "G125-MV15005L1P",
           "Connector_Harwin:Harwin_Gecko-G125-MVX5005L1X_2x25_P1.25mm_Vertical", (116, 84), pins)
    # 12V 入力の 3 ピンは外でまとめて、ポートは 1 個にする
    ends = [s.stub(f"J901.{number}", 4) for number in (1, 2, 3)]
    s.wire(*ends)
    s.port("VIN_12V", "passive", at=ends[0])
    ports = [("VIN_12V", "passive", "L", "VIN_12V")]
    for number, name in sorted(pins.items()):
        if name in (None, "GND", "VIN_12V"):
            continue
        end = s.stub(f"J901.{number}", 4)
        s.port(name, "passive", at=end, angle=180 if number <= 25 else 0)
        ports.append((name, "passive", "L", name))
    # GND は、ほかの端子の名前より外側まで引き出してからまとめて落とす
    for side in (range(1, 26), range(26, 51)):
        ends = [s.stub(f"J901.{number}", 20) for number in side if pins[number] == "GND"]
        s.wire(*ends)
        s.power("GND", ends[-1])
    return s, ports


# --- Pi 5 版: CAN コントローラ (MCP2518FD x2) ------------------------------------

def can_ctrl(directory):
    s = Sheet(directory / "can_ctrl.kicad_sch", 10)
    s.text("CAN controllers: MCP2518FD x2 on SPI1, one 40 MHz oscillator feeding both", (30, 14), 2.5)
    for k, y in ((1, 56), (2, 106)):
        u = f"U100{k}"
        s.part("hat:MCP2518FD_QBB", u, "MCP2518FDT-E/QBB",
               "Package_DFN_QFN:DFN-14-1EP_3x4.5mm_P0.65mm_EP1.65x4.25mm", (110, y),
               {14: "+3V3", 7: "GND", 15: "GND",
                10: "SPI_SCK", 11: "SPI_MOSI", 12: f"_SDO{k}", 13: f"CAN{k}_CS",
                6: f"_OSC1_{k}", 5: None,                      # 外部クロックを入れるので OSC2 は開放
                1: f"CAN{k}_TXD", 2: f"CAN{k}_RXD", 4: f"CAN{k}_INT",
                3: None, 8: None, 9: None})                    # CLKO、GPIO1、GPIO0/XSTBY は使わない
        s.place_fields(u, reference=(16.5, 22.2, "left"), value=(16.5, 24.3, "left"))
        s.wire(f"{u}.14", (110, y - 26))
        s.power("+3V3", (110, y - 26))
        s.wire((110, y - 24), (120, y - 24))
        cap(s, f"C100{k}", "100n", (120, y - 24), "+3V3", "GND")
        s.wire(f"{u}.7", f"{u}.15")
        s.power("GND", f"{u}.7")
        # SPI。1 個目に階層ラベルを置き、2 個目は同じ名前のラベルでつなぐ。
        s.wire(f"{u}.13", (78, y - 8))
        s.port(f"CAN{k}_CS", "input", at=(78, y - 8))
        res(s, f"R10{k}1", "10k", (86, y - 14), "+3V3", f"CAN{k}_CS")    # ホストが入力状態でも非選択を保つ
        if k == 1:
            s.port("SPI_SCK", "input", at=s.stub(f"{u}.10", 4))
            s.port("SPI_MOSI", "input", at=s.stub(f"{u}.11", 4))
        # SDO は 2 個を 1 本にまとめるので、それぞれ直列抵抗を通す
        s.wire(f"{u}.12", (90, y + 2))
        end = res(s, f"R10{k}3", "33", (90, y + 2), f"_SDO{k}", "SPI_MISO", "left")
        if k == 1:
            s.wire(end, (76, y + 2))
            s.port("SPI_MISO", "output", at=(76, y + 2))
        s.wire(f"{u}.6", (90, y + 8))
        res(s, f"R10{k}4", "33", (90, y + 8), f"_OSC1_{k}", "CLK_40M", "left")
        # CAN 側と割り込み
        res(s, f"R10{k}2", "10k", (134, y - 14), "+3V3", f"CAN{k}_INT")
        s.wire(f"{u}.4", (140, y - 8))
        s.port(f"CAN{k}_INT", "output", at=(140, y - 8), angle=0)
        s.port(f"CAN{k}_TXD", "output", at=s.stub(f"{u}.1", 4), angle=0)
        s.port(f"CAN{k}_RXD", "input", at=s.stub(f"{u}.2", 4), angle=0)
    # 40 MHz 発振器。OE は High 固定 (常時出力)。
    s.part("Oscillator:SiT8008xx-2x-xxE", "Y1001", "SiT8924BA-22-33E-40.000000",
           "Oscillator:Oscillator_SMD_SiT_PQFN-4Pin_3.2x2.5mm", (190, 70),
           {4: "+3V3", 2: "GND", 1: "+3V3", 3: "CLK_40M"})
    s.place_fields("Y1001", reference=(8.9, 5.0, "left"), value=(8.9, 7.1, "left"))
    s.wire("Y1001.4", (190, 54))
    s.power("+3V3", (190, 54))
    s.wire("Y1001.1", (180, 70), (180, 60), (190, 60))
    s.wire((190, 56), (212, 56))
    cap(s, "C1003", "100n", (202, 56), "+3V3", "GND")
    cap(s, "C1004", "10u", (212, 56), "+3V3", "GND", fp=C0805)
    s.wire("Y1001.3", (204, 70))
    s.label((204, 70), "CLK_40M")
    ports = [("SPI_SCK", "input", "L", "CAN_SPI_SCK"), ("SPI_MOSI", "input", "L", "CAN_SPI_MOSI"),
             ("SPI_MISO", "output", "L", "CAN_SPI_MISO"),
             ("CAN1_CS", "input", "L", "CAN1_CS"), ("CAN2_CS", "input", "L", "CAN2_CS"),
             ("CAN1_INT", "output", "L", "CAN1_INT"), ("CAN2_INT", "output", "L", "CAN2_INT"),
             ("CAN1_TXD", "output", "R", "CAN1_TXD"), ("CAN1_RXD", "input", "R", "CAN1_RXD"),
             ("CAN2_TXD", "output", "R", "CAN2_TXD"), ("CAN2_RXD", "input", "R", "CAN2_RXD")]
    return s, ports


# --- 最上位 ---------------------------------------------------------------------

def common_sheets():
    return [power_3v3(), can_phy(1), can_phy(2), gnss(), adc(), sw_in(), main_conn()]


def place_blocks(p, sheets, layout, spare):
    for sheet, ports in sheets:
        name = sheet.path.stem
        ports = [(port, shape, side, spare.get(net, net)) for port, shape, side, net in ports]
        p.block(sheet.path, name.upper(), layout[name], ports)


def mounting_holes(p):
    """取付穴 (M2.5、58 x 49 mm の配置)。回路にはつながない。"""
    for i in range(4):
        p.part("Mechanical:MountingHole", f"H{i + 1}", "M2.5", "MountingHole:MountingHole_2.7mm_M2.5",
               (262 + 12 * i, 170), {})
        p.place_fields(f"H{i + 1}", reference=(0, -4.2, None), value=(0, 4.2, None))


def join_power(p, rail, pins, reach):
    """同じ側に並んだ電源ピンを外へ引き出して 1 個の電源シンボルにまとめる。"""
    ends = [p.stub(pin, reach) for pin in pins]
    p.wire(*ends)
    p.power(rail, ends[0] if rail != "GND" else ends[-1])


def debix():
    p = Project(ROOT / "debix", "debix-hat")
    sheets = [power_in(p.dir, "4A (0452004.MRL)")] + common_sheets() + [rtc()]
    p.paper = "A3"
    p.text("DEBIX Infinity HAT - top level (J1 mates with the DEBIX J2 header, same pin numbers)", (30, 16), 3)
    layout = {"power_in": (30, 28), "power_3v3": (30, 40), "can1": (30, 54), "can2": (30, 68),
              "rtc": (30, 82), "gnss": (100, 28), "adc": (100, 56), "sw_in": (170, 28),
              "main_conn": (250, 28)}
    # DEBIX の余りピンは 3 本。メインコネクタの 4 本目 (40 番) は未接続。
    place_blocks(p, sheets, layout,
                 {"SPARE0": "GPIO3_IO20", "SPARE1": "ONOFF", "SPARE2": "SYS_nRST", "SPARE3": None})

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
          34: "RTC_INT", 36: "J2_36", 38: "J2_38"}
    p.part("Connector_Generic:Conn_02x20_Odd_Even", "J1", "DEBIX_J2",
           "Connector_PinSocket_2.00mm:PinSocket_2x20_P2.00mm_Vertical", (70, 170), j2)
    join_power(p, "GND", ["J1.5", "J1.7"], 22)
    join_power(p, "+5V", ["J1.6", "J1.8"], 8)
    # ADC とスイッチ IC で共有する SPI の直列抵抗 (駆動側であるホストの近くに置く)
    for i, (ref, a, b) in enumerate([("R1", "J2_MSPI_SCLK", "MSPI_SCLK"), ("R2", "J2_MSPI_MOSI", "MSPI_MOSI"),
                                     ("R3", "J2_ADC_CS", "ADC_CS"), ("R4", "J2_SW_CS", "SW_CS")]):
        res(p, ref, "33", (130, 154 + 8 * i), a, b, "right")
    # J2 19 番: 既定は M7 コンソールの TX。切り替えると GNSS TIMEPULSE (GPT1_CAPTURE1)
    p.part(JUMPER3, "JP1", "J2_19", JP3, (174, 160), {1: "M7_TXD", 2: "J2_UART4_TXD", 3: "GNSS_PPS"})
    p.part("Connector_Generic:Conn_01x06", "J3", "DEBUG_UART",
           "Connector_PinHeader_1.27mm:PinHeader_1x06_P1.27mm_Vertical", (214, 164),
           {1: "GND", 2: "LNX_TXD", 3: "LNX_RXD", 4: "GND", 5: "M7_TXD", 6: "M7_RXD"})
    join_power(p, "GND", ["J3.1", "J3.4"], 12)
    # J2 36・38 番: 既定は GNSS の PPS (36 = Linux 用、38 = M コア用)。DEBIX の LVDS 液晶は同じ 2 本を
    # バックライトの EN と PWM に使うので、ジャンパで PPS から切り離し、J4 から取り出せるようにしてある。
    p.part(JUMPER2, "JP2", "PPS_36", JP2, (176, 178), {1: "GNSS_PPS", 2: "J2_36"})
    p.part(JUMPER2, "JP3", "PPS_38", JP2, (176, 188), {1: "GNSS_PPS", 2: "J2_38"})
    p.part("Connector_Generic:Conn_01x02", "J4", "BACKLIGHT",
           "Connector_PinHeader_2.00mm:PinHeader_1x02_P2.00mm_Vertical", (214, 184), {1: "J2_36", 2: "J2_38"})
    mounting_holes(p)
    return p, sheets


# --- Pi 5 版の最上位 -------------------------------------------------------------

def rpi5():
    p = Project(ROOT / "rpi5", "rpi5-hat")
    sheets = [power_in(p.dir, "5A (0452005.MRL)")] + common_sheets() + [can_ctrl(p.dir)]
    p.paper = "A3"
    p.text("Raspberry Pi 5 HAT - top level (J1 = 40-pin header; CAN ch1 = can0, ch2 = can1 on the Pi)", (30, 16), 3)
    layout = {"power_in": (30, 28), "power_3v3": (30, 40), "can1": (30, 54), "can2": (30, 68),
              "can_ctrl": (30, 82), "gnss": (100, 28), "adc": (100, 56), "sw_in": (170, 28),
              "main_conn": (250, 28)}
    place_blocks(p, sheets, layout,
                 {"SPARE0": "GPIO2", "SPARE1": "GPIO3", "SPARE2": "GPIO12", "SPARE3": "GPIO16"})

    header = {1: "+3V3_PI", 17: None,                                  # 3.3V は ID EEPROM にだけ使う
              2: "+5V", 4: "+5V",
              6: "GND", 9: "GND", 14: "GND", 20: "GND", 25: "GND", 30: "GND", 34: "GND", 39: "GND",
              3: "GPIO2", 5: "GPIO3", 32: "GPIO12", 36: "GPIO16",
              7: "GNSS_SPI_CS", 26: "GNSS_SPI_CLK", 29: "GNSS_SPI_MISO", 31: "GNSS_SPI_MOSI",
              8: "GNSS_UART_TX", 10: "GNSS_UART_RX",
              13: "GNSS_RESET", 15: "GNSS_EXTINT", 16: "GNSS_PPS",
              12: "CAN1_CS", 11: "CAN2_CS", 22: "CAN1_INT", 18: "CAN2_INT",
              35: "CAN_SPI_MISO", 38: "CAN_SPI_MOSI", 40: "CAN_SPI_SCK",
              19: "HDR_MSPI_MOSI", 21: "MSPI_MISO", 23: "HDR_MSPI_SCLK", 24: "HDR_ADC_CS",
              33: "SW_INT", 37: "HDR_SW_CS",
              27: "ID_SD", 28: "ID_SC"}
    p.part("Connector_Generic:Conn_02x20_Odd_Even", "J1", "RPI_40PIN",
           "Connector_PinSocket_2.54mm:PinSocket_2x20_P2.54mm_Vertical", (70, 170), header)
    join_power(p, "+5V", ["J1.2", "J1.4"], 8)
    join_power(p, "GND", ["J1.6", "J1.14", "J1.20", "J1.30", "J1.34"], 18)
    join_power(p, "GND", ["J1.9", "J1.25", "J1.39"], 20)
    for i, (ref, a, b) in enumerate([("R1", "HDR_MSPI_SCLK", "MSPI_SCLK"), ("R2", "HDR_MSPI_MOSI", "MSPI_MOSI"),
                                     ("R3", "HDR_ADC_CS", "ADC_CS"), ("R4", "HDR_SW_CS", "SW_CS")]):
        res(p, ref, "33", (130, 154 + 8 * i), a, b, "right")

    # HAT+ の ID EEPROM (アドレス 0x50)。書き込むときは TP1 を GND に落とす。
    p.part("Memory_EEPROM:CAT24C256", "U1", "CAT24C32YI-GT3", "Package_SO:TSSOP-8_4.4x3mm_P0.65mm", (190, 176),
           {1: "GND", 2: "GND", 3: "GND", 4: "GND", 5: "ID_SD", 6: "ID_SC", 7: "_ID_WP", 8: "+3V3_PI"})
    p.place_fields("U1", reference=(9.5, 9.6, "left"), value=(9.5, 11.7, "left"))
    p.wire("U1.8", (190, 160))
    p.wire((174, 160), (240, 160))
    p.flag("+3V3_PI", (182, 160))
    cap(p, "C1", "100n", (174, 160), "+3V3_PI", "GND")
    p.wire("U1.1", (180, 174))
    p.wire("U1.2", (180, 176))
    p.wire("U1.3", (180, 178), (180, 174))
    p.wire((180, 178), (180, 182))
    p.power("GND", (180, 182))
    p.wire((204, 160), (204, 168))
    res(p, "R5", "3.9k", (204, 168), "+3V3_PI", "ID_SD")
    p.wire("U1.5", (208, 174))
    p.label((208, 174), "ID_SD")
    p.wire((222, 160), (222, 170))
    res(p, "R6", "3.9k", (222, 170), "+3V3_PI", "ID_SC")
    p.wire("U1.6", (226, 176))
    p.label((226, 176), "ID_SC")
    p.wire((240, 160), (240, 172))
    res(p, "R7", "1k", (240, 172), "+3V3_PI", "_ID_WP")
    p.wire("U1.7", (246, 178))
    testpoint(p, "TP1", "ID_WP", (246, 178), "_ID_WP")
    fields_left(p, "R5", "R6", "R7")
    mounting_holes(p)
    return p, sheets


TARGETS = {"debix": debix, "rpi5": rpi5}


def verify(project, sheets):
    """生成した回路図が、このスクリプトで指定した接続と全ピンで一致するかを調べる。

    「同じネット名を付けたピンは同じネット、違う名前なら違うネット」を、kicad-cli が
    書き出したネットリストで確かめる。線の引きまちがいや、線が別のピンに触れてしまった
    場合を、KiCad 自身の接続の解釈で見つけるためのもの。
    """
    _, pad_net = read_netlist(export_netlist(project.top))
    expected = {}

    def add(canvas, scope, port_map):
        for part in canvas.parts:
            for pin, net in part["nets"].items():
                if net is None:
                    continue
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


def build_sheets(names):
    """指定したシートだけを作り、1 枚ずつ PDF にする (描き方を確かめるときに使う)。"""
    _, sheets = debix()
    _, more = rpi5()
    table = {sheet.path.stem: sheet for sheet, _ in more + sheets}
    m = Mcp()
    try:
        for name in names:
            table[name].build(m)
    finally:
        m.close()
    for name in names:
        out = ROOT / "out" / f"sheet-{name}.pdf"
        out.parent.mkdir(exist_ok=True)
        subprocess.run(["kicad-cli", "sch", "export", "pdf", str(table[name].path), "-o", str(out)],
                       capture_output=True, text=True)
        print(f"{name}: {out}")
    return 0


def main():
    if "--sheet" in sys.argv:
        return build_sheets(sys.argv[sys.argv.index("--sheet") + 1].split(","))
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
