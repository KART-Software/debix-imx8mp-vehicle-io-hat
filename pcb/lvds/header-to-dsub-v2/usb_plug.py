"""USB の小基板 (基板そのものを USB 2.0 の A のオスにする) の寸法と足跡。gen_sch.py と gen_pcb.py が読む。

DEBIX の USB-A のメス (2 段の下の段) に、基板の舌を直に挿す。金属のシェルは無い。舌の表 (端子の面) がメスの舌の
接点に当たる。基板は 1.6 mm なので、舌の裏に 0.5 mm ほどの樹脂の板を貼って厚さを合わせる (メスのすき間は約 2.3 mm)。

座標は小基板の座標 (u, v)。原点は舌の付け根の中心 (= 挿したときのメスの口の面)、v が挿す向き (舌の先が +v)、
u は端子の面を手前・舌の先を上にして見たときの右。

出典:
- USB 2.0 の規格 図 6-9 (Series "A" Plug Interface): 端子の中心 ±1.0 (D−・D+)・±3.5 (VBUS・GND)、幅 1.00、シェルの幅 12.00。
  端子の先は舌の先から 1.24 (VBUS・GND)・2.24 (D−・D+)、後ろの端は 8.65。端子の面を手前・舌の先を上にして左から 1〜4 番
- USB 3.0 の規格 図 5-1: メス (DEBIX のメスは 3.0) の舌の先の側に SuperSpeed の平らな接点が 5 本 (中心 0・±2.0・±4.0) あり、
  挿し切ったとき基板の舌の先から 6.5〜8.05 mm の所に来る。規格のオスは端子が樹脂より低いので触れないが、基板の銅は
  出っ張るので、端子はその手前 (6.3 mm) で終え、そこから口の面までは接点のあいだを通る細い線 (レジストの下) にする。
  メスの 2.0 のばねが当たるのは舌の先から約 4.15 mm
"""
TONGUE_W = 12.0                  # 舌の幅
DEPTH = 8.99                     # 舌の長さ = DEBIX の公式の STEP のメスの口の奥行き。実物は 9.1 mm (2026-12-25 に測定) なので肩で止まる
STRIP = 3.0                      # 口の外に残る帯の奥行き (口の面から箱の東の壁まで 4.4 mm)
STRIP_W = 15.0                   # 帯の幅。舌より両側に 1.5 mm 広い肩が口の面に当たって、奥行きが決まる
CHAMFER = 0.6                    # 舌の先の角
# 端子。舌の先を上にして左から (ピン番号, 中心の u, 舌の先から端子の先まで, 長さ)
FINGER_W = 1.0
FINGER_END = 6.3                 # 端子の後ろの端 (舌の先から)。SuperSpeed の接点 (6.5 mm から) の手前
FINGERS = [("1", -3.5, 1.24, FINGER_END - 1.24), ("2", -1.0, 2.0, FINGER_END - 2.0),
           ("3", 1.0, 2.0, FINGER_END - 2.0), ("4", 3.5, 1.24, FINGER_END - 1.24)]
LANE_U = {"1": -3.0, "2": -1.0, "3": 1.0, "4": 3.0}   # 端子から口の面までの線の u (SuperSpeed の接点のあいだ)
WIRE_V = -STRIP / 2              # 線の穴の列 (帯の中央)
WIRE_PITCH = 2.54


def fingers():
    """[(ピン番号, u, v0, v1)]。v0 が口の面の側、v1 が舌の先の側"""
    return [(pin, u, DEPTH - tip - length, DEPTH - tip) for pin, u, tip, length in FINGERS]


def wire_holes():
    """[(ピン番号, u, v)]。端子と同じ並び (線が交差しない)"""
    us = [(-1.5 + i) * WIRE_PITCH for i in range(4)]
    return [(pin, u, WIRE_V) for (pin, _, _, _), u in zip(sorted(FINGERS, key=lambda f: f[1]), us)]


def outline():
    """小基板の外形 (u, v)、反時計回り。帯の後ろの縁 (v = −STRIP) から"""
    w, s = TONGUE_W / 2, STRIP_W / 2
    return [(-s, -STRIP), (s, -STRIP), (s, 0.0), (w, 0.0), (w, DEPTH - CHAMFER), (w - CHAMFER, DEPTH),
            (-w + CHAMFER, DEPTH), (-w, DEPTH - CHAMFER), (-w, 0.0), (-s, 0.0)]


def footprint_text():
    """J3 の足跡 (.kicad_mod)。足跡の座標は x = v (舌の先が +x)、y = u (KiCad の y は下向き)"""
    pads = []
    for pin, u, v0, v1 in fingers():
        pads.append(f'\t(pad "{pin}" smd rect (at {(v0 + v1) / 2:.3f} {u:.3f}) (size {v1 - v0:.3f} {FINGER_W:.3f}) '
                    f'(layers "F.Cu" "F.Mask"))')
    pts = " ".join(f"(xy {v:.3f} {u:.3f})" for u, v in outline())
    return ('(footprint "USB_A_PCB_Plug"\n\t(version 20241229)\n\t(generator "usb_plug.py")\n\t(layer "F.Cu")\n'
            '\t(descr "USB 2.0 Type-A plug made of the PCB itself, four fingers, no shell")\n'
            '\t(property "Reference" "REF**" (at 4.5 -7.2 0) (layer "F.SilkS") (effects (font (size 0.8 0.8) (thickness 0.12))))\n'
            '\t(property "Value" "USB_A_PCB_Plug" (at 4.5 7.2 0) (layer "F.Fab") (effects (font (size 0.8 0.8) (thickness 0.12))))\n'
            '\t(attr smd exclude_from_pos_files)\n'
            f'\t(fp_poly (pts {pts}) (stroke (width 0.1) (type solid)) (fill no) (layer "F.Fab"))\n'
            + "\n".join(pads) + "\n)\n")
