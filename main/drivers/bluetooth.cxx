//імпорт основ
#include "bluetooth.h"
#include "esp_bt.h"
#include "esp_bt_main.h"
#include "nvs_flash.h"
#include "esp_check.h"

//імпорт компонентів для видимості єспішки
#include "esp_bt_device.h"
#include "esp_gap_bt_api.h"

//ініціалізація
esp_err_t bluetooth_init()
{
    ESP_RETURN_ON_ERROR(nvs_flash_init(), "BT", "NVS init failed");
    esp_bt_controller_config_t cfg =  BT_CONTROLLER_INIT_CONFIG_DEFAULT();
    cfg.mode = ESP_BT_MODE_CLASSIC_BT;
    ESP_RETURN_ON_ERROR(
        esp_bt_controller_init(&cfg), 
        "BT", 
        "Controller init failed"
    );
    ESP_RETURN_ON_ERROR(
        esp_bt_controller_enable(ESP_BT_MODE_CLASSIC_BT),
        "BT", 
        "Controller enable failed"
    );
    ESP_RETURN_ON_ERROR(
        esp_bluedroid_init(), 
        "BT", 
        "Bluedroid init failed"
    );
    ESP_RETURN_ON_ERROR(
        esp_bluedroid_enable(), 
        "BT", 
        "Bluedroid enable failed"
    );

    //створення точки блютуза
    
    ESP_RETURN_ON_ERROR(
        esp_bt_dev_set_device_name("MerdenSync"), 
        "BT",
        "Failed to create Bluetooth hotspot"
    );

    return ESP_OK;
}