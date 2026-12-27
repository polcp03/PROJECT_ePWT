# VCU v1: bring-up order

One block at a time, in this order. **A FAIL stops the list**: fix it before the next row.
Sketches: [`vcu_v1_test`](../arduino/vcu_v1_test/vcu_v1_test.ino) (steps 1–11), then
[`vcu_v1`](../arduino/vcu_v1/README.md). Nothing here has been run on the board yet.

**At hand:** multimeter, USB-C cable, FAT32 card, a 120 Ω resistor, laptop on battery.
**Motor disconnected until step 13.**

| # | Step | How | Pass |
|---|---|---|---|
| 0 | Look, no power | Multimeter on ohms: TP1, TP2 and TP3 to the 12 V GND pad. U3, U1 and J8 look straight, no solder bridges | No short |
| 1 | Supply from USB | Plug USB. Nothing hot after 1 min. `rails` | TP3 3.20–3.40 V, red LED D3 on |
| 2 | Supply from 12 V | USB out, 12 V on J1. With an oscilloscope if there is one: ripple on TP2 in tens of mV. Then USB as well | TP2 4.75–5.25 V, TP3 3.20–3.40 V, nothing hot after 5 min |
| 3 | LED and button | `led` | 3 presses counted |
| 4 | microSD | `sd` | 0 wrong bytes, ≥ 100 kB/s, slowest write ≤ 1 s |
| 5 | CAN alone | `can`, with 120 Ω between CANH and CANL | 100 of 100, twice |
| 6 | IMU | `imu`, board flat and still | ≥ 200 samples/s, 1.00 ± 0.03 g |
| 7 | Throttle | `throttle` | Rest 640–840 mV, full 2180–2460 mV, unplugged under the fault limit |
| 8 | **Throttle ground wire open** | `groundwire`, only that wire open | Write both readings down, no pass or fail. On the perfboard: 2.67 V at the plug (about 2.43 V at the pin), read as full throttle. Known risk, accepted by Pol on 23 Dec, see [vcu-v1-pcb.md](vcu-v1-pcb.md) |
| 9 | Brake | `brake` | 5 presses counted |
| 10 | Wheel | `wheel` | 10 magnets in one turn, 0 while still |
| 10b | MODE switch | `mode`, all ten positions | Each within 35 mV of its value |
| 11 | VESC | Power off: measure CANH–CANL at the VESC plug, about 60 Ω, leave JP1 open; clearly more, solder JP1 (the quad once read 88 Ω with a 120 Ω fitted, so the VESC end does not look properly terminated). Then `vesc` | 800–900 frames in 3 s, 0 errors |
| 12 | Calibrate | Copy the two numbers of step 7 and the limit step 8 prints (full grip + 300 mV if the known risk stands) into `vcu_v1/calibration.h`, flash `vcu_v1` | It says WAIT_REST, then ARMED with the grip released |

**Supply rules.** A 2–3 A fuse in the 12 V wire, at the battery: F1 protects the board, not the cable. Always 12 V first and
USB after: joining 12 V with USB already in can push the 5 V rail near its limit.

## With the motor, wheels in the air

| # | Step | Pass |
|---|---|---|
| 13 | Open the grip slowly | Smooth, 0 % at rest, 100 % at full |
| 14 | Pull the CAN plug and put it back, 10 times | 10 of 10: 0 % at once, frames back within 1 s, no torque until the grip has been released |
| 15 | Touch CANH to CANL for a second, 10 times | Same. This is the one that causes a real bus-off |
| 16 | Take the SD out while recording | Recording stops, LED blinks fast, torque goes on. Card back in, REC: records again |
| 17 | Record for 30 min | Drops, overflows and late at 0; the file opens on the PC |

The front wheel stands still in the air, so the code WHEEL_LOST is expected in steps 13 to 17.

## On the ground

18. One short ride. The front wheel must count with the motor pulling: on 11 Dec it read only noise.
19. **REQ-VCU-04:** 10 rides in a row, each with a complete log. One failure restarts the count.
