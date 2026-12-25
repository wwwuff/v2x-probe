idf_component_register(
    SRCS "main.c" "radio.c" "ring.c" "link_ble.c" "link_usb.c" "led.c"
    INCLUDE_DIRS "."
    PRIV_REQUIRES bt nvs_flash esp_wifi esp_phy esp_timer esp_event esp_psram esp_ringbuf
                  esp_driver_gpio esp_driver_usb_serial_jtag esp_app_format
)
