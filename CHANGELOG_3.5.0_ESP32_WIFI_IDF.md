# JARVIS 3.5.0 · ESP32 Wi-Fi y limpieza de módulos

- Corregido el import de `QFileSystemModel` para PyQt6 instalado.
- La cámara ya no deja escapar errores del detector OpenCV desde su hilo; la
  vista puede seguir activa sin detección facial. La dependencia queda fijada
  a OpenCV 4.x, que incluye el detector Haar usado por el módulo.
- Corregida la visibilidad del globo HOLOMAP: fallback más claro, atmósfera y
  niebla desactivadas al nivel global, estilo de mapa legible y fallback local
  oculto cuando la capa remota está lista.
- Retirado el selector/conector serial antiguo de la UI principal y el
  watchdog que abría conexiones periódicamente. Centro de Control es la única
  pantalla de configuración del transporte USB/Wi-Fi y los GPIO.
- Añadida conexión ESP32 por Wi-Fi/TCP usando el protocolo JSON existente.
- El módulo DISPOSITIVOS muestra el árbol de conexiones con controles por
  periférico; Centro de Control deja de duplicar esos controles.
- El antiguo provisionador de MicroPython se reemplazó por exportación de
  proyecto ESP-IDF. El código MicroPython anterior queda documentado como
  legado para migración.
- Centro de Control conserva los campos y subtítulos de OBS, Spotify y Gmail;
  la pestaña deja de repetir sus botones de prueba. El módulo INTEGRACIONES
  ahora opera grabación y reproducción y consulta la bandeja no leída.
- La cabecera principal muestra la versión del producto.
