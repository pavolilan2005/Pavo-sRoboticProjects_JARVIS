# Visión local de JARVIS

## Vista y reconocimiento

La cámara solo se abre al pulsar INICIAR CÁMARA. La captura publica el cuadro
más reciente a la interfaz, con objetivo de hasta 30 fps. Un hilo separado
analiza una muestra reciente de hasta unas 6 veces por segundo; la tasa real
depende del procesador y se muestra en pantalla. Si el análisis va más lento,
se descartan cuadros antiguos para que las cajas no se queden atrasadas.

MediaPipe EfficientDet-Lite0 detecta las 80 categorías COCO, incluidas botella
y teléfono móvil. Hand Landmarker calcula 21 puntos por mano. Ambos modelos se
leen desde assets/models y trabajan en CPU local.

El botón Gemini es independiente: solo una pulsación seguida de confirmación
envía la captura actual a Google. La detección continua nunca llama a Gemini.

## Comprobación manual

1. Ejecuta INSTALAR_JARVIS.bat si acabas de actualizar el proyecto.
2. Abre VISIÓN y pulsa INICIAR CÁMARA.
3. Comprueba que la imagen se actualiza y que la tasa de vista aparece en el estado.
4. Muestra una botella, un teléfono o la mano frente a la cámara y espera unos
   instantes a que el análisis local actualice las etiquetas.
5. Detén la cámara y comprueba que la vista se apaga.
6. Solo si deseas probar Gemini, guarda o analiza una captura y confirma el envío.

La prueba automatizada de modelos se puede hacer con una imagen sintética y no
abre la cámara.
