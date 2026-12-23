# 箱 v1 の設計の記録

DEBIX Infinity と HAT を入れる箱。スクリプトと動かし方は `box/box-v1/README.md`。

## 2026-12-23: 中身を重ねた立体を作った

箱の設計の土台として、DEBIX + スタンドオフ + HAT を重ねた立体を作った (`box/box-v1/stack.py`)。

座標は DEBIX の基板座標 (部品面から見て USB-C 電源側の角が原点、X が RJ45・USB の方向、Y が J2 の方向、Z = 0 が DEBIX の部品面)。HAT の裏面は Z = 9.0 (スタンドオフの高さ)。

| 向き | 中身の範囲 | 内訳 |
|---|---|---|
| X | −3.4〜87.9 mm | 基板は 0〜85。RJ45・USB が 2.9 mm、反対側の部品が 3.4 mm はみ出す |
| Y | −2.4〜56.0 mm | 基板は 0〜56。HDMI などが 2.4 mm はみ出す |
| Z | −5.4〜20.2 mm | DEBIX の裏面の部品が −5.4、HAT の J901 の上端が 20.2 (9.0 + 基板 1.6 + 9.6) |

立体が実物と違う所:

- **J1 のソケット:** KiCad の汎用の形で、HAT の裏面から 4.09 mm。実物の Samtec SQT-120-01-L-D は 6.35 mm。
- **JST のコネクタ (J901・J902・GH) と ZED-X20P・降圧 IC・RTC・ヒューズ:** 外形と高さだけ合わせた箱 (`pcb/tools/gen_models.py`)。ロックの形、相手のハウジング、電線は無い。
- **DEBIX の J2 のピン:** 公式の STEP は汎用の形で高さ 8.0 mm。部品図では 5.9 mm (`docs/mechanical.md`)。
- **DEBIX の表側の層:** 公式の STEP の `EMB-IMX8MP-06-PCB-TOP` は外接の箱が 1.5 m あり形が壊れているので除いた。基板の本体 (`…PCB-BOT`) は入っている。離れた所にある SOT-323 も 1 個除いた。

道具は build123d 0.15.0 (`~/.venvs/cad`)。重ねた STEP (`out/box-v1/stack.step`) を別の CAD で開いての確認はしていない。
