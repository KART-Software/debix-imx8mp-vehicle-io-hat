#!/usr/bin/env python3
"""回路図の内容を基板 (.kicad_pcb) に反映する。

KiCad の GUI にある「回路図から基板を更新」に相当する処理をヘッドレスで行う。
ネットリストは kicad-cli に出させるので、階層シートをまたぐ接続も KiCad 本体と
同じ結果になる。

    python3 tools/sync_board.py debix/debix-hat.kicad_sch debix/debix-hat.kicad_pcb

やること:
  - ネットリストにあって基板に無い部品を追加する (基板の外側に並べて置く)
  - フットプリントの種類が変わった部品を、位置と向きを保ったまま差し替える
  - 全パッドのネットをネットリストどおりに付け直す
  - ネットリストに無い部品を報告する (--prune を付けると削除する)

位置・向き・配線には触れない。
"""
import argparse
import os
import re
import sys
from pathlib import Path

import pcbnew

from netlist import children, export_netlist, parse_sexpr, read_netlist, value

STAGING_PITCH_MM = 8.0  # 新規部品を仮置きする間隔


# --- フットプリントライブラリ -------------------------------------------------

def library_dirs(project_dir):
    """fp-lib-table (プロジェクト、次にグローバル) からライブラリ名 → ディレクトリを得る。"""
    env = {
        "KIPRJMOD": str(project_dir),
        "KICAD10_FOOTPRINT_DIR": os.environ.get("KICAD10_FOOTPRINT_DIR", "/usr/share/kicad/footprints"),
    }
    tables = [project_dir / "fp-lib-table",
              Path.home() / ".config/kicad/10.0/fp-lib-table"]
    libs = {}
    for table in tables:
        if not table.exists():
            continue
        for lib in children(parse_sexpr(table.read_text()), "lib"):
            uri = re.sub(r"\$\{(\w+)\}", lambda m: env.get(m.group(1), os.environ.get(m.group(1), "")),
                         value(lib, "uri"))
            libs.setdefault(value(lib, "name"), uri)
    return libs


def load_footprint(fpid, libs):
    if ":" not in fpid:
        raise LookupError(f"footprint '{fpid}' has no library prefix")
    lib, name = fpid.split(":", 1)
    if lib not in libs:
        raise LookupError(f"library '{lib}' is not in any fp-lib-table")
    fp = pcbnew.FootprintLoad(libs[lib], name)
    if fp is None:
        raise LookupError(f"footprint '{name}' not found in {libs[lib]}")
    fp.SetFPID(pcbnew.LIB_ID(lib, name))
    return fp


# --- 同期 --------------------------------------------------------------------

def sync(schematic, board_path, prune):
    comps, pad_net = read_netlist(export_netlist(schematic))
    libs = library_dirs(schematic.parent)
    board = pcbnew.LoadBoard(str(board_path))

    by_path, by_ref = {}, {}
    for fp in board.GetFootprints():
        by_path[fp.GetPath().AsString()] = fp
        by_ref[fp.GetReference()] = fp

    bbox = board.GetBoardEdgesBoundingBox()
    stage_x = pcbnew.ToMM(bbox.GetRight()) + 10 if bbox.GetWidth() > 0 else 20
    stage_y = pcbnew.ToMM(bbox.GetTop()) if bbox.GetWidth() > 0 else 20
    added, replaced, errors, kept = [], [], [], set()

    for i, (ref, comp) in enumerate(sorted(comps.items())):
        existing = by_path.get(comp["path"]) or by_ref.get(ref)
        wanted = comp["footprint"]
        fp = existing
        if existing is None or existing.GetFPIDAsString() != wanted:
            try:
                fp = load_footprint(wanted, libs)
            except LookupError as e:
                errors.append(f"{ref}: {e}")
                if existing is not None:
                    kept.add(existing.GetReference())
                continue
            if existing is not None:
                fp.SetPosition(existing.GetPosition())
                fp.SetOrientation(existing.GetOrientation())
                if existing.IsFlipped():
                    fp.Flip(fp.GetPosition(), False)
                board.Remove(existing)
                replaced.append(ref)
            else:
                fp.SetPosition(pcbnew.VECTOR2I(
                    pcbnew.FromMM(stage_x + STAGING_PITCH_MM * (len(added) % 10)),
                    pcbnew.FromMM(stage_y + STAGING_PITCH_MM * (len(added) // 10))))
                added.append(ref)
            board.Add(fp)
        fp.SetReference(ref)
        fp.SetValue(comp["value"])
        fp.SetPath(pcbnew.KIID_PATH(comp["path"]))
        kept.add(ref)

    stale = [fp for fp in board.GetFootprints() if fp.GetReference() not in kept]
    if prune:
        for fp in stale:
            board.Remove(fp)

    assigned, pads_without_net, used = 0, [], set()
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref not in comps:
            continue
        for pad in fp.Pads():
            key = (ref, pad.GetNumber())
            name = pad_net.get(key)
            if name is None:
                pad.SetNetCode(0)
                if pad.GetNumber():
                    pads_without_net.append(f"{ref}.{pad.GetNumber()}")
                continue
            net = board.FindNet(name)
            if net is None:
                net = pcbnew.NETINFO_ITEM(board, name)
                board.Add(net)
            pad.SetNet(net)
            used.add(key)
            assigned += 1
    pins_without_pad = sorted(f"{r}.{p}" for (r, p) in pad_net if (r, p) not in used and r in kept)

    pcbnew.SaveBoard(str(board_path), board)

    print(f"components in schematic: {len(comps)}")
    print(f"added: {len(added)} {added if added else ''}")
    print(f"replaced: {len(replaced)} {replaced if replaced else ''}")
    print(f"not in schematic{' (removed)' if prune else ''}: "
          f"{[fp.GetReference() for fp in stale] if stale else 0}")
    print(f"pads assigned to nets: {assigned}")
    print(f"pads with no net (unconnected in schematic): {len(pads_without_net)}")
    # 回路図にあるピンに対応するパッドが無いのは、シンボルとフットプリントの
    # ピン番号の食い違い。必ず直す。
    print(f"schematic pins with no pad: {pins_without_pad if pins_without_pad else 0}")
    for e in errors:
        print(f"ERROR {e}")
    return 1 if errors or pins_without_pad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("schematic", type=Path, help="最上位の .kicad_sch")
    ap.add_argument("board", type=Path, help="更新する .kicad_pcb")
    ap.add_argument("--prune", action="store_true", help="回路図に無い部品を基板から削除する")
    args = ap.parse_args()
    sys.exit(sync(args.schematic.resolve(), args.board.resolve(), args.prune))


if __name__ == "__main__":
    main()
