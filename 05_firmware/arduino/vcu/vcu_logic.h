// vcu_logic - decides the motor current request. Pure logic: no pins, no CAN and no clock of
// its own, so it can be compiled and tested on the PC without the board.
//
// Contract. From can_throttle (Pol, 2026-11-05), changed by Pol on 2026-12-10:
//   in     throttle in mV, "the VESC is answering", time in ms
//   out    request as a share of the VESC's own "Motor Current Max", 0..100000 = 0..100 %,
//          on every call (the task calls every 10 ms, REQ-VCU-01)
//   map    <= 900 mV -> 0 %, >= 2300 mV -> 100 %, linear between
//          (the grip on this board reads 735 mV at rest and 2346 mV at full)
//   limit  none here (Pol, 2026-12-10: "direct throttle, the VESC limits the current").
//          The VESC's motor and battery limits are the only ones: 120 A and 39 A in
//          03_hardware/vesc/MOTOR_1.9.xml. Change them there, never in this file.
//   brake  not an input (Pol, 2026-12-10). Only the front lever has a switch; it is recorded
//          on the SD by vcu_task and does not cut the request.
//   fault  < 600 or > 2800 mV while armed -> 0 %, latched until power-off
//   arm    0 % until the VESC answers AND the grip is at rest, both for 0.5 s.
//          At power-up and after every cut.
//   cut    VESC silent (the caller decides: no status for 100 ms) -> 0 %, back to waiting
//   The VESC's own CAN timeout (100 ms, REQ-VCU-03) covers a dead VCU or a cut cable.
//   Nothing in the VCU stops the motor if the grip sticks open inside the valid window.
#pragma once
#include <stdint.h>

static const int32_t VCU_MV_ZERO = 900;
static const int32_t VCU_MV_FULL = 2300;
static const int32_t VCU_MV_FAULT_LOW = 600;
static const int32_t VCU_MV_FAULT_HIGH = 2800;
static const int32_t VCU_REQUEST_FULL = 100000;  // 100 % of the VESC's Motor Current Max
static const uint32_t VCU_ARM_MS = 500;

enum class VcuState : uint8_t { WaitRest = 0, Armed = 1, Fault = 2 };

struct VcuInputs {
  int32_t throttle_mv;
  bool vesc_fresh;   // true = the VESC has been heard recently enough
  uint32_t now_ms;
};

struct VcuLogic {
  VcuState state = VcuState::WaitRest;
  bool resting = false;        // the arm conditions are true right now
  uint32_t rest_since_ms = 0;  // since when; only valid while resting
  uint32_t can_losses = 0;
};

// mV -> request, 0..VCU_REQUEST_FULL. Returns -1 when the reading is outside the window
// (a cut or shorted wire).
int32_t vcu_throttle_to_request(int32_t mv);

// One step of the state machine. Returns the request: always 0 unless armed.
int32_t vcu_logic_step(VcuLogic &logic, const VcuInputs &in);

const char *vcu_state_name(VcuState s);
