from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import app
from conftest import cfdi

cliente = TestClient(app)


def test_datos_de_ejemplo_detectan_los_errores_sembrados():
    r = cliente.post("/api/ejemplo")
    assert r.status_code == 200
    datos = r.json()
    codigos = {h["codigo"] for h in datos["hallazgos"]}
    assert {"DUPLICADA", "TOTAL", "NO_ES_DE_LA_EMPRESA", "SIN_TIMBRE", "VERSION"} <= codigos
    c = datos["resumen"]["conciliacion"]
    assert c["conciliada"] > 30
    assert c["monto diferente"] >= 1
    assert c["sin factura"] >= 1


def test_excel_tiene_todas_las_hojas():
    id_ = cliente.post("/api/ejemplo").json()["id"]
    r = cliente.get(f"/api/analisis/{id_}/excel")
    assert r.status_code == 200
    wb = load_workbook(BytesIO(r.content))
    assert {"Resumen", "Facturas", "Errores y advertencias", "Conciliación", "Por mes", "Por proveedor"} <= set(wb.sheetnames)


def test_subir_facturas_sin_estado_de_cuenta():
    r = cliente.post("/api/analizar", files=[("facturas", ("a.xml", cfdi(), "text/xml"))])
    assert r.status_code == 200
    assert r.json()["resumen"]["facturas"] == 1
    assert r.json()["conciliacion"] == []


def test_archivo_que_no_es_factura_da_error_422():
    r = cliente.post("/api/analizar", files=[("facturas", ("foto.png", b"123", "image/png"))])
    assert r.status_code == 422


def test_analisis_inexistente_da_404():
    assert cliente.get("/api/analisis/noexiste").status_code == 404


def test_resultado_trae_conceptos_y_categorias():
    r = cliente.post("/api/ejemplo").json()
    assert r["resumen"]["conceptos"] > r["resumen"]["facturas"]
    f = r["facturas"][0]
    assert f["conceptos"] and {"descripcion", "clave", "categoria", "importe", "iva"} <= set(f["conceptos"][0])
    assert f["forma_pago_nombre"] and f["uso_cfdi"]
    cats = {c["categoria"] for c in r["por_categoria"]}
    assert {"Combustibles y lubricantes", "Renta de inmuebles"} <= cats


def test_excel_incluye_conceptos_y_categorias():
    import io
    from openpyxl import load_workbook
    r = cliente.post("/api/ejemplo").json()
    wb = load_workbook(io.BytesIO(cliente.get(f"/api/analisis/{r['id']}/excel").content))
    assert {"Conceptos", "Por categoría"} <= set(wb.sheetnames)
    assert wb["Conceptos"].max_row == r["resumen"]["conceptos"] + 1


def test_descarga_facturas_ordenadas_con_pdf():
    import pathlib
    import zipfile
    from app.cfdi.lector import leer_xml
    xmls = sorted(pathlib.Path("datos_ejemplo/facturas").glob("gasto_00*.xml"))[:4]
    uuid = leer_xml(xmls[1].read_bytes(), xmls[1].name).uuid
    archivos = [("facturas", (p.name, p.read_bytes(), "text/xml")) for p in xmls]
    archivos += [("facturas", (xmls[0].stem + ".pdf", b"%PDF-1.4", "application/pdf")),
                 ("facturas", (f"Factura {uuid}.pdf", b"%PDF-1.4", "application/pdf")),
                 ("facturas", ("otro.pdf", b"%PDF-1.4", "application/pdf"))]
    r = cliente.post("/api/analizar", files=archivos, data={"rfc_empresa": "EDG190215AB1"}).json()
    assert r["resumen"]["pdfs"] == {"total": 3, "emparejados": 2, "sin_xml": 1}
    z = zipfile.ZipFile(BytesIO(cliente.get(f"/api/analisis/{r['id']}/organizado").content))
    nombres = z.namelist()
    assert "indice.csv" in nombres and "_Revisar/PDF sin XML/otro.pdf" in nombres
    xml_ordenados = [n for n in nombres if n.startswith("Recibidas (gastos)/2026/07 Julio/") and n.endswith(".xml")]
    assert len(xml_ordenados) == 4
    assert sum(n.endswith(".pdf") and n.startswith("Recibidas") for n in nombres) == 2
    assert cliente.get(f"/api/analisis/{r['id']}/organizado?modo=otro").status_code == 422


def test_duplicada_va_a_revisar_y_la_original_a_su_carpeta():
    import zipfile
    r = cliente.post("/api/ejemplo").json()
    nombres = zipfile.ZipFile(BytesIO(cliente.get(f"/api/analisis/{r['id']}/organizado?modo=mes").content)).namelist()
    a1004 = [n for n in nombres if "A-1004" in n]
    assert any(n.startswith("_Revisar/Duplicadas/") for n in a1004)
    assert any(n.startswith("Recibidas (gastos)/2026/07 Julio/") for n in a1004)


def test_borrar_analisis():
    r = cliente.post("/api/ejemplo").json()
    assert cliente.delete(f"/api/analisis/{r['id']}").status_code == 200
    assert cliente.get(f"/api/analisis/{r['id']}").status_code == 404
    assert cliente.get(f"/api/analisis/{r['id']}/organizado").status_code == 404


def test_recientes_solo_en_escritorio():
    assert cliente.get("/api/recientes").status_code == 404
    assert cliente.get("/api/config").json()["modo"] == "publico"


def test_reporte_de_una_factura_en_pdf_excel_y_xml():
    from openpyxl import load_workbook
    r = cliente.post("/api/ejemplo").json()
    f = next(x for x in r["facturas"] if x["folio"] == "A-1004")
    base = f"/api/analisis/{r['id']}/factura?archivo={f['archivo']}"
    pdf = cliente.get(base + "&formato=pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert "A-1004" in pdf.headers["content-disposition"]
    wb = load_workbook(BytesIO(cliente.get(base + "&formato=excel").content))
    assert wb.sheetnames[:2] == ["Ficha", "Conceptos"]
    assert wb["Conceptos"].max_row == len(f["conceptos"]) + 1
    xml = cliente.get(base + "&formato=xml")
    assert xml.status_code == 200 and f["uuid"].encode() in xml.content
    assert cliente.get(f"/api/analisis/{r['id']}/factura?archivo=no-existe.xml").status_code == 404
    assert cliente.get(base + "&formato=word").status_code == 422


def test_reporte_de_facturas_seleccionadas():
    import zipfile
    from openpyxl import load_workbook
    r = cliente.post("/api/ejemplo").json()
    archivos = [f["archivo"] for f in r["facturas"][:3]]
    url = f"/api/analisis/{r['id']}/facturas"
    pdf = cliente.post(url, json={"archivos": archivos, "formato": "pdf"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    wb = load_workbook(BytesIO(cliente.post(url, json={"archivos": archivos, "formato": "excel"}).content))
    assert wb["Facturas"].max_row == 4
    z = zipfile.ZipFile(BytesIO(cliente.post(url, json={"archivos": archivos, "formato": "xml"}).content))
    assert sorted(z.namelist()) == sorted(archivos)
    assert cliente.post(url, json={"archivos": [], "formato": "pdf"}).status_code == 422
