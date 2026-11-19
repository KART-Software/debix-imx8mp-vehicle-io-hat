"""ホスト (DEBIX Infinity の J2) のヘッダと、そのそばの部品: SPI の直列抵抗、デバッグ UART、PPS の切り替え、
LVDS 液晶のバックライト用ヘッダ。ピン配置は docs/pinmap-debix.md。"""
from common import FP, G, JP, R
from sch import Sheet

J2 = {
    1: None, 2: None, 3: None, 4: None,            # PoE (最大 57 V)。つながない
    5: "GND", 6: "+5V", 7: "GND", 8: "+5V", 9: "LNX_RXD", 10: "ONOFF", 11: "LNX_TXD", 12: "SYS_nRST",
    13: "GNSS_UART_RX", 14: "J2_ADC_CS", 15: "GNSS_UART_TX", 16: "J2_MSPI_MOSI", 17: "M7_RXD", 18: "MSPI_MISO",
    19: "J2_UART4_TXD", 20: "J2_MSPI_SCLK", 21: "I2C_SCL", 22: "J2_SW_CS", 23: "I2C_SDA", 24: "GNSS_SPI_MOSI",
    25: "SW_INT", 26: "GNSS_SPI_MISO", 27: "GPIO3_IO20", 28: "GNSS_SPI_CLK", 29: "GNSS_SPI_CS", 30: "GNSS_RESET",
    31: "CAN1_TXD", 32: "GNSS_EXTINT", 33: "CAN1_RXD", 34: "RTC_INT", 35: "CAN2_TXD", 36: "J2_36", 37: "CAN2_RXD",
    38: "J2_38", 39: "GND", 40: "GND",
}
# このシートの中だけで使うネット (ヘッダのピンにはラベルが付く)
LOCAL = {"LNX_RXD", "LNX_TXD", "M7_RXD", "J2_UART4_TXD", "J2_ADC_CS", "J2_MSPI_MOSI", "J2_MSPI_SCLK", "J2_SW_CS", "J2_36", "J2_38"}
# ホストから見た向き
OUTPUTS = {"GNSS_UART_TX", "I2C_SCL", "GNSS_SPI_MOSI", "GNSS_SPI_CLK", "GNSS_SPI_CS", "GNSS_RESET", "GNSS_EXTINT",
           "CAN1_TXD", "CAN2_TXD"}
BIDIR = {"I2C_SDA", "GPIO3_IO20", "ONOFF", "SYS_nRST"}


def schematic():
    s = Sheet("host", "ホストのヘッダ (DEBIX J2) とそのそばの部品", 10, paper="A3")
    s.side_gnd = True
    s.text("ホストのヘッダ: DEBIX Infinity の J2 (2 × 20、2.0 mm ピッチ)。1〜4 番は PoE なのでつながない", G(20, 14), 2.5)
    j = s.part("Connector_Generic:Conn_02x20_Odd_Even", "J1", "DEBIX_J2",
               "Connector_PinSocket_2.00mm:PinSocket_2x20_P2.00mm_Vertical", G(160, 110), J2)
    for pin, net in J2.items():
        if net is None or net in LOCAL or net in ("GND", "+5V"):
            continue
        left = pin % 2 == 1
        end = G(128 if left else 198, j[pin].y / 127)
        s.wire(j[pin], end)
        shape = "bidirectional" if net in BIDIR else "output" if net in OUTPUTS else "input"
        s.port(net, shape, end, "l" if left else "r")
    s.wire(j[5], G(150, 96))
    s.wire(j[7], G(150, 98), G(150, 96))
    s.wire(G(150, 96), G(142, 96))
    s.power("GND", G(142, 96), "d")
    s.wire(j[39], G(150, 130), G(150, 134))
    s.power("GND", G(150, 134), "d")
    s.wire(j[40], G(172, 130), G(172, 134))
    s.power("GND", G(172, 134), "d")
    s.wire(j[6], G(172, 96))
    s.wire(j[8], G(172, 98), G(172, 96))
    s.wire(G(172, 96), G(178, 96), G(178, 90))
    s.power("+5V", G(178, 90))

    # SPI の直列抵抗 (ヘッダのそばに置く)
    s.text("SPI の直列抵抗 (駆動側の終端。ヘッダのそばに置く)", G(214, 46), 1.8)
    for i, (ref, a, b) in enumerate((("R1", "J2_MSPI_SCLK", "MSPI_SCLK"), ("R2", "J2_MSPI_MOSI", "MSPI_MOSI"),
                                     ("R3", "J2_ADC_CS", "ADC_CS"), ("R4", "J2_SW_CS", "SW_CS"))):
        y = 56 + 8 * i
        r = R(s, ref, "33", G(232, y), "r", a, b)
        s.wire(G(214, y), r[1])
        s.label(a, G(215, y))
        s.wire(r[2], G(250, y))
        s.port(b, "output", G(250, y), "r")

    # デバッグ UART
    s.text("デバッグ UART (1.27 mm ピッチ): Linux と M7 のコンソール", G(30, 46), 1.8)
    s.part("Connector_Generic:Conn_01x06", "J3", "DEBUG_UART", "Connector_PinHeader_1.27mm:PinHeader_1x06_P1.27mm_Vertical", G(70, 60),
           {1: "GND", 2: "LNX_TXD", 3: "LNX_RXD", 4: "GND", 5: "M7_TXD", 6: "M7_RXD"})

    # PPS の行き先と、LVDS 液晶のバックライト用ヘッダ
    s.text("M7 の UART4 TXD (J2 の 19 番): 既定は M7 のコンソール。切り替えると GNSS の PPS", G(30, 82), 1.8)
    jp = s.part("Jumper:SolderJumper_3_Bridged12", "JP1", "J2_19", FP["JP3"], G(60, 94),
                {1: "M7_TXD", 2: "J2_UART4_TXD", 3: "GNSS_PPS"}, rot=270, fields=((-6, -3.4), (-6, -1.9)))
    s.wire(G(38, 94), jp[2])
    s.label("J2_UART4_TXD", G(39, 94))
    s.wire(jp[1], G(60, 88), G(76, 88))
    s.label("M7_TXD", G(62, 88))
    s.wire(jp[3], G(60, 100), G(80, 100))
    s.port("GNSS_PPS", "input", G(80, 100), "r", side="l")
    s.text("J2 の 36・38 番: 既定は PPS。LVDS 液晶を使うときは JP2・JP3 を切り、バックライトの 2 ピンを J4 に挿す", G(30, 112), 1.8)
    j4 = s.part("Connector_Generic:Conn_01x02", "J4", "BACKLIGHT", "Connector_PinHeader_2.00mm:PinHeader_1x02_P2.00mm_Vertical", G(96, 120),
                {1: "J2_36", 2: "J2_38"}, fields=((6, 0.2), (8.5, 1.8)))
    a = JP(s, "JP2", "PPS_36", G(56, 120), "r", "GNSS_PPS", "J2_36")
    s.wire(G(38, 120), a[1])
    s.label("GNSS_PPS", G(39, 120))
    b = JP(s, "JP3", "PPS_38", G(56, 130), "r", "GNSS_PPS", "J2_38", side="d")
    s.wire(G(38, 130), b[1])
    s.label("GNSS_PPS", G(39, 130))
    s.wire(a[2], j4[1])
    s.label("J2_36", G(66, 120))
    s.wire(b[2], G(88, 130), G(88, 122), j4[2])
    s.label("J2_38", G(66, 130))
    return s
