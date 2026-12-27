// vcu_v1_test - bring-up test of the manufactured board (VCU v1), one block at a time.
// Type a command, follow the text, read PASS or FAIL. Not the VCU: it never asks for torque.
// Order and what to have at hand: vcu-design/vcu-v1-bringup.md.
//
//   rails       what to measure with the multimeter, and why the ESP32 last restarted
//   led         the status LED and the REC button
//   sd          1 MB written, read back and compared; slowest write
//   can         the CAN controller alone, then through the transceiver (needs 120 ohm on the bus)
//   vesc        listens to the VESC for 3 s; acknowledges its frames, sends none
//   imu         identity, samples per second, gravity (board flat and still)
//   throttle    rest and full grip; prints the lines for vcu_v1/calibration.h
//   groundwire  grip with its ground wire open: could it be taken for throttle?
//   brake       count five presses
//   wheel       count the magnets of one turn
//   mode        the MODE switch, position by position
//
// Standalone on purpose: it shares no code with vcu_v1, so a bug there cannot hide here.

#include <Arduino.h>
#include <SD.h>
#include <SPI.h>
#include <driver/twai.h>

static const gpio_num_t CAN_TX = GPIO_NUM_22, CAN_RX = GPIO_NUM_21;
static const int8_t SD_SCK = 18, SD_MISO = 19, SD_MOSI = 5, SD_CS = 17;
static const int8_t IMU_SCK = 25, IMU_MISO = 27, IMU_MOSI = 26, IMU_CS = 14;
static const uint8_t PIN_IMU_INT = 13, PIN_THROTTLE = 35, PIN_BRAKE = 32, PIN_WHEEL = 34,
                     PIN_MODE = 33;
static const uint8_t PIN_LED = 2, PIN_REC = 0;

struct Reading { int32_t low, mean, high; };  // mV

static SPIClass imuSpi(HSPI);
static int32_t restMv = 0, fullMv = 0;  // measured by "throttle", used by "groundwire"

static void verdict(const char *block, bool ok) {
  Serial.printf(">>> %s %s\n", block, ok ? "PASS" : "FAIL");
}

static void waitEnter(const char *text) {
  Serial.printf("%s, then press Enter\n", text);
  while (Serial.available()) Serial.read();
  while (!Serial.available()) delay(10);
  delay(20);
  while (Serial.available()) Serial.read();
}

// ---------------------------------------------------------------- supply, LED, button

static void testRails() {
  Serial.printf("last restart reason: %d (1 = power on, 9 = supply dipped)\n", (int)esp_reset_reason());
  Serial.println("Multimeter, black probe on the 12 V GND pad:");
  Serial.println("  TP1 VIN   USB only: near 0 V.  On 12 V: input less about 0.4 V");
  Serial.println("  TP2 5 V   on 12 V: 4.75 to 5.25 V.  USB only: about 4.6 V (diode D5)");
  Serial.println("  TP3 3.3 V 3.20 to 3.40 V in both cases");
  Serial.println("PASS or FAIL is yours: the ESP32 cannot measure its own rails.");
}

static void testLed() {
  Serial.println("The LED blinks. Press REC three times within 15 s.");
  pinMode(PIN_REC, INPUT_PULLUP);
  int presses = 0;
  bool last = HIGH;
  unsigned long t0 = millis();
  while (millis() - t0 < 15000 && presses < 3) {
    digitalWrite(PIN_LED, (millis() / 200) % 2);
    bool now = digitalRead(PIN_REC);
    if (last == HIGH && now == LOW) Serial.printf("  press %d\n", ++presses);
    last = now;
    delay(30);
  }
  digitalWrite(PIN_LED, LOW);
  verdict("REC button (the LED is for your eyes)", presses == 3);
}

// ---------------------------------------------------------------- microSD

static uint8_t pattern(uint32_t i) {
  return (uint8_t)((i * 31) ^ (i >> 9));  // differs between blocks, so a repeated block shows up
}

static void testSd() {
  SD.end();
  SPI.begin(SD_SCK, SD_MISO, SD_MOSI, SD_CS);
  if (!SD.begin(SD_CS, SPI)) {
    Serial.println("no card, not FAT32, or it does not answer");
    verdict("SD", false);
    return;
  }
  static uint8_t buf[512];
  const uint32_t total = 1024UL * 1024UL;
  bool ok = true;
  uint32_t slowest = 0;
  File f = SD.open("/test.bin", FILE_WRITE);
  unsigned long t0 = millis();
  for (uint32_t at = 0; f && ok && at < total; at += sizeof(buf)) {
    for (uint32_t i = 0; i < sizeof(buf); i++) buf[i] = pattern(at + i);
    unsigned long w = millis();
    ok = f.write(buf, sizeof(buf)) == sizeof(buf);
    slowest = max<uint32_t>(slowest, millis() - w);
  }
  ok = ok && f;
  if (f) f.close();
  float rate = 1024.0f * 1000.0f / max<unsigned long>(millis() - t0, 1);

  uint32_t wrong = 0, readBack = 0;
  f = SD.open("/test.bin", FILE_READ);
  while (f && f.available()) {
    int n = f.read(buf, sizeof(buf));
    if (n <= 0) break;
    for (int i = 0; i < n; i++) wrong += buf[i] != pattern(readBack + i);
    readBack += n;
  }
  if (f) f.close();
  SD.remove("/test.bin");
  Serial.printf("card %llu MB | %.0f kB/s | slowest write %lu ms | read back %lu of %lu bytes, %lu wrong\n",
                SD.cardSize() / (1024ULL * 1024ULL), rate, (unsigned long)slowest,
                (unsigned long)readBack, (unsigned long)total, (unsigned long)wrong);
  Serial.println("needed: 0 wrong, >= 100 kB/s (the log is about 40), slowest <= 1000 ms (the queues hold 2.4 s)");
  verdict("SD", ok && wrong == 0 && readBack == total && rate >= 100 && slowest <= 1000);
}

// ---------------------------------------------------------------- CAN

static bool canStart(gpio_num_t rx, twai_mode_t mode) {
  twai_general_config_t g = TWAI_GENERAL_CONFIG_DEFAULT(CAN_TX, rx, mode);
  g.rx_queue_len = 64;
  twai_timing_config_t t = TWAI_TIMING_CONFIG_500KBITS();
  twai_filter_config_t f = TWAI_FILTER_CONFIG_ACCEPT_ALL();
  if (twai_driver_install(&g, &t, &f) != ESP_OK) return false;
  if (twai_start() == ESP_OK) return true;
  twai_driver_uninstall();
  return false;
}

static void canEnd() {
  twai_stop();  // refused if the bus is off; uninstall works in both cases
  twai_driver_uninstall();
}

// 100 frames sent to itself, no other node needed. Returns how many came back intact.
static int selfTest(gpio_num_t rx) {
  if (!canStart(rx, TWAI_MODE_NO_ACK)) return -1;
  int good = 0;
  for (uint8_t i = 0; i < 100; i++) {
    twai_message_t tx = {};
    tx.self = 1;
    tx.ss = 1;
    tx.identifier = 0x123;
    tx.data_length_code = 4;
    tx.data[0] = i;
    tx.data[1] = (uint8_t)~i;
    tx.data[2] = 0xA5;
    tx.data[3] = 0x5A;
    twai_message_t back;
    if (twai_transmit(&tx, pdMS_TO_TICKS(10)) == ESP_OK && twai_receive(&back, pdMS_TO_TICKS(10)) == ESP_OK &&
        back.identifier == 0x123 && back.data_length_code == 4 && memcmp(back.data, tx.data, 4) == 0) {
      good++;
    }
  }
  canEnd();
  return good;
}

static void testCan() {
  int inside = selfTest(CAN_TX);  // listening on its own output pin: the transceiver plays no part
  Serial.printf("controller alone: %d of 100 frames back\n", inside);
  verdict("CAN controller", inside == 100);
  waitEnter("VESC switched off. 120 ohm between CANH and CANL (a resistor, or the VESC cable if it is terminated)");
  int outside = selfTest(CAN_RX);
  Serial.printf("through the transceiver: %d of 100 frames back\n", outside);
  if (inside == 100 && outside < 100) {
    Serial.println("controller fine, so look at: the 120 ohm, U6, R9 / JP1, a short between CANH and CANL");
  }
  verdict("CAN transceiver", outside == 100);
}

static void testVesc() {
  Serial.println("listening for 3 s; no message is sent");
  // Normal mode, not listen-only: with two nodes on the bus, if this one does not acknowledge,
  // nobody does, and the VESC repeats the same frame for ever.
  if (!canStart(CAN_RX, TWAI_MODE_NORMAL)) {
    verdict("VESC", false);
    return;
  }
  uint32_t frames = 0, status1 = 0;
  unsigned long t0 = millis();
  while (millis() - t0 < 3000) {
    twai_message_t m;
    if (twai_receive(&m, pdMS_TO_TICKS(10)) == ESP_OK) {
      frames++;
      if (m.extd && m.identifier == ((9UL << 8) | 15)) status1++;
    }
  }
  twai_status_info_t st = {};
  twai_get_status_info(&st);
  canEnd();
  Serial.printf("%lu frames, %lu of them status 1, %lu bus errors, %lu lost\n", (unsigned long)frames,
                (unsigned long)status1, (unsigned long)st.bus_error_count,
                (unsigned long)(st.rx_missed_count + st.rx_overrun_count));
  Serial.println("needed: 800 to 900 frames (285 per second on 10 Dec), 0 errors, 0 lost");
  Serial.println("0 frames, 0 errors: VESC off or a wire open. Many errors: CANH / CANL swapped, or no 120 ohm");
  verdict("VESC", frames >= 800 && frames <= 900 && status1 > 0 && st.bus_error_count == 0 &&
                  st.rx_missed_count + st.rx_overrun_count == 0);
}

// ---------------------------------------------------------------- IMU

static volatile uint32_t imuEdges = 0;
static void IRAM_ATTR onImu() { imuEdges = imuEdges + 1; }

static void imuRead(uint8_t reg, uint8_t *buf, uint8_t n) {
  imuSpi.beginTransaction(SPISettings(4000000, MSBFIRST, SPI_MODE3));
  digitalWrite(IMU_CS, LOW);
  imuSpi.transfer(reg | 0x80);
  for (uint8_t i = 0; i < n; i++) buf[i] = imuSpi.transfer(0);
  digitalWrite(IMU_CS, HIGH);
  imuSpi.endTransaction();
}

static void imuWrite(uint8_t reg, uint8_t value) {
  imuSpi.beginTransaction(SPISettings(4000000, MSBFIRST, SPI_MODE3));
  digitalWrite(IMU_CS, LOW);
  imuSpi.transfer(reg);
  imuSpi.transfer(value);
  digitalWrite(IMU_CS, HIGH);
  imuSpi.endTransaction();
}

static void testImu() {
  uint8_t who = 0;
  imuRead(0x0F, &who, 1);
  Serial.printf("identity 0x%02X (LSM6DSO: 0x6C; 0x00 or 0xFF: nobody answers)\n", who);
  if (who != 0x6C) {
    verdict("IMU", false);
    return;
  }
  imuWrite(0x12, 0x01);  // reset
  delay(2);
  imuWrite(0x12, 0x44);
  imuWrite(0x13, 0x04);
  imuWrite(0x18, 0xE2);
  imuWrite(0x0D, 0x01);  // INT1 = acceleration ready
  imuWrite(0x11, 0x64);  // gyro 416 Hz, +-500 deg/s
  imuWrite(0x10, 0x6C);  // acceleration 416 Hz, +-8 g
  waitEnter("board flat and still");
  delay(200);

  double sum[3] = {0, 0, 0};
  float gyroPeak = 0;
  uint32_t n = 0;
  uint8_t r[12];
  imuRead(0x22, r, sizeof(r));  // empties an old sample so the first edge is not missed
  imuEdges = 0;
  attachInterrupt(digitalPinToInterrupt(PIN_IMU_INT), onImu, RISING);
  unsigned long t0 = millis();
  while (millis() - t0 < 3000) {
    uint8_t status = 0;
    imuRead(0x1E, &status, 1);
    if (!(status & 0x01)) {
      delayMicroseconds(200);
      continue;
    }
    imuRead(0x22, r, sizeof(r));
    n++;
    for (int i = 0; i < 3; i++) {
      gyroPeak = max(gyroPeak, fabsf((int16_t)(r[2 * i] | (r[2 * i + 1] << 8)) * 0.0175f));
      sum[i] += (int16_t)(r[6 + 2 * i] | (r[7 + 2 * i] << 8)) * 0.000244;
    }
  }
  detachInterrupt(digitalPinToInterrupt(PIN_IMU_INT));
  uint32_t edges = imuEdges;
  if (n == 0) {
    Serial.println("identity right but no samples");
    verdict("IMU", false);
    return;
  }
  float x = sum[0] / n, y = sum[1] / n, z = sum[2] / n;
  float g = sqrtf(x * x + y * y + z * z);
  Serial.printf("%.0f samples/s | INT1 %.0f edges/s | x %+.3f y %+.3f z %+.3f g | total %.3f g | gyro peak %.1f deg/s\n",
                n / 3.0f, edges / 3.0f, x, y, z, g, gyroPeak);
  Serial.println("needed: >= 200 samples/s, INT1 within 5 % of that, total 0.970 to 1.030 g, gyro peak < 15 deg/s");
  bool intOk = edges > n * 0.95f && edges < n * 1.05f;
  verdict("IMU", n / 3.0f >= 200 && intOk && fabsf(g - 1.0f) <= 0.03f && gyroPeak < 15);
}

// ---------------------------------------------------------------- throttle

static int32_t throttleMv() {
  uint32_t sum = 0;
  for (int i = 0; i < 32; i++) sum += analogReadMilliVolts(PIN_THROTTLE);
  return (int32_t)(sum / 32);
}

static Reading watch(unsigned long ms) {
  Reading r = {INT32_MAX, 0, INT32_MIN};
  int64_t sum = 0;
  int32_t n = 0;
  for (unsigned long t0 = millis(); millis() - t0 < ms; n++) {
    int32_t mv = throttleMv();
    r.low = min(r.low, mv);
    r.high = max(r.high, mv);
    sum += mv;
    delay(5);
  }
  r.mean = (int32_t)(sum / max<int32_t>(n, 1));
  return r;
}

static void testThrottle() {
  waitEnter("grip released");
  Reading rest = watch(3000);
  Serial.printf("rest: %ld mV (%ld to %ld)\n", (long)rest.mean, (long)rest.low, (long)rest.high);
  waitEnter("grip fully open and held");
  Reading full = watch(3000);
  Serial.printf("full: %ld mV (%ld to %ld)\n", (long)full.mean, (long)full.low, (long)full.high);
  waitEnter("grip unplugged from J4");
  Reading open = watch(1000);
  Serial.printf("unplugged: %ld mV (must be below %ld)\n", (long)open.high, (long)rest.mean - 200);

  bool ok = rest.mean >= 640 && rest.mean <= 840 && full.mean >= 2180 && full.mean <= 2460 &&
            rest.high - rest.low <= 50 && full.high - full.low <= 50 && open.high < rest.mean - 200;
  Serial.println("needed: rest 640 to 840, full 2180 to 2460 (about 735 and 2350 expected), each steady within 50 mV");
  if (ok) {
    restMv = rest.mean;
    fullMv = full.mean;
    Serial.println("for vcu_v1/calibration.h:");
    Serial.printf("  CAL_REST_MV = %ld;\n  CAL_FULL_MV = %ld;\n", (long)restMv, (long)fullMv);
    Serial.println("plug the grip back in; next: groundwire");
  }
  verdict("THROTTLE", ok);
}

static void testGroundWire() {
  if (restMv == 0) {
    Serial.println("run \"throttle\" first, in this same session");
    return;
  }
  // Any reading the VCU could take for a grip position is dangerous, with 100 mV to spare on top.
  int32_t low = restMv - 200, high = fullMv + 200;
  Serial.println("MOTOR DISCONNECTED, USB power. Open ONLY the grip's ground wire.");
  bool ok = true;
  int32_t lowestHigh = INT32_MAX;
  const char *steps[2] = {"ground wire open, grip released", "ground wire open, grip fully open and held"};
  for (const char *s : steps) {
    waitEnter(s);
    Reading r = watch(5000);
    Serial.printf("%s: %ld to %ld mV\n", s, (long)r.low, (long)r.high);
    bool dead = r.high < low;
    bool above = r.low > high;
    if (above) lowestHigh = min(lowestHigh, r.low);
    ok = ok && (dead || above);
  }
  Serial.printf("needed in both: all below %ld mV or all above %ld mV\n", (long)low, (long)high);
  if (ok) {
    // Half way between full grip and the broken wire; 200 mV above full if it reads near 0.
    int32_t limit = lowestHigh == INT32_MAX ? fullMv + 200 : (fullMv + lowestHigh) / 2;
    Serial.printf("for vcu_v1/calibration.h:\n  CAL_FAULT_HIGH_MV = %ld;\n", (long)limit);
  } else {
    Serial.println("A broken ground wire would be taken for throttle. Do NOT lower the limit below full grip:");
    Serial.println("see \"Throttle ground wire broken\" in vcu-v1-pcb.md. While CAL_FAULT_HIGH_MV is 0 the VCU never gives torque.");
    Serial.printf("If that risk is accepted: CAL_FAULT_HIGH_MV = %ld still catches the signal shorted to 3.3 V (about 3000 mV)\n",
                  (long)fullMv + 300);
  }
  verdict("GROUND WIRE", ok);
}

// ---------------------------------------------------------------- brake, wheel

static void testBrake() {
  Serial.println("Press and release the front brake exactly five times. 20 s, or Enter to finish.");
  while (Serial.available()) Serial.read();
  int presses = 0;
  bool stable = digitalRead(PIN_BRAKE);
  bool startedReleased = stable == HIGH;
  int same = 0;
  for (unsigned long t0 = millis(); millis() - t0 < 20000 && !Serial.available();) {
    bool now = digitalRead(PIN_BRAKE);
    same = now == stable ? 0 : same + 1;
    if (same >= 4) {  // 20 ms in the new position
      stable = now;
      same = 0;
      if (stable == LOW) Serial.printf("  press %d\n", ++presses);
    }
    delay(5);
  }
  if (!startedReleased) Serial.println("it read \"pressed\" before you touched it");
  verdict("BRAKE", presses == 5 && startedReleased && stable == HIGH);
}

static volatile uint32_t magnets = 0, tooClose = 0;
static volatile int64_t lastMagnet = 0;
static void IRAM_ATTR onWheel() {
  int64_t now = esp_timer_get_time();
  if (now - lastMagnet < 1000) {
    tooClose = tooClose + 1;
    return;
  }
  lastMagnet = now;
  magnets = magnets + 1;
}

static void testWheel() {
  attachInterrupt(digitalPinToInterrupt(PIN_WHEEL), onWheel, FALLING);
  waitEnter("wheel still, between two magnets");
  magnets = 0;
  tooClose = 0;
  delay(5000);
  uint32_t still = magnets + tooClose;
  Serial.printf("still for 5 s: %lu counts (needed 0)\n", (unsigned long)still);
  magnets = 0;
  tooClose = 0;
  waitEnter("turn the front wheel exactly one turn by hand");
  uint32_t turn = magnets, bad = tooClose;
  detachInterrupt(digitalPinToInterrupt(PIN_WHEEL));
  Serial.printf("one turn: %lu magnets (needed 10), %lu impossible edges (needed 0)\n",
                (unsigned long)turn, (unsigned long)bad);
  verdict("WHEEL", still == 0 && turn == 10 && bad == 0);
}

// ----------------------------------------------------------------

static void testMode() {
  // 3.3 V x G / (G + 1/5.1k), G = the sum of 1/39k, 1/20k, 1/10k and 1/5.1k for the closed contacts
  static const int32_t EXPECTED[10] = {0, 382, 671, 919, 1115, 1289, 1430, 1559, 1650, 1751};
  bool ok = true;
  for (int p = 0; p < 10; p++) {
    char text[40];
    snprintf(text, sizeof(text), "MODE switch at %d", p);
    waitEnter(text);
    int32_t sum = 0;
    for (int i = 0; i < 64; i++) sum += analogReadMilliVolts(PIN_MODE);
    int32_t mv = sum / 64;
    int nearest = 0;
    for (int k = 1; k < 10; k++) {
      if (abs(mv - EXPECTED[k]) < abs(mv - EXPECTED[nearest])) nearest = k;
    }
    // 142 mV is what the ESP32 reads at 0 V on this input range
    bool good = nearest == p && (p == 0 ? mv < 160 : abs(mv - EXPECTED[p]) <= 35);
    Serial.printf("  %d: %ld mV, expected %ld %s\n", p, (long)mv, (long)EXPECTED[p], good ? "" : "<-- wrong");
    ok = ok && good;
  }
  verdict("MODE", ok);
}

static const struct { const char *name; void (*run)(); } TESTS[] = {
  {"rails", testRails}, {"led", testLed}, {"sd", testSd}, {"can", testCan}, {"vesc", testVesc},
  {"imu", testImu}, {"throttle", testThrottle}, {"groundwire", testGroundWire},
  {"brake", testBrake}, {"wheel", testWheel}, {"mode", testMode},
};

static void help() {
  Serial.print("commands:");
  for (const auto &t : TESTS) Serial.printf(" %s", t.name);
  Serial.println();
}

void setup() {
  Serial.begin(115200);
  delay(500);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BRAKE, INPUT_PULLUP);
  pinMode(PIN_WHEEL, INPUT);
  pinMode(PIN_IMU_INT, INPUT_PULLDOWN);
  pinMode(IMU_CS, OUTPUT);
  digitalWrite(IMU_CS, HIGH);
  imuSpi.begin(IMU_SCK, IMU_MISO, IMU_MOSI, -1);
  analogReadResolution(12);
  analogSetPinAttenuation(PIN_THROTTLE, ADC_11db);
  Serial.println("\n=== vcu_v1_test ===");
  help();
}

void loop() {
  if (!Serial.available()) {
    delay(10);
    return;
  }
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  if (cmd.length() == 0) return;
  for (const auto &t : TESTS) {
    if (cmd == t.name) {
      Serial.printf("\n--- %s ---\n", t.name);
      t.run();
      return;
    }
  }
  help();
}
