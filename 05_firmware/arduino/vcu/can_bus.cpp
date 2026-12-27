#include "can_bus.h"
#include <Arduino.h>
#include <SPI.h>
#include <mcp_can.h>

// HSPI, separate from the SD card on VSPI. MISO goes through the 1k / 2k divider.
// Pins of the soldered board, rev J (27-Nov-2026). The breadboard used 14, 27, 13, 26.
static const int8_t PIN_SCK = 25;
static const int8_t PIN_MISO = 33;
static const int8_t PIN_MOSI = 26;
static const int8_t PIN_CS = 14;

// 4 MHz instead of the library's 10 MHz: the divider and breadboard wires round off
// the MISO edges, and at 10 MHz bits flipped. 300 frames/s needs well under 1 MHz.
static const SPISettings SPI_CFG(4000000, MSBFIRST, SPI_MODE0);

// 1024 frames = about 3 s of VESC traffic at 300 frames/s before the SD must catch up.
static const int QUEUE_LEN = 1024;
static const int64_t STATS_PERIOD_US = 10000;

// MCP2515 SPI instructions and registers (datasheet DS20001801, section 12)
static const uint8_t INS_READ = 0x03;
static const uint8_t INS_BIT_MODIFY = 0x05;
static const uint8_t INS_READ_STATUS = 0xA0;
static const uint8_t REG_TEC = 0x1C;
static const uint8_t REG_REC = 0x1D;
static const uint8_t REG_CANINTF = 0x2C;
static const uint8_t REG_EFLG = 0x2D;
static const uint8_t REG_RXB0SIDH = 0x61;  // RXB0: SIDH SIDL EID8 EID0 DLC D0..D7
static const uint8_t REG_RXB1SIDH = 0x71;
static const uint8_t RX0IF = 0x01;          // same bit in READ STATUS and CANINTF
static const uint8_t RX1IF = 0x02;
static const uint8_t FRAME_BYTES = 13;
static const uint8_t MAX_READS = 4;
static const uint8_t INS_LOAD_TX0 = 0x40;   // write starting at TXB0SIDH
static const uint8_t INS_RTS_TX0 = 0x81;    // request to send TXB0
static const uint8_t REG_TXB0CTRL = 0x30;
static const uint8_t REG_TXB0SIDH = 0x31;   // TXB0: SIDH SIDL EID8 EID0 DLC D0..D7
static const uint8_t TXREQ = 0x08;          // set while a frame waits for the bus
static const int64_t TX_MAX_AGE_US = 50000;
static const int WATCH_SLOTS = 4;

static SPIClass canSpi(HSPI);
static MCP_CAN can(&canSpi, PIN_CS);  // only used to configure the chip at boot
static QueueHandle_t queue;
static volatile CanStats stats;

// Shared with other tasks: the transmit mailbox and the watched frames. Always under `mux`.
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
static CanFrame txBox;
static volatile bool txWaiting = false;
static int64_t txLoadedAt = 0;  // only the bus task touches it
static uint32_t watchId[WATCH_SLOTS];
static CanFrame watchFrame[WATCH_SLOTS];
static bool watchSeen[WATCH_SLOTS];
static volatile int watchCount = 0;

static uint8_t readRegister(uint8_t addr) {
  canSpi.beginTransaction(SPI_CFG);
  digitalWrite(PIN_CS, LOW);
  canSpi.transfer(INS_READ);
  canSpi.transfer(addr);
  uint8_t v = canSpi.transfer(0);
  digitalWrite(PIN_CS, HIGH);
  canSpi.endTransaction();
  return v;
}

// Clears the bits of `mask` in a register, leaving the others untouched.
static void clearBits(uint8_t addr, uint8_t mask) {
  canSpi.beginTransaction(SPI_CFG);
  digitalWrite(PIN_CS, LOW);
  canSpi.transfer(INS_BIT_MODIFY);
  canSpi.transfer(addr);
  canSpi.transfer(mask);
  canSpi.transfer(0x00);
  digitalWrite(PIN_CS, HIGH);
  canSpi.endTransaction();
}

static uint8_t readStatus() {
  canSpi.beginTransaction(SPI_CFG);
  digitalWrite(PIN_CS, LOW);
  canSpi.transfer(INS_READ_STATUS);
  uint8_t s = canSpi.transfer(0);
  digitalWrite(PIN_CS, HIGH);
  canSpi.endTransaction();
  return s;
}

static void readRaw(uint8_t addr, uint8_t *r) {
  canSpi.beginTransaction(SPI_CFG);
  digitalWrite(PIN_CS, LOW);
  canSpi.transfer(INS_READ);
  canSpi.transfer(addr);
  for (uint8_t i = 0; i < FRAME_BYTES; i++) {
    r[i] = canSpi.transfer(0);
  }
  digitalWrite(PIN_CS, HIGH);
  canSpi.endTransaction();
}

// Reads one receive buffer until two consecutive reads agree, then releases it.
// Noise on the SPI link flipped bits during throttle; it rarely flips the same bit twice,
// so two identical reads are trusted. The plain READ does not clear RXnIF, and the
// MCP2515 never overwrites a buffer whose flag is set, so the buffer cannot change
// between reads. Returns false if no two reads agreed; the frame is then dropped.
// Written here instead of using the library because the library trusts the DLC:
// a corrupted DLC of 9..15 made it copy past its 8-byte buffer and crash the ESP32.
static bool readBuffer(uint8_t addr, uint8_t flag, CanFrame &f) {
  uint8_t r[FRAME_BYTES], prev[FRAME_BYTES];
  bool agreed = false;
  readRaw(addr, prev);
  for (uint8_t n = 1; n < MAX_READS && !agreed; n++) {
    readRaw(addr, r);
    agreed = memcmp(r, prev, FRAME_BYTES) == 0;
    if (!agreed) {
      stats.spi_errors = stats.spi_errors + 1;
      memcpy(prev, r, FRAME_BYTES);
    }
  }
  clearBits(REG_CANINTF, flag);
  if (!agreed) {
    return false;
  }

  uint32_t sid = ((uint32_t)r[0] << 3) | (r[1] >> 5);
  f.ext = (r[1] & 0x08) ? 1 : 0;
  f.id = f.ext ? (sid << 18) | ((uint32_t)(r[1] & 0x03) << 16) | ((uint32_t)r[2] << 8) | r[3]
               : sid;
  f.dlc = r[4] & 0x0F;  // kept as read, so a corrupted value stays visible in the log
  uint8_t n = f.dlc > 8 ? 8 : f.dlc;
  memset(f.data, 0, sizeof(f.data));
  memcpy(f.data, &r[5], n);
  return true;
}

// READ STATUS twice: a flipped bit here made us read empty buffers (phantom frames).
// A flag only counts if both reads show it; a frame that arrives between them
// is picked up on the next pass.
static uint8_t readFlags() {
  uint8_t a = readStatus() & (RX0IF | RX1IF);
  uint8_t b = readStatus() & (RX0IF | RX1IF);
  if ((a & ~b) != 0) {
    stats.spi_errors = stats.spi_errors + 1;
  }
  return a & b;
}

static void push(CanFrame &f) {
  f.t_us = esp_timer_get_time();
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

static void readTx(uint8_t *r, uint8_t n) {
  canSpi.beginTransaction(SPI_CFG);
  digitalWrite(PIN_CS, LOW);
  canSpi.transfer(INS_READ);
  canSpi.transfer(REG_TXB0SIDH);
  for (uint8_t i = 0; i < n; i++) {
    r[i] = canSpi.transfer(0);
  }
  digitalWrite(PIN_CS, HIGH);
  canSpi.endTransaction();
}

// Loads one extended frame into TXB0 and asks the chip to send it.
// The same noise that flips bits on a read can flip them on a write, and here a flipped bit
// is a wrong current request. So the chip's copy is read back and compared before the send
// is requested; if it still differs after a second write, nothing is sent this time.
static void transmit(const CanFrame &f) {
  uint8_t n = 5 + f.dlc;
  uint8_t img[FRAME_BYTES], back[FRAME_BYTES];
  img[0] = (uint8_t)(f.id >> 21);
  img[1] = (uint8_t)((((f.id >> 18) & 0x07) << 5) | 0x08 | ((f.id >> 16) & 0x03));  // 0x08 = extended
  img[2] = (uint8_t)(f.id >> 8);
  img[3] = (uint8_t)f.id;
  img[4] = f.dlc;
  memcpy(&img[5], f.data, f.dlc);

  for (uint8_t attempt = 0; attempt < 2; attempt++) {
    canSpi.beginTransaction(SPI_CFG);
    digitalWrite(PIN_CS, LOW);
    canSpi.transfer(INS_LOAD_TX0);
    for (uint8_t i = 0; i < n; i++) {
      canSpi.transfer(img[i]);
    }
    digitalWrite(PIN_CS, HIGH);
    canSpi.endTransaction();

    readTx(back, n);
    bool same = memcmp(back, img, n) == 0;
    if (!same) {  // the write or the read-back was hit: read once more to tell which
      stats.spi_errors = stats.spi_errors + 1;
      readTx(back, n);
      same = memcmp(back, img, n) == 0;
    }
    if (same) {
      canSpi.beginTransaction(SPI_CFG);
      digitalWrite(PIN_CS, LOW);
      canSpi.transfer(INS_RTS_TX0);
      digitalWrite(PIN_CS, HIGH);
      canSpi.endTransaction();
      txLoadedAt = esp_timer_get_time();
      stats.tx_frames = stats.tx_frames + 1;
      return;
    }
  }
  stats.tx_verify_fails = stats.tx_verify_fails + 1;
}

// Busy-polls on purpose: the VESC sends its status frames back to back,
// so both MCP2515 receive buffers fill in about 0.5 ms. A 1 ms sleep would lose frames.
// The only SPI user of the MCP2515 is this task.
static void busTask(void *) {
  int64_t lastStats = 0;
  while (true) {
    uint8_t flags = readFlags();
    CanFrame f;
    if ((flags & RX0IF) && readBuffer(REG_RXB0SIDH, RX0IF, f)) {
      push(f);
    }
    if ((flags & RX1IF) && readBuffer(REG_RXB1SIDH, RX1IF, f)) {
      push(f);
    }

    // A frame is waiting to go out. TXB0 may only be written when the chip is not using it.
    if (txWaiting) {
      if (readRegister(REG_TXB0CTRL) & TXREQ) {
        // The previous frame is still waiting for the bus (nobody ACKs, or the bus is busy).
        // Take it back; the new one is loaded on a later pass, once the chip lets go.
        clearBits(REG_TXB0CTRL, TXREQ);
        stats.tx_aborts = stats.tx_aborts + 1;
      } else {
        CanFrame out;
        portENTER_CRITICAL(&mux);
        out = txBox;
        txWaiting = false;
        portEXIT_CRITICAL(&mux);
        transmit(out);
      }
    }

    int64_t now = esp_timer_get_time();
    if (now - lastStats >= STATS_PERIOD_US) {
      lastStats = now;
      // Nobody has sent for a while and a frame is still stuck in the chip: it is old.
      if (now - txLoadedAt > TX_MAX_AGE_US && (readRegister(REG_TXB0CTRL) & TXREQ)) {
        clearBits(REG_TXB0CTRL, TXREQ);
        stats.tx_aborts = stats.tx_aborts + 1;
      }
      if (readRegister(REG_EFLG) & 0xC0) {  // RX1OVR | RX0OVR
        stats.hw_overflows = stats.hw_overflows + 1;
        clearBits(REG_EFLG, 0xC0);  // otherwise they stay set forever
      }
      stats.rx_err = readRegister(REG_REC);
      stats.tx_err = readRegister(REG_TEC);
    }
  }
}

bool can_bus_begin() {
  canSpi.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_CS);
  if (can.begin(MCP_ANY, CAN_500KBPS, MCP_8MHZ) != CAN_OK) {
    return false;
  }
  can.setMode(MCP_NORMAL);

  queue = xQueueCreate(QUEUE_LEN, sizeof(CanFrame));
  if (queue == nullptr) {
    return false;
  }
  // Core 0 runs nothing else here (no WiFi), so the busy loop may starve its idle task.
  disableCore0WDT();
  xTaskCreatePinnedToCore(busTask, "can_bus", 4096, nullptr, 5, nullptr, 0);
  return true;
}

bool can_bus_pop(CanFrame &frame) {
  return xQueueReceive(queue, &frame, 0) == pdTRUE;
}

CanStats can_bus_stats() {
  CanStats s;
  s.frames = stats.frames;
  s.queue_drops = stats.queue_drops;
  s.hw_overflows = stats.hw_overflows;
  s.spi_errors = stats.spi_errors;
  s.rx_err = stats.rx_err;
  s.tx_err = stats.tx_err;
  s.tx_frames = stats.tx_frames;
  s.tx_aborts = stats.tx_aborts;
  s.tx_verify_fails = stats.tx_verify_fails;
  return s;
}

void can_bus_send(uint32_t ext_id, const uint8_t *data, uint8_t len) {
  if (len > 8) {
    len = 8;
  }
  portENTER_CRITICAL(&mux);
  txBox.id = ext_id & 0x1FFFFFFF;
  txBox.ext = 1;
  txBox.dlc = len;
  memcpy(txBox.data, data, len);
  txWaiting = true;
  portEXIT_CRITICAL(&mux);
}

int can_bus_watch(uint32_t ext_id) {
  for (int i = 0; i < watchCount; i++) {
    if (watchId[i] == ext_id) {
      return i;
    }
  }
  if (watchCount >= WATCH_SLOTS) {
    return -1;
  }
  portENTER_CRITICAL(&mux);
  int slot = watchCount;
  watchId[slot] = ext_id;
  watchSeen[slot] = false;
  watchCount = slot + 1;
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
