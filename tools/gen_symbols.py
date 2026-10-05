#!/usr/bin/env python3
"""lib/hat.kicad_sym を生成する。

標準ライブラリに無い IC のシンボルを、データシートのピン表から機械的に作る。
ピン番号を直すときは PARTS を編集して再実行する:

    python3 tools/gen_symbols.py && kicad-cli sym upgrade lib/hat.kicad_sym

ピン表の出典 (いずれも TI のデータシート「Pin Functions」表):
  LM61460-Q1   SNVSB70F  表 7-1
  TPS7A8101    SBVS179B  DRB パッケージ
  TPS2553      DBV (SOT-23-6) の列
  TCAN1044A-Q1 SLLSFJ3D  表 5-1 (5 番ピンが VIO の「V」付き品)
  TIC12400-Q1  SCPS260C  DCP (HTSSOP-38)
"""
from pathlib import Path

GRID = 2.54
PIN_LEN = 2.54
FONT = "(effects (font (size 1.27 1.27)))"

# 各ピン: (番号, 名前, 電気的種別)。None は 1 段ぶんの空き。
PARTS = [
    {
        "name": "LM61460",
        "value": "LM61460AASQRJRRQ1",
        "footprint": "hat:Texas_RJR0014A_VQFN-HR-14_4.0x3.5mm",
        "datasheet": "https://www.ti.com/lit/ds/symlink/lm61460-q1.pdf",
        "description": "3-V to 36-V, 6-A low-EMI synchronous step-down converter, VQFN-HR-14",
        "left": [("8", "VIN1", "power_in"), ("12", "VIN2", "power_in"), None,
                 ("7", "EN/SYNC", "input"), ("6", "RT", "passive"), None,
                 ("1", "BIAS", "power_in")],
        "right": [("10", "SW", "output"), ("14", "CBOOT", "passive"), ("13", "RBOOT", "passive"), None,
                  ("4", "FB", "input"), ("5", "PGOOD", "open_collector"), ("2", "VCC", "power_out")],
        "bottom": [("3", "AGND", "power_in"), ("9", "PGND1", "power_in"), ("11", "PGND2", "power_in")],
    },
    {
        "name": "TPS7A8101DRB",
        "value": "TPS7A8101DRB",
        "footprint": "Package_DFN_QFN:Texas_DRB0008A",
        "datasheet": "https://www.ti.com/lit/ds/symlink/tps7a8101.pdf",
        "description": "1-A low-noise high-PSRR adjustable LDO, SON-8 3x3 mm",
        "left": [("8", "IN", "power_in"), ("7", "IN", "passive"), None,
                 ("5", "EN", "input"), ("6", "NR", "passive")],
        "right": [("1", "OUT", "power_out"), ("2", "OUT", "passive"), None,
                  ("3", "FB", "input")],
        "bottom": [("4", "GND", "power_in"), ("9", "EP", "passive")],
    },
    {
        "name": "TPS2553DBV",
        "value": "TPS2553DBVR",
        "footprint": "Package_TO_SOT_SMD:SOT-23-6",
        "datasheet": "https://www.ti.com/lit/ds/symlink/tps2553.pdf",
        "description": "Adjustable current-limited power switch, active-high enable, SOT-23-6",
        "left": [("1", "IN", "power_in"), None, ("3", "EN", "input"), ("5", "ILIM", "passive")],
        "right": [("6", "OUT", "power_out"), None, ("4", "~{FAULT}", "open_collector")],
        "bottom": [("2", "GND", "power_in")],
    },
    {
        "name": "TCAN1044AV",
        "value": "TCAN1044AVDDFRQ1",
        "footprint": "Package_TO_SOT_SMD:Texas_DDF0008A_SOT-8_1.6x2.9mm_P0.65mm",
        "datasheet": "https://www.ti.com/lit/ds/symlink/tcan1044a-q1.pdf",
        "description": "Fault-protected CAN FD transceiver with standby and 1.8-V I/O support, SOT-23-THIN-8",
        "left": [("1", "TXD", "input"), ("4", "RXD", "output"), None, ("8", "STB", "input")],
        "right": [("7", "CANH", "bidirectional"), ("6", "CANL", "bidirectional")],
        "top": [("3", "VCC", "power_in"), ("5", "VIO", "power_in")],
        "bottom": [("2", "GND", "power_in")],
    },
    {
        "name": "TIC12400-Q1",
        "value": "TIC12400QDCPRQ1",
        "footprint": "Package_SO:HTSSOP-38-1EP_4.4x9.7mm_P0.5mm_EP2.74x4.75mm_ThermalVias",
        "datasheet": "https://www.ti.com/lit/ds/symlink/tic12400-q1.pdf",
        "description": "24-input multiple switch detection interface with ADC and adjustable wetting current, HTSSOP-38",
        "left": [("13", "IN0", "passive"), ("14", "IN1", "passive"), ("25", "IN2", "passive"),
                 ("26", "IN3", "passive"), ("27", "IN4", "passive"), ("29", "IN5", "passive"),
                 ("30", "IN6", "passive"), ("31", "IN7", "passive"), ("32", "IN8", "passive"),
                 ("33", "IN9", "passive"), ("34", "IN10", "passive"), ("35", "IN11", "passive"),
                 ("36", "IN12", "passive"), ("1", "IN13", "passive"), ("2", "IN14", "passive"),
                 ("3", "IN15", "passive"), ("4", "IN16", "passive"), ("5", "IN17", "passive"),
                 ("6", "IN18", "passive"), ("7", "IN19", "passive"), ("8", "IN20", "passive"),
                 ("10", "IN21", "passive"), ("11", "IN22", "passive"), ("12", "IN23", "passive")],
        "right": [("15", "~{CS}", "input"), ("16", "SCLK", "input"), ("17", "SI", "input"),
                  ("18", "SO", "tri_state"), None, ("24", "~{INT}", "open_collector"),
                  ("21", "RESET", "input"), None, ("20", "CAP_A", "passive"),
                  ("23", "CAP_D", "passive"), ("22", "CAP_Pre", "passive")],
        "top": [("37", "VS", "power_in"), ("38", "VS", "passive"), ("19", "VDD", "power_in")],
        "bottom": [("9", "AGND", "power_in"), ("28", "DGND", "power_in"), ("39", "EP", "passive")],
    },
]


def prop(key, value, x, y, hide=False):
    hidden = " (hide yes)" if hide else ""
    return f'\t\t(property "{key}" "{value}" (at {x:.2f} {y:.2f} 0){hidden} {FONT})\n'


def pin(number, name, etype, x, y, angle):
    return (f'\t\t\t(pin {etype} line (at {x:.2f} {y:.2f} {angle}) (length {PIN_LEN})\n'
            f'\t\t\t\t(name "{name}" {FONT})\n'
            f'\t\t\t\t(number "{number}" {FONT})\n\t\t\t)\n')


def symbol(part):
    left, right = part.get("left", []), part.get("right", [])
    top, bottom = part.get("top", []), part.get("bottom", [])
    rows = max(len(left), len(right), 1)
    cols = max(len(top), len(bottom), 1)
    longest = max(len(p[1]) for side in (left, right) for p in side if p)
    half_w = GRID * max(3, round((longest * 2 * 1.1 + 4) / GRID / 2 + 0.5), (cols + 1) // 2 + 1)

    # 上下のピン名は縦書きで本体の内側に伸びるので、そのぶん本体を上下に広げて
    # 左右のピン名と重ならないようにする。
    def pad_rows(pins):
        names = [p[1].replace("~{", "").replace("}", "") for p in pins if p]
        return round((max(len(n) for n in names) * 1.1 + 1.0) / GRID + 0.5) if names else 0

    y_first = GRID * ((rows - 1) // 2)              # 左右 1 段目の Y
    y_last = y_first - GRID * (rows - 1)
    y_top = y_first + GRID * (1 + pad_rows(top))    # 本体の上辺
    y_bot = y_last - GRID * (1 + pad_rows(bottom))  # 本体の下辺

    out = [f'\t(symbol "{part["name"]}"\n',
           '\t\t(pin_names (offset 1.016))\n',
           '\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n',
           prop("Reference", "U", -half_w, y_top + 3 * GRID),
           prop("Value", part["value"], -half_w, y_top + 2 * GRID),
           prop("Footprint", part["footprint"], 0, 0, hide=True),
           prop("Datasheet", part["datasheet"], 0, 0, hide=True),
           prop("Description", part["description"], 0, 0, hide=True),
           f'\t\t(symbol "{part["name"]}_0_1"\n',
           f'\t\t\t(rectangle (start {-half_w:.2f} {y_top:.2f}) (end {half_w:.2f} {y_bot:.2f})\n',
           '\t\t\t\t(stroke (width 0.254) (type default)) (fill (type background)))\n\t\t)\n',
           f'\t\t(symbol "{part["name"]}_1_1"\n']

    def column(pins, x, angle):
        for i, p in enumerate(pins):
            if p:
                out.append(pin(*p, x, y_first - i * GRID, angle))

    def row(pins, y, angle):
        x0 = -GRID * (len(pins) - 1) / 2
        x0 = GRID * round(x0 / GRID)
        for i, p in enumerate(pins):
            if p:
                out.append(pin(*p, x0 + i * GRID, y, angle))

    column(left, -(half_w + PIN_LEN), 0)
    column(right, half_w + PIN_LEN, 180)
    row(top, y_top + PIN_LEN, 270)
    row(bottom, y_bot - PIN_LEN, 90)
    out.append('\t\t)\n\t)\n')
    return "".join(out)


def check(part):
    numbers = [p[0] for side in ("left", "right", "top", "bottom") for p in part.get(side, []) if p]
    dupes = {n for n in numbers if numbers.count(n) > 1}
    assert not dupes, f'{part["name"]}: duplicate pin numbers {sorted(dupes)}'
    expected = {str(n) for n in range(1, len(numbers) + 1)}
    assert set(numbers) == expected, f'{part["name"]}: pin numbers are not 1..{len(numbers)}'
    return len(numbers)


def main():
    lib = Path(__file__).resolve().parent.parent / "lib" / "hat.kicad_sym"
    lib.parent.mkdir(exist_ok=True)
    body = ['(kicad_symbol_lib\n\t(version 20241209)\n\t(generator "hat_gen_symbols")\n\t(generator_version "1")\n']
    for part in PARTS:
        count = check(part)
        body.append(symbol(part))
        print(f'{part["name"]}: {count} pins')
    body.append(')\n')
    lib.write_text("".join(body))
    print(f"wrote {lib}")


if __name__ == "__main__":
    main()
