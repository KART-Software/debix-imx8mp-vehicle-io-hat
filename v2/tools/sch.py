"""回路図 (.kicad_sch) を直接書く。KiCad MCP サーバーは使わない。

考え方:
  - 部品を置くときに「このピンはこのネット」という意図 (nets) を書く。
  - 線 (wire) は格子の上の縦横の線分。線・ピン・ラベルが同じ点に触れていればつながる。
  - finish() が、線から求めたつながりを意図と突き合わせる。食い違い (短絡、分断、名前の無いネットへのラベル漏れ) は
    その場で SchError にする。
  - 線に触れていないピンは自動で始末する: 電源のネットなら電源記号、名前付きのネットなら短い線とラベル、
    None なら未接続の印。

ネットの名前:
  "GND" "+5V" など RAILS にあるもの   電源。電源記号でつながる (シートをまたいで共通)
  "_x" (下線で始まる)                  名前を付けない局所のネット。1 つの線のかたまりでなければならない
  それ以外                             名前付き。ラベルでつながる。ポート (port) にした名前はシートの外へ出る
  None                                 未接続

座標は 1.27 mm 格子の単位 (Pt)。内部では 1/100 mm の整数で持つ。
"""
import copy
import math
import re
import uuid
from pathlib import Path

from sexpr import Q, dump, find, first, parse

ROOT = Path(__file__).resolve().parents[2]
STOCK = Path("/usr/share/kicad/symbols")
LOCAL = {"hat": ROOT / "lib" / "hat.kicad_sym", "hat_modules": ROOT / "lib" / "hat_modules.kicad_sym"}
RAILS = ("GND", "+12V", "+5V", "+3V3")
NAMESPACE = uuid.UUID("6f1d7c0e-5a55-4d0b-9a40-debc00000002")
CHAR = 105          # 文字 1 つの幅のめやす [1/100 mm] (高さ 1.27 mm の文字)
DIRS = {"r": (1, 0), "l": (-1, 0), "u": (0, -1), "d": (0, 1)}


# 実装しない部品 (穴だけ残す)。J4: LVDS 液晶のバックライト用の 2 ピン。使うときだけ手で付ける (2026-12-20)
DNP = {"J4"}

class SchError(Exception):
    pass


def uid(*key):
    return str(uuid.uuid5(NAMESPACE, "/".join(str(k) for k in key)))


class Pt(tuple):
    """シート上の点 (1/100 mm の整数の組)。r/l/u/d は格子単位で動かした点を返す。"""

    def __new__(cls, x, y):
        return super().__new__(cls, (int(round(x)), int(round(y))))

    x = property(lambda self: self[0])
    y = property(lambda self: self[1])

    def move(self, dx, dy):
        return Pt(self[0] + dx * 127, self[1] + dy * 127)

    def r(self, n=1):
        return self.move(n, 0)

    def l(self, n=1):
        return self.move(-n, 0)

    def u(self, n=1):
        return self.move(0, -n)

    def d(self, n=1):
        return self.move(0, n)

    def go(self, direction, n=1):
        dx, dy = DIRS[direction]
        return self.move(dx * n, dy * n)


def G(gx, gy):
    """格子単位の座標から点を作る。"""
    return Pt(gx * 127, gy * 127)


def mm(v):
    return f"{v / 100:.2f}"


# ---------------------------------------------------------------- 記号ライブラリ

class Symbol:
    """ライブラリの記号 1 つ。tree は回路図に埋め込む形 (名前は "Lib:Name"、extends は展開済み)。"""

    def __init__(self, lib_id, tree):
        self.lib_id, self.tree = lib_id, tree
        self.pins = []          # {num, name, x, y, angle, type} (ライブラリ座標、1/100 mm、Y は上向き)
        boxes = []
        units = set()
        for sub in find(tree, "symbol"):
            m = re.match(r".*_(\d+)_(\d+)$", sub[1])
            units.add(int(m.group(1)))
            for pin in find(sub, "pin"):
                at = first(pin, "at")
                self.pins.append({"num": str(first(pin, "number")[1]), "name": str(first(pin, "name")[1]),
                                  "x": round(float(at[1]) * 100), "y": round(float(at[2]) * 100),
                                  "angle": int(float(at[3])) if len(at) > 3 else 0, "type": pin[1]})
            for rect in find(sub, "rectangle"):
                s, e = first(rect, "start"), first(rect, "end")
                boxes.append((float(s[1]) * 100, float(s[2]) * 100, float(e[1]) * 100, float(e[2]) * 100))
        if len(units - {0}) > 1:
            raise SchError(f"{lib_id}: 複数ユニットの記号には対応していない")
        xs = [b[0] for b in boxes] + [b[2] for b in boxes] or [p["x"] for p in self.pins] or [0]
        ys = [b[1] for b in boxes] + [b[3] for b in boxes] or [p["y"] for p in self.pins] or [0]
        if not boxes:       # 箱の無い記号 (抵抗など) は、ピンの並びに直交する向きへ少し幅を持たせる
            xs += [-102, 102]
            ys += [-102, 102]
        self.box = (min(xs), min(ys), max(xs), max(ys))
        self.props = {str(p[1]): str(p[2]) for p in find(tree, "property")}
        self.prop_at = {str(p[1]): first(p, "at") for p in find(tree, "property")}

    def pin(self, key):
        key = str(key)
        hits = [p for p in self.pins if p["num"] == key] or [p for p in self.pins if p["name"] == key]
        if len(hits) != 1:
            raise SchError(f"{self.lib_id}: ピン {key} が{'無い' if not hits else '複数ある'}")
        return hits[0]


_SYMBOLS = {}
_LIBTEXT = {}


def _block(text, name):
    """ライブラリのテキストから (symbol "name" ...) のかたまりを切り出す。"""
    start = text.find(f'\n\t(symbol "{name}"\n')
    if start < 0:
        start = text.find(f'\n  (symbol "{name}"')
    if start < 0:
        raise SchError(f"記号 {name} がライブラリに無い")
    depth, i, in_str = 0, start + 1, False
    while True:
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1:i + 1]
        i += 1


def symbol(lib_id):
    if lib_id in _SYMBOLS:
        return _SYMBOLS[lib_id]
    lib, name = lib_id.split(":")
    path = LOCAL.get(lib, STOCK / f"{lib}.kicad_sym")
    if path not in _LIBTEXT:
        _LIBTEXT[path] = path.read_text()
    tree = parse(_block(_LIBTEXT[path], name))
    ext = first(tree, "extends")
    if ext:
        base = copy.deepcopy(symbol(f"{lib}:{ext[1]}").tree)
        base_name = str(ext[1])
        own = {str(p[1]): p for p in find(tree, "property")}
        merged = []
        for item in base:
            if isinstance(item, list) and item[0] == "property" and str(item[1]) in own:
                merged.append(own.pop(str(item[1])))
            elif isinstance(item, list) and item[0] == "symbol":
                item[1] = Q(name + str(item[1])[len(base_name):])
                merged.append(item)
            else:
                merged.append(item)
        tree = merged + list(own.values())
    tree[1] = Q(lib_id)
    _SYMBOLS[lib_id] = Symbol(lib_id, tree)
    return _SYMBOLS[lib_id]


# ---------------------------------------------------------------- 部品

def _turn(x, y, rot, mirror):
    """ライブラリ座標のベクトル (Y 上向き) を、シートのベクトル (Y 下向き) にする。
    KiCad は回転のあとにミラーをかける (シートの上で、mirror y は左右、mirror x は上下を裏返す)。"""
    dx, dy = {0: (x, -y), 90: (-y, -x), 180: (-x, y), 270: (y, x)}[rot]
    if mirror == "y":
        dx = -dx
    elif mirror == "x":
        dy = -dy
    return dx, dy


class Part:
    def __init__(self, sheet, lib_id, ref, value, footprint, at, rot, mirror, nets, **opts):
        self.sheet, self.sym = sheet, symbol(lib_id)
        self.ref, self.value, self.footprint = ref, value, footprint
        self.at, self.rot, self.mirror = at, rot, mirror
        self.opts = opts
        self.net = {}
        for key, net in nets.items():
            pin = self.sym.pin(key)
            if pin["num"] in self.net:
                raise SchError(f"{ref}: ピン {pin['num']} を 2 回指定している")
            self.net[pin["num"]] = net
        for pin in self.sym.pins:
            if pin["num"] not in self.net:
                if pin["type"] == "no_connect":
                    self.net[pin["num"]] = "__nc__"      # 記号の側で未接続と決まっているピン。印も付けない
                else:
                    raise SchError(f"{ref}: ピン {pin['num']} ({pin['name']}) のネットが書かれていない")

    def __getitem__(self, key):
        pin = self.sym.pin(key)
        dx, dy = _turn(pin["x"], pin["y"], self.rot, self.mirror)
        return Pt(self.at.x + dx, self.at.y + dy)

    def out(self, key):
        """ピンが部品の外へ向く向き (r/l/u/d)。"""
        pin = self.sym.pin(key)
        a = math.radians(pin["angle"])
        dx, dy = _turn(-round(math.cos(a)), -round(math.sin(a)), self.rot, self.mirror)
        return {v: k for k, v in DIRS.items()}[(dx, dy)]

    def box(self):
        x0, y0, x1, y1 = self.sym.box
        (ax, ay), (bx, by) = _turn(x0, y0, self.rot, self.mirror), _turn(x1, y1, self.rot, self.mirror)
        return (self.at.x + min(ax, bx), self.at.y + min(ay, by), self.at.x + max(ax, bx), self.at.y + max(ay, by))

    def pins(self):
        return [(p["num"], self[p["num"]]) for p in self.sym.pins]


# ---------------------------------------------------------------- シート

class Sheet:
    """シート 1 枚。instances に (シート名, 部品番号の {n} に入れる文字) を並べると、同じ図を複数回使える。"""

    def __init__(self, file, title, number, paper="A4", instances=None):
        self.file, self.title, self.number, self.paper = file, title, number, paper
        self.instances = instances or [(file.upper(), "")]
        self.parts, self.wires, self.labels, self.ports = [], [], [], []
        self.powers, self.flags, self.texts, self.ncs = [], [], [], []
        self.port_shape, self.port_side, self.port_order = {}, {}, []
        self.side_gnd = False
        self._done = False

    # ---- 置く

    def part(self, lib_id, ref, value, footprint, at, nets, rot=0, mirror=None, **opts):
        p = Part(self, lib_id, ref, value, footprint, at, rot, mirror, nets, **opts)
        self.parts.append(p)
        return p

    def two(self, lib_id, ref, value, footprint, at, direction, n1, n2, **opts):
        """2 ピンの部品を、1 番ピンが at、2 番ピンが direction (r/l/u/d) の側に来るように置く。"""
        sym = symbol(lib_id)
        a, b = sym.pin(1), sym.pin(2)
        for rot in (0, 90, 180, 270):
            dx, dy = _turn(b["x"] - a["x"], b["y"] - a["y"], rot, None)
            if (dx > 0, dx < 0, dy < 0, dy > 0) == tuple(direction == d for d in "rlud"):
                ox, oy = _turn(a["x"], a["y"], rot, None)
                return self.part(lib_id, ref, value, footprint, Pt(at.x - ox, at.y - oy), {1: n1, 2: n2}, rot=rot, **opts)
        raise SchError(f"{ref}: 向き {direction} に置けない")

    def wire(self, *points, bend="hv"):
        """点を順に結ぶ。縦横にそろっていない 2 点のあいだは 1 回曲げる (hv: 先に横、vh: 先に縦)。"""
        pts = [points[0]]
        for q in points[1:]:
            p = pts[-1]
            if p.x != q.x and p.y != q.y:
                pts.append(Pt(q.x, p.y) if bend == "hv" else Pt(p.x, q.y))
            pts.append(q)
        for p, q in zip(pts, pts[1:]):
            if p != q:
                self.wires.append((p, q))
        return points[-1]

    def label(self, name, at, direction="r"):
        """名前付きのネットのラベル。direction は文字が伸びる向き。"""
        self.labels.append((name, at, direction))

    def port(self, name, shape, at, direction, side=None):
        """シートの出入口 (階層ラベル)。direction はラベルが伸びる向き (線と反対の側)。
        side は最上位の箱でピンを出す辺 (l / r。既定はラベルの向きが左なら l、ほかは r)。"""
        self.ports.append((name, shape, at, direction))
        if name not in self.port_shape:
            self.port_order.append(name)
        self.port_shape[name] = shape
        self.port_side[name] = side or ("l" if direction == "l" else "r")

    def power(self, net, at, direction=None):
        """電源記号。direction は記号が向く向き (既定は GND が下、ほかは上)。"""
        self.powers.append((net, at, direction or ("d" if net == "GND" else "u")))

    def flag(self, at, direction="u"):
        self.flags.append((at, direction))

    def text(self, string, at, size=1.8):
        self.texts.append((string, at, size))

    # ---- つながりを調べて、残りのピンを始末する

    def finish(self):
        if self._done:
            return
        self._done = True
        refs = [p.ref for p in self.parts]
        dup = {r for r in refs if refs.count(r) > 1}
        if dup:
            raise SchError(f"{self.file}: 部品番号が重複 {sorted(dup)}")
        for p, q in self.wires:
            if p.x != q.x and p.y != q.y:
                raise SchError(f"{self.file}: 斜めの線 {p} {q}")
        pin_at = {}
        for part in self.parts:
            for num, pt in part.pins():
                pin_at.setdefault(pt, []).append((part, num))
        touched = lambda pt: any(self._on(pt, w) for w in self.wires)
        named_at = {at for _, at, _ in self.labels} | {at for _, _, at, _ in self.ports} | {at for _, at, _ in self.powers}
        # 線にもラベルにも触れていないピンを始末する
        handled = set()
        for part in self.parts:
            for num, pt in part.pins():
                net = part.net[num]
                if net == "__nc__" or pt in handled:
                    continue
                # 同じ部品の同じネットのピンが重なっている点 (GND が何本も重なる記号) は 1 本として扱う
                alone = not touched(pt) and pt not in named_at and all(p is part and p.net[n] == net for p, n in pin_at[pt])
                if alone:
                    handled.add(pt)
                if net is None:
                    if not alone:
                        raise SchError(f"{self.file}: {part.ref}.{num} は未接続のはずだが、何かに触れている")
                    self.ncs.append(pt)
                elif alone:
                    out = part.out(num)
                    if net in RAILS:
                        upright = "d" if net == "GND" else "u"
                        if out in "lr":
                            end = pt.go(out, 2)
                            self.wires.append((pt, end))
                            # コネクタのように横向きのピンが詰んで並ぶシートでは、GND を横向きに置く (side_gnd)
                            self.powers.append((net, end, out if net == "GND" and self.side_gnd else upright))
                        else:
                            self.powers.append((net, pt, out))
                    elif net.startswith("_"):
                        raise SchError(f"{self.file}: {part.ref}.{num} (名前の無いネット {net}) がどこにもつながっていない")
                    else:
                        end = pt.go(out, max(2, math.ceil((len(net) * CHAR + 100) / 127)))
                        self.wires.append((pt, end))
                        self.labels.append((net, end, {"r": "l", "l": "r", "u": "d", "d": "u"}[out]))
        self._slide_labels(pin_at)
        # かたまり (線でつながった点の集まり) を作る
        parent = {}

        def root(a):
            parent.setdefault(a, a)
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def join(a, b):
            parent[root(a)] = root(b)

        points = set(pin_at) | {at for _, at, _ in self.labels} | {at for _, _, at, _ in self.ports} \
            | {at for _, at, _ in self.powers} | {at for at, _ in self.flags}
        for p, q in self.wires:
            join(p, q)
            points |= {p, q}
        for pt in points:
            root(pt)
            for w in self.wires:
                if self._on(pt, w):
                    join(pt, w[0])
        clusters = {}
        for pt in points:
            clusters.setdefault(root(pt), {"pins": [], "names": set()})
        for pt, pins in pin_at.items():
            clusters[root(pt)]["pins"] += [(part, num) for part, num in pins if part.net[num] != "__nc__"]
        for name, at, _ in self.labels:
            clusters[root(at)]["names"].add(name)
        for name, _, at, _ in self.ports:
            clusters[root(at)]["names"].add(name)
        for net, at, _ in self.powers:
            clusters[root(at)]["names"].add(net)
        # 意図と突き合わせる
        seen_local = {}
        for key, cl in clusters.items():
            nets = {part.net[num] for part, num in cl["pins"]}
            who = ", ".join(f"{part.ref}.{num}" for part, num in cl["pins"][:6])
            if len(nets) > 1:
                raise SchError(f"{self.file}: 別のネットが線でつながっている {sorted(map(str, nets))} ({who})")
            if not nets:
                if cl["names"]:
                    continue        # ポートとラベルだけを結ぶ線など
                continue
            net = nets.pop()
            if net is None:
                continue
            if net.startswith("_"):
                if cl["names"]:
                    raise SchError(f"{self.file}: 名前の無いネット {net} にラベル {cl['names']} が付いている")
                if net in seen_local:
                    raise SchError(f"{self.file}: 名前の無いネット {net} が分かれている ({who} / {seen_local[net]})")
                seen_local[net] = who
            else:
                if cl["names"] - {net}:
                    raise SchError(f"{self.file}: ネット {net} に別の名前 {cl['names'] - {net}} が付いている ({who})")
                if net not in cl["names"]:
                    kind = "電源記号" if net in RAILS else "ラベル"
                    raise SchError(f"{self.file}: ネット {net} のかたまりに{kind}が無い ({who})")
        for name in self.port_shape:
            if not any(name in cl["names"] and cl["pins"] for cl in clusters.values()) and \
               not any(part.net[num] == name for part in self.parts for num in part.net):
                raise SchError(f"{self.file}: ポート {name} につながるピンが無い")
        # 接続点: 3 本以上が集まる点
        self.junctions = []
        ends = {}
        for p, q in self.wires:
            ends[p] = ends.get(p, 0) + 1
            ends[q] = ends.get(q, 0) + 1
        for pt in points:
            n = ends.get(pt, 0) + len(pin_at.get(pt, [])) + 2 * sum(self._inside(pt, w) for w in self.wires) \
                + sum(at == pt for _, at, _ in self.powers) + sum(at == pt for at, _ in self.flags)
            if n >= 3:
                self.junctions.append(pt)

    def _slide_labels(self, pin_at):
        """線の端がどこにもつながっていないとき、その線の上のラベルを端へ寄せ、文字が線の上に戻る向きにする
        (KiCad の ERC は、何も無い線の端を「つながっていない端」と数える)。"""
        busy = set(pin_at) | {at for _, _, at, _ in self.ports} | {at for _, at, _ in self.powers} | {at for at, _ in self.flags}
        for w in self.wires:
            for end, other in (w, w[::-1]):
                if end in busy or any(at == end for _, at, _ in self.labels):
                    continue
                if any(v is not w and self._on(end, v) for v in self.wires):
                    continue
                for i, (name, at, _) in enumerate(self.labels):
                    if self._on(at, w):
                        back = "r" if other.x > end.x else "l" if other.x < end.x else "d" if other.y > end.y else "u"
                        self.labels[i] = (name, end, back)
                        break

    @staticmethod
    def _on(pt, w):
        (ax, ay), (bx, by) = w
        return min(ax, bx) <= pt[0] <= max(ax, bx) and min(ay, by) <= pt[1] <= max(ay, by)

    @staticmethod
    def _inside(pt, w):
        return Sheet._on(pt, w) and pt != w[0] and pt != w[1]

    def nets(self):
        """{(部品番号, ピン番号): ネット} (意図。未接続は None)。部品番号の {n} はそのまま。"""
        return {(part.ref, num): (None if net == "__nc__" else net) for part in self.parts for num, net in part.net.items()}

    # ---- 書き出す

    def write(self, path, project, root_uuid, boxes):
        """boxes: [(シート名, 箱の UUID, {n} に入れる文字)]。最上位のシート自身なら [(None, None, "")]。"""
        self.finish()
        me = uid("sheet", self.file)
        used = {}
        for part in self.parts:
            used[part.sym.lib_id] = part.sym
        for net, _, _ in self.powers:
            used[f"power:{net}"] = symbol(f"power:{net}")
        if self.flags:
            used["power:PWR_FLAG"] = symbol("power:PWR_FLAG")
        out = ["kicad_sch", ["version", "20260306"], ["generator", Q("eeschema")], ["generator_version", Q("10.0")],
               ["uuid", Q(me)], ["paper", Q(self.paper)],
               ["title_block", ["title", Q(self.title)]],
               ["lib_symbols"] + [used[k].tree for k in sorted(used)]]

        def paths(ref, serial=None):
            rows = []
            for name, box, n in boxes:
                path = f"/{root_uuid}" + (f"/{box}" if box else "")
                r = ref.replace("{n}", n) if serial is None else f"#{ref}{self._sheet_no(n):02d}{serial:02d}"
                rows.append(["path", Q(path), ["reference", Q(r)], ["unit", "1"]])
            return ["instances", ["project", Q(project)] + rows]

        def prop(name, value, at, angle=0, hide=False):
            node = ["property", Q(name), Q(value), ["at", mm(at[0]), mm(at[1]), str(angle)]]
            if hide:
                node.append(["hide", "yes"])
            return node + [["show_name", "no"], ["do_not_autoplace", "no"], ["effects", ["font", ["size", "1.27", "1.27"]]]]

        def placed(sym, key, at, rot, mirror, ref_prop, value, footprint, fields, flags, inst):
            node = ["symbol", ["lib_id", Q(sym.lib_id)], ["at", mm(at.x), mm(at.y), str(rot)]]
            if mirror:
                node.append(["mirror", mirror])
            node += [["unit", "1"], ["body_style", "1"], ["exclude_from_sim", "no"], ["in_bom", flags.get("bom", "yes")],
                     ["on_board", "yes"], ["in_pos_files", flags.get("pos", "yes")], ["dnp", flags.get("dnp", "no")], ["uuid", Q(uid(self.file, key))]]
            node += fields
            node += [prop("Footprint", footprint, at, hide=True), prop("Datasheet", flags.get("datasheet", sym.props.get("Datasheet", "")), at, hide=True),
                     prop("Description", sym.props.get("Description", ""), at, hide=True)]
            node += [["pin", Q(p["num"]), ["uuid", Q(uid(self.file, key, "pin", p["num"]))]] for p in sym.pins]
            node.append(inst)
            return node

        first_n = boxes[0][2]
        for part in self.parts:
            ref0 = part.ref.replace("{n}", first_n)
            angle = 0 if part.rot in (0, 180) else 90
            ref_at, val_at = self._field_places(part, ref0)
            hide_value = part.opts.get("hide_value", False)
            fields = [prop("Reference", ref0, ref_at, angle), prop("Value", part.value, val_at, angle, hide=hide_value)]
            flags = {}
            name = part.sym.lib_id
            if name.startswith(("Connector:TestPoint", "Jumper:SolderJumper", "Mechanical:MountingHole")):
                flags = {"bom": "no", "pos": "no"}
            elif name == "Device:Battery_Cell":
                flags = {"pos": "no"}       # リフロー不可の電池。実装後に手はんだする
            if part.ref in DNP:
                flags = {"bom": "no", "pos": "no", "dnp": "yes"}
            if "datasheet" in part.opts:       # 記号を借りた別の品番の部品: データシートの欄を実際の品に
                flags = dict(flags, datasheet=part.opts["datasheet"])
            out.append(placed(part.sym, f"part/{part.ref}", part.at, part.rot, part.mirror, ref0, part.value,
                              part.footprint, fields, flags, paths(part.ref)))
        serial = 0
        for kind, items in (("pwr", self.powers), ("flag", [("PWR_FLAG", at, d) for at, d in self.flags])):
            for net, at, direction in items:
                serial += 1
                sym = symbol(f"power:{net}")
                rot = (["d", "r", "u", "l"] if net == "GND" else ["u", "l", "d", "r"]).index(direction) * 90
                a = sym.prop_at["Value"]
                dx, dy = _turn(float(a[1]) * 100, float(a[2]) * 100, rot, None)
                if rot in (90, 270):        # 横向きのときは、名前を記号の先に横書きで置く
                    dx += (1 if dx > 0 else -1) * len(net) * CHAR / 2
                ref = f"#{'PWR' if kind == 'pwr' else 'FLG'}{self._sheet_no(first_n):02d}{serial:02d}"
                fields = [prop("Reference", ref, at, hide=True),
                          prop("Value", net, (at.x + dx, at.y + dy), 0 if rot in (0, 180) else 90)]
                out.append(placed(sym, f"{kind}/{serial}", at, rot, None, ref, net, "", fields, {},
                                  paths("PWR" if kind == "pwr" else "FLG", serial)))
        stroke = ["stroke", ["width", "0"], ["type", "default"]]
        for i, (p, q) in enumerate(self.wires):
            out.append(["wire", ["pts", ["xy", mm(p.x), mm(p.y)], ["xy", mm(q.x), mm(q.y)]], stroke, ["uuid", Q(uid(self.file, "wire", i))]])
        for i, pt in enumerate(sorted(self.junctions)):
            out.append(["junction", ["at", mm(pt.x), mm(pt.y)], ["diameter", "0"], ["color", "0", "0", "0", "0"],
                        ["uuid", Q(uid(self.file, "junction", i))]])
        for i, pt in enumerate(self.ncs):
            out.append(["no_connect", ["at", mm(pt.x), mm(pt.y)], ["uuid", Q(uid(self.file, "nc", i))]])
        angle = {"r": 0, "u": 90, "l": 180, "d": 270}
        justify = {"r": ["left", "bottom"], "u": ["left", "bottom"], "l": ["right", "bottom"], "d": ["right", "bottom"]}
        for i, (name, at, d) in enumerate(self.labels):
            out.append(["label", Q(name), ["at", mm(at.x), mm(at.y), str(angle[d])],
                        ["effects", ["font", ["size", "1.27", "1.27"]], ["justify"] + justify[d]], ["uuid", Q(uid(self.file, "label", i))]])
        for i, (name, shape, at, d) in enumerate(self.ports):
            out.append(["hierarchical_label", Q(name), ["shape", shape], ["at", mm(at.x), mm(at.y), str(angle[d])],
                        ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", "left" if d in "ru" else "right"]],
                        ["uuid", Q(uid(self.file, "port", i))]])
        for i, (string, at, size) in enumerate(self.texts):
            out.append(["text", Q(string), ["exclude_from_sim", "no"], ["at", mm(at.x), mm(at.y), "0"],
                        ["effects", ["font", ["size", str(size), str(size)]], ["justify", "left", "bottom"]],
                        ["uuid", Q(uid(self.file, "text", i))]])
        out += getattr(self, "extra", [])
        out.append(["sheet_instances", ["path", Q("/"), ["page", Q("1")]]])
        out.append(["embedded_fonts", "no"])
        Path(path).write_text(dump(out) + "\n")

    def _sheet_no(self, n):
        return int(n) if n else self.number

    def _field_places(self, part, ref):
        """部品番号と値の文字の中心を置く点。文字は横書き・中央ぞろえ。"""
        x0, y0, x1, y1 = part.box()
        if "fields" in part.opts:           # ((dx, dy), (dx, dy)): 部品の原点からの格子単位のずれ
            (a, b), (c, d) = part.opts["fields"]
            return (part.at.x + a * 127, part.at.y + b * 127), (part.at.x + c * 127, part.at.y + d * 127)
        if len(part.sym.pins) <= 2 and (x1 - x0 < 700 or y1 - y0 < 700):
            pts = [pt for _, pt in part.pins()]
            vertical = len(pts) == 2 and pts[0].x == pts[1].x or len(pts) == 1 and part.rot in (0, 180)
            side = part.opts.get("side")
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if len(pts) == 2:
                cx, cy = (pts[0].x + pts[1].x) / 2, (pts[0].y + pts[1].y) / 2
            if vertical:
                s = -1 if side == "l" else 1
                edge = max(x1 - cx, cx - x0, 205) + 50
                return ((cx + s * (edge + len(ref) * CHAR / 2), cy - 110),
                        (cx + s * (edge + len(part.value) * CHAR / 2), cy + 110))
            s = 1 if side == "d" else -1
            edge = max(y1 - cy, cy - y0, 150) + 100
            if side == "d":
                return (cx, cy + edge), (cx, cy + edge + 200)
            return (cx, cy - edge - 200), (cx, cy - edge)
        # IC: 部品番号は箱の上、値は箱の下。ピンの出ていない側の角 (左が先) に寄せる
        cx = (x0 + x1) / 2
        tops = [pt.x for _, pt in part.pins() if pt.y < y0]
        bottoms = [pt.x for _, pt in part.pins() if pt.y > y1]

        def corner(text, busy):
            w = len(text) * CHAR
            if not any(x < x0 + w + 150 for x in busy):
                return x0 + w / 2
            if not any(x > x1 - w - 150 for x in busy):
                return x1 - w / 2
            return None

        rx, vx = corner(ref, tops), corner(part.value, bottoms)
        # どちらの角にもピンがあれば、部品番号は箱の左上の外、値は箱の右下の外
        ref_at = (rx, y0 - 140) if rx is not None else (x0 - len(ref) * CHAR / 2 - 60, y0 - 140)
        val_at = (vx, y1 + 150) if vx is not None else (x1 + len(part.value) * CHAR / 2 + 80, y1 - 100)
        return ref_at, val_at


# ---------------------------------------------------------------- 最上位

class Project:
    """最上位のシートと、その上に並べるシートの箱。"""

    def __init__(self, directory, name, title):
        self.dir, self.name = Path(directory), name
        self.top = Sheet(name, title, 0, paper="A3")
        self.boxes = []          # (シート, シート名, n, 位置, {ポート: 最上位のネット})
        self.root_uuid = uid("sheet", name)

    def box(self, sheet, name, n, at, nets, width=26):
        self.boxes.append((sheet, name, n, at, nets, width))

    def write(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        top = self.top
        extra = []
        by_sheet = {}
        page = 1
        for sheet, name, n, at, nets, width in self.boxes:
            sheet.finish()
            page += 1
            left = [p for p in sheet.port_order if sheet.port_side[p] == "l"]
            right = [p for p in sheet.port_order if sheet.port_side[p] == "r"]
            rows = max(len(left), len(right), 1)
            box_uuid = uid("box", name)
            by_sheet.setdefault(id(sheet), (sheet, []))[1].append((name, box_uuid, n))
            node = ["sheet", ["at", mm(at.x), mm(at.y)], ["size", mm(width * 127), mm((rows * 2 + 1) * 127)],
                    ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"], ["dnp", "no"],
                    ["stroke", ["width", "0.15"], ["type", "solid"]], ["fill", ["color", "255", "255", "225", "1"]],
                    ["uuid", Q(box_uuid)],
                    ["property", Q("Sheetname"), Q(name), ["at", mm(at.x), mm(at.y - 70), "0"], ["show_name", "no"], ["do_not_autoplace", "no"],
                     ["effects", ["font", ["size", "1.6", "1.6"]], ["justify", "left", "bottom"]]],
                    ["property", Q("Sheetfile"), Q(f"{sheet.file}.kicad_sch"), ["at", mm(at.x), mm(at.y + (rows * 2 + 1) * 127 + 70), "0"],
                     ["show_name", "no"], ["do_not_autoplace", "no"],
                     ["effects", ["font", ["size", "1.0", "1.0"]], ["justify", "left", "top"]]],
                    ["instances", ["project", Q(self.name), ["path", Q(f"/{self.root_uuid}"), ["page", Q(str(page))]]]]]
            for side, names in (("l", left), ("r", right)):
                for i, port in enumerate(names):
                    pt = Pt(at.x + (0 if side == "l" else width * 127), at.y + (2 + 2 * i) * 127)
                    node.append(["pin", Q(port), sheet.port_shape[port], ["at", mm(pt.x), mm(pt.y), "180" if side == "l" else "0"],
                                 ["uuid", Q(uid("boxpin", name, port))],
                                 ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", "left" if side == "l" else "right"]]])
                    net = nets.get(port, port)
                    if net is None:
                        top.ncs.append(pt)
                    else:
                        end = pt.go(side, max(2, math.ceil((len(net) * CHAR + 100) / 127)))
                        top.wires.append((pt, end))
                        top.labels.append((net, end, "r" if side == "l" else "l"))
            extra.append(node)
        top.extra = extra
        top.write(self.dir / f"{self.name}.kicad_sch", self.name, self.root_uuid, [(None, None, "")])
        for sheet, placed in by_sheet.values():
            sheet.write(self.dir / f"{sheet.file}.kicad_sch", self.name, self.root_uuid, placed)


if __name__ == "__main__":      # python3 sch.py Lib:Name ... → ピンの位置 (格子単位、Y は下向き) を表示
    import sys
    for lib_id in sys.argv[1:]:
        s = symbol(lib_id)
        x0, y0, x1, y1 = s.box
        print(f"{lib_id}: box x {x0 / 127:g}..{x1 / 127:g}  y {-y1 / 127:g}..{-y0 / 127:g}")
        for p in sorted(s.pins, key=lambda p: (p["angle"], -p["y"], p["x"])):
            side = {0: "左", 180: "右", 90: "下", 270: "上"}[p["angle"]]
            print(f"   {p['num']:>3} {p['name']:14s} ({p['x'] / 127:g}, {-p['y'] / 127:g}) {side} {p['type']}")
