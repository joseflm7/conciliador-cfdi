"""Lectura de estados de cuenta bancarios en CSV o Excel.

Detecta solas las columnas de fecha, descripción y montos, aunque cada banco las nombre distinto.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import pandas as pd


@dataclass
class Movimiento:
    id: int
    fecha: date
    descripcion: str
    cargo: Decimal  # salida de dinero
    abono: Decimal  # entrada de dinero
    referencia: str = ""

    @property
    def monto(self) -> Decimal:
        return self.abono if self.abono else self.cargo

    @property
    def tipo(self) -> str:
        return "abono" if self.abono else "cargo"


class ErrorBanco(Exception):
    pass


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


SINONIMOS = {
    "fecha": ["fecha operacion", "fecha", "fecha movimiento", "dia", "fecha valor"],
    "descripcion": ["descripcion", "concepto", "detalle", "movimiento", "leyenda"],
    "referencia": ["referencia", "folio", "rastreo", "clave de rastreo", "numero de referencia"],
    "cargo": ["cargo", "cargos", "retiro", "retiros", "debito", "debe", "salida"],
    "abono": ["abono", "abonos", "deposito", "depositos", "credito", "haber", "entrada"],
    "monto": ["monto", "importe", "cantidad"],
}


def _detecta_columnas(columnas: list[str]) -> dict[str, str]:
    norm = {c: _norm(c) for c in columnas}
    encontradas: dict[str, str] = {}
    for campo, opciones in SINONIMOS.items():
        for op in opciones:  # primero coincidencia exacta, luego que empiece igual
            exacta = [c for c, n in norm.items() if n == op and c not in encontradas.values()]
            if exacta:
                encontradas[campo] = exacta[0]
                break
        if campo not in encontradas:
            for op in opciones:
                parcial = [c for c, n in norm.items() if n.startswith(op) and c not in encontradas.values()]
                if parcial:
                    encontradas[campo] = parcial[0]
                    break
    return encontradas


def _dinero(v) -> Decimal:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return Decimal("0")
    s = str(v).strip().replace("$", "").replace(",", "").replace(" ", "")
    negativo = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if s in ("", "-", "nan", "None"):
        return Decimal("0")
    try:
        d = Decimal(s)
    except InvalidOperation:
        return Decimal("0")
    return -d if negativo else d


def _fecha(v) -> date | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()[:10]
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _a_tabla(nombre: str, contenido: bytes) -> pd.DataFrame:
    n = nombre.lower()
    if n.endswith((".xlsx", ".xls")):
        crudo = pd.read_excel(io.BytesIO(contenido), header=None, dtype=object)
    elif n.endswith((".csv", ".txt")):
        texto = None
        for enc in ("utf-8-sig", "latin-1"):
            try:
                texto = contenido.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        sep = ";" if texto.count(";") > texto.count(",") else ","
        # csv del estándar tolera renglones de distinto largo (encabezados del banco arriba de la tabla)
        filas = [f for f in csv.reader(io.StringIO(texto), delimiter=sep) if any(c.strip() for c in f)]
        ancho = max(len(f) for f in filas) if filas else 0
        crudo = pd.DataFrame([f + [None] * (ancho - len(f)) for f in filas], dtype=object)
    else:
        raise ErrorBanco("El estado de cuenta debe ser CSV o Excel (.csv, .xlsx).")

    # Muchos bancos ponen encabezados del banco arriba: busca la fila que parece encabezado
    for i in range(min(len(crudo), 25)):
        fila = [str(x) for x in crudo.iloc[i].tolist() if str(x) not in ("nan", "None")]
        cols = _detecta_columnas(fila)
        if "fecha" in cols and ("cargo" in cols or "abono" in cols or "monto" in cols):
            tabla = crudo.iloc[i + 1:].copy()
            tabla.columns = [str(x) for x in crudo.iloc[i].tolist()]
            return tabla
    raise ErrorBanco("No encontré las columnas del estado de cuenta. Necesito al menos «Fecha» y «Cargo/Abono» o «Monto».")


def leer_estado_cuenta(nombre: str, contenido: bytes) -> list[Movimiento]:
    tabla = _a_tabla(nombre, contenido)
    cols = _detecta_columnas(list(tabla.columns))
    movs: list[Movimiento] = []
    for _, fila in tabla.iterrows():
        f = _fecha(fila.get(cols["fecha"]))
        if f is None:
            continue
        if "cargo" in cols or "abono" in cols:
            cargo = abs(_dinero(fila.get(cols.get("cargo")))) if "cargo" in cols else Decimal("0")
            abono = abs(_dinero(fila.get(cols.get("abono")))) if "abono" in cols else Decimal("0")
        else:
            m = _dinero(fila.get(cols["monto"]))
            cargo, abono = (abs(m), Decimal("0")) if m < 0 else (Decimal("0"), m)
        if not cargo and not abono:
            continue
        desc = str(fila.get(cols.get("descripcion"), "") or "")
        ref = str(fila.get(cols.get("referencia"), "") or "") if "referencia" in cols else ""
        movs.append(Movimiento(
            id=len(movs) + 1, fecha=f,
            descripcion="" if desc == "nan" else desc.strip(),
            cargo=cargo, abono=abono,
            referencia="" if ref == "nan" else ref.strip(),
        ))
    if not movs:
        raise ErrorBanco("El estado de cuenta no tiene movimientos con fecha y monto.")
    return movs
