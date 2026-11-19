#!/usr/bin/env python3
"""回路図のネットリストを、仕様から書き起こした接続表と照合する。

    python3 tools/check_netlist.py debix

接続表は docs/pinmap-*.md と各 IC のデータシートのピン番号から書いたもので、
回路図を生成するスクリプトのネット名は参照しない。ホストのピンから IC の
ピンまでが実際につながっているかを確かめる。

直列抵抗 (0 Ω、27 Ω、33 Ω) と、既定で閉じているはんだジャンパは導通として扱う。
"""
import sys
from collections import defaultdict
from pathlib import Path

from netlist import export_netlist, read_netlist

ROOT = Path(__file__).resolve().parent.parent
SERIES_VALUES = {"0", "27", "33"}
OPENED = {"JP2", "JP3"}          # 両側を別々に照合したいジャンパ (導通として扱わない)

# ADC モジュール (パッド番号はモジュールの PcbLib のもの)
AIN_P = {0: 5, 1: 8, 2: 9, 3: 12, 4: 14, 5: 16, 6: 1, 7: 3}
AIN_GND = {0: 6, 1: 7, 2: 10, 3: 11, 4: 13, 5: 15, 6: 2, 7: 4}
# TIC12400-Q1 の IN0〜IN23 のピン番号 (データシート SCPS260 の DCP パッケージ)
TIC_IN = [13, 14, 25, 26, 27, 29, 30, 31, 32, 33, 34, 35, 36, 1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12]
# メインコネクタ: スイッチ入力 0〜18 の端子番号
SW_PIN = [41, 17, 42, 18, 43, 19, 44, 20, 45, 21, 46, 22, 47, 23, 48, 24, 49, 25, 50]

COMMON = [
    # 電源
    ("GND", "J901.26 J901.27 J901.28 U102.3 U102.9 U102.11 U201.4 U301.2 U401.2 U501.48 U601.19 U701.9 U701.28 "
            "J901.15 J901.16 J901.30 J901.31 J901.40 J501.A1 J502.2 D301.3 D401.3 D502.2 C507.2"),
    ("12V (保護後)", "Q101.5 U101.4 FB101.1 U701.37 U701.38"),
    ("降圧 IC の入力", "FB101.2 U102.8 U102.12 D102.1"),
    ("5V", "U102.1 U201.7 U201.8 U202.1 U301.3 U401.3 U601.31 U601.32"),
    ("3V3", "U201.1 U201.2 U203.1 U301.5 U401.5 U501.33 U501.34 U601.17 U601.18 U701.19"),
    ("12V 入力", "J901.1 J901.2 J901.3 F101.1"),
    ("センサ用 5V", "U202.6 J901.5"),
    ("外部向け 3V3", "U203.6 J901.6"),
    # CAN
    ("CAN1 H", "U301.7 D301.1 J901.7"), ("CAN1 L", "U301.6 D301.2 J901.32"),
    ("CAN2 H", "U401.7 D401.1 J901.8"), ("CAN2 L", "U401.6 D401.2 J901.33"),
    # ADC とスイッチ IC の SPI
    ("ADC・SW SCLK", "U601.24 U701.16"), ("ADC・SW MOSI", "U601.26 U701.17"),
    ("ADC・SW MISO", "U601.22 U701.18"),
    # GNSS
    ("GNSS アンテナ", "J502.1 U501.2"),
    ("GNSS バックアップ", "BT501.1 U501.36 C507.1"),
    ("GNSS UART2 TX", "U501.27 J901.4"),
    ("GNSS UART2 RX (外部)", "J901.29 R515.1"),
    ("GNSS RXD2 (ホストは 1 kΩ、外部は 100 Ω 経由)", "U501.26 R515.2 R516.2"),
    ("USB D+", "J501.A6 J501.B6 U503.5 U501.40"), ("USB D-", "J501.A7 J501.B7 U503.3 U501.39"),
    ("USB VBUS", "J501.A4 J501.A9 J501.B4 J501.B9 D502.1 R517.1"), ("USB VBUS after 10 R", "R517.2 C503.1 U502.1"), ("V_USB", "U502.5 U501.38"),
]
# メインコネクタ: AIN_0P〜3P は上段 6〜9、AIN_4P〜7P は下段 31〜34
COMMON += [(f"AIN_{ch}P", f"U601.{AIN_P[ch]} J901.{11 + ch if ch < 4 else 32 + ch}") for ch in range(8)]
# AIN_xGND はモジュール直近で GND
COMMON += [("GND", " ".join(f"U601.{AIN_GND[ch]}" for ch in range(8)))]
COMMON += [(f"SW{i}", f"U701.{TIC_IN[i]} J901.{SW_PIN[i]}") for i in range(len(SW_PIN))]

EXPECT = {
    "debix": ("debix/debix-hat.kicad_sch", COMMON + [
        # J1 は DEBIX の J2 と同じピン番号 (docs/pinmap-debix.md)
        # COMMON と同じ名前の行は、その行にピンを足す
        ("GND", "J1.5 J1.7 J1.39 J1.40 U801.5"),
        ("5V", "J1.6 J1.8"),
        ("3V3", "U801.6"),   # RV-3032-C7: 1 VBACKUP、2 SDA、3 INT、4 EVI、5 VSS、6 VDD、7 CLKOUT、8 SCL
        ("Linux コンソール RX", "J1.9 J3.3"), ("Linux コンソール TX", "J1.11 J3.2"),
        ("ONOFF", "J1.10 J901.34"), ("SYS_nRST", "J1.12 J901.10"),
        ("GNSS UART2 TX", "J1.13"), ("UART3 TX → R516 (1 kΩ)", "J1.15 R516.1"),
        ("ADC CS", "J1.14 U601.23"), ("ADC・SW MOSI", "J1.16"),
        ("ADC・SW MISO", "J1.18"), ("ADC・SW SCLK", "J1.20"),
        ("M7 コンソール RX", "J1.17 J3.6"), ("M7 コンソール TX", "J1.19 J3.5"),
        ("I2C4 SCL", "J1.21 U801.8"), ("I2C4 SDA", "J1.23 U801.2"),
        ("スイッチ IC CS", "J1.22 U701.15"), ("スイッチ IC INT", "J1.25 U701.24"),
        ("ECSPI2 MOSI", "J1.24 U501.43"), ("ECSPI2 MISO", "J1.26 U501.42"),
        ("ECSPI2 SCLK", "J1.28 U501.45"), ("GNSS CS", "J1.29 U501.44"),
        ("余り GPIO3_IO20", "J1.27 J901.9"),
        ("GNSS RESET", "J1.30 U501.49"), ("GNSS EXTINT", "J1.32 U501.51"),
        ("CAN1 TXD", "J1.31 U301.1"), ("CAN1 RXD", "J1.33 U301.4"),
        ("CAN2 TXD", "J1.35 U401.1"), ("CAN2 RXD", "J1.37 U401.4"),
        ("RTC INT", "J1.34 U801.3"),
        # 36・38 番は既定で閉じたジャンパ JP2・JP3 を通って PPS につながる。J4 はその J2 側 (バックライト用)
        ("PPS", "U501.53 JP1.3 JP2.1 JP3.1"),
        ("J2 36 番 → J4", "J1.36 J4.1 JP2.2"), ("J2 38 番 → J4", "J1.38 J4.2 JP3.2"),
        ("RTC バックアップ", "U801.1 R801.1"),
    ]),
    "rpi5": ("rpi5/rpi5-hat.kicad_sch", COMMON + [
        # J1 は Raspberry Pi の 40 ピンヘッダ (docs/pinmap-rpi5.md)
        ("GND", "J1.6 J1.9 J1.14 J1.20 J1.25 J1.30 J1.34 J1.39 U1001.7 U1002.7 Y1001.2 U1.4"),
        ("5V", "J1.2 J1.4"),
        ("3V3", "U1001.14 U1002.14 Y1001.4"),
        ("Pi の 3.3V (ID EEPROM 用)", "J1.1 U1.8"),
        ("ID_SD", "J1.27 U1.5"), ("ID_SC", "J1.28 U1.6"),
        ("余り GPIO2", "J1.3 J901.9"), ("余り GPIO3", "J1.5 J901.34"),
        ("余り GPIO12", "J1.32 J901.10"), ("余り GPIO16", "J1.36 J901.35"),
        ("GNSS CS", "J1.7 U501.44"), ("SPI3 SCLK", "J1.26 U501.45"),
        ("SPI3 MISO", "J1.29 U501.42"), ("SPI3 MOSI", "J1.31 U501.43"),
        ("UART0 TX → R516 (1 kΩ)", "J1.8 R516.1"), ("GNSS UART2 TX", "J1.10"),
        ("GNSS RESET", "J1.13 U501.49"), ("GNSS EXTINT", "J1.15 U501.51"), ("PPS", "J1.16 U501.53"),
        ("CAN0 CS", "J1.12 U1001.13"), ("CAN1 CS", "J1.11 U1002.13"),
        ("CAN0 INT", "J1.22 U1001.4"), ("CAN1 INT", "J1.18 U1002.4"),
        ("SPI1 MISO", "J1.35 U1001.12 U1002.12"), ("SPI1 MOSI", "J1.38 U1001.11 U1002.11"),
        ("SPI1 SCLK", "J1.40 U1001.10 U1002.10"),
        ("CAN0 TXD", "U1001.1 U301.1"), ("CAN0 RXD", "U1001.2 U301.4"),
        ("CAN1 TXD", "U1002.1 U401.1"), ("CAN1 RXD", "U1002.2 U401.4"),
        ("40 MHz", "Y1001.3 U1001.6 U1002.6"),
        ("ADC・SW MOSI", "J1.19"), ("ADC・SW MISO", "J1.21"), ("ADC・SW SCLK", "J1.23"),
        ("ADC CS", "J1.24 U601.23"),
        ("スイッチ IC INT", "J1.33 U701.24"), ("スイッチ IC CS", "J1.37 U701.15"),
    ]),
}


def merged_nets(comps, pad_net):
    """直列抵抗と閉じたジャンパをまたいでネットをまとめ、{ネット名: 代表名} を返す。"""
    parent = {}

    def find(n):
        parent.setdefault(n, n)
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for ref, comp in comps.items():
        closed = "Bridged" in comp["footprint"] and ref not in OPENED
        series = ref.startswith("R") and comp["value"] in SERIES_VALUES
        if (closed or series) and (ref, "1") in pad_net and (ref, "2") in pad_net:
            parent[find(pad_net[(ref, "1")])] = find(pad_net[(ref, "2")])
    return find


def check(target):
    schematic, table = EXPECT[target]
    comps, pad_net = read_netlist(export_netlist(ROOT / schematic))
    find = merged_nets(comps, pad_net)
    rows = defaultdict(list)
    for label, pins in table:
        rows[label] += pins.split()
    problems, owner = [], defaultdict(list)
    for label, pins in rows.items():
        nets = {}
        for pin in pins:
            ref, num = pin.split(".", 1)
            if (ref, num) not in pad_net:
                problems.append(f"{label}: {pin} がネットリストに無い")
            else:
                nets[pin] = find(pad_net[(ref, num)])
        if len(set(nets.values())) > 1:
            problems.append(f"{label}: つながっていない {nets}")
        for net in set(nets.values()):
            owner[net].append(label)
    # 別々の行に書いた信号が同じネットになっていたら短絡
    for net, labels in owner.items():
        if len(labels) > 1:
            problems.append(f"短絡の疑い: {labels} が同じネット {net}")
    pins = sum(len(v) for v in rows.values())
    print(f"{target}: {len(rows)} 信号・{pins} ピンを照合、問題 {len(problems)} 件")
    for line in problems:
        print("   ", line)
    return not problems


if __name__ == "__main__":
    results = [check(target) for target in (sys.argv[1:] or list(EXPECT))]
    sys.exit(0 if all(results) else 1)
