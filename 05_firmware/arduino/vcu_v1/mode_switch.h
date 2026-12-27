// mode_switch - which position the MODE rotary switch (SW3) is in. Pure logic: millivolts in,
// position out, so it can be tested on the PC.
//
// Contract:
//   in     GPIO 33 in mV, once every 10 ms
//   out    position 0..9, as printed on the switch. It changes only after the new position has
//          been read for 300 ms in a row, so turning the shaft never shows a position in between
//   fault  a broken contact or a missing switch reads 0 mV = position 0
//   It decides nothing: today the position is only recorded. 0 = off, 1..3 = launch modes to come,
//   4..9 free. Whoever uses it must latch it with the grip at rest, never while riding.
#pragma once
#include <stdint.h>

static const uint16_t MODE_STABLE_READS = 30;  // 30 x 10 ms

struct ModeSwitch {
  uint8_t position = 0;
  uint8_t candidate = 0;
  uint16_t reads = 0;
};

uint8_t mode_from_mv(int32_t mv);                      // nearest position, no filter
uint8_t mode_switch_step(ModeSwitch &m, int32_t mv);   // filtered position
