"""Lectura de facturas electrónicas CFDI (versiones 3.3 y 4.0) desde XML."""
from __future__ import annotations

import io
import zipfile
from datetime import datetime
from decimal import Decimal, InvalidOperation

from lxml import etree

from .modelo import Concepto, Factura

NS_TFD = "http://www.sat.gob.mx/TimbreFiscalDigital"
IMPUESTO_IVA = "002"

# Parser seguro: no resuelve entidades externas ni accede a la red (evita ataques XXE)
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_comments=True)


class ErrorLectura(Exception):
    """El archivo no es un CFDI válido."""


def _dec(valor: str | None, defecto: str = "0") -> Decimal:
    try:
        return Decimal(valor if valor not in (None, "") else defecto)
    except InvalidOperation:
        return Decimal(defecto)


def _fecha(valor: str | None) -> datetime | None:
    if not valor:
        return None
    try:
        return datetime.fromisoformat(valor[:19])
    except ValueError:
        return None


def _local(tag) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _hijo(nodo, nombre):
    if nodo is None:
        return None
    for h in nodo:
        if _local(h.tag) == nombre:
            return h
    return None


def _hijos(nodo, nombre):
    return [h for h in nodo if _local(h.tag) == nombre] if nodo is not None else []


_OTROS_DOCUMENTOS = {
    "Retenciones": "es una constancia de retenciones (CFDI de Retenciones), no una factura",
    "Acuse": "es un acuse del SAT, no una factura",
    "AcuseCancelacion": "es un acuse de cancelación, no una factura",
    "Cancelacion": "es una solicitud de cancelación, no una factura",
    "TimbreFiscalDigital": "solo trae el timbre fiscal, no la factura completa",
}


def _buscar_comprobante(raiz, archivo):
    """Devuelve el nodo Comprobante aunque venga envuelto en otro XML."""
    nombre = _local(raiz.tag)
    if nombre == "Comprobante":
        return raiz
    for nodo in raiz.iter():
        if _local(nodo.tag) == "Comprobante":
            return nodo
    if nombre in _OTROS_DOCUMENTOS:
        raise ErrorLectura(f"{archivo}: {_OTROS_DOCUMENTOS[nombre]}")
    raise ErrorLectura(f"{archivo}: no es un CFDI (el XML empieza con <{nombre}> en lugar de <Comprobante>)")


def leer_xml(contenido: bytes, archivo: str = "") -> Factura:
    """Convierte el contenido de un XML de CFDI en un objeto Factura."""
    try:
        raiz = etree.fromstring(contenido, _PARSER)
    except etree.XMLSyntaxError as e:
        raise ErrorLectura(f"{archivo}: el XML está mal formado ({e.msg})") from e

    raiz = _buscar_comprobante(raiz, archivo)

    a = raiz.attrib
    version = a.get("Version") or a.get("version", "")
    emisor = _hijo(raiz, "Emisor")
    receptor = _hijo(raiz, "Receptor")
    if emisor is None or receptor is None:
        raise ErrorLectura(f"{archivo}: le falta el Emisor o el Receptor")

    conceptos = []
    for c in _hijos(_hijo(raiz, "Conceptos"), "Concepto"):
        imp_c = _hijo(c, "Impuestos")
        iva_c = sum((_dec(t.get("Importe")) for t in _hijos(_hijo(imp_c, "Traslados"), "Traslado")
                     if t.get("Impuesto") == IMPUESTO_IVA and t.get("TipoFactor") != "Exento"), Decimal("0"))
        ret_c = sum((_dec(r.get("Importe")) for r in _hijos(_hijo(imp_c, "Retenciones"), "Retencion")), Decimal("0"))
        conceptos.append(Concepto(
            descripcion=c.get("Descripcion", "").strip(),
            cantidad=_dec(c.get("Cantidad"), "1"),
            valor_unitario=_dec(c.get("ValorUnitario")),
            importe=_dec(c.get("Importe")),
            descuento=_dec(c.get("Descuento")),
            clave_prod_serv=c.get("ClaveProdServ", ""),
            clave_unidad=c.get("ClaveUnidad", ""),
            unidad=c.get("Unidad", ""),
            no_identificacion=c.get("NoIdentificacion", ""),
            iva=iva_c,
            retenciones=ret_c,
        ))

    # Impuestos a nivel comprobante (son los que cuadran contra el total)
    iva = otros = ret = Decimal("0")
    tot_tras = tot_ret = None
    imp = _hijo(raiz, "Impuestos")
    if imp is not None:
        if imp.get("TotalImpuestosTrasladados") is not None:
            tot_tras = _dec(imp.get("TotalImpuestosTrasladados"))
        if imp.get("TotalImpuestosRetenidos") is not None:
            tot_ret = _dec(imp.get("TotalImpuestosRetenidos"))
        for t in _hijos(_hijo(imp, "Traslados"), "Traslado"):
            if t.get("TipoFactor") == "Exento":
                continue
            if t.get("Impuesto") == IMPUESTO_IVA:
                iva += _dec(t.get("Importe"))
            else:
                otros += _dec(t.get("Importe"))
        for r in _hijos(_hijo(imp, "Retenciones"), "Retencion"):
            ret += _dec(r.get("Importe"))

    uuid, fecha_timbrado = "", None
    comp = _hijo(raiz, "Complemento")
    if comp is not None:
        tfd = comp.find(f"{{{NS_TFD}}}TimbreFiscalDigital")
        if tfd is not None:
            uuid = (tfd.get("UUID") or "").upper()
            fecha_timbrado = _fecha(tfd.get("FechaTimbrado"))

    return Factura(
        archivo=archivo,
        version=version,
        uuid=uuid,
        fecha=_fecha(a.get("Fecha")),
        serie=a.get("Serie", ""),
        folio=a.get("Folio", ""),
        tipo=a.get("TipoDeComprobante", ""),
        emisor_rfc=emisor.get("Rfc", "").upper().strip(),
        emisor_nombre=emisor.get("Nombre", "").strip(),
        receptor_rfc=receptor.get("Rfc", "").upper().strip(),
        receptor_nombre=receptor.get("Nombre", "").strip(),
        uso_cfdi=receptor.get("UsoCFDI", ""),
        subtotal=_dec(a.get("SubTotal")),
        descuento=_dec(a.get("Descuento")),
        total=_dec(a.get("Total")),
        moneda=a.get("Moneda", "MXN"),
        tipo_cambio=_dec(a.get("TipoCambio"), "1"),
        metodo_pago=a.get("MetodoPago", ""),
        forma_pago=a.get("FormaPago", ""),
        iva_trasladado=iva,
        otros_traslados=otros,
        retenciones=ret,
        total_traslados_declarado=tot_tras,
        total_retenciones_declarado=tot_ret,
        conceptos=conceptos,
        fecha_timbrado=fecha_timbrado,
        lugar_expedicion=a.get("LugarExpedicion", ""),
        emisor_regimen=emisor.get("RegimenFiscal", ""),
        receptor_regimen=receptor.get("RegimenFiscalReceptor", ""),
        condiciones_pago=a.get("CondicionesDePago", ""),
    )


MAX_ARCHIVOS_ZIP = 5000
MAX_BYTES_XML = 5 * 1024 * 1024


MAX_BYTES_DESCOMPRIMIDO = 400 * 1024 * 1024  # protección contra "bombas zip"


def expandir_archivos(archivos: list[tuple[str, bytes]]) -> tuple[list[tuple[str, bytes]], list[tuple[str, bytes]], list[str]]:
    """Separa lo que se subió en XML y PDF, abriendo los ZIP. Devuelve (xmls, pdfs, errores)."""
    xmls, pdfs, errores = [], [], []
    usados: set[str] = set()

    def unico(nombre: str) -> str:
        """Dos archivos con el mismo nombre (en distintas carpetas del ZIP) no deben pisarse."""
        candidato, n = nombre, 2
        while candidato.lower() in usados:
            base, _, ext = nombre.rpartition(".")
            candidato = f"{base} ({n}).{ext}"
            n += 1
        usados.add(candidato.lower())
        return candidato

    for nombre, contenido in archivos:
        bajo = nombre.lower()
        if bajo.endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(contenido)) as z:
                    dentro = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith((".xml", ".pdf"))
                              and "__MACOSX" not in i.filename]
                    if len(dentro) > MAX_ARCHIVOS_ZIP:
                        errores.append(f"{nombre}: tiene más de {MAX_ARCHIVOS_ZIP} archivos")
                        continue
                    if sum(i.file_size for i in dentro) > MAX_BYTES_DESCOMPRIMIDO:
                        errores.append(f"{nombre}: descomprimido pesa demasiado")
                        continue
                    for info in dentro:
                        corto = unico(info.filename.split("/")[-1])
                        if info.filename.lower().endswith(".pdf"):
                            pdfs.append((corto, z.read(info)))
                        elif info.file_size > MAX_BYTES_XML:
                            errores.append(f"{corto}: es demasiado grande para ser un CFDI")
                        else:
                            xmls.append((corto, z.read(info)))
            except zipfile.BadZipFile:
                errores.append(f"{nombre}: el ZIP está dañado")
        elif bajo.endswith(".xml"):
            xmls.append((unico(nombre), contenido))
        elif bajo.endswith(".pdf"):
            pdfs.append((unico(nombre), contenido))
        else:
            errores.append(f"{nombre}: se ignoró (solo se aceptan .xml, .pdf o .zip)")
    return xmls, pdfs, errores


def leer_archivos(archivos: list[tuple[str, bytes]]) -> tuple[list[Factura], list[str]]:
    """Lee una lista de (nombre, contenido). Acepta XML sueltos o ZIP con XML dentro (los PDF se ignoran aquí).

    Devuelve las facturas leídas y la lista de errores de lectura.
    """
    xmls, _, errores = expandir_archivos(archivos)
    facturas = []
    for nombre, contenido in xmls:
        _agrega(facturas, errores, contenido, nombre)
    return facturas, errores


def _agrega(facturas, errores, contenido, nombre):
    try:
        facturas.append(leer_xml(contenido, nombre))
    except ErrorLectura as e:
        errores.append(str(e))
