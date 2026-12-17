@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8:replace

where py >nul 2>&1
if not errorlevel 1 (
    set "BASEPY=py -3.11"
) else (
    set "BASEPY=python"
)

%BASEPY% -c "import sys; raise SystemExit(0 if (3,11) <= sys.version_info < (3,13) else 1)"
if errorlevel 1 (
    echo Pavo's Robotic Projects // JARVIS recomienda Python 3.11 o 3.12 de python.org.
    echo La version de Microsoft Store puede funcionar, pero Python 3.13 todavia rompe algunas dependencias de audio.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno virtual PRP...
    %BASEPY% -m venv .venv || goto :error
)

set "PY=.venv\Scripts\python.exe"
%PY% -c "import sys; raise SystemExit(0 if (3,11) <= sys.version_info < (3,13) else 1)"
if errorlevel 1 goto :venv_error

%PY% -m pip --version >nul 2>&1
if errorlevel 1 (
    echo pip no esta disponible en .venv. Restaurando pip incluido con Python...
    %PY% -m ensurepip --upgrade
    if errorlevel 1 goto :pip_error
)

%PY% -m pip install --upgrade pip setuptools wheel || goto :error
rem Evita mezclar wheels que escriben sobre el mismo paquete cv2.
%PY% -m pip uninstall -y opencv-python opencv-python-headless opencv-contrib-python-headless >nul 2>&1
%PY% -m pip install -r requirements.txt || goto :error
%PY% -m playwright install chromium

if not exist "config\api_keys.json" copy /y "config\api_keys.example.json" "config\api_keys.json" >nul

echo.
echo Instalacion completada.
echo 1. Ejecuta INICIAR_JARVIS.bat

echo 2. Abre CENTRO DE CONTROL para configurar ESP32, OBS, Spotify y Gmail.
pause
exit /b 0

:error
echo.
echo La instalacion fallo. Revisa el mensaje anterior.
pause
exit /b 1

:venv_error
echo.
echo El entorno .venv no usa Python 3.11 o 3.12.
echo Revisa la version indicada en .venv\pyvenv.cfg y vuelve a ejecutar el instalador.
pause
exit /b 1

:pip_error
echo.
echo No se pudo recuperar pip mediante ensurepip.
echo Repara Python 3.11 o 3.12 e incluye el componente pip.
echo Despues vuelve a ejecutar INSTALAR_JARVIS.bat.
pause
exit /b 1
