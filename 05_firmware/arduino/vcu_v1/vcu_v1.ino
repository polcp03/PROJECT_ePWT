// vcu_v1 - the vehicle control unit on the manufactured board (VCU v1). Same job as `vcu`, which
// stays as it is for the perfboard: reads the grip, asks the VESC for motor current over CAN
// every 10 ms, and records everything on the microSD. New here: the ESP32's own CAN controller
// that restarts itself, the IMU, and trouble codes. Press REC (or type "start") to record,
// again (or "stop") to stop.
//
// Modules, one job each. Hardware below, logic above; the logic runs on the PC without a board:
//   vcu_logic   throttle map and arm / cut state machine            pure logic
//   dtc         which parts are failing                             pure logic
//   mode_switch MODE switch: millivolts to position                 pure logic
//   calibration the three throttle numbers measured on this board
//   vcu_task    the 10 ms loop: grip in, vcu_logic, request out; then dtc (own task, core 1)
//   can_bus     owns the CAN controller, restarts it when CAN is lost (own task, core 0)
//   imu_rx      owns the IMU (own task, core 0)
//   wheel_rx    stamps each front-wheel magnet (interrupt)
//   vesc_can    the VESC's messages: bytes <-> numbers
//   sd_log      writes all of it to a CSV file on the microSD
//   control     button and LED
//   this file   the recording state machine and the serial line
//
// Why the request does not run in loop(): an SD write can block for 100 ms or more, and the
// VESC cuts the motor if it hears nothing for 100 ms. So the request has its own task.
//
// Serial (921600): "start", "stop", "ls", "cat log_001.csv".

#include "can_bus.h"
#include "wheel_rx.h"
#include "sd_log.h"
#include "control.h"
#include "dtc.h"
#include "imu_rx.h"
#include "vcu_task.h"
#include "vcu_logic.h"
#include "calibration.h"
#include "vesc_can.h"

enum class State { Idle, Recording, Error };

static State state = State::Idle;
static unsigned long lastSecond = 0;
static unsigned long lastLine = 0;
static bool sdReady = false;
static int slotStatus1 = -1;
static int slotStatus4 = -1;
static uint8_t codesNow = 0;       // trouble codes in the newest logged sample
static uint8_t codesWritten = 0;   // what the file already says
static uint8_t codesThisRun = 0;   // every code seen since the recording started: the LED keeps it

static const int64_t SHOWN_STALE_US = 100000;  // older than this is shown as "--", never as a value

// Why the chip restarted. BROWNOUT = supply dipped below ~2.4 V on 3V3;
// PANIC = firmware crash; TASK_WDT / INT_WDT = something hung; POWERON = power was cut.
static const char *resetReasonName(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON:   return "POWERON";
    case ESP_RST_EXT:       return "EXT_PIN";
    case ESP_RST_SW:        return "SOFTWARE";
    case ESP_RST_PANIC:     return "PANIC";
    case ESP_RST_INT_WDT:   return "INT_WDT";
    case ESP_RST_TASK_WDT:  return "TASK_WDT";
    case ESP_RST_WDT:       return "OTHER_WDT";
    case ESP_RST_DEEPSLEEP: return "DEEPSLEEP";
    case ESP_RST_BROWNOUT:  return "BROWNOUT";
    case ESP_RST_SDIO:      return "SDIO";
    default:                return "UNKNOWN";
  }
}

static void startRecording() {
  // Retry the card each time: it may have been inserted after boot.
  if (!sdReady) {
    sdReady = sd_log_begin();
  }
  if (!sdReady || !sd_log_open()) {
    sdReady = false;
    state = State::Error;
    Serial.println("SD not available - check the card");
    return;
  }
  state = State::Recording;
  lastSecond = millis();
  VcuSample old;
  while (vcu_task_pop(old)) {}  // taken before the file existed: a code in them would be marked as written
  codesWritten = 0;
  codesThisRun = 0;
  Serial.printf("recording to %s\n", sd_log_name());
}

static void stopRecording() {
  sd_log_close();
  state = State::Idle;
  Serial.printf("stopped, %s closed\n", sd_log_name());
}

static void handleSerial() {
  if (!Serial.available()) {
    return;
  }
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  if (cmd == "start" && state != State::Recording) {
    startRecording();
  } else if (cmd == "stop" && state == State::Recording) {
    stopRecording();
  } else if (cmd == "ls" && state != State::Recording) {
    sd_log_list(Serial);
  } else if (cmd.startsWith("cat ") && state != State::Recording) {
    sd_log_dump(cmd.substring(4).c_str(), Serial);
  } else if (cmd.length() > 0) {
    Serial.println("commands: start, stop, ls, cat <file> (ls/cat only while stopped)");
  }
}

// The active trouble codes by name, or "none".
static void codesText(uint8_t codes, char *out, size_t size) {
  size_t n = 0;
  out[0] = '\0';
  for (uint8_t i = 0; i < DTC_COUNT; i++) {
    uint8_t bit = 1 << i;
    if ((codes & bit) && n < size) {
      n += snprintf(out + n, size - n, "%s%s", n ? "+" : "", dtc_name(bit));
    }
  }
  if (codes == 0) {
    snprintf(out, size, "none");
  }
}

// One line, five times a second: what the VCU reads and asks, what the VESC answers, and
// every error counter. "drops", "overflows" and "late" must stay at 0.
static void printLine() {
  VcuSample v = vcu_task_latest();
  VcuStats vs = vcu_task_stats();
  CanStats cs = can_bus_stats();
  WheelStats ws = wheel_rx_stats();
  ImuStats is = imu_rx_stats();
  int64_t now = esp_timer_get_time();

  char vesc[48] = "VESC --  (silent)";
  CanFrame f;
  if (can_bus_latest(slotStatus1, f) && now - f.t_us <= SHOWN_STALE_US) {
    VescStatus1 s1 = vesc_decode_status1(f.data);
    snprintf(vesc, sizeof(vesc), "VESC %5.1f A %6ld erpm", s1.motor_a, (long)s1.erpm);
  }
  char temp[56] = "motor -- C";
  if (can_bus_latest(slotStatus4, f) && now - f.t_us <= SHOWN_STALE_US) {
    VescStatus4 s4 = vesc_decode_status4(f.data);
    snprintf(temp, sizeof(temp), "motor %4.1f C fet %4.1f C batt %5.1f A", s4.temp_motor_c,
             s4.temp_fet_c, s4.battery_a);
  }
  char codes[64];
  codesText(v.codes, codes, sizeof(codes));

  Serial.printf("%4ld mV | brake %s | %-9s | mode %u | ask %5.1f %% | %s | %s | %s | codes %s\n",
                (long)v.throttle_mv, v.brake ? "ON " : "off",
                vcu_state_name((VcuState)v.state), v.mode, v.request_e5 / 1000.0f, vesc, temp,
                state == State::Recording ? sd_log_name() : state == State::Error ? "SD-ERROR" : "not-recording",
                codes);
  Serial.printf("     can %lu tx %lu aborts %lu restarts %lu RXerr %u TXerr %u | imu %lu bad %lu restarts %lu"
                " | wheel %lu rejected %lu | drops %lu overflows %lu late %lu\n",
                (unsigned long)cs.frames, (unsigned long)cs.tx_frames, (unsigned long)cs.tx_aborts,
                (unsigned long)cs.restarts, cs.rx_err, cs.tx_err, (unsigned long)is.samples,
                (unsigned long)is.bad_reads, (unsigned long)is.restarts, (unsigned long)ws.pulses,
                (unsigned long)ws.rejected,
                (unsigned long)(cs.queue_drops + is.queue_drops + ws.queue_drops + vs.queue_drops),
                (unsigned long)cs.hw_overflows, (unsigned long)vs.late_cycles);
}

void setup() {
  Serial.begin(921600);
  control_begin();

  if (!can_bus_begin()) {
    Serial.println("CAN driver not installed - firmware or memory fault");
    while (true) { control_led(LedMode::Error); }
  }
  slotStatus1 = can_bus_watch(vesc_ext_id(VESC_PKT_STATUS_1));
  slotStatus4 = can_bus_watch(vesc_ext_id(VESC_PKT_STATUS_4));
  wheel_rx_begin();
  if (!imu_rx_begin()) {
    Serial.println("IMU does not answer - going on without it, trying again every 100 ms");
  }
  sdReady = sd_log_begin();
  const char *reason = resetReasonName(esp_reset_reason());
  if (sdReady) {
    sd_log_boot(reason);
  }
  // Last: from here on the board asks the VESC for current (0 A until armed).
  vcu_task_begin();
  Serial.printf("vcu_v1 ready - direct throttle, the VESC limits - last reset: %s - SD %s - release the grip to arm, REC to record\n",
                reason, sdReady ? "OK" : "MISSING");
  if (!vcu_limits(CAL_REST_MV, CAL_FULL_MV, CAL_FAULT_HIGH_MV).valid) {
    Serial.println("THROTTLE NOT CALIBRATED - records, never asks for torque. See calibration.h");
  }
}

void loop() {
  if (control_pressed()) {
    if (state == State::Recording) {
      stopRecording();
    } else {
      startRecording();
    }
  }
  handleSerial();

  // Always drain the four queues; while not recording the data is simply dropped.
  bool writeOk = true;
  CanFrame f;
  while (can_bus_pop(f)) {
    if (state == State::Recording) writeOk &= sd_log_frame(f);
  }
  int64_t magnet;
  while (wheel_rx_pop(magnet)) {
    if (state == State::Recording) writeOk &= sd_log_wheel(magnet);
  }
  ImuSample imu;
  while (imu_rx_pop(imu)) {
    if (state == State::Recording) writeOk &= sd_log_imu(imu);
  }
  VcuSample v;
  while (vcu_task_pop(v)) {
    codesNow = v.codes;
    if (state == State::Recording) {
      writeOk &= sd_log_vcu(v.t_us, v.throttle_mv, v.brake, v.state, v.request_e5, v.wheel, v.codes, v.mode);
      for (uint8_t i = 0; i < DTC_COUNT; i++) {
        uint8_t bit = 1 << i;
        if ((v.codes ^ codesWritten) & bit) {
          writeOk &= sd_log_dtc(v.t_us, dtc_name(bit), v.codes & bit);
        }
      }
      codesWritten = v.codes;
      codesThisRun |= v.codes;
    }
  }
  // A failed SD write stops the recording, never the VCU: the request task does not depend on it.
  if (state == State::Recording && !writeOk) {
    sd_log_close();
    sdReady = false;
    state = State::Error;
    Serial.println("SD write FAILED - recording stopped");
  }

  // Once a second: health lines in the file, then flush.
  // A power cut loses at most this last second.
  if (state == State::Recording && millis() - lastSecond >= 1000) {
    lastSecond += 1000;
    CanStats s = can_bus_stats();
    WheelStats w = wheel_rx_stats();
    VcuStats vs = vcu_task_stats();
    int64_t now = esp_timer_get_time();
    sd_log_stats(s, now);
    sd_log_wheel_stats(w.pulses, w.rejected, w.queue_drops, now);
    sd_log_imu_stats(imu_rx_stats(), now);
    sd_log_vcu_stats(now, vs.cycles, vs.late_cycles, vs.can_losses, vs.queue_drops,
                     s.tx_frames, s.tx_aborts);
    sd_log_flush();
  }

  if (millis() - lastLine >= 200) {
    lastLine = millis();
    printLine();
  }

  LedMode led = codesNow ? LedMode::IdleCode : LedMode::Idle;
  if (state == State::Error) led = LedMode::Error;
  if (state == State::Recording) led = codesThisRun ? LedMode::RecordingCode : LedMode::Recording;
  control_led(led);
}
