"""電源入力: 12V → ヒューズ → TVS → 逆接保護 (理想ダイオード) → 降圧 5V。仕様は docs/spec.md 3.1 節。"""
from common import C, FP, G, R, TP
from sch import Sheet


def schematic():
    s = Sheet("power_in", "電源入力: 12V → 保護 → 5V 降圧", 1, paper="A3")
    s.text("12V 入力 → ヒューズ → TVS → 逆接保護 (LM74700 + N-ch FET) → フェライトビーズ → 降圧 LM61460 (5V、2.1 MHz)", G(20, 14), 2.5)
    y = 60
    # 入力、ヒューズ、TVS
    f = s.two("Device:Fuse", "F101", "4A (0452004.MRL)", "Fuse:Fuse_Littelfuse-NANO2-451_453", G(30, y), "r", "VIN_12V", "VIN_FUSED")
    s.wire(G(24, y), f[1])
    s.port("VIN_12V", "input", G(24, y), "l")
    s.two("Device:D_TVS", "D101", "SMBJ24CA", "Diode_SMD:D_SMB", G(42, y), "d", "VIN_FUSED", "GND")
    C(s, "C101", "22n 50V", G(52, y), "d", "VIN_FUSED", "GND", fp="C0603")
    # 逆接保護: FET のソースが入力側、ドレインが +12V 側。制御 IC は FET の下
    q = s.part("Transistor_FET:DMT6008LFG", "Q101", "DMT6007LFG-7", "Package_SON:Diodes_PowerDI3333-8", G(80, y + 2),
               {1: "VIN_FUSED", 2: "VIN_FUSED", 3: "VIN_FUSED", 4: "_gate", 5: "+12V"}, rot=90, mirror="y",
               fields=((0, -6.8), (0, -5.3)))
    u = s.part("Power_Management:LM74700", "U101", "LM74700QDBVRQ1", FP["SOT23-6"], G(80, 78),
               {"ANODE": "VIN_FUSED", "CATHODE": "+12V", "GATE": "_gate", "VCAP": "_vcap", "EN": "VIN_FUSED", "GND": "GND"})
    s.wire(f[2], q[1])
    s.label("VIN_FUSED", G(63, y))
    s.wire(u["GATE"], q[4])
    s.wire(u["ANODE"], G(74, y))
    s.wire(u["EN"], G(62, 82), G(62, y), bend="hv")
    c = C(s, "C102", "100n 50V", G(68, 80), "l", "_vcap", "VIN_FUSED", fp="C0603")
    s.wire(u["VCAP"], c[1])
    # +12V: 電解コンデンサ、ビーズ
    fb = s.two("Device:FerriteBead", "FB101", "BLM31KN121SH1", FP["L1206"], G(108, y), "r", "+12V", "BUCK_VIN")
    s.wire(q[5], fb[1])
    s.wire(u["CATHODE"], G(86, y))
    s.wire(G(92, y), G(92, 56))
    s.power("+12V", G(92, 56))
    s.two("Device:C_Polarized", "C103", "47u 50V", "Capacitor_SMD:CP_Elec_6.3x7.7", G(98, y), "d", "+12V", "GND")
    # 降圧の入力
    b = s.part("hat:LM61460", "U102", "LM61460AASQRJRRQ1", "hat:Texas_RJR0014A_VQFN-HR-14_4.0x3.5mm", G(200, 72),
               {"VIN1": "BUCK_VIN", "VIN2": "BUCK_VIN", "EN/SYNC": "BUCK_EN", "BIAS": "+5V", "RT": "_rt",
                "AGND": "GND", "PGND1": "GND", "PGND2": "GND", "SW": "BUCK_SW", "CBOOT": "_cboot", "RBOOT": "_rboot",
                "PGOOD": "BUCK_PGOOD", "FB": "BUCK_FB", "VCC": "_vcc"}, fields=((-6.4, -15.1), (0, 28)))
    s.wire(fb[2], b["VIN1"])
    s.label("BUCK_VIN", G(116, y))
    s.wire(b["VIN2"], G(186, 62), G(186, y))
    for i, (ref, value, fp) in enumerate([("C104", "4.7u 50V", "C1206"), ("C105", "4.7u 50V", "C1206"),
                                          ("C106", "100n 50V", "C0603"), ("C107", "100n 50V", "C0603")]):
        C(s, ref, value, G(126 + 10 * i, y), "d", "BUCK_VIN", "GND", fp=fp)
    s.two("Device:D_Schottky", "D102", "PMEG4010EH", FP["SOD123F"], G(166, y), "u", "BUCK_VIN", "+5V")
    r1 = R(s, "R101", "100k", G(178, y), "d", "BUCK_VIN", "BUCK_EN")
    r2 = R(s, "R102", "24.3k", G(178, 70), "d", "BUCK_EN", "GND")
    s.wire(r1[2], r2[1])
    s.wire(G(178, 68), b["EN/SYNC"])
    s.label("BUCK_EN", G(180, 68))
    # BIAS、RT、GND
    s.wire(b["BIAS"], G(170, 80), G(170, 76))
    s.power("+5V", G(170, 76))
    C(s, "C108", "100n", G(170, 80), "d", "+5V", "GND", side="l")
    s.wire(b["RT"], G(186, 84))
    R(s, "R103", "33.2k", G(186, 84), "d", "_rt", "GND", side="l")
    s.wire(b["AGND"], b["PGND2"])
    s.wire(b["PGND1"], G(200, 96))
    s.power("GND", G(200, 96))
    # スイッチノード、ブートストラップ
    l = s.two("Device:L", "L101", "4.7u", "Inductor_SMD:L_Wuerth_XHMI-6060", G(226, y), "r", "BUCK_SW", "+5V")
    s.wire(b["SW"], l[1])
    s.label("BUCK_SW", G(211, y))
    c = C(s, "C110", "100n", G(220, 66), "u", "_cboot", "BUCK_SW")
    s.wire(b["CBOOT"], G(214, 64), G(214, 66), c[1])
    r = R(s, "R104", "0", G(212, 70), "r", "_rboot", "_cboot", side="d")
    s.wire(b["RBOOT"], r[1])
    s.wire(r[2], G(220, 70), c[1])
    # 5V 出力
    s.wire(l[2], G(296, y), G(296, 56))
    s.power("+5V", G(296, 56))
    for i, (ref, value, fp) in enumerate([("C112", "47u 10V", "C1210"), ("C113", "47u 10V", "C1210"),
                                          ("C114", "47u 10V", "C1210"), ("C115", "100n", "C0402")]):
        C(s, ref, value, G(238 + 10 * i, y), "d", "+5V", "GND", fp=fp)
    # 帰還: 100k / 24.3k、位相進みの 1k + 22p
    r5 = R(s, "R105", "100k", G(278, y), "d", "+5V", "BUCK_FB")
    r7 = R(s, "R107", "24.3k", G(278, 80), "d", "BUCK_FB", "GND")
    s.wire(r5[2], r7[1])
    r6 = R(s, "R106", "1k", G(288, y), "d", "+5V", "_ff")
    c = C(s, "C111", "22p", G(288, 68), "d", "_ff", "BUCK_FB")
    s.wire(r6[2], c[1])
    s.wire(c[2], G(288, 80), G(278, 80))
    s.wire(b["FB"], G(278, 80))
    s.label("BUCK_FB", G(212, 80))
    # PGOOD、VCC
    r = R(s, "R108", "100k", G(228, 70), "d", "+5V", "BUCK_PGOOD")
    s.wire(b["PGOOD"], G(234, 76))
    s.label("BUCK_PGOOD", G(212, 76))
    TP(s, "TP101", "PGOOD", G(234, 76), "r", "BUCK_PGOOD")
    s.wire(b["VCC"], G(216, 84))
    C(s, "C109", "1u", G(216, 84), "d", "_vcc", "GND")
    # ERC 用の電源フラグ (外から来る電源と、受動部品を通ってくる電源)
    s.text("ERC 用の電源フラグ", G(24, 104), 1.8)
    for i, net in enumerate(["VIN_FUSED", "BUCK_VIN"]):
        yy = 112 + 8 * i
        s.wire(G(24, yy), G(40, yy))
        s.label(net, G(24, yy))
        s.flag(G(40, yy))
    for i, net in enumerate(["+12V", "+5V", "GND"]):
        xx = 56 + 18 * i
        s.wire(G(xx, 114), G(xx + 8, 114))
        s.power(net, G(xx, 114))
        s.flag(G(xx + 8, 114))
    return s
