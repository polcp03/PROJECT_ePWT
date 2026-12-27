// control - the operator interface: one button to start/stop, one LED to show the state.
// Board v1: button REC (GPIO 0) and red LED (GPIO 2).
//   idle       one short blink every 2 s      idle, with a trouble code    two short blinks
//   recording  steady on                      recording, with a code       on, off half a second
//   SD error   fast blink
#pragma once

enum class LedMode { Idle, IdleCode, Recording, RecordingCode, Error };

void control_begin();
bool control_pressed();          // true once per press, debounced
void control_led(LedMode mode);  // call every loop; it handles the blinking
