"""メインコネクタ (Harwin Gecko 50 ピン)。ピン配置は docs/spec.md 3.8 節。"""
from common import G
from sch import Sheet

PINS = {
    1: "VIN_12V", 2: "VIN_12V", 3: "VIN_12V", 4: "UART2_TXD", 5: "+5V_SENS", 6: "+3V3_EXT", 7: "CAN1_H", 8: "CAN2_H",
    9: "GPIO3_IO20", 10: "SYS_nRST", 11: "AIN_0P", 12: "AIN_1P", 13: "AIN_2P", 14: "AIN_3P", 15: "GND", 16: "GND",
    17: "SW1", 18: "SW3", 19: "SW5", 20: "SW7", 21: "SW9", 22: "SW11", 23: "SW13", 24: "SW15", 25: "SW17",
    26: "GND", 27: "GND", 28: "GND", 29: "UART2_RXD", 30: "GND", 31: "GND", 32: "CAN1_L", 33: "CAN2_L", 34: "ONOFF",
    35: None, 36: "AIN_4P", 37: "AIN_5P", 38: "AIN_6P", 39: "AIN_7P", 40: "GND",
    41: "SW0", 42: "SW2", 43: "SW4", 44: "SW6", 45: "SW8", 46: "SW10", 47: "SW12", 48: "SW14", 49: "SW16", 50: "SW18",
}


def schematic():
    s = Sheet("main_conn", "メインコネクタ (Gecko 50 ピン)", 9)
    s.text("メインコネクタ: Harwin Gecko G125-MV15005L1P (1.25 mm ピッチ、2 × 25)。35 番は予備 (未接続)", G(20, 14), 2.0)
    j = s.part("Connector_Generic:Conn_02x25_Top_Bottom", "J901", "G125-MV15005L1P",
               "Connector_Harwin:Harwin_Gecko-G125-MVX5005L1X_2x25_P1.25mm_Vertical", G(116, 84), PINS)
    done = set()
    for pin, net in PINS.items():
        left = pin <= 25
        at = j[pin]
        y = at.y / 127
        if net == "GND":
            s.wire(at, G(104 if left else 130, y))
        elif net == "VIN_12V":
            s.wire(at, G(104, y))
        elif net is not None:
            end = G(92 if left else 142, y)
            s.wire(at, end)
            s.port(net, "passive", end, "l" if left else "r")
            done.add(net)
    # 12V の 3 本をまとめる
    s.wire(G(104, 64), G(104, 60), G(92, 60))
    s.port("VIN_12V", "passive", G(92, 60), "l")
    # GND: 左は 15・16 番、右は 26〜28・30・31・40 番
    s.wire(G(104, 88), G(104, 112))
    s.power("GND", G(104, 112))
    s.wire(G(130, 88), G(130, 54), G(136, 54))
    s.power("GND", G(136, 54))
    return s
