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



# ---------------------------------------------------------------- 基板
# IC は裏面で、3.3V のブロックと ADC のあいだの帯の真裏 (放熱ビアが部品面の空いた帯に出る)。北の列が IN2〜IN12、南の列が
# IN13〜IN18 と IN0・IN1 と SPI。位置がメインコネクタで決まるので、このブロックは基板座標で書く。
#
# メインコネクタ (JST PUD 40 ピン。2026-11-29): 東の列 (奇数番、X 61.1) と西の列 (偶数番、X 59.1)。
#   SW0〜SW4:   15・17・19・21・23 番 (東の列、Y 33〜25)。西の列の同じ高さは GND のピン (ADC の抵抗アレイの真東で、部品を置けない)
#   SW5〜SW18:  25〜38 番 (Y 23〜11)。奇数番の k が東の列、偶数番の k が西の列
#   15 nF:      東の列のピンは縁の側 (東) に、西の列のピンは西に、ピンと同じ高さで横向きに置く。GND のビアはその先
#   東の列の線: ピンから北西へ出て、西の列のピンのあいだ (ピンの高さ + 1.0) を西へ抜ける。SW0 だけは南西へ出て SW1 と同じすきまを通る
#               (ひとつ北のすきま Y 34 は CAN2_H が使う)。SW2 はすきまを抜けたあと 0.3 mm 北へ寄る (ADC の GND のビアをよける)
#   西の列の線: 15 nF のピン側のパッドから北西へ出て、ピンの高さ + 0.6 を西へ行く (SW6〜SW12)
#   SW0〜SW12:  裏面を西へ行き、斜め 45° で高さを移して、IC の北の 2 段の抵抗 (櫛の形) と、IC の西の抵抗 (SW0・SW1) へ
#   SW13〜SW18: ピンから内層 2 でコネクタの西 (X 56.75〜58.25 の 6 本) を南へ下り、IC の南東の抵抗の列 (X 55.4) の東のビアで裏面へ。
#               抵抗から西へ出た IN13〜IN18 は、X 53.05〜54.55 を北へ上がって IC の南の列へ下から入る
def A(x, y):
    return ("abs", round(x, 4), round(y, 4))


X_OUT, X_IN = 61.1, 59.1    # メインコネクタの東の列・西の列


def _outer(k):              # SWk が東の列か
    return k <= 4 or k % 2 == 1


def _row(k):                # SWk のピンの高さ
    return 33.0 - 2.0 * k if k <= 4 else 47.0 - 2.0 * ((19 + k) // 2)


def _pin(k):
    return f"J901.{15 + 2 * k}" if k <= 4 else f"J901.{20 + k}"


def _nat(k):                # コネクタの西 (X 56 より西) へ出た所の線の高さ
    if k in (0, 1, 2):
        return {0: 32.15, 1: 31.85, 2: 30.3}[k]
    if _outer(k):
        return _row(k) + 1.0
    return _row(k) + 0.6 if k <= 12 else _row(k) - 0.6          # 西の列: SW6〜SW12 は 15 nF の北を通る (すぐ北の東の列の線と 0.4 mm おきの組)


U_X, U_Y = 49.9, 12.8
PIN_N = {k: f"U701.{23 + k}" for k in range(2, 13)}                 # 北の列: IN2〜IN12 (25〜36 番。28 番の GND を除く)
PIN_N.update({k: f"U701.{24 + k}" for k in range(5, 13)})
PIN_S = {0: "U701.13", 1: "U701.14", **{k: f"U701.{k - 12}" for k in range(13, 19)}}
COL0, PITCH = 49.03, 0.524                                          # 北の抵抗の列: IN2 が西の端
ROW_A, ROW_B = 18.66, 20.6                                          # 2 段 (偶数番が南の段)
LEVEL = {12: 19.05, 11: 21.305, 10: 21.615, 9: 22.575, 8: 22.885, 7: 23.845, 6: 24.155, 5: 25.115, 4: 25.425,
         3: 26.385, 2: 26.695, 1: 27.655, 0: 27.965}                # 抵抗の列の上を西へ行く高さ (2 本ずつ組にして 0.31 mm おき)
# コネクタの西へ出た線が、斜め 45° で LEVEL の高さへ移り始める X (隣の線の斜めと 0.3 mm 以上空くようにずらしてある)
X_A = {0: 55.6, 1: 56.1, 2: 56.1, 3: 56.1, 4: 56.1, 5: 56.0, 6: 55.95, 7: 56.0, 8: 55.95, 9: 56.4, 10: 56.35}
# SW13〜SW18: 内層 2 でコネクタの西を下りる X (北で入る線ほど西)、抵抗 (横向き、X 55.4) の高さ、
# IN13〜IN18 が抵抗の西から北へ上がる X と、IC の足の南で西へ寄り始める高さ。
# ビアは下りてきた線の 0.2 mm 西に打つ (すぐ東を、もっと南まで下りる隣の線が通るため)
LANE = {k: 56.75 + 0.3 * (k - 13) for k in range(13, 19)}
R_X = 55.4
R_Y = {k: 6.3 - 1.05 * (k - 13) for k in range(13, 19)}
UP_X = {k: 54.55 - 0.3 * (k - 13) for k in range(13, 19)}
UP_Y = {13: 8.6, 14: 8.3, 15: 7.8, 16: 7.3, 17: 6.8, 18: 6.3}
CAP_E, CAP_W = 62.75, 57.45                                         # 15 nF の中心: 東の列のピンの東、西の列のピンの西
GND_E, GND_W = 64.15, 56.2                                          # その GND のビア


LDO_VIA = A(44.5, 8.22)
SPI_VIA = {"MSPI_MISO": A(46.1, 4.4), "MSPI_MOSI": A(46.9, 5.5), "MSPI_SCLK": A(46.9, 7.3), "SW_CS": A(47.4, 6.8),
           "SW_INT": A(47.4, 16.95)}


def _col(k):
    return COL0 + PITCH * (k - 2)


def _px(k):                 # IC の足の X
    return U_X - 2.0 + 0.5 * (k - 2) + (0.5 if k >= 5 else 0.0)


PLACE = {
    "U701": ("abs", U_X, U_Y, 270, "B"),
    "C701": ("abs", 53.9, 12.65, 0, "F"),               # 12V の 100 nF だけ部品面 (足のそばの裏面に置く所が無い)
    "C702": ("abs", 45.1, 7.95, 90, "B"),
    "C703": ("abs", 44.55, 17.7, 270, "B"), "C705": ("abs", 45.57, 17.7, 270, "B"), "C704": ("abs", 46.59, 17.7, 270, "B"),
    "R701": ("abs", 41.6, 6.3, 180, "B"), "R702": ("abs", 41.6, 5.2, 180, "B"),
    "R711": ("abs", 42.7, 12.5, 90, "B"), "R712": ("abs", 43.3, 15.0, 90, "B"),
}
for _k in range(19):
    if _outer(_k):          # 東の列のピン: 1 番 (ピンの側) が西
        PLACE[f"C{711 + _k}"] = ("abs", CAP_E, _row(_k), 180, "B")
    else:                   # 西の列のピン: 1 番が東
        PLACE[f"C{711 + _k}"] = ("abs", CAP_W, _row(_k), 0, "B")
    if 2 <= _k <= 12:
        PLACE[f"R{711 + _k}"] = ("abs", _col(_k), ROW_B if _k % 2 else ROW_A, 90, "B")
    elif _k >= 13:          # 1 番 (コネクタの側) が東
        PLACE[f"R{711 + _k}"] = ("abs", R_X, R_Y[_k], 0, "B")


def _known():
    """角を丸める計算に使う、パッドの中心の位置 (配置の式から)。"""
    xy = {}
    for k in range(19):
        if 2 <= k <= 12:
            c, rc = _col(k), ROW_B if k % 2 else ROW_A
            xy[f"R{711 + k}.1"], xy[f"R{711 + k}.2"] = (c, rc + 0.51), (c, rc - 0.51)
            xy[PIN_N[k]] = (_px(k), U_Y + 2.8625)
        elif k >= 13:
            xy[f"R{711 + k}.1"], xy[f"R{711 + k}.2"] = (R_X + 0.51, R_Y[k]), (R_X - 0.51, R_Y[k])
        if k in PIN_S:
            px = U_X - 1.5 - 0.5 * k if k < 2 else U_X + 4.5 - 0.5 * (k - 13)
            xy[PIN_S[k]] = (px, U_Y - 2.8625)
    xy.update({"R711.1": (42.7, 13.01), "R711.2": (42.7, 11.99), "R712.1": (43.3, 15.51), "R712.2": (43.3, 14.49)})
    return xy


def _chamfer(points, c=0.3):
    """直角の角を 45° の面取りにする (前後の線の半分まで)。位置の分からない点 (パッド名) の隣の角はそのまま。"""
    import math
    known = _known()

    def xy(p):
        if isinstance(p, tuple) and p[0] == "abs":
            return (p[1], p[2])
        return known.get(p) if isinstance(p, str) else None

    out = [points[0]]
    for i in range(1, len(points) - 1):
        a, b, d = xy(points[i - 1]), xy(points[i]), xy(points[i + 1])
        if not (a and b and d and isinstance(points[i], tuple)):
            out.append(points[i])
            continue
        u, v = (b[0] - a[0], b[1] - a[1]), (d[0] - b[0], d[1] - b[1])
        lu, lv = math.hypot(*u), math.hypot(*v)
        if lu < 1e-6 or lv < 1e-6 or abs(u[0] * v[0] + u[1] * v[1]) > 1e-6 * lu * lv:
            out.append(points[i])
            continue
        r = min(c, lu / 2, lv / 2)
        out += [A(b[0] - r * u[0] / lu, b[1] - r * u[1] / lu), A(b[0] + r * v[0] / lv, b[1] + r * v[1] / lv)]
    return out + [points[-1]]


def _routes():
    rows = []
    # ---- GND のビア (先に置く)
    rows += [("tap", f"C{711 + k}.2", (GND_E - CAP_E - 0.48, 0.0) if _outer(k) else (GND_W - CAP_W + 0.48, 0.0), 0.3) for k in range(19)]
    # C702 の GND のビアは 2026-11-29 に 0.05 mm 西へ (部品面の C204 を、電源のコネクタ XA の外形から離すために 0.05 mm 西へ寄せたので)
    rows += [("tap", "C702.2", (-0.8, 0.0), 0.3), ("tap", "C705.2", (0.3, 0.75), 0.3),
             # C703 の GND は C705 のビアを共用する (もとは真北が部品面の ADC モジュールの GND パッドだった。2026-11-21)
             ("path", "GND", ["C703.2", "C705.2"], 0.3, "B"),
             ("tap", "C704.2", (0.0, 0.75), 0.3)]
    rows += [("via", "GND", A(55.0, 11.85)), ("path", "GND", ["C701.2", A(54.675, 12.175), A(55.0, 11.85)], 0.3, "F")]
    # GND の足 (9・21・28 番) は IC の下で放熱パッドへ
    rows += [("path", "GND", ["U701.28", ("U701.28", 0.0, -1.6)], 0.25, "B"),
             ("path", "GND", ["U701.9", ("U701.9", 0.0, 1.6)], 0.25, "B"),
             ("path", "GND", ["U701.21", A(45.9, 14.6), A(46.5, 14.0), A(47.7, 14.0)], 0.25, "B")]
    # ---- 電源と内部レギュレータのコンデンサ
    rows += [("via", "+12V", A(54.15, 14.3)),
             ("path", "+12V", ["U701.37", A(53.9, 14.55), A(54.15, 14.3)], 0.25, "B"),
             ("path", "+12V", ["U701.38", A(54.4, 14.55), A(54.15, 14.3)], 0.25, "B"),
             ("path", "+12V", [A(54.15, 14.3), A(54.15, 13.675), "C701.1"], 0.3, "F"),
             # +3V3 は 3.3V のブロックの LDO の出力のビア (44.5, 8.22) が真裏に来るので、それを共用する
             # (この一帯の部品面は LDO の出力の部品で埋まっていて、別のビアを打つ所が無い)
             ("path", "+3V3", ["U701.19", A(45.4, 8.73), "C702.1", A(44.71, 8.43), LDO_VIA], 0.25, "B"),
             ("path", "_cap_a", ["U701.20", A(45.4, 16.45), A(44.63, 17.22), "C703.1"], 0.15, "B"),
             ("path", "_cap_pre", ["U701.22", A(46.4, 16.45), A(45.63, 17.22), "C705.1"], 0.15, "B"),
             ("path", "_cap_d", ["U701.23", A(46.9, 16.6), A(46.59, 16.91), "C704.1"], 0.15, "B")]
    # ---- SPI と割り込み: 足のそばのビアが内層 2 の幹線の入口。プルアップ 2 本は南西の角にまとめ、そこにもビアを打つ
    # SPI のビアは、部品面の 3.3V のブロックの銅箔 (LDO の出力のコンデンサと線) の隙間に打つ
    for net, pin, mid in (("MSPI_MISO", 18, [A(45.9, 5.8), A(46.1, 5.6)]), ("MSPI_SCLK", 16, []),
                          ("MSPI_MOSI", 17, [A(46.4, 6.0)]), ("SW_CS", 15, []), ("SW_INT", 24, [])):
        rows += [("via", net, SPI_VIA[net]), ("path", net, [f"U701.{pin}"] + mid + [SPI_VIA[net]], 0.2, "B")]
    rows += [("via", "+3V3", A(40.45, 5.75)),
             ("path", "+3V3", ["R701.1", A(40.9, 6.3), A(40.45, 5.85), A(40.45, 5.75)], 0.2, "B"),
             ("path", "+3V3", ["R702.1", A(40.9, 5.2), A(40.45, 5.65), A(40.45, 5.75)], 0.2, "B"),
             ("via", "SW_INT", A(42.9, 6.3)), ("path", "SW_INT", ["R701.2", A(42.9, 6.3)], 0.2, "B"),
             ("via", "SW_CS", A(42.9, 5.2)), ("path", "SW_CS", ["R702.2", A(42.9, 5.2)], 0.2, "B")]
    # ---- メインコネクタのピン → 15 nF。SW0〜SW12 はそこから裏面を西へ出て、LEVEL の高さへ移る
    def head(k):
        r, y0 = _row(k), _nat(k)
        if k in (0, 1):     # SW0 は南西へ、SW1 は北西へ出て、同じすきま (Y 32) を 0.3 mm 離れて抜ける
            return [_pin(k), A(X_OUT - 0.85, y0)]
        if k == 2:          # すきまを抜けてから 0.3 mm 北へ寄る
            return [_pin(k), A(X_OUT - 1.0, r + 1.0), A(58.3, r + 1.0), A(58.0, y0)]
        if _outer(k):       # 東の列: 北西へ出て、西の列のピンのあいだを抜ける
            return [_pin(k), A(X_OUT - 1.0, y0)]
        # 西の列: コンデンサのピン側のパッドから北西へ出る
        return [f"C{711 + k}.1", A(CAP_W + 0.51 - 0.6, y0)]

    for k in range(19):
        rows.append(("path", f"SW{k}", [_pin(k), f"C{711 + k}.1"], 0.2, "B"))
    # ---- SW2〜SW12: 抵抗の列へ。SW0・SW1 はその上を西へ
    for k in range(12, -1, -1):
        sw, y0, lv = f"SW{k}", _nat(k), LEVEL[k]
        # SW11・SW12 は、IC のすぐ東 (X 55.4・55.1) を北へ上がってから、斜めに抵抗の上の端子へ入る (斜めだけでは届かない)
        if k == 12:         # いちばん東の抵抗 (南の段)
            rows.append(("path", sw, head(k) + [A(55.1, y0), A(55.1, 18.34), f"R{711 + k}.1"], 0.15, "B"))
            c, rc = _col(k), ROW_A
        elif k == 11:       # その西の抵抗 (北の段)
            rows.append(("path", sw, head(k) + [A(55.4, y0), A(55.4, 19.46), f"R{711 + k}.1"], 0.15, "B"))
            c, rc = _col(k), ROW_B
        else:
            pts = head(k) + [A(X_A[k], y0), A(X_A[k] - abs(lv - y0), lv)]
        if k >= 11:
            pass
        elif k >= 2:
            c, rc = _col(k), ROW_B if k % 2 else ROW_A
            if k % 2:                               # 北の段: 上の端子へ
                rows.append(("path", sw, pts + [A(c, lv), f"R{711 + k}.1"], 0.15, "B"))
            else:                                   # 南の段: 北の段の抵抗のあいだを幅 0.1 mm で下りる
                r = min(0.3, lv - (ROW_B + 0.78) - 0.3)             # 面取りは、北の段の抵抗の上で終える
                bend = [A(c + r, lv), A(c, lv - r)] if r > 0.1 else [A(c, lv)]
                rows += [("path", sw, pts + bend, 0.15, "B"), ("path", sw, [bend[-1], f"R{711 + k}.1"], 0.1, "B")]
        if k >= 2:
            # 抵抗 → IC の足 (扇形に東へ寄せてある)
            px, pin = _px(k), PIN_N[k]
            fan = [pin, A(px, 16.55), A(c, 16.55 + (c - px))]
            if k % 2:
                rows += [("path", f"IN{k}", fan, 0.15, "B"),
                         ("path", f"IN{k}", [A(c, 16.55 + (c - px)), f"R{711 + k}.2"], 0.1, "B")]
            else:
                rows.append(("path", f"IN{k}", fan + [f"R{711 + k}.2"], 0.15, "B"))
        else:
            xd, yw, res = (48.18, 19.75, "R711") if k == 0 else (48.48, 19.45, "R712")
            xs = 42.7 if k == 0 else 43.3
            rows.append(("path", sw, pts + _chamfer([A(xd + 0.6, lv), A(xd, lv), A(xd, yw), A(xs, yw), f"{res}.1"])[1:], 0.15, "B"))
            # 抵抗の南で東へ寄り (LDO の放熱ビアをよける)、SPI のビアの南を回って足へ下から入る。
            # 電源コネクタ J902 の 1 番のパッド (X 48.15 から東、Y 5.3 まで) の西を上がってから、足の真下へ寄る
            xv, ys = (43.45, 3.6) if k == 0 else (43.75, 3.9)
            y1 = 11.6 if k == 0 else 14.0
            px = U_X - 1.5 if k == 0 else U_X - 2.0
            xu, yt = (px - 0.5, 5.6) if k == 0 else (px - 0.3, 6.0)
            tail = [A(xu, ys), A(xu, yt), A(px, yt + (px - xu))]
            rows.append(("path", f"IN{k}", _chamfer([f"{res}.2", A(xs, y1), A(xv, y1 - (xv - xs)), A(xv, ys)] + tail
                                                    + [PIN_S[k]]), 0.15, "B"))
    # ---- SW13〜SW18: ピンから内層 2 で西へ出て、コネクタの西を南へ下り、抵抗の東のビアで裏面へ
    for k in range(13, 19):
        r, x, yr = _row(k), LANE[k], R_Y[k]
        if _outer(k):       # 東の列: 西の列のピンのあいだ (ピンの高さ + 1.0) を抜ける
            pts = [_pin(k), A(X_OUT - 1.0, r + 1.0), A(x + 0.3, r + 1.0), A(x, r + 0.7)]
        else:
            pts = [_pin(k), A(x + 0.3, r), A(x, r - 0.3)]
        rows += [("via", f"SW{k}", A(x - 0.2, yr)),
                 ("path", f"SW{k}", pts + [A(x, yr + 0.2), A(x - 0.2, yr)], 0.15, "I"),
                 ("path", f"SW{k}", [A(x - 0.2, yr), f"R{711 + k}.1"], 0.15, "B")]
        # 抵抗の西 → 北へ上がり、斜めに寄って、IC の足へ下から入る
        px = U_X + 4.5 - 0.5 * (k - 13)
        rows.append(("path", f"IN{k}", [f"R{711 + k}.2", A(UP_X[k] + 0.3, yr), A(UP_X[k], yr + 0.3), A(UP_X[k], UP_Y[k]),
                                        A(px, UP_Y[k] + abs(UP_X[k] - px)), PIN_S[k]], 0.15, "B"))
    return rows


ROUTES = _routes()
DEFER = {"+3V3", "+12V", "SW_INT", "SW_CS"}       # SW_INT・SW_CS はプルアップのそばのビアと足のそばのビアを幹線が結ぶ
PORTS = {**{net: (at, "I") for net, at in SPI_VIA.items()}, "+3V3": (LDO_VIA, "I"), "+12V": (A(54.15, 14.3), "I")}
