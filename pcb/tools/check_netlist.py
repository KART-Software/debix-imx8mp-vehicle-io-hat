#!/usr/bin/env python3
"""仕様から書いた接続表と、KiCad のネットリストを照合する。

    python3 pcb/tools/check_netlist.py            # pcb/<設計>/spec_table.py と pcb/<設計>/board/ の回路図

表 (spec_table.TABLE) の 1 行は「同じ信号のピン」。同じ行のピンは、直列抵抗と閉じたジャンパをまたいでつながっていること、
別の行どうしはつながっていないことを確かめる。表は、回路図を作るスクリプト (blocks/*.py) とは別に、仕様書とピン表から書く。
build_sch.py が毎回呼ぶ。
"""
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402
import sch_netlist  # noqa: E402


def read_netlist(schematic, spec):
    """ネットリストを読み、アレイの抵抗と保護の抵抗を「2 ピンの直列抵抗」に直す。"""
    comps, pad_net = sch_netlist.read(schematic)
    for ref in getattr(spec, "SERIES_ARRAYS", ()):      # k 番と 9 − k 番が 1 素子
        comp = comps.pop(ref)
        for k in range(1, 5):
            comps[f"{ref}_{k}"] = comp
            pad_net[(f"{ref}_{k}", "1")] = pad_net.pop((ref, str(k)))
            pad_net[(f"{ref}_{k}", "2")] = pad_net.pop((ref, str(9 - k)))
    for ref in getattr(spec, "PROTECT", ()):            # 保護の直列抵抗も、両端を同じ信号とみなす
        comps[ref] = {**comps[ref], "value": "0"}
    return comps, pad_net


def merged_nets(comps, pad_net, spec):
    """直列抵抗と閉じたジャンパをまたいでネットをまとめ、{ネット名: 代表名} を返す。"""
    parent = {}

    def find(n):
        parent.setdefault(n, n)
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for ref, comp in comps.items():
        closed = "Bridged" in comp["footprint"] and ref not in spec.OPENED
        series = ref.startswith("R") and comp["value"] in spec.SERIES_VALUES
        if (closed or series) and (ref, "1") in pad_net and (ref, "2") in pad_net:
            parent[find(pad_net[(ref, "1")])] = find(pad_net[(ref, "2")])
    return find


def check(schematic, spec):
    comps, pad_net = read_netlist(schematic, spec)
    find = merged_nets(comps, pad_net, spec)
    table = spec.TABLE
    rows = defaultdict(list)
    for label, pins in table:
        rows[label] += pins.split()
    problems, owner = [], defaultdict(list)
    for label, pins in rows.items():
        nets = {}
        for pin in pins:
            ref, num = pin.split(".", 1)
            if (ref, num) not in pad_net:
                problems.append(f"{label}: {pin} がネットリストに無い")
            else:
                nets[pin] = find(pad_net[(ref, num)])
        if len(set(nets.values())) > 1:
            problems.append(f"{label}: つながっていない {nets}")
        for net in set(nets.values()):
            owner[net].append(label)
    # 別々の行に書いた信号が同じネットになっていたら短絡
    for net, labels in owner.items():
        if len(labels) > 1:
            problems.append(f"短絡の疑い: {labels} が同じネット {net}")
    pins = sum(len(v) for v in rows.values())
    print(f"照合 3 (仕様の接続表): {len(rows)} 信号・{pins} ピンを照合、問題 {len(problems)} 件")
    for line in problems:
        print("   ", line)
    return not problems


if __name__ == "__main__":
    import spec_table
    sys.exit(0 if check(paths.BOARD / f"{paths.NAME}.kicad_sch", spec_table) else 1)
