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
