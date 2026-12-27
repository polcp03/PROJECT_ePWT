// vcu_task - the 10 ms loop of the vehicle control unit. Reads the grip, asks vcu_logic what
// to request, and hands the request to can_bus. Also reads the front brake switch, only to
// record it, the MODE switch, only to record it, and asks dtc which parts are failing. Owns GPIO
// 35, 32 and 33.
// Own task on core 1, above the main loop, so a slow SD write cannot delay a request.
#pragma once
#include <stdint.h>

// What the VCU read and decided in one cycle.
struct VcuSample {
  int64_t t_us;         // esp_timer time, same clock as the CAN frames
  int32_t throttle_mv;
  int32_t request_e5;   // 0..100000 = 0..100 % of the VESC's Motor Current Max
  uint8_t brake;        // 1 = front brake pressed. Recorded only
  uint8_t state;        // VcuState as a number: 0 waiting for rest, 1 armed, 2 fault, 3 not calibrated
  uint8_t codes;        // trouble codes active since the previous logged sample (dtc.h)
  uint32_t wheel;       // front-wheel magnets since boot, so the log has them at a fixed rate
  uint8_t mode;         // MODE switch position, 0..9. Recorded only
};

struct VcuStats {
  uint32_t cycles;       // 10 ms cycles run since boot
  uint32_t late_cycles;  // cycles that started more than 5 ms late
  uint32_t can_losses;   // times the VESC went silent while armed
  uint32_t queue_drops;  // samples lost because the RAM queue was full (SD too slow)
};

void vcu_task_begin();             // call after can_bus, wheel_rx and imu_rx
bool vcu_task_pop(VcuSample &s);   // 50 samples per second, for the SD; false when empty
VcuSample vcu_task_latest();       // the newest cycle, for the serial line
VcuStats vcu_task_stats();
