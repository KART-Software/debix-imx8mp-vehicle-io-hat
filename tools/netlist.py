"""回路図のネットリストを kicad-cli で書き出して読む。

    comps, pad_net = read_netlist(export_netlist("debix/debix-hat.kicad_sch"))

comps は {部品番号: {value, footprint, path}}、pad_net は {(部品番号, ピン番号): ネット名}。
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path


# --- S 式の最小パーサ -------------------------------------------------------

_TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+')


def parse_sexpr(text):
    stack, cur = [], []
    for tok in _TOKEN.findall(text):
        if tok == "(":
            stack.append(cur)
            cur = []
        elif tok == ")":
            done, cur = cur, stack.pop()
            cur.append(done)
        elif tok.startswith('"'):
            cur.append(tok[1:-1].replace('\\"', '"').replace("\\\\", "\\"))
        else:
            cur.append(tok)
    return cur[0]


def children(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


def child(node, name):
    found = children(node, name)
    return found[0] if found else None


def value(node, name, default=""):
    c = child(node, name)
    return c[1] if c and len(c) > 1 else default


# --- ネットリスト ------------------------------------------------------------

def export_netlist(schematic):
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "board.net"
        res = subprocess.run(
            ["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr",
             str(schematic), "-o", str(out)],
            capture_output=True, text=True)
        if res.returncode != 0 or not out.exists():
            sys.exit(f"kicad-cli failed:\n{res.stdout}\n{res.stderr}")
        return parse_sexpr(out.read_text())


def read_netlist(tree):
    comps = {}
    for comp in children(child(tree, "components"), "comp"):
        ref = value(comp, "ref")
        sheet = value(child(comp, "sheetpath"), "tstamps", "/")
        comps[ref] = {
            "value": value(comp, "value"),
            "footprint": value(comp, "footprint"),
            "path": sheet.rstrip("/") + "/" + value(comp, "tstamps"),
        }
    pad_net = {}
    for net in children(child(tree, "nets"), "net"):
        name = value(net, "name")
        for node in children(net, "node"):
            pad_net[(value(node, "ref"), value(node, "pin"))] = name
    return comps, pad_net
