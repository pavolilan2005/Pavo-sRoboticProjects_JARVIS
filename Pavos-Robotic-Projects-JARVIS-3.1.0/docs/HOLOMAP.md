# PRP Holographic Navigation System

## Qué incluye

- globo 3D de Cesium con mosaicos de imágenes satelitales;
- acercamiento continuo hasta la resolución disponible para el lugar;
- navegación libre con arrastre, rueda, inclinación y botones visibles de acercar/alejar;
- vuelos animados a países, ciudades, monumentos, direcciones y coordenadas;
- marcadores, ubicación principal, lugares guardados y selección directa;
- alternancia entre imagen satelital y cartografía de calles;
- respaldo local Blue Marble y Natural Earth cuando el visor web no esté disponible.

## Abrir y navegar

Desde la interfaz pulsa `HOLOMAP`. Busca un sitio o unas coordenadas. El mapa
vuela hasta centrar la coordenada bajo la retícula; después usa la rueda o los
botones `+`/`−` para acercarte y arrastra el globo para rotar o cambiar la inclinación. `GLOBAL` vuelve a la vista planetaria y `CASA`
regresa a la ubicación principal configurada. `VISTA: CALLES` cambia la imagen
satelital por calles; vuelve a `VISTA: SATÉLITE` para regresar a la fotografía.

También puedes escribir:

```text
/map
/map Pirámides de Giza
/map CERN
```

Por voz:

```text
Jarvis, abre el mapa.
Jarvis, llévame a las pirámides de Giza.
Jarvis, muéstrame Tokio.
Jarvis, regresa a la vista global.
Jarvis, ve a casa.
```

## Fuentes y conectividad

CesiumJS se carga desde su CDN y solicita los mosaicos de ArcGIS World Imagery
o World Street Map conforme se mueve y acerca la cámara. Por eso la vista de
calles y el acercamiento detallado requieren internet; la cobertura y nitidez
cambian por región. ArcGIS World Street Map es un servicio raster legado que
Esri ha programado retirar en diciembre de 2029; si deja de responder, usa la
vista satelital. El proveedor muestra su atribución en el propio mapa.

Si WebEngine o Cesium no cargan, JARVIS conserva un globo nativo con una textura
Blue Marble local (enero de 2004) y fronteras Natural Earth. Ese respaldo sirve
para navegación global y marcadores, pero no dispone de mosaicos detallados ni
calles.

## Configuración

`config/map.json` contiene idioma, vista inicial y ubicación principal.

`config/locations.json` contiene lugares guardados.

`config/map_cache.json` se crea automáticamente y evita repetir consultas de geocodificación.

## Arquitectura

```text
Voz / UI / comando local
          │
          ▼
NavigationAdapter
   ├── geocodificación y caché
   ├── ubicaciones guardadas
   └── comandos de cámara
          │
          ▼
HolographicMapWidget
          │
          ├── CesiumMapView → CesiumJS + ArcGIS World Imagery/World Street Map
          └── HolographicGlobeView → respaldo local Blue Marble + Natural Earth
```

La UI renderiza; `NavigationAdapter` gestiona búsqueda, configuración y persistencia.
