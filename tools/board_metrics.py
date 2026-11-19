"""基板の配線の出来を数字で見る。修正の前後を比べるときに使う。

    python3 tools/board_metrics.py debix/debix-hat.kicad_pcb [別の .kicad_pcb ...] [-v]

修正前の基板は git から取り出して並べる (例: git show HEAD~1:debix/debix-hat.kicad_pcb > out/old.kicad_pcb)。

出す数字:
  ビア          GND 以外 / GND の数
  長さ          線の長さの合計 [mm]
  折れ返し      90° 未満で折れ返る所の数 (アシッドトラップ。route_board.sharp_bends)
  モジュール下  モジュールの真下を通る部品面の線の長さ [mm] (route_board.under_modules)
  重なり        内層 2 と裏面で別の信号の線が重なって並ぶ長さ [mm] (route_board.stacked_runs。クロストーク)
  ガード無し    信号のビア (幅 0.3 mm 未満の線のネット) のうち、1.0 mm / 1.5 mm 以内に GND のビアが無い数
                (層を移る信号の戻り電流の通り道。-v で場所の一覧)
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pcbnew  # noqa: E402
import route_board as rb  # noqa: E402


def unguarded(board):
    mm = lambda p: (pcbnew.ToMM(p.x) - 100.0, 106.0 - pcbnew.ToMM(p.y))
    vias = [t for t in board.GetTracks() if t.GetClass() == "PCB_VIA"]
    gnd = [mm(v.GetPosition()) for v in vias if v.GetNetname() == "GND"]
    width = {}
    for t in board.GetTracks():
        if t.GetClass() == "PCB_TRACK":
            width[t.GetNetname()] = max(width.get(t.GetNetname(), 0.0), pcbnew.ToMM(t.GetWidth()))
    far = []
    for v in vias:
        net = v.GetNetname()
        if net == "GND" or width.get(net, 0.0) >= 0.3:
            continue
        p = mm(v.GetPosition())
        d = min((math.dist(p, g) for g in gnd), default=99.0)
        if d > 1.0:
            far.append((round(d, 2), net, tuple(round(c, 2) for c in p)))
    return sorted(far, reverse=True)


def main():
    paths = [Path(a).resolve() for a in sys.argv[1:] if not a.startswith("-")]
    for path in paths:
        target = "rpi5" if "rpi5" in path.name else "debix"
        board = pcbnew.LoadBoard(str(path))
        vias = [t for t in board.GetTracks() if t.GetClass() == "PCB_VIA"]
        far = unguarded(board)
        print(f"{path}\n  ビア GND 以外 {sum(v.GetNetname() != 'GND' for v in vias)} / GND {sum(v.GetNetname() == 'GND' for v in vias)}"
              f"、長さ {sum(rb.net_lengths(board).values()):.1f} mm、折れ返し {sum(rb.sharp_bends(path).values())}"
              f"、モジュール下 {rb.under_modules(target, path):.1f} mm、重なり {rb.stacked_runs(path):.1f} mm"
              f"、ガード無し >1.0 mm {len(far)} / >1.5 mm {sum(f[0] > 1.5 for f in far)}")
        if "-v" in sys.argv:
            for d, net, p in far:
                print(f"    {d:4.2f} mm  {net}  {p}")


if __name__ == "__main__":
    main()
