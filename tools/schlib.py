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


class Sheet:
    """1 枚の回路図シート。部品・電源シンボル・ポートを溜めて build() で書き出す。

    index はシートごとの通し番号で、電源シンボルの参照番号 (#PWR0301 など) が
    プロジェクト内で重ならないようにするために使う。
    """

    PORT_X = 20       # ポートを並べる列 (格子単位)
    PORT_STUB = 8     # ポートから伸ばす配線の長さ

    def __init__(self, path, index):
        self.path = Path(path)
        self.index = index
        self.parts, self.ports, self.ncs, self.texts = [], [], [], []
        self._pwr = 0

    def part(self, symbol, ref, value, footprint, at, nets, rot=0):
        x, y = mm(at)
        self.parts.append({
            "symbol": symbol, "reference": ref, "value": value, "footprint": footprint,
            "position": {"x": x, "y": y}, "rotation": rot,
            "nets": {str(pin): net for pin, net in nets.items()},
        })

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

    def port(self, name, shape):
        """階層ラベル。shape は input / output / bidirectional / passive。"""
        self.ports.append((name, shape))

    def nc(self, ref, *pins):
        self.ncs += [{"componentRef": ref, "pinName": str(p)} for p in pins]

    def text(self, string, at, size=2.0):
        self.texts.append((string, at, size))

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
        if self.parts:
            result = m.call("batch_add_and_connect", schematicPath=sch, components=self.parts)
            placed = re.search(r"Placed (\d+) component", result)
            pins = sum(len(p["nets"]) for p in self.parts)
            connected = re.search(r"connected (\d+) pin", result)
            if (not placed or int(placed.group(1)) != len(self.parts)
                    or not connected or int(connected.group(1)) != pins):
                raise RuntimeError(f"{self.path.name}: expected {len(self.parts)} parts / "
                                   f"{pins} pins, got: {result[:1500]}")
        for i, (name, shape) in enumerate(self.ports):
            y = round((28 + 4 * i) * G, 2)
            x0, x1 = round(self.PORT_X * G, 2), round((self.PORT_X + self.PORT_STUB) * G, 2)
            m.call("add_schematic_wire", schematicPath=sch, waypoints=[[x0, y], [x1, y]],
                   snapToPins=False)
            m.call("add_schematic_hierarchical_label", schematicPath=sch, text=name,
                   position=[x0, y], shape=shape, orientation=180)
            m.call("add_schematic_net_label", schematicPath=sch, netName=name, position=[x1, y])
        if self.ncs:
            m.call("batch_add_no_connects", schematicPath=sch, pins=self.ncs)
        for string, at, size in self.texts:
            x, y = mm(at)
            m.call("add_schematic_text", schematicPath=sch, text=string, position=[x, y],
                   fontSize=size)
        m.call("autoplace_schematic_fields", schematicPath=sch)
        return self


class Project:
    """最上位シート。サブシートの箱を並べ、シートピンにネットラベルを付けてつなぐ。"""

    def __init__(self, directory, name):
        self.dir = Path(directory)
        self.name = name
        self.top = self.dir / f"{name}.kicad_sch"
        self.blocks = []

    def block(self, sheet_path, title, at, pins, width=28):
        """サブシートを置く。pins は [(ポート名, shape, 'L' か 'R', 最上位でのネット名), ...]。"""
        self.blocks.append((Path(sheet_path), title, at, pins, width))

    def build(self, m, extra=None):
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
            height = 4 * (rows + 1)
            x, y = mm(at)
            m.call("add_hierarchical_sheet", schematicPath=top, subsheetPath=str(sheet_path),
                   sheetName=title, position={"x": x, "y": y},
                   size={"width": round(width * G, 2), "height": round(height * G, 2)})
            count = {"L": 0, "R": 0}
            for port, shape, side, net in pins:
                count[side] += 1
                px = round((at[0] if side == "L" else at[0] + width) * G, 2)
                py = round((at[1] + 4 * count[side]) * G, 2)
                m.call("add_sheet_pin", schematicPath=top, sheetName=title, pinName=port,
                       pinType=shape, position=[px, py], orientation=180 if side == "L" else 0)
                m.call("add_schematic_net_label", schematicPath=top, netName=net, position=[px, py],
                       orientation=180 if side == "L" else 0)
        if extra:
            extra(m, top)
        # MCP は Sheetfile を絶対パスで書くので、プロジェクトからの相対パスに直す。
        text = self.top.read_text()
        for sheet_path, *_ in self.blocks:
            rel = os.path.relpath(sheet_path, self.dir)
            text = text.replace(f'"Sheetfile" "{sheet_path}"', f'"Sheetfile" "{rel}"')
        self.top.write_text(text)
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
