// dtc - which parts are failing right now, one bit each, like a car's trouble codes.
// Pure logic: tested on the PC (test/test_logic.cpp). It only reports; it never cuts anything.
//
// Contract (Pol, 2026-12-22): if a part is not essential to drive, keep recording and show the
// error. So:
//   essential      CAN, throttle: vcu_logic takes the torque away. The code is shown as well
//   not essential  IMU, wheel: code shown, recording and torque go on
//   the SD itself  cannot log its own failure: the recording stops, the LED blinks fast, torque
//                  goes on
//   not detectable the brake switch: a cut wire reads the same as "released"
// A code clears by itself when the part comes back; the log keeps the times of both.
#pragma once
#include <stdint.h>

static const uint8_t DTC_CAN = 0x01;          // no VESC status for 100 ms
static const uint8_t DTC_THROTTLE = 0x02;     // grip reading outside its window: broken wire
static const uint8_t DTC_IMU = 0x04;          // no good IMU sample for 100 ms
static const uint8_t DTC_WHEEL_LOST = 0x08;   // motor turning for 2 s and no front-wheel magnet
static const uint8_t DTC_WHEEL_NOISE = 0x10;  // more than 20 impossible wheel edges in 1 s
static const uint8_t DTC_LOG_LOST = 0x20;     // data lost in the last second: the SD is too slow
static const uint8_t DTC_COUNT = 6;

static const int64_t DTC_IMU_US = 100000;
static const int64_t DTC_WHEEL_US = 2000000;
static const int64_t DTC_WINDOW_US = 1000000;
// 1500 erpm = 500 motor rpm = 60 rpm at the rear wheel (3 pole pairs, 92/11 gearing), about
// 0.9 m/s: some 10 magnets a second at the front. With the wheels in the air the front one
// stands still, so WHEEL_LOST is expected there.
static const int32_t DTC_MOVING_ERPM = 1500;
static const uint32_t DTC_NOISE_EDGES = 20;

struct DtcInputs {
  int64_t now_us;
  bool vesc_fresh;
  bool throttle_bad;
  int64_t imu_last_us;      // 0 = never
  int32_t erpm;             // ignored unless vesc_fresh
  uint32_t wheel_pulses;    // counters since boot
  uint32_t wheel_rejected;
  uint32_t log_drops;       // all the RAM queues together
};

struct DtcMonitor {
  uint32_t pulses_seen = 0;
  int64_t wheel_ok_us = 0;  // last time a magnet passed, or the quad was not moving
  int64_t window_start_us = 0;
  uint32_t rejected_start = 0;
  uint32_t drops_start = 0;
  uint8_t window_codes = 0;
};

uint8_t dtc_step(DtcMonitor &m, const DtcInputs &in);  // the codes active now
const char *dtc_name(uint8_t bit);
