"""RTC (RV-3032-C7) と充電式のバックアップ電池。仕様は docs/spec.md 3.7 節。"""
from common import C, FP, G, R, TP
from sch import Sheet


def schematic():
    s = Sheet("rtc", "RTC: RV-3032-C7 と充電式のバックアップ電池", 8)
    s.text("RTC: RV-3032-C7。電池への切り替えと充電は RTC の中 (EEPROM C0h = 0x55 を書く。docs/spec.md 3.7 節)", G(20, 14), 2.2)
    u = s.part("hat:RV-3032-C7", "U801", "RV-3032-C7", "Package_SON:MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm", G(110, 84),
               {"VDD": "+3V3", "VSS": "GND", "SCL": "I2C_SCL", "SDA": "I2C_SDA", "~{INT}": "RTC_INT",
                "VBACKUP": "RTC_VBAT", "CLKOUT": "_clkout", "EVI": "_evi"})
    # I2C とプルアップ
    s.wire(u["SCL"], G(66, 80))
    s.port("I2C_SCL", "input", G(66, 80), "l")
    s.wire(u["SDA"], G(66, 82))
    s.port("I2C_SDA", "bidirectional", G(66, 82), "l")
    r = R(s, "R803", "4.7k", G(88, 68), "d", "+3V3", "I2C_SCL")
    s.wire(r[2], G(88, 80))
    r = R(s, "R804", "4.7k", G(78, 68), "d", "+3V3", "I2C_SDA")
    s.wire(r[2], G(78, 82))
    # EVI は使わないので GND へ落とす
    s.wire(u["EVI"], G(88, 86))
    R(s, "R805", "10k", G(94, 86), "d", "_evi", "GND")
    TP(s, "TP802", "EVI", G(88, 86), "l", "_evi")
    # 電源
    s.wire(u["VDD"], G(108, 72), G(102, 72), G(102, 62))
    s.power("+3V3", G(102, 62))
    c = C(s, "C801", "100n", G(96, 66), "d", "+3V3", "GND")
    s.wire(c[1], G(102, 66))
    # バックアップ: RTC の VBACKUP → 直列抵抗 → 電池
    s.wire(u["VBACKUP"], G(110, 62), G(130, 62))
    s.label("RTC_VBAT", G(111, 62))
    s.flag(G(120, 62))
    c = C(s, "C802", "100n", G(124, 62), "d", "RTC_VBAT", "GND")
    r = R(s, "R801", "470", G(130, 62), "r", "RTC_VBAT", "_bat")
    b = s.two("Device:Battery_Cell", "BT801", "MS621T-FL11E", "hat:Battery_Seiko_MS621T-FL11E_HandSolder", G(142, 62), "d", "_bat", "GND")
    s.wire(r[2], b[1])
    # 割り込みと CLKOUT
    s.wire(u["~{INT}"], G(146, 82))
    s.port("RTC_INT", "output", G(146, 82), "r")
    r = R(s, "R802", "10k", G(132, 70), "d", "+3V3", "RTC_INT")
    s.wire(r[2], G(132, 82))
    s.wire(u["CLKOUT"], G(126, 86))
    TP(s, "TP801", "CLKOUT", G(126, 86), "r", "_clkout")
    return s
