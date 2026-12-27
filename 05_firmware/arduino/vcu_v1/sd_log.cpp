#include "sd_log.h"
#include <SD.h>
#include <SPI.h>

// Board v1, socket J9. Same pins as the perfboard.
static const int8_t PIN_SCK = 18;
static const int8_t PIN_MISO = 19;
static const int8_t PIN_MOSI = 5;
static const int8_t PIN_CS = 17;

static File file;
static char fileName[24] = "";
static int64_t t0 = 0;
static char bootLine[48] = "";

bool sd_log_begin() {
  SD.end();  // forget a card that was pulled out, or begin() would return without looking
  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_CS);
  return SD.begin(PIN_CS, SPI);
}

// One line per boot in /boot.txt, so restarts in the field leave a trace.
void sd_log_boot(const char *reason) {
  int n = 1;
  File f = SD.open("/boot.txt", FILE_READ);
  if (f) {
    while (f.available()) {
      if (f.read() == '\n') n++;
    }
    f.close();
  }
  snprintf(bootLine, sizeof(bootLine), "#boot,%d,%s", n, reason);
  f = SD.open("/boot.txt", FILE_APPEND);
  if (f) {
    f.println(bootLine + 1);  // without the '#'
    f.close();
  }
}

// Next number = highest existing log_NNN.csv + 1, so old recordings are never overwritten.
static int nextLogNumber() {
  int highest = 0;
  File root = SD.open("/");
  for (File f = root.openNextFile(); f; f = root.openNextFile()) {
    int n = 0;
    if (sscanf(f.name(), "log_%d.csv", &n) == 1 && n > highest) {
      highest = n;
    }
    f.close();
  }
  root.close();
  return highest + 1;
}

bool sd_log_open() {
  snprintf(fileName, sizeof(fileName), "/log_%03d.csv", nextLogNumber());
  file = SD.open(fileName, FILE_WRITE);
  if (!file) {
    return false;
  }
  if (bootLine[0]) {
    file.println(bootLine);
  }
  file.printf("#imuscale,%.6f,%.4f\n", IMU_G_PER_COUNT, IMU_DPS_PER_COUNT);
  file.println("t_us,id,ext,dlc,d0,d1,d2,d3,d4,d5,d6,d7");
  t0 = esp_timer_get_time();
  return true;
}

bool sd_log_frame(const CanFrame &f) {
  // Frames queued while the file was being opened belong to before the recording.
  if (f.t_us < t0) {
    return true;
  }
  char line[80];
  int n = snprintf(line, sizeof(line), "%lld,%lX,%u,%u",
                   (long long)(f.t_us - t0), (unsigned long)f.id, f.ext, f.dlc);
  for (uint8_t i = 0; i < 8; i++) {
    if (i < f.dlc) {
      n += snprintf(line + n, sizeof(line) - n, ",%02X", f.data[i]);
    } else {
      n += snprintf(line + n, sizeof(line) - n, ",");
    }
  }
  line[n++] = '\n';
  return file.write((const uint8_t *)line, n) == (size_t)n;
}

void sd_log_stats(const CanStats &s, int64_t t_us) {
  file.printf("#stat,%lld,%lu,%lu,%lu,%u,%u,%lu,%lu,%u\n", (long long)(t_us - t0),
              (unsigned long)s.frames, (unsigned long)s.queue_drops,
              (unsigned long)s.hw_overflows, s.rx_err, s.tx_err,
              (unsigned long)s.bus_errors, (unsigned long)s.restarts, s.state);
}

// Same clock and same file as the CAN frames, so wheel speed and VESC data line up.
bool sd_log_wheel(int64_t t_us) {
  if (t_us < t0) {
    return true;
  }
  char line[32];
  int n = snprintf(line, sizeof(line), "#wheel,%lld\n", (long long)(t_us - t0));
  return file.write((const uint8_t *)line, n) == (size_t)n;
}

void sd_log_wheel_stats(uint32_t pulses, uint32_t rejected, uint32_t queue_drops, int64_t t_us) {
  file.printf("#wstat,%lld,%lu,%lu,%lu\n", (long long)(t_us - t0), (unsigned long)pulses,
              (unsigned long)rejected, (unsigned long)queue_drops);
}

// Same clock and same file again: the request lines up with what the VESC did with it.
bool sd_log_vcu(int64_t t_us, int32_t throttle_mv, uint8_t brake, uint8_t state, int32_t request_e5,
                uint32_t wheel, uint8_t codes, uint8_t mode) {
  if (t_us < t0) {
    return true;
  }
  char line[80];
  int n = snprintf(line, sizeof(line), "#vcu,%lld,%ld,%u,%u,%ld,%lu,%02X,%u\n", (long long)(t_us - t0),
                   (long)throttle_mv, brake, state, (long)request_e5, (unsigned long)wheel, codes, mode);
  return file.write((const uint8_t *)line, n) == (size_t)n;
}

void sd_log_vcu_stats(int64_t t_us, uint32_t cycles, uint32_t late, uint32_t can_losses,
                      uint32_t queue_drops, uint32_t tx_frames, uint32_t tx_aborts) {
  file.printf("#vstat,%lld,%lu,%lu,%lu,%lu,%lu,%lu\n", (long long)(t_us - t0),
              (unsigned long)cycles, (unsigned long)late, (unsigned long)can_losses,
              (unsigned long)queue_drops, (unsigned long)tx_frames,
              (unsigned long)tx_aborts);
}

bool sd_log_imu(const ImuSample &s) {
  if (s.t_us < t0) {
    return true;
  }
  char line[80];
  int n = snprintf(line, sizeof(line), "#imu,%lld,%d,%d,%d,%d,%d,%d\n", (long long)(s.t_us - t0),
                   s.gyro[0], s.gyro[1], s.gyro[2], s.acc[0], s.acc[1], s.acc[2]);
  return file.write((const uint8_t *)line, n) == (size_t)n;
}

void sd_log_imu_stats(const ImuStats &s, int64_t t_us) {
  file.printf("#istat,%lld,%lu,%lu,%lu,%lu\n", (long long)(t_us - t0), (unsigned long)s.samples,
              (unsigned long)s.queue_drops, (unsigned long)s.bad_reads, (unsigned long)s.restarts);
}

bool sd_log_dtc(int64_t t_us, const char *name, bool active) {
  if (t_us < t0) {
    return true;
  }
  char line[48];
  int n = snprintf(line, sizeof(line), "#dtc,%lld,%s,%d\n", (long long)(t_us - t0), name, active ? 1 : 0);
  return file.write((const uint8_t *)line, n) == (size_t)n;
}

void sd_log_flush() {
  file.flush();
}

void sd_log_close() {
  file.close();
}

const char *sd_log_name() {
  return fileName;
}

void sd_log_list(Stream &out) {
  File root = SD.open("/");
  for (File f = root.openNextFile(); f; f = root.openNextFile()) {
    out.printf("%s\t%lu bytes\n", f.name(), (unsigned long)f.size());
    f.close();
  }
  root.close();
}

void sd_log_dump(const char *name, Stream &out) {
  char path[32];
  snprintf(path, sizeof(path), "%s%s", name[0] == '/' ? "" : "/", name);
  File f = SD.open(path, FILE_READ);
  if (!f) {
    out.printf("cannot open %s\n", path);
    return;
  }
  uint8_t buf[512];
  while (f.available()) {
    int n = f.read(buf, sizeof(buf));
    out.write(buf, n);
  }
  f.close();
  out.println("--- end of file ---");
}
