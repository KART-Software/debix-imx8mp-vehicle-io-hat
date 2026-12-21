"""場所の決まり。

    pcb/tools/   道具 (設計をまたいで共通)
    pcb/lib/     記号・フットプリント・3D (共通)
    pcb/<設計>/  設計: blocks/ (ブロックごとの回路・配置・配線の表)、floorplan.py (設計の名前もここ)、trunks.py、spec_table.py、
                 mech/ (相手の基板の 3D データから取った座標)、board/ (生成した回路図と基板)
    out/<設計>/  生成した図や DRC の結果 (git に入れない)
    docs/        文書 (リポジトリの最上位。仕様書・部品表・ピン表・設計の記録)

設計は既定で hat-v1。別の設計 (新しい版や、ほかの基板) を足したら、環境変数 PCB_DESIGN=hat-v2 のように渡す。
"""
import os
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
PCB = TOOLS.parent
REPO = PCB.parent
DESIGN = PCB / os.environ.get("PCB_DESIGN", "hat-v1")
BOARD = DESIGN / "board"
LIB = PCB / "lib"
MECH = DESIGN / "mech"
OUT = REPO / "out" / DESIGN.name

for _p in (DESIGN / "blocks", DESIGN, TOOLS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import floorplan  # noqa: E402

NAME = floorplan.NAME              # KiCad のプロジェクト名 (board/<NAME>.kicad_pro)
TITLE = floorplan.TITLE
