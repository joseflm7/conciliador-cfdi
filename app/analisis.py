"""Orquesta el análisis completo: lee facturas, valida, concilia y arma el resultado para la web y el Excel."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from .banco.lector import Movimiento, leer_estado_cuenta
from .cfdi.catalogos import (FORMAS_PAGO, METODOS_PAGO, REGIMENES, SIN_CLASIFICAR, USOS_CFDI, categoria,
                             nombre as nombre_catalogo)
from .cfdi.lector import leer_archivos
from .cfdi.validador import TIPOS, validar
from .conciliacion.motor import (CONCILIADA, DIFERENCIA, PROBABLE, SIN_FACTURA, SIN_PAGO, conciliar, direccion,
                                 inferir_rfc_empresa)

MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _f(d: Decimal | None) -> float:
    return float(round(d, 2)) if d is not None else 0.0


def _tc(f) -> Decimal:
    return f.tipo_cambio if f.moneda not in ("MXN", "XXX", "") and f.tipo_cambio else Decimal(1)


def _conceptos(f) -> list[dict]:
    tc = _tc(f)
    filas = []
    for i, c in enumerate(f.conceptos, start=1):
        neto = c.importe - c.descuento
        filas.append({
            "n": i,
            "descripcion": c.descripcion,
            "clave": c.clave_prod_serv,
            "categoria": categoria(c.clave_prod_serv),
            "cantidad": float(c.cantidad),
            "clave_unidad": c.clave_unidad,
            "unidad": c.unidad,
            "no_identificacion": c.no_identificacion,
            "valor_unitario": float(c.valor_unitario),
            "importe": _f(c.importe),
            "descuento": _f(c.descuento),
            "iva": _f(c.iva),
            "retenciones": _f(c.retenciones),
            "neto_mxn": _f(neto * tc),
        })
    return filas


def analizar(archivos_xml: list[tuple[str, bytes]], estado_cuenta: tuple[str, bytes] | None = None,
             rfc_empresa: str = "", hoy: datetime | None = None) -> dict:
    facturas, errores_lectura = leer_archivos(archivos_xml)
    if not facturas:
        raise ValueError("No se pudo leer ninguna factura. " + " ".join(errores_lectura[:3]))

    rfc = (rfc_empresa or "").upper().strip() or inferir_rfc_empresa(facturas)
    hallazgos = validar(facturas, rfc, hoy=hoy)

    movimientos: list[Movimiento] = []
    if estado_cuenta:
        movimientos = leer_estado_cuenta(*estado_cuenta)
    conciliacion = conciliar(facturas, movimientos, rfc) if movimientos else []

    # Estado de cada factura (por archivo, porque las duplicadas comparten UUID)
    nivel_por_archivo: dict[str, str] = {}
    for h in hallazgos:
        if h.nivel == "error" or nivel_por_archivo.get(h.archivo) != "error":
            nivel_por_archivo[h.archivo] = h.nivel
    conc_por_archivo = {r.factura.archivo: r for r in conciliacion if r.factura}

    nombre_empresa = ""
    filas_facturas = []
    for f in facturas:
        d = direccion(f, rfc)
        if not nombre_empresa:
            nombre_empresa = f.receptor_nombre if f.receptor_rfc == rfc else (f.emisor_nombre if f.emisor_rfc == rfc else "")
        r = conc_por_archivo.get(f.archivo)
        filas_facturas.append({
            "archivo": f.archivo,
            "uuid": f.uuid,
            "fecha": f.fecha.date().isoformat() if f.fecha else "",
            "folio": f.folio_completo,
            "tipo": TIPOS.get(f.tipo, f.tipo),
            "direccion": {"gasto": "Recibida", "venta": "Emitida"}.get(d, "Ajena"),
            "emisor_rfc": f.emisor_rfc, "emisor": f.emisor_nombre,
            "receptor_rfc": f.receptor_rfc, "receptor": f.receptor_nombre,
            "subtotal": _f(f.subtotal), "iva": _f(f.iva_trasladado), "retenciones": _f(f.retenciones),
            "total": _f(f.total), "moneda": f.moneda, "total_mxn": _f(f.total_mxn),
            "metodo_pago": f.metodo_pago, "version": f.version,
            "descuento": _f(f.descuento), "tipo_cambio": float(f.tipo_cambio) if f.moneda not in ("MXN", "XXX") else 1.0,
            "forma_pago": f.forma_pago,
            "forma_pago_nombre": nombre_catalogo(FORMAS_PAGO, f.forma_pago),
            "metodo_pago_nombre": nombre_catalogo(METODOS_PAGO, f.metodo_pago),
            "uso_cfdi": nombre_catalogo(USOS_CFDI, f.uso_cfdi),
            "emisor_regimen": nombre_catalogo(REGIMENES, f.emisor_regimen),
            "receptor_regimen": nombre_catalogo(REGIMENES, f.receptor_regimen),
            "lugar_expedicion": f.lugar_expedicion,
            "condiciones_pago": f.condiciones_pago,
            "fecha_hora": f.fecha.isoformat(timespec="minutes") if f.fecha else "",
            "fecha_timbrado": f.fecha_timbrado.isoformat(timespec="minutes") if f.fecha_timbrado else "",
            "conceptos": _conceptos(f),
            "validacion": nivel_por_archivo.get(f.archivo, "ok"),
            "conciliacion": r.estado if r else ("sin estado de cuenta" if not movimientos else "no aplica"),
            "conciliacion_detalle": ({"motivo": r.motivo, "fecha_banco": r.movimiento.fecha.isoformat(),
                                      "descripcion_banco": r.movimiento.descripcion, "monto_banco": _f(r.movimiento.monto)}
                                     if r and r.movimiento else ({"motivo": r.motivo} if r else None)),
        })
        fila = filas_facturas[-1]
        fila["categorias"] = sorted({c["categoria"] for c in fila["conceptos"]})
        fila["categorias_texto"] = ", ".join(fila["categorias"])
        fila["num_conceptos"] = len(fila["conceptos"])

    hallazgos = sorted(hallazgos, key=lambda h: (h.nivel != "error", h.archivo))
    filas_hallazgos = [{"archivo": h.archivo, "uuid": h.uuid, "nivel": h.nivel, "codigo": h.codigo, "mensaje": h.mensaje}
                       for h in hallazgos]

    filas_conc = []
    for r in conciliacion:
        f, m = r.factura, r.movimiento
        filas_conc.append({
            "estado": r.estado, "confianza": r.confianza, "motivo": r.motivo, "diferencia": _f(r.diferencia),
            "factura": f.archivo if f else "", "folio": f.folio_completo if f else "",
            "contraparte": (f.emisor_nombre if f.receptor_rfc == rfc else f.receptor_nombre) if f else "",
            "fecha_factura": f.fecha.date().isoformat() if f and f.fecha else "",
            "total_factura": _f(f.total_mxn) if f else None,
            "fecha_banco": m.fecha.isoformat() if m else "", "descripcion_banco": m.descripcion if m else "",
            "monto_banco": _f(m.monto) if m else None, "tipo_banco": m.tipo if m else "",
        })

    # --- Agregados para gráficas (solo facturas únicas y de la empresa) ---
    vistos, unicas = set(), []
    for f in facturas:
        if (f.uuid or f.archivo) not in vistos:
            vistos.add(f.uuid or f.archivo)
            unicas.append(f)
    por_mes = defaultdict(lambda: {"gastos": Decimal(0), "ventas": Decimal(0), "iva_acreditable": Decimal(0), "iva_trasladado": Decimal(0)})
    por_proveedor = defaultdict(lambda: {"total": Decimal(0), "n": 0, "rfc": ""})
    por_cliente = defaultdict(lambda: {"total": Decimal(0), "n": 0, "rfc": ""})
    por_categoria = defaultdict(lambda: {"gastos": Decimal(0), "ventas": Decimal(0), "conceptos": 0, "facturas": set()})
    for f in unicas:
        d = direccion(f, rfc)
        if d and f.tipo == "I":
            tc = _tc(f)
            for c in f.conceptos:
                cat = por_categoria[categoria(c.clave_prod_serv)]
                cat["gastos" if d == "gasto" else "ventas"] += (c.importe - c.descuento) * tc
                cat["conceptos"] += 1
                cat["facturas"].add(f.uuid or f.archivo)
    for f in unicas:
        d = direccion(f, rfc)
        if not d or not f.fecha or f.tipo != "I":
            continue
        clave = f"{f.fecha.year}-{f.fecha.month:02d}"
        tc = f.tipo_cambio if f.moneda not in ("MXN", "XXX") else Decimal(1)
        if d == "gasto":
            por_mes[clave]["gastos"] += f.total_mxn
            por_mes[clave]["iva_acreditable"] += f.iva_trasladado * tc
            p = por_proveedor[f.emisor_nombre or f.emisor_rfc]
            p["total"] += f.total_mxn
            p["n"] += 1
            p["rfc"] = f.emisor_rfc
        else:
            por_mes[clave]["ventas"] += f.total_mxn
            por_mes[clave]["iva_trasladado"] += f.iva_trasladado * tc
            c = por_cliente[f.receptor_nombre or f.receptor_rfc]
            c["total"] += f.total_mxn
            c["n"] += 1
            c["rfc"] = f.receptor_rfc

    meses = [{"mes": k, "etiqueta": f"{MESES[int(k[5:]) - 1]} {k[:4]}", **{x: _f(v) for x, v in vals.items()}}
             for k, vals in sorted(por_mes.items())]
    proveedores = sorted(({"nombre": k, "rfc": v["rfc"], "total": _f(v["total"]), "facturas": v["n"]}
                          for k, v in por_proveedor.items()), key=lambda x: -x["total"])
    clientes = sorted(({"nombre": k, "rfc": v["rfc"], "total": _f(v["total"]), "facturas": v["n"]}
                       for k, v in por_cliente.items()), key=lambda x: -x["total"])

    categorias = sorted(({"categoria": k, "gastos": _f(v["gastos"]), "ventas": _f(v["ventas"]),
                          "conceptos": v["conceptos"], "facturas": len(v["facturas"])}
                         for k, v in por_categoria.items()), key=lambda x: (x["categoria"] == SIN_CLASIFICAR, -x["gastos"], -x["ventas"]))

    estados = defaultdict(int)
    for r in conciliacion:
        estados[r.estado] += 1
    pendiente_pago = sum((r.factura.total_mxn for r in conciliacion if r.estado == SIN_PAGO and direccion(r.factura, rfc) == "gasto"), Decimal(0))
    pendiente_cobro = sum((r.factura.total_mxn for r in conciliacion if r.estado == SIN_PAGO and direccion(r.factura, rfc) == "venta"), Decimal(0))
    sin_factura_monto = sum((r.movimiento.monto for r in conciliacion if r.estado == SIN_FACTURA), Decimal(0))

    con_error = sum(1 for v in nivel_por_archivo.values() if v == "error")
    con_adv = sum(1 for v in nivel_por_archivo.values() if v == "advertencia")
    fechas = [f.fecha for f in facturas if f.fecha]

    resumen = {
        "rfc_empresa": rfc,
        "rfc_detectado": not (rfc_empresa or "").strip(),
        "nombre_empresa": nombre_empresa,
        "periodo": {"desde": min(fechas).date().isoformat(), "hasta": max(fechas).date().isoformat()} if fechas else None,
        "facturas": len(facturas),
        "conceptos": sum(len(f.conceptos) for f in facturas),
        "recibidas": sum(1 for f in unicas if direccion(f, rfc) == "gasto"),
        "emitidas": sum(1 for f in unicas if direccion(f, rfc) == "venta"),
        "con_error": con_error,
        "con_advertencia": con_adv,
        "correctas": len(facturas) - con_error - con_adv,
        "total_gastos": _f(sum((m["gastos"] for m in por_mes.values()), Decimal(0))),
        "total_ventas": _f(sum((m["ventas"] for m in por_mes.values()), Decimal(0))),
        "iva_acreditable": _f(sum((m["iva_acreditable"] for m in por_mes.values()), Decimal(0))),
        "iva_trasladado": _f(sum((m["iva_trasladado"] for m in por_mes.values()), Decimal(0))),
        "movimientos": len(movimientos),
        "conciliacion": {k: estados.get(k, 0) for k in (CONCILIADA, PROBABLE, DIFERENCIA, SIN_PAGO, SIN_FACTURA)},
        "pendiente_pago": _f(pendiente_pago),
        "pendiente_cobro": _f(pendiente_cobro),
        "movimientos_sin_factura_monto": _f(sin_factura_monto),
        "errores_lectura": errores_lectura,
    }
    return {
        "resumen": resumen,
        "facturas": filas_facturas,
        "hallazgos": filas_hallazgos,
        "conciliacion": filas_conc,
        "por_mes": meses,
        "por_proveedor": proveedores,
        "por_cliente": clientes,
        "por_categoria": categorias,
    }
