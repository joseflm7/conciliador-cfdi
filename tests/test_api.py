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
