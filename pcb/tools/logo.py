"""ロゴの画像 (白地か透明の地に黒い絵) を、シルクの多角形にする。

    shapes = logo.shapes(board, "kart.png", x, y, width, angle, side)   # 基板に足す前の PCB_SHAPE の並び

- 画像は pcb/lib/logo/ に置く。(x, y) は基板座標で絵の中心、width は絵の幅 (mm)。高さは画像の比で決まる。
- 細い線は、製造先のシルクの下限 (0.15 mm) まで太らせる。太い所は変えない。
- 裏面 ("B") は左右を返す (裏から見て正しく読める)。
"""
import numpy as np
import pcbnew
from PIL import Image
from scipy import ndimage

import paths
import pcb

DIR = paths.LIB / "logo"
MIN_LINE = 0.15      # シルクの線の下限 (docs/spec.md 4.5 節)
UP = 4               # 輪郭をなめらかにするために画像を拡大する倍率
TOLERANCE = 0.01     # 輪郭の点を間引く許容 (mm)


def bitmap(name, width):
    """(黒い所が True の配列, 1 画素の mm)。細い線を MIN_LINE まで太らせてある。"""
    im = Image.open(DIR / name).convert("RGBA")
    a = np.asarray(im).astype(float)
    ink = (1 - a[..., :3].mean(axis=2) / 255) * a[..., 3] / 255
    big = Image.fromarray((ink * 255).astype(np.uint8)).resize((im.width * UP, im.height * UP), Image.BICUBIC)
    black = ndimage.gaussian_filter(np.asarray(big).astype(float), UP * 0.6) > 127       # 元の画像の階段をならす
    px = width / black.shape[1]
    # 太さが MIN_LINE に満たない所: 半径 MIN_LINE / 2 の丸が入らない所。そこだけを、足りない分だけ太らせる
    dist = ndimage.distance_transform_edt(black)
    r = MIN_LINE / 2 / px
    thick = ndimage.distance_transform_edt(~(dist >= r)) < r        # 丸が入る所 (opening)
    thin = black & ~thick
    # 太い字の角の先も「細い所」に入るが、小さいので外す (太らせると角に玉が付く)
    parts, n = ndimage.label(thin, structure=np.ones((3, 3)))
    small = np.flatnonzero(ndimage.sum(thin, parts, range(1, n + 1)) < 12 * r * r) + 1
    thin &= ~np.isin(parts, small)
    spine = thin & (dist >= ndimage.maximum_filter(dist, size=3) - 0.5)     # 細い線の中心の線
    grown = ndimage.distance_transform_edt(~spine) <= r
    return black | grown, px


def shapes(board, name, x, y, width, angle, side):
    black, px = bitmap(name, width)
    h, w = black.shape
    poly = pcbnew.SHAPE_POLY_SET()
    open_runs = {}       # (x0, x1) → 始まりの行。上下に続く同じ区間は 1 つの長方形にまとめる
    for row in range(h + 1):
        line = black[row] if row < h else np.zeros(w, bool)
        edges = np.flatnonzero(np.diff(np.concatenate(([False], line, [False])).astype(np.int8)))
        runs = set(zip(edges[::2].tolist(), edges[1::2].tolist()))
        for run in [r for r in open_runs if r not in runs]:
            top = open_runs.pop(run)
            poly.NewOutline()
            for cx, cy in ((run[0], top), (run[1], top), (run[1], row), (run[0], row)):
                poly.Append(pcb.mm((cx - w / 2) * px), pcb.mm((cy - h / 2) * px))
        for run in runs:
            open_runs.setdefault(run, row)
    poly.Simplify()
    poly.SimplifyOutlines(pcb.mm(TOLERANCE))
    poly.Fracture()
    if side == "B":
        poly.Mirror(pcbnew.VECTOR2I(0, 0), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    poly.Rotate(pcbnew.EDA_ANGLE(angle, pcbnew.DEGREES_T), pcbnew.VECTOR2I(0, 0))
    poly.Move(pcb.to_kicad(x, y))
    out = []
    for k in range(poly.OutlineCount()):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_POLY)
        s.SetLayer(pcbnew.F_SilkS if side == "F" else pcbnew.B_SilkS)
        s.SetFilled(True)
        s.SetWidth(0)
        s.SetPolyShape(pcbnew.SHAPE_POLY_SET(poly.Outline(k)))
        out.append(s)
    return out
