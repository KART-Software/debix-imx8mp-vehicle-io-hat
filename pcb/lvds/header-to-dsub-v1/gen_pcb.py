#!/usr/bin/env python3
"""design.py から基板 (header-to-dsub.kicad_pcb) を作る。配置・配線・ベタまで、全部このスクリプトが引く (自動配線なし)。

- 2 層 1.6 mm。裏面は全面 GND のベタ (LVDS の戻り道)。表は LVDS・5 V と、残りを GND のベタ
- J2 (DE-15 メス、NorComp 180-M15-213R911) は表に立てる。180° 回して、LVDS の + の段 (1〜5 番) を J1 の側、
  5 V と GND の段 (11〜15 番) をいちばん遠くにする。J2 はつばの下の金属のスペーサが基板に乗り、その先の
  ボードロックを取り付けの 2 つの穴に差して、裏ではんだ付けして固定する。ケーブルのネジはつばの上の
  4-40 のスクリューロックに入る
- 基板は四隅の M2 の穴 (H1〜H4、LVDS 変換基板と同じ) で筐体に留める。穴は J1 の本体 (裏) と J2 のつば (表) の外に置く
- J1 (2.00 mm の 2×15 のボックスヘッダ、Würth 625 030 216 21) は裏に付ける。裏に付けると表から見て
  ピンの並びが鏡になるので、表から見て 1 番が左、奇数の列 (LVDS の −) が J2 の側、偶数の列 (+) が外側になる
- LVDS の 5 対は表の層だけで引く。− は J1 の奇数の列から真上へ、J2 の + の段のパッドの間を抜けて − の段へ。
  + は J1 の偶数の列から、奇数の列のパッドの間を抜けて J2 の + の段へ。どの対も − が + の左で、交差しない
- 5 V は J1 の 1〜3 番から、J2 の左の取り付けの穴と LVDS の間を通って 11 番へ (表、0.5 mm)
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

HERE = Path(__file__).resolve().parent
NAME = gen_sch.NAME
PCB = HERE / f"{NAME}.kicad_pcb"
FP = Path("/usr/share/kicad/footprints")
ORIGIN = (100.0, 100.0)          # 基板の左上 (ページ座標、mm)
W, H = 47.7, 19.6
CORNER = 1.0

# 線幅・間隔 (JLCPCB などの 2 層の標準条件に収まる値)
CLEAR = 0.15
LVDS_W = 0.15
PWR_W = 0.5
VIA = (0.6, 0.3)

# ---------------------------------------------------------------- 配置 (基板の左上が原点、x 右・y 下、mm)
# J2 (DE-15): 1 番の位置。180° 回すので、表から見て + の段 (1〜5 番) は 1 番から右へ 2.29 mm ずつ、
# − の段 (6〜10 番) はその 1.98 mm 上で、6 番が 1 番の 1.145 mm 左。5 V と GND の段 (11〜15 番) はさらに 1.98 mm 上
DX, DY = 17.15, 9.0
# J1: 1 番の位置 (表から見て左端・J2 の側の列)。対 m (= ピン 2m−1 と 2m) は x = HX0 + 2(m−1)。
# 奇数の列は y = HY − 1、偶数の列は y = HY + 1。LVDS の 5 対 (m = 4, 5, 6, 8, 9) と J2 の横のずれが
# ±1 mm 以内になる位置で、J1 の 奇数の列のパッドの上の端が J2 の外形 (つば) の下の端より下
HX0, HY = DX - 7.3, DY + 6.8
# J2 (NorComp 180-M 図面 180-MYY-21YRYYY rev 30) の推奨の穴: ピン Ø1.09 (0.043")、取り付け Ø3.2 以上 (0.126")。
# ピンは足跡の 1.0 mm から 1.1 mm に広げる
DSUB_PIN_DRILL = 1.1
SH_DRILL = 3.2
SH_PAD = (4.0, 5.0)              # 取り付けの穴のパッド (表 = 足跡のまま、裏 = ボードロックをはんだ付けする)
SH_NUT_R = 3.2                   # 表で取り付けの穴のまわりに他のネットの線とビアを通さない半径 (スペーサの足)
# 基板の取り付け穴 (M2、Ø2.2 のメッキなし。LVDS 変換基板と同じ)。縁から左右 2.6 mm・上下 2.8 mm。
# 下の 2 つは J1 の本体の両端の外に置くしかないので、基板の幅はここで決まる (J1 の外形 (本体 + 0.25 mm) から
# 穴の中心まで 2.35 mm)。M2 の六角のスペーサ (対辺 4.0 mm、外接 2.31 mm) と座金 (Ø5) が乗る半径 2.6 mm には、
# 両面とも線とビアを通さない (ベタの GND はよい)。J1 と J2 に当たらないことは check_board.py で確かめる
MOUNT = {"H1": (2.6, 2.8), "H2": (W - 2.6, 2.8), "H3": (2.6, H - 2.8), "H4": (W - 2.6, H - 2.8)}
MOUNT_KEEP_R = 2.6
# J1 (Würth 625 030 216 21): 本体の長さ 37.2 mm (全長)、幅 6.4 mm (2.00 mm のボックスヘッダの一般的な幅。
# データシートの文字に無いので実物で確かめる)。穴は 0.5 mm 角のピン (対角 0.71 mm) に Ø0.9
HDR_LEN, HDR_WID = 37.2, 6.4
HDR_DRILL, HDR_PAD = 0.9, 1.35
HDR_KEY = (4.5, 1.0)             # 切り欠き (奇数の列の側の長辺の中央) の幅と深さ (シルクの印)


def xy(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(ORIGIN[0] + x), pcbnew.FromMM(ORIGIN[1] + y))


def board_xy(v):
    return (pcbnew.ToMM(v.x) - ORIGIN[0], pcbnew.ToMM(v.y) - ORIGIN[1])


def dsub_pin(n):
    """J2 のピン n の位置 (表から見た座標)"""
    n = int(n)
    if n <= 5:
        return (DX + 2.29 * (n - 1), DY)
    if n <= 10:
        return (DX + 2.29 * (n - 6) - 1.145, DY - 1.98)
    return (DX + 2.29 * (n - 11), DY - 3.96)


def hdr_pin(n):
    """J1 のピン n の位置 (表から見た座標)"""
    n = int(n)
    m = (n + 1) // 2
    return (HX0 + 2.0 * (m - 1), HY - 1.0 if n % 2 else HY + 1.0)


# ---------------------------------------------------------------- プロジェクトの設定

def write_project():
    def nc(name, track, clearance, via, prio):
        return {"name": name, "track_width": track, "clearance": clearance, "via_diameter": via[0],
                "via_drill": via[1], "diff_pair_width": 0.15, "diff_pair_gap": 0.35, "diff_pair_via_gap": 0.25,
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
    return pcbnew.FootprintLoad(str(FP / f"{lib}.pretty"), name)


def pads_of(fp):
    return {p.GetNumber(): board_xy(p.GetPosition()) for p in fp.Pads() if p.GetNumber() != "SH"}


def place_matching(board, fp, want, flip):
    """fp を、表から見たパッドの位置が want (番号 → 座標) になる向きに置く。flip=True なら裏に付ける。
    4 つの向きを試して、パッドどうしの相対位置が一致するものを選ぶ"""
    keys = sorted(want, key=lambda k: int(k))
    ref = keys[0]
    for rot in (0, 90, 180, 270):
        fp.SetOrientationDegrees(rot if not flip else 0)
        fp.SetPosition(xy(0, 0))
        if flip and not fp.IsFlipped():
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        if flip:
            fp.SetOrientationDegrees(rot)
        got = pads_of(fp)
        bx, by = got[ref]
        if all(abs((got[k][0] - bx) - (want[k][0] - want[ref][0])) < 1e-3 and
               abs((got[k][1] - by) - (want[k][1] - want[ref][1])) < 1e-3 for k in keys):
            fp.SetPosition(xy(want[ref][0] - bx, want[ref][1] - by))
            return rot
    raise RuntimeError(f"{fp.GetReference()}: 望みのピンの並びになる向きが無い")


def shape_rect(fp, layer, x0, y0, x1, y1, width):
    for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        seg(fp, layer, a, b, width)


def seg(fp, layer, a, b, width):
    s = pcbnew.PCB_SHAPE(fp, pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(a[0]), pcbnew.FromMM(a[1])))
    s.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(b[0]), pcbnew.FromMM(b[1])))
    s.SetLayer(layer)
    s.SetWidth(pcbnew.FromMM(width))
    fp.Add(s)


def box_header_graphics(fp):
    """ピンヘッダの足跡の図形を、ボックスヘッダ (本体と切り欠き) に描き替える。足跡の座標で、奇数の列が
    u = 0、偶数の列が u = 2、対 m が v = 2(m−1)。切り欠きは奇数の列の側 (u < 0) の長辺の中央"""
    for it in list(fp.GraphicalItems()):
        if it.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_Fab, pcbnew.F_CrtYd) and it.GetClass() == "PCB_SHAPE":
            fp.Remove(it)
    uc, vc = 1.0, 14.0
    u0, u1 = uc - HDR_WID / 2, uc + HDR_WID / 2
    v0, v1 = vc - HDR_LEN / 2, vc + HDR_LEN / 2
    kw, kd = HDR_KEY
    # 足跡の x = u、y = v
    shape_rect(fp, pcbnew.F_Fab, u0, v0, u1, v1, 0.1)
    shape_rect(fp, pcbnew.F_CrtYd, u0 - 0.25, v0 - 0.25, u1 + 0.25, v1 + 0.25, 0.05)
    s = 0.12
    a, b = vc - kw / 2, vc + kw / 2
    for p, q in (((u0, v0), (u1, v0)), ((u1, v0), (u1, v1)), ((u1, v1), (u0, v1)),
                 ((u0, v1), (u0, b)), ((u0, b), (u0 + kd, b)), ((u0 + kd, b), (u0 + kd, a)),
                 ((u0 + kd, a), (u0, a)), ((u0, a), (u0, v0))):
        seg(fp, pcbnew.F_SilkS, (p[0] - 0.1 if p[0] == u0 else p[0] + 0.1 if p[0] == u1 else p[0],
                                 p[1] - 0.1 if p[1] == v0 else p[1] + 0.1 if p[1] == v1 else p[1]),
            (q[0] - 0.1 if q[0] == u0 else q[0] + 0.1 if q[0] == u1 else q[0],
             q[1] - 0.1 if q[1] == v0 else q[1] + 0.1 if q[1] == v1 else q[1]), s)
    for pad in fp.Pads():
        pad.SetDrillSize(pcbnew.VECTOR2I(pcbnew.FromMM(HDR_DRILL), pcbnew.FromMM(HDR_DRILL)))
        pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I(pcbnew.FromMM(HDR_PAD), pcbnew.FromMM(HDR_PAD)))


def dsub_holes(fp):
    # 1 番の印 (表のシルクの小さい三角) は LVDS の線にかかるので組み立て図の層へ (1 番は四角のパッドで分かる)
    for it in fp.GraphicalItems():
        if it.GetLayer() == pcbnew.F_SilkS and it.GetClass() == "PCB_SHAPE":
            bb = it.GetBoundingBox()
            if pcbnew.ToMM(bb.GetWidth()) < 2.0 and pcbnew.ToMM(bb.GetHeight()) < 2.0:
                it.SetLayer(pcbnew.F_Fab)
    for pad in fp.Pads():
        d = SH_DRILL if pad.GetNumber() == "SH" else DSUB_PIN_DRILL
        pad.SetDrillSize(pcbnew.VECTOR2I(pcbnew.FromMM(d), pcbnew.FromMM(d)))
        if pad.GetNumber() != "SH":
            continue
        pad.Padstack().SetMode(pcbnew.PADSTACK.MODE_FRONT_INNER_BACK)
        for layer, d in ((pcbnew.F_Cu, SH_PAD[0]), (pcbnew.B_Cu, SH_PAD[1])):
            pad.SetSize(layer, pcbnew.VECTOR2I(pcbnew.FromMM(d), pcbnew.FromMM(d)))
        pad.SetSize(pcbnew.PADSTACK.INNER_LAYERS, pcbnew.VECTOR2I(pcbnew.FromMM(SH_PAD[0]), pcbnew.FromMM(SH_PAD[0])))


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
        fp.Reference().SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.8), pcbnew.FromMM(0.8)))
        fp.Reference().SetTextThickness(pcbnew.FromMM(0.12))
        if p["ref"] == "J1":
            box_header_graphics(fp)
        elif p["ref"] == "J2":
            dsub_holes(fp)
        for pad in fp.Pads():
            net = pin_net.get((p["ref"], pad.GetNumber()))
            if net:
                pad.SetNet(nets[net])
        board.Add(fp)
        if p["ref"] == "J1":
            place_matching(board, fp, {str(n): hdr_pin(n) for n in range(1, 31)}, flip=True)
        elif p["ref"] == "J2":
            place_matching(board, fp, {str(n): dsub_pin(n) for n in range(1, 16)}, flip=False)
        else:
            fp.SetPosition(xy(*MOUNT[p["ref"]]))
            fp.Reference().SetVisible(False)
    return nets


# ---------------------------------------------------------------- 図形・文字

def draw_outline(board):
    r = CORNER

    def add(shape):
        shape.SetLayer(pcbnew.Edge_Cuts)
        shape.SetWidth(pcbnew.FromMM(0.1))
        board.Add(shape)

    for a, b in (((r, 0), (W - r, 0)), ((W, r), (W, H - r)), ((W - r, H), (r, H)), ((0, H - r), (0, r))):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(xy(*a))
        s.SetEnd(xy(*b))
        add(s)
    k = r * (1 - 0.7071068)
    for s_, m, e in (((W - r, 0), (W - k, k), (W, r)), ((W, H - r), (W - k, H - k), (W - r, H)),
                     ((r, H), (k, H - k), (0, H - r)), ((0, r), (k, k), (r, 0))):
        arc = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_ARC)
        arc.SetArcGeometry(xy(*s_), xy(*m), xy(*e))
        add(arc)


def text(board, s, x, y, size=1.0, layer=pcbnew.F_SilkS, rot=0, mirror=False):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s)
    t.SetPosition(xy(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size), pcbnew.FromMM(size)))
    t.SetTextThickness(pcbnew.FromMM(0.15 if size >= 1 else 0.12))
    if rot:
        t.SetTextAngleDegrees(rot)
    if mirror:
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


def warning_mark(board, x, y, side=2.0, layer=pcbnew.B_SilkS):
    """三角の中に「!」の注意の印 (KiCad の線の文字には ⚠ が無いので線で描く)"""
    h = side * math.sqrt(3) / 2
    top, bl, br = (x, y - h * 2 / 3), (x - side / 2, y + h / 3), (x + side / 2, y + h / 3)
    silk_lines(board, [top, br, bl, top], layer, 0.15)
    text(board, "!", x, y + 0.05, 0.8, layer=layer, mirror=layer == pcbnew.B_SilkS)


# ---------------------------------------------------------------- 配線

def track(board, net, pts, width, layer=pcbnew.F_Cu):
    for a, b in zip(pts, pts[1:]):
        if a == b:
            continue
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(xy(*a))
        t.SetEnd(xy(*b))
        t.SetWidth(pcbnew.FromMM(width))
        t.SetLayer(layer)
        t.SetNet(net)
        t.SetLocked(True)
        board.Add(t)


def via(board, net, x, y, size=VIA):
    v = pcbnew.PCB_VIA(board)
    v.SetViaType(pcbnew.VIATYPE_THROUGH)
    v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetPosition(xy(x, y))
    v.SetWidth(pcbnew.F_Cu, pcbnew.FromMM(size[0]))
    v.SetDrill(pcbnew.FromMM(size[1]))
    v.SetNet(net)
    board.Add(v)


Y_FAN = DY + 4.4                 # 45° の寄せを始める高さ (J1 の奇数の列のパッドの上の端より上)


def route_lvds(board, nets):
    """5 対を J1 から J2 へ。− は J1 の奇数の列から真上へ → 45° で J2 の − の列へ → J2 の + の段のパッドの間を抜けて
    − の段へ。+ は J1 の偶数の列から斜めに奇数の列のパッドの間 (右隣との間) へ → 真上 → 45° で J2 の + の列へ → + の段へ"""
    for n_net, p_net in design.PAIRS:
        ends = {}
        for net in (n_net, p_net):
            (hn,), (dn,) = [[pin for r, pin in design.nets()[net] if r == ref] for ref in ("J1", "J2")]
            ends[net] = (hdr_pin(hn), dsub_pin(dn))
        (hn, dn), (hp, dp) = ends[n_net], ends[p_net]
        if not (abs(hn[0] - hp[0]) < 1e-6 and hn[1] < hp[1] and dn[1] < dp[1] and abs(dp[0] - dn[0] - 1.145) < 1e-6):
            raise RuntimeError(f"{p_net}: J1・J2 の + と − の並びが想定と違う")
        gap_x = hp[0] + 1.0                       # 奇数の列のパッド (この対の − と右隣) の間
        for net, start, xs, end in ((n_net, hn, hn[0], dn), (p_net, hp, gap_x, dp)):
            dx = end[0] - xs
            pts = [start]
            if net == p_net:
                pts.append((gap_x, start[1] - 1.0))   # 偶数の列から斜めに、奇数の列の高さのパッドの間へ
            pts += [(xs, Y_FAN), (end[0], Y_FAN - abs(dx)), end]
            track(board, nets[net], pts, LVDS_W)


def route_5v(board, nets):
    """J1 の 1・2・3 番をつなぎ、3 番から J2 の左の取り付けの穴と LVDS (TX0 の −) の間を上って 11 番へ"""
    net = nets["+5V"]
    p1, p2, p3 = hdr_pin(1), hdr_pin(2), hdr_pin(3)
    track(board, net, [p2, p1, p3], PWR_W)
    x_up = DX - 3.2
    d11 = dsub_pin(11)
    track(board, net, [p3, (p3[0], Y_FAN), (x_up, Y_FAN - (x_up - p3[0])), (x_up, d11[1]), d11], PWR_W)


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


def add_zone(board, net, layer, pts, name, priority=0):
    z = pcbnew.ZONE(board)
    lset = pcbnew.LSET()
    lset.addLayer(layer)
    z.SetLayerSet(lset)
    z.SetNet(net)
    z.SetZoneName(name)
    z.SetAssignedPriority(priority)
    z.SetMinThickness(pcbnew.FromMM(0.2))
    z.SetLocalClearance(pcbnew.FromMM(0.2))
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


def stitch_vias(board, nets, pitch=3.0):
    """表と裏の GND のベタの両方に、ビアがゆとりを持って収まる格子点にだけビアを打つ"""
    # ベタの層は層の一覧から取る (KiCad 10 の ZONE.GetLayer() は裏のベタでも F.Cu を返すことがある)
    zones = [(z, layer) for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetname() == "GND"
             for layer in z.GetLayerSet().Seq()]
    if {l for _, l in zones} != {pcbnew.F_Cu, pcbnew.B_Cu}:
        raise RuntimeError("GND のベタが表と裏の両方に無い")
    r = VIA[0] / 2 + 0.25
    holes = [board_xy(p.GetPosition()) for fp in board.GetFootprints() for p in fp.Pads()]
    # J2 のスペーサのまわり (表で線とビアを入れない範囲) と、基板の取り付け穴のまわりにも打たない
    nuts = [(board_xy(p.GetPosition()), SH_NUT_R / math.cos(math.pi / 8) + VIA[0] / 2 + 0.05)
            for p in board.FindFootprintByReference("J2").Pads() if p.GetNumber() == "SH"]
    nuts += [(m, MOUNT_KEEP_R / math.cos(math.pi / 8) + VIA[0] / 2 + 0.05) for m in MOUNT.values()]
    count = 0
    y = 1.2
    while y < H - 0.9:
        x = 1.2
        while x < W - 0.9:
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

BOARD_NAME = "LVDS D-sub v1  2026-11"
BOARD_DESC = "DEBIX J10 -> DE-15 (LVDS adapter J1)"
BOARD_URL = "github.com/ORyomei/debix-hat"
J2_WARNING = "DO NOT CONNECT TO VGA"     # J2 は DE-15 だが VGA のピン配置ではない (5 V と LVDS が出ている)


def main():
    errs = design.check()
    if errs:
        sys.exit("design.py の照合に通らない:\n" + "\n".join(errs))
    write_project()
    pcbnew.SaveBoard(str(PCB), pcbnew.BOARD())
    write_project()                      # SaveBoard が既定値で上書きしたものを戻す
    board = pcbnew.LoadBoard(str(PCB))
    board.SetCopperLayerCount(2)
    draw_outline(board)
    nets = build_parts(board)
    route_lvds(board, nets)
    route_5v(board, nets)
    # J2 の取り付けの穴のまわり (表): スペーサの足が乗るので、ほかのネットの線とビアを通さない
    for (hx, hy) in [board_xy(p.GetPosition()) for p in board.FindFootprintByReference("J2").Pads()
                     if p.GetNumber() == "SH"]:
        r = SH_NUT_R / math.cos(math.pi / 8)
        keepout(board, [(hx + r * math.cos((k + 0.5) * math.pi / 4), hy + r * math.sin((k + 0.5) * math.pi / 4))
                        for k in range(8)], "J2 spacer", [pcbnew.F_Cu], vias=True)
    # 基板の取り付け穴のまわり (両面): スペーサと座金が乗るので、線とビアを通さない
    for ref, (hx, hy) in MOUNT.items():
        r = MOUNT_KEEP_R / math.cos(math.pi / 8)
        keepout(board, [(hx + r * math.cos((k + 0.5) * math.pi / 4), hy + r * math.sin((k + 0.5) * math.pi / 4))
                        for k in range(8)], f"{ref} standoff", [pcbnew.F_Cu, pcbnew.B_Cu], vias=True)
    # シルク: 表は J2 のつばと壁に隠れるので、名前と注意書きは裏 (J1 の側、筐体の内側から見える) に書く
    # 上の帯 (J2 のピンと取り付けの穴より上): 名前・つなぐ先・URL
    text(board, BOARD_NAME, W / 2, 1.1, 0.9, layer=pcbnew.B_SilkS, mirror=True)
    text(board, BOARD_DESC, W / 2, 2.3, 0.8, layer=pcbnew.B_SilkS, mirror=True)
    text(board, BOARD_URL, W / 2, 3.5, 0.8, layer=pcbnew.B_SilkS, mirror=True)
    # J2 のピンと J1 の本体の間の帯: J1 の 1 番の印、注意書き (裏から見て文字の左に印が来るよう、印は表から見た
    # 座標で文字の右に置く)、J1 の参照番号
    band = (DY + 0.8 + HY - HDR_WID / 2) / 2
    p1 = hdr_pin(1)
    text(board, "1", p1[0], band, 0.8, layer=pcbnew.B_SilkS, mirror=True)
    t = text(board, J2_WARNING, DX + 6.0, band, 0.8, layer=pcbnew.B_SilkS, mirror=True)
    bb = t.GetEffectiveTextShape().BBox()
    warning_mark(board, board_xy(bb.GetEnd())[0] + 1.7, band + 0.25, side=2.4)
    j1 = board.FindFootprintByReference("J1")
    j1.Reference().SetPosition(xy(W - 3.5, band))
    j1.Reference().SetTextAngleDegrees(0)
    j2 = board.FindFootprintByReference("J2")
    j2.Reference().SetPosition(xy(DX + 23.0, DY - 1.98))     # つばの右の外
    j2.Reference().SetTextAngleDegrees(0)
    # ベタ: 裏は全面 GND、表は残りを GND
    full = [(0.3, 0.3), (W - 0.3, 0.3), (W - 0.3, H - 0.3), (0.3, H - 0.3)]
    add_zone(board, nets["GND"], pcbnew.B_Cu, full, "GND bottom")
    # 表のベタは LVDS の通り道 (J2 の + と − の段から J1 の偶数の列まで) に入れない
    x0, x1 = dsub_pin(6)[0] - 0.9, hdr_pin(18)[0] + 1.9
    keepout(board, [(x0, DY - 2.9), (x1, DY - 2.9), (x1, HY + 2.0), (x0, HY + 2.0)], "no pour on LVDS",
            [pcbnew.F_Cu], fills=True, tracks=False)
    add_zone(board, nets["GND"], pcbnew.F_Cu, full, "GND top")
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    n = stitch_vias(board, nets)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    print(f"GND stitching vias: {n}")
    pcbnew.SaveBoard(str(PCB), board)
    write_project()
    print("wrote", PCB.name)


if __name__ == "__main__":
    main()
