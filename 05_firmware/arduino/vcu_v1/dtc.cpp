#include "dtc.h"

uint8_t dtc_step(DtcMonitor &m, const DtcInputs &in) {
  uint8_t codes = 0;
  if (!in.vesc_fresh) codes |= DTC_CAN;
  if (in.throttle_bad) codes |= DTC_THROTTLE;
  if (in.now_us - in.imu_last_us > DTC_IMU_US) codes |= DTC_IMU;

  // A wheel that stands still gives no pulses either, so "lost" needs the motor to be turning.
  bool moving = in.vesc_fresh && (in.erpm > DTC_MOVING_ERPM || in.erpm < -DTC_MOVING_ERPM);
  if (!moving || in.wheel_pulses != m.pulses_seen) {
    m.wheel_ok_us = in.now_us;
  }
  m.pulses_seen = in.wheel_pulses;
  if (in.now_us - m.wheel_ok_us > DTC_WHEEL_US) codes |= DTC_WHEEL_LOST;

  // Counters are judged once a second; the verdict holds until the next one.
  if (in.now_us - m.window_start_us >= DTC_WINDOW_US) {
    m.window_codes = 0;
    if (in.wheel_rejected - m.rejected_start > DTC_NOISE_EDGES) m.window_codes |= DTC_WHEEL_NOISE;
    if (in.log_drops != m.drops_start) m.window_codes |= DTC_LOG_LOST;
    m.window_start_us = in.now_us;
    m.rejected_start = in.wheel_rejected;
    m.drops_start = in.log_drops;
  }
  return codes | m.window_codes;
}

const char *dtc_name(uint8_t bit) {
  switch (bit) {
    case DTC_CAN:         return "CAN";
    case DTC_THROTTLE:    return "THROTTLE";
    case DTC_IMU:         return "IMU";
    case DTC_WHEEL_LOST:  return "WHEEL_LOST";
    case DTC_WHEEL_NOISE: return "WHEEL_NOISE";
    case DTC_LOG_LOST:    return "LOG_LOST";
  }
  return "?";
}
