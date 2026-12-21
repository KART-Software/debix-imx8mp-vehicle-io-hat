"""JLCPCB と PCBGOGO の 4 層の下限を KiCad のルールにして、基板のコピーで DRC をかける。

    python3 pcb/tools/dfm_drc.py pcb/hat-v1/board/vehicle-io-hat.kicad_pcb

規則ごとに違反の数と、代表の数か所 (基板座標) を出す。元の基板には触れない (out/dfm/ にコピーして調べる)。
下限は 2026-11 に各社の能力表から写したもの。発注前に能力表を見直すこと。
"""
import collections
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

src = Path(sys.argv[1]).resolve()
work = Path(__file__).resolve().parents[2] / "out" / "dfm"
work.mkdir(parents=True, exist_ok=True)
pcb = work / "dfm.kicad_pcb"
shutil.copy(src, pcb)
shutil.copy(src.with_suffix(".kicad_pro"), pcb.with_suffix(".kicad_pro"))
text = pcb.read_text()
# ソルダーマスクの橋 (異なるネットのパッドのあいだのマスク) の最小幅: JLC 0.10 (緑)、PCBGOGO 0.10 (緑)
text = text.replace("(pad_to_mask_clearance 0)", "(pad_to_mask_clearance 0)\n\t\t(solder_mask_min_width 0.1)", 1)
pcb.write_text(text)
rules = (src.with_suffix(".kicad_dru").read_text() if src.with_suffix(".kicad_dru").exists() else "(version 1)\n") + """
# --- 製造先の下限 (JLC = jlcpcb.com/capabilities/pcb-capabilities、GOGO = pcbgogo.com FR-4 の能力表) ---
(rule dfm_track_4mil
  (constraint track_width (min 0.1016mm)))
(rule dfm_via_ring_gogo
  (condition "A.Type == 'Via'")
  (constraint annular_width (min 0.13mm)))
(rule dfm_pth_ring_jlc
  (condition "A.Type == 'Pad' && A.Pad_Type == 'Through-hole'")
  (constraint annular_width (min 0.15mm)))
(rule dfm_edge_gogo
  (constraint edge_clearance (min 0.3mm)))
(rule dfm_inner_pth_hole_jlc
  (layer inner)
  (condition "A.Type == 'Pad' && A.Pad_Type == 'Through-hole'")
  (constraint hole_clearance (min 0.3mm)))
(rule dfm_inner_via_hole_jlc
  (layer inner)
  (condition "A.Type == 'Via'")
  (constraint hole_clearance (min 0.2mm)))
(rule dfm_pth_to_track_jlc
  (layer outer)
  (condition "A.Type == 'Pad' && A.Pad_Type == 'Through-hole' && B.Type == 'Track'")
  (constraint hole_clearance (min 0.28mm)))
(rule dfm_hole_to_hole
  (constraint hole_to_hole (min 0.2mm)))
(rule dfm_silk_text_jlc
  (layer "F.Silkscreen")
  (constraint text_height (min 1.0mm))
  (constraint text_thickness (min 0.15mm)))
(rule dfm_silk_text_jlc_b
  (layer "B.Silkscreen")
  (constraint text_height (min 1.0mm))
  (constraint text_thickness (min 0.15mm)))
"""
pcb.with_suffix(".kicad_dru").write_text(rules)
report = work / "drc.json"
subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all", "--units", "mm", "-o", str(report), str(pcb)],
               capture_output=True, text=True)
data = json.loads(report.read_text())
by = collections.defaultdict(list)
for v in data.get("violations", []):
    m = re.search(r"rule '(\w+)'", v["description"])
    key = (v["type"], m.group(1) if m else "-")
    by[key].append(v)
print("unconnected", len(data.get("unconnected_items", [])), "parity", len(data.get("schematic_parity", [])))
for (typ, rule), vs in sorted(by.items(), key=lambda kv: -len(kv[1])):
    print(f"{len(vs):4d}  {typ:28s} {rule}")
    for v in vs[:4]:
        items = " | ".join(f"{i['description'][:60]} @({i['pos']['x'] - 100:.2f},{106 - i['pos']['y']:.2f})" for i in v["items"])
        print("        ", v["description"][:110], "::", items[:230])
