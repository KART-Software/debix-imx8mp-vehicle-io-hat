#!/usr/bin/env python3
"""基板を配線する。

    python3 tools/route_board.py debix               # 配線をやり直す
    python3 tools/route_board.py debix --passes 5    # 自動配線の周回数を変える
    python3 tools/route_board.py debix --more 20     # 今の配線を出発点に、自動配線をもう 20 周かける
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

from build_board import FINE, FRAME, HEIGHT, HOLES, ORIGIN_X, ORIGIN_Y, WIDTH, view, xy
from copper import Copper, rect_point
from schlib import block_end

ROOT = Path(__file__).resolve().parent.parent
# Java の実行環境を同梱した公式の配布物 (freerouting-2.5.0-linux-x64.zip) を展開したもの
FREEROUTING = Path(os.environ.get("FREEROUTING", os.path.expanduser(
    "~/.kicad-mcp/freerouting-2.5.0/freerouting-2.5.0-linux-x64/bin/freerouting")))
SETTINGS = Path(os.path.expanduser("~/.config/freerouting/freerouting.json"))
PASSES = 30
SIX = os.environ.get("HAT_LAYERS", "4") == "6"
# 4 層: F 信号 / In1 GND / In2 信号と電源 / B 信号。6 層: F / In1 GND / In2 / In3 信号 / In4 GND / B
PLANES = {pcbnew.In1_Cu: "GND", **({pcbnew.In4_Cu: "GND"} if SIX else {})}   # 信号を通さない内層のベタ
# 自動配線のあとで足すベタ。内層 2 は信号も通すので、3.3V は配線でつないだうえで、空いた所をベタで埋める。
POURS = [(pcbnew.In2_Cu, "+3V3"), (pcbnew.F_Cu, "GND"), (pcbnew.B_Cu, "GND")] + ([(pcbnew.In3_Cu, "GND")] if SIX else [])
TREES = os.environ.get("HAT_TREES", "+3V3,+5V,+12V,/GNSS/VBUS").split(",")   # 内層 2 に幹線を引いて、ビアどうしをつなぐネット
FANOUT = {"GND", *TREES}                                    # パッドの横にビアを打って内層へ落とすネット
WIDE_CLEARANCE = {"/GNSS/RF": 0.3}                          # ネットクラスで間隔を広げてあるネット
LAYER = {"F": pcbnew.F_Cu, "B": pcbnew.B_Cu, "I": pcbnew.In2_Cu}
# GND のビアを多めに打つパッド: 降圧 IC の PGND (熱と戻り電流)、入出力コンデンサ、TVS
MORE_VIAS = {"U102.9": 3, "U102.11": 3, "C104.2": 3, "C105.2": 3, "C112.2": 3, "C113.2": 3, "C114.2": 3,
             "D101.2": 4, "C103.2": 3}
# 試行用の切り替え (環境変数 HAT_x で上書きできる)。既定値が採用した設定。
EXPERIMENT = {
    "sw_long": os.environ.get("HAT_SW_LONG", "0") == "1",          # スイッチ入力をコネクタから抵抗まで先に引く
    "short_max": float(os.environ.get("HAT_SHORT_MAX", "3.5")),    # 先に引く短い線の長さの上限 [mm]
    "short_tiny": float(os.environ.get("HAT_SHORT_TINY", "2.5")),  # このうち GND のビアより先に引く長さ [mm]
    "short_first": os.environ.get("HAT_SHORT_FIRST", "0") == "1",  # 短い線を GND のビアより先に引く
    "short_locked": os.environ.get("HAT_SHORT_LOCKED", "1") == "1",  # 短い線を固定する (自動配線に引き直させない)
    "sw_short": os.environ.get("HAT_SW_SHORT", "0") == "1",        # スイッチ入力の抵抗から IC までを先に引く
    "sw_locked": os.environ.get("HAT_SW_LOCKED", "0") == "1",      # その線を固定する (既定は自動配線に引き直しを許す)
    "router_args": os.environ.get("HAT_FR_ARGS", "").split(),     # Freerouting に足す引数
    "optimizer": int(os.environ.get("HAT_OPT", "0")),              # Freerouting の最適化 (線を短くする) の回数
    "fence": os.environ.get("HAT_FENCE", "0") == "1",              # 1 回目の自動配線でスイッチ入力の一帯を配線禁止にする
}


def switch_routes(copper):
    """スイッチ入力 19 本の固定配線: メインコネクタ → 直列抵抗 (R711〜) → IC (U701) の入力ピン。すべて裏面。

    IC を裏面に置いたので、コネクタのピンの並び (上から SW0, SW1, ...) と IC の入力ピンの並びが同じ向きになる。
    SW2〜SW12 は IC の上の列へまっすぐ、SW13〜SW18 は IC の東を回って下の列へ、SW0・SW1 は西を回って下の列へ。
    線は入れ子になるので、内側から順に引く (あとの線が外側を回る)。抵抗から IC までは IC に近い線から、
    コネクタから抵抗まではコネクタの下端に近い線 (SW18) から。

    部品面にある 15 nF (内側の列のぶん、奇数) は、抵抗の列の少し上の線の上にビアを打ってつなぐ。
    ビアは先に打ち、コネクタからの線はそのビアを経由して抵抗へ向かう。

    これらは自動配線の前に引いて固定する。自動配線に任せると、この一帯だけ毎回数本残る。固定した線が
    ほかの線の通り道を塞がないよう、1 回目の自動配線ではこの一帯を配線禁止にし、一帯の中に足のある
    残りの線 (IC の SPI など) は 2 回目の自動配線で引く (lay_out を参照)。
    """
    connector = {0: 41, **{2 * m - 1: 16 + m for m in range(1, 10)}, **{2 * m: 41 + m for m in range(1, 10)}}
    ic = {0: 13, 1: 14, 2: 25, 3: 26, 4: 27, 5: 29, 6: 30, 7: 31, 8: 32, 9: 33, 10: 34, 11: 35, 12: 36,
          13: 1, 14: 2, 15: 3, 16: 4, 17: 5, 18: 6}
    routes = []
    # INT (24 番) は足から出てすぐ西へ 0.45 mm 寄り (真上は IN25 の抵抗)、櫛の間の通り道 (CAP_Pre のコンデンサと
    # IN25 の抵抗の間) を櫛の上まで細かい格子で抜ける。櫛の上でビアを打って内層へ (櫛の中の通り道は 0.575 mm 間隔で、
    # ビアは入らない)。隣の線より先に引いて、通り道を確保する
    int_pad = copper.pads["U701.24"]
    int_x = (int_pad.rect[0] + int_pad.rect[2]) / 2 - 0.45
    routes.append(("/SW_INT", "U701.24", (int_x, 17.5, "B"), 0.15, "B"))
    # IC の内部レギュレータのコンデンサ (CAP_A、CAP_Pre、CAP_D: 20・22・23 番、上の列の西端) は足から真上へ。
    # INT (24 番) の線が西へ回り込む前に引く (あとだと INT の線が足とコンデンサの間を横切って塞ぐ)
    for number in (23, 22, 20):
        net = copper.pads[f"U701.{number}"].net
        cap = next(p.name for p in copper.pads.values() if p.net == net and p.name.startswith("C7"))
        if number == 23:
            # CAP_D は INT の通り道の隣。足を出てすぐ西へ寄せ、INT の線との間隔を保つ
            pad = copper.pads["U701.23"]
            x = (pad.rect[0] + pad.rect[2]) / 2 - 0.35
            routes.append((net, "U701.23", (x, 11.3, "B"), 0.15, "B"))
            routes.append((net, (x, 11.3), cap, 0.15, "B"))
        else:
            routes.append((net, f"U701.{number}", cap, 0.15, "B"))
    # 下の列へ回る線 (東: IN13〜18、西: IN0・IN1) は、抵抗から真下に下りて IC の下を通るよう、経由点を置く
    # (経由点が無いと、抵抗の列の内側の隙間を抜ける近道を見つけて、ほかの線の入口を塞ぐ)
    for k, low in ((13, 3.0), (14, 2.7), (15, 2.4), (16, 2.1), (17, 1.8), (18, 1.5), (1, 1.6), (0, 1.3)):
        pad = copper.pads[f"R{711 + k}.2"]
        x = (pad.rect[0] + pad.rect[2]) / 2
        routes.append((f"/SW_IN/IN{k}", f"R{711 + k}.2", (x, low, "B"), 0.15, "B"))
        routes.append((f"/SW_IN/IN{k}", (x, low), f"U701.{ic[k]}", 0.15, "B"))
    # 上の列は中央から外へ (線は足から真上に出てから外へ寄るので、内側の線が先に場所を決める)
    for k in [5, 4, 3, 2] + [6, 7, 8, 9, 10, 11, 12]:
        routes.append((f"/SW_IN/IN{k}", f"R{711 + k}.2", f"U701.{ic[k]}", 0.15, "B"))
    # IC の下の列の西端 (3.3V、SPI、CS) は、西を回る SW0・SW1 の線に囲まれるので、足のすぐ下にビアを打って
    # 部品面か内層へ逃がす。ビアは 0.5 mm ピッチに収まるよう 2 段にずらす。
    spi = {}
    for number, dy in ((15, 2.9), (16, 2.2), (17, 2.9), (18, 2.2), (19, 2.9)):
        pad = copper.pads[f"U701.{number}"]
        x = (pad.rect[0] + pad.rect[2]) / 2
        if copper.via_ok(x, dy, 0.5, 0.3, pad.net):
            copper.add_via(x, dy, 0.5, 0.3, pad.net)
            routes.append((pad.net, f"U701.{number}", (x, dy, "B"), 0.15, "B"))
            spi[number] = (x, dy)
    # SPI は ADC モジュールと共用。モジュールの左の列のパッドから IC のビアまでと、ホストのヘッダ脇の直列抵抗
    # までを先に引く (自動配線が毎回残す。内層 2 を優先)
    late = []
    for number, module, host in ((16, "U601.24", "R1.2"), (17, "U601.26", "R2.2"), (18, "U601.22", "J1.18")):
        net = copper.pads[f"U701.{number}"].net
        if number in spi:
            # ビアからまず IC の裏を内層でまっすぐ北へ抜ける (ビアは 2 段に詰めてあるので、斜めに出ると隣のビアの
            # 出口を塞ぐ)。IC の北に出てからモジュールへ
            x, _ = spi[number]
            late.append((net, (*spi[number], "I"), (x, 11.0, "I"), 0.15, "I"))
            late.append((net, (x, 11.0), module, 0.15, "IFB"))
        late.append((net, module, host, 0.15, "IFB"))
    late.append(("/ADC_CS", "U601.23", "R3.2", 0.15, "IFB"))     # プルアップ R601 は R3 の隣 (短い線でつながる)
    if 15 in spi:
        late.append((copper.pads["U701.15"].net, (*spi[15], "I"), "R702.2", 0.15, "IB"))
        late.append((copper.pads["U701.15"].net, "R702.2", "R4.2", 0.15, "IFB"))
    # INT の続き: 櫛の下から内層で、ヘッダの INT のピンのそばのプルアップ R701 へ。R701 の西で裏面に下り、東から
    # 入る (ヘッダ沿いに裏面で来ると、ヘッダ脇の直列抵抗とピンの間を横切って塞ぐ)
    r701 = copper.pads["R701.2"]
    rx, ry = (r701.rect[0] + r701.rect[2]) / 2, (r701.rect[1] + r701.rect[3]) / 2
    late.append(("/SW_INT", (int_x, 17.5, "B"), (rx - 1.4, ry + 0.4, "B"), 0.15, "IBF"))
    late.append(("/SW_INT", (rx - 1.4, ry + 0.4, "B"), "R701.2", 0.15, "B"))
    # 部品面のコンデンサ用のビア: 抵抗の列の上 (上の列は Y 17.3、東側は 15.5、西側は 11.0)
    junction = {}
    for k in range(1, 19, 2):
        pad = copper.pads[f"R{711 + k}.1"]
        x = (pad.rect[0] + pad.rect[2]) / 2
        base = 17.3 if k <= 11 else 15.5 if k <= 17 else 11.0
        # 横にはずらさない (線は 0.575 mm 間隔で並ぶので、隣の線の通り道に入る)。
        # 0.3 下は、ADC モジュールの裏の大きな GND パッド (Y 17.4〜) と、3 段目の抵抗のパッド (〜16.6) の間に収まる高さ
        spots = [(x, y) for y in (base, base - 0.3, base + 0.5, base - 0.5, base + 1.0, base + 1.5)]
        for vx, vy in spots:
            if copper.via_ok(vx, vy, 0.5, 0.3, pad.net):
                copper.add_via(vx, vy, 0.5, 0.3, pad.net)
                junction[k] = (vx, vy)
                break
    # コネクタを出てすぐの区間は、それぞれ自分の高さのまま 1 mm まっすぐ西へ (外側の列は引き出し線の先から)。
    # 隣の線が斜めに寄ってくると、引き出し線の先の出口がふさがる
    for k in range(18, -1, -1):
        if k == 18:
            start = (59.4, 12.8)
        else:
            pad = copper.pads[f"J901.{connector[k]}"]
            px, py = (pad.rect[0] + pad.rect[2]) / 2, (pad.rect[1] + pad.rect[3]) / 2
            exit_y = py - 0.625 if px > 61.5 else py
            routes.append((f"/SW{k}", f"J901.{connector[k]}", (59.0, exit_y, "B"), 0.15, "B"))
            start = (59.0, exit_y)
        if k in junction:
            routes.append((f"/SW{k}", start, (*junction[k], "B"), 0.15, "B"))
            routes.append((f"/SW{k}", junction[k], f"R{711 + k}.1", 0.15, "B"))
        else:
            routes.append((f"/SW{k}", start, f"R{711 + k}.1", 0.15, "B"))
    for k in range(1, 19, 2):
        if k in junction:
            routes.append((f"/SW{k}", f"C{711 + k}.1", (*junction[k], "F"), 0.15, "F"))
        else:
            routes.append((f"/SW{k}", f"C{711 + k}.1", f"R{711 + k}.1", 0.15, "BF"))
    return routes + late


def header_links(copper, header="J1", reach=4.0):
    """ホストのヘッダのそばに置いた直列抵抗・プルアップから、ヘッダのピンまでの短い線を先に引く。

    ヘッダの手前は内層の線 (I2C、デバッグ UART) が集まり、ビア打ちのあとでは 2〜3 mm の線でも入らないことがある。
    """
    routes = []
    for pin in copper.pads.values():
        if not pin.name.startswith(header + ".") or not pin.net or pin.net.split("/")[-1] in ("GND", "+5V", "+3V3"):
            continue
        px, py = (pin.rect[0] + pin.rect[2]) / 2, (pin.rect[1] + pin.rect[3]) / 2
        for pad in copper.pads.values():
            if pad.net != pin.net or not pad.name.startswith("R") or pad.hole:
                continue
            cx, cy = (pad.rect[0] + pad.rect[2]) / 2, (pad.rect[1] + pad.rect[3]) / 2
            if math.hypot(cx - px, cy - py) > reach:
                continue
            if py > HEIGHT - 2.0 and (pin.rect[2] - pin.rect[0]) < 2.0:
                # 外側の列のピン (Y 54.7): 内側の列のピンの隙間 (ピンの左、X = ピン − 1) を通る経由点を置く
                routes.append((pin.net, pad.name, (px - 1.0, 51.3, "B"), 0.15, "B"))
                routes.append((pin.net, (px - 1.0, 51.3, "B"), pin.name, 0.15, "BI"))
            else:
                routes.append((pin.net, pad.name, pin.name, 0.15, "BIF"))
    return routes


def rtc_routes(copper):
    """RTC (U801、裏面の下側) の I2C と INT をホストのヘッダのピンまで先に引く (基板を縦断する 45 mm。自動配線が
    半分の確率で残す)。IC の足は細かい格子でまっすぐ外へ 1.5 mm 出し、そこから内層を優先して長い線を引く。"""
    ic = copper.pads["U801.1"]
    body = [p for p in copper.pads.values() if p.name.startswith("U801.")]
    cx = sum((p.rect[0] + p.rect[2]) / 2 for p in body) / len(body)
    cy = sum((p.rect[1] + p.rect[3]) / 2 for p in body) / len(body)
    routes = []
    # ヘッダの外側の列のピン (21、23) へは、内側の列のピンの隙間 (X 33、31) を通る経由点を置く (TRUNKS の J3 の線と
    # 隙間を分け合う)。34 番は内側の列なので直接
    for number, host, gap in ((3, "J1.21", 33.0), (4, "J1.23", 31.0), (2, "J1.34", None)):
        pad = copper.pads[f"U801.{number}"]
        px, py = (pad.rect[0] + pad.rect[2]) / 2, (pad.rect[1] + pad.rect[3]) / 2
        # 足の向き (IC の中心から外へ) に 1.5 mm
        dx, dy = px - cx, py - cy
        if abs(dx) > abs(dy):
            out = (px + (1.5 if dx > 0 else -1.5), py)
        else:
            out = (px, py + (1.5 if dy > 0 else -1.5))
        routes.append((pad.net, pad.name, (*out, "B"), 0.15, "B"))
        if gap is None:
            routes.append((pad.net, (*out, "B"), host, 0.15, "IBF"))
        else:
            routes.append((pad.net, (*out, "B"), (gap, 51.3, "I"), 0.15, "IBF"))
            routes.append((pad.net, (gap, 51.3), host, 0.15, "I"))
    # VDD (7 番) はパスコンへ (足が 0.5 mm 間隔で、ビア打ちのあとからでは線が入らないことがある)
    routes.append(("+3V3", "U801.7", "C801.1", 0.15, "B"))
    return routes


TRUNKS = {
    # 太い幹線のあとに引く細い線 (先に引くと、幹線の通り道を横切って塞ぐことがある)
    "after": [
        # 電流制限スイッチの FAULT: 隣の抵抗と、テストパッドへ (自動配線が毎回残す)
        ("Net-(U202-~{FAULT})", "U202.4", "R205.2", 0.15, "BF"),
        ("Net-(U202-~{FAULT})", "R205.2", "TP201.1", 0.15, "BF"),
        ("Net-(U203-~{FAULT})", "U203.4", "R206.2", 0.15, "B"),
        ("Net-(U203-~{FAULT})", "R206.2", "TP202.1", 0.15, "BF"),
        # U202 の ILIM: 抵抗は IC の西 (ILIM の足の側)
        ("Net-(U202-ILIM)", "R203.1", "U202.5", 0.15, "B"),
        # CAN のトランシーバの東の足 (CANH、CANL) から終端のジャンパ (部品面、モジュールの西) へ回り込む線は、
        # 裏面でも内層でも先に引くと自動配線の結果が悪くなった (TXD・RXD のヘッダへの線が残る)。自動配線に任せる
        # (6 回に 5 回、1 本残る)
    ],
    # ビア打ちと短い線のあとに引く線 (IC の足のまわりの短い線やビアの場所を先に取らせる)。
    # CAN のトランシーバの東の足から終端のジャンパへ回り込む線をここで試したが、先に引くと (ここでも) 自動配線の
    # 結果が悪くなった (残りが 5〜7 → 8〜11)。自動配線に任せる
    "late": [],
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
        # アナログ入力: メインコネクタから ADC モジュールへ。コネクタの並びとモジュールのパッドの並びが
        # 合わないので、層を分けて交差を避ける。内側の列の 4 本は内層 2 を通し、パッドの横でビアで上げる
        # (行き先が上のものから引くと、あとの線が外側を回って交差しない)。部品面へ戻るビアはパッドの西側
        # (X 54.9、モジュールの下) に置く: コネクタとの間の通路に置くと、裏面のスイッチ入力の線の出口をふさぐ。外側の列の 4 本は部品面で、
        # 交差する 2 本は内層 2 へ逃がす (裏面は使わない: スイッチ入力の線の通り道)。
        ("/AIN_3P", "J901:/AIN_3P", (54.9, 28.45, "I"), 0.15, "I"),
        ("/AIN_3P", (54.9, 28.45), "U601.12", 0.15, "IF"),
        ("/AIN_2P", "J901:/AIN_2P", (54.9, 24.64, "I"), 0.15, "I"),
        ("/AIN_2P", (54.9, 24.64), "U601.9", 0.15, "IF"),
        ("/AIN_1P", "J901:/AIN_1P", (54.9, 23.36, "I"), 0.15, "I"),
        ("/AIN_1P", (54.9, 23.36), "U601.8", 0.15, "IF"),
        ("/AIN_0P", "J901:/AIN_0P", (54.9, 19.55, "I"), 0.15, "I"),
        ("/AIN_0P", (54.9, 19.55), "U601.5", 0.15, "IF"),
        ("/AIN_5P", "J901:/AIN_5P", "U601.16", 0.15, "F"),
        ("/AIN_4P", "J901:/AIN_4P", "U601.14", 0.15, "F"),
        ("/AIN_7P", "J901:/AIN_7P", "U601.3", 0.15, "F"),
        # AIN_6P の行き先はモジュールの東の列の下端。部品面はスイッチ入力のコンデンサの列で塞がるので、内層 2 で下りる
        ("/AIN_6P", "J901:/AIN_6P", (57.8, 14.5, "I"), 0.15, "IF"),   # 引き出し線の先 (部品面) から内層へ
        ("/AIN_6P", (57.8, 14.5), "U601.1", 0.15, "IF"),
        # スイッチ入力の最後の 1 本 (外側の列の端) は、隣に抜ける隙間が無いのでコネクタの下を回す
        ("/SW18", "J901.50", (59.4, 12.8), 0.15, "B"),
        # 降圧 IC (部品面、QFN) の足と、裏面の小さな部品 (VCC、RT、ブートストラップ、PGOOD、EN、帰還)。
        # 足のすぐ脇でビアを打って降りる短い線。GND のビアより先に場所を取る (自動配線では毎回どれかが残った)
        # BIAS (1 番、+5V) は裏面のコンデンサへ。この線のビアが +5V の幹線 (内層) との接点になる
        ("+5V", "U102.1", "C108.1", 0.2, "FB"),
        ("Net-(U102-VCC)", "U102.2", "C109.1", 0.15, "FB"),
        ("Net-(U102-RT)", "U102.6", "R103.1", 0.15, "FB"),
        ("Net-(U102-RBOOT)", "U102.13", "R104.1", 0.15, "FB"),
        ("Net-(U102-CBOOT)", "U102.14", "C110.1", 0.15, "FB"),
        ("Net-(U102-CBOOT)", "C110.1", "R104.2", 0.15, "B"),
        ("/POWER_IN/BUCK_PGOOD", "U102.5", "R108.2", 0.15, "FB"),
        ("/POWER_IN/BUCK_PGOOD", "R108.2", "TP101.1", 0.15, "B"),
        ("/POWER_IN/BUCK_EN", "U102.7", "R102.1", 0.15, "FB"),
        ("/POWER_IN/BUCK_EN", "R102.1", "R101.2", 0.15, "B"),
        ("/POWER_IN/BUCK_FB", "U102.4", "R105.2", 0.15, "FB"),
        ("/POWER_IN/BUCK_FB", "R105.2", "R107.1", 0.15, "B"),
        ("/POWER_IN/BUCK_FB", "R107.1", "C111.2", 0.15, "B"),
        ("/POWER_IN/BUCK_SW", "C110.2", "U102.10", 0.3, "BF"),
        # 降圧の帰還のフィードフォワード (R106 と C111、裏面の隣どうし)。あとからだと帰還まわりの線に囲まれて入らない
        ("Net-(C111-Pad1)", "R106.2", "C111.1", 0.15, "B"),
        # 逆接保護: 制御 IC の入力 (6 番) を MOSFET のソースへ、次にゲート駆動 (5 番 → ゲート)。12V の幹線が MOSFET の
        # まわりを埋める前に引く。ゲートの線を先に引くと、隣の 6 番の出口を塞ぐ
        ("/POWER_IN/VIN_FUSED", "U101.6", "Q101.3", 0.3, "F"),
        ("Net-(Q101-G)", "U101.5", "Q101.4", 0.15, "FBI"),
        # 制御 IC のコンデンサ (裏面、IC の胴体の裏と東) から足へ。ビアは IC の胴体の下
        ("/POWER_IN/VIN_FUSED", "C102.2", "U101.6", 0.2, "BF"),
        ("/POWER_IN/VIN_FUSED", "U101.3", "C102.2", 0.2, "FB"),
        ("Net-(U101-VCAP)", "C102.1", "U101.1", 0.15, "BF"),
        ("/POWER_IN/VIN_FUSED", "C101.1", "U101.6", 0.2, "BF"),
        # 外部向け電源 (5V_SENS、3V3_EXT): コネクタのピンから電流制限スイッチへ (自動配線が毎回残す)
        # 3V3_EXT は U203 の西の足 (6 番) から北へ出て (南へ回ると隣の ILIM の足の前を塞ぐ)、内層でコネクタへ
        ("/+3V3_EXT", "U203.6", (55.0, 40.4, "B"), 0.3, "B"),
        ("/+3V3_EXT", (55.0, 40.4, "B"), "J901:/+3V3_EXT", 0.3, "IB"),
        ("/+3V3_EXT", "U203.6", "C208.1", 0.3, "B"),
        # 内層で引く (部品面は 5V の幹線の通り道、裏面のコネクタ脇は U203 の GND のビアとコネクタの引き出し線の
        # 通り道)。U202 の出力の足の東まで内層で来てから、ビアで裏面へ
        ("/+5V_SENS", "J901:/+5V_SENS", (52.6, 42.65, "I"), 0.3, "I"),
        ("/+5V_SENS", (52.6, 42.65), "U202.6", 0.3, "IB"),
        ("/+5V_SENS", "U202.6", "C206.1", 0.3, "B"),               # 出力のコンデンサ (自動配線が残すことがある)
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
        # デバッグ UART のヘッダ J3 (中央) からホストのヘッダへ、内層でまっすぐ。基板の中央を縦断する 4 本で、
        # 自動配線が 1〜2 本残す (12V まわりの部品と幹線を越える所が混む)
        # ヘッダの外側の列のピンへは、内側の列のピンの隙間 (X が奇数の所、幅 0.6 mm) を 1 本ずつ割り当てて入る
        # (奇数ピン n は X = n + 17。隣のピンと隙間を取り合うと、どちらかが残る)
        ("/LNX_TXD", "J3.2", (43.0, 51.3, "I"), 0.15, "IB"), ("/LNX_TXD", (43.0, 51.3), "J1.11", 0.15, "I"),
        ("/LNX_RXD", "J3.3", (45.0, 51.3, "I"), 0.15, "IB"), ("/LNX_RXD", (45.0, 51.3), "J1.9", 0.15, "I"),
        # M7 の TX はヘッダへ直接ではなく、はんだジャンパ JP1 (LVDS 液晶への備え、ZED の脇) を経由する
        ("/M7_TXD", "J3.5", "JP1.1", 0.15, "IBF"),
        ("/J2_UART4_TXD", "JP1.2", (35.0, 51.3, "I"), 0.15, "IF"),
        ("/J2_UART4_TXD", (35.0, 51.3), "J1.19", 0.15, "I"),
        ("/M7_RXD", "J3.6", (37.0, 51.3, "I"), 0.15, "IB"), ("/M7_RXD", (37.0, 51.3), "J1.17", 0.15, "I"),
        # 余りピン 3 本 (メインコネクタ 5・6・30 番 → ヘッダ) を内層で先に引く案は、UART2 の通り道を塞いで
        # かえって悪かった。自動配線に任せる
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
# 自動配線の 1 回目のあいだ配線を禁止する領域 (スイッチ入力の一帯)。あとでスクリプトが引く。
SWITCH_AREA = [((41.5, 0.4), (60.3, 20.0), "B"), ((54.0, 20.0), (60.3, 27.5), "B"), ((42.0, 0.4), (58.5, 13.5), "F")]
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


def strip_zones(path, pattern):
    """基板ファイルから、名前が pattern に合うベタ・領域だけを消す。"""
    text = path.read_text()
    out, pos = [], 0
    while True:
        start = text.find("\n\t(zone", pos)
        if start < 0:
            break
        end = block_end(text, start + 2)
        out.append(text[pos:start] if re.search(r'\(name "' + pattern, text[start:end]) else text[pos:end])
        pos = end
    out.append(text[pos:])
    path.write_text("".join(out))


def strip_pours(path):
    """空きを埋めるベタ (名前に pour が付くもの) だけを消す。配線と GND の内層ベタは残す。"""
    strip_zones(path, r'[^"]* pour ')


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
    zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)    # どこにもつながらない飛び地は塗らない
    outline = zone.Outline()
    outline.NewOutline()
    for u, v in points:
        p = xy(u, v)
        outline.Append(p.x, p.y)
    board.Add(zone)
    return zone


def add_keepout(board, points, name, fills=False, layers=None):
    """配線とビアを通さない領域 (既定は全層)。自動配線に、穴のまわりを避けさせるために使う。fills でベタも禁止。"""
    zone = pcbnew.ZONE(board)
    zone.SetIsRuleArea(True)
    if layers is None:
        zone.SetLayerSet(pcbnew.LSET.AllCuMask(board.GetCopperLayerCount()))
    else:
        lset = pcbnew.LSET()
        for layer in layers:
            lset.addLayer(layer)
        zone.SetLayerSet(lset)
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
    c = round(FINE * 1000)
    dsn.write_text(dsn.read_text().replace(f"(clearance {c})", f"(clearance {c + 10})"))
    disable_analytics()
    done = subprocess.run([str(FREEROUTING), "-de", str(dsn), "-do", str(ses), "--gui.enabled=false",
                           f"--router.autorouter.max_passes={passes}",
                           f"--router.optimizer.max_passes={EXPERIMENT['optimizer']}",
                           # ピンの手前で線を細くする機能は、最小線幅を割るので切る
                           "--router.automatic_neckdown=false", *EXPERIMENT["router_args"]],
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


def report(target, show=12, quiet=False):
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
    if not quiet:
        print(f"{target}: DRC violations {sum(kinds.values())} {dict(kinds)}, schematic parity {dict(parity)}, "
              f"unconnected {sum(open_nets.values())} in {len(open_nets)} nets")
        for net, n in open_nets.most_common(show):
            print(f"    {n:3d}  {net}")
    return sum(kinds.values()), sum(open_nets.values())


def escape_outer_row(copper, ref, pins, offset, width=0.1, beyond=0.45):
    """2 列コネクタの外側の列の各ピンから、内側の列のピンのあいだを抜ける細い線を引く。

    外側のピンから斜めに半ピッチずれ、内側の列の隣り合うピンの真ん中を通って、その少し先で終わる。
    続きは自動配線か、固定配線の表が引く。アナログ入力は部品面 (ADC モジュール側)、ほかは裏面に出す。
    {パッド名: (線の終点 x, y, [層])} を返す。
    間隔は規則ぎりぎりで copper の判定 (パッドを四角とみなす) には通らないので、確認は DRC に任せる。
    """
    ends = {}
    for n in pins:
        pad, inner = copper.pads[f"{ref}.{n}"], copper.pads[f"{ref}.{n + offset}"]
        if not pad.net or pad.net in FANOUT or pad.net.startswith("unconnected"):
            continue
        centre = lambda p: ((p.rect[0] + p.rect[2]) / 2, (p.rect[1] + p.rect[3]) / 2)
        (px, py), (qx, qy) = centre(pad), centre(inner)
        if n + 1 not in pins:
            continue                         # 列の端のピンは隣に抜ける隙間が無い (固定配線の表で個別に引く)
        step = n + 1                         # ピン番号の大きい側へずれると、線の並びがピンの並びと同じ順になる
        nx, ny = centre(copper.pads[f"{ref}.{step}"])
        gap = math.hypot(qx - px, qy - py)
        ux, uy = (qx - px) / gap, (qy - py) / gap
        mid = (px + (qx - px) / 2 + (nx - px) / 2, py + (qy - py) / 2 + (ny - py) / 2)
        reach = gap / 2 + (inner.rect[2] - inner.rect[0]) / 2 + beyond
        end = (mid[0] + ux * reach, mid[1] + uy * reach)
        layer = pcbnew.F_Cu if pad.net.startswith("/AIN") else pcbnew.B_Cu
        copper.add_track((px, py), mid, width, layer, pad.net)
        copper.add_track(mid, end, width, layer, pad.net)
        ends[pad.name] = (end[0], end[1], [layer])
    return ends


def make_copper(target, board):
    """基板の銅箔の一覧を作る (絶縁領域とネットごとの間隔つき)。"""
    copper = Copper(board, FRAME, HOLES, net_clearance=WIDE_CLEARANCE, clearance=FINE)
    for _, points, pads in ISOLATION[target]:
        copper.keepouts.append((min(u for u, _ in points), min(v for _, v in points),
                                max(u for u, _ in points), max(v for _, v in points)))
        for pad in pads:
            copper.net_clearance[copper.pads[pad].net] = 0.6
    return copper


def open_connections(target, copper):
    """DRC の結果 (out/<target>-drc.json) から、つながっていない組を [(ネット, 端 A, 端 B)] で返す。

    端はパッド名か (x, y, [層])。ベタどうしの組 (ベタの飛び地) は経路探索では直せないので除く。
    """
    result = json.loads((ROOT / "out" / f"{target}-drc.json").read_text())
    both = [pcbnew.F_Cu, pcbnew.B_Cu]

    def end(item, net):
        text = item["description"]
        m = re.search(r"[Pp]ad (\S+) \[.*?\] of (\S+)", text)
        if m and f"{m.group(2)}.{m.group(1)}" in copper.pads:
            return f"{m.group(2)}.{m.group(1)}"
        x, y = FRAME.board_xy(pcbnew.VECTOR2I(pcbnew.FromMM(item["pos"]["x"]), pcbnew.FromMM(item["pos"]["y"])))
        layers = [layer for layer in SIGNAL_LAYERS if f"on {board_layer_name(layer)}" in text] or both
        if text.startswith("Track"):
            # DRC が示すのは線の始点。ぶら下がった線なら、ほかにつながっていない側の端から続ける
            x, y = dangling_end(copper, net, x, y, layers)
        return (x, y, layers)

    found = []
    for item in result.get("unconnected_items", []):
        m = re.search(r"\[(.+?)\]", item["items"][0]["description"])
        if m and len(item["items"]) >= 2 and not all(i["description"].startswith("Zone") for i in item["items"]):
            found.append((m.group(1), end(item["items"][0], m.group(1)), end(item["items"][1], m.group(1))))
    return found


def board_layer_name(layer):
    return {pcbnew.F_Cu: "F.Cu", pcbnew.B_Cu: "B.Cu", pcbnew.In2_Cu: "In2.Cu", pcbnew.In3_Cu: "In3.Cu"}[layer]


def dangling_end(copper, net, x, y, layers):
    """(x, y) を端に持つ net の線のうち、反対側の端がほかの銅箔に触れていないものがあれば、その端を返す。

    DRC は未接続の線を始点の座標で示すが、続きを引くべきなのは何にも触れていない側の端。
    """
    def touching(px, py, layer, me):
        for item in copper._near((px, py, px, py), 0.05):
            if item is me or item.net != net:
                continue
            if item.kind == "pad" and layer in item.layers and rect_point(item.rect, px, py) <= 0.01:
                return True
            if item.kind == "via" and math.hypot(item.x - px, item.y - py) <= item.r:
                return True
            if item.kind == "track" and item.layer == layer and (
                    math.hypot(item.a[0] - px, item.a[1] - py) <= 0.01 or math.hypot(item.b[0] - px, item.b[1] - py) <= 0.01):
                return True
        return False

    for item in copper._near((x, y, x, y), 0.05):
        if item.kind != "track" or item.net != net or item.layer not in layers:
            continue
        for here, there in ((item.a, item.b), (item.b, item.a)):
            if math.hypot(here[0] - x, here[1] - y) <= 0.01 and not touching(there[0], there[1], item.layer, item):
                return there
    return x, y


SIGNAL_LAYERS = [pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.In2_Cu] + ([pcbnew.In3_Cu] if SIX else [])


def connect(copper, net, a, b, widths, **options):
    """a と b を、どちらかの向きで経路探索してつなぐ。"""
    return any(copper.route(net, s, g, widths.get(net, 0.15), SIGNAL_LAYERS, via=(0.5, 0.3), margin=8.0,
                            other_layer=1.0, locked=False, limit=1500000, turn=0.0, **options)
               for s, g in ((a, b), (b, a)))


def finish_leftovers(target, board, widths):
    """自動配線が残した接続を、1 本ずつ経路探索でつなぐ。つないだ本数を返す。"""
    copper = make_copper(target, board)
    return sum(connect(copper, net, a, b, widths) for net, a, b in open_connections(target, copper))


def strip_items(path, items):
    """基板ファイルから、items (copper の Track / Via) に当たる配線・ビアを消す。消した数を返す。"""
    def key(x, y):
        return round(ORIGIN_X + x, 3), round(ORIGIN_Y + HEIGHT - y, 3)

    wanted = set()
    for item in items:
        if item.kind == "via":
            wanted.add(("via", key(item.x, item.y)))
        else:
            wanted.add(("segment", key(*item.a), key(*item.b)))
            wanted.add(("segment", key(*item.b), key(*item.a)))
    text = path.read_text()
    out, pos, dropped = [], 0, 0
    pattern = re.compile(r"\n\t\((segment|via)\b")
    while True:
        m = pattern.search(text, pos)
        if not m:
            break
        end = block_end(text, m.start() + 2)
        block = text[m.start():end]
        if m.group(1) == "via":
            at = re.search(r"\(at ([-\d.]+) ([-\d.]+)\)", block)
            found = ("via", (round(float(at.group(1)), 3), round(float(at.group(2)), 3))) in wanted
        else:
            s = re.search(r"\(start ([-\d.]+) ([-\d.]+)\)", block)
            e = re.search(r"\(end ([-\d.]+) ([-\d.]+)\)", block)
            found = ("segment", (round(float(s.group(1)), 3), round(float(s.group(2)), 3)),
                     (round(float(e.group(1)), 3), round(float(e.group(2)), 3))) in wanted
        if found and "(locked yes)" not in block:
            dropped += 1
            out.append(text[pos:m.start()])
        else:
            out.append(text[pos:end])
        pos = end
    out.append(text[pos:])
    path.write_text("".join(out))
    return dropped


def refill_and_count(target, path, board):
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(str(path))
    return report(target, quiet=True)[1]


def rip_up_finish(target, path, unconnected, max_victims=int(os.environ.get("HAT_RIPUP", "80"))):
    """まだ残っている接続を、邪魔な配線をどけて引き直す。残りの数を返す。

    残った接続ごとに、自動配線が引いた線 (固定していない線) をまたいでよいことにして経路を探し、
    またいだ配線・ビアだけを外す。残った接続を引いてから、外したネットの切れ目を引き直す。
    全体の未接続が減ったときだけ採用し、減らなければ元に戻す。
    """
    tried = set()
    while True:
        board = pcbnew.LoadBoard(str(path))
        copper = make_copper(target, board)
        widths = net_widths(board)
        todo = [c for c in open_connections(target, copper) if (c[0], str(c[1]), str(c[2])) not in tried]
        if not todo:
            return unconnected
        net, a, b = todo[0]
        tried.add((net, str(a), str(b)))
        victims = None
        for s, g in ((a, b), (b, a)):
            victims = copper.route(net, s, g, widths.get(net, 0.15), SIGNAL_LAYERS, via=(0.5, 0.3), margin=8.0,
                                   other_layer=1.0, limit=3000000, probe=True)
            if victims is not None:
                break
        nets = {item.net for item in victims} if victims else set()
        if not victims or len(victims) > max_victims or net in nets:
            print(f"    {net}: {'no path even across other traces' if victims is None else sorted(nets)} - skipped")
            continue
        backup = path.read_text()
        drc_backup = (ROOT / "out" / f"{target}-drc.json").read_text()
        strip_items(path, victims)
        board = pcbnew.LoadBoard(str(path))
        copper = make_copper(target, board)
        ok = connect(copper, net, a, b, widths)
        count = refill_and_count(target, path, board)
        protected = {net}
        for _ in range(4):                    # 外したネットの切れ目を引き直す。塞がっていれば、もう 1 段だけどける
            if not ok:
                break
            board = pcbnew.LoadBoard(str(path))
            copper = make_copper(target, board)
            again = [c for c in open_connections(target, copper) if c[0] in nets]
            if not again:
                break
            progress = 0
            for gap_net, ga, gb in again:
                if connect(copper, gap_net, ga, gb, widths):
                    progress += 1
                    continue
                more = None
                for s, g in ((ga, gb), (gb, ga)):
                    more = copper.route(gap_net, s, g, widths.get(gap_net, 0.15), SIGNAL_LAYERS, via=(0.5, 0.3),
                                        margin=5.0, other_layer=1.0, limit=200000, probe=True)
                    if more is not None:
                        break
                if more and len(more) <= 6 and not ({item.net for item in more} & protected):
                    strip_items(path, more)
                    nets |= {item.net for item in more}
                    protected.add(gap_net)
                    board = pcbnew.LoadBoard(str(path))
                    copper = make_copper(target, board)
                    progress += connect(copper, gap_net, ga, gb, widths)
            count = refill_and_count(target, path, board)
            if not progress:
                break
        if ok and count < unconnected:
            print(f"{target}: moved {sorted(nets)} to connect {net}: unconnected {unconnected} -> {count}")
            unconnected = count
            tried.clear()
        else:
            print(f"    {net}: moving {sorted(nets)} did not help ({'connected' if ok else 'still blocked'}, "
                  f"unconnected {count}) - undone")
            path.write_text(backup)
            (ROOT / "out" / f"{target}-drc.json").write_text(drc_backup)


def net_lengths(board):
    """ネットごとの配線の長さの合計 [mm] (ビアは含めない)。"""
    lengths = collections.Counter()
    for track in board.GetTracks():
        if track.GetClass() != "PCB_VIA":
            lengths[track.GetNetname()] += pcbnew.ToMM(track.GetLength())
    return lengths


def detours(board, copper, ratio=1.6, excess=4.0):
    """遠回りしているネット: [(余分な長さ, ネット, 配線の長さ, 最短の長さ)] を余分の大きい順に。

    最短の長さは、パッドの中心を最小全域木でつないだ長さ。それの ratio 倍より長く、差が excess mm より
    大きいネットを挙げる。GND と電源 (ビアで内層につなぐネット) は対象にしない。
    """
    rows = []
    for net, length in net_lengths(board).items():
        if not net or net in FANOUT or net.startswith("unconnected"):
            continue
        pads = [((p.rect[0] + p.rect[2]) / 2, (p.rect[1] + p.rect[3]) / 2) for p in copper.pads.values()
                if p.net == net]
        if len(pads) < 2:
            continue
        shortest = sum(d for d, _, _ in copper._tree(pads))
        if length > ratio * shortest and length - shortest > excess:
            rows.append((length - shortest, net, length, shortest))
    return sorted(rows, reverse=True)


def tighten(target, path, limit=30):
    """遠回りしているネットを 1 本ずつ、固定していない配線を外して経路探索で引き直す。

    短くなり、未接続と DRC 違反が増えなければ採用し、そうでなければ元に戻す。引き直した本数を返す。
    """
    board = pcbnew.LoadBoard(str(path))
    copper = make_copper(target, board)
    rows = detours(board, copper)
    violations, unconnected = report(target, quiet=True)
    print(f"{target}: {len(rows)} nets with detours (unconnected {unconnected}, DRC violations {violations})")
    done = 0
    for excess, net, length, shortest in rows[:limit]:
        backup = path.read_text()
        drc_backup = (ROOT / "out" / f"{target}-drc.json").read_text()
        board = pcbnew.LoadBoard(str(path))
        copper = make_copper(target, board)
        items = [item for item in {id(i): i for items in copper.grid.values() for i in items}.values()
                 if item.kind != "pad" and item.net == net and not item.locked]
        if not items:
            continue
        strip_items(path, items)
        board = pcbnew.LoadBoard(str(path))
        refill_and_count(target, path, board)
        copper = make_copper(target, board)
        widths = net_widths(board)
        pairs = [c for c in open_connections(target, copper) if c[0] == net]
        ok = all(connect(copper, net, a, b, widths) for _, a, b in pairs)
        count = refill_and_count(target, path, board)
        new_violations = report(target, quiet=True)[0]
        new_length = net_lengths(board)[net]
        if ok and count <= unconnected and new_violations <= violations and new_length < length - 1.0:
            print(f"{target}: {net}: {length:.1f} -> {new_length:.1f} mm (shortest {shortest:.1f})")
            unconnected, violations, done = count, new_violations, done + 1
        else:
            print(f"    {net}: {length:.1f} -> {new_length:.1f} mm, unconnected {count}, violations {new_violations}"
                  f"{'' if ok else ', not all connected'} - undone")
            path.write_text(backup)
            (ROOT / "out" / f"{target}-drc.json").write_text(drc_backup)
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


def stitch(board, target, pitch=2.5):
    """空いた所に GND のビアを格子状に打つ。表裏の GND ベタの飛び地を内層の GND につなぎ、戻り電流の道を増やす。"""
    copper = make_copper(target, board)
    count, u = 0, 1.5
    while u < WIDTH - 1.0:
        v = 1.5
        while v < HEIGHT - 1.0:
            if copper.via_ok(u, v, 0.5, 0.3, "GND") and all(
                    copper.via_ok(u + du, v + dv, 0.5, 0.3, "GND") for du, dv in ((0.25, 0), (-0.25, 0), (0, 0.25), (0, -0.25))):
                copper.add_via(u, v, 0.5, 0.3, "GND", locked=False)
                count += 1
            v += pitch
        u += pitch
    return count


def connect_islands(board, target, step=0.2):
    """表裏の GND ベタのうち、内層の GND につながるビア・挿入部品の足を含まない島に、ビアを 1 つ打つ。

    島はパッドにはつながっている (孤立した島は塗るときに消えている) ので、未接続として残る。打てた数を返す。
    """
    copper = make_copper(target, board)
    # ビアはベタに溶け込む (中心がベタの中)。挿入部品の足はサーマルで、スポークが足の縁まで届く
    anchors = [(v.x, v.y, 0.01) for v in copper.vias if v.net == "GND"]
    anchors += [((p.rect[0] + p.rect[2]) / 2, (p.rect[1] + p.rect[3]) / 2,
                 min(p.rect[2] - p.rect[0], p.rect[3] - p.rect[1]) / 2 + 0.01)
                for p in copper.pads.values() if p.net == "GND" and p.hole]
    count = 0
    for zone in board.Zones():
        if zone.GetNetname() != "GND" or zone.GetLayer() not in (pcbnew.F_Cu, pcbnew.B_Cu):
            continue
        polys = zone.GetFilledPolysList(zone.GetLayer())
        for i in range(polys.OutlineCount()):
            outline = polys.Outline(i)
            holes = [polys.Hole(i, j) for j in range(polys.HoleCount(i))]

            def inside(u, v):
                point = xy(u, v)
                return outline.PointInside(point) and not any(h.PointInside(point) for h in holes)

            if any(inside(u, v) or outline.Distance(xy(u, v)) <= pcbnew.FromMM(reach) for u, v, reach in anchors):
                continue
            box = outline.BBox()
            (u0, v1), (u1, v0) = FRAME.board_xy(box.GetOrigin()), FRAME.board_xy(box.GetEnd())
            placed = False
            u = u0
            while u <= u1 and not placed:
                v = v0
                while v <= v1 and not placed:
                    if inside(u, v) and copper.via_ok(u, v, 0.5, 0.3, "GND"):
                        copper.add_via(u, v, 0.5, 0.3, "GND", locked=False)
                        placed, count = True, count + 1
                    v += step
                u += step
            if not placed:
                # ビアが入らない (IC の足の裏の小さな島など)。島の中の GND のパッドから、近くのビアか挿入部品の足まで
                # 同じ層で線を引く
                layer = zone.GetLayer()
                inside_pads = [p for p in copper.pads.values() if p.net == "GND" and not p.hole and layer in p.layers
                               and inside((p.rect[0] + p.rect[2]) / 2, (p.rect[1] + p.rect[3]) / 2)]
                for pad in inside_pads:
                    cx, cy = (pad.rect[0] + pad.rect[2]) / 2, (pad.rect[1] + pad.rect[3]) / 2
                    goals = sorted(((math.hypot(u - cx, v - cy), (u, v, [layer])) for u, v, _ in anchors
                                    if not inside(u, v)), key=lambda g: g[0])[:8]
                    if any(copper.route("GND", pad.name, goal, width, [layer], margin=4.0, limit=150000, locked=False)
                           for width in (0.3, 0.15) for d, goal in goals if d <= 8.0):
                        placed, count = True, count + 1
                        break
            if not placed:
                print(f"{target}: GND island at ({u0:.1f},{v0:.1f})-({u1:.1f},{v1:.1f}) on "
                      f"{board.GetLayerName(zone.GetLayer())}: no room for a via or a track")
    return count


def add_pours(board, target):
    """空いた所を埋めるベタを足して塗る。自動配線のあとに足す (先に足すと配線の邪魔になる)。"""
    print(f"{target}: stitching vias {stitch(board, target)}")
    for layer, net in POURS:
        add_zone(board, net, layer, board_rect(), f"{net} pour {board.GetLayerName(layer)}")
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    islands = connect_islands(board, target)
    if islands:
        print(f"{target}: vias into GND pour islands {islands}")
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())


def print_passes(log):
    for line in log.splitlines():
        m = re.search(r"pass #(\d+).*?completed in ([\d.]+) seconds.*?\((\d+) unrouted", line)
        if m:
            print(f"    pass {m.group(1)}: {m.group(3)} unrouted, {float(m.group(2)):.0f} s")


def strip_region(path, box):
    """box (u0, v0, u1, v1) の中に端のある、固定していない配線とビアを消す。"""
    text = path.read_text()
    x0, x1 = ORIGIN_X + box[0], ORIGIN_X + box[2]
    y0, y1 = ORIGIN_Y + HEIGHT - box[3], ORIGIN_Y + HEIGHT - box[1]
    inside = lambda x, y: x0 <= x <= x1 and y0 <= y <= y1
    out, pos, dropped = [], 0, 0
    pattern = re.compile(r"\n\t\((segment|via)\b")
    while True:
        m = pattern.search(text, pos)
        if not m:
            break
        end = block_end(text, m.start() + 2)
        block = text[m.start():end]
        points = [(float(a), float(b)) for a, b in re.findall(r"\((?:at|start|end) ([-\d.]+) ([-\d.]+)\)", block)]
        if "(locked yes)" not in block and any(inside(*p) for p in points):
            dropped += 1
            out.append(text[pos:m.start()])
        else:
            out.append(text[pos:end])
        pos = end
    out.append(text[pos:])
    path.write_text("".join(out))
    return dropped


def route_more(target, path, passes):
    """今の配線を出発点にして、自動配線をもう一度かける (固定した線はそのまま、自動配線の線は引き直しを許す)。
    HAT_CLEAR="u0,v0,u1,v1" を与えると、先にその範囲の自動配線の線を消す (混んだ所を引き直させる)。"""
    strip_pours(path)
    if os.environ.get("HAT_CLEAR"):
        box = [float(v) for v in os.environ["HAT_CLEAR"].split(",")]
        print(f"{target}: cleared {strip_region(path, box)} unlocked items in {box}")
    board = pcbnew.LoadBoard(str(path))
    print_passes(autoroute(board, path, passes))
    add_pours(board, target)
    board.Save(str(path))


def lay_out(target, path):
    """配線・ビア・ベタを作り直す。"""
    strip_copper(path)
    board = pcbnew.LoadBoard(str(path))
    # 内層 1 は GND のベタ。電源層として書き出し、自動配線に信号を通させない。
    board.SetLayerType(pcbnew.In2_Cu, pcbnew.LT_SIGNAL)
    if SIX:
        board.SetLayerType(pcbnew.In3_Cu, pcbnew.LT_SIGNAL)
    for layer, net in PLANES.items():
        board.SetLayerType(layer, pcbnew.LT_POWER)
        add_zone(board, net, layer, board_rect(), f"{net} plane")
    hole_keepouts(board)
    copper = Copper(board, FRAME, HOLES, net_clearance=WIDE_CLEARANCE, clearance=FINE)
    for name, points, pads in ISOLATION[target]:
        add_keepout(board, points, name, fills=True)
        copper.keepouts.append((min(u for u, _ in points), min(v for _, v in points),
                                max(u for u, _ in points), max(v for _, v in points)))
        for pad in pads:
            copper.net_clearance[copper.pads[pad].net] = 0.6
    escaped = {}
    for ref, pins, offset in ESCAPES:
        escaped.update(escape_outer_row(copper, ref, pins, offset))
    print(f"{target}: connector escapes {len(escaped)}")
    # ADC モジュールの西の列と裏の大きな GND パッドのビアは、固定配線より先に打つ。西の列の脇 (X 36.5〜37.6) は
    # 長い線 (SPI のホスト側、INT、デバッグ UART) の通り道になりやすく、あとからではビアが入らない
    # (裏の大きな GND パッド 33〜36 は含めない。そのビアがスイッチ入力の線の通り道に入る)
    module_pads = {f"U601.{n}" for n in range(17, 33) if f"U601.{n}" in copper.pads}
    before = len(copper.vias)
    early = copper.fanout(FANOUT, more=MORE_VIAS, only=module_pads)
    print(f"{target}: module fanout {len(copper.vias) - before} vias, could not connect {early}")

    def point(where):
        if isinstance(where, str) and ":" in where:
            # "J901:/AIN_3P" の形は、その部品のうちそのネットのパッド (ピン配置を変えても表を直さずに済む)
            ref, net = where.split(":", 1)
            where = next(p.name for p in copper.pads.values() if p.name.startswith(ref + ".") and p.net == net)
        if isinstance(where, str):
            return escaped.get(where, where)             # 引き出し線のあるピンは、その先端から続ける
        return (where[0], where[1], [LAYER[c] for c in where[2]]) if len(where) == 3 else where

    # 太い線のビアは 0.9/0.5 mm、細い線は 0.5/0.3 mm。6 つ目の要素が False の線は固定しない (自動配線が引き直せる)
    # RTC の線 (基板を縦断) は、デバッグ UART の線 (同じ通り道を使う) より先に
    trunks = TRUNKS["common"] + (rtc_routes(copper) if "U801.1" in copper.pads else []) + TRUNKS[target] \
        + TRUNKS["after"] + switch_routes(copper) + header_links(copper)
    stuck = [(entry[0], entry[1], entry[2]) for entry in trunks
             if not copper.route(entry[0], point(entry[1]), point(entry[2]), entry[3], [LAYER[c] for c in entry[4]],
                                 via=(0.9, 0.5) if entry[3] >= 0.8 else (0.5, 0.3),
                                 locked=entry[5] if len(entry) > 5 else True)]
    print(f"{target}: fixed routes {len(trunks) - len(stuck)}, failed {stuck}")
    routed = copper.routed_nets()

    def short_links(min_length, max_length):
        done = copper.short_links(net_widths(board), FANOUT, min_length=min_length, max_length=max_length,
                                  locked=EXPERIMENT["short_locked"], done=routed)
        print(f"{target}: short links {min_length}-{max_length} mm (done, failed) {done}")

    # IC の足と、すぐ近くの部品をつなぐ短い線を先に引く (行き先が決まっていて逃げ場が少ない)。
    # ごく短いもの (隣り合う部品どうし) は GND のビアより先に引く。あとだと、GND の線がその隙間を通ることがある
    short_links(0.0, EXPERIMENT["short_tiny"] if not EXPERIMENT["short_first"] else EXPERIMENT["short_max"])
    # GND と電源のパッドの横にビアを打つ。電源の枝は内層 2 に幹線を引く (信号より先に場所を取る)
    before = len(copper.vias)
    failed = copper.fanout(FANOUT, more=MORE_VIAS, skip=module_pads)
    print(f"{target}: plane fanout {len(copper.vias) - before} vias, could not connect {failed}")
    for net in TREES:
        print(f"{target}: {net} tree on In2 (done, failed) {copper.power_tree(net, pcbnew.In2_Cu, 0.4)}")
    if not EXPERIMENT["short_first"]:
        short_links(EXPERIMENT["short_tiny"], EXPERIMENT["short_max"])
    stuck = [(entry[0], entry[1], entry[2]) for entry in TRUNKS["late"]
             if not copper.route(entry[0], point(entry[1]), point(entry[2]), entry[3], [LAYER[c] for c in entry[4]],
                                 via=(0.5, 0.3))]
    print(f"{target}: late fixed routes {len(TRUNKS['late']) - len(stuck)}, failed {stuck}")
    if "--no-autoroute" in sys.argv:
        add_pours(board, target)
        board.Save(str(path))
        return
    if EXPERIMENT["fence"]:
        # 1 回目の自動配線ではスイッチ入力の一帯を配線禁止にし、2 回目で残り (IC の SPI など) を引く
        for (u0, v0), (u1, v1), side in SWITCH_AREA:
            add_keepout(board, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], f"temporary {side}", layers=[LAYER[side]])
        print_passes(autoroute(board, path, option("--passes", PASSES)))
        board.Save(str(path))
        strip_zones(path, "temporary ")
        board = pcbnew.LoadBoard(str(path))
        print_passes(autoroute(board, path, option("--second", 12)))
    else:
        print_passes(autoroute(board, path, option("--passes", PASSES)))
    add_pours(board, target)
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
    if "--tighten" in sys.argv:
        print(f"{target}: re-routed {tighten(target, path)} nets to shorten them")
        report(target, show=200)
        return
    if "--more" in sys.argv:
        route_more(target, path, option("--more", PASSES))
    elif "--finish" not in sys.argv:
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
    if unconnected and "--no-autoroute" not in sys.argv:
        unconnected = rip_up_finish(target, path, unconnected)
        # 引き直しで GND ベタの飛び地ができていれば、ビアでつなぐ
        board = pcbnew.LoadBoard(str(path))
        if connect_islands(board, target):
            pcbnew.ZONE_FILLER(board).Fill(board.Zones())
            board.Save(str(path))
        report(target, show=200)
    if "--view" in sys.argv:
        view(target)


if __name__ == "__main__":
    main()
