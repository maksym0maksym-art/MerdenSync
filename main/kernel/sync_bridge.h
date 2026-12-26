#pragma once

#include <stdint.h>

void sync_bridge_client_connected(uint32_t handle);
void sync_bridge_client_disconnected(uint32_t handle);
void sync_bridge_forward_data(
    uint32_t source_handle,
    const uint32_t* data, 
    uint8_t length
);