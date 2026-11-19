"""基板を白紙から組み立てる。

    python3 v2/tools/build_pcb.py            # v2/debix/debix-hat-v2.kicad_pcb を作る

段階 2 の時点: 外形、層構成、設計ルール、位置の決まっている部品まで。ブロックの中の部品は基板の外に並ぶ。
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "blocks")]

import floorplan  # noqa: E402
import pcb  # noqa: E402


def build():
    b = pcb.Board()
    for i, (x, y) in enumerate(pcb.HOLES, start=1):
        b.place(f"H{i}", x, y)
    for name, (x, y, rot, side) in floorplan.FIXED.items():
        if "." in name:
            b.place_pad(name, x, y, rot, side)
        else:
            b.place(name, x, y, rot, side)
    for ref, (targets, side) in floorplan.FIXED_PADS.items():
        b.place_pads(ref, targets, side)
    return b


if __name__ == "__main__":
    board = build()
    print(board.save())
    print(f"置いた部品 {len(board.placed)} / {len(board.fps)}")
