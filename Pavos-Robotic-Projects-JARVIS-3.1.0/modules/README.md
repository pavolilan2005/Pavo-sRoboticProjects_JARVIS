# Extensiones de JARVIS

Cada subcarpeta con `manifest.json` es un módulo opcional. JARVIS los descubre
al arrancar, los ordena por `order` y continúa si uno está deshabilitado o falla.
Los fallos se registran en el log y aíslan ese módulo.

```text
modules/
└── mod_example/
    ├── manifest.json
    └── plugin.py
```

Ejemplo de manifiesto:

```json
{
  "id": "mod_example",
  "name": "Ejemplo",
  "icon": "◇",
  "version": "1.0.0",
  "order": 100,
  "enabled": true,
  "permissions": [],
  "entry_point": "plugin.py:Plugin"
}
```

El `id` debe coincidir con la carpeta. `enabled: false` omite la carga. El punto
de entrada debe permanecer dentro de la carpeta del módulo.

```python
from prp_core.module_interface import BaseJarvisModule, ModuleTool
from prp_core.models import ActionResult


class Plugin(BaseJarvisModule):
    @property
    def module_id(self):
        return "mod_example"

    @property
    def display_name(self):
        return "Ejemplo"

    async def on_load(self):
        pass

    async def on_unload(self):
        pass

    def get_ai_tools(self):
        return [
            ModuleTool(
                name="saludo",
                description="Devuelve un saludo local.",
                handler=lambda _params: ActionResult.success("Hola."),
                parameters={"type": "OBJECT", "properties": {}, "required": []},
            )
        ]
```

Las herramientas de `ModuleTool` se registran como `mod_example.saludo`, aparecen
en las declaraciones de Gemini y se eliminan si el módulo falla. También se
pueden registrar capacidades durante `on_load` con
`self.ctx.register_capability(nombre, descripción, función, schema=...)`.
Los nombres quedan bajo el prefijo del módulo para evitar colisiones.

`get_fast_path_commands()` puede devolver un diccionario de expresiones regulares
a funciones. Las funciones reciben un `re.Match`; una coincidencia escrita se
ejecuta localmente antes de enviar el texto a Gemini. Para una vista, devuelve un
`QWidget` de **PyQt6** desde `get_ui_widget()`.

Los métodos `on_load` y `on_unload` son asíncronos. Mantén ligeras las tareas de
inicio; para I/O bloqueante usa `await asyncio.to_thread(...)`. El cargador ofrece
`await platform.module_loader.reload("mod_example")` para recargar un módulo.

`permissions` documenta los permisos que necesita una extensión; no es una
sandbox. El código Python del módulo corre con los permisos del proceso JARVIS,
así que instala solo extensiones de confianza.

## Alcance de esta versión

Las vistas principales **NÚCLEO** y **HOLOMAP** siguen integradas en la ventana
principal. Esta versión añade módulos cargables para:

- **DEV STUDIO**: explorador y editor de texto/código del proyecto; ejecutar un
  archivo Python requiere una acción explícita y usa el entorno local.
- **VISIÓN**: detección local básica de rostros y vista previa de una cámara
  OpenCV que solo se enciende al pulsar el botón. Permite guardar capturas en
  `captures/vision/` y analizarlas con Gemini después de confirmarlo.
- **DISPOSITIVOS**: árbol interactivo de nodos USB/Wi-Fi y periféricos; cada
  salida ofrece un control directo de encendido o apagado.
- **ESP-IDF**: previsualización de la configuración central y exportación del
  proyecto de firmware ESP-IDF; no duplica la edición de nodos o GPIO.
- **INTEGRACIONES**: operación de OBS y Spotify, y lectura de correo no leído
  en Gmail. Las credenciales y sus descripciones permanecen en Centro de
  Control → Integraciones.

La vista de cámara reconoce rostros de forma local, pero no incluye detección
general de objetos. El análisis Gemini es manual y envía solo la captura actual
después de confirmación. El módulo ESP-IDF exporta el código fuente, pero no
compila ni flashea la placa desde JARVIS. Las métricas de telemetría
avanzada, Whisper y Edge-TTS de la especificación se mantienen como trabajo
posterior.
