HOLOMAP — Recursos cartográficos

El visor principal `cesium_prp.html` usa CesiumJS para dibujar un globo 3D e
imágenes por mosaicos de ArcGIS World Imagery. La imagen se solicita al acercar
la cámara; su resolución depende de la cobertura disponible en cada lugar.
El modo CALLES usa ArcGIS World Street Map y muestra la atribución del proveedor.

Si Cesium o la conexión no están disponibles, JARVIS muestra el globo nativo con
la textura `earth_blue_marble_2004.jpg` (Blue Marble: Next Generation, NASA Earth
Observatory, enero de 2004, 5400 × 2700) y los límites Natural Earth. Ese respaldo
no incluye mosaicos de calles ni acercamiento de alta resolución.

Crédito Blue Marble: “Blue Marble: Next Generation”, NASA Earth Observatory,
Reto Stockli. Fuente: https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-map/
Archivo: https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/bmng-base/january/world.200401.3x5400x2700.jpg

`ne_110m_admin_0_countries.geojson` es cartografía Natural Earth, escala 1:110m.
Natural Earth declara estos datos de dominio público:
https://www.naturalearthdata.com/about/terms-of-use/
