"""箱 v1 の寸法の表。座標は DEBIX の基板座標 (mm):
部品面から見て USB-C 電源側の角が原点、X が RJ45・USB の方向、Y が J2 の方向、Z = 0 が DEBIX の部品面。
HAT の基板座標は X・Y がこれと同じで、Z だけ HAT_Z だけ上がる。出どころは docs/mechanical.md。"""

# DEBIX Infinity
DEBIX_SIZE = (85.0, 56.0)            # 基板の外形
DEBIX_THICKNESS = 1.6
HOLES = [(3.5, 3.5), (3.5, 52.5), (61.5, 3.5), (61.5, 52.5)]   # 取付穴 (DEBIX と HAT で共通、M2.5)
# 公式の STEP の中での基板の角。取付穴の円筒の軸 (74.12, 7.705) から穴の位置 (3.5, 3.5) を引いた値。STEP でも Z = 0 が部品面
DEBIX_STEP_ORIGIN = (70.62, 4.205, 0.0)

# 重ね方
STANDOFF = 9.0           # スタンドオフの高さ = HAT の裏面の Z
STANDOFF_FLATS = 5.0     # 六角の対辺 (これより太いと HAT の 12 V の線に近づく)
HAT_Z = STANDOFF
