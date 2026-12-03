"""ホスト (DEBIX Infinity の J2) のヘッダと、そのそばの部品: SPI の直列抵抗、デバッグ UART、PPS の切り替え、
LVDS 液晶のバックライト用ヘッダ。ピン配置は docs/pinmap-debix.md。"""
from common import FP, G, JP, R, TP
from sch import Sheet

J2 = {
    1: None, 2: None, 3: None, 4: None,            # PoE (最大 57 V)。つながない
    5: "GND", 6: "+5V", 7: "GND", 8: "+5V", 9: "LNX_RXD", 10: "J2_ONOFF", 11: "LNX_TXD", 12: "J2_SYS_nRST",
    13: "J2_GNSS_UART_RX", 14: "J2_ADC_CS", 15: "GNSS_UART_TX", 16: "J2_MSPI_MOSI", 17: "M7_RXD", 18: "MSPI_MISO",
    19: "J2_UART4_TXD", 20: "J2_MSPI_SCLK", 21: "I2C_SCL", 22: "J2_SW_CS", 23: "I2C_SDA", 24: "GNSS_SPI_MOSI",
    25: "SW_INT", 26: "GNSS_SPI_MISO", 27: "J2_GPIO3_IO20", 28: "GNSS_SPI_CLK", 29: "GNSS_SPI_CS", 30: "GNSS_RESET",
    31: "CAN1_TXD", 32: "GNSS_EXTINT", 33: "CAN1_RXD", 34: "RTC_INT", 35: "CAN2_TXD", 36: "J2_36", 37: "CAN2_RXD",
    38: "J2_38", 39: "GND", 40: "GND",
}
# DEBIX の J10 (LVDS、マニュアル 表 5) の 1〜18 番。1〜3 番は液晶の 5 V、7〜12・15〜18 番は LVDS0 の 5 対。HAT では GND だけつなぐ
J10 = {**{n: None for n in range(1, 19)}, 4: "GND", 5: "GND", 6: "GND", 13: "GND", 14: "GND"}
# SPI の直列抵抗のアレイ: k 番 (ヘッダ側) と 9 − k 番 (幹線側) が 1 素子。基板の上では西から SW_CS・SCLK・MOSI・ADC_CS の順
RN1 = {1: "J2_SW_CS", 8: "SW_CS", 2: "J2_MSPI_SCLK", 7: "MSPI_SCLK", 3: "J2_MSPI_MOSI", 6: "MSPI_MOSI", 4: "J2_ADC_CS", 5: "ADC_CS"}
# このシートの中だけで使うネット (ヘッダのピンにはラベルが付く)
LOCAL = {"J2_UART4_TXD", "J2_ADC_CS", "J2_MSPI_MOSI", "J2_MSPI_SCLK", "J2_SW_CS", "J2_36", "J2_38",
         "J2_ONOFF", "J2_SYS_nRST", "J2_GNSS_UART_RX", "J2_GPIO3_IO20", "J2_PPS"}
# 保護の直列抵抗 1 kΩ (2026-11-26)。1 番ピンがヘッダの側 (R9 だけは ZED の側)
#   R5・R9: SBC の IO の電源が落ちているあいだ、HAT の 3.3 V の出力 (ZED の TXD、PPS) から SBC のピンへ流れ込む電流を抑える
#   R6〜R8: ハーネスへ出る SBC のピン (電源ボタン、リセット、予備の GPIO) に、ハーネスから入る電流を抑える
SERIES = [("R5", "J2_GNSS_UART_RX", "GNSS_UART_RX"), ("R6", "J2_ONOFF", "ONOFF"), ("R7", "J2_SYS_nRST", "SYS_nRST"),
          ("R8", "J2_GPIO3_IO20", "GPIO3_IO20"), ("R9", "GNSS_PPS", "J2_PPS")]
# ホストから見た向き
OUTPUTS = {"LNX_TXD", "GNSS_UART_TX", "I2C_SCL", "GNSS_SPI_MOSI", "GNSS_SPI_CLK", "GNSS_SPI_CS", "GNSS_RESET", "GNSS_EXTINT",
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

    # SPI の直列抵抗。2026-11-26: LVDS の貫通ソケット J5 でヘッダの直下にビアを置けなくなったので、0402 ×4 (R1〜R4) を
    # 4 素子のアレイ RN1 に替えて、西の縦の幹線の途中 (電解コンデンサの裏) へ移した。ヘッダから約 15 mm
    s.text("SPI の直列抵抗 (駆動側の終端)。4 素子のアレイ。西の縦の幹線の途中に置く", G(214, 46), 1.8)
    for rot in (0, 90, 180, 270):
        rn = s.part("Device:R_Pack04", "RN1", "33", "Resistor_SMD:R_Array_Convex_4x0402", G(232, 68), RN1, rot=rot,
                    fields=((0, -6.4), (0, 5.2)))
        if rn[1].x < rn[8].x and rn[1].y == rn[8].y:
            break
        s.parts.remove(rn)
    for k in range(1, 5):
        a, b = RN1[k], RN1[9 - k]
        y = rn[k].y / 127
        s.wire(G(214, y), rn[k])
        s.label(a, G(215, y))
        s.wire(rn[9 - k], G(250, y))
        s.port(b, "output", G(250, y), "r")

    # 保護の直列抵抗
    s.text("保護の直列抵抗 1 kΩ。R5・R9: SBC の電源が落ちているあいだの流れ込みを抑える", G(214, 150), 1.8)
    s.text("R6〜R8: ハーネスへ出る SBC のピンに入る電流を抑える", G(214, 154), 1.8)
    for i, (ref, a, b) in enumerate(SERIES):
        y = 164 + 8 * i
        r = R(s, ref, "1k", G(250, y), "r", a, b)
        s.wire(G(228, y), r[1])
        s.wire(r[2], G(268, y))
        if ref == "R9":
            s.port(a, "input", G(228, y), "l")
            s.label(b, G(258, y))
        elif ref == "R8":   # 予備の GPIO はメインコネクタへ出さず、テストパッドまで (2026-11-29)
            s.label(a, G(229, y))
            s.label(b, G(258, y))
            TP(s, "TP1", "IO20", G(268, y), "r", b)
        else:
            s.label(a, G(229, y))
            s.port(b, "bidirectional" if b in BIDIR else "input", G(268, y), "r")

    # デバッグ UART
    s.text("デバッグ UART (1.27 mm ピッチ): Linux と M7 のコンソール", G(30, 46), 1.8)
    s.part("Connector_Generic:Conn_01x06", "J3", "DEBUG_UART", "Connector_PinHeader_1.27mm:PinHeader_1x06_P1.27mm_Vertical", G(70, 60),
           {1: "GND", 2: "LNX_TXD", 3: "LNX_RXD", 4: "GND", 5: "M7_TXD", 6: "M7_RXD"})

    # PPS の行き先と、LVDS 液晶のバックライト用ヘッダ
    s.text("M7 の UART4 TXD (J2 の 19 番): 既定は M7 のコンソール。切り替えると GNSS の PPS (R9 の先)", G(30, 82), 1.8)
    jp = s.part("Jumper:SolderJumper_3_Bridged12", "JP1", "J2_19", FP["JP3"], G(60, 94),
                {1: "M7_TXD", 2: "J2_UART4_TXD", 3: "J2_PPS"}, rot=270, fields=((-6, -3.4), (-6, -1.9)))
    s.wire(G(38, 94), jp[2])
    s.label("J2_UART4_TXD", G(39, 94))
    s.wire(jp[1], G(60, 88), G(76, 88))
    s.port("M7_TXD", "output", G(76, 88), "r")
    s.wire(jp[3], G(60, 100), G(80, 100))
    s.label("J2_PPS", G(62, 100))
    s.text("J2 の 36・38 番: 既定は PPS。LVDS 液晶を使うときは JP2・JP3 を切り、バックライトの 2 ピンを J4 に挿す", G(30, 112), 1.8)
    j4 = s.part("Connector_Generic:Conn_01x02", "J4", "BACKLIGHT", "Connector_PinHeader_2.00mm:PinHeader_1x02_P2.00mm_Vertical", G(96, 120),
                {1: "J2_36", 2: "J2_38"}, fields=((6, 0.2), (8.5, 1.8)))
    a = JP(s, "JP2", "PPS_36", G(56, 120), "r", "J2_PPS", "J2_36")
    s.wire(G(38, 120), a[1])
    s.label("J2_PPS", G(39, 120))
    b = JP(s, "JP3", "PPS_38", G(56, 130), "r", "J2_PPS", "J2_38", side="d")
    s.wire(G(38, 130), b[1])
    s.label("J2_PPS", G(39, 130))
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


# SPI の直列抵抗のアレイ RN1 (裏面、電解コンデンサ C103 の裏)。北の列 (1〜4 番、ヘッダ側) が西から SW_CS・SCLK・MOSI・ADC_CS、
# 南の列 (8〜5 番) が幹線側。内層 2 とのビアは千鳥に置く (隣のビアと 0.5 mm ピッチなので、Y を 0.6 mm ずらす)
RN_X = {"SW_CS": 32.5, "MSPI_SCLK": 33.0, "MSPI_MOSI": 33.5, "ADC_CS": 34.0}
RN_N = {"SW_CS": 39.9, "MSPI_SCLK": 39.3, "MSPI_MOSI": 39.9, "ADC_CS": 39.3}        # 北のビアの Y
# 南のビア。C103 の GND のパッド (X 32.85 まで、Y 36.9〜38.5) と、すぐ南の部品面の線 (Y 35.7) をよけて千鳥に置く。
# パッドの真南に置けない 3 個は、裏面の短い線で斜めに寄せる
RN_SV = {"SW_CS": (32.5, 36.3), "MSPI_SCLK": (33.25, 36.9), "MSPI_MOSI": (33.75, 36.3), "ADC_CS": (34.25, 36.9)}
RN_STUB = {"SW_CS": [], "MSPI_SCLK": [(33.0, 37.3), (33.25, 37.05)], "MSPI_MOSI": [(33.5, 37.35), (33.75, 37.1)],
           "ADC_CS": [(34.0, 37.4), (34.25, 37.15)]}
RN_PIN = {"SW_CS": 1, "MSPI_SCLK": 2, "MSPI_MOSI": 3, "ADC_CS": 4}
# ヘッダのピン → 内層 2 の段 (Y) を西へ → LVDS の貫通ソケット J5 のピンのあいだ (X) を南へ → 斜めに東へ寄って RN1 の北のビアへ
#   (ピン, 段の Y, ピンのあいだを抜ける X, 斜めに寄り始める Y, 寄り終わる Y)
SPI_IN = {"SW_CS": (22, 50.85, 29.95, 45.4, 42.85), "MSPI_SCLK": (20, 50.55, 31.65, 44.4, 43.05),
          "MSPI_MOSI": (16, 50.25, 31.95, 44.6, 43.05), "ADC_CS": (14, 49.95, 33.65, 43.6, 43.25)}
PLACE = {
    "RN1": AP(33.25, 38.2, 90, "B"),
    # ---- デバッグ UART: ZED の東、西の縦の幹線のすぐ西。1 番が北
    "J3.1": AP(26.15, 30.6, 0, "F"),
    "JP1": AP(26.0, 20.6, 270, "F"),                # J3 の南。1 番 (M7_TXD) が北
    # ---- PPS のジャンパ: J4 のすぐ北。PPS のパッドどうしを向かい合わせる
    "JP3": AP(8.4, 50.5, 180, "F"), "JP2": AP(11.9, 50.5, 0, "F"),
    # ---- 保護の直列抵抗 (2026-11-26)。1 番ピンがヘッダの側 (R9 は ZED の側)
    "R5": AP(41.0, 50.75, 270, "F"),                # UART RX: ヘッダの 13 番のすぐ南 (ヘッダと LVDS のプラグのあいだ)
    # ONOFF・SYS_nRST: メインコネクタの 39・40 番 (南の端、Y 9) のすぐ東 (裏面)。2 番 (コネクタの側) が西
    "R6": AP(62.75, 7.6, 0, "B"), "R7": AP(62.75, 9.0, 0, "B"),
    # GPIO3_IO20: ADC の北の帯の線の途中。その東のテストパッド TP1 で終わる (2026-11-29)
    "R8": AP(39.6, 35.05, 0, "F"), "TP1": AP(41.75, 35.6, 0, "F"),
    "R9": AP(11.05, 45.56, 90, "F"),                # PPS: ZED の 53 番のすぐ北
}


def _spi_in():
    rows = []
    for net, (pin, row, gx, y0, y1) in SPI_IN.items():
        px, x = 54.0 - (pin - 2), RN_X[net]
        rows += [
            ("path", "J2_" + net, [f"J1.{pin}", A(px, row + 0.3), A(px - 0.3, row), A(gx + 0.3, row), A(gx, row - 0.3), A(gx, y0),
                                   A(x, y1), A(x, RN_N[net])], 0.15, "I"),
            ("via", "J2_" + net, A(x, RN_N[net])), ("path", "J2_" + net, [A(x, RN_N[net]), f"RN1.{RN_PIN[net]}"], 0.2, "B"),
        ]
        if net != "ADC_CS":         # ADC_CS は南のビアを打たず、裏面のまま ADC へ行く (trunks.py。2026-11-30)
            rows += [("via", net, A(*RN_SV[net])),
                     ("path", net, [f"RN1.{9 - RN_PIN[net]}"] + [A(*q) for q in RN_STUB[net]] + [A(*RN_SV[net])], 0.15, "B")]
    # アレイのビアのそばに置ける GND のビアは、東のこの 1 か所だけ (西は内層 2 の幹線、北と東は電源入力の部品)
    rows.append(("via", "GND", A(35.3, 36.5)))
    return rows


ROUTES = (
    _spi_in()
    + [
        # ---- +5V: 6・8 番を両面でつなぎ、部品面で南へ (電源入力のブロックの +5V の太い線の端 50.0, 49.7 に重なる)
        ("path", "+5V", ["J1.8", "J1.6"], 1.2, "F"), ("path", "+5V", ["J1.8", "J1.6"], 1.2, "B"),
        ("path", "+5V", ["J1.6", A(50.0, 49.7)], 1.5, "F"),
        # ---- デバッグ UART (裏面): 奇数番のピン → 偶数番のピンのあいだを南へ → 帯 (Y 49.95〜51.15) を西へ → J5 を越えて J3 へ。
        #      帯の段は Y 50.1・50.4・50.7・51.0 (内層 2 の段 49.95・50.25・… のちょうどあいだ。真上に重ねない)。
        #      J5 は、東の 2 本がピンのあいだ (X 29.65・29.95)、西の 2 本が西の端の外 (X 27.55・27.85。内層 2 の通りのあいだ) で越える (2026-11-26)。
        #      越えたあとは元の縦の通り (X 27.65〜28.85) に戻る。幅は 0.15 mm
        ("path", "J2_UART4_TXD", ["J1.19", A(35.0, 53.7), A(35.0, 51.4), A(34.6, 51.0), A(27.85, 51.0), A(27.55, 50.7),
                                  A(27.55, 45.5), A(27.65, 45.4), A(27.65, 32.2), A(27.35, 31.9), A(25.35, 31.9)], 0.15, "B"),
        ("path", "J2_UART4_TXD", [A(25.35, 31.9), A(24.95, 31.5), A(24.95, 20.4)], 0.15, "B"),
        # ビアは JP1 の 2 番の真西より 0.2 mm 南 (すぐ北の部品面を、UART 変換からの M7_TXD が JP1 の 1 番へ通る。2026-12-03)
        ("via", "J2_UART4_TXD", A(24.95, 20.4)), ("path", "J2_UART4_TXD", [A(24.95, 20.4), A(25.15, 20.6), "JP1.2"], 0.2, "F"),
        ("path", "M7_RXD", ["J1.17", A(37.0, 53.7), A(37.0, 51.1), A(36.6, 50.7), A(28.15, 50.7), A(27.85, 50.4),
                            A(27.85, 45.8), A(28.05, 45.6), A(28.05, 31.8), A(27.75, 31.5), A(25.7, 31.5)], 0.15, "B"),
        ("path", "M7_RXD", [A(25.7, 31.5), A(25.3, 31.1), A(25.3, 24.6), A(25.65, 24.25), "J3.6"], 0.15, "B"),
        ("path", "LNX_TXD", ["J1.11", A(43.0, 53.7), A(43.0, 50.8), A(42.6, 50.4), A(29.95, 50.4), A(29.65, 50.1),
                             A(29.65, 45.65), A(28.45, 44.45), A(28.45, 29.63), A(28.15, 29.33), "J3.2"], 0.15, "B"),
        ("path", "LNX_RXD", ["J1.9", A(45.0, 53.7), A(45.0, 50.5), A(44.6, 50.1), A(30.25, 50.1), A(29.95, 49.8),
                             A(29.95, 45.5), A(28.85, 44.4), A(28.85, 28.36), A(28.55, 28.06), "J3.3"], 0.15, "B"),
        # JP1 の 1 番 → J3 の 5 番は J3 の東を回る (西は、UART 変換からの M7_RXD が J3 の 6 番へ上がる。2026-12-03)
        ("path", "M7_TXD", ["JP1.1", A(26.75, 22.3), A(27.05, 22.6), A(27.05, 25.22), A(26.75, 25.52), "J3.5"], 0.2, "F"),
        # ---- PPS: ZED の 53 番 → J4 の東を北へ → JP2・JP3 の向かい合うパッド
        #      ZED の 53 番 → R9 (1 kΩ) → J4 の東を北へ。JP1 へ行く内層 2 の線のビアは (10.15, 46.4) (trunks.py)
        ("path", "GNSS_PPS", ["U501.53", A(9.9, 44.3), A(10.65, 45.05), "R9.1"], 0.2, "F"),
        ("path", "J2_PPS", ["R9.2", A(10.72, 46.4), A(10.15, 46.4), A(10.15, 50.5), "JP2.1"], 0.2, "F"),
        ("path", "J2_PPS", [A(10.15, 50.5), "JP3.1"], 0.2, "F"),
        # ---- UART RX: ヘッダの 13 番 → 14 番と 16 番のあいだを南へ → R5 (1 kΩ)。その先は trunks.py
        ("path", "J2_GNSS_UART_RX", ["J1.13", A(41.0, 53.7), "R5.1"], 0.15, "F"),
        # ---- J2 の 36・38 番: J4 (挿入部品) から裏面でヘッダへ。ジャンパの反対側のパッドは J4 のピンへ
        ("path", "J2_38", ["JP3.2", A(7.75, 49.1), A(7.0, 48.35), "J4.2"], 0.2, "F"),
        ("path", "J2_38", ["J4.2", A(7.0, 50.2), A(7.8, 51.0), A(17.3, 51.0), A(18.0, 51.7), "J1.38"], 0.2, "B"),
        ("via", "J2_36", A(13.45, 50.4)), ("path", "J2_36", ["JP2.2", A(13.45, 50.4)], 0.2, "F"),
        ("path", "J2_36", ["J4.1", A(9.0, 50.0), A(9.4, 50.4), A(19.1, 50.4), A(20.0, 51.3), "J1.36"], 0.2, "B"),
    ])
# PPS (R9 の先) は JP1 の 3 番 (J3 の南) へも行く。そこは段階 4 (モジュールの下を通す)。
# ONOFF・SYS_nRST・GPIO3_IO20 は、ヘッダから抵抗までも段階 4 (trunks.py)
DEFER = {"+5V", "J2_PPS", "J2_ONOFF", "J2_SYS_nRST", "J2_GPIO3_IO20", "ONOFF", "SYS_nRST", "GPIO3_IO20", "GNSS_UART_RX"}
PORTS = {
    **{net: (A(*RN_SV[net]), "I") for net in RN_X},
    "+5V": ("J1.6", "F"), "J2_PPS": ("JP1.3", "F"),
}
