"""Build the interactive VCU perfboard page (revision G) from a layout JSON.

Usage:  python build_perfboard.py <revg.json> <out.html>

The JSON (written by route_perfboard.py) holds the placement: WIRES, PARTS, TERMS,
PINS, ESP (pin-row columns and first row), MODS (CAN, SD and IMU headers), BRIDGES
(indexes into route_perfboard.py's MANUAL list of the bare entries: solder blobs
and bare links) and ESP_GND (the ESP32 board's GND pins, joined inside the module).
KO, STANDOFFS and HDR are rev D leftovers and must be empty.

Rev G is the board redrawn around what is already soldered (ESP32, SD, IMU), with the
positions read from a photo. The real board prints letters A-X across the top and numbers
030 (top) to 001 (bottom) down the side, so the page names every hole that way ("L19").
In the hand-written texts a hole is written [[x,y]] in JSON indexes, a column [[cX]] and a
row [[rY]]; board_names() turns them into the printed names, so no arithmetic is done by hand.

This script adds the words, works out the route and the build stage of every run from the
data, checks the data for shorts, wires through pins and loose ends, checks that the facts
the page text relies on are still true in the JSON, prints what it finds, and writes a
self-contained HTML page. The page text lives here; never edit the HTML by hand.
"""
import json
import re
import sys
from collections import defaultdict

W, H = 24, 30  # holes: 61 x 76 mm on a 7 x 9 cm board
HOLE = 2.54    # mm
REV = 'G'

# NodeMCU ESP-32S (38 pins), top to bottom, USB at the bottom. Confirmed from the photo of
# the underside, 26-Nov-2026: same order as the Espressif DevKitC V4. The board prints
# SVP, SVN, P34 ... SD2, SD3; the short names below are the same pins.
ESP_L = ['3V3', 'EN', 'VP', 'VN', '34', '35', '32', '33', '25', '26', '27', '14', '12', 'GND', '13', 'D2', 'D3', 'CMD', '5V']
ESP_R = ['GND', '23', '22', 'TX', 'RX', '21', 'GND', '19', '18', '5', '17', '16', '4', '0', '2', '15', 'D1', 'D0', 'CLK']

# Module bodies in mm: (across, away from the header) x (along the header).
# CAN nominal; IMU from the photo (about 18 x 13 mm); SD not measured, drawn approximate.
BODY = {'CAN': (44, 28), 'IMU': (13, 18), 'SD': (23, 20)}

# Build stages. 0 = already soldered (ESP32, SD, IMU). Each part and terminal belongs to one.
DONE = {'ESP', 'SD', 'IMU'}
OWNER_STAGE = {'ESP': 0, 'SD': 0, 'IMU': 0, 'CAN': 0, 'J3': 0, 'J4': 0, 'J2': 0, 'R1': 2, 'R2': 2, 'R3': 3,
               'R4': 4, 'R5': 4, 'C2': 4}
LATER = set()   # filter capacitors Pol does not have yet: the board works on the bench without them
STAGE_NAME = {0: 'already soldered', 1: 'stage 1, power', 2: 'stage 2, CAN', 3: 'stage 3, wheel', 4: 'stage 4, throttle', 5: 'stage 5, brake'}


def hole(x, y):
    """Printed name of a hole: letter A-X for the column, number 30..1 for the row."""
    return f"{chr(65 + int(x))}{H - int(y)}"


def board_names(s):
    s = re.sub(r'\[\[(\d+),(\d+)\]\]', lambda m: hole(m[1], m[2]), s)
    s = re.sub(r'\[\[c(\d+)\]\]', lambda m: chr(65 + int(m[1])), s)
    return re.sub(r'\[\[r(\d+)\]\]', lambda m: str(H - int(m[1])), s)


# ---------------------------------------------------------------- words
# The 'd' texts say what a net is for and where it goes in words. The exact holes of every
# run are not written here: routes() works them out from WIRES and the page lists them.
NETS = {
 'GND': {'n': 'GND · ground', 'c': '#1d1d1d', 'd': "A single node, four wires. One: J4's two ground screws (CAN− and GND) joined by a short wire or a bare leg, [[0,2]] to [[2,2]], down to [[2,4]] and back to [[0,4]]. Two: from there down column [[c2]] to J3's ground wire at [[2,8]]. Three: J3's GND screw along row [[r8]], down column [[c4]] and along row [[r23]] to the CAN module's GND pin. Four: from that pin two holes right and one down to R2's lower pad at [[10,24]], whose leg is bent over to the ESP32 GND pin. The ESP32's three GND pins are joined inside its board. The SD and IMU grounds are already soldered your own way. The 5 V supply's ground goes into J4's GND screw, together with the brake return. The board touches the vehicle only through J4's CAN− screw (DEC-004): it floats on its 12 V battery."},
 'V5': {'n': '+5 V', 'c': '#d63a2c', 'd': "5.3 V from the DC-DC converter, powered by the separate 12 V battery, never by the 13S pack. There is no separate power terminal: the supply's +5 V wire and the wheel sensor's +5 V wire go together into J3's +5V screw (twist the two together before tightening). Two wires on the board. One from that screw along row [[r10]], down column [[c3]] and along row [[r24]] to the CAN module's VCC pin. One from the VCC pin down column [[c8]] and along the bottom row to the ESP32's 5V pin. The SD is not on it: it is a 3.3 V module."},
 'V33': {'n': '+3.3 V', 'c': '#f08c1a', 'd': "From the ESP32 regulator (3V3 pin, top of the left row). R3's upper leg is bent over to that pin: no wire. Later, for the throttle, one wire comes straight down column [[c9]] from J2's +3V3 screw to R3's upper pad at [[10,11]]. The IMU and SD ends are already soldered your own way: only the continuity test says whether they are right. An ESP32 input is never pulled to 5 V: it does not tolerate it."},
 'CSCK': {'n': 'CAN · SCK', 'c': '#c99700', 'g': 'GPIO 25', 'd': "SPI clock of the CAN module (SPI is the serial bus between the ESP32 and the chip; 4 MHz here). One short wire straight along the row, from the module's SCK pin in column [[c8]] to GPIO 25 in column [[c11]]. It passes over the two free pads between them without touching them."},
 'CSI': {'n': 'CAN · SI', 'c': '#2d6fd8', 'g': 'GPIO 26', 'd': "Data from the ESP32 to the MCP2515 (the CAN controller chip). One short wire straight along the row, from the module's SI pin to GPIO 26."},
 'CSO': {'n': 'CAN · SO (0–5 V)', 'c': '#2e9e4c', 'd': "Data from the MCP2515 to the ESP32. The module runs at 5 V, so this line swings 0–5 V: it is the one CAN signal that is NOT wired straight across. R1's lower leg stands in the next hole, [[9,21]]: bend it over to the SO pin and solder. GPIO 27, on the same row, stays unconnected."},
 'CSON': {'n': 'CAN · SO at 3.3 V', 'c': '#86d39a', 'g': 'GPIO 33', 'd': "After the divider R1 1 kΩ / R2 2 kΩ: 5 V × 2/3 = 3.3 V. No wire at all: the two resistors stand in the two free columns between the module and the ESP32. R1 goes up column [[c9]] from [[9,21]] to [[9,18]]; R2 goes down column [[c10]] from [[10,18]] to [[10,24]]. On row [[r18]] R1's upper leg is bent across R2's pad to GPIO 33 at [[11,18]], so the three meet. At the bottom R2's leg is bent over to the ESP32 GND pin at [[11,24]]. GPIO 33 was free; the firmware takes CAN MISO from it."},
 'CCS': {'n': 'CAN · CS', 'c': '#8a52d6', 'g': 'GPIO 14', 'd': "CAN chip select. One short wire straight along the row, from the module's CS pin to GPIO 14. GPIO 14 toggles for a moment at boot; the firmware resets the MCP2515 when it starts, so it should do no harm (carried over from the earlier pin map, not re-checked)."},
 'DMISO': {'n': 'SD · MISO', 'c': '#2e9e4c', 'g': 'GPIO 19', 'd': "Data from the card to the ESP32. Already soldered: SD MISO to GPIO 19, two holes to its left, with one empty column between them. A 3.3 V module talks at 3.3 V: no divider."},
 'DSCK': {'n': 'SD · CLK', 'c': '#c99700', 'g': 'GPIO 18', 'd': "SPI clock of the microSD. Already soldered: SD CLK to GPIO 18, two holes to its left."},
 'DMOSI': {'n': 'SD · MOSI', 'c': '#2d6fd8', 'g': 'GPIO 5', 'd': "Data from the ESP32 to the card. Already soldered: SD MOSI to GPIO 5. GPIO 5 is a strapping pin (read once at power-up to choose the boot mode) and must not be held low at boot; the card's input should not do it. Check: the board boots with the card in."},
 'DCS': {'n': 'SD · CS', 'c': '#8a52d6', 'g': 'GPIO 17', 'd': "Card select. Already soldered: SD CS to GPIO 17. Confirmed from the photo, 26-Nov: the board is an ESP-32S, a WROOM-type module with no PSRAM (extra memory chip), so GPIO 16 and 17 are free."},
 'WHL': {'n': 'Wheel', 'c': '#13a3b6', 'g': 'GPIO 34', 'd': "Front wheel 3144 Hall sensor on J3 (SIG), open collector. R3 10 kΩ to 3.3 V, because GPIO 34 has no internal pull-up. R3 stands right beside the ESP32 in column [[c10]], from [[10,11]] to [[10,15]], with its legs bent over to the 3V3 pin and to GPIO 34: no wire to the resistor. One wire from J3's SIG screw along row [[r12]], down column [[c5]] and along row [[r15]] to R3's lower pad. The 1 nF filter (C9, DEC-008) is fitted later, straight into J3's SIG and GND screws."},
 'THRI': {'n': 'Throttle (0.80–2.60 V)', 'c': '#d9469c', 'plan': 1, 'd': "Output of the Hall throttle on J2, powered at 3.3 V (measured 5-Nov: 0.80 V at rest, 2.60 V fully open). No divider needed. A bare link (a cut resistor leg) drops from the SIG screw of J2 two holes down column [[c7]] into R4, the series resistor of the filter before the ESP32."},
 'THR': {'n': 'Filtered throttle', 'c': '#f29bcd', 'g': 'GPIO 35', 'plan': 1, 'd': "R4 1 kΩ in series and C2 100 nF to ground: a 1.6 kHz filter, which attenuates the inverter's 30 kHz about 19 times before the analog-to-digital converter (ADC). R5 100 kΩ to ground: if the cable breaks, the pin falls to 0 V and the code sets zero torque. A bare link on row [[r6]] joins R4 and R5. One wire goes from R4 down column [[c7]] to C2's pad at [[9,16]]; C2 stands in column [[c9]] and its leg is bent across to GPIO 35. ADC1, because ADC2 does not read with Wi-Fi on."},
 'BRL': {'n': 'Front brake', 'c': '#a4d94a', 'g': 'GPIO 32', 'd': "Switch to ground on J4 BRK, normally open (measured 2-Nov): it closes only when braking. No resistor on the board: GPIO 32 uses the ESP32's internal pull-up (about 45 kΩ, INPUT_PULLUP in the firmware) and 10–20 ms debounce in code. If it ever reads false braking on the quad, add 10 kΩ from GPIO 32 to 3V3. If the cable breaks, it reads \"not braking\". It is the only brake input: the rear switch is faulty and not wired. One wire from J4's BRK screw to GPIO 32."},
 'SDA': {'n': 'IMU · SDA', 'c': '#f5f5f5', 'g': 'GPIO 21', 'd': "I2C data to the IMU (I2C is the two-wire bus; the IMU is the motion sensor). On the board with no cable (DEC-008). Already soldered your own way: IMU SDA to GPIO 21. The drawn route is only one way to do it. The module usually has its own pull-ups; only if not, add 4.7 kΩ to 3V3."},
 'SCL': {'n': 'IMU · SCL', 'c': '#8f969e', 'g': 'GPIO 22', 'd': "I2C clock, at 100 kHz. Already soldered your own way: IMU SCL to GPIO 22. The drawn route is only one way to do it. Firmware: bus-lockup recovery (up to 9 clock pulses) and an I2C error counter in the log."},
}

# {a} and {b} = the printed names of the holes of the part's two leads, filled in from the JSON
PART_D = {
 'R1': "Upper half of the SO divider, standing in column [[c9]] from {a} to {b}. Lower leg bent over to the CAN SO pin, upper leg bent across to GPIO 33. With R2 it brings the MCP2515's 5 V down to 3.3 V. Stage 2.",
 'R2': "Lower half of the SO divider, in column [[c10]] from {a} to {b}. Upper pad shared with R1's bent leg, lower leg bent over to the ESP32 GND pin. Stage 2.",
 'R3': "Wheel pull-up, standing beside the ESP32 from {a} to {b}: one leg bent to GPIO 34, the other to the 3V3 pin. The 3144 Hall sensor only pulls to ground: without this resistor the pin floats. Stage 3.",
 'C9': "Wheel input filter (DEC-008), from {a} to {b}, right behind J3's SIG screw: with R3 10 kΩ, τ = 10 µs, corner 16 kHz. The wheel sends ~115 pulses/s at 40 km/h, so the pulses pass untouched and the switching spikes do not. 1 nF, marked 102: still to buy. The board works on the bench without it. Stage 3.",
 'R4': "Series resistor of the throttle filter, from {a} to {b}, under the SIG screw of J2. A bare link joins its top leg to the screw and another joins its bottom leg to R5. With C2 it cuts at 1.6 kHz. Stage 4.",
 'C2': "Filter capacitor (1 kΩ · 100 nF = 0.1 ms): removes the inverter noise without the rider noticing. The one 100 nF capacitor you have (marked 104) goes here. It stands in column [[c9]] from {a} to {b}: one leg bent across to GPIO 35, the other on a ground wire. Stage 4.",
 'R5': "Pull-down, from {a} to {b}, under the GND screw of J2: if the cable breaks, the pin falls to 0 V and the code sets zero torque. High enough not to load the throttle: check that rest and full-open move less than 10 mV when fitting it. Stage 4.",
 'R7': "Front brake pull-up, from {a} to {b}. The internal one (~45 kΩ) is weak for a long cable next to the VESC (the motor controller). Stage 5.",
 'C4': "Front brake filter, from {a} to {b}, right behind J4's BRK screw. 100 nF, marked 104: one more to buy. The board works on the bench without it. Stage 5.",
 'C6': "Reservoir on +5 V for the ESP32 Wi-Fi peaks (~250 mA), next to the ESP32's 5V pin, from {a} to {b}. The stripe of the electrolytic (−) to GND. 220 µF, 16 V: still to buy. The board works on the bench without it. Stage 1.",
}

TERM_INFO = {
 'J3': ('J3 · wheel + 5 V', "GND, +5V and SIG, top to bottom, on the left edge under J4. Two jobs. The front wheel 3144 Hall sensor (10 magnets), on a shielded cable, shield to GND at the board only. And the 5 V supply: the DC-DC converter's +5 V wire shares the +5V screw with the sensor's (twist the two together), and its ground goes to J4's GND screw. Already soldered."),
 'J2': ('J2 · throttle', "The Hall throttle, powered at 3.3 V. Before connecting it here, disconnect it completely from the VESC ADC: never two ground paths. R4 and R5 hang right under its screws on bare links. Stage 4."),
 'J4': ('J4 · brake', "CAN−, GND and BRK, top to bottom. CAN− takes the VESC's CAN ground (its −): the only point where the board touches the vehicle ground (DEC-004). CAN H and L do not come here: they go straight to the CAN module's own terminal, off the board. The GND screw takes the brake return and the 5 V supply's ground. BRK is the front brake switch, the only brake input. Already soldered."),
}

MOD_INFO = {
 'ESP': ('ESP32 · NodeMCU ESP-32S (38 pins)', '#20262d',
         "Already soldered straight into the board, no sockets: antenna up, USB-C down. Left pin row in column {lc}, right pin row in column {rc}: {gap} holes apart ({gapmm} mm). Top pins on row {n0}, bottom pins on row {n1}. The board is about 25.5 mm wide. These positions were read from a photo taken at an angle: confirm them on the real board. Its three GND pins are joined inside the board, so they need no wire between them. Pin order confirmed from the photo of the underside, 26-Nov: the labels match the standard order on both rows. The board prints SVP, SVN, P34, SD2 and so on; the drawing uses the short names. ESP-32S is a WROOM-type module with no PSRAM, so GPIO 16 and 17 are free."),
 'CAN': ('MCP2515 + TJA1050 (CAN)', '#1e4f9c',
         "Blue module, 44 × 28 mm, already soldered, chip side down. Its 7-pin header is in column {lc}, rows {n0} down to {n1}. Top to bottom: {order}. The body hangs off the left edge; its screw terminal for CAN H and L faces down, off the board. Two free columns lie between it and the ESP32. SCK, SI and CS reach GPIO 25, 26 and 14 by three short wires straight along their rows. SO goes through R1 and R2 to GPIO 33. INT is not connected. GND and VCC get wires; the pads on the same rows in the ESP32 column (GPIO 12 and the ESP32 GND pin) are never joined to them. It runs at 5 V because the TJA1050 (the CAN line driver) needs at least 4.75 V."),
 'SD': ('microSD (3.3 V)', '#2a3f7a',
        "Already soldered: header in column {lc}, rows {n0} down to {n1}, back side up, so you see the labels mirrored. Top to bottom: {order}. The body hangs off the right edge and the card goes in from outside. There is one empty column between it and the ESP32, so each of GND, MISO, CLK, MOSI and CS is linked to the ESP32 pin two holes to its left (GND, 19, 18, 5, 17). You made these links your own way with jumper wires: the drawing shows them as bare links, and the continuity test is what counts. 3V3 must reach the ESP32 3V3 pin and must not touch GPIO 16 on its row. A 3.3 V module has no regulator and no level shifter: never feed it 5 V. Position read from the photo; outline drawn approximate."),
 'IMU': ('IMU GY-LSM6DS3', '#5b2a86',
         "Already soldered: the purple module, about 18 × 13 mm, through its own 7-pin header in column {lc}, rows {n0} down to {n1}. Top to bottom: {order}. Label side up, body lying to the left over the board (DEC-008). Your wire ends are in column [[c23]], beside the header. VIN and 3V3 are both fed from +3.3 V. GND, SCL and SDA go to the ESP32. CS and SA0 are not connected. The drawn wires are one way to route it, not a copy of yours: check with the continuity test. Axes: mark X, Y and Z on the box after mounting; the firmware remaps them."),
}


# ---------------------------------------------------------------- geometry
def pins_of(d):
    return {tuple(map(int, k.split(','))): tuple(v) for k, v in d['PINS'].items()}


def mod_pins(m):
    vert = m['side'] in ('left', 'right')
    return [(m['col'], m['row'] + i) if vert else (m['col'] + i, m['row']) for i in range(len(m['order']))]


def seg_points(a, b):
    (x0, y0), (x1, y1) = a, b
    if x0 != x1 and y0 != y1:
        return None
    n = max(abs(x1 - x0), abs(y1 - y0))
    dx = (x1 > x0) - (x1 < x0)
    dy = (y1 > y0) - (y1 < y0)
    return [(x0 + dx * i, y0 + dy * i) for i in range(n + 1)]


def wire_pts(w):
    """Every hole a run passes, in order (None if a segment is diagonal)."""
    pts = []
    for a, b in zip(w['p'], w['p'][1:]):
        s = seg_points(a, b)
        if s is None:
            return None
        pts += s if not pts else s[1:]
    return [tuple(q) for q in pts]


def modules(d):
    """Module drawings in hole units (outlines may overhang the board)."""
    pins = pins_of(d)
    e = d['ESP']
    lx, rx, y0 = e['lx'], e['rx'], e['y0']
    y1 = y0 + len(ESP_L) - 1
    ep = [dict(x=lx, y=y0 + i, n=n, net=pins.get((lx, y0 + i), ('NC',))[0]) for i, n in enumerate(ESP_L)]
    ep += [dict(x=rx, y=y0 + i, n=n, net=pins.get((rx, y0 + i), ('NC',))[0]) for i, n in enumerate(ESP_R)]
    name, c, desc = MOD_INFO['ESP']
    gapmm = f"{(rx - lx) * HOLE:.2f}"
    out = [dict(id='ESP', kind='esp', name=name, c=c,
                d=desc.format(lc=chr(65 + lx), rc=chr(65 + rx), gap=rx - lx, gapmm=gapmm, n0=H - y0, n1=H - y1),
                gap=f"rows {gapmm} mm apart ({rx - lx} holes)",
                lx=lx, rx=rx, ey0=y0, x0=lx - 0.5, x1=rx + 0.5, y0=y0 - 0.5, y1=y1 + 0.5, pins=ep)]
    for mid, m in d['MODS'].items():
        hp = mod_pins(m)
        pl = [dict(x=x, y=y, n=n, net=net) for (x, y), n, net in zip(hp, m['order'], m['nets'])]
        name, c, desc = MOD_INFO.get(mid, (mid, '#444444', mid))
        col, row, k = m['col'], m['row'], len(m['order'])
        across, along = (v / HOLE for v in BODY.get(mid, (20, 20)))   # each module by its own size
        mid_y = row + (k - 1) / 2
        if m['side'] == 'left':      # body to the left of its header (header ~1.3 mm from the module edge)
            geo = dict(x0=col + 0.5 - across, x1=col + 0.5, y0=row - 0.5, y1=row + k - 0.5)   # cut to its pins on purpose
        elif m['side'] == 'right':   # body to the right of its header
            geo = dict(x0=col - 0.5, x1=col - 0.5 + across, y0=row - 0.5, y1=row + k - 0.5)
        else:                        # header along a row, body lying flat above its pins
            geo = dict(x0=col - 0.6, x1=col + k - 1 + 0.6, y0=row + 0.6 - across, y1=row + 0.6)
        out.append(dict(id=mid, kind=mid.lower(), side=m['side'], name=name, c=c,
                        d=desc.format(lc=chr(65 + col), n0=H - row, n1=H - (row + k - 1),
                                      order=', '.join(m['order']), first=m['order'][0], last=m['order'][-1]),
                        mm=f"{max(BODY[mid])} × {min(BODY[mid])} mm" if mid in BODY else None,
                        pins=pl, **geo))
    for m in out:
        m['nets'] = sorted({p['net'] for p in m['pins'] if p['net'] != 'NC'})
    return out


def bare_runs(d):
    """Sort the bare entries of WIRES into (buses, blobs, links, note).

    The first bare entries are the buses. Every later bare entry is listed in d['BRIDGES']
    (MANUAL indexes, shifted by the number of buses). A bare run between two neighbouring
    pads is a solder blob; a longer one is a bare link (a cut resistor leg over three pads)."""
    bare = [i for i, w in enumerate(d['WIRES']) if w.get('b')]
    k = len(bare) - len(d['BRIDGES'])
    note = None
    if k < 0 or bare[:k] != list(range(k)) or {b + k for b in d['BRIDGES']} != set(bare[k:]):
        note = f"BRIDGES {d['BRIDGES']} (+{k} buses) does not match the bare entries of WIRES {bare}"
        k = max(0, min(k, len(bare)))
    blobs, links = set(), set()
    for i in bare[k:]:
        (blobs if len(wire_pts(d['WIRES'][i]) or []) == 2 else links).add(i)
    return set(bare[:k]), blobs, links, note


def owner_at(d, q):
    return pins_of(d).get(tuple(q), (None, None))[1]


def place_name(d, q, net, buses):
    """What sits at hole q, in words (None if it is a free pad)."""
    pins = pins_of(d)
    q = tuple(q)
    if q in pins:
        owner = pins[q][1]
        if owner == 'ESP':
            e = d['ESP']
            n = (ESP_L if q[0] == e['lx'] else ESP_R)[q[1] - e['y0']]
            return f"GPIO {n}" if n.isdigit() else f"the ESP32 {n} pin"
        if owner in d['MODS']:
            m = d['MODS'][owner]
            return f"{owner} {m['order'][mod_pins(m).index(q)]}"
        for t in d['TERMS']:
            if t['id'] == owner:
                return f"{owner} {t['lab'][[tuple(p) for p in t['pins']].index(q)]}"
        return owner
    for i in buses:
        w = d['WIRES'][i]
        if w['n'] == net and q in wire_pts(w):
            return f"the {NETS.get(net, {'n': net})['n'].split(' · ')[0]} bus"
    return None


def route_text(d, w, buses):
    """One run in words, in the board's printed hole names."""
    a, b = w['p'][0], w['p'][-1]
    steps = []
    for (x0, y0), (x1, y1) in zip(w['p'], w['p'][1:]):
        if x0 == x1:
            steps.append(f"{'down' if y1 > y0 else 'up'} column {chr(65 + x0)} to {hole(x1, y1)}")
        else:
            steps.append(f"along row {H - y0} to {hole(x1, y1)}")
    na, nb = place_name(d, a, w['n'], buses), place_name(d, b, w['n'], buses)
    joint = None if w.get('b') else "a joint with another wire of this net"
    s = f"from {hole(*a)}" + (f" ({na or joint})" if (na or joint) else "") + ' '
    s += ', then '.join(steps)
    if nb or joint:
        s += f" ({nb or joint})"
    return s + '.'


def run_stage(d, i):
    """Build stage of run i: 0 = already soldered, 1..5 = the stage it is soldered in."""
    w = d['WIRES'][i]
    buses, _, _, _ = bare_runs(d)
    own = {owner_at(d, w['p'][0]), owner_at(d, w['p'][-1])}
    named = own - {None}
    n = w['n']
    if i in buses:
        return 3 if n == 'V33' else 1
    if n in ('SDA', 'SCL', 'DMISO', 'DSCK', 'DMOSI', 'DCS') or (n in ('V33', 'GND') and None not in own and named <= DONE):
        return 0
    if n in ('CSCK', 'CSI', 'CCS', 'CSO', 'CSON'):
        return 2
    if n == 'WHL':
        return 3
    if n in ('THR', 'THRI'):
        return 4
    if n == 'BRL':
        return 5
    if n == 'V5':
        return 1
    if n == 'V33':
        return 4 if 'J2' in named else 3
    if n == 'GND':
        return 4 if named & {'J2', 'C2', 'R5'} else 1
    return 5


def stats(d):
    """Counts for the page and the report."""
    buses, blobs, links, _ = bare_runs(d)
    ins = [(i, w, wire_pts(w) or []) for i, w in enumerate(d['WIRES']) if not w.get('b')]
    cross = []
    for a in range(len(ins)):
        for b in range(a + 1, len(ins)):
            (i, w1, p1), (j, w2, p2) = ins[a], ins[b]
            if w1['n'] == w2['n']:
                continue
            for q in sorted(set(p1[1:-1]) & set(p2[1:-1])):
                cross.append((q, i, j))
    todo = [i for i, _, _ in ins if run_stage(d, i) > 0]
    return dict(buses=len(buses), blobs=len(blobs), links=len(links), wires=len(ins), todo=len(todo),
                short=sum(1 for _, _, p in ins if len(p) <= 4), cross=cross,
                todo_mm=sum(len(p) - 1 for i, _, p in ins if i in todo) * HOLE)


def t_joints(d):
    """Holes where an insulated wire ends in the middle of another insulated wire of its net."""
    pins = pins_of(d)
    ins = [(w, wire_pts(w)) for w in d['WIRES'] if not w.get('b')]
    holes = set()
    for w, pts in ins:
        for q in (pts[0], pts[-1]):
            if q in pins:
                continue
            for w2, p2 in ins:
                if w2 is not w and w2['n'] == w['n'] and q in p2[1:-1]:
                    holes.add(q)
    return sorted(holes)


def routes(d):
    """Per net, one plain sentence per run, worked out from WIRES."""
    buses, blobs, links, _ = bare_runs(d)
    out = defaultdict(list)
    for i, w in enumerate(d['WIRES']):
        kind = 'Bare bus' if i in buses else 'Solder blob' if i in blobs else 'Bare link' if i in links else 'Insulated wire'
        out[w['n']].append(f"{kind} ({STAGE_NAME[run_stage(d, i)]}): " + route_text(d, w, buses - {i}))
    return out


def stage_runs(d):
    """Per stage: the runs as <li> rows in laying order, and the pads they use ahead of their part."""
    buses, blobs, links, _ = bare_runs(d)
    st = stats(d)
    pins = pins_of(d)

    def name(n):
        return NETS.get(n, {'n': n})['n'].replace(' · ground', '')
    rows = defaultdict(list)
    early = defaultdict(list)
    for i, w in enumerate(d['WIRES']):
        s = run_stage(d, i)
        pts = wire_pts(w)
        kind = 'bare bus' if i in buses else 'solder blob' if i in blobs else 'bare link' if i in links else 'insulated wire'
        over, wx = [], []
        if not w.get('b'):
            for j in sorted(buses | blobs | links):
                w2 = d['WIRES'][j]
                if w2['n'] == w['n']:
                    continue
                k2 = 'bus' if j in buses else 'solder blob' if j in blobs else 'link'
                for q in sorted(set(pts[1:-1]) & set(wire_pts(w2))):
                    over.append(f"Passes over the bare {name(w2['n'])} {k2} at {hole(*q)}.")
            wx = [f"Crosses the {name(d['WIRES'][j if a == i else a]['n'])} wire at {hole(*q)}." for q, a, j in st['cross'] if i in (a, j)]
        rt = route_text(d, w, buses - {i})
        t = f"<li><b>{name(w['n'])}</b> · {kind} · {(len(pts) - 1) * HOLE:.0f} mm · " + rt[0].upper() + rt[1:]
        if over or wx:
            t += ' <span class="x">' + ' '.join(over + wx) + '</span>'
        rows[s].append(((not w.get('b'), bool(wx), -len(pts), i), t + '</li>'))
        for q in (pts[0], pts[-1]):
            o = pins.get(q, (None, None))[1]
            if s and o and OWNER_STAGE.get(o, 0) > s:
                txt = f"{hole(*q)} ({place_name(d, q, w['n'], buses)}, stage {OWNER_STAGE[o]})"
                if txt not in early[s]:
                    early[s].append(txt)
    return {s: [t for _, t in sorted(v)] for s, v in rows.items()}, early


def cont_list(d):
    """Continuity checks for the parts already soldered, worked out from the pin nets."""
    pins = pins_of(d)
    esp = {q: v[0] for q, v in pins.items() if v[1] == 'ESP'}
    beep = []
    for mid in ('SD', 'IMU'):
        m = d['MODS'][mid]
        for q, n, net in zip(mod_pins(m), m['order'], m['nets']):
            if net == 'NC':
                continue
            tq = min((p for p, v in esp.items() if v == net), key=lambda p: abs(p[0] - q[0]) + abs(p[1] - q[1]))
            beep.append(f"<li>{mid} {n} ({hole(*q)}) to {place_name(d, tq, net, set())} ({hole(*tq)})</li>")
    return beep


def text_facts(d):
    """Facts the hand-written page text relies on. Each must still be true in the JSON."""
    errs = []
    pins = pins_of(d)
    e, M = d['ESP'], d['MODS']

    def need(ok, what):
        if not ok:
            errs.append(f"page text assumes {what}; the JSON says otherwise: update the words in build_perfboard.py")

    def gpio(net):
        for (x, y), (n, owner) in pins.items():
            if owner == 'ESP' and n == net:
                return (ESP_L if x == e['lx'] else ESP_R)[y - e['y0']]
    need((e['lx'], e['rx'], e['y0']) == (11, 20, 11), "the ESP32 pin rows in columns L and U (9 holes apart) from row index 11")
    need(M['CAN']['order'] == ['INT', 'SCK', 'SI', 'SO', 'CS', 'GND', 'VCC'] and (M['CAN']['col'], M['CAN']['row'], M['CAN']['side']) == (8, 18, 'left'),
         "the CAN header INT..VCC in column I from row index 18, body to the left")
    need(M['SD']['order'] == ['GND', 'MISO', 'CLK', 'MOSI', 'CS', '3V3'] and (M['SD']['col'], M['SD']['row'], M['SD']['side']) == (22, 17, 'right'),
         "the SD header GND..3V3 in column W from row index 17, body to the right")
    need(M['IMU']['order'] == ['VIN', '3V3', 'GND', 'SCL', 'SDA', 'CS', 'SA0'] and (M['IMU']['col'], M['IMU']['row'], M['IMU']['side']) == (22, 2, 'left'),
         "the IMU header VIN..SA0 in column W from row index 2, body to the left")
    for net, info in NETS.items():
        g = gpio(net)
        if g and g.isdigit():
            need(info.get('g') == f"GPIO {g}", f"{net} on {info.get('g')} (data: GPIO {g})")
        elif 'g' in info:
            need(False, f"{net} on {info['g']}")
    buses, blobs, links, _ = bare_runs(d)
    W_ = d['WIRES']
    need(sorted(W_[i]['n'] for i in blobs) == ['CSO', 'GND', 'V33', 'V33', 'WHL'], "five bent legs over one hole: R1 to SO, R2 to GND, R3 twice, IMU VIN to 3V3")
    need(sorted(W_[i]['n'] for i in links) == sorted(['GND', 'DMISO', 'DSCK', 'DMOSI', 'DCS', 'CSON', 'THR', 'THR', 'THRI', 'GND']),
         "ten bare links: SD 5, R1 to GPIO 33, C2 to GPIO 35 and three under J2")
    need(all(len(wire_pts(W_[i])) == 3 and wire_pts(W_[i])[1][0] == 21 for i in links if W_[i]['n'].startswith('D') or tuple(W_[i]['p'][0]) == (20, 17)),
         "the five SD links crossing the empty column V over three pads")
    need(sorted((W_[i]['n'], tuple(map(tuple, W_[i]['p']))) for i in buses) == [('GND', ((0, 2), (2, 2), (2, 4), (0, 4)))], "one bare run: the J4 ground U")
    for net, row in (('CSCK', 19), ('CSI', 20), ('CCS', 22)):
        need(any(w['n'] == net and not w.get('b') and [tuple(q) for q in w['p']] == [(8, row), (11, row)] for w in W_), f"{net} as one straight wire along row index {row}")
    for net, pts in (('GND', [(0, 8), (4, 8), (4, 23), (8, 23)]), ('V5', [(0, 10), (3, 10), (3, 24), (8, 24)]), ('GND', [(2, 4), (2, 8)]),
                     ('WHL', [(0, 12), (5, 12), (5, 15), (10, 15)]), ('V5', [(8, 24), (8, 29), (11, 29)]), ('GND', [(8, 23), (10, 23), (10, 24)]),
                     ('V33', [(9, 0), (9, 11), (10, 11)])):
        need(any(w['n'] == net and [tuple(q) for q in w['p']] == pts for w in W_), f"the {net} run {pts}")
    need([t['id'] for t in d['TERMS']] == ['J2', 'J4', 'J3'] and [t['pins'] for t in d['TERMS']] == [[[5, 0], [7, 0], [9, 0]], [[0, 2], [0, 4], [0, 6]], [[0, 8], [0, 10], [0, 12]]],
         "no J1; J2 on top at F, H, J; J4 and J3 on the left edge")
    # nothing bare of another net next to a screw pin
    for t in d['TERMS']:
        for (x, y), net in zip(t['pins'], t['nets']):
            for i in buses | blobs | links:
                if W_[i]['n'] != net:
                    need(all(abs(px - x) + abs(py - y) > 1 for px, py in wire_pts(W_[i])), f"no bare {W_[i]['n']} run next to screw {t['id']} ({x},{y})")
    where = {p['id']: (tuple(p['a']), tuple(p['b'])) for p in d['PARTS']}
    need(where == {'R3': ((10, 15), (10, 11)), 'R1': ((9, 21), (9, 18)), 'R2': ((10, 18), (10, 24)),
                   'R4': ((7, 2), (7, 6)), 'R5': ((5, 6), (5, 2)), 'C2': ((9, 16), (9, 14))}, "the parts where the stages put them")
    need(sorted(tuple(map(tuple, W_[i]['p'])) for i in links if W_[i]['n'] in ('THR', 'THRI') or tuple(W_[i]['p'][0]) == (5, 0))
         == [((5, 0), (5, 2)), ((5, 6), (7, 6)), ((7, 0), (7, 2)), ((9, 16), (11, 16))], "the three links under J2 at columns F and H, and C2's leg to GPIO 35")
    ins = [(w, wire_pts(w)) for w in W_ if not w.get('b')]
    for q, net, k in (((8, 24), 'V5', 2),):
        need(sum(1 for w, p in ins if w['n'] == net and q in (p[0], p[-1])) == k, f"{k} insulated {net} wire ends on pad {q}")
    need({run_stage(d, i) for i in range(len(W_))} == {0, 1, 2, 3, 4, 5}, "runs in every stage from 0 to 5")
    # the pairs on one row that must stay open
    for a, b, what in (((8, 21), (11, 21), 'CAN SO and GPIO 27'), ((8, 24), (11, 24), 'CAN VCC and the ESP32 GND pin'),
                       ((8, 23), (11, 23), 'CAN GND and GPIO 12'), ((22, 22), (20, 22), 'SD 3V3 and GPIO 16')):
        need(a in pins and b in pins and pins[a][1] != pins[b][1] and pins[a][0] != pins[b][0], f"{what} on one row, different nets")
        for i in blobs | links:
            pts = set(wire_pts(W_[i]))
            need(not (a in pts and b in pts), f"no link between {what}")
    return errs


# ---------------------------------------------------------------- checks
def check(d):
    """Return (errors, notes). Notes are things to know when soldering, not faults."""
    errs, notes = [], []
    pins = pins_of(d)
    for k in ('KO', 'STANDOFFS', 'HDR'):
        if d.get(k):
            errs.append(f"{k} is not empty: rev G has no keep-outs, standoffs or cable header")
    leads = {}
    for p in d['PARTS']:
        for q, net in ((p['a'], p['nets'][0]), (p['b'], p['nets'][1])):
            leads[tuple(q)] = (net, p['id'])
            if tuple(q) in pins and pins[tuple(q)][0] != net:
                errs.append(f"{p['id']} lead at {tuple(q)} is {net} but PINS says {pins[tuple(q)]}")
    for t in d['TERMS']:
        for q, net in zip(t['pins'], t['nets']):
            if tuple(q) in pins and pins[tuple(q)][0] != net:
                errs.append(f"{t['id']} pin {tuple(q)} is {net} but PINS says {pins[tuple(q)]}")
    for mid, m in d['MODS'].items():
        if len(m['order']) != len(m['nets']):
            errs.append(f"module {mid}: {len(m['order'])} pin names but {len(m['nets'])} nets")
        for q, net in zip(mod_pins(m), m['nets']):
            if pins.get(q) != (net, mid):
                errs.append(f"module {mid} pin {q} should be {net} but PINS says {pins.get(q)}")
    e = d['ESP']
    for col, names in ((e['lx'], ESP_L), (e['rx'], ESP_R)):
        for i, n in enumerate(names):
            q = (col, e['y0'] + i)
            if q not in pins or pins[q][1] != 'ESP':
                errs.append(f"ESP32 pin {n} at {q} missing from PINS")
            elif n == 'GND' and pins[q][0] != 'GND':
                errs.append(f"ESP32 GND pin at {q} is {pins[q][0]}")
    esp_gnd = [tuple(g) for g in d['ESP_GND']]
    for g in esp_gnd:
        if pins.get(g) != ('GND', 'ESP'):
            errs.append(f"ESP_GND {g} is not an ESP32 GND pin: {pins.get(g)}")

    buses, blobs, links, bnote = bare_runs(d)
    if bnote:
        errs.append(bnote)
    errs += text_facts(d)
    fixed = dict(pins)
    for q, v in leads.items():
        fixed.setdefault(q, v)

    wires = []
    for i, w in enumerate(d['WIRES']):
        pts = []
        for a, b in zip(w['p'], w['p'][1:]):
            s = seg_points(a, b)
            if s is None:
                errs.append(f"wire {i} ({w['n']}) has a diagonal segment {a}->{b}")
                continue
            pts += s if not pts else s[1:]
        kind = ' (solder blob)' if i in blobs else ' (bare link)' if i in links else ' (bare bus)' if i in buses else ''
        tag = f"wire {i} {w['n']}{kind} {hole(*w['p'][0])}->{hole(*w['p'][-1])}"
        wires.append((w, pts, tag, 'blob' if i in blobs else 'link' if i in links else 'bus' if i in buses else ''))
        for q in pts:
            if not (0 <= q[0] < W and 0 <= q[1] < H):
                errs.append(f"{tag} leaves the board at {q}")
        ends = {tuple(w['p'][0]), tuple(w['p'][-1])}
        for q in pts:
            if q in fixed and fixed[q][0] != w['n']:
                where = 'ends on' if q in ends else 'passes through'
                errs.append(f"{tag} {where} {fixed[q][1]} pin {q} of net {fixed[q][0]}")

    # bare runs (buses, links and blobs) touch every hole they cross; insulated wires only where they end
    for w, pts, tag, br in wires:
        if not w.get('b'):
            continue
        s = set(pts)
        for w2, pts2, tag2, br2 in wires:
            if w2 is w or w2['n'] == w['n']:
                continue
            hit = s & ({tuple(w2['p'][0]), tuple(w2['p'][-1])} if not w2.get('b') else set(pts2))
            if hit:
                errs.append(f"SHORT: {tag2} touches bare {tag} at {sorted(hit)}")
            elif not w2.get('b') and s & set(pts2):
                how = 'insulation intact over the bare metal'
                notes.append(f"crossing over a bare {br}: insulated {tag2} passes over {tag} at {', '.join(hole(*q) for q in sorted(s & set(pts2)))}: {how}")
    def segs(pts):
        return {frozenset((a, b)) for a, b in zip(pts, pts[1:])}
    for i in range(len(wires)):
        for j in range(i + 1, len(wires)):
            (w1, p1, t1, _), (w2, p2, t2, _) = wires[i], wires[j]
            if w1['n'] == w2['n']:
                continue
            common = segs(p1) & segs(p2)
            if common:
                holes = sorted({q for s in common for q in s})
                errs.append(f"{t1} and {t2} run along the same holes {holes[0]}..{holes[-1]}")
            ends1 = {tuple(w1['p'][0]), tuple(w1['p'][-1])}
            ends2 = {tuple(w2['p'][0]), tuple(w2['p'][-1])}
            if not w1.get('b') and not w2.get('b'):
                for q in sorted(ends1 & set(p2) - ends2):
                    notes.append(f"tight: {t1} is soldered at {q}, where {t2} passes; keep the insulation clear")
                for q in sorted(ends2 & set(p1) - ends1):
                    notes.append(f"tight: {t2} is soldered at {q}, where {t1} passes; keep the insulation clear")

    # connectivity per net
    parent = {}
    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    def union(a, b):
        parent[find(a)] = find(b)
    for w, pts, tag, br in wires:
        nodes = pts if w.get('b') else [tuple(w['p'][0]), tuple(w['p'][-1])]
        for q in nodes:
            union((w['n'], q), (w['n'], nodes[0]))
    for g in esp_gnd[1:]:   # joined inside the DevKit
        union(('GND', g), ('GND', esp_gnd[0]))
    for w, pts, tag, br in wires:
        for q in (tuple(w['p'][0]), tuple(w['p'][-1])):
            for w2, pts2, tag2, br2 in wires:
                if w2 is w or w2['n'] != w['n'] or w2.get('b'):
                    continue
                if q in pts2 and q not in (tuple(w2['p'][0]), tuple(w2['p'][-1])) and q not in fixed:
                    notes.append(f"T-joint: {tag} ends at {hole(*q)} in the middle of {tag2} (strip it there, or end both on a pad)")
                    union((w['n'], q), (w2['n'], tuple(w2['p'][0])))
    anchors = set(fixed) | {tuple(p) for t in d['TERMS'] for p in t['pins']}
    for w, pts, tag, br in wires:
        for q in (tuple(w['p'][0]), tuple(w['p'][-1])):
            if q in anchors:
                continue
            others = [w2 for w2, p2, _, _ in wires if w2 is not w and w2['n'] == w['n'] and q in p2]
            if others:
                continue
            if w.get('b') and len(pts) > 2:
                notes.append(f"stub: {tag} runs past its last joint to {q}; harmless, or trim it")
            else:
                errs.append(f"loose end: {tag} ends at {q} with nothing of {w['n']} there")
    members = defaultdict(set)
    for q, (net, owner) in fixed.items():
        if net != 'NC':
            members[net].add(q)
    for net, qs in members.items():
        groups = defaultdict(list)
        for q in qs:
            groups[find((net, q))].append(q)
        if len(groups) > 1:
            errs.append(f"net {net} is in {len(groups)} pieces: " + ' | '.join(str(sorted(g)) for g in groups.values()))
    for net in members:
        if net not in NETS:
            errs.append(f"net {net} has no description in NETS")
    for q, i, j in stats(d)['cross']:
        notes.append(f"wire over wire at {hole(*q)}: {wires[i][2]} and {wires[j][2]}")
    return errs, notes


# ---------------------------------------------------------------- page
def parts_rows(d):
    rows = []
    groups = defaultdict(list)
    names = {'r': 'Resistor', 'c': 'Ceramic', 'e': 'Electrolytic'}
    for p in d['PARTS']:
        groups[(p['t'], p['v'])].append(p)
    def key(k):
        t, v = k
        num = float(v.split()[0])
        mult = {'nF': 1e-9, 'µF': 1e-6, 'pF': 1e-12, 'kΩ': 1e3, 'Ω': 1, 'MΩ': 1e6}.get(v.split()[1], 1)
        return ('rce'.index(t), num * mult)
    for k in sorted(groups, key=key):
        ps = groups[k]
        today = [p['id'] for p in ps if not p.get('plan')]
        later = [p['id'] for p in ps if p.get('plan')]
        use = ', '.join(today) + (('; later ' if today else 'later ') + ', '.join(later) if later else '')
        rows.append(f"<tr><td>{names[k[0]]} {k[1]}</td><td class=\"n\">{len(ps)}</td><td>{use}</td></tr>")
    return '\n          '.join(rows)


def term_rows(d):
    n2 = [t['id'] for t in d['TERMS'] if len(t['pins']) == 2]
    n3 = [t['id'] for t in d['TERMS'] if len(t['pins']) == 3]
    r = []
    if n3:
        r.append(f"<tr><td>Screw terminal 5.08 mm, 3-pole</td><td class=\"n\">{len(n3)}</td><td>{', '.join(n3)}</td></tr>")
    if n2:
        r.append(f"<tr><td>Screw terminal 5.08 mm, 2-pole</td><td class=\"n\">{len(n2)}</td><td>{', '.join(n2)}</td></tr>")
    return '\n          '.join(r)


def build(d):
    parts = []
    for p in d['PARTS']:
        q = dict(p)
        q['d'] = board_names(PART_D.get(p['id'], f"{p['id']} · {p['v']}.").format(a=hole(*p['a']), b=hole(*p['b'])))
        parts.append(q)
    terms = []
    for t in d['TERMS']:
        q = dict(t)
        name, desc = TERM_INFO.get(t['id'], (t['id'], t['id']))
        q['name'], q['d'] = name, board_names(desc)
        terms.append(q)
    buses, blobs, links, _ = bare_runs(d)
    wires = [dict(w, br=1) if i in blobs else dict(w) for i, w in enumerate(d['WIRES'])]
    for i, w in enumerate(wires):
        w['st'] = run_stage(d, i)
        if w['st'] == 4:
            w['plan'] = 1   # the whole throttle stage is the dashed 'later' layer
    for q in parts + terms:
        q['st'] = OWNER_STAGE.get(q['id'], 0)
        q['later'] = 1 if q['id'] in LATER else 0
    mods = modules(d)
    for m in mods:
        m['d'] = board_names(m['d'])
        m['st'] = OWNER_STAGE.get(m['id'], 0)
    used = {w['n'] for w in d['WIRES']} | {n for p in d['PARTS'] for n in p['nets']} \
        | {n for t in d['TERMS'] for n in t['nets']} | {n for m in mods for n in m['nets']}
    nets = {k: v for k, v in NETS.items() if k in used}
    for k in sorted(used - set(nets)):
        nets[k] = {'n': k, 'c': '#888888', 'd': 'No description yet.'}
    rt = routes(d)
    nets = {k: dict(v, d=board_names(v['d']), r=rt.get(k, [])) for k, v in nets.items()}
    st = stats(d)
    runs, early = stage_runs(d)
    M, e = d['MODS'], d['ESP']

    def rows(m, name):
        return str(m['row'] + m['order'].index(name))

    def early_txt(s):
        if not early.get(s):
            return ''
        return ('Pads used ahead of their part in this stage: ' + ', '.join(early[s])
                + '. Solder the wire there without flooding the hole, or fit that part now.')
    data = {'NETS': nets, 'WIRES': wires, 'PARTS': parts, 'TERMS': terms, 'MODS': mods}
    js = json.dumps(data, ensure_ascii=False).replace('</', '<\\/')
    page = TEMPLATE.replace('__PARTROWS__', parts_rows(d)).replace('__TERMROWS__', term_rows(d))
    tokens = {
        '__NBRIDGE__': len(blobs), '__NLINK__': len(links), '__NWIRE__': st['wires'], '__NTODO__': st['todo'],
        '__WIRECM__': round(st['todo_mm'] / 10), '__REV__': REV, '__NTJ__': len(t_joints(d)),
        '__EX__': hole(e['lx'], e['y0']), '__EXC__': chr(65 + e['lx']), '__EXR__': H - e['y0'],
        '__ESPL__': e['lx'], '__ESPR__': e['rx'], '__ESPR0__': e['y0'], '__ESPR1__': e['y0'] + len(ESP_L) - 1,
        '__ESPGAP__': e['rx'] - e['lx'], '__ESPGAPMM__': f"{(e['rx'] - e['lx']) * HOLE:.2f}",
        '__CANCOL__': M['CAN']['col'], '__CANR0__': M['CAN']['row'], '__CANR1__': M['CAN']['row'] + len(M['CAN']['order']) - 1,
        '__CANFIRST__': M['CAN']['order'][0], '__CANLAST__': M['CAN']['order'][-1],
        '__R_INT__': rows(M['CAN'], 'INT'), '__R_SCK__': rows(M['CAN'], 'SCK'), '__R_SI__': rows(M['CAN'], 'SI'),
        '__R_SO__': rows(M['CAN'], 'SO'), '__R_CS__': rows(M['CAN'], 'CS'), '__R_CGND__': rows(M['CAN'], 'GND'),
        '__R_VCC__': rows(M['CAN'], 'VCC'),
        '__SDCOL__': M['SD']['col'], '__SDR0__': M['SD']['row'], '__SDR1__': M['SD']['row'] + len(M['SD']['order']) - 1,
        '__IMUCOL__': M['IMU']['col'], '__IMUR0__': M['IMU']['row'], '__IMUR1__': M['IMU']['row'] + len(M['IMU']['order']) - 1,
        '__IMUORDER__': ', '.join(M['IMU']['order']),
        '__BEEP__': '\n        '.join(cont_list(d)),
    }
    for s in range(6):
        tokens[f'__STAGE{s}__'] = '\n      '.join(runs.get(s, []))
        tokens[f'__EARLY{s}__'] = early_txt(s)
    for k, v in tokens.items():
        page = page.replace(k, str(v))
    page = board_names(page)
    left = sorted(set(re.findall(r'__(?!DATA__)[A-Z0-9_]+__', page)) | set(re.findall(r'\[\[[^\]\[]*\]\]', page)))
    if left:
        sys.exit(f'template tokens not filled: {left}')
    return page.replace('__DATA__', js)


TEMPLATE = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>VCU perfboard · rev __REV__ (7×9 cm)</title>
<meta name="claude:viewport-fit-sides" content="cover">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Big+Shoulders+Display:wght@600;700;800&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&family=IBM+Plex+Mono:wght@400;500;600&display=swap">
<style>
/* Generated by build_perfboard.py from the layout JSON. Do not edit by hand.
   The board is a physical object (phenolic, copper, coloured wires): its colours
   stay the same in both themes; the page around it follows the theme. */
:root{
  --bg:#eef0ea; --panel:#ffffff; --panel-2:#e4e7df; --ink:#1c232b; --ink-dim:#56606b;
  --line:#cfd3c9; --accent:#b1560f; --accent-soft:#f3e2d1; --warn:#a33232; --warn-soft:#f5e1e0;
  --good:#3d7a42; --good-soft:#e2eee1;
  --f-disp:'Big Shoulders Display','Arial Narrow',sans-serif;
  --f-body:'Source Serif 4',Georgia,serif;
  --f-mono:'IBM Plex Mono',ui-monospace,Menlo,monospace;
}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){
  --bg:#13171c; --panel:#1a2027; --panel-2:#212831; --ink:#e6e8e3; --ink-dim:#a3abb3;
  --line:#2d353e; --accent:#e58b33; --accent-soft:#2d2118; --warn:#e48a8a; --warn-soft:#2c1b1b;
  --good:#86c48a; --good-soft:#18281a; color-scheme:dark}}
:root[data-theme="dark"]{
  --bg:#13171c; --panel:#1a2027; --panel-2:#212831; --ink:#e6e8e3; --ink-dim:#a3abb3;
  --line:#2d353e; --accent:#e58b33; --accent-soft:#2d2118; --warn:#e48a8a; --warn-soft:#2c1b1b;
  --good:#86c48a; --good-soft:#18281a; color-scheme:dark}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--ink);font-family:var(--f-body);font-size:16.5px;line-height:1.55;
  padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px));padding-block:20px 60px}
.wrap{max-width:1040px;margin-inline:auto;display:flex;flex-direction:column;gap:18px}
h1,h2{font-family:var(--f-disp);text-transform:uppercase;letter-spacing:.01em;line-height:1;margin:0;text-wrap:balance}
h1{font-size:clamp(30px,6vw,44px)}
h2{font-size:22px;margin-bottom:10px}
.eyebrow{font-family:var(--f-mono);font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--ink-dim)}
.lede{max-width:68ch;margin:8px 0 0}
.lede b{color:var(--accent)}
.controls{display:flex;flex-wrap:wrap;gap:8px}
.controls button{font-family:var(--f-mono);font-size:12px;letter-spacing:.04em;padding:7px 12px;border-radius:999px;
  border:1px solid var(--line);background:var(--panel);color:var(--ink-dim);cursor:pointer}
.controls button[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);color:#fff}
.controls button:focus-visible,.chip:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.stage{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:10px;overflow-x:auto}
.stage svg{display:block;width:100%;max-width:860px;margin-inline:auto;height:auto}
.hint{font-family:var(--f-mono);font-size:11.5px;color:var(--ink-dim);margin-top:6px}
.grid2{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:18px}
@media (max-width:760px){.grid2{grid-template-columns:1fr}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:16px;min-width:0}
.card.stop{border:2px solid var(--warn);background:var(--warn-soft)}
.card.stop h2{color:var(--warn)}
#info h3{font-family:var(--f-disp);text-transform:uppercase;font-size:24px;margin:0 0 4px;display:flex;align-items:center;gap:10px}
#info .sw{width:22px;height:8px;border-radius:4px;border:1px solid #0006;display:inline-block}
#info p{margin:6px 0}
.tag{font-family:var(--f-mono);font-size:11px;letter-spacing:.06em;text-transform:uppercase;padding:2px 8px;border-radius:999px;
  background:var(--panel-2);color:var(--ink-dim);display:inline-block;margin-right:6px}
.tag.plan{background:var(--accent-soft);color:var(--accent)}
.tag.ok{background:var(--good-soft);color:var(--good)}
.tag.risk{background:var(--warn-soft);color:var(--warn)}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{font-family:var(--f-mono);font-size:11.5px;display:inline-flex;align-items:center;gap:6px;padding:4px 9px;border-radius:999px;
  border:1px solid var(--line);background:var(--panel-2);color:var(--ink);cursor:pointer}
.chip i{width:14px;height:6px;border-radius:3px;border:1px solid #0007;display:block}
.chip.dash{border-style:dashed}
ol,ul{margin:0;padding-left:1.25em}
li{margin-bottom:.45em}
table{border-collapse:collapse;width:100%;font-size:.93em}
td,th{padding:6px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-family:var(--f-mono);font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;color:var(--ink-dim)}
td.n{font-variant-numeric:tabular-nums;white-space:nowrap}
.tw{overflow-x:auto}
.small{font-size:.9em;color:var(--ink-dim)}
.back{font-family:var(--f-mono);font-size:12px;color:var(--accent);text-decoration:none}
.checks li{list-style:none;margin-left:-1.25em;display:grid;grid-template-columns:auto 1fr;gap:10px;align-items:baseline}
summary{font-family:var(--f-mono);font-size:12px;color:var(--accent);cursor:pointer;margin-bottom:8px}
.wl{font-size:.92em}
.wl .x{color:var(--warn)}
ul.rt{font-size:.88em;color:var(--ink-dim);margin-top:4px}
h3.st{font-family:var(--f-disp);text-transform:uppercase;font-size:19px;margin:18px 0 4px;padding-top:12px;border-top:1px solid var(--line)}
.card.stop ul{margin-top:6px}
@media (prefers-reduced-motion:no-preference){svg .hl{transition:opacity .15s}}
</style>

<div class="wrap">
  <a class="back" href="index.html">← Sheets 1–2 · architecture, schematic and pinout</a>
  <header>
    <div class="eyebrow">ePWT · CAN logger → vehicle control unit · NodeMCU ESP-32S, 38 pins · revision __REV__, drawn from the photo of the soldered board, 26-Nov-2026 · F, 26-Nov: from the photos of the loose parts · C, 6-Nov: IMU on the board (DEC-008)</div>
    <h1>VCU perfboard · rev __REV__ (7×9 cm)</h1>
    <p class="lede">The board of the vehicle control unit (VCU), <b>drawn around what is already soldered</b>: the ESP32, the microSD and the IMU (the motion sensor). Still to solder: power, the CAN module (CAN is the data bus to the motor controller), the wheel sensor, the throttle and the front brake.
      <b>Each dot is a 2.54 mm hole, named as your board prints it:</b> a letter A to X for the column and a number for the row, 30 at the top and 1 at the bottom. So __EX__ is column __EXC__, row __EXR__ (the board prints it as 0__EXR__).
      The positions of the three soldered parts were <b>read on the real board on 27 Nov</b>. Each module is drawn cut to its own pins: where the drawing shows no pin, there is none. Tap a wire or a part to see what it is and which holes it uses.</p>
  </header>

  <div class="controls" role="group" aria-label="View">
    <button id="bPlan" aria-pressed="true">Control unit (dashed)</button>
    <button id="bGhost" aria-pressed="true">See-through modules</button>
    <button id="bZm" aria-label="Zoom out">Zoom −</button>
    <button id="bZp" aria-label="Zoom in">Zoom +</button>
    <button id="bFlip" aria-pressed="false">View from below (copper side)</button>
    <button id="bDims" aria-pressed="false">Dimensions</button>
  </div>

  <div class="controls" role="group" aria-label="Stage">
    <button class="stg" data-stg="-1" aria-pressed="true">All</button>
    <button class="stg" data-stg="0" aria-pressed="false">Done</button>
    <button class="stg" data-stg="1" aria-pressed="false">1 · Power</button>
    <button class="stg" data-stg="2" aria-pressed="false">2 · CAN</button>
    <button class="stg" data-stg="3" aria-pressed="false">3 · Wheel</button>
    <button class="stg" data-stg="4" aria-pressed="false">4 · Throttle</button>
    <button class="stg" data-stg="5" aria-pressed="false">5 · Brake</button>
  </div>

  <div class="stage"><svg id="board" role="img" aria-label="Perfboard layout drawing, revision __REV__"></svg>
    <div class="hint" id="hint">View from above (component side, plain resin). Wires, links and solder blobs are on the copper side underneath.</div></div>

  <div class="card stop">
    <h2>Confirmed on the real board (27 Nov) · never join</h2>
    <ol>
      <li><b>Three readings, confirmed by Pol on the board:</b>
        <ul>
          <li>ESP32: its pin rows are in columns <b>[[c__ESPL__]]</b> and <b>[[c__ESPR__]]</b>, and its top pins (3V3 on the left, GND on the right) are on row <b>[[r__ESPR0__]]</b>.</li>
          <li>SD: its pins are in column <b>[[c__SDCOL__]]</b>, with GND on row <b>[[r__SDR0__]]</b>.</li>
          <li>IMU: its pins are in column <b>[[c__IMUCOL__]]</b>, with VIN on row <b>[[r__IMUR0__]]</b>.</li>
        </ul>
        </li>
      <li><b>CAN module the right way round.</b> With its body hanging off the left edge, <b>__CANFIRST__ must be at the top</b> ([[__CANCOL__,__CANR0__]]) and <b>__CANLAST__ at the bottom</b> ([[__CANCOL__,__CANR1__]]). That puts the module <b>chip side down</b>. <b>Confirmed on the real module (27 Nov):</b> its pins come out that way round, and its CAN terminal ends up with <b>H at the top and L at the bottom</b>.</li>
      <li><b>Three pairs of pads that must never be joined,</b> each on one row, with the two free columns [[c9]] and [[c10]] between them. CAN SO ([[__CANCOL__,__R_SO__]]) and GPIO 27 ([[__ESPL__,__R_SO__]]): SO is 5 V logic and goes only into R1. CAN VCC ([[__CANCOL__,__R_VCC__]]) and the ESP32 GND pin ([[__ESPL__,__R_VCC__]]): joining them shorts the 5 V rail. CAN GND ([[__CANCOL__,__R_CGND__]]) and GPIO 12 ([[__ESPL__,__R_CGND__]]). They sit on rows right next to the three straight CAN wires.</li>
      <li><b>Continuity test before every power-up.</b> +5 V against GND and +3.3 V against GND: the multimeter must not beep.</li>
    </ol>
  </div>

  <div class="grid2">
    <div class="card" id="info" aria-live="polite"></div>
    <div class="card">
      <h2>Wires</h2>
      <div class="chips" id="chips"></div>
      <p class="small" style="margin-top:10px">Grey track with a coloured line = bare metal: the buses and the __NLINK__ short links (cut resistor legs laid over three pads).
        Silver blob = solder blob between two neighbouring pads (__NBRIDGE__ of them).
        Coloured wire = insulated wire: it can cross over another one. Dashed = control unit, soldered later.
        The runs around the SD and the IMU are drawn as the layout plans them. Yours are already soldered your own way and may look different.</p>
    </div>
  </div>

  <div class="grid2">
    <div class="card">
      <h2>Done: check it with the multimeter</h2>
      <p>The ESP32, the SD and the IMU are already soldered. Nothing to redo here: set the multimeter to continuity and check each pair. Do it with the USB unplugged and no card in.</p>
      <p class="small" style="margin-bottom:2px"><b>Each pair must beep:</b></p>
      <ul class="rt">
        __BEEP__
      </ul>
      <p class="small" style="margin-bottom:2px"><b>Must NOT beep:</b></p>
      <ul class="rt">
        <li>SD 3V3 ([[__SDCOL__,__SDR1__]]) against GPIO 16 ([[__ESPR__,__SDR1__]]), the ESP32 pin on its row</li>
        <li>each SD pin against the SD pin below it, and each IMU pin against the next one (except VIN and 3V3, which are joined)</li>
        <li>the ESP32 3V3 pin ([[__ESPL__,__ESPR0__]]) against any GND pin</li>
      </ul>
      <p class="small">If SD 3V3 or IMU VIN does not beep with the ESP32 3V3 pin, that wire is still missing: the +3.3 V entry in the wire list shows one way to run it.</p>
    </div>
    <div class="card">
      <h2>The three modules</h2>
      <ul>
        <li><b>ESP32: soldered straight into the board,</b> no sockets. Antenna up, USB-C down. Pin rows in columns [[c__ESPL__]] and [[c__ESPR__]], __ESPGAP__ holes apart (__ESPGAPMM__ mm), rows [[r__ESPR0__]] down to [[r__ESPR1__]]. It is a NodeMCU ESP-32S; its pin order is confirmed from the photo.</li>
        <li><b>microSD: soldered,</b> back side up, header in column [[c__SDCOL__]], rows [[r__SDR0__]] down to [[r__SDR1__]], body off the right edge. One empty column ([[c21]]) lies between it and the ESP32, so GND, MISO, CLK, MOSI and CS each cross that column to the ESP32 pin on the same row.</li>
        <li><b>IMU: soldered,</b> the purple GY-LSM6DS3, header in column [[c__IMUCOL__]], rows [[r__IMUR0__]] down to [[r__IMUR1__]], pins __IMUORDER__ from the top. Body lying to the left. CS and SA0 are not connected. SA0 picks the I2C address (0x6A or 0x6B) and the module's own resistors set it: scan the bus once to see which one answers. Mark X, Y and Z on the box after mounting; the firmware remaps them.</li>
        <li><b>CAN (blue): soldered,</b> chip side down. Header in column [[c__CANCOL__]], rows [[r__CANR0__]] down to [[r__CANR1__]], __CANFIRST__ at the top, body off the left edge. Two free columns between it and the ESP32.</li>
        <li><b>Screw terminals: soldered.</b> J4 and J3 on the left edge, J2 on the top edge. No J1.</li>
      </ul>
    </div>
  </div>

  <div class="card">
    <h2>Still to solder: five small stages, each ends with a test</h2>
    <p class="small" style="margin-top:0"><b>Components on the plain resin side, solder on the copper side.</b> Every wire, link and blob is on the copper side.
      Bare buses and links are cut resistor and capacitor legs. Insulated wires are breadboard jumper wires (Dupont wires) with the plugs cut off: they are stranded, so strip 3 mm, twist the strands, tin the tip, then solder.
      Where a wire ends in the middle of another one (__NTJ__ places on the drawing), cut the long wire at that hole and solder all the tinned ends on that one pad.
      Each stage has a list of its runs, worked out from the routing data. Lengths are the run on the board: add about 1 cm for the two stripped ends.</p>

    <h3 class="st">Stage 1 · Power</h3>
    <p><b>Six wires, no parts.</b> Ground: join J4's two ground screws ([[0,2]] and [[0,4]]) with a short wire or a bare leg; one wire from there down column [[c2]] to J3's ground wire at [[2,8]]; one wire from J3's GND screw along row [[r8]], down column [[c4]] and along row [[r23]] to the CAN GND pin. +5 V: one wire from J3's +5V screw along row [[r10]], down column [[c3]] and along row [[r24]] to the CAN VCC pin; one from that pin down column [[c8]] and along the bottom row to the ESP32 5V pin. The last ground wire, from the CAN GND pin to R2's lower pad at [[10,24]], belongs here too: with R2's leg bent over to the ESP32 GND pin it is what gives the ESP32 its ground. The supply itself goes into the screws: +5 V into J3's +5V screw with the wheel sensor's, ground into J4's GND screw.</p>
    <p class="small">__EARLY1__</p>
    <p><b>Test:</b> +5 V against GND must not beep. Then, with the USB unplugged, connect the DC-DC converter (+5 V to J3 +5V, ground to J4 GND): 5.3 V between the ESP32 5V pin ([[__ESPL__,29]]) and its GND pin ([[__ESPL__,24]]).</p>
    <details><summary>Runs of stage 1</summary><ol class="wl">
      __STAGE1__
    </ol></details>

    <h3 class="st">Stage 2 · CAN module</h3>
    <p><b>Three short wires and two resistors.</b> SCK, SI and CS: one short wire each, straight along its row from the module's pin in column [[c8]] to the ESP32 pin in column [[c11]] (rows [[r__R_SCK__]], [[r__R_SI__]] and [[r__R_CS__]]). R1 (1 kΩ) stands in column [[c9]] from [[9,21]] to [[9,18]]: bend its lower leg over to the SO pin at [[8,21]], and its upper leg across [[10,18]] to GPIO 33 at [[11,18]]. R2 (2 kΩ) stands in column [[c10]] from [[10,18]] to [[10,24]]: its upper leg shares that pad with R1's bent leg, its lower leg bends over to the ESP32 GND pin at [[11,24]]. No wire goes to either resistor. Leave INT ([[__CANCOL__,__R_INT__]]) and GPIO 27 unconnected.</p>
    <p class="small">__EARLY2__</p>
    <p><b>Test:</b> no beep on the three pairs of the red box, and no beep +5 V against GND. Then power the board: 5.3 V between CAN VCC and CAN GND. Then run the CAN logger. To read the VESC (the motor controller) the board also needs the VESC's CAN ground on J4 CAN−, which is already soldered in stage 1.</p>
    <details><summary>Runs of stage 2</summary><ol class="wl">
      __STAGE2__
    </ol></details>

    <h3 class="st">Stage 3 · Wheel</h3>
    <p><b>One wire and one resistor.</b> R3 (10 kΩ) stands in column [[c10]] from [[10,11]] to [[10,15]]: bend its upper leg over to the 3V3 pin at [[11,11]] and its lower leg over to GPIO 34 at [[11,15]]. One wire from J3's SIG screw along row [[r12]], down column [[c5]] and along row [[r15]] to R3's lower pad at [[10,15]]. It passes over the +5 V and ground wires of stage 1: lay it after them.</p>
    <p class="small">__EARLY3__</p>
    <p><b>Test:</b> +3.3 V against GND must not beep. Powered, with the sensor connected: turn the wheel by hand and GPIO 34 ([[__ESPL__,15]]) swings between about 3.3 V and 0 V as each magnet passes.</p>
    <details><summary>Runs of stage 3</summary><ol class="wl">
      __STAGE3__
    </ol></details>

    <h3 class="st">Stage 4 · Throttle</h3>
    <p><b>Later, when the board becomes the control unit; not needed for logging.</b> R4 from [[7,2]] to [[7,6]] and R5 from [[5,6]] to [[5,2]], with their legs bent to J2's SIG and GND screws and to each other along row [[r6]]. C2 (your 100 nF, marked 104) in column [[c9]] from [[9,16]] to [[9,14]], its lower leg bent across to GPIO 35 at [[11,16]]. Then the wires in the list: throttle signal, +3.3 V down column [[c9]], and two ground wires.</p>
    <p class="small">__EARLY4__</p>
    <p><b>Test:</b> with the throttle connected and powered, GPIO 35 ([[__ESPL__,16]]) reads about 0.80 V at rest and 2.60 V fully open (your measurement of 5-Nov).</p>
    <details><summary>Runs of stage 4</summary><ol class="wl">
      __STAGE4__
    </ol></details>

    <h3 class="st">Stage 5 · Brake</h3>
    <p><b>One wire, no parts.</b> From J4's BRK screw to GPIO 32 at [[11,17]], as in the list. GPIO 32 uses its internal pull-up, set in the firmware.</p>
    <p class="small">__EARLY5__</p>
    <p><b>Test:</b> powered, GPIO 32 ([[__ESPL__,17]]) reads about 3.3 V with the lever released and 0 V with the lever pulled.</p>
    <details><summary>Runs of stage 5</summary><ol class="wl">
      __STAGE5__
    </ol></details>

    <details style="margin-top:14px"><summary>Runs already soldered (drawn as the layout plans them, not as you ran them)</summary><ol class="wl">
      __STAGE0__
    </ol></details>
  </div>

  <div class="grid2">
    <div class="card">
      <h2>What this board still needs</h2>
      <div class="tw"><table>
        <thead><tr><th>Part</th><th>Qty</th><th>For</th></tr></thead>
        <tbody>
          __TERMROWS__
          <tr><td>Double-sided foam tape</td><td class="n">5 cm</td><td>between the CAN module and the board, where it lies over it</td></tr>
          <tr><td>Cut resistor and capacitor legs</td><td class="n">keep them all</td><td>the bare buses and the links of the CAN module and J2</td></tr>
          <tr><td>Breadboard jumper (Dupont) wires, plugs cut off, colours</td><td class="n">about __NTODO__</td><td>the __NTODO__ insulated wires still to solder, about __WIRECM__ cm in all. Stranded: strip 3 mm, twist, tin the tip</td></tr>
          __PARTROWS__
        </tbody>
      </table></div>
    </div>
    <div class="card">
      <h2>Capacitors still to buy</h2>
      <ul>
        <li><b>100 nF ceramic (marked 104):</b> the one you have goes to C2, the throttle filter. No more needed.</li>
        <li><b>1 nF ceramic (marked 102), 1:</b> for C9, the wheel filter. It goes straight into J3's SIG and GND screws, not on the board.</li>
        <li><b>220 µF electrolytic, 16 V, 1:</b> for C6, the +5 V reservoir. It goes straight into J3's +5V screw and J4's GND screw (stripe to GND), not on the board.</li>
      </ul>
      <p>The board works on the bench without C9 and C6. Fit them before it goes on the quad.</p>
    </div>
  </div>

  <div class="card">
    <h2>Electrical review</h2>
    <ul class="checks">
      <li><span class="tag ok">ok</span><span><b>ESP32 pin order: confirmed from the photo, 26-Nov.</b> The board is a NodeMCU ESP-32S with 38 pins. The labels on its underside match the standard order on both rows: left from 3V3 to 5V, right from GND to CLK. They match vcu-pinout.md: wheel 34, throttle 35, front brake 32, CAN 25/26/27/14 (SCK/SI/SO/CS), SD 19/18/5/17 (MISO/CLK/MOSI/CS), IMU 21/22.</span></li>
      <li><span class="tag ok">confirmed</span><span><b>Where the three soldered parts sit.</b> Read on the real board on 27 Nov: ESP32 in L and U from row 19, SD GND at W13, IMU VIN at W28.</span></li>
      <li><span class="tag ok">confirmed</span><span><b>CAN module chip side down.</b> Confirmed on the real module on 27 Nov: INT at the top, VCC at the bottom, CAN H above CAN L.</span></li>
      <li><span class="tag ok">ok</span><span><b>No ESP32 input sees 5 V.</b> The CAN's SO comes down through R1/R2 to 3.3 V; the throttle is powered at 3.3 V (2.60 V maximum measured); the pull-ups go to +3.3 V. The SD and the IMU are fed from 3.3 V.</span></li>
      <li><span class="tag ok">ok</span><span><b>Delicate pins left free.</b> 12 untouched (a strapping pin: otherwise it may not boot), 6 to 11 untouched (flash memory), 1 and 3 for USB. 5 is a strapping pin used as SD MOSI: it only needs not to be held low at boot.</span></li>
      <li><span class="tag ok">ok</span><span><b>Analog inputs on ADC1</b> (35 and the free 36/39): ADC2 does not read with Wi-Fi on.</span></li>
      <li><span class="tag ok">ok</span><span><b>A single ground,</b> which touches the vehicle only through J4's CAN− screw (DEC-004). The board floats on its 12 V battery. The ESP32's three GND pins are joined inside its board.</span></li>
      <li><span class="tag ok">ok</span><span><b>GPIO 16 and 17 are free: confirmed from the photo, 26-Nov.</b> The ESP-32S is a WROOM-type module with no PSRAM, so the SD CS on GPIO 17 works.</span></li>
      <li><span class="tag risk">risk</span><span><b>The CAN module gets 3.3 V on its SPI inputs while powered at 5 V.</b> If the MCP2515's input threshold is 85 % of its supply (not checked in the datasheet), 3.3 V is below what the manufacturer guarantees. It works: EXP-002 recorded 33,783 frames without an error. If odd errors ever show up, it is the first thing to look at.</span></li>
      <li><span class="tag risk">to measure</span><span><b>Consumption:</b> on +5 V, ESP32 with Wi-Fi (~250 mA peaks) and CAN (~70 mA): check that your DC-DC converter gives at least 1 A. The SD (~100 mA writing peaks) hangs on the ESP32 board's 3.3 V regulator: after a long log, touch the regulator; if it is too hot to hold, the SD needs its own supply.</span></li>
      <li><span class="tag risk">to measure</span><span><b>Interference (DEC-008):</b> cables leaving on the side away from the VESC; CAN H/L twisted, with its ground to J4; the wheel sensor on the shielded cable, shield to GND <b>at the board only</b>; IMU on the board, no cable. Measured in EXP-004. The filters C4, C9 and C6 are part of this: fit them before the quad.</span></li>
    </ul>
  </div>

  <div class="card">
    <h2>What if I have the board made?</h2>
    <p>It is doable and cheap: KiCad (free) and a maker like JLCPCB, about $2 for five boards plus shipping, 1–2 weeks. Perfboard first so the whole circuit gets tested; the PCB once the control unit works, deciding then whether the ESP32's own CAN controller (called TWAI) with an SN65HVD230 line driver replaces the MCP2515.</p>
  </div>
</div>

<script>
(function(){
const D=__DATA__;
const {NETS,WIRES,PARTS,TERMS,MODS}=D;
const W=24,H=30,P=17,MT=62,MB=64;
// the modules hang off both edges: a symmetric margin keeps the mirrored view in frame
const EXT=2.4;
MODS.forEach(m=>{m.x0=Math.max(m.x0,-1.9);m.x1=Math.min(m.x1,W-1+1.9);});
const ML=Math.round(EXT*P+20), MR=ML;
const VW=ML+(W-1)*P+MR, VH=MT+(H-1)*P+MB;
let flip=false, showPlan=true, ghost=true, dims=false, sel=null, stg=-1, zoom=1;
const LB=f=>ghost?{fill:'#2a1d0b','font-weight':600,'paint-order':'stroke',stroke:'#f0dcb4','stroke-width':2.6}:{fill:f};
const so=o=>(stg<0||o.st===stg||o.kind)?1:.07;
const X=x=>ML+(flip?(W-1-x):x)*P, Y=y=>MT+y*P;
const RES={'1 kΩ':['#7b4a1e','#111','#d33'],'2 kΩ':['#d33','#111','#d33'],'10 kΩ':['#7b4a1e','#111','#f08c1a'],'12 kΩ':['#7b4a1e','#d33','#f08c1a'],'100 kΩ':['#7b4a1e','#111','#f5c400']};

function el(t,a,inner){let s='<'+t;for(const k in a)if(a[k]!==undefined&&a[k]!==null)s+=' '+k+'="'+a[k]+'"';return s+(inner===undefined?'/>':'>'+inner+'</'+t+'>');}
const vis=o=>showPlan||!o.plan;
function dimOf(netList,id){ if(!sel)return 1;
  if(sel.k==='net') return netList.includes(sel.v)?1:.13;
  return id===sel.v?1:.13; }
const MONO='IBM Plex Mono,monospace';
const txt=(x,y,t,o)=>el('text',Object.assign({x,y,'font-family':MONO},o),t);
const box=(xa,xb,ya,yb,o)=>el('rect',Object.assign({x:Math.min(X(xa),X(xb)),y:Y(ya),width:Math.abs(X(xb)-X(xa)),height:Y(yb)-Y(ya)},o));
const sock=(x,y)=>el('rect',{x:X(x)-4.5,y:Y(y)-4.5,width:9,height:9,rx:1.5,fill:'#111',stroke:'#444'});
const halo={'paint-order':'stroke',stroke:'#e8cf9f','stroke-width':3,fill:'#2a1d0b','font-weight':600};
const used=p=>p.net!=='NC';

function modOpacity(m){ return 1; }
function drawModules(){
  let mods='';
  for(const m of MODS){ if(!vis(m))continue;
    const op=dimOf(m.nets,m.id)*modOpacity(m)*so(m);
    const x0=Math.min(X(m.x0),X(m.x1)), x1=Math.max(X(m.x0),X(m.x1)), cx=(x0+x1)/2;
    const mx=(m.x0+m.x1)/2, my=(m.y0+m.y1)/2;
    let g=box(m.x0,m.x1,m.y0,m.y1,{rx:4,fill:m.c,'fill-opacity':ghost?.2:1,stroke:ghost?m.c:'#0008','stroke-width':ghost?2:1});
    if(m.kind==='esp'){
      if(!ghost) g+=box(m.lx+1.6,m.rx-1.6,m.ey0-0.3,m.ey0+4.3,{rx:2,fill:'#b9bec4',stroke:'#7d838a'});
      g+=txt(cx,Y(m.ey0+1.6),'ESP32',Object.assign({'text-anchor':'middle','font-size':11},LB('#2b3036')));
      g+=txt(cx,Y(m.y1-0.6),'USB-C ↓',Object.assign({'text-anchor':'middle','font-size':10},LB('#d6dbe0')));
      for(const p of m.pins){ g+=sock(p.x,p.y);
        const left=(p.x===m.lx)!==flip;
        if(used(p)||!ghost) g+=txt(X(p.x)+(left?9:-9),Y(p.y)+3.5,p.n,Object.assign({'text-anchor':left?'start':'end','font-size':9},LB(used(p)?'#ffd9a8':'#7d8790')));}
    } else {
      for(const p of m.pins){ g+=sock(p.x,p.y);
        if(ghost&&(!used(p)||m.kind==='sd')) continue;   // SD names would fall on the row numbers: tap the module for them
        const inw=(m.side==='left')!==flip;   // names on the body side of the header
        const off=m.kind==='sd'?36:9;   // SD names go outside the row numbers
        g+=txt(X(p.x)+(inw?-off:off),Y(p.y)+3,p.n,Object.assign({'text-anchor':inw?'end':'start','font-size':8.5},LB(used(p)?'#ffd9a8':'#9aa3ad')));
      }
      const T=(x,y,t,sz)=>txt(x,y,t,Object.assign({'text-anchor':'middle','font-size':sz||9.5},LB('#e9edf1')));
      if(m.kind==='can'){
        const tx=X(m.x0+5);
        g+=T(tx,Y(m.y0+1.2),'CAN module')+T(tx,Y(m.y0+2.2),'chip side down',8)+T(tx,Y(m.y1-1.4),'body and CAN H/L',8)+T(tx,Y(m.y1-0.6),'hang off this edge',8);
      }
      if(m.kind==='sd') g+=T(X(mx),Y(m.y0)-5,'SD',9.5);
      if(m.kind==='imu') g+=T(X(m.x0+2.2),Y(my)+3,'IMU',10);
    }
    g+=el('rect',{x:x0-4,y:Y(m.y0)-4,width:x1-x0+8,height:Y(m.y1)-Y(m.y0)+8,fill:'transparent','data-part':m.id,style:'cursor:pointer'});
    mods+=el('g',{class:'hl',opacity:op},g);
  }
  return mods;
}

function bridges(){
  // solder blobs: a silver blob over two neighbouring pads, not a wire
  let s='';
  for(const w of WIRES){ if(!w.br||!vis(w))continue;
    const pts=w.p.map(q=>X(q[0])+','+Y(q[1])).join(' '), op=dimOf([w.n])*(ghost||flip?1:.95)*so(w);
    let g=el('polyline',{points:pts,fill:'none',stroke:'#5f666d','stroke-width':11,'stroke-linecap':'round','stroke-linejoin':'round'});
    g+=el('polyline',{points:pts,fill:'none',stroke:'#cdd3d9','stroke-width':8.4,'stroke-linecap':'round','stroke-linejoin':'round'});
    g+=el('polyline',{points:pts,fill:'none',stroke:'#f7f9fb','stroke-width':2,'stroke-linecap':'round','stroke-opacity':.9});
    const a=w.p[0], b=w.p[w.p.length-1];
    g+=el('circle',{cx:(X(a[0])+X(b[0]))/2,cy:(Y(a[1])+Y(b[1]))/2,r:2.2,fill:(NETS[w.n]||{c:'#888'}).c,stroke:'#0006','stroke-width':.6});
    g+=el('polyline',{points:pts,fill:'none',stroke:'transparent','stroke-width':14,'data-net':w.n,style:'cursor:pointer'});
    s+=el('g',{class:'hl',opacity:op},g);
  }
  return s;
}

function render(){
  let s='';
  s+=el('defs',{},'<pattern id="holes" width="'+P+'" height="'+P+'" patternUnits="userSpaceOnUse" x="'+(ML-P/2)+'" y="'+(MT-P/2)+'">'+
     el('circle',{cx:P/2,cy:P/2,r:3.4,fill:'#b8792f'})+el('circle',{cx:P/2,cy:P/2,r:1.5,fill:'#3a2a18'})+'</pattern>');
  const bx=ML-P/2, by=MT-P/2, bw=W*P, bh=H*P;
  s+=el('rect',{x:bx,y:by,width:bw,height:bh,rx:6,fill:'#c8a165',stroke:'#8e6a35','stroke-width':1.5});
  s+=el('rect',{x:bx,y:by,width:bw,height:bh,rx:6,fill:'url(#holes)'});

  const mods=flip?'':drawModules();
  if(ghost&&!flip) s+=mods;

  let under='',over='';
  for(const w of WIRES){ if(!vis(w)||w.br)continue;
    const net=NETS[w.n]||{c:'#888'}, op=dimOf([w.n])*so(w), pts=w.p.map(q=>X(q[0])+','+Y(q[1])).join(' ');
    let g='';
    if(w.b){
      g+=el('polyline',{points:pts,fill:'none',stroke:'#cfd3d8','stroke-width':5,'stroke-linecap':'round','stroke-linejoin':'round'});
      g+=el('polyline',{points:pts,fill:'none',stroke:net.c,'stroke-width':1.6,'stroke-linecap':'round','stroke-linejoin':'round'});
    } else {
      const dash=w.plan?'7 5':null;
      g+=el('polyline',{points:pts,fill:'none',stroke:net.c==='#1d1d1d'?'#9a9a9a':'#000a','stroke-width':6.5,'stroke-linecap':'round','stroke-linejoin':'round','stroke-dasharray':dash});
      g+=el('polyline',{points:pts,fill:'none',stroke:net.c,'stroke-width':4,'stroke-linecap':'round','stroke-linejoin':'round','stroke-dasharray':dash});
    }
    for(const q of [w.p[0],w.p[w.p.length-1]]) g+=el('circle',{cx:X(q[0]),cy:Y(q[1]),r:3,fill:'#d9dde2',stroke:'#6b7076','stroke-width':.8});
    g+=el('polyline',{points:pts,fill:'none',stroke:'transparent','stroke-width':14,'data-net':w.n,style:'cursor:pointer'});
    if(w.b) under+=el('g',{class:'hl',opacity:op*(w.plan?.75:1)},g); else over+=el('g',{class:'hl',opacity:op*(w.plan?.8:1)},g);
  }
  // blobs first, insulated wires over them (as they are laid in the build)
  s+=under+bridges()+over;

  for(const p of PARTS){ if(!vis(p))continue;
    const op=dimOf(p.nets,p.id)*(p.plan?.85:1)*so(p)*(p.later?.45:1);
    const ax=X(p.a[0]),ay=Y(p.a[1]),bx2=X(p.b[0]),by2=Y(p.b[1]);
    const L=Math.hypot(bx2-ax,by2-ay), ang=Math.atan2(by2-ay,bx2-ax)*180/Math.PI, cx=(ax+bx2)/2, cy=(ay+by2)/2;
    let g=el('line',{x1:ax,y1:ay,x2:bx2,y2:by2,stroke:'#9aa0a6','stroke-width':1.6});
    if(p.t==='r'){
      if(L>2.5*P){
        const bl=Math.min(L-12,34);
        let body=el('rect',{x:-bl/2,y:-5,width:bl,height:10,rx:4,fill:'#e2c99a',stroke:'#8a6d3b'});
        (RES[p.v]||['#888','#888','#888']).forEach((c,i)=>{body+=el('rect',{x:-bl/2+5+i*5.5,y:-5,width:3,height:10,fill:c});});
        body+=el('rect',{x:bl/2-8,y:-5,width:3,height:10,fill:'#c9a227'});
        g+=el('g',{transform:'translate('+cx+' '+cy+') rotate('+ang+')'},body);
      } else g+=el('circle',{cx:ax,cy:ay,r:6.5,fill:'#e2c99a',stroke:'#8a6d3b'});
    } else if(p.t==='c'){
      g+=el('ellipse',{cx,cy,rx:7,ry:5.5,fill:'#d9a33f',stroke:'#8a5e14'});
    } else if(p.t==='e'){
      g+=el('circle',{cx,cy,r:11,fill:'#1d3557',stroke:'#0c1a2c'})+el('path',{d:'M'+(cx-9)+' '+(cy-6)+' A11 11 0 0 1 '+(cx-9)+' '+(cy+6),fill:'none',stroke:'#cfd8e3','stroke-width':3});
    }
    for(const q of [p.a,p.b]) g+=el('circle',{cx:X(q[0]),cy:Y(q[1]),r:2.6,fill:'#d9dde2',stroke:'#6b7076','stroke-width':.8});
    const vert=Math.abs(Math.abs(ang)-90)<1;
    g+=txt(vert?cx+(flip?-13:13)*(p.t==='e'?1.4:1):cx,vert?cy+3:cy-9,p.id,Object.assign({'text-anchor':'middle','font-size':9},halo));
    g+=el('rect',{x:Math.min(ax,bx2)-9,y:Math.min(ay,by2)-9,width:Math.abs(bx2-ax)+18,height:Math.abs(by2-ay)+18,fill:'transparent','data-part':p.id,style:'cursor:pointer'});
    s+=el('g',{class:'hl',opacity:op},g);
  }

  if(!ghost&&!flip) s+=mods;
  if(flip){
    for(const m of MODS){ if(!vis(m))continue; const x0=Math.min(X(m.x0),X(m.x1)),x1=Math.max(X(m.x0),X(m.x1));
      s+=el('rect',{x:x0,y:Y(m.y0),width:x1-x0,height:Y(m.y1)-Y(m.y0),rx:4,fill:'none',stroke:'#20262d','stroke-width':1.5,'stroke-dasharray':'5 4','data-part':m.id,style:'cursor:pointer',opacity:dimOf(m.nets,m.id)});
      s+=txt((x0+x1)/2,m.kind==='imu'?Y(m.y0)-11:Y(m.y1)-6,m.kind==='esp'?'ESP32 (above)':m.id+' (above)',{'text-anchor':'middle','font-size':10,fill:'#3a2a18','font-weight':600});
      // module header pins, mirrored, with names: the pads you solder and link
      for(const p of m.pins){ if(!used(p)) continue;
        const dx=m.side==='left'?1:m.side==='right'?-1:0;
        if(m.kind==='esp'){const left=p.x===m.lx; s+=txt(X(p.x)+(left?-10:10),Y(p.y)+3,p.n,{'text-anchor':left?'end':'start','font-size':7.5,fill:'#2a1d0b','font-weight':600,'paint-order':'stroke',stroke:'#e8cf9f','stroke-width':2.5});}
        else if(dx) s+=txt(X(p.x)+(dx>0?10:-10),Y(p.y)+3,p.n,{'text-anchor':dx>0?'end':'start','font-size':7.5,fill:'#2a1d0b','font-weight':600,'paint-order':'stroke',stroke:'#e8cf9f','stroke-width':2.5});
      }}
  }

  for(const t of TERMS){ if(!vis(t))continue;
    const op=dimOf(t.nets,t.id)*(t.plan?.85:1); let g='';
    if(t.side==='top'){
      const xs=t.pins.map(p=>X(p[0])), x0=Math.min(...xs)-P*0.95, x1=Math.max(...xs)+P*0.95;
      g+=el('rect',{x:x0,y:Y(0)-P*1.25,width:x1-x0,height:P*1.7,rx:3,fill:t.plan?'#5f9f78':'#2f8a55',stroke:'#1d5a37','stroke-dasharray':t.plan?'4 3':null});
      t.pins.forEach((p,i)=>{g+=el('circle',{cx:X(p[0]),cy:Y(0)-P*0.55,r:5.5,fill:'#c9ccd1',stroke:'#555'});
        g+=txt(X(p[0]),Y(0)+P*0.95,t.lab[i],{'text-anchor':'middle','font-size':8,fill:'#2a1d0b','font-weight':600,'paint-order':'stroke',stroke:'#d9b97f','stroke-width':3});});
      g+=el('text',{x:(x0+x1)/2,y:Y(0)-P*1.45,'text-anchor':'middle','font-size':9,fill:'var(--ink)','font-family':MONO,'font-weight':600},t.name);
      g+=el('rect',{x:x0,y:Y(0)-P*2.2,width:x1-x0,height:P*3.4,fill:'transparent','data-part':t.id,style:'cursor:pointer'});
    } else {
      const ys=t.pins.map(p=>Y(p[1])), y0=Math.min(...ys)-P*0.95, y1=Math.max(...ys)+P*0.95, xx=X(0);
      const xl=flip?xx-P*0.45:xx-P*1.25;
      g+=el('rect',{x:xl,y:y0,width:P*1.7,height:y1-y0,rx:3,fill:t.plan?'#5f9f78':'#2f8a55',stroke:'#1d5a37'});
      t.pins.forEach((p,i)=>{g+=el('circle',{cx:xx+(flip?P*0.55:-P*0.55),cy:Y(p[1]),r:5.5,fill:'#c9ccd1',stroke:'#555'});
        g+=txt(xx+(flip?-P*0.9:P*0.9),Y(p[1])-6,t.lab[i],{'text-anchor':'middle','font-size':8,fill:'#2a1d0b','font-weight':600,'paint-order':'stroke',stroke:'#d9b97f','stroke-width':3});});
      const tx=flip?xx+P*1.6:xx-P*1.6, ty=(y0+y1)/2;
      g+=el('text',{x:tx,y:ty,'text-anchor':'middle','font-size':9,fill:'var(--ink)','font-family':MONO,'font-weight':600,transform:'rotate(-90 '+tx+' '+ty+')'},t.name);
      g+=el('rect',{x:xl-P,y:y0,width:P*3,height:y1-y0,fill:'transparent','data-part':t.id,style:'cursor:pointer'});
    }
    s+=el('g',{class:'hl',opacity:op},g);
  }

  if(stg>=0){ const seen=new Set();
    for(const w of WIRES){ if(w.st!==stg||!vis(w)) continue;
      for(const q of [w.p[0],w.p[w.p.length-1]]){ const k=q[0]+','+q[1]; if(seen.has(k)) continue; seen.add(k);
        s+=el('circle',{cx:X(q[0]),cy:Y(q[1]),r:4.2,fill:'#fff',stroke:'#111','stroke-width':1.4});
        s+=txt(X(q[0])+6,Y(q[1])-5,String.fromCharCode(65+q[0])+(H-q[1]),{'font-size':8.5,fill:'#111','font-weight':700,'paint-order':'stroke',stroke:'#fff','stroke-width':3}); } } }
  // the board's own printed coordinates: letters A-X for the columns, 030 (top) to 001 (bottom) for the rows.
  // Drawn last and on both sides, so a module body never hides them.
  { const ax={'font-size':8.5,'text-anchor':'middle',fill:'#5b3d12','font-weight':600,'paint-order':'stroke',stroke:'#f3e5c8','stroke-width':2.5};
    const leftTerm=TERMS.filter(t=>t.side!=='top'&&vis(t)).map(t=>t.pins.map(p=>p[1]));
    const hidden=y=>leftTerm.some(r=>y>=Math.min(...r)-1&&y<=Math.max(...r)+1);
    for(let x=0;x<W;x++) s+=txt(X(x),by+bh+11,String.fromCharCode(65+x),ax);
    for(let y=0;y<H;y++){ const n=String(H-y).padStart(3,'0');
      const xl=bx-13, xr=bx+bw+13;
      if(!hidden(y)) s+=txt(flip?xr:xl,Y(y)+3,n,ax);
      s+=txt(flip?xl:xr,Y(y)+3,n,ax); }
  }
  if(dims){
    const c='#a33232', f=(x,y,t)=>txt(x,y,t,{'text-anchor':'middle','font-size':11,fill:c,'font-weight':600,'paint-order':'stroke',stroke:'#f3e5c8','stroke-width':3.5});
    const yb=by+bh+30; s+=el('line',{x1:bx,y1:yb,x2:bx+bw,y2:yb,stroke:c,'stroke-width':1.4})+f(bx+bw/2,yb+14,'61 mm · 24 holes (7×9 cm board)');
    const xr=flip?bx-34:bx+bw+34; s+=el('line',{x1:xr,y1:by,x2:xr,y2:by+bh,stroke:c,'stroke-width':1.4});
    const tx=xr+(flip?-8:8); s+=el('text',{x:tx,y:by+bh/2,'text-anchor':'middle','font-size':11,fill:c,'font-family':MONO,'font-weight':600,transform:'rotate(90 '+tx+' '+(by+bh/2)+')'},'76 mm · 30 holes');
    for(const m of MODS){ const cx=(X(m.x0)+X(m.x1))/2;
      if(m.kind==='esp') s+=f(cx,Y(m.ey0+9.5),'about 25.5 mm wide')+f(cx,Y(m.ey0+10.5)+4,m.gap);
      if(m.kind==='can') s+=f(cx,Y(m.y1)+16,'module '+m.mm);
      if(m.kind==='imu') s+=f(cx,Y(m.y1)+14,m.mm);
    }
  }
  const svg=document.getElementById('board');
  svg.setAttribute('viewBox','0 0 '+VW+' '+VH);
  svg.innerHTML=s;
}

function info(){
  const box=document.getElementById('info');
  if(!sel){box.innerHTML='<h3>Tap something</h3><p>A wire, a link, a part, a module or a terminal. It lights up with everything joined to it, and here you get what it is, why it is there and which holes it uses.</p><p class="small">To see the wires under the ESP32 and the links beside it, turn on <b>Transparent modules</b>. For soldering, <b>View from below</b>: the copper side, mirrored, as you will see it when you turn the board over.</p>';return;}
  let h='';
  if(sel.k==='net'){const n=NETS[sel.v];
    h='<h3><span class="sw" style="background:'+n.c+'"></span>'+n.n+'</h3>'+(n.g?'<span class="tag">'+n.g+'</span>':'')+(n.plan?'<span class="tag plan">control unit, later</span>':'<span class="tag">logger</span>')+'<p>'+n.d+'</p>';
    if(n.r&&n.r.length) h+='<p class="small" style="margin-bottom:0"><b>On the copper side, from the routing data:</b></p><ul class="rt">'+n.r.map(x=>'<li>'+x+'</li>').join('')+'</ul>';}
  else{const p=PARTS.find(x=>x.id===sel.v)||TERMS.find(x=>x.id===sel.v)||MODS.find(x=>x.id===sel.v);
    if(!p){box.innerHTML='';return;}
    const name=p.name||(p.id+' · '+p.v);
    h='<h3>'+name+'</h3>'+(p.plan?'<span class="tag plan">control unit, later</span>':'<span class="tag">logger</span>')+'<p>'+p.d+'</p>';
    if(p.nets&&p.nets.length) h+='<p class="small">Joins: '+[...new Set(p.nets)].map(k=>(NETS[k]||{n:k}).n).join(' · ')+'</p>';}
  box.innerHTML=h;
}
function chips(){
  document.getElementById('chips').innerHTML=Object.entries(NETS).filter(([k,n])=>showPlan||!n.plan)
    .map(([k,n])=>'<button class="chip'+(n.plan?' dash':'')+'" data-net="'+k+'"><i style="background:'+n.c+'"></i>'+n.n+'</button>').join('');
}
function all(){render();info();chips();}
document.addEventListener('click',e=>{
  const t=e.target.closest('[data-net],[data-part]');
  if(!t){ if(e.target.closest('#board')){sel=null;render();info();} return;}
  const k=t.dataset.net?'net':'part', v=t.dataset.net||t.dataset.part;
  sel=(sel&&sel.k===k&&sel.v===v)?null:{k,v}; render();info();
});
function tog(id,fn){const b=document.getElementById(id);b.addEventListener('click',()=>{const on=b.getAttribute('aria-pressed')!=='true';b.setAttribute('aria-pressed',on);fn(on);all();});}
tog('bPlan',v=>{showPlan=v;if(sel&&!v)sel=null;});
tog('bGhost',v=>ghost=v);
const setZ=z=>{zoom=Math.max(1,Math.min(4,z));const v=document.getElementById('board');v.style.width=(zoom*100)+'%';v.style.maxWidth=zoom>1?'none':'';};
document.getElementById('bZp').addEventListener('click',()=>setZ(zoom+.5));
document.getElementById('bZm').addEventListener('click',()=>setZ(zoom-.5));
document.querySelectorAll('.stg').forEach(b=>b.addEventListener('click',()=>{stg=+b.dataset.stg;document.querySelectorAll('.stg').forEach(x=>x.setAttribute('aria-pressed',x===b));all();}));
tog('bDims',v=>dims=v);
tog('bFlip',v=>{flip=v;document.getElementById('hint').textContent=v?'View from below (copper side), mirrored: this is how you will see it when you turn it over to solder the wires, links and blobs.':'View from above (component side, plain resin). Wires, links and solder blobs are on the copper side underneath.';});
all();
})();
</script>
'''


def main():
    if len(sys.argv) != 3:
        sys.exit('usage: python build_perfboard.py <revg.json> <out.html>')
    with open(sys.argv[1], encoding='utf-8') as f:
        d = json.load(f)
    for k in ('WIRES', 'PARTS', 'TERMS', 'PINS', 'ESP', 'MODS', 'BRIDGES', 'ESP_GND'):
        if k not in d:
            sys.exit(f'missing key {k} in {sys.argv[1]}')
    errs, notes = check(d)
    with open(sys.argv[2], 'w', encoding='utf-8', newline='\n') as f:
        f.write(build(d))
    sys.stdout.reconfigure(encoding='utf-8')
    print(f'wrote {sys.argv[2]}')
    st = stats(d)
    print(f"{st['buses']} bare buses, {st['blobs']} solder blobs, {st['links']} bare links, "
          f"{st['wires']} insulated wires ({st['todo']} still to solder, {st['short']} of all are 3 holes or shorter), "
          f"{len(st['cross'])} wire-over-wire crossings")
    print(f'data check: {len(errs)} errors')
    for x in errs:
        print('  ERROR', x)
    if notes:
        print(f'{len(notes)} notes (not faults):')
        for x in notes:
            print('  -', x)


if __name__ == '__main__':
    main()
