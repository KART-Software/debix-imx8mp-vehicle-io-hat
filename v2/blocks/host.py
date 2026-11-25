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
# DEBIX の J10 (LVDS、マニュアル 表 5) の 1〜18 番。1〜3 番は液晶の 5 V、7〜12・15〜18 番は LVDS0 の 5 対。HAT では GND だけつなぐ
J10 = {**{n: None for n in range(1, 19)}, 4: "GND", 5: "GND", 6: "GND", 13: "GND", 14: "GND"}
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

    # LVDS のヘッダ (DEBIX の J10) の 1〜18 番を HAT の上へ貫通させるソケット。信号は HAT ではどこにもつながない
    s.text("LVDS の貫通ソケット: DEBIX の J10 (2 × 15) の 1〜18 番。足の長いソケットで HAT の上へ出す。GND だけ HAT につなぐ", G(214, 96), 1.8)
    s.part("Connector_Generic:Conn_02x09_Odd_Even", "J5", "DEBIX_J10_1-18", "hat:PinSocket_2x09_P2.00mm_PassThrough", G(232, 116), J10)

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


# ---------------------------------------------------------------- 基板 (段階 3)
# 位置の決まっている部品: J1 (裏面。n 番ピンは X = 54 − 2 × ((n − 1) // 2)、奇数番 Y 54.7、偶数番 Y 52.7)、J4 (1 番 9.0, 47.6)。
# 下の A(x, y) は基板座標で書いた点を、ブロックの原点 (floorplan.ORIGINS["host"]) からの相対座標に直す。
OX, OY = 14.5, 46.0


def A(x, y):
    return (round(x - OX, 4), round(y - OY, 4))


def AP(x, y, rot, side):
    return (round(x - OX, 4), round(y - OY, 4), rot, side)


SPI_R = (("R1", 20, 36.0), ("R4", 22, 34.0), ("R2", 16, 40.0), ("R3", 14, 42.0))     # (抵抗, J1 のピン, X)
PLACE = {
    # ---- SPI の直列抵抗: ヘッダの偶数番のピンの真南の部品面 (裏面はデバッグ UART の 4 本が横切る)
    **{ref: AP(x, 50.95, 270, "F") for ref, _, x in SPI_R},
    # ---- デバッグ UART: ZED の東、西の縦の幹線のすぐ西。1 番が北
    "J3.1": AP(26.15, 30.6, 0, "F"),
    "JP1": AP(26.0, 20.6, 270, "F"),                # J3 の南。1 番 (M7_TXD) が北
    # ---- PPS のジャンパ: J4 のすぐ北。PPS のパッドどうしを向かい合わせる
    "JP3": AP(8.4, 50.5, 180, "F"), "JP2": AP(11.9, 50.5, 0, "F"),
}
ROUTES = (
    # ---- SPI の直列抵抗: ピン → 抵抗 → 真南のビア (内層 2 の幹線へ)
    [("path", net, [f"J1.{pin}", f"{ref}.1"], 0.2, "F")
     for (ref, pin, _), net in zip(SPI_R, ("J2_MSPI_SCLK", "J2_SW_CS", "J2_MSPI_MOSI", "J2_ADC_CS"))]
    + [("tap", f"{ref}.2", (0.0, -1.44), 0.2) for ref, _, _ in SPI_R]
    + [
        # ---- +5V: 6・8 番を両面でつなぎ、部品面で南へ (電源入力のブロックの +5V の太い線の端 50.0, 49.7 に重なる)
        ("path", "+5V", ["J1.8", "J1.6"], 1.2, "F"), ("path", "+5V", ["J1.8", "J1.6"], 1.2, "B"),
        ("path", "+5V", ["J1.6", A(50.0, 49.7)], 1.5, "F"),
        # ---- デバッグ UART (裏面): 奇数番のピン → 偶数番のピンのあいだを南へ → 帯を西へ → 西の縦の通り道を J3 へ。
        #      西のピンの線ほど北・西を通る (交差しない)。縦の 4 本は X 27.65〜28.85 (内層 2 の幹線 X 29.2〜 と重ならない)。J3 の西側へ回る 2 本は幅 0.15 mm
        ("path", "J2_UART4_TXD", ["J1.19", A(35.0, 53.7), A(35.0, 51.7), A(34.6, 51.3), A(28.15, 51.3), A(27.65, 50.8),
                                  A(27.65, 32.2), A(27.35, 31.9), A(25.35, 31.9)], 0.2, "B"),
        ("path", "J2_UART4_TXD", [A(25.35, 31.9), A(24.95, 31.5), A(24.95, 20.6)], 0.15, "B"),
        ("via", "J2_UART4_TXD", A(24.95, 20.6)), ("path", "J2_UART4_TXD", [A(24.95, 20.6), "JP1.2"], 0.2, "F"),
        ("path", "M7_RXD", ["J1.17", A(37.0, 53.7), A(37.0, 51.3), A(36.6, 50.9), A(28.55, 50.9), A(28.05, 50.4),
                            A(28.05, 31.8), A(27.75, 31.5), A(25.7, 31.5)], 0.2, "B"),
        ("path", "M7_RXD", [A(25.7, 31.5), A(25.3, 31.1), A(25.3, 24.6), A(25.65, 24.25), "J3.6"], 0.15, "B"),
        ("path", "LNX_TXD", ["J1.11", A(43.0, 53.7), A(43.0, 50.9), A(42.6, 50.5), A(28.95, 50.5), A(28.45, 50.0),
                             A(28.45, 29.63), A(28.15, 29.33), "J3.2"], 0.2, "B"),
        ("path", "LNX_RXD", ["J1.9", A(45.0, 53.7), A(45.0, 50.15), A(44.6, 49.75), A(29.35, 49.75), A(28.85, 49.25),
                             A(28.85, 28.36), A(28.55, 28.06), "J3.3"], 0.2, "B"),
        ("path", "M7_TXD", ["JP1.1", A(25.2, 22.7), A(25.2, 25.17), A(25.55, 25.52), "J3.5"], 0.2, "F"),
        # ---- PPS: ZED の 53 番 → J4 の東を北へ → JP2・JP3 の向かい合うパッド
        ("path", "GNSS_PPS", ["U501.53", A(9.9, 44.4), A(10.15, 44.65), A(10.15, 50.5), "JP2.1"], 0.2, "F"),
        ("path", "GNSS_PPS", [A(10.15, 50.5), "JP3.1"], 0.2, "F"),
        # ---- J2 の 36・38 番: J4 (挿入部品) から裏面でヘッダへ。ジャンパの反対側のパッドは J4 のピンへ
        ("path", "J2_38", ["JP3.2", A(7.75, 49.1), A(7.0, 48.35), "J4.2"], 0.2, "F"),
        ("path", "J2_38", ["J4.2", A(7.0, 50.2), A(7.8, 51.0), A(17.3, 51.0), A(18.0, 51.7), "J1.38"], 0.2, "B"),
        ("via", "J2_36", A(13.45, 50.4)), ("path", "J2_36", ["JP2.2", A(13.45, 50.4)], 0.2, "F"),
        ("path", "J2_36", ["J4.1", A(9.0, 50.0), A(9.4, 50.4), A(19.1, 50.4), A(20.0, 51.3), "J1.36"], 0.2, "B"),
    ])
# GNSS_PPS は JP1 の 3 番 (J3 の南) へも行く。そこは段階 4 (モジュールの下を通す)
DEFER = {"+5V", "GNSS_PPS"}
PORTS = {
    "MSPI_SCLK": (("R1.2", 0.0, -1.44), "I"), "SW_CS": (("R4.2", 0.0, -1.44), "I"),
    "MSPI_MOSI": (("R2.2", 0.0, -1.44), "I"), "ADC_CS": (("R3.2", 0.0, -1.44), "I"),
    "+5V": ("J1.6", "F"), "GNSS_PPS": ("JP1.3", "F"),
}
