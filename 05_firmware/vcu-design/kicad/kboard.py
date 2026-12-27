"""Build and route a KiCad board from the JSON that kgen.py writes.

Run with KiCad's python:  "C:/Program Files/KiCad/10.0/bin/python.exe" kboard.py <design module>
The design module provides PLACE {ref: (x, y, rot)}, BOARD (w, h) and WIDTH {net: mm}.

Routing is a plain grid maze router: top layer first, vias and the bottom layer only when
needed, ground through vias into a bottom ground plane. It is not clever; KiCad's own design
rule check is the judge of the result.
"""
import heapq
import importlib
import json
import math
import os
import sys

import numpy as np
import pcbnew

FP_DIR = r"C:\Program Files\KiCad\10.0\share\kicad\footprints"
GRID = 0.1          # mm
CLEAR = 0.15        # mm, copper to copper (factory minimum 0.127)
SLACK = 0.03        # mm, grid rounding margin
EDGE = 0.5          # mm, copper to board edge
VIA_D, VIA_DRILL = 0.6, 0.3
DEF_W = 0.25
VIA_COST, BOTTOM_COST = 60, 4
MM = pcbnew.FromMM


def vec(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


class Router:
    def __init__(self, w, h):
        self.nx, self.ny = int(round(w / GRID)) + 1, int(round(h / GRID)) + 1
        self.w, self.h = w, h
        self.rects = []   # (layer, net, x0, y0, x1, y1) copper in mm
        self.keepout = []  # (x0, y0, x1, y1) on all layers, any net (drill holes)

    def add(self, layer, net, x0, y0, x1, y1):
        self.rects.append((layer, net, x0, y0, x1, y1))

    def mask(self, net, r):
        """True where a track centre of `net` with half-width r may NOT be."""
        m = np.zeros((2, self.nx, self.ny), dtype=bool)
        e = int(np.ceil((EDGE + r) / GRID))
        m[:, :e, :] = m[:, -e:, :] = True
        m[:, :, :e] = m[:, :, -e:] = True
        d = r + CLEAR + SLACK
        for layer, n, x0, y0, x1, y1 in self.rects:
            if n == net:
                continue
            i0, i1 = int(np.ceil((x0 - d) / GRID)), int(np.floor((x1 + d) / GRID))
            j0, j1 = int(np.ceil((y0 - d) / GRID)), int(np.floor((y1 + d) / GRID))
            m[layer, max(i0, 0):max(i1 + 1, 0), max(j0, 0):max(j1 + 1, 0)] = True
        return m

    def cells(self, layer, x0, y0, x1, y1):
        cx, cy, k = (x0 + x1) / 2, (y0 + y1) / 2, 0.3
        hx, hy = max((x1 - x0) / 2 * k, GRID * 0.75), max((y1 - y0) / 2 * k, GRID * 0.75)
        x0, y0, x1, y1 = cx - hx, cy - hy, cx + hx, cy + hy
        i0, i1 = int(np.ceil(x0 / GRID)), int(np.floor(x1 / GRID))
        j0, j1 = int(np.ceil(y0 / GRID)), int(np.floor(y1 / GRID))
        return [(layer, i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)]

    def search(self, starts, goals, blocked, via_blocked, allow_via=True):
        goals = set(goals)
        gi = np.array([[g[1], g[2]] for g in goals])
        cx, cy = gi[:, 0].mean(), gi[:, 1].mean()
        dist, prev, heap = {}, {}, []
        for s in starts:
            dist[s] = 0
            heapq.heappush(heap, (0, s))
        moves = [(1, 0, 10), (-1, 0, 10), (0, 1, 10), (0, -1, 10),
                 (1, 1, 14), (1, -1, 14), (-1, 1, 14), (-1, -1, 14)]
        while heap:
            f, cur = heapq.heappop(heap)
            if cur in goals:
                path = [cur]
                while cur in prev:
                    cur = prev[cur]
                    path.append(cur)
                return path[::-1]
            g = dist[cur]
            if f > g + 10 * (abs(cur[1] - cx) + abs(cur[2] - cy)) + 1e-6 and f != 0:
                pass
            l, i, j = cur
            for di, dj, c in moves:
                a, b = i + di, j + dj
                if a < 0 or b < 0 or a >= self.nx or b >= self.ny:
                    continue
                nxt = (l, a, b)
                if blocked[l, a, b] and nxt not in goals:
                    continue
                ng = g + c * (BOTTOM_COST if l == 1 else 1)
                if ng < dist.get(nxt, 1e18):
                    dist[nxt] = ng
                    prev[nxt] = cur
                    heapq.heappush(heap, (ng, nxt))
            if allow_via and not via_blocked[0, i, j] and not via_blocked[1, i, j]:
                nxt = (1 - l, i, j)
                ng = g + VIA_COST * 10
                if ng < dist.get(nxt, 1e18):
                    dist[nxt] = ng
                    prev[nxt] = cur
                    heapq.heappush(heap, (ng, nxt))
        return None



def pad_rects(board):
    """Every pad with copper (through-hole ones too: two drills must not overlap), as (x0, y0, x1, y1) in mm."""
    out = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                bb = pad.GetBoundingBox()
                out.append([pcbnew.ToMM(v) for v in (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())])
    return out


def on_pad(rects, x, y):
    """A via in a solder pad drinks the solder paste through its hole: the joint is left dry.
    True if the via's copper would touch any pad."""
    m = VIA_D / 2 + 0.05
    return any(x0 - m < x < x1 + m and y0 - m < y < y1 + m for x0, y0, x1, y1 in rects)


def tie_islands(board, gnd, design):
    """A piece of top ground pour with no via is tied only to the pad inside it, not to the
    plane. Put one via where a whole via fits inside that piece and over the bottom plane."""
    import math
    keep = (list(getattr(design, "KEEPOUT_TOP", [])) + list(getattr(design, "KEEPOUT_BOTTOM", []))
            + list(getattr(design, "KEEPOUT_VIA", [])))
    zones = {z.GetLayer(): z for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetCode() == gnd.GetNetCode()}
    top = zones[pcbnew.F_Cu].GetFilledPolysList(pcbnew.F_Cu)
    bot = zones[pcbnew.B_Cu].GetFilledPolysList(pcbnew.B_Cu)
    vias = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    gv = [(v.GetPosition().x / 1e6, v.GetPosition().y / 1e6) for v in vias if v.GetNetCode() == gnd.GetNetCode()]
    allv = [(v.GetPosition().x / 1e6, v.GetPosition().y / 1e6) for v in vias]
    ring = [(math.cos(a * math.pi / 8), math.sin(a * math.pi / 8)) for a in range(16)]
    smd = pad_rects(board)
    added = 0
    print("top pour: %d pieces, %d ground vias" % (top.OutlineCount(), len(gv)))
    for k in range(top.OutlineCount()):
        o = top.Outline(k)
        if any(o.PointInside(vec(x, y)) for x, y in gv):
            continue
        bb = o.BBox()
        x0, y0 = bb.GetX() / 1e6, bb.GetY() / 1e6
        x1, y1 = x0 + bb.GetWidth() / 1e6, y0 + bb.GetHeight() / 1e6
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        cands = sorted(((x0 + i * 0.05, y0 + j * 0.05) for i in range(int((x1 - x0) / 0.05) + 1)
                        for j in range(int((y1 - y0) / 0.05) + 1)),
                       key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
        for x, y in cands:
            if any(a - VIA_D / 2 < x < c + VIA_D / 2 and b - VIA_D / 2 < y < d + VIA_D / 2 for a, b, c, d in keep):
                continue
            if any((x - vx) ** 2 + (y - vy) ** 2 < (VIA_D + 0.3) ** 2 for vx, vy in allv):
                continue
            if on_pad(smd, x, y):
                continue
            pts = [(x, y)] + [(x + VIA_D / 2 * c, y + VIA_D / 2 * s) for c, s in ring]
            if all(top.Contains(vec(px, py)) and bot.Contains(vec(px, py)) for px, py in pts):
                v = pcbnew.PCB_VIA(board)
                v.SetPosition(vec(x, y))
                v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
                try:
                    v.SetWidth(pcbnew.F_Cu, MM(VIA_D))
                except TypeError:
                    v.SetWidth(MM(VIA_D))
                v.SetDrill(MM(VIA_DRILL))
                v.SetNet(gnd)
                board.Add(v)
                allv.append((x, y))
                added += 1
                break
        else:
            print("island at (%.1f, %.1f) has no room for a via" % (cx, cy))
    if added:
        board.BuildConnectivity()
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        print("ground islands tied with %d vias" % added)

def build(design_name):
    here = os.path.dirname(os.path.abspath(__file__))
    # KiCad's Python saves nothing to a path with non-ASCII letters: use the short 8.3 path
    import ctypes
    buf = ctypes.create_unicode_buffer(600)
    if ctypes.windll.kernel32.GetShortPathNameW(here, buf, 600):
        here = buf.value
    sys.path.insert(0, here)
    design = importlib.import_module(design_name)
    out = os.path.join(here, design_name)
    spec = json.load(open(os.path.join(out, design_name + ".board.json")))
    W, H = design.BOARD
    pcb_file = os.path.join(out, design_name + ".kicad_pcb")
    if os.path.exists(pcb_file):
        os.remove(pcb_file)
    board = pcbnew.NewBoard(pcb_file)
    # JLCPCB 2-layer standard process: 0.127 mm clearance, 0.3 mm min drill
    ds = board.GetDesignSettings()
    ds.m_NetSettings.GetDefaultNetclass().SetClearance(MM(0.127))
    ds.m_MinClearance = MM(0.127)
    ds.m_CopperEdgeClearance = MM(0.3)

    # outline
    edge = pcbnew.PCB_SHAPE(board)
    edge.SetShape(pcbnew.SHAPE_T_RECT)
    edge.SetStart(vec(0, 0))
    edge.SetEnd(vec(W, H))
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetWidth(MM(0.1))
    board.Add(edge)

    nets = {}

    def net(name):
        if name not in nets:
            ni = pcbnew.NETINFO_ITEM(board, name if name.startswith("unconnected-") else "/" + name)
            board.Add(ni)
            nets[name] = ni
        return nets[name]

    router = Router(W, H)
    pads_by_net, rects_of = {}, {}
    for p in spec["parts"]:
        rects_before = len(router.rects)
        lib, name = p["footprint"].split(":")
        fp = pcbnew.FootprintLoad(os.path.join(FP_DIR, lib + ".pretty"), name)
        if fp is None:
            raise SystemExit("footprint not found: " + p["footprint"])
        x, y, rot = design.PLACE[p["ref"]]
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(p["ref"])
        fp.SetValue(p["value"])
        fp.SetPath(pcbnew.KIID_PATH("/" + p["uuid"]))
        fields = dict(p.get("fields", {}))
        if p.get("lcsc"):
            fields["LCSC"] = p["lcsc"]
        for key, val in fields.items():
            fp.SetField(key, val)
            if key not in ("Reference", "Value"):
                fp.GetField(key).SetVisible(False)
        fp.SetExcludedFromBOM(False)
        board.Add(fp)
        fp.SetPosition(vec(x, y))
        fp.SetOrientationDegrees(rot)
        if p["ref"] in getattr(design, "NO_COURTYARD", []):
            for g in [g for g in fp.GraphicalItems() if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd)]:
                fp.Remove(g)
        if p["ref"].startswith("H") or p["ref"] in getattr(design, "HIDE_REF", []):
            fp.Reference().SetVisible(False)
        if p["ref"] in getattr(design, "REFS", {}):
            fp.Reference().SetPosition(vec(*design.REFS[p["ref"]]))
            fp.Reference().SetTextAngleDegrees(0)
        for pad in fp.Pads():
            # thermal vias under modules come at 0.2 mm; the standard process drills 0.3 mm
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and pad.GetDrillSize().x < MM(0.3):
                pad.SetDrillSize(pcbnew.VECTOR2I(MM(0.3), MM(0.3)))
                if pad.GetSize(pcbnew.F_Cu).x < MM(0.6):
                    pad.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I(MM(0.6), MM(0.6)))
            elif pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                # soldered by hand: a solid plane pulls the iron's heat away and leaves cold joints
                pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        for pad in fp.Pads():
            num = pad.GetNumber()
            nname = p["nets"].get(num)
            bb = pad.GetBoundingBox()
            r = [pcbnew.ToMM(v) for v in (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())]
            layers = [l for l, k in ((0, pcbnew.F_Cu), (1, pcbnew.B_Cu)) if pad.IsOnLayer(k)]
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                layers, nname = [0, 1], "__hole__" + p["ref"] + num
            elif nname:
                pad.SetNet(net(nname))
            elif num in p.get("nc", {}):
                # KiCad's own name for a pin left unconnected in the schematic
                pad.SetNet(net("unconnected-(%s-%s-Pad%s)" % (p["ref"], p["nc"][num], num)))
            key = nname or "__nc__" + p["ref"] + num
            for l in layers:
                router.add(l, key, *r)
            if nname and not nname.startswith("__"):
                pads_by_net.setdefault(nname, []).append((p["ref"] + "." + num, layers, r))
        rects_of[p["ref"]] = router.rects[rects_before:]

    # areas where no copper may go (antenna keepout, mounting-hole rings)
    for k, (x0, y0, x1, y1) in enumerate(getattr(design, "KEEPOUT", [])):
        for l in (0, 1):
            router.add(l, "__keepout%d" % k, x0, y0, x1, y1)

    tracks, vias, failed = [], [], []

    def commit(name, path, w):
        ni = nets[name]
        # compress to segments
        segs, start = [], path[0]
        for a, b, c in zip(path, path[1:], path[2:] + [None]):
            if a[0] != b[0]:
                if start != a:
                    segs.append((start, a))
                vias.append((name, a[1] * GRID, a[2] * GRID))
                router.add(0, name, a[1] * GRID - VIA_D / 2, a[2] * GRID - VIA_D / 2, a[1] * GRID + VIA_D / 2, a[2] * GRID + VIA_D / 2)
                router.add(1, name, a[1] * GRID - VIA_D / 2, a[2] * GRID - VIA_D / 2, a[1] * GRID + VIA_D / 2, a[2] * GRID + VIA_D / 2)
                start = b
                continue
            if c is None or c[0] != b[0] or (c[1] - b[1], c[2] - b[2]) != (b[1] - a[1], b[2] - a[2]):
                segs.append((start, b))
                start = b
        for s, e in segs:
            if s == e:
                continue
            tracks.append((name, s[0], s[1] * GRID, s[2] * GRID, e[1] * GRID, e[2] * GRID, w))
        for l, i, j in path:
            router.add(l, name, i * GRID - w / 2, j * GRID - w / 2, i * GRID + w / 2, j * GRID + w / 2)

    route = getattr(design, "ROUTE", True)
    # ground: every top-only GND pad gets a via into the bottom plane. The parts in GND_FIRST before the
    # signals are routed, or tracks would close them in; the rest afterwards
    def tie_ground(pads):
        w = design.WIDTH.get("GND", DEF_W)
        for pn, layers, r in pads:
            if 1 in layers:
                continue
            blocked = router.mask("GND", w / 2)
            via_blocked = router.mask("GND", VIA_D / 2)
            starts = router.cells(0, *r)
            free = ~(via_blocked[0] | via_blocked[1])
            for x0, y0, x1, y1 in list(getattr(design, "KEEPOUT_VIA", [])) + list(getattr(design, "KEEPOUT_TOP", [])):
                free[max(int((x0 - VIA_D) / GRID), 0):int((x1 + VIA_D) / GRID) + 1,
                     max(int((y0 - VIA_D) / GRID), 0):int((y1 + VIA_D) / GRID) + 1] = False
            # goal: nearest via-capable cell outside any pad
            for l, n, x0, y0, x1, y1 in router.rects:
                i0, i1 = int(np.floor((x0 - VIA_D / 2) / GRID)), int(np.ceil((x1 + VIA_D / 2) / GRID))
                j0, j1 = int(np.floor((y0 - VIA_D / 2) / GRID)), int(np.ceil((y1 + VIA_D / 2) / GRID))
                if n == "GND" and (x1 - x0) < 3:
                    free[max(i0, 0):i1 + 1, max(j0, 0):j1 + 1] = False
            cx, cy = (r[0] + r[2]) / 2 / GRID, (r[1] + r[3]) / 2 / GRID
            ii, jj = np.nonzero(free)
            if len(ii) == 0:
                failed.append(("GND", [pn]))
                continue
            near = np.argsort((ii - cx) ** 2 + (jj - cy) ** 2)[:400]
            goals = [(0, int(ii[k]), int(jj[k])) for k in near]
            path = router.search(starts, goals, blocked, via_blocked, allow_via=False)
            if path is None:
                failed.append(("GND", [pn]))
                continue
            commit("GND", path, w)
            l, i, j = path[-1]
            vias.append(("GND", i * GRID, j * GRID))
            for ll in (0, 1):
                router.add(ll, "GND", i * GRID - VIA_D / 2, j * GRID - VIA_D / 2, i * GRID + VIA_D / 2, j * GRID + VIA_D / 2)


    gnd_first = [p for p in pads_by_net.get("GND", []) if p[0].split(".")[0] in getattr(design, "GND_FIRST", [])]
    ground_mark = len(router.rects)
    tie_ground(gnd_first)
    ground_rects = router.rects[ground_mark:]

    order = getattr(design, "ORDER", None) or sorted(
        (n for n in pads_by_net if n != "GND"), key=lambda n: len(pads_by_net[n]))
    route = getattr(design, "ROUTE", True)
    if not route or route == "negotiated":
        order = []
    if route == "negotiated":
        import kroute
        neg = kroute.Negotiator(W, H, router.rects, pads_by_net, design.WIDTH, getattr(design, "SIGNAL_W", DEF_W),
                                getattr(design, "KEEPOUT_TOP", []), getattr(design, "KEEPOUT_BOTTOM", []),
                                getattr(design, "KEEPOUT_VIA", []))
        if os.environ.get("ROUTE_DEBUG"):
            for dn in os.environ["ROUTE_DEBUG"].split(","):
                hard, vh = neg.static[dn]
                for pn, layers, r in pads_by_net[dn]:
                    cells = neg._pad_cells(layers, r)
                    free = [c for c in cells if not hard[c]]
                    print(dn, pn, "cells", len(cells), "free", len(free), r)
                px, py = (pads_by_net[dn][0][2][0] + pads_by_net[dn][0][2][2]) / 2, (pads_by_net[dn][0][2][1] + pads_by_net[dn][0][2][3]) / 2
                for rr in router.rects:
                    if rr[0] == 0 and rr[2] - 0.5 < px < rr[4] + 0.5 and rr[3] - 0.5 < py < rr[5] + 0.5:
                        print("near", rr)
                import kroute as KR
                for layer in (0,):
                    for rr in router.rects:
                        if rr[0] != layer or rr[1] == dn: continue
                        mm = KR._rect_mask(neg.shape, [rr[2:]], 0.28)
                        if mm[431, 736]:
                            print("BLOCKER", rr)
                print("hard", hard[0, 431, 736], hard[0, 432, 736], "keep", KR._rect_mask(neg.shape, design.KEEPOUT_TOP, 0.1)[431, 736], neg.shape)
                for kk in design.KEEPOUT_TOP:
                    print(kk, KR._rect_mask(neg.shape, [kk], 0.1)[431, 736])
                cx, cy = int(pads_by_net[dn][-1][2][0] / 0.1), int(pads_by_net[dn][-1][2][1] / 0.1)
                for j in range(cy - 45, cy + 15):
                    print("".join("#" if hard[0, i, j] else ("v" if not vh[i, j] else ".") for i in range(cx - 40, cx + 40)))
            raise SystemExit
        first = getattr(design, "ORDER", [])
        rest = sorted((n for n in neg.nets if n not in first), key=lambda n: -len(pads_by_net[n]))
        cache = os.path.join(out, design_name + ".routes.json")
        if os.environ.get("ROUTE_CACHE") and os.path.exists(cache):
            # same placement, only silkscreen or zones changed: reuse the routed tracks
            data = json.load(open(cache))
            neg.paths = {n: [[tuple(c) for c in p] for p in v] for n, v in data["paths"].items()}
            left = data["left"]
        else:
            todo = None
            if os.environ.get("ROUTE_WARM") and os.path.exists(cache):
                # a few parts added: keep every earlier track that still fits, route the rest
                old = json.load(open(cache))
                new = {r for r in design.PLACE if list(design.PLACE[r]) != list(old["place"].get(r, []))}
                todo = neg.warm_start(old["paths"], new, [q for r in new for q in rects_of.get(r, [])] + ground_rects)
                print("new or moved parts:", sorted(new))
                print("kept %d nets, routing %d: %s" % (len(neg.nets) - len(todo), len(todo), todo))
            left = neg.run([n for n in first if n in neg.nets] + rest, getattr(design, "ITERATIONS", 60), todo)
            json.dump({"place": design.PLACE, "left": left, "paths": neg.paths}, open(cache, "w"))
        if left:
            failed.append(("negotiation", left))
        for name in neg.paths:
            w = neg.width[name]
            for path in neg.paths[name]:
                segs, pvias = kroute.segments(path)
                for l, a, b in segs:
                    tracks.append((name, l, a[0] * GRID, a[1] * GRID, b[0] * GRID, b[1] * GRID, w))
                for i, j in pvias:
                    vias.append((name, i * GRID, j * GRID))
                    for ll in (0, 1):
                        router.add(ll, name, i * GRID - VIA_D / 2, j * GRID - VIA_D / 2, i * GRID + VIA_D / 2, j * GRID + VIA_D / 2)
                for l, i, j in path:
                    router.add(l, name, i * GRID - w / 2, j * GRID - w / 2, i * GRID + w / 2, j * GRID + w / 2)
    # hand corrections on top of the routed tracks: (net, segments out, polyline in), top layer
    for name, out_segs, line in getattr(design, "REROUTE", []):
        w = design.WIDTH.get(name, getattr(design, "SIGNAL_W", DEF_W))
        for x0, y0, x1, y1 in out_segs:
            hit = [t for t in tracks if t[0] == name and t[1] == 0 and any(
                all(abs(a - b) < 0.01 for a, b in zip(t[2:6], q)) for q in ((x0, y0, x1, y1), (x1, y1, x0, y0)))]
            if len(hit) != 1:
                raise SystemExit("REROUTE: %s has no track %s: the routing changed, revise it" % (name, (x0, y0, x1, y1)))
            tracks.remove(hit[0])
        for (x0, y0), (x1, y1) in zip(line, line[1:]):
            tracks.append((name, 0, x0, y0, x1, y1, w))
            router.add(0, name, min(x0, x1) - w / 2, min(y0, y1) - w / 2, max(x0, x1) + w / 2, max(y0, y1) + w / 2)
    # hand edits with layer, width and vias, in final board coordinates (kicad y down):
    # EDITS_OUT (net, layer, x0, y0, x1, y1), EDITS_IN (net, layer, width, polyline), EDITS_VIA (net, x, y)
    for name, l, x0, y0, x1, y1 in getattr(design, "EDITS_OUT", []):
        hit = [t for t in tracks if t[0] == name and t[1] == l and any(
            all(abs(a - b) < 0.01 for a, b in zip(t[2:6], q)) for q in ((x0, y0, x1, y1), (x1, y1, x0, y0)))]
        if len(hit) != 1:
            raise SystemExit("EDITS_OUT: %s has no track %s: the routing changed, revise it" % (name, (x0, y0, x1, y1)))
        tracks.remove(hit[0])
    for name, l, w, line in getattr(design, "EDITS_IN", []):
        for (x0, y0), (x1, y1) in zip(line, line[1:]):
            tracks.append((name, l, x0, y0, x1, y1, w))
            router.add(l, name, min(x0, x1) - w / 2, min(y0, y1) - w / 2, max(x0, x1) + w / 2, max(y0, y1) + w / 2)
    for name, x, y in getattr(design, "EDITS_VIA", []):
        vias.append((name, x, y))
        for l in (0, 1):
            router.add(l, name, x - VIA_D / 2, y - VIA_D / 2, x + VIA_D / 2, y + VIA_D / 2)
    # ground pads closed in by other tracks: their via is placed by hand, beside the pad
    for x0, y0, x, y in getattr(design, "GND_VIAS", []):
        w = design.WIDTH.get("GND", DEF_W)
        tracks.append(("GND", 0, x0, y0, x, y, w))
        vias.append(("GND", x, y))
        for l in (0, 1):
            router.add(l, "GND", x - VIA_D / 2, y - VIA_D / 2, x + VIA_D / 2, y + VIA_D / 2)

    for name in order:
        w = design.WIDTH.get(name, DEF_W)
        pads = pads_by_net[name]
        blocked = router.mask(name, w / 2)
        via_blocked = router.mask(name, VIA_D / 2)
        tree = [c for l in pads[0][1] for c in router.cells(l, *pads[0][2])]
        todo = pads[1:]
        while todo:
            goals = {}
            for k, (pn, layers, r) in enumerate(todo):
                for l in layers:
                    for c in router.cells(l, *r):
                        goals[c] = k
            path = router.search(tree, goals.keys(), blocked, via_blocked)
            if path is None:
                failed.append((name, [t[0] for t in todo]))
                break
            k = goals[path[-1]]
            commit(name, path, w)
            tree += path + [c for l in todo[k][1] for c in router.cells(l, *todo[k][2])]
            todo.pop(k)

    if route:
        tie_ground([p for p in pads_by_net.get("GND", []) if p not in gnd_first])

    # stitching vias: ground on both layers tied every STITCH mm where nothing else is
    stitch = getattr(design, "STITCH", 0)
    if stitch and "GND" in nets:
        vb = router.mask("GND", VIA_D / 2 + 0.1)
        smd = pad_rects(board)
        for kx in np.arange(stitch / 2, W, stitch):
            for ky in np.arange(stitch / 2, H, stitch):
                i, j = int(round(kx / GRID)), int(round(ky / GRID))
                if any(x0 - 0.5 < kx < x1 + 0.5 and y0 - 0.5 < ky < y1 + 0.5
                       for x0, y0, x1, y1 in list(getattr(design, "KEEPOUT_TOP", [])) + list(getattr(design, "KEEPOUT_BOTTOM", [])) + list(getattr(design, "KEEPOUT_VIA", []))):
                    continue
                # drills 0.25 mm apart at least: keep 0.6 mm of copper between via edges
                if any((x - i * GRID) ** 2 + (y - j * GRID) ** 2 < (VIA_D + 0.3) ** 2 for _, x, y in vias):
                    continue
                if on_pad(smd, i * GRID, j * GRID):
                    continue
                if not vb[0, i, j] and not vb[1, i, j]:
                    vias.append(("GND", i * GRID, j * GRID))
                    for ll in (0, 1):
                        router.add(ll, "GND", i * GRID - VIA_D / 2, j * GRID - VIA_D / 2, i * GRID + VIA_D / 2, j * GRID + VIA_D / 2)

    for name, l, x0, y0, x1, y1, w in tracks:
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(vec(x0, y0))
        t.SetEnd(vec(x1, y1))
        t.SetWidth(MM(w))
        t.SetLayer(pcbnew.F_Cu if l == 0 else pcbnew.B_Cu)
        t.SetNet(nets[name])
        board.Add(t)
    for name, x, y in vias:
        v = pcbnew.PCB_VIA(board)
        v.SetPosition(vec(x, y))
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        try:
            v.SetWidth(pcbnew.F_Cu, MM(VIA_D))
        except TypeError:
            v.SetWidth(MM(VIA_D))
        v.SetDrill(MM(VIA_DRILL))
        v.SetNet(nets[name])
        board.Add(v)

    if "GND" in nets:
        layers = [(pcbnew.B_Cu, "GND plane")]
        if getattr(design, "TOP_POUR", False):
            layers.append((pcbnew.F_Cu, "GND top pour"))
        for layer, zname in layers:
            z = pcbnew.ZONE(board)
            z.SetLayer(layer)
            z.SetNet(nets["GND"])
            z.SetZoneName(zname)
            z.SetLocalClearance(MM(0.25))
            z.SetMinThickness(MM(0.25))
            # solid pad connections: thermal spokes on small reflow pads leave starved connections.
            # The through-hole ground pads override this with spokes, see where the pads are placed
            z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
            z.SetThermalReliefGap(MM(0.3))
            z.SetThermalReliefSpokeWidth(MM(0.7))
            z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
            o = z.Outline()
            o.NewOutline()
            for x, y in ((EDGE, EDGE), (W - EDGE, EDGE), (W - EDGE, H - EDGE), (EDGE, H - EDGE)):
                o.Append(MM(x), MM(y))
            board.Add(z)
        # unplated holes have no copper of their own, and the pour would run right up to the drill:
        # an octagon without pour, 0.3 mm wider than the hole, keeps it off
        for fp in board.GetFootprints():
            for pad in fp.Pads():
                if pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                    continue
                r = (pcbnew.ToMM(pad.GetDrillSize().x) / 2 + 0.3) / math.cos(math.pi / 8)
                c = pad.GetPosition()
                k = pcbnew.ZONE(board)
                k.SetIsRuleArea(True)
                k.SetDoNotAllowZoneFills(True)
                for off in (k.SetDoNotAllowTracks, k.SetDoNotAllowVias, k.SetDoNotAllowPads, k.SetDoNotAllowFootprints):
                    off(False)
                k.SetLayerSet(pcbnew.LSET.AllCuMask(2))
                k.Outline().NewOutline()
                for a in range(8):
                    t = (a + 0.5) * math.pi / 4
                    k.Outline().Append(c.x + MM(r * math.cos(t)), c.y + MM(r * math.sin(t)))
                board.Add(k)
        board.BuildConnectivity()
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        if getattr(design, "TOP_POUR", False):
            tie_islands(board, nets["GND"], design)

    # silkscreen labels: (x, y, text, size)
    for x, y, txt, size in getattr(design, "TEXTS", []):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(txt)
        t.SetLayer(pcbnew.F_SilkS)
        t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
        t.SetTextThickness(MM(size * 0.15))
        t.SetPosition(vec(x, y))
        board.Add(t)

    pcbnew.SaveBoard(pcb_file, board)
    # the project file holds the net classes the checks use: JLCPCB 2-layer standard limits
    pro = os.path.join(out, design_name + ".kicad_pro")
    cfg = json.load(open(pro, encoding="utf-8"))
    for c in cfg.get("net_settings", {}).get("classes", []):
        if c.get("name") == "Default":
            c.update({"clearance": 0.127, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3})
    rules = cfg.setdefault("board", {}).setdefault("design_settings", {}).setdefault("rules", {})
    rules.update({"min_clearance": 0.127, "min_through_hole_diameter": 0.3, "min_via_diameter": 0.5,
                  "min_hole_clearance": 0.25, "min_copper_edge_clearance": 0.3, "min_track_width": 0.127})
    json.dump(cfg, open(pro, "w", encoding="utf-8"), indent=2)
    if open(pcb_file, encoding="utf-8").read().count("(footprint") < len(spec["parts"]):
        raise SystemExit("board file was not written correctly: " + pcb_file)
    print("board saved: %d parts, %d track segments, %d vias" % (len(spec["parts"]), len(tracks), len(vias)))
    print("router could not connect:", failed if failed else "nothing")


if __name__ == "__main__":
    build(sys.argv[1])
