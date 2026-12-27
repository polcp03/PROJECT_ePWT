// vcu_logic - decides the motor current request. Pure logic: no pins, no CAN and no clock of
// its own, so it is compiled and tested on the PC (test/test_logic.cpp).
//
// Contract. From `vcu` (Pol, 2026-12-10), limits changed for the new board (2026-12-22):
//   in     throttle in mV, "the VESC is answering", time in ms
//   out    request as a share of the VESC's own "Motor Current Max", 0..100000 = 0..100 %,
//          on every call (the task calls every 10 ms, REQ-VCU-01)
//   map    linear, with a margin inside both ends because the signal carries noise (Pol):
//          0 % up to rest + 100 mV, 100 % from full - 100 mV.
//          Without the lower margin the quad creeps, or never arms; without the upper one it
//          may never reach 100 %.
//   limit  none here: the VESC's motor and battery limits are the only ones
//   brake  not an input; recorded only
//   fault  below rest - 200 mV, or above the measured high limit, while armed -> 0 %, latched
//          until power-off
//   arm    0 % until the VESC answers AND the grip is at rest, both for 0.5 s.
//          At power-up and after every cut.
//   cut    VESC silent (no status for 100 ms) -> 0 %, back to waiting
//   not calibrated -> 0 % always, never arms
//   The VESC's own CAN timeout covers a dead VCU or a cut cable (REQ-VCU-03).
//   Nothing in the VCU stops the motor if the grip sticks open inside the valid window.
#pragma once
#include <stdint.h>

static const int32_t VCU_MARGIN_MV = 100;        // dead zone at each end of the grip
static const int32_t VCU_FAULT_MARGIN_MV = 200;  // how far below rest counts as a broken wire
static const int32_t VCU_REQUEST_FULL = 100000;  // 100 % of the VESC's Motor Current Max
static const uint32_t VCU_ARM_MS = 500;

struct VcuLimits {
  bool valid;  // false = not measured, or the numbers contradict each other
  int32_t zero_mv, full_mv, fault_low_mv, fault_high_mv;
};

// The four limits from the three measured numbers.
VcuLimits vcu_limits(int32_t rest_mv, int32_t full_mv, int32_t fault_high_mv);

enum class VcuState : uint8_t { WaitRest = 0, Armed = 1, Fault = 2, NotCalibrated = 3 };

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
// (a cut or shorted wire) or there is no valid window.
int32_t vcu_throttle_to_request(const VcuLimits &lim, int32_t mv);

// One step of the state machine. Returns the request: always 0 unless armed.
int32_t vcu_logic_step(VcuLogic &logic, const VcuLimits &lim, const VcuInputs &in);

const char *vcu_state_name(VcuState s);
