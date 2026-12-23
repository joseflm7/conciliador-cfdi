"""Genera facturas CFDI 4.0 y un estado de cuenta FICTICIOS para probar el sistema.

Todas las empresas, RFC y UUID son inventados. No son documentos reales ni válidos ante el SAT.
Incluye errores a propósito (duplicada, total mal calculado, factura de otra empresa, CFDI 3.3, etc.)
para mostrar lo que el sistema detecta.

Uso: python scripts/generar_ejemplo.py
"""
from __future__ import annotations

import csv
import random
import uuid as uuidlib
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "datos_ejemplo"
random.seed(2026)

EMPRESA = ("EDG190215AB1", "EMPRESA DEMO DEL GOLFO", "601")

PROVEEDORES = [
    ("PDE180410KL2", "PAPELERIA DEMO ESTRELLA", "Papelería y artículos de oficina", (800, 4500)),
    ("TDM200101QW3", "TRANSPORTES DEMO DEL MAR", "Servicio de flete Veracruz–CDMX", (6000, 18000)),
    ("SID170822ZX4", "SOLUCIONES INFORMATICAS DEMO", "Licencias y soporte de software", (2500, 9000)),
    ("CLD150630PO5", "COMBUSTIBLES Y LUBRICANTES DEMO", "Diésel para unidades", (3000, 12000)),
    ("RAD190909MN6", "RENTAS Y ARRENDAMIENTOS DEMO", "Renta de bodega", (22000, 22000)),
    ("TEL160314BV7", "TELECOMUNICACIONES DEMO", "Internet y telefonía", (1899, 1899)),
    ("MDP210505CX8", "MANTENIMIENTO DEMO PROFESIONAL", "Mantenimiento de montacargas", (4000, 15000)),
]
# Partidas de cada factura: (ClaveProdServ, ClaveUnidad, Unidad, descripción, parte del importe, precio aproximado)
PARTIDAS = {
    "PAPELERIA DEMO ESTRELLA": [
        ("14111507", "H87", "Caja", "Papel bond tamaño carta, caja con 10 paquetes", Decimal("0.45"), 780),
        ("44121707", "H87", "Pieza", "Bolígrafos tinta azul, paquete con 12", Decimal("0.15"), 95),
        ("44103103", "H87", "Pieza", "Tóner para impresora láser", Decimal("0.40"), 1450),
    ],
    "TRANSPORTES DEMO DEL MAR": [
        ("78101802", "E48", "Servicio", "Servicio de flete terrestre Veracruz–CDMX", Decimal("0.88"), 0),
        ("84131501", "E48", "Servicio", "Seguro de mercancía en tránsito", Decimal("0.12"), 0),
    ],
    "SOLUCIONES INFORMATICAS DEMO": [
        ("43231513", "E48", "Servicio", "Licencias de software de gestión (mensual)", Decimal("0.60"), 0),
        ("81111811", "E48", "Servicio", "Soporte técnico y mantenimiento de equipos", Decimal("0.40"), 0),
    ],
    "COMBUSTIBLES Y LUBRICANTES DEMO": [
        ("15101505", "LTR", "Litro", "Diésel para unidades de reparto", Decimal("0.92"), 24.5),
        ("15121501", "LTR", "Litro", "Aceite lubricante para motor", Decimal("0.08"), 180),
    ],
    "RENTAS Y ARRENDAMIENTOS DEMO": [
        ("80131502", "E48", "Servicio", "Renta mensual de bodega", Decimal("1"), 0),
    ],
    "TELECOMUNICACIONES DEMO": [
        ("83121703", "E48", "Servicio", "Internet de fibra óptica 500 Mbps", Decimal("0.68"), 0),
        ("83111603", "E48", "Servicio", "Telefonía fija empresarial", Decimal("0.32"), 0),
    ],
    "MANTENIMIENTO DEMO PROFESIONAL": [
        ("73152108", "E48", "Servicio", "Mantenimiento preventivo de montacargas", Decimal("0.70"), 0),
        ("24101603", "H87", "Pieza", "Refacciones para montacargas", Decimal("0.30"), 650),
    ],
    "Venta de mercancía": [
        ("50161813", "XBX", "Caja", "Abarrotes surtidos, caja", Decimal("0.50"), 640),
        ("50202306", "XBX", "Caja", "Bebidas embotelladas, caja con 24", Decimal("0.30"), 310),
        ("47131811", "XBX", "Caja", "Detergente y artículos de limpieza, caja", Decimal("0.20"), 520),
    ],
    "Suministro de insumos": [
        ("50201706", "KGM", "Kilogramo", "Café de grano tostado", Decimal("0.45"), 290),
        ("14111704", "XBX", "Caja", "Servilletas y papel higiénico, caja", Decimal("0.25"), 410),
        ("47131811", "XBX", "Caja", "Artículos de limpieza, caja", Decimal("0.30"), 520),
    ],
}
UNICAS = {  # partidas de las facturas de error
    "Tóner para impresora": ("44103103", "H87", "Pieza", 1),
    "Licencia anual": ("43231513", "E48", "Servicio", 1),
    "Flete local": ("78101802", "E48", "Servicio", 1),
    "Refacciones": ("24101603", "H87", "Pieza", 1),
    "Servicio en la nube": ("81112003", "E48", "Servicio", 1),
}


def partidas(desc, importe, clave_partidas=None):
    """Divide un importe en partidas con clave del SAT, sin usar números aleatorios."""
    importe = q(importe)
    plan = PARTIDAS.get(clave_partidas or desc)
    if not plan:
        clave, cu, u, cant = UNICAS.get(desc, ("01010101", "E48", "Servicio", 1))
        return [(clave, cu, u, desc, Decimal(cant), importe)]
    filas, acumulado = [], Decimal("0")
    for i, (clave, cu, u, d, parte, precio) in enumerate(plan):
        monto = importe - acumulado if i == len(plan) - 1 else q(importe * parte)
        acumulado += monto
        cant = Decimal(str(round(float(monto) / precio, 2) if cu in ("LTR", "KGM") else max(1, round(float(monto) / precio)))) if precio else Decimal(1)
        filas.append((clave, cu, u, d, cant, monto))
    return filas


CLIENTES = [
    ("CMD180101AA1", "COMERCIAL MAYORISTA DEMO", "Venta de mercancía"),
    ("ADS190707BB2", "AUTOSERVICIO DEMO DEL SURESTE", "Venta de mercancía"),
    ("HOD200303CC3", "HOTELES DEMO DE LA COSTA", "Suministro de insumos"),
    ("RFD170909DD4", "RESTAURANTES FICTICIOS DEMO", "Suministro de insumos"),
]

D2 = Decimal("0.01")


def q(x) -> Decimal:
    return Decimal(str(x)).quantize(D2, ROUND_HALF_UP)


def xml_cfdi(*, version="4.0", uid, fecha, serie, folio, emisor, receptor, conceptos, iva_tasa=Decimal("0.16"),
             metodo="PUE", forma="03", moneda="MXN", tipo_cambio=None, total_override=None, retencion=None,
             sin_timbre=False) -> str:
    ns = "http://www.sat.gob.mx/cfd/4" if version == "4.0" else "http://www.sat.gob.mx/cfd/3"
    subtotal = sum(q(c[5]) for c in conceptos)
    iva = q(subtotal * iva_tasa)
    ret = q(subtotal * retencion) if retencion else Decimal("0")
    total = subtotal + iva - ret
    if total_override is not None:
        total = q(total_override)
    tc = f' TipoCambio="{tipo_cambio}"' if tipo_cambio else ""
    def concepto(clave, cu, u, d, cant, imp):
        vu = (imp / cant).quantize(Decimal("0.000001"), ROUND_HALF_UP)
        iva_c = q(imp * iva_tasa)
        return (f'    <cfdi:Concepto ClaveProdServ="{clave}" Cantidad="{cant}" ClaveUnidad="{cu}" Unidad="{u}" '
                f'Descripcion="{d}" ValorUnitario="{vu}" Importe="{q(imp)}" ObjetoImp="02">\n'
                f'      <cfdi:Impuestos><cfdi:Traslados><cfdi:Traslado Base="{q(imp)}" Impuesto="002" TipoFactor="Tasa" '
                f'TasaOCuota="{iva_tasa:.6f}" Importe="{iva_c}"/></cfdi:Traslados></cfdi:Impuestos>\n'
                f'    </cfdi:Concepto>')
    concs = "\n".join(concepto(*c) for c in conceptos)
    rets = (f'\n    <cfdi:Retenciones><cfdi:Retencion Impuesto="002" Importe="{ret}"/></cfdi:Retenciones>'
            if ret else "")
    tot_ret = f' TotalImpuestosRetenidos="{ret}"' if ret else ""
    timbre = "" if sin_timbre else f"""
  <cfdi:Complemento>
    <tfd:TimbreFiscalDigital xmlns:tfd="http://www.sat.gob.mx/TimbreFiscalDigital" Version="1.1"
      UUID="{uid}" FechaTimbrado="{(fecha + timedelta(minutes=3)).isoformat(timespec='seconds')}"
      RfcProvCertif="SAT970701NN3" NoCertificadoSAT="00000000000000000000"/>
  </cfdi:Complemento>"""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- DATOS FICTICIOS DE EJEMPLO: no es una factura real ni válida ante el SAT -->
<cfdi:Comprobante xmlns:cfdi="{ns}" Version="{version}" Serie="{serie}" Folio="{folio}"
  Fecha="{fecha.isoformat(timespec='seconds')}" SubTotal="{subtotal}" Moneda="{moneda}"{tc} Total="{total}"
  TipoDeComprobante="I" Exportacion="01" MetodoPago="{metodo}" FormaPago="{forma}" LugarExpedicion="91700">
  <cfdi:Emisor Rfc="{emisor[0]}" Nombre="{emisor[1]}" RegimenFiscal="601"/>
  <cfdi:Receptor Rfc="{receptor[0]}" Nombre="{receptor[1]}" UsoCFDI="G03" DomicilioFiscalReceptor="91700" RegimenFiscalReceptor="601"/>
  <cfdi:Conceptos>
{concs}
  </cfdi:Conceptos>
  <cfdi:Impuestos TotalImpuestosTrasladados="{iva}"{tot_ret}>{rets}
    <cfdi:Traslados><cfdi:Traslado Base="{subtotal}" Impuesto="002" TipoFactor="Tasa" TasaOCuota="{iva_tasa:.6f}" Importe="{iva}"/></cfdi:Traslados>
  </cfdi:Impuestos>{timbre}
</cfdi:Comprobante>
"""


def main():
    carpeta = DESTINO / "facturas"
    carpeta.mkdir(parents=True, exist_ok=True)
    for viejo in carpeta.glob("*.xml"):
        viejo.unlink()

    movimientos = []  # (fecha, descripcion, cargo, abono, referencia)
    inicio = datetime(2026, 7, 1, 10, 0)
    n = 0

    def guarda(nombre, xml):
        (carpeta / nombre).write_text(xml, encoding="utf-8")

    # --- Gastos (facturas recibidas) ---
    for mes in range(6):  # julio a diciembre 2026
        for rfc, nombre, desc, (mn, mx) in PROVEEDORES:
            if mes == 5 and random.random() < 0.4:
                continue
            n += 1
            fecha = inicio + timedelta(days=30 * mes + random.randint(0, 24), hours=random.randint(0, 6))
            importe = Decimal(random.randint(mn, mx)) + q(random.random())
            uid = str(uuidlib.UUID(int=random.getrandbits(128))).upper()
            folio = str(1000 + n)
            ret = Decimal("0.106667") if nombre.startswith("RENTAS") else None
            xml = xml_cfdi(uid=uid, fecha=fecha, serie="A", folio=folio, emisor=(rfc, nombre),
                           receptor=EMPRESA[:2], conceptos=partidas(desc, importe, nombre), retencion=ret)
            guarda(f"gasto_{n:03d}_{rfc}.xml", xml)
            subtotal = q(importe)
            total = subtotal + q(subtotal * Decimal("0.16")) - (q(subtotal * ret) if ret else 0)
            r = random.random()
            if r < 0.80:  # pagada
                pago = fecha.date() + timedelta(days=random.randint(0, 25))
                if random.random() < 0.6:
                    descb = f"SPEI ENVIADO {nombre} RFC {rfc} FOLIO {folio}"
                else:
                    descb = f"PAGO A PROVEEDOR {nombre.split()[0]} {nombre.split()[-1]}"
                movimientos.append((pago, descb, total, None, f"REF{random.randint(100000, 999999)}"))
            elif r < 0.88:  # pago parcial o con comisión: monto distinto
                pago = fecha.date() + timedelta(days=random.randint(3, 20))
                movimientos.append((pago, f"SPEI ENVIADO {nombre} RFC {rfc} ANTICIPO FOLIO {folio}",
                                    q(total * Decimal("0.5")), None, ""))
            # el resto queda sin pagar

    # --- Ventas (facturas emitidas) ---
    for k in range(18):
        n += 1
        rfc, nombre, desc = random.choice(CLIENTES)
        fecha = inicio + timedelta(days=random.randint(0, 165), hours=random.randint(0, 6))
        importe = Decimal(random.randint(15000, 90000)) + q(random.random())
        uid = str(uuidlib.UUID(int=random.getrandbits(128))).upper()
        folio = str(5000 + k)
        metodo, forma = ("PPD", "99") if k % 4 == 0 else ("PUE", "03")
        xml = xml_cfdi(uid=uid, fecha=fecha, serie="V", folio=folio, emisor=EMPRESA[:2], receptor=(rfc, nombre),
                       conceptos=partidas(desc, importe), metodo=metodo, forma=forma)
        guarda(f"venta_{n:03d}_{rfc}.xml", xml)
        total = q(importe) + q(q(importe) * Decimal("0.16"))
        if random.random() < 0.85:
            cobro = fecha.date() + timedelta(days=random.randint(1, 40))
            descb = random.choice([f"SPEI RECIBIDO {nombre} FACT V{folio}", f"DEPOSITO {nombre.split()[0]} {uid[:8]}",
                                   f"TRANSFERENCIA RECIBIDA {rfc}"])
            movimientos.append((cobro, descb, None, total, ""))

    # --- Errores a propósito ---
    errores = []
    # 1. Duplicada: copia exacta de una factura de gasto
    primera = sorted(carpeta.glob("gasto_*.xml"))[3]
    guarda("DUPLICADA_" + primera.name, primera.read_text(encoding="utf-8"))
    errores.append("factura duplicada")
    # 2. Total mal calculado
    n += 1
    fecha = datetime(2026, 9, 14, 12, 0)
    guarda(f"gasto_{n:03d}_TOTAL_MAL.xml", xml_cfdi(
        uid=str(uuidlib.UUID(int=random.getrandbits(128))).upper(), fecha=fecha, serie="A", folio=str(1000 + n),
        emisor=PROVEEDORES[0][:2], receptor=EMPRESA[:2], conceptos=partidas("Tóner para impresora", Decimal("3200")),
        total_override=Decimal("3812.00")))
    errores.append("total mal calculado")
    # 3. Factura a nombre de otra empresa
    n += 1
    guarda(f"gasto_{n:03d}_OTRA_EMPRESA.xml", xml_cfdi(
        uid=str(uuidlib.UUID(int=random.getrandbits(128))).upper(), fecha=datetime(2026, 10, 3, 9, 0), serie="A",
        folio=str(1000 + n), emisor=PROVEEDORES[2][:2], receptor=("OED050505XY9", "OTRA EMPRESA DEMO"),
        conceptos=partidas("Licencia anual", Decimal("7400"))))
    errores.append("factura de otra empresa")
    # 4. CFDI 3.3 (ya no vigente)
    n += 1
    guarda(f"gasto_{n:03d}_CFDI33.xml", xml_cfdi(
        version="3.3", uid=str(uuidlib.UUID(int=random.getrandbits(128))).upper(), fecha=datetime(2026, 8, 20, 9, 0),
        serie="A", folio=str(1000 + n), emisor=PROVEEDORES[1][:2], receptor=EMPRESA[:2],
        conceptos=partidas("Flete local", Decimal("4100"))))
    errores.append("CFDI 3.3")
    # 5. Sin timbre fiscal
    n += 1
    guarda(f"gasto_{n:03d}_SIN_TIMBRE.xml", xml_cfdi(
        uid="", fecha=datetime(2026, 11, 2, 9, 0), serie="A", folio=str(1000 + n), emisor=PROVEEDORES[6][:2],
        receptor=EMPRESA[:2], conceptos=partidas("Refacciones", Decimal("2300")), sin_timbre=True))
    errores.append("sin timbre")
    # 6. Factura en dólares (correcta) pagada en pesos
    n += 1
    usd = Decimal("850.00")
    guarda(f"gasto_{n:03d}_USD.xml", xml_cfdi(
        uid=str(uuidlib.UUID(int=random.getrandbits(128))).upper(), fecha=datetime(2026, 11, 10, 9, 0), serie="A",
        folio=str(1000 + n), emisor=PROVEEDORES[2][:2], receptor=EMPRESA[:2], conceptos=partidas("Servicio en la nube", usd),
        moneda="USD", tipo_cambio="19.85"))
    movimientos.append((datetime(2026, 11, 12).date(), f"PAGO INTERNACIONAL {PROVEEDORES[2][1]}",
                        q((usd + q(usd * Decimal('0.16'))) * Decimal("19.85")), None, ""))

    # --- Movimientos bancarios sin factura ---
    for mes in range(6):
        d = (inicio + timedelta(days=30 * mes + 27)).date()
        movimientos.append((d, "COMISION POR MANEJO DE CUENTA", Decimal("348.00"), None, ""))
        movimientos.append((d, "IVA COMISION", Decimal("55.68"), None, ""))
        movimientos.append((d - timedelta(days=12), "PAGO NOMINA QUINCENAL", q(random.randint(85000, 95000)), None, ""))
    movimientos.append((datetime(2026, 9, 5).date(), "DEPOSITO EN EFECTIVO SUCURSAL 0412", None, Decimal("12500.00"), ""))

    movimientos.sort(key=lambda m: m[0])
    with open(DESTINO / "estado_cuenta.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["BANCO DEMO — ESTADO DE CUENTA (DATOS FICTICIOS)"])
        w.writerow(["Cuenta: 0000000000  Titular: EMPRESA DEMO DEL GOLFO"])
        w.writerow([])
        w.writerow(["Fecha", "Descripción", "Referencia", "Cargo", "Abono"])
        for f, desc, cargo, abono, ref in movimientos:
            w.writerow([f.strftime("%d/%m/%Y"), desc, ref, f"{cargo:,.2f}" if cargo else "", f"{abono:,.2f}" if abono else ""])

    total_xml = len(list(carpeta.glob("*.xml")))
    print(f"Generadas {total_xml} facturas y {len(movimientos)} movimientos en {DESTINO}")
    print("Errores incluidos a propósito:", ", ".join(errores))


if __name__ == "__main__":
    main()
