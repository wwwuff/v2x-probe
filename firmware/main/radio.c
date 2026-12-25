// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Christian Wolf
// Reiner Empfang von IEEE 802.11p (10 MHz breite Kanaele bei 5,9 GHz). Es wird nie gesendet:
// Das WLAN bleibt ohne Betriebsart, und keine Funktion hier ruft esp_wifi_80211_tx auf.
#include <string.h>
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "probe.h"

/* Nicht dokumentierte Funktionen aus Espressifs libphy.a. Bekannt gemacht durch
 * OpenTrafficMap; erprobt mit ESP-IDF 6.1. Andere Versionen koennen sich anders verhalten. */
extern void phy_11p_set(int enable, int zero);
extern void phy_change_channel(int mhz, int a, int b, int ht);

static const char TAG[] = "radio";
static int s_freq = PROBE_FREQ_MHZ;
static bool s_on;
static int64_t s_on_since, s_on_total;
static uint16_t s_seq;
static SemaphoreHandle_t s_lock;

static void rx_cb(void *buf, wifi_promiscuous_pkt_type_t type)
{
    const wifi_promiscuous_pkt_t *p = buf;
    if (type == WIFI_PKT_MISC || p->rx_ctrl.rx_state) return;
    uint32_t len = p->rx_ctrl.dump_len;
    // C-ITS wird immer an alle gesendet; das haelt anderen Funkverkehr fern
    if (len < 24 || len > MAX_FRAME || memcmp(p->payload + 4, "\xff\xff\xff\xff\xff\xff", 6)) return;
    frame_meta_t m = {
        .t_us = esp_timer_get_time(), .len = len, .seq = s_seq++,
        .rssi = p->rx_ctrl.rssi, .rate = p->rx_ctrl.rate,
    };
    g_stats.received++;
    if (ring_put(&m, p->payload)) led_packet();
    else g_stats.dropped++;
}

esp_err_t radio_init(void)
{
    s_lock = xSemaphoreCreateMutex();
    if (!s_lock) return ESP_ERR_NO_MEM;
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    esp_err_t e = esp_wifi_init(&cfg);
    if (e == ESP_OK) e = esp_wifi_set_storage(WIFI_STORAGE_RAM);
    if (e == ESP_OK) e = esp_wifi_set_mode(WIFI_MODE_NULL);
    return e;
}

static esp_err_t start_rx(void)
{
    esp_err_t e = esp_wifi_start();
    if (e != ESP_OK) return e;
    wifi_promiscuous_filter_t f = {
        .filter_mask = WIFI_PROMIS_FILTER_MASK_ALL & ~WIFI_PROMIS_FILTER_MASK_FCSFAIL };
    esp_wifi_set_promiscuous_filter(&f);
    esp_wifi_set_promiscuous_rx_cb(rx_cb);
    if ((e = esp_wifi_set_promiscuous(true)) != ESP_OK) return e;
    phy_11p_set(1, 0);
    // erst einen erlaubten Nachbarkanal waehlen, dann genau auf die Frequenz ziehen
    if ((e = esp_wifi_set_channel(140, WIFI_SECOND_CHAN_NONE)) != ESP_OK) return e;
    phy_change_channel(s_freq, 1, 0, 0);
    return ESP_OK;
}

static void stop_rx(void)
{
    esp_wifi_set_promiscuous(false);
    phy_11p_set(0, 0);
    esp_wifi_stop();
}

void radio_listen(bool on)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    if (on && !s_on) {
        esp_err_t e = start_rx();
        if (e == ESP_OK) {
            s_on = true;
            s_on_since = esp_timer_get_time();
        } else {
            ESP_LOGE(TAG, "Empfang startet nicht: %s", esp_err_to_name(e));
            stop_rx();
        }
    } else if (!on && s_on) {
        stop_rx();
        s_on = false;
        s_on_total += esp_timer_get_time() - s_on_since;
    }
    xSemaphoreGive(s_lock);
}

bool radio_set_freq(int mhz)
{
    if (mhz < 5860 || mhz > 5920 || mhz % 10) return false;
    xSemaphoreTake(s_lock, portMAX_DELAY);
    s_freq = mhz;
    if (s_on) phy_change_channel(mhz, 1, 0, 0);
    xSemaphoreGive(s_lock);
    return true;
}

int radio_freq(void) { return s_freq; }

int64_t radio_listen_us(void)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    int64_t t = s_on_total + (s_on ? esp_timer_get_time() - s_on_since : 0);
    xSemaphoreGive(s_lock);
    return t;
}
