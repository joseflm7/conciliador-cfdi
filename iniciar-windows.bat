@echo off
rem Conciliador CFDI - arranca la version de escritorio desde el codigo (necesita Python 3.11 o mas nuevo)
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Preparando el programa por primera vez, espera un momento...
    python -m venv .venv || (echo No se encontro Python. Instalalo desde https://www.python.org/downloads/ & pause & exit /b 1)
    ".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
    ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
)
".venv\Scripts\python.exe" escritorio.py
pause
