"""回路図をスクリプトから組み立てるための道具。

KiCad MCP サーバー (mixelpixx/KiCAD-MCP-Server) をサブプロセスで起動し、その
ツールを呼んで .kicad_sch を作る。部品は格子上に置き、各ピンにネットラベルを
付けて結線する (配線は引かない)。シート間の接続は階層ラベルとシートピンで行う。

座標はすべて 1.27 mm 格子の単位で書く (at=(40, 30) は 50.8 mm, 38.1 mm)。

MCP サーバーの場所は環境変数 KICAD_MCP_SERVER で変えられる。
"""
import json
import os
import re
import select
import subprocess
import time
import uuid
from pathlib import Path

G = 1.27  # KiCad の回路図の接続格子 [mm]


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


def mm(at):
    return round(at[0] * G, 2), round(at[1] * G, 2)


def mcp_shape(shape):
    """MCP のツールは passive を受け付けないので、いったん bidirectional で置いて後で書き換える。"""
    return "bidirectional" if shape == "passive" else shape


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
        return {"Reference": (0, 0, None, True), "Value": (0, 0, None, True)}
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
        # IC やコネクタ: 本体の左上の角の外側に、右揃えで 2 行。上辺や左辺のピンのラベルと重ならない。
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


def tidy_fields(text):
    """置いてある全部品について、部品番号と値の文字を field_layout の位置に置き直す。"""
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
        layout = field_layout(lib_id, ref, rot, corners.get(lib_id))
        if layout:
            for name, (dx, dy, justify, hide) in layout.items():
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


def untangle(text):
    """MCP が引いた直結の線のうち、見づらいものをラベルに置き換える。

    MCP は同じネットのピンが 14 mm 以内で向かい合っていると、ラベルを置かずに 2 本のピンを
    直接結ぶ。縦に並んだ部品どうしなら見やすいが、2 列コネクタでは本体を斜めや横に
    突っ切る線になるので、そういう線だけ消して、ラベルの無い側にラベルを置く。
    """
    labels = {(x, y): (name, int(angle)) for name, x, y, angle in
              re.findall(r'\(label "([^"]+)"\s*\(at ([-\d.]+) ([-\d.]+) (\d+)\)', text)}
    wires = list(re.finditer(r'\n\t\(wire\s*\(pts\s*\(xy ([-\d.]+) ([-\d.]+)\)\s*\(xy ([-\d.]+) ([-\d.]+)\)\s*\)',
                             text))
    for m in reversed(wires):
        a, b = (m.group(1), m.group(2)), (m.group(3), m.group(4))
        dx, dy = abs(float(a[0]) - float(b[0])), abs(float(a[1]) - float(b[1]))
        diagonal = dx > 0.01 and dy > 0.01
        across = dy <= 0.01 and dx >= 12
        if not (diagonal or across) or (a in labels) == (b in labels):
            continue
        have, need = (a, b) if a in labels else (b, a)
        name, angle = labels[have]
        angle = (angle + 180) % 360
        justify = "left" if angle in (0, 90) else "right"
        label = (f'(label "{name}"\n\t\t(at {need[0]} {need[1]} {angle})\n\t\t(effects\n\t\t\t(font\n'
                 f'\t\t\t\t(size 1.27 1.27)\n\t\t\t)\n\t\t\t(justify {justify} bottom)\n\t\t)\n'
                 f'\t\t(uuid "{uuid.uuid4()}")\n\t)')
        start = m.start() + 2
        text = text[:start] + label + text[block_end(text, start):]
    return text


class Canvas:
    """部品・電源シンボル・未接続マーク・注記を溜めておき、回路図ファイルに書き出す。

    index は回路図ごとの通し番号で、電源シンボルの参照番号 (#PWR0301 など) が
    プロジェクト内で重ならないようにするために使う。
    """

    paper = "A4"

    def __init__(self, index):
        self.index = index
        self.parts, self.ncs, self.texts = [], [], []
        self._pwr = 0

    def part(self, symbol, ref, value, footprint, at, nets, rot=0):
        """nets は {ピン番号: ネット名}。ネット名が None のピンには未接続マークを付ける。"""
        x, y = mm(at)
        self.parts.append({
            "symbol": symbol, "reference": ref, "value": value, "footprint": footprint,
            "position": {"x": x, "y": y}, "rotation": rot,
            "nets": {str(pin): net for pin, net in nets.items() if net is not None},
        })
        self.nc(ref, *[pin for pin, net in nets.items() if net is None])

    def _power_symbol(self, symbol, value, net, at, prefix):
        self._pwr += 1
        x, y = mm(at)
        self.parts.append({
            "symbol": symbol, "reference": f"{prefix}{self.index:02d}{self._pwr:02d}",
            "value": value, "position": {"x": x, "y": y}, "nets": {"1": net},
        })

    def power(self, rail, at):
        """電源シンボルを置き、同名のローカルラベルの付いたネットを全シート共通の電源につなぐ。"""
        self._power_symbol(f"power:{rail}", rail, rail, at, "#PWR")

    def flag(self, net, at):
        """PWR_FLAG。コネクタなど受動素子から来る電源ネットを ERC に電源と認めさせる。"""
        self._power_symbol("power:PWR_FLAG", "PWR_FLAG", net, at, "#FLG")

    def nc(self, ref, *pins):
        self.ncs += [{"componentRef": ref, "pinName": str(p)} for p in pins]

    def text(self, string, at, size=2.0):
        self.texts.append((string, at, size))

    def _place(self, m, path):
        sch = str(path)
        if self.parts:
            result = m.call("batch_add_and_connect", schematicPath=sch, components=self.parts)
            placed = re.search(r"Placed (\d+) component", result)
            pins = sum(len(p["nets"]) for p in self.parts)
            connected = re.search(r"connected (\d+) pin", result)
            if (not placed or int(placed.group(1)) != len(self.parts)
                    or not connected or int(connected.group(1)) != pins):
                raise RuntimeError(f"{path.name}: expected {len(self.parts)} parts / "
                                   f"{pins} pins, got: {result[:1500]}")
        if self.ncs:
            m.call("batch_add_no_connects", schematicPath=sch, pins=self.ncs)
        for string, at, size in self.texts:
            x, y = mm(at)
            m.call("add_schematic_text", schematicPath=sch, text=string, position=[x, y],
                   fontSize=size)

    def _finish(self, path):
        """MCP での編集が全部終わったあとの仕上げ (用紙サイズ、見づらい直結線、文字の位置)。"""
        text = path.read_text()
        text = re.sub(r'\(paper "[^"]*"\)', f'(paper "{self.paper}")', text, count=1)
        path.write_text(tidy_fields(untangle(text)))


class Sheet(Canvas):
    """1 枚の回路図シート。部品・電源シンボル・ポートを溜めて build() で書き出す。"""

    PORT_X = 20       # ポートを並べる列 (格子単位)
    PORT_STUB = 8     # ポートから伸ばす配線の長さ

    def __init__(self, path, index):
        super().__init__(index)
        self.path = Path(path)
        self.ports = []

    def port(self, name, shape):
        """階層ラベル。shape は input / output / bidirectional / passive。"""
        self.ports.append((name, shape))

    def build(self, m):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self.path.unlink()
        # MCP はシートのあるディレクトリのライブラリテーブルでシンボルを探す。
        # 無いと hat: の部品を黙って飛ばすので、必ず置いておく。
        for name, body in (("sym-lib-table", LIB_TABLE_SYM), ("fp-lib-table", LIB_TABLE_FP)):
            (self.path.parent / name).write_text(body)
        m.call("create_schematic", name=self.path.stem, path=str(self.path.parent))
        sch = str(self.path)
        self._place(m, self.path)
        for i, (name, shape) in enumerate(self.ports):
            y = round((28 + 4 * i) * G, 2)
            x0, x1 = round(self.PORT_X * G, 2), round((self.PORT_X + self.PORT_STUB) * G, 2)
            m.call("add_schematic_wire", schematicPath=sch, waypoints=[[x0, y], [x1, y]],
                   snapToPins=False)
            m.call("add_schematic_hierarchical_label", schematicPath=sch, text=name,
                   position=[x0, y], shape=mcp_shape(shape), orientation=180)
            m.call("add_schematic_net_label", schematicPath=sch, netName=name, position=[x1, y])
        m.call("autoplace_schematic_fields", schematicPath=sch)
        text = self.path.read_text()
        for name, shape in self.ports:
            if shape == "passive":
                text, n = re.subn(r'(\(hierarchical_label "%s"\s*\(shape )bidirectional' % re.escape(name),
                                  r"\1passive", text)
                assert n == 1, (self.path.name, name, n)
        self.path.write_text(text)
        self._finish(self.path)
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

    def block(self, sheet_path, title, at, pins, width=28):
        """サブシートを置く。pins は [(ポート名, shape, 'L' か 'R', 最上位でのネット名), ...]。

        ネット名が None のシートピンには未接続マークを付ける。
        """
        self.blocks.append((Path(sheet_path), title, at, pins, width))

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
            x, y = mm(at)
            m.call("add_hierarchical_sheet", schematicPath=top, subsheetPath=str(sheet_path),
                   sheetName=title, position={"x": x, "y": y},
                   size={"width": round(width * G, 2), "height": round(height * G, 2)})
            count = {"L": 0, "R": 0}
            for port, shape, side, net in pins:
                count[side] += 1
                px = round((at[0] if side == "L" else at[0] + width) * G, 2)
                py = round((at[1] + self.PITCH * count[side]) * G, 2)
                m.call("add_sheet_pin", schematicPath=top, sheetName=title, pinName=port,
                       pinType=mcp_shape(shape), position=[px, py],
                       orientation=180 if side == "L" else 0)
                if net is None:
                    m.call("add_no_connect", schematicPath=top, position=[px, py])
                else:
                    m.call("add_schematic_net_label", schematicPath=top, netName=net,
                           position=[px, py], orientation=180 if side == "L" else 0)
        self._place(m, self.top)
        m.call("autoplace_schematic_fields", schematicPath=top)
        # MCP は Sheetfile を絶対パスで書くので、プロジェクトからの相対パスに直す。
        text = self.top.read_text()
        for sheet_path, *_ in self.blocks:
            rel = os.path.relpath(sheet_path, self.dir)
            text = text.replace(f'"Sheetfile" "{sheet_path}"', f'"Sheetfile" "{rel}"')
        for _, title, _, pins, _ in self.blocks:
            start = text.rfind("\n\t(sheet", 0, text.index(f'"Sheetname" "{title}"')) + 2
            end = block_end(text, start)
            block = text[start:end]
            # passive のシートピンを、そのシートの箱の中だけで書き換える。
            for port, shape, _, _ in pins:
                if shape == "passive":
                    block, n = re.subn(r'(\(pin "%s" )bidirectional' % re.escape(port), r"\1passive", block)
                    assert n == 1, (title, port, n)
            # MCP はシートピンの文字の揃えを逆に書く (文字が箱の外に出る) ので直す。
            block = re.sub(r'(\(pin "[^"]+" \w+\s*\(at [-\d.]+ [-\d.]+ 180\).*?\(justify )right', r"\1left",
                           block, flags=re.S)
            block = re.sub(r'(\(pin "[^"]+" \w+\s*\(at [-\d.]+ [-\d.]+ 0\).*?\(justify )left', r"\1right",
                           block, flags=re.S)
            text = text[:start] + block + text[end:]
        self.top.write_text(text)
        self._finish(self.top)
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
