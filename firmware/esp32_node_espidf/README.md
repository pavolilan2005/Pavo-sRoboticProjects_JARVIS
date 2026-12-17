# Nodo ESP32 de JARVIS · ESP-IDF

Firmware para ESP-IDF 5.x con protocolo JSON `jarvis-node-v1`. Mantiene una
configuración sincronizada en NVS y recibe órdenes por UART0 (115200 baud) o
por un servidor TCP en el puerto 8765 después de conectarse a Wi-Fi.

## Compilar y grabar

1. Activa el entorno ESP-IDF.
2. Desde esta carpeta ejecuta `idf.py set-target esp32`.
3. Ejecuta `idf.py menuconfig` y configura SSID/contraseña en `JARVIS ESP32`.
4. Ejecuta `idf.py build flash monitor`.
5. Reserva la IP de la placa en el router.
6. En JARVIS, Centro de Control → NODOS ESP32, elige WI-FI/TCP y guarda la IP
   con puerto `8765`, o selecciona USB SERIAL y el puerto detectado.
7. Configura periféricos y GPIO en Centro de Control → DISPOSITIVOS. Usa
   **SINCRONIZAR PINES** una vez; el firmware conserva el mapeo tras reiniciar.

El módulo **DISPOSITIVOS** es el panel de conexión y operación. El módulo
**ESP-IDF** exporta el código y el mapeo de referencia. La configuración
persistente de la placa se actualiza desde Centro de Control al sincronizar.

El firmware admite hasta 24 dispositivos y hasta 8 salidas PWM por nodo. Las
entradas analógicas usan ADC1 en GPIO 32–39, para no depender de ADC2 cuando
Wi-Fi está activo. Comprueba las restricciones de pines de tu variante ESP32.
