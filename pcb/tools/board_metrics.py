#!/usr/bin/env python3
"""基板の配線の数字を出す。変更の前後を比べるのに使う。

    python3 pcb/tools/board_metrics.py [基板 ...] [-v]      # 省くと pcb/<設計>/board/ の基板

修正前の基板は git から取り出して並べる (例: git show HEAD~1:pcb/hat-v1/board/vehicle-io-hat.kicad_pcb > out/old.kicad_pcb)。

  ビア          GND 以外 / GND の数
  長さ          線の長さの合計 [mm]
  折れ返し      90° 未満で折れ返る所の数 (V の谷がパッドやビアの外に出るもの。アシッドトラップ)
  モジュール下  モジュール (MODULES) の真下を通る、同じ面の線の長さ [mm]
  重なり        内層 2 と裏面で、別の信号の線が重なって並ぶ長さ [mm] (0.2 mm しか離れていないのでクロストークになる)
  ガード無し    GND のビアが 1.0 mm / 1.5 mm 以内に無い信号のビアの数 (-v で一覧)
"""
import collections
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pcbnew  # noqa: E402

import paths  # noqa: E402

MODULES = ("U501",)             # 真下に線を通したくない部品 (ZED)
POWER = ("+", "/+", "GND")      # 重なりを数えない相手 (電源と GND の線は、信号から見ると基準の銅箔)
STACK = 0.3                     # 重なって並ぶとみなす中心のずれ [mm]


def xy(p):
    return (pcbnew.ToMM(p.x) - 100.0, 106.0 - pcbnew.ToMM(p.y))


def point_segment(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def length(board):
    return sum(pcbnew.ToMM(t.GetLength()) for t in board.GetTracks() if t.GetClass() == "PCB_TRACK")


def sharp_bends(board, min_arm=0.3):
    legs, vias, pads = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list)
    for t in board.GetTracks():
        net = t.GetNetname()
        if net == "GND":
            continue
        if t.GetClass() == "PCB_VIA":
            vias[net].append((xy(t.GetPosition()), pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2))
        elif t.GetClass() == "PCB_TRACK":
            a, b, w = xy(t.GetStart()), xy(t.GetEnd()), pcbnew.ToMM(t.GetWidth())
            legs[(net, t.GetLayer(), t.GetStart().x, t.GetStart().y)].append((a, b, w, t.GetStart()))
            legs[(net, t.GetLayer(), t.GetEnd().x, t.GetEnd().y)].append((b, a, w, t.GetEnd()))
    for pad in board.GetPads():
        pads[pad.GetNetname()].append(pad)
    count = 0
    for (net, layer, _, _), here in legs.items():
        if len(here) != 2:
            continue
        (p, q1, w1, raw), (_, q2, w2, _) = here
        u1, u2 = (q1[0] - p[0], q1[1] - p[1]), (q2[0] - p[0], q2[1] - p[1])
        n1, n2 = math.hypot(*u1), math.hypot(*u2)
        if min(n1, n2) < min_arm:
            continue
        cos = (u1[0] * u2[0] + u1[1] * u2[1]) / (n1 * n2)
        if cos <= math.cos(math.radians(80)):
            continue
        bx, by = u1[0] / n1 + u2[0] / n2, u1[1] / n1 + u2[1] / n2
        depth = max(w1, w2) / 2 / max(math.sin(math.acos(min(1.0, cos)) / 2), 1e-6)
        ax, ay = p[0] + bx / math.hypot(bx, by) * depth, p[1] + by / math.hypot(bx, by) * depth
        apex = pcbnew.VECTOR2I(pcbnew.FromMM(ax + 100.0), pcbnew.FromMM(106.0 - ay))
        if any(math.hypot(ax - c[0], ay - c[1]) < r for c, r in vias[net]) \
                or any(pad.IsOnLayer(layer) and pad.HitTest(apex, 0) for pad in pads[net]):
            continue
        count += 1
    return count


def under_modules(board):
    total = 0.0
    for ref in MODULES:
        fp = board.FindFootprintByReference(ref)
        if fp is None:
            continue
        boxes = [pad.GetBoundingBox() for pad in fp.Pads()]
        x0, x1 = min(b.GetLeft() for b in boxes), max(b.GetRight() for b in boxes)
        y0, y1 = min(b.GetTop() for b in boxes), max(b.GetBottom() for b in boxes)
        for t in board.GetTracks():
            if t.GetClass() == "PCB_TRACK" and t.GetLayer() == fp.GetLayer():
                mx, my = (t.GetStart().x + t.GetEnd().x) / 2, (t.GetStart().y + t.GetEnd().y) / 2
                if x0 < mx < x1 and y0 < my < y1:
                    total += pcbnew.ToMM(t.GetLength())
    return total


def stacked_runs(board):
    tracks = {pcbnew.In2_Cu: [], pcbnew.B_Cu: []}
    for t in board.GetTracks():
        if t.GetClass() == "PCB_TRACK" and t.GetLayer() in tracks and not t.GetNetname().startswith(POWER):
            tracks[t.GetLayer()].append((t.GetNetname(), xy(t.GetStart()), xy(t.GetEnd())))
    total = 0.0
    for net, p, q in tracks[pcbnew.In2_Cu]:
        span = math.dist(p, q)
        along = [(a, b) for other, a, b in tracks[pcbnew.B_Cu] if other != net and math.dist(a, b) > 0.001
                 and abs((q[0] - p[0]) * (b[1] - a[1]) - (q[1] - p[1]) * (b[0] - a[0])) <= 0.17 * span * math.dist(a, b)
                 and min(point_segment(*p, *a, *b), point_segment(*q, *a, *b), point_segment(*a, *p, *q),
                         point_segment(*b, *p, *q)) <= STACK]
        if span <= 0.001 or not along:
            continue
        n = max(1, int(span / 0.1))
        total += span / n * sum(1 for k in range(n) if any(
            point_segment(p[0] + (k + 0.5) / n * (q[0] - p[0]), p[1] + (k + 0.5) / n * (q[1] - p[1]), *a, *b) <= STACK
            for a, b in along))
    return total


def unguarded(board):
    vias = [t for t in board.GetTracks() if t.GetClass() == "PCB_VIA"]
    gnd = [xy(v.GetPosition()) for v in vias if v.GetNetname() == "GND"]
    width = {}
    for t in board.GetTracks():
        if t.GetClass() == "PCB_TRACK":
            width[t.GetNetname()] = max(width.get(t.GetNetname(), 0.0), pcbnew.ToMM(t.GetWidth()))
    far = []
    for v in vias:
        net = v.GetNetname()
        if net == "GND" or width.get(net, 0.0) >= 0.3:
            continue
        p = xy(v.GetPosition())
        d = min((math.dist(p, g) for g in gnd), default=99.0)
        if d > 1.0:
            far.append((round(d, 2), net, tuple(round(c, 2) for c in p)))
    return sorted(far, reverse=True)


def main():
    targets = [Path(a).resolve() for a in sys.argv[1:] if not a.startswith("-")] or [paths.BOARD / f"{paths.NAME}.kicad_pcb"]
    for path in targets:
        board = pcbnew.LoadBoard(str(path))
        vias = [t for t in board.GetTracks() if t.GetClass() == "PCB_VIA"]
        far = unguarded(board)
        print(f"{path}\n  ビア GND 以外 {sum(v.GetNetname() != 'GND' for v in vias)} / GND {sum(v.GetNetname() == 'GND' for v in vias)}"
              f"、長さ {length(board):.1f} mm、折れ返し {sharp_bends(board)}"
              f"、モジュール下 {under_modules(board):.1f} mm、重なり {stacked_runs(board):.1f} mm"
              f"、ガード無し >1.0 mm {len(far)} / >1.5 mm {sum(f[0] > 1.5 for f in far)}")
        if "-v" in sys.argv:
            for d, net, p in far:
                print(f"    {d:4.2f} mm  {net}  {p}")


if __name__ == "__main__":
    main()
