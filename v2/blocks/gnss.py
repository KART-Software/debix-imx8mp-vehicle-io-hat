"""GNSS: u-blox ZED-X20P、USB-C、アンテナ給電、バックアップ電池、インターフェースの切り替え。仕様は docs/spec.md 3.4 節。"""
from common import C, FP, G, JP, R, TP
from sch import Sheet

SAME_LINE_BELOW = ((-1.8, 1.6), (2.2, 1.6))      # 抵抗の番号と値を、本体のすぐ下に 1 行で
SAME_LINE_ABOVE = ((-1.8, -1.5), (2.2, -1.5))


def schematic():
    s = Sheet("gnss", "GNSS: ZED-X20P", 5, paper="A3")
    s.text("GNSS: u-blox ZED-X20P (記号は ZED-F9P。ピン互換)", G(20, 14), 2.5)
    z = s.part("RF_GPS:ZED-F9P", "U501", "ZED-X20P", "RF_GPS:ublox_ZED", G(200, 130),
               {1: "GND", 3: "GND", 12: "GND", 14: "GND", 32: "GND", 37: "GND", 41: "GND", 48: "GND", 55: "GND",
                33: "+3V3", 34: "+3V3", "V_BCKP": "VBCKP", "V_USB": "V_USB", "VCC_RF": None,
                "USB_DM": "USB_DM", "USB_DP": "USB_DP", "TXD/SPI_MISO": "ZED_P42", "RXD/SPI_MOSI": "ZED_P43",
                "TXD2": "UART2_TXD", "RXD2": "ZED_RXD2", "SDA/~{SPI_CS}": "ZED_CS", "SCL/SPI_CLK": "ZED_CLK",
                "EXTINT": "GNSS_EXTINT", "~{SAFEBOOT}": "_safeboot", "~{RESET}": "GNSS_RESET", "D_SEL": "_dsel",
                "RF_IN": "RF", "TIMEPULSE": "GNSS_PPS", "ANT_OFF": None, "ANT_DETECT": None, "~{ANT_SHORT}": None,
                "RTK_STAT": None, "GEOFENCE_STAT": None, "TX_READY": None},
               fields=((-10, -21.2), (9, 21.2)))

    # ---- USB-C (左上)。VBUS は ZED の V_USB 検出用の LDO にだけ使う
    s.text("USB-C: VBUS は V_USB (ZED が USB の接続を知る) 用の 3.3 V LDO にだけつながる", G(20, 34), 1.8)
    j = s.part("Connector:USB_C_Receptacle_USB2.0_16P", "J501", "USB4145-03-0230-C",
               "hat:USB_C_Receptacle_GCT_USB4145-03-xxxx-C_16P_TopMnt_Vertical", G(40, 70),
               {"A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "SH": "GND",
                "A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS", "A5": "_cc1", "B5": "_cc2",
                "A7": "_dm", "B7": "_dm", "A6": "_dp", "B6": "_dp", "A8": None, "B8": None},
               fields=((-6, -15.2), (-13, 16)))
    s.wire(j["SH"], j["A1"])
    s.wire(j["A1"], G(40, 90))
    s.power("GND", G(40, 90))
    # VBUS → TVS → 10 Ω → LDO
    s.wire(j["A4"], G(56, 58), G(56, 44), G(74, 44))
    s.label("VBUS", G(57, 44))
    s.two("Device:D_Zener", "D502", "SMF5.0A", FP["SOD123F"], G(66, 44), "d", "VBUS", "GND")
    r = R(s, "R517", "10", G(74, 44), "r", "VBUS", "VBUS_F")
    u = s.part("Regulator_Linear:TPS7A20xxxDBV", "U502", "TPS7A2033PDBVR", FP["SOT23-5"], G(106, 46),
               {"IN": "VBUS_F", "EN": "+3V3", "GND": "GND", "OUT": "V_USB"}, fields=((-1, -5.3), (9, 7.2)))
    s.wire(r[2], u["IN"])
    s.label("VBUS_F", G(81, 44))
    C(s, "C503", "1u", G(90, 44), "d", "VBUS_F", "GND")
    s.wire(u["EN"], G(96, 46), G(96, 38))
    s.power("+3V3", G(96, 38))
    s.wire(u["OUT"], G(200, 44), z["V_USB"])
    s.label("V_USB", G(136, 44))
    C(s, "C504", "1u", G(120, 44), "d", "V_USB", "GND")
    R(s, "R502", "100k", G(130, 44), "d", "V_USB", "GND")
    # CC: 5.1 kΩ で GND (相手からデバイスに見える)
    r3 = R(s, "R503", "5.1k", G(58, 62), "r", "_cc1", "GND", fields=SAME_LINE_ABOVE)
    s.wire(j["A5"], r3[1])
    r4 = R(s, "R504", "5.1k", G(68, 64), "r", "_cc2", "GND", fields=SAME_LINE_BELOW)
    s.wire(j["B5"], r4[1])
    s.wire(r3[2], G(82, 62))
    s.wire(r4[2], G(78, 64), G(78, 62))
    s.power("GND", G(82, 62))
    # D+ / D-: ESD 保護 → 27 Ω → ZED
    s.wire(j["B7"], G(54, 70), G(54, 68))
    s.wire(j["B6"], G(54, 74))
    s.wire(j["A6"], G(54, 72), G(54, 74))
    r6 = R(s, "R506", "27", G(84, 68), "r", "_dm", "USB_DM")
    s.wire(j["A7"], r6[1])
    r5 = R(s, "R505", "27", G(84, 74), "r", "_dp", "USB_DP")
    s.wire(G(54, 74), r5[1])
    s.wire(r6[2], G(98, 68))
    s.label("USB_DM", G(91, 68))
    s.wire(r5[2], G(98, 74))
    s.label("USB_DP", G(91, 74))
    e = s.part("Power_Protection:TPD2E2U06DRL", "U503", "TPD2E2U06DRLR", "Package_TO_SOT_SMD:SOT-553", G(72, 86),
               {3: "_dm", 5: "_dp", 4: "GND", 1: None, 2: None}, fields=((8, -5.4), (10.5, 5.4)))
    s.wire(G(62, 68), G(62, 84), e[3])
    s.wire(G(60, 74), G(60, 88), e[5])

    # ---- 電源とバックアップ (ZED の上)
    s.wire(z[33], G(196, 102), G(156, 102), G(156, 98))
    s.power("+3V3", G(156, 98))
    C(s, "C501", "10u", G(166, 102), "d", "+3V3", "GND", fp="C0805")
    C(s, "C502", "100n", G(178, 102), "d", "+3V3", "GND")
    r = R(s, "R501", "1k", G(152, 90), "r", "_dk", "VBCKP")
    s.wire(r[2], G(198, 90), z["V_BCKP"])
    s.label("VBCKP", G(160, 90))
    d = s.two("Device:D_Schottky", "D501", "BAS70H", FP["SOD123F"], G(150, 90), "l", "_dk", "+3V3")
    s.wire(d[1], r[1])
    s.two("Device:Battery_Cell", "BT501", "MS621T-FL11E", "hat:Battery_Seiko_MS621T-FL11E_HandSolder", G(170, 90), "d", "VBCKP", "GND")
    C(s, "C507", "100n", G(190, 90), "d", "VBCKP", "GND", side="l")
    s.text("バックアップ: 3.3V → BAS70H → 1 kΩ → 電池 (MS621T) と V_BCKP", G(140, 80), 1.8)

    # ---- ホスト側のインターフェース (左下)。ジャンパで UART1 / SPI / UART2 を選ぶ
    s.text("インターフェースの切り替え (既定: ホストの UART は ZED の UART2 へ。docs/spec.md 3.4 節)", G(20, 108), 1.8)
    r = R(s, "R510", "33", G(66, 120), "l", "ZED_P42", "GNSS_SPI_MISO")
    s.wire(r[2], G(30, 120))
    s.port("GNSS_SPI_MISO", "output", G(30, 120), "l")
    s.wire(r[1], G(78, 120))
    s.label("ZED_P42", G(68, 120))
    r = R(s, "R511", "33", G(60, 128), "r", "GNSS_SPI_MOSI", "_mosi")
    s.wire(G(30, 128), r[1])
    s.port("GNSS_SPI_MOSI", "input", G(30, 128), "l")
    jp = JP(s, "JP504", "MOSI", G(72, 128), "r", "_mosi", "ZED_P43")
    s.wire(r[2], jp[1])
    s.wire(jp[2], G(92, 128))
    s.label("ZED_P43", G(82, 128))
    # ホストの UART RX: 既定は ZED の TXD2 (UART2)。切り替えると TXD (UART1)
    jp = s.part("Jumper:SolderJumper_3_Bridged12", "JP502", "UART_RX", FP["JP3"], G(60, 142),
                {1: "UART2_TXD", 2: "GNSS_UART_RX", 3: "ZED_P42"}, rot=270, fields=((-7, -3.4), (-7, -1.9)))
    s.wire(G(30, 142), jp[2])
    s.port("GNSS_UART_RX", "output", G(30, 142), "l")
    s.wire(jp[1], G(60, 136), G(76, 136))
    s.label("UART2_TXD", G(62, 136))
    s.wire(jp[3], G(60, 148), G(76, 148))
    s.label("ZED_P42", G(62, 148))
    # ホストの UART TX: 既定は 1 kΩ を通して ZED の RXD2。切り替えると RXD (UART1)
    jp = s.part("Jumper:SolderJumper_3_Bridged12", "JP503", "UART_TX", FP["JP3"], G(60, 164),
                {1: "_htx", 2: "GNSS_UART_TX", 3: "ZED_P43"}, rot=270, fields=((-7, -3.4), (-7, -1.9)))
    s.wire(G(30, 164), jp[2])
    s.port("GNSS_UART_TX", "input", G(30, 164), "l")
    r = R(s, "R516", "1k", G(66, 158), "r", "_htx", "ZED_RXD2")
    s.wire(jp[1], G(60, 158), r[1])
    s.wire(r[2], G(86, 158))
    s.label("ZED_RXD2", G(74, 158))
    s.wire(jp[3], G(60, 170), G(76, 170))
    s.label("ZED_P43", G(62, 170))
    # メインコネクタの UART2: RXD は 100 Ω (外部の機器を優先)、TXD は直結
    r = R(s, "R515", "100", G(60, 180), "r", "UART2_RXD", "ZED_RXD2")
    s.wire(G(30, 180), r[1])
    s.port("UART2_RXD", "input", G(30, 180), "l")
    s.wire(r[2], G(80, 180))
    s.label("ZED_RXD2", G(68, 180))
    s.wire(G(30, 188), G(48, 188))
    s.port("UART2_TXD", "output", G(30, 188), "l")
    s.label("UART2_TXD", G(34, 188))
    # SPI の CS / CLK、EXTINT、RESET
    r = R(s, "R512", "33", G(150, 132), "r", "GNSS_SPI_CS", "ZED_CS")
    s.wire(G(112, 132), r[1])
    s.port("GNSS_SPI_CS", "input", G(112, 132), "l")
    s.wire(r[2], z["SDA/~{SPI_CS}"])
    s.label("ZED_CS", G(172, 132))
    p = R(s, "R514", "10k", G(136, 122), "d", "+3V3", "GNSS_SPI_CS", side="l")
    s.wire(p[2], G(136, 132))
    r = R(s, "R513", "33", G(160, 134), "r", "GNSS_SPI_CLK", "ZED_CLK", fields=SAME_LINE_BELOW)
    s.wire(G(112, 134), r[1])
    s.port("GNSS_SPI_CLK", "input", G(112, 134), "l")
    s.wire(r[2], z["SCL/SPI_CLK"])
    s.label("ZED_CLK", G(172, 134))
    s.wire(G(112, 138), z["EXTINT"])
    s.port("GNSS_EXTINT", "input", G(112, 138), "l")
    s.wire(G(112, 144), z["~{RESET}"])
    s.port("GNSS_RESET", "input", G(112, 144), "l")
    s.wire(z["~{SAFEBOOT}"], G(176, 142))
    TP(s, "TP501", "SAFEBOOT", G(176, 142), "l", "_safeboot", fields=((-9, 0), (-9, 0)), hide_value=True)
    jp = JP(s, "JP501", "D_SEL", G(180, 146), "l", "_dsel", "GND", side="d")
    s.wire(z["D_SEL"], jp[1])

    # ERC 用の電源フラグ (抵抗を通ってくる電源)
    s.text("ERC 用の電源フラグ", G(250, 172), 1.8)
    for i, net in enumerate(["VBUS_F", "VBCKP"]):
        s.wire(G(250, 180 + 8 * i), G(266, 180 + 8 * i))
        s.label(net, G(250, 180 + 8 * i))
        s.flag(G(266, 180 + 8 * i))

    # ---- 右側: PPS とアンテナ
    s.wire(z["TIMEPULSE"], G(240, 138))
    s.port("GNSS_PPS", "output", G(240, 138), "r")
    sma = s.part("Connector:Conn_Coaxial", "J502", "SMA", "Connector_Coaxial:SMA_Samtec_SMA-J-P-H-ST-EM1_EdgeMount", G(294, 126),
                 {1: "RF", 2: "GND"}, fields=((4, -3.4), (4, -1.9)))
    s.wire(z["RF_IN"], sma[1])
    s.label("RF", G(216, 126))
    s.text("アンテナ給電: 3.3V → ビーズ → 電流制限 (約 60 mA) → 47 nH → RF", G(226, 76), 1.8)
    l = s.two("Device:L", "L501", "LQG15HS47NJ02", FP["L0402"], G(262, 120), "d", "ANT_A", "RF", side="l")
    q1 = s.part("Transistor_BJT:BC857", "Q501", "BC857B", FP["SOT23"], G(260, 106), {1: "_qb", 2: "_qe", 3: "ANT_A"}, mirror="x",
                fields=((8, -1), (9, 0.6)))
    s.wire(q1[3], l[1])
    s.label("ANT_A", G(262, 114))
    c = C(s, "C506", "10n", G(274, 116), "d", "ANT_A", "GND")
    s.wire(G(262, 116), c[1])
    r7 = R(s, "R507", "10", G(262, 86), "d", "_vant", "_qe")
    s.wire(r7[2], q1[2])
    q2 = s.part("Transistor_BJT:BC857", "Q502", "BC857B", FP["SOT23"], G(246, 98), {1: "_qe", 2: "_q2e", 3: "_qb"}, rot=180,
                fields=((-8, -1), (-9, 0.6)))
    s.wire(q2[1], G(262, 98))
    r8 = R(s, "R508", "220", G(244, 86), "d", "_vant", "_q2e", side="l")
    s.wire(r8[2], q2[2])
    s.wire(q2[3], G(244, 106), q1[1], bend="vh")
    r9 = R(s, "R509", "2.2k", G(244, 108), "d", "_qb", "GND", side="l")
    s.wire(G(244, 106), r9[1])
    fb = s.two("Device:FerriteBead", "FB501", "BLM15HB121SH1", FP["L0402"], G(230, 86), "r", "+3V3", "_vant")
    s.wire(fb[1], G(220, 86), G(220, 82))
    s.power("+3V3", G(220, 82))
    s.wire(fb[2], G(274, 86))
    C(s, "C505", "100n", G(274, 86), "d", "_vant", "GND")
    return s
