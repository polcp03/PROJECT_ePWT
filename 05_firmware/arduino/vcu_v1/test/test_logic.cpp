// test_logic - vcu_logic, dtc and mode_switch on the PC, no board. From vcu_v1/ in Linux or WSL:
//   g++ -std=c++17 -Wall -Wextra -o /tmp/test_logic test/test_logic.cpp vcu_logic.cpp dtc.cpp mode_switch.cpp && /tmp/test_logic
// The millivolts are the ones EXPECTED on the board (perfboard x 1.1), not measured.
#include <cstdio>
#include "../dtc.h"
#include "../mode_switch.h"
#include "../vcu_logic.h"

static int checks = 0, failed = 0;
#define CHECK(c) do { checks++; if (!(c)) { failed++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)

static const VcuLimits LIM = vcu_limits(810, 2580, 2800);

// Runs the 10 ms loop for `ms` with fixed inputs; returns the last request.
static int32_t run(VcuLogic &l, uint32_t &t, int32_t mv, bool fresh, uint32_t ms) {
  int32_t r = 0;
  for (uint32_t i = 0; i < ms; i += 10) {
    t += 10;
    r = vcu_logic_step(l, LIM, {mv, fresh, t});
  }
  return r;
}

static void testLimits() {
  CHECK(LIM.valid && LIM.zero_mv == 910 && LIM.full_mv == 2480 && LIM.fault_low_mv == 610);
  CHECK(!vcu_limits(0, 0, 0).valid);
  CHECK(!vcu_limits(810, 2580, 0).valid);     // high limit not measured
  CHECK(!vcu_limits(810, 2580, 2500).valid);  // below full grip: a hard pull would be a fault
  CHECK(!vcu_limits(2580, 810, 2800).valid);  // swapped
}

static void testMode() {
  static const int32_t MV[10] = {0, 382, 671, 919, 1115, 1289, 1430, 1559, 1650, 1751};
  for (int p = 0; p < 10; p++) {
    for (int e = -25; e <= 25; e++) CHECK(mode_from_mv(MV[p] + e) == p);  // resistors 1 % + ADC
  }
  CHECK(mode_from_mv(142) == 0);  // what the ESP32 reads at 0 V
  ModeSwitch m;
  for (int i = 0; i < 100; i++) CHECK(mode_switch_step(m, i % 2 ? 919 : 0) == 0);  // bouncing: no change
  for (int i = 0; i < 29; i++) CHECK(mode_switch_step(m, 671) == 0);
  CHECK(mode_switch_step(m, 671) == 2);  // 300 ms steady
}

static void testMap() {
  CHECK(vcu_throttle_to_request(LIM, 810) == 0);
  CHECK(vcu_throttle_to_request(LIM, 836) == 0);  // rest plus 26 mV of noise
  CHECK(vcu_throttle_to_request(LIM, 1695) == 50000);
  CHECK(vcu_throttle_to_request(LIM, 2554) == 100000);  // full less 26 mV of noise
  CHECK(vcu_throttle_to_request(LIM, 0) == -1);
  CHECK(vcu_throttle_to_request(LIM, 609) == -1);
  CHECK(vcu_throttle_to_request(LIM, 2801) == -1);
  int32_t last = 0;
  for (int mv = 610; mv <= 2800; mv++) {
    int32_t r = vcu_throttle_to_request(LIM, mv);
    CHECK(r >= last && r <= 100000);
    last = r;
  }
}

static void testArming() {
  VcuLogic l;
  uint32_t t = 4294967000u;  // the millisecond counter wraps to 0 during this test
  CHECK(run(l, t, 1700, true, 2000) == 0 && l.state == VcuState::WaitRest);  // grip open at power-up
  CHECK(run(l, t, 810, false, 2000) == 0 && l.state == VcuState::WaitRest);  // VESC silent
  CHECK(run(l, t, 810, true, 400) == 0 && l.state == VcuState::WaitRest);
  CHECK(run(l, t, 810, true, 200) == 0 && l.state == VcuState::Armed);
  CHECK(run(l, t, 1695, true, 10) == 50000);
  // CAN lost and back with the grip still open: no torque until it has been released.
  CHECK(run(l, t, 1695, false, 10) == 0 && l.can_losses == 1);
  CHECK(run(l, t, 1695, true, 5000) == 0 && l.state == VcuState::WaitRest);
  run(l, t, 810, true, 600);
  CHECK(run(l, t, 1695, true, 10) == 50000);
  // Broken wire: 0 % and latched.
  CHECK(run(l, t, 3100, true, 10) == 0 && l.state == VcuState::Fault);
  CHECK(run(l, t, 810, true, 5000) == 0 && l.state == VcuState::Fault);

  VcuLogic n;
  VcuLimits none = vcu_limits(0, 0, 0);
  for (uint32_t i = 0; i < 2000; i += 10) CHECK(vcu_logic_step(n, none, {810, true, i}) == 0);
  CHECK(n.state == VcuState::NotCalibrated);
}

static void testCodes() {
  DtcMonitor m;
  DtcInputs in = {};
  in.vesc_fresh = true;
  uint8_t codes = 0;
  auto go = [&](int ms, bool imu, int pulsesPerSecond) {
    for (int i = 0; i < ms; i += 10) {
      in.now_us += 10000;
      if (imu) in.imu_last_us = in.now_us;
      if (pulsesPerSecond && (in.now_us / 10000) % (100 / pulsesPerSecond) == 0) in.wheel_pulses++;
      codes = dtc_step(m, in);
    }
  };
  go(5000, true, 0);
  CHECK(codes == 0);  // standing still: no pulses is not a fault
  in.erpm = 5000;
  go(5000, true, 10);
  CHECK(codes == 0);
  go(1900, true, 0);
  CHECK(codes == 0);
  go(200, true, 0);
  CHECK(codes == DTC_WHEEL_LOST);
  go(200, true, 10);
  CHECK(codes == 0);  // clears when the wheel comes back
  go(200, false, 10);
  CHECK(codes == DTC_IMU);
  go(10, true, 10);
  CHECK(codes == 0);
  in.vesc_fresh = false;
  go(5000, true, 0);
  CHECK(codes == DTC_CAN);  // speed unknown: the wheel cannot be blamed
  in.vesc_fresh = true;
  in.wheel_rejected += 21;
  go(1000, true, 10);
  CHECK(codes == DTC_WHEEL_NOISE);
  go(1000, true, 10);
  CHECK(codes == 0);
  in.log_drops++;
  go(1000, true, 10);
  CHECK(codes == DTC_LOG_LOST);
  in.throttle_bad = true;
  go(1000, true, 10);
  CHECK(codes == DTC_THROTTLE);
}

int main() {
  testLimits();
  testMap();
  testMode();
  testArming();
  testCodes();
  printf("%d checks, %d failed\n", checks, failed);
  return failed != 0;
}
