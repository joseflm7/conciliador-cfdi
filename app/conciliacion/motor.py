"""Conciliación bancaria: empareja facturas con movimientos del estado de cuenta.

Reglas:
- Facturas recibidas (gastos) se buscan en los CARGOS; facturas emitidas (ventas) en los ABONOS.
- El monto debe coincidir (tolerancia de centavos) y la fecha del movimiento debe caer cerca de la factura.
- Se da más confianza cuando la descripción del banco menciona el RFC, el nombre, el folio o el UUID.
- Cada factura y cada movimiento se usan una sola vez (se asignan primero los pares más seguros).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from ..banco.lector import Movimiento
from ..cfdi.modelo import Factura

TOLERANCIA_MONTO = Decimal("0.50")
DIAS_ANTES = 5     # el pago puede ser unos días antes (anticipos)
DIAS_DESPUES = 60  # o hasta dos meses después (crédito a proveedores)
PALABRAS_COMUNES = {"sa", "de", "cv", "s", "a", "c", "v", "rl", "sapi", "sc", "y", "la", "el", "los", "del", "sas", "srl"}

CONCILIADA = "conciliada"
PROBABLE = "probable"
DIFERENCIA = "monto diferente"
SIN_PAGO = "sin movimiento"
SIN_FACTURA = "sin factura"


@dataclass
class Resultado:
    estado: str
    factura: Factura | None
    movimiento: Movimiento | None
    confianza: int
    motivo: str
    diferencia: Decimal = Decimal("0")


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9&]+", " ", s)


def _palabras_clave(nombre: str) -> set[str]:
    return {p for p in _norm(nombre).lower().split() if len(p) > 2 and p not in PALABRAS_COMUNES}


def inferir_rfc_empresa(facturas: list[Factura]) -> str:
    """El RFC que más se repite (como emisor o receptor) suele ser el de la empresa."""
    genericos = {"XAXX010101000", "XEXX010101000", ""}
    c = Counter()
    for f in facturas:
        # En empate gana el receptor: lo normal es subir las facturas que te llegaron
        for rfc in (f.receptor_rfc, f.emisor_rfc):
            if rfc not in genericos:
                c[rfc] += 1
    return c.most_common(1)[0][0] if c else ""


def direccion(f: Factura, rfc_empresa: str) -> str | None:
    """'gasto' si la empresa recibió la factura, 'venta' si la emitió."""
    if f.tipo not in ("I", "E"):
        return None
    if f.receptor_rfc == rfc_empresa:
        return "gasto"
    if f.emisor_rfc == rfc_empresa:
        return "venta"
    return None


def _contraparte(f: Factura, dir_: str) -> tuple[str, str]:
    return (f.emisor_rfc, f.emisor_nombre) if dir_ == "gasto" else (f.receptor_rfc, f.receptor_nombre)


def _evidencia(f: Factura, m: Movimiento, dir_: str) -> tuple[int, list[str]]:
    texto = _norm(f"{m.descripcion} {m.referencia}")
    rfc, nombre = _contraparte(f, dir_)
    puntos, motivos = 0, []
    if rfc and rfc in texto.replace(" ", ""):
        puntos += 35
        motivos.append("RFC en la descripción")
    clave = _palabras_clave(nombre)
    if clave and len(clave & set(texto.lower().split())) >= max(1, min(2, len(clave))):
        puntos += 20
        motivos.append("nombre en la descripción")
    if f.folio and re.search(rf"(?<![0-9]){re.escape(f.folio)}(?![0-9])", texto):
        puntos += 20
        motivos.append("folio en la referencia")
    if f.uuid and f.uuid[:8] in texto.replace(" ", ""):
        puntos += 30
        motivos.append("UUID en la referencia")
    return puntos, motivos


def conciliar(facturas: list[Factura], movimientos: list[Movimiento], rfc_empresa: str = "") -> list[Resultado]:
    rfc_empresa = (rfc_empresa or inferir_rfc_empresa(facturas)).upper()
    # Ignora duplicadas: solo la primera aparición de cada UUID participa
    vistas, unicas = set(), []
    for f in facturas:
        clave = f.uuid or f.archivo
        if clave not in vistas:
            vistas.add(clave)
            unicas.append(f)

    candidatas = [(f, direccion(f, rfc_empresa)) for f in unicas]
    candidatas = [(f, d) for f, d in candidatas if d]

    # 1) Pares con el mismo monto y fecha razonable
    pares = []
    for f, d in candidatas:
        if f.fecha is None:
            continue
        fdate = f.fecha.date()
        for m in movimientos:
            if (d == "gasto" and not m.cargo) or (d == "venta" and not m.abono):
                continue
            if not (fdate - timedelta(days=DIAS_ANTES) <= m.fecha <= fdate + timedelta(days=DIAS_DESPUES)):
                continue
            dif = abs(m.monto - f.total_mxn)
            if dif > TOLERANCIA_MONTO:
                continue
            ev, motivos = _evidencia(f, m, d)
            dias = abs((m.fecha - fdate).days)
            puntaje = 50 + ev + max(0, 15 - dias // 4) - (5 if dif >= Decimal("0.01") else 0)
            pares.append((puntaje, f, m, motivos, dias))

    pares.sort(key=lambda p: (-p[0], p[4]))
    usadas_f, usados_m, resultados = set(), set(), []
    for puntaje, f, m, motivos, dias in pares:
        if id(f) in usadas_f or m.id in usados_m:
            continue
        usadas_f.add(id(f))
        usados_m.add(m.id)
        seguro = bool(motivos)
        texto = "mismo monto" + (", " + ", ".join(motivos) if motivos else "") + f", {dias} días de diferencia"
        resultados.append(Resultado(CONCILIADA if seguro else PROBABLE, f, m, min(puntaje, 100), texto,
                                    (m.monto - f.total_mxn)))

    # 2) Mismo proveedor/cliente identificado pero el monto no coincide (pagos parciales, comisiones, errores)
    restantes_f = [(f, d) for f, d in candidatas if id(f) not in usadas_f and f.fecha]
    for f, d in restantes_f:
        mejor = None
        fdate = f.fecha.date()
        for m in movimientos:
            if m.id in usados_m or (d == "gasto" and not m.cargo) or (d == "venta" and not m.abono):
                continue
            if not (fdate - timedelta(days=DIAS_ANTES) <= m.fecha <= fdate + timedelta(days=DIAS_DESPUES)):
                continue
            ev, motivos = _evidencia(f, m, d)
            if ev >= 35:  # RFC o UUID, o nombre + folio
                cand = (ev, m, motivos)
                if mejor is None or ev > mejor[0]:
                    mejor = cand
        if mejor:
            ev, m, motivos = mejor
            usadas_f.add(id(f))
            usados_m.add(m.id)
            dif = m.monto - f.total_mxn
            resultados.append(Resultado(DIFERENCIA, f, m, min(40 + ev // 2, 75),
                                        f"{', '.join(motivos)}; el banco muestra {dif:+,.2f} respecto a la factura", dif))

    # 3) Lo que quedó sin pareja
    for f, d in candidatas:
        if id(f) not in usadas_f:
            resultados.append(Resultado(SIN_PAGO, f, None, 0,
                                        "no se encontró el cobro en el banco" if d == "venta" else "no se encontró el pago en el banco"))
    for m in movimientos:
        if m.id not in usados_m:
            resultados.append(Resultado(SIN_FACTURA, None, m, 0, sugerencia_sin_factura(m)))
    return resultados


SUGERENCIAS = [
    (("COMISION", "IVA COMISION", "ANUALIDAD", "MANEJO DE CUENTA"),
     "comisión bancaria: el estado de cuenta del banco sirve como comprobante fiscal"),
    (("NOMINA", "SUELDO", "QUINCENA"), "pago de nómina: debe respaldarse con los CFDI de nómina de cada trabajador"),
    (("IMPUESTO", "SAT", "IMSS", "INFONAVIT", "ISR"), "pago de impuestos o cuotas: se respalda con la línea de captura o acuse"),
    (("TRASPASO", "ENTRE CUENTAS", "PROPIAS"), "traspaso entre cuentas propias: no requiere factura"),
    (("EFECTIVO",), "depósito o retiro en efectivo: identificar a qué cliente o gasto corresponde"),
]


def sugerencia_sin_factura(m: Movimiento) -> str:
    texto = _norm(m.descripcion)
    for claves, texto_sug in SUGERENCIAS:
        if any(c in texto for c in claves):
            return texto_sug
    if m.abono:
        return "cobro sin factura emitida: revisar si falta facturar al cliente"
    return "pago sin factura recibida: pedir la factura al proveedor"

