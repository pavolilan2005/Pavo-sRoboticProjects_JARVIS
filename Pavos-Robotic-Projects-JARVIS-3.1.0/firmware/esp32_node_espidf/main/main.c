#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "cJSON.h"
#include "driver/adc_oneshot.h"
#include "driver/gpio.h"
#include "driver/ledc.h"
#include "driver/uart.h"
#include "esp_event.h"
#include "esp_err.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_system.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "lwip/inet.h"
#include "lwip/sockets.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "unistd.h"

#define JARVIS_PROTOCOL "jarvis-node-v1"
#define JARVIS_FIRMWARE "esp-idf-1.0.0"
#define UART_PORT UART_NUM_0
#define UART_BAUD 115200
#define TCP_PORT 8765
#define MAX_DEVICES 24
#define MAX_LINE 2048

static const char *TAG = "jarvis_node";
static SemaphoreHandle_t s_devices_lock;
static adc_oneshot_unit_handle_t s_adc1;
static bool s_tcp_server_started;

typedef struct {
    char id[64];
    gpio_num_t pin;
    bool active_low;
    bool configured;
    bool output;
    bool pwm;
    bool analog;
    ledc_channel_t pwm_channel;
    adc_channel_t adc_channel;
    int state;
} jarvis_device_t;

static jarvis_device_t s_devices[MAX_DEVICES];

static void send_line(int socket_fd, const char *line, size_t length)
{
    if (socket_fd >= 0) {
        size_t sent = 0;
        while (sent < length) {
            int result = send(socket_fd, line + sent, length - sent, 0);
            if (result <= 0) return;
            sent += (size_t)result;
        }
    } else {
        uart_write_bytes(UART_PORT, line, length);
    }
}

static void send_reply(int socket_fd, cJSON *request, bool ok, const char *error,
                       const char *protocol, const char *firmware, int value,
                       bool has_value, int configured_count)
{
    cJSON *reply = cJSON_CreateObject();
    if (!reply) return;
    cJSON_AddBoolToObject(reply, "ok", ok);
    cJSON *request_id = cJSON_GetObjectItemCaseSensitive(request, "id");
    if (cJSON_IsString(request_id) && request_id->valuestring) {
        cJSON_AddStringToObject(reply, "reply_to", request_id->valuestring);
    }
    if (error) cJSON_AddStringToObject(reply, "error", error);
    if (protocol) cJSON_AddStringToObject(reply, "protocol", protocol);
    if (firmware) cJSON_AddStringToObject(reply, "firmware", firmware);
    if (has_value) cJSON_AddNumberToObject(reply, "value", value);
    if (configured_count >= 0) cJSON_AddNumberToObject(reply, "configured", configured_count);
    char *encoded = cJSON_PrintUnformatted(reply);
    if (encoded) {
        send_line(socket_fd, encoded, strlen(encoded));
        send_line(socket_fd, "\n", 1);
        free(encoded);
    }
    cJSON_Delete(reply);
}

static jarvis_device_t *find_device(const char *id)
{
    if (!id || !*id) return NULL;
    for (size_t i = 0; i < MAX_DEVICES; ++i) {
        if (s_devices[i].configured && strcmp(s_devices[i].id, id) == 0) return &s_devices[i];
    }
    return NULL;
}

static int logical_state(const jarvis_device_t *device)
{
    if (device->pwm || device->analog) return device->state;
    int level = gpio_get_level(device->pin);
    return device->active_low ? !level : level;
}

static bool pin_to_adc1_channel(int pin, adc_channel_t *channel)
{
    switch (pin) {
        case 32: *channel = ADC_CHANNEL_4; return true;
        case 33: *channel = ADC_CHANNEL_5; return true;
        case 34: *channel = ADC_CHANNEL_6; return true;
        case 35: *channel = ADC_CHANNEL_7; return true;
        case 36: *channel = ADC_CHANNEL_0; return true;
        case 37: *channel = ADC_CHANNEL_1; return true;
        case 38: *channel = ADC_CHANNEL_2; return true;
        case 39: *channel = ADC_CHANNEL_3; return true;
        default: return false;
    }
}

static void write_device(jarvis_device_t *device, int value)
{
    if (device->pwm) {
        if (value < 0) value = 0;
        if (value > 100) value = 100;
        device->state = value;
        uint32_t percent = (uint32_t)(device->active_low ? 100 - value : value);
        uint32_t duty = percent * 8191U / 100U;
        ledc_set_duty(LEDC_HIGH_SPEED_MODE, device->pwm_channel, duty);
        ledc_update_duty(LEDC_HIGH_SPEED_MODE, device->pwm_channel);
    } else {
        device->state = !!value;
        gpio_set_level(device->pin, device->active_low ? !device->state : device->state);
    }
}

static bool persist_devices(cJSON *items)
{
    char *encoded = cJSON_PrintUnformatted(items);
    if (!encoded) return false;
    nvs_handle_t store;
    esp_err_t result = nvs_open("jarvis_node", NVS_READWRITE, &store);
    if (result == ESP_OK) {
        result = nvs_set_str(store, "devices", encoded);
        if (result == ESP_OK) result = nvs_commit(store);
        nvs_close(store);
    }
    free(encoded);
    return result == ESP_OK;
}

static void handle_request(const char *line, int socket_fd)
{
    cJSON *request = cJSON_Parse(line);
    if (!request) return;
    cJSON *op_item = cJSON_GetObjectItemCaseSensitive(request, "op");
    const char *op = cJSON_IsString(op_item) ? op_item->valuestring : "";
    cJSON *device_item = cJSON_GetObjectItemCaseSensitive(request, "device");
    const char *device_id = cJSON_IsString(device_item) ? device_item->valuestring : "";
    bool ok = true;
    const char *error = NULL;
    const char *protocol = NULL;
    const char *firmware = NULL;
    bool has_value = false;
    int value = 0;
    int configured_count = -1;

    xSemaphoreTake(s_devices_lock, portMAX_DELAY);
    if (strcmp(op, "hello") == 0 || strcmp(op, "ping") == 0) {
        protocol = JARVIS_PROTOCOL;
        firmware = JARVIS_FIRMWARE;
    } else if (strcmp(op, "configure") == 0) {
        cJSON *items = cJSON_GetObjectItemCaseSensitive(request, "devices");
        if (!cJSON_IsArray(items)) {
            ok = false;
            error = "devices debe ser una lista";
        } else {
            for (size_t i = 0; i < MAX_DEVICES; ++i) {
                if (s_devices[i].configured && s_devices[i].output) write_device(&s_devices[i], 0);
            }
            memset(s_devices, 0, sizeof(s_devices));
            configured_count = 0;
            int pwm_count = 0;
            bool has_pwm = false;
            for (cJSON *scan = items->child; scan; scan = scan->next) {
                cJSON *scan_type = cJSON_GetObjectItemCaseSensitive(scan, "type");
                if (cJSON_IsString(scan_type) && strcmp(scan_type->valuestring, "pwm_output") == 0) has_pwm = true;
            }
            if (has_pwm) {
                ledc_timer_config_t timer = {
                    .speed_mode = LEDC_HIGH_SPEED_MODE,
                    .duty_resolution = LEDC_TIMER_13_BIT,
                    .timer_num = LEDC_TIMER_0,
                    .freq_hz = 5000,
                    .clk_cfg = LEDC_AUTO_CLK,
                };
                if (ledc_timer_config(&timer) != ESP_OK) {
                    ok = false;
                    error = "no se pudo configurar el temporizador PWM";
                }
            }
            cJSON *item = NULL;
            cJSON_ArrayForEach(item, items) {
                if (!ok) break;
                cJSON *id = cJSON_GetObjectItemCaseSensitive(item, "id");
                cJSON *pin_item = cJSON_GetObjectItemCaseSensitive(item, "pin");
                cJSON *type_item = cJSON_GetObjectItemCaseSensitive(item, "type");
                cJSON *low_item = cJSON_GetObjectItemCaseSensitive(item, "active_low");
                cJSON *initial_item = cJSON_GetObjectItemCaseSensitive(item, "default_state");
                if (!cJSON_IsString(id) || !cJSON_IsNumber(pin_item) || !cJSON_IsString(type_item)) continue;
                const char *type = type_item->valuestring;
                bool pwm = strcmp(type, "pwm_output") == 0;
                bool output = strcmp(type, "digital_output") == 0 || pwm;
                bool input = strcmp(type, "digital_input") == 0;
                bool analog = strcmp(type, "analog_input") == 0;
                int pin = pin_item->valueint;
                if ((!output && !input && !analog) || pin < 0 || pin > 39 || pin == 6 || pin == 7 ||
                    pin == 8 || pin == 9 || pin == 10 || pin == 11 ||
                    (output && pin >= 34) || (analog && (pin < 32 || pin > 39)) ||
                    (pwm && pwm_count >= 8) ||
                    configured_count >= MAX_DEVICES) continue;
                jarvis_device_t *device = &s_devices[configured_count];
                snprintf(device->id, sizeof(device->id), "%s", id->valuestring);
                device->pin = (gpio_num_t)pin;
                device->active_low = cJSON_IsTrue(low_item);
                device->output = output;
                device->pwm = pwm;
                device->analog = analog;
                device->state = cJSON_IsNumber(initial_item) ? initial_item->valueint : 0;
                device->configured = true;
                if (pwm) {
                    device->pwm_channel = (ledc_channel_t)pwm_count;
                    ledc_channel_config_t channel = {
                        .gpio_num = device->pin,
                        .speed_mode = LEDC_HIGH_SPEED_MODE,
                        .channel = device->pwm_channel,
                        .intr_type = LEDC_INTR_DISABLE,
                        .timer_sel = LEDC_TIMER_0,
                        .duty = 0,
                        .hpoint = 0,
                    };
                    if (ledc_channel_config(&channel) != ESP_OK) {
                        device->configured = false;
                        continue;
                    }
                    pwm_count++;
                    write_device(device, device->state);
                } else if (output) {
                    gpio_reset_pin(device->pin);
                    gpio_set_direction(device->pin, GPIO_MODE_OUTPUT);
                    write_device(device, device->state);
                } else if (analog) {
                    if (!pin_to_adc1_channel(pin, &device->adc_channel)) {
                        device->configured = false;
                        continue;
                    }
                    adc_oneshot_chan_cfg_t adc_config = {
                        .atten = ADC_ATTEN_DB_12,
                        .bitwidth = ADC_BITWIDTH_DEFAULT,
                    };
                    if (adc_oneshot_config_channel(s_adc1, device->adc_channel, &adc_config) != ESP_OK) {
                        device->configured = false;
                        continue;
                    }
                } else {
                    gpio_reset_pin(device->pin);
                    gpio_set_direction(device->pin, GPIO_MODE_INPUT);
                }
                configured_count++;
            }
            if (ok && socket_fd != -2 && !persist_devices(items)) {
                ok = false;
                error = "configuración aplicada pero no se pudo guardar en NVS";
            }
        }
    } else {
        jarvis_device_t *device = find_device(device_id);
        if (!device) {
            ok = false;
            error = "dispositivo no configurado";
        } else if (strcmp(op, "get") == 0 || strcmp(op, "status") == 0) {
            if (device->analog) {
                if (adc_oneshot_read(s_adc1, device->adc_channel, &value) != ESP_OK) {
                    ok = false;
                    error = "no se pudo leer el ADC";
                } else {
                    device->state = value;
                    has_value = true;
                }
            } else {
                value = logical_state(device);
                has_value = true;
            }
        } else if (strcmp(op, "set") == 0 || strcmp(op, "on") == 0 || strcmp(op, "off") == 0 || strcmp(op, "toggle") == 0) {
            if (!device->output) {
                ok = false;
                error = "el GPIO es de entrada";
            } else {
                if (strcmp(op, "on") == 0) value = device->pwm ? 100 : 1;
                else if (strcmp(op, "off") == 0) value = 0;
                else if (strcmp(op, "toggle") == 0) value = device->pwm ? (logical_state(device) > 0 ? 0 : 100) : !logical_state(device);
                else {
                    cJSON *value_item = cJSON_GetObjectItemCaseSensitive(request, "value");
                    if (!cJSON_IsNumber(value_item)) {
                        ok = false;
                        error = "set requiere value numérico";
                    } else value = device->pwm ? value_item->valueint : (value_item->valueint != 0);
                }
                if (ok) {
                    write_device(device, value);
                    value = device->state;
                    has_value = true;
                }
            }
        } else {
            ok = false;
            error = "operación no soportada";
        }
    }
    xSemaphoreGive(s_devices_lock);

    if (socket_fd != -2) send_reply(socket_fd, request, ok, error, protocol, firmware, value, has_value, configured_count);
    cJSON_Delete(request);
}

static void load_saved_configuration(void)
{
    nvs_handle_t store;
    if (nvs_open("jarvis_node", NVS_READONLY, &store) != ESP_OK) return;
    size_t length = 0;
    esp_err_t result = nvs_get_str(store, "devices", NULL, &length);
    if (result != ESP_OK || length == 0) {
        nvs_close(store);
        return;
    }
    char *encoded = malloc(length);
    if (!encoded) {
        nvs_close(store);
        return;
    }
    result = nvs_get_str(store, "devices", encoded, &length);
    nvs_close(store);
    if (result == ESP_OK) {
        cJSON *devices = cJSON_Parse(encoded);
        cJSON *request = cJSON_CreateObject();
        if (devices && request) {
            cJSON_AddStringToObject(request, "op", "configure");
            cJSON_AddItemToObject(request, "devices", devices);
            char *line = cJSON_PrintUnformatted(request);
            if (line) {
                handle_request(line, -2);
                free(line);
            }
        } else if (devices) {
            cJSON_Delete(devices);
        }
        cJSON_Delete(request);
    }
    free(encoded);
}

static void process_stream(int socket_fd)
{
    char line[MAX_LINE];
    size_t used = 0;
    if (socket_fd < 0) {
        uint8_t chunk[128];
        while (true) {
            int count = uart_read_bytes(UART_PORT, chunk, sizeof(chunk), pdMS_TO_TICKS(100));
            for (int i = 0; i < count; ++i) {
                if (chunk[i] == '\n') {
                    line[used] = '\0';
                    if (used) handle_request(line, -1);
                    used = 0;
                } else if (chunk[i] != '\r' && used < sizeof(line) - 1) {
                    line[used++] = (char)chunk[i];
                } else if (used >= sizeof(line) - 1) {
                    used = 0;
                }
            }
        }
    }

    char chunk[512];
    while (true) {
        int count = recv(socket_fd, chunk, sizeof(chunk), 0);
        if (count <= 0) break;
        for (int i = 0; i < count; ++i) {
            if (chunk[i] == '\n') {
                line[used] = '\0';
                if (used) handle_request(line, socket_fd);
                used = 0;
            } else if (chunk[i] != '\r' && used < sizeof(line) - 1) {
                line[used++] = chunk[i];
            } else if (used >= sizeof(line) - 1) {
                used = 0;
            }
        }
    }
    shutdown(socket_fd, SHUT_RDWR);
    close(socket_fd);
}

static void uart_task(void *unused)
{
    (void)unused;
    process_stream(-1);
}

static void tcp_server_task(void *unused)
{
    (void)unused;
    int server = socket(AF_INET, SOCK_STREAM, IPPROTO_IP);
    if (server < 0) {
        ESP_LOGE(TAG, "No se pudo abrir el socket TCP: errno %d", errno);
        vTaskDelete(NULL);
        return;
    }
    int reuse = 1;
    setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse));
    struct sockaddr_in address = {
        .sin_family = AF_INET,
        .sin_port = htons(TCP_PORT),
        .sin_addr.s_addr = htonl(INADDR_ANY),
    };
    if (bind(server, (struct sockaddr *)&address, sizeof(address)) != 0 || listen(server, 1) != 0) {
        ESP_LOGE(TAG, "No se pudo iniciar el servidor TCP en %d: errno %d", TCP_PORT, errno);
        close(server);
        vTaskDelete(NULL);
        return;
    }
    ESP_LOGI(TAG, "Servidor JARVIS listo en TCP %d", TCP_PORT);
    while (true) {
        struct sockaddr_in peer;
        socklen_t peer_length = sizeof(peer);
        int client = accept(server, (struct sockaddr *)&peer, &peer_length);
        if (client >= 0) process_stream(client);
    }
}

static void wifi_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP && !s_tcp_server_started) {
        s_tcp_server_started = true;
        xTaskCreate(tcp_server_task, "jarvis_tcp", 6144, NULL, 5, NULL);
        ESP_LOGI(TAG, "Wi-Fi conectado; configura el nodo con IP TCP %d", TCP_PORT);
    }
}

static void start_wifi(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &wifi_event_handler, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &wifi_event_handler, NULL));
    wifi_config_t wifi = {0};
    snprintf((char *)wifi.sta.ssid, sizeof(wifi.sta.ssid), "%s", CONFIG_PRP_WIFI_SSID);
    snprintf((char *)wifi.sta.password, sizeof(wifi.sta.password), "%s", CONFIG_PRP_WIFI_PASSWORD);
    wifi.sta.threshold.authmode = strlen(CONFIG_PRP_WIFI_PASSWORD) ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wifi));
    ESP_ERROR_CHECK(esp_wifi_start());
}

void app_main(void)
{
    esp_err_t nvs = nvs_flash_init();
    if (nvs == ESP_ERR_NVS_NO_FREE_PAGES || nvs == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        nvs = nvs_flash_init();
    }
    ESP_ERROR_CHECK(nvs);
    s_devices_lock = xSemaphoreCreateMutex();
    if (!s_devices_lock) abort();
    adc_oneshot_unit_init_cfg_t adc_config = {.unit_id = ADC_UNIT_1, .ulp_mode = ADC_ULP_MODE_DISABLE};
    ESP_ERROR_CHECK(adc_oneshot_new_unit(&adc_config, &s_adc1));
    load_saved_configuration();
    ESP_ERROR_CHECK(uart_driver_install(UART_PORT, 4096, 0, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(UART_PORT, &(uart_config_t){
        .baud_rate = UART_BAUD,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    }));
    xTaskCreate(uart_task, "jarvis_uart", 4096, NULL, 5, NULL);
    ESP_LOGI(TAG, "Protocolo %s listo por UART%d a %d baud", JARVIS_PROTOCOL, UART_PORT, UART_BAUD);
    if (CONFIG_PRP_WIFI_SSID[0] != '\0') start_wifi();
    else ESP_LOGI(TAG, "Wi-Fi sin configurar; establece SSID y contraseña en menuconfig.");
}
