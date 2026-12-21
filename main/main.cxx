#include "drivers/bluetooth.h"
#include "kernel/shell.h"

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"


extern "C" void app_main() {
    shell_init();
    ESP_ERROR_CHECK(bluetooth_init());

    while (true) {
        shell_update();
        vTaskDelay(1);
    }
}