// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Christian Wolf
// Daten ueber Bluetooth LE. Das Geraet meldet sich als "v2x probe".
#include <string.h>
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "host/ble_hs.h"
#include "host/util/util.h"
#include "nimble/nimble_port.h"
#include "nimble/nimble_port_freertos.h"
#include "services/gap/ble_svc_gap.h"
#include "services/gatt/ble_svc_gatt.h"
#include "probe.h"

static const char TAG[] = "ble";

// 7e5a000x-4c2b-4f3a-9d61-76327870726f
#define UUID(x) BLE_UUID128_INIT(0x6f, 0x72, 0x70, 0x78, 0x32, 0x76, 0x61, 0x9d, \
                                 0x3a, 0x4f, 0x2b, 0x4c, (x), 0x00, 0x5a, 0x7e)
static const ble_uuid128_t U_SVC = UUID(1), U_DATA = UUID(2), U_CTRL = UUID(3);

static volatile uint16_t s_conn = BLE_HS_CONN_HANDLE_NONE;
static volatile bool s_sub, s_enabled = true, s_synced;
static uint16_t s_data_handle;
static uint8_t s_addr_type;

static void advertise(void);

static int access_cb(uint16_t conn, uint16_t attr, struct ble_gatt_access_ctxt *c, void *arg)
{
    if (c->op != BLE_GATT_ACCESS_OP_WRITE_CHR) return BLE_ATT_ERR_READ_NOT_PERMITTED;
    char line[32];
    uint16_t n = 0;
    if (OS_MBUF_PKTLEN(c->om) >= sizeof line || ble_hs_mbuf_to_flat(c->om, line, sizeof line - 1, &n))
        return BLE_ATT_ERR_INVALID_ATTR_VALUE_LEN;
    line[n] = 0;
    line[strcspn(line, "\r\n")] = 0;
    probe_command(strncmp(line, "V2:", 3) ? line : line + 3, false);
    return 0;
}

static int data_cb(uint16_t conn, uint16_t attr, struct ble_gatt_access_ctxt *c, void *arg)
{
    return BLE_ATT_ERR_READ_NOT_PERMITTED;
}

static const struct ble_gatt_svc_def SERVICES[] = {
    { .type = BLE_GATT_SVC_TYPE_PRIMARY, .uuid = &U_SVC.u,
      .characteristics = (struct ble_gatt_chr_def[]) {
          { .uuid = &U_DATA.u, .access_cb = data_cb, .flags = BLE_GATT_CHR_F_NOTIFY,
            .val_handle = &s_data_handle },
          { .uuid = &U_CTRL.u, .access_cb = access_cb,
            .flags = BLE_GATT_CHR_F_WRITE | BLE_GATT_CHR_F_WRITE_NO_RSP },
          { 0 } } },
    { 0 }
};

static int gap_cb(struct ble_gap_event *ev, void *arg)
{
    switch (ev->type) {
    case BLE_GAP_EVENT_CONNECT:
        if (ev->connect.status) { advertise(); break; }
        s_sub = false;
        s_conn = ev->connect.conn_handle;
        // lange Geduld, weil die Funkeinheit zwischendurch auf 5,9 GHz lauscht
        struct ble_gap_upd_params up = { .itvl_min = 12, .itvl_max = 24, .latency = 0,
                                         .supervision_timeout = 600 };
        ble_gap_update_params(s_conn, &up);
        ble_gap_set_prefered_le_phy(s_conn, BLE_GAP_LE_PHY_2M_MASK, BLE_GAP_LE_PHY_2M_MASK, 0);
        ble_gap_set_data_len(s_conn, 251, 2120);
        break;
    case BLE_GAP_EVENT_DISCONNECT:
        ESP_LOGI(TAG, "getrennt, Grund %d", ev->disconnect.reason);
        s_sub = false;
        s_conn = BLE_HS_CONN_HANDLE_NONE;
        advertise();
        break;
    case BLE_GAP_EVENT_ADV_COMPLETE:
        advertise();
        break;
    case BLE_GAP_EVENT_SUBSCRIBE:
        if (ev->subscribe.attr_handle == s_data_handle) s_sub = ev->subscribe.cur_notify;
        break;
    default:
        break;
    }
    return 0;
}

static void advertise(void)
{
    if (!s_enabled || !s_synced || s_conn != BLE_HS_CONN_HANDLE_NONE || ble_gap_adv_active()) return;
    struct ble_hs_adv_fields f = {
        .flags = BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP,
        .name = (const uint8_t *)PROBE_NAME, .name_len = strlen(PROBE_NAME), .name_is_complete = 1 };
    struct ble_hs_adv_fields r = { .uuids128 = &U_SVC, .num_uuids128 = 1, .uuids128_is_complete = 1 };
    struct ble_gap_adv_params p = { .conn_mode = BLE_GAP_CONN_MODE_UND, .disc_mode = BLE_GAP_DISC_MODE_GEN,
                                    .itvl_min = 160, .itvl_max = 240 };   // 100 bis 150 ms
    int rc = ble_gap_adv_set_fields(&f);
    if (!rc) rc = ble_gap_adv_rsp_set_fields(&r);
    if (!rc) rc = ble_gap_adv_start(s_addr_type, NULL, BLE_HS_FOREVER, &p, gap_cb, NULL);
    if (rc) ESP_LOGE(TAG, "Bluetooth-Kennung startet nicht: %d", rc);
}

static void on_sync(void)
{
    ble_hs_util_ensure_addr(0);
    ble_hs_id_infer_auto(0, &s_addr_type);
    s_synced = true;
    advertise();
    ESP_LOGI(TAG, "sichtbar als \"%s\"", PROBE_NAME);
}

static void on_reset(int reason)
{
    s_synced = false;
    s_conn = BLE_HS_CONN_HANDLE_NONE;
    s_sub = false;
}

static void host_task(void *arg)
{
    nimble_port_run();
    nimble_port_freertos_deinit();
}

esp_err_t ble_link_init(void)
{
    esp_err_t e = nimble_port_init();
    if (e != ESP_OK) return e;
    ble_hs_cfg.sync_cb = on_sync;
    ble_hs_cfg.reset_cb = on_reset;
    ble_svc_gap_init();
    ble_svc_gatt_init();
    if (ble_gatts_count_cfg(SERVICES) || ble_gatts_add_svcs(SERVICES)
        || ble_svc_gap_device_name_set(PROBE_NAME)) return ESP_FAIL;
    ble_att_set_preferred_mtu(512);
    nimble_port_freertos_init(host_task);
    return ESP_OK;
}

void ble_link_enable(bool on)
{
    if (on == s_enabled) return;
    s_enabled = on;
    if (!s_synced) return;
    if (on) advertise();
    else {
        if (ble_gap_adv_active()) ble_gap_adv_stop();
        if (s_conn != BLE_HS_CONN_HANDLE_NONE) ble_gap_terminate(s_conn, BLE_ERR_REM_USER_CONN_TERM);
    }
}

bool ble_link_connected(void) { return s_conn != BLE_HS_CONN_HANDLE_NONE; }
bool ble_link_ready(void) { return ble_link_connected() && s_sub; }

bool ble_link_send(const uint8_t *p, size_t n)
{
    while (n) {
        uint16_t conn = s_conn;
        if (conn == BLE_HS_CONN_HANDLE_NONE || !s_sub) return false;
        uint16_t mtu = ble_att_mtu(conn);
        size_t k = mtu > 3 ? mtu - 3 : 20;
        if (k > 495) k = 495;
        if (k > n) k = n;
        // Reserve lassen, damit der Bluetooth-Teil selbst noch arbeiten kann
        int tries = 0;
        for (;;) {
            struct os_mbuf *om = os_msys_num_free() > 12 ? ble_hs_mbuf_from_flat(p, k) : NULL;
            if (om && ble_gatts_notify_custom(conn, s_data_handle, om) == 0) break;
            if (!ble_link_ready() || ++tries > 800) return false;    // rund 4 Sekunden
            vTaskDelay(pdMS_TO_TICKS(5));
        }
        p += k;
        n -= k;
    }
    return true;
}
