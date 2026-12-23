"""Versión de escritorio del Conciliador CFDI.

Arranca el programa en tu propia computadora y lo abre en el navegador. Las facturas se procesan
aquí mismo: no se suben a internet. Los análisis se guardan 30 días en tu carpeta de usuario.

Uso:  python escritorio.py          (o el ejecutable ConciliadorCFDI.exe en Windows)
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


def carpeta_datos() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "ConciliadorCFDI"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "ConciliadorCFDI"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "conciliador-cfdi"
    base.mkdir(parents=True, exist_ok=True)
    return base


def puerto_libre(preferido: int = 8765) -> int:
    for puerto in [preferido, *range(preferido + 1, preferido + 30)]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", puerto)) != 0:
                return puerto
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def abrir_cuando_este_listo(url: str) -> None:
    for _ in range(60):
        try:
            urllib.request.urlopen(url + "api/salud", timeout=1)
            break
        except OSError:
            time.sleep(0.25)
    if not os.environ.get("CONCILIADOR_SIN_NAVEGADOR"):
        webbrowser.open(url)


def main() -> None:
    datos = carpeta_datos()
    # Se configura antes de importar la app, porque la base de datos lee estas variables al cargar
    os.environ.setdefault("CONCILIADOR_MODO", "local")
    os.environ.setdefault("CONCILIADOR_DB", str(datos / "analisis.sqlite3"))
    os.environ.setdefault("HORAS_RETENCION", str(30 * 24))

    import uvicorn
    from app.main import app

    puerto = int(os.environ.get("CONCILIADOR_PUERTO") or puerto_libre())
    url = f"http://127.0.0.1:{puerto}/"
    print("=" * 60)
    print(" Conciliador CFDI · versión de escritorio")
    print(f" Abierto en: {url}")
    print(f" Tus análisis se guardan en: {datos}")
    print(" Las facturas se procesan en esta computadora; no se suben a internet.")
    print(" Para salir, cierra esta ventana.")
    print("=" * 60)
    threading.Thread(target=abrir_cuando_este_listo, args=(url,), daemon=True).start()
    # Solo escucha en 127.0.0.1: nadie más en la red puede entrar
    uvicorn.run(app, host="127.0.0.1", port=puerto, log_level="warning")


if __name__ == "__main__":
    main()
