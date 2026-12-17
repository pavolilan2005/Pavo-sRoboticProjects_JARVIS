# JARVIS 3.6.0 — Holomap local y visión fluida

- Sustituye el mapa Cesium/WebEngine por un globo ortográfico nativo con cartografía Natural Earth integrada. No requiere WebGL, conexión a un CDN ni teselas remotas para dibujar la Tierra.
- Conserva búsqueda, navegación a resultados, marcadores, ubicación de casa y selección de coordenadas; agrega rotación por arrastre y zoom con rueda.
- Cambia la vista secundaria de calles por límites de países, que son los datos cartográficos incluidos sin conexión.
- Actualiza la cámara a una vista de hasta 30 fps separada del análisis de visión.
- Añade detección local COCO de objetos comunes y landmarks de manos con modelos integrados. La captura no sale del equipo para esta detección.
- Mantiene el análisis con Gemini como opción manual, con confirmación explícita antes de enviar la captura.
- Añade una personalidad de JARVIS en español: serena, precisa, cercana y con humor seco ocasional.
- El instalador reemplaza los paquetes OpenCV que comparten el módulo cv2 y prepara MediaPipe en un entorno compatible con Python 3.11/3.12.

Datos de costa y fronteras: Natural Earth, dominio público.
