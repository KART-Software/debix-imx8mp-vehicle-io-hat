"""ADC モジュール (ADS8688A、自作のはんだ付けモジュール)。仕様は docs/spec.md 3.5 節。"""
from common import C, FP, G, R, TP
from sch import Sheet


def schematic():
    s = Sheet("adc", "ADC モジュール (ADS8688A)", 6)
    s.text("ADC: ADS8688A モジュール。AIN_xGND はモジュールのすぐ脇で GND につなぐ。SDO の直列抵抗 22 Ω はモジュール側に実装済み", G(20, 14), 2.0)
    u = s.part("hat_modules:ADS8688A_Module", "U601", "ADS8688A_Module", "hat:ADS8688A_Module", G(120, 84),
               {**{f"AIN_{k}P": f"AIN_{k}P" for k in range(8)}, **{f"AIN_{k}GND": "GND" for k in range(8)},
                19: "GND", 20: "GND", 28: "GND", 29: "GND", 30: "GND", 33: "GND", 34: "GND", 35: "GND", 36: "GND",
                31: "+5V", 32: "+5V", 17: "+3V3", 18: "+3V3", "~{CS}": "ADC_CS", "SCLK": "MSPI_SCLK", "SDI": "MSPI_MOSI",
                "SDO": "MSPI_MISO", "~{RST}/~{PD}": "_rst", "DAISY": "_daisy", "ALARM": "_alarm"})
    for k in range(8):
        pin = u[f"AIN_{k}P"]
        s.wire(pin, G(74, pin.y / 127))
        s.port(f"AIN_{k}P", "input", G(74, pin.y / 127), "l")
        s.wire(u[f"AIN_{k}GND"], G(100, u[f"AIN_{k}GND"].y / 127))
    s.wire(G(100, 72), G(100, 106))
    s.power("GND", G(100, 106))
    s.wire(u[19], u[36])
    s.wire(u[30], G(120, 114))
    s.power("GND", G(120, 114))
    # 電源
    s.wire(u[31], u[32])
    s.wire(u[31], G(114, 52))
    s.power("+5V", G(114, 52))
    c = C(s, "C601", "10u", G(104, 56), "d", "+5V", "GND", fp="C0805", side="l")
    s.wire(c[1], G(114, 56))
    s.wire(u[17], u[18])
    s.wire(u[18], G(126, 52))
    s.power("+3V3", G(126, 52))
    c = C(s, "C602", "1u", G(136, 56), "d", "+3V3", "GND")
    s.wire(c[1], G(126, 56))
    # SPI
    for name, pin in (("ADC_CS", "~{CS}"), ("MSPI_SCLK", "SCLK"), ("MSPI_MOSI", "SDI"), ("MSPI_MISO", "SDO")):
        s.wire(u[pin], G(172, u[pin].y / 127))
        s.port(name, "output" if name == "MSPI_MISO" else "input", G(172, u[pin].y / 127), "r")
    r = R(s, "R601", "10k", G(152, 60), "d", "+3V3", "ADC_CS")
    s.wire(r[2], G(152, 70))
    # リセット、DAISY、ALARM
    r = R(s, "R602", "10k", G(154, 84), "l", "+3V3", "_rst")
    s.wire(u["~{RST}/~{PD}"], r[2])
    s.wire(u["DAISY"], G(152, 90))
    R(s, "R603", "10k", G(144, 90), "d", "_daisy", "GND")
    TP(s, "TP602", "DAISY", G(152, 90), "r", "_daisy")
    s.wire(u["ALARM"], G(152, 98))
    TP(s, "TP601", "ALARM", G(152, 98), "r", "_alarm")
    return s


# ---------------------------------------------------------------- 基板
# 原点は (37.3, 13.4)。モジュール (U601) の位置は floorplan.FIXED で決まっている。小物はすべて裏面。
# デジタル側のパッド (西の列、17〜32 番) は、パッドの西の端のすぐ外 (基板の X 37.22) にビアを 1 個ずつ打つ (ビアの列)。
# 内層 2 の幹線 (SPI・電源) はこのビアへ入り、裏面の小物もここからつなぐ。CAN の線はこの列のビアのあいだ (1.27 mm おき) を抜ける。
PLACE = {
    "C602": (0.75, 18.22, 90, "B"),         # +3V3 (17・18 番) と GND (19 番) のビアのあいだ
    "C601": (1.15, 2.5, 270, "B"),          # +5V (31・32 番) と GND (30 番) のビアのあいだ
    "R602": (1.15, 9.965, 0, "B"),          # RST のプルアップ: 25 番のビアの真東
    "R601": (1.15, 12.505, 0, "B"),         # CS のプルアップ: 23 番のビアの真東
    "R603": (0.7, 6.79, 90, "B"),           # DAISY のプルダウン: 27 番と GND (28 番) のビアのあいだ
    "TP602": (-1.7, 6.3, 0, "B"), "TP601": (-1.8, 15.045, 0, "B"),    # ジャンパの列の裏
}
STRIP = -1.49                               # パッドの中心からビアまで (西へ)
ROUTES = (
    # ---- デジタル側のパッドのビア (17〜32 番)。電源と GND は太く
    [("tap", f"U601.{n}", (STRIP, 0.0), 0.5 if n in (17, 18, 31, 32) else 0.3 if n in (19, 20, 28, 29, 30) else 0.2)
     for n in range(17, 33)]
    # ---- アナログ側の AIN_xGND (8 本) は、パッドのすぐ西で GND の面へ
    + [("tap", f"U601.{n}", (STRIP, 0.0), 0.3) for n in (2, 4, 6, 7, 10, 11, 13, 15)]
    # ---- モジュールの裏の大きな GND パッド 4 個
    + [("tap", "U601.33", (0.0, -2.0), 0.5), ("tap", "U601.34", (0.0, 2.0), 0.5),
       ("tap", "U601.35", (0.0, -2.0), 0.5), ("tap", "U601.36", (0.0, -2.0), 0.5)]
    + [
        # ---- +3V3 (17・18 番) と 1 µF
        ("path", "+3V3", [("U601.17", STRIP, 0.0), ("U601.18", STRIP, 0.0)], 0.3, "B"),
        ("link", "+3V3", ("U601.18", STRIP, 0.0), "C602.1", 0.3, "B"),
        ("link", "GND", ("U601.19", STRIP, 0.0), "C602.2", 0.3, "B"),
        # ---- +5V (31・32 番) と 10 µF
        ("path", "+5V", [("U601.31", STRIP, 0.0), ("U601.32", STRIP, 0.0)], 0.3, "B"),
        ("link", "+5V", ("U601.32", STRIP, 0.0), "C601.1", 0.4, "B"),
        ("link", "GND", ("U601.30", STRIP, 0.0), "C601.2", 0.4, "B"),
        # ---- RST と CS のプルアップ。+3V3 はモジュールの下のビア 1 個から
        ("path", "_rst", [("U601.25", STRIP, 0.0), "R602.2"], 0.2, "B"),
        ("path", "ADC_CS", [("U601.23", STRIP, 0.0), "R601.2"], 0.2, "B"),
        ("via", "+3V3", (3.0, 9.38)),
        ("link", "+3V3", "R602.1", (3.0, 9.38), 0.2, "B"),
        ("path", "+3V3", ["R602.1", "R601.1"], 0.2, "B"),
        # ---- DAISY: プルダウンとテストパッド
        ("link", "_daisy", ("U601.27", STRIP, 0.0), "R603.1", 0.2, "B"),
        ("link", "GND", ("U601.28", STRIP, 0.0), "R603.2", 0.2, "B"),
        ("path", "_daisy", [("U601.27", STRIP, 0.0), ("TP602.1", 0.495, 0.0), "TP602.1"], 0.2, "B"),
        # ---- ALARM: テストパッド
        ("path", "_alarm", [("U601.21", STRIP, 0.0), "TP601.1"], 0.2, "B"),
    ])
DEFER = {"+5V", "+3V3"}
PORTS = {**{name: ((f"U601.{n}", STRIP, 0.0), "I") for name, n in
            (("MSPI_MISO", 22), ("ADC_CS", 23), ("MSPI_SCLK", 24), ("MSPI_MOSI", 26), ("+3V3", 18), ("+5V", 31))},
         **{f"AIN_{k}P": (f"U601.{n}", "F") for k, n in ((6, 1), (7, 3), (0, 5), (1, 8), (2, 9), (3, 12), (4, 14), (5, 16))}}
