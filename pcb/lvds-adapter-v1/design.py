"""LVDS 変換基板 (DEBIX Infinity J10 → Riverdi RVT50HQLNWN00) の部品と接続。唯一の元。

gen_sch.py (回路図) と gen_pcb.py (基板) はどちらもここを読む。直接 KiCad のファイルを
編集しない。`python3 design.py` で、データシートの表との照合を行う。

出典:
- DEBIX Infinity User Manual v1.11 §2.3.4.2 表 5 (J10、2×15、2.0 mm)
- Riverdi DS_RVT50HQLNWN00 Rev.1.0 の INTERFACES DESCRIPTION (40 ピン FPC、0.5 mm)
- Riverdi AN_RVT50HQLNWN00 Rev1.1 (バックライト: TPS61169、検出抵抗 1.5 Ω で 140 mA)
- Amphenol F32Q-1A7H1-11040 (0.5 mm、上側接点のみ、FPC 厚 0.3 mm、40 極の FPC 幅 20.5 mm)
- Amphenol (FCI) 10090928 の図面 (10090928-P154XLF: DE-15 オス、縦向き、つばに 4-40 のネジ受け、爪で基板に固定)
"""

# ---------------------------------------------------------------- データシートの表

# DEBIX J10 (マニュアル 表 5)
J10 = {
    1: "VDD_LVDS", 2: "VDD_LVDS", 3: "VDD_LVDS", 4: "GND", 5: "GND", 6: "GND",
    7: "LVDS0_TX0_N", 8: "LVDS0_TX0_P", 9: "LVDS0_TX1_N", 10: "LVDS0_TX1_P",
    11: "LVDS0_TX2_N", 12: "LVDS0_TX2_P", 13: "GND", 14: "GND",
    15: "LVDS0_CLK_N", 16: "LVDS0_CLK_P", 17: "LVDS0_TX3_N", 18: "LVDS0_TX3_P",
    19: "LVDS1_TX0_N", 20: "LVDS1_TX0_P", 21: "LVDS1_TX1_N", 22: "LVDS1_TX1_P",
    23: "LVDS1_TX2_N", 24: "LVDS1_TX2_P", 25: "GND", 26: "GND",
    27: "LVDS1_CLK_N", 28: "LVDS1_CLK_P", 29: "LVDS1_TX3_N", 30: "LVDS1_TX3_P",
}

# RVT50HQLNWN00 の 40 ピン (データシート 表、ピン番号はパネルの番号)
PANEL = {
    1: "NC", 2: "VDD", 3: "VDD", 4: "NC", 5: "RESET", 6: "STBYB", 7: "GND",
    8: "RXIN0-", 9: "RXIN0+", 10: "GND", 11: "RXIN1-", 12: "RXIN1+", 13: "GND",
    14: "RXIN2-", 15: "RXIN2+", 16: "GND", 17: "RXCLKIN-", 18: "RXCLKIN+", 19: "GND",
    20: "RXIN3-", 21: "RXIN3+", 22: "GND", 23: "NC", 24: "NC", 25: "GND", 26: "NC",
    27: "NC", 28: "SELB", 29: "NC", 30: "GND", 31: "LED-", 32: "LED-", 33: "L/R",
    34: "U/D", 35: "NC", 36: "NC", 37: "NC", 38: "NC", 39: "LED+", 40: "LED+",
}

# J10 の LVDS0 → パネルの差動入力 (単チャネル、VESA 24 ビット)
LVDS_MAP = {
    "LVDS0_TX0": "RXIN0", "LVDS0_TX1": "RXIN1", "LVDS0_TX2": "RXIN2",
    "LVDS0_CLK": "RXCLKIN", "LVDS0_TX3": "RXIN3",
}


def fpc_pad(panel_pin):
    """パネルのピン番号 → J2 (F32Q) のパッド番号。

    J2 は FPC の差し込み口を基板の上端 (パネル側) に向けるため 180° 回して置く。すると
    パッド 1 が右端に来る。パネルの FPC は接点を上 (表示面と同じ側) に向けて、まっすぐ
    差し込まれ、表から見てパネルの 1 番が左端なので、パッド n ↔ パネル 41 − n になる。
    J2 は上側接点だけなので、FPC を裏返して差しても接触しない (両面接点だと 1 番と 40 番が
    入れ替わり、パネルの VDD に昇圧の出力が入る)"""
    return 41 - panel_pin


# ---------------------------------------------------------------- 部品

# 抵抗・コンデンサは手はんだ前提で 0805 (4.7 µF/50 V だけ 1206、フェライトビーズは 0603)
R0805 = "Resistor_SMD:R_0805_2012Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
FB0603 = "Inductor_SMD:L_0603_1608Metric"


def part(ref, lib_id, value, footprint, pins, mpn="", note="", dnp=False):
    return {"ref": ref, "lib_id": lib_id, "value": value, "footprint": footprint,
            "pins": pins, "mpn": mpn, "note": note, "dnp": dnp}


def panel_connector_pins():
    """J2 のパッド → ネット (パネルのピン表から作る)"""
    net_of = {
        "VDD": "VDD_PANEL", "GND": "GND", "RESET": "PANEL_RESET", "STBYB": "PANEL_STBYB",
        "SELB": "VDD_PANEL", "L/R": "VDD_PANEL", "U/D": "VDD_PANEL",   # 8 ビット、反転なし (反転は weston で)
        "LED+": "VLED_P", "LED-": "VLED_N", "NC": None,
    }
    for j10, rx in LVDS_MAP.items():
        net_of[rx + "-"] = j10.replace("LVDS0_", "LVDS_") + "_N"
        net_of[rx + "+"] = j10.replace("LVDS0_", "LVDS_") + "_P"
    pins = {str(fpc_pad(p)): net_of[name] for p, name in PANEL.items()}
    pins["MP"] = "GND"
    return pins


# J1 (DE-15 オス) のピン → J10 の信号。配線は J10 のこの信号のピンを J1 のこのピンへ (5 V と GND はまとめる)。
# 1〜5 番の段 (J2 の側) が LVDS の +、6〜10 番の段が −、11〜15 番の段が 5 V と GND。
# 対 k は + が k 番、− が k + 5 番 (DE-15 は段がずれているので、この 2 本は斜めの隣どうし)
J1_DSUB = {
    1: "LVDS0_TX0_P", 2: "LVDS0_TX1_P", 3: "LVDS0_TX2_P", 4: "LVDS0_CLK_P", 5: "LVDS0_TX3_P",
    6: "LVDS0_TX0_N", 7: "LVDS0_TX1_N", 8: "LVDS0_TX2_N", 9: "LVDS0_CLK_N", 10: "LVDS0_TX3_N",
    11: "VDD_LVDS", 12: "GND", 13: "GND", 14: "GND", 15: "GND",
}


def j10_pins_of(sig):
    """J10 の信号 → J10 のピン番号の一覧"""
    return [n for n, s in J10.items() if s == sig]


def j1_pins():
    pins = {}
    for n, sig in J1_DSUB.items():
        pins[str(n)] = {"VDD_LVDS": "+5V", "GND": "GND"}.get(sig) or sig.replace("LVDS0_", "LVDS_")
    pins["SH"] = "GND"                 # シェル (取り付けのナット) は GND。2 つの穴の両方
    return pins


PARTS = [
    # --- コネクタ
    part("J1", "lvds_adapter:DEBIX_DE15", "DEBIX LVDS0",
         "Connector_Dsub:DSUB-15-HD_Pins_Vertical_P2.29x1.98mm_MountingHoles", j1_pins(),
         mpn="Amphenol 10090928-P154XLF (LCSC C3013505)",
         note="DE-15 オス、縦向き。手ではんだ付けする (JLCPCB の実装には入れない)。取り付けの 2 つの穴に爪を差して"
              "裏ではんだ付けし、蓋の外からのジャックポストを、つばの 4-40 のネジ受けにねじ込む"),
    part("J2", "lvds_adapter:RVT50_FPC40", "RVT50HQLNWN00",
         "Connector_FFC-FPC:Amphenol_F32Q-1A7x1-11040_1x40-1MP_P0.5mm_Horizontal", panel_connector_pins(),
         mpn="Amphenol F32Q-1A7H1-11040",
         note="0.5 mm、40 極、上側接点のみ (FPC を裏返すと接触しないだけで済む)。パッド n = パネル 41 − n"),
    part("J4", "Connector_Generic:Conn_01x02", "5V EXT",
         "Connector_PinHeader_2.00mm:PinHeader_1x02_P2.00mm_Vertical",
         {"1": "5V_EXT", "2": "GND"}, mpn="2.0 mm 1×2 ピンヘッダ",
         note="バックライト用の外部 5 V (JP1 で切り替え)。パターンだけで実装しない。使うときは裏に付ける (表は蓋に当たる)", dnp=True),
    # --- パネルの 3.3 V
    part("U1", "Regulator_Linear:TPS7A20xxxDBV", "TPS7A2033PDBVR",
         "Package_TO_SOT_SMD:SOT-23-5",
         {"1": "+5V", "2": "GND", "3": "+5V", "4": None, "5": "+3V3"}, mpn="TI TPS7A2033PDBVR",
         note="300 mA LDO。EN は内部 500 kΩ でプルダウンされるので IN につなぐ"),
    part("C1", "Device:C", "1u", C0805, {"1": "+5V", "2": "GND"}, mpn="Murata GRM21BR71C105KA01L (1 µF 16 V X7R 0805)"),
    part("C2", "Device:C", "1u", C0805, {"1": "+3V3", "2": "GND"}, mpn="Murata GRM21BR71C105KA01L (1 µF 16 V X7R 0805)"),
    part("FB1", "Device:FerriteBead", "600R@100MHz", FB0603, {"1": "+3V3", "2": "VDD_PANEL"},
         mpn="Sunlord GZ1608D601TF (LCSC C1002)",
         note="600 Ω @ 100 MHz、200 mA、0.45 Ω。パネルは約 0.1 A で約 45 mV 落ちる。JLCPCB の基本部品 "
              "(Riverdi の推奨は BLM18KG601SN1D、1.3 A)"),
    part("C3", "Device:C", "10u", C0805, {"1": "VDD_PANEL", "2": "GND"},
         mpn="Yageo CC0805KRX5R7BB106 (10 µF 16 V X5R 0805)"),
    part("C4", "Device:C", "100n", C0805, {"1": "VDD_PANEL", "2": "GND"}, mpn="Samsung CL21B104KBCNNNC (100 nF 50 V X7R 0805)"),
    # --- パネルの制御ピン (起動の順番: RESET が上がってから 10 ms 以上あとに STBYB)
    part("R4", "Device:R", "10k", R0805, {"1": "VDD_PANEL", "2": "PANEL_RESET"}, mpn="Yageo RC0805FR-0710KL (10 kΩ 1 % 0805)"),
    part("C5", "Device:C", "1u", C0805, {"1": "PANEL_RESET", "2": "GND"}, mpn="Murata GRM21BR71C105KA01L (1 µF 16 V X7R 0805)",
         note="R4 と合わせて時定数 10 ms"),
    part("R5", "Device:R", "47k", R0805, {"1": "VDD_PANEL", "2": "PANEL_STBYB"}, mpn="Yageo RC0805FR-0747KL (47 kΩ 1 % 0805)"),
    part("C6", "Device:C", "1u", C0805, {"1": "PANEL_STBYB", "2": "GND"}, mpn="Murata GRM21BR71C105KA01L (1 µF 16 V X7R 0805)",
         note="R5 と合わせて時定数 47 ms (RESET より約 40 ms 遅れて High)"),
    part("D2", "Diode:BAT54C", "BAT54C", "Package_TO_SOT_SMD:SOT-23",
         {"1": "PANEL_STBYB", "2": "PANEL_RESET", "3": "VDD_PANEL"}, mpn="Nexperia BAT54C,215 (カソード共通)",
         note="電源が切れたら C5・C6 を VDD へ逃がす (パネルの入力の保護ダイオードに流さない。短い入れ直しでも RC が効く)"),
    # --- バックライトの電源: 既定は J10 の 5 V、JP1 で外部 5 V (J4) へ
    part("JP1", "Jumper:SolderJumper_3_Bridged12", "BLVCC",
         "Jumper:SolderJumper-3_P1.3mm_Bridged12_RoundedPad1.0x1.5mm",
         {"1": "+5V", "2": "BLVCC_IN", "3": "5V_EXT"}, note="既定は 1-2 (J10 の 5 V)"),
    part("FB2", "Device:FerriteBead", "120R@100MHz", FB0603, {"1": "BLVCC_IN", "2": "BLVCC"},
         mpn="Murata BLM18PG121SN1D (LCSC C14709)",
         note="120 Ω @ 100 MHz、2 A、50 mΩ。昇圧の入力の平均 0.4 A で約 20 mV 落ちる。JLCPCB の基本部品 "
              "(Riverdi の推奨は BLM18SG700TN1D、70 Ω、4 A)"),
    part("C8", "Device:C", "22u", C0805, {"1": "BLVCC", "2": "GND"},
         mpn="Samsung CL21A226MOQNNNE (22 µF 16 V X5R 0805)",
         note="U2 の VIN と GND のすぐ横 (TI: 1 µF 以上を近くに)。5 V で実効 10 µF 程度"),
    part("C10", "Device:C", "100n", C0805, {"1": "BLVCC", "2": "GND"}, mpn="Samsung CL21B104KBCNNNC (100 nF 50 V X7R 0805)"),
    # --- バックライトの定電流昇圧 (Riverdi AN の回路)
    part("U2", "lvds_adapter:TPS61169", "TPS61169DCKR", "Package_TO_SOT_SMD:SOT-353_SC-70-5",
         {"1": "BL_SW", "2": "GND", "3": "VLED_N", "4": "+5V", "5": "BLVCC"}, mpn="TI TPS61169DCKR",
         note="CTRL は J10 の 5 V に直結。DEBIX が LVDS_PWR_EN (GPIO4_IO25) で J10 の 5 V を入れると点灯、切ると消灯"),
    part("L1", "Device:L", "10u", "Inductor_SMD:L_Bourns-SRN4018", {"1": "BLVCC", "2": "BL_SW"},
         mpn="Bourns SRN4018-100M", note="Isat 1.4 A、Irms 1.3 A"),
    part("D1", "Device:D_Schottky", "PMEG6010CEH", "Diode_SMD:D_SOD-123F",
         {"1": "VLED_P", "2": "BL_SW"}, mpn="Nexperia PMEG6010CEH",
         note="60 V 1 A。1 = カソード。TPS61169 の保護電圧 (最大 39 V) より十分高い耐圧に (Riverdi は 60 V の SS26FL)"),
    part("C11", "Device:C", "4.7u", C1206, {"1": "VLED_P", "2": "GND"}, mpn="Samsung CL31B475KBHNNNE (4.7 µF 50 V X7R 1206)"),
    part("C12", "Device:C", "100n", C0805, {"1": "VLED_P", "2": "GND"}, mpn="Samsung CL21B104KBCNNNC (100 nF 50 V X7R 0805)"),
    part("C13", "Device:C", "100n", C0805, {"1": "VLED_P", "2": "VLED_N"}, mpn="Samsung CL21B104KBCNNNC (100 nF 50 V X7R 0805)",
         note="LED の両端 (Riverdi AN の C43)"),
    part("R3", "Device:R", "1.5", R0805, {"1": "VLED_N", "2": "GND"}, mpn="Yageo RC0805FR-071R5L (1.5 Ω 1 % 0805)",
         note="I_LED = 204 mV / 1.5 Ω ≈ 136 mA (最大 140 mA)"),
    # --- 取り付け穴
]
for i in range(1, 5):
    PARTS.append(part(f"H{i}", "Mechanical:MountingHole", "M2", "MountingHole:MountingHole_2.2mm_M2", {}))

# ERC 用: 電源の出力ピンが無いネットに PWR_FLAG を置く
PWR_FLAGS = ["+5V", "GND", "BLVCC", "VDD_PANEL"]

# 差動対 (gen_pcb.py が対で引く)
PAIRS = [("LVDS_TX0_N", "LVDS_TX0_P"), ("LVDS_TX1_N", "LVDS_TX1_P"), ("LVDS_TX2_N", "LVDS_TX2_P"),
         ("LVDS_CLK_N", "LVDS_CLK_P"), ("LVDS_TX3_N", "LVDS_TX3_P")]


def by_ref(ref):
    return next(p for p in PARTS if p["ref"] == ref)


def nets():
    """ネット名 → [(ref, pin)]"""
    out = {}
    for p in PARTS:
        for pin, net in p["pins"].items():
            if net:
                out.setdefault(net, []).append((p["ref"], pin))
    return out


# ---------------------------------------------------------------- 照合

def check():
    errs = []
    N = nets()
    j1, j2 = by_ref("J1")["pins"], by_ref("J2")["pins"]
    # LVDS: J10 の信号を受ける J1 のピン ↔ パネルのピンが、表どおりに同じネットか
    for j10_sig, rx in LVDS_MAP.items():
        for pol_j, pol_p in (("_N", "-"), ("_P", "+")):
            jpin = next(n for n, s in J1_DSUB.items() if s == j10_sig + pol_j)
            ppin = next(n for n, s in PANEL.items() if s == rx + pol_p)
            if j1[str(jpin)] != j2[str(fpc_pad(ppin))]:
                errs.append(f"LVDS {j10_sig}{pol_j}: J1.{jpin}={j1[str(jpin)]} と パネル {ppin} "
                            f"(J2.{fpc_pad(ppin)})={j2[str(fpc_pad(ppin))]} が違う")
    # パネルの VDD は 3.3 V 系 (5 V につながっていない)
    for p, name in PANEL.items():
        net = j2[str(fpc_pad(p))]
        if name == "VDD" and net != "VDD_PANEL":
            errs.append(f"パネル {p} (VDD) が {net}")
        if name == "GND" and net != "GND":
            errs.append(f"パネル {p} (GND) が {net}")
        if name == "NC" and net is not None:
            errs.append(f"パネル {p} (NC) が {net}")
    if any(r == "J2" for r, _ in N.get("+5V", [])):
        errs.append("5 V がパネルのコネクタに直接つながっている")
    # J1 の 5 V と GND、J10 にある信号か
    for n, s in J1_DSUB.items():
        if not j10_pins_of(s):
            errs.append(f"J1.{n}: {s} は J10 に無い")
        want = {"VDD_LVDS": "+5V", "GND": "GND"}.get(s)
        if want and j1[str(n)] != want:
            errs.append(f"J1.{n} ({s}) が {j1[str(n)]}")
    if sorted(J1_DSUB) != list(range(1, 16)):
        errs.append("J1 の 15 本が揃っていない")
    # 1 ピンだけのネット (つなぎ忘れ) は、テストポイントの GND 以外に無いこと
    for net, pins in N.items():
        if len(pins) < 2:
            errs.append(f"ネット {net} のピンが 1 つだけ: {pins}")
    return errs


if __name__ == "__main__":
    e = check()
    for x in e:
        print("NG", x)
    N = nets()
    print(f"部品 {len(PARTS)}、ネット {len(N)}、照合 {'OK' if not e else 'NG ' + str(len(e))}")
    for a, b in PAIRS:
        print(f"  {a}: {N[a]}   {b}: {N[b]}")
    print("配線 (J10 → J1):")
    for n, s in J1_DSUB.items():
        print(f"  J1.{n:<2} {s:<12} ← J10 {', '.join(map(str, j10_pins_of(s)))}")
