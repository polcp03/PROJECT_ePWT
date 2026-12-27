#include "can_bus.h"
#include <Arduino.h>
#include <driver/twai.h>
#include <freertos/queue.h>
#include <freertos/semphr.h>

static const gpio_num_t PIN_TX = GPIO_NUM_22;
static const gpio_num_t PIN_RX = GPIO_NUM_21;

static const int QUEUE_LEN = 1024;             // about 3.5 s of VESC traffic at 285 frames/s
static const int64_t TX_MAX_AGE_US = 50000;    // an older request is never sent
static const int64_t RETRY_UNTIL_US = 8000;    // then the next 10 ms request takes over
static const uint8_t TX_ATTEMPTS = 3;
static const int64_t SILENCE_US = 500000;      // nothing received for this long = CAN lost
static const int WATCH_SLOTS = 4;

static QueueHandle_t queue;
static SemaphoreHandle_t installed;
static bool installOk = false;
static volatile CanStats stats;

// Shared with other tasks: the transmit mailbox and the watched frames. Always under `mux`.
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
static CanFrame txBox;
static bool txWaiting = false;
static uint32_t watchId[WATCH_SLOTS];
static CanFrame watchFrame[WATCH_SLOTS];
static bool watchSeen[WATCH_SLOTS];
static volatile int watchCount = 0;

// Only the bus task touches these.
static CanFrame flying;          // the frame the controller is sending now
static bool inFlight = false;
static uint8_t attempts = 0;
static uint32_t failedBefore = 0;
static int64_t lastRx = 0;
static int64_t lastRestart = 0;

static void push(const twai_message_t &m) {
  CanFrame f;
  f.t_us = esp_timer_get_time();
  f.id = m.identifier;
  f.ext = m.extd ? 1 : 0;
  f.dlc = m.data_length_code > 8 ? 8 : m.data_length_code;
  memset(f.data, 0, sizeof(f.data));
  if (!m.rtr) {
    memcpy(f.data, m.data, f.dlc);
  }
  lastRx = f.t_us;
  stats.frames = stats.frames + 1;
  for (int i = 0; i < watchCount; i++) {
    if (f.ext && f.id == watchId[i]) {
      portENTER_CRITICAL(&mux);
      watchFrame[i] = f;
      watchSeen[i] = true;
      portEXIT_CRITICAL(&mux);
    }
  }
  if (xQueueSend(queue, &f, 0) != pdTRUE) {
    stats.queue_drops = stats.queue_drops + 1;
  }
}

// Hands `flying` to the controller. Single shot: the controller tries once and lets go, so it
// can never keep an old request and send it when the bus comes back. We do the retries.
static bool launch(const twai_status_info_t &st) {
  twai_message_t m = {};
  m.extd = 1;
  m.ss = 1;
  m.identifier = flying.id;
  m.data_length_code = flying.dlc;
  memcpy(m.data, flying.data, flying.dlc);
  failedBefore = st.tx_failed_count;
  inFlight = twai_transmit(&m, 0) == ESP_OK;
  attempts++;
  return inFlight;
}

static void giveUp() {
  inFlight = false;
  stats.tx_aborts = stats.tx_aborts + 1;
}

static void restart() {
  if (inFlight) {
    giveUp();
  }
  twai_stop();  // clears the controller; the next pass sees "stopped" and starts it
  lastRestart = esp_timer_get_time();
  stats.restarts = stats.restarts + 1;
}

static void serviceTx(const twai_status_info_t &st) {
  int64_t now = esp_timer_get_time();

  if (inFlight) {
    if (st.msgs_to_tx > 0) {
      if (now - flying.t_us > TX_MAX_AGE_US) {
        restart();  // the bus never became free: take the frame back
      }
      return;
    }
    inFlight = false;
    if (st.tx_failed_count == failedBefore) {
      stats.tx_frames = stats.tx_frames + 1;
    } else if (attempts < TX_ATTEMPTS && now - flying.t_us < RETRY_UNTIL_US) {
      if (!launch(st)) giveUp();
      return;
    } else {
      giveUp();
    }
  }

  bool have = false;
  portENTER_CRITICAL(&mux);
  if (txWaiting) {
    flying = txBox;
    txWaiting = false;
    have = true;
  }
  portEXIT_CRITICAL(&mux);
  if (!have) {
    return;
  }
  attempts = 0;
  if (now - flying.t_us > TX_MAX_AGE_US || !launch(st)) {
    giveUp();
  }
}

static bool install() {
  twai_general_config_t g = TWAI_GENERAL_CONFIG_DEFAULT(PIN_TX, PIN_RX, TWAI_MODE_NORMAL);
  g.rx_queue_len = 64;
  g.tx_queue_len = 1;
  g.alerts_enabled = TWAI_ALERT_RX_DATA | TWAI_ALERT_TX_SUCCESS | TWAI_ALERT_TX_FAILED |
                     TWAI_ALERT_BUS_OFF | TWAI_ALERT_BUS_RECOVERED;
  twai_timing_config_t t = TWAI_TIMING_CONFIG_500KBITS();
  twai_filter_config_t f = TWAI_FILTER_CONFIG_ACCEPT_ALL();
  return twai_driver_install(&g, &t, &f) == ESP_OK && twai_start() == ESP_OK;
}

static void busTask(void *) {
  // Installed from this task so the controller's interrupt also runs on core 0.
  installOk = install();
  bool ok = installOk;
  xSemaphoreGive(installed);
  if (!ok) {
    vTaskDelete(nullptr);
  }
  lastRx = lastRestart = esp_timer_get_time();

  while (true) {
    // Sleeps until something happens on the bus, 1 ms at most: a new request waits <= 1 ms.
    uint32_t alerts;
    twai_read_alerts(&alerts, pdMS_TO_TICKS(1));

    twai_message_t m;
    while (twai_receive(&m, 0) == ESP_OK) {
      push(m);
    }

    twai_status_info_t st;
    if (twai_get_status_info(&st) != ESP_OK) {
      vTaskDelay(1);
      continue;
    }
    stats.state = (uint8_t)st.state;
    stats.rx_err = (uint8_t)min<uint32_t>(st.rx_error_counter, 255);
    stats.tx_err = (uint8_t)min<uint32_t>(st.tx_error_counter, 255);
    stats.hw_overflows = st.rx_missed_count + st.rx_overrun_count;
    stats.bus_errors = st.bus_error_count;

    switch (st.state) {
      case TWAI_STATE_BUS_OFF:
        // The CAN standard makes a node wait for 128 quiet gaps (about 3 ms) before it returns.
        if (inFlight) giveUp();
        twai_initiate_recovery();
        lastRestart = esp_timer_get_time();
        stats.restarts = stats.restarts + 1;
        break;
      case TWAI_STATE_RECOVERING:
        break;  // the controller counts the quiet gaps by itself
      case TWAI_STATE_STOPPED:
        if (inFlight) giveUp();
        twai_start();
        break;
      case TWAI_STATE_RUNNING: {
        int64_t now = esp_timer_get_time();
        if (now - lastRx > SILENCE_US && now - lastRestart > SILENCE_US) {
          restart();
        } else {
          serviceTx(st);
        }
        break;
      }
    }
  }
}

bool can_bus_begin() {
  queue = xQueueCreate(QUEUE_LEN, sizeof(CanFrame));
  installed = xSemaphoreCreateBinary();
  if (queue == nullptr || installed == nullptr) {
    return false;
  }
  if (xTaskCreatePinnedToCore(busTask, "can_bus", 4096, nullptr, 5, nullptr, 0) != pdPASS) {
    return false;
  }
  xSemaphoreTake(installed, portMAX_DELAY);
  return installOk;
}

bool can_bus_pop(CanFrame &frame) {
  return xQueueReceive(queue, &frame, 0) == pdTRUE;
}

CanStats can_bus_stats() {
  CanStats s;
  s.frames = stats.frames;
  s.queue_drops = stats.queue_drops;
  s.hw_overflows = stats.hw_overflows;
  s.bus_errors = stats.bus_errors;
  s.restarts = stats.restarts;
  s.tx_frames = stats.tx_frames;
  s.tx_aborts = stats.tx_aborts;
  s.rx_err = stats.rx_err;
  s.tx_err = stats.tx_err;
  s.state = stats.state;
  return s;
}

void can_bus_send(uint32_t ext_id, const uint8_t *data, uint8_t len) {
  if (len > 8) {
    len = 8;
  }
  int64_t now = esp_timer_get_time();
  portENTER_CRITICAL(&mux);
  txBox.t_us = now;
  txBox.id = ext_id & 0x1FFFFFFF;
  txBox.ext = 1;
  txBox.dlc = len;
  memcpy(txBox.data, data, len);
  txWaiting = true;
  portEXIT_CRITICAL(&mux);
}

int can_bus_watch(uint32_t ext_id) {
  int slot = -1;
  portENTER_CRITICAL(&mux);
  for (int i = 0; i < watchCount; i++) {
    if (watchId[i] == ext_id) slot = i;
  }
  if (slot < 0 && watchCount < WATCH_SLOTS) {
    slot = watchCount;
    watchId[slot] = ext_id;
    watchSeen[slot] = false;
    watchCount = slot + 1;
  }
  portEXIT_CRITICAL(&mux);
  return slot;
}

bool can_bus_latest(int slot, CanFrame &frame) {
  if (slot < 0 || slot >= watchCount) {
    return false;
  }
  portENTER_CRITICAL(&mux);
  bool seen = watchSeen[slot];
  if (seen) {
    frame = watchFrame[slot];
  }
  portEXIT_CRITICAL(&mux);
  return seen;
}
