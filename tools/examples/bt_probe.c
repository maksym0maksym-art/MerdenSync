// A compile/link smoke test. Only initializes local BT; no discoverable server.
#include <stdio.h>
#include "esp_err.h"
#include "nvs_flash.h"
#include "esp_bt.h"
#include "esp_bt_main.h"
#include "esp_gap_bt_api.h"
#include "esp_spp_api.h"

static void spp_event(esp_spp_cb_event_t event, esp_spp_cb_param_t *param)
{
    (void)param;
    if (event == ESP_SPP_INIT_EVT) {
        printf("MerdenSDK: SPP init event\n");
    }
}

void app_main(void)
{
    esp_err_t result = nvs_flash_init();
    if (result != ESP_OK) {
        // Never erase pre-existing NVS automatically.
        printf("NVS initialization failed: %s\n", esp_err_to_name(result));
        return;
    }
    esp_bt_controller_config_t config = BT_CONTROLLER_INIT_CONFIG_DEFAULT();
    config.mode = ESP_BT_MODE_CLASSIC_BT;
    ESP_ERROR_CHECK(esp_bt_controller_init(&config));
    ESP_ERROR_CHECK(esp_bt_controller_enable(ESP_BT_MODE_CLASSIC_BT));
    ESP_ERROR_CHECK(esp_bluedroid_init());
    ESP_ERROR_CHECK(esp_bluedroid_enable());
    ESP_ERROR_CHECK(esp_spp_register_callback(spp_event));
    ESP_ERROR_CHECK(esp_spp_init(ESP_SPP_MODE_CB));
    printf("MerdenSDK: Bluetooth init requested\n");
}
