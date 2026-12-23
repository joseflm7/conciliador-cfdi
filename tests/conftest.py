import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("CONCILIADOR_DB", str(RAIZ / "tests" / "_pruebas.sqlite3"))

EJEMPLO = RAIZ / "datos_ejemplo"
RFC_DEMO = "EDG190215AB1"

CFDI_BASE = """<?xml version="1.0" encoding="UTF-8"?>
<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" Version="4.0" Serie="A" Folio="77"
  Fecha="2026-10-01T10:00:00" SubTotal="{subtotal}" Total="{total}" Moneda="MXN" TipoDeComprobante="I"
  MetodoPago="PUE" FormaPago="03">
  <cfdi:Emisor Rfc="{emisor}" Nombre="PROVEEDOR DE PRUEBA" RegimenFiscal="601"/>
  <cfdi:Receptor Rfc="{receptor}" Nombre="EMPRESA DE PRUEBA" UsoCFDI="G03"/>
  <cfdi:Conceptos>
    <cfdi:Concepto Cantidad="1" Descripcion="Servicio" ValorUnitario="{subtotal}" Importe="{subtotal}"/>
  </cfdi:Conceptos>
  <cfdi:Impuestos TotalImpuestosTrasladados="{iva}">
    <cfdi:Traslados><cfdi:Traslado Base="{subtotal}" Impuesto="002" TipoFactor="Tasa" TasaOCuota="0.160000" Importe="{iva}"/></cfdi:Traslados>
  </cfdi:Impuestos>
  <cfdi:Complemento>
    <tfd:TimbreFiscalDigital xmlns:tfd="http://www.sat.gob.mx/TimbreFiscalDigital" UUID="{uuid}" FechaTimbrado="2026-10-01T10:05:00"/>
  </cfdi:Complemento>
</cfdi:Comprobante>"""


def cfdi(subtotal="1000.00", iva="160.00", total="1160.00", emisor="PPR200101AB1", receptor=RFC_DEMO,
         uuid="11111111-2222-3333-4444-555555555555") -> bytes:
    return CFDI_BASE.format(subtotal=subtotal, iva=iva, total=total, emisor=emisor, receptor=receptor, uuid=uuid).encode()
