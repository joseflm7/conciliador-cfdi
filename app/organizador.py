"""Acomoda las facturas en carpetas (por tipo, mes y proveedor o cliente) y las entrega en un ZIP.

- Les pone un nombre claro: 2026-09-30_A-1025_PROVEEDOR_13834.08.xml
- Junta cada PDF con su XML (mismo nombre de archivo o el UUID en el nombre del PDF).
- Separa lo que hay que revisar: facturas con errores, duplicadas, de otra empresa y archivos ilegibles.
- Incluye un índice.csv con la ruta nueva y la original de cada archivo.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from pathlib import PurePosixPath

MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre",
         "Noviembre", "Diciembre"]

MODOS = {
    "mes_contraparte": "Por tipo, mes y proveedor o cliente",
    "mes": "Por tipo y mes",
    "contraparte": "Por tipo y proveedor o cliente",
}

CARPETA_TIPO = {"Recibida": "Recibidas (gastos)", "Emitida": "Emitidas (ventas)"}
REVISAR = "_Revisar"

_UUID = re.compile(r"[0-9A-F]{8}-?[0-9A-F]{4}-?[0-9A-F]{4}-?[0-9A-F]{4}-?[0-9A-F]{12}", re.I)


def limpio(texto: str, largo: int = 60) -> str:
    """Texto seguro para nombres de archivo y carpetas en Windows, Mac y Linux."""
    t = unicodedata.normalize("NFC", str(texto or "")).strip()
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", t)
    t = re.sub(r"[.,;]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" .")
    return t[:largo].rstrip(" .") or "Sin nombre"


def _sin_extension(nombre: str) -> str:
    return nombre.rsplit(".", 1)[0].lower()


def _uuid_normal(texto: str) -> str:
    return texto.replace("-", "").upper()


def emparejar_pdfs(facturas: list[dict], pdfs: list[tuple[str, bytes]]) -> tuple[dict[str, list[int]], list[int]]:
    """Asocia cada PDF a una factura. Devuelve ({archivo_xml: [índices de PDF]}, [índices sin pareja])."""
    por_nombre = {}
    por_uuid = {}
    for f in facturas:
        por_nombre.setdefault(_sin_extension(f["archivo"]), f["archivo"])
        if f.get("uuid"):
            por_uuid.setdefault(_uuid_normal(f["uuid"]), f["archivo"])
    parejas: dict[str, list[int]] = {}
    sueltos = []
    for i, (nombre, _) in enumerate(pdfs):
        destino = por_nombre.get(_sin_extension(nombre))
        if not destino:
            for m in _UUID.findall(nombre):
                destino = por_uuid.get(_uuid_normal(m))
                if destino:
                    break
        if destino:
            parejas.setdefault(destino, []).append(i)
        else:
            sueltos.append(i)
    return parejas, sueltos


def _contraparte(f: dict) -> tuple[str, str]:
    if f["direccion"] == "Emitida":
        return f["receptor"] or f["receptor_rfc"], f["receptor_rfc"]
    return f["emisor"] or f["emisor_rfc"], f["emisor_rfc"]


def _carpeta(f: dict, modo: str, duplicada: bool, con_error: bool) -> str:
    nombre, _ = _contraparte(f)
    if f["direccion"] == "Ajena":
        return f"{REVISAR}/De otra empresa"
    if duplicada:
        return f"{REVISAR}/Duplicadas"
    partes = [CARPETA_TIPO.get(f["direccion"], "Otras")]
    if con_error:
        partes = [REVISAR, "Con errores"]
    fecha = f.get("fecha") or ""
    if modo in ("mes_contraparte", "mes"):
        partes.append(f"{fecha[:4]}/{fecha[5:7]} {MESES[int(fecha[5:7]) - 1]}" if len(fecha) >= 7 else "Sin fecha")
    if modo in ("mes_contraparte", "contraparte"):
        partes.append(limpio(nombre, 50))
    return "/".join(partes)


def _nombre_nuevo(f: dict) -> str:
    nombre, _ = _contraparte(f)
    piezas = [f.get("fecha") or "sin-fecha", limpio(f.get("folio") or (f.get("uuid") or "")[:8] or "sin-folio", 24),
              limpio(nombre, 40), f"{f.get('total', 0):.2f}"]
    if f.get("moneda") and f["moneda"] != "MXN":
        piezas.append(f["moneda"])
    return "_".join(piezas)


def _unico(ruta: str, usadas: set[str]) -> str:
    base, ext = ruta.rsplit(".", 1)
    candidato, n = ruta, 2
    while candidato.lower() in usadas:
        candidato = f"{base} ({n}).{ext}"
        n += 1
    usadas.add(candidato.lower())
    return candidato


def organizar(resultado: dict, xmls: list[tuple[str, bytes]], pdfs: list[tuple[str, bytes]],
              modo: str = "mes_contraparte", renombrar: bool = True) -> bytes:
    """Arma el ZIP con las facturas acomodadas en carpetas."""
    if modo not in MODOS:
        modo = "mes_contraparte"
    facturas = resultado["facturas"]
    contenido_xml: dict[str, bytes] = {}
    for nombre, datos in xmls:
        contenido_xml.setdefault(nombre, datos)
    parejas, sueltos = emparejar_pdfs(facturas, pdfs)
    # Estar duplicada no es un error de la primera copia: esa va a su carpeta normal
    con_error = {h["archivo"] for h in resultado.get("hallazgos", []) if h["nivel"] == "error" and h["codigo"] != "DUPLICADA"}

    usadas: set[str] = set()
    indice = []
    vistos_uuid: set[str] = set()
    leidos = set()
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(facturas, key=lambda x: (x.get("fecha") or "", x["archivo"])):
            datos = contenido_xml.get(f["archivo"])
            if datos is None or f["archivo"] in leidos:
                continue
            leidos.add(f["archivo"])
            duplicada = bool(f.get("uuid")) and f["uuid"] in vistos_uuid
            if f.get("uuid"):
                vistos_uuid.add(f["uuid"])
            carpeta = _carpeta(f, modo, duplicada, f["archivo"] in con_error)
            base = _nombre_nuevo(f) if renombrar else PurePosixPath(f["archivo"]).stem
            ruta = _unico(f"{carpeta}/{base}.xml", usadas)
            z.writestr(ruta, datos)
            rutas_pdf = []
            for i in parejas.get(f["archivo"], []):
                ruta_pdf = _unico(ruta[:-4] + ".pdf", usadas)
                z.writestr(ruta_pdf, pdfs[i][1])
                rutas_pdf.append(ruta_pdf)
            nombre, rfc = _contraparte(f)
            indice.append({
                "Ruta nueva": ruta, "Archivo original": f["archivo"], "PDF": " | ".join(rutas_pdf),
                "Fecha": f.get("fecha", ""), "Tipo": f["direccion"], "Proveedor o cliente": nombre, "RFC": rfc,
                "Folio": f.get("folio", ""), "UUID": f.get("uuid", ""), "Total": f"{f.get('total', 0):.2f}",
                "Moneda": f.get("moneda", ""), "Validación": f["validacion"],
                "Nota": "Duplicada" if duplicada else "",
            })

        # XML que no se pudieron leer como factura
        for nombre, datos in xmls:
            if nombre not in leidos:
                leidos.add(nombre)
                ruta = _unico(f"{REVISAR}/No se pudieron leer/{limpio(PurePosixPath(nombre).stem, 80)}.xml", usadas)
                z.writestr(ruta, datos)
                indice.append({"Ruta nueva": ruta, "Archivo original": nombre, "Nota": "No es un CFDI válido o está dañado"})

        for i in sueltos:
            nombre, datos = pdfs[i]
            ruta = _unico(f"{REVISAR}/PDF sin XML/{limpio(PurePosixPath(nombre).stem, 80)}.pdf", usadas)
            z.writestr(ruta, datos)
            indice.append({"Ruta nueva": ruta, "Archivo original": nombre, "Nota": "No se encontró su XML"})

        columnas = ["Ruta nueva", "Archivo original", "PDF", "Fecha", "Tipo", "Proveedor o cliente", "RFC", "Folio",
                    "UUID", "Total", "Moneda", "Validación", "Nota"]
        texto = io.StringIO()
        w = csv.DictWriter(texto, fieldnames=columnas, extrasaction="ignore")
        w.writeheader()
        w.writerows(indice)
        z.writestr("indice.csv", "\ufeff" + texto.getvalue())
        z.writestr("LEEME.txt", _leeme(resultado, modo, len(parejas), len(sueltos)))
    return salida.getvalue()


def _leeme(resultado: dict, modo: str, con_pdf: int, pdf_sueltos: int) -> str:
    r = resultado["resumen"]
    return (
        "FACTURAS ORDENADAS - Conciliador CFDI\r\n"
        f"Empresa: {r.get('nombre_empresa') or ''} (RFC {r.get('rfc_empresa', '')})\r\n"
        f"Organización: {MODOS[modo]}\r\n\r\n"
        "Carpetas:\r\n"
        "  Recibidas (gastos)   facturas que te emitieron tus proveedores\r\n"
        "  Emitidas (ventas)    facturas que emitiste a tus clientes\r\n"
        "  _Revisar             facturas con errores, duplicadas, de otra empresa, archivos que no se pudieron\r\n"
        "                       leer y PDF sin su XML\r\n\r\n"
        "Nombre de cada archivo: fecha_folio_proveedor-o-cliente_total.xml\r\n"
        f"Facturas con su PDF: {con_pdf}. PDF sin XML: {pdf_sueltos}.\r\n"
        "indice.csv tiene la ruta nueva y el nombre original de cada archivo.\r\n"
    )
