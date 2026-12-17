# Pavo's Robotic Projects // JARVIS 3.6.3

Versión de mantenimiento y desarrollo basada en la rama estable 3.1.0. Centraliza la configuración de nodos y periféricos, añade transporte ESP32 por Wi-Fi/TCP y prepara firmware ESP-IDF. El árbol de dispositivos es la superficie de operación; Centro de Control concentra su configuración.

## Inicio rápido

1. Instala Python 3.11 o 3.12 desde python.org.
2. Ejecuta `INSTALAR_JARVIS.bat`.
3. Ejecuta `INICIAR_JARVIS.bat`.
4. Configura Gemini, Spotify y OBS en **CENTRO DE CONTROL PRP**.
5. Ejecuta `DIAGNOSTICO_JARVIS.bat` para validar la instalación.

## Arquitectura

```text
Voz / UI / Eventos
        │
        ▼
Gemini Live + comandos locales
        │
        ▼
PRPPlatform
        │
        ├── registro de capacidades
        ├── rutinas
        ├── modos
        ├── automatizaciones
        └── bus de eventos
        │
        ├── PC / aplicaciones
        ├── Spotify / multimedia
        ├── OBS
        ├── Gmail / notificaciones
        └── ESP32 / domótica
```

Componentes principales:

- `main.py`: sesión Gemini Live, audio y enlace entre la UI y el núcleo.
- `ui.py`: interfaz futurista principal.
- `control_center_ui.py`: configuración visual.
- `prp_core/`: capacidades, rutinas, modos, automatizaciones y adaptadores.
- `prp_core/adapters/esp32.py`: único propietario de conexiones ESP32 por USB serial o Wi-Fi/TCP.
- `config/`: configuración persistente, separada del código.
- `firmware/esp32_node_espidf/`: firmware ESP-IDF, protocolo `jarvis-node-v1`, UART0 y servidor TCP.
- `firmware/esp32_node/`: firmware MicroPython antiguo conservado solo para migración.
- `prp_core/module_interface.py` y `module_loader.py`: contrato y ciclo de vida de módulos opcionales.
- `modules/`: extensiones locales descubribles por manifiesto.

Consulta `modules/README.md` para crear una extensión.

En **CENTRO DE CONTROL PRP → INICIO → CAMBIAR API KEY GEMINI** puedes
reemplazar la clave localmente; JARVIS reconecta su sesión con el nuevo valor.
La pestaña **MÓDULOS** muestra el estado de las extensiones y permite recargar
una seleccionada. La versión aparece en la cabecera. NÚCLEO y HOLOMAP ocupan
los controles fijos; DEV STUDIO, VISIÓN, DISPOSITIVOS, ESP-IDF e INTEGRACIONES
se cargan como módulos opcionales desde `modules/`.

La aplicación sigue usando **PyQt6**. La especificación adjunta propone PySide6,
pero mezclar ambos bindings en el mismo proceso rompería la interfaz actual; el
contrato de módulos usa widgets PyQt6 para mantener una sola instancia de Qt.

Consulta `docs/ARQUITECTURA_PRP.md` para más detalles.
La comparación con el plano maestro está en `docs/ANALISIS_IMPLEMENTACION_3.3.0.md`.

## Domótica ESP32

El proyecto utiliza exclusivamente el protocolo `jarvis-node-v1`.
Los nombres, alias, GPIO, tipo y estado activo se almacenan en:

- `config/nodes.json`
- `config/devices.json`
- `config/scenes.json`

Para modificar un dispositivo:

1. Abre **CENTRO DE CONTROL PRP → DISPOSITIVOS**.
2. Cambia nombre, alias, GPIO o tipo.
3. Pulsa **GUARDAR + SINCRONIZAR**.

La UI no abre puertos COM. Todas las operaciones pasan por `ESP32Adapter`, evitando conexiones duplicadas y errores de acceso al puerto.

## Audio

La configuración se guarda en `config/audio.json` y puede modificarse desde el menú **AUDIO**:

- micrófono y salida seleccionados;
- sensibilidad;
- ganancia;
- VAD adaptativo;
- calibración;
- preroll y cola de voz.

El flujo de audio abierto pertenece al runtime de Gemini. El adaptador de audio solo administra configuración y descubrimiento de dispositivos.

## Rutinas y modos

Las rutinas se guardan en `config/routines.json` y admiten:

- pasos secuenciales;
- bloques paralelos;
- esperas;
- condiciones;
- reintentos;
- pasos opcionales o críticos;
- rollback.

Los modos persistentes se encuentran en `config/modes.json` y las automatizaciones en `config/automations.json`.

## Integraciones

### Spotify

Configura `client_id`, `client_secret` y callback en **INTEGRACIONES**. El token OAuth se guarda localmente.

### OBS

Activa OBS WebSocket, define una contraseña y configura host, puerto y contraseña en **INTEGRACIONES**.

### Gmail

Guarda las credenciales OAuth de escritorio en `config/gmail_credentials.json`. El token se almacena localmente en `config/gmail_token.json`.

Los campos y descripciones están en **Centro de Control → Integraciones**. El
módulo **INTEGRACIONES** concentra los controles de OBS/Spotify y la bandeja de
Gmail.

## ESP32 con ESP-IDF

En **Centro de Control → NODOS ESP32** selecciona USB serial o Wi-Fi/TCP y
configura el puerto o la dirección IP. La tabla **DISPOSITIVOS** del Centro de
Control es la única fuente para nombres y GPIO. El módulo **DISPOSITIVOS** se
usa para conectarse y accionar salidas. El módulo **ESP-IDF** exporta el firmware
de `firmware/esp32_node_espidf/`; no compila ni flashea la placa desde JARVIS.

## Comandos locales útiles

```text
/control
/status
/home foco on
/routines
/routine modo_stream
/mode start stream
/media play
/obs status
/pc
/mail
/notifications
/audio
/mic calibrate
```

## Migración

`MIGRAR_DESDE_ANTERIOR.bat` copia únicamente datos compatibles: claves, memoria, audio, integraciones, nodos, dispositivos, escenas, rutinas, modos y automatizaciones. No copia archivos Python antiguos.

## Pruebas

```text
DIAGNOSTICO_JARVIS.bat
python -m unittest discover -s tests -v
```

Los registros se guardan en `logs/jarvis.log`.

## Seguridad

No compartas:

- `config/api_keys.json`
- `config/gmail_credentials.json`
- `config/gmail_token.json`
- tokens OAuth o secretos de Spotify/OBS.

## Versión

- Base funcional: 3.1.0
- Limpieza estructural: 3.1.1
- HOLOMAP: 3.2.0–3.2.2
- Núcleo modular opcional: 3.3.0
- Reparación de pip en el instalador: 3.3.1
- Edición de clave Gemini y gestión de módulos: 3.3.2
- Vistas de módulos y corrección de HOLOMAP: 3.4.0
- Cambios detallados: `CHANGELOG_3.6.3_HOLOMAP_GOOGLE_EARTH.md`, `CHANGELOG_3.6.2_HOLOMAP_IMAGERY.md`, `CHANGELOG_3.6.1_HOLOMAP_FIX.md`, `CHANGELOG_3.5.0_ESP32_WIFI_IDF.md` y changelogs anteriores


## HOLOMAP

HOLOMAP usa Cesium y mosaicos satelitales para acercarse al lugar; también
permite rotar, inclinar y alternar a calles. Requiere conexión para cargar las
imágenes detalladas. Sin WebEngine o red, conserva un globo Blue Marble local,
con marcadores y zoom global, pero sin calles ni detalle de alta resolución.
Consulta docs/HOLOMAP.md y los changelogs 3.6.3, 3.6.2, 3.6.1 y 3.6.0.

## VISIÓN LOCAL

La vista de cámara se limita a 30 fps para mantener la interfaz ligera. Un hilo
independiente usa MediaPipe y los modelos empaquetados en assets/models para
detectar objetos COCO y landmarks de manos sin enviar imágenes fuera del equipo.
El análisis de una captura con Gemini permanece como acción opcional y requiere
confirmación.
