# VCU v1: the manufactured board

**2026-12-11, drawn 2026-12-20, re-placed 2026-12-21, reviewed and corrected twice 2026-12-22, MODE switch and AUX port added 2026-12-22 (evening).** The perfboard (rev J, [as built](vcu-pinout.md))
works on the bench, but every fault so far came from hand wiring: a pin with no copper path, a
wire on the wrong pin, a ground screw without contact, a floating address pin. Pol's decision,
11 Dec: replace it with one manufactured and machine-assembled board, fed straight from 12 V.

Requirements it serves ([`00_system/requirements.md`](../../00_system/requirements.md)): REQ-VCU-04,
10 complete runs in a row; REQ-VCU-05, the IMU; REQ-VCU-06, the optional GPS.

## Status, 22 Dec 2026

**Files ready to order (label fixed 23 Dec, see "Final review"). The quote saved on 21 Dec holds the old files: upload the new ones.** Routed, checked and exported; nothing
ordered. KiCad project in [`kicad/vcu_v1/`](kicad/vcu_v1/), generated from one file,
[`kicad/vcu_v1.py`](kicad/vcu_v1.py) (edit that, never the KiCad files). Tracks drawn by
[`kicad/kroute.py`](kicad/kroute.py), a small router written for this board.

- **Board check (DRC):** 0 errors, 0 unconnected pins, the board matches the schematic.
  3 warnings left, all harmless: the USB-C outline printed up to the board edge (twice), and the
  ESP32 footprint "differing" from KiCad's library copy (its 0.2 mm heat holes were widened to the
  factory's 0.3 mm; the pads were compared one by one and are identical).
- **Placement check:** the factory's own footprints laid over the board where `cpl.csv` puts them:
  251 pads, all on the right pad, 0 parts turned or shifted (before SW3 and the AUX parts). No old part has
  moved since. SW3 was compared pin by pin with the factory's footprint: same pins, same angle. The other
  13 new parts are resistors and capacitors like those already there.
- **Electrical check (ERC):** 2 expected messages, no real fault (KiCad counts the first as an error): the 3.3 V regulator output tied
  to the CH340C's V3 pin (its datasheet says so at 3.3 V; both are "power out" in KiCad), and the
  IMU's SDx pin tied to ground (its datasheet says so).
- Clearance 0.15 mm (factory minimum 0.127), signal tracks 0.2 mm, power up to 0.8 mm, vias
  0.6 / 0.3 mm. Ground plane on the bottom, ground pour on the top, ground vias every 5 mm.
- **Files for the factory** in [`kicad/vcu_v1/fab/`](kicad/vcu_v1/fab/): `gerbers.zip`,
  `bom.csv` (31 part types, one row per LCSC number), `cpl.csv` (80 placed parts).
- Images: [`render_top.png`](kicad/vcu_v1/render_top.png), [`render_angle.png`](kicad/vcu_v1/render_angle.png),
  [`vcu_v1_schematic.pdf`](kicad/vcu_v1/vcu_v1_schematic.pdf). KiCad has no 3D model for the
  ESP32-32UE, the USB-C and the microSD: they show as outlines, the pads are there.

## Circuit review, 23 Dec 2026: five more changes, ready to order

Three separate reviews from the datasheets (supply; ESP32 and communications; inputs and comparison with the perfboard), then
the findings that led to a change checked in the copper. **The files made earlier on 23 Dec are obsolete too.** No part moved:
`cpl.csv` is the same.

| # | Found | Consequence if ordered as it was | Change |
|---|---|---|---|
| 13 | **C4 and C5, the 5 V converter's output capacitors, 37 mm of track from its inductor**, 3 mm away in a straight line. A 3.3 V track ran between them and the router went round; DRC only sees that they are connected | About 7 times more ripple on 5 V (41 against 6 mV, computed) and a converter whose stability could not be shown | The 3.3 V track crosses below; L1, C4 and C5 share a 1.2 mm track, 2 mm long |
| 14 | **C9 (3.3 V) 28 mm of track from U2** | Less effective, no failure expected | 1.0 mm track U2–C8–C9: 7 mm. MODE goes round the other side |
| 15 | **R16 on the plug's side of R17** | With R17 open, C19 holds the last throttle reading for seconds: torque that stays | R16 on the pin's side, as on the perfboard: the pin falls to 0 V. Readings go back to about 735 and 2350 mV |
| 16 | **C20 10 nF: with a magnet in front, 30 kHz noise is only halved**, and the wheel input already failed on noise | Repeat of 11 Dec | 100 nF: noise / 19. Falls in 0.16 ms, rises in 0.9 ms, against 8 ms between magnets at 40 km/h. A static spark leaves ten times less voltage |
| 17 | **CAN plug with one ground pin and a free one.** The new transceiver stands less ground difference than the perfboard's (−2 to +7 V), and a bad ground is what failed on 11 Dec | One crimp holds the CAN | Pin 4 is ground too: fit two ground wires |

Checked after the changes: DRC 0 errors, 0 unconnected; copper read back from the new Gerbers, 90 nets in 90 groups; only the
3.3 V, 5 V, MODE, throttle and ground copper differ; track length measured from the supply and filter capacitors to their chips (new check).

**Known and accepted:** 3.3 V reaches the ESP32 through 75 mm of 0.25 mm track (about 80 mV lost at 0.5 A). U2 has little
copper on its tab: about +36 °C, not +16, so do not leave Wi-Fi on without redoing that sum. A short on a 3.3 V or 5 V cable
resets the VCU. The wheel, brake and throttle cables have no static protection beyond their filters.
**The wheel sensor itself is not proven good:** on 11 Dec it also gave nothing turned by hand. The board cannot fix that.

## Final review, 23 Dec 2026: the files as made

Repeated from zero on the files that go to the factory. **One change:** the word "AUX" was printed in line with
the throttle's pin names and read "AUX 1:3V3", while AUX pin 1 carries 5 V. It moved up 2 mm. Copper, drills, solder
mask, `bom.csv` and `cpl.csv` are identical to 22 Dec, line by line.

| Check | Result |
|---|---|
| Copper read back from the Gerbers in the zip, joined through the drills, without KiCad | 91 nets, 91 separate copper groups: no short, no open |
| Gerbers exported again from the board and compared with the zip | Identical |
| DRC and ERC | 0 DRC errors, 0 unconnected, same 3 warnings; same 2 expected ERC messages |
| SW3 against the maker's drawing (SM Switch MHR-10) | Pins, 2.54 / 7.62 mm spacing, 1.0 mm holes and code match |
| BOM against placement file | Same 80 parts |
| GPIOs in `vcu_v1` and `vcu_v1_test` against the copper | Match |
| Stock on 23 Dec: the 15 less common part types and the button | All in stock, 2 388 or more of each. The other 16 types are common parts, not re-read |

Not repeated: laying the factory's footprints over the board (done 22 Dec; positions have not changed since).
Only the assembled board can prove it works: follow [vcu-v1-bringup.md](vcu-v1-bringup.md).

## MODE switch and AUX port, 22 Dec 2026 (evening)

Pol, 22 Dec: choose the launch mode on the board itself, with no extra cables, and leave room for later.

**MODE switch (SW3).** A 10-position rotary switch, 10 × 10 mm, turned with the fingers, on the
right edge under the GPS port. It stands 13.8 mm above the board. Assembled by the factory or by hand, see "Order".

| Position | Meaning |
|---|---|
| 0 | Off: direct throttle, as today |
| 1, 2, 3 | Launch modes, from the least to the most limiting. **Not written yet** |
| 4 to 9 | Free. Read and recorded like the rest |

- **One pin, GPIO 33.** The switch closes contacts 1, 2, 4 and 8 to 3.3 V in binary code. A resistor
  on each (39, 20, 10, 5.1 kΩ) against 5.1 kΩ to ground gives a different voltage per position:

  | Position | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
  |---|---|---|---|---|---|---|---|---|---|---|
  | mV | 0 | 382 | 671 | 919 | 1115 | 1289 | 1430 | 1559 | 1650 | 1751 |

  With 1 % resistors at their worst, 0 to 3 stay at least 220 mV apart and the closest pair (7 and 8) 58 mV.
- **When it fails:** the common contact or the pin open reads 0 = off = the throttle of today. One broken
  code contact reads a lower position. The log shows the position 50 times a second.
- **Today the firmware only records it.** The launch function needs its requirement first.
- The switch has no end stop: one click back from 0 is 9. The firmware that uses it must treat 4 to 9
  as a defined mode, and must take a new position only with the grip at rest.

**AUX port (J7).** An 8-pin PH footprint on the left edge with the spare pins. **Leave it empty until
something needs it.**

| Pin | Signal | For example |
|---|---|---|
| 1 · 2 · 3 · 8 | 5 V · 3.3 V · GND · GND | Supply |
| 4 · 5 | GPIO 23 · GPIO 15 | Small I2C display, tyre or motor temperature sensor, a button, a buzzer driver |
| 6 · 7 | GPIO 36 · GPIO 39, analog | Brake pressure, suspension travel, steering angle |

Signals of **3.3 V at most**. 1 kΩ in series with each. GPIO 15 is high at power-up; the two analog
inputs have a 100 nF filter, which also hides their 80 ns dip when the converter starts (ESP32
errata). Another CAN device, such as a Raspberry Pi, joins the VESC's bus and needs no pin here.
Wi-Fi and Bluetooth are already in the module: only the antenna is missing.

**Left out:** a display, LEDs per mode, a rear wheel sensor (the motor speed comes over CAN), and a
12 V measurement.

**How it was routed.** The tracks of the reviewed board were the starting point, and the router moved
what the new parts needed. So the earlier track-by-track checks do not carry over: they were repeated
on this board (see Status). The heavy part of the router is now in C (`ksearch.c`, built with
`python kroute.py build`); it gave the same path cost as the Python version in 60 of 60 random cases.

## Second review, 22 Dec 2026: four more changes

Everything checked again from zero on the exported files, not on the notes: nets read back from
the copper, all 29 factory footprints downloaded again and laid over the 67 placed parts, Gerbers
re-exported and compared, makers' drawings of the microSD socket, USB-C and buttons, live stock.
The eight changes of the first review hold. In particular, Molex's own drawing (SD-104031-001)
shows the card leaving 4.0 mm on the side of the 8 pins, as the board has it.

| # | Found | Consequence if ordered as it was | Change |
|---|---|---|---|
| 9 | **Seven ground vias drilled in or against solder pads** (U4, U6 twice, U5, U3, D4, SW1). DRC does not report it. For U4.2, U6.2 and D4.1 that via was the only path to ground | Solder paste drains into the hole: weak or open ground joints on the USB protection, the CAN transceiver and the status LED | No via touches a solder pad now. Two tracks (CAN_TX, USB D−) and R5 moved less than 1 mm to make room; both rules are in `kboard.py` |
| 10 | **Cable-tie holes of 2.2 mm** | A common 2.5 mm wide tie does not go through | 3.0 mm |
| 11 | **Board edge 6.25 mm from the USB-C pegs; the maker's drawing asks for 5.79 mm** | The board tolerance could keep a plug from going fully in | Board 0.5 mm shorter: 81.5 mm |
| 12 | **No holes at all** (Pol, 22 Dec evening: hot glue, no screws, no ties). Replaces change 10 | Not a fault. The left 2 mm were only there for the holes | The six holes are out and the board is **54 × 81.5 mm**. All parts and signal tracks are the same, moved 2 mm together (compared one by one). The ground vias were laid again |

## Design review, 22 Dec 2026: what was wrong and what changed

Every chip's pins, every package, the copper and the factory files were checked against the
datasheets and the factory's own part library. **Eight changes, each with its reason:**

| # | Found | Consequence if ordered as it was | Change |
|---|---|---|---|
| 1 | **microSD socket turned 180°.** On this socket the card goes in on the side of its 8 pins (KiCad's outline and the 3D model cut in half agree); that side faced the ESP32 | The card could not be inserted: no logs, so REQ-VCU-04 impossible | J9 rotated; the card now sticks out about 3 mm past the right edge |
| 2 | **Placement file: 10 part types' angle or centre did not follow the factory's convention** (KiCad's zero angle is not theirs) | Up to 11 parts soldered turned (both converters' chips, CAN, USB, transistors, socket) unless someone caught it in the preview | `kfab.py` corrects each one. Checked by laying the factory's footprints over the board |
| 3 | **Brake switch on pins 1–2 of a plug identical to the throttle's** | Brake cable in the throttle socket: pulling the brake puts 3.3 V on the throttle input. The firmware's > 2800 mV fault would catch it, but wiring should not depend on that | Brake moved to pins 3–4: harmless in any of the other four sockets |
| 4 | **Hand-soldered ground pins joined solidly to both ground planes** | The plane takes the iron's heat away: cold joints, the kind of fault this board is meant to end | Four spokes on every through-hole ground pad. The ESP32's heat pad stays solid |
| 5 | **AMS1117 with only ceramic capacitors.** Its datasheet guarantees stability with 22 µF tantalum. It also drops up to 1.3 V at 0.8 A | It usually works, but nothing guarantees it, and on USB alone 3.3 V was marginal | TLV1117LV33: same package and pins, stable with ceramics by datasheet, 0.455 V at 1 A |
| 6 | **USB-C 0.5 mm inside the board edge** | The plug's plastic could hit the board before it is fully in | Moved 0.55 mm: flush with the edge. Since change 11 it sticks out 0.5 mm, as its drawing asks |
| 7 | **White labels: no pin names, letters of 0.8 mm, several printed over pads** | The cables are wired by hand, where every past fault came from, and small letters print blurred | Pin functions next to the five plugs, all names at 1.0 mm, none over a pad. Free of charge |
| 8 | **Ground copper ran right up to the 8 unplated holes** (the 21 Dec check did not report it) | Torn copper at the drill, and a metal screw would touch ground | 0.3 mm ring without copper round each hole |

**Checked and left alone:** pins of all chips; IMU unused pins; USB-C both ways up; boot pins; CAN
transceiver stays silent while the ESP32 boots; converter capacitors; 5 V inductor (the
AP63205 table says 4.7 µH, ours is 6.8 µH, inside the 2.2–10 µH the datasheet allows, with
less ripple); ground plane whole under the converters and the IMU.

**Throttle ground wire broken: measured on the perfboard, 23 Dec 2026. Known risk, accepted by Pol.**
USB power only, motor disconnected, multimeter at the connector, signal against the board's ground:
0.80 V at rest, 2.55 V at full grip, and **2.67 V with the grip's ground wire open** (2.675 and 2.672;
a first reading of 1.866 V was taken at the wrong point, says Pol). The fault starts at 2.8 V, so the
firmware does **not** see this failure: it reads as full throttle. The limit cannot go in between:
0.12 V is too little for noise, temperature and ADC error. With the wire already broken at power-on
the VCU does not arm; the danger is a break while riding.
Offered and declined: a second ground wire on J4 pin 4 (not connected). Pol's reason: a cable can fail in many
places, so the effort goes into making this one well. Still possible later without a new board: a
larger R16, to be tried first, could lift the reading above 2.8 V.

**Laptop and quad:** a USB cable joins the PC's ground to the VESC's through the CAN ground
wire. On the vehicle, use the laptop on battery, without its charger.

## Choices

| Point | Choice | Why |
|---|---|---|
| Size | **54 × 81.5 mm** (was 70 × 90) | Pol, 21 Dec: smaller. Not shortened further after the GPS left: the price is the same under 100 × 100 mm, and the room keeps the converters' loops short and the tracks easy to probe |
| Connectors | **JST PH 2.0 mm, 4 pins, through-hole, vertical** (Pol has them): throttle, brake, CAN, wheel, GPS. **Not assembled by the factory: Pol solders them.** At least 4.6 mm between plug bodies | Friction lock only: every cable needs a tie-down within a few cm. 2 A per pin |
| 12 V in | **Two solder pads** (Pol, 21 Dec): 3.0 mm holes for wire up to 2.5 mm², square pad = +12 V, no tie holes: hot glue holds the wires | His cable is thick, and no plug can be pushed in by mistake |
| GPS | **Off the board: a 4-pin PH port** (5 V, GPS TX, GPS RX, GND) for a plug-in module, e.g. Beitian BE-220 (u-blox M10, 5 V, 30 mA, 115200 baud) (Pol, 21 Dec, second pass) | Traction control does not need it: the slip reference is the front wheel. On the board it was the most expensive part (~€16), had no stock, forced a 50 × 50 mm ground plane and a plastic lid. A module goes wherever it sees the sky; if it fails, it is unplugged. 1 kΩ in each UART line |
| ESP32 | **WROOM-32UE** (antenna socket) instead of 32E (PCB antenna) | Same chip, same firmware. Drops the 24 mm keep-out the PCB antenna needs,. Wi-Fi is not used; if it ever is, an antenna plugs into the socket and can go outside the box |
| Expansion port | **Back as J7** (Pol, 22 Dec), empty. Removed on 21 Dec | Then nothing planned needed it: rear wheel speed comes from the motor over CAN, the 12 V measurement and the rear brake were dropped on 11 Dec |
| Wheel input | RC filter **then a Schmitt trigger** (74LVC1G17) | 11 Dec: the input read inverter noise. Explained below |
| IMU | **LSM6DSO**, in the LSM6DS3 footprint (same pinout), SPI | Same family as the perfboard module |
| 3.3 V | **TLV1117LV33 linear regulator** (22 Dec; AMS1117 before) | The AP63203 buck had 0 stock. Stable with ceramic capacitors by datasheet. With Wi-Fi off it burns 1.7 V × ~0.15 A ≈ 0.25 W, about +16 °C at the datasheet's 62.9 °C/W, nearer +36 °C on this board, which has less copper on the tab. With USB alone: 5 V − 0.35 V diode − 0.455 V = 4.2 V available, 3.3 V needed |
| microSD | Push-pull socket (Molex 104031), card straight in from the right edge, sticking out about 3 mm | A push-push socket can eject the card on a bump. The box needs a slot there |
| CAN connector | PH-4: CANH, CANL, GND, GND | Ground meets the VESC only on the CAN wire (DEC-008) |

**The three faults of 11 Dec, Pol's reading (21 Dec):** the wheel sensor worked at standstill
and failed only with the VESC running, so interference; the CAN drop was interference plus the
bad ground wire found that day; the hot ESP32 was a short on the hand-wired perfboard. The board
answers the first with the Schmitt trigger and the shielded cable, the second with protection
at the connector and a short ground path, the third by having no hand wiring. **Still to prove
on the vehicle:** none of the three has been measured as fixed.

## Why each part is there

Values come from each chip's datasheet (typical application circuit) unless the line says why
they differ.

**Power, 12 V → 5 V → 3.3 V**

| Part | Value | Job |
|---|---|---|
| J1 | solder pads | 12 V in from the battery |
| F1 | polyfuse, 1.1 A hold | If something on the board shorts, it heats up and cuts the current; it resets when it cools. The board draws about 0.3 A at 12 V, so it never trips in normal use |
| D1 | SS34 Schottky, 3 A | Wires swapped: it blocks, nothing is damaged. Costs 0.4 V |
| D2 | SMBJ16CA, surge clamp | Swallows voltage spikes on the 12 V line (charger, relays). The converter survives up to 32 V |
| C1, C2 | 10 µF, 100 nF | The converter takes current in short pulses a million times a second. These caps supply the pulses next to it so they do not travel down the 12 V wires. The big one handles the bulk, the small one the fastest part |
| U1 | AP63205, 5 V buck, 2 A | 12 V → 5 V without heat: it switches on and off instead of burning the difference |
| C3 | 100 nF, "bootstrap" | Gives U1's internal switch the extra voltage it needs to turn fully on |
| L1 | 6.8 µH | Stores energy between switching pulses and smooths the current. The datasheet's table says 4.7 µH and allows 2.2–10 µH; 6.8 µH gives less ripple |
| C4, C5 | 22 µF each | Smooth the 5 V output and keep the converter's control loop stable |
| U2, C6, C8, C9 | TLV1117LV33, 10 µF in, 2 × 22 µF out | 5 V → 3.3 V by burning the difference: simple and quiet. Its input limit is 5.5 V, so it only ever hangs from the 5 V rail |
| R1, D3 | 1 kΩ, red LED | "3.3 V is alive". About 1.3 mA: (3.3 − 2.0 V) / 1 kΩ |
| TP1–TP3 | test points | VIN, 5 V, 3.3 V for the multimeter. Ground: the 12 V GND pad |

**ESP32**

| Part | Value | Job |
|---|---|---|
| U3 | ESP32-WROOM-32UE | The processor, same chip as the perfboard |
| C10, C11 | 10 µF, 100 nF | Local supply for the module's current steps (Espressif's circuit) |
| R2, C12 | 10 kΩ, 1 µF | Hold the chip in reset for about 10 ms at power-up, until the 3.3 V has settled |
| SW1 | RESET | Pulls EN to ground: restart |
| R3, SW2 | 10 kΩ, REC button | GPIO 0 high at power-up = run the program. Held at power-up = flashing mode. Pressed while running = start / stop recording |
| R4, D4 | 1 kΩ, red LED on GPIO 2 | Status. To ground on purpose: GPIO 2 must not be high at power-up |
| Not used | GPIO 12 | Decides the flash voltage at power-up |

**USB (flashing and serial monitor)**

| Part | Value | Job |
|---|---|---|
| J8 | USB-C | Cable to the PC |
| R5, R6 | 5.1 kΩ | Tell a USB-C port "I am a device, give me 5 V". Without them a C-to-C cable gives no power |
| U4 | USBLC6-2SC6 | Absorbs static discharges on the data lines when you plug in |
| D5 | B5819W | USB 5 V can feed the board, but the board's 5 V never goes back into the PC |
| U5, C13 | CH340C, 100 nF | Turns USB into the serial port the ESP32 speaks. No crystal needed |
| Q1, Q2, R7, R8 | 2 × MMBT3904, 10 kΩ | The PC presses RESET and BOOT by itself when flashing, so no buttons. Wired crossed so a terminal that sets both lines at once does nothing |

**CAN to the VESC**

| Part | Value | Job |
|---|---|---|
| U6, C14 | SN65HVD230, 100 nF | Turns the ESP32's CAN logic signals into the two-wire bus |
| D6 | NUP2105L | Clamps spikes and static on CANH / CANL before they reach U6 |
| R9, JP1 | 120 Ω, solder jumper (open) | A CAN bus needs 120 Ω at each end. Before soldering JP1: power off, measure CANH–CANL at the VESC plug. About 60 Ω: leave it open. Clearly more: solder JP1, then `vesc` must give 0 errors |
| TP5, TP6 | test points | Oscilloscope on the bus |

**microSD**

| Part | Value | Job |
|---|---|---|
| J9 | Molex 104031 | Card socket |
| R10–R14 | 10 kΩ pull-ups | No card line may float (SD specification). CS high also keeps the card quiet while the ESP32 boots |
| C15, C16 | 10 µF, 100 nF | A card write takes about 100 mA in bursts |

**IMU and GPS**

| Part | Value | Job |
|---|---|---|
| U7 | LSM6DSO | Acceleration and rotation, on its own SPI bus |
| C17, C18 | 100 nF | One per supply pin |
| R15 | 10 kΩ on CS | Keeps the IMU unselected while the ESP32 boots |
| J3 | PH-4: 1 = 5 V, 2 = GPS TX (into the board), 3 = GPS RX, 4 = GND | Port for a plug-in GPS module. 5 V because those modules carry their own 3.3 V regulator; their serial lines are 3.3 V |
| R22, R23 | 1 kΩ in series with each serial line | If a module back-powers the ESP32 through its pins, or a wire shorts, the current stays below 3 mA |
| C23 | 10 µF | Supply at the connector, so plugging a module in does not dip the 5 V |

**Inputs**

| Part | Value | Job |
|---|---|---|
| J4 | throttle | 3.3 V supply, signal, ground |
| R16 | 10 kΩ to ground, on the pin's side of R17 | Throttle unplugged = reads 0 = no torque. It fails safe |
| R17, C19 | 1 kΩ, 100 nF | Low-pass at 1.6 kHz against motor noise; the 1 kΩ also limits current from a static spark |
| J6 | brake | Switch to ground, on **pins 3 and 4** so a wrong plug does nothing |
| R20 | 10 kΩ to 3.3 V | Brake released = high, pressed = low |
| R21, C21 | 1 kΩ, 100 nF | Smooth the switch bounce (100 µs) |
| J5 | wheel | 5 V for the sensor (the 3144 Hall needs at least 4.5 V), signal, ground, cable shield |
| R18 | 10 kΩ to 3.3 V | The sensor only pulls the line down; this resistor pulls it up to 3.3 V, so 5 V never reaches the ESP32 |
| R19, C20 | 1 kΩ, 100 nF | Removes fast spikes (time constant 0.1 ms falling, 1.1 ms rising) |
| U9, C22 | 74LVC1G17, 100 nF | The filtered edge is slow, and noise on a slow edge can cross the threshold twice: two counts for one magnet. A Schmitt trigger switches up at about 1.9 V and down at about 1.0 V, so small noise cannot flip it back |

## Pin map

| GPIO | Signal | Note |
|---|---|---|
| 35 | Throttle (analog) | As today. ADC1, so it works with the radio on |
| 34 | Wheel speed | As today, now behind the Schmitt trigger |
| 32 | Front brake | As today |
| 13 | IMU interrupt | Moved from 39: 36 and 39 glitch low while the ADC runs (ESP32 errata) |
| 25 / 27 / 26 / 14 | IMU SCK / MISO / MOSI / CS | Own SPI bus |
| 18 / 19 / 5 / 17 | SD SCK / MISO / MOSI / CS | As today |
| 22 / 21 | CAN TX / RX | To the transceiver |
| 16 / 4 | GPS port: ESP32 RX / TX | Through 1 kΩ. BE-220 default 115200 baud; set 10 Hz from the firmware |
| 2 | Status LED | |
| 0 | BOOT / REC button | Start / stop a recording, as today |
| 33 | MODE switch (analog) | ADC1. SW3 through R24–R27, R28 to ground |
| 23 / 15 | AUX digital | J7 pins 4 / 5 |
| 36 / 39 | AUX analog | J7 pins 6 / 7 |

Not used: 6–11 (flash), 1 and 3 (USB serial), 12 (boot mode). No free pin is left outside J7.

## Rules for the layout

- 2 layers, ground plane on the bottom, 54 × 81.5 mm portrait, no mounting holes.
- **Pol's layout, 21 Dec:** top edge, throttle and brake to the left, CAN to the right. Wheel on
  the left edge, bottom. 12 V pads on the bottom edge, low and apart from the rest. USB-C bottom
  right, microSD on the right edge. RESET on the right. The REC button, its LED and the BOOT pull-up sit just below the ESP32,
  next to GPIO 0 and GPIO 2 (moved 21 Dec: on the left edge their tracks crossed the IMU bus).
  Every chip named on the silkscreen next to it.
- GPS port on the right edge, under the microSD.
- IMU left of the ESP32, away from the converters. No vias and no bottom tracks
  under it, so the ground plane under it is whole.
- Converters and their inductors bottom-left, far from the throttle input.
- Grounding stays as in [DEC-008](../../08_decisions/DEC-008-grounding-and-emc.md): the VCU
  ground meets the VESC ground only through the CAN ground wire.

## What a board does not fix

Cables. The wires to the grip, the wheel sensor, the brakes and the VESC still flex and
vibrate. Each needs a crimped locking connector and a tie-down within a few centimetres of the
board, or they will break at the connector instead of at the solder joint.

## Pol's cost round (21 Dec), applied

1. **USB section kept** (USB-C, CH340C, auto-reset): flashing stays one click.
2. **Common parts:** every part checked live on the assembler's site on 21 Dec, all in stock.
   Out of stock and swapped: the 3.3 V buck (now a linear regulator), the two buttons, the
   two LEDs. 14 part types still carry the fee for less common parts; each is a chip with no
   basic equivalent (ESP32, CH340C, CAN transceiver and its clamp, USB-C and its protection,
   IMU, Schmitt trigger, microSD socket, 5 V buck, its inductor, surge clamp, polyfuse, 3.3 V regulator).
3. **Pol solders the PH connectors**: they are in the drawing but not in the assembly files.
4. **4.6 mm between connector bodies.**
5. **Hot glue, no screws.** No holes on the board (22 Dec). To drill one later, look for tracks first; a metal
   screw would touch the ground copper.

**Cost, real quote on jlcpcb.com, 21 Dec 2026 (not ordered):** 5 boards made, 2 assembled,
**$111.89 before shipping and VAT**. Shipping was $22–26 on the bare-board quote (DHL or UPS,
2–4 days); the assembled order weighs 556 g, so expect a little more. VAT 21 % at checkout.
**Expected total about €140–150**, plus the GPS module (about €12–15) and a cable from its
1.0 mm plug to PH 2.0. The first estimate (€105) was low because the ESP32 and the IMU can
only be assembled in "Standard" mode, not "Economic".

| Line | $ |
|---|---|
| 5 boards, lead-free HASL | 3.20 |
| Assembly setup | 25.75 |
| Stencil | 8.27 |
| Parts, 29 types then (31 now, a few dollars more), for 2 boards | 27.58 |
| Feeder loading, less common parts | 44.95 |
| Soldering + packaging | 2.14 |
| **Total** | **111.89** |

## Order: where it stands (22 Dec 2026)

Use the files of **23 Dec**. Files made before the evening of 22 Dec have no MODE switch. The quote saved in Pol's JLCPCB account (Projects > Quotes, file "gerbers") has the **old, wrong
files: do not order it**. Make a new one with the last 23 Dec `gerbers.zip`, `bom.csv` and `cpl.csv`. Nothing in the cart,
nothing paid. **Pol can order.** All part types were in stock on 22 Dec.

**SW3 has through-hole pins and that quote did not include it.** If JLC refuses it or charges much for
it, untick it and solder its 6 pins by hand: pin 1 is the square pad. Position 0 then faces the GPS port.

Settings that work (the defaults do not):

| Setting | Value | Why |
|---|---|---|
| Size | **54 × 81.5 mm**, typed by hand | JLC did not read it from the Gerbers. If the preview shows holes in the corners, those are the old files |
| Surface finish | **LeadFree HASL** | The default OSP blocks assembly options; HASL also takes hand soldering better |
| Via plating | Not Specified | Another option costs +$3.38 |
| PCBA type | **Standard** | Economic refuses the ESP32 and the IMU ("Standard only") |
| Assembly | Top side, **2 boards**, edge rails added by JLC | Standard needs ≥ 70 mm, the rails make it fit |
| Parts | By customer, upload `fab/bom.csv` + `fab/cpl.csv` | 29 types matched in the 21 Dec quote; now there are 31 |

Fixed on the way: the BOM listed one part under two labels in two rows (e.g. 100 nF as
"100n" and "100n 50V"), and JLC skipped the duplicates. `kfab.py` now writes one row per LCSC
number.

**Still to do before paying:**
1. Upload the new files with the settings above. Expected price: about $4 more than the 21 Dec
   quote (the new regulator pays the less-common-part fee). Not quoted yet.
2. Look at the placement preview once: every pin-1 dot on its white triangle, the diodes' stripe on
   the printed bar, the microSD opening and the USB-C facing out. The positions are already
   corrected; this only checks that the site has not corrected them a second time.
3. CH340C: keep **C84681** (54 238 in stock on 22 Dec); the site proposed C7464026 on 21 Dec.
4. Pol signs REQ-VCU-05 and REQ-VCU-06.
5. Pick shipping, read the final total with VAT, and pay. Pol does that himself.

## Firmware: written, never run on this board

`arduino/vcu_v1` and `arduino/vcu_v1_test` exist since 22 Dec. What changed from the perfboard: the `vcu` firmware is for the perfboard: it drives the MCP2515, which this board does not have.
The new one uses the ESP32's own CAN controller (GPIO 22 / 21), the IMU on SPI, and the
throttle limits measured again (same resistors as the perfboard: expect about 0.735 to 2.35 V). It does not change the board.

## Open points

1–3. GPS, connector family and IMU: closed on 20–21 Dec, see Status above.
4. IMU and GPS requirements: written 21 Dec (REQ-VCU-05, REQ-VCU-06), **waiting for Pol to sign**.
5. GPS module and where it sits on the quad: open. It needs sky view through plastic, not metal.

Closed on 11 Dec (Pol): no emergency-stop input on the board, he will fit a switch on the
traction battery line instead (its DC rating is an open safety point, outside this board); no
rear brake; no 12 V measurement. The 5 V rail is not measured but sized from datasheet peaks:
ESP32 with Wi-Fi about 0.5 A, SD about 0.1 A, GPS, IMU, CAN and wheel sensor about 0.2 A
together, so a buck converter rated 2 A or more. The 3.3 V regulator burns (5 − 3.3) V × about
0.15 A = 0.25 W on average with Wi-Fi off, 0.4 W in a 0.25 A peak (card writing). If Wi-Fi is ever switched on, that check has to be redone.

## Plan

| Step | Who |
|---|---|
| This page reviewed and the open points closed | Pol |
| Schematic, placement, tracks, design-rule check, assembly files | Done 21 Dec (Claude). Pol reviews in KiCad |
| Parts with stock checked | Done 21 Dec; recheck on the day of the order |
| Quote on JLCPCB | Done 21 Dec: $111.89 + shipping + VAT. See "Order: where it stands" |
| Order, with duties paid at checkout | Pol |
| Bring-up with `board_test`, one block at a time, then the ride | Pol |

The order has to leave before about 20 January 2027: the factories slow down around Chinese
New Year (6 February), and the quad stays in Barcelona in March.
