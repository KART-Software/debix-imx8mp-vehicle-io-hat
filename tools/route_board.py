#!/usr/bin/env python3
"""基板を配線する。

    python3 tools/route_board.py debix               # 配線をやり直す
    python3 tools/route_board.py debix --passes 5    # 自動配線の周回数を変える
    python3 tools/route_board.py debix --finish      # 今の配線を残し、つながっていない所だけ足す
    python3 tools/route_board.py debix --report      # DRC の結果だけ見る
    python3 tools/route_board.py debix --view        # さらに out/ に図を出す

先に tools/build_board.py で配置を済ませておくこと。実行のたびに、基板ファイルの配線・
ビア・ベタを消してから作り直す (配置には触れない)。

手順:
  1. 内層 1 を GND のベタにする (信号は通さない)。内層 2 は信号と 3.3V で共用する。
  2. GND と 3.3V のパッドを、すぐ横のビアで内層につなぐ (copper.Copper.fanout)。
     位置が性能に効く配線 (電源の太い経路、RF) は、このファイルの表どおりに引く。
  3. 残りを Freerouting 2.5.0 で自動配線する。2.1.0 は周回数の上限を無視し、全部つながるまで
     結果を書き出さないので使わない (2.2.0 で修正)。
  4. ベタを塗り、つながっていないネットの数を報告する。DRC は kicad-cli pcb drc で別に行う。
"""
import collections
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import pcbnew

from build_board import FRAME, HEIGHT, HOLES, WIDTH, view, xy
from copper import Copper
from schlib import block_end

ROOT = Path(__file__).resolve().parent.parent
# Java の実行環境を同梱した公式の配布物 (freerouting-2.5.0-linux-x64.zip) を展開したもの
FREEROUTING = Path(os.environ.get("FREEROUTING", os.path.expanduser(
    "~/.kicad-mcp/freerouting-2.5.0/freerouting-2.5.0-linux-x64/bin/freerouting")))
SETTINGS = Path(os.path.expanduser("~/.config/freerouting/freerouting.json"))
PASSES = 30
PLANES = {pcbnew.In1_Cu: "GND"}                             # 信号を通さない内層のベタ
# 自動配線のあとで足すベタ。内層 2 は信号も通すので、3.3V は配線でつないだうえで、空いた所をベタで埋める。
POURS = [(pcbnew.In2_Cu, "+3V3"), (pcbnew.F_Cu, "GND"), (pcbnew.B_Cu, "GND")]
FANOUT = {"GND", "+3V3"}                                    # パッドの横にビアを打って内層へ落とすネット
WIDE_CLEARANCE = {"/GNSS/RF": 0.3}                          # ネットクラスで間隔を広げてあるネット
LAYER = {"F": pcbnew.F_Cu, "B": pcbnew.B_Cu}
# GND のビアを多めに打つパッド: 降圧 IC の PGND (熱と戻り電流)、入出力コンデンサ、TVS
MORE_VIAS = {"U102.9": 3, "U102.11": 3, "C104.2": 3, "C105.2": 3, "C112.2": 3, "C113.2": 3, "C114.2": 3,
             "D101.2": 4, "C103.2": 3}

# 位置を決めて引く配線: (ネット, 始点, 終点, 幅, 使う層)。始点と終点はパッド名か基板座標 (x, y)。
# 座標の始点は「使う層」の先頭の層にあるものとする。終点の層を指定するときは (x, y, "F") と書く。
# 自動配線の前に引いて固定する。書いた順に引くので、短くて大事なものを先に置く。
# 幅の目安 (外層 35 µm、温度上昇 10 °C): 1.0 mm で 2.4 A、1.5 mm で 3.2 A。
TRUNKS = {
    "common": [
        # GNSS アンテナ: 50 Ω のマイクロストリップをまっすぐ。給電用インダクタは線の真横に付ける
        ("/GNSS/RF", "J502.1", "U501.2", 0.35, "F"),
        ("/GNSS/RF", "L501.2", (5.5, 39.35), 0.35, "F"),
        # 降圧: スイッチノードは短く。入力コンデンサは VIN ピンの両側に 1 組ずつ
        ("/POWER_IN/BUCK_SW", "U102.10", "L101.1", 1.2, "F"),
        ("/POWER_IN/BUCK_VIN", "U102.8", "C106.1", 0.4, "F"),
        ("/POWER_IN/BUCK_VIN", "C106.1", "C104.1", 0.8, "F"),
        ("/POWER_IN/BUCK_VIN", "U102.12", "C107.1", 0.4, "F"),
        ("/POWER_IN/BUCK_VIN", "C107.1", "C105.1", 0.8, "F"),
        ("/POWER_IN/BUCK_VIN", "FB101.2", "C104.1", 1.2, "F"),
        ("/POWER_IN/BUCK_VIN", "C104.1", "C105.1", 1.0, "BF"),
        ("+5V", "L101.2", "C112.1", 1.5, "F"),
        ("+5V", "L101.2", "C113.1", 1.5, "F"),
        ("+5V", "C114.1", "C112.1", 1.0, "BF"),
        # 12V 入力: ヒューズ → TVS・逆接保護 FET → 電解コンデンサ → ビーズ
        ("/POWER_IN/VIN_FUSED", "F101.2", "D101.1", 1.5, "F"),
        ("/POWER_IN/VIN_FUSED", "F101.2", "Q101.2", 1.0, "F"),
        ("+12V", "Q101.5", "C103.1", 1.5, "F"),
        ("+12V", "C103.1", "FB101.1", 1.5, "F"),
    ],
    "debix": [
        # 5V を J2 の 6・8 番へ。PoE の 1〜4 番から離すため、ヘッダの手前で左に寄せてから上がる
        ("+5V", "C112.1", (50.0, 50.4), 1.5, "F"),
        ("+5V", (50.0, 50.4), "J1.6", 1.0, "F"),
        ("+5V", "J1.6", "J1.8", 1.0, "F"),
        # 12V をメインコネクタの 1〜3 番からヒューズへ (裏面を通す)
        ("/VIN_12V", "J901.1", (59.0, 44.25), 0.8, "B"),
        ("/VIN_12V", "J901.2", (59.0, 44.25), 0.8, "B"),
        ("/VIN_12V", "J901.3", (59.0, 44.25), 0.8, "B"),
        # PoE の禁止領域と裏面の出力コンデンサのあいだを抜けるので 1.2 mm (2.7 A まで)
        ("/VIN_12V", (59.0, 44.25), "F101.1", 1.2, "BF"),
    ],
    "rpi5": [
        # 5V をヘッダの 2・4 番へ。ピンはヘッダの左端で外側の列にあるので、降圧の出力からヘッダ沿いに
        # 太い線 (2 mm、45 mm で 10 mΩ) を引き、内側の列のピンのあいだ 2 か所を両面で抜ける。
        ("+5V", "C112.1", (52.5, 48.85), 1.5, "F"),
        ("+5V", (52.5, 48.85), (9.64, 48.85), 2.0, "F"),
        ("+5V", (9.64, 48.85), (9.64, 52.5), 0.5, "F"),
        ("+5V", (9.64, 52.5), "J1.2", 0.5, "F"),
        ("+5V", (9.64, 52.5), "J1.4", 0.5, "F"),
        ("+5V", (12.18, 48.85), (12.18, 52.5), 0.5, "F"),
        ("+5V", (12.18, 52.5), "J1.4", 0.5, "F"),
        ("+5V", "J1.2", (9.64, 52.5), 0.5, "B"),
        ("+5V", "J1.4", (9.64, 52.5), 0.5, "B"),
        ("+5V", (9.64, 52.5), (9.64, 48.85, "F"), 0.5, "BF"),
        ("+5V", "J1.4", (12.18, 52.5), 0.5, "B"),
        ("+5V", (12.18, 52.5), (12.18, 48.85, "F"), 0.5, "BF"),
        # 12V をメインコネクタの 1〜3 番からヒューズへ (裏面を通す)
        ("/VIN_12V", "J901.1", (59.0, 44.25), 0.8, "B"),
        ("/VIN_12V", "J901.2", (59.0, 44.25), 0.8, "B"),
        ("/VIN_12V", "J901.3", (59.0, 44.25), 0.8, "B"),
        ("/VIN_12V", (59.0, 44.25), "F101.1", 1.5, "BF"),
    ],
}
# 2 列のコネクタで、外側の列を内側の列のピンのあいだから引き出すもの: (部品, 外側の列のピン, 内側の同じ位置のピンとの番号の差)
ESCAPES = [("J901", range(26, 51), -25)]
# 絶縁のために銅箔を置かない領域 (配線、ビア、ベタとも禁止)
ISOLATION = {
    # J2 の 1〜4 番は PoE の電圧 (最大 57 V) が出ている
    "debix": [("PoE pins", [(51.0, 51.2), (55.5, 51.2), (55.5, 55.9), (51.0, 55.9)], ["J1.1", "J1.2", "J1.3", "J1.4"])],
    "rpi5": [],
}


def disable_analytics():
    """Freerouting の利用統計の送信を、設定ファイルで止める (既定では有効)。"""
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    settings = json.loads(SETTINGS.read_text()) if SETTINGS.exists() else {}
    settings.setdefault("usage_and_diagnostic_data", {})["disable_analytics"] = True
    settings.setdefault("profile", {}).update({"allow_telemetry": False, "allow_contact": False})
    SETTINGS.write_text(json.dumps(settings, indent=2))


def strip_copper(path):
    """基板ファイルから配線・ビア・ベタを消す。

    pcbnew の API で要素を Remove すると API が壊れる (build_board.strip_outline と同じ理由) ので、
    読み込む前にファイルの文字列から取り除く。
    """
    text = path.read_text()
    out, pos = [], 0
    pattern = re.compile(r"\n\t\((segment|arc|via|zone)\b")
    while True:
        m = pattern.search(text, pos)
        if not m:
            break
        out.append(text[pos:m.start()])
        pos = block_end(text, m.start() + 2)
    out.append(text[pos:])
    path.write_text("".join(out))


def add_zone(board, net, layer, points, name, priority=0, clearance=0.2):
    """ベタを足す。points は基板座標の多角形。表面実装のパッドとビアにはべったり、挿入部品の足にはサーマルでつなぐ。"""
    zone = pcbnew.ZONE(board)
    zone.SetLayer(layer)
    zone.SetNetCode(board.GetNetcodeFromNetname(net))
    zone.SetZoneName(name)
    zone.SetAssignedPriority(priority)
    zone.SetMinThickness(pcbnew.FromMM(0.2))
    zone.SetLocalClearance(pcbnew.FromMM(clearance))
    zone.SetPadConnection(pcbnew.ZONE_CONNECTION_THT_THERMAL)
    zone.SetThermalReliefGap(pcbnew.FromMM(0.25))
    zone.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.4))
    outline = zone.Outline()
    outline.NewOutline()
    for u, v in points:
        p = xy(u, v)
        outline.Append(p.x, p.y)
    board.Add(zone)
    return zone


def add_keepout(board, points, name, fills=False):
    """配線とビアを通さない領域 (全層)。自動配線に、穴のまわりを避けさせるために使う。fills でベタも禁止。"""
    zone = pcbnew.ZONE(board)
    zone.SetIsRuleArea(True)
    zone.SetLayerSet(pcbnew.LSET.AllCuMask(board.GetCopperLayerCount()))
    zone.SetZoneName(name)
    zone.SetDoNotAllowTracks(True)
    zone.SetDoNotAllowVias(True)
    zone.SetDoNotAllowPads(False)
    zone.SetDoNotAllowFootprints(False)
    zone.SetDoNotAllowZoneFills(fills)
    outline = zone.Outline()
    outline.NewOutline()
    for u, v in points:
        p = xy(u, v)
        outline.Append(p.x, p.y)
    board.Add(zone)
    return zone


def hole_keepouts(board, margin=0.3, mounting=3.0):
    """めっきの無い穴 (コネクタの位置決め穴、取付穴) のまわりを配線禁止にする。

    Freerouting は穴と配線の間隔を KiCad の規則より狭く取るので、領域で明示する。
    取付穴はスペーサとねじの頭が当たる半径 3 mm まで。
    """
    for pad in board.GetPads():
        if pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
            continue
        ref = pad.GetParentFootprint().GetReference()
        x, y = FRAME.board_xy(pad.GetPosition())
        if ref.startswith("H"):
            points = [(x + mounting * math.cos(math.radians(15 * k)), y + mounting * math.sin(math.radians(15 * k)))
                      for k in range(24)]
        else:
            dx, dy = pcbnew.ToMM(pad.GetDrillSize().x) / 2 + margin, pcbnew.ToMM(pad.GetDrillSize().y) / 2 + margin
            if round(pad.GetOrientationDegrees()) % 180 == 90:
                dx, dy = dy, dx
            points = [(x - dx, y - dy), (x + dx, y - dy), (x + dx, y + dy), (x - dx, y + dy)]
        add_keepout(board, points, f"hole {ref}")


def board_rect(inset=0.3):
    return [(inset, inset), (WIDTH - inset, inset), (WIDTH - inset, HEIGHT - inset), (inset, HEIGHT - inset)]


def autoroute(board, path, passes=PASSES):
    """DSN を書き出して Freerouting にかけ、結果を取り込む。"""
    dsn, ses = path.with_suffix(".dsn"), path.with_suffix(".ses")
    for f in (dsn, ses):
        f.unlink(missing_ok=True)
    if pcbnew.ExportSpecctraDSN(board, str(dsn)) is False:
        raise RuntimeError("DSN export failed")
    # Freerouting は形の複雑なパッドとの間隔を 2 µm ほど狭く見積もることがあるので、0.15 mm は 0.16 mm として渡す
    dsn.write_text(dsn.read_text().replace("(clearance 150)", "(clearance 160)"))
    disable_analytics()
    done = subprocess.run([str(FREEROUTING), "-de", str(dsn), "-do", str(ses), "--gui.enabled=false",
                           f"--router.autorouter.max_passes={passes}", "--router.optimizer.max_passes=0",
                           # ピンの手前で線を細くする機能は、最小線幅を割るので切る
                           "--router.automatic_neckdown=false"],
                          capture_output=True, text=True, timeout=3 * 3600)
    if not ses.exists():
        raise RuntimeError(f"Freerouting produced no result:\n{done.stdout[-2000:]}\n{done.stderr[-2000:]}")
    # 取り込みは部品の配置情報が 1 つでも合わないと全部失敗するので、配置の節を落としておく
    text = ses.read_text()
    m = re.search(r"\(placement(?=[\s)])", text)
    if m:
        text = text[:m.start()] + text[block_end(text, m.start()):]
        ses.write_text(text)
    if pcbnew.ImportSpecctraSES(board, str(ses)) is False:
        raise RuntimeError("SES import failed")
    return done.stdout


def report(target, show=12):
    """DRC をかけて、違反の種類ごとの数と、つながっていないネットを表示する。(違反の数, 未接続の数) を返す。"""
    path = ROOT / target / f"{target}-hat.kicad_pcb"
    out = ROOT / "out" / f"{target}-drc.json"
    out.parent.mkdir(exist_ok=True)
    subprocess.run(["kicad-cli", "pcb", "drc", str(path), "--format", "json", "--severity-error",
                    "--schematic-parity", "-o", str(out)], capture_output=True, text=True)
    result = json.loads(out.read_text())
    kinds = collections.Counter(v["type"] for v in result.get("violations", []))
    parity = collections.Counter(v["type"] for v in result.get("schematic_parity", []))
    open_nets = collections.Counter()
    for item in result.get("unconnected_items", []):
        m = re.search(r"\[(.+?)\]", item["items"][0]["description"])
        open_nets[m.group(1) if m else "?"] += 1
    print(f"{target}: DRC violations {sum(kinds.values())} {dict(kinds)}, schematic parity {dict(parity)}, "
          f"unconnected {sum(open_nets.values())} in {len(open_nets)} nets")
    for net, n in open_nets.most_common(show):
        print(f"    {n:3d}  {net}")
    return sum(kinds.values()), sum(open_nets.values())


def escape_outer_row(copper, ref, pins, offset, width=0.1, beyond=0.45):
    """2 列コネクタの外側の列の各ピンから、内側の列のピンのあいだを抜ける細い線を引く。

    外側のピンから斜めに半ピッチずれ、内側の列の隣り合うピンの真ん中を通って、その少し先で終わる。
    続きは自動配線が引く。アナログ入力は部品面 (ADC モジュール側)、ほかは裏面に出す。
    間隔は規則ぎりぎりで copper の判定 (パッドを四角とみなす) には通らないので、確認は DRC に任せる。
    """
    count = 0
    for n in pins:
        pad, inner = copper.pads[f"{ref}.{n}"], copper.pads[f"{ref}.{n + offset}"]
        if not pad.net or pad.net in FANOUT or pad.net.startswith("unconnected"):
            continue
        centre = lambda p: ((p.rect[0] + p.rect[2]) / 2, (p.rect[1] + p.rect[3]) / 2)
        (px, py), (qx, qy) = centre(pad), centre(inner)
        step = n - 1 if n - 1 in pins else n + 1
        nx, ny = centre(copper.pads[f"{ref}.{step}"])
        gap = math.hypot(qx - px, qy - py)
        ux, uy = (qx - px) / gap, (qy - py) / gap
        mid = (px + (qx - px) / 2 + (nx - px) / 2, py + (qy - py) / 2 + (ny - py) / 2)
        reach = gap / 2 + (inner.rect[2] - inner.rect[0]) / 2 + beyond
        end = (mid[0] + ux * reach, mid[1] + uy * reach)
        layer = pcbnew.F_Cu if pad.net.startswith("/AIN") else pcbnew.B_Cu
        copper.add_track((px, py), mid, width, layer, pad.net)
        copper.add_track(mid, end, width, layer, pad.net)
        count += 1
    return count


def finish_leftovers(target, board, widths):
    """自動配線が残した接続を、1 本ずつ経路探索でつなぐ。つないだ本数を返す。

    DRC の結果 (out/<target>-drc.json) にある未接続の組を順に試す。widths は {ネット名: 線幅}。
    """
    result = json.loads((ROOT / "out" / f"{target}-drc.json").read_text())
    copper = Copper(board, FRAME, HOLES, net_clearance=WIDE_CLEARANCE)
    for _, points, pads in ISOLATION[target]:
        copper.keepouts.append((min(u for u, _ in points), min(v for _, v in points),
                                max(u for u, _ in points), max(v for _, v in points)))
        for pad in pads:
            copper.net_clearance[copper.pads[pad].net] = 0.6
    both = [pcbnew.F_Cu, pcbnew.B_Cu]

    def end(item):
        text = item["description"]
        m = re.search(r"[Pp]ad (\S+) \[.*?\] of (\S+)", text)
        if m and f"{m.group(2)}.{m.group(1)}" in copper.pads:
            return f"{m.group(2)}.{m.group(1)}"
        x, y = FRAME.board_xy(pcbnew.VECTOR2I(pcbnew.FromMM(item["pos"]["x"]), pcbnew.FromMM(item["pos"]["y"])))
        layers = [layer for layer, name in ((pcbnew.F_Cu, "F.Cu"), (pcbnew.B_Cu, "B.Cu")) if name in text] or both
        return (x, y, layers)

    done = 0
    for item in result.get("unconnected_items", []):
        m = re.search(r"\[(.+?)\]", item["items"][0]["description"])
        if not m or len(item["items"]) < 2:
            continue
        net = m.group(1)
        start, goal = end(item["items"][0]), end(item["items"][1])
        for a, b in ((start, goal), (goal, start)):
            if copper.route(net, a, b, widths.get(net, 0.15), both, via=(0.5, 0.3), margin=5.0, other_layer=1.0,
                            locked=False, limit=60000):
                done += 1
                break
    return done


def net_widths(board):
    """ネットクラスの表から {ネット名: 線幅} を作る (既定のクラスのネットは入れない)。"""
    import fnmatch
    from build_board import NET_CLASSES
    names = {pad.GetNetname() for pad in board.GetPads()}
    widths = {}
    for _, width, _, _, _, patterns in NET_CLASSES:
        for pattern in patterns:
            for name in names:
                if fnmatch.fnmatchcase(name, pattern):
                    widths[name] = width
    return widths


def option(name, default):
    return type(default)(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def lay_out(target, path):
    """配線・ビア・ベタを作り直す。"""
    strip_copper(path)
    board = pcbnew.LoadBoard(str(path))
    # 内層 1 は GND のベタ。電源層として書き出し、自動配線に信号を通させない。
    board.SetLayerType(pcbnew.In2_Cu, pcbnew.LT_SIGNAL)
    for layer, net in PLANES.items():
        board.SetLayerType(layer, pcbnew.LT_POWER)
        add_zone(board, net, layer, board_rect(), f"{net} plane")
    hole_keepouts(board)
    copper = Copper(board, FRAME, HOLES, net_clearance=WIDE_CLEARANCE)
    for name, points, pads in ISOLATION[target]:
        add_keepout(board, points, name, fills=True)
        copper.keepouts.append((min(u for u, _ in points), min(v for _, v in points),
                                max(u for u, _ in points), max(v for _, v in points)))
        for pad in pads:
            copper.net_clearance[copper.pads[pad].net] = 0.6
    def point(where):
        return (where[0], where[1], [LAYER[c] for c in where[2]]) if len(where) == 3 and not isinstance(where, str) \
            else where

    stuck = [(net, start, goal) for net, start, goal, width, layers in TRUNKS["common"] + TRUNKS[target]
             if not copper.route(net, point(start), point(goal), width, [LAYER[c] for c in layers])]
    print(f"{target}: fixed routes {len(TRUNKS['common'] + TRUNKS[target]) - len(stuck)}, failed {stuck}")
    escapes = sum(escape_outer_row(copper, ref, pins, offset) for ref, pins, offset in ESCAPES)
    print(f"{target}: connector escapes {escapes}")
    before = len(copper.vias)
    failed = copper.fanout(FANOUT, more=MORE_VIAS)
    print(f"{target}: plane fanout {len(copper.vias) - before} vias, could not connect {failed}")
    # 3.3V は内層 2 に幹線を引いておく (信号より先に場所を取る)。IC まわりの短い線も先に引く。
    widths = net_widths(board)
    print(f"{target}: +3V3 tree on In2 (done, failed) {copper.power_tree('+3V3', pcbnew.In2_Cu, 0.4)}")
    print(f"{target}: short links (done, failed) {copper.short_links(widths, FANOUT)}")
    if "--no-autoroute" not in sys.argv:
        log = autoroute(board, path, option("--passes", PASSES))
        for line in log.splitlines():
            m = re.search(r"pass #(\d+).*?completed in ([\d.]+) seconds.*?\((\d+) unrouted", line)
            if m:
                print(f"    pass {m.group(1)}: {m.group(3)} unrouted, {float(m.group(2)):.0f} s")
    # 空いた所を埋めるベタは自動配線のあとに足す (先に足すと配線の邪魔になる)
    for layer, net in POURS:
        add_zone(board, net, layer, board_rect(), f"{net} pour {board.GetLayerName(layer)}")
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    tracks = list(board.GetTracks())
    vias = sum(1 for t in tracks if t.GetClass() == "PCB_VIA")
    board.Save(str(path))
    print(f"{target}: {len(tracks) - vias} track segments, {vias} vias")


def main():
    target = sys.argv[1]
    path = ROOT / target / f"{target}-hat.kicad_pcb"
    if "--report" in sys.argv:
        report(target, show=200)
        return
    if "--finish" not in sys.argv:
        lay_out(target, path)
    _, unconnected = report(target)
    # 残った接続を経路探索でつなぐ。減らなくなるまで繰り返す。
    previous = None
    while unconnected and unconnected != previous and "--no-autoroute" not in sys.argv:
        previous = unconnected
        board = pcbnew.LoadBoard(str(path))
        done = finish_leftovers(target, board, net_widths(board))
        print(f"{target}: finished {done} leftover connections by path search")
        if not done:
            break
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        board.Save(str(path))
        _, unconnected = report(target)
    if "--view" in sys.argv:
        view(target)


if __name__ == "__main__":
    main()
