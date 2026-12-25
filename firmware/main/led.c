// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Christian Wolf
// Farbleuchte (WS2812 an IO27): sanfter Wechsel gruen/tuerkis = verbunden, langsam atmendes Blau =
// wartet auf eine Verbindung, kurz rot = Paket empfangen.
// Die Pulse erzeugt der Prozessor selbst. Mit dem RMT-Signalgeber blieb die Leuchte auf der Platine
// XH-C5E falsch oder finster.
#include <math.h>
#include "driver/gpio.h"
#include "esp_attr.h"
#include "esp_cpu.h"
#include "esp_rom_gpio.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs.h"
#include "soc/gpio_sig_map.h"
#include "soc/gpio_struct.h"
#include "probe.h"

#define TICK_MS     10
#define FLASH_MS    80      // Dauer des roten Aufleuchtens
#define FLASH_GAP   500     // fruehestens so bald wieder, sonst flackert es bei viel Verkehr
#define TEST_MS     1200    // Farbprobe: je Farbe

#define MHZ         CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ
#define T0H         (MHZ * 31 / 100)    // 0,31 us
#define T1H         (MHZ * 81 / 100)    // 0,81 us
#define TBIT        (MHZ * 125 / 100)   // 1,25 us

static volatile bool s_pkt, s_on = true, s_test, s_save;
static volatile int s_level = 25;       // Prozent, 100 = Hoechstwert 64 von 255

// 24 Bit, rund 30 us ohne Unterbrechung
static IRAM_ATTR __attribute__((noinline)) void pulses(uint32_t grb)
{
    static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
    const uint32_t pin = 1UL << PROBE_LED_GPIO;
    portENTER_CRITICAL(&mux);
    for (int i = 23; i >= 0; i--) {
        const uint32_t high = grb >> i & 1 ? T1H : T0H, from = esp_cpu_get_cycle_count();
        GPIO.out_w1ts.val = pin;
        while (esp_cpu_get_cycle_count() - from < high) { }
        GPIO.out_w1tc.val = pin;
        while (esp_cpu_get_cycle_count() - from < TBIT) { }
    }
    portEXIT_CRITICAL(&mux);
}

static void send(int r, int g, int b)
{
    // Anschluss jedes Mal beanspruchen, falls ihn beim Start von Funk oder Bluetooth jemand umgestellt hat
    GPIO.out_w1tc.val = 1UL << PROBE_LED_GPIO;
    esp_rom_gpio_pad_select_gpio(PROBE_LED_GPIO);
    esp_rom_gpio_connect_out_signal(PROBE_LED_GPIO, SIG_GPIO_OUT_IDX, false, false);
    GPIO.enable_w1ts.val = 1UL << PROBE_LED_GPIO;
    pulses((uint32_t)g << 16 | (uint32_t)r << 8 | (uint32_t)b);
}

// Helligkeit 0..255 mit Bruchteilen: der Rest wandert ins naechste Bild, so gibt es keine Stufen
static void show(const float rgb[3])
{
    static float rest[3];
    static int last[3] = { -1, -1, -1 }, still;
    int v[3];
    bool same = true;
    for (int i = 0; i < 3; i++) {
        float x = rgb[i] + rest[i];
        v[i] = x < 0 ? 0 : x > 255 ? 255 : (int)x;
        rest[i] = rgb[i] > 0 ? x - v[i] : 0;
        same &= v[i] == last[i];
        last[i] = v[i];
    }
    if (same && ++still < 20) return;       // sonst alle 200 ms wiederholen, falls eines verstuemmelt ankam
    still = 0;
    send(v[0], v[1], v[2]);
}

static void keep(void)
{
    nvs_handle_t h;
    if (nvs_open("v2x", NVS_READWRITE, &h) != ESP_OK) return;
    nvs_set_u8(h, "led_an", s_on);
    nvs_set_u8(h, "led_hell", s_level);
    nvs_commit(h);
    nvs_close(h);
}

static float wave(uint32_t ms, uint32_t period)
{
    return 0.5f - 0.5f * cosf((ms % period) * 6.2831853f / period);
}

static void task(void *arg)
{
    uint32_t red_from = 0, test_from = esp_timer_get_time() / 1000;
    bool red = false, test = true;          // beim Einschalten die Farbprobe
    for (;;) {
        uint32_t ms = esp_timer_get_time() / 1000;
        float rgb[3] = { 0, 0, 0 }, m = s_level * 0.64f;
        if (s_save) {
            s_save = false;
            keep();
        }
        if (s_test) {
            s_test = false;
            test = true;
            test_from = ms;
        }
        if (s_pkt) {
            s_pkt = false;
            if (!red && ms - red_from > FLASH_GAP) {
                red = true;
                red_from = ms;
            }
        }
        if (red && ms - red_from > FLASH_MS) red = false;
        if (test && ms - test_from >= 3 * TEST_MS) test = false;
        if (test) {
            rgb[(ms - test_from) / TEST_MS] = 80;
        } else if (!s_on) {
            // aus
        } else if (red) {
            rgb[0] = m;
        } else if (usb_link_active() || ble_link_ready()) {     // 8 s fuer einmal hin und zurueck
            float w = wave(ms, 8000);
            rgb[1] = m * (1 - 0.35f * w);
            rgb[2] = m * 0.65f * w;
        } else {
            rgb[2] = m * (0.2f + 0.8f * wave(ms, 4000));
        }
        show(rgb);
        vTaskDelay(pdMS_TO_TICKS(TICK_MS));
    }
}

void led_init(void)
{
    nvs_handle_t h;
    uint8_t v;
    if (nvs_open("v2x", NVS_READONLY, &h) == ESP_OK) {
        if (nvs_get_u8(h, "led_an", &v) == ESP_OK) s_on = v;
        if (nvs_get_u8(h, "led_hell", &v) == ESP_OK && v >= 1 && v <= 100) s_level = v;
        nvs_close(h);
    }
    gpio_reset_pin(PROBE_LED_GPIO);
    gpio_set_level(PROBE_LED_GPIO, 0);
    gpio_set_direction(PROBE_LED_GPIO, GPIO_MODE_OUTPUT);
    xTaskCreate(task, "led", 4608, NULL, 5, NULL);
}

void led_packet(void) { s_pkt = true; }
bool led_on(void) { return s_on; }
int led_level(void) { return s_level; }

void led_set_on(bool on)
{
    s_on = on;
    s_test = on;
    s_save = true;
}

void led_set_level(int percent)
{
    if (percent < 1 || percent > 100) return;
    s_level = percent;
    s_save = true;
}
