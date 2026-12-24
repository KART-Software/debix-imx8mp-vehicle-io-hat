#!/usr/bin/env python3
"""できあがった基板 (header-to-dsub.kicad_pcb) だけを見て、物理的な向きと対応を確かめる。

gen_pcb.py の計算を信じずに、パッドの実際の座標とネット、それに HAT の基板 (pcb/hat-v1/board/hat.kicad_pcb) から
次を確かめる:
- J1 (ソケット) は裏、J2 (DE-15) は表に付いている
- J1 の各ピン n が、HAT の J5 の n 番のパッドの真上にある (HAT の基板ファイルの座標と比べる)。ネットは J10 の n 番の信号
- J2 の各ピンのネットが、DE-15 の割り当て (design.DSUB = LVDS 変換基板の J1 と同じ) のネット。爪の穴は GND
- J2 の向き: つばの前面 (11〜15 番の列から 8.89 mm) が西にあって X = FLANGE_X、口の中心 (爪の穴の中点) が Y = DE15_Y
- LVDS の各ネットは表と裏の 2 層で、ビアはちょうど 1 つ。対の + と − の長さの差。5 V の線は 0.5 mm 以上
- 取り付け穴 H1 が HAT の北東の取付穴の真上にあり、まわり 3.0 mm に線とビアが無い
- 基板の外形とソケットの本体が、HAT の上面の背の高い部品 (HAT からこの基板の裏面までの 5.0 mm より高い物) に重ならない
"""
import math
import sys
from collections import defaultdict
from pathlib import Path

import pcbnew

import design

HERE = Path(__file__).resolve().parent
HAT_PCB = HERE.parents[1] / "hat-v1" / "board" / "hat.kicad_pcb"
HAT_ORIGIN = (100.0, 106.0)      # HAT の基板ファイルでの原点 (x = 100 + X、y = 106 − Y。リポジトリの CLAUDE.md)
PAGE = (110.0, 170.0)            # この基板のファイルでの HAT の原点 (gen_pcb.py と同じ決まり)
FLANGE_X, DE15_Y = -5.55, 42.6   # 箱の西の壁で決まる J2 の位置 (box/box-v1/params.py)
ROW_G = 3.08                     # つばの前面から 11〜15 番の列まで (Adam Tech HD15-SN-24 の図面)
HAT_GAP = 5.0                    # HAT の上面からこの基板の裏面まで
USB_BOX = (7.5, 25.2, 48.0)     # USB の小基板をつないである空き: D-sub の基板の縁 X 7.5 と X 25.2 のあいだ、Y 45.3 より南
TAB_GAP = 2.0                    # 2 枚のあいだの溝
SOCKET_BODY = (20.60, 4.00)      # NPPN102AFCN-RC の本体の長さと幅 (Sullins の図面 10497)
MOUNT_HOLE = (61.5, 52.5)        # HAT の北東の取付穴 (docs/mechanical.md)
MOUNT_CLEAR_R = 3.0
# HAT の上面の部品の高さ (mm)。5.0 mm より高い物だけ: 電解コンデンサ (Panasonic の 6.3 × 7.7 mm)、インダクタ (XAL6060: 6.1 mm 以下)、
# J901 (B40B-PUDSS: 9.6 mm)
TALL = {"C103": 7.7, "L101": 6.1, "J901": 9.6}
TALL_GAP = 0.25                  # 背の高い部品の外形と、この基板・ソケットのあいだに残すすき間
MAX_SKEW = 3.5                   # 対の中の長さの差の上限 (mm。約 23 ps。LVDS の 1 ビットは 4.8 ns なので 0.5 %)


def seg_dist(p, a, b):
    L2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
    k = 0 if L2 == 0 else max(0, min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / L2))
    return math.hypot(a[0] + k * (b[0] - a[0]) - p[0], a[1] + k * (b[1] - a[1]) - p[1])


def inside(p, poly):
    c = False
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + (p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
            c = not c
    return c


def rect_poly_gap(rect, poly):
    """長方形 (x0, y0, x1, y1) と多角形のすき間 (重なれば 0)"""
    x0, y0, x1, y1 = rect
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if any(inside(c, poly) for c in corners) or any(x0 < p[0] < x1 and y0 < p[1] < y1 for p in poly):
        return 0.0
    d = min(seg_dist(c, a, b) for c in corners for a, b in zip(poly, poly[1:] + poly[:1]))
    for p in poly:
        d = min(d, math.hypot(max(x0 - p[0], 0, p[0] - x1), max(y0 - p[1], 0, p[1] - y1)))
    return d


def check_usb(b, here, usb):
    """USB の小基板 (基板の舌を USB 2.0 の A のオスにする)。規格の寸法 (USB 2.0 図 6-9、USB 3.0 図 5-1) と比べる"""
    errs = []
    mm = pcbnew.ToMM
    xs, ys = [p[0] for p in usb], [p[1] for p in usb]
    tip = max(xs)                                            # 舌の先 (東)
    tongue = [p for p in usb if p[0] > tip - 3.0]
    ty = [p[1] for p in tongue]
    width, cy = max(ty) - min(ty), (max(ty) + min(ty)) / 2
    face = max(p[0] for p in usb if abs(p[1] - cy) > width / 2 + 0.1)   # 肩 (口の面に当たる線。帯の角は丸めてある)
    print(f"  USB: 舌の幅 {width:.2f} mm、長さ {tip - face:.2f} mm、帯の奥行き {face - min(xs):.2f} mm")
    if abs(width - 12.0) > 0.11:
        errs.append(f"USB: 舌の幅が 12.00 ±0.10 mm でない ({width:.2f})")
    if not 8.5 <= tip - face <= 11.75:
        errs.append(f"USB: 舌の長さがおかしい ({tip - face:.2f} mm)")
    j3 = b.FindFootprintByReference("J3")
    want_u = {"1": -3.5, "2": -1.0, "3": 1.0, "4": 3.5}      # 端子の面を手前・舌の先を上にして右が +
    net_of = {"1": "USB_VBUS", "2": "USB_DM", "3": "USB_DP", "4": "USB_GND"}
    front = {}
    for p in j3.Pads():
        n = p.GetNumber()
        x, y = here(p.GetPosition())
        sx, sy = mm(p.GetSize(pcbnew.F_Cu).x), mm(p.GetSize(pcbnew.F_Cu).y)
        u = cy - y                                           # 舌の先が東のとき、舌の先を上にして右 = 南
        front[n] = tip - (x + sx / 2)
        rear = tip - (x - sx / 2)
        if p.GetNetname().lstrip("/") != net_of[n]:
            errs.append(f"J3.{n}: ネットが {p.GetNetname()}、期待は {net_of[n]}")
        if abs(u - want_u[n]) > 0.05 or abs(sy - 1.0) > 0.05:
            errs.append(f"J3.{n}: 端子の中心 {u:+.2f}・幅 {sy:.2f} mm が規格 ({want_u[n]:+.1f}、1.00) と違う")
        if not (front[n] <= 3.5 and rear >= 5.0):
            errs.append(f"J3.{n}: メスのばねが当たる所 (舌の先から約 4.15 mm) を端子が覆っていない ({front[n]:.2f}〜{rear:.2f})")
        if rear > 6.45:
            errs.append(f"J3.{n}: 端子が SuperSpeed の接点の所 (舌の先から 6.5 mm より奥) に掛かる ({rear:.2f})")
        if p.IsOnLayer(pcbnew.B_Cu):
            errs.append(f"J3.{n}: 舌の裏に銅がある")
    if not (front["1"] < front["2"] - 0.5 and front["4"] < front["3"] - 0.5):
        errs.append(f"J3: VBUS・GND が D−・D+ より先に当たる長さになっていない {front}")
    print("  USB: 端子の先 (舌の先から) " + "、".join(f"{n} 番 {front[n]:.2f}" for n in sorted(front)))
    # 舌 (口に入る所) には、表の端子と線のほかに銅が無い
    for t_ in b.GetTracks():
        pts = [here(t_.GetPosition())] if t_.GetClass() == "PCB_VIA" else [here(t_.GetStart()), here(t_.GetEnd())]
        if any(q[0] > face + 0.05 and inside(q, usb) for q in pts) and (t_.GetClass() == "PCB_VIA" or t_.GetLayer() != pcbnew.F_Cu):
            errs.append(f"USB: 舌の中に表の線以外の銅がある ({t_.GetNetname()})")
    j4 = b.FindFootprintByReference("J4")
    for p in j4.Pads():
        x, y = here(p.GetPosition())
        if p.GetNetname().lstrip("/") != net_of[p.GetNumber()]:
            errs.append(f"J4.{p.GetNumber()}: ネットが {p.GetNetname()}")
        if not (min(xs) < x < face - 0.5):
            errs.append(f"J4.{p.GetNumber()}: 線の穴が口の外の帯に無い")
    return errs


def main():
    b = pcbnew.LoadBoard(str(HERE / "header-to-dsub.kicad_pcb"))
    hat = pcbnew.LoadBoard(str(HAT_PCB))
    errs = []
    mm = pcbnew.ToMM

    def here(v):
        return (mm(v.x) - PAGE[0], PAGE[1] - mm(v.y))

    def on_hat(v):
        return (mm(v.x) - HAT_ORIGIN[0], HAT_ORIGIN[1] - mm(v.y))

    def pads(ref):
        fp = b.FindFootprintByReference(ref)
        return fp, {p.GetNumber(): (*here(p.GetPosition()), p.GetNetname().lstrip("/"))
                    for p in fp.Pads() if p.GetNumber() != "SH"}

    j1, hp = pads("J1")
    j2, dp = pads("J2")
    if j1.GetLayer() != pcbnew.B_Cu:
        errs.append("J1: 裏に付いていない")
    if j2.GetLayer() != pcbnew.F_Cu:
        errs.append("J2: 表に付いていない")

    # J1 と HAT の J5
    j5 = {p.GetNumber(): on_hat(p.GetPosition()) for p in hat.FindFootprintByReference("J5").Pads()}
    spare = {str(n) for n in design.J1_NC}
    for n in sorted(spare & set(hp)):
        if hp[n][2] and not hp[n][2].startswith("unconnected-"):
            errs.append(f"J1.{n} (余りのピン) にネットがある: {hp[n][2]}")
    if spare - set(hp):
        errs.append("J1 に余りのピン (19・20 番) の穴が無い")
    body_pads = dict(hp)
    hp = {n: v for n, v in hp.items() if n not in spare}
    if sorted(j5, key=int) != sorted(hp, key=int):
        errs.append(f"J1 と HAT の J5 でピンの数が違う: {len(hp)} と {len(j5)}")
    worst = 0.0
    for n, (x, y, net) in hp.items():
        want = design.net_of_signal(design.J10[int(n)])
        if net != want:
            errs.append(f"J1.{n} (J10 の {design.J10[int(n)]}): 基板では {net}、期待は {want}")
        d = math.dist((x, y), j5[n])
        worst = max(worst, d)
        if d > 0.01:
            errs.append(f"J1.{n}: HAT の J5 の {n} 番の真上に無い ({x:.3f}, {y:.3f}) と {j5[n]}")
    print(f"  J1 の 18 ピンと HAT の J5 のずれ: 最大 {worst:.3f} mm")

    # J2
    for n, sig in design.DSUB.items():
        want = design.net_of_signal(sig)
        if dp[str(n)][2] != want:
            errs.append(f"J2.{n} ({sig}): 基板では {dp[str(n)][2]}、期待は {want}")
    sh = [(here(p.GetPosition()), p.GetNetname()) for p in j2.Pads() if p.GetNumber() == "SH"]
    if [n for _, n in sh] != ["GND", "GND"]:
        errs.append(f"J2 の爪の穴が GND でない: {sh}")
    rows = {k: sum(dp[str(n)][0] for n in ns) / 5 for k, ns in (("+", range(1, 6)), ("-", range(6, 11)), ("G", range(11, 16)))}
    flange = rows["G"] - ROW_G
    axis = sum(q[1] for q, _ in sh) / 2
    print(f"  J2: つばの前面 X {flange:.2f}、口の中心 Y {axis:.2f}、列 X {rows['G']:.2f} / {rows['-']:.2f} / {rows['+']:.2f}")
    if not rows["G"] < rows["-"] < rows["+"]:
        errs.append(f"J2 の口が西を向いていない (列の X: {rows})")
    if abs(flange - FLANGE_X) > 0.01 or abs(axis - DE15_Y) > 0.01:
        errs.append(f"J2 の位置が箱の穴と合わない: つば X {flange:.3f} (期待 {FLANGE_X})、中心 Y {axis:.3f} (期待 {DE15_Y})")
    if any(abs(rows[k] - flange - v) > 0.01 for k, v in (("G", 3.08), ("-", 5.06), ("+", 7.04))):
        errs.append(f"J2 の列が図面 (つばの前面から 3.08 / 5.06 / 7.04 mm) と違う: {rows}")
    if not dp["1"][1] < dp["5"][1]:
        errs.append("J2 の 1 番が南の端に無い (口を西に向けて表に付けると、1 番は南)")

    # 配線
    length = defaultdict(float)
    layers = defaultdict(set)
    vias = defaultdict(int)
    pwr_w = []
    for t in b.GetTracks():
        n = t.GetNetname().lstrip("/")
        if t.GetClass() == "PCB_VIA":
            vias[n] += 1
            continue
        if n == "+5V":
            pwr_w.append(mm(t.GetWidth()))
        if n.startswith("LVDS_"):
            length[n] += mm(t.GetLength())
            layers[n].add(b.GetLayerName(t.GetLayer()))
    for a, c in design.PAIRS:
        for n in (a, c):
            if layers[n] != {"F.Cu", "B.Cu"} or vias[n] != 1:
                errs.append(f"{n}: 表と裏の 2 層・ビア 1 つになっていない ({sorted(layers[n])}、ビア {vias[n]})")
        diff = abs(length[a] - length[c])
        print(f"  {a[:-2]}: − {length[a]:.2f} mm、+ {length[c]:.2f} mm、差 {diff:.2f} mm")
        if diff > MAX_SKEW:
            errs.append(f"{a[:-2]}: 対の中の長さの差が {MAX_SKEW} mm を超える ({diff:.2f} mm)")
    if not pwr_w or min(pwr_w) < 0.5:
        errs.append(f"+5V の線が 0.5 mm より細い: {sorted(set(pwr_w))}")

    # 取り付け穴
    (h1,) = [fp for fp in b.GetFootprints() if fp.GetReference().startswith("H")]
    (pad,) = list(h1.Pads())
    hx, hy = here(pad.GetPosition())
    if math.dist((hx, hy), MOUNT_HOLE) > 0.01 or abs(mm(pad.GetDrillSize().x) - 2.7) > 1e-3 or \
            pad.GetAttribute() != pcbnew.PAD_ATTRIB_PTH or pad.GetNetname() != "GND" or \
            abs(mm(pad.GetSize(pcbnew.F_Cu).x) - 5.4) > 1e-3:
        errs.append(f"H1: HAT の北東の取付穴の真上の、GND につないだ Ø2.7 のメッキ穴 (パッド Ø5.4) でない ({hx:.2f}, {hy:.2f})")
    hat_hole = min((on_hat(p.GetPosition()) for fp in hat.GetFootprints() if fp.GetReference().startswith("H")
                    for p in fp.Pads()), key=lambda q: math.dist(q, MOUNT_HOLE))
    if math.dist(hat_hole, MOUNT_HOLE) > 0.01:
        errs.append(f"HAT の北東の取付穴が {MOUNT_HOLE} に無い (いちばん近い穴 {hat_hole})")
    for t in b.GetTracks():
        if t.GetClass() == "PCB_VIA":
            near = math.dist(here(t.GetPosition()), (hx, hy)) - mm(t.GetWidth(pcbnew.F_Cu)) / 2
        else:
            near = seg_dist((hx, hy), here(t.GetStart()), here(t.GetEnd())) - mm(t.GetWidth()) / 2
        if near < MOUNT_CLEAR_R:
            errs.append(f"H1: 穴のまわり {MOUNT_CLEAR_R} mm に {t.GetNetname()} の線かビアがある ({near:.2f} mm)")

    # 外形・ソケットの本体と、HAT の背の高い部品
    # (始点, 終点, 途中の点)。丸めた角は中点を足して折れ線にする
    segs = [(here(s.GetStart()), here(s.GetEnd()), [here(s.GetArcMid())] if s.GetShape() == pcbnew.SHAPE_T_ARC else [])
            for s in b.GetDrawings() if s.GetClass() == "PCB_SHAPE" and s.GetLayer() == pcbnew.Edge_Cuts]
    loops = []
    while segs:
        cur = segs.pop(0)
        loop = [cur[0]] + cur[2]
        while math.dist(cur[1], loop[0]) > 1e-3:
            nxt = next(s for s in segs if min(math.dist(s[0], cur[1]), math.dist(s[1], cur[1])) < 1e-3)
            segs.remove(nxt)
            if math.dist(nxt[0], cur[1]) > 1e-3:             # 円弧は描いた向きと逆に保存されることがある
                nxt = (nxt[1], nxt[0], nxt[2])
            loop += [nxt[0]] + nxt[2]
            cur = nxt
        loops.append(loop)
    panel = max(loops, key=lambda l: max(p[0] for p in l) - min(p[0] for p in l))
    # D-sub の基板だけの外形: つないである USB の小基板とつなぎ (西のかたまりの東の空き) の頂点を除く
    in_box = lambda p, x0: x0 + 1e-3 < p[0] < USB_BOX[1] - 1e-3 and p[1] < USB_BOX[2] - 1e-3
    outline = [p for p in panel if not in_box(p, USB_BOX[0])]
    usb = [p for p in panel if in_box(p, USB_BOX[0] + TAB_GAP - 2e-3)]
    errs += check_usb(b, here, usb)
    cx = sum(v[0] for v in body_pads.values()) / len(body_pads)
    cy = sum(v[1] for v in body_pads.values()) / len(body_pads)
    socket = (cx - SOCKET_BODY[0] / 2, cy - SOCKET_BODY[1] / 2, cx + SOCKET_BODY[0] / 2, cy + SOCKET_BODY[1] / 2)
    sock_poly = [(socket[0], socket[1]), (socket[2], socket[1]), (socket[2], socket[3]), (socket[0], socket[3])]
    for ref, h in TALL.items():
        fp = hat.FindFootprintByReference(ref)
        if fp.IsFlipped():
            errs.append(f"HAT の {ref} が上面に無い")
        xs, ys = [], []
        for it in fp.GraphicalItems():
            if it.GetClass() == "PCB_SHAPE" and it.GetLayer() == pcbnew.F_Fab:
                bb = it.GetBoundingBox()
                for q in (on_hat(bb.GetOrigin()), on_hat(bb.GetEnd())):
                    xs.append(q[0])
                    ys.append(q[1])
        body = (min(xs), min(ys), max(xs), max(ys))
        g_board, g_sock = rect_poly_gap(body, outline), rect_poly_gap(body, sock_poly)
        print(f"  HAT の {ref} (高さ {h} mm、X {body[0]:.1f}〜{body[2]:.1f}・Y {body[1]:.1f}〜{body[3]:.1f}): "
              f"基板の縁まで {g_board:.2f} mm、ソケットの本体まで {g_sock:.2f} mm")
        if h > HAT_GAP and (g_board < TALL_GAP or g_sock < TALL_GAP):
            errs.append(f"HAT の {ref} に近すぎる (基板 {g_board:.2f}、ソケット {g_sock:.2f} mm。{TALL_GAP} mm 以上あける)")

    for e in errs:
        print("NG", e)
    print("基板の向きと対応:", "OK" if not errs else f"NG {len(errs)}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
