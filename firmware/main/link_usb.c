// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Christian Wolf
// Daten ueber die Buchse "USB". Aktiv, solange das Programm sich alle paar Sekunden meldet.
#include <string.h>
#include "driver/usb_serial_jtag.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "probe.h"

#define ALIVE_US (6 * 1000000LL)
static volatile uint32_t s_seen_ms;
static volatile bool s_seen;

static void reader(void *arg)
{
    char line[64];
    size_t n = 0;
    for (;;) {
        uint8_t b[64];
        int r = usb_serial_jtag_read_bytes(b, sizeof b, pdMS_TO_TICKS(500));
        for (int i = 0; i < r; i++) {
            if (b[i] == '\n' || b[i] == '\r') {
                line[n] = 0;
                if (!strncmp(line, "V2:", 3)) {
                    s_seen_ms = (uint32_t)(esp_timer_get_time() / 1000);
                    s_seen = strcmp(line, "V2:Q") != 0;      // Q = Programm meldet sich ab
                    probe_command(line + 3, true);
                }
                n = 0;
            } else if (n < sizeof line - 1) line[n++] = b[i];
            else n = 0;
        }
    }
}

esp_err_t usb_link_init(void)
{
    usb_serial_jtag_driver_config_t c = { .tx_buffer_size = 16384, .rx_buffer_size = 512 };
    esp_err_t e = usb_serial_jtag_driver_install(&c);
    if (e != ESP_OK) return e;
    return xTaskCreate(reader, "usb_rx", 4608, NULL, 6, NULL) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}

bool usb_link_active(void)
{
    return s_seen && (uint32_t)(esp_timer_get_time() / 1000) - s_seen_ms < ALIVE_US / 1000
           && usb_serial_jtag_is_connected();
}

bool usb_link_send(const uint8_t *p, size_t n)
{
    while (n) {
        int w = usb_serial_jtag_write_bytes(p, n, pdMS_TO_TICKS(200));
        if (w <= 0) return false;
        p += w;
        n -= w;
    }
    return true;
}
