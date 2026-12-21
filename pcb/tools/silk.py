"""シルク: 部品番号の文字を置き直し、説明の文字を足す。

    hidden, failed = silk.apply(board, labels)   # board は pcb.Board。配置が全部済んでから

- 部品番号を出すのは、手で触る部品と IC だけ (KEEP の頭文字)。部品のまわりの空いた所を近い順に探して置く。
  置けなければ隠す (hidden に入る)。
- 抵抗・コンデンサなどの番号はシルクから外す (0402 が 1.1 mm おきに並ぶ所には入らない。実装は配置ファイルで行い、
  番号は F.Fab / B.Fab の図に残る)。
- labels は [(文字, x, y, 角度, 面)] (基板座標、文字の中心)。ほかの物に重なる行は置かずに failed に入れる。
- logos は [(画像, x, y, 幅, 角度, 面)]。pcb/lib/logo/ の画像をシルクの多角形にして置く (tools/logo.py)。
- 文字は高さ 1.0 mm、線 0.15 mm (製造先の下限。docs/spec.md 4.5 節)。
"""
import re

import pcbnew

import logo
import pcb

KEEP = ("J", "JP", "TP", "BT", "U")
SIZE, THICK = 1.0, 0.15
EDGE = 0.5           # 基板の縁から文字まで
PAD_GAP = 0.15       # はんだ面 (パッドの開口) から文字まで
SILK_GAP = 0.1       # ほかのシルクから文字まで
STEPS = (0.1, 0.25, 0.6, 1.0, 1.5, 2.0)


def _box(item, grow=0.0):
    b = item.GetBoundingBox()
    g = pcb.mm(grow)
    return (b.GetLeft() - g, b.GetTop() - g, b.GetRight() + g, b.GetBottom() + g)


def _hit(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


class Silk:
    def __init__(self, board):
        self.board = board
        self.taken = {"F": [], "B": []}       # 文字を置けない長方形 (KiCad の座標、nm)
        for ref in board.placed:
            fp = board.fps[ref]
            for pad in fp.Pads():
                for side, mask in (("F", pcbnew.F_Mask), ("B", pcbnew.B_Mask)):
                    if pad.IsOnLayer(mask) or pad.GetDrillSize().x > 0:
                        self.taken[side].append(_box(pad, PAD_GAP))
            for g in fp.GraphicalItems():
                side = {pcbnew.F_SilkS: "F", pcbnew.B_SilkS: "B"}.get(g.GetLayer())
                if side:
                    self.taken[side].append(_box(g, SILK_GAP))
        lo, hi = pcb.to_kicad(EDGE, pcb.HEIGHT - EDGE), pcb.to_kicad(pcb.WIDTH - EDGE, EDGE)
        self.inside = (lo.x, lo.y, hi.x, hi.y)

    def free(self, side, box):
        i = self.inside
        return i[0] <= box[0] and i[1] <= box[1] and box[2] <= i[2] and box[3] <= i[3] \
            and not any(_hit(box, t) for t in self.taken[side])

    def style(self, text):
        text.SetTextSize(pcbnew.VECTOR2I(pcb.mm(SIZE), pcb.mm(SIZE)))
        text.SetTextThickness(pcb.mm(THICK))
        text.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
        text.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)

    def place_ref(self, ref):
        """部品番号を、部品のまわりの空いた所 (近い順) に置く。置けたら True。"""
        fp = self.board.fps[ref]
        side = self.board.side(ref)
        field = fp.Reference()
        self.style(field)
        x0, y0, x1, y1 = self.board.courtyard(ref)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        for angle in (0, 90):
            field.SetTextAngleDegrees(angle)
            field.SetPosition(pcb.to_kicad(cx, cy))
            b = _box(field)
            w, h = pcbnew.ToMM(b[2] - b[0]), pcbnew.ToMM(b[3] - b[1])
            for step in STEPS:
                dx, dy = (x1 - x0) / 2 + w / 2 + step, (y1 - y0) / 2 + h / 2 + step
                slide_x = [0.0] + [s * k * 0.5 for k in range(1, int((x1 - x0) / 1.0) + 2) for s in (1, -1)]
                slide_y = [0.0] + [s * k * 0.5 for k in range(1, int((y1 - y0) / 1.0) + 2) for s in (1, -1)]
                spots = [(cx + s, cy + dy) for s in slide_x] + [(cx + s, cy - dy) for s in slide_x] \
                    + [(cx - dx, cy + s) for s in slide_y] + [(cx + dx, cy + s) for s in slide_y]
                for x, y in spots:
                    field.SetPosition(pcb.to_kicad(x, y))
                    if self.free(side, _box(field, SILK_GAP)):
                        self.taken[side].append(_box(field, SILK_GAP))
                        return True
        return False

    def label(self, text, x, y, angle, side):
        # 面に "!" を付けた行 ("F!") は、空きの判定をせずにその位置へ置く。判定は文字の行の箱 (高さ 1.7 mm) で見るので、
        # 字そのもの (高さ 1.0 mm) なら入る狭い所で使う。重なりは DRC のシルクの警告で確かめる
        force, side = side.endswith("!"), side[0]
        t = pcbnew.PCB_TEXT(self.board.board)
        t.SetText(text)
        t.SetLayer(pcbnew.F_SilkS if side == "F" else pcbnew.B_SilkS)
        self.style(t)
        t.SetMirrored(side == "B")
        t.SetTextAngleDegrees(angle)
        t.SetPosition(pcb.to_kicad(x, y))
        if not force and not self.free(side, _box(t, SILK_GAP)):
            return False
        self.taken[side].append(_box(t, SILK_GAP))
        self.board.board.Add(t)
        return True


def apply(board, labels=(), logos=()):
    """(置けずに隠した部品番号, 置けなかった labels の行)。logos は [(画像, x, y, 幅, 角度, 面)] (tools/logo.py)。"""
    s = Silk(board)
    for row in logos:                   # ロゴは決めた位置にそのまま置く。文字はそこを避ける
        for shape in logo.shapes(board.board, *row):
            s.taken[row[5]].append(_box(shape, SILK_GAP))
            board.board.Add(shape)
    failed = [row for row in labels if not s.label(*row[:5])]       # 説明の文字が先 (場所を決めてあるので)
    named = {row[5] for row in labels if len(row) > 5 and row not in failed}     # 6 番目に部品番号を書いた行は、その部品の番号の代わり
    hidden = []
    kind = lambda r: re.match(r"[A-Z]+", r).group()
    order = lambda r: (KEEP.index(kind(r)) if kind(r) in KEEP else 99, int(re.search(r"\d+", r).group()))
    for ref in sorted(board.placed, key=order):         # 手で触る部品から先に場所を取る
        field = board.fps[ref].Reference()
        if kind(ref) not in KEEP or ref in named:
            field.SetVisible(False)
        elif not s.place_ref(ref):
            field.SetVisible(False)
            hidden.append(ref)
    return hidden, failed
