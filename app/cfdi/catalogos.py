"""Nombres legibles de los catálogos del SAT que más se usan en las facturas.

La clave de producto o servicio (ClaveProdServ) sigue el estándar UNSPSC: sus dos primeros
dígitos son el "segmento" y bastan para saber en qué se gastó, de forma aproximada.
"""
from __future__ import annotations

SEGMENTOS = {
    "10": "Animales, plantas y flores",
    "11": "Minerales, textiles y materias primas",
    "12": "Químicos y gases",
    "13": "Resinas, hules y plásticos",
    "14": "Papel y cartón",
    "15": "Combustibles y lubricantes",
    "20": "Maquinaria de minería y perforación",
    "21": "Maquinaria agrícola",
    "22": "Maquinaria de construcción",
    "23": "Maquinaria industrial",
    "24": "Montacargas, almacén y empaque",
    "25": "Vehículos y refacciones",
    "26": "Equipo eléctrico y cables",
    "27": "Herramientas",
    "30": "Materiales de construcción",
    "31": "Componentes de manufactura",
    "32": "Componentes electrónicos",
    "39": "Iluminación y material eléctrico",
    "40": "Climatización, plomería y fluidos",
    "41": "Equipo de laboratorio y medición",
    "42": "Equipo y suministros médicos",
    "43": "Tecnología y telecomunicaciones",
    "44": "Equipo y artículos de oficina",
    "45": "Impresión, fotografía y audiovisual",
    "46": "Seguridad y protección",
    "47": "Artículos de limpieza",
    "48": "Equipo para restaurantes y comercios",
    "49": "Deporte y recreación",
    "50": "Alimentos y bebidas",
    "51": "Medicamentos",
    "52": "Electrodomésticos y artículos para el hogar",
    "53": "Ropa, calzado y cuidado personal",
    "54": "Joyería y relojes",
    "55": "Publicaciones y medios",
    "56": "Muebles y mobiliario",
    "60": "Material didáctico y artístico",
    "70": "Servicios agrícolas y ambientales",
    "71": "Servicios de minería y petróleo",
    "72": "Construcción y mantenimiento",
    "73": "Servicios industriales y de producción",
    "76": "Servicios de limpieza y desechos",
    "77": "Servicios ambientales",
    "78": "Transporte, fletes y almacenaje",
    "80": "Servicios administrativos y de gestión",
    "81": "Ingeniería, software y servicios técnicos",
    "82": "Publicidad, diseño y comunicación",
    "83": "Luz, agua, gas y telecomunicaciones",
    "84": "Servicios financieros y seguros",
    "85": "Servicios de salud",
    "86": "Educación y capacitación",
    "90": "Viajes, alimentos y hospedaje",
    "91": "Servicios personales y domésticos",
    "92": "Seguridad y orden público",
    "93": "Servicios cívicos y gubernamentales",
    "94": "Organizaciones y asociaciones",
    "95": "Terrenos, edificios y arrendamiento",
}

# Algunas familias (4 dígitos) dicen más que su segmento
FAMILIAS = {
    "8013": "Renta de inmuebles",
    "8413": "Seguros",
    "9010": "Restaurantes y alimentos",
    "9011": "Hospedaje",
    "7810": "Transporte, fletes y almacenaje",
}

SIN_CLASIFICAR = "Sin clasificar"


def categoria(clave_prod_serv: str) -> str:
    """Devuelve la categoría aproximada de una clave del SAT (p. ej. 15101505 → Combustibles)."""
    clave = (clave_prod_serv or "").strip()
    if not clave or clave == "01010101":  # "No existe en el catálogo"
        return SIN_CLASIFICAR
    return FAMILIAS.get(clave[:4]) or SEGMENTOS.get(clave[:2], SIN_CLASIFICAR)


FORMAS_PAGO = {
    "01": "Efectivo", "02": "Cheque nominativo", "03": "Transferencia electrónica", "04": "Tarjeta de crédito",
    "05": "Monedero electrónico", "06": "Dinero electrónico", "08": "Vales de despensa", "12": "Dación en pago",
    "13": "Pago por subrogación", "14": "Pago por consignación", "15": "Condonación", "17": "Compensación",
    "23": "Novación", "24": "Confusión", "25": "Remisión de deuda", "26": "Prescripción o caducidad",
    "27": "A satisfacción del acreedor", "28": "Tarjeta de débito", "29": "Tarjeta de servicios",
    "30": "Aplicación de anticipos", "31": "Intermediario de pagos", "99": "Por definir",
}

METODOS_PAGO = {"PUE": "Pago en una sola exhibición", "PPD": "Pago en parcialidades o diferido"}

USOS_CFDI = {
    "G01": "Adquisición de mercancías", "G02": "Devoluciones, descuentos o bonificaciones", "G03": "Gastos en general",
    "I01": "Construcciones", "I02": "Mobiliario y equipo de oficina", "I03": "Equipo de transporte",
    "I04": "Equipo de cómputo", "I05": "Dados, troqueles, moldes y herramental", "I06": "Comunicaciones telefónicas",
    "I07": "Comunicaciones satelitales", "I08": "Otra maquinaria y equipo",
    "D01": "Honorarios médicos y dentales", "D02": "Gastos médicos por incapacidad", "D03": "Gastos funerales",
    "D04": "Donativos", "D05": "Intereses de créditos hipotecarios", "D06": "Aportaciones al SAR",
    "D07": "Primas de seguros de gastos médicos", "D08": "Transportación escolar", "D09": "Depósitos para el ahorro",
    "D10": "Servicios educativos (colegiaturas)", "S01": "Sin efectos fiscales", "CP01": "Pagos", "CN01": "Nómina",
}

REGIMENES = {
    "601": "General de Ley Personas Morales", "603": "Personas Morales con Fines no Lucrativos",
    "605": "Sueldos y Salarios", "606": "Arrendamiento", "607": "Enajenación o Adquisición de Bienes",
    "608": "Demás ingresos", "610": "Residentes en el Extranjero", "611": "Ingresos por Dividendos",
    "612": "Personas Físicas con Actividades Empresariales y Profesionales", "614": "Ingresos por intereses",
    "615": "Obtención de premios", "616": "Sin obligaciones fiscales", "620": "Sociedades Cooperativas de Producción",
    "621": "Incorporación Fiscal", "622": "Actividades Agrícolas, Ganaderas, Silvícolas y Pesqueras",
    "623": "Opcional para Grupos de Sociedades", "624": "Coordinados",
    "625": "Actividades Empresariales a través de Plataformas Tecnológicas", "626": "Régimen Simplificado de Confianza",
}


def nombre(catalogo: dict, clave: str) -> str:
    """'03' → '03 · Transferencia electrónica'. Si la clave no está en el catálogo, la deja tal cual."""
    if not clave:
        return ""
    return f"{clave} · {catalogo[clave]}" if clave in catalogo else clave
