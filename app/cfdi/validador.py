"""Validaciones de facturas CFDI: cálculos, datos obligatorios y duplicados."""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal

from .modelo import Factura, Hallazgo

TOLERANCIA = Decimal("0.02")  # diferencias de redondeo permitidas
RE_RFC = re.compile(r"^[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}$")
RE_UUID = re.compile(r"^[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}$")
RFC_GENERICOS = {"XAXX010101000", "XEXX010101000"}
TIPOS = {"I": "Ingreso", "E": "Egreso", "P": "Pago", "N": "Nómina", "T": "Traslado"}


def _dinero(d: Decimal) -> str:
    return f"${d:,.2f}"


def validar(facturas: list[Factura], rfc_empresa: str = "", hoy: datetime | None = None) -> list[Hallazgo]:
    """Revisa cada factura y devuelve la lista de errores y advertencias."""
    hoy = hoy or datetime.now()
    rfc_empresa = (rfc_empresa or "").upper().strip()
    hallazgos: list[Hallazgo] = []

    def h(f: Factura, nivel: str, codigo: str, mensaje: str):
        hallazgos.append(Hallazgo(f.uuid, f.archivo, nivel, codigo, mensaje))

    conteo_uuid = Counter(f.uuid for f in facturas if f.uuid)

    for f in facturas:
        # --- Identidad y timbrado ---
        if not f.uuid:
            h(f, "error", "SIN_TIMBRE", "No tiene Timbre Fiscal Digital (UUID): no es una factura válida ante el SAT.")
        elif not RE_UUID.match(f.uuid):
            h(f, "error", "UUID_INVALIDO", f"El UUID «{f.uuid}» no tiene el formato correcto.")
        elif conteo_uuid[f.uuid] > 1:
            h(f, "error", "DUPLICADA", f"La factura está repetida {conteo_uuid[f.uuid]} veces (mismo UUID).")

        if f.version not in ("3.3", "4.0"):
            h(f, "advertencia", "VERSION", f"Versión de CFDI {f.version or 'desconocida'}; se esperaba 4.0.")
        elif f.version == "3.3":
            h(f, "advertencia", "VERSION", "Es CFDI 3.3; desde 2023 solo es válido emitir CFDI 4.0.")

        # --- RFC ---
        for rol, rfc in (("emisor", f.emisor_rfc), ("receptor", f.receptor_rfc)):
            if not RE_RFC.match(rfc):
                h(f, "error", "RFC_INVALIDO", f"El RFC del {rol} «{rfc}» no tiene un formato válido.")
        if rfc_empresa and rfc_empresa not in (f.emisor_rfc, f.receptor_rfc):
            h(f, "error", "NO_ES_DE_LA_EMPRESA",
              f"La factura no es de tu empresa: ni el emisor ({f.emisor_rfc}) ni el receptor ({f.receptor_rfc}) es {rfc_empresa}.")
        if f.receptor_rfc in RFC_GENERICOS and f.tipo == "I" and f.emisor_rfc != rfc_empresa:
            h(f, "advertencia", "RFC_GENERICO", "Está a nombre de «público en general»: no sirve para deducir.")

        # --- Fechas ---
        if f.fecha is None:
            h(f, "error", "SIN_FECHA", "No tiene fecha de emisión.")
        elif f.fecha > hoy + timedelta(days=1):
            h(f, "error", "FECHA_FUTURA", f"La fecha de emisión ({f.fecha:%d/%m/%Y}) es posterior a hoy.")
        if f.fecha and f.fecha_timbrado and (f.fecha_timbrado - f.fecha) > timedelta(hours=72):
            h(f, "advertencia", "TIMBRADO_TARDIO", "Se timbró más de 72 horas después de emitirse.")

        # --- Cálculos ---
        if f.tipo in ("I", "E"):
            suma_conceptos = sum((c.importe for c in f.conceptos), Decimal("0"))
            if f.conceptos and abs(suma_conceptos - f.subtotal) > TOLERANCIA:
                h(f, "error", "SUBTOTAL",
                  f"La suma de los conceptos ({_dinero(suma_conceptos)}) no coincide con el subtotal ({_dinero(f.subtotal)}).")

            traslados = f.iva_trasladado + f.otros_traslados
            esperado = f.subtotal - f.descuento + traslados - f.retenciones
            if abs(esperado - f.total) > TOLERANCIA:
                h(f, "error", "TOTAL",
                  f"El total no cuadra: subtotal − descuento + impuestos − retenciones = {_dinero(esperado)}, "
                  f"pero la factura dice {_dinero(f.total)} (diferencia de {_dinero(f.total - esperado)}).")

            if f.total_traslados_declarado is not None and abs(f.total_traslados_declarado - traslados) > TOLERANCIA:
                h(f, "error", "IMPUESTOS",
                  f"El total de impuestos trasladados declarado ({_dinero(f.total_traslados_declarado)}) "
                  f"no coincide con la suma del detalle ({_dinero(traslados)}).")

            base = f.subtotal - f.descuento
            if base > 0 and f.iva_trasladado > 0:
                tasa = f.iva_trasladado / base
                if not (abs(tasa - Decimal("0.16")) < Decimal("0.002") or abs(tasa - Decimal("0.08")) < Decimal("0.002")):
                    h(f, "advertencia", "TASA_IVA", f"El IVA equivale a {tasa * 100:.1f} % de la base; lo normal es 16 % (u 8 % en frontera).")

        # --- Pago y moneda ---
        if f.tipo == "I" and f.metodo_pago == "PPD" and f.forma_pago not in ("", "99"):
            h(f, "advertencia", "PPD_FORMA_PAGO", "Si el método es PPD (pago en parcialidades o diferido), la forma de pago debe ser 99 «Por definir».")
        if f.tipo == "I" and f.metodo_pago == "PPD":
            h(f, "advertencia", "REQUIERE_REP", "Es PPD: al pagarse debe emitirse un complemento de pago (REP).")
        if f.moneda not in ("MXN", "XXX", "") and f.tipo_cambio in (Decimal("0"), Decimal("1")):
            h(f, "error", "TIPO_CAMBIO", f"Está en {f.moneda} pero no indica un tipo de cambio válido.")

    return hallazgos


def resumen_por_factura(hallazgos: list[Hallazgo]) -> dict[str, str]:
    """Estado de cada factura: 'error', 'advertencia' u 'ok' (por nombre de archivo)."""
    estado: dict[str, str] = {}
    for h in hallazgos:
        if h.nivel == "error" or estado.get(h.archivo) != "error":
            estado[h.archivo] = h.nivel if estado.get(h.archivo) != "error" else "error"
    return estado
