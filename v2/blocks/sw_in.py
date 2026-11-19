"""スイッチ入力 19 本 (TIC12400-Q1)。各入力に 15 nF + 33 Ω の ESD 用の部品。仕様は docs/spec.md 3.6 節。"""
from common import C, FP, G, R
from sch import Sheet

INPUTS = 19


def schematic():
    s = Sheet("sw_in", "スイッチ入力 (TIC12400-Q1)", 7, paper="A3")
    s.text("スイッチ入力: コネクタ → 15 nF (GND へ) → 33 Ω → IC。データシートの ESD 定格 (ISO 10605 接触 ±8 kV) の条件", G(20, 14), 2.2)
    u = s.part("hat:TIC12400-Q1", "U701", "TIC12400QDCPRQ1",
               "Package_SO:HTSSOP-38-1EP_4.4x9.7mm_P0.5mm_EP2.74x4.75mm_ThermalVias", G(220, 120),
               {**{f"IN{k}": (f"IN{k}" if k < INPUTS else None) for k in range(24)},
                37: "+12V", 38: "+12V", "VDD": "+3V3", "AGND": "GND", "DGND": "GND", "EP": "GND", "RESET": "GND",
                "~{INT}": "SW_INT", "~{CS}": "SW_CS", "SCLK": "MSPI_SCLK", "SI": "MSPI_MOSI", "SO": "MSPI_MISO",
                "CAP_A": "_cap_a", "CAP_D": "_cap_d", "CAP_Pre": "_cap_pre"})
    # 入力のセル: 5 段 × 4 列
    for k in range(INPUTS):
        x, y = 36 + 40 * (k // 5), 44 + 14 * (k % 5)
        r = R(s, f"R{711 + k}", "33", G(x + 12, y), "r", f"SW{k}", f"IN{k}")
        s.wire(G(x, y), r[1])
        s.port(f"SW{k}", "input", G(x, y), "l")
        C(s, f"C{711 + k}", "15n 50V", G(x + 6, y), "d", f"SW{k}", "GND")
        s.wire(r[2], G(x + 26, y))
        s.label(f"IN{k}", G(x + 20, y))
    # 電源
    s.wire(u[37], u[38])
    s.wire(u[37], G(216, 78))
    s.power("+12V", G(216, 78))
    c = C(s, "C701", "100n 50V", G(204, 82), "d", "+12V", "GND", fp="C0603", side="l")
    s.wire(c[1], G(216, 82))
    s.wire(u["VDD"], G(224, 78))
    s.power("+3V3", G(224, 78))
    c = C(s, "C702", "1u", G(234, 82), "d", "+3V3", "GND")
    s.wire(c[1], G(224, 82))
    s.wire(u["AGND"], u["RESET"])
    s.wire(u["EP"], G(220, 158))
    s.power("GND", G(220, 158))
    # SPI と割り込み
    for name, pin, shape in (("SW_INT", "~{INT}", "output"), ("SW_CS", "~{CS}", "input"), ("MSPI_SCLK", "SCLK", "input"),
                             ("MSPI_MOSI", "SI", "input"), ("MSPI_MISO", "SO", "output")):
        s.wire(u[pin], G(276, u[pin].y / 127))
        s.port(name, shape, G(276, u[pin].y / 127), "r")
    r = R(s, "R701", "10k", G(248, 86), "d", "+3V3", "SW_INT")
    s.wire(r[2], G(248, 98))
    r = R(s, "R702", "10k", G(260, 86), "d", "+3V3", "SW_CS")
    s.wire(r[2], G(260, 102))
    # 内部レギュレータのコンデンサ
    for ref, value, pin, net, x in (("C703", "100n", "CAP_A", "_cap_a", 264), ("C704", "100n", "CAP_D", "_cap_d", 252),
                                    ("C705", "1u", "CAP_Pre", "_cap_pre", 240)):
        s.wire(u[pin], G(x, u[pin].y / 127))
        C(s, ref, value, G(x, u[pin].y / 127), "d", net, "GND")
    return s
