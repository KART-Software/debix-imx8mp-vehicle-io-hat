"""ブロックの定義 (pcb/hat-v1/blocks/*.py) を基板に当てはめる。

ブロックのファイルには、回路図 (schematic) に加えて次を書く。座標はブロックの原点からの相対座標 (mm):

    PLACE  = {"U102": (x, y, 回転, "F" / "B"), ...}
    ROUTES = [("path", ネット, [点, ...], 幅, 層),
              ("via", ネット, 点) または ("via", ネット, 点, "big"),
              ("tap", "REF.pad", (dx, dy), 幅),            # パッドから (dx, dy) の所にビアを打ち、線で結ぶ
              ("link", ネット, 点, 点, 幅, 層), ...]       # ブロックの中だけ経路探索
    PORTS  = {ネット: (点, 層)}                            # ブロックの外へつなぐ端
    DEFER  = {ネット, ...}                                 # ブロックの中ではつなぎ切らないネット (幹線や電源の木に任せる)

点は (x, y)、"REF.pad" (パッドの中心)、("REF.pad", dx, dy) (パッドの中心からのずれ)、("abs", x, y) (基板座標) のどれか。
2 回使うブロックで、番号ごとに違う分は PLACE_N = {"3": {...}}、ROUTES_N = {"3": [...]} に書く (共通の表のあとに足す)。
PLACE の値も ("abs", x, y, 回転, 面) と書けば基板座標。
ネットは回路図に書いた名前 ("BUCK_SW"、"_cboot"、"+5V" など)。部品番号の {n} は、2 回使うブロックの番号に置き換わる。
層は F (部品面)、I (内層 2)、B (裏面)。
"""
import importlib
import math

import floorplan
import route

_SHEETS = {}


class Block:
    def __init__(self, module, sheet, n=""):
        self.name, self.sheet_name, self.n = module, sheet, n
        self.mod = importlib.import_module(module)
        if module not in _SHEETS:
            _SHEETS[module] = self.mod.schematic()
            _SHEETS[module].finish()
        self.sheet = _SHEETS[module]
        key = sheet.lower()
        self.ox, self.oy = floorplan.ORIGINS[key]
        self.place_table = {**getattr(self.mod, "PLACE", {}), **getattr(self.mod, "PLACE_N", {}).get(n, {})}
        self.routes = list(getattr(self.mod, "ROUTES", [])) + list(getattr(self.mod, "ROUTES_N", {}).get(n, []))
        self.defer = set(getattr(self.mod, "DEFER", ()))

    def ref(self, name):
        return name.replace("{n}", self.n)

    def refs(self):
        return {self.ref(p.ref) for p in self.sheet.parts}

    def net(self, board, local):
        """回路図に書いた名前から、基板のネット名へ。"""
        if local in ("GND", "+12V", "+5V", "+3V3"):
            return local
        for (ref, pin), name in self.sheet.nets().items():
            if name == local:
                return board.pad_net[(self.ref(ref), pin)]
        raise KeyError(f"{self.name}: ネット {local} が回路図に無い")

    def point(self, board, p):
        if isinstance(p, str):
            ref, num = p.split(".")
            return board.pad(self.ref(ref), num)
        if p[0] == "abs":
            return (round(p[1], 4), round(p[2], 4))
        if isinstance(p[0], str):
            ref, num = p[0].split(".")
            x, y = board.pad(self.ref(ref), num)
            return (round(x + p[1], 4), round(y + p[2], 4))
        return (round(self.ox + p[0], 4), round(self.oy + p[1], 4))

    def place(self, board):
        for name, row in self.place_table.items():
            if row[0] == "abs":
                x, y, rot, side = row[1:]
            else:
                x, y, rot, side = self.ox + row[0], self.oy + row[1], row[2], row[3]
            if "." in name:
                ref, num = name.split(".")
                board.place_pad(f"{self.ref(ref)}.{num}", x, y, rot, side)
            else:
                board.place(self.ref(name), x, y, rot, side)

    def missing(self, board):
        return sorted(r for r in self.refs() if r not in board.placed)

    def apply_routes(self, board, router, stop_on_error=True):
        """ROUTES を順に置く。失敗した行を [(行番号, 行, 理由)] で返す。"""
        failed = []
        for i, row in enumerate(self.routes):
            try:
                self._apply(board, router, row)
            except (route.RouteError, KeyError) as e:
                failed.append((i, row, str(e)))
                if stop_on_error:
                    break
        return failed

    def _apply(self, board, r, row):
        kind = row[0]
        if kind == "path":
            _, net, pts, width, layer = row
            r.path(self.net(board, net), [self.point(board, p) for p in pts], width, layer)
        elif kind == "via":
            x, y = self.point(board, row[2])
            r.via(self.net(board, row[1]), x, y, route.BIG_VIA if len(row) > 3 and row[3] == "big" else route.VIA)
        elif kind == "tap":
            _, pad, (dx, dy), width = row[:4]
            ref, num = pad.split(".")
            ref = self.ref(ref)
            net = board.pad_net[(ref, num)]
            x, y = board.pad(ref, num)
            end = (round(x + dx, 4), round(y + dy, 4))
            r.via(net, end[0], end[1], route.BIG_VIA if len(row) > 4 and row[4] == "big" else route.VIA)
            # パッドからビアへ: 縦横か 45° にそろわないときは、まっすぐ出てから斜めに入る
            d = min(abs(dx), abs(dy))
            mid = (round(end[0] - math.copysign(d, dx), 4), round(end[1] - math.copysign(d, dy), 4))
            r.path(net, [(x, y), mid, end], width, board.side(ref))
        elif kind == "link":
            _, net, a, b, width, layer = row[:6]
            opts = row[6] if len(row) > 6 else {}
            r.link(self.net(board, net), self.point(board, a), self.point(board, b), width, layer, **opts)
        else:
            raise KeyError(f"行の種類 {kind} が分からない")
