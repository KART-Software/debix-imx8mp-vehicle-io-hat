"""基板の銅箔層を (ベタ抜きで) 層ごとに PNG にする。目盛り付き。部品の輪郭 (Fab 層、文字は除く) を重ねる。

    python3 pcb/tools/render.py <pcb> <outdir> [x0 y0 x1 y1] [--scale N] [--no-outline]
                            [--highlight NET[=札],...] [--label-size MM] [--no-labels]
                            [--label-nets 正規表現] [--label-refs 正規表現]

    例: python3 pcb/tools/render.py pcb/hat-v1/board/vehicle-io-hat.kicad_pcb out/rtc 26 1.5 40 14 --scale 70 \
            --highlight '/I2C_SDA=SDA,/I2C_SCL=SCL' --label-refs '^U801$' --label-size 0.42

基板座標 (部品面から見て左下が原点、mm) で範囲を指定する。範囲は 4 つの別々の引数で渡す (zsh では
変数に入れた "26 1.5 40 14" は分割されない)。出力先は絶対パスでなくてよい。
出力: <outdir>/<layer>.png (F, In2, B) と all.png (3 層重ね)。描画には google-chrome (ヘッドレス) を使う。
輪郭は部品面の部品が実線、裏面の部品が破線 (F.png は部品面だけ、B.png は裏面だけを実線で)。
--highlight: そのネットの線を層の色で濃く描き、線の上に札を置く。「ネット=札」で札の文字を短くできる。
--label-size: 札の文字の高さ [mm] (既定 0.7。狭い範囲では 0.4 前後)。--no-labels: 札を置かない。
--label-nets: 合うネットのパッドにネット名を、--label-refs: 合う部品に部品番号と値を書く。
"""
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path


def block_end(text, start):
    """text[start] の「(」に対応する「)」の次の位置を返す (文字列の中の括弧は数えない)。"""
    depth, i, in_string = 0, start, False
    while i < len(text):
        c = text[i]
        if in_string:
            if c == "\\":
                i += 1
            elif c == '"':
                in_string = False
        elif c == '"':
            in_string = True
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unbalanced parentheses")


# --- 部品番号と値の文字の置き場所 ---------------------------------------------
#
# MCP の自動配置は回転した部品の文字を本体に重ねてしまうので、決まった位置に置き直す。
# ファイル上の文字の角度は部品の回転に対する相対値で、画面上の角度は「部品の回転 +
# 文字の角度」になる。常に横書きで見せるため、90 度回した部品には 90 を書く。

VERTICAL_AT_0 = {"Device:R", "Device:C", "Device:C_Polarized", "Device:L", "Device:FerriteBead",
                 "Device:Fuse", "Device:Battery_Cell"}
HORIZONTAL_AT_0 = {"Device:D_Schottky", "Device:D_TVS", "Jumper:SolderJumper_2_Bridged"}

WIDTH, HEIGHT = 65.0, 56.0     # build_board.py の WIDTH, HEIGHT。KiCad 上の左上の角は (100, 50) (ORIGIN_X, ORIGIN_Y)
COLORS = {"F": "#d02020", "In2": "#20a020", "B": "#2050e0"}
CHROME = "google-chrome"


def strip_zones(text):
    out, pos = [], 0
    while True:
        start = text.find("\n\t(zone", pos)
        if start < 0:
            break
        end = block_end(text, start + 2)
        out.append(text[pos:start])
        pos = end
    out.append(text[pos:])
    return "".join(out)


def fab_text_away(text):
    """Fab 層の文字 (部品番号・値・注記) を Cmts.User 層へ移す。輪郭の線だけを描くため。"""
    out, pos = [], 0
    for m in re.finditer(r'\((?:fp_text user|property) ', text):
        if m.start() < pos:
            continue
        end = block_end(text, m.start())
        out.append(text[pos:m.start()])
        out.append(re.sub(r'\(layer "[FB]\.Fab"\)', '(layer "Cmts.User")', text[m.start():end]))
        pos = end
    out.append(text[pos:])
    return "".join(out)


def main():
    valued = {"--scale", "--highlight", "--label-nets", "--label-refs", "--label-size"}
    args = [a for i, a in enumerate(sys.argv[1:], 1) if not a.startswith("--") and sys.argv[i - 1] not in valued]
    scale = 12
    if "--scale" in sys.argv:
        scale = int(sys.argv[sys.argv.index("--scale") + 1])
    outline = "--no-outline" not in sys.argv
    pcb, outdir = Path(args[0]).resolve(), Path(args[1]).resolve()
    x0, y0, x1, y1 = (float(v) for v in args[2:6]) if len(args) >= 6 else (0.0, 0.0, WIDTH, HEIGHT)
    outdir.mkdir(parents=True, exist_ok=True)
    work = outdir / "nozone.kicad_pcb"
    work.write_text(fab_text_away(strip_zones(pcb.read_text())))
    for ext in (".kicad_pro", ".kicad_prl"):
        src = pcb.with_suffix(ext)
        if src.exists():
            shutil.copy(src, work.with_suffix(ext))
    svgs = {}
    layers = (("F", "F.Cu"), ("In2", "In2.Cu"), ("B", "B.Cu")) + ((("FFab", "F.Fab"), ("BFab", "B.Fab")) if outline else ())
    for layer, kl in layers:
        svg = outdir / f"layer-{layer}.svg"
        # 輪郭の層には穴を描かない (色を塗り替えると穴が黒い円になる)
        drills = ["--drill-shape-opt", "0"] if kl.endswith("Fab") else []
        subprocess.run(["kicad-cli", "pcb", "export", "svg", str(work), "-o", str(svg), "--layers", kl,
                        "--page-size-mode", "2", "--exclude-drawing-sheet", "--mode-single"] + drills,
                       capture_output=True, text=True)
        svgs[layer] = svg.read_text()

    # SVG 座標: x = 基板 x、y = 56 - 基板 y (page-size-mode 2 で基板の範囲が描画範囲)
    def body(layer, text, color=None, attrs=None):
        color = color or COLORS[layer]
        attrs = base_attrs if attrs is None else attrs
        m = re.search(r"<svg[^>]*>(.*)</svg>", text, re.S)
        inner = m.group(1)
        # 色を層ごとに付ける (塗りと線の色を全部置き換える)
        inner = re.sub(r'fill="#[0-9A-Fa-f]{6}"', f'fill="{color}"', inner)
        inner = re.sub(r'stroke="#[0-9A-Fa-f]{6}"', f'stroke="{color}"', inner)
        inner = re.sub(r'(fill|stroke):#[0-9A-Fa-f]{6}', lambda mm: f'{mm.group(1)}:{color}', inner)
        return f'<g{attrs}>{inner}</g>'

    # 部品の輪郭: (Fab 層, 色, 破線か)
    DASH = ' stroke-dasharray="0.4 0.25"'
    outlines = {"F": [("FFab", "#000", False)], "B": [("BFab", "#000", False)],
                "In2": [("FFab", "#555", False), ("BFab", "#555", True)],
                "all": [("FFab", "#000", False), ("BFab", "#000", True)]} if outline else {}

    def outlined(name):
        return "".join(body(fab, svgs[fab], outline_color if color == "#000" else color, DASH if dashed else "")
                       for fab, color, dashed in outlines.get(name, ()))

    def labelled():
        """強調したネットの名前の札。そのネットの線の上に置く (線が札を貫くので、どの線の名前か分かる)。
        置き場所は、ほかの強調したネットの線と、先に置いた札から遠い所。"""
        def dist(p, s):
            (ax, ay), (bx, by) = s
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy or 1.0)))
            return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)

        placed, out = [], []
        fs = float(sys.argv[sys.argv.index("--label-size") + 1]) if "--label-size" in sys.argv else 0.7
        for net, segs in hl_labels:
            text = net.lstrip("/")
            w, h = len(text) * 0.66 * fs + 0.3, fs + 0.25
            others = [s for n, ss in hl_labels if n != net for s in ss]
            best = None
            for s, strict in [(s, True) for s in segs] + [(s, False) for s in segs]:
                if best and not strict:
                    break
                (ax, ay), (bx, by) = s
                length = math.hypot(bx - ax, by - ay)
                if length < 1.0:
                    continue
                # 札の中心から札の縁までの、線に沿った長さ。線が札の両側へ 0.3 mm 以上はみ出す所にだけ置く
                # (そういう所がなければ、はみ出さなくても置く)
                ux, uy = abs(bx - ax) / length, abs(by - ay) / length
                ext = min(w / 2 / ux if ux > 1e-6 else 99.0, h / 2 / uy if uy > 1e-6 else 99.0)
                for k in range(2, 9):
                    if strict and min(k, 10 - k) / 10 * length < ext + 0.3:
                        continue
                    p = (ax + (bx - ax) * k / 10, ay + (by - ay) * k / 10)
                    box = (p[0] - w / 2, p[1] - h / 2, p[0] + w / 2, p[1] + h / 2)
                    if not (x0 <= box[0] and box[2] <= x1 and HEIGHT - y1 <= box[1] and box[3] <= HEIGHT - y0):
                        continue
                    if any(box[0] < o[2] + 0.2 and o[0] < box[2] + 0.2 and box[1] < o[3] + 0.2 and o[1] < box[3] + 0.2 for o in placed):
                        continue
                    # 強調したネットのビアを隠さない
                    if any(box[0] - 0.35 < vx < box[2] + 0.35 and box[1] - 0.35 < vy < box[3] + 0.35 for vx, vy in hl_vias):
                        continue
                    # 札の角と中心から、ほかのネットの線までの近さ
                    corners = [p, (box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])]
                    near = min((dist(c, o) for c in corners for o in others), default=9.0)
                    score = min(near, 2.5) + 0.1 * min(length, 5.0)
                    if best is None or score > best[0]:
                        best = (score, box)
            if best is None:
                continue
            box = best[1]
            placed.append(box)
            out.append(f'<rect x="{box[0]}" y="{box[1]}" width="{w}" height="{h}" rx="0.15" fill="#fff" stroke="#000" stroke-width="0.06"/>'
                       f'<text x="{(box[0] + box[2]) / 2}" y="{box[3] - 0.24 * h}" text-anchor="middle" font-size="{fs}" '
                       f'font-family="DejaVu Sans, sans-serif" font-weight="bold" fill="#000">{text}</text>')
        return "".join(out)

    def grid():
        parts = []
        gx = int(x0)
        while gx <= x1:
            sx = gx
            parts.append(f'<line x1="{sx}" y1="{HEIGHT - y1}" x2="{sx}" y2="{HEIGHT - y0}" stroke="#999" stroke-width="0.03"/>')
            parts.append(f'<text x="{sx + 0.1}" y="{HEIGHT - y1 + 0.9}" font-size="0.8" fill="#000">{gx}</text>')
            gx += 1
        gy = int(y0)
        while gy <= y1:
            sy = HEIGHT - gy
            parts.append(f'<line x1="{x0}" y1="{sy}" x2="{x1}" y2="{sy}" stroke="#999" stroke-width="0.03"/>')
            parts.append(f'<text x="{x0 + 0.1}" y="{sy - 0.1}" font-size="0.8" fill="#000">{gy}</text>')
            gy += 1
        return "".join(parts)

    # 強調するネット (--highlight NET[,NET...]): 線をその層の色のまま、実際の幅より少しだけ太くし、黒で細く縁取って重ねる。
    # ビアは黒い輪の白丸。足す太さを層で変える (裏面 > 内層 2 > 部品面)。別の層の線がぴったり重なっても、太い線の中に
    # 細い線が見える。隣や下を通るほかの線が隠れないよう、足す太さは小さく。
    # ネット名の札を線の上に置く。ほかの線と部品の輪郭は薄くする
    marks, hl_labels, hl_vias, base_attrs, outline_color = "", [], [], ' opacity="0.75"', "#000"
    if "--highlight" in sys.argv:
        import pcbnew
        items = [item.split("=") for item in sys.argv[sys.argv.index("--highlight") + 1].split(",")]
        nets = [i[0] for i in items]
        alias = {i[0]: (i[1] if len(i) > 1 else i[0]) for i in items}
        board = pcbnew.LoadBoard(str(pcb))
        mm = lambda p: (pcbnew.ToMM(p.x) - 100.0, pcbnew.ToMM(p.y) - 50.0)
        base_attrs, outline_color = ' opacity="0.3"', "#888"
        strong = {pcbnew.F_Cu: "#ff1010", pcbnew.In2_Cu: "#00b000", pcbnew.B_Cu: "#1050ff"}
        mine = [t for t in board.GetTracks() if t.GetNetname() in nets]
        extra = {pcbnew.B_Cu: 0.1, pcbnew.In2_Cu: 0.05, pcbnew.F_Cu: 0.0}
        # 縁取りを全部描いてから色を裏面 → 内層 2 → 部品面の順に重ねる (つなぎ目や重なりの中に縁取りが出ないように)
        for casing in (True, False):
            for layer in (pcbnew.B_Cu, pcbnew.In2_Cu, pcbnew.F_Cu):
                for t in mine:
                    if t.GetClass() != "PCB_TRACK" or t.GetLayer() != layer:
                        continue
                    (ax, ay), (bx, by) = mm(t.GetStart()), mm(t.GetEnd())
                    width = pcbnew.ToMM(t.GetWidth()) + extra[layer] + (0.07 if casing else 0.0)
                    marks += (f'<line x1="{ax}" y1="{ay}" x2="{bx}" y2="{by}" stroke="{"#000" if casing else strong[layer]}" '
                              f'stroke-width="{width}" stroke-linecap="round"/>')
        for t in mine:
            if t.GetClass() == "PCB_VIA":
                ax, ay = mm(t.GetPosition())
                hl_vias.append((ax, ay))
                marks += f'<circle cx="{ax}" cy="{ay}" r="0.25" fill="#fff" stroke="#000" stroke-width="0.08"/>'
        # ネット名を置く線: 範囲内のそのネットの線
        for net in nets:
            segs = [(mm(t.GetStart()), mm(t.GetEnd())) for t in mine if t.GetNetname() == net and t.GetClass() == "PCB_TRACK"]
            hl_labels.append((alias[net], [s for s in segs if any(x0 <= p[0] <= x1 and HEIGHT - y1 <= p[1] <= HEIGHT - y0 for p in s)]))

    # 名前: (文字, 色, 印の箱 (SVG 座標 x0 y0 x1 y1), 載る面 "F" / "B" / "FB")。印を付けた部品のパッドには文字を置かない
    tags, blocks = [], []
    net_re = re.compile(sys.argv[sys.argv.index("--label-nets") + 1]) if "--label-nets" in sys.argv else None
    ref_re = re.compile(sys.argv[sys.argv.index("--label-refs") + 1]) if "--label-refs" in sys.argv else None
    if net_re or ref_re:
        import pcbnew

        def pad_box(pad):
            bb = pad.GetBoundingBox()
            return (pcbnew.ToMM(bb.GetLeft()) - 100.0, pcbnew.ToMM(bb.GetTop()) - 50.0,
                    pcbnew.ToMM(bb.GetRight()) - 100.0, pcbnew.ToMM(bb.GetBottom()) - 50.0)

        for fp in pcbnew.LoadBoard(str(pcb)).GetFootprints():
            side = "B" if fp.IsFlipped() else "F"
            named = [p for p in fp.Pads() if net_re and net_re.search(p.GetNetname())]
            whole = ref_re and ref_re.search(fp.GetReference())
            if not (named or whole):
                continue
            boxes = [pad_box(p) for p in fp.Pads()]
            blocks += boxes
            for p in named:
                faces = "FB" if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH else side
                tags.append((p.GetNetname().lstrip("/"), "#a000a0", pad_box(p), faces))
            if whole:
                tags.append((f"{fp.GetReference()} {fp.GetValue()}", "#000", (min(b[0] for b in boxes), min(b[1] for b in boxes),
                                                                               max(b[2] for b in boxes), max(b[3] for b in boxes)), side))

    FS = 0.5    # 名前の文字の高さ [mm]

    def tagged(name):
        """画像 name に載せる名前。部品面と裏面の画像には、その面の部品 (と貫通のパッド) だけ。
        文字はほかの文字と、印を付けた部品のパッドに重ならない所へ置き、印との間に引き出し線を引く。"""
        placed, out = [], []
        over = lambda a, b: a[0] < b[2] + 0.08 and b[0] < a[2] + 0.08 and a[1] < b[3] + 0.08 and b[1] < a[3] + 0.08
        inside = lambda r: x0 <= r[0] and r[2] <= x1 and HEIGHT - y1 <= r[1] and r[3] <= HEIGHT - y0
        for text, color, (bx0, by0, bx1, by1), faces in tags:
            if name in ("F", "B") and name not in faces:
                continue
            w, h = len(text) * 0.72 * FS, FS
            cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
            spots = []
            for g in (0.15, 0.8, 1.6, 2.6):
                spots += [(bx1 + g, cy - h / 2), (bx0 - g - w, cy - h / 2), (cx - w / 2, by0 - g - h), (cx - w / 2, by1 + g),
                          (bx1 + g, by0 - g - h), (bx0 - g - w, by0 - g - h), (bx1 + g, by1 + g), (bx0 - g - w, by1 + g)]
            boxes = [(sx, sy, sx + w, sy + h) for sx, sy in spots]
            box = next((r for r in boxes if inside(r) and not any(over(r, o) for o in placed + blocks)), boxes[0])
            placed.append(box)
            out.append(f'<rect x="{bx0}" y="{by0}" width="{bx1 - bx0}" height="{by1 - by0}" fill="none" stroke="{color}" stroke-width="0.08"/>')
            px, py = min(max(cx, box[0]), box[2]), min(max(cy, box[1]), box[3])
            qx, qy = min(max(px, bx0), bx1), min(max(py, by0), by1)
            if math.hypot(px - qx, py - qy) > 0.05:
                out.append(f'<line x1="{qx}" y1="{qy}" x2="{px}" y2="{py}" stroke="{color}" stroke-width="0.06"/>')
            out.append(f'<text x="{box[0]}" y="{box[1] + 0.8 * h}" font-size="{FS}" font-family="DejaVu Sans, sans-serif" '
                       f'font-weight="bold" fill="{color}" stroke="#fff" stroke-width="0.16" paint-order="stroke">{text}</text>')
        return "".join(out)

    viewbox = f'{x0} {HEIGHT - y1} {x1 - x0} {y1 - y0}'
    w, h = int((x1 - x0) * scale), int((y1 - y0) * scale)
    for name, layers in (("F", ["F"]), ("In2", ["In2"]), ("B", ["B"]), ("all", ["B", "In2", "F"])):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{viewbox}" width="{w}" height="{h}">'
               f'<rect x="{x0}" y="{HEIGHT - y1}" width="{x1 - x0}" height="{y1 - y0}" fill="#fff"/>'
               + "".join(body(l, svgs[l]) for l in layers) + outlined(name) + grid() + marks + tagged(name) + (labelled() if "--no-labels" not in sys.argv else "")
               + "</svg>")
        path = outdir / f"{name}.svg"
        path.write_text(svg)
        png = outdir / f"{name}.png"
        subprocess.run([CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                        f"--window-size={w},{h}", f"--screenshot={png}", f"--user-data-dir={outdir}/chrome-profile",
                        f"file://{path}"], capture_output=True, text=True, timeout=120)
        print(png)


if __name__ == "__main__":
    main()
