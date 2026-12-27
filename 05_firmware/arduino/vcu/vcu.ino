// vcu - the vehicle control unit, first version: can_throttle and can_logger in one firmware.
// Reads the grip, asks the VESC for motor current over CAN every 10 ms (direct throttle: the
// VESC's own limits are the only ones; the front brake is recorded and cuts nothing),
// and records everything on the microSD: every CAN frame, every wheel magnet, and what the
// VCU read and asked. Press BOOT (or type "start") to record, again (or "stop") to stop.
//
// Modules, one job each:
//   can_bus    owns the MCP2515: reads frames into a RAM queue, sends the newest request (core 0)
//   vcu_logic  throttle map and arm / cut state machine. Pure logic, the contract is in its header
//   vcu_task   the 10 ms loop: grip in, vcu_logic, request out; reads the brake to record it (own task, core 1)
//   vesc_can   the VESC's messages: bytes <-> numbers
//   wheel_rx   stamps each front-wheel magnet into a RAM queue (interrupt)
//   sd_log     writes all of it to a CSV file on the microSD
//   control    button and LED
//   this file  the recording state machine and the serial line; knows nothing about SPI or files
//
// Why the request does not run in loop(): an SD write can block for 100 ms or more, and the
// VESC cuts the motor if it hears nothing for 100 ms. So the request has its own task.
//
// Serial (921600): "start", "stop", "ls", "cat log_001.csv".

#include "can_bus.h"
#include "wheel_rx.h"
#include "sd_log.h"
#include "control.h"
#include "vcu_task.h"
#include "vcu_logic.h"
#include "vesc_can.h"

enum class State { Idle, Recording, Error };

static State state = State::Idle;
static unsigned long lastSecond = 0;
static unsigned long lastLine = 0;
static bool sdReady = false;
static int slotStatus1 = -1;
static int slotStatus4 = -1;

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

// One line, five times a second: what the VCU reads and asks, what the VESC answers, and
// every error counter. All counters must stay at 0.
static void printLine() {
  VcuSample v = vcu_task_latest();
  VcuStats vs = vcu_task_stats();
  CanStats cs = can_bus_stats();
  WheelStats ws = wheel_rx_stats();
  int64_t now = esp_timer_get_time();

  char vesc[48] = "VESC --  (silent)";
  CanFrame f;
  if (can_bus_latest(slotStatus1, f) && now - f.t_us <= SHOWN_STALE_US) {
    VescStatus1 s1 = vesc_decode_status1(f.data);
    snprintf(vesc, sizeof(vesc), "VESC %5.1f A %6ld erpm", s1.motor_a, (long)s1.erpm);
  }
  char temp[40] = "motor -- C";
  if (can_bus_latest(slotStatus4, f) && now - f.t_us <= SHOWN_STALE_US) {
    VescStatus4 s4 = vesc_decode_status4(f.data);
    snprintf(temp, sizeof(temp), "motor %4.1f C fet %4.1f C batt %5.1f A", s4.temp_motor_c,
             s4.temp_fet_c, s4.battery_a);
  }

  Serial.printf("%4ld mV | brake %s | %-9s | ask %5.1f %% | %s | %s | %s frames %lu"
                " | drops %lu ovf %lu spi %lu RXerr %u TXerr %u | tx %lu aborts %lu verify %lu"
                " | late %lu losses %lu vdrops %lu | wheel %lu rejected %lu wdrops %lu\n",
                (long)v.throttle_mv, v.brake ? "ON " : "off",
                vcu_state_name((VcuState)v.state), v.request_e5 / 1000.0f, vesc, temp,
                state == State::Recording ? sd_log_name() : state == State::Error ? "SD-ERROR" : "not-recording",
                (unsigned long)cs.frames, (unsigned long)cs.queue_drops,
                (unsigned long)cs.hw_overflows, (unsigned long)cs.spi_errors, cs.rx_err, cs.tx_err,
                (unsigned long)cs.tx_frames, (unsigned long)cs.tx_aborts,
                (unsigned long)cs.tx_verify_fails, (unsigned long)vs.late_cycles,
                (unsigned long)vs.can_losses,
                (unsigned long)vs.queue_drops, (unsigned long)ws.pulses,
                (unsigned long)ws.rejected, (unsigned long)ws.queue_drops);
}

void setup() {
  Serial.begin(921600);
  control_begin();

  if (!can_bus_begin()) {
    Serial.println("MCP2515 init FAILED - check SPI wiring, divider and 5 V supply");
    while (true) { control_led(LedMode::Error); }
  }
  slotStatus1 = can_bus_watch(vesc_ext_id(VESC_PKT_STATUS_1));
  slotStatus4 = can_bus_watch(vesc_ext_id(VESC_PKT_STATUS_4));
  wheel_rx_begin();
  sdReady = sd_log_begin();
  const char *reason = resetReasonName(esp_reset_reason());
  if (sdReady) {
    sd_log_boot(reason);
  }
  // Last: from here on the board asks the VESC for current (0 A until armed).
  vcu_task_begin();
  Serial.printf("vcu ready - direct throttle, the VESC limits - last reset: %s - SD %s - release the grip to arm, BOOT to record\n",
                reason, sdReady ? "OK" : "MISSING");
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

  // Always drain the three queues; while not recording the data is simply dropped.
  bool writeOk = true;
  CanFrame f;
  while (can_bus_pop(f)) {
    if (state == State::Recording) writeOk &= sd_log_frame(f);
  }
  int64_t magnet;
  while (wheel_rx_pop(magnet)) {
    if (state == State::Recording) writeOk &= sd_log_wheel(magnet);
  }
  VcuSample v;
  while (vcu_task_pop(v)) {
    if (state == State::Recording) {
      writeOk &= sd_log_vcu(v.t_us, v.throttle_mv, v.brake, v.state, v.request_e5);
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
    sd_log_vcu_stats(now, vs.cycles, vs.late_cycles, vs.can_losses, vs.queue_drops,
                     s.tx_frames, s.tx_aborts, s.tx_verify_fails);
    sd_log_flush();
  }

  if (millis() - lastLine >= 200) {
    lastLine = millis();
    printLine();
  }

  control_led(state == State::Recording ? LedMode::Recording
              : state == State::Error   ? LedMode::Error
                                        : LedMode::Idle);
}
