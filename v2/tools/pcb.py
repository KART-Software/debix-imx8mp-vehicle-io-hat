"""基板 (.kicad_pcb) を毎回白紙から組み立てる。

    b = Board()                       # 回路図のネットリストから全フットプリントを読み込む (基板の外に並べる)
    b.place("U501", 15.4, 33.3)       # 基板座標 [mm]、回転 [度、反時計回り]、面 "F" / "B"
    b.place_pad("J901.1", 60.9, 45.5, 270)
    b.save()

基板座標は「部品面から見て左下が原点、X が右、Y が上」。KiCad の座標では左上の角が (ORIGIN_X, ORIGIN_Y)。
消してから作り直す処理は持たない (KiCad の Python API は Remove のあとに壊れることがある)。
"""
import json
import math
import uuid
from pathlib import Path

import pcbnew

import sch_netlist

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "v2" / "debix"
NAME = "debix-hat-v2"
WIDTH, HEIGHT, CORNER = 65.0, 56.0, 3.0
ORIGIN_X, ORIGIN_Y = 100.0, 50.0
HOLES = [(3.5, 3.5), (3.5, 52.5), (61.5, 3.5), (61.5, 52.5)]
STOCK_FP = Path("/usr/share/kicad/footprints")
LAYERS = {"F": pcbnew.F_Cu, "G": pcbnew.In1_Cu, "I": pcbnew.In2_Cu, "B": pcbnew.B_Cu}     # G = GND の面、I = 内層 2

# 設計ルール (.kicad_pro に書く)。値の理由は docs/spec.md 4.4 節・4.5 節
RULES = {
    "min_clearance": 0.15, "min_track_width": 0.1, "min_via_diameter": 0.5, "min_through_hole_diameter": 0.2,
    "min_via_annular_width": 0.1, "min_copper_edge_clearance": 0.3, "min_hole_clearance": 0.25, "min_hole_to_hole": 0.25,
    "min_resolved_spokes": 1, "min_connection": 0.0, "min_silk_clearance": 0.0,
}
NET_CLASSES = [
    {"name": "Default", "clearance": 0.15, "track_width": 0.15, "via_diameter": 0.5, "via_drill": 0.25, "patterns": []},
    {"name": "Power", "clearance": 0.15, "track_width": 0.3, "via_diameter": 0.6, "via_drill": 0.3,
     "patterns": ["+12V", "+5V", "+3V3", "*VIN_12V", "*VIN_FUSED", "*BUCK_VIN", "*BUCK_SW", "*+5V_SENS", "*+3V3_EXT", "*VBUS*"]},
    {"name": "RF", "clearance": 0.3, "track_width": 0.35, "via_diameter": 0.6, "via_drill": 0.3, "patterns": ["*/RF"]},
]
# 挿入部品のパッドの (径, 穴) を、フットプリントの値から変えるときの表。今は空 (JST PUD は標準の 1.2 / 0.75 mm のまま)。
# 2026-11-29 までは、メインコネクタ (Harwin Gecko、1.25 mm ピッチ) のパッドを 0.84 / 0.54 mm にしていた
# (標準の 0.95 mm では、外側の列の線が内側の列のピンのあいだを抜けられなかった)
PAD_OVERRIDES = {}

# 3D データの差し替え (フットプリント名 → (ファイル, ずらす量 [mm]))。KiCad の標準ライブラリに 3D データが無い部品が対象。
# lib/3d/*.wrl は外形だけ合わせた簡易形状 (gen_models.py が作る)。ほかは標準ライブラリにある同じ外形のパッケージで代用している。
# メーカーの STEP を入れたら、ここの行をそのファイルに替える。図と高さの見当のためのもので、基板の製造データには関係しない
KICAD_3D = "${KICAD10_3DMODEL_DIR}"
LIB_3D = "${KIPRJMOD}/../lib/3d"       # save() が基板の場所からの相対パスに直す
MODELS = {
    "hat:ublox_ZED-X20P": (f"{LIB_3D}/ublox_ZED.wrl", (0, 0, 0)),
    "hat:Texas_RJR0014A_VQFN-HR-14_4.0x3.5mm": (f"{LIB_3D}/Texas_RJR0014A_VQFN-HR-14_4.0x3.5mm.wrl", (0, 0, 0)),
    "Package_DFN_QFN:DFN-14-1EP_3x4.5mm_P0.65mm_EP1.65x4.25mm": (f"{LIB_3D}/DFN-14_3x4.5mm.wrl", (0, 0, 0)),
    "Fuse:Fuse_Littelfuse-NANO2-451_453": (f"{LIB_3D}/Fuse_Littelfuse_NANO2.wrl", (0, 0, 0)),
    "hat:MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm_Recommended": (f"{LIB_3D}/MicroCrystal_C7.wrl", (0, 0, 0)),
    "hat:USB_C_Receptacle_GCT_USB4145-03-xxxx-C_16P_TopMnt_Vertical": (f"{LIB_3D}/USB_C_GCT_USB4145_Vertical.wrl", (0, 0, 0)),
    "hat:JST_PUD_B40B-PUDSS_2x20_P2.00mm_Vertical_Tight": (f"{LIB_3D}/JST_PUD_B40B-PUDSS.wrl", (0, 0, 0)),
    "Connector_JST:JST_XA_B02B-XASK-1_1x02_P2.50mm_Vertical": (f"{LIB_3D}/JST_XA_B02B-XASK-1.wrl", (0, 0, 0)),
    "Connector_JST:JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical": (f"{LIB_3D}/JST_GH_BM04B-GHS-TBT.wrl", (0, 0, 0)),
    # 標準ライブラリの同じ外形のパッケージ
    "Package_DFN_QFN:WCH_QFN-16-1EP_3x3mm_P0.5mm_EP1.8x1.8mm":
        (f"{KICAD_3D}/Package_DFN_QFN.3dshapes/QFN-16-1EP_3x3mm_P0.5mm_EP1.7x1.7mm.step", (0, 0, 0)),      # CH334P
    "Package_DFN_QFN:Texas_DRB0008A": (f"{KICAD_3D}/Package_DFN_QFN.3dshapes/DFN-8-1EP_3x3mm_P0.65mm_EP1.5x2.25mm.step", (0, 0, 0)),
    "Package_SO:HTSSOP-38-1EP_4.4x9.7mm_P0.5mm_EP2.74x4.75mm_ThermalVias":
        (f"{KICAD_3D}/Package_SO.3dshapes/TSSOP-38_4.4x9.7mm_P0.5mm.step", (0, 0, 0)),
    "Package_TO_SOT_SMD:Texas_DDF0008A_SOT-8_1.6x2.9mm_P0.65mm": (f"{KICAD_3D}/Package_TO_SOT_SMD.3dshapes/TSOT-23-8.step", (0, 0, 0)),
    "Oscillator:Oscillator_SMD_SiT_PQFN-4Pin_3.2x2.5mm": (f"{KICAD_3D}/Crystal.3dshapes/Crystal_SMD_3225-4Pin_3.2x2.5mm.step", (0, 0, 0)),
    # 電池: 標準ライブラリの MS621F (同じ直径 6.8 mm、タブ付き)。フットプリントの原点が違うので 3.75 mm ずらす
    "hat:Battery_Seiko_MS621T-FL11E_HandSolder": (f"{KICAD_3D}/Battery.3dshapes/BatteryHolder_Seiko_MS621F.step", (3.75, 0, 0)),
}
DRU = """(version 1)
# RF の線と同じ層の GND ベタを離す (近いとコプレーナ線路になってインピーダンスが下がる)
(rule rf_pour
  (condition "A.NetClass == 'RF' && B.Type == 'Zone'")
  (constraint clearance (min 0.5mm)))
"""
# 層構成: JLCPCB JLC04161H-7628 (1.6 mm、外層 35 µm、内層 17.5 µm)
ID_SPACE = uuid.UUID("6a1f0c52-7d3e-4b8a-9c41-2f5e8d7b3a10")     # UUID を名前から作るときの名前空間
STACKUP = {"prepreg": (0.2104, 4.4), "core": (1.065, 4.6)}


def mm(v):
    return pcbnew.FromMM(float(v))


def to_kicad(x, y):
    return pcbnew.VECTOR2I(mm(ORIGIN_X + x), mm(ORIGIN_Y + HEIGHT - y))


def to_board(pos):
    return (round(pcbnew.ToMM(pos.x) - ORIGIN_X, 4), round(ORIGIN_Y + HEIGHT - pcbnew.ToMM(pos.y), 4))


def load_footprint(fpid):
    nick, name = fpid.split(":")
    directory = ROOT / "lib" / "hat.pretty" if nick == "hat" else STOCK_FP / f"{nick}.pretty"
    fp = pcbnew.FootprintLoad(str(directory), name)
    if fp is None:
        raise RuntimeError(f"フットプリント {fpid} が無い")
    fp.SetFPID(pcbnew.LIB_ID(nick, name))
    return fp


class Board:
    def __init__(self, schematic=OUT / f"{NAME}.kicad_sch"):
        self.parts, self.pad_net = sch_netlist.read(schematic)
        self.board = pcbnew.BOARD()
        self.board.SetCopperLayerCount(4)
        self.board.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)
        self.nets = {}
        self.fps = {}
        self.placed = {}
        for name in sorted(set(self.pad_net.values())):
            net = pcbnew.NETINFO_ITEM(self.board, name)
            self.board.Add(net)
            self.nets[name] = net
        for ref in sorted(self.parts):
            self._add(ref)
        self._outline()

    # ---- 組み立て

    def _add(self, ref):
        part = self.parts[ref]
        fp = load_footprint(part["footprint"])
        fp.SetReference(ref)
        fp.SetValue(part["value"])
        fp.SetPath(pcbnew.KIID_PATH(part["path"]))
        fp.SetSheetname(part["sheet"].rstrip("/") or "/")
        fp.SetSheetfile(part["sheetfile"])
        for name in ("Datasheet", "Description"):
            text = part["fields"].get(name, "") or (part["description"] if name == "Description" else "")
            if fp.HasField(name):
                fp.GetField(name).SetText(text)
        attrs = fp.GetAttributes()
        if part["no_bom"]:
            attrs |= pcbnew.FP_EXCLUDE_FROM_BOM
        if part["no_pos"]:
            attrs |= pcbnew.FP_EXCLUDE_FROM_POS_FILES
        if part["dnp"]:
            attrs |= pcbnew.FP_DNP
        fp.SetAttributes(attrs)
        for pad in fp.Pads():
            net = self.pad_net.get((ref, pad.GetNumber()))
            if net:
                pad.SetNet(self.nets[net])
            through = pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH
            if through and ref in PAD_OVERRIDES:
                diameter, drill = PAD_OVERRIDES[ref]
                pad.SetSize(pcbnew.VECTOR2I(mm(diameter), mm(diameter)))
                pad.SetDrillSize(pcbnew.VECTOR2I(mm(drill), mm(drill)))
            elif through and pcbnew.ToMM(pad.GetDrillSize().x) <= 0.3 and pcbnew.ToMM(pad.GetSize().x) <= 0.5:
                pad.SetSize(pcbnew.VECTOR2I(mm(0.55), mm(0.55)))      # 放熱パッドの中のビア: ランドを 0.55 mm に
        self.board.Add(fp)
        self.fps[ref] = fp

    def _outline(self):
        w, h, r = WIDTH, HEIGHT, CORNER

        def add(shape):
            shape.SetLayer(pcbnew.Edge_Cuts)
            shape.SetWidth(mm(0.1))
            self.board.Add(shape)

        for a, b in (((r, 0), (w - r, 0)), ((w, r), (w, h - r)), ((w - r, h), (r, h)), ((0, h - r), (0, r))):
            seg = pcbnew.PCB_SHAPE(self.board, pcbnew.SHAPE_T_SEGMENT)
            seg.SetStart(to_kicad(*a))
            seg.SetEnd(to_kicad(*b))
            add(seg)
        # 角の円弧: 始点・中点・終点で与える
        d = r * (1 - math.sqrt(0.5))
        for start, mid, end in (((0, r), (d, d), (r, 0)), ((w - r, 0), (w - d, d), (w, r)),
                                ((w, h - r), (w - d, h - d), (w - r, h)), ((r, h), (d, h - d), (0, h - r))):
            arc = pcbnew.PCB_SHAPE(self.board, pcbnew.SHAPE_T_ARC)
            arc.SetArcGeometry(to_kicad(*start), to_kicad(*mid), to_kicad(*end))
            add(arc)

    # ---- 配置

    def place(self, ref, x, y, rot=0, side="F"):
        """フットプリントの原点を (x, y) に置く。裏面は左右に裏返してから回す (回転は部品面から見て反時計回り)。"""
        fp = self.fps[ref]
        if ref in self.placed:
            raise RuntimeError(f"{ref} を 2 回置いた")
        fp.SetPosition(to_kicad(x, y))
        if side == "B":
            # KiCad の裏面の回転 0 は「上下に裏返した形」。ここでは「左右に裏返した形」を回転 0 にする (180° の差)
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
            fp.SetOrientationDegrees(rot + 180)
        else:
            fp.SetOrientationDegrees(rot)
        self.placed[ref] = (x, y, rot, side)
        return fp

    def place_pad(self, name, x, y, rot=0, side="F"):
        """パッド (「J901.1」の形) が (x, y) に来るように置く。"""
        ref, num = name.split(".")
        fp = self.place(ref, 0, 0, rot, side)
        px, py = self.pad(ref, num)
        fp.SetPosition(to_kicad(x - px, y - py))
        self.placed[ref] = (x - px, y - py, rot, side)
        return fp

    def place_pads(self, ref, targets, side="F"):
        """パッドの位置を 2 つ以上与えて置く (回転は 4 通りから合うものを探す)。targets: {パッド番号: (x, y)}。"""
        (n0, p0), rest = list(targets.items())[0], list(targets.items())[1:]
        fp = self.fps[ref]
        for rot in (0, 90, 180, 270):
            self.placed.pop(ref, None)
            if fp.IsFlipped():
                fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
            self.place_pad(f"{ref}.{n0}", p0[0], p0[1], rot, side)
            if all(math.dist(self.pad(ref, n), p) < 0.01 for n, p in rest):
                return fp
        raise RuntimeError(f"{ref}: パッドの位置 {targets} に合う向きが無い")

    def park(self):
        """まだ置いていない部品を、基板の左の外にシートごとに並べる。"""
        rows = {}
        for ref, fp in self.fps.items():
            if ref not in self.placed:
                rows.setdefault(self.parts[ref]["sheetname"], []).append(ref)
        y = HEIGHT
        for sheet in sorted(rows):
            x, tallest = -12.0, 0.0
            for ref in sorted(rows[sheet]):
                x0, y0, x1, y1 = self.courtyard(ref)
                w, h = x1 - x0, y1 - y0
                if x - w < -110.0:
                    x, y, tallest = -12.0, y - tallest - 1.0, 0.0
                fp = self.fps[ref]
                cx, cy = to_board(fp.GetPosition())
                fp.SetPosition(to_kicad(x - w + (cx - x0), y - h + (cy - y0)))
                x -= w + 1.0
                tallest = max(tallest, h)
            y -= tallest + 3.0

    # ---- 寸法を読む

    def pad(self, ref, num):
        for pad in self.fps[ref].Pads():
            if pad.GetNumber() == str(num):
                return to_board(pad.GetPosition())
        raise KeyError(f"{ref}.{num}")

    def pads(self, ref):
        return {pad.GetNumber(): to_board(pad.GetPosition()) for pad in self.fps[ref].Pads()}

    def courtyard(self, ref):
        """コートヤードの外接長方形 (x0, y0, x1, y1)。無い部品はパッドの外接長方形。"""
        fp = self.fps[ref]
        layer = pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd
        box = fp.GetCourtyard(layer).BBox()
        if box.GetWidth() == 0:
            box = fp.GetBoundingBox(False)
        (x0, y1), (x1, y0) = to_board(pcbnew.VECTOR2I(box.GetLeft(), box.GetTop())), to_board(pcbnew.VECTOR2I(box.GetRight(), box.GetBottom()))
        return (x0, y0, x1, y1)

    def side(self, ref):
        return "B" if self.fps[ref].IsFlipped() else "F"

    def through(self, ref):
        return any(pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH for pad in self.fps[ref].Pads())

    # ---- 書き出す

    def stable_ids(self):
        """全部の物の UUID を、中身 (部品番号、ネット、座標) から作り直す。作り直しても同じファイルになる
        (KiCad は物を UUID の順に書き出すので、並び順もそろう)。"""
        seen = {}

        def set_id(item, *key):
            text = "|".join(str(k) for k in key)
            n = seen[text] = seen.get(text, -1) + 1
            item.SetUuid(pcbnew.KIID(str(uuid.uuid5(ID_SPACE, f"{text}#{n}"))))

        def xy(p):
            return f"{p.x},{p.y}"

        for ref, fp in self.fps.items():
            set_id(fp, "fp", ref)
            for pad in fp.Pads():
                set_id(pad, "pad", ref, pad.GetNumber(), xy(pad.GetFPRelativePosition()))
            for field in fp.GetFields():
                set_id(field, "field", ref, field.GetName())
            for g in fp.GraphicalItems():
                set_id(g, "gr", ref, g.GetClass(), g.GetLayer(), xy(g.GetPosition()))
            for z in fp.Zones():
                set_id(z, "fpzone", ref, z.GetZoneName())
        for t in self.board.GetTracks():
            if t.GetClass() == "PCB_VIA":
                set_id(t, "via", t.GetNetname(), xy(t.GetPosition()))
            else:
                set_id(t, "seg", t.GetNetname(), t.GetLayer(), xy(t.GetStart()), xy(t.GetEnd()))
        for z in self.board.Zones():
            set_id(z, "zone", z.GetZoneName(), z.GetNetname())
        for d in self.board.GetDrawings():
            set_id(d, "draw", d.GetClass(), d.GetLayer(), xy(d.GetPosition()))

    def set_models(self):
        """MODELS の表にあるフットプリントの 3D データを差し替える。"""
        for fp in self.board.GetFootprints():
            entry = MODELS.get(fp.GetFPIDAsString())
            if not entry:
                continue
            path, (dx, dy, dz) = entry
            fp.Models().clear()
            model = pcbnew.FP_3DMODEL()
            model.m_Filename = path
            model.m_Offset = pcbnew.VECTOR3D(dx, dy, dz)
            fp.Add3DModel(model)

    def save(self, path=None):
        path = Path(path or OUT / f"{NAME}.kicad_pcb")
        self.park()
        self.stable_ids()
        self.set_models()
        pcbnew.SaveBoard(str(path), self.board)
        text = path.read_text()
        if "(stackup" not in text:          # 層構成は Python の API から書けないので、保存したファイルに書き足す
            at = text.index("(setup") + len("(setup")
            text = text[:at] + "\n" + stackup_text() + text[at:]
        # 自作フットプリントの 3D データは「基板の 1 つ上の lib/」を指している。基板の場所からの相対パスに直す
        lib = Path("${KIPRJMOD}") / Path(*[".."] * len(path.resolve().parent.relative_to(ROOT).parts)) / "lib" \
            if path.resolve().is_relative_to(ROOT) else ROOT / "lib"
        path.write_text(text.replace("${KIPRJMOD}/../lib/", f"{lib}/"))
        write_project(path.with_suffix(".kicad_pro"))
        path.with_suffix(".kicad_dru").write_text(DRU)
        return path


def stackup_text():
    def dielectric(i, kind):
        t, er = STACKUP[kind]
        return (f'\t\t\t(layer "dielectric {i}" (type "{kind}") (thickness {t}) (material "FR4") '
                f'(epsilon_r {er}) (loss_tangent 0.02))')

    copper = lambda name, t: f'\t\t\t(layer "{name}" (type "copper") (thickness {t}))'
    rows = ['\t\t(stackup', '\t\t\t(layer "F.SilkS" (type "Top Silk Screen"))', '\t\t\t(layer "F.Paste" (type "Top Solder Paste"))',
            '\t\t\t(layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))',
            copper("F.Cu", 0.035), dielectric(1, "prepreg"), copper("In1.Cu", 0.0175), dielectric(2, "core"),
            copper("In2.Cu", 0.0175), dielectric(3, "prepreg"), copper("B.Cu", 0.035),
            '\t\t\t(layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.01))', '\t\t\t(layer "B.Paste" (type "Bottom Solder Paste"))',
            '\t\t\t(layer "B.SilkS" (type "Bottom Silk Screen"))', '\t\t\t(copper_finish "None")', '\t\t\t(dielectric_constraints no)',
            '\t\t)']
    return "\n".join(rows)


def write_project(path):
    """設計ルールとネットクラスを .kicad_pro に書く (ほかの項目は KiCad の既定)。"""
    data = json.loads(path.read_text()) if path.exists() else {}
    data.setdefault("meta", {"filename": path.name, "version": 3})
    data.setdefault("board", {}).setdefault("design_settings", {})["rules"] = RULES
    classes, patterns = [], []
    for i, nc in enumerate(NET_CLASSES):
        classes.append({"name": nc["name"], "clearance": nc["clearance"], "track_width": nc["track_width"],
                        "via_diameter": nc["via_diameter"], "via_drill": nc["via_drill"],
                        "diff_pair_width": 0.15, "diff_pair_gap": 0.2, "diff_pair_via_gap": 0.25,
                        "microvia_diameter": 0.3, "microvia_drill": 0.1, "bus_width": 12, "wire_width": 6, "line_style": 0,
                        "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)", "tuning_profile": "",
                        "priority": 2147483647 if nc["name"] == "Default" else i})
        patterns += [{"netclass": nc["name"], "pattern": p} for p in nc["patterns"]]
    data["net_settings"] = {"classes": classes, "meta": {"version": 5}, "net_colors": None, "netclass_assignments": None,
                            "netclass_patterns": patterns}
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":      # python3 pcb.py Lib:Footprint ... → パッドの位置と大きさ (フットプリントの座標、Y は上向き)
    import sys
    for fpid in sys.argv[1:]:
        fp = load_footprint(fpid)
        box = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        print(f"{fpid}: コートヤード x {pcbnew.ToMM(box.GetLeft()):.2f}..{pcbnew.ToMM(box.GetRight()):.2f}"
              f"  y {-pcbnew.ToMM(box.GetBottom()):.2f}..{-pcbnew.ToMM(box.GetTop()):.2f}")
        seen = set()
        for pad in fp.Pads():
            key = (pad.GetNumber(), pad.GetPosition().x, pad.GetPosition().y)
            if key in seen:
                continue
            seen.add(key)
            b = pad.GetBoundingBox()
            kind = "穴" if pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH) else ""
            print(f"   {pad.GetNumber():>3} ({pcbnew.ToMM(pad.GetPosition().x):6.2f}, {-pcbnew.ToMM(pad.GetPosition().y):6.2f})"
                  f"  {pcbnew.ToMM(b.GetWidth()):.2f} x {pcbnew.ToMM(b.GetHeight()):.2f} {kind}")
