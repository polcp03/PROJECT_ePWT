"""Negotiated-congestion router (PathFinder style) for the two-layer VCU board.

Called by kboard.py when the design sets ROUTE = "negotiated". Every net is routed on a
0.1 mm grid with A*; in the first passes nets may overlap, and each pass makes shared cells more
expensive (present cost) and remembers where fights happened (history cost), until no two nets
come closer than the clearance. Pads and holes of other nets are hard walls from the start.

Rules it keeps (KiCad's design rule check is still the judge):
  - copper to copper CLEAR (0.15 mm, the factory allows 0.127)
  - each net its own track width; the bottom layer is the ground plane, so a bottom track costs
    BOTTOM_COST times more and is used only to cross
  - no via inside a pad, and vias only where both layers are free
  - KEEPOUT_TOP / KEEPOUT_BOTTOM areas from the design (under the module, the inductors, the IMU)
"""
import ctypes
import heapq
import os

import numpy as np

GRID = 0.1
CLEAR = 0.15
SLACK = 0.03
EDGE = 0.5
VIA_D, VIA_DRILL = 0.6, 0.3
BOTTOM_COST = 5
VIA_COST = 120          # in grid steps x10
TURN_COST = 4
MARGIN = 8.0            # mm around a connection's box that A* may use
DIRS = [(1, 0, 10), (1, 1, 14), (0, 1, 10), (-1, 1, 14), (-1, 0, 10), (-1, -1, 14), (0, -1, 10), (1, -1, 14)]


LCC = r"C:\Program Files\MATLAB\R2023b\sys\lcc64\lcc64"


def _fast_search():
    """The compiled ksearch.c, or None: then the Python search below does the same, slowly."""
    here = os.path.dirname(os.path.abspath(__file__))
    dll = os.environ.get("KSEARCH_DLL", os.path.join(here, "ksearch.dll"))
    if not os.path.exists(dll):
        return None
    f = ctypes.CDLL(dll).ksearch
    a = lambda t: np.ctypeslib.ndpointer(t, flags="C_CONTIGUOUS")
    f.argtypes = [ctypes.c_int, ctypes.c_int, a(np.uint8), a(np.uint8), a(np.float32), a(np.float32), a(np.uint8),
                  a(np.int32), ctypes.c_int, a(np.int32), ctypes.c_int, a(np.int32),
                  ctypes.c_int, ctypes.c_int, ctypes.c_int, a(np.int32), ctypes.c_int]
    f.restype = ctypes.c_int
    return f


FAST = _fast_search()


def _rect_mask(shape, rects, d):
    """Bool mask (nx, ny): grid points within d of any rect (x0, y0, x1, y1)."""
    m = np.zeros(shape, dtype=bool)
    nx, ny = shape
    for x0, y0, x1, y1 in rects:
        i0, i1 = int(np.ceil((x0 - d) / GRID)), int(np.floor((x1 + d) / GRID))
        j0, j1 = int(np.ceil((y0 - d) / GRID)), int(np.floor((y1 + d) / GRID))
        i0, j0 = max(i0, 0), max(j0, 0)
        i1, j1 = min(i1, nx - 1), min(j1, ny - 1)
        if i1 >= i0 and j1 >= j0:
            m[i0:i1 + 1, j0:j1 + 1] = True
    return m


def _dilate(m, k):
    """Square dilation of a bool/int 2D array by k cells (max filter)."""
    if k <= 0:
        return m
    out = m.copy()
    for s in range(1, k + 1):
        out[s:, :] |= m[:-s, :]
        out[:-s, :] |= m[s:, :]
    m2 = out.copy()
    for s in range(1, k + 1):
        out[:, s:] |= m2[:, :-s]
        out[:, :-s] |= m2[:, s:]
    return out


class Negotiator:
    def __init__(self, w, h, rects, pads_by_net, widths, def_w, keep_top=(), keep_bottom=(),
                 keep_via=(), log=print):
        self.nx, self.ny = int(round(w / GRID)) + 1, int(round(h / GRID)) + 1
        self.shape = (self.nx, self.ny)
        self.log = log
        self.pads = pads_by_net          # net -> [(name, layers, (x0, y0, x1, y1))]
        self.nets = [n for n in pads_by_net if n != "GND" and len(pads_by_net[n]) > 1]
        self.width = {n: widths.get(n, def_w) for n in self.nets}
        self.edge = np.zeros(self.shape, dtype=bool)
        self.static = {}                 # net -> (hard[2], via_hard)
        # own pad copper: a track cell inside its own pad is pad, already kept clear of other
        # nets by their hard masks, so it neither blocks others nor counts as a clash
        self.padmask = {}
        for n in self.nets:
            hw = self.width[n] / 2
            d = hw + CLEAR + SLACK
            e = int(np.ceil((EDGE + hw) / GRID))
            hard = np.zeros((2,) + self.shape, dtype=bool)
            for layer in (0, 1):
                hard[layer] = _rect_mask(self.shape, [r[2:] for r in rects if r[0] == layer and r[1] != n], d)
                hard[layer, :e, :] = hard[layer, -e:, :] = True
                hard[layer, :, :e] = hard[layer, :, -e:] = True
            hard[0] |= _rect_mask(self.shape, keep_top, hw)
            hard[1] |= _rect_mask(self.shape, keep_bottom, hw)
            dv = VIA_D / 2 + CLEAR + SLACK
            vh = _rect_mask(self.shape, [r[2:] for r in rects if r[1] != n], dv)
            # never a via in or touching one of its own pads (solder would wick into the hole)
            vh |= _rect_mask(self.shape, [r[2:] for r in rects if r[1] == n], VIA_D / 2 + 0.05)
            vh |= _rect_mask(self.shape, list(keep_top) + list(keep_bottom) + list(keep_via), VIA_D / 2)
            ev = int(np.ceil((EDGE + VIA_D / 2) / GRID))
            vh[:ev, :] = vh[-ev:, :] = True
            vh[:, :ev] = vh[:, -ev:] = True
            self.static[n] = (hard, vh)
            pm = np.zeros((2,) + self.shape, dtype=bool)
            for layer in (0, 1):
                pm[layer] = _rect_mask(self.shape, [r[2:] for r in rects if r[0] == layer and r[1] == n], 0.0)
            self.padmask[n] = pm
        self.hist = np.zeros((2,) + self.shape, dtype=np.float32)
        self.occ = np.zeros((2,) + self.shape, dtype=np.int16)
        self.env = {}                    # net -> bool (2, nx, ny) its keep-away region
        self.paths = {}                  # net -> list of paths [(l, i, j), ...]
        self.vias = {}                   # net -> [(i, j)]

    # ---- envelope of a routed net: where another (0.2 mm) track centre may not be
    def _envelope(self, n, paths, vias):
        env = np.zeros((2,) + self.shape, dtype=bool)
        # a 0.2 mm track centre closer than (half widths + clearance) is a clash; grid points
        # exactly that far or further are fine, so round down
        k = int(np.floor((self.width[n] / 2 + CLEAR + 0.1 + SLACK) / GRID - 1e-9))
        kv = int(np.floor((VIA_D / 2 + CLEAR + 0.1 + SLACK) / GRID - 1e-9))
        pm = self.padmask[n]
        for path in paths:
            for l, i, j in path:
                if pm[l, i, j]:
                    continue
                env[l, max(i - k, 0):i + k + 1, max(j - k, 0):j + k + 1] = True
        for i, j in vias:
            env[:, max(i - kv, 0):i + kv + 1, max(j - kv, 0):j + kv + 1] = True
        return env

    def _pad_cells(self, layers, r):
        x0, y0, x1, y1 = r
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        hx, hy = max((x1 - x0) / 2 * 0.4, GRID * 0.6), max((y1 - y0) / 2 * 0.4, GRID * 0.6)
        i0, i1 = int(np.ceil((cx - hx) / GRID)), int(np.floor((cx + hx) / GRID))
        j0, j1 = int(np.ceil((cy - hy) / GRID)), int(np.floor((cy + hy) / GRID))
        return [(l, i, j) for l in layers for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)]

    def _search(self, n, tree, goals, goal_centres, cost_map, hard, via_hard, box, via_pen):
        i_lo, j_lo, i_hi, j_hi = box
        goals = set(goals)
        if FAST:
            nx, ny = self.shape
            goal = np.zeros((2, nx, ny), dtype=np.uint8)
            for c in goals:
                goal[c] = 1
            out = np.zeros(200000, dtype=np.int32)
            k = FAST(nx, ny, np.ascontiguousarray(hard, dtype=np.uint8), np.ascontiguousarray(via_hard, dtype=np.uint8),
                     np.ascontiguousarray(cost_map, dtype=np.float32), np.ascontiguousarray(via_pen, dtype=np.float32), goal,
                     np.array([(c[0] * nx + c[1]) * ny + c[2] for c in tree], dtype=np.int32), len(tree),
                     np.array(goal_centres, dtype=np.int32).ravel(), len(goal_centres), np.array(box, dtype=np.int32),
                     BOTTOM_COST, VIA_COST, TURN_COST, out, len(out))
            if k < 0:
                raise MemoryError("ksearch")
            return [(int(c) // (nx * ny), int(c) // ny % nx, int(c) % ny) for c in out[:k][::-1]] or None
        best = {}
        prev = {}
        heap = []
        cnt = 0

        def h(i, j):
            m = 1 << 30
            for gi, gj in goal_centres:
                dx, dy = abs(i - gi), abs(j - gj)
                v = 10 * max(dx, dy) + 4 * min(dx, dy)
                if v < m:
                    m = v
            return m

        for c in tree:
            s = (c[0], c[1], c[2], -1)
            best[s] = 0
            heapq.heappush(heap, (h(c[1], c[2]), cnt, 0, s))
            cnt += 1
        while heap:
            f, _, g, s = heapq.heappop(heap)
            if g > best.get(s, 1 << 60):
                continue
            l, i, j, d = s
            if (l, i, j) in goals:
                path = [(l, i, j)]
                while s in prev:
                    s = prev[s]
                    path.append((s[0], s[1], s[2]))
                path.reverse()
                # drop repeated cells (layer changes keep i, j)
                return path
            for k, (di, dj, c) in enumerate(DIRS):
                a, b = i + di, j + dj
                if a < i_lo or b < j_lo or a > i_hi or b > j_hi:
                    continue
                if hard[l, a, b] and (l, a, b) not in goals:
                    continue
                if di and dj and (hard[l, i + di, j] or hard[l, i, j + dj]):
                    continue  # no corner cutting past a wall
                step = c * (BOTTOM_COST if l else 1) + cost_map[l, a, b]
                if d >= 0 and d != k:
                    step += TURN_COST
                ng = g + step
                t = (l, a, b, k)
                if ng < best.get(t, 1 << 60):
                    best[t] = ng
                    prev[t] = s
                    heapq.heappush(heap, (ng + h(a, b), cnt, ng, t))
                    cnt += 1
            if not via_hard[i, j]:
                t = (1 - l, i, j, -1)
                ng = g + VIA_COST + cost_map[1 - l, i, j] + via_pen[i, j]
                if ng < best.get(t, 1 << 60):
                    best[t] = ng
                    prev[t] = s
                    heapq.heappush(heap, (ng + h(i, j), cnt, ng, t))
                    cnt += 1
        return None

    def route_net(self, n, pres_fac):
        hard, via_hard = self.static[n]
        # run() has already taken this net's own envelope out of occ
        others = self.occ
        extra = int(round((self.width[n] / 2 - 0.1) / GRID))
        present = others > 0
        if extra > 0:
            present = _dilate_stack(present, extra)
        cost_map = (present * (pres_fac * 10) + self.hist * 10).astype(np.float32)
        # a via is 0.6 mm wide: charge it for any other net within its radius, on either layer
        via_pen = (_dilate(present[0] | present[1], 3) * (pres_fac * 40)).astype(np.float32) + self.hist.max(axis=0) * 10
        pads = self.pads[n]
        tree = list(self._pad_cells(*pads[0][1:]))
        todo = list(pads[1:])
        paths, vias = [], []
        while todo:
            goals, centres = {}, []
            for k, (pn, layers, r) in enumerate(todo):
                for c in self._pad_cells(layers, r):
                    goals[c] = k
                centres.append((int(round((r[0] + r[2]) / 2 / GRID)), int(round((r[1] + r[3]) / 2 / GRID))))
            pts = [(c[1], c[2]) for c in tree] + [(c[1], c[2]) for c in goals]
            m = int(MARGIN / GRID)
            box = (max(min(p[0] for p in pts) - m, 0), max(min(p[1] for p in pts) - m, 0),
                   min(max(p[0] for p in pts) + m, self.nx - 1), min(max(p[1] for p in pts) + m, self.ny - 1))
            path = self._search(n, tree, goals.keys(), centres, cost_map, hard, via_hard, box, via_pen)
            if path is None:
                return None
            k = goals[path[-1]]
            for a, b in zip(path, path[1:]):
                if a[0] != b[0]:
                    vias.append((a[1], a[2]))
                    rr = int(np.ceil((VIA_D + 0.3) / GRID))
                    via_hard = via_hard.copy()
                    via_hard[max(a[1] - rr, 0):a[1] + rr + 1, max(a[2] - rr, 0):a[2] + rr + 1] = True
            paths.append(path)
            tree += path + self._pad_cells(*todo[k][1:])
            todo.pop(k)
        return paths, vias

    def conflicts(self):
        """Cells where a net's centre line sits inside another net's keep-away region."""
        bad = np.zeros((2,) + self.shape, dtype=bool)
        count = 0
        for n in self.paths:
            others = self.occ - self.env[n].astype(np.int16)
            extra = int(round((self.width[n] / 2 - 0.1) / GRID))
            o = others > 0
            if extra > 0:
                o = np.stack([_dilate(o[l], extra) for l in (0, 1)])
            pm = self.padmask[n]
            for path in self.paths[n]:
                for l, i, j in path:
                    if o[l, i, j] and not pm[l, i, j]:
                        bad[l, i, j] = True
                        count += 1
            kv = int(np.ceil((VIA_D / 2 - 0.1) / GRID))
            for i, j in self.vias[n]:
                for l in (0, 1):
                    if o[l, max(i - kv, 0):i + kv + 1, max(j - kv, 0):j + kv + 1].any():
                        bad[l, i, j] = True
                        count += 1
        return count, bad

    def warm_start(self, paths, new_parts, new_rects):
        """Keep the tracks of an earlier, checked board: every net with no pad on a new part and no
        track or via too close to one. Returns the nets that have to be routed."""
        for n in self.nets:
            if n not in paths or any(p[0].split(".")[0] in new_parts for p in self.pads[n]):
                continue
            old = [[tuple(c) for c in p] for p in paths[n]]
            vias = [(a[1], a[2]) for p in old for a, b in zip(p, p[1:]) if a[0] != b[0]]
            other = [r for r in new_rects if r[1] != n]
            walls = [_rect_mask(self.shape, [r[2:] for r in other if r[0] == l], self.width[n] / 2 + CLEAR + SLACK)
                     for l in (0, 1)]
            vwall = _rect_mask(self.shape, [r[2:] for r in other], VIA_D / 2 + CLEAR + SLACK)
            if any(walls[l][i, j] for p in old for l, i, j in p) or any(vwall[v] for v in vias):
                continue
            self.paths[n], self.vias[n] = old, vias
            self.env[n] = self._envelope(n, old, vias)
            self.occ += self.env[n].astype(np.int16)
        return [n for n in self.nets if n not in self.paths]

    def run(self, order, iterations=60, active=None):
        """active: nets to route in the first pass (None = all). Then only those in conflict."""
        pres_fac = 4.0 if active is not None else 0.5   # kept tracks: go round them from the start
        failed = []
        partial = active is not None
        for it in range(iterations):
            failed = []
            for n in order:
                if partial and n not in active:
                    continue
                if n in self.env:
                    self.occ -= self.env[n].astype(np.int16)
                res = self.route_net(n, pres_fac)
                if res is None:
                    failed.append(n)
                    self.env.pop(n, None)
                    self.paths.pop(n, None)
                    self.vias.pop(n, None)
                    continue
                self.paths[n], self.vias[n] = res
                self.env[n] = self._envelope(n, *res)
                self.occ += self.env[n].astype(np.int16)
            count, bad = self.conflicts()
            worst = sorted(((sum(1 for p in self.paths[n] for l, i, j in p if bad[l, i, j]), n) for n in self.paths), reverse=True)[:6]
            import time
            self.log(time.strftime("%H:%M:%S ") + "pass %d: %d conflict cells, %d nets unroutable %s; worst %s" % (it + 1, count, len(failed), failed, [(n, c) for c, n in worst if c]))
            if count == 0 and not failed:
                return []
            self.hist += _dilate_stack(bad, 2).astype(np.float32) * 2.0
            pres_fac = min(pres_fac * 2.0, 32.0)   # capped, so the history can still break a tie between two nets
            # route the nets in trouble first next time
            trouble = set(failed) | {n for n in self.paths if any(bad[l, i, j] for p in self.paths[n] for l, i, j in p)}
            active = trouble
            order = [n for n in order if n in trouble] + [n for n in order if n not in trouble]
        return failed or ["conflicts left"]


def _dilate_stack(b, k):
    return np.stack([_dilate(b[l], k) for l in range(b.shape[0])])


def path_cost(path, cost_map, via_pen):
    """What the search minimises, to compare its two versions."""
    g, d = 0.0, -1
    for a, b in zip(path, path[1:]):
        if a[0] != b[0]:
            g, d = g + VIA_COST + cost_map[b] + via_pen[b[1], b[2]], -1
            continue
        k = [q[:2] for q in DIRS].index((b[1] - a[1], b[2] - a[2]))
        g += DIRS[k][2] * (BOTTOM_COST if b[0] else 1) + cost_map[b] + (TURN_COST if d >= 0 and d != k else 0)
        d = k
    return g


def segments(path):
    """Grid path -> [(layer, (i0, j0), (i1, j1))] straight runs, and via points."""
    segs, vias = [], []
    start = path[0]
    for a, b, c in zip(path, path[1:], path[2:] + [None]):
        if a[0] != b[0]:
            if start[1:] != a[1:]:
                segs.append((a[0], start[1:], a[1:]))
            vias.append(a[1:])
            start = b
            continue
        if c is None or c[0] != b[0] or (c[1] - b[1], c[2] - b[2]) != (b[1] - a[1], b[2] - a[2]):
            if start[1:] != b[1:]:
                segs.append((b[0], start[1:], b[1:]))
            start = b
    return segs, vias


if __name__ == "__main__":
    # python kroute.py build  -> ksearch.dll, with the C compiler inside MATLAB
    import shutil
    import subprocess
    import tempfile
    here = os.path.dirname(os.path.abspath(__file__))
    with tempfile.TemporaryDirectory() as t:
        shutil.copy(os.path.join(here, "ksearch.c"), t)
        with open(os.path.join(t, "ksearch.def"), "w") as f:
            f.write("LIBRARY ksearch\nEXPORTS\nksearch\n")
        subprocess.run([LCC + r"\bin\lcc64.exe", "-I" + LCC + r"\include64", "ksearch.c"], cwd=t, check=True)
        subprocess.run([LCC + r"\bin\lcclnk64.exe", "-dll", "-L" + LCC + r"\lib64", "ksearch.obj", "ksearch.def",
                        "-o", "ksearch.dll"], cwd=t, check=True)
        shutil.copy(os.path.join(t, "ksearch.dll"), here)
    print("ksearch.dll built")
