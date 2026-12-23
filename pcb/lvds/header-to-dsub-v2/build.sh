#!/bin/sh
# LVDS D-sub 基板 v2: design.py から回路図と基板を作り、確認して、製造用のファイルを書き出す。
#
#   ./build.sh            全部 (数十秒)
#   ./build.sh --check    作り直さずに、今の回路図と基板の確認だけ
#
# 出力はリポジトリの out/lvds/header-to-dsub-v2/ (Git に入れない)。
# 途中の確認 (照合・ERC・DRC・向き) が 1 つでも通らなければ、そこで止まる。
set -eu
cd "$(dirname "$0")"
ROOT=$(cd ../../.. && pwd)
OUT="$ROOT/out/lvds/header-to-dsub-v2"
mkdir -p "$OUT/work" "$OUT/gerber"
export LVDS_WORK="$OUT/work"

# KiCad の Python が出す property.h の警告を落として表示する。失敗はそのまま失敗として返す
# (パイプにすると grep の終了コードになり、途中の失敗で止まらない)
py() {
    st=0
    python3 "$@" > "$OUT/work/py.log" 2>&1 || st=$?
    grep -v -e 'property.h' -e 'Adding duplicate image handler' "$OUT/work/py.log" || true
    return $st
}

if [ "${1:-}" != "--check" ]; then
    echo "==> 部品と接続の照合 (design.py)"
    python3 design.py
    echo "==> 回路図"
    python3 gen_sch.py
fi
echo "==> ERC"
kicad-cli sch erc --severity-all --exit-code-violations -o "$OUT/erc.rpt" header-to-dsub.kicad_sch
if [ "${1:-}" != "--check" ]; then
    echo "==> 基板 (配置・配線・ベタ)"
    py gen_pcb.py
fi
echo "==> DRC (回路図との突き合わせを含む)"
kicad-cli pcb drc --severity-all --schematic-parity --exit-code-violations -o "$OUT/drc.rpt" header-to-dsub.kicad_pcb
echo "==> 向きとピンの対応 (基板のパッドの座標から)"
py check_board.py

echo "==> 書き出し: $OUT"
rm -f "$OUT"/gerber/*
kicad-cli pcb export gerbers -o "$OUT/gerber/" \
    --layers F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts \
    --subtract-soldermask header-to-dsub.kicad_pcb >/dev/null
kicad-cli pcb export drill -o "$OUT/gerber/" --format excellon --excellon-separate-th \
    --generate-map header-to-dsub.kicad_pcb >/dev/null
(cd "$OUT/gerber" && rm -f ../header-to-dsub-gerber.zip && zip -q ../header-to-dsub-gerber.zip ./*)
kicad-cli sch export bom -o "$OUT/header-to-dsub-bom.csv" \
    --fields 'Reference,Value,Footprint,MPN,Note,${QUANTITY}' --labels 'Refs,Value,Footprint,MPN,Note,Qty' \
    --group-by 'Value,Footprint,MPN' --exclude-dnp header-to-dsub.kicad_sch >/dev/null
kicad-cli sch export pdf -o "$OUT/header-to-dsub-schematic.pdf" header-to-dsub.kicad_sch >/dev/null
# 手はんだ用の配置図 (表面のシルクと部品の外形)
kicad-cli pcb export pdf --layers F.Fab,F.SilkS,Edge.Cuts --mode-single --crossout-DNP-footprints-on-fab-layers -o "$OUT/header-to-dsub-assembly.pdf" \
    header-to-dsub.kicad_pcb >/dev/null 2>&1
kicad-cli pcb export pdf --layers F.Cu,F.SilkS,Edge.Cuts --mode-single -o "$OUT/header-to-dsub-top.pdf" \
    header-to-dsub.kicad_pcb >/dev/null 2>&1
kicad-cli pcb export pdf --layers B.Cu,Edge.Cuts --mode-single --mirror -o "$OUT/header-to-dsub-bottom.pdf" \
    header-to-dsub.kicad_pcb >/dev/null 2>&1
# 部品つきの STEP (箱の設計用)。原点は HAT の基板の左下 (X・Y が HAT の座標)、Z = 0 がこの基板の裏面 (HAT の上面から 5.0 mm)
kicad-cli pcb export step header-to-dsub.kicad_pcb -o "$OUT/header-to-dsub.step" -f --subst-models --no-dnp \
    --user-origin 110x170mm >/dev/null 2>&1
ls -1 "$OUT" | sed 's/^/    /'
