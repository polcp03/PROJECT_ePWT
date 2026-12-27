#include "mode_switch.h"

// R24..R27 (39 k, 20 k, 10 k, 5.1 k) to 3.3 V against R28 (5.1 k) to ground give, for positions
// 0..9: 0, 382, 671, 919, 1115, 1289, 1430, 1559, 1650, 1751 mV. Limits are the midpoints.
static const int32_t LIMITS_MV[9] = {191, 527, 795, 1017, 1202, 1360, 1495, 1605, 1701};

uint8_t mode_from_mv(int32_t mv) {
  uint8_t p = 0;
  while (p < 9 && mv > LIMITS_MV[p]) {
    p++;
  }
  return p;
}

uint8_t mode_switch_step(ModeSwitch &m, int32_t mv) {
  uint8_t now = mode_from_mv(mv);
  if (now != m.candidate) {
    m.candidate = now;
    m.reads = 0;
  }
  if (m.reads < MODE_STABLE_READS) {
    m.reads++;
  }
  if (m.reads >= MODE_STABLE_READS) {
    m.position = m.candidate;
  }
  return m.position;
}
