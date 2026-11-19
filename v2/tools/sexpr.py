"""KiCad のファイル (S 式) の読み書き。

    tree = parse(text)          # 入れ子のリスト。引用符付きの文字列は Q、それ以外は str
    text = dump(tree)

引用符の有無を保つので、読んだものをそのまま書き戻せる。数値は文字列のまま持つ。
"""
import re


class Q(str):
    """引用符付きの文字列。"""


_TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


def parse(text):
    stack, current = [], []
    for m in _TOKEN.finditer(text):
        tok = m.group(0)
        if tok == "(":
            stack.append(current)
            current = []
        elif tok == ")":
            done, current = current, stack.pop()
            current.append(done)
        elif tok[0] == '"':
            current.append(Q(re.sub(r"\\(.)", lambda mm: {"n": "\n"}.get(mm.group(1), mm.group(1)), tok[1:-1])))
        else:
            current.append(tok)
    if stack or len(current) != 1:
        raise ValueError("S 式のかっこが合わない")
    return current[0]


def _atom(a):
    if isinstance(a, Q):
        return '"' + a.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    if isinstance(a, float):
        return f"{a:.4f}".rstrip("0").rstrip(".") or "0"
    return str(a)


def dump(node, depth=0):
    """KiCad と同じく、リストごとに改行して字下げする (葉だけのリストは 1 行)。"""
    pad = "\t" * depth
    if not isinstance(node, list):
        return pad + _atom(node)
    if all(not isinstance(c, list) for c in node):
        return pad + "(" + " ".join(_atom(c) for c in node) + ")"
    head = [c for c in node[:_first_list(node)]]
    lines = [pad + "(" + " ".join(_atom(c) for c in head)]
    for c in node[len(head):]:
        lines.append(dump(c, depth + 1))
    lines.append(pad + ")")
    return "\n".join(lines)


def _first_list(node):
    for i, c in enumerate(node):
        if isinstance(c, list):
            return i
    return len(node)


def find(node, name):
    """node の子のうち、先頭が name のリストを全部。"""
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


def first(node, name):
    for c in node:
        if isinstance(c, list) and c and c[0] == name:
            return c
    return None
