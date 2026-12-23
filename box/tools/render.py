"""陰つきの平行投影の図 (PNG)。画面の無い環境で動くように、三角形を numpy で塗る。"""
import math

import numpy as np
from PIL import Image

GREY = (0.55, 0.55, 0.55)


def triangles(part, tolerance=0.05):
    """立体を三角形 (n, 3, 3) にする (全体座標)。"""
    verts, faces = part.tessellate(tolerance, 0.3)
    if not faces:
        return np.empty((0, 3, 3))
    return np.array([(v.X, v.Y, v.Z) for v in verts])[np.array(faces)]


def mesh(groups, default=GREY):
    """組 (子が部品 1 個ずつ) の並びを、三角形の配列 (n, 3, 3) と色 (n, 3) にする。色の無い部品は default。"""
    tris, cols = [], []
    for group in groups:
        for part in group.children:
            color = getattr(part, "color", None)
            t = triangles(part)
            if len(t):
                tris.append(t)
                cols.append(np.tile(tuple(color)[:3] if color is not None else default, (len(t), 1)))
    return np.concatenate(tris), np.concatenate(cols)


def render(tris, cols, path, azimuth, elevation, scale=16, margin=30, background=(255, 255, 255)):
    """azimuth は Z 軸まわりの見る向き (0 = −Y の側から、90 = +X の側から)、elevation は見下ろす角度 (90 = 真上)。scale は px/mm。"""
    az, el = math.radians(azimuth), math.radians(elevation)
    right = np.array([math.cos(az), math.sin(az), 0.0])
    toward = np.array([math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)])   # 目のある向き
    up = np.cross(toward, right)
    p = np.stack([tris @ right, tris @ up, tris @ toward], axis=-1)
    normal = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    length = np.linalg.norm(normal, axis=1)
    keep = length > 1e-12
    p, cols, normal = p[keep], cols[keep], normal[keep] / length[keep, None]
    light = np.array([-0.35, -0.45, 0.82])
    light /= np.linalg.norm(light)
    rgb = np.clip(cols * (0.45 + 0.55 * np.abs(normal @ light))[:, None] * 255, 0, 255).astype(np.uint8)
    x0, x1 = p[..., 0].min(), p[..., 0].max()
    y1 = p[..., 1].max()
    w, h = int((x1 - x0) * scale) + 2 * margin, int((y1 - p[..., 1].min()) * scale) + 2 * margin
    sx = (p[..., 0] - x0) * scale + margin
    sy = (y1 - p[..., 1]) * scale + margin
    depth = np.full((h, w), -np.inf)
    img = np.empty((h, w, 3), np.uint8)
    img[:] = background
    for (ax, bx, cx), (ay, by, cy), (za, zb, zc), colour in zip(sx, sy, p[..., 2], rgb):
        u0, u1 = max(int(min(ax, bx, cx)), 0), min(int(max(ax, bx, cx)) + 1, w - 1)
        v0, v1 = max(int(min(ay, by, cy)), 0), min(int(max(ay, by, cy)) + 1, h - 1)
        det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(det) < 1e-9 or u1 < u0 or v1 < v0:
            continue
        xs = np.arange(u0, u1 + 1) + 0.5
        ys = (np.arange(v0, v1 + 1) + 0.5)[:, None]
        l0 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / det
        l1 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / det
        l2 = 1 - l0 - l1
        z = l0 * za + l1 * zb + l2 * zc
        window = depth[v0:v1 + 1, u0:u1 + 1]
        hit = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6) & (z > window)
        window[hit] = z[hit]
        img[v0:v1 + 1, u0:u1 + 1][hit] = colour
    Image.fromarray(img).save(path)
    print("図:", path, f"{w}x{h}")
