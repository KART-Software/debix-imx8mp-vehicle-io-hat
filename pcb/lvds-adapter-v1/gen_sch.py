#!/usr/bin/env python3
"""design.py から回路図 (lvds-adapter.kicad_sch) と自作シンボル (lib/) を作る。

- シンボルは KiCad 10 の標準ライブラリ (/usr/share/kicad/symbols) から取り、回路図に埋め込む。
  派生シンボル (extends) は親の図形を取り込んで展開する
- 各ピンから短い線を出し、端にネット名のラベルを置く (線を引き回さない)。つながないピンには
  未接続のフラグ
- UUID は参照番号とピンから決まるので、作り直しても差分が出ない
"""
import json
import sys
import uuid
from pathlib import Path

import design
import sexp
from sexp import Str

HERE = Path(__file__).resolve().parent
NAME = "lvds-adapter"
KICAD_SYM = Path("/usr/share/kicad/symbols")
NS = uuid.UUID("6f1d2a1e-1c4b-4c9e-9a51-7d0e3b2f8a10")
ROOT_UUID = str(uuid.uuid5(NS, "root"))
STUB = 2.54


def uid(*parts):
    return Str(uuid.uuid5(NS, "/".join(str(p) for p in parts)))


def at(x, y, a=0):
    return ["at", round(x, 4), round(y, 4), a]


def font(size=1.27, **kw):
    f = ["font", ["size", size, size]]
    return f


def effects(justify=None, hide=False, size=1.27):
    e = ["effects", font(size)]
    if justify:
        e.append(["justify"] + justify)
    if hide:
        e.append(["hide", "yes"])
    return e


# ---------------------------------------------------------------- 自作シンボル

def prop(name, value, x=0, y=0, hide=False, a=0):
    p = ["property", Str(name), Str(value), at(x, y, a), effects(hide=hide)]
    return p


def pin(kind, x, y, angle, length, name, number):
    return ["pin", kind, "line", at(x, y, angle), ["length", length],
            ["name", Str(name), effects()], ["number", Str(number), effects()]]


def rect(x0, y0, x1, y1):
    return ["rectangle", ["start", x0, y0], ["end", x1, y1],
            ["stroke", ["width", 0.254], ["type", "default"]], ["fill", ["type", "background"]]]


def two_sided(name, ref, value, footprint, datasheet, descr, width, left, right):
    """左右にピンを並べたシンボル。left / right は [(ピン番号, 名前, 種類) または None (空き行)]"""
    rows = max(len(left), len(right))
    body = ["symbol", Str(f"{name}_0_1"), rect(0, 2.54, width, -rows * 2.54)]
    pl = ["symbol", Str(f"{name}_1_1")]
    for side, items in (("L", left), ("R", right)):
        for r, it in enumerate(items):
            if it is None:
                continue
            num, label, kind = it
            if side == "L":
                pl.append(pin(kind, -5.08, -r * 2.54, 0, 5.08, label, num))
            else:
                pl.append(pin(kind, width + 5.08, -r * 2.54, 180, 5.08, label, num))
    return ["symbol", Str(name), ["pin_names", ["offset", 1.016]],
            ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"],
            prop("Reference", ref, 0, 5.08), prop("Value", value, width / 2, 5.08),
            prop("Footprint", footprint, 0, 0, True), prop("Datasheet", datasheet, 0, 0, True),
            prop("Description", descr, 0, 0, True), body, pl]


# J2 (パネル) の右側の並び: 行 → (パネルのピン) / None
J2_RIGHT = [2, 3, 28, 33, 34, None, 39, 40, 31, 32, None,
            7, 10, 13, 16, 19, 22, 25, 30, "MP", None, 5, None, None, None, None, 6, None,
            1, 4, 23, 24, 26, 27, 29, 35, 36, 37, 38]
J2_LEFT = [8, 9, 11, 12, 14, 15, 17, 18, 20, 21]
# J1 (DE-15) の並び。右は J2 の左と同じ順 (対ごとに − と +)
J1_RIGHT = [6, 1, 7, 2, 8, 3, 9, 4, 10, 5]
J1_LEFT = [11, None, 12, 13, 14, 15, "SH"]


def custom_symbols():
    syms = {}
    # TPS61169 (SC-70-5、データシート 図 4-1): 1 SW、2 GND、3 FB、4 CTRL、5 VIN
    # 回路図で左から右へ流れるよう、左に SW・FB、右に VIN・CTRL を置く
    body = ["symbol", Str("TPS61169_0_1"), rect(-7.62, 7.62, 7.62, -7.62)]
    pins = ["symbol", Str("TPS61169_1_1"),
            pin("passive", -10.16, 5.08, 0, 2.54, "SW", "1"),
            pin("input", -10.16, 0, 0, 2.54, "FB", "3"),
            pin("power_in", 10.16, 5.08, 180, 2.54, "VIN", "5"),
            pin("input", 10.16, 0, 180, 2.54, "CTRL", "4"),
            pin("power_in", 0, -10.16, 90, 2.54, "GND", "2")]
    syms["TPS61169"] = ["symbol", Str("TPS61169"), ["pin_names", ["offset", 1.016]],
                        ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"],
                        prop("Reference", "U", 0, 11.43), prop("Value", "TPS61169", 0, 8.89),
                        prop("Footprint", "Package_TO_SOT_SMD:SOT-353_SC-70-5", 0, 0, True),
                        prop("Datasheet", "https://www.ti.com/lit/ds/symlink/tps61169.pdf", 0, 0, True),
                        prop("Description", "LED driver, boost, 40 V, 1.2 A min switch current limit, SC-70-5", 0, 0, True),
                        body, pins]

    def panel(p):
        if p is None:
            return None
        if p == "MP":
            return ("MP", "SHELL", "passive")
        name = design.PANEL[p]
        return (str(design.fpc_pad(p)), f"{name}({p})", "no_connect" if name == "NC" else "passive")
    syms["RVT50_FPC40"] = two_sided(
        "RVT50_FPC40", "J", "RVT50HQLNWN00",
        "Connector_FFC-FPC:Amphenol_F32Q-1A7x1-11040_1x40-1MP_P0.5mm_Horizontal",
        "https://download.riverdi.com/RVT50HQLNWN00/DS_RVT50HQLNWN00_Rev.1.0.pdf",
        "Riverdi RVT50HQLNWN00 40-pin LVDS FPC on Amphenol F32Q (top contact). Pin name = panel pin and signal, pin number = F32Q pad (pad n = panel 41-n)",
        30.48, [panel(p) for p in J2_LEFT], [panel(p) for p in J2_RIGHT])

    def de15(n):
        if n is None:
            return None
        if n == "SH":
            return ("SH", "SHELL", "passive")
        sig = design.J1_DSUB[n]
        short = {"VDD_LVDS": "5V"}.get(sig) or sig.replace("LVDS0_", "").replace("_N", "-").replace("_P", "+")
        return (str(n), short, "passive")
    syms["DEBIX_DE15"] = two_sided(
        "DEBIX_DE15", "J", "DEBIX LVDS0",
        "Connector_Dsub:DSUB-15-HD_Pins_Vertical_P2.29x1.98mm_MountingHoles", "",
        "DE-15 male (vertical, board-side 4-40 nuts) carrying DEBIX Infinity J10 LVDS0, 5 V and GND. "
        "Pin name = J10 signal",
        25.4, [de15(n) for n in J1_LEFT], [de15(n) for n in J1_RIGHT])
    return syms


# ---------------------------------------------------------------- 標準ライブラリから取り込む

_libs = {}


def std_symbol(lib_id):
    lib, name = lib_id.split(":")
    if lib not in _libs:
        _libs[lib] = {s[1]: s for s in sexp.find_all(sexp.parse((KICAD_SYM / f"{lib}.kicad_sym").read_text())[0], "symbol")}
    syms = _libs[lib]
    s = syms[name]
    ext = sexp.find(s, "extends")
    if not ext:
        return s
    base = syms[ext[1]]
    out = ["symbol", Str(name)]
    # 親のフラグ類 → 子のプロパティ → 親の図形 (サブシンボルの名前は子の名前に付け替える)
    for x in base[2:]:
        if isinstance(x, list) and x[0] in ("pin_numbers", "pin_names", "exclude_from_sim", "in_bom", "on_board"):
            out.append(x)
    for x in s[2:]:
        if isinstance(x, list) and x[0] == "property":
            out.append(x)
    for sub in sexp.find_all(base, "symbol"):
        out.append(["symbol", Str(name + sub[1][len(ext[1]):])] + sub[2:])
    return out


def lib_symbol(lib_id, customs):
    lib, name = lib_id.split(":")
    s = customs[name] if lib == "lvds_adapter" else std_symbol(lib_id)
    return ["symbol", Str(lib_id)] + s[2:]


def symbol_pins(sym):
    """(番号, x, y, 角度, 種類) の一覧。座標はシンボル内 (y は上が正)"""
    out = []
    for sub in sexp.find_all(sym, "symbol"):
        for p in sexp.find_all(sub, "pin"):
            a = sexp.find(p, "at")
            out.append((sexp.find(p, "number")[1], float(a[1]), float(a[2]), int(float(a[3])), p[1]))
    return out


# ---------------------------------------------------------------- 描画

G = 1.27


def g(v):
    """1.27 mm の格子に丸める (ピンの先と線の端を必ず一致させる)"""
    return round(round(v / G) * G, 4)


def rotate(sx, sy, rot):
    """回路図の向き (y 下向き) で、反時計回りに rot 度"""
    c, s_ = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[rot]
    return sx * c + sy * s_, -sx * s_ + sy * c


class Sheet:
    def __init__(self, customs):
        self.customs = customs
        self.used = {}
        self.items = []
        self.segs = []            # (a, b) 線
        self.pins = {}            # (ref, num) -> 点
        self.points = []          # 接続点 (ピンの先・電源シンボル)
        self.labels = []          # (名前, 点, 角度)
        self.npwr = 0
        self.refs = set()

    def lib(self, lib_id):
        if lib_id not in self.used:
            self.used[lib_id] = lib_symbol(lib_id, self.customs)
        return self.used[lib_id]

    def place(self, ref, xy, rot=0, part_=None, lib_id=None, value=None, hide_ref=False, footprint="", field_at=None,
              field_xy=None, upright=False):
        """field_at: 文字の位置 (記号の座標、y 上向き、回転前)。field_xy: 文字の位置 (部品からの差、シートの座標)。
        upright: 90°/270° 回した部品の文字を横書きにする (KiCad の文字の角度は部品の回転からの相対)"""
        p = part_ or (design.by_ref(ref) if not ref.startswith("#") else None)
        lib_id = lib_id or p["lib_id"]
        sym = self.lib(lib_id)
        x, y = g(xy[0]), g(xy[1])
        pins = symbol_pins(sym)
        fields = {}
        for pr in sexp.find_all(sym, "property"):
            a_ = sexp.find(pr, "at")
            sx, sy = (field_at or {}).get(pr[1], (float(a_[1]), float(a_[2])))
            dx, dy = rotate(sx, -sy, rot)
            eff = sexp.find(pr, "effects")
            just = sexp.find(eff, "justify") if eff else None
            jj = [j for j in just[1:] if j in ("left", "right", "top", "bottom")] if just else None
            if pr[1] in (field_xy or {}):
                dx, dy = field_xy[pr[1]]
                jj = None                                  # 位置を決めた文字は中央揃え
            ang = int(float(a_[3])) if len(a_) > 3 else 0
            if upright and rot in (90, 270):
                ang = 90
            fields[pr[1]] = (round(x + dx, 4), round(y + dy, 4), ang, jj)
        inst = instance(lib_id, ref, value or (p["value"] if p else ""), footprint or (p["footprint"] if p else ""),
                        (x, y), pins, mpn=p["mpn"] if p else "", note=p["note"] if p else "", hide_ref=hide_ref, rot=rot,
                        in_bom=not ref.startswith(("#", "H", "JP")), dnp=bool(p and p["dnp"]), fields=fields)
        self.items.append(inst)
        self.refs.add(ref)
        for num, px, py, ang, kind in pins:
            dx, dy = rotate(px, -py, rot)
            pt = (g(x + dx), g(y + dy))
            self.pins[(ref, num)] = pt
            self.points.append(pt)
        return self

    def P(self, ref, num):
        return self.pins[(ref, str(num))]

    def wire(self, *pts):
        pts = [(g(a), g(b)) for a, b in pts]
        for a, b in zip(pts, pts[1:]):
            assert a[0] == b[0] or a[1] == b[1], f"斜めの線 {a} {b}"
            if a != b:
                self.segs.append((a, b))

    def power(self, kind, pt, value=None, rot=0):
        """電源シンボル (power:GND / +5V / +3V3 / VDD)。pt にピンの先を合わせる。rot=270 で右向き"""
        self.npwr += 1
        ref = f"#PWR0{self.npwr:02d}"
        lib_id = f"power:{kind}"
        self.place(ref, pt, rot=rot, lib_id=lib_id, value=value or kind, hide_ref=True, upright=True)

    def flag(self, pt):
        self.npwr += 1
        self.place(f"#FLG0{self.npwr:02d}", pt, lib_id="power:PWR_FLAG", value="PWR_FLAG", hide_ref=True)

    def gnd(self, pt):
        self.power("GND", pt)

    def label(self, name, pt, angle=0):
        self.labels.append((name, (g(pt[0]), g(pt[1])), angle))

    def nc(self, ref, num):
        x, y = self.P(ref, num)
        self.items.append(["no_connect", at(x, y)[:3], ["uuid", uid("nc", ref, num)]])

    def text(self, t, x, y, size=1.27):
        self.items.append(["text", Str(t), ["exclude_from_sim", "no"], at(x, y), effects(["left", "bottom"], size=size),
                           ["uuid", uid("text", t)]])

    def finish(self):
        # 接続点 (ピンの先・ラベル) が線の途中にあれば、そこで線を分ける
        attach = set(self.points) | {pt for _, pt, _ in self.labels} | {q for seg in self.segs for q in seg}
        segs = []
        for a, b in self.segs:
            cut = [a, b]
            for q in attach:
                if q in (a, b):
                    continue
                if a[0] == b[0] == q[0] and min(a[1], b[1]) < q[1] < max(a[1], b[1]):
                    cut.append(q)
                elif a[1] == b[1] == q[1] and min(a[0], b[0]) < q[0] < max(a[0], b[0]):
                    cut.append(q)
            cut = sorted(set(cut), key=lambda q: (q[0], q[1]))
            segs += list(zip(cut, cut[1:]))
        # 3 つ以上が集まる点に接続の丸
        count = {}
        for a, b in segs:
            for q in (a, b):
                count[q] = count.get(q, 0) + 1
        for q in self.points:
            if q in count:
                count[q] += 1
        for i, (a, b) in enumerate(segs):
            self.items.append(wire(*a, *b, f"w{i}"))
        for q, n in sorted(count.items()):
            if n >= 3:
                self.items.append(["junction", at(*q)[:3], ["diameter", 0], ["color", 0, 0, 0, 0],
                                   ["uuid", uid("junction", q)]])
        for name, (x, y), ang in self.labels:
            just = ["left", "bottom"] if ang in (0, 90) else ["right", "bottom"]
            self.items.append(["label", Str(name), at(x, y, ang), ["fields_autoplaced", "yes"], effects(just),
                               ["uuid", uid("label", name, x, y)]])


def instance(lib_id, ref, value, footprint, xy, sym_pins, mpn="", note="", hide_ref=False, rot=0, in_bom=True,
             dnp=False, fields=None):
    x, y = xy
    fields = fields or {}
    s = ["symbol", ["lib_id", Str(lib_id)], at(x, y, rot), ["unit", 1],
         ["exclude_from_sim", "no"], ["in_bom", "yes" if in_bom else "no"],
         ["on_board", "no" if ref.startswith("#") else "yes"], ["dnp", "yes" if dnp else "no"], ["uuid", uid("sym", ref)]]
    rx, ry, ra, rj = fields.get("Reference", (x, y, 0, None))
    vx, vy, va, vj = fields.get("Value", (x, y, 0, None))
    s.append(["property", Str("Reference"), Str(ref), at(rx, ry, ra), effects(rj, hide=hide_ref or ref.startswith("#"))])
    s.append(["property", Str("Value"), Str(value), at(vx, vy, va), effects(vj, hide=ref.startswith("#FLG"))])
    s.append(["property", Str("Footprint"), Str(footprint), at(x, y), effects(hide=True)])
    s.append(["property", Str("Datasheet"), Str(""), at(x, y), effects(hide=True)])
    if mpn:
        s.append(["property", Str("MPN"), Str(mpn), at(x, y), effects(hide=True)])
    if note:
        s.append(["property", Str("Note"), Str(note), at(x, y), effects(hide=True)])
    for num, *_ in sym_pins:
        s.append(["pin", Str(num), ["uuid", uid("pin", ref, num)]])
    s.append(["instances", ["project", Str(NAME), ["path", Str("/" + ROOT_UUID),
                                                   ["reference", Str(ref)], ["unit", 1]]]])
    return s


def wire(x0, y0, x1, y1, key):
    return ["wire", ["pts", ["xy", round(x0, 4), round(y0, 4)], ["xy", round(x1, 4), round(y1, 4)]],
            ["stroke", ["width", 0], ["type", "default"]], ["uuid", uid("wire", key)]]


def draw(S):
    """配置と配線。座標は mm (y 下向き)。g() で 1.27 mm の格子に乗る"""
    # ---- J1 (DE-15、DEBIX J10 の LVDS0) と J2 (パネル)。LVDS の 10 本はまっすぐ結ぶ
    J1x, Jy, J2x = 109.22, 50.8, 205.74
    S.place("J1", (J1x, Jy))
    S.place("J2", (J2x, Jy))
    lvds_names = []
    for r, n in enumerate(J1_RIGHT):
        net = design.by_ref("J1")["pins"][str(n)]
        a = S.P("J1", n)
        b = S.P("J2", design.fpc_pad(J2_LEFT[r]))
        S.wire(a, b)
        S.label(net, (a[0] + 7.62, a[1]))
    # J1 の 5 V → LDO、J1 の GND
    vb = J1x - 7.62
    rows5 = [S.P("J1", 11)]
    for q in rows5:
        S.wire(q, (vb, q[1]))
    yl = 27.94
    S.wire((vb, rows5[-1][1]), (vb, yl))
    S.power("+5V", (vb, yl))
    S.flag((vb + 5.08, yl))
    S.place("U1", (vb + 30.48, yl + 2.54), field_at={"Reference": (-6.35, 6.35)})
    S.wire((vb, yl), S.P("U1", 1))
    S.place("C1", (vb + 10.16, yl + 3.81))
    en_x = vb + 16.51
    S.wire((en_x, yl), (en_x, S.P("U1", 3)[1]), S.P("U1", 3))
    S.gnd(S.P("C1", 2))
    S.gnd(S.P("U1", 2))
    S.nc("U1", 4)
    out = S.P("U1", 5)
    S.place("C2", (out[0] + 6.35, yl + 3.81))
    S.gnd(S.P("C2", 2))
    S.power("+3V3", (out[0] + 11.43, yl))
    S.place("FB1", (out[0] + 22.86, yl), rot=90)
    S.wire(out, S.P("FB1", 1))
    vdd_end = (S.P("FB1", 2)[0] + 12.7, yl)
    S.wire(S.P("FB1", 2), vdd_end)
    S.power("VDD", vdd_end, value="VDD_PANEL")
    grows = [S.P("J1", n) for n in (12, 13, 14, 15, "SH")]
    for q in grows:
        S.wire(q, (vb, q[1]))
    S.wire((vb, grows[0][1]), (vb, grows[-1][1]))
    S.gnd((vb, grows[-1][1]))

    def j2(p):
        return S.P("J2", design.fpc_pad(p) if p != "MP" else "MP")

    # ---- J2 の右: VDD と SELB・L/R・U/D (VDD に直結)、C3・C4
    rx = j2(2)[0]
    bus = rx + 5.08
    vrows = [j2(p) for p in (2, 3, 28, 33, 34)]
    for q in vrows:
        S.wire(q, (bus, q[1]))
    S.wire((bus, vrows[0][1]), (bus, vrows[-1][1]))
    top = vrows[0][1]
    S.wire((bus, top), (bus + 15.24, top))
    S.power("VDD", (bus, top), value="VDD_PANEL")
    S.place("C3", (bus + 2.54, top + 3.81))
    S.place("C4", (bus + 7.62, top + 3.81))
    S.gnd(S.P("C3", 2))
    S.gnd(S.P("C4", 2))
    S.flag((bus + 15.24, top))

    # ---- バックライト (Riverdi AN の回路)。上の線 = VLED_P → D1 → SW → L1 → BLVCC
    yT = 30.48
    xP, xN = rx + 17.78, rx + 22.86          # VLED_P・VLED_N の縦の線
    led_p = [j2(39), j2(40)]
    led_n = [j2(31), j2(32)]
    for q in led_p:
        S.wire(q, (xP, q[1]))
    S.wire((xP, led_p[-1][1]), (xP, yT))
    S.place("U2", (xN + 54.61, 48.26))
    yF = S.P("U2", 3)[1]
    for q in led_n:
        S.wire(q, (xN, q[1]))
    S.wire((xN, led_n[-1][1]), (xN, yF), S.P("U2", 3))
    S.label("VLED_P", (xP, yT + 10.16), 90)
    S.label("VLED_N", (xN + 2.54, yF))
    S.place("C11", (xP + 7.62, yT + 3.81))
    S.place("C12", (xP + 15.24, yT + 3.81))
    S.place("C13", (xP + 22.86, yT + 3.81))
    S.wire(S.P("C13", 2), (S.P("C13", 2)[0], yF))
    S.place("R3", (xP + 30.48, yF + 3.81))
    S.gnd(S.P("C11", 2))
    S.gnd(S.P("C12", 2))
    S.gnd(S.P("R3", 2))
    sw = S.P("U2", 1)
    S.place("D1", (sw[0] - 8.89, yT))
    S.wire((xP, yT), S.P("D1", 1))
    S.place("L1", (sw[0] + 8.89, yT), rot=270)
    S.wire(S.P("D1", 2), S.P("L1", 2))
    S.wire(sw, (sw[0], yT))
    S.label("BL_SW", (sw[0] + 1.27, yT))
    vin = S.P("U2", 5)
    S.wire(vin, (vin[0], yT))
    S.place("C8", (vin[0] + 5.08, yT + 3.81))
    S.place("C10", (vin[0] + 12.7, yT + 3.81))
    S.gnd(S.P("C8", 2))
    S.gnd(S.P("C10", 2))
    S.place("FB2", (vin[0] + 27.94, yT), rot=270)
    S.wire(S.P("L1", 1), S.P("FB2", 2))
    S.label("BLVCC", (vin[0] + 15.24, yT))
    S.flag((vin[0] + 22.86, yT))
    S.gnd(S.P("U2", 2))
    # CTRL は J10 の 5 V に直結: DEBIX が J10 の 5 V を入れると点灯、切ると消灯
    ctrl = S.P("U2", 4)
    S.wire(ctrl, (ctrl[0] + 5.08, ctrl[1]))
    S.power("+5V", (ctrl[0] + 5.08, ctrl[1]), rot=270)
    # BLVCC の元: JP1 (既定 1-2 = J10 の 5 V、2-3 = J4)
    S.place("JP1", (S.P("FB2", 1)[0] + 12.7, yT + 3.81), rot=180)
    S.wire(S.P("FB2", 1), S.P("JP1", 2))
    S.label("BLVCC_IN", (S.P("FB2", 1)[0] + 1.27, yT))
    q1 = S.P("JP1", 1)
    S.wire(q1, (q1[0] + 5.08, q1[1]))
    S.power("+5V", (q1[0] + 5.08, q1[1]))
    S.place("J4", (S.P("JP1", 3)[0] + 7.62, yT + 16.51))
    q3 = S.P("JP1", 3)
    S.wire(q3, (q3[0] - 2.54, q3[1]), (q3[0] - 2.54, S.P("J4", 1)[1]), S.P("J4", 1))
    S.label("5V_EXT", (q3[0] - 2.54, S.P("J4", 1)[1] - 2.54), 90)
    q = S.P("J4", 2)
    S.wire(q, (q[0] - 2.54, q[1]), (q[0] - 2.54, q[1] + 2.54))
    S.gnd((q[0] - 2.54, q[1] + 2.54))

    # ---- J2 の右: GND の束
    grow = [j2(p) for p in (7, 10, 13, 16, 19, 22, 25, 30, "MP")]
    for q in grow:
        S.wire(q, (bus, q[1]))
    S.wire((bus, grow[0][1]), (bus, grow[-1][1]))
    S.gnd((bus, grow[-1][1]))
    S.flag((bus, grow[0][1]))
    # ---- RESET (10 ms) と STBYB (47 ms)。D2 は電源が切れたときに C5・C6 を VDD へ逃がす
    #      RESET の節点 (R4・C5) → D2 (縦、上が RESET・下が STBYB) → STBYB の節点 (R5・C6)
    qr, qs = j2(5), j2(6)
    xR, xD, xS = rx + 25.4, rx + 38.1, rx + 50.8
    S.place("D2", (xD, qs[1] - 7.62), rot=90, upright=True,
            field_xy={"Reference": (5.08, -2.54), "Value": (6.35, 2.54)})
    a_r, a_s, k = S.P("D2", 2), S.P("D2", 1), S.P("D2", 3)
    S.wire(qr, (xR, qr[1]), (xD - 5.08, qr[1]), (xD - 5.08, a_r[1]), a_r)
    S.wire(qs, a_s, (xS, qs[1]))
    for rr, cc, node in (("R4", "C5", (xR, qr[1])), ("R5", "C6", (xS, qs[1]))):
        S.place(rr, (node[0], node[1] - 3.81))
        S.place(cc, (node[0], node[1] + 3.81))
        S.gnd(S.P(cc, 2))
    S.power("VDD", S.P("R4", 1), value="VDD_PANEL")
    S.wire(k, S.P("R5", 1))                       # D2 のカソードと R5 の上は同じ VDD_PANEL
    S.power("VDD", S.P("R5", 1), value="VDD_PANEL")
    S.label("PANEL_RESET", (rx + 8.89, qr[1]))
    S.label("PANEL_STBYB", (rx + 8.89, qs[1]))
    for p in J2_RIGHT:
        if p not in (None, "MP") and design.PANEL[p] == "NC":
            S.nc("J2", design.fpc_pad(p))

    # ---- 取り付け穴
    for i in range(4):
        S.place(f"H{i + 1}", (45.72 + i * 12.7, 251.46))

    S.text("LVDS 変換基板: DEBIX Infinity J10 (LVDS0) → Riverdi RVT50HQLNWN00。design.py から生成 (手で編集しない)", 25.4, 16.51)
    S.text("J1 は DE-15 (ピン名は J10 の信号、5 V と GND はまとめる)。J2 のピン名はパネルの信号名と番号、ピン番号はパッド (パッド n = パネル 41 − n)", 25.4, 20.32)
    S.text("SELB・L/R・U/D は VDD に直結 (8 ビット、反転なし。反転は weston の transform で)", 205.74, 152.4)
    S.text("バックライトの定電流昇圧 (Riverdi AN): I_LED = 204 mV / R3 (1.5 Ω) ≈ 136 mA", 262.89, 17.78)
    S.text("JP1: 既定 1-2 = J10 の 5 V、2-3 = J4 (外部 5 V)", 345.44, 17.78)
    S.text("バックライトは J10 の 5 V と一緒に点灯・消灯 (CTRL = +5V)。DEBIX が LVDS_PWR_EN (GPIO4_IO25) で入り切りする", 269.24, 66.04)
    S.text("明るさは最大で固定。JP1 で J4 の外部 5 V にしても、点灯・消灯は J10 の 5 V に従う", 269.24, 69.85)
    S.text("RESET → STBYB の順に上がる (R4/C5 = 10 ms、R5/C6 = 47 ms)。D2 は電源が切れたときに C5・C6 を VDD へ逃がす",
           qr[0] + 8.89, qs[1] + 15.24)


def build():
    customs = custom_symbols()
    S = Sheet(customs)
    draw(S)
    S.finish()
    missing = [p["ref"] for p in design.PARTS if p["ref"] not in S.refs]
    if missing:
        raise RuntimeError(f"回路図に置いていない部品: {missing}")

    sch = ["kicad_sch", ["version", 20260306], ["generator", Str("eeschema")],
           ["generator_version", Str("10.0")], ["uuid", Str(ROOT_UUID)], ["paper", Str("A3")],
           ["title_block", ["title", Str("LVDS adapter (DEBIX Infinity J10 - Riverdi RVT50HQLNWN00)")],
            ["rev", Str("2")], ["comment", 1, Str("Generated by gen_sch.py from design.py")]],
           ["lib_symbols"] + list(S.used.values())] + S.items + [
           ["sheet_instances", ["path", Str("/"), ["page", Str("1")]]]]
    (HERE / f"{NAME}.kicad_sch").write_text(sexp.dump(sch) + "\n")

    lib = ["kicad_symbol_lib", ["version", 20251024], ["generator", Str("gen_sch.py")],
           ["generator_version", Str("10.0")]] + list(customs.values())
    (HERE / "lib").mkdir(exist_ok=True)
    (HERE / "lib" / "lvds-adapter.kicad_sym").write_text(sexp.dump(lib) + "\n")
    (HERE / "sym-lib-table").write_text(
        '(sym_lib_table\n\t(version 7)\n\t(lib (name "lvds_adapter")(type "KiCad")'
        '(uri "${KIPRJMOD}/lib/lvds-adapter.kicad_sym")(options "")(descr "LVDS adapter"))\n)\n')
    pro = HERE / f"{NAME}.kicad_pro"
    if not pro.exists():
        pro.write_text(json.dumps({"meta": {"filename": f"{NAME}.kicad_pro", "version": 3}}, indent=2) + "\n")


if __name__ == "__main__":
    errs = design.check()
    if errs:
        sys.exit("design.py の照合に通らない:\n" + "\n".join(errs))
    build()
    print("wrote", f"{NAME}.kicad_sch")
