# vcu_v1 — the vehicle control unit on the manufactured board

Same job as [`vcu`](../vcu/README.md), which stays unchanged for the perfboard: direct throttle to
the VESC every 10 ms and everything recorded on the microSD. Board and pins:
[vcu-v1-pcb.md](../../vcu-design/vcu-v1-pcb.md). Bring-up order:
[vcu-v1-bringup.md](../../vcu-design/vcu-v1-bringup.md).

**Status, 2026-12-22: it compiles. Nothing has run on the board, which has not been ordered.**

## What changes from `vcu`

| Module | Change |
|---|---|
| `can_bus` | The ESP32's own CAN controller instead of the MCP2515. Restarts itself on any loss of CAN, without giving up. Same interface |
| `imu_rx` | New. LSM6DSO on SPI, 416 Hz setting, ±8 g, ±500 °/s, raw counts |
| `dtc` | New. Trouble codes: CAN, THROTTLE, IMU, WHEEL_LOST, WHEEL_NOISE, LOG_LOST |
| `calibration.h` | New. Three throttle numbers, 0 until measured. While 0 it records and never asks for torque |
| `vcu_logic` | Limits come from the calibration: 0 % at rest + 100 mV, 100 % at full − 100 mV |
| `mode_switch` | New (22 Dec, evening). MODE switch position, 0 to 9, after 300 ms steady. **Only recorded: no launch mode exists yet** |
| `sd_log` | New lines `#imu`, `#istat`, `#dtc`; magnets, codes and MODE position added to `#vcu` |

**When something fails** (Pol, 2026-12-22): if it is not essential to drive, the recording goes on
and the code is shown. The LED blinks evenly while recording. CAN or throttle: torque to 0 %. The
SD itself: the recording stops, torque goes on. A cut brake wire cannot be detected: it reads
"released".

## Tested

| Date | Test | Result |
|---|---|---|
| 2026-12-22 | `arduino-cli compile`, all warnings on | Compiles, no warnings from this code, 28 % of flash |
| 2026-12-22 | `test/test_logic.cpp` on the PC: throttle map, arming, CAN loss with the grip open, broken wire, trouble codes | 2426 checks, 0 failed. No C++ compiler was available, so `vcu_logic` and `dtc` were translated to C by a script and run with MATLAB's lcc64 |
| 2026-12-22 | `mode_switch` part of `test/test_logic.cpp`, translated to C the same way | 641 checks, 0 failed |

## Not done

- Launch modes: they need a requirement with a number first (REQ-VCU-07).
- Everything on hardware.
- GPS (REQ-VCU-06): no module chosen yet.
- 416 IMU lines a second more than double the log's line rate. Whether the card keeps up is step 17
  of the bring-up; LOG_LOST shows if it does not.
