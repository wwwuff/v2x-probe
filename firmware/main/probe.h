// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Christian Wolf
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

#define PROBE_NAME      "v2x probe"
#define PROBE_FREQ_MHZ  5900     // Steuerkanal G5-CCH, hier senden Ampeln und Autos
#define PROBE_LED_GPIO  27       // Farbleuchte der Platine XH-C5E
#define MAX_FRAME       2400

/* Paket auf der Leitung (USB und Bluetooth gleich, Zahlen mit kleinstem Byte zuerst):
 *   'V' '2' | Art u8 | Laenge u16 | Inhalt | CRC16-CCITT u16 ueber Art..Inhalt
 * Art 1, Empfang: Nummer u16, Alter in ms u16, Signal i8, Rate u8, 802.11-Rahmen ohne FCS
 * Art 2, Status:  Text im JSON-Format */
#define PKT_FRAME   1
#define PKT_STATUS  2
#define PKT_OVERHEAD 7

typedef struct {
    int64_t t_us;
    uint16_t len;
    uint16_t seq;
    int8_t rssi;
    uint8_t rate;
} frame_meta_t;

typedef struct {
    uint32_t received, dropped, sent;
    uint32_t listen_permille;   // Anteil der Zeit, in der wirklich gelauscht wird
} probe_stats_t;

extern probe_stats_t g_stats;

// ring.c
esp_err_t ring_init(void);
bool ring_put(const frame_meta_t *m, const uint8_t *data);   // darf nicht blockieren
bool ring_get(frame_meta_t *m, uint8_t *data, uint32_t wait_ms);
size_t ring_used(void);
void ring_clear(void);

// radio.c
esp_err_t radio_init(void);
void radio_listen(bool on);
bool radio_set_freq(int mhz);
int radio_freq(void);
int64_t radio_listen_us(void);

// link_ble.c
esp_err_t ble_link_init(void);
void ble_link_enable(bool on);
bool ble_link_connected(void);
bool ble_link_ready(void);                  // Gegenstelle hat die Daten abonniert
bool ble_link_send(const uint8_t *p, size_t n);

// link_usb.c
esp_err_t usb_link_init(void);
bool usb_link_active(void);
bool usb_link_send(const uint8_t *p, size_t n);

// led.c
void led_init(void);
void led_packet(void);
void led_set_on(bool on);           // Einschalten zeigt danach die Farbprobe
void led_set_level(int percent);
bool led_on(void);
int led_level(void);

// main.c
void probe_command(const char *line, bool from_usb);
