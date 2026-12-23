"""3D の簡易形状 (VRML と、同じ形の STEP) を lib/3d/ に作る。KiCad の標準ライブラリに 3D データが無く、メーカーのデータも入れていない部品のためのもの。

    python3 pcb/tools/gen_models.py

寸法はデータシートの外形 (幅・奥行き・高さ) だけを合わせた箱や筒で、細部は実物と違う。3D の図と高さの見当に使う。
メーカーの STEP を入れたら、pcb.py の MODELS の行をその STEP に替える。
座標はフットプリントと同じ向きの mm (X が右、Y は KiCad の 3D の向きで上、Z が基板から上)。VRML は 1 単位 = 2.54 mm なので、書くときに割る。
"""
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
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


def write(name, shapes):
    rows = ["#VRML V2.0 utf8", f"# {name}: 簡易形状。pcb/tools/gen_models.py が作る。手で直さない"]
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
    write_step(name, shapes)


def write_step(name, shapes):
    """同じ形を STEP (AP214) にも書く。基板を STEP に書き出すとき (kicad-cli の --subst-models) に VRML の代わりに使われる。
    立体 1 つが MANIFOLD_SOLID_BREP 1 つ。面は全部平面、辺は全部直線。"""
    rows = []

    def add(text):
        rows.append(text)
        return f"#{len(rows)}"

    def num(v):
        return f"{v:.6f}".rstrip("0").rstrip(".") if "." in f"{v:.6f}" else f"{v:.6f}"

    def point(c):
        return add(f"CARTESIAN_POINT('',({num(c[0])},{num(c[1])},{num(c[2])}))")

    def direction(c):
        return add(f"DIRECTION('',({num(c[0])},{num(c[1])},{num(c[2])}))")

    app = add("APPLICATION_CONTEXT('automotive design')")
    add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,{app})")
    product = add(f"PRODUCT('{name}','{name}','',({add(f'PRODUCT_CONTEXT({chr(39)}{chr(39)},{app},{chr(39)}mechanical{chr(39)})')}))")
    formation = add(f"PRODUCT_DEFINITION_FORMATION('','',{product})")
    pdc = add(f"PRODUCT_DEFINITION_CONTEXT('part definition',{app},'design')")
    definition = add(f"PRODUCT_DEFINITION('design','',{formation},{pdc})")
    pds = add(f"PRODUCT_DEFINITION_SHAPE('','',{definition})")
    mm = add("(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.))")
    rad = add("(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.))")
    sr = add("(NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT())")
    tol = add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-06),{mm},'distance_accuracy_value','')")
    ctx = add(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(({tol})) "
              f"GLOBAL_UNIT_ASSIGNED_CONTEXT(({mm},{rad},{sr})) REPRESENTATION_CONTEXT('',''))")
    origin = add(f"AXIS2_PLACEMENT_3D('',{point((0, 0, 0))},{direction((0, 0, 1))},{direction((1, 0, 0))})")
    solids, styles = [], []
    for coords, faces, (diffuse, _specular, _shininess) in shapes:
        vertex = [add(f"VERTEX_POINT('',{point(c)})") for c in coords]
        edges = {}

        def edge(a, b):
            """a → b の向きの辺。立体の中では同じ辺を 2 つの面が逆向きに使う。"""
            key = (min(a, b), max(a, b))
            if key not in edges:
                p, q = coords[key[0]], coords[key[1]]
                d = [q[i] - p[i] for i in range(3)]
                length = math.sqrt(sum(v * v for v in d))
                line = add(f"LINE('',{point(p)},{add(f'VECTOR({chr(39)}{chr(39)},{direction([v / length for v in d])},{num(length)})')})")
                edges[key] = add(f"EDGE_CURVE('',{vertex[key[0]]},{vertex[key[1]]},{line},.T.)")
            return add(f"ORIENTED_EDGE('',*,*,{edges[key]},{'.T.' if a == key[0] else '.F.'})")

        shell = []
        for f in faces:
            n = len(f)
            # 外向きの法線 (Newell の方法)。面の頂点は外から見て反時計回り
            normal = [sum((coords[f[i]][(k + 1) % 3] - coords[f[(i + 1) % n]][(k + 1) % 3])
                          * (coords[f[i]][(k + 2) % 3] + coords[f[(i + 1) % n]][(k + 2) % 3]) for i in range(n)) for k in range(3)]
            size = math.sqrt(sum(v * v for v in normal))
            normal = [v / size for v in normal]
            a, b = coords[f[0]], coords[f[1]]
            along = [b[i] - a[i] for i in range(3)]
            size = math.sqrt(sum(v * v for v in along))
            loop = add(f"EDGE_LOOP('',({','.join(edge(f[i], f[(i + 1) % n]) for i in range(n))}))")
            plane = add(f"PLANE('',{add(f'AXIS2_PLACEMENT_3D({chr(39)}{chr(39)},{point(a)},{direction(normal)},{direction([v / size for v in along])})')})")
            shell.append(add(f"ADVANCED_FACE('',({add(f'FACE_OUTER_BOUND({chr(39)}{chr(39)},{loop},.T.)')}),{plane},.T.)"))
        solid = add(f"MANIFOLD_SOLID_BREP('',{add(f'CLOSED_SHELL({chr(39)}{chr(39)},({chr(44).join(shell)}))')})")
        solids.append(solid)
        colour = add(f"COLOUR_RGB('',{num(diffuse[0])},{num(diffuse[1])},{num(diffuse[2])})")
        fill = add(f"FILL_AREA_STYLE('',({add(f'FILL_AREA_STYLE_COLOUR({chr(39)}{chr(39)},{colour})')}))")
        side = add(f"SURFACE_SIDE_STYLE('',({add(f'SURFACE_STYLE_FILL_AREA({fill})')}))")
        assign = add(f"PRESENTATION_STYLE_ASSIGNMENT(({add(f'SURFACE_STYLE_USAGE(.BOTH.,{side})')}))")
        styles.append(add(f"STYLED_ITEM('',({assign}),{solid})"))
    shape = add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('{name}',({origin},{','.join(solids)}),{ctx})")
    add(f"SHAPE_DEFINITION_REPRESENTATION({pds},{shape})")
    add(f"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',({','.join(styles)}),{ctx})")
    head = ["ISO-10303-21;", "HEADER;", f"FILE_DESCRIPTION(('{name}: simplified outline, generated by pcb/tools/gen_models.py'),'2;1');",
            f"FILE_NAME('{name}.step','',(''),(''),'gen_models.py','','');", "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));",
            "ENDSEC;", "DATA;"]
    body = [f"#{i + 1}={text};" for i, text in enumerate(rows)]
    (OUT / f"{name}.step").write_text("\n".join(head + body + ["ENDSEC;", "END-ISO-10303-21;"]) + "\n")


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
    # Littelfuse NANO2 452: 6.10 × 2.69 × 2.69 mm。セラミックの筒と両端の金属の帽子
    write("Fuse_Littelfuse_NANO2", [box(-1.85, -1.30, 1.85, 1.30, 0.05, 2.64, CERAMIC),
                                    box(-3.05, -1.345, -1.85, 1.345, 0, 2.69, SILVER), box(1.85, -1.345, 3.05, 1.345, 0, 2.69, SILVER)])
    # Micro Crystal C7 (RV-3032): 1.5 × 3.2 × 0.8 mm。セラミックの台と金属のふた
    write("MicroCrystal_C7", [box(-0.75, -1.6, 0.75, 1.6, 0, 0.5, BROWN), box(-0.65, -1.5, 0.65, 1.5, 0.5, 0.8, GOLD)])
    # JST PUD B40B-PUDSS-1: 42.0 × 8.3 mm、高さ 9.6 mm。外形はフットプリントの F.Fab と同じ位置
    header("JST_PUD_B40B-PUDSS", ROOT / "lib/hat.pretty/JST_PUD_B40B-PUDSS_2x20_P2.00mm_Vertical_Tight.kicad_mod", *fab_box(
        ROOT / "lib/hat.pretty/JST_PUD_B40B-PUDSS_2x20_P2.00mm_Vertical_Tight.kicad_mod"), 9.6)
    # JST XA B02B-XASK-1: 7.5 × 6.4 mm、高さ 8.8 mm
    xa = STOCK_FP / "Connector_JST.pretty/JST_XA_B02B-XASK-1_1x02_P2.50mm_Vertical.kicad_mod"
    header("JST_XA_B02B-XASK-1", xa, *fab_box(xa), 8.8, post=0.64)
    # JST GH BM04B-GHS-TBT (面実装の縦型、4 ピン): 高さは概形の 4.3 mm (ピンは描かない。標準の 3D データは手元に無い)
    ph = STOCK_FP / "Connector_JST.pretty/JST_GH_BM04B-GHS-TBT_1x04-1MP_P1.25mm_Vertical.kicad_mod"
    header("JST_GH_BM04B-GHS-TBT", ph, *fab_box(ph), 4.3, floor=1.2, wall=0.5)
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
