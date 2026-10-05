"""シンボルライブラリからピンの位置を読む。

回路図に線を引くには、置いた部品の各ピンがどこに来るかを先に知る必要がある。
KiCad のシンボルライブラリ (.kicad_sym) を直接読んで求める。

座標の約束:
  - ライブラリ内は Y が上向き、回路図は Y が下向き。
  - ピンの (at x y 角度) は接続点 (ピンの外側の端) の位置。角度は接続点から本体へ向かう向き。
  - 部品の回転は画面上で反時計回り。
"""
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STOCK = Path("/usr/share/kicad/symbols")
LOCAL = {"hat": ROOT / "lib" / "hat.kicad_sym", "hat_modules": ROOT / "lib" / "hat_modules.kicad_sym"}

_PIN = re.compile(r'\(pin (\w+) \w+\s*\(at ([-\d.]+) ([-\d.]+) (\d+)\)\s*\(length ([-\d.]+)\)'
                  r'(?:\s*\(hide yes\))?\s*\(name "((?:[^"\\]|\\.)*)".*?\(number "([^"]*)"', re.S)


def _block_end(text, start):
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


@lru_cache(maxsize=None)
def _library(name):
    path = LOCAL.get(name, STOCK / f"{name}.kicad_sym")
    return path.read_text()


@lru_cache(maxsize=None)
def pins(lib_id):
    """{ピン番号: (x, y, 角度, 名前, 電気的種別)}。座標は mm、ライブラリの向き (Y が上)。"""
    lib, name = lib_id.split(":", 1)
    text = _library(lib)
    start = text.find(f'\n\t(symbol "{name}"\n')
    if start < 0:
        raise KeyError(f"symbol {lib_id} not found")
    block = text[start + 2:_block_end(text, start + 2)]
    parent = re.search(r'\(extends "([^"]+)"\)', block)
    if parent:
        return pins(f"{lib}:{parent.group(1)}")
    found = {}
    for etype, x, y, angle, _length, pin_name, number in _PIN.findall(block):
        found[number] = (float(x), float(y), int(angle), pin_name, etype)
    if not found and "(pin " in block:
        raise ValueError(f"no pins parsed for {lib_id}")
    return found                      # ピンの無いシンボル (取付穴など) は空


def _rotate(x, y, rot):
    """ライブラリ座標の点を反時計回りに rot 度回す。"""
    rot %= 360
    if rot == 0:
        return x, y
    if rot == 90:
        return -y, x
    if rot == 180:
        return -x, -y
    if rot == 270:
        return y, -x
    raise ValueError(f"rotation {rot} not supported")


def pin_offset(lib_id, number, rot=0, mirror=None):
    """部品の原点から見たピン接続点の位置 (mm、回路図の向き) と、外向きの方向 (dx, dy)。

    mirror は KiCad の (mirror x) / (mirror y) と同じ意味で、回転のあとに画面上で反転する
    ("y" は左右反転、"x" は上下反転)。
    """
    x, y, angle, _, _ = pins(lib_id)[str(number)]
    px, py = _rotate(x, y, rot)
    # 角度は接続点から本体へ向かう向き。外向きはその逆。
    bx, by = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[angle]
    bx, by = _rotate(bx, by, rot)
    point, outward = (px, -py), (-bx, by)
    if mirror == "y":
        point, outward = (-point[0], point[1]), (-outward[0], outward[1])
    elif mirror == "x":
        point, outward = (point[0], -point[1]), (outward[0], -outward[1])
    return point, outward


if __name__ == "__main__":
    import sys
    for lib_id in sys.argv[1:]:
        print(lib_id)
        for number, (x, y, angle, name, etype) in sorted(pins(lib_id).items(), key=lambda kv: (len(kv[0]), kv[0])):
            (ox, oy), out = pin_offset(lib_id, number)
            print(f"   {number:>4} {name:<22} {etype:<14} at ({ox / 1.27:+.0f}, {oy / 1.27:+.0f}) grid, outward {out}")
