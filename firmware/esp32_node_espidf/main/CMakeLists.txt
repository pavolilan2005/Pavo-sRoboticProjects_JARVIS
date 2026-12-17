idf_component_register(
    SRCS "main.c"
    INCLUDE_DIRS "."
    REQUIRES driver esp_adc esp_event esp_netif esp_wifi json nvs_flash
)
