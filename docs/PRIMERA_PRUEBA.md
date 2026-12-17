# Revisión manual de PRP JARVIS 3.6.0

1. Ejecuta `DIAGNOSTICO_JARVIS.bat`.
2. Inicia JARVIS y espera el estado `STANDBY`.
3. Comprueba el medidor de micrófono y di “Jarvis” con voz normal.
4. Abre **CENTRO DE CONTROL PRP**.
5. En AUDIO confirma el micrófono y salida seleccionados.
6. En NODOS ESP32 elige USB serial o Wi-Fi/TCP y guarda el endpoint del nodo.
7. En DISPOSITIVOS define los periféricos y sus GPIO; sincroniza la tabla.
8. Abre el módulo DISPOSITIVOS y usa el control de cada fila.
9. Ejecuta `/home foco on` y una orden equivalente por voz.
10. Prueba Spotify, OBS y una rutina sin cerrar JARVIS.
11. Desconecta y reconecta el nodo por el transporte configurado.
12. Déjalo abierto al menos 30 minutos y revisa `logs/jarvis.log`.

La UI principal no solicita ni abre puertos ESP32. Los nodos se conectan desde
el módulo DISPOSITIVOS usando la configuración guardada en Centro de Control.
