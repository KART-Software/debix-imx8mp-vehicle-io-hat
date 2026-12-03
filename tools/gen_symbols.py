#!/usr/bin/env python3
"""lib/hat.kicad_sym と lib/hat_modules.kicad_sym を生成する。

標準ライブラリに無い IC のシンボルを、データシートのピン表から機械的に作る。
ピンの並びは回路図で周辺部品を線でつなぎやすいように決めてある (たとえば、プルアップを
付けるピンは上の段、コンデンサをぶら下げるピンは下の段)。ピン番号や並びを直すときは
PARTS を編集して再実行する:

    python3 tools/gen_symbols.py

ピン表の出典:
  LM61460-Q1    TI SNVSB70F  表 7-1
  TPS7A8101     TI SBVS179B  DRB パッケージ
  TPS2553       TI のデータシート、DBV (SOT-23-6) の列
  TLE4250-2G    Infineon TLE4250-2 データシート Rev. 1.0 の 3.2 節 (PG-SCT595-5)。v2 の基板で使う
  CH334P        WCH CH334/CH335 データシート V2.91 の図 1-1 (QFN16_3x3)。17 番は底のパッド (GND)。v2 の基板で使う
  CH342F        WCH CH342 データシート 1E の 4 章 (QFN24_4X4)。25 番は底のパッド (GND)。v2 の基板で使う
  TCAN1044A-Q1  TI SLLSFJ3D  表 5-1 (5 番ピンが VIO の「V」付き品)
  TIC12400-Q1   TI SCPS260C  DCP (HTSSOP-38)
  ADS8688A      TI SBAS680  DBT (TSSOP-38) のピン表。KiCad 標準の Analog_ADC:ADS8688 と同じ番号 (35 番は A 付きの品では ALARM)。v2 の基板で使う
  MCP2518FD     Microchip DS20006027、VDFN-14 (KiCad 標準シンボルと同じピン番号)
  ADS8688A モジュール  github.com/ORyomei/ads8688a-module の PcbLib のパッド番号と、
                       モジュール基板 (PcbDoc) で各パッドの下にある信号
  RV-3032-C7    Micro Crystal RV-3032-C7 データシートのブロック図 (KiCad の RV-3028-C7 の記号を写し、
                ピンの番号だけ付け替える。外形とピンの位置は同じなので、回路図の線はそのまま)
"""
import re
import subprocess
from pathlib import Path

GRID = 2.54
PIN_LEN = 2.54
FONT = "(effects (font (size 1.27 1.27)))"

AIN = [("5", "AIN_0P"), ("6", "AIN_0GND"), ("8", "AIN_1P"), ("7", "AIN_1GND"),
       ("9", "AIN_2P"), ("10", "AIN_2GND"), ("12", "AIN_3P"), ("11", "AIN_3GND"),
       ("14", "AIN_4P"), ("13", "AIN_4GND"), ("16", "AIN_5P"), ("15", "AIN_5GND"),
       ("1", "AIN_6P"), ("2", "AIN_6GND"), ("3", "AIN_7P"), ("4", "AIN_7GND")]

# 各ピン: (番号, 名前, 電気的種別)。None は 1 段ぶんの空き。
PARTS = [
    {
        "name": "LM61460",
        "value": "LM61460AASQRJRRQ1",
        "footprint": "hat:Texas_RJR0014A_VQFN-HR-14_4.0x3.5mm",
        "datasheet": "https://www.ti.com/lit/ds/symlink/lm61460-q1.pdf",
        "description": "3-V to 36-V, 6-A low-EMI synchronous step-down converter, VQFN-HR-14",
        "left": [("8", "VIN1", "power_in"), ("12", "VIN2", "power_in"), None, None,
                 ("7", "EN/SYNC", "input"), None, None, None, None, None,
                 ("1", "BIAS", "power_in"), None, ("6", "RT", "passive")],
        "right": [("10", "SW", "output"), None, ("14", "CBOOT", "passive"), None, None,
                  ("13", "RBOOT", "passive"), None, None, ("5", "PGOOD", "open_collector"), None,
                  ("4", "FB", "input"), None, ("2", "VCC", "power_out")],
        "bottom": [("3", "AGND", "power_in"), ("9", "PGND1", "power_in"), ("11", "PGND2", "power_in")],
    },
    {
        "name": "TPS7A8101DRB",
        "value": "TPS7A8101DRB",
        "footprint": "Package_DFN_QFN:Texas_DRB0008A",
        "datasheet": "https://www.ti.com/lit/ds/symlink/tps7a8101.pdf",
        "description": "1-A low-noise high-PSRR adjustable LDO, SON-8 3x3 mm",
        "left": [("8", "IN", "power_in"), ("7", "IN", "passive"), None,
                 ("5", "EN", "input"), None, None, ("6", "NR", "passive")],
        "right": [("1", "OUT", "power_out"), ("2", "OUT", "passive"), None, None,
                  ("3", "FB", "input")],
        "bottom": [("4", "GND", "power_in"), ("9", "EP", "passive")],
    },
    {
        "name": "TPS2553DBV",
        "value": "TPS2553DBVR",
        "footprint": "Package_TO_SOT_SMD:SOT-23-6",
        "datasheet": "https://www.ti.com/lit/ds/symlink/tps2553.pdf",
        "description": "Adjustable current-limited power switch, active-high enable, SOT-23-6",
        "left": [("1", "IN", "power_in"), None, ("3", "EN", "input"), None, None, ("5", "ILIM", "passive")],
        "right": [("4", "~{FAULT}", "open_collector"), None, None, ("6", "OUT", "power_out")],
        "bottom": [("2", "GND", "power_in")],
    },
    {
        # ピン番号は Infineon のデータシート (Rev. 1.0、2007-07) の 3.2 節: 1 ADJ/EN、2・5 GND、3 I、4 Q。v2 の基板で使う
        "name": "TLE4250-2G",
        "value": "TLE4250-2G",
        "footprint": "hat:Infineon_PG-SCT595-5",
        "datasheet": "https://www.infineon.com/dgdl/Infineon-TLE4250-2-DS-v01_00-EN.pdf",
        "description": "50 mA voltage tracking regulator, output short-circuit proof to ground and battery, PG-SCT595-5",
        "left": [("3", "I", "power_in"), None, ("1", "ADJ/EN", "input")],
        "right": [("4", "Q", "power_out")],
        "bottom": [("2", "GND", "power_in"), ("5", "GND", "power_in")],
    },
    {
        # ピン番号は WCH のデータシート V2.91 の図 1-1 (CH334P)。v2 の基板で使う
        "name": "CH334P",
        "value": "CH334P",
        "footprint": "Package_DFN_QFN:WCH_QFN-16-1EP_3x3mm_P0.5mm_EP1.8x1.8mm",
        "datasheet": "https://www.wch.cn/downloads/CH334DS1_PDF.html",
        "description": "USB 2.0 high-speed 4-port hub controller (MTT), internal 3.3 V regulator, QFN-16 3x3 mm",
        "left": [("12", "DPU", "bidirectional"), ("11", "DMU", "bidirectional"), None, None,
                 ("2", "XI", "input"), None, ("1", "XO", "output"), None, None,
                 ("13", "~{RESET}/CDP", "input"), ("14", "PGANG", "bidirectional")],
        "right": [("10", "DP1", "bidirectional"), ("9", "DM1", "bidirectional"), None,
                  ("8", "DP2", "bidirectional"), ("7", "DM2", "bidirectional"), None,
                  ("6", "DP3", "bidirectional"), ("5", "DM3", "bidirectional"), None,
                  ("4", "DP4", "bidirectional"), ("3", "DM4", "bidirectional")],
        "top": [("15", "V5", "power_in"), None, None, ("16", "VDD33", "power_out")],
        "bottom": [("17", "GND", "power_in")],
    },
    {
        # ピン番号は WCH のデータシート 1E の 4 章 (QFN24 の列)。v2 の基板で使う
        "name": "CH342F",
        "value": "CH342F",
        "footprint": "Package_DFN_QFN:QFN-24-1EP_4x4mm_P0.5mm_EP2.6x2.6mm",
        "datasheet": "https://www.wch.cn/downloads/CH342DS1_PDF.html",
        "description": "USB 2.0 full-speed to dual UART bridge, separate I/O supply (VIO 1.8-5 V), no crystal, QFN-24 4x4 mm",
        "left": [("3", "UD+", "bidirectional"), ("4", "UD-", "bidirectional"), None, None,
                 ("8", "VBUS", "input"), None, None, ("9", "~{RST}", "input")],
        "right": [("21", "TXD0", "output"), ("20", "RXD0", "input"), ("19", "~{RTS0}", "output"), ("18", "~{CTS0}", "input"),
                  ("23", "~{DTR0}", "output"), ("22", "~{DSR0}", "input"), ("24", "~{DCD0}", "input"), ("1", "~{RI0}", "input"), None,
                  ("13", "TXD1", "output"), ("12", "RXD1", "input"), ("11", "~{RTS1}", "output"), ("10", "~{CTS1}", "input"),
                  ("15", "~{DTR1}", "output"), ("14", "~{DSR1}", "input"), ("16", "~{DCD1}", "input"), ("17", "~{RI1}", "input")],
        "top": [("7", "VDD5", "power_in"), None, ("6", "V3", "power_out"), None, ("5", "VIO", "power_in")],
        "bottom": [("2", "GND", "power_in"), ("25", "GND", "passive")],
    },
    {
        "name": "TCAN1044AV",
        "value": "TCAN1044AVDDFRQ1",
        "footprint": "Package_TO_SOT_SMD:Texas_DDF0008A_SOT-8_1.6x2.9mm_P0.65mm",
        "datasheet": "https://www.ti.com/lit/ds/symlink/tcan1044a-q1.pdf",
        "description": "Fault-protected CAN FD transceiver with standby and 1.8-V I/O support, SOT-23-THIN-8",
        "left": [("1", "TXD", "input"), None, ("4", "RXD", "output"), None, None, ("8", "STB", "input")],
        "right": [("7", "CANH", "bidirectional"), None, ("6", "CANL", "bidirectional")],
        "top": [("3", "VCC", "power_in"), None, None, None, ("5", "VIO", "power_in")],
        "bottom": [("2", "GND", "power_in")],
    },
    {
        # 行の並び: 1 チャネルが 4 段 (P、空き 2 段、GND)。P と GND のあいだ (7.62 mm) に 10 nF の記号がちょうど入る
        "name": "ADS8688A",
        "value": "ADS8688AIDBTR",
        "footprint": "Package_SO:TSSOP-38_4.4x9.7mm_P0.5mm",
        "datasheet": "https://www.ti.com/lit/ds/symlink/ads8688a.pdf",
        "description": "8-channel 16-bit 500-kSPS SAR ADC, bipolar inputs from a single 5-V supply, TSSOP-38",
        # 左の列はピン番号の順 (ch0・1・6・7 は P が上、ch2〜5 は GND が上)。抵抗アレイの並びと合う
        "left": [p for k, a in ((0, 16), (1, 18), (2, 20), (3, 22), (4, 24), (5, 26), (6, 12), (7, 14))
                 for p in ((str(a), f"AIN_{k}{'GND' if 2 <= k <= 5 else 'P'}", "passive"), None, None,
                           (str(a + 1), f"AIN_{k}{'P' if 2 <= k <= 5 else 'GND'}", "passive"))]
                + [None, ("10", "AUX_IN", "passive"), ("11", "AUX_GND", "passive")],
        "right": [("38", "~{CS}", "input"), ("37", "SCLK", "input"), ("1", "SDI", "input"), ("36", "SDO", "tri_state"), None,
                  ("2", "~{RST}/~{PD}", "input"), None, None, None, ("3", "DAISY", "input"), None, None, None, None, None,
                  ("35", "ALARM", "output"), None, None, None,
                  ("4", "~{REFSEL}", "input"), None, None, ("5", "REFIO", "passive"), None, None, None, None,
                  ("7", "REFCAP", "passive"), None, None, None, None, None, None, ("6", "REFGND", "power_in")],
        "top": [("9", "AVDD", "power_in"), ("30", "AVDD", "passive"), None, None, None, ("34", "DVDD", "power_in")],
        "bottom": [("8", "AGND", "power_in"), ("28", "AGND", "passive"), ("29", "AGND", "passive"), ("31", "AGND", "passive"),
                   ("32", "AGND", "passive"), None, ("33", "DGND", "power_in")],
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
        "right": [("24", "~{INT}", "open_collector"), None, ("15", "~{CS}", "input"), ("16", "SCLK", "input"),
                  ("17", "SI", "input"), ("18", "SO", "tri_state"), None, None, None,
                  ("20", "CAP_A", "passive"), None, ("23", "CAP_D", "passive"), None,
                  ("22", "CAP_Pre", "passive")],
        "top": [("37", "VS", "power_in"), ("38", "VS", "passive"), None, None, ("19", "VDD", "power_in")],
        "bottom": [("9", "AGND", "power_in"), ("28", "DGND", "power_in"), ("39", "EP", "passive"),
                   ("21", "RESET", "input")],
    },
    {
        "name": "MCP2518FD_QBB",
        "value": "MCP2518FDT-E/QBB",
        "footprint": "Package_DFN_QFN:DFN-14-1EP_3x4.5mm_P0.65mm_EP1.65x4.25mm",
        "datasheet": "https://ww1.microchip.com/downloads/en/DeviceDoc/External-CAN-FD-Controller-with-SPI-Interface-DS20006027B.pdf",
        "description": "External CAN FD controller with SPI interface, VDFN-14",
        "left": [("13", "~{CS}", "input"), None, ("10", "SCK", "input"), ("11", "SDI", "input"), None,
                 ("12", "SDO", "tri_state"), None, None, ("6", "OSC1", "input"), ("5", "OSC2", "output")],
        "right": [("4", "~{INT}", "output"), None, ("1", "TXCAN", "output"), ("2", "RXCAN", "input"), None,
                  ("3", "CLKO/SOF", "output"), ("9", "GPIO0/XSTBY", "bidirectional"),
                  ("8", "GPIO1", "bidirectional")],
        "top": [("14", "VDD", "power_in")],
        "bottom": [("7", "VSS", "power_in"), ("15", "EP", "passive")],
    },
    {
        "lib": "hat_modules",
        "name": "ADS8688A_Module",
        "value": "ADS8688A_Module",
        "footprint": "hat:ADS8688A_Module",
        "datasheet": "https://github.com/ORyomei/ads8688a-module",
        "description": "ADS8688A 8-channel 16-bit 500 kSPS SPI ADC on a 20.32 x 17.78 mm castellated module "
                       "(ORyomei ads8688a-module). Pin numbers = carrier footprint pads: 1-16 analog edge, "
                       "17-32 digital/power edge (counter-clockwise), 33-36 bottom GND lands",
        "left": [(number, name, "passive") for number, name in AIN],
        "right": [("23", "~{CS}", "input"), None, ("24", "SCLK", "input"), ("26", "SDI", "input"),
                  ("22", "SDO", "tri_state"), None, None, ("25", "~{RST}/~{PD}", "input"), None, None,
                  ("27", "DAISY", "input"), None, None, None, ("21", "ALARM", "output")],
        "top": [("31", "5V", "power_in"), ("32", "5V", "power_in"), None, None, None,
                ("17", "3V3", "power_in"), ("18", "3V3", "power_in")],
        "bottom": [("19", "GND", "power_in"), ("20", "GND", "power_in"), ("28", "GND", "power_in"),
                   ("29", "GND", "power_in"), ("30", "GND", "power_in"), ("33", "GND_PAD", "power_in"),
                   ("34", "GND_PAD", "power_in"), ("35", "GND_PAD", "power_in"), ("36", "GND_PAD", "power_in")],
    },
]


# 標準ライブラリの記号を写して、ピンの番号だけ付け替えるもの。numbers は ピン名 → 新しい番号。
STOCK = Path("/usr/share/kicad/symbols")
COPIES = [
    {
        "name": "RV-3032-C7",
        "from": ("Timer_RTC", "RV-3028-C7"),
        "numbers": {"VBACKUP": "1", "SDA": "2", "~{INT}": "3", "EVI": "4", "VSS": "5", "VDD": "6", "CLKOUT": "7", "SCL": "8"},
        "datasheet": "https://www.microcrystal.com/fileadmin/Media/Products/RTC/App.Manual/RV-3032-C7_App-Manual.pdf",
        "description": "Temperature compensated Realtime Clock/Calendar, I2C, backup switchover and trickle charger, "
                       "1.3 V to 5.5 V, MicroCrystal C7",
    },
]


def copied(part):
    lib, name = part["from"]
    text = (STOCK / f"{lib}.kicad_sym").read_text()
    start = text.index(f'(symbol "{name}"')
    depth, end = 0, start
    while True:
        depth += {"(": 1, ")": -1}.get(text[end], 0)
        end += 1
        if depth == 0:
            break
    block = text[start:end].replace(f'"{name}', f'"{part["name"]}')
    block = re.sub(r'\(property "Datasheet" "[^"]*"', f'(property "Datasheet" "{part["datasheet"]}"', block)
    block = re.sub(r'\(property "Description" "[^"]*"', f'(property "Description" "{part["description"]}"', block)

    def renumber(m):
        pin_name = re.search(r'\(name "([^"]+)"', m.group(0)).group(1)
        return re.sub(r'\(number "\d+"', f'(number "{part["numbers"][pin_name]}"', m.group(0))

    block, n = re.subn(r'\(pin \w+ line\n.*?\(number "\d+"', renumber, block, flags=re.S)
    assert n == len(part["numbers"]) == len(set(part["numbers"].values())), part["name"]
    return "\t" + block + "\n"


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
    lib_dir = Path(__file__).resolve().parent.parent / "lib"
    lib_dir.mkdir(exist_ok=True)
    for lib in sorted({part.get("lib", "hat") for part in PARTS}):
        body = ['(kicad_symbol_lib\n\t(version 20241209)\n\t(generator "hat_gen_symbols")\n'
                '\t(generator_version "1")\n']
        for part in PARTS:
            if part.get("lib", "hat") == lib:
                body.append(symbol(part))
                print(f'{lib}:{part["name"]}: {check(part)} pins')
        for part in COPIES:
            if part.get("lib", "hat") == lib:
                body.append(copied(part))
                print(f'{lib}:{part["name"]}: copied from {":".join(part["from"])}, {len(part["numbers"])} pins renumbered')
        body.append(')\n')
        path = lib_dir / f"{lib}.kicad_sym"
        path.write_text("".join(body))
        subprocess.run(["kicad-cli", "sym", "upgrade", str(path)], capture_output=True, check=True)
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
