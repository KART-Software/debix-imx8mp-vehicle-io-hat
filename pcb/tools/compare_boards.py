"""修正前・修正後の部分図を並べた 1 枚の画像を作る (行ごとに基板と範囲を指定できる)。

    python3 pcb/tools/compare_boards.py <spec.json> <出力 png> [層 all|B|F|In2] [--cols=2]

spec.json: [{"title": 見出し, "before": pcb, "after": pcb, "box": [x0, y0, x1, y1], "nets": "NET[=札],NET",
             "refs": "部品番号の正規表現" (省略可), "label_size": 札の文字の高さ mm (省略可),
             "labels": false で札なし (省略可), "scale": 1 mm あたりの画素数 (省略可), "before_label" / "after_label": 見出しの下の小見出し (省略可)}, ...]

修正前の基板は git から取り出しておく (例: git show HEAD~1:pcb/hat-v1/board/vehicle-io-hat.kicad_pcb > out/old/vehicle-io-hat.kicad_pcb)。
図は pcb/tools/render.py で描く (強調したネットだけを層の色で濃く、ほかは薄く)。途中の画像は out/compare/<出力名>/ に置く。
"""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

spec_path, out = sys.argv[1:3]
layer = sys.argv[3] if len(sys.argv) > 3 and not sys.argv[3].startswith("--") else "all"
cols = int(next((a[7:] for a in sys.argv if a.startswith("--cols=")), 2))
here = Path(__file__).resolve().parent
work = here.parents[1] / "out" / "compare" / Path(out).stem
AREAS = json.loads(Path(spec_path).read_text())


def render(job):
    tag, pcb, area = job
    pcb = str(Path(pcb).resolve())
    d = work / tag
    x0, y0, x1, y1 = area["box"]
    scale = area.get("scale") or max(30, min(80, int(470 / (x1 - x0))))
    subprocess.run(["python3", str(here / "render.py"), pcb, str(d), str(x0), str(y0), str(x1), str(y1), "--scale", str(scale),
                    "--highlight", area["nets"]] + ([] if area.get("labels", True) else ["--no-labels"])
                   + (["--label-refs", area["refs"]] if area.get("refs") else [])
                   + (["--label-size", str(area["label_size"])] if area.get("label_size") else []),
                   capture_output=True, text=True)
    return d / f"{layer}.png"


jobs = []
for k, area in enumerate(AREAS):
    jobs += [(f"b{k}", area["before"], area), (f"a{k}", area["after"], area)]
with ThreadPoolExecutor(8) as pool:
    pngs = list(pool.map(render, jobs))

font = ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 24)
small = ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 20)
rows = []
for k, area in enumerate(AREAS):
    a, b = Image.open(pngs[2 * k]).convert("RGB"), Image.open(pngs[2 * k + 1]).convert("RGB")
    gap = 12
    w = a.width + b.width + gap
    lines, line = [], ""
    for ch in area["title"]:
        if font.getlength(line + ch) > w - 12:
            lines.append(line)
            line = ch.lstrip()
        else:
            line += ch
    lines.append(line)
    head = 32 * len(lines) + 32
    h = max(a.height, b.height) + head
    row = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(row)
    for k, text in enumerate(lines):
        d.text((6, 4 + 32 * k), text, fill="black", font=font)
    d.text((6, head - 28), area.get("before_label", "修正前"), fill="#555", font=small)
    d.text((a.width + gap + 6, head - 28), area.get("after_label", "修正後"), fill="#555", font=small)
    row.paste(a, (0, head))
    row.paste(b, (a.width + gap, head))
    rows.append(row)
margin = 28
col_rows = [[] for _ in range(cols)]
for k in sorted(range(len(rows)), key=lambda k: -rows[k].height):
    target = min(range(cols), key=lambda c: sum(r.height + margin for r in col_rows[c]))
    col_rows[target].append(rows[k])
for c in col_rows:
    c.sort(key=lambda r: rows.index(r))
col_rows = [c for c in col_rows if c]
col_w = [max(r.width for r in c) for c in col_rows]
col_h = [sum(r.height for r in c) + margin * (len(c) - 1) for c in col_rows]
img = Image.new("RGB", (sum(col_w) + margin * (len(col_rows) - 1) + 2 * margin, max(col_h) + 2 * margin), "white")
x = margin
for c, cw in zip(col_rows, col_w):
    y = margin
    for r in c:
        img.paste(r, (x, y))
        y += r.height + margin
    x += cw + margin
legend = "赤 = 部品面、緑 = 内層 2、青 = 裏面 (強調したネットだけ濃く)。白丸 = ビア。目盛りは mm"
framed = Image.new("RGB", (img.width, img.height + 34), "white")
framed.paste(img, (0, 0))
ImageDraw.Draw(framed).text((margin, img.height - 6), legend, fill="#333", font=small)
img = framed
img.save(out)
print(out, img.size)
