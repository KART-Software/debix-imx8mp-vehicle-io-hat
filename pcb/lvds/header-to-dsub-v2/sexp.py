"""KiCad のファイル (S 式) を読み書きする最小限の道具。

読み: parse(text) → リスト (文字列はそのまま、括弧はリスト)。文字列リテラルは Str で包み、
素の記号 (atom) と区別する。書き: dump(tree) → KiCad と同じタブ字下げの文字列。
"""


class Str(str):
    """引用符付きの文字列。dump で "..." として書き戻す"""


def parse(text):
    stack = [[]]
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "(":
            stack.append([])
            i += 1
        elif c == ")":
            node = stack.pop()
            stack[-1].append(node)
            i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while text[j] != '"':
                if text[j] == "\\":
                    nxt = text[j + 1]
                    buf.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(nxt, nxt))
                    j += 2
                else:
                    buf.append(text[j])
                    j += 1
            stack[-1].append(Str("".join(buf)))
            i = j + 1
        elif c.isspace():
            i += 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '()"':
                j += 1
            stack[-1].append(text[i:j])
            i = j
    assert len(stack) == 1
    return stack[0]


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def fmt_atom(a):
    if isinstance(a, Str):
        return quote(a)
    if isinstance(a, bool):
        return "yes" if a else "no"
    if isinstance(a, float):
        s = f"{a:.4f}".rstrip("0").rstrip(".")
        return "0" if s in ("-0", "") else s
    return str(a)


def dump(node, depth=0):
    """KiCad 風: 子にリストを持つ要素は改行して字下げ、葉だけの要素は 1 行"""
    if not isinstance(node, list):
        return fmt_atom(node)
    if not any(isinstance(x, list) for x in node):
        return "(" + " ".join(fmt_atom(x) for x in node) + ")"
    tab = "\t" * (depth + 1)
    head = []
    rest = []
    for x in node:
        if isinstance(x, list) or rest:
            rest.append(x)
        else:
            head.append(fmt_atom(x))
    out = "(" + " ".join(head)
    for x in rest:
        out += "\n" + tab + dump(x, depth + 1)
    return out + "\n" + "\t" * depth + ")"


def find(node, key):
    """直下の子で、先頭が key のものを最初の 1 つ返す"""
    for x in node:
        if isinstance(x, list) and x and x[0] == key:
            return x
    return None


def find_all(node, key):
    return [x for x in node if isinstance(x, list) and x and x[0] == key]
