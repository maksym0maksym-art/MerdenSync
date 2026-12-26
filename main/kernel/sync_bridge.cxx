#include "sync_bridge.h"
#include <cstddef>
#include <cstdint>

#include "esp_spp_api.h"

static uint32_t peer_handles[2];
static size_t peer_count = 0;

void sync_bridge_client_connected(uint32_t handle)
{
    if (peer_count >= 2)
        return;

    peer_handles[peer_count] = handle;
    ++peer_count;
}

void sync_bridge_client_disconnected(uint32_t handle)
{
    for (size_t i = 0; i < peer_count; ++i)
    {
        if (peer_handles[i] == handle)
        {
            peer_handles[i] = peer_handles[peer_count - 1];
            --peer_count;
            return;
        }
    }
}

void sync_bridge_forward_data(
    uint32_t source_handle,
    const uint8_t* data,
    uint16_t length
)
{
    for (size_t i = 0; i < peer_count; ++i)
    {
        if (peer_handles[i] == source_handle)
            continue;

        esp_spp_write(
            peer_handles[i],
            length,
            const_cast<uint8_t*>(data)
        );
    }
}