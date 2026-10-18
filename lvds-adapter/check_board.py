#!/usr/bin/env python3
"""できあがった基板 (lvds-adapter.kicad_pcb) だけを見て、物理的な向きと対応を確かめる。

gen_pcb.py の計算を信じずに、パッドの実際の座標から次を確かめる:
- J2 (FPC): 差し込み口 (固定用の大きいパッド MP) が基板の上端側にある。表から見て左端の
  パッドがパネルの 1 番 (FPC は接点を上に向けてまっすぐ差すので、左右はそのまま)
- J2 の各パッドのネットが、パネルのピン表 (design.PANEL) のそのピンのネットと同じ
- J1 (DE-15 オス): 表に付いている (裏返すとピンの並びが鏡になる)。1〜5 番の段が J2 の側で左から右へ、
  6〜10 番の段が次 (左へ半ピッチずれる)、11〜15 番がいちばん下。各ピンのネットが、design.J1_DSUB の
  J10 の信号と同じ。取り付けの 2 つの穴 (SH) は GND
- LVDS の各ネットは表の層だけ (ビアなし)、対の P と N の長さの差
"""
import sys
from collections import defaultdict
from pathlib import Path

import pcbnew

import design

HERE = Path(__file__).resolve().parent


def main():
    b = pcbnew.LoadBoard(str(HERE / "lvds-adapter.kicad_pcb"))
    errs = []
    mm = pcbnew.ToMM

    j2 = b.FindFootprintByReference("J2")
    sig = {p.GetNumber(): (mm(p.GetPosition().x), mm(p.GetPosition().y), p.GetNetname().lstrip("/"))
           for p in j2.Pads() if p.GetNumber() != "MP"}
    mp_y = [mm(p.GetPosition().y) for p in j2.Pads() if p.GetNumber() == "MP"]
    pad_y = sig["1"][1]
    if not all(y < pad_y for y in mp_y):
        errs.append("J2: 差し込み口 (MP) が信号のパッドより上 (基板の上端側) にない")
    order = sorted(sig, key=lambda n: sig[n][0])          # 左から
    net_of_panel = {}
    for left_index, n in enumerate(order):
        panel_pin = left_index + 1                         # 表から見て左から数えたパネルのピン番号
        net_of_panel[panel_pin] = sig[n][2]
    # パネルのピン表から期待するネット
    expect = {}
    j2_pins = design.by_ref("J2")["pins"]
    for p in design.PANEL:
        expect[p] = j2_pins[str(design.fpc_pad(p))] or ""
    for p in design.PANEL:
        got = net_of_panel[p]
        want = expect[p]
        if want == "" and got.startswith("unconnected-"):
            continue
        if got != want:
            errs.append(f"パネル {p} ({design.PANEL[p]}): 基板では {got}、期待は {want}")
    pitch = [round(sig[order[i + 1]][0] - sig[order[i]][0], 3) for i in range(len(order) - 1)]
    if set(pitch) != {0.5}:
        errs.append(f"J2 のパッドの間隔が 0.5 mm でない: {sorted(set(pitch))}")

    j1 = b.FindFootprintByReference("J1")
    hp = {p.GetNumber(): (mm(p.GetPosition().x), mm(p.GetPosition().y), p.GetNetname().lstrip("/"))
          for p in j1.Pads() if p.GetNumber() != "SH"}
    if j1.GetLayer() != pcbnew.F_Cu:
        errs.append("J1: 表に付いていない")
    if not (hp["1"][0] < hp["2"][0] < hp["5"][0] and hp["6"][0] < hp["1"][0] < hp["7"][0]):
        errs.append("J1: 1〜5 番が左から右へ並び、6 番が 1 番の左にある並びになっていない")
    if not (hp["1"][1] < hp["6"][1] < hp["11"][1] and hp["1"][1] > pad_y):
        errs.append("J1: 1〜5 番の段が J2 の側、11〜15 番の段がいちばん下になっていない")
    for n, s in design.J1_DSUB.items():
        got = hp[str(n)][2]
        want = {"VDD_LVDS": "+5V", "GND": "GND"}.get(s) or s.replace("LVDS0_", "LVDS_")
        if got != want:
            errs.append(f"J1.{n} (J10 の {s}): 基板では {got}、期待は {want}")
    sh = [p.GetNetname() for p in j1.Pads() if p.GetNumber() == "SH"]
    if sh != ["GND", "GND"]:
        errs.append(f"J1 の取り付けの穴が GND でない: {sh}")

    length = defaultdict(float)
    layers = defaultdict(set)
    vias = defaultdict(int)
    for t in b.GetTracks():
        n = t.GetNetname().lstrip("/")
        if not n.startswith("LVDS_"):
            continue
        if t.GetClass() == "PCB_VIA":
            vias[n] += 1
            continue
        length[n] += mm(t.GetLength())
        layers[n].add(b.GetLayerName(t.GetLayer()))
    for a, c in design.PAIRS:
        for n in (a, c):
            if layers[n] != {"F.Cu"} or vias[n]:
                errs.append(f"{n}: 表の層だけになっていない ({layers[n]}、ビア {vias[n]})")
        print(f"  {a[:-2]}: N {length[a]:.2f} mm、P {length[c]:.2f} mm、差 {abs(length[a] - length[c]):.2f} mm")

    for e in errs:
        print("NG", e)
    print("基板の向きと対応:", "OK" if not errs else f"NG {len(errs)}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
