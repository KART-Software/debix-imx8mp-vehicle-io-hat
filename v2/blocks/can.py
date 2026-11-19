"""CAN のトランシーバ 1 チャネル分 (TCAN1044AV)、終端、ESD 保護。2 回使う (部品番号 3xx と 4xx)。仕様は docs/spec.md 3.3 節。"""
from common import C, FP, G, JP, R
from sch import Sheet


def schematic():
    s = Sheet("can", "CAN トランシーバ (1 チャネル分。CAN1 と CAN2 で共用)", 3)
    s.text("CAN: TCAN1044AV (VIO 3.3 V)。終端はスプリット 60.4 Ω ×2 + 4.7 nF で、ジャンパ 2 個を切ると外れる", G(20, 14), 2.2)
    u = s.part("hat:TCAN1044AV", "U{n}01", "TCAN1044AVDDFRQ1", "Package_TO_SOT_SMD:Texas_DDF0008A_SOT-8_1.6x2.9mm_P0.65mm", G(110, 80),
               {"TXD": "_txd", "RXD": "_rxd", "STB": "_stb", "GND": "GND", "VCC": "+5V", "VIO": "+3V3", "CANH": "CANH", "CANL": "CANL"})
    # ホスト側: 0 Ω (ここで切り離せる)
    r = R(s, "R{n}01", "0", G(80, 76), "r", "TXD", "_txd")
    s.wire(G(66, 76), r[1])
    s.wire(r[2], u["TXD"])
    s.port("TXD", "input", G(66, 76), "l")
    r = R(s, "R{n}02", "0", G(80, 80), "r", "RXD", "_rxd", side="d")
    s.wire(G(66, 80), r[1])
    s.wire(r[2], u["RXD"])
    s.port("RXD", "output", G(66, 80), "l")
    # STB: ジャンパで GND (常時動作)。切ると IC 内のプルアップでスタンバイ
    j = JP(s, "JP{n}03", "STB", G(94, 86), "l", "_stb", "GND")
    s.wire(u["STB"], j[1])
    # 電源
    s.wire(u["VCC"], G(106, 60))
    s.power("+5V", G(106, 60))
    c = C(s, "C{n}01", "100n", G(96, 64), "d", "+5V", "GND", side="l")
    s.wire(c[1], G(106, 64))
    s.wire(u["VIO"], G(114, 60))
    s.power("+3V3", G(114, 60))
    c = C(s, "C{n}02", "100n", G(124, 64), "d", "+3V3", "GND")
    s.wire(c[1], G(114, 64))
    # バス側
    s.wire(u["CANH"], G(190, 76))
    s.port("CANH", "bidirectional", G(190, 76), "r")
    s.wire(u["CANL"], G(190, 80))
    s.port("CANL", "bidirectional", G(190, 80), "r")
    d = s.part("Power_Protection:NUP2105L", "D{n}01", "ESD2CANFD24-Q1", FP["SOT23"], G(150, 92), {1: "CANH", 2: "CANL", 3: "GND"},
               fields=((8, -1), (10.5, 0.6)))
    s.wire(d[1], G(148, 76))
    s.wire(d[2], G(152, 80))
    # スプリット終端
    y = 112
    j1 = JP(s, "JP{n}01", "TERM", G(132, y), "r", "CANH", "_ta")
    s.wire(G(128, 76), G(128, y), j1[1])
    r3 = R(s, "R{n}03", "60.4", G(142, y), "r", "_ta", "_mid")
    s.wire(j1[2], r3[1])
    r4 = R(s, "R{n}04", "60.4", G(156, y), "r", "_mid", "_tb")
    s.wire(r3[2], r4[1])
    j2 = JP(s, "JP{n}02", "TERM", G(164, y), "r", "_tb", "CANL")
    s.wire(r4[2], j2[1])
    s.wire(j2[2], G(176, y), G(176, 80))
    c = C(s, "C{n}03", "4.7n", G(152, y + 2), "d", "_mid", "GND")
    s.wire(c[1], G(152, y))
    return s
