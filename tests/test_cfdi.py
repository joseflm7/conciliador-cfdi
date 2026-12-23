import io
import zipfile
from datetime import datetime
from decimal import Decimal

import pytest

from app.cfdi.lector import ErrorLectura, leer_archivos, leer_xml
from app.cfdi.validador import validar
from conftest import RFC_DEMO, cfdi

HOY = datetime(2026, 12, 23)


def codigos(facturas, rfc=RFC_DEMO):
    return {h.codigo for h in validar(facturas, rfc, hoy=HOY)}


def test_lee_los_datos_principales():
    f = leer_xml(cfdi(), "a.xml")
    assert f.version == "4.0"
    assert f.uuid == "11111111-2222-3333-4444-555555555555"
    assert f.emisor_rfc == "PPR200101AB1"
    assert f.receptor_rfc == RFC_DEMO
    assert f.subtotal == Decimal("1000.00")
    assert f.iva_trasladado == Decimal("160.00")
    assert f.total == Decimal("1160.00")
    assert f.folio_completo == "A-77"


def test_factura_correcta_no_tiene_hallazgos():
    assert codigos([leer_xml(cfdi(), "a.xml")]) == set()


def test_detecta_total_mal_calculado():
    assert "TOTAL" in codigos([leer_xml(cfdi(total="1260.00"), "a.xml")])


def test_detecta_duplicadas():
    f1, f2 = leer_xml(cfdi(), "a.xml"), leer_xml(cfdi(), "b.xml")
    assert "DUPLICADA" in codigos([f1, f2])


def test_detecta_factura_de_otra_empresa():
    assert "NO_ES_DE_LA_EMPRESA" in codigos([leer_xml(cfdi(receptor="OTR010101AA1"), "a.xml")])


def test_detecta_rfc_invalido():
    assert "RFC_INVALIDO" in codigos([leer_xml(cfdi(emisor="NOESUNRFC"), "a.xml")], rfc="")


def test_xml_mal_formado_da_error_claro():
    with pytest.raises(ErrorLectura):
        leer_xml(b"<cfdi:Comprobante", "roto.xml")


def test_no_resuelve_entidades_externas():
    """Un XML malicioso con entidades externas (XXE) no debe leer archivos del servidor."""
    malicioso = b"""<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>
    <cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" Version="4.0" Total="&e;">
    <cfdi:Emisor Rfc="AAA010101AAA"/><cfdi:Receptor Rfc="BBB010101BBB"/></cfdi:Comprobante>"""
    try:
        f = leer_xml(malicioso, "x.xml")
    except ErrorLectura:
        return  # rechazarlo también es seguro
    assert "root" not in str(f.total)


def test_lee_zip_con_varias_facturas():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("enero/a.xml", cfdi(uuid="11111111-2222-3333-4444-000000000001"))
        z.writestr("enero/b.xml", cfdi(uuid="11111111-2222-3333-4444-000000000002"))
        z.writestr("leeme.txt", "no es xml")
    facturas, errores = leer_archivos([("facturas.zip", buf.getvalue())])
    assert len(facturas) == 2
    assert errores == []


def test_comprobante_envuelto_y_retenciones():
    from app.cfdi.lector import leer_xml, ErrorLectura
    import pathlib, pytest
    original = next(pathlib.Path("datos_ejemplo/facturas").glob("*.xml")).read_bytes()
    cuerpo = original.split(b"?>", 1)[1] if original.startswith(b"<?xml") else original
    envuelto = b"<Documento><Datos/>" + cuerpo + b"</Documento>"
    assert leer_xml(envuelto, "envuelto.xml").uuid
    ret = b'<retenciones:Retenciones xmlns:retenciones="http://www.sat.gob.mx/esquemas/retencionpago/2"/>'
    with pytest.raises(ErrorLectura, match="retenciones"):
        leer_xml(ret, "r.xml")


def test_categoria_por_clave_sat():
    from app.cfdi.catalogos import SIN_CLASIFICAR, categoria
    assert categoria("15101505") == "Combustibles y lubricantes"
    assert categoria("80131502") == "Renta de inmuebles"  # la familia gana al segmento
    assert categoria("01010101") == SIN_CLASIFICAR
    assert categoria("") == SIN_CLASIFICAR


def test_lee_detalle_de_conceptos():
    import pathlib
    from app.cfdi.lector import leer_xml
    archivo = next(p for p in sorted(pathlib.Path("datos_ejemplo/facturas").glob("gasto_*CLD150630PO5.xml")))
    f = leer_xml(archivo.read_bytes(), archivo.name)
    assert len(f.conceptos) == 2
    diesel = f.conceptos[0]
    assert diesel.clave_prod_serv == "15101505" and diesel.unidad == "Litro"
    assert diesel.iva > 0
    assert f.emisor_regimen == "601" and f.lugar_expedicion == "91700"


def test_nombres_seguros_para_carpetas():
    from app.organizador import limpio
    assert limpio('ACME, S.A. de C.V.: "Norte"/Sur') == "ACME S A de C V Norte Sur"
    assert limpio("") == "Sin nombre"
