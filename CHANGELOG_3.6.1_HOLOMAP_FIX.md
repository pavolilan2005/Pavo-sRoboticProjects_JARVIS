# JARVIS 3.6.1 — Corrección de visión y HOLOMAP

- Importa `QTimer` en el módulo VISIÓN para que la interfaz de cámara pueda inicializarse.
- Cambia el globo vectorial plano por una textura satelital Blue Marble local (NASA Earth Observatory, enero de 2004).
- Conserva Natural Earth como capa opcional de fronteras y como respaldo si falta la textura.
- Recupera el giro libre por arrastre, amplía el rango de zoom manual y anima la escala al navegar a resultados según la altura solicitada.
- Mantiene el renderizado local: el mapa base no depende de la red; solo la búsqueda de lugares consulta Nominatim.
- La superficie es estática y no añade tráfico de barcos o aviones en vivo.
