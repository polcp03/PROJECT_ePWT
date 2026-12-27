// can_bus - owns the ESP32's own CAN controller (TWAI), TX GPIO 22, RX GPIO 21, 500 kbit/s.
// Reads every frame into a RAM queue, keeps the newest frame of a few watched ids, and sends
// the newest frame handed to can_bus_send(). Own task on core 0. Same interface as in `vcu`.
//
// Contract (agreed with Pol, 2026-12-22):
//   lost   on ANY loss of CAN the controller is restarted, again and again, without giving up.
//          Loss = bus-off, a frame stuck for 50 ms, or nothing received for 500 ms.
//          (11 Dec: CAN was lost and nothing restarted it. The transmit error counter was 0,
//          so watching for bus-off alone would have missed it.)
//   back   frames flow again within 1 s of the bus being healthy
//   torque not decided here: vcu_logic cuts to 0 % and wants the grip at rest before re-arming
//   test   wheels in the air: 10 of 10 with the cable unplugged and plugged back, and 10 of 10
//          with CANH and CANL touched together (only that one provokes a bus-off)
#pragma once
#include "can_frame.h"

bool can_bus_begin();                 // false only if the driver cannot be installed
bool can_bus_pop(CanFrame &frame);    // non-blocking; false when the queue is empty
CanStats can_bus_stats();

// Transmit, extended id. One mailbox and the newest wins; a frame older than 50 ms is never
// sent, so an old current request can never leave the board late. Returns at once.
void can_bus_send(uint32_t ext_id, const uint8_t *data, uint8_t len);

// Newest frame with a given extended id, without waiting for the queue to be read.
int can_bus_watch(uint32_t ext_id);              // a slot number, or -1 when all 4 are taken
bool can_bus_latest(int slot, CanFrame &frame);  // false until the first one has arrived
