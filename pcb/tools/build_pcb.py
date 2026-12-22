"""基板を白紙から組み立てる。

    python3 pcb/tools/build_pcb.py                  # 全部: pcb/hat-v1/board/hat.kicad_pcb
    python3 pcb/tools/build_pcb.py --block power_in # そのブロックだけを載せた基板を out/hat-v1/blocks/ に作り、DRC をかける
                                                   # (名前はシート名の小文字。複数なら , で区切る)

手順: 位置の決まっている部品 → 各ブロックの配置 (PLACE) → 各ブロックの配線 (ROUTES) → ブロックのあいだ (pcb/hat-v1/trunks.py) → GND のベタ → 保存。
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

import blocks  # noqa: E402
import check  # noqa: E402
import finish  # noqa: E402
import floorplan  # noqa: E402
import pcb  # noqa: E402
import route  # noqa: E402
import silk  # noqa: E402
import trunks  # noqa: E402

# (ブロックのファイル, シート名, {n})
# 順番に意味がある: 先に置いたブロックの線とビアを、あとのブロックの経路探索がよける (ADC の SPI のビアと IC の下のビア → CAN)
BLOCKS = [("host", "HOST", ""), ("power_in", "POWER_IN", ""), ("power_3v3", "POWER_3V3", ""), ("adc", "ADC", ""),
          ("can", "CAN1", "3"), ("can", "CAN2", "4"), ("gnss", "GNSS", ""), ("sw_in", "SW_IN", ""), ("rtc", "RTC", ""),
          ("main_conn", "MAIN_CONN", "")]


def base():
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


def build(only=None, stop_on_error=False):
    """基板を組み立てる。only にシート名 (小文字) の集合を渡すと、そのブロックだけ載せる。
    (基板, ルータ, [ブロック], {ブロック名: 失敗した行})"""
    b = base()
    used = [blocks.Block(module, sheet, n) for module, sheet, n in BLOCKS if only is None or sheet.lower() in only]
    for blk in used:
        blk.place(b)
    r = route.Router(b)
    for rect in floorplan.ISOLATION:
        r.keepout(rect)
    for rect, on in floorplan.NO_COPPER:
        r.keepout(rect, layers=on)
    for x, y in pcb.HOLES:
        r.keepout((x - 3.0, y - 3.0, x + 3.0, y + 3.0))
    for rect in floorplan.VIA_FREE:
        r.keepout(rect, what="via")
    failed = {}
    for blk in used:
        bad = blk.apply_routes(b, r, stop_on_error)
        if bad:
            failed[blk.sheet_name] = bad
    if only is None:            # ブロックのあいだの配線は、全部のブロックを載せたときだけ
        bad = trunks.apply(b, r, stop_on_error)
        if bad:
            failed["ブロックのあいだ"] = bad
    r.glossed = r.gloss()       # 仕上げ: 直角の角の面取り (置けない角は残す)
    return b, r, used, failed




def report_block(only):
    b, r, used, failed = build(only)
    finish.add_ground(b)
    out = paths.OUT / "blocks" / "_".join(sorted(only))
    out.mkdir(parents=True, exist_ok=True)
    path = b.save(out / f"{pcb.NAME}.kicad_pcb")
    for blk in used:
        missing = blk.missing(b)
        print(f"{blk.sheet_name}: 部品 {len(blk.refs()) - len(missing)} / {len(blk.refs())} 個を配置、配線 {len(blk.routes)} 行"
              + (f"、未配置 {' '.join(missing)}" if missing else ""))
        for i, row, why in failed.get(blk.sheet_name, []):
            print(f"   行 {i} が置けない: {why}\n      {row}")
    res = check.drc(path, parity=False, refill=True)
    print("  ", check.summary(res))
    for kind, text, items in check.violations(res)[:25]:
        print("     ", kind, "|", text[:70], "|", "; ".join(f"{d[:42]} {w}" for d, w in items))
    refs = set().union(*(blk.refs() for blk in used)) & set(b.placed)
    defer = set()
    for blk in used:
        defer |= {blk.net(b, n) for n in blk.defer}
    inner = check.internal_open(res, refs, defer)
    print(f"   ブロックの中の未接続 {len(inner)}")
    for net, texts in inner[:40]:
        print("     ", net, "|", " ↔ ".join(t[:60] for t in texts))
    return path


if __name__ == "__main__":
    if "--block" in sys.argv:
        print(report_block(set(sys.argv[sys.argv.index("--block") + 1].split(","))))
    else:
        board, router, used, failed = build()
        g = finish.ground_vias(router)
        print(f"GND のビア: 信号のビアのそば {g['guard']} (1.0 / 1.5 / 2.0 mm 以内)、つなぎ {g['stitch']}。"
              f"2.0 mm 以内に置けなかった信号のビア {len(g['unguarded'])}: {g['unguarded']}")
        print(f"面取り: {router.glossed[0]} か所。残した直角 {len(router.glossed[1])}: "
              + "; ".join(f"{n} {l} {o} ({why})" for n, l, o, why in router.glossed[1]))
        hidden, bad = silk.apply(board, floorplan.SILK, floorplan.LOGOS)
        print(f"シルク: 置けずに隠した部品番号 {len(hidden)} {' '.join(hidden)}、置けなかった説明の文字 {len(bad)} {bad}")
        finish.add_ground(board)
        saved = board.save()
        print(saved)
        print(check.summary(check.drc(saved, refill=True)))
        print(f"置いた部品 {len(board.placed)} / {len(board.fps)}")
        for name, rows in failed.items():
            for i, row, why in rows:
                print(f"{name} 行 {i}: {why}")
