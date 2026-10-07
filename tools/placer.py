"""部品の配置を助ける道具: 占有マップと、小さな部品の自動配置。

座標はすべて基板座標 (部品面から見て左下が原点、X が右、Y が上、mm)。KiCad の座標との
変換は Frame が受け持つ。
"""
import math
import os

import pcbnew

RES = 0.1                                 # 占有マップの 1 マス [mm]
RAILS = {"GND", "+5V", "+3V3", "+12V"}

# 部品の高さ [mm] (フットプリント名の先頭で引く)
PART_HEIGHT = [("C_0402", 0.55), ("C_0603", 0.9), ("C_0805", 1.35), ("C_1206", 1.8), ("C_1210", 2.7),
               ("R_0402", 0.4), ("L_0402", 0.55), ("L_1206", 1.2), ("SOT-23", 1.45), ("SOT-553", 0.6),
               ("D_SOD-123F", 1.1), ("D_SMB", 2.45), ("Fuse_Littelfuse", 2.7), ("Diodes_PowerDI3333", 0.85),
               ("Texas_DRB0008A", 1.0), ("Texas_DDF0008A", 1.1), ("HTSSOP-38", 1.2), ("Texas_RJR0014A", 0.9),
               ("MicroCrystal_C7", 0.8), ("Battery_Seiko", 2.3), ("CP_Elec_6.3x7.7", 7.9), ("L_Wuerth_XHMI", 6.1),
               ("ublox_ZED", 2.6), ("ADS8688A_Module", 3.5), ("USB_C_Receptacle", 7.5), ("Harwin_Gecko", 5.0),
               ("SMA_Samtec", 3.2), ("PinHeader_1x06", 4.0), ("PinHeader_1x02", 6.0), ("TSSOP-8", 1.2), ("DFN-14", 0.9),
               ("Oscillator_SMD_SiT", 0.8), ("TestPoint", 0.0), ("SolderJumper", 0.0), ("MountingHole", 0.0),
               ("PinSocket", 6.35)]
# 足が基板を貫通するので両面を占有する部品
THROUGH = ("Harwin_Gecko", "USB_C_Receptacle", "PinHeader", "SMA_Samtec", "PinSocket")


def footprint_name(fp):
    return str(fp.GetFPID().GetLibItemName())


def part_height(fp):
    name = footprint_name(fp)
    for prefix, height in PART_HEIGHT:
        if name.startswith(prefix):
            return height
    raise KeyError(f"no height for footprint {name}")


class Frame:
    """基板座標と KiCad の座標の変換。origin は KiCad 上での基板の左上の角。"""

    def __init__(self, origin, width, height):
        self.ox, self.oy = origin
        self.width, self.height = width, height

    def xy(self, u, v):
        return pcbnew.VECTOR2I(pcbnew.FromMM(self.ox + u), pcbnew.FromMM(self.oy + self.height - v))

    def board_xy(self, point):
        return (round(pcbnew.ToMM(point.x) - self.ox, 4), round(self.oy + self.height - pcbnew.ToMM(point.y), 4))

    def courtyard(self, fp):
        """コートヤードの外接箱 (u0, v0, u1, v1)。"""
        poly = fp.GetCourtyard(pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd)
        box = poly.BBox() if poly.OutlineCount() else fp.GetBoundingBox(False)
        (u0, v1), (u1, v0) = self.board_xy(box.GetOrigin()), self.board_xy(box.GetEnd())
        return u0, v0, u1, v1

    def pad(self, board, name):
        ref, number = name.rsplit(".", 1)
        for pad in board.FindFootprintByReference(ref).Pads():
            if pad.GetNumber() == number:
                return self.board_xy(pad.GetPosition())
        raise KeyError(name)


def set_side(fp, back):
    if fp.IsFlipped() != back:
        fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)


class Occupancy:
    """部品面と裏面それぞれの、部品を置けない場所のマップ。裏面には高さの上限もある。

    マップは 1 行を 1 個の整数 (ビット列) で持つ。
    """

    def __init__(self, frame, holes, hole_keepout, edge, bottom_max, host_parts=(), stack=0.0, margin=1.0):
        self.frame = frame
        self.rows, self.cols = int(round(frame.height / RES)), int(round(frame.width / RES))
        self.bottom_max = bottom_max
        # ホスト基板の部品の上は、そのぶん低い部品しか置けない
        self.zones = [((p["x0"], p["y0"], p["x1"], p["y1"]), stack - p["top"] - margin) for p in host_parts
                      if stack - p["top"] - margin < bottom_max]
        n = int(round(edge / RES))
        full = (1 << self.cols) - 1
        border = ((1 << n) - 1) | (((1 << n) - 1) << (self.cols - n))
        base = []
        for r in range(self.rows):
            row = full if r < n or r >= self.rows - n else border
            v = (r + 0.5) * RES
            for hu, hv in holes:
                half = hole_keepout ** 2 - (v - hv) ** 2
                if half > 0:
                    c0 = max(0, int((hu - math.sqrt(half)) / RES))
                    c1 = min(self.cols, int(math.ceil((hu + math.sqrt(half)) / RES)))
                    row |= ((1 << (c1 - c0)) - 1) << c0
            base.append(row)
        self.used = {False: list(base), True: list(base)}

    def _span(self, rect):
        u0, v0, u1, v1 = rect
        r0, r1 = max(0, int(math.floor(v0 / RES + 1e-6))), min(self.rows, int(math.ceil(v1 / RES - 1e-6)))
        c0, c1 = max(0, int(math.floor(u0 / RES + 1e-6))), min(self.cols, int(math.ceil(u1 / RES - 1e-6)))
        return r0, r1, (((1 << (c1 - c0)) - 1) << c0 if c1 > c0 else 0)

    def limit(self, rect):
        """この範囲の裏面に置ける部品の高さ。"""
        u0, v0, u1, v1 = rect
        hits = [h for (a, b, c, d), h in self.zones if a < u1 and c > u0 and b < v1 and d > v0]
        return min(hits, default=self.bottom_max)

    def fits(self, rect, back, height=0.0):
        u0, v0, u1, v1 = rect
        if u0 < 0 or v0 < 0 or u1 > self.frame.width or v1 > self.frame.height:
            return False
        r0, r1, mask = self._span(rect)
        rows = self.used[back]
        if any(rows[r] & mask for r in range(r0, r1)):
            return False
        return not back or height <= self.limit(rect)

    def mark(self, rect, back, through=False):
        r0, r1, mask = self._span(rect)
        for side in ((False, True) if through else (back,)):
            rows = self.used[side]
            for r in range(r0, r1):
                rows[r] |= mask


def drilled_pads(frame, fp, margin=0.25):
    """穴のあるパッド (放熱ビアなど) の外接箱の一覧。反対の面にも銅が出るので、そこには部品を置けない。"""
    rects = []
    for pad in fp.Pads():
        if pad.GetDrillSize().x > 0:
            box = pad.GetBoundingBox()
            (u0, v1), (u1, v0) = frame.board_xy(box.GetOrigin()), frame.board_xy(box.GetEnd())
            rects.append((u0 - margin, v0 - margin, u1 + margin, v1 + margin))
    return rects


def sheet_of(ref):
    digits = "".join(c for c in ref if c.isdigit())
    return int(digits) // 100 if digits else -1


def find_target(frame, board, fp, placed, overrides):
    """自動配置する部品について (相手のパッドの位置, 自分側のパッド番号) を返す。決まらなければ None。

    信号線でつながる置き済みの部品 (IC を優先) を相手にする。信号線の相手がいないパスコンなどは、
    同じシートの IC・コネクタの、同じ電源のピンを相手にする。
    """
    ref = fp.GetReference()
    if ref in overrides:
        other = overrides[ref]
        if ":" in other:
            # "J901:/CAN1_H" の形は、その部品のうちそのネットのパッド
            owner, net = other.split(":", 1)
            other = next(f"{owner}.{p.GetNumber()}" for p in board.FindFootprintByReference(owner).Pads()
                         if p.GetNetname() == net)
        if "." not in other:
            # 部品名だけなら、その部品のパッドのうち自分とつながるもの (GND と電源は除く)
            mine = {p.GetNetname() for p in fp.Pads()}
            other = next(f"{other}.{p.GetNumber()}" for p in board.FindFootprintByReference(other).Pads()
                         if p.GetNetname() in mine and p.GetNetname().split("/")[-1] not in RAILS)
        owner, number = other.rsplit(".", 1)
        net = next(p.GetNetname() for p in board.FindFootprintByReference(owner).Pads() if p.GetNumber() == number)
        mine = [p.GetNumber() for p in fp.Pads() if p.GetNetname() == net]
        return frame.pad(board, other), (mine[0] if mine else next(iter(fp.Pads())).GetNumber())
    rank = {"U": 0, "Q": 1, "J": 2, "Y": 2}
    my_nets = {p.GetNetname(): p.GetNumber() for p in fp.Pads()
               if p.GetNetname() and not p.GetNetname().startswith("unconnected")}
    best = None
    for other in board.GetPads():
        net = other.GetNetname()
        if net not in my_nets:
            continue
        owner = other.GetParentFootprint().GetReference()
        if owner == ref or owner not in placed:
            continue
        short = net.split("/")[-1]
        rail = short in RAILS
        if short == "GND":
            continue
        if rail and (sheet_of(owner) != sheet_of(ref) or owner[0] not in "UJ"):
            continue
        key = (rail, rank.get(owner[0], 3), owner, other.GetNumber())
        if best is None or key < best[0]:
            best = (key, frame.board_xy(other.GetPosition()), my_nets[net])
    return (best[1], best[2]) if best else None


def auto_place(frame, occ, fp, target, own_pad, back, radius=12.0, step=0.25, gap=0.35):
    """fp を、own_pad が target のなるべく近くに来る空き場所に置く。置けたら True。

    gap は、まわりの部品とのあいだに空けておく幅 (配線とビアを通すため)。
    """
    height = part_height(fp)
    set_side(fp, back)
    options, candidates = {}, []
    n = int(radius / step)
    for rot in (0, 90, 180, 270):
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(frame.xy(0, 0))
        options[rot] = frame.courtyard(fp)
        pu, pv = next(frame.board_xy(p.GetPosition()) for p in fp.Pads() if p.GetNumber() == own_pad)
        # 部品の原点を格子に乗せる。距離は、自分のパッドから相手のパッドまで。
        # HAT_JITTER を与えると格子を少しずらす (配置をわずかに変えて自動配線を何通りか試すため)
        jitter = float(os.environ.get("HAT_JITTER", "0")) * 0.05
        u_base = round((target[0] - pu) / step) * step + jitter
        v_base = round((target[1] - pv) / step) * step + jitter
        for i in range(-n, n + 1):
            for j in range(-n, n + 1):
                u, v = u_base + i * step, v_base + j * step
                d = math.hypot(u + pu - target[0], v + pv - target[1])
                if d <= radius:
                    candidates.append((d, rot, u, v))
    candidates.sort(key=lambda c: c[0])
    for _, rot, u, v in candidates:
        b = options[rot]
        rect = (u + b[0] - gap, v + b[1] - gap, u + b[2] + gap, v + b[3] + gap)
        if occ.fits(rect, back, height):
            fp.SetOrientationDegrees(rot)
            fp.SetPosition(frame.xy(u, v))
            occ.mark((u + b[0], v + b[1], u + b[2], v + b[3]), back)
            return True
    return False
