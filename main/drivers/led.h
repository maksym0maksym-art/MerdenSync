#pragma once

#include <stdint.h>

namespace led {
void init(uint64_t now);
void set(bool on);
void blink(uint64_t now);
void update(uint64_t now);
bool isOn();
const char* status();
}
