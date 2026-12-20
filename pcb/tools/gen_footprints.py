"""KiCad 標準のフットプリント 2 つから、メーカーの推奨寸法に合わせた自作の版を作る (2026-12-21)。"""
import re, sys, uuid
NS = uuid.UUID("6f1d8a52-0000-4000-8000-000000000000")
def uid(*a): return str(uuid.uuid5(NS, "/".join(map(str, a))))
def n(v): return ("%.4f" % v).rstrip("0").rstrip(".")

def strip_pads(text):
    """(pad ...) のかたまりを全部取り除き、取り除いた最初の位置を返す。"""
    out, i, first = [], 0, None
    while True:
        j = text.find("\t(pad ", i)
        if j < 0: break
        if first is None: first = sum(map(len, out)) + (j - i)
        out.append(text[i:j]); d, k = 0, j + 1
        while True:
            if text[k] == "(": d += 1
            elif text[k] == ")":
                d -= 1
                if d == 0: break
            k += 1
        i = k + 2                                   # ")" と改行
    out.append(text[i:]); return "".join(out), first

def pad(num, shape, x, y, w, h, layers, key, extra=""):
    ls = " ".join(f'"{l}"' for l in layers)
    return f'\t(pad "{num}" smd {shape}\n\t\t(at {n(x)} {n(y)})\n\t\t(size {n(w)} {n(h)})\n\t\t(layers {ls})\n{extra}\t\t(uuid "{uid(*key)}")\n\t)\n'

# ---------------- ZED-X20P: 銅は手引き (UBXDOC-963802114-12901 R05) の表 71、ペーストは表 72
src = open("/usr/share/kicad/footprints/RF_GPS.pretty/ublox_ZED.kicad_mod").read()
pads = re.findall(r'\(pad "(\d+)" smd rect\s+\(at ([-\d.]+) ([-\d.]+)(?: (\d+))?\)\s+\(size ([\d.]+) ([\d.]+)\)', src)
assert len(pads) == 54 + 48, len(pads)
body, pos = strip_pads(src)
new = []
for i, (num, x, y, rot, w, h) in enumerate(pads):
    x, y, w, h = float(x), float(y), float(w), float(h)
    if rot in ("90", "270"): w, h = h, w            # 標準の版は短い辺の列を 90° 回して書いている。回さずに書き直す
    sx, sy = (1 if x > 0 else -1), (1 if y > 0 else -1)
    if num == "55":                                  # 中央の GND: 銅 1.10 角、ペースト 1.05 角
        assert (w, h) == (1.1, 1.1)
        new.append(pad(num, "rect", x, y, 1.10, 1.10, ["F.Cu", "F.Mask"], ("zed", i, "cu")))
        new.append(pad("", "rect", x, y, 1.05, 1.05, ["F.Paste"], ("zed", i, "paste")))
    elif (w, h) == (1.5, 0.8):                       # 長い辺の列: 銅の中心 7.45 (標準は 7.50)、ペーストの中心 7.50、1.55 × 0.75
        assert abs(x) == 7.5
        new.append(pad(num, "rect", sx * 7.45, y, 1.50, 0.80, ["F.Cu", "F.Mask"], ("zed", i, "cu")))
        new.append(pad("", "rect", sx * 7.50, y, 1.55, 0.75, ["F.Paste"], ("zed", i, "paste")))
    else:                                            # 短い辺の列: 銅の中心 9.95、ペーストの中心 10.00、0.75 × 1.55
        assert (w, h) == (0.8, 1.5) and abs(y) == 9.95
        new.append(pad(num, "rect", x, y, 0.80, 1.50, ["F.Cu", "F.Mask"], ("zed", i, "cu")))
        new.append(pad("", "rect", x, sy * 10.00, 0.75, 1.55, ["F.Paste"], ("zed", i, "paste")))
out = body[:pos] + "".join(new) + body[pos:]
out = out.replace('(footprint "ublox_ZED"', '(footprint "ublox_ZED-X20P"', 1).replace('"Value" "ublox_ZED"', '"Value" "ublox_ZED-X20P"', 1)
out = re.sub(r'\(descr "[^"]*"\)', '(descr "u-blox ZED-X20P. Copper per Integration Manual UBXDOC-963802114-12901 R05 table 71, paste per table 72 (separate paste apertures). Derived from KiCad RF_GPS:ublox_ZED")', out, 1)
open(sys.argv[1] + "/ublox_ZED-X20P.kicad_mod", "w").write(out)

# ---------------- onsemi WDFN8 3.3x3.3 (CASE 511AB、98AON30561E) の推奨ランド。向きは PowerDI3333-8 と同じ (1〜4 番が西、ドレインが東)
src = open("/usr/share/kicad/footprints/Package_SON.pretty/Diodes_PowerDI3333-8.kicad_mod").read()
body, pos = strip_pads(src)
RR = '\t\t(roundrect_rratio 0.25)\n'
new = []
for i, y in enumerate((-0.975, -0.325, 0.325, 0.975)):          # 1〜4 番: 0.66 × 0.42、外の端が中心から 1.80
    new.append(pad(str(i + 1), "roundrect", -1.47, y, 0.66, 0.42, ["F.Cu", "F.Mask", "F.Paste"], ("q", "p", i), RR))
# 5 番 (ドレイン): 本体 X -0.50〜1.33 × Y ±1.185、指 4 本 (X 1.33〜1.80、幅 0.42)。耳 2 つ (X -0.32〜0.25、Y ±1.185〜±1.73)
AX = 0.415
def poly(x0, y0, x1, y1):
    return (f'\t\t\t(gr_poly\n\t\t\t\t(pts\n\t\t\t\t\t(xy {n(x0 - AX)} {n(y0)}) (xy {n(x1 - AX)} {n(y0)}) (xy {n(x1 - AX)} {n(y1)}) (xy {n(x0 - AX)} {n(y1)})\n'
            f'\t\t\t\t)\n\t\t\t\t(width 0)\n\t\t\t\t(fill yes)\n\t\t\t)\n')
prims = "".join(poly(1.2, y - 0.21, 1.80, y + 0.21) for y in (-0.975, -0.325, 0.325, 0.975))
extra = ('\t\t(thermal_bridge_angle 45)\n\t\t(options\n\t\t\t(clearance outline)\n\t\t\t(anchor rect)\n\t\t)\n\t\t(primitives\n' + prims + '\t\t)\n')
new.append(pad("5", "custom", AX, 0, 1.83, 2.37, ["F.Cu", "F.Mask"], ("q", "d"), extra))
# 耳は別のパッド (同じ 5 番) にする: 配線の道具がパッドを外接の四角で見るので、1 つの形にすると耳の脇の空きまで塞がって見える。
# 本体に 0.185 重ねて、銅箔としてつながった形にする。道具は 5 番の位置を最初のパッド (本体) で読む
for i, sgn in enumerate((-1, 1)):
    new.append(pad("5", "rect", -0.035, sgn * 1.365, 0.57, 0.73, ["F.Cu", "F.Mask"], ("q", "earcu", i)))
PM = RR + '\t\t(solder_paste_margin_ratio -0.2)\n'
for i, (x, y) in enumerate(((0.06, -0.565), (0.06, 0.565), (0.77, -0.565), (0.77, 0.565))):
    new.append(pad("", "roundrect", x, y, 0.6, 1.0, ["F.Paste"], ("q", "body", i), PM))
for i, y in enumerate((-0.975, -0.325, 0.325, 0.975)):
    new.append(pad("", "roundrect", 1.565, y, 0.47, 0.42, ["F.Paste"], ("q", "finger", i), RR))
for i, y in enumerate((-1.4575, 1.4575)):
    new.append(pad("", "roundrect", -0.035, y, 0.45, 0.45, ["F.Paste"], ("q", "ear", i), RR))
out = body[:pos] + "".join(new) + body[pos:]
NAME = "onsemi_WDFN-8_3.3x3.3mm_P0.65mm_CASE511AB"
out = out.replace('(footprint "Diodes_PowerDI3333-8"', f'(footprint "{NAME}"', 1).replace('"Value" "Diodes_PowerDI3333-8"', f'"Value" "{NAME}"', 1)
out = re.sub(r'\(descr "[^"]*"\)', '(descr "onsemi WDFN8 3.3x3.3, 0.65P, CASE 511AB (98AON30561E) recommended soldering footprint, e.g. NVTFS5C670NL. Same orientation as KiCad Diodes_PowerDI3333-8 (pads 1-4 west, drain 5 east)")', out, 1)
# 耳 (Y ±1.73) にかからないように、シルクの横線とコートヤードを外へ
out = re.sub(r'(\(fp_line\s+\(start [-\d.]+ )(-?)1\.77(\)\s+\(end [-\d.]+ )(-?)1\.77\)', r'\g<1>\g<2>1.95\g<3>\g<4>1.95)', out)
out = re.sub(r'(\((?:start|end) -?1\.77 )(-?)1\.77\)', r'\g<1>\g<2>1.95)', out)
out = re.sub(r'(\((?:start|end) -?2\.1 )(-?)1\.9\)', r'\g<1>\g<2>2)', out)
open(sys.argv[1] + f"/{NAME}.kicad_mod", "w").write(out)

# ---------------- Micro Crystal C7 (RV-3032-C7、RV-3028-C7): アプリケーションマニュアル Rev. 1.3 の 9.1 節 "Recommended solder pad layout"
# パッド 0.8 (列をまたぐ向き) × 0.5 (ピッチの向き)、ピッチ 0.9、2 列のあいだ 0.4 (列の中心間 1.2)。標準の物は 0.95 × 0.65、列の中心間 1.3
src = open("/usr/share/kicad/footprints/Package_SON.pretty/MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm.kicad_mod").read()
body, pos = strip_pads(src)
new = []
for i, (x, y) in enumerate([(-0.6, -1.35), (-0.6, -0.45), (-0.6, 0.45), (-0.6, 1.35), (0.6, 1.35), (0.6, 0.45), (0.6, -0.45), (0.6, -1.35)]):
    new.append(pad(str(i + 1), "roundrect", x, y, 0.8, 0.5, ["F.Cu", "F.Mask", "F.Paste"], ("c7", i), RR))
out = body[:pos] + "".join(new) + body[pos:]
NAME = "MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm_Recommended"
out = out.replace('(footprint "MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm"', f'(footprint "{NAME}"', 1).replace('"Value" "MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm"', f'"Value" "{NAME}"', 1)
out = re.sub(r'\(descr "[^"]*"\)', '(descr "Micro Crystal C7 SON-8 1.5x3.2 mm, recommended solder pad layout from the RV-3032-C7 application manual Rev. 1.3 section 9.1 (pads 0.8x0.5, pitch 0.9, rows 1.2 apart). Pad numbering as KiCad MicroCrystal_C7_SON-8_1.5x3.2mm_P0.9mm")', out, 1)
open(sys.argv[1] + f"/{NAME}.kicad_mod", "w").write(out)
