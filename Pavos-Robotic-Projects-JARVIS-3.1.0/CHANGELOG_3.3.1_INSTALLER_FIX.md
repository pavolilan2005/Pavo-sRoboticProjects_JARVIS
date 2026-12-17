# JARVIS 3.3.1 — Reparación del instalador

- El instalador comprueba que `.venv` use Python 3.11 o 3.12.
- Si falta el módulo `pip`, lo restaura desde `ensurepip` incluido en Python antes
  de actualizar pip e instalar `requirements.txt`.
- Si `ensurepip` no está disponible, muestra instrucciones para reparar la
  instalación base de Python.
