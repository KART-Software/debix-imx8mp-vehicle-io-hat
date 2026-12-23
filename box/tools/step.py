"""STEP の読み込みと、部品ごとの平行移動。"""
from build123d import Compound, Location, Shape, import_step
from nanocct.BRepBuilderAPI import BRepBuilderAPI_Transform


def first_color(node):
    """部品の色。自分に無ければ、中の立体で最初に見つかった色。"""
    if getattr(node, "color", None) is not None:
        return node.color
    for k in getattr(node, "children", ()):
        c = first_color(k)
        if c is not None:
            return c
    return None


def load(path, label, offset=(0, 0, 0), keep=None):
    """STEP を読み、最上位の部品を 1 個ずつ offset だけ平行移動して、1 段の組にする。
    keep(外接の箱) が偽の部品は捨てる (keep は移動前の座標で見る)。
    最上位の部品の形は全体座標で持たれているが、その中の入れ子の立体は部品の中の座標なので、部品を丸ごと動かす。"""
    trsf = Location(offset).wrapped.Transformation()
    out = []
    for part in import_step(path).children:
        if keep is not None and not keep(part.bounding_box()):
            continue
        moved = Shape.cast(BRepBuilderAPI_Transform(part.wrapped, trsf, True).Shape())
        moved.label = part.label
        color = first_color(part)
        if color is not None:
            moved.color = color
        out.append(moved)
    return Compound(label=label, children=out)
