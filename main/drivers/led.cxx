#include "led.h"
#include "driver/gpio.h"

namespace led {
static constexpr gpio_num_t ledPin = GPIO_NUM_2;
static constexpr uint64_t halfPeriodMs = 500;
static bool automatic = false;
static bool lit = false;
static uint64_t lastChange = 0;

static void apply(bool on) {
    lit = on;
    gpio_set_level(ledPin, on ? 1 : 0);
}

void init(uint64_t now) {
    gpio_reset_pin(ledPin);
    gpio_set_direction(ledPin, GPIO_MODE_OUTPUT);
    blink(now);
}

void set(bool on) {
    automatic = false;
    apply(on);
}

void blink(uint64_t now) {
    automatic = true;
    lastChange = now;
    apply(true);
}

void update(uint64_t now) {
    if (automatic && now - lastChange >= halfPeriodMs) {
        lastChange = now;
        apply(!lit);
    }
}

bool isOn() {
    return lit;
}

const char* status() {
    return automatic ? "AUTO" : lit ? "ON" : "OFF";
}
}
