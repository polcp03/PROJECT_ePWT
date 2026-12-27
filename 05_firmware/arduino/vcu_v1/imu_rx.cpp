#include "imu_rx.h"
#include <Arduino.h>
#include <SPI.h>
#include <freertos/queue.h>

static const int8_t PIN_SCK = 25;
static const int8_t PIN_MISO = 27;
static const int8_t PIN_MOSI = 26;
static const int8_t PIN_CS = 14;
static const uint8_t PIN_INT = 13;

static const SPISettings SPI_CFG(4000000, MSBFIRST, SPI_MODE3);  // the chip allows 10 MHz
static const int QUEUE_LEN = 1024;      // 2.4 s of samples before the SD must catch up
static const int64_t DEAD_US = 100000;  // no good sample for this long: start the chip again

// LSM6DSO registers (ST datasheet)
static const uint8_t REG_INT1_CTRL = 0x0D;
static const uint8_t REG_WHO_AM_I = 0x0F;
static const uint8_t REG_CTRL1_XL = 0x10;
static const uint8_t REG_CTRL2_G = 0x11;
static const uint8_t REG_CTRL3_C = 0x12;
static const uint8_t REG_CTRL4_C = 0x13;
static const uint8_t REG_CTRL9_XL = 0x18;
static const uint8_t REG_STATUS = 0x1E;
static const uint8_t REG_OUTX_L_G = 0x22;  // 6 bytes gyro, then 6 bytes acceleration
static const uint8_t WHO_LSM6DSO = 0x6C;
static const uint8_t READ = 0x80;

static SPIClass imuSpi(HSPI);
static QueueHandle_t queue;
static TaskHandle_t task;
static volatile ImuStats stats = {};
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
static int64_t lastGood = 0;  // under mux: the ESP32 reads 64 bits in two halves
static int64_t edgeAt = 0;    // under mux

static void readRegs(uint8_t reg, uint8_t *buf, uint8_t n) {
  imuSpi.beginTransaction(SPI_CFG);
  digitalWrite(PIN_CS, LOW);
  imuSpi.transfer(reg | READ);
  for (uint8_t i = 0; i < n; i++) {
    buf[i] = imuSpi.transfer(0);
  }
  digitalWrite(PIN_CS, HIGH);
  imuSpi.endTransaction();
}

static void writeReg(uint8_t reg, uint8_t value) {
  imuSpi.beginTransaction(SPI_CFG);
  digitalWrite(PIN_CS, LOW);
  imuSpi.transfer(reg);
  imuSpi.transfer(value);
  digitalWrite(PIN_CS, HIGH);
  imuSpi.endTransaction();
}

// Identity, reset, settings, and every setting read back. False if anything disagrees.
static bool configure() {
  uint8_t v = 0;
  readRegs(REG_WHO_AM_I, &v, 1);
  if (v != WHO_LSM6DSO) {
    return false;
  }
  writeReg(REG_CTRL3_C, 0x01);  // software reset
  delay(2);
  static const uint8_t cfg[][2] = {
    {REG_CTRL3_C, 0x44},    // a sample is never half old, half new; read many bytes in a row
    {REG_CTRL4_C, 0x04},    // I2C off, this chip is on SPI
    {REG_CTRL9_XL, 0xE2},   // I3C off, not used
    {REG_INT1_CTRL, 0x01},  // INT1 goes high when a new acceleration is ready
    {REG_CTRL2_G, 0x64},    // gyro 416 Hz, +-500 deg/s
    {REG_CTRL1_XL, 0x6C},   // acceleration 416 Hz, +-8 g
  };
  for (const auto &c : cfg) {
    writeReg(c[0], c[1]);
  }
  for (const auto &c : cfg) {
    readRegs(c[0], &v, 1);
    if (v != c[1]) {
      return false;
    }
  }
  return true;
}

static void IRAM_ATTR onReady() {
  int64_t now = esp_timer_get_time();
  portENTER_CRITICAL_ISR(&mux);
  edgeAt = now;
  portEXIT_CRITICAL_ISR(&mux);
  BaseType_t woken = pdFALSE;
  vTaskNotifyGiveFromISR(task, &woken);
  if (woken) portYIELD_FROM_ISR();
}

// One sample, if there is a new one. An unplugged or dead chip reads as all ones or all
// zeros; that must never reach the log as if it were data.
static void readSample() {
  uint8_t status = 0;
  readRegs(REG_STATUS, &status, 1);
  if (status & 0xF8) {  // bits that are always 0 in this chip
    stats.bad_reads = stats.bad_reads + 1;
    return;
  }
  if (!(status & 0x01)) {
    return;  // nothing new
  }
  uint8_t r[12];
  readRegs(REG_OUTX_L_G, r, sizeof(r));
  bool same = r[0] == 0x00 || r[0] == 0xFF;
  for (uint8_t i = 1; i < sizeof(r) && same; i++) {
    same = r[i] == r[0];
  }
  if (same) {
    stats.bad_reads = stats.bad_reads + 1;
    return;
  }

  ImuSample s;
  int64_t now = esp_timer_get_time();
  portENTER_CRITICAL(&mux);
  // The interrupt's time, unless it is not from this sample (INT1 dead: we are polling).
  s.t_us = (now - edgeAt < 2000) ? edgeAt : now;
  lastGood = s.t_us;
  portEXIT_CRITICAL(&mux);
  for (uint8_t i = 0; i < 3; i++) {  // this chip is little-endian: low byte first
    s.gyro[i] = (int16_t)(r[2 * i] | (r[2 * i + 1] << 8));
    s.acc[i] = (int16_t)(r[6 + 2 * i] | (r[7 + 2 * i] << 8));
  }
  stats.samples = stats.samples + 1;
  if (xQueueSend(queue, &s, 0) != pdTRUE) {
    stats.queue_drops = stats.queue_drops + 1;
  }
}

static void imuTask(void *) {
  int64_t lastTry = esp_timer_get_time();
  while (true) {
    // Woken by INT1. After 3 ms without it, look anyway: a dead INT1 line loses the exact
    // time of the sample and some samples, not the IMU.
    ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(3));
    readSample();
    int64_t now = esp_timer_get_time();
    if (now - imu_rx_last_us() > DEAD_US && now - lastTry > DEAD_US) {
      lastTry = now;
      if (configure()) {
        stats.restarts = stats.restarts + 1;
      }
    }
  }
}

bool imu_rx_begin() {
  pinMode(PIN_CS, OUTPUT);
  digitalWrite(PIN_CS, HIGH);
  imuSpi.begin(PIN_SCK, PIN_MISO, PIN_MOSI, -1);
  delay(15);  // the chip needs about 10 ms after power-up
  bool ok = configure();
  queue = xQueueCreate(QUEUE_LEN, sizeof(ImuSample));
  if (queue == nullptr ||
      xTaskCreatePinnedToCore(imuTask, "imu", 4096, nullptr, 4, &task, 0) != pdPASS) {
    return false;
  }
  pinMode(PIN_INT, INPUT_PULLDOWN);
  attachInterrupt(digitalPinToInterrupt(PIN_INT), onReady, RISING);
  return ok;
}

bool imu_rx_pop(ImuSample &s) {
  return queue != nullptr && xQueueReceive(queue, &s, 0) == pdTRUE;
}

int64_t imu_rx_last_us() {
  portENTER_CRITICAL(&mux);
  int64_t t = lastGood;
  portEXIT_CRITICAL(&mux);
  return t;
}

ImuStats imu_rx_stats() {
  ImuStats s;
  s.samples = stats.samples;
  s.queue_drops = stats.queue_drops;
  s.bad_reads = stats.bad_reads;
  s.restarts = stats.restarts;
  return s;
}
