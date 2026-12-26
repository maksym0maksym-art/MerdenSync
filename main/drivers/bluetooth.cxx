//імпорт основ
#include "bluetooth.h"
#include "esp_bt.h"
#include "esp_bt_main.h"
#include "esp_err.h"
#include "esp_spp_api.h"
#include "freertos/FreeRTOS.h"
#include "nvs_flash.h"
#include "esp_check.h"

//імпорт компонентів для видимості єспішки
#include "esp_bt_device.h"
#include "esp_gap_bt_api.h"

#include "serial.h"

#include "../kernel/sync_bridge.h"

using serial::send;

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

    ESP_RETURN_ON_ERROR(
        esp_bt_gap_set_scan_mode(ESP_BT_CONNECTABLE, ESP_BT_GENERAL_DISCOVERABLE),
        "BT", 
        "Failed to public connectable esp"
    );

    ESP_RETURN_ON_ERROR(
        esp_spp_register_callback(spp_callback),
        "BT",
        "SPP callack registtation failed"
    );

    ESP_RETURN_ON_ERROR(
        esp_spp_init(ESP_SPP_MODE_CB),
        "BT", 
        "SPP init faIled" 
    );

    return ESP_OK;
}

//Статус контролерра 
static const char* controller_status()
{
    switch (esp_bt_controller_get_status()) {
        case ESP_BT_CONTROLLER_STATUS_IDLE:
            return "Idle";
        case ESP_BT_CONTROLLER_STATUS_ENABLED:
            return "Enabled";
        case ESP_BT_CONTROLLER_STATUS_INITED:
            return "Initialized";
        default:
            return "Unknown controller status";
        }
}

//статус блютуз стека
static const char* Bluedroid_status()
{
    switch (esp_bluedroid_get_status()) 
    {
        case ESP_BLUEDROID_STATUS_ENABLED:
            return "Bluedroid enabled!";
        case ESP_BLUEDROID_STATUS_INITIALIZED:
            return "Bluedroid has been inited";
        case ESP_BLUEDROID_STATUS_UNINITIALIZED:
            return "Bluedroid is uninitialized";

        default:
            return "Unknown Bluedroid status!";
    }
}

void bluetooth_status()
{
    printf("LOG controller: %s\n", controller_status());
    printf("LOG BlueDroid: %s\n", Bluedroid_status());
}

static uint32_t clients[2];
static size_t client_count = 0;

static void spp_callback(esp_spp_cb_event_t event,
                         esp_spp_cb_param_t* param)
{
    if (event == ESP_SPP_INIT_EVT)
    {
        if (param->init.status == ESP_SPP_SUCCESS)
        {
            esp_err_t err = esp_spp_start_srv(
                ESP_SPP_SEC_AUTHENTICATE,
                ESP_SPP_ROLE_SLAVE,
                0,
                "MerdenSync"
            );

            if (err == ESP_OK)
                send("LOG SPP start requested\n");
            else
                send("LOG SPP start request failed\n");
        }
        else
        {
            send("LOG SPP initialization failed\n");
        }
    }
    else if (event == ESP_SPP_START_EVT)
    {
        send("LOG SPP server started\n");
    }
    else if (event == ESP_SPP_SRV_OPEN_EVT)
    {
        if (client_count >= 2)
        {
            send("LOG Client list is full\n");
            esp_spp_disconnect(param->srv_open.handle);
            return;
        }

        clients[client_count] = param->srv_open.handle;
        client_count++;

        sync_bridge_client_connected(param->srv_open.handle);

        if (client_count == 1)
            send("LOG Waiting for second device\n");
        else
            send("LOG Two devices connected\n");
       
        send("LOG SPP client connected\n");
    }

    else if (event == ESP_SPP_CLOSE_EVT)
    {
        uint32_t handle = param->close.handle;

        sync_bridge_client_disconnected(handle);

        for (size_t i = 0; i < client_count; i++)
        {
            if (clients[i] == handle)
            {
                clients[i] = clients[client_count - 1];

                client_count--;
                break;
            }
        }

        send("LOG SPP client disconected\n");
    }
}