#include "vcu_logic.h"

int32_t vcu_throttle_to_request(int32_t mv) {
  if (mv < VCU_MV_FAULT_LOW || mv > VCU_MV_FAULT_HIGH) {
    return -1;
  }
  if (mv <= VCU_MV_ZERO) {
    return 0;
  }
  if (mv >= VCU_MV_FULL) {
    return VCU_REQUEST_FULL;
  }
  // int64: (mv - zero) * full is 1400 * 100000 = 140 000 000, which fits in 32 bits today,
  // but a wider window or a finer scale would not.
  return (int32_t)((int64_t)(mv - VCU_MV_ZERO) * VCU_REQUEST_FULL / (VCU_MV_FULL - VCU_MV_ZERO));
}

int32_t vcu_logic_step(VcuLogic &logic, const VcuInputs &in) {
  int32_t request = vcu_throttle_to_request(in.throttle_mv);

  switch (logic.state) {
    case VcuState::WaitRest:
      if (request == 0 && in.vesc_fresh) {
        if (!logic.resting) {
          logic.resting = true;
          logic.rest_since_ms = in.now_ms;
        }
        // Unsigned subtraction: correct when the millisecond counter wraps.
        if (in.now_ms - logic.rest_since_ms >= VCU_ARM_MS) {
          logic.state = VcuState::Armed;
        }
      } else {
        logic.resting = false;
      }
      return 0;

    case VcuState::Armed:
      if (request < 0) {
        logic.state = VcuState::Fault;
        return 0;
      }
      if (!in.vesc_fresh) {
        logic.state = VcuState::WaitRest;
        logic.resting = false;
        logic.can_losses++;
        return 0;
      }
      return request;

    case VcuState::Fault:  // stays here until power-off: a fault is looked at, not ignored
      return 0;
  }
  return 0;
}

const char *vcu_state_name(VcuState s) {
  switch (s) {
    case VcuState::WaitRest: return "WAIT_REST";
    case VcuState::Armed:    return "ARMED";
    case VcuState::Fault:    return "FAULT";
  }
  return "?";
}
