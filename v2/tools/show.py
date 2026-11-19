"""段階ごとの図を out/v2/ に出す。

    python3 v2/tools/show.py floorplan      # 割り付け: ブロックの範囲 (部品面・裏面)、通り道、面積の表
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "blocks")]

import floorplan  # noqa: E402
import pcb  # noqa: E402
from build_pcb import build as build_all  # noqa: E402


def build():
    return build_all()[0]

OUT = ROOT / "out" / "v2"
S = 15                      # 1 mm あたりの画素数
PAD = 40                    # 図のまわりの余白 [画素]
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"


def font(size, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, size)


class Panel:
    """基板 1 枚ぶんの図。基板座標で描く。"""

    def __init__(self, title, left=12.0):
        self.left = left            # 基板の西の外に見せる幅 [mm] (SMA の張り出し)
        self.w, self.h = int((pcb.WIDTH + left) * S) + 2 * PAD, int(pcb.HEIGHT * S) + 2 * PAD + 30
        self.img = Image.new("RGB", (self.w, self.h), "white")
        self.d = ImageDraw.Draw(self.img, "RGBA")
        self.d.text((PAD, 6), title, fill="black", font=font(22, True))
        self.rect((0, 0, pcb.WIDTH, pcb.HEIGHT), outline="black", width=3, radius=pcb.CORNER)
        for x in range(0, 66, 5):
            self.d.text((self.px(x) - 6, self.py(0) + 4), str(x), fill="#666", font=font(12))
        for y in range(0, 57, 5):
            self.d.text((self.px(0) - 22, self.py(y) - 8), str(y), fill="#666", font=font(12))
        for x, y in pcb.HOLES:
            r = 1.35 * S
            self.d.ellipse((self.px(x) - r, self.py(y) - r, self.px(x) + r, self.py(y) + r), outline="black", width=2)

    def px(self, x):
        return PAD + (x + self.left) * S

    def py(self, y):
        return 30 + PAD + (pcb.HEIGHT - y) * S

    def rect(self, r, fill=None, outline=None, width=1, radius=0):
        x0, y0, x1, y1 = r
        box = (self.px(x0), self.py(y1), self.px(x1), self.py(y0))
        if radius:
            self.d.rounded_rectangle(box, radius * S, fill=fill, outline=outline, width=width)
        else:
            self.d.rectangle(box, fill=fill, outline=outline, width=width)

    def label(self, r, text, size=14, fill="black", bold=False, anchor="center"):
        x0, y0, x1, y1 = r
        f = font(size, bold)
        lines = text.split("\n")
        heights = [f.getbbox(line)[3] + 3 for line in lines]
        y = self.py((y0 + y1) / 2) - sum(heights) / 2 if anchor == "center" else self.py(y1) + 2
        for line, h in zip(lines, heights):
            w = f.getlength(line)
            x = self.px((x0 + x1) / 2) - w / 2 if anchor == "center" else self.px(x0) + 3
            self.d.text((x, y), line, fill=fill, font=f)
            y += h

    def hatch(self, r, color, step=8):
        x0, y0, x1, y1 = (self.px(r[0]), self.py(r[3]), self.px(r[2]), self.py(r[1]))
        k = int(x0 - (y1 - y0))
        while k < x1:
            a = (max(k, x0), y0 + max(0, x0 - k))
            b = (min(k + (y1 - y0), x1), y0 + min(y1 - y0, x1 - k))
            if a[0] < b[0]:
                self.d.line((a, b), fill=color, width=1)
            k += step


def rgba(color, alpha):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5)) + (alpha,)


def height_limits():
    """裏面の高さが制限される範囲: [(長方形, 置ける高さ, DEBIX の部品名)]。"""
    mech = json.loads((ROOT / "mech" / "debix-infinity.json").read_text())
    names = {"COMPOUND": "HDMI", "2X20PIN": "J2", "2X15PIN": "LVDS ヘッダ", "SHELL": "オーディオ", "24PIN-FPC-PAIZUO": "FPC"}
    out = []
    for part in mech["parts"]:
        limit = floorplan.STACK - part["top"] - floorplan.MARGIN
        if part["x0"] < pcb.WIDTH and limit < floorplan.BOTTOM_MAX:
            r = (max(part["x0"], 0), max(part["y0"], 0), min(part["x1"], pcb.WIDTH), min(part["y1"], pcb.HEIGHT))
            out.append((r, round(limit, 2), names.get(part["name"], part["name"])))
    return out


def areas(board):
    """ブロックごとに、部品の外形 (コートヤード) の合計と、割り当てた面積。"""
    rows = []
    for name, blk in floorplan.BLOCKS.items():
        used = {"F": 0.0, "B": 0.0}
        count = {"F": 0, "B": 0}
        for ref, part in board.parts.items():
            if floorplan.SHEET_BLOCK.get(part["sheetname"]) != name:
                continue
            side = board.side(ref) if ref in board.placed else "F" if ref in floorplan.FRONT[name] else "B"
            x0, y0, x1, y1 = board.courtyard(ref)
            used[side] += (x1 - x0) * (y1 - y0)
            count[side] += 1
        given = {s: sum((r[2] - r[0]) * (r[3] - r[1]) for r in blk[s]) for s in "FB"}
        rows.append((blk["title"], count, used, given))
    return rows


def floorplan_figure():
    board = build()
    fixed = {ref: (board.courtyard(ref), board.side(ref), board.through(ref)) for ref in board.placed if not ref.startswith("H")}
    panels = []
    for side, title in (("F", "部品面 (上から見た図)"), ("B", "裏面 (上から透かして見た図)")):
        p = Panel(title)
        if side == "B":
            for r, limit, name in height_limits():
                p.rect(r, fill=(255, 235, 150, 90))
                p.hatch(r, (200, 150, 0, 160))
        for name, blk in floorplan.BLOCKS.items():
            for i, r in enumerate(blk[side]):
                p.rect(r, fill=rgba(blk["color"], 55), outline=rgba(blk["color"], 255), width=3)
        for ref, (r, s, through) in fixed.items():
            if s == side or through:
                p.rect(r, outline=(0, 0, 0, 255) if s == side else (90, 90, 90, 255), width=2)
                small = min(r[2] - r[0], r[3] - r[1]) < 6
                p.label(r, ref if s == side else f"{ref} (足)", size=11 if small else 13, fill="#222")
        for name, blk in floorplan.BLOCKS.items():
            for i, r in enumerate(blk[side]):
                if i == 0:
                    p.label(r, blk["title"], size=15, fill=blk["color"], bold=True, anchor="corner")
        if side == "B":
            for r, limit, name in height_limits():
                if r[2] - r[0] > 3:
                    p.label((r[0], r[1], r[2], r[1] + 2.4), f"{name}: {limit} mm まで", size=12, fill="#8a6100")
        panels.append(p.img)
    # 通り道
    p = Panel("ブロックのあいだの通り道 (緑 = 内層 2、青 = 裏面、赤 = 部品面)")
    for name, blk in floorplan.BLOCKS.items():
        for side in "FB":
            for r in blk[side]:
                p.rect(r, outline=rgba(blk["color"], 110), width=1)
    for ref, (r, s, through) in fixed.items():
        p.rect(r, outline=(120, 120, 120, 255), width=1)
        if min(r[2] - r[0], r[3] - r[1]) >= 5:
            p.label(r, ref, size=12, fill="#777")
    colors = {"I": "#2f9e44", "B": "#1c7ed6", "F": "#e03131"}
    for r in floorplan.VIA_FREE:
        p.hatch(r, (166, 30, 77, 200), step=6)
    notes = []
    for k, lane in enumerate(floorplan.LANES, start=1):
        x0, y0, x1, y1 = lane["rect"]
        p.rect(lane["rect"], fill=(60, 160, 80, 70), outline=(30, 110, 50, 255), width=2)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        a, b = ((x0 + 0.6, cy), (x1 - 0.6, cy)) if lane["dir"] == "EW" else ((cx, y0 + 0.6), (cx, y1 - 0.6))
        p.d.line((p.px(a[0]), p.py(a[1]), p.px(b[0]), p.py(b[1])), fill=(20, 90, 40, 255), width=3)
        tag = (x0 - 0.2, y1 - 2.0, x0 + 1.8, y1) if lane["dir"] == "NS" else (x0, y1 - 0.1, x0 + 2.0, y1 + 2.0)
        r = 0.95 * S
        tx, ty = p.px((tag[0] + tag[2]) / 2), p.py((tag[1] + tag[3]) / 2)
        p.d.ellipse((tx - r, ty - r, tx + r, ty + r), fill="white", outline="black", width=2)
        p.d.text((tx - 5, ty - 10), str(k), fill="black", font=font(15, True))
        notes.append((k, lane))
    legend = Image.new("RGB", (p.img.width + 760, p.img.height), "white")
    legend.paste(p.img, (0, 0))
    d = ImageDraw.Draw(legend)
    y = 60
    for k, lane in notes:
        d.text((p.img.width + 10, y), f"{k}. {lane['name']}", fill="black", font=font(17, True))
        y += 26
        for layer, use in lane["use"].items():
            d.rectangle((p.img.width + 22, y + 5, p.img.width + 36, y + 17), fill=colors[layer])
            text = {"I": "内層 2", "B": "裏面", "F": "部品面"}[layer] + ": " + use
            line = ""
            for ch in text:
                if font(14).getlength(line + ch) > 690:
                    d.text((p.img.width + 44, y), line, fill="#222", font=font(14))
                    y += 20
                    line = ""
                line += ch
            d.text((p.img.width + 44, y), line, fill="#222", font=font(14))
            y += 24
        if "rule" in lane:
            line = ""
            for ch in "決まり: " + lane["rule"]:
                if font(14).getlength(line + ch) > 700:
                    d.text((p.img.width + 22, y), line, fill="#a61e4d", font=font(14))
                    y += 20
                    line = ""
                line += ch
            d.text((p.img.width + 22, y), line, fill="#a61e4d", font=font(14))
            y += 24
        y += 10
    y += 6
    d.text((p.img.width + 10, y), "層の役割", fill="black", font=font(17, True))
    y += 26
    for text in floorplan.LAYERS.values():
        d.text((p.img.width + 22, y), text, fill="#222", font=font(14))
        y += 22
    blocks = Image.new("RGB", (panels[0].width + panels[1].width, panels[0].height), "white")
    blocks.paste(panels[0], (0, 0))
    blocks.paste(panels[1], (panels[0].width, 0))
    OUT.mkdir(parents=True, exist_ok=True)
    blocks.save(OUT / "floorplan_blocks.png")
    legend.save(OUT / "floorplan_lanes.png")
    print(OUT / "floorplan_blocks.png")
    print(OUT / "floorplan_lanes.png")
    print(f"{'ブロック':14s} {'部品面: 個数 外形 / 割当 (比)':>34s} {'裏面: 個数 外形 / 割当 (比)':>34s}")
    for title, count, used, given in areas(board):
        cells = []
        for s in "FB":
            ratio = f"{used[s] / given[s] * 100:3.0f}%" if given[s] else "  - "
            cells.append(f"{count[s]:3d} 個 {used[s]:5.0f} / {given[s]:5.0f} mm2 ({ratio})")
        print(f"{title:14s} {cells[0]:>34s} {cells[1]:>34s}")


if __name__ == "__main__":
    {"floorplan": floorplan_figure}[sys.argv[1]]()
