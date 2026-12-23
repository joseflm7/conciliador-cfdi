"""Reporte en PDF de una o varias facturas: datos, conceptos, totales, errores y conciliación con el banco."""
from __future__ import annotations

import io
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

AZUL = colors.HexColor("#1F4E79")
GRIS = colors.HexColor("#5B6573")
LINEA = colors.HexColor("#D9DEE5")
FONDO = colors.HexColor("#F3F5F8")
NIVEL_COLOR = {"error": colors.HexColor("#B42318"), "advertencia": colors.HexColor("#B54708"),
               "ok": colors.HexColor("#067647")}
VALIDACION = {"error": "Con errores", "advertencia": "Con advertencias", "ok": "Correcta"}
CONCILIACION = {
    "conciliada": "Conciliada con el banco", "probable": "Probable (coincide el monto)",
    "monto diferente": "Monto diferente al del banco", "sin movimiento": "Sin movimiento en el banco",
    "sin estado de cuenta": "Sin estado de cuenta", "no aplica": "No aplica",
}

_base = getSampleStyleSheet()
E = {
    "titulo": ParagraphStyle("t", parent=_base["Title"], fontName="Helvetica-Bold", fontSize=17, leading=21,
                             alignment=0, textColor=AZUL, spaceAfter=2),
    "sub": ParagraphStyle("s", parent=_base["Normal"], fontSize=9, leading=12, textColor=GRIS),
    "h": ParagraphStyle("h", parent=_base["Heading3"], fontName="Helvetica-Bold", fontSize=10.5, leading=13,
                        textColor=AZUL, spaceBefore=10, spaceAfter=4),
    "n": ParagraphStyle("n", parent=_base["Normal"], fontSize=9, leading=12),
    "c": ParagraphStyle("c", parent=_base["Normal"], fontSize=8.5, leading=11),
    "cs": ParagraphStyle("cs", parent=_base["Normal"], fontSize=7.5, leading=9.5, textColor=GRIS),
    "num": ParagraphStyle("num", parent=_base["Normal"], fontSize=8.5, leading=11, alignment=TA_RIGHT),
    "et": ParagraphStyle("et", parent=_base["Normal"], fontSize=8, leading=10, textColor=GRIS),
    "etd": ParagraphStyle("etd", parent=_base["Normal"], fontSize=8, leading=10, textColor=GRIS, alignment=TA_RIGHT),
    "total": ParagraphStyle("tot", parent=_base["Normal"], fontName="Helvetica-Bold", fontSize=16, leading=19,
                            alignment=TA_RIGHT),
}


def _p(texto, estilo="n"):
    return Paragraph(escape(str(texto if texto is not None else "")), E[estilo])


def _din(v) -> str:
    return "" if v is None else f"${v:,.2f}"


def _num(v) -> str:
    return f"{v:,.4f}".rstrip("0").rstrip(".")


def _fecha(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return iso or "—"


def _contraparte(f):
    return f["receptor"] if f["direccion"] == "Emitida" else f["emisor"]


def _datos(filas, ancho):
    """Tabla de dos columnas etiqueta / valor."""
    t = Table([[_p(e, "et"), _p(v)] for e, v in filas if v not in ("", None)], colWidths=[32 * mm, ancho - 32 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 1)]))
    return t


def _bloque_factura(f, hallazgos, conciliacion, ancho):
    partes = []
    tipo = {"Recibida": "Factura recibida (gasto)", "Emitida": "Factura emitida (venta)"}.get(f["direccion"], "Factura de otra empresa")
    estado = VALIDACION.get(f["validacion"], f["validacion"])
    color = NIVEL_COLOR.get(f["validacion"], GRIS)
    cab = Table([[
        [_p(f"{tipo} · CFDI {f['version']}", "sub"), Paragraph(escape(_contraparte(f) or "—"), E["titulo"]),
         _p(f"Folio {f['folio'] or '—'} · {_fecha(f['fecha'])} · {f['moneda']}", "sub")],
        [Paragraph(f"{_din(f['total'])}" + (f" <font size=9>{escape(f['moneda'])}</font>" if f["moneda"] != "MXN" else ""), E["total"]),
         Paragraph(f"<b>{escape(estado)}</b>", ParagraphStyle("e", parent=E["num"], textColor=color)),
         _p(CONCILIACION.get(f["conciliacion"], f["conciliacion"]), "num")],
    ]], colWidths=[ancho * 0.64, ancho * 0.36])
    cab.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("LINEBELOW", (0, 0), (-1, 0), 0.8, AZUL),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    partes.append(cab)

    if hallazgos:
        partes.append(_p("Qué revisar", "h"))
        filas = [[Paragraph(f'<font color="#{NIVEL_COLOR[h["nivel"]].hexval()[2:]}"><b>{"Error" if h["nivel"] == "error" else "Advertencia"}</b></font>', E["c"]),
                  _p(h["mensaje"], "c")] for h in hallazgos]
        t = Table(filas, colWidths=[24 * mm, ancho - 24 * mm])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 4),
                               ("BACKGROUND", (0, 0), (-1, -1), FONDO), ("LINEBELOW", (0, 0), (-1, -2), 0.4, LINEA)]))
        partes.append(t)

    # Conceptos
    partes.append(_p(f"Conceptos ({len(f['conceptos'])})", "h"))
    filas = [[_p("Descripción", "et"), _p("Cantidad", "etd"), _p("Precio unitario", "etd"), _p("Importe", "etd"), _p("IVA", "etd")]]
    for c in f["conceptos"]:
        detalle = f"{c['categoria']} · clave {c['clave']}" + (f" · código {c['no_identificacion']}" if c["no_identificacion"] else "")
        filas.append([[_p(c["descripcion"], "c"), _p(detalle, "cs")],
                      _p(f"{_num(c['cantidad'])} {c['unidad'] or c['clave_unidad']}", "num"),
                      _p(_din(c["valor_unitario"]), "num"),
                      _p(_din(c["importe"]) + (f" (−{_din(c['descuento'])})" if c["descuento"] else ""), "num"),
                      _p(_din(c["iva"]), "num")])
    t = Table(filas, colWidths=[ancho - 112 * mm, 26 * mm, 28 * mm, 30 * mm, 28 * mm], repeatRows=1)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 0.8, AZUL),
                           ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINEA), ("LEFTPADDING", (0, 0), (-1, -1), 3),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("ALIGN", (1, 0), (-1, 0), "RIGHT")]))
    partes.append(t)

    tot = [("Subtotal", _din(f["subtotal"]))]
    if f["descuento"]:
        tot.append(("Descuento", "−" + _din(f["descuento"])))
    tot.append(("IVA trasladado", _din(f["iva"])))
    if f["retenciones"]:
        tot.append(("Retenciones", "−" + _din(f["retenciones"])))
    tot.append(("Total", _din(f["total"]) + (f" {f['moneda']}" if f["moneda"] != "MXN" else "")))
    if f["moneda"] != "MXN":
        tot.append((f"Total en MXN (TC {_num(f['tipo_cambio'])})", _din(f["total_mxn"])))
    t = Table([[_p(e, "num"), _p(v, "num")] for e, v in tot], colWidths=[ancho - 40 * mm, 40 * mm])
    t.setStyle(TableStyle([("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("LINEABOVE", (0, -1), (-1, -1), 0.6, AZUL),
                           ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    partes.append(Spacer(1, 4))
    partes.append(t)

    # Emisor, receptor, pago y timbrado en dos columnas
    media = (ancho - 8 * mm) / 2
    izq = [_p("Emisor", "h"), _datos([("Nombre", f["emisor"]), ("RFC", f["emisor_rfc"]), ("Régimen", f["emisor_regimen"])], media),
           _p("Receptor", "h"), _datos([("Nombre", f["receptor"]), ("RFC", f["receptor_rfc"]), ("Régimen", f["receptor_regimen"]),
                                        ("Uso del CFDI", f["uso_cfdi"])], media)]
    der = [_p("Pago", "h"), _datos([("Método", f["metodo_pago_nombre"]), ("Forma", f["forma_pago_nombre"]),
                                    ("Condiciones", f["condiciones_pago"]), ("Moneda", f["moneda"])], media),
           _p("Timbrado", "h"), _datos([("UUID", f["uuid"] or "Sin timbre"), ("Emitida", f["fecha_hora"].replace("T", " ")),
                                        ("Timbrada", f["fecha_timbrado"].replace("T", " ")),
                                        ("Lugar (CP)", f["lugar_expedicion"]), ("Archivo", f["archivo"])], media)]
    t = Table([[izq, der]], colWidths=[media + 8 * mm, media])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    partes.append(t)

    if conciliacion:
        partes.append(_p("Conciliación con el banco", "h"))
        c = conciliacion
        filas = [("Estado", CONCILIACION.get(c["estado"], c["estado"])), ("Detalle", c.get("motivo", ""))]
        if c.get("descripcion_banco"):
            filas += [("Movimiento", c["descripcion_banco"]), ("Fecha", _fecha(c.get("fecha_banco"))),
                      ("Monto en banco", _din(c.get("monto_banco")))]
            if c.get("diferencia"):
                filas.append(("Diferencia", _din(c["diferencia"])))
        partes.append(KeepTogether(_datos(filas, ancho)))
    return partes


def _resumen_varias(facturas, r, ancho):
    filas = [[_p(t, "etd" if t == "Total" else "et") for t in ("Fecha", "Folio", "Proveedor o cliente", "Tipo", "Total", "Validación")]]
    for f in facturas:
        filas.append([_p(_fecha(f["fecha"]), "c"), _p(f["folio"], "c"), _p(_contraparte(f), "c"), _p(f["direccion"], "c"),
                      _p(_din(f["total_mxn"]), "num"), _p(VALIDACION.get(f["validacion"], f["validacion"]), "c")])
    filas.append(["", "", "", _p("Total MXN", "num"), Paragraph(f"<b>{_din(sum(f['total_mxn'] for f in facturas))}</b>", E["num"]), ""])
    t = Table(filas, colWidths=[22 * mm, 24 * mm, ancho - 128 * mm, 22 * mm, 30 * mm, 30 * mm], repeatRows=1)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 0.8, AZUL),
                           ("LINEBELOW", (0, 1), (-1, -2), 0.4, LINEA), ("LINEABOVE", (0, -1), (-1, -1), 0.6, AZUL)]))
    return [Paragraph("Reporte de facturas seleccionadas", E["titulo"]),
            _p(f"{r.get('nombre_empresa') or 'Empresa'} · RFC {r.get('rfc_empresa', '')} · {len(facturas)} facturas", "sub"),
            Spacer(1, 8), t, PageBreak()]


def generar_pdf(resultado: dict, archivos: list[str]) -> bytes:
    """PDF con una página (o más) por cada factura pedida, en el orden de fecha."""
    pedidas = set(archivos)
    facturas = sorted((f for f in resultado["facturas"] if f["archivo"] in pedidas),
                      key=lambda f: (f.get("fecha") or "", f["archivo"]))
    if not facturas:
        raise ValueError("Ninguna de las facturas pedidas está en este análisis.")
    hall = {}
    for h in resultado["hallazgos"]:
        hall.setdefault(h["archivo"], []).append(h)
    conc = {c["factura"]: c for c in resultado["conciliacion"] if c.get("factura")}

    salida = io.BytesIO()
    margen = 16 * mm
    doc = SimpleDocTemplate(salida, pagesize=letter, leftMargin=margen, rightMargin=margen, topMargin=14 * mm,
                            bottomMargin=16 * mm, title="Reporte de facturas", author="Conciliador CFDI")
    ancho = letter[0] - 2 * margen
    historia = []
    if len(facturas) > 1:
        historia += _resumen_varias(facturas, resultado["resumen"], ancho)
    for i, f in enumerate(facturas):
        if i:
            historia.append(PageBreak())
        historia += _bloque_factura(f, hall.get(f["archivo"], []), conc.get(f["archivo"]), ancho)

    generado = datetime.now().strftime("%d/%m/%Y %H:%M")

    def pie(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(GRIS)
        canvas.drawString(margen, 9 * mm, f"Conciliador CFDI · generado el {generado}")
        canvas.drawRightString(letter[0] - margen, 9 * mm, f"Página {doc_.page}")
        canvas.restoreState()

    doc.build(historia, onFirstPage=pie, onLaterPages=pie)
    return salida.getvalue()
