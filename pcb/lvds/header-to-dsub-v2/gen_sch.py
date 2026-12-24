#!/usr/bin/env python3
"""design.py から回路図 (header-to-dsub.kicad_sch) と自作シンボル (lib/) を作る。

- シンボルは KiCad 10 の標準ライブラリ (/usr/share/kicad/symbols) から取り、回路図に埋め込む。
  派生シンボル (extends) は親の図形を取り込んで展開する
- LVDS の 10 本は J1 から J2 へ線でまっすぐ結ぶ。5 V と GND は電源シンボル。つながないピンには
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
NAME = "header-to-dsub"
KICAD_SYM = Path("/usr/share/kicad/symbols")
NS = uuid.UUID("5b0e9c1f-3a77-4c52-9d2b-7e4f6a8c1d93")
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
    s = customs[name] if lib == "lvds_dsub" else std_symbol(lib_id)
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
                        in_bom=not ref.startswith(("#", "H")), dnp=bool(p and p["dnp"]), fields=fields)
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


# J1 (HAT の J5 = J10 と同じ番号) の並び。右は J2 の左と同じ順 (対ごとに − と +)。左は 5 V と GND
J1_RIGHT = [7, 8, 9, 10, 11, 12, 15, 16, 17, 18]
J1_LEFT = [1, 2, 3, None, 4, 5, 6, 13, 14, None, 19, 20]
# J2 (DE-15) の並び。左は J1 の右と同じ順
J2_LEFT = [6, 1, 7, 2, 8, 3, 9, 4, 10, 5]
J2_RIGHT = [11, None, 12, 13, 14, 15, "SH"]


def short(sig):
    """J10 の信号 → 記号のピン名"""
    if sig == "VDD_LVDS":
        return "5V"
    if sig == "GND":
        return "GND"
    s = sig.replace("LVDS0_", "").replace("_N", "-").replace("_P", "+")
    return s.replace("LVDS1_", "LVDS1 ")


def custom_symbols():
    syms = {}

    def j10(n):
        if n is None:
            return None
        if n in design.J1_NC:
            return (str(n), "NC", "passive")
        return (str(n), short(design.J10[n]), "passive")
    syms["HAT_J5"] = two_sided(
        "HAT_J5", "J", "HAT J5",
        "Connector_PinSocket_2.00mm:PinSocket_2x10_P2.00mm_Vertical", "",
        "2x10 2.00 mm socket plugging onto the 18 J5 pins of the HAT (DEBIX Infinity J10 pins 1-18); 19 and 20 are spare. "
        "Pin number = J10 pin, pin name = J10 signal",
        22.86, [j10(n) for n in J1_LEFT], [j10(n) for n in J1_RIGHT])

    def de15(n):
        if n is None:
            return None
        if n == "SH":
            return ("SH", "SHELL", "passive")
        return (str(n), short(design.DSUB[n]), "passive")
    syms["DEBIX_DE15F"] = two_sided(
        "DEBIX_DE15F", "J", "DEBIX LVDS0",
        "Connector_Dsub:DSUB-15-HD_Socket_Horizontal_P2.29x1.90mm_EdgePinOffset3.03mm_Housed_MountingHolesOffset4.94mm", "",
        "DE-15 female (right angle, 4-40 threaded inserts, harpoon board locks) carrying DEBIX Infinity J10 LVDS0, 5 V and GND. "
        "Same pinout as the LVDS adapter J1 (male). Pin name = J10 signal",
        20.32, [de15(n) for n in J2_LEFT], [de15(n) for n in J2_RIGHT])
    names = {"1": "VBUS", "2": "D-", "3": "D+", "4": "GND"}
    syms["USB_A_PCB_PLUG"] = two_sided(
        "USB_A_PCB_PLUG", "J", "USB-A plug (PCB)", "lvds_dsub:USB_A_PCB_Plug", "",
        "USB 2.0 Type-A plug made of the board itself (four fingers on a 12.0 mm tongue)",
        12.7, [], [(n, names[n], "passive") for n in sorted(design.USB)])
    syms["USB_WIRES"] = two_sided(
        "USB_WIRES", "J", "USB wires", "Connector_PinHeader_2.00mm:PinHeader_1x04_P2.00mm_Vertical", "",
        "Four wire holes for USB 2.0 (VBUS, D-, D+, GND)",
        12.7, [(n, names[n], "passive") for n in sorted(design.USB)], [])
    return syms


def draw(S):
    """配置と配線。座標は mm (y 下向き)。g() で 1.27 mm の格子に乗る"""
    J1x, Jy, J2x = 76.2, 63.5, 152.4
    S.place("J1", (J1x, Jy), field_at={"Reference": (0, 5.08), "Value": (11.43, 5.08)})
    S.place("J2", (J2x, Jy), field_at={"Reference": (0, 5.08), "Value": (10.16, 5.08)})
    # LVDS の 10 本: J1 の右と J2 の左を同じ行どうしまっすぐ結ぶ
    for r, n in enumerate(J2_LEFT):
        a, b = S.P("J1", J1_RIGHT[r]), S.P("J2", n)
        assert a[1] == b[1], "J1 と J2 の行がずれている"
        S.wire(a, b)
        S.label(design.by_ref("J2")["pins"][str(n)], (a[0] + 7.62, a[1]))
    # J1 の左: 5 V (1〜3) と GND
    vb = J1x - 12.7
    rows5 = [S.P("J1", n) for n in (1, 2, 3)]
    for q in rows5:
        S.wire(q, (vb, q[1]))
    S.wire((vb, rows5[0][1]), (vb, rows5[-1][1]))
    S.wire((vb, rows5[0][1]), (vb, rows5[0][1] - 5.08))
    S.power("+5V", (vb, rows5[0][1] - 5.08))
    S.flag((vb - 5.08, rows5[0][1] - 5.08))
    S.wire((vb - 5.08, rows5[0][1] - 5.08), (vb, rows5[0][1] - 5.08))
    grows = [S.P("J1", n) for n in (4, 5, 6, 13, 14)]
    for q in grows:
        S.wire(q, (vb, q[1]))
    S.wire((vb, grows[0][1]), (vb, grows[-1][1]))
    S.gnd((vb, grows[-1][1]))
    S.flag((vb - 5.08, grows[-1][1] - 2.54))
    S.wire((vb - 5.08, grows[-1][1] - 2.54), (vb, grows[-1][1] - 2.54))
    for n in design.J1_NC:
        S.nc("J1", n)
    # J2 の右: 5 V (11) と GND (12〜15・シェル)
    rb = S.P("J2", 11)[0] + 7.62
    q = S.P("J2", 11)
    S.wire(q, (rb, q[1]), (rb, q[1] - 5.08))
    S.power("+5V", (rb, q[1] - 5.08))
    gr = [S.P("J2", n) for n in (12, 13, 14, 15, "SH")]
    for q in gr:
        S.wire(q, (rb, q[1]))
    S.wire((rb, gr[0][1]), (rb, gr[-1][1]))
    S.gnd((rb, gr[-1][1]))

    S.text("LVDS D-sub 基板 v2: HAT の J5 (DEBIX Infinity J10 の 1〜18 番) → J1 (ソケット) → J2 (横向きの DE-15 メス)。"
           "design.py から生成 (手で編集しない)", 50.8, 30.48)
    S.text("J1 のピン番号は J5・J10 のピン番号と同じ。J1 は HAT の側の面 (裏)、J2 はふたの側の面 (表) に付ける", 50.8, 34.29)
    S.text("J2 のピンの割り当ては LVDS 変換基板 (../dsub-to-lcd-v1) の J1 (DE-15 オス) と同じ。"
           "DE-15 の延長ケーブル (オス・メス) でつなぐ", 50.8, 38.1)
    # USB の小基板 (同じ 1 枚につないで発注して割る。D-sub の側とはつながない)
    S.place("J3", (J1x, 157.48), field_at={"Reference": (0, 5.08), "Value": (8.89, 5.08)})
    S.place("J4", (J1x + 38.1, 157.48), field_at={"Reference": (0, 5.08), "Value": (8.89, 5.08)})
    for n in sorted(design.USB):
        S.wire(S.P("J3", n), S.P("J4", n))
        q = S.P("J3", n)
        S.label(design.USB[n], (q[0] + 5.08, q[1]))
    S.text("USB の小基板: DEBIX の USB-A のメス (下の段) に基板の舌を直に挿す。J3 = 基板の端子、J4 = モデムへ行く線の穴。"
           "D-sub の基板につないで発注し、割って使う", 50.8, 147.32)
    # 基板の取り付け穴 (HAT の北東の取付穴に共締め、M2.5)
    S.place("H1", (J2x + 40.64, 129.54))
    S.gnd(S.P("H1", "1"))
    S.text("H1: 基板の取り付け穴 (M2.5、HAT の北東の取付穴に 5.0 mm のスペーサで共締め)。パッドは GND", J2x - 5.08, 121.92)


def build():
    customs = custom_symbols()
    S = Sheet(customs)
    draw(S)
    S.finish()
    missing = [p["ref"] for p in design.PARTS if p["ref"] not in S.refs]
    if missing:
        raise RuntimeError(f"回路図に置いていない部品: {missing}")

    sch = ["kicad_sch", ["version", 20260306], ["generator", Str("eeschema")],
           ["generator_version", Str("10.0")], ["uuid", Str(ROOT_UUID)], ["paper", Str("A4")],
           ["title_block", ["title", Str("LVDS D-sub v2 (HAT J5 - DE-15)")],
            ["rev", Str("2")], ["comment", 1, Str("Generated by gen_sch.py from design.py")]],
           ["lib_symbols"] + list(S.used.values())] + S.items + [
           ["sheet_instances", ["path", Str("/"), ["page", Str("1")]]]]
    (HERE / f"{NAME}.kicad_sch").write_text(sexp.dump(sch) + "\n")

    lib = ["kicad_symbol_lib", ["version", 20251024], ["generator", Str("gen_sch.py")],
           ["generator_version", Str("10.0")]] + list(customs.values())
    (HERE / "lib").mkdir(exist_ok=True)
    (HERE / "lib" / "header-to-dsub.kicad_sym").write_text(sexp.dump(lib) + "\n")
    (HERE / "sym-lib-table").write_text(
        '(sym_lib_table\n\t(version 7)\n\t(lib (name "lvds_dsub")(type "KiCad")'
        '(uri "${KIPRJMOD}/lib/header-to-dsub.kicad_sym")(options "")(descr "LVDS D-sub"))\n)\n')
    # 自作の足跡 (USB の小基板の端子)
    import usb_plug
    (HERE / "lib" / "lvds_dsub.pretty").mkdir(exist_ok=True)
    (HERE / "lib" / "lvds_dsub.pretty" / "USB_A_PCB_Plug.kicad_mod").write_text(usb_plug.footprint_text())
    (HERE / "fp-lib-table").write_text(
        '(fp_lib_table\n\t(version 7)\n\t(lib (name "lvds_dsub")(type "KiCad")'
        '(uri "${KIPRJMOD}/lib/lvds_dsub.pretty")(options "")(descr "LVDS D-sub"))\n)\n')
    pro = HERE / f"{NAME}.kicad_pro"
    if not pro.exists():
        pro.write_text(json.dumps({"meta": {"filename": f"{NAME}.kicad_pro", "version": 3}}, indent=2) + "\n")


if __name__ == "__main__":
    errs = design.check()
    if errs:
        sys.exit("design.py の照合に通らない:\n" + "\n".join(errs))
    build()
    print("wrote", f"{NAME}.kicad_sch")
