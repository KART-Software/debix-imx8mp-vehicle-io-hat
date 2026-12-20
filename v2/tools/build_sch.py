"""ブロックの定義から回路図を作り、確かめる。

    python3 v2/tools/build_sch.py            # 作って、ERC と照合
    python3 v2/tools/build_sch.py --pdf      # さらに out/v2/sch/ に PDF と PNG (シートごと)

照合は 3 つ:
  1. 線から求めたつながりが、ブロックに書いた意図と一致する (sch.py が書き出す前に調べる)
  2. KiCad が出すネットリストが、ブロックに書いた意図と全ピンで一致する
  3. 今の基板の回路図 (debix/debix-hat.kicad_sch) と、部品・値・フットプリント・パッドのつながりが一致する
     (ネットの名前ではなく、つながっているパッドの組で比べる)。ADC のシートの部品 (6xx) は除く:
     2026-11-23 に、v2 だけモジュールをやめて ADS8688A を基板に直接載せたので、そこは回路が違う
  さらに tools/check_netlist.py (仕様から書いた接続表) で 0 件。ADC の行は下の ADC_TABLE に差し替える。
"""
import importlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent / "blocks"), str(ROOT / "tools")]

from sch import G, Project, RAILS  # noqa: E402

NAME = "debix-hat-v2"
OUT = HERE.parent / "debix"
# (ブロック, シート名, {n}, 最上位での位置, {ポート: 最上位のネット})
BLOCKS = [
    ("host", "HOST", "", G(30, 40), {}),
    ("power_in", "POWER_IN", "", G(110, 40), {}),
    ("power_3v3", "POWER_3V3", "", G(110, 56), {}),
    ("can", "CAN1", "3", G(110, 72), {"TXD": "CAN1_TXD", "RXD": "CAN1_RXD", "CANH": "CAN1_H", "CANL": "CAN1_L"}),
    ("can", "CAN2", "4", G(110, 90), {"TXD": "CAN2_TXD", "RXD": "CAN2_RXD", "CANH": "CAN2_H", "CANL": "CAN2_L"}),
    ("gnss", "GNSS", "", G(110, 108), {}),
    ("adc", "ADC", "", G(110, 140), {}),
    ("sw_in", "SW_IN", "", G(110, 172), {}),
    ("rtc", "RTC", "", G(30, 150), {}),
    ("main_conn", "MAIN_CONN", "", G(210, 40), {}),
]


def project():
    pro = Project(OUT, NAME, "DEBIX Infinity HAT (v2: ブロックごとの設計)")
    sheets = {}
    for module, name, n, at, nets in BLOCKS:
        if module not in sheets:
            sheets[module] = importlib.import_module(module).schematic()
        pro.box(sheets[module], name, n, at, nets)
    pro.top.text("DEBIX Infinity HAT (v2)。シート 1 枚 = 基板のブロック 1 つ。ブロックのあいだの信号はラベルの名前でつながる", G(20, 20), 2.5)
    for i in range(4):
        # 取付穴は GND (2026-12-16): DEBIX の穴が GND に導通しているので、高ナットで 2 枚の GND を四隅でもつなぐ。両面に φ5.4 mm のパッドを出す
        h = pro.top.part("Mechanical:MountingHole_Pad", f"H{i + 1}", "M2.5", "MountingHole:MountingHole_2.7mm_M2.5_Pad", G(214 + 10 * i, 190), {1: "GND"},
                         fields=((0, -5.2), (0, -3.2)))
        pro.top.power("GND", h[1], "d")
    return pro


def write_support():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "sym-lib-table").write_text(
        '(sym_lib_table\n\t(version 7)\n'
        '\t(lib (name "hat")(type "KiCad")(uri "${KIPRJMOD}/../../lib/hat.kicad_sym")(options "")(descr "HAT symbols"))\n'
        '\t(lib (name "hat_modules")(type "KiCad")(uri "${KIPRJMOD}/../../lib/hat_modules.kicad_sym")(options "")(descr "HAT modules"))\n)\n')
    (OUT / "fp-lib-table").write_text(
        '(fp_lib_table\n\t(version 7)\n'
        '\t(lib (name "hat")(type "KiCad")(uri "${KIPRJMOD}/../../lib/hat.pretty")(options "")(descr "HAT footprints"))\n)\n')
    pro = OUT / f"{NAME}.kicad_pro"
    if not pro.exists():
        pro.write_text(json.dumps({"meta": {"filename": pro.name, "version": 3}}, indent=2) + "\n")


def erc():
    report = ROOT / "out" / "v2" / "erc.rpt"
    report.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["kicad-cli", "sch", "erc", str(OUT / f"{NAME}.kicad_sch"), "-o", str(report), "--severity-all"],
                   capture_output=True, text=True)
    text = report.read_text()
    lines = [l for l in text.splitlines() if l.startswith("[") or l.strip().startswith("@")]
    count = sum(int(n) for n in re.findall(r"ERC messages: (\d+)", text))
    return count, lines


def kicad_netlist(schematic):
    import sch_netlist
    return sch_netlist.read(schematic)


def check_intent(pro, comps, pad_net):
    """照合 2: KiCad のネットリストと、ブロックに書いた意図。"""
    problems = []
    want = {}       # (ref, pin) → 鍵
    for sheet, name, n, _, nets, _ in pro.boxes:
        for (ref, pin), net in sheet.nets().items():
            ref = ref.replace("{n}", n)
            if net is None:
                key = None
            elif net in RAILS:
                key = net
            elif net in sheet.port_shape:
                key = ("top", nets.get(net, net))
            else:
                key = (name, net)
            want[(ref, pin)] = key
    for (ref, pin), net in pro.top.nets().items():
        want[(ref, pin)] = None if net is None else net if net in RAILS else ("top", net)
    by_net, by_key = {}, {}
    for pad, key in want.items():
        net = pad_net.get(pad)
        if net is None:
            problems.append(f"{pad[0]}.{pad[1]}: ネットリストに無い")
        elif key is None:
            if not net.startswith("unconnected-"):
                problems.append(f"{pad[0]}.{pad[1]}: 未接続のはずが {net}")
        else:
            by_net.setdefault(net, set()).add(key)
            by_key.setdefault(key, set()).add(net)
    for pad in pad_net:
        if pad not in want:
            problems.append(f"{pad[0]}.{pad[1]}: 意図に無いピン")
    problems += [f"ネット {net} に別々の意図 {sorted(map(str, keys))}" for net, keys in by_net.items() if len(keys) > 1]
    problems += [f"意図 {key} が {sorted(nets)} に分かれている" for key, nets in by_key.items() if len(nets) > 1]
    return problems


NEW_REFS = {"J5", "RN1", "R1", "R2", "R3", "R4"}    # 今の基板と違う部品 (2026-11-26): LVDS の貫通ソケット J5、SPI の直列抵抗 R1〜R4 → アレイ RN1
# 保護の直列抵抗 1 kΩ (2026-11-26)。今の基板では線が直結している所に足した R5〜R9 と、0 Ω から変えた CAN の RXD の R302・R402。
# 照合 3 と仕様の照合では、両端を同じ信号とみなす
PROTECT = {"R5", "R6", "R7", "R8", "R9", "R519"}     # R519: メインコネクタの UART2 の TXD (2026-11-27)
NEW_REFS |= PROTECT | {"R518"}          # R518: ZED の RESET のプルアップ (2026-11-26)
# 外部用 3.3V をトラッキング LDO にした (2026-11-27): U203 は別の品 (ピンの役目も違う)、C207 は +5V の側へ移り、
# FAULT のプルアップ・ILIM の抵抗・テストパッドは無くなった。照合 3 では比べず、つながりは仕様の照合の行で確かめる
REPLACED = {"U203", "C207"}
# センサ用 5V の理想ダイオード (2026-11-27)。照合 3 では、FET のソースとドレインを同じ信号とみなす (今の基板では 1 本の線)
NEW_REFS |= {"Q201", "U204", "C209", "C210"}
SERIES_PADS = [(("Q201", "2"), ("Q201", "3"))]
REMOVED = {"R204", "R206", "TP202"}
NEW_REFS |= REPLACED
SERIES_ARRAYS = {"RN1"}   # SPI の直列抵抗のアレイ (4 素子)
# メインコネクタを JST PUD の 40 ピンに替えた (2026-11-29)。ピン番号が全部変わるので、照合 3 では比べない (仕様の接続表で確かめる)。
# 12 V は別の 2 ピン J902、GNSS の UART2 はテストパッド TP502・TP503、予備の GPIO3_IO20 はテストパッド TP1
NEW_REFS |= {"J901", "J902", "TP502", "TP503", "TP1"}
NEW_REFS |= {"J903"}                     # CAN2 の分岐のコネクタ (CAN2 と +12 V。2026-12-20)
NEW_REFS |= {"C304", "C404"}             # CAN の RXD の 1 kΩ に並列の 220 pF (2026-11-29)
# USB ハブと、コンソールの UART 変換 (2026-12-03): USB-C を南の辺の横向き (USB4105) に替え、その先にハブ CH334P (U504)。
# 下流 4 番が ZED、下流 2 番が UART 変換 CH342F (U505)。照合 3 では、ハブの上流と下流 4 番を同じ信号とみなす (今の基板では 1 本の線)。
# R521・R522 は UART 変換の TXD の保護の 1 kΩ。つながりは仕様の照合の行 (USB_TABLE) で確かめる
NEW_REFS |= {"H1", "H2", "H3", "H4"}      # 取付穴: GND につながるパッド付きにした (2026-12-16)
REMOVED |= {"J3"}            # デバッグ UART のピンヘッダ。コンソールは UART 変換だけになった
NEW_REFS |= {"R523", "R524"}        # コンソールの RX の線のプルアップ 100 kΩ
NEW_REFS |= {"R525", "R526"}        # SBC の TX → UART 変換の RXD の直列 4.7 kΩ
NEW_REFS |= {"U504", "U505", "Y501", "C508", "C509", "C510", "C511", "C512", "R520", "R521", "R522"}
PROTECT |= {"R521", "R522"}
SERIES_PADS += [(("U504", "12"), ("U504", "4")), (("U504", "11"), ("U504", "3"))]
# ピン番号は WCH のデータシートから (CH334/CH335 V2.91 の図 1-1、CH342 1E の 4 章)。blocks/gnss.py の表は見ない
USB_TABLE = [
    ("USB D+ (ハブ → ZED)", "U504.4 U501.40"), ("USB D- (ハブ → ZED)", "U504.3 U501.39"),                # 下流 4 番
    ("USB D+ (ハブ → UART 変換)", "U504.8 U505.3"), ("USB D- (ハブ → UART 変換)", "U504.7 U505.4"),      # 下流 2 番
    ("ハブ・UART 変換の 5 V", "R520.2 U504.15 U505.7 U505.8 C508.1 C511.1"),
    ("ハブの 3.3 V", "U504.16 C509.1 C510.1"), ("ハブの水晶 XI", "U504.2 Y501.3"), ("ハブの水晶 XO", "U504.1 Y501.1"),
    ("UART 変換の 3.3 V (V3 と VIO)", "U505.6 U505.5 C512.1"), ("3V3", "R523.2 R524.2"),
    ("GND", "U504.17 U505.2 U505.25 Y501.2 Y501.4 C508.2 C509.2 C510.2 C511.2 C512.2"),
    ("M7 コンソール RX", "U505.21 R524.1"), ("M7 コンソール TX", "R526.1"), ("UART 変換の RXD0", "R526.2 U505.20"),            # UART0
    ("Linux コンソール RX", "U505.13 R523.1"), ("Linux コンソール TX", "R525.1"), ("UART 変換の RXD1", "R525.2 U505.12"),      # UART1
]
# 仕様の接続表 (tools/check_netlist.py。Gecko 50 ピンの番号で書いてある) の端子 → 今の端子
J901_MAP = {5: 11, 6: 12, 7: 9, 32: 10, 8: 13, 33: 14, 10: 39, 34: 40,                 # 電源出力、CAN、SYS_nRST、ONOFF
            11: 6, 12: 5, 13: 4, 14: 3, 36: 1, 37: 2, 38: 7, 39: 8,                    # アナログ入力 0〜7
            15: 16, 16: 18, 30: 20, 31: 22, 40: 24}                                    # GND
J901_MAP.update(zip([41, 17, 42, 18, 43, 19, 44, 20, 45, 21, 46, 22, 47, 23, 48, 24, 49, 25, 50],
                    [15, 17, 19, 21, 23] + list(range(25, 39))))                       # スイッチ入力 0〜18
J901_MOVED = {1: "J902.1", 2: "J902.1", 3: "J902.1", 26: "J902.2", 27: "J902.2", 28: "J902.2",       # 12 V の入力と戻り
              4: "TP502.1", 29: "TP503.1", 9: "TP1.1"}                                              # UART2 と予備の GPIO はテストパッド


def _j901(token):
    """仕様の表の「J901.n」を今の端子に読み替える。"""
    if not token.startswith("J901."):
        return token
    n = int(token[5:])
    return J901_MOVED[n] if n in J901_MOVED else f"J901.{J901_MAP[n]}"
CHANGED_FP = {"C105", "C107", "R302", "R402", "R515", "R516", "C208", "J501"}    # 外形か値を変えた部品: C105 は 1206 → 0805 (貫通ソケットとのすき間)、R302・R402 は 0 Ω → 1 kΩ (2026-11-26)、R515・R516 は旧版と値が違う (今の v2 は R515 100 Ω、R516 1 kΩ。`v2/blocks/gnss.py`)、C208 は 25 V の品 (2026-11-27)
CHANGED_FP |= {"Q101", "L101"}      # JLC に在庫のある品に型番を替えた (2026-12-20): NVTFS5C670NLTAG、XAL6060-472MEC。外形は同じ
CHANGED_FP |= {"U501", "U801"}      # フットプリントをメーカーの推奨寸法の自作の版に替えた (2026-12-21): ZED は hat:ublox_ZED-X20P、Q101 は hat:onsemi_WDFN-8_...CASE511AB、RTC は hat:MicroCrystal_C7_..._Recommended
ADC_REF = re.compile(r"^(U|C|R|RN|TP|FB)6\d\d$")       # ADC のシートの部品。今の基板 (モジュール) とは回路が違う

# ADC の接続表 (tools/check_netlist.py の表の U601 の行の代わり)。IC のピン番号は ADS8688A のデータシート (SBAS680) の
# DBT パッケージのピン表から、抵抗アレイは「k 番ピンの向かいが 9 − k 番」(1〜4 番が IC の側) として書いた。
# 回路図を作るスクリプト (blocks/adc.py) の表は見ない
_P = {0: 16, 1: 18, 2: 21, 3: 23, 4: 25, 5: 27, 6: 12, 7: 14}
_G = {0: 17, 1: 19, 2: 20, 3: 22, 4: 24, 5: 26, 6: 13, 7: 15}
_RN_P = {0: "RN601.1", 1: "RN601.3", 2: "RN602.2", 3: "RN602.4", 4: "RN603.3", 5: "RN603.1", 6: "RN604.4", 7: "RN604.2"}
_RN_G = {0: "RN601.2", 1: "RN601.4", 2: "RN602.1", 3: "RN602.3", 4: "RN603.4", 5: "RN603.2", 6: "RN604.3", 7: "RN604.1"}


def _across(pin):
    ref, n = pin.split(".")
    return f"{ref}.{9 - int(n)}"


ADC_TABLE = [
    ("GND", "U601.4 U601.6 U601.8 U601.10 U601.11 U601.28 U601.29 U601.31 U601.32 U601.33 "
            + " ".join(_across(_RN_G[k]) for k in range(8))),
    ("5V", "FB601.1"), ("ADC AVDD", "FB601.2 U601.9 U601.30 C601.1 C603.1 C604.1"),
    ("3V3", "U601.34 C605.1 R601.1 R602.1"),
    ("ADC・SW SCLK", "U601.37"), ("ADC・SW MOSI", "U601.1"), ("ADC・SW MISO", "R604.2"), ("ADC SDO", "U601.36 R604.1"),
    ("ADC CS", "U601.38 R601.2"), ("ADC RST", "U601.2 R602.2"), ("GND", "U601.3"),
    ("ADC REFIO", "U601.5 C607.1"), ("ADC REFCAP", "U601.7 C608.1 C609.1"),
    ("GND", "C601.2 C603.2 C604.2 C605.2 C607.2 C608.2 C609.2"),
    ("AIN_0P", "R605.1"), ("GND", "R605.2"), ("AIN_1P", "R606.1"),       # APPS 用: ch0 はプルダウン、ch1 はセンサ用 5 V へプルアップ
]
for _k in range(8):
    _cp, _cg = (2, 1) if 2 <= _k <= 5 else (1, 2)         # 10 nF は 1 番が上の足の側 (ch2〜5 は GND が上)
    ADC_TABLE += [(f"AIN_{_k}P", _across(_RN_P[_k])),
                  (f"AIN_{_k} フィルタ後 P", f"{_RN_P[_k]} U601.{_P[_k]} C61{_k + 1}.{_cp}"),
                  (f"AIN_{_k} フィルタ後 GND", f"{_RN_G[_k]} U601.{_G[_k]} C61{_k + 1}.{_cg}")]


def check_same_as_old(comps, pad_net, only=None):
    """照合 3: 今の基板の回路図と同じ回路か。only を渡すと、その部品番号だけで比べる (作りかけの確認用)。
    ADC のシートの部品は除いて比べる (ADC につながる相手のパッドの組が同じことは、これで確かめられる)。"""
    old_comps, old_pads = kicad_netlist(ROOT / "debix" / "debix-hat.kicad_sch")
    problems = []
    refs = set(only) if only else set(old_comps) | set(comps)
    refs = {r for r in refs if not ADC_REF.match(r) and r not in NEW_REFS and r not in REMOVED}
    for ref in sorted(refs):
        a, b = old_comps.get(ref), comps.get(ref)
        if not a or not b:
            problems.append(f"{ref}: {'新しい回路図に無い' if a else '今の回路図に無い'}")
        elif (a["value"], a["footprint"]) != (b["value"], b["footprint"]) and ref not in CHANGED_FP:
            problems.append(f"{ref}: 値かフットプリントが違う {a['value']} {a['footprint']} / {b['value']} {b['footprint']}")

    def groups(pads):
        alias = {}          # 足した直列抵抗の 2 番ピンのネット → 1 番ピンのネット (今の基板では 1 本の線)
        for a, b in [((ref, "1"), (ref, "2")) for ref in PROTECT] + SERIES_PADS:
            if a in pads and b in pads:
                alias[pads[b]] = pads[a]
        nets = {}
        for (ref, pin), net in pads.items():
            if ref in refs:
                nets.setdefault(alias.get(net, net), set()).add((ref, pin))
        return {frozenset(v) for v in nets.values()}

    if only:        # 一部だけのとき: 同じネットにいるパッドの組が、その部品の範囲で同じか
        old, new = groups(old_pads), groups(pad_net)
    else:
        old, new = groups(old_pads), groups(pad_net)
    for g in sorted(old - new, key=sorted):
        problems.append("今の回路図だけにあるつながり: " + " ".join(f"{r}.{p}" for r, p in sorted(g))[:300])
    for g in sorted(new - old, key=sorted):
        problems.append("新しい回路図だけにあるつながり: " + " ".join(f"{r}.{p}" for r, p in sorted(g))[:300])
    return problems


def check_spec():
    """仕様から書いた接続表 (tools/check_netlist.py) との照合。"""
    import check_netlist
    table = []
    for label, pins in check_netlist.EXPECT["debix"][1]:
        pins = " ".join(p for p in pins.split() if not p.startswith(("U601.", "J3.")))
        # 外部用 3.3V のトラッキング LDO (2026-11-27): 出力は 4 番、入力 (3 番) は +5V。1 番 (ADJ) は前の IN と同じく +3V3
        pins = {"U203.6 J901.6": "U203.4 C208.1 J901.6", "U202.6 J901.5": "Q201.3 U204.4 C210.1 R606.2 J901.5"}.get(pins, pins)
        if label == "5V":
            pins += " U203.3 C207.1"
        # USB ハブ (2026-12-03): コネクタの D+・D- はハブの上流まで。VBUS には 2.2 Ω (R520) がつながる
        pins = {"J501.A6 J501.B6 U503.5 U501.40": "J501.A6 J501.B6 U503.5 U504.12",
                "J501.A7 J501.B7 U503.3 U501.39": "J501.A7 J501.B7 U503.3 U504.11"}.get(pins, pins)
        if label == "USB VBUS":
            pins += " R520.1"
        pins = " ".join(dict.fromkeys(_j901(p) for p in pins.split()))
        if pins:
            table.append((label, pins))
    table.append(("GND", "U203.2 U203.5 C207.2 C208.2 U204.2 C210.2"))
    table += [("センサ用 5V (スイッチの出力)", "U202.6 C206.1 Q201.2 U204.6 U204.3 C209.2"),
              ("理想ダイオードのゲート", "U204.5 Q201.1"), ("理想ダイオードの VCAP", "U204.1 C209.1")]
    check_netlist.EXPECT["v2"] = (str(OUT / f"{NAME}.kicad_sch"), table + ADC_TABLE + USB_TABLE)
    # 直列抵抗のアレイ RN1 (k 番と 9 − k 番が 1 素子) は、照合の道具には 2 ピンの抵抗 4 個として見せる
    # (道具は「R で始まる 2 ピンの直列抵抗」しか知らないので、そのままだと 1 番と 2 番を同じ信号とみなす)
    read = check_netlist.read_netlist

    def read_split(path):
        comps, pad_net = read(path)
        for ref in SERIES_ARRAYS:
            comp = comps.pop(ref)
            for k in range(1, 5):
                comps[f"{ref}_{k}"] = comp
                pad_net[(f"{ref}_{k}", "1")] = pad_net.pop((ref, str(k)))
                pad_net[(f"{ref}_{k}", "2")] = pad_net.pop((ref, str(9 - k)))
        for ref in PROTECT | {"R302", "R402"}:      # 保護の 1 kΩ も、道具には直列抵抗 (0 Ω) として見せる
            comps[ref] = {**comps[ref], "value": "0"}
        return comps, pad_net

    check_netlist.read_netlist = read_split
    try:
        return check_netlist.check("v2")
    finally:
        check_netlist.read_netlist = read


def pdf():
    out = ROOT / "out" / "v2" / "sch"
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{NAME}.pdf"
    subprocess.run(["kicad-cli", "sch", "export", "pdf", str(OUT / f"{NAME}.kicad_sch"), "-o", str(target)],
                   capture_output=True, text=True)
    subprocess.run(["pdftoppm", "-png", "-r", "110", str(target), str(out / "page")], capture_output=True, text=True)
    return sorted(out.glob("page-*.png"))


def main():
    write_support()
    pro = project()
    pro.write()
    count, lines = erc()
    print(f"ERC: {count} 件")
    for l in lines[:40]:
        print("   ", l)
    comps, pad_net = kicad_netlist(OUT / f"{NAME}.kicad_sch")
    print(f"部品 {len(comps)} 個、ピン {len(pad_net)} 本")
    p2 = check_intent(pro, comps, pad_net)
    print(f"照合 2 (意図とネットリスト): {len(p2)} 件")
    for l in p2[:30]:
        print("   ", l)
    partial = len(comps) < 218
    p3 = check_same_as_old(comps, pad_net, only=set(comps) if partial else None)
    print(f"照合 3 (今の回路図と同じか{'、できた分だけ' if partial else ''}): {len(p3)} 件")
    for l in p3[:30]:
        print("   ", l)
    spec = check_spec() if not partial else True
    if "--pdf" in sys.argv:
        for png in pdf():
            print(png)
    return 0 if not (count or p2 or p3) and spec else 1


if __name__ == "__main__":
    sys.exit(main())
