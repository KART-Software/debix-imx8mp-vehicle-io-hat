"""LVDS D-sub 基板 v2 (HAT の J5 → この基板 → 横向きの DE-15) の部品と接続。唯一の元。

HAT の上面に出た J5 のピン (DEBIX の J10 の 1〜18 番。液晶の 5 V、GND、LVDS0 の 5 対) に、2 × 10・2.00 mm の
ソケット (J1、HAT の側の面。余りの 1 列は空き) で直に挿し、横向きの DE-15 のメス (J2、ふたの側の面) に出す。フラットケーブルは使わない。
DE-15 のピンの割り当ては、パネルの側の LVDS 変換基板 (../dsub-to-lcd-v1) の J1 (DE-15 オス) と同じで、DE-15 の
延長ケーブル (オス・メス) でつなぐ。部品はコネクタ 2 つだけで、信号はそのまま通す。

gen_sch.py (回路図) と gen_pcb.py (基板) はどちらもここを読む。直接 KiCad のファイルを編集しない。
`python3 design.py` で照合する。

出典:
- DEBIX Infinity User Manual v1.11 §2.3.4.2 表 5 (J10、2×15、2.0 mm) — ../dsub-to-lcd-v1/design.py の J10
- DE-15 のピンの割り当て — ../dsub-to-lcd-v1/design.py の J1_DSUB
- HAT の J5 (Samtec SQT-109-03-L-D を裏から挿した足。0.50 mm 角、HAT の上面に 3.68 mm 出る。足は錫めっき)
  — docs/design-hat-v1.md「LVDS の貫通ソケット J5」、Samtec の図面 SQT-1XX-XX-XXX-X-XXX
- Sullins NPPN102AFCN-RC (2.00 mm、2 × 10、スルーホールのソケット。本体の高さ 4.30 mm・幅 4.00 mm・長さ 20.60 mm、
  足 2.40 mm、穴 Ø0.80、接点は入口から約 1.45 mm、相手は 0.50 mm 角のピン) — Sullins の図面 10497 rev H
- Amphenol ICC (FCI) ICD15S13E4GX00LF (DE-15 メス、横向き、4-40 UNC のねじ受け・金具・基板への爪つき)。
  図面 C-CD-0019 rev C: つばの前面からピンの列まで 8.89 / 11.43 / 13.97 mm、爪の穴は 11.43 mm の線上で 24.99 mm 間隔 (Ø3.2)、
  つばの幅 30.81 mm、基板の面からの高さ 12.58 mm、口の中心は基板の面から 6.30 mm、本体の後ろの端 15.53 mm、
  D 形の口はつばの前面から 6.17 mm、足は基板の面から 3.18 mm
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


J5_PINS = range(1, 19)             # HAT の J5 に出ている J10 のピン (1〜18 番)
J1_NC = (19, 20)                   # 2 × 10 のソケットの余りの 1 列 (17・18 番の西隣)。HAT に相手のピンは無い。穴だけあける


def j1_pins():
    """J1 (ソケット) のピン n = HAT の J5 の n 番 = J10 の n 番"""
    pins = {str(n): net_of_signal(J10[n]) for n in J5_PINS}
    pins.update({str(n): None for n in J1_NC})
    return pins


# USB の小基板: USB 2.0 の A のピン番号 → ネット。J3 (基板の端子) と J4 (線の穴) は同じ番号どうしがつながる
USB = {"1": "USB_VBUS", "2": "USB_DM", "3": "USB_DP", "4": "USB_GND"}


def j2_pins():
    pins = {str(n): net_of_signal(s) for n, s in DSUB.items()}
    pins["SH"] = "GND"                 # 取り付けの 2 つの穴 (スペーサとボードロック) は GND
    return pins


PARTS = [
    part("J1", "lvds_dsub:HAT_J5", "HAT J5",
         "Connector_PinSocket_2.00mm:PinSocket_2x10_P2.00mm_Vertical", j1_pins(),
         mpn="Sullins NPPN102AFCN-RC",
         note="2.00 mm 2x10 through-hole socket on the HAT-facing (bottom) side. Plugs onto the 18 J5 pins of the HAT "
              "(3.68 mm long, 0.50 mm square); pins 19 and 20 (west end) have no mating pin and no net. "
              "Board sits 5.0 mm above the HAT"),
    part("J2", "lvds_dsub:DEBIX_DE15F", "DEBIX LVDS0",
         "Connector_Dsub:DSUB-15-HD_Socket_Horizontal_P2.29x2.54mm_EdgePinOffset8.35mm_Housed_MountingHolesOffset10.89mm",
         j2_pins(),
         mpn="Amphenol ICD15S13E4GX00LF",
         note="DE-15 female, right angle, 4-40 UNC threaded inserts, metal bracket with harpoon board locks. Hand-solder, "
              "then trim the tails flush. Same pinout as the LVDS adapter J1 (male)"),
    # USB の小基板 (同じ 1 枚につないで発注し、割って使う。D-sub の側とは電気的につながない)
    part("J3", "lvds_dsub:USB_A_PCB_PLUG", "USB-A plug (PCB)", "lvds_dsub:USB_A_PCB_Plug", dict(USB),
         note="USB 2.0 Type-A plug made of the board itself: four ENIG fingers on the top side of a 12.0 mm wide tongue. "
              "Board is 1.6 mm, so glue a 0.5 mm plastic shim on the back of the tongue. No copper on the back of the tongue"),
    part("J4", "lvds_dsub:USB_WIRES", "USB wires", "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical", dict(USB),
         note="Four wire holes (2.54 mm pitch) on the strip that stays outside the receptacle. Solder the wires to the modem here"),
    # 基板の取り付け穴 (HAT の北東の取付穴に 5.0 mm のスペーサで共締め、M2.5)
    part("H1", "Mechanical:MountingHole", "M2.5", "MountingHole:MountingHole_2.7mm_M2.5", {}),
]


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
        j10_pins = [p for p, s in J10.items() if s == sig and p in J5_PINS]
        if not j10_pins:
            errs.append(f"J2.{n}: {sig} は J5 に出ている J10 のピンに無い")
        for p in j10_pins:
            if j1[str(p)] != want:
                errs.append(f"J1.{p} ({sig}) が {j1[str(p)]}、J2.{n} は {want}")
    if sorted(DSUB) != list(range(1, 16)):
        errs.append("J2 の 15 本が揃っていない")
    if sorted(int(n) for n in j1) != list(J5_PINS) + list(J1_NC):
        errs.append("J1 の 20 本 (J5 の 18 本と余りの 2 本) が揃っていない")
    if any(j1[str(n)] is not None for n in J1_NC):
        errs.append("J1 の余りのピン (19・20 番) にネットがある")
    if any(j1[str(n)] is None for n in J5_PINS):
        errs.append("J1 につながないピンがある (1〜18 番は全部 5 V・GND・LVDS0)")
    # LVDS の 10 本は J1 と J2 の 1 本ずつ、5 V と GND は両方にある
    N = nets()
    for a, b in PAIRS:
        for net in (a, b):
            refs = sorted(r for r, _ in N.get(net, []))
            if refs != ["J1", "J2"]:
                errs.append(f"{net} の端が J1・J2 の 1 本ずつでない: {N.get(net)}")
    for pin, net in USB.items():
        if sorted(N.get(net, [])) != [("J3", pin), ("J4", pin)]:
            errs.append(f"{net} が J3 と J4 の {pin} 番どうしでない: {N.get(net)}")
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
        print(f"  J2.{n:<2} {s:<12} ← J1 {', '.join(str(p) for p, x in J10.items() if x == s and p in J5_PINS)}")
