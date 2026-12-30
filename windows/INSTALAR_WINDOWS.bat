@echo off
setlocal
cd /d "%~dp0"
echo OAN Energy Monitor 1.7 Community - instalacion local / local setup
where py >nul 2>&1
if errorlevel 1 goto python_missing
py -3 -c "import sys, tkinter; assert sys.version_info >= (3,10), 'Python 3.10+ required'"
if errorlevel 1 goto python_missing
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv ".venv"
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "import tkinter, meshcore; print('Python/Tk/meshcore OK')"
if errorlevel 1 goto failed
echo.
echo Listo / Ready. Ejecute / Run INICIAR_WINDOWS.bat.
pause
exit /b 0
:python_missing
echo Instale Python 3.10 o superior con Tcl/Tk y el lanzador py.
echo Install Python 3.10+ with Tcl/Tk and the py launcher: https://www.python.org/downloads/windows/
pause
exit /b 1
:failed
echo Instalacion incompleta / Setup failed. Revise el error anterior y vuelva a ejecutar.
pause
exit /b 1
