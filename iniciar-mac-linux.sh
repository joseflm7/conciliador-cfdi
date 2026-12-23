#!/usr/bin/env sh
# Conciliador CFDI - arranca la versión de escritorio desde el código (necesita Python 3.11 o más nuevo)
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Preparando el programa por primera vez, espera un momento..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet -r requirements.txt
fi
exec .venv/bin/python escritorio.py
