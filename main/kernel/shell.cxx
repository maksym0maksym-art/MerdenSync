#include "shell.h"

#include <cstdio>
#include <cstring>
#include "drivers/led.h"
#include "drivers/serial.h"
#include "esp_system.h"
#include "esp_timer.h"

#include "../drivers/bluetooth.h"

using serial::send;

static bool stopped = false;
static uint64_t startedAt = 0;

static uint64_t millis() {
    return esp_timer_get_time() / 1000ULL;
}

static bool equals(const char* a, const char* b) {
    return strcmp(a, b) == 0;
}

static void reportStatus() {
    send("STATUS ");
    send(led::status());
    send("\n");
}

static void command(const char* input, bool overflow) {
    if (overflow) {
        send("LOG Command too long.\n");
        return;
    }

    if (equals(input, "HELLO") || equals(input, "PING")) {
        reportStatus();
    }
    else if (equals(input, "reboot")) {
        send("LOG MerdenDisplay restarting!\n");
        serial::flush();
        esp_restart();
    }
    else if (stopped) {
        send("LOG Shell stopped. Type reboot.\n");
    }
    else if (equals(input, "help")) {
        send("LOG help sysinfo uptime shutdown reboot\n");
        send("LOG led led on led off led auto\n");
    }
    else if (equals(input, "sysinfo")) {
        send("LOG ESP32-D0WD-V3 | Xtensa LX6 | 4 MB flash\n");
        send("LOG MerdenSDK Lite | ESP-IDF | UART 115200\n");
    }
    else if (equals(input, "led auto")) {
        led::blink(millis());

        send("LOG GPIO2: automatic blink\n");
        reportStatus();
    }
    else if (
        equals(input, "led") ||
        equals(input, "led on") ||
        equals(input, "led off")
    ) {
        bool next = equals(input, "led on") ||
                    (equals(input, "led") && !led::isOn());

        led::set(next);

        send(next ? "LOG GPIO2: ON\n" : "LOG GPIO2: OFF\n");
        reportStatus();
    }
    else if (equals(input, "shutdown")) {
        stopped = true;
        led::set(false);

        send("LOG Shell stopped. Type reboot.\n");
        reportStatus();
    }
    else if (equals(input, "uptime")) {
        char message[64];

        snprintf(
            message,
            sizeof(message),
            "LOG Uptime: %llu s\n",
            (unsigned long long)((millis() - startedAt) / 1000)
        );

        send(message);
    }
    else if (equals(input, "bt-status"))
    {
        bluetooth_status();
    }
    else if (*input) {
        send("LOG Unknown command. Type help.\n");
    }
}

void shell_init() {
    serial::init();
    startedAt = millis();
    led::init(startedAt);
    send("LOG MerdenDisplay started!\n");
    reportStatus();
}

void shell_update() {
    const char* line;
    bool overflow;
    while (serial::readLine(line, overflow)) {
        command(line, overflow);
    }
    led::update(millis());
}
