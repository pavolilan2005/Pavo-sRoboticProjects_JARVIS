# Análisis e implementación de la especificación JARVIS

## Estado encontrado

La carpeta indicada contiene JARVIS 3.2.2, una aplicación funcional basada en
`PRPPlatform`, Gemini Live, PyQt6, un HUD propio, HOLOMAP, Spotify, Gmail y un
adaptador ESP32 que mantiene la propiedad única de los puertos seriales. La
especificación adjunta describe una arquitectura de reemplazo con PySide6,
`NexusRuntime` y siete paquetes de módulos. Cambiar los bindings de Qt dentro de
esta base y mover todos esos subsistemas a la vez habría reemplazado piezas que
ya funcionan.

## Cambios implementados en 3.3.0

- Se agregó un contrato de módulo, manifiesto y descubrimiento dinámico.
- Los módulos pueden exportar herramientas Gemini, comandos rápidos de texto y
  vistas PyQt6.
- El fallo de carga o de una llamada desregistra las capacidades de ese módulo,
  retira su vista y ejecuta su rutina de limpieza.
- El bus registra excepciones de suscriptores y termina su hilo al cerrar.
- El registro de capacidades permite retirar una entrada y cierra su ejecutor
  durante el apagado.
- Se preservó la regla existente de un único propietario de puertos seriales.

## Diferencias pendientes frente al plano maestro

- Los subsistemas ya existentes todavía no se han extraído a siete módulos
  independientes.
- La interfaz es PyQt6; no usa PySide6 ni `qasync`.
- La memoria persistente actual no es el sistema de tres niveles SQLite + vector
  store descrito en el documento.
- Aún no están los módulos de Dev Studio, visión local, WebSockets/mDNS de ESP32,
  flasheo de firmware ni la tubería Faster-Whisper/Edge-TTS.
- La lista `permissions` de un manifiesto es descriptiva; una extensión Python
  confiable recibe acceso equivalente al proceso JARVIS.

La siguiente migración segura es extraer los adaptadores existentes uno por uno
como módulos, conservando las declaraciones Gemini, la configuración y los
protocolos actuales. Los componentes nuevos de visión, firmware y voz requieren
sus propias decisiones de hardware y dependencias antes de activarlos.
