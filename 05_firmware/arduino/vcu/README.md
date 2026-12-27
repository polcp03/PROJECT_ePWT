# vcu — throttle to the VESC and everything on the microSD

The first firmware of the vehicle control unit: `can_throttle` and `can_logger` in one. The
ESP32 reads the grip, asks the VESC for motor current over CAN every 10 ms, and records every
CAN frame, every wheel magnet and its own readings and requests on the microSD. Runs on the
soldered board, rev J ([as built](../../vcu-design/vcu-pinout.md)).

`can_logger` and `can_throttle` are kept as they were: known-good fallbacks.

## What it does (contract in [`vcu_logic.h`](vcu_logic.h))

- **Direct throttle** (Pol, 2026-12-10): 900 mV → 0 %, 2300 mV → 100 % of the VESC's own
  "Motor Current Max". The VCU holds no current limit; the VESC's limits are the only ones
  (120 A motor, 39 A battery in `03_hardware/vesc/MOTOR_1.9.xml`).
- **The front brake is recorded, not used** (Pol, 2026-12-10). It cuts nothing.
- **Arms** only when the VESC answers and the grip is at rest for 0.5 s.
- **Cuts** when the VESC goes silent for 100 ms, or the grip reads outside 600–2800 mV
  (latched until power-off). A dead VCU or a cut CAN cable is covered by the VESC's own
  100 ms timeout (REQ-VCU-03).
- **Open:** nothing in the VCU stops the motor if the grip sticks open inside the valid
  window. The emergency stop is still undecided (task `dec-estop`).

## Recording without a PC

Press **BOOT** on the ESP32 to start a recording, press again to stop. Each recording is a
new `log_NNN.csv`. The blue LED: short blink every 2 s = idle, steady = recording, fast
blink = error (no card, or a write failed). Stop with BOOT before cutting power.

Serial, 921600: `start`, `stop`, `ls`, `cat log_002.csv`. One status line five times a second;
every counter after `drops` must stay at 0.

## Modules

| File | One job |
|---|---|
| `can_bus` | Owns the MCP2515 (own task, core 0). Reads every frame into a RAM queue, keeps the newest frame of watched ids, sends the newest request. A request is read back from the chip before it is sent, and one older than 50 ms is never sent |
| `vcu_logic` | Throttle map and the arm / cut state machine. Pure logic, no hardware |
| `vcu_task` | The 10 ms loop (own task, core 1, above the main loop): grip in, `vcu_logic`, request out. Reads the brake to record it |
| `vesc_can` | The VESC's messages: bytes to numbers and back |
| `wheel_rx`, `sd_log`, `control` | As in `can_logger`; `sd_log` has two new line types, `#vcu` and `#vstat` |
| `vcu.ino` | Recording state machine and the serial line |

The request has its own task because an SD write can block for 100 ms or more, and the VESC
cuts the motor after 100 ms of silence.

## Results

| Date | Test | Result |
|---|---|---|
| 2026-12-10 | `log_002.csv`, wheels in the air, 250 s. This run still had a 30 A cap and the brake cut | 71 535 frames (285.8 /s), the six VESC messages within one frame of each other, 12 514 VCU lines exactly 20.0 ms apart, 26 374 requests sent. Every error counter 0: queue drops, overflows, SPI, RX / TX error, aborts, read-back failures, late cycles, CAN losses. Peaks: 28.6 A motor, 23.0 A battery, 15 481 erpm. Motor temperature 21.4–22.1 °C from the NTC. The file read back from the card with 0 unreadable lines |

| 2026-12-11 | First run on the ground, converter power, no PC (`log_004`–`log_007`) | Direct throttle: 95.0 A motor, 37.3 A battery, delivered current follows the request. CAN lost at 53 s and never recovered (the firmware does not restart the chip). Wheel input: noise only. Cause found later in the wiring, see the as-built notes |

## Not done

- Direct throttle (the relative-current message) has not been run with the motor yet.
- No test with load: everything so far is wheels in the air. Throttle dipped to 709 mV at
  28 A (rest is 733 mV, the fault limit is 600 mV): watch it at higher current.
- The VESC timeout test (`silence`) is in `can_throttle` only.
- `vcu_logic` has no test on the PC yet. No code review.
- Wheel sensor not connected.
