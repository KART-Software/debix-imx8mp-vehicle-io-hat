#!/usr/bin/env python3
"""できあがった基板 (header-to-dsub.kicad_pcb) だけを見て、物理的な向きと対応を確かめる。

gen_pcb.py の計算を信じずに、パッドの実際の座標とネットから次を確かめる:
- J1 (ボックスヘッダ) は裏、J2 (DE-15) は表に付いている
- J1 の各ピン n のネットが、J10 のピン n の信号 (design.J10) のネット (まっすぐのフラットケーブル)
- J2 の各ピンのネットが、DE-15 の割り当て (design.DSUB = LVDS 変換基板の J1 と同じ) のネット。取り付けの穴は GND
- J2 の LVDS の 2 段 (+ の 1〜5 番、− の 6〜10 番) が J1 の側にあり、5 V と GND の段 (11〜15 番) が J1 から
  いちばん遠い (LVDS が 5 V と GND の段を横切らない)
- LVDS の各ネットは表の層だけ (ビアなし)、対の P と N の長さの差。5 V の線は 0.5 mm 以上
- 基板の取り付け穴 (H1〜H4) が 4 つあり、M2 の六角のスペーサ (外接 2.31 mm) が J1 の本体 (裏の外形) にも
  J2 のつば (表、NorComp の図面の 30.80 × 12.50 mm、取り付けの 2 つの穴の中点が中心) にも当たらない。
  穴のまわり 2.6 mm に線とビアが無い
"""
import math
import sys
from collections import defaultdict
from pathlib import Path

import pcbnew

import design

HERE = Path(__file__).resolve().parent
STANDOFF_R = 2.31                # M2 の六角のスペーサ (対辺 4.0 mm) の外接半径
MOUNT_CLEAR_R = 2.6              # 取り付け穴のまわりで線とビアを通さない半径
FLANGE = (30.80, 12.50)          # J2 のつば (NorComp 180-MYY-21YRYYY の C と高さ)


def main():
    b = pcbnew.LoadBoard(str(HERE / "header-to-dsub.kicad_pcb"))
    errs = []
    mm = pcbnew.ToMM

    def pads(ref):
        fp = b.FindFootprintByReference(ref)
        return fp, {p.GetNumber(): (mm(p.GetPosition().x), mm(p.GetPosition().y), p.GetNetname().lstrip("/"))
                    for p in fp.Pads() if p.GetNumber() != "SH"}

    j1, hp = pads("J1")
    j2, dp = pads("J2")
    if j1.GetLayer() != pcbnew.B_Cu:
        errs.append("J1: 裏に付いていない")
    if j2.GetLayer() != pcbnew.F_Cu:
        errs.append("J2: 表に付いていない")

    for n, sig in design.J10.items():
        want = design.net_of_signal(sig) or ""
        got = hp[str(n)][2]
        if not want and got.startswith("unconnected-"):
            continue
        if got != want:
            errs.append(f"J1.{n} (J10 の {sig}): 基板では {got}、期待は {want}")
    for n, sig in design.DSUB.items():
        want = design.net_of_signal(sig)
        if dp[str(n)][2] != want:
            errs.append(f"J2.{n} ({sig}): 基板では {dp[str(n)][2]}、期待は {want}")
    sh = [p.GetNetname() for p in j2.Pads() if p.GetNumber() == "SH"]
    if sh != ["GND", "GND"]:
        errs.append(f"J2 の取り付けの穴が GND でない: {sh}")

    # J2 の段の並び: J1 (の中心) に近い順に + の段・− の段・5 V と GND の段
    j1y = sum(v[1] for v in hp.values()) / len(hp)
    row_d = {k: abs(sum(dp[str(n)][1] for n in ns) / 5 - j1y)
             for k, ns in (("+", range(1, 6)), ("-", range(6, 11)), ("5V/GND", range(11, 16)))}
    if not row_d["+"] < row_d["-"] < row_d["5V/GND"]:
        errs.append(f"J2 の段の並びが J1 の側から + → − → 5 V/GND になっていない: {row_d}")

    length = defaultdict(float)
    layers = defaultdict(set)
    vias = defaultdict(int)
    pwr_w = []
    for t in b.GetTracks():
        n = t.GetNetname().lstrip("/")
        if t.GetClass() == "PCB_VIA":
            if n.startswith("LVDS_"):
                vias[n] += 1
            continue
        if n == "+5V":
            pwr_w.append(mm(t.GetWidth()))
        if not n.startswith("LVDS_"):
            continue
        length[n] += mm(t.GetLength())
        layers[n].add(b.GetLayerName(t.GetLayer()))
    for a, c in design.PAIRS:
        for n in (a, c):
            if layers[n] != {"F.Cu"} or vias[n]:
                errs.append(f"{n}: 表の層だけになっていない ({layers[n]}、ビア {vias[n]})")
        print(f"  {a[:-2]}: N {length[a]:.2f} mm、P {length[c]:.2f} mm、差 {abs(length[a] - length[c]):.2f} mm")
    if not pwr_w or min(pwr_w) < 0.5:
        errs.append(f"+5V の線が 0.5 mm より細い: {sorted(set(pwr_w))}")

    # 基板の取り付け穴
    def rect_dist(px, py, x0, y0, x1, y1):
        return math.hypot(max(x0 - px, 0, px - x1), max(y0 - py, 0, py - y1))

    holes = {}
    for fp in b.GetFootprints():
        if fp.GetReference().startswith("H"):
            (pad,) = list(fp.Pads())
            holes[fp.GetReference()] = (mm(pad.GetPosition().x), mm(pad.GetPosition().y), mm(pad.GetDrillSize().x),
                                        pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH)
    if sorted(holes) != ["H1", "H2", "H3", "H4"]:
        errs.append(f"取り付け穴が H1〜H4 の 4 つでない: {sorted(holes)}")
    cy = j1.GetCourtyard(pcbnew.B_Cu).BBox()
    body = [mm(v) for v in (cy.GetX(), cy.GetY(), cy.GetRight(), cy.GetBottom())]
    shx = [mm(p.GetPosition().x) for p in j2.Pads() if p.GetNumber() == "SH"]
    shy = [mm(p.GetPosition().y) for p in j2.Pads() if p.GetNumber() == "SH"]
    fcx, fcy = sum(shx) / 2, sum(shy) / 2
    flange = (fcx - FLANGE[0] / 2, fcy - FLANGE[1] / 2, fcx + FLANGE[0] / 2, fcy + FLANGE[1] / 2)
    for ref, (x, y, d, npth) in sorted(holes.items()):
        if abs(d - 2.2) > 1e-3 or not npth:
            errs.append(f"{ref}: M2 のメッキなしの Ø2.2 でない (Ø{d}、NPTH {npth})")
        dj1, dj2 = rect_dist(x, y, *body), rect_dist(x, y, *flange)
        print(f"  {ref}: J1 の外形まで {dj1:.2f} mm、J2 のつばまで {dj2:.2f} mm")
        if dj1 < STANDOFF_R or dj2 < STANDOFF_R:
            errs.append(f"{ref}: M2 のスペーサが J1 か J2 に当たる (J1 まで {dj1:.2f}、J2 まで {dj2:.2f} mm)")
        for t in b.GetTracks():
            if t.GetClass() == "PCB_VIA":
                q = t.GetPosition()
                near = math.hypot(mm(q.x) - x, mm(q.y) - y) - mm(t.GetWidth(pcbnew.F_Cu)) / 2
            else:
                a, c = t.GetStart(), t.GetEnd()
                ax, ay, cx_, cy_ = mm(a.x), mm(a.y), mm(c.x), mm(c.y)
                L2 = (cx_ - ax) ** 2 + (cy_ - ay) ** 2
                k = 0 if L2 == 0 else max(0, min(1, ((x - ax) * (cx_ - ax) + (y - ay) * (cy_ - ay)) / L2))
                near = math.hypot(ax + k * (cx_ - ax) - x, ay + k * (cy_ - ay) - y) - mm(t.GetWidth()) / 2
            if near < MOUNT_CLEAR_R:
                errs.append(f"{ref}: 穴のまわり {MOUNT_CLEAR_R} mm に {t.GetNetname()} の線かビアがある ({near:.2f} mm)")

    for e in errs:
        print("NG", e)
    print("基板の向きと対応:", "OK" if not errs else f"NG {len(errs)}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
