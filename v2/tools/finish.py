"""仕上げ: GND のベタと面を置いて塗る。"""
import pcbnew

import pcb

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


def add_ground(board):
    """内層 1 に GND の面、部品面・内層 2・裏面に GND のベタを置いて塗る。"""
    add_zone(board, "G", "GND", "GND plane")
    for layer in "FIB":
        add_zone(board, layer, "GND", f"GND pour {layer}")

