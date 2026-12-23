"""Genera el reporte en Excel a partir del resultado del análisis."""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

AZUL = "1F4E79"
MONEDA = '"$"#,##0.00'
COLORES_ESTADO = {
    "error": "F8D7DA", "advertencia": "FFF3CD", "ok": "D4EDDA",
    "conciliada": "D4EDDA", "probable": "E2EFDA", "monto diferente": "FFF3CD",
    "sin movimiento": "F8D7DA", "sin factura": "FCE4D6",
}


def _hoja_tabla(wb, titulo, columnas, filas, nombre_tabla, monedas=(), anchos=None, color_col=None):
    ws = wb.create_sheet(titulo)
    ws.append([c[0] for c in columnas])
    for f in filas:
        ws.append([f.get(c[1]) for c in columnas])
    n = len(filas) + 1
    if filas:
        ref = f"A1:{get_column_letter(len(columnas))}{n}"
        t = Table(displayName=nombre_tabla, ref=ref)
        t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        ws.add_table(t)
    for i, c in enumerate(columnas, start=1):
        letra = get_column_letter(i)
        ws.column_dimensions[letra].width = (anchos or {}).get(c[1], max(12, min(45, len(c[0]) + 4)))
        if c[1] in monedas:
            for celda in ws[letra][1:]:
                celda.number_format = MONEDA
    if color_col:
        idx = [c[1] for c in columnas].index(color_col) + 1
        for fila in ws.iter_rows(min_row=2, min_col=idx, max_col=idx):
            for celda in fila:
                color = COLORES_ESTADO.get(str(celda.value))
                if color:
                    celda.fill = PatternFill("solid", fgColor=color)
    ws.freeze_panes = "A2"
    return ws


def _hoja_facturas(wb, facturas):
    _hoja_tabla(wb, "Facturas", [
        ("Archivo", "archivo"), ("Fecha", "fecha"), ("Folio", "folio"), ("Tipo", "tipo"), ("Recibida/Emitida", "direccion"),
        ("RFC emisor", "emisor_rfc"), ("Emisor", "emisor"), ("RFC receptor", "receptor_rfc"), ("Receptor", "receptor"),
        ("Subtotal", "subtotal"), ("IVA", "iva"), ("Retenciones", "retenciones"), ("Total", "total"), ("Moneda", "moneda"),
        ("Total MXN", "total_mxn"), ("Método de pago", "metodo_pago_nombre"), ("Forma de pago", "forma_pago_nombre"),
        ("Uso del CFDI", "uso_cfdi"), ("Partidas", "num_conceptos"), ("Categorías", "categorias_texto"), ("Versión", "version"),
        ("Validación", "validacion"), ("Conciliación", "conciliacion"), ("UUID", "uuid"),
    ], facturas, "Facturas", monedas={"subtotal", "iva", "retenciones", "total", "total_mxn"},
        anchos={"archivo": 30, "emisor": 34, "receptor": 34, "uuid": 38, "metodo_pago_nombre": 30,
                "forma_pago_nombre": 30, "uso_cfdi": 30, "categorias_texto": 44}, color_col="validacion")


def _hoja_conceptos(wb, facturas):
    """Una fila por cada partida (concepto) de cada factura."""
    filas_conc = []
    for f in facturas:
        for c in f.get("conceptos", []):
            filas_conc.append({
                "fecha": f["fecha"], "folio": f["folio"], "direccion": f["direccion"],
                "contraparte": f["emisor"] if f["direccion"] == "Recibida" else f["receptor"],
                "categoria": c["categoria"], "clave": c["clave"], "descripcion": c["descripcion"],
                "cantidad": c["cantidad"], "unidad": c["unidad"] or c["clave_unidad"],
                "valor_unitario": c["valor_unitario"], "importe": c["importe"], "descuento": c["descuento"],
                "iva": c["iva"], "moneda": f["moneda"], "neto_mxn": c["neto_mxn"], "uuid": f["uuid"],
            })
    if filas_conc:
        ws_c = _hoja_tabla(wb, "Conceptos", [
            ("Fecha", "fecha"), ("Folio", "folio"), ("Recibida/Emitida", "direccion"), ("Proveedor / cliente", "contraparte"),
            ("Categoría", "categoria"), ("Clave SAT", "clave"), ("Descripción", "descripcion"), ("Cantidad", "cantidad"),
            ("Unidad", "unidad"), ("Valor unitario", "valor_unitario"), ("Importe", "importe"), ("Descuento", "descuento"),
            ("IVA", "iva"), ("Moneda", "moneda"), ("Importe neto MXN", "neto_mxn"), ("UUID", "uuid"),
        ], filas_conc, "Conceptos", monedas={"valor_unitario", "importe", "descuento", "iva", "neto_mxn"},
            anchos={"contraparte": 34, "categoria": 30, "descripcion": 48, "uuid": 38, "clave": 12})
        for celda in ws_c["H"][1:]:
            celda.number_format = "#,##0.##"


def _hoja_hallazgos(wb, hallazgos):
    _hoja_tabla(wb, "Errores y advertencias", [
        ("Nivel", "nivel"), ("Archivo", "archivo"), ("Código", "codigo"), ("Qué pasa", "mensaje"), ("UUID", "uuid"),
    ], hallazgos, "Hallazgos", anchos={"archivo": 30, "mensaje": 90, "uuid": 38, "codigo": 20}, color_col="nivel")


def _hoja_conciliacion(wb, filas):
    if filas:
        _hoja_tabla(wb, "Conciliación", [
            ("Estado", "estado"), ("Confianza %", "confianza"), ("Folio", "folio"), ("Proveedor / cliente", "contraparte"),
            ("Fecha factura", "fecha_factura"), ("Total factura", "total_factura"), ("Fecha banco", "fecha_banco"),
            ("Descripción en el banco", "descripcion_banco"), ("Monto banco", "monto_banco"), ("Diferencia", "diferencia"),
            ("Detalle", "motivo"), ("Archivo", "factura"),
        ], filas, "Conciliacion", monedas={"total_factura", "monto_banco", "diferencia"},
            anchos={"contraparte": 34, "descripcion_banco": 48, "motivo": 70, "factura": 30}, color_col="estado")


def generar_excel_facturas(resultado: dict, archivos: list[str]) -> bytes:
    """Excel solo con las facturas pedidas: ficha (si es una), facturas, conceptos, errores y conciliación."""
    pedidas = set(archivos)
    facturas = sorted((f for f in resultado["facturas"] if f["archivo"] in pedidas), key=lambda f: (f.get("fecha") or "", f["archivo"]))
    if not facturas:
        raise ValueError("Ninguna de las facturas pedidas está en este análisis.")
    wb = Workbook()
    ws = wb.active
    if len(facturas) == 1:
        f = facturas[0]
        ws.title = "Ficha"
        ws.sheet_view.showGridLines = False
        ws.column_dimensions["A"].width = 26
        ws.column_dimensions["B"].width = 60
        contraparte = f["receptor"] if f["direccion"] == "Emitida" else f["emisor"]
        ws["A1"] = contraparte
        ws["A1"].font = Font(size=15, bold=True, color=AZUL)
        ws["A2"] = f"Factura {f['direccion'].lower()} · folio {f['folio'] or '—'} · {f['fecha']}"
        ws["A2"].font = Font(color="666666")
        datos = [
            ("Total", f["total"], MONEDA), ("Moneda", f["moneda"], None), ("Total MXN", f["total_mxn"], MONEDA),
            ("Subtotal", f["subtotal"], MONEDA), ("Descuento", f["descuento"], MONEDA), ("IVA trasladado", f["iva"], MONEDA),
            ("Retenciones", f["retenciones"], MONEDA), ("Validación", f["validacion"], f["validacion"]),
            ("Conciliación", f["conciliacion"], f["conciliacion"]), ("Emisor", f["emisor"], None), ("RFC emisor", f["emisor_rfc"], None),
            ("Régimen emisor", f["emisor_regimen"], None), ("Receptor", f["receptor"], None), ("RFC receptor", f["receptor_rfc"], None),
            ("Régimen receptor", f["receptor_regimen"], None), ("Uso del CFDI", f["uso_cfdi"], None),
            ("Método de pago", f["metodo_pago_nombre"], None), ("Forma de pago", f["forma_pago_nombre"], None),
            ("UUID", f["uuid"], None), ("Emitida", f["fecha_hora"].replace("T", " "), None),
            ("Timbrada", f["fecha_timbrado"].replace("T", " "), None), ("Lugar de expedición", f["lugar_expedicion"], None),
            ("Versión", f["version"], None), ("Archivo", f["archivo"], None),
        ]
        borde = Border(bottom=Side(style="thin", color="DDDDDD"))
        for i, (et, val, fmt) in enumerate(datos, start=4):
            a, b = ws.cell(i, 1, et), ws.cell(i, 2, val)
            a.font = Font(color="555555")
            a.border = b.border = borde
            b.alignment = Alignment(horizontal="left")
            if fmt == MONEDA:
                b.number_format = MONEDA
            elif fmt in COLORES_ESTADO:
                b.fill = PatternFill("solid", fgColor=COLORES_ESTADO[fmt])
    else:
        wb.remove(ws)
        _hoja_facturas(wb, facturas)
    _hoja_conceptos(wb, facturas)
    _hoja_hallazgos(wb, [h for h in resultado["hallazgos"] if h["archivo"] in pedidas])
    _hoja_conciliacion(wb, [c for c in resultado["conciliacion"] if c.get("factura") in pedidas])
    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()



def generar_excel(resultado: dict) -> bytes:
    r = resultado["resumen"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 42
    ws.column_dimensions["B"].width = 22

    ws["A1"] = "Reporte de facturas y conciliación bancaria"
    ws["A1"].font = Font(size=16, bold=True, color=AZUL)
    ws["A2"] = f"{r['nombre_empresa'] or 'Empresa'} · RFC {r['rfc_empresa']}"
    if r.get("periodo"):
        ws["A3"] = f"Periodo de las facturas: {r['periodo']['desde']} a {r['periodo']['hasta']}"
    ws["A2"].font = ws["A3"].font = Font(color="666666")

    secciones = [
        ("Facturas", [
            ("Facturas analizadas", r["facturas"], None),
            ("Recibidas (gastos)", r["recibidas"], None),
            ("Emitidas (ventas)", r["emitidas"], None),
            ("Con errores", r["con_error"], "error"),
            ("Con advertencias", r["con_advertencia"], "advertencia"),
            ("Correctas", r["correctas"], "ok"),
        ]),
        ("Montos (pesos)", [
            ("Total de gastos facturados", r["total_gastos"], MONEDA),
            ("Total de ventas facturadas", r["total_ventas"], MONEDA),
            ("IVA acreditable (de gastos)", r["iva_acreditable"], MONEDA),
            ("IVA trasladado (de ventas)", r["iva_trasladado"], MONEDA),
            ("IVA a cargo estimado (trasladado − acreditable)", r["iva_trasladado"] - r["iva_acreditable"], MONEDA),
        ]),
    ]
    if r["movimientos"]:
        c = r["conciliacion"]
        secciones.append(("Conciliación bancaria", [
            ("Movimientos del banco", r["movimientos"], None),
            ("Conciliadas", c["conciliada"], "conciliada"),
            ("Probables (solo coincide el monto)", c["probable"], None),
            ("Con monto diferente", c["monto diferente"], "monto diferente"),
            ("Facturas sin movimiento en el banco", c["sin movimiento"], "sin movimiento"),
            ("Movimientos sin factura", c["sin factura"], "sin factura"),
            ("Pagos pendientes a proveedores", r["pendiente_pago"], MONEDA),
            ("Cobros pendientes de clientes", r["pendiente_cobro"], MONEDA),
        ]))

    fila = 5
    borde = Border(bottom=Side(style="thin", color="DDDDDD"))
    for titulo, items in secciones:
        ws.cell(fila, 1, titulo).font = Font(bold=True, size=12, color="FFFFFF")
        ws.cell(fila, 1).fill = ws.cell(fila, 2).fill = PatternFill("solid", fgColor=AZUL)
        fila += 1
        for etiqueta, valor, fmt in items:
            a, b = ws.cell(fila, 1, etiqueta), ws.cell(fila, 2, valor)
            a.border = b.border = borde
            b.alignment = Alignment(horizontal="right")
            if fmt == MONEDA:
                b.number_format = MONEDA
            elif fmt in COLORES_ESTADO:
                b.fill = PatternFill("solid", fgColor=COLORES_ESTADO[fmt])
            fila += 1
        fila += 1
    ws.cell(fila, 1, "Generado con Conciliador CFDI · github.com/joseflm7/conciliador-cfdi").font = Font(italic=True, color="999999", size=9)

    _hoja_facturas(wb, resultado["facturas"])
    _hoja_conceptos(wb, resultado["facturas"])
    _hoja_hallazgos(wb, resultado["hallazgos"])
    _hoja_conciliacion(wb, resultado["conciliacion"])

    ws_m = _hoja_tabla(wb, "Por mes", [
        ("Mes", "etiqueta"), ("Gastos", "gastos"), ("Ventas", "ventas"),
        ("IVA acreditable", "iva_acreditable"), ("IVA trasladado", "iva_trasladado"),
    ], resultado["por_mes"], "PorMes", monedas={"gastos", "ventas", "iva_acreditable", "iva_trasladado"}, anchos={"etiqueta": 14})
    if len(resultado["por_mes"]) > 1:
        g = BarChart()
        g.title = "Gastos y ventas por mes"
        g.y_axis.numFmt = '"$"#,##0'
        g.height, g.width = 8, 18
        datos = Reference(ws_m, min_col=2, max_col=3, min_row=1, max_row=len(resultado["por_mes"]) + 1)
        g.add_data(datos, titles_from_data=True)
        g.set_categories(Reference(ws_m, min_col=1, min_row=2, max_row=len(resultado["por_mes"]) + 1))
        ws_m.add_chart(g, "G2")

    _hoja_tabla(wb, "Por proveedor", [("Proveedor", "nombre"), ("RFC", "rfc"), ("Facturas", "facturas"), ("Total", "total")],
                resultado["por_proveedor"], "PorProveedor", monedas={"total"}, anchos={"nombre": 40, "rfc": 16})
    _hoja_tabla(wb, "Por cliente", [("Cliente", "nombre"), ("RFC", "rfc"), ("Facturas", "facturas"), ("Total", "total")],
                resultado["por_cliente"], "PorCliente", monedas={"total"}, anchos={"nombre": 40, "rfc": 16})

    cats = resultado.get("por_categoria") or []
    if cats:
        ws_k = _hoja_tabla(wb, "Por categoría", [
            ("Categoría", "categoria"), ("Gastos (sin IVA)", "gastos"), ("Ventas (sin IVA)", "ventas"),
            ("Partidas", "conceptos"), ("Facturas", "facturas"),
        ], cats, "PorCategoria", monedas={"gastos", "ventas"}, anchos={"categoria": 40, "gastos": 18, "ventas": 18})
        con_gasto = [c for c in cats if c["gastos"] > 0]
        if len(con_gasto) > 1:
            g = BarChart()
            g.type = "bar"
            g.title = "Gastos por categoría (sin IVA)"
            g.x_axis.numFmt = '"$"#,##0'
            g.legend = None
            g.height, g.width = 9, 18
            g.add_data(Reference(ws_k, min_col=2, min_row=1, max_row=len(cats) + 1), titles_from_data=True)
            g.set_categories(Reference(ws_k, min_col=1, min_row=2, max_row=len(cats) + 1))
            ws_k.add_chart(g, "H2")

    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()
