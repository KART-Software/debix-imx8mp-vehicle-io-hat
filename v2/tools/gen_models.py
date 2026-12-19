"""3D の簡易形状 (VRML) を lib/3d/ に作る。KiCad の標準ライブラリに 3D データが無く、メーカーのデータも入れていない部品のためのもの。

    python3 v2/tools/gen_models.py

寸法はデータシートの外形 (幅・奥行き・高さ) だけを合わせた箱や筒で、細部は実物と違う。3D の図と高さの見当に使う。
メーカーの STEP を入れたら、pcb.py の MODELS の行をその STEP に替える。
座標はフットプリントと同じ向きの mm (X が右、Y は KiCad の 3D の向きで上、Z が基板から上)。VRML は 1 単位 = 2.54 mm なので、書くときに割る。
"""
import math
import re
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "lib" / "3d").is_dir())
OUT = ROOT / "lib" / "3d"
STOCK_FP = Path("/usr/share/kicad/footprints")

# 色: (拡散色, 鏡面色, 光沢)
SILVER = ((0.62, 0.62, 0.60), (0.35, 0.35, 0.35), 0.3)
TIN = ((0.70, 0.70, 0.67), (0.4, 0.4, 0.4), 0.3)
GOLD = ((0.85, 0.68, 0.30), (0.9, 0.8, 0.5), 0.6)
BLACK = ((0.10, 0.10, 0.10), (0.2, 0.2, 0.2), 0.1)
DARK = ((0.04, 0.04, 0.04), (0.1, 0.1, 0.1), 0.05)
MARK = ((0.75, 0.75, 0.75), (0.2, 0.2, 0.2), 0.1)
CERAMIC = ((0.86, 0.82, 0.70), (0.3, 0.3, 0.3), 0.2)
BROWN = ((0.42, 0.27, 0.16), (0.3, 0.3, 0.3), 0.2)
IVORY = ((0.92, 0.90, 0.82), (0.3, 0.3, 0.3), 0.15)
SUBSTRATE = ((0.10, 0.28, 0.16), (0.2, 0.2, 0.2), 0.1)


def prism(pts, z0, z1, color):
    """多角形 (反時計回りの点の列) を z0〜z1 に押し出した立体。"""
    n = len(pts)
    coords = [(x, y, z0) for x, y in pts] + [(x, y, z1) for x, y in pts]
    faces = [list(range(n - 1, -1, -1)), list(range(n, 2 * n))]
    faces += [[i, (i + 1) % n, n + (i + 1) % n, n + i] for i in range(n)]
    return coords, faces, color


def box(x0, y0, x1, y1, z0, z1, color):
    return prism([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1, color)


def disc(cx, cy, r, z0, z1, color, n=32):
    return prism([(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)], z0, z1, color)


def stadium(w, h, n=16):
    """両端が半円の長円 (幅 w、高さ h) の点の列。"""
    r, a = h / 2, w / 2 - h / 2
    right = [(a + r * math.cos(t), r * math.sin(t)) for t in (-math.pi / 2 + math.pi * i / n for i in range(n + 1))]
    left = [(-a + r * math.cos(t), r * math.sin(t)) for t in (math.pi / 2 + math.pi * i / n for i in range(n + 1))]
    return right + left


def write(name, shapes):
    rows = ["#VRML V2.0 utf8", f"# {name}: 簡易形状。v2/tools/gen_models.py (Pi 5 版は tools/gen_models.py) が作る。手で直さない"]
    for coords, faces, (diffuse, specular, shininess) in shapes:
        # 面ごとに頂点を分ける (共有すると法線がならされて、平らな面に模様が出る)
        flat, index_rows = [], []
        for f in faces:
            index_rows.append(" ".join(str(len(flat) + i) for i in range(len(f))) + " -1")
            flat += [coords[i] for i in f]
        point = ", ".join(f"{x / 2.54:.4f} {y / 2.54:.4f} {z / 2.54:.4f}" for x, y, z in flat)
        index = ", ".join(index_rows)
        rows.append("Shape { appearance Appearance { material Material { "
                    f"diffuseColor {diffuse[0]} {diffuse[1]} {diffuse[2]} specularColor {specular[0]} {specular[1]} {specular[2]} "
                    f"ambientIntensity 0.3 shininess {shininess} transparency 0 }} }} "
                    f"geometry IndexedFaceSet {{ solid FALSE creaseAngle 0 coord Coordinate {{ point [ {point} ] }} coordIndex [ {index} ] }} }}")
    (OUT / f"{name}.wrl").write_text("\n".join(rows) + "\n")


def pads(path, through_only=True):
    """フットプリントのパッドの位置 (3D の向き: Y を反転)。"""
    text = Path(path).read_text()
    kind = "thru_hole" if through_only else r"\w+"
    return [(float(x), -float(y)) for x, y in re.findall(rf'\(pad "[^"]*" {kind} \w+\s*\(at ([-\d.]+) ([-\d.]+)', text)]


def chip(name, w, d, h, pin1):
    """黒い樹脂の IC (QFN・DFN)。pin1 は 1 番ピンの角の印の位置。"""
    write(name, [box(-w / 2, -d / 2, w / 2, d / 2, 0.02, h, BLACK), disc(pin1[0], pin1[1], 0.2, h, h + 0.01, MARK)])


def header(name, fp, x0, y0, x1, y1, height, floor=2.0, wall=0.7, post=0.5):
    """上向きの箱形ヘッダ (JST PUD・XA)。外形 (x0..x1, y0..y1) と高さだけデータシートどおり。ロックの形は省いた。"""
    shapes = [box(x0, y0, x1, y1, 0, floor, IVORY),
              box(x0, y0, x1, y0 + wall, floor, height, IVORY), box(x0, y1 - wall, x1, y1, floor, height, IVORY),
              box(x0, y0 + wall, x0 + wall, y1 - wall, floor, height, IVORY), box(x1 - wall, y0 + wall, x1, y1 - wall, floor, height, IVORY)]
    for x, y in pads(fp):
        shapes.append(box(x - post / 2, y - post / 2, x + post / 2, y + post / 2, floor, height - 1.5, TIN))
    write(name, shapes)


def main():
    # u-blox ZED-X20P: 17.0 × 22.0 × 2.4 mm (データシート 5 章)。基板と金属のシールド
    write("ublox_ZED", [box(-8.5, -11.0, 8.5, 11.0, 0.02, 0.6, SUBSTRATE), box(-7.9, -10.4, 7.9, 10.4, 0.6, 2.4, SILVER)])
    # TI LM61460 (RJR0014A): 4.0 × 3.5 × 1.0 mm。1 番ピンは左上
    chip("Texas_RJR0014A_VQFN-HR-14_4.0x3.5mm", 4.0, 3.5, 1.0, (-1.5, 1.25))
    # MCP2518FD (DFN-14): 3.0 × 4.5 × 0.9 mm
    chip("DFN-14_3x4.5mm", 3.0, 4.5, 0.9, (-1.0, 1.75))
    # Littelfuse NANO2 452: 6.10 × 2.69 × 2.69 mm。セラミックの筒と両端の金属の帽子
    write("Fuse_Littelfuse_NANO2", [box(-1.85, -1.30, 1.85, 1.30, 0.05, 2.64, CERAMIC),
                                    box(-3.05, -1.345, -1.85, 1.345, 0, 2.69, SILVER), box(1.85, -1.345, 3.05, 1.345, 0, 2.69, SILVER)])
    # Micro Crystal C7 (RV-3032): 1.5 × 3.2 × 0.8 mm。セラミックの台と金属のふた
    write("MicroCrystal_C7", [box(-0.75, -1.6, 0.75, 1.6, 0, 0.5, BROWN), box(-0.65, -1.5, 0.65, 1.5, 0.5, 0.8, GOLD)])
    # GCT USB4145 (縦向きの USB-C): 外装 8.94 × 3.16 mm、高さ 7.46 mm (GCT 図面 rev A2)。上の面に差し込み口と舌を描く
    write("USB_C_GCT_USB4145_Vertical", [prism(stadium(8.94, 3.16), 0, 7.46, SILVER), prism(stadium(8.34, 2.56), 7.46, 7.47, DARK),
                                         box(-3.35, -0.35, 3.35, 0.35, 7.47, 7.48, MARK)])
    # JST PUD B40B-PUDSS-1: 42.0 × 8.3 mm、高さ 9.6 mm。外形はフットプリントの F.Fab と同じ位置
    header("JST_PUD_B40B-PUDSS", ROOT / "lib/hat.pretty/JST_PUD_B40B-PUDSS_2x20_P2.00mm_Vertical_Tight.kicad_mod", *fab_box(
        ROOT / "lib/hat.pretty/JST_PUD_B40B-PUDSS_2x20_P2.00mm_Vertical_Tight.kicad_mod"), 9.6)
    # JST XA B02B-XASK-1: 7.5 × 6.4 mm、高さ 8.8 mm
    xa = STOCK_FP / "Connector_JST.pretty/JST_XA_B02B-XASK-1_1x02_P2.50mm_Vertical.kicad_mod"
    header("JST_XA_B02B-XASK-1", xa, *fab_box(xa), 8.8, post=0.64)
    # JST PH B4B-PH-SM4-TB (面実装の縦型): 本体 11.95 × 5.0 mm。高さは概形の 6.0 mm (ピンは描かない。標準の 3D データは手元に無い)
    ph = STOCK_FP / "Connector_JST.pretty/JST_PH_B4B-PH-SM4-TB_1x04-1MP_P2.00mm_Vertical.kicad_mod"
    header("JST_PH_B4B-PH-SM4-TB", ph, *fab_box(ph), 6.0, floor=1.5, wall=0.6)
    print("作った:", ", ".join(sorted(p.name for p in OUT.glob("*.wrl"))))


def fab_box(path):
    """フットプリントの F.Fab の線の外接矩形 (3D の向き)。"""
    text = Path(path).read_text()
    xs, ys = [], []
    for m in re.finditer(r'\(fp_(?:line|rect)\s*\(start ([-\d.]+) ([-\d.]+)\)\s*\(end ([-\d.]+) ([-\d.]+)\).*?\(layer "([^"]+)"', text, re.S):
        if m.group(5) == "F.Fab":
            xs += [float(m.group(1)), float(m.group(3))]
            ys += [-float(m.group(2)), -float(m.group(4))]
    return min(xs), min(ys), max(xs), max(ys)


if __name__ == "__main__":
    main()
