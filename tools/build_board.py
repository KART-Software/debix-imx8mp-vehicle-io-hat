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
         "min_copper_edge_clearance": 0.3, "min_hole_clearance": 0.25, "min_hole_to_hole": 0.25}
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
# 引き出す線が通らない。0.84 mm にして、0.1 mm の線を両側 0.15 mm 空けて通す。
PAD_DIAMETER = {"J901": 0.84}
# 穴径を変えるもの: 部品 → 穴 [mm]。メインコネクタは Harwin の推奨 0.55 ±0.05 mm (DRG-00182) の範囲で 0.54 mm にし、
# 0.84 mm のパッドの残り幅を 0.15 mm (JLCPCB の 4 層の PTH の下限) にする。0.55 mm だと 0.145 mm で下限を割る
PAD_DRILL = {"J901": 0.54}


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
        "U102": (45.6, 42.9, 0, "F"),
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
        # ヘッダの直下に幅 3.8 mm の帯 (Y 48.2〜52) を空けるため、入力保護は 2 mm 下げてある。帯は内層 2 の東西の
        # 線 (UART、GNSS の UART) と、ヘッダのピンから直列抵抗への部品面の短い線の通り道
        "F101": (39.35, 45.2, 180, "F"),
        "D101": (39.2, 41.0, 0, "F"),
        "Q101": (30.8, 45.3, 180, "F"),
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
        "FB101": (41.6, 37.0, 0, "F"),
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
        # USB の VBUS の TVS と直列 10 Ω: 部品面、J501 の南 (TVS はカソードを北のビアの側へ、10 Ω はその東)
        "D502": (17.45, 11.2, -90, "F"), "R517": (19.6, 12.6, 0, "F"), "C507": (24.55, 36.05, 180, "B"),
        # ZED の裏の小さい部品: 自動配置に任せると、C507 (V_BCKP の 100 nF) に場所を取られて連鎖して動くので、今の位置で固定
        "R501": (25.0, 35.0, 180, "B"), "C504": (23.0, 36.75, -90, "B"), "D501": (23.0, 30.25, 90, "B"),
        "C505": (21.0, 35.25, 180, "B"), "FB501": (22.5, 33.5, 180, "B"), "C502": (20.5, 33.25, 90, "B"),
        "C501": (26.5, 31.75, 0, "B"),
    },
    "debix": {
        # RTC: 電池 (BT801) の裏。ヘッダの上 (低い部品しか置けず、ホストの信号が集まる) は配線が詰まったので離した。
        # I2C と INT は 400 kHz 以下なので、ヘッダまで 40 mm ほど引いても問題ない
        "U801": (33.0, 8.0, 0, "B"),
        "BT801": (27.0, 6.0, 0, "F"),          # RTC の電池
        # RTC (RV-3032-C7) のまわり: 西の列は北から EVI・INT・SDA・VBACKUP、東の列は GND・VDD・CLKOUT・SCL。プルアップは
        # それぞれの線の脇 (INT は線の北、SDA はビアの西、SCL はビアの東)、EVI のプルダウンは北、電池の直列抵抗は南。
        # U801 のコートヤード (縦 3.9 mm) に掛からない所に、自動配置に任せず固定する
        "R802": (30.6, 9.35, 0, "B"), "R804": (29.9, 7.35, 0, "B"), "R803": (35.2, 5.4, 180, "B"),
        "R805": (32.35, 11.35, 90, "B"), "R801": (32.35, 4.95, -90, "B"), "C801": (35.4, 8.45, 0, "B"),
        "C802": (30.85, 5.45, 180, "B"), "TP801": (35.3, 5.9, 0, "F"), "TP802": (31.45, 10.6, 0, "F"),
        "J3.1": (30.25, 31.1, 0, "F"),         # デバッグ UART (ZED と ADC モジュールの間)
        # M7 の TX / J2 19 番 / PPS を選ぶジャンパは J3 の西隣 (M7 の TX が 1 本の短い線で済む。J2 19 番は内層の
        # 幹線で下りてくる。PPS は ZED の南の縁の裏を内層で 17 mm 走る)
        "JP1": (26.4, 25.5, -90, "F"),
        # 終端の抵抗とコンデンサ、ジャンパの列は J3 と C103 のぶん 0.3 mm 東へ
        "R304": (32.9, 29.6, 0, "F"), "C303": (32.9, 31.0, 0, "F"), "R303": (32.9, 32.4, 180, "F"),
        # ch1 の終端のジャンパは CAN の線のパッドを東 (モジュール側) に向ける: トランシーバ (裏面) からの枝はモジュールの
        # 西の列の北を部品面で回り、ジャンパの列とモジュールのあいだ (X 37.0・37.4) を下りて東から入る
        "JP301": (35.6, 32.4, 180, "F"), "JP302": (35.6, 29.6, 0, "F"),
        # ch2 の終端はモジュールの裏 (裏面)。L の線 (モジュールの裏では Y 32.5 に上げる) と H の線 (Y 26.8 に下げる。
        # その南 Y 25〜26.4 はスイッチ入力 SW0〜2 の通り道) のあいだにジャンパ 2 個を横に並べ、抵抗とコンデンサの列を
        # その南に。L 側のジャンパ (西) はパッド 2 を東に、H 側 (東) はパッド 1 を東にして、線への短い枝が抵抗の列を
        # またがない。コンデンサは列の西端 (GND のビアはモジュールの放熱パッドの西)
        "JP402": (49.5, 30.9, 0, "B"), "JP401": (53.0, 30.9, 180, "B"),
        "C403": (48.5, 28.6, 180, "B"), "R404": (50.5, 28.6, 0, "B"), "R403": (52.5, 28.6, 180, "B"),
        "JP403": (35.6, 18.4, 0, "F"),
        # ch1 の STB のジャンパ: モジュールの裏 (裏面)、ch2 の対 (Y 30.5・31.4) と ch1 の対 (Y 33.6・34.0) のあいだ。
        # IC の 8 番へは裏面 Y 33.0 を西へ。モジュールの 3.3V のパスコンはそのすぐ西、モジュールの 18 番のビアの脇
        "JP303": (45.3, 32.5, 0, "B"), "C602": (42.55, 32.4, 0, "B"),
        "JP2": (15.85, 46.25, 0, "F"), "JP501": (19.25, 47.45, 90, "F"),
        # 逆接保護の制御 IC は裏面 (部品面は MOSFET・電解コンデンサ・12V の幹線で埋まる)。MOSFET とは 3 つのビアでつなぐ
        "U101": (33.1, 41.9, 0, "B"), "C101": (36.4, 42.5, 90, "B"), "C102": (30.2, 41.9, 90, "B"),
        "D101": (34.0, 37.8, 0, "B"),         # 入力の TVS: 裏面、逆接保護 IC の南 (降圧 IC の西の部品面をビア置き場に空ける)
        "R203": (51.7, 43.3, 180, "B"),       # 電流制限 IC の ILIM 抵抗: 少し南西 (出力コンデンサ C114 のビアと、IC の 6 番から C206 への線の場所を空ける)
        # 電解コンデンサは縦向き (足が南北)。内層 2 の縦の幹線 (デバッグ UART は足の西、I2C と SPI は J3 の東) の
        # あいだに足が来ないようにする。+12V の足を北 (Q101・ビーズ側) に
        "C103": (28.25, 37.2, 270, "F"),
        # CAN のトランシーバは裏面、終端のジャンパの列とモジュールの西の縁の真裏に横に並べ、90 度回して TXD・RXD の
        # 足を南に、CANH・CANL を北に向ける。TXD・RXD はヘッダから内層 2 の縦の線でトランシーバの真下まで下りてきて、
        # 足の真南の 0 Ω に入る (RXD の足が TXD の西にあり、ヘッダのピンの並びと同じ順なので 4 本が交差しない)。
        # 対は北へ出てモジュールの裏を東へ走り、TVS とコネクタへ向かう。ch2 (ヘッダで西側のピン) を西に置く
        "U401": (34.9, 31.0, 90, "B"), "U301": (39.6, 31.0, 90, "B"),
        # 5V のパスコンは 5V 側を北 (IC の足の真下)、GND 側を南。R301 は東へ寄せて C301 との間に GND のビアを入れる
        "R402": (33.8, 27.8, 90, "B"), "C401": (35.0, 27.8, 270, "B"), "R401": (36.2, 27.8, 90, "B"),
        "R302": (38.3, 27.8, 90, "B"), "C301": (39.5, 27.8, 270, "B"), "R301": (41.0, 27.8, 90, "B"),
        "C402": (32.5, 33.0, 90, "B"), "C302": (37.25, 33.0, 90, "B"),  # 3.3V のパスコンは VIO の足 (北西) の脇
        # CAN の TVS はコネクタの CAN のピン (7・8 番) の真西に。U203 はそこからモジュールの北の裏へ移す
        "D301": (56.0, 38.2, 0, "B"), "D401": (56.55, 34.4, 0, "B"),
        # +3V3_EXT の電流制限 IC: 裏面、モジュールの北の縁の裏、足の列を東西に (列のあいだにビアが 3 つ入る)。
        # ILIM と FAULT のプルアップは部品面の真裏 (インダクタの南)、出力コンデンサはコネクタ寄り
        "U203": (51.3, 38.2, 90, "B"), "R204": (51.3, 37.07, 270, "F"), "R206": (50.25, 37.07, 90, "F"),
        "C208": (55.8, 40.75, 0, "B"),
        # U203 の FAULT のテストパッド: 部品面、プルアップ R206 の南西 (自動だとヘッダの下に行き、つなげない)。
        # 周囲がきついのでコートヤードの小さいパッド (hat:TestPoint_Pad_D1.0mm_Tight)
        "TP202": (49.35, 35.25, 0, "F"),
        "TP601": (36.1, 27.0, 0, "F"),        # ADC の ALARM のテストパッド: 部品面、ジャンパの列の南 (北は CAN1 の枝の通り道)
        "C206": (54.6, 46.4, 0, "B"),          # +5V_SENS の出力コンデンサ: 電流制限 IC の 6 番の真上 (IC の西は ILIM の線の通り道)
        "C115": (58.55, 42.9, 0, "B"),        # 電流制限 IC の入力コンデンサ: IC の 3 番の東、コネクタの手前
        "R205": (57.25, 43.25, 90, "F"),      # U202 の FAULT のプルアップ: IC の東 (自動だと位置が毎回変わる)
        "TP201": (57.4, 45.45, 0, "F"),       # U202 の FAULT のテストパッド: プルアップ R205 の真上、コネクタの西
        # トランシーバの 3.3V のパスコン: 足の列の北、3.3V 側のパッドを IC の 5 番の足の側に。CAN の H/L は ch2 が IC の足の列の
        # あいだ (裏面、IC の下)、ch1 が足の列の北を通る
        "C402": (32.5, 33.9, 180, "B"), "C302": (37.3, 33.9, 180, "B"),
        # 5V の逆流防止ダイオードは裏面、降圧 IC の南 (CAN の対とモジュールの裏の通り道 Y 34 を空ける)
        "D102": (45.1, 36.0, 0, "B"),
        "R601": (44.6, 49.7, 180, "B"),         # ADC の CS のプルアップ: 裏面、ヘッダの直下 (12V の幹線の北)
        "JP3": (3.25, 45.25, 180, "F"),       # PPS_38 のジャンパ (J4 の西; 自動だと JP1 の元の場所に行く)
        "JP504": (25.9, 43.3, 180, "F"), "JP503": (22.25, 47.7, -90, "F"),    # GNSS のジャンパ (ZED の北東)
        # ホスト側の直列抵抗は部品面、ヘッダの内側の列のピンの真下 (1 番パッドを東 = ピンの真下に)。ピンからは
        # 部品面の 1.7 mm の線で入り、反対のパッドのすぐ下のビアで内層 2 の縦の幹線へ
        "R4": (34.3, 49.3, 270, "F"), "R1": (35.6, 49.3, 270, "F"), "R2": (40.0, 49.3, 270, "F"),
        "R3": (42.0, 49.3, 270, "F"),
        "R511": (31.2, 44.6, 180, "B"),       # GNSS MOSI の直列抵抗: 裏面、逆接保護 IC の北 (ヘッダからは内層の短い幹線)
        "R514": (17.5, 45.6, 0, "B"),         # GNSS CS のプルアップ: R512 の北
        "R701": (39.6, 4.5, 90, "B"),         # スイッチ IC の INT のプルアップ: CS のプルアップ R702 の西隣
        "TP501": (10.8, 51.1, 0, "F"),        # SAFEBOOT のテストパッド: ヘッダの西 (ジャンパの列の通路を空ける)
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
              (42.5, 45.0, 48.0, 48.9, "B"),   # 12V: 幹線からヒューズの東のパッドの裏へ下りてビアで部品面へ
              (35.4, 44.2, 37.7, 47.0, "B"),   # ヒューズの 2 つの大きなパッドの真裏 (ここに置いた抵抗はビアを打てない)
              (40.3, 44.2, 42.6, 47.0, "B"),
              (24.5, 46.8, 40.0, 47.9, "B"),   # M7 の RXD と J2 の UART4 TXD: ヘッダの隙間から裏面で西へ
              (24.0, 46.2, 48.7, 47.9, "B"),   # GPIO3_IO20: ヘッダから裏面で東へ、降圧 IC の東で南下してコネクタへ
              (17.0, 48.4, 42.0, 50.6, "B"),   # CAN の TXD・RXD: ヘッダの隙間から裏面で東へ
              (26.2, 26.6, 29.8, 30.2, "B"),   # Linux の TXD: 内層の幹線から裏面で J3 へ (C103 の足を避ける)
              (25.2, 24.3, 29.8, 25.2, "B"),   # M7 の RXD: 同じく裏面で J3 へ
              (47.9, 35.6, 48.7, 46.8, "B"),
              (41.4, 32.9, 54.0, 34.6, "B"),   # CAN の対: トランシーバの北からモジュールの裏を東へ
              (30.5, 34.8, 42.8, 35.6, "B"),   # SW_INT: 内層の幹線から裏面で東へ、降圧 IC の南で内層へ戻る
              (47.7, 35.55, 58.5, 36.4, "B"),  # GPIO3_IO20: 降圧 IC の東で南下したあと、コネクタの 9 番へ東進
              (23.5, 44.7, 30.5, 45.9, "F"),   # GNSS の SPI: ヘッダから ZED へ部品面で西へ
              (24.5, 45.9, 30.5, 48.2, "F")],  # 同じ線の縦の区間
    "rpi5": [(6.0, 47.6, 58.5, 50.1, "F"),     # 5V: 降圧の出力からヘッダの 2・4 番へ
             (42.0, 47.6, 60.0, 50.1, "B")],   # 12V: メインコネクタからヒューズへ
}
# 足が裏面から出る長さ [mm] (はんだの盛り上がりを含む)
PROTRUSION = [("Harwin_Gecko", 2.0), ("USB_C_Receptacle", 1.0), ("PinHeader", 1.2)]
OVERHANG = {"J502"}                            # 基板の縁からはみ出して付く部品
# コートヤードが重なってもよい組: メインコネクタ (裏面はピンが出ているだけ) と、そのピンの脇に置く 15 nF
ALLOWED_OVERLAP = [("J901", "C7"), ("J901", "U203"), ("J901", "C115")]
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
    for ref, drill in PAD_DRILL.items():
        for pad in board.FindFootprintByReference(ref).Pads():
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                pad.SetDrillSize(pcbnew.VECTOR2I(pcbnew.FromMM(drill), pcbnew.FromMM(drill)))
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
