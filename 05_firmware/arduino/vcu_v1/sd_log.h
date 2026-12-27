// sd_log - owns the microSD. One CSV file per recording: /log_001.csv, /log_002.csv...
// Stores raw frames; decoding happens on the PC, so a new CAN node never changes this module.
//
// File format:
//   #boot,<n>,<reset reason>                       why the ESP32 last restarted
//   t_us,id,ext,dlc,d0,d1,d2,d3,d4,d5,d6,d7      t_us since recording start, id and data in hex
//   #stat,t_us,frames,queue_drops,hw_overflows,rx_err,tx_err,bus_errors,restarts,state
//                                                  once per second. state: 1 running, 2 bus-off
//   #wheel,t_us                                    one line per magnet on the front wheel
//   #wstat,t_us,pulses,rejected,queue_drops         wheel sensor health, once per second
//   #imu,t_us,gx,gy,gz,ax,ay,az                    raw counts, about 416 per second
//   #imuscale,g_per_count,dps_per_count            once, in the header
//   #istat,t_us,samples,queue_drops,bad_reads,restarts    IMU health, once per second
//   #dtc,t_us,name,1|0                             a trouble code appears / clears (dtc.h)
//   #vcu,t_us,throttle_mV,brake,state,request,wheel,codes,mode
//                                                  what the VCU read and asked, 50 per second
//                                                  brake: 1 = front brake pressed (recorded only)
//                                                  state: 0 waiting for rest, 1 armed, 2 fault, 3 not calibrated
//                                                  wheel: magnets since boot. codes: hex, dtc.h
//                                                  mode: MODE switch position 0..9 (recorded only)
//                                                  request: 100000 = 100 % of the VESC's Motor Current Max
//   #vstat,t_us,cycles,late,can_losses,queue_drops,tx_frames,tx_aborts
//                                                  VCU and transmit health, once per second
// pandas: read_csv(path, comment='#') skips the # lines, so the CAN part reads as before.
#pragma once
#include <Stream.h>
#include "can_frame.h"
#include "imu_rx.h"

bool sd_log_begin();                    // false if no card or not FAT32
void sd_log_boot(const char *reason);   // appends to /boot.txt; also goes into each log header
bool sd_log_open();                     // opens the next free log_NNN.csv
bool sd_log_frame(const CanFrame &f);   // false if the write failed (card removed, full)
void sd_log_stats(const CanStats &s, int64_t t_us);
bool sd_log_wheel(int64_t t_us);        // one magnet; t_us is esp_timer time, like CanFrame
void sd_log_wheel_stats(uint32_t pulses, uint32_t rejected, uint32_t queue_drops, int64_t t_us);
bool sd_log_vcu(int64_t t_us, int32_t throttle_mv, uint8_t brake, uint8_t state, int32_t request_e5,
                uint32_t wheel, uint8_t codes, uint8_t mode);
bool sd_log_imu(const ImuSample &s);
void sd_log_imu_stats(const ImuStats &s, int64_t t_us);
bool sd_log_dtc(int64_t t_us, const char *name, bool active);
void sd_log_vcu_stats(int64_t t_us, uint32_t cycles, uint32_t late, uint32_t can_losses,
                      uint32_t queue_drops, uint32_t tx_frames, uint32_t tx_aborts);
void sd_log_flush();                    // what has been flushed survives a power cut
void sd_log_close();
const char *sd_log_name();

void sd_log_list(Stream &out);
void sd_log_dump(const char *name, Stream &out);
