// calibration.h - the three throttle numbers measured on THIS board. Nothing else lives here.
//
// 0 = not measured yet. While any of them is 0 the VCU records everything but never asks for
// torque (state NOT_CAL). Same resistors as the perfboard (R16 on the pin's side
// of R17), so about 735 mV at rest and 2350 mV at full grip are expected. Expected is not measured.
//
// How to get them: sketch vcu_v1_test, commands "throttle" and "groundwire".
#pragma once
#include <stdint.h>

static const int32_t CAL_REST_MV = 0;        // grip released
static const int32_t CAL_FULL_MV = 0;        // grip fully open
static const int32_t CAL_FAULT_HIGH_MV = 0;  // above this = broken wire. Set it after "groundwire":
                                             // above full grip, below what a cut ground reads
