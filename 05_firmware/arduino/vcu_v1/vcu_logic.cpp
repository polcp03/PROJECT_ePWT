#include "vcu_logic.h"

VcuLimits vcu_limits(int32_t rest_mv, int32_t full_mv, int32_t fault_high_mv) {
  VcuLimits l;
  l.zero_mv = rest_mv + VCU_MARGIN_MV;
  l.full_mv = full_mv - VCU_MARGIN_MV;
  l.fault_low_mv = rest_mv - VCU_FAULT_MARGIN_MV;
  l.fault_high_mv = fault_high_mv;
  // An unplugged grip reads near 0, so the low limit has to stay clear of 0. The high limit has
  // to sit above full grip with a margin, or a hard pull would trip the fault.
  l.valid = rest_mv > 0 && full_mv > 0 && fault_high_mv > 0 &&
            l.fault_low_mv >= 200 && l.full_mv - l.zero_mv >= 500 &&
            l.fault_high_mv >= full_mv + VCU_MARGIN_MV;
  return l;
}

int32_t vcu_throttle_to_request(const VcuLimits &lim, int32_t mv) {
  if (!lim.valid || mv < lim.fault_low_mv || mv > lim.fault_high_mv) {
    return -1;
  }
  if (mv <= lim.zero_mv) {
    return 0;
  }
  if (mv >= lim.full_mv) {
    return VCU_REQUEST_FULL;
  }
  // int64: the product fits in 32 bits today, but a finer scale would not.
  return (int32_t)((int64_t)(mv - lim.zero_mv) * VCU_REQUEST_FULL / (lim.full_mv - lim.zero_mv));
}

int32_t vcu_logic_step(VcuLogic &logic, const VcuLimits &lim, const VcuInputs &in) {
  if (!lim.valid) {
    logic.state = VcuState::NotCalibrated;
    return 0;
  }
  int32_t request = vcu_throttle_to_request(lim, in.throttle_mv);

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

    case VcuState::Fault:          // stays until power-off: a fault is looked at, not ignored
    case VcuState::NotCalibrated:  // the limits cannot become valid while running
      return 0;
  }
  return 0;
}

const char *vcu_state_name(VcuState s) {
  switch (s) {
    case VcuState::WaitRest:      return "WAIT_REST";
    case VcuState::Armed:         return "ARMED";
    case VcuState::Fault:         return "FAULT";
    case VcuState::NotCalibrated: return "NOT_CAL";
  }
  return "?";
}
