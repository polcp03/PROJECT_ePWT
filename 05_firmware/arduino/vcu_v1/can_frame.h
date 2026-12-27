// can_frame.h - the one data type the modules share.
// can_bus produces frames, sd_log consumes them; neither knows about the other.
#pragma once
#include <stdint.h>

struct CanFrame {
  int64_t t_us;     // esp_timer time when the frame was taken from the CAN controller
  uint32_t id;      // 11 or 29 bit identifier, flags stripped
  uint8_t ext;      // 1 = extended (29 bit) id
  uint8_t dlc;      // 0..8
  uint8_t data[8];
};

// Bus health since boot. Written by the can_bus task only.
struct CanStats {
  uint32_t frames;        // frames received
  uint32_t queue_drops;   // frames lost because the RAM queue was full (SD too slow)
  uint32_t hw_overflows;  // frames lost before we could read them (controller or driver full)
  uint32_t bus_errors;    // malformed or unacknowledged bits seen on the bus
  uint32_t restarts;      // times the controller was restarted because CAN was lost
  uint32_t tx_frames;     // requests the bus acknowledged
  uint32_t tx_aborts;     // requests thrown away: not acknowledged, or too old to send
  uint8_t rx_err;         // receive error counter
  uint8_t tx_err;         // transmit error counter
  uint8_t state;          // 0 stopped, 1 running, 2 bus-off, 3 recovering
};
