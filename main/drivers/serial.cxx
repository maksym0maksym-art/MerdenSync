#include "serial.h"

#include <cstring>
#include "driver/uart.h"
#include "freertos/FreeRTOS.h"

namespace serial {
void init() {
    uart_config_t config = {};

    config.baud_rate = 115200;
    config.data_bits = UART_DATA_8_BITS;
    config.parity = UART_PARITY_DISABLE;
    config.stop_bits = UART_STOP_BITS_1;
    config.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
    config.source_clk = UART_SCLK_APB;

    ESP_ERROR_CHECK(uart_param_config(UART_NUM_0, &config));

    ESP_ERROR_CHECK(uart_driver_install(
        UART_NUM_0,
        1024,
        0,
        0,
        nullptr,
        0
    ));
}

void send(const char* text) {
    uart_write_bytes(UART_NUM_0, text, std::strlen(text));
}

void flush() {
    constexpr unsigned timeoutMs = 100;
    uart_wait_tx_done(UART_NUM_0, pdMS_TO_TICKS(timeoutMs));
}

// The returned line is valid until the next call.
bool readLine(const char*& line, bool& overflow) {
    static char input[48];
    static unsigned length = 0;
    static bool tooLong = false;
    uint8_t ch;
    while (uart_read_bytes(UART_NUM_0, &ch, 1, 0) > 0) {
        if (ch == '\n') {
            input[length] = 0;
            line = input;
            overflow = tooLong;
            length = 0;
            tooLong = false;
            return true;
        }
        if (ch >= 32 && ch <= 126) {
            if (length < sizeof(input) - 1) {
                input[length++] = static_cast<char>(ch);
            } else {
                tooLong = true;
            }
        }
    }
    return false;
}
}
