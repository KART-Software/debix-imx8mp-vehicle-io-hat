"""仕上げ: GND のビア (信号のビアのそば、ベタのつなぎ) と、GND のベタと面。

    finish.ground_vias(router)     # 配線が全部済んでから。置いた数を返す
    finish.add_ground(board)       # ベタの枠を置く (塗るのは kicad-cli。check.drc(refill=True))
"""
import math

import pcbnew

import pcb

REACH = 1.0          # 信号のビアからこの距離までに GND のビアを置く
POWER_WIDTH = 0.3    # いちばん太い線がこれ以上のネットは電源とみなす (戻り電流のためのビアは要らない)


def signal_vias(router):
    """[(ネット, x, y)]: GND でも電源でもないネットのビア。"""
    widest = {}
    for net, _a, _b, width, _layer in router.tracks:
        widest[net] = max(widest.get(net, 0.0), width)
    return [(net, x, y) for net, x, y, _d, _h in router.vias if net != "GND" and widest.get(net, 0.0) < POWER_WIDTH]


def _gnd(router):
    return [(x, y) for net, x, y, _d, _h in router.vias if net == "GND"]


def guard_vias(router, reaches=(REACH, 1.5, 2.0), step=0.05):
    """信号のビアの REACH 以内に GND のビアが無ければ足す (層を移る信号の戻り電流の通り道)。
    1 個でなるべく多くの信号のビアを受け持つ所から順に置く。置けないビアは 1.5 mm、2.0 mm まで広げる
    (ビアの列や部品の脇は近くが空かない。遠くても戻り電流の回り道は短くなる)。
    ([距離ごとの置いた数], 2.0 mm までにも置けなかったビア)"""
    gnd = _gnd(router)
    todo = [(x, y) for _net, x, y in signal_vias(router) if all(math.dist((x, y), g) > reaches[0] for g in gnd)]
    counts, r0 = [], 0.65
    for r1 in reaches:
        rings = [r0 + step * i for i in range(int(round((r1 - r0) / step)) + 1)]
        spots = {}
        for x, y in todo:
            for r in rings:
                for k in range(48):
                    a = math.radians(7.5 * k)
                    p = (round(x + r * math.cos(a), 3), round(y + r * math.sin(a), 3))
                    if p not in spots and router.via_ok("GND", *p):
                        spots[p] = None
        placed = 0
        while todo and spots:
            def score(p):
                near = [math.dist(p, s) for s in todo if math.dist(p, s) <= r1 + 1e-6]
                return (len(near), -sum(near))
            best = max(spots, key=score)
            if score(best)[0] == 0:
                break
            del spots[best]
            if not router.via_ok("GND", *best):      # 先に置いたビアでふさがった
                continue
            router.via("GND", *best)
            placed += 1
            todo = [s for s in todo if math.dist(best, s) > r1 + 1e-6]
        counts.append(placed)
        r0 = r1 + step
    return counts, todo


def stitch(router, pitch=2.5, room=0.25, apart=1.2):
    """空いた所に GND のビアを格子で打つ (部品面・内層 2・裏面のベタを内層 1 の面につなぐ)。
    まわりに room の余裕があり (ベタが届く)、ほかの GND のビアから apart 以上離れた所だけ。置いた数を返す。"""
    gnd = _gnd(router)
    count = 0
    nx, ny = int((pcb.WIDTH - 2.5) / pitch) + 1, int((pcb.HEIGHT - 2.5) / pitch) + 1
    for i in range(nx):
        for j in range(ny):
            p = (1.5 + i * pitch, 1.5 + j * pitch)
            if any(math.dist(p, g) < apart for g in gnd):
                continue
            if all(router.via_ok("GND", p[0] + dx, p[1] + dy) for dx, dy in ((0, 0), (room, 0), (-room, 0), (0, room), (0, -room))):
                router.via("GND", *p)
                gnd.append(p)
                count += 1
    return count


def ground_vias(router):
    """信号のビアのそば → つなぎの格子の順に GND のビアを足す。結果を dict で返す。
    (RF の線の両脇のビアは、ブロックに座標で書いてある)"""
    counts, left = guard_vias(router)
    return {"guard": counts, "unguarded": left, "stitch": stitch(router)}


INSET = 0.0          # 縁からの距離は設計ルール (0.3 mm) が決める


def add_zone(board, layer, net, name, priority=0):
    zone = pcbnew.ZONE(board.board)
    layers = pcbnew.LSET()
    layers.AddLayer(pcb.LAYERS[layer])
    zone.SetLayerSet(layers)
    zone.SetNet(board.nets[net])
    zone.SetZoneName(name)
    zone.SetAssignedPriority(priority)
    zone.SetLocalClearance(pcb.mm(0.2))
    zone.SetMinThickness(pcb.mm(0.2))
    zone.SetPadConnection(pcbnew.ZONE_CONNECTION_THT_THERMAL)      # 面実装のパッドはべったり、挿入部品だけサーマル
    zone.SetThermalReliefGap(pcb.mm(0.25))
    zone.SetThermalReliefSpokeWidth(pcb.mm(0.4))
    zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    outline = zone.Outline()
    outline.NewOutline()
    for x, y in ((INSET, INSET), (pcb.WIDTH - INSET, INSET), (pcb.WIDTH - INSET, pcb.HEIGHT - INSET), (INSET, pcb.HEIGHT - INSET)):
        p = pcb.to_kicad(x, y)
        outline.Append(p.x, p.y)
    board.board.Add(zone)
    return zone


def add_keepout(board, rect, name, on="FGIB"):
    """ベタを塗らない範囲 (ルールエリア。既定は 4 層とも)。線とビアは配線の道具の禁止域 (build_pcb) で止めている。"""
    zone = pcbnew.ZONE(board.board)
    layers = pcbnew.LSET()
    for layer in on:
        layers.AddLayer(pcb.LAYERS[layer])
    zone.SetLayerSet(layers)
    zone.SetIsRuleArea(True)
    zone.SetZoneName(name)
    zone.SetDoNotAllowZoneFills(True)
    zone.SetDoNotAllowTracks(False)
    zone.SetDoNotAllowVias(False)
    zone.SetDoNotAllowPads(False)
    zone.SetDoNotAllowFootprints(False)
    x0, y0, x1, y1 = rect
    outline = zone.Outline()
    outline.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        p = pcb.to_kicad(x, y)
        outline.Append(p.x, p.y)
    board.board.Add(zone)
    return zone


def add_ground(board):
    """内層 1 に GND の面、部品面・内層 2・裏面に GND のベタを置いて塗る。
    PoE のピンのまわり (floorplan.ISOLATION) は 4 層ともベタを塗らない (2026-11-26。それまでは線とビアしか止めていなかった)。"""
    import floorplan
    for i, rect in enumerate(floorplan.ISOLATION):
        add_keepout(board, rect, f"PoE isolation {i + 1}")
    for i, (rect, on) in enumerate(floorplan.NO_COPPER):
        add_keepout(board, rect, f"No copper {i + 1}", on)
    add_zone(board, "G", "GND", "GND plane")
    for layer in "FIB":
        add_zone(board, layer, "GND", f"GND pour {layer}")

