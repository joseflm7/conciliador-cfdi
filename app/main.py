"""API web del Conciliador CFDI (FastAPI).

Ejecutar en local:  uvicorn app.main:app --reload
Documentación interactiva:  http://localhost:8000/docs
"""
from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .analisis import analizar
from .banco.lector import ErrorBanco
from .cfdi.lector import expandir_archivos
from .organizador import MODOS, emparejar_pdfs, organizar
from .reportes.excel import generar_excel

RAIZ = Path(__file__).resolve().parent.parent
WEB = Path(__file__).resolve().parent / "web"
EJEMPLO = RAIZ / "datos_ejemplo"
# "local" = versión de escritorio: todo se procesa en la computadora del usuario
MODO = os.environ.get("CONCILIADOR_MODO", "publico")
MAX_MB = int(os.environ.get("CONCILIADOR_MAX_MB", "300" if MODO == "local" else "25"))
MAX_TOTAL_BYTES = MAX_MB * 1024 * 1024

app = FastAPI(
    title="Conciliador CFDI",
    description="Lee facturas electrónicas (CFDI 3.3/4.0), detecta errores y las concilia contra el estado de cuenta bancario.",
    version="1.0.0",
)


async def _leer(archivo: UploadFile, acumulado: list[int]) -> bytes:
    datos = await archivo.read()
    acumulado[0] += len(datos)
    if acumulado[0] > MAX_TOTAL_BYTES:
        raise HTTPException(413, f"Los archivos pesan más de {MAX_MB} MB. Sube menos facturas por análisis"
                                 + ("." if MODO == "local" else " o usa la versión de escritorio, que acepta más."))
    return datos


def _procesar(archivos, banco, rfc) -> dict:
    db.limpiar_viejos()
    xmls, pdfs, _ = expandir_archivos(archivos)
    try:
        resultado = analizar(xmls, banco, rfc)
    except (ValueError, ErrorBanco) as e:
        raise HTTPException(422, str(e)) from e
    parejas, sueltos = emparejar_pdfs(resultado["facturas"], pdfs)
    resultado["resumen"]["pdfs"] = {"total": len(pdfs), "emparejados": sum(len(v) for v in parejas.values()),
                                    "sin_xml": len(sueltos)}
    resultado["id"] = db.guardar(resultado)
    # Se guardan los originales (24 h en la demo) para poder descargarlos ordenados
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, datos in xmls:
            z.writestr(f"xml/{nombre}", datos)
        for nombre, datos in pdfs:
            z.writestr(f"pdf/{nombre}", datos)
    db.guardar_archivos(resultado["id"], buf.getvalue())
    return resultado


def _obtener(id_: str) -> dict:
    r = db.obtener(id_)
    if not r:
        raise HTTPException(404, "El análisis no existe o ya se borró." + ("" if MODO == "local" else " En la demo se guardan 24 horas."))
    return r


@app.post("/api/analizar", summary="Analiza facturas y (opcional) un estado de cuenta")
async def api_analizar(
    facturas: list[UploadFile] = File(..., description="XML de CFDI (y sus PDF, opcional) o un ZIP con ellos"),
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
    return _obtener(id_)


@app.get("/api/analisis/{id_}/organizado", summary="Descarga las facturas acomodadas en carpetas (ZIP)")
def api_organizado(id_: str,
                   modo: str = Query("mes_contraparte", description="mes_contraparte, mes o contraparte"),
                   renombrar: bool = Query(True, description="Pone a cada archivo un nombre claro")):
    r = _obtener(id_)
    if modo not in MODOS:
        raise HTTPException(422, f"Modo desconocido. Usa uno de: {', '.join(MODOS)}")
    originales = db.obtener_archivos(id_)
    if not originales:
        raise HTTPException(404, "Los archivos originales de este análisis ya no están disponibles. Vuelve a subirlos.")
    xmls, pdfs = [], []
    with zipfile.ZipFile(io.BytesIO(originales)) as z:
        for info in z.infolist():
            carpeta, _, nombre = info.filename.partition("/")
            (xmls if carpeta == "xml" else pdfs).append((nombre, z.read(info)))
    contenido = organizar(r, xmls, pdfs, modo=modo, renombrar=renombrar)
    nombre = f"facturas_ordenadas_{r['resumen']['rfc_empresa'] or 'empresa'}.zip"
    return Response(contenido, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.delete("/api/analisis/{id_}", summary="Borra un análisis y sus archivos")
def api_borrar(id_: str):
    if not db.borrar(id_):
        raise HTTPException(404, "El análisis no existe o ya se borró.")
    return {"ok": True}


@app.get("/api/recientes", summary="Últimos análisis (solo en la versión de escritorio)")
def api_recientes():
    if MODO != "local":
        raise HTTPException(404, "Solo disponible en la versión de escritorio.")
    return db.recientes()


@app.get("/api/config", include_in_schema=False)
def api_config():
    return {"modo": MODO, "max_mb": MAX_MB, "horas_retencion": db.HORAS_RETENCION}


@app.get("/api/analisis/{id_}/excel", summary="Descarga el reporte en Excel")
def api_excel(id_: str):
    r = _obtener(id_)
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
