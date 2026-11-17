"""回路図をスクリプトから組み立てるための道具。

部品の配置だけを KiCad MCP サーバー (mixelpixx/KiCAD-MCP-Server) に任せ、配線・接続点・
ラベル・未接続マークは、ピンの位置を自分で計算して .kicad_sch に直接書き込む。

書き方の約束:
  - part() の nets に「このピンはこのネット」という意図を書く。
  - wire() / connect() で線を引いたピンは、その線でつながる。
  - 線に触れていないピンには、電源ならその場に電源シンボル、それ以外ならネット名の
    ラベルが自動で付く。
  - 書き出す前に、引いた線から求めた接続が nets の意図と一致するかを調べ、食い違えば
    その場で止まる (別のネットどうしの短絡、線の引き忘れによる分断)。

座標はすべて 1.27 mm 格子の単位 (Pt(40, 30) は 50.8 mm, 38.1 mm)。

MCP サーバーの場所は環境変数 KICAD_MCP_SERVER で変えられる。
"""
import json
import os
import re
import select
import subprocess
import time
import uuid
from collections import defaultdict
from pathlib import Path

import symgeom

G = 1.27  # KiCad の回路図の接続格子 [mm]
RAILS = ("+12V", "+5V", "+3V3", "GND")


class Mcp:
    """KiCad MCP サーバーとの最小限の stdio クライアント。"""

    def __init__(self):
        server = os.environ.get(
            "KICAD_MCP_SERVER",
            os.path.expanduser("~/.local/share/KiCAD-MCP-Server/dist/index.js"))
        env = {**os.environ, "NODE_ENV": "production", "LOG_LEVEL": "error",
               "KICAD_AUTO_LAUNCH": "false"}
        self.proc = subprocess.Popen(["node", server], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
        self.buf, self.seq = b"", 0
        self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                 "clientInfo": {"name": "hat-build", "version": "0"}})
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        time.sleep(3)  # サーバーは接続直後に Python バックエンドを起動する

    def _send(self, obj):
        self.proc.stdin.write((json.dumps(obj) + "\n").encode())
        self.proc.stdin.flush()

    def _rpc(self, method, params):
        self.seq += 1
        self._send({"jsonrpc": "2.0", "id": self.seq, "method": method, "params": params})
        while True:
            while b"\n" in self.buf:
                line, self.buf = self.buf.split(b"\n", 1)
                if line.strip().startswith(b"{"):
                    msg = json.loads(line)
                    if msg.get("id") == self.seq:
                        if "error" in msg:
                            raise RuntimeError(msg["error"])
                        return msg["result"]
            if not select.select([self.proc.stdout], [], [], 180)[0]:
                raise TimeoutError(method)
            self.buf += os.read(self.proc.stdout.fileno(), 1 << 20)

    def call(self, tool, **args):
        res = self._rpc("tools/call", {"name": tool, "arguments": args})
        text = " ".join(c.get("text", "") for c in res.get("content", []))
        if res.get("isError") or re.search(r'"success":\s*false', text):
            raise RuntimeError(f"{tool} failed: {text[:800]}")
        return text

    def close(self):
        self.proc.terminate()


# プロジェクトのディレクトリと共通シートのディレクトリ (どちらも lib/ の隣) に置く。
LIB_TABLE_SYM = ('(sym_lib_table\n\t(version 7)\n'
                 '\t(lib (name "hat")(type "KiCad")(uri "${KIPRJMOD}/../lib/hat.kicad_sym")(options "")(descr "HAT symbols"))\n'
                 '\t(lib (name "hat_modules")(type "KiCad")(uri "${KIPRJMOD}/../lib/hat_modules.kicad_sym")(options "")(descr "HAT modules"))\n)\n')
LIB_TABLE_FP = ('(fp_lib_table\n\t(version 7)\n'
                '\t(lib (name "hat")(type "KiCad")(uri "${KIPRJMOD}/../lib/hat.pretty")(options "")(descr "HAT footprints"))\n)\n')


# --- 点 ----------------------------------------------------------------------

class Pt(tuple):
    """格子単位の点。up(2).right(3) のように辿れる。"""

    def __new__(cls, x, y=None):
        if y is None:
            x, y = x
        return super().__new__(cls, (round(float(x), 3), round(float(y), 3)))

    x = property(lambda self: self[0])
    y = property(lambda self: self[1])

    def shift(self, dx, dy):
        return Pt(self[0] + dx, self[1] + dy)

    def up(self, n=1):
        return self.shift(0, -n)

    def down(self, n=1):
        return self.shift(0, n)

    def left(self, n=1):
        return self.shift(-n, 0)

    def right(self, n=1):
        return self.shift(n, 0)

    def at_x(self, other):
        """Y はそのまま、X を other (点か数) に合わせた点。"""
        return Pt(other[0] if isinstance(other, tuple) else other, self[1])

    def at_y(self, other):
        return Pt(self[0], other[1] if isinstance(other, tuple) else other)


def mm(value):
    return round(value * G, 4)


def fmt(point):
    return f"{mm(point[0]):g} {mm(point[1]):g}"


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


def body_rectangles(text):
    """{lib_id: (左, 上)}。回路図に埋め込まれたシンボル定義から、本体の四角形の左上を拾う。

    座標はシンボルの原点から見た回路図上の向き (Y は下向き)。四角形の無いシンボルは入らない。
    """
    found = {}
    for m in re.finditer(r'\n\t\t\(symbol "([^"]+)"\n', text):
        end = block_end(text, m.start() + 3)
        best = None
        for r in re.finditer(r'\(rectangle\s*\(start ([-\d.]+) ([-\d.]+)\)\s*\(end ([-\d.]+) ([-\d.]+)\)',
                             text[m.start():end]):
            x1, y1, x2, y2 = map(float, r.groups())
            area = abs(x2 - x1) * abs(y2 - y1)
            if best is None or area > best[0]:
                best = (area, min(x1, x2), -max(y1, y2))
        if best and best[0] > 5:
            found[m.group(1)] = best[1:]
    return found


def field_layout(lib_id, ref, rot, corner=None):
    """{欄の名前: (dx, dy, 揃え, 隠すか)} を返す。None なら自動配置のままにする。

    corner は本体の四角形の左上 (あれば)。
    """
    turned = rot in (90, 270)
    if ref.startswith("#PWR"):
        if lib_id == "power:GND":
            return {"Reference": (0, 0, None, True), "Value": (0, 0, None, True)}
        dy = 3.56 if rot == 180 else -3.56
        return {"Reference": (0, 0, None, True), "Value": (0, dy, None, False)}
    if ref.startswith("#FLG"):
        return {"Reference": (0, 0, None, True), "Value": (0, -5.08, None, False)}
    if lib_id in VERTICAL_AT_0 or lib_id in HORIZONTAL_AT_0:
        if (lib_id in VERTICAL_AT_0) != turned:      # 本体が縦向き: 文字は右側
            if turned:
                return {"Reference": (7.62, -1.27, None, False), "Value": (7.62, 1.27, None, False)}
            return {"Reference": (3.05, -1.27, "left", False), "Value": (3.05, 1.27, "left", False)}
        return {"Reference": (0, -2.54, None, False), "Value": (0, 2.54, None, False)}
    if lib_id == "Jumper:SolderJumper_3_Bridged12" and not turned:
        return {"Reference": (0, -2.54, None, False), "Value": (0, -4.6, None, False)}
    if lib_id == "Connector:TestPoint" and not turned:
        return {"Reference": (2.54, -3.6, "left", False), "Value": (2.54, -1.6, "left", False)}
    if lib_id.startswith("Transistor_FET:") and turned:
        return {"Reference": (0, -7.4, None, False), "Value": (0, -5.3, None, False)}
    if corner and rot == 0:
        # IC やコネクタ: 本体の左上の角の外側に、右揃えで 2 行。上辺や左辺のピンの線と重ならない。
        left, top = corner
        return {"Reference": (left - 0.6, top - 4.4, "right", False),
                "Value": (left - 0.6, top - 2.3, "right", False)}
    return None


def field_text(name, value, x, y, angle, justify, hide):
    return (f'(property "{name}" "{value}"\n\t\t\t(at {x:.2f} {y:.2f} {angle})\n'
            + ("\t\t\t(hide yes)\n" if hide else "")
            + "\t\t\t(show_name no)\n\t\t\t(do_not_autoplace no)\n"
            "\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)\n"
            + (f"\t\t\t\t(justify {justify})\n" if justify else "")
            + "\t\t\t)\n\t\t)")


def tidy_fields(text, overrides=None):
    """置いてある全部品について、部品番号と値の文字を決まった位置に置き直す。

    overrides は {部品番号: field_layout と同じ形の dict}。その部品だけ位置を指定する。
    """
    out, pos = [], 0
    corners = body_rectangles(text)
    marker = "\n\t(symbol\n\t\t(lib_id "
    while True:
        start = text.find(marker, pos)
        if start < 0:
            break
        start += 1
        end = block_end(text, start + 1)
        block = text[start:end]
        head = re.search(r'\(lib_id "([^"]+)"\)\s*\(at ([-\d.]+) ([-\d.]+) (\d+)\)', block)
        ref = re.search(r'\(property "Reference" "([^"]*)"', block).group(1)
        lib_id, x, y, rot = head.group(1), float(head.group(2)), float(head.group(3)), int(head.group(4))
        layout = (overrides or {}).get(ref) or field_layout(lib_id, ref, rot, corners.get(lib_id))
        # KiCad は部品を 180 度回すか左右反転すると、文字の左揃え・右揃えも裏返して表示する。
        flipped = (rot in (180, 270)) != ("(mirror y)" in block)
        if layout:
            for name, (dx, dy, justify, hide) in layout.items():
                if flipped and justify:
                    justify = {"left": "right", "right": "left"}[justify]
                a = block.index(f'(property "{name}" "')
                b = block_end(block, a)
                value = re.match(r'\(property "[^"]+" "((?:[^"\\]|\\.)*)"', block[a:b]).group(1)
                angle = 90 if rot in (90, 270) else 0
                block = block[:a] + field_text(name, value, x + dx, y + dy, angle, justify, hide) + block[b:]
        out.append(text[pos:start])
        out.append(block)
        pos = end
    out.append(text[pos:])
    return "".join(out)


# --- 回路図に直接書く要素 -------------------------------------------------------

def _uuid():
    return str(uuid.uuid4())


def sx_wire(a, b):
    return (f'\t(wire\n\t\t(pts\n\t\t\t(xy {fmt(a)}) (xy {fmt(b)})\n\t\t)\n\t\t(stroke\n\t\t\t(width 0)\n'
            f'\t\t\t(type default)\n\t\t)\n\t\t(uuid "{_uuid()}")\n\t)\n')


def sx_junction(p):
    return f'\t(junction\n\t\t(at {fmt(p)})\n\t\t(diameter 0)\n\t\t(color 0 0 0 0)\n\t\t(uuid "{_uuid()}")\n\t)\n'


def sx_no_connect(p):
    return f'\t(no_connect\n\t\t(at {fmt(p)})\n\t\t(uuid "{_uuid()}")\n\t)\n'


def sx_label(p, name, angle):
    justify = "left" if angle in (0, 90) else "right"
    return (f'\t(label "{name}"\n\t\t(at {fmt(p)} {angle})\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n'
            f'\t\t\t)\n\t\t\t(justify {justify} bottom)\n\t\t)\n\t\t(uuid "{_uuid()}")\n\t)\n')


def sx_hlabel(p, name, shape, angle):
    justify = "left" if angle in (0, 90) else "right"
    return (f'\t(hierarchical_label "{name}"\n\t\t(shape {shape})\n\t\t(at {fmt(p)} {angle})\n\t\t(effects\n'
            f'\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n\t\t\t)\n\t\t\t(justify {justify})\n\t\t)\n'
            f'\t\t(uuid "{_uuid()}")\n\t)\n')


def sx_text(p, string, size):
    return (f'\t(text "{string}"\n\t\t(exclude_from_sim no)\n\t\t(at {fmt(p)} 0)\n\t\t(effects\n\t\t\t(font\n'
            f'\t\t\t\t(size {size} {size})\n\t\t\t)\n\t\t\t(justify left bottom)\n\t\t)\n\t\t(uuid "{_uuid()}")\n\t)\n')


def sx_sheet_pin(p, name, shape, side):
    angle, justify = (180, "left") if side == "L" else (0, "right")
    return (f'\t\t(pin "{name}" {shape}\n\t\t\t(at {fmt(p)} {angle})\n\t\t\t(uuid "{_uuid()}")\n\t\t\t(effects\n'
            f'\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)\n\t\t\t\t(justify {justify})\n\t\t\t)\n\t\t)\n')


ANGLE_OF = {(1, 0): 0, (0, -1): 90, (-1, 0): 180, (0, 1): 270}   # 外向きの方向 → ラベルの角度


class DrawingError(Exception):
    pass


class Canvas:
    """1 枚の回路図に置くものを溜めておき、書き出す。

    index は回路図ごとの通し番号で、電源シンボルの参照番号 (#PWR0301 など) が
    プロジェクト内で重ならないようにするために使う。
    """

    paper = "A4"

    def __init__(self, index):
        self.index = index
        self.parts = []          # {symbol, reference, value, footprint, at, rot, nets}
        self.wires = []          # (Pt, Pt)
        self.labels = []         # (Pt, 名前, 角度)
        self.hlabels = []        # (Pt, 名前, 形, 角度)
        self.powers = []         # (電源名, Pt, 回転)
        self.flags = []          # (ネット名, Pt)
        self.texts = []
        self.terminals = []      # 部品以外で接続点になるもの (シートピン): (Pt, ネット名 か None, 角度)
        self.fields = {}         # 部品番号 → 文字の位置の指定
        self._pin = {}           # (部品番号, ピン番号) → (Pt, 外向き, ネット名)

    # --- 置くもの ---

    def part(self, symbol, ref, value, footprint, at, nets, rot=0, pin=None, mirror=None):
        """部品を置く。nets は {ピン番号: ネット名}。ネット名が None のピンには未接続マークを付ける。

        pin を指定すると、at は部品の原点ではなく「そのピンを置く位置」になる。
        mirror="y" は回転のあとの左右反転、"x" は上下反転。
        """
        at = self._pt(at)
        if pin is not None:
            (ox, oy), _ = symgeom.pin_offset(symbol, pin, rot, mirror)
            at = at.shift(-ox / G, -oy / G)
        nets = {str(k): v for k, v in nets.items()}
        unknown = set(nets) - set(symgeom.pins(symbol))
        if unknown:
            raise DrawingError(f"{ref}: {symbol} has no pins {sorted(unknown)}")
        self.parts.append({"symbol": symbol, "reference": ref, "value": value, "footprint": footprint,
                           "at": at, "rot": rot, "mirror": mirror, "nets": nets})
        for number, (_, _, _, _, etype) in symgeom.pins(symbol).items():
            (ox, oy), outward = symgeom.pin_offset(symbol, number, rot, mirror)
            if number not in nets:
                if etype != "no_connect":
                    raise DrawingError(f"{ref}: pin {number} has no net (use None for no-connect)")
                continue
            self._pin[(ref, number)] = (at.shift(ox / G, oy / G), outward, nets[number])
        return ref

    def pin(self, ref, number=None):
        """ピンの接続点。pin("U101.3") か pin("U101", 3)。"""
        if number is None:
            ref, number = ref.rsplit(".", 1)
        return self._pin[(ref, str(number))][0]

    def out(self, ref, n=2):
        """ピンから外向きに n 進んだ点。"""
        ref, number = ref.rsplit(".", 1)
        point, (dx, dy), _ = self._pin[(ref, number)]
        return point.shift(dx * n, dy * n)

    def _pt(self, p):
        return self.pin(p) if isinstance(p, str) else Pt(p)

    def wire(self, *points):
        """点を順に結ぶ。点は Pt か "U101.3"。隣り合う点は縦か横に揃っていること。最後の点を返す。"""
        pts = [self._pt(p) for p in points]
        for a, b in zip(pts, pts[1:]):
            if a == b:
                continue
            if a.x != b.x and a.y != b.y:
                raise DrawingError(f"wire {a} -> {b} is not horizontal or vertical")
            self.wires.append((a, b))
        return pts[-1]

    def connect(self, a, b, first="h"):
        """2 点を L 字で結ぶ。first="h" なら a から横に出て縦に曲がる。"""
        a, b = self._pt(a), self._pt(b)
        corner = Pt(b.x, a.y) if first == "h" else Pt(a.x, b.y)
        return self.wire(a, corner, b)

    def stub(self, ref, n=2):
        """ピンから外向きに n の線を引き、その先の点を返す。"""
        return self.wire(self.pin(ref), self.out(ref, n))

    def label(self, at, name, angle=0):
        self.labels.append((self._pt(at), name, angle))

    def power(self, rail, at, rot=0):
        """電源シンボルを、そのピンが at に来るように置く。"""
        self.powers.append((rail, self._pt(at), rot))

    def flag(self, net, at):
        """PWR_FLAG。コネクタなど受動素子から来る電源ネットを ERC に電源と認めさせる。

        at が線やピンの上ならそこにつながる。何も無い場所なら、同じ点にネット名のラベルも置く。
        """
        self.flags.append((net, self._pt(at)))

    def nc(self, ref, *pins):
        for p in pins:
            point, outward, _ = self._pin[(ref, str(p))]
            self._pin[(ref, str(p))] = (point, outward, None)
        for part in self.parts:
            if part["reference"] == ref:
                part["nets"].update({str(p): None for p in pins})

    def text(self, string, at, size=2.0):
        self.texts.append((string, Pt(at), size))

    def place_fields(self, ref, reference=None, value=None):
        """部品番号と値の文字の位置を個別に決める。(dx, dy, 揃え) を mm で、部品の原点から。"""
        layout = {}
        if reference:
            layout["Reference"] = (*reference, False)
        if value:
            layout["Value"] = (*value, False)
        self.fields[ref] = layout

    # --- 書き出し ---

    def _resolve(self):
        """線・ラベル・電源シンボルを確定し、接続が意図どおりかを調べる。

        (MCP に置かせるシンボルのリスト, 回路図に直接書く S 式) を返す。
        """
        wires = list(self.wires)
        labels = list(self.labels)
        powers = list(self.powers)

        # 接続点になるもの: (点, 意図するネット名, 説明)
        nodes = [(p, net, f"{ref}.{num}") for (ref, num), (p, _, net) in self._pin.items() if net is not None]
        nodes += [(p, net, f"sheet pin {net}") for p, net, _ in self.terminals if net is not None]
        outward = {p: o for (p, o, net) in self._pin.values()}
        outward.update({p: {180: (-1, 0), 0: (1, 0)}[a] for p, _, a in self.terminals})
        no_connects = [p for (p, _, net) in self._pin.values() if net is None]
        no_connects += [p for p, net, _ in self.terminals if net is None]

        # 同じ点に別のネットのピンが重なっていないか
        at_point = defaultdict(set)
        for p, net, _ in nodes:
            at_point[p].add(net)
        for p, nets in at_point.items():
            if len(nets) > 1:
                raise DrawingError(f"pins of different nets {sorted(nets)} share the point {p}")

        def on_wire(p):
            return any((a.x == b.x == p.x and min(a.y, b.y) <= p.y <= max(a.y, b.y)) or
                       (a.y == b.y == p.y and min(a.x, b.x) <= p.x <= max(a.x, b.x)) for a, b in wires)

        # 何にも触れていないピン: 電源なら電源シンボル、それ以外はラベル
        occupied = {p for p, _, _ in labels} | {p for _, p, _ in powers}
        occupied |= {p for p, _, _, _ in self.hlabels}
        flag_points = {p for _, p in self.flags}
        for p, nets in sorted(at_point.items()):
            (net,) = nets
            if p in occupied or on_wire(p):
                continue
            direction = outward[p]
            if net in RAILS:
                ground = net == "GND"
                if direction == ((0, 1) if ground else (0, -1)):
                    powers.append((net, p, 0))
                elif direction == ((0, -1) if ground else (0, 1)):
                    powers.append((net, p, 180))
                else:                                  # 横向きのピン: 少し引き出してから立てる
                    end = p.shift(direction[0] * 2, 0)
                    wires.append((p, end))
                    powers.append((net, end, 0))
            elif not net.startswith("_"):
                labels.append((p, net, ANGLE_OF[direction]))
        # PWR_FLAG が何も無い場所にあるなら、ラベルで名前を付ける
        occupied = {p for p, _, _ in labels} | {p for _, p, _ in powers} | {p for p, _, _, _ in self.hlabels}
        for net, p in self.flags:
            if p not in at_point and p not in occupied and not on_wire(p):
                if net in RAILS:
                    raise DrawingError(f"PWR_FLAG for {net} at {p} is not on a wire or pin")
                labels.append((p, net, 270))

        # 線を、途中にある接続点 (ほかの線の端、ピン、ラベル、電源) で分割する
        anchors = {p for p, _, _ in nodes} | {p for w in wires for p in w}
        anchors |= {p for p, _, _ in labels} | {p for _, p, _ in powers}
        anchors |= {p for p, _, _, _ in self.hlabels} | flag_points
        segments = []
        for a, b in wires:
            if a.x == b.x:
                inside = sorted((p for p in anchors if p.x == a.x and min(a.y, b.y) < p.y < max(a.y, b.y)),
                                key=lambda p: p.y)
            else:
                inside = sorted((p for p in anchors if p.y == a.y and min(a.x, b.x) < p.x < max(a.x, b.x)),
                                key=lambda p: p.x)
            lo, hi = sorted((a, b))
            chain = [lo, *inside, hi]
            segments += list(zip(chain, chain[1:]))
        segments = sorted(set(segments))

        # 接続を求める
        parent = {}

        def find(p):
            parent.setdefault(p, p)
            while parent[p] != p:
                parent[p] = parent[parent[p]]
                p = parent[p]
            return p

        for a, b in segments:
            parent[find(a)] = find(b)
        names = defaultdict(set)       # 線でつながった塊 → そこに現れるネット名
        carriers = defaultdict(set)    # 塊 → 名前で他とつながる要素 (ラベル・電源・階層ラベル)
        members = defaultdict(list)
        for p, net, what in nodes:
            names[find(p)].add(net)
            members[find(p)].append(what)
        for p, name, _ in labels:
            names[find(p)].add(name)
            carriers[find(p)].add(name)
        for rail, p, _ in powers:
            names[find(p)].add(rail)
            carriers[find(p)].add(rail)
        for p, name, _, _ in self.hlabels:
            names[find(p)].add(name)
            carriers[find(p)].add(name)
        for net, p in self.flags:
            names[find(p)].add(net)
        for root, found in names.items():
            if len(found) > 1:
                raise DrawingError(f"short between {sorted(found)}: {sorted(members[root])[:8]} near {root}")
        # 「_」で始まるネットは名前を付けない。線だけでひとつながりになっていること。
        pieces = defaultdict(list)
        for root, found in names.items():
            (net,) = found
            if net.startswith("_"):
                pieces[net].append(sorted(members[root]))
        for net, groups in pieces.items():
            if len(groups) > 1:
                raise DrawingError(f"unnamed net {net} is not fully wired: {groups}")
        # 名前を運ぶものが無い塊には、いちばん長い線にラベルを足す
        for root, found in sorted(names.items()):
            (net,) = found
            if carriers[root] or net.startswith("_"):
                continue
            if net in RAILS:
                raise DrawingError(f"{net} pins {sorted(members[root])[:6]} are wired together "
                                   f"but have no power symbol")
            mine = [s for s in segments if find(s[0]) == root]
            if not mine:
                labels.append((root, net, ANGLE_OF[outward.get(root, (1, 0))]))
                continue
            a, b = max(mine, key=lambda s: (s[0].y == s[1].y, abs(s[0].x - s[1].x) + abs(s[0].y - s[1].y)))
            if a.y == b.y:
                labels.append((min(a, b), net, 0))
            else:
                labels.append((max(a, b, key=lambda p: p.y), net, 90))

        # 電源シンボルと PWR_FLAG が宙に浮いていないか
        wire_points = {p for s in segments for p in s}
        for rail, p, _ in powers:
            if p not in at_point and p not in wire_points and p not in flag_points:
                raise DrawingError(f"power symbol {rail} at {p} touches nothing")

        # 接続点の丸: 線の端が 3 本以上、または線の端 2 本以上 + ピン
        ends = defaultdict(int)
        for a, b in segments:
            ends[a] += 1
            ends[b] += 1
        pins_at = defaultdict(int)
        for p, _, _ in nodes:
            pins_at[p] += 1
        for _, p, _ in powers:
            pins_at[p] += 1
        for _, p in self.flags:
            pins_at[p] += 1
        junctions = [p for p, n in ends.items() if n + pins_at[p] >= 3]

        symbols = []
        for part in self.parts:
            symbols.append({"symbol": part["symbol"], "reference": part["reference"], "value": part["value"],
                            "footprint": part["footprint"], "rotation": part["rot"], "nets": {},
                            "position": {"x": mm(part["at"].x), "y": mm(part["at"].y)}})
        for i, (rail, p, rot) in enumerate(sorted(set(powers), key=lambda v: (v[1], v[0])), start=1):
            symbols.append({"symbol": f"power:{rail}", "reference": f"#PWR{self.index:02d}{i:02d}", "value": rail,
                            "rotation": rot, "nets": {}, "position": {"x": mm(p.x), "y": mm(p.y)}})
        for i, (net, p) in enumerate(self.flags, start=1):
            symbols.append({"symbol": "power:PWR_FLAG", "reference": f"#FLG{self.index:02d}{i:02d}",
                            "value": "PWR_FLAG", "rotation": 0, "nets": {},
                            "position": {"x": mm(p.x), "y": mm(p.y)}})

        sx = "".join(sx_wire(a, b) for a, b in segments)
        sx += "".join(sx_junction(p) for p in sorted(junctions))
        sx += "".join(sx_no_connect(p) for p in sorted(set(no_connects)))
        sx += "".join(sx_label(p, name, angle) for p, name, angle in sorted(set(labels)))
        sx += "".join(sx_hlabel(p, name, shape, angle) for p, name, shape, angle in self.hlabels)
        sx += "".join(sx_text(p, string, size) for string, p, size in self.texts)
        return symbols, sx

    def _place(self, m, path):
        symbols, sx = self._resolve()
        if symbols:
            result = m.call("batch_add_and_connect", schematicPath=str(path), components=symbols)
            placed = re.search(r"Placed (\d+) component", result)
            if not placed or int(placed.group(1)) != len(symbols):
                raise RuntimeError(f"{path.name}: expected {len(symbols)} symbols, got: {result[:1500]}")
            m.call("autoplace_schematic_fields", schematicPath=str(path))
        return sx

    def _finish(self, path, sx):
        """MCP での配置が終わったあとの仕上げ (線などの書き込み、用紙サイズ、文字の位置)。"""
        text = path.read_text()
        if "\n\t(sheet_instances" not in text:
            raise RuntimeError(f"{path.name} is not in KiCad's own layout; run canonical() first")
        text = re.sub(r'\(paper "[^"]*"\)', f'(paper "{self.paper}")', text, count=1)
        at = text.rindex("\n\t(sheet_instances")
        text = text[:at + 1] + sx + text[at + 1:]
        # 反転して置く部品: MCP は反転を受け付けないので、(at ...) の次の行に書き足す
        for part in self.parts:
            if part["mirror"]:
                where = text.index(f'(property "Reference" "{part["reference"]}"')
                start = text.rindex("\n\t(symbol\n", 0, where)
                line_end = text.index("\n", text.index("(at ", start))
                text = text[:line_end] + f'\n\t\t(mirror {part["mirror"]})' + text[line_end:]
        path.write_text(tidy_fields(not_in_bom(text), self.fields))


# 買う部品ではないもの: 部品表には載せない (基板のフットプリントも「部品表・配置表から除く」になっている)
NOT_IN_BOM = ("Connector:TestPoint", "Jumper:SolderJumper", "Mechanical:MountingHole")


def not_in_bom(text):
    """テストパッド・はんだジャンパ・取付穴の (in_bom yes) を no にする。"""
    out, pos = [], 0
    marker = "\n\t(symbol\n\t\t(lib_id "
    while True:
        start = text.find(marker, pos)
        if start < 0:
            break
        end = block_end(text, start + 2)
        block = text[start:end]
        if re.search(r'\(lib_id "(' + "|".join(map(re.escape, NOT_IN_BOM)) + ')', block):
            block = block.replace("\n\t\t(in_bom yes)", "\n\t\t(in_bom no)", 1)
        out.append(text[pos:start])
        out.append(block)
        pos = end
    out.append(text[pos:])
    return "".join(out)


def canonical(path):
    """KiCad 自身に保存し直させて、ファイルの書式 (字下げなど) を KiCad の標準に揃える。

    MCP が書くファイルは字下げが違い、このあとの文字列での加工が当たらないため。
    """
    done = subprocess.run(["kicad-cli", "sch", "upgrade", "--force", str(path)], capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"kicad-cli sch upgrade failed for {path}: {done.stdout} {done.stderr}")


class Sheet(Canvas):
    """1 枚の回路図シート。"""

    PORT_X = 20       # 場所を決めていないポートを並べる列 (格子単位)
    PORT_STUB = 8     # そこから伸ばす線の長さ

    def __init__(self, path, index):
        super().__init__(index)
        self.path = Path(path)
        self.ports = []
        self._column = 0

    def port(self, name, shape, at=None, angle=180):
        """階層ラベル。shape は input / output / bidirectional / passive。

        at を指定するとその点 (線の端やピン) に置く。指定しなければ左端の列に並べ、
        同じ名前のラベルを付けた短い線を出す (シート内の同名ラベルとつながる)。
        """
        self.ports.append((name, shape))
        if at is None:
            a = Pt(self.PORT_X, 28 + 4 * self._column)
            self._column += 1
            self.wire(a, a.right(self.PORT_STUB))
            self.label(a.right(self.PORT_STUB), name, 0)
            self.hlabels.append((a, name, shape, 180))
        else:
            self.hlabels.append((self._pt(at), name, shape, angle))

    def build(self, m):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self.path.unlink()
        # MCP はシートのあるディレクトリのライブラリテーブルでシンボルを探す。
        # 無いと hat: の部品を黙って飛ばすので、必ず置いておく。
        for name, body in (("sym-lib-table", LIB_TABLE_SYM), ("fp-lib-table", LIB_TABLE_FP)):
            (self.path.parent / name).write_text(body)
        m.call("create_schematic", name=self.path.stem, path=str(self.path.parent))
        sx = self._place(m, self.path)
        canonical(self.path)
        self._finish(self.path, sx)
        return self


class Project(Canvas):
    """最上位シート。サブシートの箱を並べ、シートピンにネットラベルを付けてつなぐ。

    part() などで最上位シートに直接置く部品も足せる。
    """

    PITCH = 2         # シートピンの間隔 (格子単位)

    def __init__(self, directory, name):
        super().__init__(0)
        self.dir = Path(directory)
        self.name = name
        self.top = self.dir / f"{name}.kicad_sch"
        self.blocks = []

    def _sheet_pins(self, at, pins, width):
        count = {"L": 0, "R": 0}
        for port, shape, side, net in pins:
            count[side] += 1
            yield Pt(at.x if side == "L" else at.x + width, at.y + self.PITCH * count[side]), port, shape, side, net

    def block(self, sheet_path, title, at, pins, width=28):
        """サブシートを置く。pins は [(ポート名, shape, 'L' か 'R', 最上位でのネット名), ...]。

        ネット名が None のシートピンには未接続マークを付ける。
        """
        at = Pt(at)
        self.blocks.append((Path(sheet_path), title, at, pins, width))
        for p, _, _, side, net in self._sheet_pins(at, pins, width):
            self.terminals.append((p, net, 180 if side == "L" else 0))

    def build(self, m):
        self.dir.mkdir(parents=True, exist_ok=True)
        if not (self.dir / f"{self.name}.kicad_pro").exists():
            m.call("create_project", path=str(self.dir), name=self.name)
        if self.top.exists():
            self.top.unlink()
        m.call("create_schematic", name=self.name, path=str(self.dir))
        (self.dir / "sym-lib-table").write_text(LIB_TABLE_SYM)
        (self.dir / "fp-lib-table").write_text(LIB_TABLE_FP)
        top = str(self.top)
        for sheet_path, title, at, pins, width in self.blocks:
            rows = max(sum(1 for p in pins if p[2] == side) for side in "LR")
            height = self.PITCH * (max(rows, 1) + 1)
            m.call("add_hierarchical_sheet", schematicPath=top, subsheetPath=str(sheet_path),
                   sheetName=title, position={"x": mm(at.x), "y": mm(at.y)},
                   size={"width": mm(width), "height": mm(height)})
        sx = self._place(m, self.top)
        # MCP は Sheetfile を絶対パスで書くので、プロジェクトからの相対パスに直す。
        text = self.top.read_text()
        for sheet_path, *_ in self.blocks:
            rel = os.path.relpath(sheet_path, self.dir)
            text = text.replace(f'"Sheetfile" "{sheet_path}"', f'"Sheetfile" "{rel}"')
        self.top.write_text(text)
        canonical(self.top)
        text = self.top.read_text()
        for sheet_path, title, at, pins, width in self.blocks:
            # シートピンを箱の中に書き足す
            start = text.rfind("\n\t(sheet", 0, text.index(f'"Sheetname" "{title}"')) + 1
            end = block_end(text, start + 1)
            pins_sx = "".join(sx_sheet_pin(p, port, shape, side)
                              for p, port, shape, side, _ in self._sheet_pins(at, pins, width))
            text = text[:end - 1].rstrip("\t") + pins_sx + "\t)" + text[end:]
        self.top.write_text(text)
        self._finish(self.top, sx)
        return self

    def erc(self):
        """kicad-cli で ERC を実行し、(メッセージ数, レポート本文) を返す。"""
        report = self.dir / "erc.rpt"
        subprocess.run(["kicad-cli", "sch", "erc", str(self.top), "-o", str(report),
                        "--severity-all"], capture_output=True, text=True)
        body = report.read_text()
        found = re.search(r"ERC messages:\s*(\d+)", body)
        return (int(found.group(1)) if found else -1), body

    def export_pdf(self, out):
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["kicad-cli", "sch", "export", "pdf", str(self.top), "-o", str(out)],
                       capture_output=True, text=True)
