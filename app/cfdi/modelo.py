"""Modelos de datos del CFDI."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from decimal import Decimal


@dataclass
class Concepto:
    descripcion: str
    cantidad: Decimal
    valor_unitario: Decimal
    importe: Decimal
    descuento: Decimal = Decimal("0")
    clave_prod_serv: str = ""
    clave_unidad: str = ""
    unidad: str = ""
    no_identificacion: str = ""
    iva: Decimal = Decimal("0")
    retenciones: Decimal = Decimal("0")


@dataclass
class Factura:
    archivo: str
    version: str
    uuid: str
    fecha: datetime | None
    serie: str
    folio: str
    tipo: str  # I ingreso, E egreso, P pago, N nómina, T traslado
    emisor_rfc: str
    emisor_nombre: str
    receptor_rfc: str
    receptor_nombre: str
    uso_cfdi: str
    subtotal: Decimal
    descuento: Decimal
    total: Decimal
    moneda: str
    tipo_cambio: Decimal
    metodo_pago: str
    forma_pago: str
    iva_trasladado: Decimal
    otros_traslados: Decimal
    retenciones: Decimal
    total_traslados_declarado: Decimal | None
    total_retenciones_declarado: Decimal | None
    conceptos: list[Concepto] = field(default_factory=list)
    fecha_timbrado: datetime | None = None
    lugar_expedicion: str = ""
    emisor_regimen: str = ""
    receptor_regimen: str = ""
    condiciones_pago: str = ""

    @property
    def total_mxn(self) -> Decimal:
        """Total convertido a pesos cuando la factura está en otra moneda."""
        if self.moneda in ("MXN", "XXX", ""):
            return self.total
        return (self.total * (self.tipo_cambio or Decimal("1"))).quantize(Decimal("0.01"))

    @property
    def folio_completo(self) -> str:
        return f"{self.serie}{'-' if self.serie and self.folio else ''}{self.folio}"

    def a_dict(self) -> dict:
        d = asdict(self)
        d.pop("conceptos")
        d["num_conceptos"] = len(self.conceptos)
        d["total_mxn"] = self.total_mxn
        d["folio_completo"] = self.folio_completo
        return d


@dataclass
class Hallazgo:
    """Problema encontrado al validar una factura."""
    uuid: str
    archivo: str
    nivel: str  # "error" o "advertencia"
    codigo: str
    mensaje: str
