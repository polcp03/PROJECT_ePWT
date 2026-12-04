"""Rev G VCU perfboard: placement by hand, wires by a grid router, checks.
Board 24 x 30 holes (7x9 cm). x = column 0..23, y = row 0..29.
All wires run on the solder side. Bare buses/rails are fixed; insulated wires are routed.
Insulated wires may cross another run at right angles (cost), never pass through a pin."""
import heapq, json, math, sys, random

W, H = 24, 30
PLAN = {'THRI', 'THR'}

pins = {}   # (x,y) -> (net, owner)
def pin(x, y, net, owner):
    assert (x, y) not in pins, ('dup pin', x, y, pins[(x, y)], owner)
    assert 0 <= x < W and 0 <= y < H, ('off board', x, y, owner)
    pins[(x, y)] = (net, owner)

ESP_L = ['3V3','EN','VP','VN','34','35','32','33','25','26','27','14','12','GND','13','D2','D3','CMD','5V']
ESP_R = ['GND','23','22','TX','RX','21','GND','19','18','5','17','16','4','0','2','15','D1','D0','CLK']
# rev F pin map (from the photos of the real parts, 26-Nov): CAN header is INT..VCC top to bottom,
# so CAN is on 25 (SCK) / 26 (SI) / 27 (SO, divider) / 14 (CS); SD on 19/18/5/17 as in rev E
LNET = {'3V3':'V33','34':'WHL','35':'THR','32':'BRL','25':'CSCK','26':'CSI','33':'CSON','14':'CCS','GND':'GND','5V':'V5'}
RNET = {'GND':'GND','22':'SCL','21':'SDA','19':'DMISO','18':'DSCK','5':'DMOSI','17':'DCS'}
EL, ER, E0 = 11, 20, 11   # as soldered (photo 26-Nov): rows 9 holes apart, columns L and U
for i, n in enumerate(ESP_L): pin(EL, E0+i, LNET.get(n, 'NC'), 'ESP')
for i, n in enumerate(ESP_R): pin(ER, E0+i, RNET.get(n, 'NC'), 'ESP')
ESP_GND = [(EL, E0+ESP_L.index('GND')), (ER, E0), (ER, E0+6)]   # joined inside the DevKit

IMU_ORDER = ['VIN','3V3','GND','SCL','SDA','CS','SA0']              # col 22, rows 2..8 (VIN on board row 28, confirmed 27-Nov), label side up, body to the left
IMU_NET = ['V33','V33','GND','SCL','SDA','NC','NC']
for i, n in enumerate(IMU_NET): pin(22, 2+i, n, 'IMU')

SD_ORDER = ['GND','MISO','CLK','MOSI','CS','3V3']                    # col 21, rows 17..22, module to the right
SD_NET = ['GND','DMISO','DSCK','DMOSI','DCS','V33']
for i, n in enumerate(SD_NET): pin(22, 17+i, n, 'SD')

CAN_ORDER = ['INT','SCK','SI','SO','CS','GND','VCC']                 # col 8, rows 18..24, module to the left
CAN_NET = ['NC','CSCK','CSI','CSO','CCS','GND','V5']
for i, n in enumerate(CAN_NET): pin(8, 18+i, n, 'CAN')   # as soldered 27-Nov: column I, two free columns to the ESP32
HDR = []
MODS = dict(CAN=dict(col=8, row=18, order=CAN_ORDER, nets=CAN_NET, side='left'),
            SD=dict(col=22, row=17, order=SD_ORDER, nets=SD_NET, side='right'),
            IMU=dict(col=22, row=2, order=IMU_ORDER, nets=IMU_NET, side='left'))

# rev I (27-Nov, Pol's idea): J1 removed. The 5 V input shares J3's +5V screw with the wheel sensor,
# and its ground goes to J4's GND screw. J3 sits on the left edge under J4; J2 takes J3's old place.
TERMS = [
 {'id':'J2','side':'top','pins':[[5,0],[7,0],[9,0]],'lab':['GND','SIG','+3V3'],'nets':['GND','THRI','V33'],'plan':1},
 {'id':'J4','side':'left','pins':[[0,2],[0,4],[0,6]],'lab':['CAN−','GND','BRK'],'nets':['GND','GND','BRL']},
 {'id':'J3','side':'left','pins':[[0,8],[0,10],[0,12]],'lab':['GND','+5V','SIG'],'nets':['GND','V5','WHL']},
]
for t in TERMS:
    for (x, y), n in zip(t['pins'], t['nets']): pin(x, y, n, t['id'])

# passives on every other column, so no two parts share neighbouring holes
# rev J (27-Nov): as few parts and wires as possible. Every resistor stands next to the pins it joins,
# its own legs bent over to them: no wire to any resistor. No R7 (GPIO 32 uses its internal pull-up).
# CAN SO goes through R1/R2 to GPIO 33, the pin on the free row above, so the divider needs no wire.
# Filter capacitors C9, C6 are fitted later straight into the screw terminals.
PARTS = [
 dict(id='R3',t='r',a=[10,15],b=[10,11],v='10 kΩ',nets=['WHL','V33']),
 dict(id='R1',t='r',a=[9,21],b=[9,18],v='1 kΩ',nets=['CSO','CSON']),
 dict(id='R2',t='r',a=[10,18],b=[10,24],v='2 kΩ',nets=['CSON','GND']),
 dict(id='R4',t='r',a=[7,2],b=[7,6],v='1 kΩ',nets=['THRI','THR'],plan=1),
 dict(id='R5',t='r',a=[5,6],b=[5,2],v='100 kΩ',nets=['THR','GND'],plan=1),
 dict(id='C2',t='c',a=[9,16],b=[9,14],v='100 nF',nets=['THR','GND'],plan=1),
]
for p in PARTS:
    pin(*p['a'], p['nets'][0], p['id']); pin(*p['b'], p['nets'][1], p['id'])

STANDOFFS = []
KO = set()
# no wire runs along the screw-terminal rows: every wire leaves its screw pin straight into the board
NOGO = ({(x, 0) for x in range(24)} | {(0, y) for y in range(30)} | {(1, y) for y in range(15)} | {(x, y) for x in range(17) for y in (1, 2)}) - set(pins)

BUSES = [('GND', [[0,2],[2,2],[2,4],[0,4]])]
MANUAL = [
 ('GND', [(20,17),(22,17)]), ('DMISO', [(20,18),(22,18)]), ('DSCK', [(20,19),(22,19)]),
 ('DMOSI', [(20,20),(22,20)]), ('DCS', [(20,21),(22,21)]),
 ('CSO', [(8,21),(9,21)]), ('CSON', [(9,18),(11,18)]), ('GND', [(10,24),(11,24)]),
 ('WHL', [(10,15),(11,15)]), ('V33', [(10,11),(11,11)]), ('V33', [(22,2),(22,3)]),
 ('THR', [(9,16),(11,16)]), ('THR', [(5,6),(7,6)]), ('THRI', [(7,0),(7,2)]), ('GND', [(5,0),(5,2)]),
 ('CSCK', [(8,19),(11,19)]), ('CSI', [(8,20),(11,20)]), ('CCS', [(8,22),(11,22)]),
 # Pol's own IMU wires (already soldered his way; drawn only so the nets close)
 ('GND', [(22,4),(21,4),(21,11),(20,11)]), ('V33', [(22,3),(14,3),(14,11),(11,11)]),
 # the main runs, laid by hand in straight lanes
 ('BRL', [(0,6),(3,6),(3,7),(6,7),(6,17),(11,17)]),
 ('GND', [(0,8),(4,8),(4,23),(8,23)]),
 ('V5', [(0,10),(3,10),(3,24),(8,24)]),
 ('GND', [(2,4),(2,8)]),
 ('WHL', [(0,12),(5,12),(5,15),(10,15)]),
 ('V5', [(8,24),(8,29),(11,29)]),
 ('GND', [(8,23),(10,23),(10,24)]),
 ('V33', [(9,0),(9,11),(10,11)]),
]
BRIDGE = set(range(15))   # MANUAL entries that are bare: resistor legs bent over to a pin
# no wire along the screw-terminal rows or beside them, and none through the two columns of the resistors

def cells(path):
    out = []
    for (x0,y0),(x1,y1) in zip(path, path[1:]):
        dx = (x1>x0)-(x1<x0); dy = (y1>y0)-(y1<y0)
        assert dx == 0 or dy == 0, (path,)
        x, y = x0, y0
        while (x, y) != (x1, y1):
            out.append((x, y)); x += dx; y += dy
    out.append(tuple(path[-1]))
    return out

def simplify(path):
    path = [tuple(p) for p in path]
    out = [path[0]]
    for i in range(1, len(path)-1):
        a, b, c = out[-1], path[i], path[i+1]
        if (a[0] == b[0] == c[0]) or (a[1] == b[1] == c[1]): continue
        out.append(b)
    out.append(path[-1])
    return out

class Board:
    def __init__(self):
        self.occ = {}; self.wires = []; self.cross = 0
    def ori(self, cs, i):
        if i == 0 or i == len(cs)-1: return 'x'
        a, b, c = cs[i-1], cs[i], cs[i+1]
        if a[1] == b[1] == c[1]: return 'h'
        if a[0] == b[0] == c[0]: return 'v'
        return 'x'
    def place(self, net, path, bare=False, plan=False):
        cs = cells(path)
        for i, h in enumerate(cs):
            o = self.ori(cs, i)
            end = i in (0, len(cs)-1)
            if h in KO: raise ValueError(f'{net} through keep-out {h}')
            if h in pins:
                if pins[h][0] == net and (end or bare):
                    if bare: self.occ[h] = dict(net=net, kind='bus', ori='x')
                    continue
                raise ValueError(f'{net} through pin {h} {pins[h]}')
            if h in self.occ:
                q = self.occ[h]
                if q['net'] == net and end: continue
                if q['net'] != net and o in 'hv' and q['ori'] in 'hv' and o != q['ori'] and not (bare and q['kind']=='bus'):
                    self.cross += 1
                    if q['kind'] != 'bus': self.wx = getattr(self, 'wx', 0) + 1
                    continue
                raise ValueError(f'{net} overlaps {q} at {h}')
            self.occ[h] = dict(net=net, kind='bus' if bare else 'wire', ori=o)
        self.wires.append(dict(n=net, b=1 if bare else 0, plan=1 if plan else 0, p=[list(p) for p in simplify(path)]))
    def tree(self, net):
        s = {h for h, q in self.occ.items() if q['net'] == net}
        return s
    def route(self, net, srcs, targets, bend=2, cross=int(sys.argv[3]) if len(sys.argv)>3 else 12):
        srcs = set(srcs); targets = set(targets) - srcs
        pq = [(0, i, s, None, (s,)) for i, s in enumerate(sorted(srcs))]; heapq.heapify(pq); best = {}; k = len(pq)
        while pq:
            c, _, h, d, path = heapq.heappop(pq)
            if h in targets: return list(path)
            key = (h, d)
            if best.get(key, 1e9) <= c: continue
            best[key] = c
            for dd in ((1,0),(-1,0),(0,1),(0,-1)):
                n = (h[0]+dd[0], h[1]+dd[1])
                if not (0 <= n[0] < W and 0 <= n[1] < H) or n in KO or n in NOGO: continue
                step = 1 + (bend if d is not None and d != dd else 0)
                k += 1
                if n in targets:
                    heapq.heappush(pq, (c+step, k, n, dd, path+(n,))); continue
                if n in pins: continue
                if n in self.occ:
                    q = self.occ[n]
                    if q['net'] == net or q['ori'] not in 'hv': continue
                    perp = (q['ori'] == 'h' and dd[0] == 0) or (q['ori'] == 'v' and dd[1] == 0)
                    if not perp: continue
                    cc = 3 if q['kind'] == 'bus' else cross
                    n2 = (n[0]+dd[0], n[1]+dd[1])
                    if not (0 <= n2[0] < W and 0 <= n2[1] < H) or n2 in KO or n2 in NOGO: continue
                    if n2 in targets:
                        heapq.heappush(pq, (c+step+cc, k, n2, dd, path+(n, n2))); continue
                    if n2 in pins or n2 in self.occ: continue
                    heapq.heappush(pq, (c+step+cc+1, k, n2, dd, path+(n, n2))); continue
                heapq.heappush(pq, (c+step, k, n, dd, path+(n,)))
        return None
    def comps(self, net):
        holes = {h for h, (n, _) in pins.items() if n == net}
        holes |= {h for h, q in self.occ.items() if q['net'] == net}
        par = {h: h for h in holes}
        def f(a):
            while par[a] != a:
                par[a] = par[par[a]]; a = par[a]
            return a
        if net == 'GND':
            for g in ESP_GND[1:]: par[f(g)] = f(ESP_GND[0])
        for w in self.wires:
            if w['n'] != net: continue
            cs = [c for c in cells(w['p']) if c in par]
            for c in cs[1:]: par[f(c)] = f(cs[0])
        groups = {}
        for h in holes: groups.setdefault(f(h), set()).add(h)
        return list(groups.values())
    def connect(self, net):
        while True:
            cs = self.comps(net)
            if len(cs) <= 1: return []
            buses = {h for h, q in self.occ.items() if q['net'] == net and q['kind'] == 'bus'}
            cs.sort(key=lambda g: (-len(g & buses), -len(g)))
            main = cs[0]
            bestp = None
            for g in cs[1:]:
                p = self.route(net, g, main)
                if p and (bestp is None or len(p) < len(bestp)): bestp = p
            if not bestp: return [sorted(g)[0] for g in cs[1:]]
            self.place(net, bestp, plan=net in PLAN)

def build(order, seed=None):
    b = Board()
    for net, p in BUSES: b.place(net, p, bare=True)
    for i, (net, p) in enumerate(MANUAL): b.place(net, p, bare=i in BRIDGE, plan=net in PLAN)
    fails = {}
    for net in order:
        try:
            f = b.connect(net)
        except ValueError as e:
            f = [str(e)]
        if f: fails[net] = f
    length = sum(len(cells(w['p'])) for w in b.wires if not w['b'])
    return b, fails, length

NETS = sorted({n for n, _ in pins.values() if n != 'NC'})
best = None
rng = random.Random(int(sys.argv[4]) if len(sys.argv)>4 else 1)
base = ['CSO','CSON','SCL','SDA','WHL','THRI','THR','BRL','V5','V33','GND']
for it in range(int(sys.argv[2]) if len(sys.argv) > 2 else 200):
    order = base[:] if it == 0 else rng.sample(base, len(base))
    b, fails, length = build(order)
    score = 10000*sum(len(v) for v in fails.values()) + 40*getattr(b,'wx',0) + 4*b.cross + length
    if best is None or score < best[0]:
        best = (score, order, b, fails, length)
        print(it, 'score', score, 'fails', {k: len(v) for k, v in fails.items()}, 'cross', b.cross, 'len', length, flush=True)

score, order, b, fails, length = best
print('BEST', score, 'fails', fails, 'crossings', b.cross, 'wire-wire', getattr(b,'wx',0), 'wire length', length)
print('order', order)

# connectivity check: every pin of a net reachable through the net's runs
def check(b):
    errs = []
    for net in NETS:
        node = {}
        def find(a):
            while node.setdefault(a, a) != a: a = node[a]
            return a
        def uni(a, c): node[find(a)] = find(c)
        for w in b.wires:
            if w['n'] != net: continue
            cs = cells(w['p'])
            for q in cs: uni(cs[0], q)
        if net == 'GND':
            for g in ESP_GND[1:]: uni(g, ESP_GND[0])
        terms = [h for h, (n, _) in pins.items() if n == net]
        roots = {find(t) for t in terms}
        if len(roots) > 1: errs.append((net, len(roots)))
    return errs
print('connectivity errors:', check(b))

json.dump(dict(WIRES=b.wires, PARTS=PARTS, TERMS=TERMS, KO=sorted(KO), STANDOFFS=STANDOFFS, HDR=HDR, ESP=dict(lx=EL, rx=ER, y0=E0), MODS=MODS, BRIDGES=sorted(BRIDGE), ESP_GND=ESP_GND,
               PINS={f'{x},{y}': v for (x, y), v in pins.items()}),
          open(sys.argv[1] if len(sys.argv) > 1 else 'revg.json', 'w', encoding='utf-8'), ensure_ascii=False)

grid = [['.' for _ in range(W)] for _ in range(H)]
for h in KO: grid[h[1]][h[0]] = '#'
for h, o in b.occ.items():
    grid[h[1]][h[0]] = '=' if o['kind'] == 'bus' else ('+' if o['ori'] == 'x' else ('-' if o['ori'] == 'h' else '|'))
for h, (n, ow) in pins.items(): grid[h[1]][h[0]] = 'o' if n != 'NC' else 'x'
print('   ' + ' '.join(str(x % 10) for x in range(W)))
for y in range(H): print(f'{y:2d} ' + ' '.join(grid[y]))
