# JARVIS 3.3.0 — Núcleo modular

## Añadido

- Contrato `BaseJarvisModule`, contexto limitado por módulo y manifiestos JSON.
- Descubrimiento por carpeta, activación/desactivación y orden de carga.
- Herramientas Gemini con nombres bajo el espacio del módulo.
- Fast-path local para comandos de texto y vistas PyQt6 que se agregan a la barra.
- Estado `FAULTED`: un error de carga o de herramienta desactiva esa extensión y
  conserva disponibles el núcleo y los demás módulos.
- API de descarga y recarga en caliente para extensiones.

## Limpieza

- El bus de eventos deja de aceptar nuevos eventos al cerrarse, drena su cola y
  espera brevemente a que termine su hilo.
- `CapabilityRegistry` permite retirar registros de forma individual y cierra
  su `ThreadPoolExecutor` durante el apagado.
- Los errores de suscriptores del bus quedan en el log en vez de desaparecer.

## Compatibilidad y alcance

- Se conserva PyQt6 para evitar cargar dos bindings incompatibles de Qt.
- El HUD, HOLOMAP, ESP32 y las integraciones existentes permanecen en sus
  componentes actuales; no se migran todavía como los siete módulos de la
  especificación.
- Las extensiones locales ejecutan código Python con los permisos del proceso.
