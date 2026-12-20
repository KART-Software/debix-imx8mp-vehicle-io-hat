"""ブロックの定義で共通に使う、フットプリントの名前と部品を置く短い書き方。"""
from sch import G, Pt  # noqa: F401

FP = {
    "R0402": "Resistor_SMD:R_0402_1005Metric",
    "C0402": "Capacitor_SMD:C_0402_1005Metric",
    "C0603": "Capacitor_SMD:C_0603_1608Metric",
    "C0805": "Capacitor_SMD:C_0805_2012Metric",
    "C1206": "Capacitor_SMD:C_1206_3216Metric",
    "C1210": "Capacitor_SMD:C_1210_3225Metric",
    "L0402": "Inductor_SMD:L_0402_1005Metric",
    "L1206": "Inductor_SMD:L_1206_3216Metric",
    "TP": "TestPoint:TestPoint_Pad_D1.0mm",
    "TP_TIGHT": "hat:TestPoint_Pad_D1.0mm_Tight",
    "JP2": "Jumper:SolderJumper-2_P1.3mm_Bridged_RoundedPad1.0x1.5mm",
    "JP3": "Jumper:SolderJumper-3_P1.3mm_Bridged12_RoundedPad1.0x1.5mm",
    "SOT23": "Package_TO_SOT_SMD:SOT-23",
    "SOT23-5": "Package_TO_SOT_SMD:SOT-23-5",
    "SCT595": "hat:Infineon_PG-SCT595-5",       # TLE4250-2G。5 番だけ幅 1.2 mm の足なので SOT-23-5 のランドは使わない
    "SOT23-6": "Package_TO_SOT_SMD:SOT-23-6",
    "SOD123F": "Diode_SMD:D_SOD-123F",
}


def R(s, ref, value, at, d, n1, n2, fp="R0402", **o):
    """抵抗。1 番ピンを at に、2 番ピンを d (r/l/u/d) の側に置く。"""
    return s.two("Device:R", ref, value, FP[fp], at, d, n1, n2, **o)


def C(s, ref, value, at, d, n1, n2, fp="C0402", **o):
    return s.two("Device:C", ref, value, FP[fp], at, d, n1, n2, **o)


def TP(s, ref, value, at, d, net, fp="TP", **o):
    """テストパッド。ピンを at に置き、丸を d の側に向ける。"""
    rot = {"u": 0, "l": 90, "d": 180, "r": 270}[d]
    off = {"u": ((0, -5.2), (0, -3.8)), "d": ((0, 3.8), (0, 5.2)), "l": ((-6, -0.9), (-6, 0.9)), "r": ((6, -0.9), (6, 0.9))}[d]
    o.setdefault("fields", off)
    return s.part("Connector:TestPoint", ref, value, FP[fp], at, {1: net}, rot=rot, **o)


def JP(s, ref, value, at, d, n1, n2, **o):
    """はんだジャンパ (2 端子、既定で閉)。"""
    return s.two("Jumper:SolderJumper_2_Bridged", ref, value, FP["JP2"], at, d, n1, n2, **o)
