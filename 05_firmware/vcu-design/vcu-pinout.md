# VCU pinout: NodeMCU ESP-32S (ESP32, 38 pins)

**2026-11-01.** The vehicle control unit is the CAN logger board grown up: the same ESP32
records and, later, sends the torque request. Architecture and the reasons behind it:
[DEC-005](../../08_decisions/DEC-005-vcu-architecture.md). **Rev C, 2026-11-06:** grounding, IMU on the board
and the wheel filter, [DEC-008](../../08_decisions/DEC-008-grounding-and-emc.md). Current logger wiring:
[can_logger/README](../arduino/can_logger/README.md).

| Sheet | What it shows |
|---|---|
| [1 · Vehicle architecture](vehicle-architecture.svg) | Power path, mechanics, sensors, the two ground domains, CAN as the only link between them |
| [2 · VCU schematic](vcu-schematic.svg) | Every wire of the VCU, with reference designators (U, R, C, J, SW) used in the table below |
| [3 · Perfboard layout](perfboard-layout.html) | The same VCU hole by hole on the 7×9 cm board, interactive: where each part, wire and terminal goes, build order and parts list |

![Sheet 1](vehicle-architecture.svg)

![Sheet 2](vcu-schematic.svg)

Regenerate both: `python draw_sheets.py <out>` then `python build_sheets.py <out> <page.html> .`.
Sheet 3 is generated too (see rev G below), published in the **same artifact** as
`perfboard.html` (copy `perfboard-layout.html` next to the page and pass it in `files`). One artifact for all VCU
drawings: the old separate "Placa perforada" artifact was deleted on 2026-11-05.

**Rev G, 2026-11-26: the board redrawn around what is already soldered** (ESP32, SD module,
IMU), measured from a photo. The electrical design and every GPIO are the same as rev F. Rev E
and rev F, drawn the same day, were never built as drawn: rev E assumed the CAN module's
header the wrong way round (the real one runs INT, SCK, SI, SO, CS, GND, VCC, so the CAN pins
moved, table below), and rev F assumed the ESP32 rows 10 holes apart. Positions use the
board's printed grid: letters A to X, numbers 030 at the top to 001.

- **ESP32:** pin rows 9 holes apart (22.86 mm), soldered straight into the board in columns
  L and U, rows 019 to 001.
- **SD module:** header in column W, one empty column away from the ESP32, so its five
  signals are joined by short wires or 3-pad links, not single solder blobs. Already soldered.
- **IMU:** column W, rows 028 to 022. Already soldered.
- **CAN module:** header in column J, chip side down, INT at the top. SCK, SI and CS reach
  GPIO 25, 26 and 14 by 3-pad links across column K; SO goes through R1 / R2 to GPIO 27.
  Not soldered yet. CAN H/L from the VESC go to the module's own screw terminal, CAN ground
  to J4. No cable header, no J5.

One brake only (front). Passives keep their values; C2 sits right at the GPIO 35 pin. Six
wire crossings (rev F had 7, rev E 13, rev D 33). Wires are cut breadboard jumper wires
(stranded, tinned tips); bare links are cut resistor legs. Sheet 3 is generated:
`route_perfboard.py` → `revg.json` → `build_perfboard.py`. Sheet 2 shows what connects to
what, with the ESP32 pins grouped by function; where each pin physically is, is sheet 3.
**ESP32, confirmed from the photo, 2026-11-26:** NodeMCU "ESP-32S", 38 pins, underside labels
in the standard DevKitC order. The ESP-32S is a WROOM-type module with no PSRAM, so GPIO 16
and 17 are free.
**Firmware:** the sketches still use the rev C pins (`can_throttle.ino` line 27: SCK 14,
MISO 27, MOSI 13, CS 26). For rev G (same pins as rev F) they become SCK 25, MOSI 26, MISO 27, CS 14 (MISO does
not move), and the SD moves to MOSI 5, CS 17.

**Motor NTC** (bought 2026-11-01): 10 kΩ on the **VESC** Hall plug, pins TEMP and GND (check
the pin on the board), beta set in VESC Tool. It never touches the VCU.

## As built: rev J on the perfboard, bring-up status (29 Nov 2026)

This section is the truth for the soldered board. Where the table below disagrees, this wins;
the table and the drawings have not been updated yet.

**Pins as soldered**

| Function | GPIO | Note |
|---|---|---|
| CAN SCK / SI / SO / CS | 25 / 26 / 33 / 14 | SO through R1 1 kΩ and R2 = two 1 kΩ in series. **INT not connected** (it was soldered to GPIO 33 by mistake and put 4.5 V on it; removed) |
| SD SCK / MISO / MOSI / CS | 18 / 19 / 5 / 17 | Card: 64 GB, formatted FAT32 from the ESP32 |
| IMU SDA / SCL | 21 / **23** | SCL moved from 22 during fault-finding. GPIO 22 is left unused |
| Throttle | 35 | R4 1 kΩ, **R5 10 kΩ** (not 100 kΩ), C2 100 nF. Rest 735 mV, full 2346 mV, unplugged 142 mV |
| Brake | 32 | Internal pull-up. Reads pressed / released correctly |
| Wheel speed | 34 | R3 10 kΩ pull-up fitted. Sensor not connected yet |

**Tested with `arduino/board_test` on USB power**

| Part | Result |
|---|---|
| CAN (MCP2515, loopback) | PASS, 100 of 100 frames |
| IMU (second module) | PASS, 617 readings in 5 min, none lost, address 0x6B |
| Throttle, brake | PASS |
| SD | **FAIL since the IMU was replaced.** It passed before (write and read back) |
| CAN against the VESC, wheel speed | not tested |

**Update, 10 Dec 2026**

- **SD fixed.** Cause: the SD module's 3V3 pin (W8) had no copper path to the 3V3 rail. Pol
  measured 2.5 V at W8 and about 15 kΩ from L19 to W8; the module was being fed through its
  data lines. Fix: one new wire, L19 to W8. `board_test` then reports SD PASS (59 652 MB card,
  write and read back). Passed once at boot; the five-minute recording is still to do.
- **IMU does not answer** (it passed on 29 Nov). SDA and SCL both read 0 with pull-up and with
  pull-down. Not investigated: the IMU is out of scope until a ride is recorded.
- CAN loopback still passes. Throttle unplugged (142 mV), brake and wheel inputs alive.
- `arduino/can_logger` did not compile on the PC: the `mcp_can` library was no longer
  installed (the Arduino libraries folder is gone). Reinstalled, **`mcp_can` 1.5.1**.
- **`can_logger` flashed on this board and recording against the VESC**, wheels in the air,
  motor stopped, on USB power: `log_001.csv`, 315 s, about 89 900 frames (about 285 per second),
  3.8 MB, 0 queue drops, 0 overflows, 0 RX / TX / SPI errors, no resets. This is the first CAN
  test against the VESC on the perfboard, and the five-minute SD check.
- **Throttle by CAN on this board, wheels in the air** (`can_throttle`, pins moved to rev J,
  front-brake cut added): 45 300 frames, 0 failures, 0 CAN losses, error counters 0, up to
  8.8 A asked and 15 459 erpm. Brake pressed twice at speed: 0 A on the next status line, no
  re-arm until the grip was at rest. Throttle noise with the motor spinning: about 15 mV
  peak to peak. Log and detail: `06_data/README.md`, campaign `2026-12-10_vcu_throttle_bench`.
- **Throttle and SD recording in one firmware** (`arduino/vcu`): `log_002.csv`, 250 s, wheels
  in the air, up to 28.6 A motor and 23.0 A battery, every error counter 0, read back from the
  card with 0 unreadable lines. Motor temperature from the NTC arrives over CAN (21.6 °C).
  Results and what is not done: [`arduino/vcu/README.md`](../arduino/vcu/README.md).
- Pol's decisions, 10 Dec: direct throttle (the VESC's limits are the only ones), and the
  front brake is recorded but cuts nothing. The firmware on the board now is `vcu` with both.
- The 3 s USB drop before the first throttle test was Pol unplugging it.
- Not done: direct throttle with the motor, the VESC timeout test on this board, the wheel
  sensor, any test with load, a ride.

**Update, 11 Dec 2026 (work stopped here).** First run on the ground, board on the 12 V → 5 V
converter, no PC. Data and findings: `06_data/README.md`, `2026-12-11_straight_test`.

- Direct throttle works under load: 95.0 A motor, 37.3 A battery, request and delivered
  current within a few amps (`log_005`).
- **CAN lost on converter power.** At 53 s of the ride, and 2.7 s after power-on in a later
  standstill test (`log_007`). Found afterwards: a bad ground wire left the CAN module with
  1.5 V. Repaired; **not re-tested**.
- **Wheel sensor not working.** Reads inverter noise while the motor pulls, nothing while
  coasting, nothing when turned by hand on converter power.
- **Open fault, last thing seen:** after the ground repair, on converter power the ESP32 shows
  the red LED only, does not start and gets very hot. On USB it runs normally (armed, VESC
  answering, 0 errors). Not diagnosed. Do not power it from the converter until the converter
  output and the voltage at the ESP32's 5 V pin have been measured.
- Firmware changes proposed and not made: restart the MCP2515 when it leaves normal mode,
  retry a failed card write, shut the wheel input off when it floods.

**Open faults**

1. **SD does not start.** *(Fixed on 10 Dec 2026, see the update above.)* The card answers the first command (CMD0 → 01) and nothing after.
   Pol measured about 1.5 V at the SD module on USB power and the right voltage on the external
   supply. Not explained: the 3V3 rail itself is fine (no ESP32 resets, IMU stable). Next step,
   on USB only, black probe on A26: L1 (5 V), L19 (3V3), W8 (SD 3V3), W13 (SD ground).
2. **Windows reports a faulty USB device when the external 5 V and USB are both connected.**
   Until understood, one supply at a time. Unknown: where the external 5 V comes from.
3. **IMU SDO is floating**, so the address can flip between 0x6A and 0x6B. Wire SDO to ground
   before fitting the board on the quad.

**What broke and why**

- The first IMU on this board died: its SCL pin leaked to ground once warm (worked about 90 s
  from cold, then SCL sat at 1 V). Most likely cause: the J-terminal ground screw was not making
  contact, so the whole board floated at 5 V with power on.
- Lesson for the next board: modules in sockets, never soldered in, and tinned wire ends or
  ferrules in the screw terminals.

**Firmware:** `arduino/can_logger` already has the CAN and SD pins above and compiles; it has
not been flashed on this board. It has no IMU, brake or throttle module yet.

## Every pin

| GPIO | Signal | Type | Device | Electrical condition | Status |
|---|---|---|---|---|---|
| 5V (VIN) | 5.3 V rail | power | DC-DC from the 12 V battery, in at J1 | C6 220 µF at the input. Also feeds the MCP2515 and the wheel Hall. Never from the 13S pack | wired |
| GND | common ground | power | — | Joins the VESC ground **only** through the CAN ground wire (J4) | wired |
| 3V3 | 3.3 V out | power | ESP32 regulator | Pull-ups, the IMU, the SD module and the throttle grip. **Never** pull an input up to 5 V | wired |
| 34 | wheel speed | digital in, interrupt on falling edge | 3144 Hall, front wheel | Open collector: external 10 kΩ to 3V3 (GPIO 34 has no internal pull-up). Add 1 nF → GND at the pin (C9, DEC-008). Shielded cable, shield to GND at the VCU only | wired (C9 and shield planned) |
| 35 | throttle | **analog** in, ADC1 ch 7, 11 dB | Hall grip **on 3V3** | No divider. RC: 1 kΩ series + 100 nF → GND (1.6 kHz). 100 kΩ pull-down | bench (breadboard, no RC yet) |
| 32 | brake, front | digital in, active low | SW1 on/off switch, wire in at J4 | Switch to GND. R7 10 kΩ to 3V3 + C4 100 nF → GND; debounce 10–20 ms in code | planned |
| 33 | — | — | — | Reserved for a rear brake: the rear switch is faulty (baseline, 2026-11-02) | free |
| 21 | IMU SDA | I2C, 100 kHz | GY-LSM6DS3 (U4), 7 pins, **soldered on the VCU board** by its own header, column W, rows 028 to 022 (no socket, no cable) | Header: VIN, 3V3, GND, SCL, SDA, CS, SA0. VIN and 3V3 both to 3V3; CS and SA0 not connected. Address 0x6A or 0x6B: scan the bus. Module's own pull-ups and decoupling if it has them; otherwise R8 / R9 4.7 kΩ to 3V3 and C5 100 nF | soldered, not tested |
| 22 | IMU SCL | I2C, 100 kHz | GY-LSM6DS3, soldered on the VCU board | Same | soldered, not tested |
| 25 / 26 / 27 / 14 | CAN SCK / SI / SO / CS | SPI (HSPI), 4 MHz | MCP2515 + TJA1050 (U2), 5 V, header in column J, chip side down, INT at the top: INT, SCK, SI, SO, CS, GND, VCC. Not soldered yet | SCK, SI and CS: 3-pad links across column K to the ESP32 pins. SO swings 0–5 V: by wire through the R1 1 kΩ / R2 2 kΩ divider into GPIO 27. INT not connected. Own decoupling (no C8). Rev C: SCK 14, SI 13, SO 27, CS 26 | wired (rev C pins) |
| 18 / 19 / 5 / 17 | SD SCK / MISO / MOSI / CS | SPI (VSPI) | microSD module (U3), **3.3 V, on +3V3**. Header in column W, from its silkscreen: GND, MISO, CLK, MOSI, CS, 3V3. Already soldered | One empty column from the ESP32: short wires or 3-pad links. GPIO 5 is a boot strap pin; fine as MOSI because the card's input does not pull it low. GPIO 17 is free: no PSRAM on the ESP-32S (confirmed from the photo, 2026-11-26). Own decoupling (no C7). Rev C: MOSI 23, CS 5 | wired (rev C pins), card dead |
| 0 | BOOT button | digital in | on the board | Start / stop a recording | wired |
| 2 | LED | digital out | on the board | Idle / recording / error | wired |

**Free:** 36 and 39 (input only, ADC1: the next analog signals, e.g. the 12 V battery
voltage through a divider) · 4, 13, 16, 23, 33 (general digital I/O; 33 is kept for a rear
brake).
**Never:** 6–11 (internal flash) · 1 and 3 (USB serial) · 12 (strap: a pull-up there stops
the boot) · any ADC2 pin (0, 2, 4, 12–15, 25–27) for analog: ADC2 reads nothing with Wi-Fi
on.

## Why each new pin is where it is

**Throttle on GPIO 35 (changed 2026-11-05).** It has to be ADC1, because ADC2 is shared with
the Wi-Fi radio. The grip is now **powered from 3V3, not 5 V**, so its output stays below what
the ESP32 tolerates and **no divider is needed**. Measured: 0.80 V at rest, 2.60 V at full,
linear. The rest point does not scale with the supply, only the top does.

- **R4 1 kΩ in series + C2 100 nF to GND, at the pin:** RC filter, cut-off
  1 / (2π · 1 kΩ · 100 nF) ≈ 1.6 kHz. It cuts the inverter's 30 kHz PWM ~19× before the ADC.
  A software average alone cannot do that: slow sampling aliases 30 kHz into a fake slow
  signal (error #18). 0.1 ms of delay, nothing against the 20 ms budget of REQ-VCU-01.
- **R5 100 kΩ pull-down:** a cut signal wire reads 0 V instead of floating. High enough not to
  load the grip. **Check when fitting it:** rest and full readings move less than 10 mV.

| Fault | At the pin | What the code does |
|---|---|---|
| Signal wire cut | 0 V (R5) | below 600 mV → zero torque, latched |
| Rest | 0.80 V | zero demand (≤ 900 mV) |
| Full | 2.60 V | full demand (≥ 2550 mV) |
| Grip GND cut, or signal shorted to 3V3 | ~3.1–3.3 V (expected, not tested) | above 2800 mV → zero torque, latched. Below the 3.6 V absolute maximum |

Window and map from the [can_throttle](../arduino/can_throttle/README.md) contract. The
2.60 V full point is just above the ADC's ~2.45 V linear range at 11 dB; it is calibrated,
so it reads right, but the top 5 % is where the ADC is least accurate.

**One brake, the front one, on GPIO 32 (rev E).** The rear switch is faulty (baseline,
2026-11-02), so only the front lever is wired; GPIO 33 stays free for a rear switch later.
Digital input with the internal pull-up as backup. The internal one (~45 kΩ) is too weak for
a long wire running next to the VESC, so R7 10 kΩ to 3V3 sets the level and C4 100 nF
filters spikes.

**IMU on GPIO 21 / 22, on the board.** The ESP32's default I2C pins: no remapping in code.
The module is a GY-LSM6DS3 with 7 pins (VIN, 3V3, GND, SCL, SDA, CS, SA0), soldered by its own
header in column W, rows 028 to 022, no socket; it is already soldered. VIN and 3V3 are both tied to the ESP32's
3V3; CS and SA0 stay unconnected, so the address is 0x6A or 0x6B, whichever the module's own
pull on SA0 sets: scan the bus to read it.
Until 2026-11-06 the IMU sat on the chassis at the end of a shielded cable. I2C is
open-drain and single-ended, and a cable next to the VESC is an antenna, so it moved onto
the board (DEC-008); the shielded cable now carries the wheel Hall. The VCU box must be
bolted rigidly near the middle of the quad, X forward and Z up. Firmware: bus-lockup
recovery (up to 9 SCL pulses) and an I2C error counter in the log.

## Before connecting anything new

1. **Throttle:** done 2026-11-05 (0.80 / 2.60 V on 3V3). It stays unplugged from the VESC
   ADC connector: tied to both, there are two ground paths.
2. **Front brake:** with the multimeter on continuity, check that the switch is a dry contact
   (no voltage from the original 36 V system) and whether it is normally open or closed.
   Normally open is assumed above. Then a cut wire reads "not braking" and the
   brake + throttle check is lost without any sign; a normally closed switch would fail safe.
3. **VESC:** CAN timeout set to 100 ms and tested with the wheel in the air, 2026-11-05:
   105–121 ms over 5 runs (REQ-VCU-03 verified).
4. **5 V budget:** the DC-DC's rating is not recorded. Check it covers the ESP32 with
   Wi-Fi (~250 mA peaks) plus the modules before adding loads.

**Throttle, measured 2026-11-05** (multimeter, then ESP32 `analogReadMilliVolts`, sketch
`arduino/throttle_cal/`): at 5.3 V supply 0.8 V rest → 4.5 V full, linear. At 3.3 V supply
0.80 V rest (ESP32: 804 mV) → 2.60 V full: the rest point does not scale with the supply,
only the top does, so calibrate with the supply it will run on. Bench noise of the 32-sample
average, at rest, inverter off: ~7 mV p-p (0.4 % of the 1796 mV span). With the motor spinning
at 5 A (no RC yet): spikes up to +80 mV (4.5 % of throttle). The 10 k / 10 k divider tried
first on 5 V gave impossible readings (2.7 V at rest), cause not found; dropped, because 3V3
needs no divider.

Unknowns: the brake switch contact type, the DC-DC
current rating, whether the IMU module carries its own pull-ups, the IMU's I2C address
(0x6A or 0x6B).
