#!/usr/bin/env python3
"""design.py から基板 (header-to-dsub.kicad_pcb) を作る。配置・配線・ベタまで、全部このスクリプトが引く (自動配線なし)。

座標は HAT の基板座標 (mm。HAT を部品面 = ふたの側から見て左下が原点、X が RJ45・USB の向き、Y が J2 の向き)。
この基板は HAT の上面から 5.0 mm 上に、HAT と平行に置く。表 (F) がふたの側、裏 (B) が HAT の側なので、
表から見た座標がそのまま HAT の座標になる。

- 4 層 1.6 mm (表: 信号 / 内層 1: GND / 内層 2: GND / 裏: 信号)。LVDS は幅 0.2 mm・間隔 0.15 mm の対 (差動 約 100 Ω)
- J1 (2 × 10 のソケット、Sullins NPPN102AFCN-RC。西の端の 1 列は空き) は裏。HAT の J5 のピンの真上に、同じ番号のパッドが来る
- J2 (横向きの DE-15、薄型の Adam Tech HD15-SN-24) は表。口は西を向き、つばの前面が X = FLANGE_X
- LVDS の 5 対は J1 と J2 で並ぶ順が逆 (J1 は東から TX0・TX1・TX2・CLK・TX3、J2 は南から同じ順) なので、1 層では
  交差せずに引けない。横の区間 (J1 から北へ出て西へ) を表、縦の区間 (南へ下りて J2 のピンへ東から入る) を裏に分け、
  曲がり角で対ごとにビアを 1 組使う。表の区間の下は内層 1、裏の区間の上は内層 2 の GND
- 5 V は裏 (幅 0.5 mm)。J1 の 1〜3 番から北の帯を西へ、LVDS の曲がり角の北を回って、J2 の北の爪とピンのあいだを西へ、
  GND の列の西を南へ下り、11 番へ
"""
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pcbnew

import design
import gen_sch
import usb_plug

HERE = Path(__file__).resolve().parent
NAME = gen_sch.NAME
PCB = HERE / f"{NAME}.kicad_pcb"
FP = Path("/usr/share/kicad/footprints")
PAGE = (110.0, 170.0)            # ページ座標での HAT の原点 (x = 110 + X、y = 170 − Y)

# 線幅・間隔 (JLCPCB の 4 層の標準条件に収まる値)
CLEAR = 0.15
LVDS_W, LVDS_GAP = 0.2, 0.15     # JLC04161H-7628 (表と内層 1 のあいだ 0.21 mm) で差動 約 100 Ω (計算値)
HP = (LVDS_W + LVDS_GAP) / 2     # 対の中心から線の中心まで
PWR_W = 0.5
VIA = (0.5, 0.3)

# ---------------------------------------------------------------- 配置 (HAT の座標)
HAT_GAP = 5.0                    # HAT の上面からこの基板の裏面まで (スペーサの高さ)
# J1: HAT の J5 のピンの位置 (docs/design-hat-v1.md「LVDS の貫通ソケット J5」)。1 番 (44.8, 48.45)、奇数番が北の列、
# 偶数番が南の列、2 mm おきに西へ
J5_X1, J5_Y_ODD, J5_Y_EVEN = 44.8, 48.45, 46.45
# J2: つばの前面の X と、口の中心の Y (箱の西の壁の穴の位置。box/box-v1/params.py)。
# 箱の内面 X −5.0 を、つばの所だけ 1.3 mm 掘った面 (X −6.3) に、シム 0.75 mm を挟んで当てる
FLANGE_X = -5.55
DE15_Y = 42.6
ROW_P, ROW_N, ROW_G = 7.04, 5.06, 3.08       # つばの前面から 1〜5 番 (+)、6〜10 番 (−)、11〜15 番 (5 V・GND) の列まで
LIB_ROW = 1.90                   # KiCad の足跡 (P2.29x1.90mm) の列の間隔。置いたあと、パッドを図面の位置 (1.98 mm) へ動かす
DSUB_PIN_DRILL = 1.1             # 図面は Ø1.09
BOARD_WEST = -4.8                # 基板の西の縁。つばの前面 (X −5.55) より 0.75 mm 引いて、箱の内面 (X −5.0) の手前で止める
SH_DRILL = 3.2
SH_PAD = (4.0, 4.4)              # 爪の穴のパッド (表・内層、裏 = 爪をはんだ付けする側)
# ソケット (NPPN102AFCN-RC): 図面の推奨の穴は Ø0.80。穴 Ø0.8、パッド Ø1.35 (標準の足跡のまま)
# 取り付け穴: HAT の北東の取付穴に共締め (M2.5、Ø2.7 のメッキなし)。北西の取付穴は J2 の爪と金具に重なるので使わない
MOUNT = {"H1": (61.5, 52.5)}
MOUNT_KEEP_R = 3.0               # スペーサ (対辺 5 mm) とねじの頭が乗る半径。表と裏に線とビアを通さない

# 外形 (HAT の座標、反時計回り)。南の縁は J5 の南の電解コンデンサ (Y 44.3 まで、高さ 7.7 mm) とインダクタ
# (X 45.3 から東、Y 45.0 まで、高さ 6.1 mm) を避ける。西のかたまりは ZED・U.FL (どれも高さ 2.5 mm 以下) の上
# J1 のまわりは J1 の中心 (X 35.8) で左右対称 (X 25.2〜46.4。ソケットの本体の両端より 0.3 mm 外)
# 西のかたまりは J2 の下 (爪 2 つとピン) と、LVDS が南へ下りる縦の列だけ。J2 の本体の東・南東の空きは切り欠く
OUTLINE = [(BOARD_WEST, 27.6), (3.6, 27.6), (3.6, 36.2), (7.5, 36.2), (7.5, 48.9), (25.2, 48.9), (25.2, 45.3),
           (46.4, 45.3), (46.4, 49.3), (65.0, 49.3),
           (65.0, 56.0), (3.6, 56.0), (3.6, 57.6), (BOARD_WEST, 57.6)]

CORNER_R = 1.0                   # 外形の角の丸み。辺が短い所は辺の半分まで
CORNER_R_AT = {(65.0, 56.0): 3.0}   # 北東の角は HAT の角 (R 3.0) に合わせる
USB_CORNER_R = 0.8               # USB の小基板の帯の 4 つの角の丸み
USB_TIP_R = 1.0                  # 舌の先の面取り (0.6 mm) の両端の角の丸み。2 つがつながって、ほぼ R 1.0 の丸い角になる


def fillets(loop, radius):
    """閉じた折れ線 loop の角 → (丸めの始点, 中点, 終点)。radius(p) がその角の丸み (0 なら丸めない)。向きは loop の順"""
    out = {}
    n = len(loop)
    for i, p in enumerate(loop):
        if radius(p) <= 0:
            continue
        a, b = loop[i - 1], loop[(i + 1) % n]
        la, lb = math.dist(a, p), math.dist(p, b)
        ua, ub = ((a[0] - p[0]) / la, (a[1] - p[1]) / la), ((b[0] - p[0]) / lb, (b[1] - p[1]) / lb)
        half = math.acos(max(-1.0, min(1.0, ua[0] * ub[0] + ua[1] * ub[1]))) / 2   # 角の内側の角度の半分
        r = min(radius(p), min(la, lb) / 2 * math.tan(half))
        t = r / math.tan(half)                               # 角から丸めの端まで
        bis = (ua[0] + ub[0], ua[1] + ub[1])
        bl = math.hypot(*bis)
        d = r / math.sin(half) - r                           # 角から丸めの中点まで
        out[p] = ((p[0] + ua[0] * t, p[1] + ua[1] * t), (p[0] + bis[0] / bl * d, p[1] + bis[1] / bl * d),
                  (p[0] + ub[0] * t, p[1] + ub[1] * t))
    return out


# LVDS の通り道: 対 i (西のピンから TX3・CLK・TX2・TX1・TX0) は、表で Y = LANE0 + i × PITCH を西へ進み、
# X = COL0 + i × COL_PITCH の曲がり角でビアを通って裏へ移り、南へ下りる。裏の縦の列は表より詰める
# (ビアは相手の線から 0.15 mm 離すのに 0.325 mm 以上ずらす。そのビアと隣の列の線のすきまで、列の間隔は 1.005 mm が下限)
LANE0, COL0, PITCH, COL_PITCH = 49.55, 2.8, 1.2, 1.02
VIA_OFF = 0.33                   # 曲がり角の中心からビアまで (+ は北西、− は南東)
PWR_Y_EAST, PWR_Y_NORTH, PWR_X_DOWN = 52.0, 55.45, 3.65   # PWR_X_DOWN: 北の爪のパッドの東で、南西へ斜めに下り始める X
PWR_X_WEST = -3.9                # 5 V が GND の列の西 (基板の縁とのあいだ) を南へ下りる X
GND_SEEDS = [(48.0, 51.2), (48.0, 54.8), (53.0, 51.2), (57.0, 51.2), (57.0, 55.0)]
PWR_X_UP = 8.2                   # 5 V が LVDS の曲がり角の北 (北の縁とのあいだ) へ上がり終える X


# ---------------------------------------------------------------- USB の小基板 (同じ 1 枚につないで発注し、割って使う)
# D-sub の基板の西のかたまりの東の空きに置く。舌の先が東 (+X)、帯の後ろの縁が D-sub の基板の縁 (X 7.5) から 2.0 mm。
# 置き場所は発注のためだけで、HAT の座標に意味は無い (使うときは DEBIX の USB の口に挿す)
USB_ORG = (12.5, 39.4)           # 舌の付け根の中心 (usb_plug の原点)
TAB_GAP = 2.0                    # 2 枚のあいだのルーターの溝
USB_EDGE = ((7.5, 36.2), (7.5, 48.9))   # つなぐ相手の D-sub の基板の縁 (OUTLINE の続いた 2 点)
TABS = [(37.7, 40.7), (42.4, 45.4)]   # つなぎ (Y の範囲)。どちらの基板の角からも 1.5 mm 離す (帯の南の半分は D-sub の基板の切り欠きの前で、相手が無い)
BITE_D, BITE_PITCH, BITE_IN = 0.5, 0.75, 0.25   # 割るための穴 (メッキなし)。縁の線から BITE_IN だけつなぎの側。穴は縁の線に接するだけで、
# 基板の側には食い込まない (割った残りをやすりで落とすと縁がまっすぐになる)


def usb_xy(u, v):
    """小基板の座標 (u, v) → HAT の座標。舌の先 (+v) が東、u (舌の先を上にして右) が南"""
    return (USB_ORG[0] + v, USB_ORG[1] - u)


def panel_loops():
    """Edge.Cuts の閉じた線: [D-sub の基板 + つなぎ + USB の小基板、つなぎのあいだの溝]"""
    i = OUTLINE.index(USB_EDGE[0])
    assert OUTLINE[i + 1] == USB_EDGE[1]
    x0 = USB_EDGE[0][0]                                  # D-sub の基板の縁
    usb = [usb_xy(u, v) for u, v in usb_plug.outline()]  # 帯の後ろの縁の北の端から時計回り → 逆順にして使う
    x1 = usb[0][0]
    assert abs(x1 - x0 - TAB_GAP) < 1e-6 and usb[0][1] > usb[1][1]
    (ta0, ta1), (tb0, tb1) = TABS
    assert max(usb[1][1], USB_EDGE[0][1]) < ta0 < ta1 < tb0 < tb1 < min(usb[0][1], USB_EDGE[1][1])
    # 反時計回り: D-sub の縁を北へ → 南のつなぎ → 小基板を反時計回りに一周 → 北のつなぎ → D-sub の縁
    ring = usb[1:] + usb[:1]                             # 帯の後ろの縁の南の端から反時計回り、北の端で終わる
    outer = OUTLINE[:i + 1] + [(x0, ta0), (x1, ta0)] + ring + [(x1, tb1), (x0, tb1)] + OUTLINE[i + 1:]
    slot = [(x0, ta1), (x1, ta1), (x1, tb0), (x0, tb0)]
    return [outer, slot]


def panel_arcs():
    """丸める角 → (始点, 中点, 終点)。D-sub の基板の角と、USB の小基板の帯の 4 つの角・舌の先の角。向きは panel_loops() の外周の順"""
    arcs = fillets(OUTLINE, lambda p: CORNER_R_AT.get(p, CORNER_R))
    usb = [usb_xy(u, v) for u, v in usb_plug.outline()]
    ring = usb[1:] + usb[:1]                             # panel_loops() と同じ順
    strip = {usb_xy(u, v) for u, v in usb_plug.outline() if abs(abs(u) - usb_plug.STRIP_W / 2) < 1e-6}
    tip = {usb_xy(u, v) for u, v in usb_plug.outline() if v > usb_plug.DEPTH - usb_plug.CHAMFER - 1e-6}   # 舌の先の面取りの 4 点
    arcs.update(fillets(ring, lambda p: USB_CORNER_R if p in strip else USB_TIP_R if p in tip else 0))
    return arcs


def bite_holes():
    """つなぎを割るための穴の位置。D-sub の側と小基板の側の 2 列"""
    x0 = USB_EDGE[0][0]
    out = []
    for t0, t1 in TABS:
        n = int((t1 - t0) / BITE_PITCH)
        ys = [(t0 + t1) / 2 + (i - (n - 1) / 2) * BITE_PITCH for i in range(n)]
        out += [(x, y) for x in (x0 + BITE_IN, x0 + TAB_GAP - BITE_IN) for y in ys]
    return out


def xy(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(PAGE[0] + x), pcbnew.FromMM(PAGE[1] - y))


def board_xy(v):
    return (pcbnew.ToMM(v.x) - PAGE[0], PAGE[1] - pcbnew.ToMM(v.y))


def dsub_pin(n, rows=None):
    """J2 のピン n の位置。1〜5 番は南から北へ 2.29 mm おき、6〜10 番はその半ピッチ南。
    外の 2 列の中央のピンは、口の中心 (爪の穴 2 つの中点) から 0.25 mm 北 (図面の .010)"""
    n = int(n)
    row_p, row_n, row_g = rows or (ROW_P, ROW_N, ROW_G)
    y0 = DE15_Y + 0.25 - 4.58
    if n <= 5:
        return (FLANGE_X + row_p, y0 + 2.29 * (n - 1))
    if n <= 10:
        return (FLANGE_X + row_n, y0 - 1.145 + 2.29 * (n - 6))
    return (FLANGE_X + row_g, y0 + 2.29 * (n - 11))


def dsub_holes():
    """爪の穴 2 つの位置 (− の列の線上、口の中心から南北に 12.495 mm)"""
    return [(FLANGE_X + ROW_N, DE15_Y - 12.495), (FLANGE_X + ROW_N, DE15_Y + 12.495)]


def hdr_pin(n):
    """J1 のピン n の位置 = HAT の J5 の n 番 (19・20 番は 17・18 番の西隣の空き)"""
    n = int(n)
    return (J5_X1 - 2.0 * ((n - 1) // 2), J5_Y_ODD if n % 2 else J5_Y_EVEN)


# ---------------------------------------------------------------- プロジェクトの設定

def write_project():
    def nc(name, track, clearance, via, prio):
        return {"name": name, "track_width": track, "clearance": clearance, "via_diameter": via[0],
                "via_drill": via[1], "diff_pair_width": LVDS_W, "diff_pair_gap": LVDS_GAP, "diff_pair_via_gap": 0.25,
                "microvia_diameter": 0.3, "microvia_drill": 0.1, "bus_width": 12, "wire_width": 6,
                "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)",
                "priority": prio}
    pro = {
        "meta": {"filename": f"{NAME}.kicad_pro", "version": 3},
        "board": {"design_settings": {
            "rules": {"min_clearance": CLEAR, "min_track_width": 0.15, "min_via_diameter": VIA[0],
                      "min_through_hole_diameter": VIA[1], "min_via_annular_width": 0.075,
                      "min_copper_edge_clearance": 0.3, "min_hole_clearance": 0.25, "min_hole_to_hole": 0.25,
                      "min_microvia_diameter": 0.2, "min_microvia_drill": 0.1, "min_silk_clearance": 0.0,
                      "min_text_height": 0.8, "min_text_thickness": 0.08, "min_resolved_spokes": 1,
                      "max_error": 0.005, "use_height_for_length_calcs": True},
            "rule_severities": {"silk_overlap": "warning", "silk_over_copper": "warning",
                                "lib_footprint_issues": "ignore", "lib_footprint_mismatch": "ignore",
                                "text_height": "warning", "text_thickness": "warning"},
            "defaults": {"board_outline_line_width": 0.1, "copper_line_width": 0.2, "silk_line_width": 0.12,
                         "silk_text_size_h": 1.0, "silk_text_size_v": 1.0, "silk_text_thickness": 0.15},
        }},
        "net_settings": {
            "classes": [nc("Default", 0.2, CLEAR, VIA, 2147483647), nc("LVDS", LVDS_W, CLEAR, VIA, 1),
                        nc("Power", PWR_W, 0.2, VIA, 2)],
            "meta": {"version": 4},
            "netclass_patterns": [{"netclass": "LVDS", "pattern": "/LVDS_*"}, {"netclass": "Power", "pattern": "+5V"}],
        },
    }
    (HERE / f"{NAME}.kicad_pro").write_text(json.dumps(pro, indent=2) + "\n")


# ---------------------------------------------------------------- 部品

def load_fp(fpid):
    lib, name = fpid.split(":")
    root = HERE / "lib" if lib == "lvds_dsub" else FP
    return pcbnew.FootprintLoad(str(root / f"{lib}.pretty"), name)


def pads_of(fp):
    return {p.GetNumber(): board_xy(p.GetPosition()) for p in fp.Pads() if p.GetNumber() != "SH"}


def place_matching(fp, want, flip):
    """fp を、表から見たパッドの位置が want (番号 → HAT の座標) になる向きに置く。flip=True なら裏に付ける。
    4 つの向きを試して、パッドどうしの相対位置が一致するものを選ぶ"""
    keys = sorted(want, key=lambda k: int(k))
    ref = keys[0]
    if flip and not fp.IsFlipped():
        fp.SetPosition(xy(0, 0))
        fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    for rot in (0, 90, 180, 270):
        fp.SetPosition(xy(0, 0))
        fp.SetOrientationDegrees(rot)
        got = pads_of(fp)
        bx, by = got[ref]
        if all(abs((got[k][0] - bx) - (want[k][0] - want[ref][0])) < 1e-3 and
               abs((got[k][1] - by) - (want[k][1] - want[ref][1])) < 1e-3 for k in keys):
            p = fp.GetPosition()
            d = xy(want[ref][0], want[ref][1]) - xy(bx, by)
            fp.SetPosition(pcbnew.VECTOR2I(p.x + d.x, p.y + d.y))
            return rot
    raise RuntimeError(f"{fp.GetReference()}: 望みのピンの並びになる向きが無い")


def size(d):
    return pcbnew.VECTOR2I(pcbnew.FromMM(d), pcbnew.FromMM(d))


def dsub_pads(fp):
    for pad in fp.Pads():
        sh = pad.GetNumber() == "SH"
        pad.SetDrillSize(size(SH_DRILL if sh else DSUB_PIN_DRILL))
        if not sh:
            continue
        pad.Padstack().SetMode(pcbnew.PADSTACK.MODE_FRONT_INNER_BACK)
        pad.SetSize(pcbnew.F_Cu, size(SH_PAD[0]))
        pad.SetSize(pcbnew.PADSTACK.INNER_LAYERS, size(SH_PAD[0]))
        pad.SetSize(pcbnew.B_Cu, size(SH_PAD[1]))


def schematic_netlist():
    """回路図から書き出したネットリスト: (参照番号, ピン) → ネット名。design.py と一致することも確かめる"""
    import sexp
    out = Path(os.environ.get("LVDS_WORK", "/tmp")) / f"{NAME}.net"
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(out),
                    str(HERE / f"{NAME}.kicad_sch")], check=True, capture_output=True)
    tree = sexp.parse(out.read_text())[0]
    pin_net = {}
    for net in sexp.find_all(sexp.find(tree, "nets"), "net"):
        name = sexp.find(net, "name")[1]
        for node in sexp.find_all(net, "node"):
            pin_net[(sexp.find(node, "ref")[1], sexp.find(node, "pin")[1])] = name
    for net, pins in design.nets().items():
        for ref, pin in pins:
            if (pin_net.get((ref, pin)) or "").lstrip("/") != net:
                raise RuntimeError(f"回路図と design.py が違う: {ref}.{pin} {pin_net.get((ref, pin))} != {net}")
    return pin_net


def build_parts(board):
    pin_net = schematic_netlist()
    nets = {}
    for net in sorted(set(pin_net.values())):
        ni = pcbnew.NETINFO_ITEM(board, net)
        board.Add(ni)
        nets[net] = ni
        nets[net.lstrip("/")] = ni
    for p in design.PARTS:
        fp = load_fp(p["footprint"])
        lib, name = p["footprint"].split(":")
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        for key in ("mpn", "note"):
            if p[key]:
                name_ = key.upper() if key == "mpn" else "Note"
                fp.SetField(name_, p[key])
                fp.GetField(name_).SetVisible(False)       # 部品表用。シルクには出さない
        fp.SetReference(p["ref"])
        fp.SetValue(p["value"])
        fp.SetPath(pcbnew.KIID_PATH("/" + str(gen_sch.uid("sym", p["ref"]))))
        fp.Value().SetVisible(False)
        fp.Reference().SetTextSize(size(0.8))
        fp.Reference().SetTextThickness(pcbnew.FromMM(0.12))
        if p["ref"] == "J2":
            dsub_pads(fp)
        # 足跡のシルクの線は組み立て図の層へ (J2 の外形は基板の外にはみ出し、J1 の枠は基板の縁にかかる)
        for it in fp.GraphicalItems():
            if it.GetClass() == "PCB_SHAPE" and it.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
                it.SetLayer(pcbnew.F_Fab)
        if p["ref"] == "J4":
            # 線の穴として使う (ピンヘッダの本体は載らない)。コートヤードは帯の後ろのつなぎの穴に掛かるので外す
            for it in list(fp.GraphicalItems()):
                if it.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
                    fp.Remove(it)
            fp.Models().clear()
        for pad in fp.Pads():
            net = pin_net.get((p["ref"], pad.GetNumber()))
            if net:
                pad.SetNet(nets[net])
        board.Add(fp)
        if p["ref"] == "J3":
            fp.SetPosition(xy(*USB_ORG))
            got = pads_of(fp)
            for pin, u, v0, v1 in usb_plug.fingers():
                if math.dist(got[pin], usb_xy(u, (v0 + v1) / 2)) > 1e-3:
                    raise RuntimeError(f"J3.{pin}: 端子の位置が usb_plug と違う")
        elif p["ref"] == "J4":
            place_matching(fp, {pin: usb_xy(u, v) for pin, u, v in usb_plug.wire_holes()}, flip=False)
        elif p["ref"] == "J1":
            place_matching(fp, {str(n): hdr_pin(n) for n in (*design.J5_PINS, *design.J1_NC)}, flip=True)
        elif p["ref"] == "J2":
            lib_rows = (ROW_G + 2 * LIB_ROW, ROW_G + LIB_ROW, ROW_G)
            place_matching(fp, {str(n): dsub_pin(n, lib_rows) for n in range(1, 16)}, flip=False)
            # KiCad の足跡は列の間隔が 1.90 mm。パッドを 1 つずつ図面の位置へ動かす (最大 0.16 mm)
            for q in fp.Pads():
                if q.GetNumber() == "SH":
                    want = min(dsub_holes(), key=lambda h: math.dist(h, board_xy(q.GetPosition())))
                else:
                    want = dsub_pin(q.GetNumber())
                if math.dist(want, board_xy(q.GetPosition())) > 0.3:
                    raise RuntimeError(f"J2.{q.GetNumber()}: 足跡のパッドが図面の位置から遠い")
                q.SetPosition(xy(*want))
        else:
            fp.SetPosition(xy(*MOUNT[p["ref"]]))
            fp.Reference().SetVisible(False)
    return nets


# ---------------------------------------------------------------- 図形・文字

LOGO = (21.5, 52.6, 21.0)        # ロゴの中心 (HAT の座標) と幅 (mm)。HAT と同じ幅。高さは画像の比で 3.5 mm


def kart_logo(board, x, y, width):
    """pcb/lib/logo/kart.png をシルクの多角形にする。HAT の道具 (pcb/tools/logo.py) を借りる"""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    import logo
    import pcb as hat_pcb
    # logo.shapes は HAT の基板の置き方 (KiCad 上の原点) で置くので、この基板の置き方との差を足す
    at = xy(x, y)
    return logo.shapes(board, "kart.png", pcbnew.ToMM(at.x) - hat_pcb.ORIGIN_X,
                       hat_pcb.ORIGIN_Y + hat_pcb.HEIGHT - pcbnew.ToMM(at.y), width, 0, "F")


def draw_outline(board):
    arcs = panel_arcs()
    for loop in panel_loops():
        for a, b in zip(loop, loop[1:] + loop[:1]):
            p0, p1 = arcs[a][2] if a in arcs else a, arcs[b][0] if b in arcs else b
            if math.dist(p0, p1) > 1e-6:                     # 両端の丸めで辺が無くなる所は線を引かない
                s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
                s.SetStart(xy(*p0))
                s.SetEnd(xy(*p1))
                s.SetLayer(pcbnew.Edge_Cuts)
                s.SetWidth(pcbnew.FromMM(0.1))
                board.Add(s)
            if b in arcs:
                s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_ARC)
                s.SetArcGeometry(*(xy(*q) for q in arcs[b]))
                s.SetLayer(pcbnew.Edge_Cuts)
                s.SetWidth(pcbnew.FromMM(0.1))
                board.Add(s)
    # つなぎを割るための穴 (回路図に無い、基板だけの足跡)
    fp = pcbnew.FOOTPRINT(board)
    fp.SetReference("MB1")
    fp.SetValue("mouse bites")
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    fp.SetAttributes(pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
    fp.SetPosition(xy(*bite_holes()[0]))
    for q in bite_holes():
        pad = pcbnew.PAD(fp)
        pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
        pad.SetShape(pcbnew.F_Cu, pcbnew.PAD_SHAPE_CIRCLE)
        pad.SetSize(pcbnew.F_Cu, size(BITE_D))
        pad.SetDrillSize(size(BITE_D))
        pad.SetLayerSet(pcbnew.PAD.UnplatedHoleMask())
        pad.SetPosition(xy(*q))
        fp.Add(pad)
    board.Add(fp)


def route_usb(board, nets):
    """小基板。表だけ: 端子の口の面の側の端 → 線の穴。舌の裏と内層には銅を置かない"""
    holes = {pin: usb_xy(u, v) for pin, u, v in usb_plug.wire_holes()}
    for pin, u, v0, _ in usb_plug.fingers():
        w = PWR_W if pin in ("1", "4") else 0.25
        lane = usb_plug.LANE_U[pin]
        track(board, nets[design.USB[pin]],
              [usb_xy(u, v0 + 0.3 + abs(lane - u)), usb_xy(lane, v0 + 0.3), usb_xy(lane, 0.2), holes[pin]], w, pcbnew.F_Cu)


def text(board, s, x, y, size_=1.0, layer=pcbnew.F_SilkS, rot=0):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s)
    t.SetPosition(xy(x, y))
    t.SetLayer(layer)
    t.SetTextSize(size(size_))
    t.SetTextThickness(pcbnew.FromMM(0.15 if size_ >= 1 else 0.12))
    if rot:
        t.SetTextAngleDegrees(rot)
    if layer == pcbnew.B_SilkS:
        t.SetMirrored(True)
    board.Add(t)
    return t


def silk_lines(board, pts, layer=pcbnew.F_SilkS, width=0.12):
    for a, b in zip(pts, pts[1:]):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(xy(*a))
        s.SetEnd(xy(*b))
        s.SetLayer(layer)
        s.SetWidth(pcbnew.FromMM(width))
        board.Add(s)


def warning_mark(board, x, y, side=2.0, layer=pcbnew.F_SilkS, rot=0):
    """三角の中に「!」の注意の印 (KiCad の線の文字には ⚠ が無いので線で描く)。rot=90 で縦書きの文字と同じ向き"""
    h = side * math.sqrt(3) / 2
    turn = (lambda dx, dy: (x - dy, y + dx)) if rot == 90 else (lambda dx, dy: (x + dx, y + dy))
    top, bl, br = turn(0, h * 2 / 3), turn(-side / 2, -h / 3), turn(side / 2, -h / 3)
    silk_lines(board, [top, br, bl, top], layer, 0.15)
    text(board, "!", *turn(0, -0.05), 0.8, layer=layer, rot=rot)


# ---------------------------------------------------------------- 配線

def track(board, net, pts, width, layer):
    for a, b in zip(pts, pts[1:]):
        if math.dist(a, b) < 1e-6:
            continue
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(xy(*a))
        t.SetEnd(xy(*b))
        t.SetWidth(pcbnew.FromMM(width))
        t.SetLayer(layer)
        t.SetNet(net)
        t.SetLocked(True)
        board.Add(t)


def via(board, net, x, y, size_=VIA):
    v = pcbnew.PCB_VIA(board)
    v.SetViaType(pcbnew.VIATYPE_THROUGH)
    v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetPosition(xy(x, y))
    v.SetWidth(pcbnew.F_Cu, pcbnew.FromMM(size_[0]))
    v.SetDrill(pcbnew.FromMM(size_[1]))
    v.SetNet(net)
    board.Add(v)


def lvds_order():
    """LVDS の対を、J1 のピンが西にある順に: [(− のネット, + のネット, J1 の X)]"""
    out = []
    for n_net, p_net in design.PAIRS:
        (hn,) = [pin for r, pin in design.nets()[n_net] if r == "J1"]
        out.append((n_net, p_net, hdr_pin(hn)[0]))
    return sorted(out, key=lambda t: t[2])


def lvds_paths():
    """対ごとの経路: ネット → {"F": [点...], "via": 点, "B": [点...]}。
    表: J1 の − (北の列) は真北へ、+ (南の列) は東隣のパッドとのあいだを北へ抜け、+ を北側にして西へ。
    曲がり角: + のビアは北西、− のビアは南東。裏: + を西側にして南へ下り、+ を北側にして西へ曲がり、J2 のピンへ。
    J2 では − のピンが + の半ピッチ南なので、− は + の列のパッドのあいだを抜ける"""
    paths = {}
    d = 0.3                                      # 45° の角の大きさ
    for i, (n_net, p_net, x) in enumerate(lvds_order()):
        lane, col = LANE0 + i * PITCH, COL0 + i * COL_PITCH
        (hn,), (dn,) = [[pin for r, pin in design.nets()[n_net] if r == ref] for ref in ("J1", "J2")]
        (hp,), (dp,) = [[pin for r, pin in design.nets()[p_net] if r == ref] for ref in ("J1", "J2")]
        a_n, a_p, b_n, b_p = hdr_pin(hn), hdr_pin(hp), dsub_pin(dn), dsub_pin(dp)
        if not (a_n[0] == a_p[0] == x and a_n[1] > a_p[1] and abs(b_p[1] - b_n[1] - 1.145) < 1e-6 and b_p[0] > b_n[0]):
            raise RuntimeError(f"{p_net}: J1・J2 の + と − の並びが想定と違う")
        v_p, v_n = (col - VIA_OFF, lane + VIA_OFF), (col + VIA_OFF, lane - VIA_OFF)
        k = VIA_OFF - HP
        y_n = b_n[1]                             # 裏で西へ進む高さ: − は自分のピンの高さ、+ はその 0.35 mm 北
        y_p = y_n + 2 * HP
        paths[p_net] = {
            "F": [a_p, (x + 1.0, a_p[1] + 1.0), (x + 1.0, lane + HP - d), (x + 1.0 - d, lane + HP),
                  (col - HP, lane + HP), v_p],
            "via": v_p,
            "B": [v_p, (col - HP, lane + HP), (col - HP, y_p + d), (col - HP - d, y_p),
                  (b_p[0] + (b_p[1] - y_p), y_p), b_p]}
        paths[n_net] = {
            "F": [a_n, (x, lane - HP - d), (x - d, lane - HP), (col + HP + 2 * k, lane - HP), v_n],
            "via": v_n,
            "B": [v_n, (col + HP, lane - HP - 2 * k), (col + HP, y_n + d), (col + HP - d, y_n), b_n]}
    return paths


def path_len(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def route_lvds(board, nets):
    paths = lvds_paths()
    for net, p in paths.items():
        track(board, nets[net], p["F"], LVDS_W, pcbnew.F_Cu)
        track(board, nets[net], p["B"], LVDS_W, pcbnew.B_Cu)
        via(board, nets[net], *p["via"])
    # 曲がり角ごとに、戻り電流の GND のビアを 1 つ (曲がり角の北西。そこは表も裏も線が無い)
    for i in range(len(design.PAIRS)):
        via(board, nets["GND"], COL0 + i * COL_PITCH - 1.1, LANE0 + i * PITCH + 0.4)
    # 北東の帯 (取り付け穴の側) は格子のビアが乗らないので、表と裏のベタをつなぐビアを先に置く
    for q in GND_SEEDS:
        via(board, nets["GND"], *q)


def route_5v(board, nets):
    """裏。J1 の 1・2・3 番をつなぎ、1 番から北の帯を西へ、LVDS の曲がり角の北を回って J2 の北の爪のパッドに沿って南西へ斜めに、爪とピンのあいだを
    基板の西の縁の手前まで下り、GND の列 (11〜15 番) の西 (基板の縁とのあいだ) を南へ下って 11 番へ。
    列のあいだ (1.98 mm) はパッドのすき間が 0.38 mm しかなく、0.5 mm の線は通らない"""
    net = nets["+5V"]
    p1, p2, p3 = hdr_pin(1), hdr_pin(2), hdr_pin(3)
    track(board, net, [p2, p1, p3], PWR_W, pcbnew.B_Cu)
    d11 = dsub_pin(11)
    e = PWR_Y_NORTH - PWR_Y_EAST
    track(board, net, [p1, (p1[0], PWR_Y_EAST - 1.0), (p1[0] - 1.0, PWR_Y_EAST), (PWR_X_UP + e, PWR_Y_EAST),
                       (PWR_X_UP, PWR_Y_NORTH), (PWR_X_DOWN, PWR_Y_NORTH),
                       (PWR_X_WEST, PWR_Y_NORTH - (PWR_X_DOWN - PWR_X_WEST)),
                       (PWR_X_WEST, d11[1] + 0.6), (PWR_X_WEST + 0.6, d11[1]), d11],
          PWR_W, pcbnew.B_Cu)


def keepout(board, pts, name, layers, fills=False, tracks=True, vias=False):
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True)
    lset = pcbnew.LSET()
    for layer in layers:
        lset.addLayer(layer)
    z.SetLayerSet(lset)
    z.SetZoneName(name)
    z.SetDoNotAllowTracks(tracks)
    z.SetDoNotAllowVias(vias)
    z.SetDoNotAllowPads(False)
    z.SetDoNotAllowFootprints(False)
    z.SetDoNotAllowZoneFills(fills)
    o = z.Outline()
    o.NewOutline()
    for u, v in pts:
        p = xy(u, v)
        o.Append(p.x, p.y)
    board.Add(z)


def add_zone(board, net, layer, pts, name, clearance=0.2):
    z = pcbnew.ZONE(board)
    lset = pcbnew.LSET()
    lset.addLayer(layer)
    z.SetLayerSet(lset)
    z.SetNet(net)
    z.SetZoneName(name)
    z.SetMinThickness(pcbnew.FromMM(0.2))
    z.SetLocalClearance(pcbnew.FromMM(clearance))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetThermalReliefGap(pcbnew.FromMM(0.25))
    z.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.3))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    o = z.Outline()
    o.NewOutline()
    for u, v in pts:
        p = xy(u, v)
        o.Append(p.x, p.y)
    board.Add(z)


COPPER = (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu)


def stitch_vias(board, nets, pitch=2.5):
    """4 層の GND のベタの全部に、ビアがゆとりを持って収まる格子点にだけビアを打つ"""
    zones = [(z, layer) for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetname() == "GND"
             for layer in z.GetLayerSet().Seq()]
    if {l for _, l in zones} != set(COPPER):
        raise RuntimeError("GND のベタが 4 層の全部に無い")
    r = VIA[0] / 2 + 0.3
    holes = [board_xy(p.GetPosition()) for fp in board.GetFootprints() for p in fp.Pads()]
    holes += [board_xy(v.GetPosition()) for v in board.GetTracks() if v.GetClass() == "PCB_VIA"]
    nuts = [(m, MOUNT_KEEP_R + VIA[0] / 2 + 0.1) for m in MOUNT.values()]
    xs, ys = [p[0] for p in OUTLINE], [p[1] for p in OUTLINE]
    count = 0
    y = min(ys) + 1.0
    while y < max(ys) - 0.8:
        x = min(xs) + 1.0
        while x < max(xs) - 0.8:
            ok = all(all(z.HitTestFilledArea(layer, xy(*q), 0)
                         for q in [(x, y)] + [(x + r * math.cos(k * math.pi / 4), y + r * math.sin(k * math.pi / 4))
                                             for k in range(8)]) for z, layer in zones)
            if ok and any(math.hypot(x - hx, y - hy) < VIA[0] + 0.6 for hx, hy in holes):
                ok = False
            if ok and any(math.hypot(x - nx, y - ny) < nut_r for (nx, ny), nut_r in nuts):
                ok = False
            if ok:
                via(board, nets["GND"], x, y)
                holes.append((x, y))
                count += 1
            x += pitch
        y += pitch
    return count


# ---------------------------------------------------------------- 本体

BOARD_NAME = "LVDS D-sub v2"
BOARD_DATE = "2026-12"
BOARD_DESC = "HAT J5 -> DE-15"
J2_WARNING = ("DO NOT CONNECT", "TO VGA DISPLAY")   # J2 は DE-15 だが VGA のピン配置ではない (5 V と LVDS が出ている)


def main():
    errs = design.check()
    if errs:
        sys.exit("design.py の照合に通らない:\n" + "\n".join(errs))
    write_project()
    pcbnew.SaveBoard(str(PCB), pcbnew.BOARD())
    write_project()                      # SaveBoard が既定値で上書きしたものを戻す
    board = pcbnew.LoadBoard(str(PCB))
    board.SetCopperLayerCount(4)
    board.GetDesignSettings().SetBoardThickness(pcbnew.FromMM(1.6))
    draw_outline(board)
    nets = build_parts(board)
    route_lvds(board, nets)
    route_5v(board, nets)
    route_usb(board, nets)
    # 取り付け穴のまわり (表と裏): スペーサとねじの頭が乗るので、線とビアを通さない
    for ref, (hx, hy) in MOUNT.items():
        r = MOUNT_KEEP_R / math.cos(math.pi / 8)
        keepout(board, [(hx + r * math.cos((k + 0.5) * math.pi / 4), hy + r * math.sin((k + 0.5) * math.pi / 4))
                        for k in range(8)], f"{ref} standoff", [pcbnew.F_Cu, pcbnew.B_Cu], vias=True)
    # シルク (表 = ふたの側。箱のふたを開けると見える)。注意書きは J2 の本体の東の空き (縦書き 2 行、南に注意の印)、
    # 北の帯はロゴと、その東に名前・日付・説明
    for k, line in enumerate(J2_WARNING):
        text(board, line, 4.8 + 1.55 * k, 46.9, 0.8, rot=90)
    warning_mark(board, 5.6, 39.9, side=2.0, rot=90)
    text(board, f"{BOARD_NAME}  {BOARD_DATE}", 41.6, 53.4, 0.8)
    text(board, BOARD_DESC, 41.6, 51.8, 0.8)
    # KART のロゴ (HAT と同じ画像と道具 pcb/tools/logo.py)。北の帯の西寄り
    for s in kart_logo(board, *LOGO):
        board.Add(s)
    p1 = hdr_pin(1)
    silk_lines(board, [(p1[0] + 1.0, p1[1] + 0.9), (p1[0] + 1.0, p1[1] - 0.9)], width=0.2)     # J1 の 1 番の脇の印
    # USB の小基板: 肩に 1 番 (VBUS) と 4 番 (GND) の印
    text(board, "V", *usb_xy(-usb_plug.STRIP_W / 2 + 1.0, -usb_plug.STRIP / 2), 0.8)
    text(board, "G", *usb_xy(usb_plug.STRIP_W / 2 - 1.0, -usb_plug.STRIP / 2), 0.8)
    for ref in ("J1", "J2", "J3", "J4"):
        board.FindFootprintByReference(ref).Reference().SetVisible(False)
    # 裏 (HAT の側): 組み付けのときの注意
    text(board, "HAT SIDE", 52.5, 54.5, 0.9, layer=pcbnew.B_SilkS)
    text(board, "SPACER 5.0 mm", 52.5, 52.9, 0.8, layer=pcbnew.B_SilkS)
    # つなぎの縁: 割るための穴のまわりでベタが穴の形にへこまないように、縁に沿ってまっすぐ引いておく (全層)
    (ex, ey0), (_, ey1) = USB_EDGE
    back = 0.5                                               # つなぎの無い所でベタが縁から引く量と同じ (段にならない)
    keepout(board, [(ex - back, ey0), (ex + 0.5, ey0), (ex + 0.5, ey1), (ex - back, ey1)], "tab edge", COPPER,
            fills=True, tracks=False)
    # ベタ: 4 層とも GND。表と裏は線の残りを埋める
    for layer, name in zip(COPPER, ("GND top", "GND inner 1", "GND inner 2", "GND bottom")):
        add_zone(board, nets["GND"], layer, OUTLINE, name,
                 clearance=0.25 if layer in (pcbnew.F_Cu, pcbnew.B_Cu) else 0.2)
    # 作ったばかりの基板は、1 回目に埋めた結果が空になる (KiCad 10。つながりの情報がまだ無く、全部が島として消える)。
    # つながりを作ってから 2 回埋める
    board.BuildConnectivity()
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    n = stitch_vias(board, nets)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    print(f"GND stitching vias: {n}")
    paths = lvds_paths()
    for n_net, p_net, _ in lvds_order():
        ln, lp = (path_len(paths[k]["F"]) + path_len(paths[k]["B"]) for k in (n_net, p_net))
        print(f"  {p_net[:-2]:<9} + {lp:6.2f} mm  - {ln:6.2f} mm  差 {lp - ln:+.2f} mm")
    pcbnew.SaveBoard(str(PCB), board)
    write_project()
    print("wrote", PCB.name)


if __name__ == "__main__":
    main()
