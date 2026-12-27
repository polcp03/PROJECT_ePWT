// can_bus - owns the MCP2515. Reads every frame on the bus into a RAM queue, keeps the
// newest frame of a few watched ids, and sends the newest frame handed to can_bus_send().
// Runs as its own task on core 0, so a slow SD write on core 1 cannot make it miss frames.
// That task is the only code that talks to the chip: everyone else leaves a request here.
#pragma once
#include "can_frame.h"

bool can_bus_begin();                 // false if the MCP2515 does not answer over SPI
bool can_bus_pop(CanFrame &frame);    // non-blocking; false when the queue is empty
CanStats can_bus_stats();

// Transmit, extended id. One mailbox and the newest wins: a frame the bus has not taken
// when the next one arrives is thrown away, and a frame older than 50 ms is never sent.
// So an old current request can never leave the board late. Returns at once.
void can_bus_send(uint32_t ext_id, const uint8_t *data, uint8_t len);

// Newest frame with a given extended id, without waiting for the queue to be read.
int can_bus_watch(uint32_t ext_id);              // a slot number, or -1 when all 4 are taken
bool can_bus_latest(int slot, CanFrame &frame);  // false until the first one has arrived
