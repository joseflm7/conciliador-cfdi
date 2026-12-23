"""API web del Conciliador CFDI (FastAPI).

Ejecutar en local:  uvicorn app.main:app --reload
Documentación interactiva:  http://localhost:8000/docs
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .analisis import analizar
from .banco.lector import ErrorBanco
from .reportes.excel import generar_excel

RAIZ = Path(__file__).resolve().parent.parent
WEB = Path(__file__).resolve().parent / "web"
EJEMPLO = RAIZ / "datos_ejemplo"
MAX_TOTAL_BYTES = 25 * 1024 * 1024  # 25 MB por análisis

app = FastAPI(
    title="Conciliador CFDI",
    description="Lee facturas electrónicas (CFDI 3.3/4.0), detecta errores y las concilia contra el estado de cuenta bancario.",
    version="1.0.0",
)


async def _leer(archivo: UploadFile, acumulado: list[int]) -> bytes:
    datos = await archivo.read()
    acumulado[0] += len(datos)
    if acumulado[0] > MAX_TOTAL_BYTES:
        raise HTTPException(413, "Los archivos pesan más de 25 MB. Sube menos facturas por análisis.")
    return datos


def _procesar(xmls, banco, rfc) -> dict:
    db.limpiar_viejos()
    try:
        resultado = analizar(xmls, banco, rfc)
    except (ValueError, ErrorBanco) as e:
        raise HTTPException(422, str(e)) from e
    resultado["id"] = db.guardar(resultado)
    return resultado


@app.post("/api/analizar", summary="Analiza facturas y (opcional) un estado de cuenta")
async def api_analizar(
    facturas: list[UploadFile] = File(..., description="XML de CFDI o un ZIP con XML"),
    estado_cuenta: UploadFile | None = File(None, description="Estado de cuenta en CSV o Excel"),
    rfc_empresa: str = Form("", description="RFC de tu empresa (si se omite, se deduce)"),
):
    total = [0]
    xmls = [(f.filename or "factura.xml", await _leer(f, total)) for f in facturas]
    banco = None
    if estado_cuenta is not None and estado_cuenta.filename:
        banco = (estado_cuenta.filename, await _leer(estado_cuenta, total))
    return _procesar(xmls, banco, rfc_empresa)


@app.post("/api/ejemplo", summary="Ejecuta el análisis con los datos de ejemplo ficticios")
def api_ejemplo():
    xmls = [(p.name, p.read_bytes()) for p in sorted((EJEMPLO / "facturas").glob("*.xml"))]
    banco = ("estado_cuenta.csv", (EJEMPLO / "estado_cuenta.csv").read_bytes())
    return _procesar(xmls, banco, "EDG190215AB1")


@app.get("/api/ejemplo/descargar", summary="Descarga los archivos de ejemplo en un ZIP")
def api_ejemplo_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted((EJEMPLO / "facturas").glob("*.xml")):
            z.write(p, f"facturas/{p.name}")
        z.write(EJEMPLO / "estado_cuenta.csv", "estado_cuenta.csv")
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": 'attachment; filename="datos_ejemplo_ficticios.zip"'})


@app.get("/api/analisis/{id_}", summary="Consulta un análisis guardado")
def api_obtener(id_: str):
    r = db.obtener(id_)
    if not r:
        raise HTTPException(404, "El análisis no existe o ya se borró (se guardan 24 horas).")
    return r


@app.get("/api/analisis/{id_}/excel", summary="Descarga el reporte en Excel")
def api_excel(id_: str):
    r = db.obtener(id_)
    if not r:
        raise HTTPException(404, "El análisis no existe o ya se borró (se guardan 24 horas).")
    nombre = f"reporte_facturas_{r['resumen']['rfc_empresa']}.xlsx"
    return Response(generar_excel(r), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.get("/api/salud", include_in_schema=False)
def salud():
    return {"ok": True}


@app.get("/", include_in_schema=False)
def inicio():
    return FileResponse(WEB / "index.html")


app.mount("/static", StaticFiles(directory=WEB), name="static")
