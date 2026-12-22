"""製造と実装に出すデータを out/fab/ に作る: ガーバーと穴 (zip)、部品表、配置ファイル。

    python3 pcb/tools/fab.py            # 作って、点検の結果を出す
    python3 pcb/tools/fab.py --missing  # 型番の表 (fab/parts.csv) に無い行だけを出す

- 部品表 (bom.csv) は JLCPCB の書式 (Comment, Designator, Footprint, LCSC Part #)。同じ値・同じフットプリントを 1 行にまとめる
  (LCSC の番号が同じになる行も 1 行にする)。
  発注型番と LCSC の番号は fab/parts.csv から引く (値とフットプリントで引く。基板と回路図には持たせていない)。
- 配置ファイル (cpl.csv) も JLCPCB の書式 (Designator, Mid X, Mid Y, Layer, Rotation)。座標は KiCad の値のまま。
  回転は、部品面は KiCad の値 + rot、裏面は 180 − KiCad の値 + rot (rot は fab/parts.csv の列。JLC の部品の向きの基準との差、度)。
  at が pads の品目は、座標をフットプリントの原点ではなくパッドの外接の中心にする。at が「dx dy」の品目は、その分だけ原点をずらす
  (フットプリントの座標、mm)。
  JLC の基準は品目ごとに違うので、発注の画面の配置の表示で向きを確かめて rot を決める (極性のある部品と IC)。
- 載せない物: 回路図で「部品表から除く」にした物 (取付穴、はんだジャンパ、テストパッド)。
- 自分たちではんだ付けする物 (HAND): 部品表と配置ファイルから外して、hand.csv に書く。
- 点検: 部品表と配置ファイルの部品番号が一致すること、基板の部品を全部どれかに数えたこと、型番の表に無い行。
"""
import csv
import math
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

NAME = paths.NAME
PCB = paths.BOARD / f"{NAME}.kicad_pcb"
OUT = paths.OUT / "fab"
PARTS = paths.DESIGN / "fab" / "parts.csv"
# 実装を頼まずに自分たちではんだ付けする部品と理由 (docs/spec.md の「部品の入手性」「実装」)
HAND = {
    "J1": "DEBIX の J2 に挿すソケット SQT-120-01-L-D (挿入部品)",
    "J5": "LVDS の貫通ソケット SQT-109-03-L-D (挿入部品)",
    "J901": "メインコネクタ JST B40B-PUDSS (挿入部品)",
    "J902": "電源のコネクタ JST B02B-XASK-1 (挿入部品)",
    "BT501": "バックアップ電池 MS621T (リフロー不可)",
    "BT801": "バックアップ電池 MS621T (リフロー不可)",
}
LAYERS = "F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts"


def refkey(r):
    return (re.match(r"[A-Z]+", r).group(), int(re.search(r"\d+", r).group()))


def read_parts():
    """fab/parts.csv → {(値, フットプリント): 行}。フットプリントが空の行は、その値の全部に当てる。"""
    table = {}
    with open(PARTS, newline="") as f:
        for row in csv.DictReader(f):
            table[(row["value"], row["footprint"])] = row
    return table


def lookup(table, value, fp):
    return table.get((value, fp)) or table.get((value, ""))


def board_parts():
    """基板の部品 → (載せる部品 [(番号, 値, フットプリント, 面, x, y, 回転, パッドの外接の中心)]、部品表から除いた番号)"""
    b = pcbnew.LoadBoard(str(PCB))
    parts, skipped = [], []
    for f in b.GetFootprints():
        ref = f.GetReference()
        if f.IsExcludedFromBOM() or f.IsDNP():
            skipped.append(ref)
            continue
        p = f.GetPosition()
        box = [c for pad in f.Pads() for bb in [pad.GetBoundingBox()] for c in [(bb.GetLeft(), bb.GetTop()), (bb.GetRight(), bb.GetBottom())]]
        mid = ((min(x for x, y in box) + max(x for x, y in box)) / 2, (min(y for x, y in box) + max(y for x, y in box)) / 2)
        parts.append((ref, f.GetValue(), str(f.GetFPID().GetLibItemName()), "bottom" if f.IsFlipped() else "top",
                      pcbnew.ToMM(p.x), -pcbnew.ToMM(p.y), f.GetOrientationDegrees() % 360,
                      (pcbnew.ToMM(mid[0]), -pcbnew.ToMM(mid[1]))))
    return sorted(parts, key=lambda r: refkey(r[0])), sorted(skipped, key=refkey)


def gerbers():
    g = OUT / "gerber"
    g.mkdir(parents=True, exist_ok=True)
    for old in g.iterdir():
        old.unlink()
    run = lambda *a: subprocess.run(["kicad-cli", *a], check=True, capture_output=True, text=True)
    run("pcb", "export", "gerbers", "-o", str(g) + "/", "-l", LAYERS, "--subtract-soldermask", "--check-zones", str(PCB))
    run("pcb", "export", "drill", "-o", str(g) + "/", "--excellon-separate-th", "--generate-map", "--map-format", "gerberx2", str(PCB))
    z = OUT / f"{NAME}-gerber.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(g.iterdir()):
            zf.write(p, p.name)
    return z, sorted(p.name for p in g.iterdir())


def main():
    table = read_parts()
    parts, skipped = board_parts()
    groups = {}
    for ref, value, fp, side, x, y, rot, mid in parts:
        if ref not in HAND:
            groups.setdefault((value, fp), []).append(ref)
    missing = [(v, fp, refs) for (v, fp), refs in groups.items() if not (lookup(table, v, fp) or {}).get("lcsc")]
    if "--missing" in sys.argv:
        for v, fp, refs in missing:
            print(f"{v},{fp},{len(refs)},{' '.join(refs[:6])}")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "bom.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #", "MPN", "Qty", "Note"])
        # 同じ LCSC の番号になる行 (値の書き方だけが違う物) は 1 行にまとめる。JLC の画面は同じ番号の行が 2 つあると受け付けない
        rows = {}
        for (value, fp), refs in sorted(groups.items(), key=lambda kv: refkey(kv[1][0])):
            row = lookup(table, value, fp) or {}
            key = row.get("lcsc") or (value, fp)
            if key in rows:
                rows[key][1].extend(refs)
            else:
                rows[key] = [value, list(refs), fp, row]
        for value, refs, fp, row in rows.values():
            refs.sort(key=refkey)
            w.writerow([value, ",".join(refs), fp, row.get("lcsc", ""), row.get("mpn", ""), len(refs), row.get("note", "")])
    with open(OUT / "cpl.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        placed = [p for p in parts if p[0] not in HAND]
        for ref, value, fp, side, x, y, rot, mid in placed:
            row = lookup(table, value, fp) or {}
            fix = float(row.get("rot") or 0)                 # JLC の部品の向きの基準との差
            at = row.get("at") or ""
            if at == "pads":                                 # JLC の部品の原点がパッドの外接の中心にある品目
                x, y = mid
            elif at:                                         # 原点のずれ (フットプリントの座標、mm、y は上向き)。回転 0 のときの向きで書く
                dx, dy = (float(v) for v in at.split())
                a = math.radians(rot)
                bx, by = dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)
                x, y = x + (bx if side == "top" else -bx), y + by
            # 裏面は JLC の決まりで 180 − KiCad の回転 (JLC は裏から見た反時計回りで数える)
            angle = rot + fix if side == "top" else 180 - rot + fix
            w.writerow([ref, f"{x:.3f}mm", f"{y:.3f}mm", side, f"{angle % 360:g}"])
    with open(OUT / "hand.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Designator", "Value", "Footprint", "Layer", "Reason"])
        for ref, value, fp, side, x, y, rot, mid in parts:
            if ref in HAND:
                w.writerow([ref, value, fp, side, HAND[ref]])
    z, files = gerbers()
    # 点検
    bom_refs = {r for refs in groups.values() for r in refs}
    cpl_refs = {p[0] for p in placed}
    problems = []
    if bom_refs != cpl_refs:
        problems.append(f"部品表と配置ファイルの部品番号が違う: {sorted(bom_refs ^ cpl_refs)}")
    if set(HAND) - {p[0] for p in parts}:
        problems.append(f"HAND にあって基板に無い: {sorted(set(HAND) - {p[0] for p in parts})}")
    unused = [k for k in table if k not in groups and not any(k[0] == v and k[1] == "" for v, fp in groups)]
    top = sum(p[3] == "top" for p in placed)
    print(f"基板の部品 {len(parts) + len(skipped)}: 実装を頼む {len(placed)} (部品面 {top}、裏面 {len(placed) - top}。{len(groups)} 種類)、"
          f"自分たちではんだ付け {len(HAND)} ({' '.join(sorted(HAND, key=refkey))})、部品を載せない {len(skipped)}")
    print(f"型番の表に LCSC の番号が無い行 {len(missing)}: " + "、".join(f"{v} [{fp}] ×{len(refs)}" for v, fp, refs in missing))
    if unused:
        print(f"型番の表にあって基板に無い行 {len(unused)}: {unused}")
    print(f"ガーバー {len(files)} 個 → {z}")
    print(f"点検: {'問題なし' if not problems else problems}")
    for name in ("bom.csv", "cpl.csv", "hand.csv"):
        print(OUT / name)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
