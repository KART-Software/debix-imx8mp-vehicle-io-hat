"""銅箔どうしの間隔を調べる道具と、電源・GND のパッドを内層のベタにつなぐビアの自動配置。

座標はすべて基板座標 (placer.Frame と同じ、mm)。パッドは外接する長方形として扱うので、
丸いパッドや斜めのパッドに対しては安全側 (実際より広く避ける) になる。最終的な確認は KiCad の DRC で行う。
"""
import collections
import heapq
import itertools
import math

import pcbnew

CELL = 1.0             # 近くの物を探すための格子 [mm]
EPS = 0.005            # 丸め誤差ぶんの余裕
HOLE_KEEPOUT = 0.3     # 穴のまわりの、ほかのネットの銅箔を置かない幅 (route_board.hole_keepouts の領域と同じ四角形)
HOLE_TO_HOLE = 0.3     # 穴の壁どうし
SAME_NET_GAP = 0.1     # 同じネットのパッドとビアのあいだ (パッドの中にビアを打たない)
VIA = (0.5, 0.25)      # 信号のビアの (径, 穴) [mm]。穴 0.25 でアニュラリング 0.125 (JLCPCB など標準工程の下限)
COPPER = (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.In3_Cu, pcbnew.In4_Cu, pcbnew.B_Cu)


def point_segment(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def _cross(ax, ay, bx, by, cx, cy):
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def segment_segment(a, b, c, d):
    d1, d2 = _cross(*c, *d, *a), _cross(*c, *d, *b)
    d3, d4 = _cross(*a, *b, *c), _cross(*a, *b, *d)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 * d2 != 0 and d3 * d4 != 0:
        return 0.0
    return min(point_segment(*a, *c, *d), point_segment(*b, *c, *d),
               point_segment(*c, *a, *b), point_segment(*d, *a, *b))


def rect_point(rect, px, py):
    return math.hypot(max(rect[0] - px, 0.0, px - rect[2]), max(rect[1] - py, 0.0, py - rect[3]))


def segment_rect(a, b, rect):
    u0, v0, u1, v1 = rect
    if rect_point(rect, *a) == 0.0 or rect_point(rect, *b) == 0.0:
        return 0.0
    corners = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    return min(segment_segment(a, b, corners[i], corners[(i + 1) % 4]) for i in range(4))


def grow(rect, by):
    return (rect[0] - by, rect[1] - by, rect[2] + by, rect[3] + by)


Pad = collections.namedtuple("Pad", "kind rect layers net hole smd name")
# locked は「固定した線」(あとの自動配線や引き直しで動かさない) の意味。KiCad のロックは使わず (ロックした線は
# エディタで選んで動かせない)、配線・ビアの UUID を FIXED に覚える。route_board が基板ファイルの隣の一覧に書き出す
Via = collections.namedtuple("Via", "kind x y r drill net locked")
Track = collections.namedtuple("Track", "kind a b width layer net locked")
FIXED = set()


def uuid(item):
    """KiCad の配線・ビアの UUID (ファイルの (uuid "...") と同じ文字列)。"""
    return item.m_Uuid.AsString()


class Copper:
    """基板上の銅箔 (パッド、ビア、配線) の一覧。新しく置くビアや配線が規則に収まるかを調べる。"""

    def __init__(self, board, frame, mounting_holes=(), mounting_keepout=3.0, clearance=0.15, edge=0.3,
                 net_clearance=None):
        """net_clearance は、間隔を広く取るネット (RF など) の {ネット名: 間隔}。"""
        self.board, self.frame = board, frame
        self.clearance, self.edge = clearance + EPS, edge
        self.net_clearance = {net: c + EPS for net, c in (net_clearance or {}).items()}
        self.mounting, self.mounting_keepout = list(mounting_holes), mounting_keepout
        self.grid = collections.defaultdict(list)
        self.vias = []
        self.keepouts = []                   # 銅箔を置かない長方形 (u0, v0, u1, v1)
        # True なら、soft を渡した確認で固定した線 (locked が True のもの) もまたいでよいことにする (ビアは除く)
        self.soft_fixed = False
        self.pads = {}
        for pad in board.GetPads():
            item = self._pad(pad)
            if not item.layers and not item.hole:
                continue                     # はんだペースト用の開口だけのパッド
            self._register(item)
            area = lambda p: (p.rect[2] - p.rect[0]) * (p.rect[3] - p.rect[1])
            if item.layers and (item.name not in self.pads or area(item) > area(self.pads[item.name])):
                self.pads[item.name] = item
        for track in board.GetTracks():
            if track.GetClass() == "PCB_VIA":
                x, y = frame.board_xy(track.GetPosition())
                self._register(Via("via", x, y, pcbnew.ToMM(track.GetWidth(pcbnew.F_Cu)) / 2,
                                   pcbnew.ToMM(track.GetDrill()), track.GetNetname(), uuid(track) in FIXED))
            else:
                self._register(Track("track", frame.board_xy(track.GetStart()), frame.board_xy(track.GetEnd()),
                                     pcbnew.ToMM(track.GetWidth()), track.GetLayer(), track.GetNetname(),
                                     uuid(track) in FIXED))

    def _pad(self, pad):
        box = pad.GetBoundingBox()
        (u0, v1), (u1, v0) = self.frame.board_xy(box.GetOrigin()), self.frame.board_xy(box.GetEnd())
        x, y = self.frame.board_xy(pad.GetPosition())
        drill = pad.GetDrillSize()
        hole = None
        if drill.x > 0:
            dx, dy = pcbnew.ToMM(drill.x) / 2, pcbnew.ToMM(drill.y) / 2
            if round(pad.GetOrientationDegrees()) % 180 == 90:
                dx, dy = dy, dx
            hole = (x - dx, y - dy, x + dx, y + dy)
        layers = frozenset(layer for layer in COPPER if pad.IsOnLayer(layer))
        name = f"{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}"
        return Pad("pad", (u0, v0, u1, v1), layers, pad.GetNetname(), hole, drill.x == 0, name)

    def _bbox(self, item):
        if item.kind == "pad":
            return item.rect
        if item.kind == "via":
            return (item.x - item.r, item.y - item.r, item.x + item.r, item.y + item.r)
        half = item.width / 2
        return (min(item.a[0], item.b[0]) - half, min(item.a[1], item.b[1]) - half,
                max(item.a[0], item.b[0]) + half, max(item.a[1], item.b[1]) + half)

    def _cells(self, bbox, reach=0.0):
        for i in range(int(math.floor((bbox[0] - reach) / CELL)), int(math.floor((bbox[2] + reach) / CELL)) + 1):
            for j in range(int(math.floor((bbox[1] - reach) / CELL)), int(math.floor((bbox[3] + reach) / CELL)) + 1):
                yield i, j

    def _register(self, item):
        for cell in self._cells(self._bbox(item)):
            self.grid[cell].append(item)
        if item.kind == "via":
            self.vias.append(item)

    def _near(self, bbox, reach):
        seen = set()
        for cell in self._cells(bbox, reach):
            for item in self.grid.get(cell, ()):
                if id(item) not in seen:
                    seen.add(id(item))
                    yield item

    def _outside(self, x, y, reach):
        """基板の縁や取付穴に近すぎるか。"""
        m = self.edge + reach
        if not (m <= x <= self.frame.width - m and m <= y <= self.frame.height - m):
            return True
        return any(math.hypot(x - hx, y - hy) < self.mounting_keepout + reach for hx, hy in self.mounting)

    def _gap(self, net, other):
        return max(self.clearance, self.net_clearance.get(net, 0.0), self.net_clearance.get(other, 0.0))

    def via_ok(self, x, y, diameter, drill, net, soft=None):
        """soft に集合を渡すと、固定していないほかのネットの配線・ビアには当たってもよいことにし、
        当たった配線・ビアそのものを soft に入れる (どの配線をどければ通れるかを調べるため)。"""
        r = diameter / 2
        if self._outside(x, y, r) or any(rect_point(k, x, y) < r + EPS for k in self.keepouts):
            return False
        for item in self._near((x, y, x, y), r + 1.0):
            c = self._gap(net, item.net)
            if item.kind == "pad":
                d = rect_point(item.rect, x, y)
                if d < r + (c if item.net != net else SAME_NET_GAP):
                    return False
                if item.hole:
                    if rect_point(item.hole, x, y) < drill / 2 + HOLE_TO_HOLE \
                            or (item.net != net and rect_point(grow(item.hole, HOLE_KEEPOUT), x, y) < r + 0.03):
                        return False
            elif item.kind == "via":
                d = math.hypot(x - item.x, y - item.y)
                if d < (r + item.r + c if item.net != net else drill / 2 + item.drill / 2 + HOLE_TO_HOLE):
                    if soft is None or item.net == net or item.locked:
                        return False
                    soft.add(item)
            elif item.net != net and point_segment(x, y, *item.a, *item.b) < r + item.width / 2 + c:
                if soft is None or item.locked and not (self.soft_fixed and item.locked is True):
                    return False
                soft.add(item)
        return True

    def track_ok(self, a, b, width, layer, net, soft=None):
        half = width / 2
        # 基板の縁は両端で見れば足りる (基板は凸)。取付穴は線分の途中も見る
        if self._outside(*a, half) or self._outside(*b, half) \
                or any(point_segment(hx, hy, *a, *b) < self.mounting_keepout + half for hx, hy in self.mounting) \
                or any(segment_rect(a, b, k) < half + EPS for k in self.keepouts):
            return False
        bbox = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
        for item in self._near(bbox, half + 1.0):
            if item.net == net:
                continue
            c = self._gap(net, item.net)
            if item.kind == "pad":
                if layer in item.layers and segment_rect(a, b, item.rect) < half + c:
                    return False
                if item.hole and segment_rect(a, b, grow(item.hole, HOLE_KEEPOUT)) < half + 0.03:
                    return False
            elif item.kind == "via":
                if point_segment(item.x, item.y, *a, *b) < half + item.r + c:
                    if soft is None or item.locked:
                        return False
                    soft.add(item)
            elif item.layer == layer and segment_segment(a, b, item.a, item.b) < half + item.width / 2 + c:
                if soft is None or item.locked and not (self.soft_fixed and item.locked is True):
                    return False
                soft.add(item)
        return True

    def add_via(self, x, y, diameter, drill, net, locked=True):
        via = pcbnew.PCB_VIA(self.board)
        via.SetViaType(pcbnew.VIATYPE_THROUGH)
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        via.SetPosition(self.frame.xy(x, y))
        via.SetWidth(pcbnew.F_Cu, pcbnew.FromMM(diameter))
        via.SetDrill(pcbnew.FromMM(drill))
        via.SetNetCode(self.board.GetNetcodeFromNetname(net))
        if locked:
            FIXED.add(uuid(via))
        self.board.Add(via)
        self._register(Via("via", x, y, diameter / 2, drill, net, locked))

    def forget(self, item):
        """item (Track / Via) を一覧からだけ消す (基板はそのまま)。"""
        for cell in self._cells(self._bbox(item)):
            self.grid[cell] = [i for i in self.grid[cell] if i is not item]
        if item.kind == "via":
            self.vias = [v for v in self.vias if v is not item]

    def remove(self, item):
        """item (Track / Via) を一覧と基板から消す。"""
        self.forget(item)
        close = lambda p, q: math.hypot(p[0] - q[0], p[1] - q[1]) <= 0.002
        for track in list(self.board.GetTracks()):
            if track.GetNetname() != item.net:
                continue
            if item.kind == "via" and track.GetClass() == "PCB_VIA":
                if close(self.frame.board_xy(track.GetPosition()), (item.x, item.y)):
                    self.board.Remove(track)
                    return
            elif item.kind == "track" and track.GetClass() != "PCB_VIA" and track.GetLayer() == item.layer:
                a, b = self.frame.board_xy(track.GetStart()), self.frame.board_xy(track.GetEnd())
                if (close(a, item.a) and close(b, item.b)) or (close(a, item.b) and close(b, item.a)):
                    self.board.Remove(track)
                    return

    def add_track(self, a, b, width, layer, net, locked=True):
        track = pcbnew.PCB_TRACK(self.board)
        track.SetStart(self.frame.xy(*a))
        track.SetEnd(self.frame.xy(*b))
        track.SetWidth(pcbnew.FromMM(width))
        track.SetLayer(layer)
        track.SetNetCode(self.board.GetNetcodeFromNetname(net))
        if locked:
            FIXED.add(uuid(track))
        self.board.Add(track)
        self._register(Track("track", tuple(a), tuple(b), width, layer, net, locked))

    def track_ends(self, x, y, layer, net, reach=0.01):
        """(x, y) に端のある、同じネット・同じ層の線の、反対側の端の一覧。"""
        found = []
        for item in self._near((x, y, x, y), reach):
            if item.kind == "track" and item.net == net and item.layer == layer:
                found += [there for here, there in ((item.a, item.b), (item.b, item.a))
                          if math.hypot(here[0] - x, here[1] - y) <= reach]
        return found

    def sharp(self, a, b, layer, net):
        """a から b へ引く線が、a か b に端のある同じネットの線と 90° 未満の V を作るか (重なって折り返す 0° も含む)。

        V の内側の細い溝はエッチング液が残りやすい (アシッドトラップ)。パッドの中心から 2 つのビアへ出す線や、
        隣り合う足を 1 つのビアに集める線がこうなりやすい。
        """
        for p, q in ((a, b), (b, a)):
            dx, dy = q[0] - p[0], q[1] - p[1]
            if any(dx * (t[0] - p[0]) + dy * (t[1] - p[1]) > 1e-9 for t in self.track_ends(*p, layer, net)):
                return True
        return False

    def reaches_via(self, pad, within=2.0):
        """pad から同じネットの線をたどって within [mm] 以内に、ビアか挿入部品の足があるか (既に内層へ落ちているか)。"""
        def stop(p):
            return any(item.net == pad.net and (item.kind == "via" and math.hypot(item.x - p[0], item.y - p[1]) <= item.r
                                                 or item.kind == "pad" and item.hole and rect_point(item.rect, *p) == 0.0)
                       for item in self._near((*p, *p), 0.0))

        todo, seen = [], set()
        cx, cy = (pad.rect[0] + pad.rect[2]) / 2, (pad.rect[1] + pad.rect[3]) / 2
        for item in self._near(pad.rect, 0.0):
            if item.kind == "track" and item.net == pad.net and item.layer in pad.layers \
                    and segment_rect(item.a, item.b, pad.rect) == 0.0:
                for p in (item.a, item.b):
                    heapq.heappush(todo, (math.hypot(p[0] - cx, p[1] - cy), p, item.layer))
        while todo:
            d, p, layer = heapq.heappop(todo)
            key = (round(p[0], 3), round(p[1], 3), layer)
            if d > within or key in seen:
                continue
            seen.add(key)
            if stop(p):
                return True
            for there in self.track_ends(*p, layer, pad.net):
                heapq.heappush(todo, (d + math.hypot(there[0] - p[0], there[1] - p[1]), there, layer))
        return False

    def fanout(self, nets, diameter=VIA[0], drill=VIA[1], max_width=0.3, reach=2.5, step=0.1, skip=(), more=None, only=None):
        """nets のパッド (表面実装) それぞれを、すぐ横のビアで内層のベタにつなぐ。

        近くに同じネットのビアが既にあれば、それに相乗りする。つなげなかったパッドの名前の一覧を返す。
        細いパッド (IC の足) から先に処理する。more は、ビアを多く打つパッドの {パッド名: 個数}
        (電流や熱を逃がしたい所)。only を与えると、そのパッド名だけを対象にする。
        固定配線で既に近くのビアへつながっているパッドは飛ばす (同じ道を 2 本引くことになる)。
        パッドとビアを結ぶ線は、そこに端のある線と鋭角の V を作らない向きを選ぶ (無いときだけ V を許す)。
        """
        # 放熱ビア付きの放熱パッドは、フットプリントのビアで既にベタにつながっている
        drilled = {self._pad(pad).name for pad in self.board.GetPads() if pad.GetDrillSize().x > 0}
        todo = []
        for pad in self.board.GetPads():
            if pad.GetNetname() in nets and pad.GetDrillSize().x == 0:
                item = self._pad(pad)
                if item.name not in skip and item.name not in drilled and (only is None or item.name in only):
                    todo.append(item)
        todo.sort(key=lambda p: (min(p.rect[2] - p.rect[0], p.rect[3] - p.rect[1]), p.name))
        pending, served = [], set()

        def geometry(pad):
            u0, v0, u1, v1 = pad.rect
            cx, cy, hw, hh = (u0 + u1) / 2, (v0 + v1) / 2, (u1 - u0) / 2, (v1 - v0) / 2
            layer = pcbnew.F_Cu if pcbnew.F_Cu in pad.layers else pcbnew.B_Cu
            return cx, cy, hw, hh, layer, max(0.15, min(max_width, 2 * min(hw, hh)))

        for pad in todo:
            cx, cy, hw, hh, layer, width = geometry(pad)
            if pad.name not in (more or {}) and self.reaches_via(pad):
                served.add(pad.name)
                continue
            options = []
            # 既にあるビアに相乗りする (少しだけ優先)
            for via in self.vias:
                d = math.hypot(via.x - cx, via.y - cy)
                if via.net == pad.net and d <= reach:
                    options.append((d - 0.3, via.x, via.y, False))
            # 新しいビア: パッドの長手方向を少し優先する
            for k in range(24):
                dx, dy = math.cos(math.radians(15 * k)), math.sin(math.radians(15 * k))
                leave = min(hw / abs(dx) if abs(dx) > 1e-9 else 1e9, hh / abs(dy) if abs(dy) > 1e-9 else 1e9)
                across = abs(dy) if hw > hh * 1.3 else abs(dx) if hh > hw * 1.3 else 0.0
                d = leave + diameter / 2 + SAME_NET_GAP + EPS
                while d <= leave + reach:
                    options.append((d + 0.3 * across, cx + d * dx, cy + d * dy, True))
                    d += step
            # 大きなパッド (電源まわりのコンデンサなど) には 2 個打つ
            wanted, used = (more or {}).get(pad.name, 2 if 2 * min(hw, hh) >= 0.9 else 1), []
            # 1 周目は鋭角の V を作らない向きだけ。1 つも打てなかったときだけ、2 周目で V を許す
            for strict in (True, False):
                for _, x, y, new in sorted(options):
                    if len(used) == wanted:
                        break
                    if any(math.hypot(x - ux, y - uy) < 0.9 for ux, uy in used):
                        continue
                    if strict and self.sharp((cx, cy), (x, y), layer, pad.net):
                        continue
                    if new and not self.via_ok(x, y, diameter, drill, pad.net):
                        continue
                    # IC の足のあいだを抜ける所は、線を最小幅まで細くしてみる
                    w = next((w for w in sorted({width, 0.15}, reverse=True)
                              if self.track_ok((cx, cy), (x, y), w, layer, pad.net)), None)
                    if w is None:
                        continue
                    if new:
                        self.add_via(x, y, diameter, drill, pad.net)
                    self.add_track((cx, cy), (x, y), w, layer, pad.net)
                    used.append((x, y))
                if used:
                    break
            if used:
                served.add(pad.name)
            else:
                pending.append(pad)
        # まっすぐな 1 本で届く場所が無かったパッド: 近くの同じネットのビア、挿入部品の足 (放熱パッドのビアも含む)、
        # 同じ面のビア付きのパッドまで、曲がった線で探す。ビアを全部打ってからにする (ビアの無いパッドどうしを
        # つないでも、内層にはつながらない)。つながったパッドは次のパッドの相手になれるので、2 周する
        failed = []
        for round_ in range(2):
            still = []
            for pad in pending:
                cx, cy, hw, hh, layer, width = geometry(pad)
                near = [(math.hypot(v.x - cx, v.y - cy), (v.x, v.y, [layer])) for v in self.vias if v.net == pad.net]
                near += [(rect_point(p.rect, cx, cy), p.name) for p in self.pads.values()
                         if p.net == pad.net and p.name != pad.name
                         and (p.hole or (layer in p.layers and p.name in served))]
                if any(self.route(pad.net, pad.name, goal, w, [layer], margin=2.5, limit=40000)
                       for w in sorted({width, 0.15}, reverse=True)
                       for d, goal in sorted(near, key=lambda n: n[0])[:4] if d <= 6.0):
                    served.add(pad.name)
                else:
                    still.append(pad)
            pending = still
            if not pending:
                break
        return [pad.name for pad in pending]

    # ---- 太い配線の経路探索 ----

    def _end(self, where, layers):
        """パッド名、(x, y)、(x, y, 層の一覧) のどれかを、(x, y, 到達とみなす範囲, 使える層) にする。"""
        if not isinstance(where, str) and len(where) == 3:
            return where[0], where[1], None, [layer for layer in layers if layer in where[2]]
        if isinstance(where, str):
            pad = self.pads[where]
            u0, v0, u1, v1 = pad.rect
            cx, cy, hw, hh = (u0 + u1) / 2, (v0 + v1) / 2, (u1 - u0) / 4, (v1 - v0) / 4
            return cx, cy, (cx - hw, cy - hh, cx + hw, cy + hh), [layer for layer in layers if layer in pad.layers]
        x, y = where
        return x, y, None, [layers[0]]

    def route(self, net, start, goal, width, layers, via=(0.9, 0.5), margin=6.0, turn=0.3, via_cost=4.0,
              other_layer=1.3, limit=1500000, locked=True, probe=False, cross_cost=3.0, sharp_cost=3.0, commit=True):
        """net の配線を start から goal まで、幅 width で引く。引けたら True。

        start と goal はパッド名 ("F101.1") か座標。layers は使ってよい層で、先頭を優先する。
        格子の上を 45 度刻みで探し、見つけた経路を実際の幅で確かめてから基板に足す。確かめて通らなかった
        点は避けて探し直す。曲がりは 90° まで (鋭角に折れない)。始点・終点で、そこに端のある同じネットの線と
        鋭角の V を作る向きは sharp_cost [mm 相当] だけ高くつける。

        probe=True のときは引かずに調べるだけ。固定していないほかのネットの配線をまたいでよいことにして
        経路を探し、またいだ配線・ビア (Track / Via) の集合を返す (経路が無ければ None)。cross_cost は 1 本
        またぐごとの罰 [mm 相当] (大きくすると、またぐ本数が最少の経路を探す)。
        commit=False のときは基板に足さず、見つけた経路 ([(点, 点, 層)], [ビアの点]) を返す (無ければ None)。
        """
        # 格子は始点に合わせるので、細いパッド (IC の足) の側から出発する。終点は格子が少しずれても入れる。
        narrow = lambda name: min(self.pads[name].rect[2] - self.pads[name].rect[0],
                                  self.pads[name].rect[3] - self.pads[name].rect[1])
        if isinstance(start, str) and isinstance(goal, str) and narrow(goal) < narrow(start):
            start, goal = goal, start
        sx, sy, _, start_layers = self._end(start, layers)
        gx, gy, goal_rect, goal_layers = self._end(goal, layers)
        # 格子の点で調べるので、点と点のあいだのぶん広めに見る。細い線の短い区間は格子を細かくして、
        # 0.5 mm ピッチの足のあいだのような狭い所を通れるようにする。
        if width <= 0.2 and math.hypot(gx - sx, gy - sy) <= 8.0:
            g, disc, limit = 0.05, width + 0.04, limit * 4      # 格子が細かいぶん、調べる点の上限も増やす
        else:
            g, disc = max(0.1, min(0.25, width / 2)), width + 0.06
            # 格子を基板の 0.1 mm の目に合わせる (ヘッダのピンのあいだのような隙間の真ん中に点が来るように)。
            # 始点は格子の点にずれるが、パッドの中には収まる。座標で与えた始点 (経由点。前の区間の終点) はずらさない
            # (ずらすと、前の区間の線と 0.05 mm ずれて並ぶ継ぎ目になる)
            if isinstance(start, str):
                sx, sy = round(sx / g) * g, round(sy / g) * g
        box = (min(sx, gx) - margin, min(sy, gy) - margin, max(sx, gx) + margin, max(sy, gy) + margin)
        free, via_free, crossed = {}, {}, {}
        moves = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]

        def ends_at(x, y):
            """(x, y) に端のある同じネットの線の、その端から見た向き (層ごと)。"""
            found = collections.defaultdict(list)
            for item in self._near((x, y, x, y), g):
                if item.kind == "track" and item.net == net:
                    for here, there in ((item.a, item.b), (item.b, item.a)):
                        d = math.hypot(there[0] - here[0], there[1] - here[1])
                        if d > 1e-9 and math.hypot(here[0] - x, here[1] - y) <= g:
                            found[item.layer].append(((there[0] - here[0]) / d, (there[1] - here[1]) / d))
            return found

        # 始点・終点に端のある線と鋭角の V を作る向きに出る (入る) 一歩は高くつける (パッドの中心から 2 本目の線を
        # 出すとき、ビアに 2 本目の線を入れるとき、経由点で折り返すとき)
        start_ends, goal_ends = ends_at(sx, sy), ends_at(gx, gy) if goal_rect is None else {}
        acute = lambda ends, dx, dy: any(dx * ex + dy * ey > 1e-6 for ex, ey in ends)

        def at(i, j):
            return sx + i * g, sy + j * g

        def is_free(i, j, layer):
            key = (i, j, layer)
            if key not in free:
                x, y = at(i, j)
                hit = set() if probe else None
                free[key] = (i, j) == (0, 0) or (box[0] <= x <= box[2] and box[1] <= y <= box[3]
                                                 and self.track_ok((x, y), (x, y), disc, layer, net, hit))
                crossed[key] = hit or ()
            return free[key]

        def can_via(i, j):
            if (i, j) not in via_free:
                hit = set() if probe else None
                via_free[(i, j)] = self.via_ok(*at(i, j), via[0] + 2 * (disc - width), via[1], net, hit)
                crossed[(i, j)] = hit or ()
            return via_free[(i, j)]

        def done(i, j, layer):
            if layer not in goal_layers:
                return False
            x, y = at(i, j)
            return rect_point(goal_rect, x, y) == 0.0 if goal_rect else math.hypot(x - gx, y - gy) <= g * 0.75

        def remaining(i, j):
            dx, dy = abs(at(i, j)[0] - gx), abs(at(i, j)[1] - gy)
            return max(dx, dy) + 0.4142 * min(dx, dy)

        def search():
            counter = itertools.count()
            heap, best, parent = [], {}, {}
            for layer in start_layers:
                state = (0, 0, layer, 8)
                best[state] = 0.0
                heapq.heappush(heap, (remaining(0, 0), next(counter), 0.0, state))
            while heap and len(best) < limit:
                _, _, cost, state = heapq.heappop(heap)
                if cost > best.get(state, 1e18):
                    continue
                i, j, layer, heading = state
                if done(i, j, layer):
                    nodes = []
                    while state is not None:
                        nodes.append(state)
                        state = parent.get(state)
                    return nodes[::-1]
                options = []
                for k, (di, dj) in enumerate(moves):
                    bend = 0 if heading == 8 else min((k - heading) % 8, (heading - k) % 8)
                    if bend > 2 or not is_free(i + di, j + dj, layer):
                        continue
                    step = g * math.hypot(di, dj) * (1.0 if layer == layers[0] else other_layer)
                    if crossed.get((i + di, j + dj, layer)):
                        step += cross_cost   # ほかの配線をまたぐ所は高くつける (またぐ本数を減らす)
                    n = math.hypot(di, dj)
                    if (i, j) == (0, 0) and heading == 8 and acute(start_ends.get(layer, ()), di / n, dj / n) \
                            or goal_ends and done(i + di, j + dj, layer) and acute(goal_ends.get(layer, ()), -di / n, -dj / n):
                        step += sharp_cost
                    # 曲がりに罰を付けないときは向きを状態に入れない (長い線で調べる状態の数を 1/9 にする)
                    options.append((cost + step + turn * bend, (i + di, j + dj, layer, k if turn > 0 else 8)))
                if (i, j) != (0, 0) or len(start_layers) > 1:
                    for other in layers:
                        if other != layer and is_free(i, j, other) and can_via(i, j):
                            options.append((cost + via_cost, (i, j, other, 8)))
                for new_cost, new_state in options:
                    if new_cost < best.get(new_state, 1e18):
                        best[new_state] = new_cost
                        parent[new_state] = state
                        heapq.heappush(heap, (new_cost + remaining(new_state[0], new_state[1]), next(counter),
                                              new_cost, new_state))
            return None

        for _ in range(25):
            nodes = search()
            self.explored = [at(i, j) + (layer,) for (i, j, layer), ok in free.items() if ok]   # 調査用
            if nodes is None:
                return None if probe or not commit else False
            if probe:
                victims = set()
                for a, b in zip(nodes, nodes[1:] + nodes[-1:]):
                    victims.update(crossed.get(a[:3], ()))
                    if a[2] != b[2]:
                        victims.update(crossed.get(a[:2], ()))
                self.probed = [at(n[0], n[1]) for n in nodes]      # 見つけた経路の格子の点 (長さを見るため)
                return victims
            # 実際の幅で 1 歩ずつ確かめる。通らない点は使えない点として覚えて、探し直す。
            bad = False
            for a, b in zip(nodes, nodes[1:]):
                if a[2] != b[2]:
                    if not self.via_ok(*at(a[0], a[1]), via[0], via[1], net):
                        via_free[(a[0], a[1])] = False
                        bad = True
                        self.last_failure = ("via", at(a[0], a[1]))
                elif not self.track_ok(at(a[0], a[1]), at(b[0], b[1]), width, a[2], net):
                    free[b[:3]] = False
                    if a[:2] != (0, 0):
                        free[a[:3]] = False
                    bad = True
                    self.last_failure = ("track", at(a[0], a[1]), at(b[0], b[1]), a[2])
            last = at(nodes[-1][0], nodes[-1][1])
            tail = goal_rect is None and math.hypot(last[0] - gx, last[1] - gy) > 1e-6
            if tail and not self.track_ok(last, (gx, gy), width, nodes[-1][2], net):
                free[nodes[-1][:3]] = False
                bad = True
            if not bad:
                break
        else:
            return False if commit else None
        # 同じ向きに続く点をまとめて線分にする。層が変わる所はビア。
        # (向きは座標の差で見る。状態の向きの欄は、曲がりに罰を付けないときは使っていない)
        def direction(a, b):
            return (b[0] > a[0]) - (b[0] < a[0]), (b[1] > a[1]) - (b[1] < a[1])

        tracks, vias, run = [], [], [nodes[0]]
        for node in nodes[1:]:
            if node[2] != run[-1][2]:
                tracks.append(run)
                vias.append(at(node[0], node[1]))
                run = [node]
            elif len(run) >= 2 and direction(run[-2], run[-1]) == direction(run[-1], node):
                run[-1] = node
            else:
                run.append(node)
        tracks.append(run)
        segments = []
        for run in tracks:
            points = [at(n[0], n[1]) for n in run]
            segments += [(a, b, run[0][2]) for a, b in zip(points, points[1:])]
        if tail:
            segments.append((last, (gx, gy), nodes[-1][2]))
        if not commit:
            return segments, vias
        for x, y in vias:
            self.add_via(x, y, via[0], via[1], net, locked)
        for a, b, layer in segments:
            self.add_track(a, b, width, layer, net, locked)
        return True

    # ---- まとめて引く ----

    def routed_nets(self):
        """既に配線かビアのあるネット。"""
        return {item.net for items in self.grid.values() for item in items if item.kind != "pad"}

    @staticmethod
    def _tree(points):
        """点の集まりを最短でつなぐ枝の一覧 [(長さ, i, j)] (最小全域木)。"""
        if len(points) < 2:
            return []
        inside, edges = {0}, []
        dist = {i: (math.hypot(points[i][0] - points[0][0], points[i][1] - points[0][1]), 0)
                for i in range(1, len(points))}
        while dist:
            i = min(dist, key=lambda k: dist[k][0])
            d, j = dist.pop(i)
            edges.append((d, j, i))
            inside.add(i)
            for k in dist:
                new = math.hypot(points[k][0] - points[i][0], points[k][1] - points[i][1])
                if new < dist[k][0]:
                    dist[k] = (new, i)
        return edges

    def short_links(self, widths, skip, max_length=4.6, via=VIA, locked=True, min_length=0.0, done=None):
        """まだ何も引いていないネットの、近いパッドどうし (min_length より長く max_length 以内) を先につなぐ。

        IC の足と、その真裏や隣に置いた受動部品をつなぐ短い線が対象。自動配線に任せると、
        まわりが埋まったあとで引けなくなることがある。(引けた数, 引けなかった数) を返す。
        done は飛ばすネット (省略すると、既に配線のあるネット)。
        """
        if done is None:
            done = self.routed_nets()
        by_net = collections.defaultdict(list)
        for pad in self.pads.values():
            if pad.net and pad.net not in skip and pad.net not in done and not pad.net.startswith("unconnected"):
                by_net[pad.net].append(pad)
        jobs = []
        for net, pads in by_net.items():
            centres = [((p.rect[0] + p.rect[2]) / 2, (p.rect[1] + p.rect[3]) / 2) for p in pads]
            jobs += [(d, net, pads[i], pads[j]) for d, i, j in self._tree(centres) if min_length < d <= max_length]
        ok = failed = 0
        for d, net, a, b in sorted(jobs, key=lambda job: (job[0], job[1])):
            first = pcbnew.F_Cu if pcbnew.F_Cu in a.layers else pcbnew.B_Cu
            layers = [first, pcbnew.B_Cu if first == pcbnew.F_Cu else pcbnew.F_Cu]
            if self.route(net, a.name, b.name, widths.get(net, 0.15), layers, via=via, margin=2.5, limit=30000,
                          locked=locked):
                ok += 1
            else:
                failed += 1
        return ok, failed

    def power_tree(self, net, layer, width):
        """net のビアと挿入部品の足を、layer の上で木の形につなぐ。(引けた数, 引けなかった数) を返す。"""
        points = [(v.x, v.y) for v in self.vias if v.net == net]
        points += [((p.rect[0] + p.rect[2]) / 2, (p.rect[1] + p.rect[3]) / 2) for p in self.pads.values()
                   if p.net == net and p.hole]
        ok = failed = 0
        others = [l for l in (pcbnew.B_Cu, pcbnew.F_Cu) if l != layer]
        for d, i, j in sorted(self._tree(points)):
            a, b = points[i], points[j]
            if self.route(net, (a[0], a[1], [layer]), (b[0], b[1], [layer]), width, [layer], margin=4.0, limit=60000):
                ok += 1
            # その層が塞がっていれば、表裏の層も使って (ビアは幹線より細い) つなぐ。枝が切れたままだと、
            # 自動配線が表裏に細い線で引くか、残る
            elif self.route(net, (a[0], a[1], [layer, *others]), (b[0], b[1], [layer, *others]), min(width, 0.3),
                            [layer, *others], via=VIA, margin=8.0, limit=600000):
                ok += 1
            else:
                failed += 1
        return ok, failed
