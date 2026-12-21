#!/usr/bin/env python3
"""design.py から基板 (lvds-adapter.kicad_pcb) を作る。

  python3 gen_pcb.py            配置・LVDS の配線・自動配線・ベタまで
  python3 gen_pcb.py --no-route 配置と LVDS の配線まで (自動配線とベタを省く)

- 2 層 1.6 mm。裏面は GND のベタで、LVDS の真下には線を通さない (信号の戻り道を切らない)
- J1 (DE-15、Amphenol 10090928-P154XLF) は表に立てる。蓋は表の側に来て、D-sub のつばの上に載る
  (表の部品はつばの高さより低い)。蓋の外からジャックポストを、つばの 4-40 のネジ受けにねじ込む。
  J1 は取り付けの 2 つの穴に爪 (ハープーン) を差し、裏ではんだ付けして基板に固定する
- LVDS の 5 対はこのスクリプトが対で引く (FPC の 0.5 mm 間隔から、DE-15 の 1.145 mm ずつずれた並びへ広げる)。
  + は J2 の側の段 (1〜5 番) のパッドに真上から、− はその段のパッドの間を抜けて次の段 (6〜10 番) へ入る
- パネルの GND のパッドは、それぞれ真下にビアを打って裏の GND につなぐ
- 残りのネットは Freerouting 2.5.0 で引く (利用統計の送信は設定ファイルで止める)
"""
import json
import math
import os
import re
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
W, H = 58.0, 21.0
CORNER = 1.0
FREEROUTING = Path(os.environ.get("FREEROUTING", os.path.expanduser(
    "~/.kicad-mcp/freerouting-2.5.0/freerouting-2.5.0-linux-x64/bin/freerouting")))
FR_SETTINGS = Path(os.path.expanduser("~/.config/freerouting/freerouting.json"))

# 線幅・間隔 (JLCPCB などの 2 層の標準条件に収まる値)
CLEAR = 0.15
LVDS_W = 0.15
VIA = (0.6, 0.3)
# FPC の GND の真下に打つビア (対の間 1.0 mm に収まる外径)。穴は 0.3 mm: JLCPCB では 0.3 mm (外径 0.4/0.45 mm) が
# 標準で、0.2 mm にするとビアを埋める処理と 4 端子の導通検査が付いて 5 枚で約 $50 増える (2026-10-19 の見積もり)
VIA_SMALL = (0.45, 0.3)

# ---------------------------------------------------------------- 配置 (基板の左上が原点、x 右・y 下、mm、角度は度)
CX = 28.5                        # FPC コネクタの中心 (J1 の左右に残る幅を、左の LDO と右の昇圧で分ける)
J2_Y = 2.75                      # 差し込み口 (F32Q のスライダの前端 = ローカル y 2.25) を基板の上端から 0.5 mm 内側に
PAD_Y = J2_Y + 2.9               # FPC のパッドの列 (中心)
# J1 (DE-15): 1 番の位置。LVDS の 10 本 (1〜10 番) の幅の中心を、J2 の LVDS の 10 本の中心 (CX - 3.0) に合わせる。
# 1〜5 番の段は J2 の外形のすぐ下 (J1 の外形の上の端が J2 の外形の下の端に接する)
DSUB_X0 = CX - 7.0075
DSUB_Y1 = 11.7                   # 1〜5 番の段。6〜10 番は +1.98 (左へ 1.145 ずれる)、11〜15 番は +3.96
# 表で取り付けの穴のまわりに線とビアを通さない半径 (J1 の爪の根元と本体の足が基板に乗る範囲に余裕を見る)
SH_NUT_R = 3.2
# J1 (Amphenol 10090928) の推奨の穴: ピン Ø1.20 ± 0.10、取り付け Ø3.10 ± 0.10 (図面 3/5)。ピンは
# 足跡の 1.0 mm から 1.1 mm に広げる (Amphenol の推奨の下限、Assmann の推奨の Ø1.0 の部品も入る)
PIN_DRILL = 1.1
SH_DRILL = 3.1
SH_PAD = (4.0, 5.0)              # 取り付けの穴のパッド (表 = 足跡のまま、裏 = 爪をはんだ付けする)
PLACE = {
    "J2": (CX, J2_Y, 180),
    "J1": (DSUB_X0, DSUB_Y1, 0),
    # 左上 (J2 の左): パネルの 3.3 V (C1 → U1 → C2 → FB1 → C3・C4 → J2 の VDD)。5 V は J1 から裏で C1 の下のビアへ
    "U1": (7.6, 3.0, 0), "C1": (5.0, 6.4, 0), "C2": (10.9, 3.0, 90), "FB1": (13.5, 2.6, 90),
    "C3": (12.5, 5.75, 0), "C4": (8.6, 5.85, 180),
    # 左 (J1 の左): RESET・STBYB のはしご。上の段が VDD、R4・R5 は縦、D2 はその間 (上 = VDD、左下 = STBYB、右下 = RESET)
    "R5": (1.75, 9.6, 270), "D2": (4.6, 9.9, 90), "R4": (8.3, 9.6, 270),
    "C6": (3.6, 13.7, 270), "C5": (8.3, 13.7, 270),
    # 右 (J1 の右): バックライトの昇圧。L1 を U2 の真上に置き、U2 の SW (左上)・VIN (右上) が L1 の両端に来る
    "L1": (48.2, 3.6, 180), "U2": (48.2, 8.0, 0), "D1": (44.4, 8.2, 0),
    "C8": (50.9, 8.1, 270), "C10": (54.0, 8.4, 270), "FB2": (52.0, 11.4, 90), "JP1": (50.0, 14.3, 0),
    "J4": (56.2, 9.5, 180),      # 裏に付ける (表に立てると蓋に当たる)。place の後で裏返す
    # LED の出力: C11 は D1 の K の真下、C12 はその右。LED− (VLED_N) は J2 では LED+ の左にあり、
    # 右へ曲げると LED+ の下を通るので、行き先 (C13・R3) は C11・C12 の下に置き、U2 の FB からは縦に下ろす
    "C11": (43.0, 11.9, 270), "C12": (45.4, 11.9, 270), "C13": (44.2, 17.8, 270), "R3": (46.4, 18.6, 270),
    "H1": (3.0, 2.8, 0), "H2": (W - 3.0, 2.8, 0), "H3": (3.0, H - 2.8, 0), "H4": (W - 3.0, H - 2.8, 0),
}
BOTTOM = {"J4"}


def xy(x, y):
    return pcbnew.VECTOR2I(pcbnew.FromMM(ORIGIN[0] + x), pcbnew.FromMM(ORIGIN[1] + y))


def board_xy(v):
    return (pcbnew.ToMM(v.x) - ORIGIN[0], pcbnew.ToMM(v.y) - ORIGIN[1])


# ---------------------------------------------------------------- プロジェクトの設定

# 0.4 mm で引くネット: 昇圧の入力の経路 (平均 0.4 A)。VDD_PANEL・GND・VLED は FPC の 0.5 mm 間隔の
# パッドにつながり、0.4 mm では隣のパッドとの間隔が取れないので 0.2 mm のまま (電流も 140 mA 以下)
POWER_NETS = ["+5V", "/BLVCC_IN", "/BLVCC", "/BL_SW", "/5V_EXT"]


def write_project():
    def nc(name, track, clearance, via, prio):
        return {"name": name, "track_width": track, "clearance": clearance, "via_diameter": via[0],
                "via_drill": via[1], "diff_pair_width": 0.15, "diff_pair_gap": 0.35, "diff_pair_via_gap": 0.25,
                "microvia_diameter": 0.3, "microvia_drill": 0.1, "bus_width": 12, "wire_width": 6,
                "line_style": 0, "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)",
                "priority": prio}
    power = POWER_NETS
    pro = {
        "meta": {"filename": f"{NAME}.kicad_pro", "version": 3},
        "board": {"design_settings": {
            "rules": {"min_clearance": CLEAR, "min_track_width": 0.15, "min_via_diameter": VIA_SMALL[0],
                      "min_through_hole_diameter": VIA_SMALL[1], "min_via_annular_width": 0.075,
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
            "classes": [nc("Default", 0.2, CLEAR, VIA, 2147483647), nc("LVDS", LVDS_W, CLEAR, VIA_SMALL, 1),
                        nc("Power", 0.4, 0.2, VIA, 2)],
            "meta": {"version": 4},
            "netclass_patterns": [{"netclass": "LVDS", "pattern": "/LVDS_*"}] +
                                 [{"netclass": "Power", "pattern": n} for n in power],
        },
    }
    (HERE / f"{NAME}.kicad_pro").write_text(json.dumps(pro, indent=2) + "\n")


# ---------------------------------------------------------------- 基板の部品

# J2 の 3D モデル (SnapMagic から取った STEP、Git には入れない)。X = 長さ、Y = 高さ (上)、Z = 奥行き (足跡の y と同じ向き) で、
# 原点は足跡と同じ (足の中心 x = -9.75〜9.75、足の奥行きの中心 z = -2.93 ↔ パッド y = -2.9)。
# Y を基板の上向きにするため X 軸で 90° 回す (KiCad は回転角を符号を反転して使うので -90)。無ければ足跡のまま (標準のモデルを指すが、KiCad 10.0.6 の 3D ライブラリには入っておらず、J2 は 3D に出ない)
J2_STEP = "3d/F32Q-1A7H1-11040.STEP"


def use_vendor_model(fp):
    if not (HERE / J2_STEP).exists():
        return
    m = pcbnew.FP_3DMODEL()
    m.m_Filename = "${KIPRJMOD}/" + J2_STEP
    m.m_Rotation = pcbnew.VECTOR3D(-90, 0, 0)
    m.m_Offset = pcbnew.VECTOR3D(0, 0, 0)
    m.m_Scale = pcbnew.VECTOR3D(1, 1, 1)
    fp.Models().clear()
    fp.Add3DModel(m)


def load_fp(fpid):
    lib, name = fpid.split(":")
    return pcbnew.FootprintLoad(str(FP / f"{lib}.pretty"), name)


def place_dsub(fp, x0, y0):
    """J1: 表に、1〜5 番の段を J2 の側 (上) にして、1 番を (x0, y0) に置く。穴を Amphenol の推奨に合わせ、
    取り付けの穴のパッドは表と裏で大きさを変える (裏 = 爪をはんだ付けする)。
    1 番の印 (J2 の GND のビアにかかる三角) はシルクから組み立て図の層へ移す (1 番は四角のパッドで分かる)"""
    fp.SetOrientationDegrees(0)
    fp.SetPosition(xy(0, 0))
    pads = {p.GetNumber(): board_xy(p.GetPosition()) for p in fp.Pads() if p.GetNumber() != "SH"}
    if not (pads["5"][0] > pads["1"][0] + 9 and pads["6"][1] > pads["1"][1] + 1.9 and pads["11"][1] > pads["6"][1] + 1.9):
        raise RuntimeError("J1 の足跡の並びが想定と違う")
    px, py = pads["1"]
    fp.SetPosition(xy(x0 - px, y0 - py))
    for pad in fp.Pads():
        d = SH_DRILL if pad.GetNumber() == "SH" else PIN_DRILL
        pad.SetDrillSize(pcbnew.VECTOR2I(pcbnew.FromMM(d), pcbnew.FromMM(d)))
        if pad.GetNumber() != "SH":
            continue
        pad.Padstack().SetMode(pcbnew.PADSTACK.MODE_FRONT_INNER_BACK)
        for layer, d in ((pcbnew.F_Cu, SH_PAD[0]), (pcbnew.B_Cu, SH_PAD[1])):
            pad.SetSize(layer, pcbnew.VECTOR2I(pcbnew.FromMM(d), pcbnew.FromMM(d)))
        pad.SetSize(pcbnew.PADSTACK.INNER_LAYERS, pcbnew.VECTOR2I(pcbnew.FromMM(SH_PAD[0]), pcbnew.FromMM(SH_PAD[0])))
    for it in fp.GraphicalItems():
        if it.GetLayer() == pcbnew.F_SilkS and board_xy(it.GetBoundingBox().GetEnd())[1] < y0 - 4.6:
            it.SetLayer(pcbnew.F_Fab)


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
        fp.SetDNP(p["dnp"])                                  # パターンだけ残して実装しない部品
        if p["ref"] == "J2":
            use_vendor_model(fp)
        fp.SetPath(pcbnew.KIID_PATH("/" + str(gen_sch.uid("sym", p["ref"]))))
        x, y, rot = PLACE[p["ref"]]
        if p["ref"] == "J1":
            place_dsub(fp, x, y)
        else:
            fp.SetOrientationDegrees(rot)
            fp.SetPosition(xy(x, y))
        # 値はシルクに出さない (部品表に載る)。参照番号は小さめ
        fp.Value().SetVisible(False)
        if p["ref"].startswith("H"):
            fp.Reference().SetVisible(False)
        fp.Reference().SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.8), pcbnew.FromMM(0.8)))
        fp.Reference().SetTextThickness(pcbnew.FromMM(0.12))
        for pad in fp.Pads():
            net = pin_net.get((p["ref"], pad.GetNumber()))
            if net:
                pad.SetNet(nets[net])
        board.Add(fp)
        if p["ref"] in BOTTOM:                               # 裏返しは基板に入れてから
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    return nets


WARN_TEXT = ("FPC UP", 43.75, 3.4, 0.8, 90)      # (文字, x, y, 高さ, 角度)。J2 の右の端と L1 の間

# 裏のシルク (表は蓋と J1 のつばに隠れるので、基板の名前と注意書きは裏に書く)
BOARD_NAME = "LVDS adapter v1  2026-10"
BOARD_DESC = "DEBIX J10 -> RVT50HQLNWN00"
BOARD_URL = "github.com/ORyomei/debix-hat"
J1_WARNING = "DO NOT CONNECT TO VGA SOURCE"      # J1 は DE-15 だが VGA のピン配置ではない。パソコンなどの VGA の出力につながない

# JLCPCB の実装の位置決めの穴 (Economic では必須。注文で Tooling holes を "Added by Customer" にする)。
# JLCPCB の指定: メッキなしの 1.152 mm の丸穴、レジストは 0.148 mm 広げる、向かい合う角に 2〜3 個、配線から離す
TOOLING_HOLE = (1.152, 0.148)
TOOLING_HOLES = [(1.3, 6.0), (W - 1.3, 13.8)]


def add_tooling_holes(board):
    """位置決めの穴を、回路図に無い基板だけの部品 (TH1・TH2) として置く (部品表と座標のファイルには出さない)"""
    d = pcbnew.FromMM(TOOLING_HOLE[0])
    for i, (x, y) in enumerate(TOOLING_HOLES, 1):
        fp = pcbnew.FOOTPRINT(board)
        fp.SetReference(f"TH{i}")
        fp.SetValue("JLCPCB tooling hole")
        fp.Reference().SetVisible(False)
        fp.Value().SetVisible(False)
        fp.SetBoardOnly(True)
        fp.SetExcludedFromBOM(True)
        fp.SetExcludedFromPosFiles(True)
        pad = pcbnew.PAD(fp)
        pad.SetAttribute(pcbnew.PAD_ATTRIB_NPTH)
        pad.SetShape(pcbnew.F_Cu, pcbnew.PAD_SHAPE_CIRCLE)
        pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I(d, d))
        pad.SetDrillSize(pcbnew.VECTOR2I(d, d))
        pad.SetLocalSolderMaskMargin(pcbnew.FromMM(TOOLING_HOLE[1]))
        lset = pcbnew.LSET()
        for layer in (pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.F_Mask, pcbnew.B_Mask):
            lset.AddLayer(layer)
        pad.SetLayerSet(lset)
        fp.Add(pad)
        fp.SetPosition(xy(x, y))
        board.Add(fp)


def warning_mark(board, x, y, side=2.4, layer=pcbnew.B_SilkS):
    """三角の中に「!」の注意の印 (KiCad の線の文字には ⚠ が無いので線で描く)"""
    h = side * math.sqrt(3) / 2
    top, bl, br = (x, y - h * 2 / 3), (x - side / 2, y + h / 3), (x + side / 2, y + h / 3)
    silk_lines(board, [top, br, bl, top], layer, 0.15)
    text(board, "!", x, y + 0.05, 0.8, layer=layer, mirror=layer == pcbnew.B_SilkS)


def item_box(item):
    """シルクの線・文字の外接矩形。文字は実際の線の形で取る (GetBoundingBox は行間の余白を含んで大きい)"""
    bb = item.GetEffectiveTextShape().BBox() if hasattr(item, "GetEffectiveTextShape") else item.GetBoundingBox()
    (x0, y0), (x1, y1) = board_xy(bb.GetOrigin()), board_xy(bb.GetEnd())
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def silk_boxes(board):
    """表のシルクにある線と文字 (基板に直接描いたもの・各部品の外形の線) の外接矩形と、その持ち主"""
    out = []

    def add(item, owner):
        (x0, y0, x1, y1) = item_box(item)
        out.append(((x0, y0, x1, y1), owner))

    for d in board.GetDrawings():
        if d.GetLayer() == pcbnew.F_SilkS:
            add(d, None)
    for fp in board.GetFootprints():
        for it in fp.GraphicalItems():
            if it.GetLayer() == pcbnew.F_SilkS:
                add(it, fp.GetReference())
    return out


def place_refs(board):
    """参照番号を、パッド・シルクの線と文字・ほかの参照番号に重ならない位置 (部品の上下左右) に置く。
    重なりは実際の文字の形で調べる。置けない部品が出たら、それを先に置く順番でやり直す"""
    gap = 0.15
    pads = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if not pad.IsOnLayer(pcbnew.F_Cu):
                continue
            bb = pad.GetEffectiveShape(pcbnew.F_Cu).BBox()          # 表の形 (J1 の取り付けの穴は表と裏で大きさが違う)
            (x0, y0), (x1, y1) = board_xy(bb.GetOrigin()), board_xy(bb.GetEnd())
            pads.append((min(x0, x1) - gap, min(y0, y1) - gap, max(x0, x1) + gap, max(y0, y1) + gap))
    others = [b for b, owner in silk_boxes(board)]
    fps = [fp for fp in board.GetFootprints() if fp.Reference().IsVisible() and fp.GetLayer() == pcbnew.F_Cu]
    for fp in board.GetFootprints():
        if fp.Reference().IsVisible() and fp.GetLayer() == pcbnew.B_Cu:
            cy = fp.GetCourtyard(pcbnew.B_CrtYd).BBox()
            fp.Reference().SetTextAngleDegrees(0)
            fp.Reference().SetPosition(xy(board_xy(fp.GetPosition())[0], board_xy(cy.GetEnd())[1] + 0.7))

    def hits(box, rects):
        return any(not (box[2] < a or box[0] > c or box[3] < b or box[1] > d) for a, b, c, d in rects)

    def candidates(fp):
        bbs = [p.GetBoundingBox() for p in fp.Pads()]
        xs = [board_xy(b.GetOrigin())[0] for b in bbs] + [board_xy(b.GetEnd())[0] for b in bbs]
        ys = [board_xy(b.GetOrigin())[1] for b in bbs] + [board_xy(b.GetEnd())[1] for b in bbs]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        out = []
        for d in (0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.3, 1.7, 2.2):
            out += [(cx, y0 - d, 0), (cx, y1 + d, 0), (x0 - d, cy, 90), (x1 + d, cy, 90),
                    (x0 - d - 0.6, cy, 0), (x1 + d + 0.6, cy, 0),
                    (x0 - d - 0.6, y0, 0), (x1 + d + 0.6, y0, 0), (x0 - d - 0.6, y1, 0), (x1 + d + 0.6, y1, 0)]
        return out

    def attempt(order):
        placed, missing = [], []
        for fp in order:
            ref = fp.Reference()
            for (tx, ty, rot) in candidates(fp):
                ref.SetTextAngleDegrees(rot)
                ref.SetPosition(xy(tx, ty))
                a, b, c, d = item_box(ref)
                box = (a - 0.05, b - 0.05, c + 0.05, d + 0.05)
                inside = 0.4 < box[0] and box[2] < W - 0.4 and 0.4 < box[1] and box[3] < H - 0.4
                if inside and not hits(box, pads + placed + others):
                    placed.append(box)
                    break
            else:
                missing.append(fp)
        return missing

    def free_count(fp):
        """ほかの参照番号を考えずに置ける候補の数"""
        ref, n = fp.Reference(), 0
        for (tx, ty, rot) in candidates(fp):
            ref.SetTextAngleDegrees(rot)
            ref.SetPosition(xy(tx, ty))
            a, b, c, d = item_box(ref)
            box = (a - 0.05, b - 0.05, c + 0.05, d + 0.05)
            if 0.4 < box[0] and box[2] < W - 0.4 and 0.4 < box[1] and box[3] < H - 0.4 and not hits(box, pads + others):
                n += 1
        return n

    # 置ける候補の少ない部品から置く (候補の多い部品が、ほかに行き場の無い部品の場所を先に取らないように)
    fps.sort(key=free_count)
    # それでも置けなければ、置けなかった部品を先頭に回してやり直す
    first = []
    for _ in range(10):
        refs_first = [fp.GetReference() for fp in first]
        order = first + [fp for fp in fps if fp.GetReference() not in refs_first]
        missing = attempt(order)
        if not missing:
            return
        miss = [fp.GetReference() for fp in missing]
        first = missing + [fp for fp in first if fp.GetReference() not in miss]
    msg = f"参照番号を置く場所が無い: {[fp.GetReference() for fp in missing]}"
    if os.environ.get("LVDS_REFS_LENIENT"):
        print("警告:", msg)
        return
    raise RuntimeError(msg)


def draw_outline(board):
    r = CORNER

    def add(shape):
        shape.SetLayer(pcbnew.Edge_Cuts)
        shape.SetWidth(pcbnew.FromMM(0.1))
        board.Add(shape)

    for a, b in (((r, 0), (W - r, 0)), ((W, r), (W, H - r)), ((W - r, H), (r, H)), ((0, H - r), (0, r))):
        seg = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        seg.SetStart(xy(*a))
        seg.SetEnd(xy(*b))
        add(seg)
    k = r * (1 - 0.7071068)
    for s, m, e in (((W - r, 0), (W - k, k), (W, r)), ((W, H - r), (W - k, H - k), (W - r, H)),
                    ((r, H), (k, H - k), (0, H - r)), ((0, r), (k, k), (r, 0))):
        arc = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_ARC)
        arc.SetArcGeometry(xy(*s), xy(*m), xy(*e))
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


def silk_lines(board, pts, layer=pcbnew.F_SilkS, width=0.12):
    for a, b in zip(pts, pts[1:]):
        s = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(xy(*a))
        s.SetEnd(xy(*b))
        s.SetLayer(layer)
        s.SetWidth(pcbnew.FromMM(width))
        board.Add(s)


# ---------------------------------------------------------------- 配線

def track(board, net, pts, width, layer=pcbnew.F_Cu, locked=True):
    for a, b in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(xy(*a))
        t.SetEnd(xy(*b))
        t.SetWidth(pcbnew.FromMM(width))
        t.SetLayer(layer)
        t.SetNet(net)
        t.SetLocked(locked)
        board.Add(t)


def via(board, net, x, y, size=VIA, locked=True):
    v = pcbnew.PCB_VIA(board)
    v.SetViaType(pcbnew.VIATYPE_THROUGH)
    v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetPosition(xy(x, y))
    v.SetWidth(pcbnew.F_Cu, pcbnew.FromMM(size[0]))
    v.SetDrill(pcbnew.FromMM(size[1]))
    v.SetNet(net)
    v.SetLocked(locked)
    board.Add(v)


def net_map(board):
    """ネット名 → NETINFO_ITEM (回路図のローカルラベル由来の "/" は付けても外しても引ける)"""
    out = {}
    for name, ni in board.GetNetsByName().items():
        out[str(name)] = ni
        out[str(name).lstrip("/")] = ni
    return out


def pad_xy(board, ref, num):
    fp = board.FindFootprintByReference(ref)
    return [board_xy(p.GetPosition()) for p in fp.Pads() if p.GetNumber() == num]


def route_lvds(board, nets):
    """5 対を FPC から J1 へ。直下 → 45° で J1 の側の位置へ → J1 へ。対の 2 本は J1 の斜めの隣どうし
    (+ は J2 の側の段、− は次の段で、+ の 1.145 mm 左)。+ の線はパッドへ真上から入る。
    − の線は、+ の段のパッドの間 (ちょうど − のパッドの真上) を縦に抜けて入る"""
    fpc_bottom = None
    y_turn = PAD_Y + 2.7                         # 45° に曲がり始める高さ (左右の制御線と GND のビアより下)
    for n_net, p_net in design.PAIRS:
        ends = {}
        for net in (n_net, p_net):
            (jr,), (hr,) = [[r for r in design.nets()[net] if r[0] == ref] for ref in ("J2", "J1")]
            ends[net] = (pad_xy(board, "J2", jr[1])[0], pad_xy(board, "J1", hr[1])[0])
        (fp_, hp), (fn, hn) = ends[p_net], ends[n_net]
        if not (hp[1] < hn[1] and abs(hp[0] - hn[0] - 1.145) < 0.01 and fn[0] < fp_[0]):
            raise RuntimeError(f"{p_net}: J1 の + と − の位置が想定と違う")
        fpc_bottom = fp_[1] + 0.55
        for (f, h), y_end in (((fp_, hp), hp[1] - 0.8 - 0.2),           # + はパッドの上の端まで
                              ((fn, hn), hp[1] - 0.8 - 0.4)):           # − は + の段のパッドより上で曲がり終える
            dx = h[0] - f[0]
            if y_turn + abs(dx) > y_end:
                raise RuntimeError(f"J1 と FPC の横のずれ ({dx:.2f} mm) が、間の高さに収まらない")
            net = p_net if f is fp_ else n_net
            track(board, nets[net], [f, (f[0], y_turn), (h[0], y_turn + abs(dx)), h], LVDS_W)
    return fpc_bottom


def route_boost(board, nets):
    """昇圧のスイッチノード (表だけで短く): U2 の SW (左上) から左へ出て、真上の L1 の 2 番へ。
    D1 の A (U2 の左下) はその曲がり角へ斜めに"""
    (a,), (l2,), (sw,) = pad_xy(board, "D1", "2"), pad_xy(board, "L1", "2"), pad_xy(board, "U2", "1")
    n = (l2[0], sw[1])
    track(board, nets["BL_SW"], [sw, n, l2], 0.4)
    track(board, nets["BL_SW"], [a, n], 0.4)
    # U2 の GND (左の列の中) は、右の VIN と CTRL の間を抜けて入力のコンデンサ C8 (22 µF) の GND へ直接つなぐ
    # (スイッチの電流の帰り道。U2 の GND の横にはビアを打つ場所が無い)
    (g,), (c,) = pad_xy(board, "U2", "2"), pad_xy(board, "C8", "2")
    track(board, nets["GND"], [g, (c[0] - 0.6, g[1]), c], 0.3)


def route_5v(board, nets):
    """J1 の 5 V (11 番、いちばん下の段の左端) を裏で配る。表では LVDS・制御線と交差するため。
    基板の下の端に沿って (J1 の取り付けの穴の裏のナットより下)、右はバックライトの電源 (JP1) へ、
    左は取り付けの穴の外から斜めに、LDO の入力 (C1) の下のビアへ"""
    (p,), (jp,), (c1,) = pad_xy(board, "J1", "11"), pad_xy(board, "JP1", "1"), pad_xy(board, "C1", "1")
    y = H - 1.3
    c = 1.0                                   # 角は 45° に削る
    track(board, nets["+5V"], [p, (p[0], y - c)], 0.5, pcbnew.B_Cu)
    v_r = (jp[0], jp[1] + 1.8)
    track(board, nets["+5V"], [(p[0], y - c), (p[0] + c, y), (v_r[0] - c, y), (v_r[0], y - c), v_r], 0.5, pcbnew.B_Cu)
    via(board, nets["+5V"], *v_r)
    track(board, nets["+5V"], [v_r, jp], 0.4)
    x_l = DSUB_X0 - 8.185 - 7.6 / 2 - 0.2 - 0.3           # 左の取り付けの穴の外 (裏のパッドより十分外)
    v_l = (c1[0] - 0.45, c1[1] + 1.25)                   # C1 の左下 (D2 の VDD のパッドから離す)
    track(board, nets["+5V"], [(p[0], y - c), (p[0] - c, y), (x_l + c, y), (x_l, y - c),
                               (x_l, v_l[1] + (x_l - v_l[0])), v_l], 0.4, pcbnew.B_Cu)
    via(board, nets["+5V"], *v_l)
    track(board, nets["+5V"], [v_l, (v_l[0], c1[1])], 0.4)


def route_led_n(board, nets):
    """LED− (VLED_N) を J2 から C13 へ。J2 では LED+ の左にあるので、右へ曲げると LED+ (と D1・C11・C12) の
    下を通ることになる。J2 の 2 本のパッドを合わせて真下へ、J1 のピンと右の取り付けの穴 (ナットの範囲) の
    間を下り、穴の下を右へ C13 の LED− 側へ (自動配線ではナットの範囲を避けた道を見つけられない)"""
    pads = [pad_xy(board, "J2", str(design.fpc_pad(p)))[0] for p in (31, 32)]
    (c13,) = pad_xy(board, "C13", "2")
    (sh,) = [q for q in pad_xy(board, "J1", "SH") if q[0] > CX]
    x = sum(q[0] for q in pads) / 2
    y_join = pads[0][1] + 1.35
    for q in pads:
        track(board, nets["VLED_N"], [q, (q[0], y_join - abs(q[0] - x)), (x, y_join)], 0.2)
    y_down = c13[1] - 1.0
    if x + 0.1 + CLEAR > sh[0] - SH_NUT_R / math.cos(math.pi / 8) or y_down < sh[1] + SH_NUT_R + 0.1 + CLEAR:
        raise RuntimeError("LED− の通り道が取り付けの穴のナットの範囲にかかる")
    track(board, nets["VLED_N"], [(x, y_join), (x, y_down), (x + 1.0, c13[1]), c13], 0.2)


def stitch_fpc_gnd(board, nets, fpc_bottom):
    """パネルの GND のパッドごとに、真下へ短い線とビア"""
    for ref, num in design.nets()["GND"]:
        if ref != "J2" or num == "MP":
            continue
        (x, y), = pad_xy(board, ref, num)
        vy = fpc_bottom + 0.15 + VIA_SMALL[0] / 2 + 0.1
        track(board, nets["GND"], [(x, y), (x, vy)], 0.2)
        via(board, nets["GND"], x, vy, VIA_SMALL)
    for (x, y) in pad_xy(board, "J2", "MP"):
        via(board, nets["GND"], x, y + 1.3)
        track(board, nets["GND"], [(x, y), (x, y + 1.3)], 0.5)


# GND のビアを打つ向きの優先 (度、0 = 右、90 = 下)。C8 と C10 の間は BLVCC の通り道なので、ビアは下へ
DOGBONE_FIRST = {"C8.2": [90, 135], "C10.2": [90, 45]}
NO_DOGBONE = {"U2.2"}                  # 線で C8 の GND (ビアあり) につないである


def gnd_dogbones(board, nets):
    """GND の表面実装パッド (J2 以外) ごとに、近くの空いた場所へビアを打って短い線でつなぐ"""
    r = VIA[0] / 2
    obstacles = []                                    # (矩形 x0, y0, x1, y1, ネット)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            bb = pad.GetBoundingBox()
            (x0, y0), (x1, y1) = board_xy(bb.GetOrigin()), board_xy(bb.GetEnd())
            obstacles.append((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), pad.GetNetname()))
    segs = [(board_xy(t.GetStart()), board_xy(t.GetEnd()), pcbnew.ToMM(t.GetWidth()), t.GetNetname())
            for t in board.GetTracks() if t.GetClass() == "PCB_TRACK"]
    vias = [board_xy(t.GetPosition()) for t in board.GetTracks() if t.GetClass() == "PCB_VIA"]

    def rect_dist(px, py, x0, y0, x1, y1):
        dx = max(x0 - px, 0, px - x1)
        dy = max(y0 - py, 0, py - y1)
        return math.hypot(dx, dy)

    def seg_dist(px, py, a, b):
        (ax, ay), (bx, by) = a, b
        L = (bx - ax) ** 2 + (by - ay) ** 2
        t = 0 if L == 0 else max(0, min(1, ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / L))
        return math.hypot(px - ax - t * (bx - ax), py - ay - t * (by - ay))

    def free(x, y, own):
        if not (0.8 < x < W - 0.8 and 0.8 < y < H - 0.8):
            return False
        for x0, y0, x1, y1, net in obstacles:
            if (x0, y0, x1, y1) == own:
                continue
            if rect_dist(x, y, x0, y0, x1, y1) < r + (0.05 if net == "GND" else 0.25):
                return False
        for a, b, w, net in segs:
            if seg_dist(x, y, a, b) < r + w / 2 + (0.05 if net == "GND" else 0.2):
                return False
        return all(math.hypot(x - vx, y - vy) >= VIA[0] + 0.3 for vx, vy in vias)

    def path_free(a, b, own):
        for k in range(1, 9):
            px = a[0] + (b[0] - a[0]) * k / 9
            py = a[1] + (b[1] - a[1]) * k / 9
            for x0, y0, x1, y1, net in obstacles:
                if (x0, y0, x1, y1) != own and net != "GND" and rect_dist(px, py, x0, y0, x1, y1) < 0.15 + 0.15:
                    return False
        return True

    added, missed = 0, []
    for fp in board.GetFootprints():
        if fp.GetReference() == "J2":
            continue
        for pad in fp.Pads():
            if pad.GetNetname() != "GND" or pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD:
                continue
            if f"{fp.GetReference()}.{pad.GetNumber()}" in NO_DOGBONE:
                continue
            cx, cy = board_xy(pad.GetPosition())
            bb = pad.GetBoundingBox()
            (x0, y0), (x1, y1) = board_xy(bb.GetOrigin()), board_xy(bb.GetEnd())
            own = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            hw, hh = (own[2] - own[0]) / 2, (own[3] - own[1]) / 2
            best = None
            for d in (0.35, 0.6, 0.9, 1.3):
                key = f"{fp.GetReference()}.{pad.GetNumber()}"
                for ang in DOGBONE_FIRST.get(key, []) + [a for a in range(0, 360, 45) if a not in DOGBONE_FIRST.get(key, [])]:
                    ux, uy = math.cos(math.radians(ang)), math.sin(math.radians(ang))
                    x = cx + ux * (hw + r + d)
                    y = cy + uy * (hh + r + d)
                    if free(x, y, own) and path_free((cx, cy), (x, y), own):
                        best = (x, y)
                        break
                if best:
                    break
            if not best:
                missed.append(f"{fp.GetReference()}.{pad.GetNumber()}")
                continue
            track(board, nets["GND"], [(cx, cy), best], 0.3)
            via(board, nets["GND"], *best)
            vias.append(best)
            added += 1
    return added, missed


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
    z.SetLayer(layer)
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


def stitch_vias(board, nets, pitch=4.0):
    """表と裏の GND ベタの両方に、ビアがゆとりを持って収まる格子点にだけビアを打つ。
    ベタは他のネットから間隔を取って塗られているので、その内側なら他の銅とぶつからない"""
    zones = [z for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetname() == "GND"]
    r = VIA[0] / 2 + 0.25
    count = 0
    # 既にあるビア (自動配線が打ったものを含む) と穴どうしの間隔を取る
    vias = [board_xy(t.GetPosition()) for t in board.GetTracks() if t.GetClass() == "PCB_VIA"]
    holes = vias + [board_xy(p.GetPosition()) for fp in board.GetFootprints() for p in fp.Pads()
                    if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)]
    y = 1.5
    while y < H - 1.0:
        x = 1.5
        while x < W - 1.0:
            ok = True
            for z in zones:
                layer = z.GetLayer()
                pts = [(x, y)] + [(x + r * math.cos(k * math.pi / 4), y + r * math.sin(k * math.pi / 4)) for k in range(8)]
                if not all(z.HitTestFilledArea(layer, xy(*q), 0) for q in pts):
                    ok = False
                    break
            if ok and any(math.hypot(x - hx, y - hy) < VIA[0] + 0.5 for hx, hy in holes):
                ok = False
            if ok:
                via(board, nets["GND"], x, y)
                holes.append((x, y))
                count += 1
            x += pitch
        y += pitch
    return count


# ---------------------------------------------------------------- 自動配線

def block_end(text, start):
    depth = 0
    i = start
    while i < len(text):
        c = text[i]
        if c == '"':
            i = text.index('"', i + 1)
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return i


def disable_analytics():
    FR_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    s = json.loads(FR_SETTINGS.read_text()) if FR_SETTINGS.exists() else {}
    s.setdefault("usage_and_diagnostic_data", {})["disable_analytics"] = True
    s.setdefault("profile", {}).update({"allow_telemetry": False, "allow_contact": False})
    FR_SETTINGS.write_text(json.dumps(s, indent=2))


# 自動配線の重み: ビアを高くし (裏へ乗り換えるより表で回る)、層ごとの得意な向きの差をなくし
# (逆向きの重み 2.5 のままだと、向きを合わせるために裏へ乗り換えて遠回りする)、配線後の最適化を回す
ROUTER_OPTS = os.environ.get("LVDS_ROUTER_OPTS", " ".join([
    "--router.scoring.via_costs=400",
    "--router.scoring.default_undesired_direction_trace_cost=1.0",
    "--router.optimizer.max_passes=20",
])).split()


def chamfer_corners(board, sizes=(0.8, 0.5, 0.3, 0.2, 0.15), clearance=0.2):
    """直角の角を 45° に削る。2 本の同じ幅の線だけがつながり、パッドとビアの外にある角が対象。
    削った斜めの線がほかのネットの銅に clearance より近づくなら、削る量を減らし、それでも無理なら残す"""
    mm = pcbnew.FromMM
    tracks = [t for t in board.GetTracks() if t.GetClass() == "PCB_TRACK"]
    vias = [t for t in board.GetTracks() if t.GetClass() == "PCB_VIA"]
    pads = [p for fp in board.GetFootprints() for p in fp.Pads()]
    ends = {}
    for t in tracks:
        for pt in (t.GetStart(), t.GetEnd()):
            ends.setdefault((t.GetNetCode(), t.GetLayer(), pt.x, pt.y), []).append(t)
    done = kept = 0
    for (net, layer, x, y), ts in ends.items():
        if len(ts) != 2 or ts[0].GetWidth() != ts[1].GetWidth():
            continue
        corner = pcbnew.VECTOR2I(x, y)
        if any(p.HitTest(corner) for p in pads) or any(v.HitTest(corner) for v in vias):
            continue
        legs = []
        for t in ts:
            far = t.GetEnd() if (t.GetStart().x, t.GetStart().y) == (x, y) else t.GetStart()
            dx, dy = far.x - x, far.y - y
            legs.append((t, far, dx, dy, math.hypot(dx, dy)))
        (t1, f1, dx1, dy1, l1), (t2, f2, dx2, dy2, l2) = legs
        if l1 == 0 or l2 == 0 or abs(dx1 * dx2 + dy1 * dy2) > 0.1 * l1 * l2:    # 直角 (±6°) だけ
            continue
        for c in sizes:
            ci = mm(c)
            if ci > 0.5 * min(l1, l2):
                continue
            a = pcbnew.VECTOR2I(int(x + dx1 / l1 * ci), int(y + dy1 / l1 * ci))
            b = pcbnew.VECTOR2I(int(x + dx2 / l2 * ci), int(y + dy2 / l2 * ci))
            d = pcbnew.PCB_TRACK(board)
            d.SetStart(a)
            d.SetEnd(b)
            d.SetWidth(t1.GetWidth())
            d.SetLayer(layer)
            d.SetNetCode(net)
            shape, gap = d.GetEffectiveShape(), mm(clearance)
            others = [o.GetEffectiveShape() for o in tracks + vias if o.GetNetCode() != net and o.IsOnLayer(layer)]
            others += [p.GetEffectiveShape(layer) for p in pads if p.GetNetCode() != net and p.IsOnLayer(layer)]
            if any(shape.Collide(o, gap) for o in others):
                continue
            for t, far in ((t1, a), (t2, b)):
                if (t.GetStart().x, t.GetStart().y) == (x, y):
                    t.SetStart(far)
                else:
                    t.SetEnd(far)
            board.Add(d)
            tracks.append(d)
            done += 1
            break
        else:
            kept += 1
    return done, kept


def remove_overlapped(board):
    """同じネット・層・幅の別の線にすっかり重なっている線 (自動配線が残す切れ端) を消す"""
    tracks = [t for t in board.GetTracks() if t.GetClass() == "PCB_TRACK"]

    def on(seg, p, tol=1000):                         # p が seg の上にあるか (内部単位 1 µm の誤差まで)
        a, b = seg.GetStart(), seg.GetEnd()
        dx, dy = b.x - a.x, b.y - a.y
        L2 = dx * dx + dy * dy
        if L2 == 0:
            return False
        t = ((p.x - a.x) * dx + (p.y - a.y) * dy) / L2
        if t < -1e-9 or t > 1 + 1e-9:
            return False
        return math.hypot(a.x + t * dx - p.x, a.y + t * dy - p.y) <= tol

    gone = set()
    for t in tracks:
        for o in tracks:
            if o is t or id(o) in gone or t.GetNetCode() != o.GetNetCode() or t.GetLayer() != o.GetLayer() \
                    or t.GetWidth() > o.GetWidth():
                continue
            if on(o, t.GetStart()) and on(o, t.GetEnd()) and o.GetLength() > t.GetLength():
                gone.add(id(t))
                board.Remove(t)
                break


def power_class(t):
    """DSN の電源のネットを、幅 0.4 mm のクラスに移す。KiCad の DSN の書き出しは、パターンで割り当てた
    ネットクラスを使わず、全部のネットを kicad_default に入れるため"""
    m = re.search(r"\(class kicad_default(?=[\s)])", t)
    start = m.start()
    end = block_end(t, start)
    block = t[start:end]
    head = block.index("(circuit")
    names = block[len("(class kicad_default"):head].split()
    keep = [n for n in names if n not in POWER_NETS]
    moved = [n for n in names if n in POWER_NETS]
    if len(moved) != len(POWER_NETS):
        raise RuntimeError(f"DSN に電源のネットが見つからない: {sorted(set(POWER_NETS) - set(moved))}")
    rest = block[head:]
    default = "(class kicad_default " + " ".join(keep) + "\n      " + rest
    power = "(class Power " + " ".join(moved) + "\n      " + re.sub(r"\(width \d+\)", "(width 400)", rest)
    # 電源のネットクラスの間隔 (0.2 mm) も渡す (自動配線の間隔はどれも KiCad の値より 0.02 mm 広げる)
    power = re.sub(r"\(clearance \d+\)", "(clearance 220)", power)
    return t[:start] + default + "\n    " + power + t[end:]


def autoroute(board, work, passes=60):
    dsn, ses = work / f"{NAME}.dsn", work / f"{NAME}.ses"
    for f in (dsn, ses):
        f.unlink(missing_ok=True)
    if pcbnew.ExportSpecctraDSN(board, str(dsn)) is False:
        raise RuntimeError("DSN の書き出しに失敗")
    c = round(CLEAR * 1000)
    dsn.write_text(power_class(dsn.read_text().replace(f"(clearance {c})", f"(clearance {c + 20})")))
    disable_analytics()
    done = subprocess.run([str(FREEROUTING), "-de", str(dsn), "-do", str(ses), "--gui.enabled=false",
                           f"--router.autorouter.max_passes={passes}", "--router.automatic_neckdown=false",
                           *ROUTER_OPTS],
                          capture_output=True, text=True, timeout=1800)
    if not ses.exists():
        raise RuntimeError(f"Freerouting の結果が無い:\n{done.stdout[-1500:]}\n{done.stderr[-1500:]}")
    t = ses.read_text()
    m = re.search(r"\(placement(?=[\s)])", t)
    if m:
        t = t[:m.start()] + t[block_end(t, m.start()):]
        ses.write_text(t)
    if pcbnew.ImportSpecctraSES(board, str(ses)) is False:
        raise RuntimeError("SES の取り込みに失敗")
    for t in list(board.GetTracks()):
        if t.GetClass() == "PCB_TRACK" and pcbnew.ToMM(t.GetLength()) < 0.01:
            board.Remove(t)
    remove_overlapped(board)


# ---------------------------------------------------------------- 本体

def main():
    route = "--no-route" not in sys.argv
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
    add_tooling_holes(board)
    fpc_bottom = route_lvds(board, nets)
    stitch_fpc_gnd(board, nets, fpc_bottom)
    # LVDS の真下 (FPC から J1 まで) の裏面には線を通さない
    x0, x1, y1 = DSUB_X0 - 1.145 - 1.0, DSUB_X0 + 9.16 + 1.0, DSUB_Y1 + 1.98 + 1.0
    keepout(board, [(x0, PAD_Y + 0.7), (x1, PAD_Y + 0.7), (x1, y1), (x0, y1)], "LVDS return path", [pcbnew.B_Cu])
    # J1 の取り付けの穴のまわり (表): コネクタのナットが当たるので、ほかのネットの線とビアを通さない
    for (hx, hy) in pad_xy(board, "J1", "SH"):
        r = SH_NUT_R / math.cos(math.pi / 8)
        keepout(board, [(hx + r * math.cos((k + 0.5) * math.pi / 4), hy + r * math.sin((k + 0.5) * math.pi / 4))
                        for k in range(8)], "J1 nut", [pcbnew.F_Cu], vias=True)
    route_boost(board, nets)
    route_5v(board, nets)
    route_led_n(board, nets)
    n_dog, missed = gnd_dogbones(board, nets)
    print(f"GND dogbones: {n_dog}" + (f", missed {missed}" if missed else ""))
    # シルク (線と文字を先に描き、参照番号はそれを避けて置く)
    text(board, BOARD_NAME, W / 2, 2.3, 1.0, layer=pcbnew.B_SilkS, mirror=True)
    text(board, BOARD_DESC, W / 2, 3.9, 0.8, layer=pcbnew.B_SilkS, mirror=True)
    text(board, BOARD_URL, W / 2, H - 1.1, 0.8, layer=pcbnew.B_SilkS, mirror=True)
    # J1 の注意書き: 裏の J1 のピンの上 (FPC の GND のビアの列と 1〜5 番の段の間)。裏から見て文字の左に印が来るよう、
    # 印は (表から見た座標で) 文字の右に置く
    wx = DSUB_X0 + 4.0075
    text(board, J1_WARNING, wx, DSUB_Y1 - 2.35, 1.0, layer=pcbnew.B_SilkS, mirror=True)
    w = [d for d in board.GetDrawings() if d.GetClass() == "PCB_TEXT" and d.GetText() == J1_WARNING][0]
    warning_mark(board, item_box(w)[2] + 1.7, DSUB_Y1 - 2.35)
    # J2 は上側接点だけ。FPC を裏返して差すと接触しない (壊れはしないが映らない)
    t, wx, wy, wh, wr = WARN_TEXT
    text(board, t, wx, wy, wh, rot=wr)
    # パネルの 1 番と 40 番の側 (パッドの列の両端の下。J2 のシルクの 1 番の印は足跡のパッド 1 = パネルの 40 番)
    text(board, "1", CX - 9.75 - 0.95, PAD_Y + 0.8, 0.8)
    text(board, "40", CX + 9.75 + 1.85, PAD_Y + 0.8, 0.8)
    place_refs(board)
    pcbnew.SaveBoard(str(PCB), board)
    if route:
        # Freerouting は基板の端との間隔 (0.3 mm) を見ないので、端に沿った帯を配線とビアの禁止にする
        e = 0.3
        for i, band in enumerate(([(0, 0), (W, 0), (W, e), (0, e)], [(0, H - e), (W, H - e), (W, H), (0, H)],
                                  [(0, 0), (e, 0), (e, H), (0, H)], [(W - e, 0), (W, 0), (W, H), (W - e, H)])):
            keepout(board, band, f"edge {i}", [pcbnew.F_Cu, pcbnew.B_Cu], vias=True)
        work = Path(os.environ.get("LVDS_WORK", "/tmp")) / "lvds-adapter-route"
        work.mkdir(parents=True, exist_ok=True)
        full = [(0.3, 0.3), (W - 0.3, 0.3), (W - 0.3, H - 0.3), (0.3, H - 0.3)]
        add_zone(board, nets["GND"], pcbnew.B_Cu, full, "GND bottom")
        autoroute(board, work)
        n_ch, n_kept = chamfer_corners(board)
        print(f"直角の角を 45° に: {n_ch}" + (f"、削れずに残した角: {n_kept}" if n_kept else ""))
        # FPC の 0.5 mm 間隔のパッドの間に、細いベタの切れ端を作らない (Freerouting は配線禁止と
        # 読むので、自動配線のあとに置く)
        keepout(board, [(CX - 10.6, PAD_Y - 1.6), (CX + 10.6, PAD_Y - 1.6), (CX + 10.6, PAD_Y + 0.5),
                        (CX - 10.6, PAD_Y + 0.5)],
                "no pour between FPC pads", [pcbnew.F_Cu], fills=True, tracks=False)
        add_zone(board, nets["GND"], pcbnew.F_Cu, full, "GND top")
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        n = stitch_vias(board, nets)
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        print(f"GND stitching vias: {n}")
        pcbnew.SaveBoard(str(PCB), board)
    write_project()
    print("wrote", PCB.name, "(routed)" if route else "(placement + LVDS only)")


if __name__ == "__main__":
    main()
