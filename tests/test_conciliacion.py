from datetime import date

from app.banco.lector import leer_estado_cuenta
from app.cfdi.lector import leer_xml
from app.conciliacion.motor import CONCILIADA, DIFERENCIA, PROBABLE, SIN_FACTURA, SIN_PAGO, conciliar
from conftest import RFC_DEMO, cfdi

CSV = """BANCO DE PRUEBA
Fecha,Descripción,Cargo,Abono
05/10/2026,SPEI ENVIADO PROVEEDOR DE PRUEBA RFC PPR200101AB1,"1,160.00",
06/10/2026,COMISION POR MANEJO DE CUENTA,348.00,
"""


def estados(resultados):
    return sorted(r.estado for r in resultados)


def test_lee_estado_de_cuenta_con_encabezados_del_banco():
    movs = leer_estado_cuenta("banco.csv", CSV.encode())
    assert len(movs) == 2
    assert movs[0].fecha == date(2026, 10, 5)
    assert str(movs[0].cargo) == "1160.00"


def test_lee_columna_unica_de_monto_con_signo():
    csv = "Fecha;Concepto;Importe\n2026-10-05;Pago;-1160.00\n2026-10-06;Depósito;500\n"
    movs = leer_estado_cuenta("b.csv", csv.encode())
    assert [m.tipo for m in movs] == ["cargo", "abono"]


def test_concilia_por_monto_y_rfc():
    f = leer_xml(cfdi(), "a.xml")
    r = conciliar([f], leer_estado_cuenta("b.csv", CSV.encode()), RFC_DEMO)
    assert estados(r) == sorted([CONCILIADA, SIN_FACTURA])
    sin_factura = [x for x in r if x.estado == SIN_FACTURA][0]
    assert "comisión bancaria" in sin_factura.motivo


def test_solo_monto_es_probable():
    csv = "Fecha,Descripción,Cargo,Abono\n05/10/2026,TRANSFERENCIA,1160.00,\n"
    r = conciliar([leer_xml(cfdi(), "a.xml")], leer_estado_cuenta("b.csv", csv.encode()), RFC_DEMO)
    assert estados(r) == [PROBABLE]


def test_monto_diferente_cuando_coincide_el_rfc():
    csv = "Fecha,Descripción,Cargo,Abono\n05/10/2026,ANTICIPO RFC PPR200101AB1,580.00,\n"
    r = conciliar([leer_xml(cfdi(), "a.xml")], leer_estado_cuenta("b.csv", csv.encode()), RFC_DEMO)
    assert estados(r) == [DIFERENCIA]
    assert float(r[0].diferencia) == -580.0


def test_pago_fuera_de_rango_de_fechas_no_se_concilia():
    csv = "Fecha,Descripción,Cargo,Abono\n05/03/2027,PAGO RFC PPR200101AB1,1160.00,\n"
    r = conciliar([leer_xml(cfdi(), "a.xml")], leer_estado_cuenta("b.csv", csv.encode()), RFC_DEMO)
    assert estados(r) == sorted([SIN_PAGO, SIN_FACTURA])


def test_un_movimiento_no_paga_dos_facturas():
    f1 = leer_xml(cfdi(uuid="11111111-2222-3333-4444-000000000001"), "a.xml")
    f2 = leer_xml(cfdi(uuid="11111111-2222-3333-4444-000000000002"), "b.xml")
    csv = "Fecha,Descripción,Cargo,Abono\n05/10/2026,PAGO PPR200101AB1,1160.00,\n"
    r = conciliar([f1, f2], leer_estado_cuenta("b.csv", csv.encode()), RFC_DEMO)
    assert estados(r) == sorted([CONCILIADA, SIN_PAGO])
