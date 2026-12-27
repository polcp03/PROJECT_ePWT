// vesc_can - the VESC's CAN messages that the VCU uses. Pure: bytes in, numbers out.
// Extended id = (packet << 8) | VESC id. Every value is big-endian: most significant byte first.
#pragma once
#include <stdint.h>

static const uint8_t VESC_ID = 15;
static const uint8_t VESC_PKT_SET_CURRENT_REL = 10;  // int32 = share of Motor Current Max x 100000
static const uint8_t VESC_PKT_STATUS_1 = 9;     // erpm, motor current, duty
static const uint8_t VESC_PKT_STATUS_4 = 16;    // FET temperature, motor temperature, battery current

static inline uint32_t vesc_ext_id(uint8_t packet) {
  return ((uint32_t)packet << 8) | VESC_ID;
}

static inline int32_t vesc_be32(const uint8_t *b) {
  return (int32_t)(((uint32_t)b[0] << 24) | ((uint32_t)b[1] << 16) | ((uint32_t)b[2] << 8) | b[3]);
}

static inline int16_t vesc_be16(const uint8_t *b) {
  return (int16_t)(((uint16_t)b[0] << 8) | b[1]);
}

struct VescStatus1 {
  int32_t erpm;    // electrical rpm = mechanical rpm x pole pairs (3)
  float motor_a;   // motor current, A
};

struct VescStatus4 {
  float temp_fet_c;
  float temp_motor_c;
  float battery_a;  // current taken from the pack, A
};

static inline VescStatus1 vesc_decode_status1(const uint8_t *d) {
  VescStatus1 s;
  s.erpm = vesc_be32(&d[0]);
  s.motor_a = vesc_be16(&d[4]) / 10.0f;
  return s;
}

static inline VescStatus4 vesc_decode_status4(const uint8_t *d) {
  VescStatus4 s;
  s.temp_fet_c = vesc_be16(&d[0]) / 10.0f;
  s.temp_motor_c = vesc_be16(&d[2]) / 10.0f;
  s.battery_a = vesc_be16(&d[4]) / 10.0f;
  return s;
}

// Relative current: 100000 = 100 % of the VESC's own Motor Current Max (comm_can.c reads it
// with buffer_get_float32(data, 1e5)). The VESC keeps its limits; the VCU only says how much.
static inline void vesc_encode_set_current_rel(int32_t e5, uint8_t *out4) {
  out4[0] = (uint8_t)(e5 >> 24);
  out4[1] = (uint8_t)(e5 >> 16);
  out4[2] = (uint8_t)(e5 >> 8);
  out4[3] = (uint8_t)e5;
}
