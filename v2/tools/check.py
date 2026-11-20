"""基板を確かめる。

    python3 v2/tools/check.py [基板ファイル]      # DRC (エラー)、回路図との食い違い、未接続

ブロック単体の確認は build_pcb.py --block <名前> が呼ぶ (drc() と internal_open())。
"""
import collections
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def drc(path, parity=True, refill=False):
    """kicad-cli の DRC をかけて結果 (dict) を返す。refill=True なら、先にベタを塗り直して基板を保存する
    (kicad-cli が塗ると、.kicad_dru の RF の線のまわりの間隔などのルールが効く)。"""
    path = Path(path).resolve()
    main = path.parent == ROOT / "v2" / "debix"
    # ブロック単体の基板は、その基板の隣に出す (同時に走らせてもぶつからない)
    out = ROOT / "out" / "v2" / f"{path.stem}-drc.json" if main else path.with_name(f"{path.stem}-drc.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["kicad-cli", "pcb", "drc", str(path), "--format", "json", "--severity-error", "-o", str(out)]
    if parity:
        cmd.append("--schematic-parity")
    if refill:
        cmd += ["--refill-zones", "--save-board"]
    subprocess.run(cmd, capture_output=True, text=True)
    return json.loads(out.read_text())


def _where(item):
    return f"({item['pos']['x'] - 100:.2f}, {106 - item['pos']['y']:.2f})"


def violations(result):
    """[(種類, 説明, [(物, 位置)])]"""
    return [(v["type"], v["description"], [(i["description"], _where(i)) for i in v["items"]]) for v in result.get("violations", [])]


def open_items(result):
    """未接続: [(ネット, [物の説明 2 つ], [部品番号])]"""
    out = []
    for u in result.get("unconnected_items", []):
        texts = [i["description"] for i in u["items"]]
        net = re.search(r"\[(.+?)\]", texts[0])
        refs = [m.group(1) for t in texts for m in [re.search(r" of (\S+)", t)] if m]
        out.append((net.group(1) if net else "?", [f"{t} {_where(i)}" for t, i in zip(texts, u["items"])], refs))
    return out


def internal_open(result, refs, defer=()):
    """ブロックの中で閉じるはずの未接続 (両端がこのブロックの部品か、このブロックの線・ビア・ベタ)。"""
    out = []
    for net, texts, item_refs in open_items(result):
        if net in defer:
            continue
        if all(r in refs for r in item_refs):
            out.append((net, texts))
    return out


def summary(result):
    kinds = collections.Counter(v["type"] for v in result.get("violations", []))
    return (f"DRC エラー {sum(kinds.values())} {dict(kinds) if kinds else ''}、回路図との食い違い {len(result.get('schematic_parity', []))}、"
            f"未接続 {len(result.get('unconnected_items', []))}")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else ROOT / "v2" / "debix" / "debix-hat-v2.kicad_pcb"
    res = drc(target)
    print(summary(res))
    for kind, text, items in violations(res)[:30]:
        print("  ", kind, text[:90], items)
