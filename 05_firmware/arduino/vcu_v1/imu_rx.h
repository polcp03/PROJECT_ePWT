// imu_rx - owns the IMU (LSM6DSO) on its own SPI bus: SCK 25, MISO 27, MOSI 26, CS 14, INT1 13.
// Stamps every sample into a RAM queue as raw counts. Scaling happens on the PC. Own task, core 0.
//
// Contract (failure behaviour agreed with Pol, 2026-12-22; numbers from REQ-VCU-05, "Proposed"):
//   out    acceleration +-8 g and rotation +-500 deg/s, >= 200 Hz. The chip runs at its 416 Hz
//          setting: its clock is not exact, so the 208 Hz setting could fall below 200.
//   fails  the IMU is not essential. Recording and torque go on without it, dtc shows it, and
//          the module tries to start the chip again every 100 ms, for ever.
//   test   board flat and still: >= 200 samples/s and 1.00 g +- 0.03 g
#pragma once
#include <stdint.h>

static const float IMU_G_PER_COUNT = 0.000244f;  // +-8 g range (datasheet: 0.244 mg)
static const float IMU_DPS_PER_COUNT = 0.0175f;  // +-500 deg/s range (17.50 mdps)

struct ImuSample {
  int64_t t_us;     // esp_timer time, same clock as the CAN frames
  int16_t gyro[3];  // x y z, raw counts
  int16_t acc[3];   // x y z, raw counts
};

struct ImuStats {
  uint32_t samples;      // good samples since boot
  uint32_t queue_drops;  // samples lost because the RAM queue was full (SD too slow)
  uint32_t bad_reads;    // answers that cannot be real (all bits equal, impossible status)
  uint32_t restarts;     // times the chip was configured again after going silent
};

bool imu_rx_begin();            // false if the chip does not answer now; it keeps trying anyway
bool imu_rx_pop(ImuSample &s);  // false when the queue is empty
int64_t imu_rx_last_us();       // time of the newest good sample, 0 = never
ImuStats imu_rx_stats();
