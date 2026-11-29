"""裏面の部品 (と挿入部品の足) が、DEBIX の部品の真上の高さ制限に収まるかを見る。

    python3 v2/tools/heights.py [ブロック,...]      # 省くと全ブロック

高さは外形ごとの代表値 (下の表)。本体の範囲は Fab 層の図形から取る。制限の範囲は mech/debix-infinity.json から (show.height_limits)。
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "blocks")]

import pcbnew  # noqa: E402

import build_pcb  # noqa: E402
import pcb  # noqa: E402
import show  # noqa: E402

H = [("R_0402", 0.4), ("C_0402", 0.55), ("L_0402", 0.55), ("C_0603", 0.9), ("C_0805", 1.45), ("C_1206", 1.8), ("C_1210", 2.7),
     ("L_1206", 1.8), ("SOT-23-5", 1.45), ("SCT595", 1.1), ("SOT-23-6", 1.45), ("SOT-23-8", 1.1), ("SOT-23", 1.12), ("SOT-553", 0.6), ("SOD-123F", 1.1),
     ("HTSSOP", 1.2), ("SOIC", 1.75), ("TestPoint", 0.0), ("SolderJumper", 0.0), ("Battery_Seiko_MS621T", 2.6),
     ("RV-3032", 0.8), ("PinSocket_2x20", 0.0), ("PinSocket_2x09", 0.0), ("PinHeader", 2.5), ("Harwin_Gecko", 1.4), ("USB_C", 1.0), ("SMA", 4.0),
     ("DFN", 1.0), ("SON", 1.0), ("CP_Elec", 7.7), ("D_SMA", 2.4), ("D_SMB", 2.4), ("SOT-223", 1.8), ("TO-252", 2.4), ("L_", 3.0),
     ("Fuse", 1.2), ("D_SOD", 1.2)]
def height(fp):
    for key, h in H:
        if key in fp: return h
    return None
def body(ref):
    """部品の本体 (Fab 層の図形) の外接長方形。無ければコートヤード。"""
    fp = b.fps[ref]
    layer = pcbnew.B_Fab if fp.IsFlipped() else pcbnew.F_Fab
    xs, ys = [], []
    for g in fp.GraphicalItems():
        if g.GetLayer() == layer and g.Type() == pcbnew.PCB_SHAPE_T:
            bb = g.GetBoundingBox()
            for q in (pcbnew.VECTOR2I(bb.GetLeft(), bb.GetTop()), pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom())):
                x, y = pcb.to_board(q); xs.append(x); ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else b.courtyard(ref)
def pins(ref):
    """挿入部品のパッドの外接長方形 (足が裏面へ出る範囲)。"""
    xs, ys = [], []
    for pad in b.fps[ref].Pads():
        bb = pad.GetBoundingBox()
        for q in (pcbnew.VECTOR2I(bb.GetLeft(), bb.GetTop()), pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom())):
            x, y = pcb.to_board(q); xs.append(x); ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys))
only = set(sys.argv[1].split(",")) if len(sys.argv) > 1 else None
b, r, used, failed = build_pcb.build(only)
limits = show.height_limits()
bad = 0
for ref in sorted(b.placed):
    fp = b.parts[ref]["footprint"].split(":")[1] if ref in b.parts else ""
    back = b.side(ref) == "B"
    if not (back or b.through(ref)): continue
    h = height(fp)
    if not back:        # 挿入部品: 足が裏へ出る
        # 足が裏面から出る長さ: JST PUD は 3.1 mm の足 (カタログ) − 基板 1.6 mm、JST XA は 3.4 mm − 1.6 mm
        tails = {"Harwin_Gecko": 1.4, "JST_PUD": 1.5, "JST_XA": 1.8, "PinHeader": 1.0, "USB_C": 1.0}
        h = tails.get(next((k for k in tails if k in fp), ""), None)
        if h is None: continue
    c = body(ref) if back else pins(ref)        # 挿入部品は、足のある範囲だけを見る (本体は部品面にある)
    for rect, limit, name in limits:
        if c[0] < rect[2] and c[2] > rect[0] and c[1] < rect[3] and c[3] > rect[1]:
            ok = h is not None and h <= limit
            if not ok: bad += 1
            print(f"{'  ' if ok else '✗ '}{ref:6s} {fp[:34]:34s} 高さ {h} / {name} {limit} mm まで  ({c[0]:.1f},{c[1]:.1f})-({c[2]:.1f},{c[3]:.1f})")
print("制限を超える部品", bad)
