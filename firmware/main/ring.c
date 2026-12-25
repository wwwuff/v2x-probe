// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Christian Wolf
// Zwischenspeicher fuer empfangene Rahmen, moeglichst im grossen Zusatzspeicher.
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/ringbuf.h"
#include "probe.h"

static RingbufHandle_t s_rb;
static size_t s_size;

esp_err_t ring_init(void)
{
    s_size = 1024 * 1024;
    s_rb = xRingbufferCreateWithCaps(s_size, RINGBUF_TYPE_NOSPLIT, MALLOC_CAP_SPIRAM);
    if (!s_rb) {
        s_size = 40 * 1024;
        s_rb = xRingbufferCreate(s_size, RINGBUF_TYPE_NOSPLIT);
    }
    ESP_LOGI("ring", "Puffer: %u KB", (unsigned)(s_size / 1024));
    return s_rb ? ESP_OK : ESP_ERR_NO_MEM;
}

bool ring_put(const frame_meta_t *m, const uint8_t *data)
{
    void *item;
    if (xRingbufferSendAcquire(s_rb, &item, sizeof(*m) + m->len, 0) != pdTRUE) return false;
    memcpy(item, m, sizeof(*m));
    memcpy((uint8_t *)item + sizeof(*m), data, m->len);
    xRingbufferSendComplete(s_rb, item);
    return true;
}

bool ring_get(frame_meta_t *m, uint8_t *data, uint32_t wait_ms)
{
    size_t n;
    uint8_t *item = xRingbufferReceive(s_rb, &n, pdMS_TO_TICKS(wait_ms));
    if (!item) return false;
    memcpy(m, item, sizeof(*m));
    memcpy(data, item + sizeof(*m), m->len);
    vRingbufferReturnItem(s_rb, item);
    return true;
}

size_t ring_used(void)
{
    UBaseType_t waiting = 0;
    vRingbufferGetInfo(s_rb, NULL, NULL, NULL, NULL, &waiting);
    return waiting;
}

void ring_clear(void)
{
    size_t n;
    void *item;
    while ((item = xRingbufferReceive(s_rb, &n, 0))) vRingbufferReturnItem(s_rb, item);
}
