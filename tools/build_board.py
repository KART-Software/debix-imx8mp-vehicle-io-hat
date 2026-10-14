#!/usr/bin/env python3
"""基板の外形・層構成・設計ルールを設定し、部品を配置する。

    python3 tools/build_board.py debix          # 設定と配置を書き込む
    python3 tools/build_board.py debix --view   # さらに out/debix-board-*.png に図を出す

先に tools/sync_board.py で回路図の部品を基板に取り込んでおくこと。何度実行しても同じ
結果になる (配置はこのファイルの表が正)。配線には触れない。

基板上の座標は「部品面から見て左下が原点、X が右、Y が上」の mm で書く。DEBIX 版では
DEBIX 本体の 3D データの座標 (mech/debix-infinity.json) と同じ向き・同じ原点なので、
DEBIX の部品との位置関係をそのまま読める。KiCad 上では左上が (ORIGIN_X, ORIGIN_Y)。
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pcbnew

import placer
from copper import VIA
from placer import Frame, Occupancy, set_side
from schlib import block_end

ROOT = Path(__file__).resolve().parent.parent
ORIGIN_X, ORIGIN_Y = 100.0, 50.0          # KiCad 上での基板の左上の角 [mm]
WIDTH, HEIGHT = 65.0, 56.0                # 外形。Raspberry Pi の HAT と同じ
CORNER = 3.0                              # 角の丸み
HOLES = [(3.5, 3.5), (3.5, 52.5), (61.5, 3.5), (61.5, 52.5)]     # M2.5、58 x 49 mm

# ホストのヘッダ (J1) の 1・2・39 番ピンの位置。ソケットは裏面に付く。
HEADER = {
    # DEBIX の J2: 2.0 mm ピッチ。1 番は RJ45 側の端で基板の縁の列 (シルクとマニュアル図 20 で確認)
    "debix": {"1": (54.0, 54.7), "2": (54.0, 52.7), "39": (16.0, 54.7)},
    # Raspberry Pi の 40 ピン: 2.54 mm ピッチ、中心は取付穴から 29 mm (X 32.5)、縁から 3.5 mm (Y 52.5)。
    # 1 番は USB と反対側の端で内側の列 (Raspberry Pi の機械図面と HAT の設計ガイド)
    "rpi5": {"1": (8.37, 51.23), "2": (8.37, 53.77), "39": (56.63, 51.23)},
}

# 設計ルール (4 層、標準的な製造条件を想定。製造先を決めたら見直す)
# 穴径の下限 0.2 mm は、TI 推奨ランドの放熱ビア (U201、U701) のため。配線のビアは 0.5/0.25 mm (copper.VIA)。
# 縁との間隔 0.25 mm は、メインコネクタの位置決め穴と隣のピンの間 (0.275 mm) が部品の寸法で決まるため。
# 線幅の下限 0.1 mm は、メインコネクタのピンのあいだを抜ける区間だけで使う (ほかは 0.15 mm 以上)。
# サーマルの足は 1 本でも可とする (挿入部品の GND ピンは内層 1 のベタにつながるので、表裏のベタとは 1 本で足りる)。
FINE = float(os.environ.get("HAT_FINE", "0.15"))   # 信号の線幅と間隔 [mm]
RULES = {"min_clearance": min(0.15, FINE), "min_track_width": 0.1, "min_via_diameter": 0.5,
         "min_through_hole_diameter": 0.2, "min_via_annular_width": 0.1, "min_resolved_spokes": 1,
         "min_copper_edge_clearance": 0.25, "min_hole_clearance": 0.25, "min_hole_to_hole": 0.25}
NET_CLASSES = [
    # 名前、線幅、間隔、ビア径、ビア穴、当てはめるネット名 (ワイルドカード可)
    ("Default", FINE, FINE, *VIA, []),
    # 電源の枝線。0.5 mm ピッチの足にも入れる幅にしておき、電流の大きい区間はベタで補う (route_board.py)
    ("Power", 0.3, 0.15, 0.6, 0.3, ["+12V", "+5V", "+3V3", "*VIN_12V", "*VIN_FUSED", "*BUCK_VIN", "*BUCK_SW",
                                    "*+5V_SENS", "*+3V3_EXT", "*VBUS"]),
    # 50 Ω のマイクロストリップ: 表層と GND 層の間が 0.2 mm (7628 プリプレグ 1 枚、比誘電率 4.4) の場合。
    # 同じ層の GND ベタは 0.5 mm 離す (DRU_RULES。0.2 mm だとコプレーナ寄りになって 45 Ω 程度に下がる)。ネットクラスの
    # 間隔は 0.3 のまま (0.5 にすると ZED の RF_IN の隣の GND パッドとの間隔 0.3 mm が違反になる)
    ("RF", 0.35, 0.3, 0.6, 0.3, ["*/RF"]),
]
# KiCad のカスタム設計ルール (<project>.kicad_dru)。ベタだけに効く間隔はここで決める
DRU_RULES = """(version 1)
(rule rf_pour
  (condition "A.NetClass == 'RF' && B.Type == 'Zone'")
  (constraint clearance (min 0.5mm)))
"""


# 挿入部品のパッド径を標準より小さくするもの: 部品 → 径 [mm]
# メインコネクタは 1.25 mm ピッチの 2 列。標準の 0.95 mm だとピンの隙間が 0.30 mm で、外側の列を
# 引き出す線が通らない。0.84 mm にして、0.1 mm の線を両側 0.15 mm 空けて通す (穴 0.55 mm、残り幅 0.145 mm)。
PAD_DIAMETER = {"J901": 0.84}


FRAME = Frame((ORIGIN_X, ORIGIN_Y), WIDTH, HEIGHT)
xy = FRAME.xy
board_xy = FRAME.board_xy

LAYERS = int(os.environ.get("HAT_LAYERS", "4"))   # 銅箔の層の数 (4 か 6)
ADC_SHIFT = float(os.environ.get("HAT_ADC_SHIFT", "0"))
# 位置を決めて置く部品: 名前 → (u, v, 回転, 面)。名前が "J901.1" の形なら、そのパッドを置く位置。
ANCHORS = {
    "common": {
        "J901.1": (60.9, 45.5, 270, "F"),      # メインコネクタ: 右の縁に縦置き。1 番 (12V) が上
        # ADC モジュール: アナログ側の辺をメインコネクタに向ける。モジュールとコネクタのあいだは、アナログ入力・
        # スイッチ入力・CAN・UART が並んで通る通路なので、HAT_ADC_SHIFT mm だけ西へ寄せて広げられるようにしてある
        "U601": (47.6 - ADC_SHIFT, 24.0, 90, "F"),
        "U501": (15.4, 33.3, 0, "F"),          # ZED: RF_IN が左上
        "J502.1": (2.1, 39.35, 180, "F"),      # SMA: 左の縁。信号パッドを ZED の RF_IN と同じ高さに
        "J501": (14.4, 16.6, 0, "F"),          # GNSS の USB-C (垂直)
        # スイッチ入力 IC は裏面。裏返すと入力ピンの並びがメインコネクタの並びと同じ向きになり、
        # 19 本を交差させずに裏面だけで引ける (部品面に置くと全部が逆順になる)。
        "U701": (49.2, 6.9, 90, "B"),
        "R702": (41.0, 4.5, 90, "B"),           # スイッチ IC の CS のプルアップ。IC の西を回る線の外側
        # 降圧 (GNSS から遠い右側)。入力コンデンサは IC の VIN/PGND の両脇、SW は右のインダクタへ。
        "U102": (45.5, 42.9, 0, "F"),
        "C107": (46.5, 46.05, 0, "F"),          # 100 nF: VIN2-PGND2 の直近
        "C105": (46.5, 48.1, 0, "F"),         # 4.7 µF
        "C106": (46.5, 39.75, 0, "F"),          # 100 nF: VIN1-PGND1 の直近
        "C104": (46.5, 37.7, 0, "F"),         # 4.7 µF
        "L101": (52.6, 42.9, 0, "F"),
        "C112": (55.3, 48.2, 0, "F"),          # 出力 47 µF
        # 裏面の出力コンデンサはインダクタの北の裏 (自動配置だと南の CAN の対の通り道に落ちることがある)
        "C114": (50.6, 46.4, 180, "B"),
        # 降圧 IC の裏の小さな部品は位置を決めておく (固定配線とビアの場所がこの配置を前提にしている。自動配置だと
        # ほかの部品の変更で動き、固定配線が通らなくなる)
        "C109": (43.25, 43.25, 180, "B"), "C111": (43.25, 42.0, 0, "B"), "R102": (45.25, 42.5, 90, "B"),
        "R101": (45.0, 40.0, 90, "B"), "R103": (43.0, 40.5, 180, "B"), "R105": (40.75, 42.25, 0, "B"),
        "R106": (40.5, 40.75, 0, "B"), "R107": (40.75, 43.65, 180, "B"), "R108": (42.75, 38.5, 90, "B"),
        "TP101": (40.75, 38.5, 0, "B"),
        "C113": (55.3, 37.45, 0, "F"),
        # 入力保護 (中央寄り)。12V はメインコネクタから内層で持ってくる。
        "F101": (39.0, 48.2, 180, "F"),
        "D101": (39.0, 43.8, 0, "F"),
        "Q101": (32.6, 48.3, 180, "F"),
        "U101": (32.6, 43.7, 0, "F"),
        # U101 のコンデンサは裏面、足の真裏を避けた所 (真裏だとビアを打てない)。C102 は IC の胴体の真裏で、
        # ビアは胴体の下に打つ。C101 は東の足の列の東
        "C101": (35.4, 44.6, 90, "B"), "C102": (32.6, 43.7, 90, "B"),
        "C103": (31.0, 37.6, 0, "F"),
        # 降圧 IC の BIAS (1 番、北西の角) のコンデンサは裏面、角の少し西。5V 側のパッドを東に向け、足からビア 1 つでつなぐ
        # (固定配線)。部品面は VIN の幹線と入力コンデンサで埋まっている
        "C108": (42.0, 44.8, 180, "B"),
        # ブートストラップ (C110) は裏面、SW の幹線 (部品面、Y 43.0) の真裏の少し北に縦置き。SW 側のパッドを南に向け、
        # 幹線の上のビアから 0.5 mm でつなぐ (自動配置だと C110 の SW 側が囲まれて、SW の線が裏面を 10 mm 回った)。
        # RBOOT の抵抗 (R104) はその西、IC の北東の足の裏。RBOOT 側のパッドを東に (CBOOT の線が R104 の北を回って C110 へ)
        "C110": (47.6, 44.0, 270, "B"), "R104": (46.0, 44.7, 180, "B"),
        "FB101": (38.6, 39.0, 0, "F"),
        # アンテナ給電のインダクタは RF の線のすぐ脇 (SMA と ZED の間)
        "L501": (5.5, 38.2, 90, "F"),
        # 裏面: 小さな IC は、つながる相手の近くに場所を決めておく (受動部品はそのまわりに自動で付く)
        # CAN のスプリット終端の抵抗とコンデンサは部品面、ジャンパの列のすぐ西 (裏面だとジャンパのパッドへのビアが
        # 入らない)。ジャンパ側のパッドを東に。(ジャンパをモジュールの北の縁に並べる案は、ジャンパのコートヤード
        # (3.4 × 2.6 mm) がモジュールと降圧の入力コンデンサの間に収まらず、やめた)
        "R304": (32.6, 29.6, 0, "F"), "C303": (32.6, 31.0, 0, "F"), "R303": (32.6, 32.4, 180, "F"),
        "R404": (32.6, 24.0, 0, "F"), "C403": (32.6, 25.4, 0, "F"), "R403": (32.6, 22.6, 180, "F"),
        # CAN の終端と STB のジャンパは、HAT を載せたまま触れるよう部品面の中央にまとめる
        "JP301": (35.4 - ADC_SHIFT, 32.4, 0, "F"), "JP302": (35.4 - ADC_SHIFT, 29.6, 0, "F"),
        "JP303": (35.4 - ADC_SHIFT, 21.2, 0, "F"), "JP401": (35.4 - ADC_SHIFT, 26.8, 0, "F"),
        "JP402": (35.4 - ADC_SHIFT, 24.0, 0, "F"), "JP403": (35.4 - ADC_SHIFT, 18.4, 0, "F"),
        # ADC の ALARM のテストパッドは裏面、モジュールの西の列の脇 (パッドの真裏だとビアの場所を取り合う)
        "TP601": (35.6, 28.4, 0, "B"),
        # ADC の RST のプルアップは裏面、モジュールの西の列の脇 (パッドの真裏だとビアを打てない)
        "R602": (36.0, 21.8, 0, "B"),
        # CAN の TVS はコネクタのピンの直近 (裏面)。回転 0 で信号パッド (1・2) が西 (トランシーバ側)、GND パッドが東。
        # 対の配線が交差しない向き (route_board.PAIR_EXIT を参照)
        "D301": (56.0, 34.25, 0, "B"), "D401": (56.0, 30.25, 0, "B"),
        "U301": (45.0, 31.6, 0, "B"),          # CAN ch1 トランシーバ (ADC モジュールの裏)
        "U401": (46.0, 28.0, 0, "B"),          # CAN ch2 (スイッチ入力 SW0・SW1 が IC の西へ回る通り道 Y 25〜27 を空ける)
        # 電流制限 IC (センサ用 5V と外部向け 3.3V) はどちらも ILIM・FAULT・出力の足 (4〜6 番) を西に向ける。
        # ILIM (5 番、真ん中の足) は足の向きからしか入れず、東はコネクタのピンと 12V の幹線で、抵抗を置く場所が無い。
        # 電源と GND の足 (1〜3 番) は東で、ビアはコネクタのピンとの隙間に打つ
        "U202": (55.2, 43.6, 180, "B"),
        "U203": (57.2, 38.2, 180, "B"),
        "R204": (53.7, 38.7, 180, "B"),        # U203 の ILIM の抵抗。ILIM 側のパッドを東 (IC 側) に
        # U203 の出力のコンデンサは ILIM の抵抗の西 (自動配置の南西だと、出力の足からの線が ILIM の足の前を塞ぐ)
        "C208": (50.8, 38.7, 180, "B"),
        # ADC の CS のプルアップはヘッダ脇の直列抵抗 R3 の西 (モジュールのパッドの真裏だとビアを打てず、R3 の南だと
        # ヒューズへ上がる 12V の幹線のビアの場所を塞ぐ)
        "R601": (40.6, 49.75, 90, "B"),
        "R203": (52.0, 43.6, 180, "B"),        # U202 の ILIM の抵抗
        "U201": (29.5, 17.5, 0, "B"),          # 3.3V LDO (中央)
        "BT501": (15.0, 28.0, 0, "B"),         # GNSS のバックアップ電池 (ZED の裏)
        "U502": (23.2, 13.0, 0, "B"),          # V_USB 用 LDO
    },
    "debix": {
        # RTC: 電池 (BT801) の裏。ヘッダの上 (低い部品しか置けず、ホストの信号が集まる) は配線が詰まったので離した。
        # I2C と INT は 400 kHz 以下なので、ヘッダまで 40 mm ほど引いても問題ない
        "U801": (33.0, 8.0, 0, "B"),
        "BT801": (27.0, 6.0, 0, "F"),          # RTC の電池
        "J3.1": (30.0, 31.5, 0, "F"),          # デバッグ UART (ZED と ADC モジュールの間)
        "J4.1": (9.0, 47.6, 270, "F"),         # バックライト用の取り出し口 (LVDS 液晶の 2 ピンのプラグが挿さる)
    },
    "rpi5": {
        # 5V のピン (2・4 番) がヘッダの左端にあるので、降圧の出力からヘッダ沿いに太い線を通す。
        # その通路 (Y 47.7〜50) を空けるため、電源まわりを DEBIX 版より 2.3 mm、ADC モジュールまわりを 2 mm 下げる。
        "U102": (45.5, 40.6, 0, "F"), "C107": (46.5, 43.75, 0, "F"), "C105": (46.5, 45.8, 0, "F"),
        "C106": (46.5, 37.45, 0, "F"), "C104": (46.5, 35.4, 0, "F"), "L101": (52.6, 40.6, 0, "F"),
        "C112": (55.3, 45.9, 0, "F"), "C113": (55.3, 35.15, 0, "F"),
        "F101": (39.0, 45.9, 180, "F"), "D101": (39.0, 41.5, 0, "F"), "Q101": (32.6, 46.0, 180, "F"),
        "U101": (32.6, 41.4, 0, "F"), "C103": (31.0, 35.3, 0, "F"), "FB101": (38.6, 36.7, 0, "F"),
        "U202": (55.2, 40.3, 0, "B"), "U203": (55.2, 35.9, 0, "B"),
        "U601": (47.6, 22.0, 90, "F"), "U301": (45.0, 29.0, 0, "B"), "U401": (45.0, 23.0, 0, "B"),
        "JP301": (35.4, 30.4, 0, "F"), "JP302": (35.4, 27.6, 0, "F"), "JP303": (35.4, 19.2, 0, "F"),
        "JP401": (35.4, 24.8, 0, "F"), "JP402": (35.4, 22.0, 0, "F"), "JP403": (35.4, 16.4, 0, "F"),
        # CAN コントローラと発振器は裏面、入力保護回路の裏あたり (SPI1 のピンとトランシーバの間)
        "U1001": (36.0, 44.5, 0, "B"), "U1002": (29.5, 44.5, 0, "B"), "Y1001": (33.0, 39.0, 0, "B"),
        "U1": (21.0, 46.8, 0, "B"),            # ID EEPROM
    },
}
# 自動配置で部品を置かない領域: (u0, v0, u1, v1, 面)。太い配線の通り道を空けておく。
RESERVED = {
    "debix": [(43.0, 48.9, 58.5, 50.7, "B"),   # 12V: メインコネクタからヒューズへ (裏面、Y 49.8 の 1.2 mm)
              (56.6, 44.0, 60.0, 48.9, "B"),   # 12V: コネクタのピンから上の幹線へ上がる所
              (35.4, 46.8, 37.7, 49.6, "B"),   # ヒューズの 2 つの大きなパッドの真裏 (ここに置いた抵抗はビアを打てない)
              (40.3, 46.8, 42.6, 49.6, "B")],
    "rpi5": [(6.0, 47.6, 58.5, 50.1, "F"),     # 5V: 降圧の出力からヘッダの 2・4 番へ
             (42.0, 47.6, 60.0, 50.1, "B")],   # 12V: メインコネクタからヒューズへ
}
# 足が裏面から出る長さ [mm] (はんだの盛り上がりを含む)
PROTRUSION = [("Harwin_Gecko", 2.0), ("USB_C_Receptacle", 1.0), ("PinHeader", 1.2)]
OVERHANG = {"J502"}                            # 基板の縁からはみ出して付く部品
# コートヤードが重なってもよい組: メインコネクタ (裏面はピンが出ているだけ) と、そのピンの脇に置く 15 nF
ALLOWED_OVERLAP = [("J901", "C7"), ("J901", "U203")]
# 自動配置の相手を個別に決める: 部品 → 相手のパッド
AUTO_TARGET = {
    # EN の分圧の上側は、裏面に VIN のパッドがある TVS の隣 (IC の VIN ピンの真裏だと、ビアを打つ場所が無い)
    "R101": "D102.1",
    # PGOOD のテストパッドは裏面、プルアップの隣 (部品面は降圧の太い線と IC で埋まっている)
    "TP101": "R108.2",
    "C115": "L101.2", "D102": "C104.1",
    "C101": "U101.6", "C102": "U101.1",
    # ホスト側の直列抵抗は J1 の、つながるピンのそば
    "R1": "J1", "R2": "J1", "R3": "J1", "R4": "J1",
    # スイッチ IC の INT のプルアップもヘッダのそば (IC のまわりは線で埋まっていて、3.3V のビアを打てない)
    "R701": "J1",
}
AUTO_SIDE = {"TP101": "B"}                     # 自動配置の面を個別に決める: 部品 → "F" / "B"
# 5V 出力の逆流防止ダイオードは部品面、降圧の入力コンデンサの隣 (裏面の IC の裏だと +5V 側のビアを打てない)
AUTO_SIDE["D102"] = "F"
# センサ用 5V の FAULT のプルアップは部品面 (裏面はコネクタの 12V ピンの脇まで押し出され、3.3V のビアを打てない)
AUTO_SIDE["R205"] = "F"
# ADC モジュールの ALARM のテストパッドは裏面 (部品面はモジュールの西にジャンパの列があって、パッドの隣に入らない)
AUTO_SIDE["TP601"] = "B"
# スイッチ入力の 15 nF: 外側の列のピンのぶん (偶数) はコネクタのピンの脇 (裏面、基板の縁側) に置く
# (connector_caps)。内側の列のぶん (奇数) は、ピンの脇に置く場所が無いので部品面に置き、裏面の
# 直列抵抗のコネクタ側のパッドとビアでつなぐ。裏面は線が 0.5 mm 間隔で並ぶので、線の横には置けない。
for _k in range(1, 19, 2):
    AUTO_SIDE[f"C{711 + _k}"] = "F"
    AUTO_TARGET[f"C{711 + _k}"] = f"R{711 + _k}.1"
# スイッチ IC の電源のパスコンも部品面 (裏面は IC のまわりを 19 本の線が囲んでいて、置くと線の通り道を塞ぐ)
AUTO_SIDE["C701"], AUTO_TARGET["C701"] = "F", "U701.37"
AUTO_SIDE["C702"], AUTO_TARGET["C702"] = "F", "U701.19"
EDGE = 0.4                                     # 外形から部品までの最小距離
HOLE_KEEPOUT = 3.2                             # 取付穴の中心から、スタンドオフの頭が来る範囲
# ホスト基板: 部品の高さのデータ (mech/) と、ホストの部品面から HAT の裏面までの距離 [mm]
HOST = {
    "debix": ("debix-infinity.json", 8.35),    # docs/mechanical.md
    # Raspberry Pi: ヘッダの樹脂 (2.5 mm) の上に、高さ 8.5 mm の標準のソケットが載る
    "rpi5": ("rpi5.json", 11.0),
}
BOTTOM_MAX = 4.2                               # 裏面に置ける部品の高さの上限


def place(fp, u, v, rot=0, back=False):
    set_side(fp, back)
    fp.SetOrientationDegrees(rot)
    fp.SetPosition(xy(u, v))


def strip_outline(path):
    """基板ファイルから外形線を消す。

    pcbnew の Python API で図形を Remove すると、そのあと API が型の無いオブジェクトを返す
    ようになる (KiCad 10.0.6) ので、読み込む前にファイルの文字列から取り除く。
    """
    text = path.read_text()
    out, pos = [], 0
    while True:
        start = min((i for i in (text.find("\n\t(gr_line", pos), text.find("\n\t(gr_arc", pos)) if i >= 0),
                    default=-1)
        if start < 0:
            break
        end = block_end(text, start + 2)
        out.append(text[pos:start] if '(layer "Edge.Cuts")' in text[start:end] else text[pos:end])
        pos = end
    out.append(text[pos:])
    path.write_text("".join(out))


def draw_outline(board):
    r, w, h = CORNER, WIDTH, HEIGHT

    def add(shape):
        shape.SetLayer(pcbnew.Edge_Cuts)
        shape.SetWidth(pcbnew.FromMM(0.1))
        board.Add(shape)

    for a, b in (((r, 0), (w - r, 0)), ((w, r), (w, h - r)), ((w - r, h), (r, h)), ((0, h - r), (0, r))):
        seg = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_SEGMENT)
        seg.SetStart(xy(*a))
        seg.SetEnd(xy(*b))
        add(seg)
    k = r * (1 - 0.7071068)                 # 角から円弧の中点までの距離
    for start, mid, end in (((w - r, 0), (w - k, k), (w, r)), ((w, h - r), (w - k, h - k), (w - r, h)),
                            ((r, h), (k, h - k), (0, h - r)), ((0, r), (k, k), (r, 0))):
        arc = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_ARC)
        arc.SetArcGeometry(xy(*start), xy(*mid), xy(*end))
        add(arc)


def place_header(board, target):
    """J1 を裏面に置き、1・2・39 番パッドがホストのピンの真上に来る向きを探す。"""
    fp = board.FindFootprintByReference("J1")
    want = {n: xy(*p) for n, p in HEADER[target].items()}
    set_side(fp, True)
    for rot in (0, 90, 180, 270):
        fp.SetOrientationDegrees(rot)
        pads = {p.GetNumber(): p.GetPosition() for p in fp.Pads()}
        fp.SetPosition(fp.GetPosition() + want["1"] - pads["1"])
        pads = {p.GetNumber(): p.GetPosition() for p in fp.Pads()}
        if all((pads[n] - want[n]).EuclideanNorm() < pcbnew.FromMM(0.01) for n in want):
            return fp
    raise RuntimeError("no orientation of J1 puts pads 1, 2 and 39 on the host pins")


def write_rules(target):
    path = ROOT / target / f"{target}-hat.kicad_pro"
    pro = json.loads(path.read_text())
    pro["board"]["design_settings"]["rules"].update(RULES)
    default = pro["net_settings"]["classes"][0]
    classes, patterns = [], []
    for name, width, clearance, via, drill, nets in NET_CLASSES:
        classes.append({**default, "name": name, "track_width": width, "clearance": clearance,
                        "via_diameter": via, "via_drill": drill,
                        "priority": default["priority"] if name == "Default" else len(classes)})
        patterns += [{"netclass": name, "pattern": net} for net in nets]
    pro["net_settings"]["classes"] = classes
    pro["net_settings"]["netclass_patterns"] = patterns
    path.write_text(json.dumps(pro, indent=2) + "\n")
    path.with_suffix(".kicad_dru").write_text(DRU_RULES)


def switch_comb(board):
    """スイッチ入力 IC (U701) のまわりの 0402 を、ピンから伸ばした線の上に櫛の形で並べる。{部品: (u, v, 回転)} を返す。

    対象は入力の直列抵抗 (R711〜) と、上の列の西端にある内部 LDO のコンデンサ (C703〜C705)。
    ピンは 0.5 mm 間隔なので 3 段にずらして置く (同じ段の部品は 1.5 mm 間隔。線は隣の部品の
    パッドを少し避けて通る。4 段にすると櫛が高くなり、自動配線の結果はかえって悪かった)。
    上の列のピンは真上へ、下の列のピンは IC の東か西を回り込む線の上へ。どの部品もピン側のパッドを下にする。
    INT のプルアップ (R701) は櫛に入れない (3.3V のビアを打つ場所が無い)。ヘッダのそばに自動で置く。
    """
    ic = board.FindFootprintByReference("U701")
    cx, cy = board_xy(ic.GetPosition())
    pins = {pad.GetNetname(): board_xy(pad.GetPosition()) for pad in ic.Pads()
            if "/IN" in pad.GetNetname() or "CAP_" in pad.GetNetname()}
    groups = {"top": [], "east": [], "west": []}
    for fp in board.GetFootprints():
        nets = [p.GetNetname() for p in fp.Pads() if p.GetNetname() in pins]
        if fp.GetReference() in ("C703", "C704", "C705") or (fp.GetReference().startswith("R7") and nets):
            px, py = pins[nets[0]]
            groups["top" if py > cy else "east" if px > cx else "west"].append((px, py, fp, nets[0]))
    # 上の列は線の間隔を 0.5 → 0.575 mm に少し広げる (隣の 0402 のパッドの横を線が通れる最小の間隔)。
    # 内部 LDO のコンデンサ 3 つは足の近く (1 段目か 2 段目) に: CAP_D (C704) を 3 段目に置くと足から 5.6 mm になる。
    # 1 段目の C703 と C704 のあいだ (X 44.3〜45.5) を CAP_Pre (C705) の線が通って 2 段目へ上がる
    spots, rows, spread = [], 2.0, 1.15
    top = sorted(groups["top"], key=lambda g: g[0])
    middle = (top[0][0] + top[-1][0]) / 2
    for i, (px, py, fp, net) in enumerate(top):
        row = {"C703": 0, "C704": 0, "C705": 1}.get(fp.GetReference(), i % 3)
        spots.append((fp, net, middle + (px - middle) * spread, py + 2.05 + rows * row))
    # 下の列の東側: 東端のピンほど IC に近い線。西側: 西のピンほど IC に近い線
    for i, (px, py, fp, net) in enumerate(sorted(groups["east"], key=lambda g: -g[0])):
        spots.append((fp, net, cx + 6.0 + 0.7 * i, cy + 6.4 - rows * (i % 3)))
    for i, (px, py, fp, net) in enumerate(sorted(groups["west"], key=lambda g: g[0])):
        spots.append((fp, net, cx - 5.8 - 0.6 * i, cy + 0.8 - rows * (i % 3)))
    out = {}
    for fp, net, u, v in spots:
        for rot in (90, 270):
            place(fp, u, v, rot, True)
            lower = min(fp.Pads(), key=lambda p: board_xy(p.GetPosition())[1])
            if lower.GetNetname() == net:
                break
        out[fp.GetReference()] = (u, v, rot)
    # IC の東と西を回る線の通り道には、ほかの部品を置かない (裏面)
    reserved = [(cx + 5.4, 0.4, cx + 10.6, 17.0, "B"), (cx - 7.6, 0.4, cx - 5.2, 12.5, "B")]
    return out, reserved


def connector_caps(board):
    """スイッチ入力の 15 nF のうち、メインコネクタの外側の列につながるものを、そのピンの脇 (裏面、基板の縁側) に
    横向きに置く。{部品: (u, v, 回転)} を返す。GND 側のパッドは裏面のベタで GND ピンにつながる。"""
    j = board.FindFootprintByReference("J901")
    pins = {pad.GetNetname(): board_xy(pad.GetPosition()) for pad in j.Pads() if pad.GetNumber().isdigit()}
    out = {}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if not (ref.startswith("C7") and 711 <= int(ref[1:]) <= 729):
            continue
        net = next(p.GetNetname() for p in fp.Pads() if p.GetNetname() in pins)
        px, py = pins[net]
        if px < 61.5:
            continue                          # 内側の列: 部品面に自動で置く
        for rot in (0, 180):
            place(fp, 63.5, py, rot, True)
            west = min(fp.Pads(), key=lambda p: board_xy(p.GetPosition())[0])
            if west.GetNetname() == net:
                break
        out[ref] = (63.5, py, rot)
    return out


def place_pad(board, name, u, v, rot=0, back=False):
    """部品を、指定したパッドが (u, v) に来るように置く。"""
    ref, number = name.rsplit(".", 1)
    fp = board.FindFootprintByReference(ref)
    set_side(fp, back)
    fp.SetOrientationDegrees(rot)
    pad = next(p for p in fp.Pads() if p.GetNumber() == number)
    fp.SetPosition(fp.GetPosition() + xy(u, v) - pad.GetPosition())
    return fp


def place_all(board, target):
    """(置いた部品の集合, 問題の一覧) を返す。"""
    host_file, stack = HOST[target]
    host = json.loads((ROOT / "mech" / host_file).read_text())["parts"]
    occ = Occupancy(FRAME, HOLES, HOLE_KEEPOUT, EDGE, BOTTOM_MAX, host, stack)
    placed = set()
    for i, (u, v) in enumerate(HOLES, start=1):
        place(board.FindFootprintByReference(f"H{i}"), u, v)
        placed.add(f"H{i}")
    place_header(board, target)
    placed.add("J1")
    for name, (u, v, rot, side) in {**ANCHORS["common"], **ANCHORS[target]}.items():
        if "." in name:
            fp = place_pad(board, name, u, v, rot, side == "B")
        else:
            fp = board.FindFootprintByReference(name)
            place(fp, u, v, rot, side == "B")
        placed.add(fp.GetReference())
    comb, comb_reserved = switch_comb(board)
    placed.update(comb)
    placed.update(connector_caps(board))
    # メインコネクタの GND ピンはベタにべったりつなぐ (スイッチ入力のコンデンサの GND がこのベタ経由)
    for pad in board.FindFootprintByReference("J901").Pads():
        if pad.GetNetname() == "GND":
            pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
    for ref, diameter in PAD_DIAMETER.items():
        for pad in board.FindFootprintByReference(ref).Pads():
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                pad.SetSize(pcbnew.VECTOR2I(pcbnew.FromMM(diameter), pcbnew.FromMM(diameter)))
    # フットプリントの放熱ビア (ランド 0.5、穴 0.3 mm) はアニュラリングが 0.1 mm で、標準工程の下限 (0.125 mm) に
    # 届かない。ランドを 0.55 mm に広げる (穴は TI の推奨どおり 0.3 のまま)
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if 0 < pcbnew.ToMM(pad.GetDrillSize().x) <= 0.3 and pcbnew.ToMM(pad.GetSizeX()) <= 0.5:
                pad.SetSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.55), pcbnew.FromMM(0.55)))
    problems, marked = [], []
    anchored = sorted(placed - {"H1", "H2", "H3", "H4"})
    # 表面実装の部品でも、放熱ビアなど穴のあるパッドは反対の面に出る。先に塞いでおく。
    for ref in anchored:
        fp = board.FindFootprintByReference(ref)
        if not placer.footprint_name(fp).startswith(placer.THROUGH):
            for hole in placer.drilled_pads(FRAME, fp):
                occ.mark(hole, not fp.IsFlipped())
                marked.append((f"{ref} (via)", hole, (not fp.IsFlipped(),)))
    for ref in anchored:
        fp = board.FindFootprintByReference(ref)
        u0, v0, u1, v1 = FRAME.courtyard(fp)
        rect = (max(u0, EDGE), max(v0, EDGE), min(u1, WIDTH - EDGE), min(v1, HEIGHT - EDGE)) \
            if ref in OVERHANG else (u0, v0, u1, v1)
        through = placer.footprint_name(fp).startswith(placer.THROUGH)
        for back in ((False, True) if through else (fp.IsFlipped(),)):
            height = 0.0 if through else placer.part_height(fp)
            if ref != "J1" and not occ.fits(rect, back, height):
                hits = sorted({r for r, (a, b, c, d), sides in marked
                               if back in sides and a < rect[2] and c > rect[0] and b < rect[3] and d > rect[1]})
                allowed = lambda r: any({ref, r.split(" ")[0]} == {x, r.split(" ")[0]} and r.startswith(y)
                                        or (ref.startswith(y) and r.split(" ")[0] == x) for x, y in ALLOWED_OVERLAP)
                others = [r for r in hits if not allowed(r)]
                if others or not hits:
                    problems.append(f"{ref} ({'back' if back else 'front'}) at {tuple(round(x, 1) for x in rect)}: "
                                    + (f"overlaps {others}" if others else "outside the board, on a hole, or too tall here"))
        # 足が裏面に出る部品は、その下のホストの部品に当たらないか
        stick_out = next((h for prefix, h in PROTRUSION if placer.footprint_name(fp).startswith(prefix)), 0.0)
        if stick_out > occ.limit(rect):
            problems.append(f"{ref}: pins stick out {stick_out} mm below the board, only {occ.limit(rect):.1f} mm allowed here")
        occ.mark(rect, fp.IsFlipped(), through)
        marked.append((ref, rect, (False, True) if through else (fp.IsFlipped(),)))

    for u0, v0, u1, v1, side in RESERVED[target] + comb_reserved:
        occ.mark((u0, v0, u1, v1), side == "B")
    # 残りを自動で置く。相手がまだ置かれていない部品は次の周回に回す。
    def wants_back(fp):
        ref = fp.GetReference()
        return AUTO_SIDE.get(ref, "F" if ref[:2] in ("JP", "TP") else "B") == "B"

    # IC やダイオードを先に置き、そのあとコンデンサ、抵抗の順に寄せる
    def order(fp):
        ref = fp.GetReference()
        prefix = ref.rstrip("0123456789")
        return ({"U": 0, "Q": 0, "D": 0, "Y": 0, "BT": 1, "L": 1, "FB": 1, "F": 1, "C": 2, "R": 3}.get(prefix, 4), ref)

    pending = sorted((fp for fp in board.GetFootprints() if fp.GetReference() not in placed), key=order)
    progress = True
    while pending and progress:
        progress = False
        for fp in list(pending):
            found = placer.find_target(FRAME, board, fp, placed, AUTO_TARGET)
            if not found:
                continue
            point, own_pad = found
            first = wants_back(fp)
            if any(placer.auto_place(FRAME, occ, fp, point, own_pad, back, radius=16.0)
                   for back in (first, not first)):
                placed.add(fp.GetReference())
                pending.remove(fp)
                progress = True
    return placed, problems


def park_unplaced(board, placed):
    """まだ配置を決めていない部品を、基板の外に大きさ順で並べておく。"""
    rest = [fp for fp in board.GetFootprints() if fp.GetReference() not in placed]
    rest.sort(key=lambda fp: (-fp.GetBoundingBox(False).GetWidth() * fp.GetBoundingBox(False).GetHeight(),
                              fp.GetReference()))
    u, v, row_height = -60.0, HEIGHT, 0.0
    for fp in rest:
        set_side(fp, False)
        fp.SetOrientationDegrees(0)
        box = fp.GetBoundingBox(False)
        w, h = pcbnew.ToMM(box.GetWidth()) + 1.0, pcbnew.ToMM(box.GetHeight()) + 1.0
        if u + w > -4.0:
            u, v, row_height = -60.0, v - row_height, 0.0
        centre = fp.GetPosition() - box.Centre()
        fp.SetPosition(xy(u + w / 2, v - h / 2) + centre)
        u += w
        row_height = max(row_height, h)
    return [fp.GetReference() for fp in rest]


def view(target):
    """部品面と裏面 (裏から見た向き) の図を PNG にする。"""
    from PIL import Image
    pcb = ROOT / target / f"{target}-hat.kicad_pcb"
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    for side, layers, mirror in (("top", "F.Cu,F.Fab,F.CrtYd,Edge.Cuts", []),
                                 ("bottom", "B.Cu,B.Fab,B.CrtYd,Edge.Cuts", ["--mirror"])):
        pdf = out / f"{target}-board-{side}.pdf"
        png = out / f"{target}-board-{side}.png"
        subprocess.run(["kicad-cli", "pcb", "export", "pdf", str(pcb), "-o", str(pdf), "--layers", layers,
                        "--mode-single", "--drill-shape-opt", "2", *mirror], capture_output=True, text=True)
        subprocess.run(["pdftoppm", "-r", "500", "-png", "-singlefile", str(pdf), str(png.with_suffix(""))])
        image = Image.open(png).convert("RGB")
        # 図は基板の外に並べた未配置部品も含むので、基板の範囲 (と少しの余白) だけ切り出す
        scale = 500 / 25.4
        page_w = image.width / scale
        left = ORIGIN_X - 12 if not mirror else page_w - (ORIGIN_X + WIDTH) - 3
        box = (int(left * scale), int((ORIGIN_Y - 3) * scale),
               int((left + WIDTH + 15) * scale), int((ORIGIN_Y + HEIGHT + 3) * scale))
        image.crop(box).save(png)
        print(png)


def main():
    target = sys.argv[1]
    path = ROOT / target / f"{target}-hat.kicad_pcb"
    strip_outline(path)
    board = pcbnew.LoadBoard(str(path))
    board.SetCopperLayerCount(LAYERS)
    draw_outline(board)
    placed, problems = place_all(board, target)
    rest = park_unplaced(board, placed)
    board.Save(str(path))
    write_rules(target)
    back = sum(board.FindFootprintByReference(ref).IsFlipped() for ref in placed)
    print(f"{target}: placed {len(placed)} (front {len(placed) - back}, back {back}), not placed {len(rest)} {rest[:30]}")
    for line in problems:
        print("   ", line)
    if "--view" in sys.argv:
        view(target)


if __name__ == "__main__":
    main()
