#pragma once 

#include "esp_err.h"

#include <stdio.h>

esp_err_t bluetooth_init();

static const char* controller_status();
static const char* Bluedroid_status();
void bluetooth_status();

#include "esp_spp_api.h"

static void spp_callback(esp_spp_cb_event_t event, esp_spp_cb_param_t* param);