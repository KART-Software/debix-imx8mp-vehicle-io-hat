# 箱 v1

DEBIX Infinity と HAT を入れる箱。形は Python (build123d) のスクリプトで作る。寸法の正は `params.py`。決めたことと理由は `docs/box-v1.md`。

## 道具

build123d を専用の venv に入れてある (`~/.venvs/cad`、Python 3.12)。入れ直すとき:

```sh
uv venv ~/.venvs/cad --python 3.12 && uv pip install --python ~/.venvs/cad/bin/python build123d
```

## 入力

| ファイル | 取り方 |
|---|---|
| `local/3d/DEBIX_Infinity_3D.stp` | DEBIX の公式の 3D データ (31 MB、git に入れない)。`gh api repos/debix-tech/debix-infinity/contents/Design_Files/DEBIX_Infinity_3D.stp -H "Accept: application/vnd.github.raw" > local/3d/DEBIX_Infinity_3D.stp` |
| `out/hat-v1/3d/hat.step` | HAT の基板と部品。`CLAUDE.md` の「図」の `kicad-cli pcb export step …` で書き出す。基板より古いと `stack.py` が止まる |

## 動かし方

```sh
~/.venvs/cad/bin/python box/box-v1/stack.py            # 中身 (DEBIX + スタンドオフ + HAT) の図。out/box-v1/stack-*.png、約 40 秒
~/.venvs/cad/bin/python box/box-v1/stack.py --step     # 図と out/box-v1/stack.step (約 220 MB)
```

## ファイル

| ファイル | 中身 |
|---|---|
| `params.py` | 寸法の表 (DEBIX の外形と穴、STEP の中の原点、スタンドオフ) |
| `stack.py` | 箱に入れる中身の組み立て |
| `../tools/step.py` | STEP の読み込みと平行移動 |
| `../tools/render.py` | 陰つきの図 |
