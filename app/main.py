"""API web del Conciliador CFDI (FastAPI).

Ejecutar en local:  uvicorn app.main:app --reload
Documentación interactiva:  http://localhost:8000/docs
"""
from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db
from .analisis import analizar
from .banco.lector import ErrorBanco
from .cfdi.lector import expandir_archivos
from .organizador import MODOS, emparejar_pdfs, limpio, organizar
from .reportes.excel import generar_excel, generar_excel_facturas
from .reportes.pdf import generar_pdf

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


def _originales(id_: str) -> tuple[list, list]:
    originales = db.obtener_archivos(id_)
    if not originales:
        raise HTTPException(404, "Los archivos originales de este análisis ya no están disponibles. Vuelve a subirlos.")
    xmls, pdfs = [], []
    with zipfile.ZipFile(io.BytesIO(originales)) as z:
        for info in z.infolist():
            carpeta, _, nombre = info.filename.partition("/")
            (xmls if carpeta == "xml" else pdfs).append((nombre, z.read(info)))
    return xmls, pdfs


def _descarga(contenido: bytes, nombre: str, tipo: str) -> Response:
    ascii_ = nombre.encode("ascii", "ignore").decode() or "archivo"
    return Response(contenido, media_type=tipo, headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nombre)}"})


class PedidoReporte(BaseModel):
    archivos: list[str] = Field(..., min_length=1, max_length=5000, description="Nombres de archivo de las facturas")
    formato: str = Field("pdf", description="pdf, excel o xml")


def _reporte(id_: str, archivos: list[str], formato: str) -> Response:
    r = _obtener(id_)
    por_archivo = {f["archivo"]: f for f in r["facturas"]}
    archivos = [a for a in dict.fromkeys(archivos) if a in por_archivo]
    if not archivos:
        raise HTTPException(404, "Esas facturas no están en este análisis.")
    if len(archivos) == 1:
        f = por_archivo[archivos[0]]
        contraparte = f["receptor"] if f["direccion"] == "Emitida" else f["emisor"]
        base = f"factura_{limpio(f['folio'] or f['uuid'][:8] or 'sin-folio', 24)}_{limpio(contraparte, 40)}"
    else:
        base = f"facturas_seleccionadas_{len(archivos)}"
    if formato == "pdf":
        return _descarga(generar_pdf(r, archivos), f"{base}.pdf", "application/pdf")
    if formato == "excel":
        return _descarga(generar_excel_facturas(r, archivos), f"{base}.xlsx",
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if formato == "xml":
        xmls, pdfs = _originales(id_)
        contenido = dict(xmls)
        if len(archivos) == 1:
            if archivos[0] not in contenido:
                raise HTTPException(404, "No se encontró el XML original de esa factura.")
            return _descarga(contenido[archivos[0]], archivos[0], "application/xml")
        pedidas = [f for f in r["facturas"] if f["archivo"] in set(archivos)]
        parejas, _ = emparejar_pdfs(pedidas, pdfs)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for a in archivos:
                if a in contenido:
                    z.writestr(a, contenido[a])
                for i in parejas.get(a, []):
                    z.writestr(pdfs[i][0], pdfs[i][1])
        return _descarga(buf.getvalue(), f"{base}.zip", "application/zip")
    raise HTTPException(422, "Formato desconocido. Usa pdf, excel o xml.")


@app.get("/api/analisis/{id_}/factura", summary="Reporte de una factura (PDF, Excel o su XML original)")
def api_factura(id_: str, archivo: str = Query(..., description="Nombre de archivo de la factura"),
                formato: str = Query("pdf", description="pdf, excel o xml")):
    return _reporte(id_, [archivo], formato)


@app.post("/api/analisis/{id_}/facturas", summary="Reporte de varias facturas seleccionadas (PDF, Excel o ZIP de XML)")
def api_facturas(id_: str, pedido: PedidoReporte):
    return _reporte(id_, pedido.archivos, pedido.formato)


@app.get("/api/analisis/{id_}/organizado", summary="Descarga las facturas acomodadas en carpetas (ZIP)")
def api_organizado(id_: str,
                   modo: str = Query("mes_contraparte", description="mes_contraparte, mes o contraparte"),
                   renombrar: bool = Query(True, description="Pone a cada archivo un nombre claro")):
    r = _obtener(id_)
    if modo not in MODOS:
        raise HTTPException(422, f"Modo desconocido. Usa uno de: {', '.join(MODOS)}")
    xmls, pdfs = _originales(id_)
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
