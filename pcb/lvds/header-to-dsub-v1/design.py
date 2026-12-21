"""LVDS D-sub 基板 (DEBIX Infinity J10 → 30 芯のフラットケーブル → この基板 → DE-15) の部品と接続。唯一の元。

DEBIX の J10 (2×15、2.0 mm) から 30 芯のフラットケーブル (両端 IDC、まっすぐ) で伸ばし、同じ 2×15 の
2.0 mm のボックスヘッダ (J1、裏) で受けて、DE-15 のメス (J2、表) に出す。DE-15 のピンの割り当ては、パネルの
側の LVDS 変換基板 (../dsub-to-lcd-v1) の J1 (DE-15 オス) と同じで、DE-15 の延長ケーブル (オス・メス) で
つなぐ。部品はコネクタ 2 つだけで、信号はそのまま通す。

gen_sch.py (回路図) と gen_pcb.py (基板) はどちらもここを読む。直接 KiCad のファイルを編集しない。
`python3 design.py` で照合する。

出典:
- DEBIX Infinity User Manual v1.11 §2.3.4.2 表 5 (J10、2×15、2.0 mm) — ../dsub-to-lcd-v1/design.py の J10
- DE-15 のピンの割り当て — ../dsub-to-lcd-v1/design.py の J1_DSUB
- NorComp 180-M15-213R911 (DE-15 メス、縦向き、切削の接点。つばの下に 4-40 のスペーサとボードロック、
  つばの上に 4-40 のメスのスクリューロック (外せる))。図面 180-MYY-21YRYYY rev 30: つばの下から基板まで
  5.69 mm (REF)、つばの上 4.80 mm (REF)、接点の脚は本体の下から 6.50 mm、推奨の穴はピン Ø1.09・取り付け Ø3.2 以上
- Würth 625 030 216 21 (WR-BHD、2.00 mm、オスのボックスヘッダ、縦向き、30 ピン)。ピンの範囲 28.0 mm、
  長さ 36.1 mm、全長 37.2 mm (データシート 05-16)
"""
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _adapter():
    """パネルの側の変換基板の design.py (J10 の表と DE-15 の割り当ての元) を別名で読む"""
    spec = importlib.util.spec_from_file_location("adapter_design", HERE.parent / "dsub-to-lcd-v1" / "design.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ADAPTER = _adapter()
J10 = ADAPTER.J10                  # J10 のピン → 信号 (マニュアル 表 5)
DSUB = ADAPTER.J1_DSUB             # DE-15 のピン → J10 の信号 (変換基板の J1 と同じ)
PAIRS = ADAPTER.PAIRS              # 差動対 (N, P) のネット名


def net_of_signal(sig):
    """J10 の信号 → この基板のネット名 (2 つ目の LVDS は使わない = None)"""
    if sig == "VDD_LVDS":
        return "+5V"
    if sig == "GND":
        return "GND"
    if sig.startswith("LVDS0_"):
        return sig.replace("LVDS0_", "LVDS_")
    return None


def part(ref, lib_id, value, footprint, pins, mpn="", note="", dnp=False):
    return {"ref": ref, "lib_id": lib_id, "value": value, "footprint": footprint,
            "pins": pins, "mpn": mpn, "note": note, "dnp": dnp}


def j1_pins():
    """J1 (ボックスヘッダ) のピン n = J10 のピン n (まっすぐのフラットケーブル)"""
    return {str(n): net_of_signal(s) for n, s in J10.items()}


def j2_pins():
    pins = {str(n): net_of_signal(s) for n, s in DSUB.items()}
    pins["SH"] = "GND"                 # 取り付けの 2 つの穴 (スペーサとボードロック) は GND
    return pins


PARTS = [
    part("J1", "lvds_dsub:DEBIX_J10", "DEBIX J10",
         "Connector_PinHeader_2.00mm:PinHeader_2x15_P2.00mm_Vertical", j1_pins(),
         mpn="Wurth 625 030 216 21",
         note="2.00 mm 2x15 shrouded box header, mounted on the bottom side. Straight 30-wire IDC flat cable from DEBIX J10"),
    part("J2", "lvds_dsub:DEBIX_DE15F", "DEBIX LVDS0",
         "Connector_Dsub:DSUB-15-HD_Socket_Vertical_P2.29x1.98mm_MountingHoles", j2_pins(),
         mpn="NorComp 180-M15-213R911",
         note="DE-15 female, vertical, machined contacts. 4-40 spacers with board locks (board side), removable 4-40 "
              "female screwlocks (mating side). Hand-solder. Same pinout as the LVDS adapter J1 (male)"),
]
# 基板の取り付け穴 (四隅、M2。LVDS 変換基板と同じ)
for i in range(1, 5):
    PARTS.append(part(f"H{i}", "Mechanical:MountingHole", "M2", "MountingHole:MountingHole_2.2mm_M2", {}))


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
    j1, j2 = by_ref("J1")["pins"], by_ref("J2")["pins"]
    # DE-15 の各ピンが、J10 のその信号のピンと同じネット
    for n, sig in DSUB.items():
        want = net_of_signal(sig)
        if j2[str(n)] != want:
            errs.append(f"J2.{n} ({sig}) が {j2[str(n)]}、期待は {want}")
        j10_pins = [p for p, s in J10.items() if s == sig]
        if not j10_pins:
            errs.append(f"J2.{n}: {sig} は J10 に無い")
        for p in j10_pins:
            if j1[str(p)] != want:
                errs.append(f"J1.{p} ({sig}) が {j1[str(p)]}、J2.{n} は {want}")
    if sorted(DSUB) != list(range(1, 16)):
        errs.append("J2 の 15 本が揃っていない")
    if sorted(int(n) for n in j1) != list(range(1, 31)):
        errs.append("J1 の 30 本が揃っていない")
    # 2 つ目の LVDS は J1 で終わる (どこにもつながない)
    for p, s in J10.items():
        if s.startswith("LVDS1_") and j1[str(p)] is not None:
            errs.append(f"J1.{p} ({s}) がつながっている")
    # LVDS の 10 本は J1 と J2 の 1 本ずつ、5 V と GND は両方にある
    N = nets()
    for a, b in PAIRS:
        for net in (a, b):
            refs = sorted(r for r, _ in N.get(net, []))
            if refs != ["J1", "J2"]:
                errs.append(f"{net} の端が J1・J2 の 1 本ずつでない: {N.get(net)}")
    for net in ("+5V", "GND"):
        if {r for r, _ in N.get(net, [])} != {"J1", "J2"}:
            errs.append(f"{net} が J1 と J2 の両方にない")
    return errs


if __name__ == "__main__":
    e = check()
    for x in e:
        print("NG", x)
    N = nets()
    print(f"部品 {len(PARTS)}、ネット {len(N)}、照合 {'OK' if not e else 'NG ' + str(len(e))}")
    print("J2 (DE-15) ← J1 (J10 と同じ番号):")
    for n, s in DSUB.items():
        print(f"  J2.{n:<2} {s:<12} ← J1 {', '.join(str(p) for p, x in J10.items() if x == s)}")
