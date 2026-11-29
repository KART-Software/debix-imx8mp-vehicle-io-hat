"""メインコネクタ (JST PUD 40 ピン) と電源のコネクタ (JST XA 2 ピン)。ピン配置は docs/spec.md 3.8 節。

2026-11-29: Harwin Gecko 50 ピンから替えた。12 V の入力は別の 2 ピンへ、GNSS の UART2 は基板のテストパッドだけにして、
信号を 40 本にした。奇数番が東 (縁の側) の列、偶数番が西の列で、1・2 番が北の端 (Y 47)、39・40 番が南の端 (Y 9)。

並びは基板の通り道から決めた:
  1〜8 番   アナログ入力。ADC の入力の抵抗アレイ (北から ch5・4・2・3・0・1・7・6) から、部品面だけで交差せずに届く順
            (コネクタの西を北へ上がる 8 本の束。南のアレイの線ほど東を通り、南のピンで先に東へ折れる)
  9〜14 番  CAN1、センサ用の電源、CAN2。CAN の TVS (3.4 mm おき) をピンの真西に置けるように、あいだに電源を挟む
  15〜24 番 東の列が SW0〜SW4、西の列は GND 5 本。ここは抵抗アレイの真東で、西の列に部品 (15 nF) を置く場所が無い
  25〜38 番 SW5〜SW18。SW0〜SW12 (Y 33〜17) はスイッチ入力 IC の北の抵抗の列へ、SW13〜SW18 (Y 15〜11) は IC の南東へ
  39・40 番 SBC の SYS_nRST・ONOFF (直列 1 kΩ の R7・R6 を通る)。予備の GPIO3_IO20 はコネクタへ出さず、基板のテストパッド TP1 まで
            (GPIO3_IO20 は ADC の北の帯を部品面で東へ来る線で、部品面のアナログ入力の束を越えてピンへ届く道が無い。2026-11-29)
"""
from common import G
from sch import Sheet

PINS = {1: "AIN_4P", 2: "AIN_5P", 3: "AIN_3P", 4: "AIN_2P", 5: "AIN_1P", 6: "AIN_0P", 7: "AIN_6P", 8: "AIN_7P",
        9: "CAN1_H", 10: "CAN1_L", 11: "+5V_SENS", 12: "+3V3_EXT", 13: "CAN2_H", 14: "CAN2_L",
        15: "SW0", 16: "GND", 17: "SW1", 18: "GND", 19: "SW2", 20: "GND", 21: "SW3", 22: "GND", 23: "SW4", 24: "GND",
        39: "SYS_nRST", 40: "ONOFF"}
PINS.update({20 + i: f"SW{i}" for i in range(5, 19)})                # 25〜38 番: SW5〜SW18
POWER = {1: "VIN_12V", 2: "GND"}


def schematic():
    s = Sheet("main_conn", "メインコネクタ (JST PUD 40 ピン) と電源", 9)
    s.text("メインコネクタ: JST B40B-PUDSS (2.0 mm ピッチ、2 × 20、スルーホール)。16〜24 番の偶数は GND (アナログ入力・スイッチ・"
           "電源出力の戻り)。39・40 番は SBC の SYS_nRST・ONOFF", G(20, 14), 2.0)
    j = s.part("Connector_Generic:Conn_02x20_Odd_Even", "J901", "B40B-PUDSS",
               # フットプリントは標準の物の外形 (courtyard) の余白を、西の列の側だけ 0.5 → 0.25 mm に詰めた写し (lib/hat.pretty)。
               # 本体のすぐ西に ADC の入力の抵抗アレイがあり (本体まで 0.5 mm)、標準の余白では外形が重なる
               "hat:JST_PUD_B40B-PUDSS_2x20_P2.00mm_Vertical_Tight", G(116, 84), PINS)
    for pin, net in PINS.items():
        left = pin % 2 == 1
        at = j[pin]
        y = at.y / 127
        if net == "GND":
            s.wire(at, G(104 if left else 130, y))
        else:
            end = G(92 if left else 142, y)
            s.wire(at, end)
            s.port(net, "passive", end, "l" if left else "r")
    # GND: 右の列の 16〜24 番
    ys = sorted(j[p].y / 127 for p, n in PINS.items() if n == "GND")
    s.wire(G(130, ys[0]), G(130, ys[-1]), G(130, 116))
    s.power("GND", G(130, 116))
    # 電源のコネクタ: 12 V の入力と戻り (最大 3.3 A。docs/spec.md 3.1 節)
    # はじめは XH (手に入りやすさ) にしたが、同じ日に XA に替えた (2026-11-29)。XA はロックが付く。ピッチと定格 (3 A) は XH と同じ
    s.text("電源: JST B02B-XASK-1 (XA、2.5 mm ピッチ、2 ピン、3 A、ロック付き)。1 番が +12 V", G(160, 60), 2.0)
    k = s.part("Connector_Generic:Conn_01x02", "J902", "B02B-XASK-1",
               "Connector_JST:JST_XA_B02B-XASK-1_1x02_P2.50mm_Vertical", G(206, 80), POWER)
    s.wire(k[1], G(190, k[1].y / 127))
    s.port("VIN_12V", "passive", G(190, k[1].y / 127), "l")
    s.wire(k[2], G(196, k[2].y / 127), G(196, 92))
    s.power("GND", G(196, 92))
    return s
