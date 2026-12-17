# JARVIS 3.4.0 — Módulos y HOLOMAP

- Se quitó el botón CONTROL duplicado de la barra principal; Centro de Control sigue accesible desde el botón inferior derecho.
- Se añadieron descripciones breves para OBS, Spotify y Gmail en la pestaña Integraciones.
- Se añadieron cinco vistas modulares: Dev Studio, Visión, Dispositivos, Provisionador e Integraciones.
- Dev Studio permite explorar, editar y guardar texto/código del proyecto; ejecutar Python es una acción explícita y no utiliza una terminal de comandos.
- Visión ofrece detección local básica de rostros, vista previa y captura manual. Solo envía la captura actual a Gemini tras pulsar el botón y confirmar el envío.
- Dispositivos consulta nodos ESP32 y permite conectar o accionar periféricos mediante el adaptador serial único del sistema.
- Provisionador valida pines, sincroniza `jarvis-node-v1` con confirmación y exporta un ZIP con `main.py` y la configuración MicroPython.
- Integraciones permite probar conectores de OBS, Spotify y Gmail bajo demanda sin mostrar credenciales.
- HOLOMAP ahora empieza centrado sobre México, apunta la cámara explícitamente al globo y muestra una cartografía vectorial local cuando fallan los mapas remotos.
- La capa local de HOLOMAP añade costas y retícula sobre el elipsoide, por lo que conserva la forma del planeta incluso al acercarse sin teselas remotas.
- Se añadió una alerta visible para errores JavaScript, pérdida de WebGL y fallos del renderizador.

## Alcance

La vista de cámara todavía no incorpora detección general de objetos. El provisionador no instala MicroPython ni flashea una imagen de arranque; prepara el paquete y permite sincronizar el mapeo de pines de nodos ya instalados.
