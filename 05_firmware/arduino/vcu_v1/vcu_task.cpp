#include "vcu_task.h"
#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
#include "calibration.h"
#include "can_bus.h"
#include "dtc.h"
#include "imu_rx.h"
#include "mode_switch.h"
#include "vcu_logic.h"
#include "vesc_can.h"
#include "wheel_rx.h"

static const uint8_t PIN_THROTTLE = 35;  // ADC1, input only. R16 10 k to ground, R17 1 k + C19 100 nF
static const uint8_t PIN_BRAKE = 32;     // front brake switch to GND, R20 10 k pull-up: LOW = pressed
static const uint8_t PIN_MODE = 33;      // ADC1. MODE switch through R24-R27, R28 to ground, C24 100 nF
static const uint32_t PERIOD_MS = 10;
static const int64_t LATE_US = 15000;       // a cycle that starts more than 5 ms after its slot
static const int64_t VESC_STALE_US = 100000;  // status 1 arrives every ~20 ms; 100 ms = 5 missing
static const uint8_t BRAKE_READS = 2;       // readings in a row before the brake shows as pressed (20 ms)
static const uint8_t LOG_EVERY = 2;         // every 2nd cycle goes to the SD: 50 per second
static const int QUEUE_LEN = 256;           // 5 s of samples before the SD must catch up

static QueueHandle_t queue;
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
static VcuSample latest = {};
static volatile VcuStats stats = {};
static int slotStatus1 = -1;

// Averaged, calibrated reading of the grip in mV. 32 readings take about 2 ms.
static int32_t readThrottleMv() {
  uint32_t sum = 0;
  for (int i = 0; i < 32; i++) {
    sum += analogReadMilliVolts(PIN_THROTTLE);
  }
  return (int32_t)(sum / 32);
}

static int32_t readModeMv() {
  uint32_t sum = 0;
  for (int i = 0; i < 8; i++) {
    sum += analogReadMilliVolts(PIN_MODE);
  }
  return (int32_t)(sum / 8);
}

static void vcuTask(void *) {
  ModeSwitch mode;
  VcuLogic logic;
  const VcuLimits limits = vcu_limits(CAL_REST_MV, CAL_FULL_MV, CAL_FAULT_HIGH_MV);
  DtcMonitor monitor;
  uint8_t codes = 0;
  uint8_t brakeLow = 0;
  uint8_t sinceLog = 0;
  int64_t previous = esp_timer_get_time();
  TickType_t wake = xTaskGetTickCount();

  while (true) {
    vTaskDelayUntil(&wake, pdMS_TO_TICKS(PERIOD_MS));
    int64_t now = esp_timer_get_time();
    if (now - previous > LATE_US) {
      stats.late_cycles = stats.late_cycles + 1;
    }
    previous = now;

    // Inputs.
    int32_t mv = readThrottleMv();
    if (digitalRead(PIN_BRAKE) == LOW) {
      if (brakeLow < 255) brakeLow++;
    } else {
      brakeLow = 0;
    }
    CanFrame status;
    bool fresh = can_bus_latest(slotStatus1, status) && (now - status.t_us) <= VESC_STALE_US;

    // Decision.
    VcuInputs in;
    in.throttle_mv = mv;
    in.vesc_fresh = fresh;
    in.now_ms = (uint32_t)(now / 1000);
    int32_t request = vcu_logic_step(logic, limits, in);

    // Output: one request every cycle, also when it is 0 %, so the VESC's timeout never trips
    // while the VCU is alive.
    uint8_t payload[4];
    vesc_encode_set_current_rel(request, payload);
    can_bus_send(vesc_ext_id(VESC_PKT_SET_CURRENT_REL), payload, 4);

    // Trouble codes. They report; they never change the request above.
    CanStats cs = can_bus_stats();
    WheelStats ws = wheel_rx_stats();
    DtcInputs di;
    di.now_us = now;
    di.vesc_fresh = fresh;
    di.throttle_bad = limits.valid && vcu_throttle_to_request(limits, mv) < 0;
    di.imu_last_us = imu_rx_last_us();
    di.erpm = fresh ? vesc_decode_status1(status.data).erpm : 0;
    di.wheel_pulses = ws.pulses;
    di.wheel_rejected = ws.rejected;
    di.log_drops = cs.queue_drops + ws.queue_drops + imu_rx_stats().queue_drops + stats.queue_drops;
    codes |= dtc_step(monitor, di);

    VcuSample s;
    s.t_us = now;
    s.throttle_mv = mv;
    s.request_e5 = request;
    s.brake = brakeLow >= BRAKE_READS ? 1 : 0;  // recorded, not used
    s.state = (uint8_t)logic.state;
    s.codes = codes;
    s.wheel = ws.pulses;
    s.mode = mode_switch_step(mode, readModeMv());  // after the request, so it cannot delay it
    portENTER_CRITICAL(&mux);
    latest = s;
    portEXIT_CRITICAL(&mux);

    if (++sinceLog >= LOG_EVERY) {
      sinceLog = 0;
      codes = 0;
      if (xQueueSend(queue, &s, 0) != pdTRUE) {
        stats.queue_drops = stats.queue_drops + 1;
      }
    }
    stats.cycles = stats.cycles + 1;
    stats.can_losses = logic.can_losses;
  }
}

void vcu_task_begin() {
  analogReadResolution(12);
  analogSetPinAttenuation(PIN_THROTTLE, ADC_11db);  // full 0-3.3 V range
  analogSetPinAttenuation(PIN_MODE, ADC_11db);
  pinMode(PIN_BRAKE, INPUT_PULLUP);
  slotStatus1 = can_bus_watch(vesc_ext_id(VESC_PKT_STATUS_1));
  queue = xQueueCreate(QUEUE_LEN, sizeof(VcuSample));
  // Priority 3: above the Arduino loop (1), which does the SD writes, and on the same core.
  xTaskCreatePinnedToCore(vcuTask, "vcu", 4096, nullptr, 3, nullptr, 1);
}

bool vcu_task_pop(VcuSample &s) {
  return xQueueReceive(queue, &s, 0) == pdTRUE;
}

VcuSample vcu_task_latest() {
  VcuSample s;
  portENTER_CRITICAL(&mux);
  s = latest;
  portEXIT_CRITICAL(&mux);
  return s;
}

VcuStats vcu_task_stats() {
  VcuStats s;
  s.cycles = stats.cycles;
  s.late_cycles = stats.late_cycles;
  s.can_losses = stats.can_losses;
  s.queue_drops = stats.queue_drops;
  return s;
}
