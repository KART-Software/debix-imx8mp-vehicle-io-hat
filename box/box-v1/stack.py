"""箱に入れる中身: DEBIX Infinity + スタンドオフ + HAT を重ねた立体。図と STEP を out/box-v1/ に出す。

    ~/.venvs/cad/bin/python box/box-v1/stack.py            # 図 (out/box-v1/stack-*.png)
    ~/.venvs/cad/bin/python box/box-v1/stack.py --step     # 図と out/box-v1/stack.step
"""
import sys
from pathlib import Path

from build123d import Color, Compound, Pos, RegularPolygon, export_step, extrude

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "box" / "tools"), str(Path(__file__).resolve().parent)]
import params as P          # noqa: E402
import render               # noqa: E402
import step                 # noqa: E402

OUT = ROOT / "out" / "box-v1"
DEBIX_STEP = ROOT / "local/3d/DEBIX_Infinity_3D.stp"
HAT_STEP = ROOT / "out/hat-v1/3d/hat.step"
HAT_PCB = ROOT / "pcb/hat-v1/board/hat.kicad_pcb"
BRASS = Color(0.75, 0.65, 0.35)


def debix():
    """基板の近くにある部品だけを取る。STEP には遠く離れた所の立体と、形の壊れた表側の層 (外接の箱が 1.5 m ある) が混じっている。"""
    ox, oy, oz = P.DEBIX_STEP_ORIGIN

    def near(b):
        return (b.min.X > ox - 10 and b.max.X < ox + P.DEBIX_SIZE[0] + 10
                and b.min.Y > oy - 10 and b.max.Y < oy + P.DEBIX_SIZE[1] + 10)

    return step.load(DEBIX_STEP, "DEBIX_Infinity", (-ox, -oy, -oz), near)


def standoffs():
    parts = []
    for i, (x, y) in enumerate(P.HOLES):
        s = Pos(x, y, 0) * extrude(RegularPolygon(P.STANDOFF_FLATS / 2, 6, major_radius=False), P.STANDOFF)
        s.label = f"standoff{i + 1}"
        s.color = BRASS
        parts.append(s)
    return Compound(label="standoffs", children=parts)


def hat():
    if HAT_STEP.stat().st_mtime < HAT_PCB.stat().st_mtime:
        sys.exit(f"{HAT_STEP} が基板より古い。CLAUDE.md の「図」の手順で書き出し直す")
    return step.load(HAT_STEP, "HAT", (0, 0, P.HAT_Z))


def contents():
    return [debix(), standoffs(), hat()]


VIEWS = (("iso-front", -35, 30), ("iso-back", 145, 30), ("side-front", 0, 0), ("side-right", 90, 0), ("top", 0, 90))


def main():
    for path in (DEBIX_STEP, HAT_STEP):
        if not path.exists():
            sys.exit(f"{path} が無い。box/box-v1/README.md の「入力」を見る")
    OUT.mkdir(parents=True, exist_ok=True)
    groups = contents()
    for g in groups:
        b = g.bounding_box()
        print(f"{g.label}: X {b.min.X:.2f}〜{b.max.X:.2f}  Y {b.min.Y:.2f}〜{b.max.Y:.2f}  Z {b.min.Z:.2f}〜{b.max.Z:.2f}")
    tris, cols = render.mesh(groups)
    for name, azimuth, elevation in VIEWS:
        render.render(tris, cols, OUT / f"stack-{name}.png", azimuth, elevation)
    if "--step" in sys.argv:
        export_step(Compound(label="debix_hat_stack", children=groups), str(OUT / "stack.step"))
        print("STEP:", OUT / "stack.step")


if __name__ == "__main__":
    main()
