"""回路図のネットリストを kicad-cli に出させて読む。

    parts, pad_net = read(schematic)

parts は {部品番号: {value, footprint, sheet, path, fields, no_bom, no_pos, dnp}}、pad_net は {(部品番号, ピン番号): ネット名}。
path は基板のフットプリントに書く「/シートの箱の UUID/記号の UUID」。
"""
import subprocess
import tempfile
from pathlib import Path

from sexpr import find, first, parse


def _value(node, name, default=""):
    child = first(node, name) if node else None
    return str(child[1]) if child and len(child) > 1 else default


def read(schematic):
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "netlist.net"
        r = subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(out), str(schematic)],
                           capture_output=True, text=True)
        if not out.exists():
            raise RuntimeError(f"ネットリストを出せない: {r.stdout}{r.stderr}")
        tree = parse(out.read_text())
    parts = {}
    for comp in find(first(tree, "components"), "comp"):
        props = {_value(p, "name"): _value(p, "value") for p in find(comp, "property")}
        sheet = first(comp, "sheetpath")
        fields = {}
        for f in find(first(comp, "fields") or [], "field"):
            fields[_value(f, "name")] = str(f[2]) if len(f) > 2 else ""
        parts[_value(comp, "ref")] = {
            "value": _value(comp, "value"), "footprint": _value(comp, "footprint"),
            "sheet": _value(sheet, "names"), "path": _value(sheet, "tstamps") + _value(comp, "tstamps"),
            "sheetname": props.get("Sheetname", ""), "sheetfile": props.get("Sheetfile", ""),
            "fields": fields, "description": _value(comp, "description"),
            "no_bom": "exclude_from_bom" in props, "no_pos": "exclude_from_pos_files" in props, "dnp": "dnp" in props,
        }
    pad_net = {}
    for net in find(first(tree, "nets"), "net"):
        for node in find(net, "node"):
            pad_net[(_value(node, "ref"), _value(node, "pin"))] = _value(net, "name")
    return parts, pad_net
