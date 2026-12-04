// board_test - bring-up test of the soldered VCU board (rev J, 27-Nov-2026). Not the logger.
// Goal: prove every connection on the new board with one flash, before anything else runs on it.
//
// At boot it tests, one by one, and prints PASS or FAIL:
//   CAN   MCP2515 over SPI in loopback mode: 100 frames sent to itself, 100 must come back intact.
//         Needs nothing on CAN-H / CAN-L. Proves SCK, SI, CS, the SO divider (R1, R2) and the 5 V.
//   IMU   LSM6DS3 over I2C: it must answer its identity byte.
//   SD    writes a small file, reads it back and compares. Without a card it says so and goes on.
// Then, twice a second, one line with the live inputs, to move by hand and watch:
//   brake (GPIO 32, internal pull-up), throttle in mV (GPIO 35), wheel level (GPIO 34), IMU g.
//
// Pins (rev J):
//   CAN  SCK 25, SI/MOSI 26, SO/MISO 33 (through 1k / 2k), CS 14
//   SD   SCK 18, MISO 19, MOSI 5, CS 17
//   IMU  SDA 21, SCL 22

#include <SPI.h>
#include <SD.h>
#include <Wire.h>
#include <mcp_can.h>

static const int8_t CAN_SCK = 25, CAN_MISO = 33, CAN_MOSI = 26, CAN_CS = 14;
static const int8_t SD_SCK = 18, SD_MISO = 19, SD_MOSI = 5, SD_CS = 17;
static const int8_t IMU_SDA = 21, IMU_SCL = 23;
static const uint8_t PIN_BRAKE = 32;     // switch to GND; internal pull-up, so open = HIGH
static const uint8_t PIN_THROTTLE = 35;  // ADC1, input only
static const uint8_t PIN_WHEEL = 34;     // input only, external 10 k pull-up (R3)

static SPIClass canSpi(HSPI);
static MCP_CAN can(&canSpi, CAN_CS);
static uint8_t imuAddr = 0;  // 0 = not found
static bool sdOk = false;

// Raw look at the SPI link, without the library: reset the chip and read CANSTAT.
// A healthy MCP2515 answers 0x80 (configuration mode) after a reset.
static void canRaw() {
  pinMode(CAN_CS, OUTPUT);
  digitalWrite(CAN_CS, HIGH);
  SPISettings cfg(1000000, MSBFIRST, SPI_MODE0);
  canSpi.beginTransaction(cfg);
  digitalWrite(CAN_CS, LOW);
  canSpi.transfer(0xC0);  // RESET
  digitalWrite(CAN_CS, HIGH);
  canSpi.endTransaction();
  delay(10);
  canSpi.beginTransaction(cfg);
  digitalWrite(CAN_CS, LOW);
  canSpi.transfer(0x03);  // READ
  canSpi.transfer(0x0E);  // CANSTAT
  uint8_t v = canSpi.transfer(0);
  digitalWrite(CAN_CS, HIGH);
  canSpi.endTransaction();
  canSpi.end();
  pinMode(CAN_MISO, INPUT_PULLUP);
  delay(2);
  int up = digitalRead(CAN_MISO);
  pinMode(CAN_MISO, INPUT_PULLDOWN);
  delay(2);
  int down = digitalRead(CAN_MISO);
  pinMode(CAN_MISO, INPUT);
  Serial.printf("CAN  raw  CANSTAT = 0x%02X (healthy: 0x80). GPIO 33 idle: %d with pull-up, %d with pull-down\n",
                v, up, down);
  canSpi.begin(CAN_SCK, CAN_MISO, CAN_MOSI, CAN_CS);
}

// Every address on the I2C bus, with the two wires both ways round.
static void i2cScan() {
  for (int swap = 0; swap < 2; swap++) {
    int sda = swap ? IMU_SCL : IMU_SDA, scl = swap ? IMU_SDA : IMU_SCL;
    Wire.end();
    pinMode(sda, INPUT);
    pinMode(scl, INPUT);
    delay(2);
    Serial.printf("IMU  scan SDA=%d SCL=%d  idle levels SDA %d SCL %d (both must be 1)  found:", sda, scl,
                  digitalRead(sda), digitalRead(scl));
    Wire.begin(sda, scl);
    int n = 0;
    for (uint8_t a = 8; a < 120; a++) {
      Wire.beginTransmission(a);
      if (Wire.endTransmission() == 0) { Serial.printf(" 0x%02X", a); n++; }
    }
    Serial.println(n ? "" : " nothing");
  }
  Wire.end();
}

// Wiggle each CAN wire by hand (no SPI driver) and watch the data-in pin. Tells which wire is wrong.
static uint8_t bitbang(uint8_t out) {
  uint8_t in = 0;
  for (int b = 7; b >= 0; b--) {
    digitalWrite(CAN_MOSI, (out >> b) & 1);
    delayMicroseconds(50);
    digitalWrite(CAN_SCK, HIGH);
    in |= (uint8_t)(digitalRead(CAN_MISO) << b);
    delayMicroseconds(50);
    digitalWrite(CAN_SCK, LOW);
  }
  return in;
}

static void canProbe() {
  canSpi.end();
  const int8_t pins[3] = {CAN_SCK, CAN_MOSI, CAN_CS};
  const char *names[3] = {"SCK(25)", "SI(26)", "CS(14)"};
  for (int i = 0; i < 3; i++) pinMode(pins[i], OUTPUT);
  pinMode(CAN_MISO, INPUT);
  for (int hi = -1; hi < 3; hi++) {
    for (int i = 0; i < 3; i++) digitalWrite(pins[i], i == hi ? HIGH : LOW);
    delay(5);
    Serial.printf("CAN  probe  %s high, others low -> GPIO 33 = %lu mV\n", hi < 0 ? "none" : names[hi],
                  (unsigned long)analogReadMilliVolts(CAN_MISO));
  }
  digitalWrite(CAN_SCK, LOW);
  digitalWrite(CAN_CS, HIGH);
  delay(2);
  digitalWrite(CAN_CS, LOW);
  bitbang(0xC0);  // RESET
  digitalWrite(CAN_CS, HIGH);
  delay(10);
  Serial.printf("CAN  probe  after reset, CS high -> GPIO 33 = %lu mV (a free SO line reads near 0)\n",
                (unsigned long)analogReadMilliVolts(CAN_MISO));
  digitalWrite(CAN_CS, LOW);
  bitbang(0x03);
  bitbang(0x0E);
  uint8_t v = bitbang(0x00);
  digitalWrite(CAN_CS, HIGH);
  Serial.printf("CAN  probe  slow read of CANSTAT = 0x%02X (healthy: 0x80)\n", v);
}

static bool testCan() {
  canProbe();
  canSpi.begin(CAN_SCK, CAN_MISO, CAN_MOSI, CAN_CS);
  canRaw();
  if (can.begin(MCP_ANY, CAN_500KBPS, MCP_8MHZ) != CAN_OK) {
    Serial.println("CAN  FAIL  the MCP2515 does not answer: check SCK, SI, CS, R1/R2 and 5 V on its VCC");
    return false;
  }
  can.setMode(MCP_LOOPBACK);
  int good = 0;
  for (uint8_t i = 0; i < 100; i++) {
    byte tx[4] = {i, (byte)~i, 0xA5, 0x5A};
    can.sendMsgBuf(0x123, 0, sizeof(tx), tx);
    delay(3);
    unsigned long id = 0;
    byte len = 0;
    byte rx[8];
    if (can.checkReceive() == CAN_MSGAVAIL && can.readMsgBuf(&id, &len, rx) == CAN_OK &&
        id == 0x123 && len == 4 && memcmp(tx, rx, 4) == 0) {
      good++;
    }
  }
  Serial.printf("CAN  %s  %d of 100 loopback frames came back intact\n",
                good == 100 ? "PASS" : "FAIL", good);
  return good == 100;
}

static bool imuRead(uint8_t reg, uint8_t *buf, uint8_t n) {
  Wire.beginTransmission(imuAddr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(imuAddr, n) != n) return false;
  for (uint8_t i = 0; i < n; i++) buf[i] = Wire.read();
  return true;
}

static bool testImu() {
  i2cScan();
  Wire.begin(IMU_SDA, IMU_SCL);
  delay(20);
  for (uint8_t n = 0; n < 6; n++) {  // both addresses, three rounds: the first transfer after begin() can fail
    uint8_t a = 0x6A + (n & 1);
    imuAddr = a;
    uint8_t who = 0;
    if (imuRead(0x0F, &who, 1)) {  // WHO_AM_I
      Wire.beginTransmission(imuAddr);
      Wire.write(0x10);  // CTRL1_XL: accelerometer on, 104 Hz, +-2 g
      Wire.write(0x40);
      Wire.endTransmission();
      bool known = (who == 0x69 || who == 0x6A || who == 0x6C);
      Serial.printf("IMU  %s  answers at 0x%02X, identity 0x%02X%s\n", known ? "PASS" : "FAIL",
                    a, who, known ? "" : " (expected 0x69)");
      return known;
    }
  }
  imuAddr = 0;
  Serial.println("IMU  FAIL  no answer on I2C: check SDA (21), SCL (22), 3.3 V and GND");
  return false;
}

static uint8_t sdCmd(uint8_t cmd, uint32_t arg, uint8_t crc) {
  digitalWrite(SD_CS, LOW);
  SPI.transfer(0xFF);
  SPI.transfer(0x40 | cmd);
  SPI.transfer(arg >> 24);
  SPI.transfer(arg >> 16);
  SPI.transfer(arg >> 8);
  SPI.transfer(arg);
  SPI.transfer(crc);
  uint8_t r = 0xFF;
  for (int i = 0; i < 10 && (r & 0x80); i++) r = SPI.transfer(0xFF);
  return r;
}

static void sdEnd() {
  digitalWrite(SD_CS, HIGH);
  SPI.transfer(0xFF);
}

// Raw look at the card, without the SD library: the "go idle" command (CMD0) at 200 kHz.
// A card that is alive answers 0x01. Only 0xFF = nobody answers. Only 0x00 = the data line is stuck low.
static void sdRaw() {
  pinMode(SD_CS, OUTPUT);
  digitalWrite(SD_CS, HIGH);
  pinMode(SD_MISO, INPUT_PULLUP);
  delay(2);
  int up = digitalRead(SD_MISO);
  pinMode(SD_MISO, INPUT_PULLDOWN);
  delay(2);
  int down = digitalRead(SD_MISO);
  SPI.begin(SD_SCK, SD_MISO, SD_MOSI, SD_CS);
  SPI.beginTransaction(SPISettings(200000, MSBFIRST, SPI_MODE0));
  for (int i = 0; i < 10; i++) SPI.transfer(0xFF);  // 80 clocks with CS high: wakes the card
  const uint8_t cmd0[6] = {0x40, 0, 0, 0, 0, 0x95};
  for (int attempt = 0; attempt < 3; attempt++) {
    digitalWrite(SD_CS, LOW);
    for (int i = 0; i < 6; i++) SPI.transfer(cmd0[i]);
    Serial.printf("SD   raw  CMD0 try %d, GPIO 19 idle %d/%d (pull-up/pull-down), answer:", attempt + 1, up, down);
    for (int i = 0; i < 10; i++) Serial.printf(" %02X", SPI.transfer(0xFF));
    Serial.println();
    digitalWrite(SD_CS, HIGH);
    SPI.transfer(0xFF);
  }
  // Full start-up by hand, to see at which step the card stops and how it is formatted.
  uint8_t r = sdCmd(8, 0x1AA, 0x87);
  uint8_t r7[4];
  for (int i = 0; i < 4; i++) r7[i] = SPI.transfer(0xFF);
  sdEnd();
  Serial.printf("SD   raw  CMD8 -> %02X  %02X %02X %02X %02X (a modern card: 01 .. .. 01 AA)\n", r, r7[0], r7[1], r7[2], r7[3]);
  unsigned long t0 = millis();
  do {
    sdCmd(55, 0, 0x65);
    sdEnd();
    r = sdCmd(41, 0x40000000, 0x77);
    sdEnd();
  } while (r != 0x00 && millis() - t0 < 2000);
  Serial.printf("SD   raw  start-up (ACMD41) -> %02X after %lu ms (00 = the card is ready)\n", r, millis() - t0);
  if (r == 0x00) {
    r = sdCmd(58, 0, 0xFD);
    uint8_t ocr[4];
    for (int i = 0; i < 4; i++) ocr[i] = SPI.transfer(0xFF);
    sdEnd();
    bool highCap = ocr[0] & 0x40;
    Serial.printf("SD   raw  OCR %02X %02X %02X %02X  (%s)\n", ocr[0], ocr[1], ocr[2], ocr[3],
                  highCap ? "SDHC/SDXC" : "old SD, 2 GB or less");
    static uint8_t blk[512];
    uint32_t lba = 0;
    for (int pass = 0; pass < 2; pass++) {
      r = sdCmd(17, highCap ? lba : lba * 512, 0xFF);
      uint8_t tok = 0xFF;
      for (int i = 0; i < 2000 && tok == 0xFF; i++) tok = SPI.transfer(0xFF);
      if (r != 0x00 || tok != 0xFE) {
        Serial.printf("SD   raw  reading block %lu FAILED (answer %02X, token %02X)\n", (unsigned long)lba, r, tok);
        sdEnd();
        break;
      }
      for (int i = 0; i < 512; i++) blk[i] = SPI.transfer(0xFF);
      SPI.transfer(0xFF);
      SPI.transfer(0xFF);
      sdEnd();
      char fs[9] = "";
      memcpy(fs, blk + 3, 8);
      for (int i = 0; i < 8; i++) if (fs[i] < 32 || fs[i] > 126) fs[i] = '.';
      Serial.printf("SD   raw  block %lu: signature %02X%02X (good: 55AA), label \"%s\", FAT32 mark \"%.5s\", partition type %02X\n",
                    (unsigned long)lba, blk[510], blk[511], fs, (blk[82] >= 32 && blk[82] < 127) ? (const char *)(blk + 82) : "-----", blk[0x1C2]);
      uint32_t first = blk[0x1C6] | (blk[0x1C7] << 8) | ((uint32_t)blk[0x1C8] << 16) | ((uint32_t)blk[0x1C9] << 24);
      if (pass == 0 && blk[0x1C2] != 0 && first != 0 && first < 0x10000000 && blk[0] != 0xEB) {
        lba = first;  // a partition table: look at the first partition's own first block
      } else {
        break;
      }
    }
  }
  SPI.endTransaction();
}

static bool testSd() {
  sdRaw();
  if (!SD.begin(SD_CS, SPI, 400000) && !SD.begin(SD_CS, SPI, 400000)) {
    Serial.println("SD   ----  no card, or it does not answer (insert it with the power OFF, then reset)");
    return false;
  }
  const char *path = "/board_test.txt";
  const char *text = "ePWT board test 12345";
  File f = SD.open(path, FILE_WRITE);
  if (!f) {
    Serial.println("SD   FAIL  card seen but the file cannot be created");
    return false;
  }
  f.print(text);
  f.close();
  char back[40] = "";
  f = SD.open(path, FILE_READ);
  if (f) {
    size_t n = f.readBytes(back, sizeof(back) - 1);
    back[n] = '\0';
    f.close();
  }
  bool same = strcmp(text, back) == 0;
  Serial.printf("SD   %s  card %llu MB, wrote and read back %s\n", same ? "PASS" : "FAIL",
                SD.cardSize() / (1024ULL * 1024ULL), same ? "the same text" : "DIFFERENT text");
  return same;
}

void setup() {
  Serial.begin(115200);
  delay(4000);  // time for the serial monitor to reopen after a flash
  pinMode(PIN_BRAKE, INPUT_PULLUP);
  pinMode(PIN_WHEEL, INPUT);
  analogSetPinAttenuation(PIN_THROTTLE, ADC_11db);  // full 0-3.3 V range

  Serial.println();
  Serial.println("=== board_test, rev J ===");
  // Voltages on the two analogue-capable inputs before any bus starts. GPIO 33 must idle near 0 V
  // (R2 pulls it down) and can never exceed 3.1 V if R1 / R2 are right. The ADC saturates at ~3.15 V.
  analogSetPinAttenuation(CAN_MISO, ADC_11db);
  Serial.printf("volts  GPIO 33 (CAN data in) %lu mV, should be near 0  |  GPIO 35 (throttle) %lu mV\n",
                (unsigned long)analogReadMilliVolts(CAN_MISO), (unsigned long)analogReadMilliVolts(PIN_THROTTLE));
  bool canOk = testCan();
  bool imuOk = testImu();
  sdOk = testSd();
  Serial.printf("=== CAN %s | IMU %s | SD %s ===\n", canOk ? "PASS" : "FAIL",
                imuOk ? "PASS" : "FAIL", sdOk ? "PASS" : "not tested");
  Serial.println("live inputs: press the brake, turn the throttle, tilt the board");
}

void loop() {
  // "format" typed on the serial line: format the card as FAT32 (erases it), then test it again.
  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    if (cmd == "format") {
      Serial.println("SD   formatting as FAT32, this erases the card and can take a minute or two...");
      SD.end();
      unsigned long t0 = millis();
      bool ok = SD.begin(SD_CS, SPI, 4000000, "/sd", 5, true);
      Serial.printf("SD   format %s after %lu s\n", ok ? "done" : "FAILED", (millis() - t0) / 1000);
      SD.end();
      sdOk = testSd();
    }
  }
  static unsigned long last = 0;
  if (millis() - last < 500) return;
  last = millis();

  // The IMU is asked for its identity on every line, at both addresses, so a contact that comes
  // and goes shows up as "NO ANSWER" instead of as zeros. When it comes back it is switched on again.
  static uint32_t imuLost = 0;
  float g[3] = {0, 0, 0};
  uint8_t raw[6];
  uint8_t who = 0;
  bool imuOk = false;
  for (uint8_t a = 0x6A; a <= 0x6B && !imuOk; a++) {
    imuAddr = a;
    imuOk = imuRead(0x0F, &who, 1) && who == 0x69;
  }
  if (imuOk) {
    Wire.beginTransmission(imuAddr);
    Wire.write(0x10);
    Wire.write(0x40);
    Wire.endTransmission();
    imuOk = imuRead(0x28, raw, 6);  // OUTX_L_XL, 6 bytes, little-endian
  }
  char imuText[80];
  if (imuOk) {
    for (int i = 0; i < 3; i++) {
      int16_t v = (int16_t)(raw[2 * i] | (raw[2 * i + 1] << 8));
      g[i] = v * 0.000061f;  // +-2 g range: 0.061 mg per count
    }
    snprintf(imuText, sizeof(imuText), "IMU 0x%02X x %+.2f y %+.2f z %+.2f g", imuAddr, g[0], g[1], g[2]);
  } else {
    imuLost++;
    // Let go of the bus and look at each wire: with the ESP32's weak pull-down and then its weak pull-up.
    // 1/1 = the IMU's own pull-up holds the wire (wire and IMU supply fine).
    // 0/1 = the wire follows the ESP32, so nothing holds it: open wire, or the IMU has no supply.
    // 0/0 = the wire is held low: short to ground, or a chip stuck holding it.
    Wire.end();
    int lv[2][2];
    const int8_t w[2] = {IMU_SDA, IMU_SCL};
    for (int i = 0; i < 2; i++) {
      pinMode(w[i], INPUT_PULLDOWN);
      delay(2);
      lv[i][0] = digitalRead(w[i]);
      pinMode(w[i], INPUT_PULLUP);
      delay(2);
      lv[i][1] = digitalRead(w[i]);
      pinMode(w[i], INPUT);
    }
    // Nine clock pulses by hand free an IMU that was left in the middle of a byte.
    pinMode(IMU_SCL, OUTPUT_OPEN_DRAIN);
    for (int i = 0; i < 9; i++) {
      digitalWrite(IMU_SCL, LOW);
      delayMicroseconds(10);
      digitalWrite(IMU_SCL, HIGH);
      delayMicroseconds(10);
    }
    pinMode(IMU_SCL, INPUT);
    Wire.begin(IMU_SDA, IMU_SCL);
    snprintf(imuText, sizeof(imuText), "IMU NO ANSWER  SDA %d/%d  SCL %d/%d (pull-down/pull-up)",
             lv[0][0], lv[0][1], lv[1][0], lv[1][1]);
  }
  Serial.printf("brake %s | throttle %4lu mV | wheel %s | %s | lost %lu\n",
                digitalRead(PIN_BRAKE) == LOW ? "PRESSED " : "released",
                (unsigned long)analogReadMilliVolts(PIN_THROTTLE),
                digitalRead(PIN_WHEEL) == LOW ? "LOW (magnet)" : "HIGH", imuText, (unsigned long)imuLost);
}
