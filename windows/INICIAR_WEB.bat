@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Ejecute primero / Run first INSTALAR_WINDOWS.bat
    pause
    exit /b 1
)
".venv\Scripts\python.exe" visor_web.py --open
if errorlevel 1 pause
