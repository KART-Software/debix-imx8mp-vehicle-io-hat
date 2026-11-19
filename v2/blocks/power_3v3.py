"""3.3V の LDO と、外へ出す電源 2 系統 (センサ用 5V、外部用 3.3V) の電流制限スイッチ。仕様は docs/spec.md 3.2 節。"""
from common import C, FP, G, R, TP
from sch import Sheet


def schematic():
    s = Sheet("power_3v3", "3.3V LDO と外部向け電源の電流制限", 2)
    s.text("3.3V: TPS7A8101 (出力 3.27 V = 0.8 V × (1 + 30.9k / 10k))", G(20, 14), 2.2)
    u = s.part("hat:TPS7A8101DRB", "U201", "TPS7A8101DRB", "Package_DFN_QFN:Texas_DRB0008A", G(70, 60),
               {8: "+5V", 7: "+5V", "EN": "+5V", "NR": "_nr", "GND": "GND", "EP": "GND", 1: "+3V3", 2: "+3V3", "FB": "_fb"})
    s.wire(G(30, 50), G(30, 54), u[8])
    s.power("+5V", G(30, 50))
    C(s, "C201", "10u", G(40, 54), "d", "+5V", "GND", fp="C0805")
    s.wire(u[7], G(56, 56), G(56, 54))
    s.wire(u["EN"], G(56, 60), G(56, 56))
    s.wire(u["NR"], G(56, 66))
    C(s, "C202", "470n", G(56, 66), "d", "_nr", "GND", side="l")
    s.wire(u["GND"], u["EP"])
    s.wire(u["GND"], G(70, 76))
    s.power("GND", G(70, 76))
    s.wire(u[1], G(126, 54), G(126, 50))
    s.power("+3V3", G(126, 50))
    s.wire(u[2], G(82, 56), G(82, 54))
    r1 = R(s, "R201", "30.9k", G(88, 54), "d", "+3V3", "_fb")
    r2 = R(s, "R202", "10k", G(88, 64), "d", "_fb", "GND")
    s.wire(r1[2], r2[1])
    s.wire(u["FB"], G(88, 62))
    c = C(s, "C203", "470n", G(98, 54), "d", "+3V3", "_fb")
    s.wire(c[2], G(98, 62), G(88, 62))
    C(s, "C204", "10u", G(108, 54), "d", "+3V3", "GND", fp="C0805")

    s.text("外へ出す電源は TPS2553 で電流を制限する (ILIM の抵抗で上限を決める)", G(20, 90), 2.2)
    for x, n, rail, port, c_in, r_lim, r_pu, tp, c_out, tp_fp in (
            (70, "2", "+5V", "+5V_SENS", ("C205", "100n"), ("R203", "49.9k"), "R205", ("TP201", "FAULT_5V"), "C206", "TP"),
            (166, "3", "+3V3", "+3V3_EXT", ("C207", "100n"), ("R204", "100k"), "R206", ("TP202", "FAULT_3V3"), "C208", "TP_TIGHT")):
        k = s.part("hat:TPS2553DBV", f"U20{n}", "TPS2553DBVR", FP["SOT23-6"], G(x, 114),
                   {"IN": rail, "EN": rail, "ILIM": f"_ilim{n}", "GND": "GND", "~{FAULT}": f"_fault{n}", "OUT": port})
        s.wire(G(x - 28, 106), G(x - 28, 110), k["IN"])
        s.power(rail, G(x - 28, 106))
        C(s, c_in[0], c_in[1], G(x - 22, 110), "d", rail, "GND")
        s.wire(k["EN"], G(x - 15, 114), G(x - 15, 110))
        s.wire(k["ILIM"], G(x - 15, 120))
        R(s, r_lim[0], r_lim[1], G(x - 15, 120), "d", f"_ilim{n}", "GND", side="l")
        r = R(s, r_pu, "100k", G(x + 18, 102), "d", "+3V3", f"_fault{n}")
        s.wire(r[2], G(x + 18, 110))
        s.wire(k["~{FAULT}"], G(x + 26, 110))
        TP(s, tp[0], tp[1], G(x + 26, 110), "r", f"_fault{n}", fp=tp_fp)
        s.wire(k["OUT"], G(x + 44, 116))
        s.port(port, "output", G(x + 44, 116), "r")
        C(s, c_out, "4.7u", G(x + 34, 116), "d", port, "GND", fp="C0603")
    return s
