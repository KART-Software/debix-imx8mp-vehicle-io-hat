#!/usr/bin/env python3
"""基板の外形・層構成・設計ルールを設定し、部品を配置する。

    python3 tools/build_board.py debix          # 設定と配置を書き込む
    python3 tools/build_board.py debix --view   # さらに out/debix-board-*.png に図を出す

先に tools/sync_board.py で回路図の部品を基板に取り込んでおくこと。何度実行しても同じ
結果になる (配置はこのファイルの表が正)。配線には触れない。

基板上の座標は「部品面から見て左下が原点、X が右、Y が上」の mm で書く。DEBIX 版では
DEBIX 本体の 3D データの座標 (mech/debix-infinity.json) と同じ向き・同じ原点なので、
DEBIX の部品との位置関係をそのまま読める。KiCad 上では左上が (ORIGIN_X, ORIGIN_Y)。
"""
import json
import subprocess
import sys
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parent.parent
ORIGIN_X, ORIGIN_Y = 100.0, 50.0          # KiCad 上での基板の左上の角 [mm]
WIDTH, HEIGHT = 65.0, 56.0                # 外形。Raspberry Pi の HAT と同じ
CORNER = 3.0                              # 角の丸み
HOLES = [(3.5, 3.5), (3.5, 52.5), (61.5, 3.5), (61.5, 52.5)]     # M2.5、58 x 49 mm

# ホストのヘッダ (J1) の 1・2・39 番ピンの位置。ソケットは裏面に付く。
HEADER = {
    # DEBIX の J2: 2.0 mm ピッチ。1 番は RJ45 側の端で基板の縁の列 (シルクとマニュアル図 20 で確認)
    "debix": {"1": (54.0, 54.7), "2": (54.0, 52.7), "39": (16.0, 54.7)},
}

# 設計ルール (4 層、標準的な製造条件を想定。製造先を決めたら見直す)
RULES = {"min_clearance": 0.15, "min_track_width": 0.15, "min_via_diameter": 0.5,
         "min_through_hole_diameter": 0.3, "min_via_annular_width": 0.1,
         "min_copper_edge_clearance": 0.3, "min_hole_clearance": 0.25, "min_hole_to_hole": 0.25}
NET_CLASSES = [
    # 名前、線幅、間隔、ビア径、ビア穴、当てはめるネット名 (ワイルドカード可)
    ("Default", 0.2, 0.15, 0.6, 0.3, []),
    ("Power", 0.6, 0.2, 0.8, 0.4, ["+12V", "+5V", "+3V3", "*VIN_12V", "*VIN_FUSED", "*BUCK_VIN", "*BUCK_SW",
                                    "*+5V_SENS", "*+3V3_EXT", "*VBUS"]),
    # 50 Ω のマイクロストリップ: 表層と GND 層の間が 0.2 mm (7628 プリプレグ 1 枚、比誘電率 4.4) の場合
    ("RF", 0.35, 0.3, 0.6, 0.3, ["*/RF"]),
]


def xy(u, v):
    """基板座標 (mm、左下原点) → KiCad の座標。"""
    return pcbnew.VECTOR2I(pcbnew.FromMM(ORIGIN_X + u), pcbnew.FromMM(ORIGIN_Y + HEIGHT - v))


def board_xy(point):
    """KiCad の座標 → 基板座標 (mm)。"""
    return (round(pcbnew.ToMM(point.x) - ORIGIN_X, 4), round(ORIGIN_Y + HEIGHT - pcbnew.ToMM(point.y), 4))


def set_side(fp, back):
    if fp.IsFlipped() != back:
        fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)


def place(fp, u, v, rot=0, back=False):
    set_side(fp, back)
    fp.SetOrientationDegrees(rot)
    fp.SetPosition(xy(u, v))


def draw_outline(board):
    for drawing in list(board.GetDrawings()):
        if drawing.GetLayer() == pcbnew.Edge_Cuts:
            board.Remove(drawing)
    r, w, h = CORNER, WIDTH, HEIGHT

    def add(shape):
        shape.SetLayer(pcbnew.Edge_Cuts)
        shape.SetWidth(pcbnew.FromMM(0.1))
        board.Add(shape)

    for a, b in (((r, 0), (w - r, 0)), ((w, r), (w, h - r)), ((w - r, h), (r, h)), ((0, h - r), (0, r))):
        seg = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        seg.SetStart(xy(*a))
        seg.SetEnd(xy(*b))
        add(seg)
    k = r * (1 - 0.7071068)                 # 角から円弧の中点までの距離
    for start, mid, end in (((w - r, 0), (w - k, k), (w, r)), ((w, h - r), (w - k, h - k), (w - r, h)),
                            ((r, h), (k, h - k), (0, h - r)), ((0, r), (k, k), (r, 0))):
        arc = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_ARC)
        arc.SetArcGeometry(xy(*start), xy(*mid), xy(*end))
        add(arc)


def place_header(board, target):
    """J1 を裏面に置き、1・2・39 番パッドがホストのピンの真上に来る向きを探す。"""
    fp = board.FindFootprintByReference("J1")
    want = {n: xy(*p) for n, p in HEADER[target].items()}
    set_side(fp, True)
    for rot in (0, 90, 180, 270):
        fp.SetOrientationDegrees(rot)
        pads = {p.GetNumber(): p.GetPosition() for p in fp.Pads()}
        fp.SetPosition(fp.GetPosition() + want["1"] - pads["1"])
        pads = {p.GetNumber(): p.GetPosition() for p in fp.Pads()}
        if all((pads[n] - want[n]).EuclideanNorm() < pcbnew.FromMM(0.01) for n in want):
            return fp
    raise RuntimeError("no orientation of J1 puts pads 1, 2 and 39 on the host pins")


def write_rules(target):
    path = ROOT / target / f"{target}-hat.kicad_pro"
    pro = json.loads(path.read_text())
    pro["board"]["design_settings"]["rules"].update(RULES)
    default = pro["net_settings"]["classes"][0]
    classes, patterns = [], []
    for name, width, clearance, via, drill, nets in NET_CLASSES:
        classes.append({**default, "name": name, "track_width": width, "clearance": clearance,
                        "via_diameter": via, "via_drill": drill,
                        "priority": default["priority"] if name == "Default" else len(classes)})
        patterns += [{"netclass": name, "pattern": net} for net in nets]
    pro["net_settings"]["classes"] = classes
    pro["net_settings"]["netclass_patterns"] = patterns
    path.write_text(json.dumps(pro, indent=2) + "\n")


def park_unplaced(board, placed):
    """まだ配置を決めていない部品を、基板の外に大きさ順で並べておく。"""
    rest = [fp for fp in board.GetFootprints() if fp.GetReference() not in placed]
    rest.sort(key=lambda fp: (-fp.GetBoundingBox(False).GetWidth() * fp.GetBoundingBox(False).GetHeight(),
                              fp.GetReference()))
    u, v, row_height = -60.0, HEIGHT, 0.0
    for fp in rest:
        set_side(fp, False)
        fp.SetOrientationDegrees(0)
        box = fp.GetBoundingBox(False)
        w, h = pcbnew.ToMM(box.GetWidth()) + 1.0, pcbnew.ToMM(box.GetHeight()) + 1.0
        if u + w > -4.0:
            u, v, row_height = -60.0, v - row_height, 0.0
        centre = fp.GetPosition() - box.Centre()
        fp.SetPosition(xy(u + w / 2, v - h / 2) + centre)
        u += w
        row_height = max(row_height, h)
    return [fp.GetReference() for fp in rest]


def view(target):
    """部品面と裏面 (裏から見た向き) の図を PNG にする。"""
    pcb = ROOT / target / f"{target}-hat.kicad_pcb"
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    for side, layers, mirror in (("top", "F.Cu,F.Fab,F.CrtYd,Edge.Cuts", []),
                                 ("bottom", "B.Cu,B.Fab,B.CrtYd,Edge.Cuts", ["--mirror"])):
        pdf = out / f"{target}-board-{side}.pdf"
        subprocess.run(["kicad-cli", "pcb", "export", "pdf", str(pcb), "-o", str(pdf), "--layers", layers,
                        "--mode-single", "--drill-shape-opt", "2", *mirror], capture_output=True, text=True)
        subprocess.run(["pdftoppm", "-r", "200", "-png", "-singlefile", str(pdf), str(out / f"{target}-board-{side}")])
        print(out / f"{target}-board-{side}.png")


def main():
    target = sys.argv[1]
    path = ROOT / target / f"{target}-hat.kicad_pcb"
    board = pcbnew.LoadBoard(str(path))
    board.SetCopperLayerCount(4)
    draw_outline(board)
    placed = set()
    for i, (u, v) in enumerate(HOLES, start=1):
        place(board.FindFootprintByReference(f"H{i}"), u, v)
        placed.add(f"H{i}")
    place_header(board, target)
    placed.add("J1")
    rest = park_unplaced(board, placed)
    board.Save(str(path))
    write_rules(target)
    print(f"{target}: placed {len(placed)}, not yet placed {len(rest)}")
    if "--view" in sys.argv:
        view(target)


if __name__ == "__main__":
    main()
