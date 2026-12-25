// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Christian Wolf
// v2x probe: lauscht auf 5,9 GHz und reicht alles unveraendert an PC oder Handy weiter.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "esp_app_desc.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs_flash.h"
#include "probe.h"

static const char TAG[] = "probe";
probe_stats_t g_stats;
static volatile bool s_want_status;

/* Der ESP32-C5 hat nur EINE Funkeinheit fuer 5,9 GHz und Bluetooth. Ist Bluetooth verbunden,
 * wird deshalb abwechselnd gelauscht und uebertragen. Staut sich etwas, wird laenger uebertragen. */
#define SLICE_LISTEN_MS 350
#define SLICE_BLE_MS     60
#define SLICE_BLE_MAX   300

static uint16_t crc16(const uint8_t *p, size_t n)
{
    uint16_t c = 0xffff;
    while (n--) {
        c ^= (uint16_t)*p++ << 8;
        for (int i = 0; i < 8; i++) c = c & 0x8000 ? (c << 1) ^ 0x1021 : c << 1;
    }
    return c;
}

// Inhalt steht bereits ab out+5; ergaenzt Kopf und Pruefsumme
static size_t seal(uint8_t *out, uint8_t type, size_t n)
{
    out[0] = 'V';
    out[1] = '2';
    out[2] = type;
    out[3] = n & 0xff;
    out[4] = n >> 8;
    uint16_t c = crc16(out + 2, n + 3);
    out[5 + n] = c & 0xff;
    out[6 + n] = c >> 8;
    return n + PKT_OVERHEAD;
}

static bool link_send(const uint8_t *p, size_t n)
{
    if (usb_link_active()) return usb_link_send(p, n);
    if (ble_link_ready()) return ble_link_send(p, n);
    return false;
}

static void send_status(void)
{
    static uint8_t out[480];
    static int64_t last_t, last_l;
    int64_t t = esp_timer_get_time(), l = radio_listen_us();
    if (last_t && t > last_t) g_stats.listen_permille = (l - last_l) * 1000 / (t - last_t);
    last_t = t;
    last_l = l;
    uint8_t mac[6];
    esp_read_mac(mac, ESP_MAC_BT);
    int n = snprintf((char *)out + 5, sizeof out - PKT_OVERHEAD,
        "{\"v\":\"%s\",\"id\":\"%02x%02x%02x%02x%02x%02x\",\"up\":%lu,\"mhz\":%d,\"rx\":%lu,"
        "\"drop\":%lu,\"wait\":%u,\"listen\":%lu,\"led\":%d,\"hell\":%d,\"start\":%d,\"link\":\"%s\"}",
        esp_app_get_description()->version, mac[0], mac[1], mac[2], mac[3], mac[4], mac[5],
        (unsigned long)(t / 1000000), radio_freq(), (unsigned long)g_stats.received,
        (unsigned long)g_stats.dropped, (unsigned)ring_used(), (unsigned long)g_stats.listen_permille,
        led_on(), led_level(), (int)esp_reset_reason(), usb_link_active() ? "usb" : "ble");
    link_send(out, seal(out, PKT_STATUS, n));
}

static void sender_task(void *arg)
{
    static uint8_t out[MAX_FRAME + 64];
    int64_t next = 0;
    for (;;) {
        bool up = usb_link_active() || ble_link_ready();
        if (!up) {
            ring_clear();
            vTaskDelay(pdMS_TO_TICKS(50));
            continue;
        }
        if (s_want_status || esp_timer_get_time() >= next) {
            if (s_want_status) vTaskDelay(pdMS_TO_TICKS(60));    // Umschalten der Leuchte abwarten
            s_want_status = false;
            next = esp_timer_get_time() + 2000000;
            send_status();
        }
        frame_meta_t m;
        if (!ring_get(&m, out + 11, 100)) continue;
        int64_t age = (esp_timer_get_time() - m.t_us) / 1000;
        if (age > 65535) age = 65535;
        out[5] = m.seq & 0xff;
        out[6] = m.seq >> 8;
        out[7] = age & 0xff;
        out[8] = age >> 8;
        out[9] = (uint8_t)m.rssi;
        out[10] = m.rate;
        if (link_send(out, seal(out, PKT_FRAME, 6 + m.len))) g_stats.sent++;
        else g_stats.dropped++;
    }
}

static void schedule_task(void *arg)
{
    bool usb_before = false;
    for (;;) {
        bool usb = usb_link_active();
        if (usb != usb_before) {
            ESP_LOGI(TAG, "%s", usb ? "USB aktiv, Bluetooth ruht" : "USB frei, Bluetooth wieder sichtbar");
            if (!usb) radio_listen(false);
            ble_link_enable(!usb);
            usb_before = usb;
        }
        if (usb) {                       // per Kabel: durchgehend lauschen
            radio_listen(true);
            vTaskDelay(pdMS_TO_TICKS(200));
        } else if (ble_link_ready()) {
            radio_listen(true);
            for (int i = 0; i < SLICE_LISTEN_MS / 50 && ble_link_ready(); i++) vTaskDelay(pdMS_TO_TICKS(50));
            radio_listen(false);
            int pause = SLICE_BLE_MS;
            size_t wait = ring_used();
            if (wait > 6) pause += wait * 4;
            vTaskDelay(pdMS_TO_TICKS(pause > SLICE_BLE_MAX ? SLICE_BLE_MAX : pause));
        } else {                         // niemand hoert zu: Funk ganz fuer Bluetooth
            radio_listen(false);
            vTaskDelay(pdMS_TO_TICKS(100));
        }
    }
}

void probe_command(const char *c, bool from_usb)
{
    switch (c[0]) {
    case 'I': s_want_status = true; break;
    case 'F': radio_set_freq(atoi(c + 1)); s_want_status = true; break;
    case 'L': led_set_level(atoi(c + 1)); s_want_status = true; break;
    case 'P': led_set_on(c[1] != '0'); s_want_status = true; break;
    default: break;                      // 'S' = Lebenszeichen, sonst nichts zu tun
    }
}

void app_main(void)
{
    esp_err_t e = nvs_flash_init();
    if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        e = nvs_flash_init();
    }
    ESP_ERROR_CHECK(e);
    led_init();                             // vor dem Funk, damit die Leuchte gleich etwas zeigt
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    ESP_LOGI(TAG, "v2x probe %s, nur Empfang", esp_app_get_description()->version);
    ESP_ERROR_CHECK(ring_init());
    ESP_ERROR_CHECK(radio_init());
    ESP_ERROR_CHECK(usb_link_init());
    ESP_ERROR_CHECK(ble_link_init());
    xTaskCreate(sender_task, "sender", 4096, NULL, 7, NULL);
    xTaskCreate(schedule_task, "funkplan", 4096, NULL, 8, NULL);
}
