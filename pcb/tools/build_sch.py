"""ブロックの定義から回路図を作り、確かめる。

    python3 pcb/tools/build_sch.py            # 作って、ERC と照合
    python3 pcb/tools/build_sch.py --pdf      # さらに out/v1/sch/ に PDF と PNG (シートごと)

照合は 3 つ:
  1. 線から求めたつながりが、ブロックに書いた意図と一致する (sch.py が書き出す前に調べる)
  2. KiCad が出すネットリストが、ブロックに書いた意図と全ピンで一致する
  3. 仕様から書いた接続表 (pcb/<版>/spec_table.py) と、KiCad のネットリストが一致する (check_netlist.py)
"""
import importlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

from sch import G, Project, RAILS  # noqa: E402

NAME = paths.NAME
OUT = paths.BOARD
# (ブロック, シート名, {n}, 最上位での位置, {ポート: 最上位のネット})
BLOCKS = [
    ("host", "HOST", "", G(30, 40), {}),
    ("power_in", "POWER_IN", "", G(110, 40), {}),
    ("power_3v3", "POWER_3V3", "", G(110, 56), {}),
    ("can", "CAN1", "3", G(110, 72), {"TXD": "CAN1_TXD", "RXD": "CAN1_RXD", "CANH": "CAN1_H", "CANL": "CAN1_L"}),
    ("can", "CAN2", "4", G(110, 90), {"TXD": "CAN2_TXD", "RXD": "CAN2_RXD", "CANH": "CAN2_H", "CANL": "CAN2_L"}),
    ("gnss", "GNSS", "", G(110, 108), {}),
    ("adc", "ADC", "", G(110, 140), {}),
    ("sw_in", "SW_IN", "", G(110, 172), {}),
    ("rtc", "RTC", "", G(30, 150), {}),
    ("main_conn", "MAIN_CONN", "", G(210, 40), {}),
]


def project():
    pro = Project(OUT, NAME, "DEBIX Infinity HAT (v2: ブロックごとの設計)")
    sheets = {}
    for module, name, n, at, nets in BLOCKS:
        if module not in sheets:
            sheets[module] = importlib.import_module(module).schematic()
        pro.box(sheets[module], name, n, at, nets)
    pro.top.text("DEBIX Infinity HAT (v2)。シート 1 枚 = 基板のブロック 1 つ。ブロックのあいだの信号はラベルの名前でつながる", G(20, 20), 2.5)
    for i in range(4):
        # 取付穴は GND (2026-12-16): DEBIX の穴が GND に導通しているので、高ナットで 2 枚の GND を四隅でもつなぐ。両面に φ5.4 mm のパッドを出す
        h = pro.top.part("Mechanical:MountingHole_Pad", f"H{i + 1}", "M2.5", "MountingHole:MountingHole_2.7mm_M2.5_Pad", G(214 + 10 * i, 190), {1: "GND"},
                         fields=((0, -5.2), (0, -3.2)))
        pro.top.power("GND", h[1], "d")
    return pro


def write_support():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "sym-lib-table").write_text(
        '(sym_lib_table\n\t(version 7)\n'
        '\t(lib (name "hat")(type "KiCad")(uri "${KIPRJMOD}/../../lib/hat.kicad_sym")(options "")(descr "HAT symbols"))\n)\n')
    (OUT / "fp-lib-table").write_text(
        '(fp_lib_table\n\t(version 7)\n'
        '\t(lib (name "hat")(type "KiCad")(uri "${KIPRJMOD}/../../lib/hat.pretty")(options "")(descr "HAT footprints"))\n)\n')
    pro = OUT / f"{NAME}.kicad_pro"
    if not pro.exists():
        pro.write_text(json.dumps({"meta": {"filename": pro.name, "version": 3}}, indent=2) + "\n")


def erc():
    report = paths.OUT / "erc.rpt"
    report.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["kicad-cli", "sch", "erc", str(OUT / f"{NAME}.kicad_sch"), "-o", str(report), "--severity-all"],
                   capture_output=True, text=True)
    text = report.read_text()
    lines = [l for l in text.splitlines() if l.startswith("[") or l.strip().startswith("@")]
    count = sum(int(n) for n in re.findall(r"ERC messages: (\d+)", text))
    return count, lines


def kicad_netlist(schematic):
    import sch_netlist
    return sch_netlist.read(schematic)


def check_intent(pro, comps, pad_net):
    """照合 2: KiCad のネットリストと、ブロックに書いた意図。"""
    problems = []
    want = {}       # (ref, pin) → 鍵
    for sheet, name, n, _, nets, _ in pro.boxes:
        for (ref, pin), net in sheet.nets().items():
            ref = ref.replace("{n}", n)
            if net is None:
                key = None
            elif net in RAILS:
                key = net
            elif net in sheet.port_shape:
                key = ("top", nets.get(net, net))
            else:
                key = (name, net)
            want[(ref, pin)] = key
    for (ref, pin), net in pro.top.nets().items():
        want[(ref, pin)] = None if net is None else net if net in RAILS else ("top", net)
    by_net, by_key = {}, {}
    for pad, key in want.items():
        net = pad_net.get(pad)
        if net is None:
            problems.append(f"{pad[0]}.{pad[1]}: ネットリストに無い")
        elif key is None:
            if not net.startswith("unconnected-"):
                problems.append(f"{pad[0]}.{pad[1]}: 未接続のはずが {net}")
        else:
            by_net.setdefault(net, set()).add(key)
            by_key.setdefault(key, set()).add(net)
    for pad in pad_net:
        if pad not in want:
            problems.append(f"{pad[0]}.{pad[1]}: 意図に無いピン")
    problems += [f"ネット {net} に別々の意図 {sorted(map(str, keys))}" for net, keys in by_net.items() if len(keys) > 1]
    problems += [f"意図 {key} が {sorted(nets)} に分かれている" for key, nets in by_key.items() if len(nets) > 1]
    return problems


def check_spec():
    """照合 3: 仕様から書いた接続表 (pcb/<版>/spec_table.py) と、KiCad のネットリスト。"""
    import check_netlist
    import spec_table
    return check_netlist.check(OUT / f"{NAME}.kicad_sch", spec_table)



def pdf():
    out = paths.OUT / "sch"
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{NAME}.pdf"
    subprocess.run(["kicad-cli", "sch", "export", "pdf", str(OUT / f"{NAME}.kicad_sch"), "-o", str(target)],
                   capture_output=True, text=True)
    subprocess.run(["pdftoppm", "-png", "-r", "110", str(target), str(out / "page")], capture_output=True, text=True)
    return sorted(out.glob("page-*.png"))


def main():
    write_support()
    pro = project()
    pro.write()
    count, lines = erc()
    print(f"ERC: {count} 件")
    for l in lines[:40]:
        print("   ", l)
    comps, pad_net = kicad_netlist(OUT / f"{NAME}.kicad_sch")
    print(f"部品 {len(comps)} 個、ピン {len(pad_net)} 本")
    p2 = check_intent(pro, comps, pad_net)
    print(f"照合 2 (意図とネットリスト): {len(p2)} 件")
    for l in p2[:30]:
        print("   ", l)
    spec = check_spec()
    if "--pdf" in sys.argv:
        for png in pdf():
            print(png)
    return 0 if not (count or p2) and spec else 1


if __name__ == "__main__":
    sys.exit(main())
