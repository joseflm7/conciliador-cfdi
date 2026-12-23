"""Guarda los análisis en SQLite para poder consultarlos y descargar el Excel después.

Por privacidad, los análisis se borran solos después de HORAS_RETENCION y solo se pueden abrir con su id
(no hay un listado público).
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

RUTA = os.environ.get("CONCILIADOR_DB", os.path.join(os.path.dirname(__file__), "..", "datos.sqlite3"))
HORAS_RETENCION = int(os.environ.get("HORAS_RETENCION", "24"))

ESQUEMA = """
CREATE TABLE IF NOT EXISTS analisis (
    id           TEXT PRIMARY KEY,
    creado       TEXT NOT NULL,
    rfc_empresa  TEXT,
    facturas     INTEGER,
    con_error    INTEGER,
    conciliadas  INTEGER,
    resultado    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analisis_creado ON analisis(creado);
CREATE TABLE IF NOT EXISTS archivos (
    id         TEXT PRIMARY KEY,
    contenido  BLOB NOT NULL
);
"""


@contextmanager
def conexion():
    con = sqlite3.connect(RUTA)
    try:
        con.executescript(ESQUEMA)
        yield con
        con.commit()
    finally:
        con.close()


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def guardar(resultado: dict) -> str:
    id_ = uuid.uuid4().hex
    r = resultado["resumen"]
    with conexion() as con:
        con.execute(
            "INSERT INTO analisis (id, creado, rfc_empresa, facturas, con_error, conciliadas, resultado) VALUES (?,?,?,?,?,?,?)",
            (id_, _ahora().isoformat(), r["rfc_empresa"], r["facturas"], r["con_error"],
             r["conciliacion"]["conciliada"], json.dumps(resultado, ensure_ascii=False)),
        )
    return id_


def guardar_archivos(id_: str, contenido: bytes) -> None:
    """Guarda los XML y PDF originales (en un ZIP) para poder entregarlos ordenados después."""
    with conexion() as con:
        con.execute("INSERT OR REPLACE INTO archivos (id, contenido) VALUES (?, ?)", (id_, contenido))


def obtener_archivos(id_: str) -> bytes | None:
    with conexion() as con:
        fila = con.execute("SELECT contenido FROM archivos WHERE id = ?", (id_,)).fetchone()
    return fila[0] if fila else None


def recientes(n: int = 15) -> list[dict]:
    """Últimos análisis (solo se usa en la versión de escritorio, donde los datos son del propio usuario)."""
    with conexion() as con:
        filas = con.execute("SELECT id, creado, rfc_empresa, facturas, con_error, json_extract(resultado, '$.resumen.nombre_empresa') "
                            "FROM analisis ORDER BY creado DESC LIMIT ?", (n,)).fetchall()
    return [{"id": f[0], "creado": f[1], "rfc_empresa": f[2], "facturas": f[3], "con_error": f[4], "nombre_empresa": f[5] or ""}
            for f in filas]


def borrar(id_: str) -> bool:
    with conexion() as con:
        con.execute("DELETE FROM archivos WHERE id = ?", (id_,))
        return con.execute("DELETE FROM analisis WHERE id = ?", (id_,)).rowcount > 0


def obtener(id_: str) -> dict | None:
    with conexion() as con:
        fila = con.execute("SELECT resultado, creado FROM analisis WHERE id = ?", (id_,)).fetchone()
    if not fila:
        return None
    resultado = json.loads(fila[0])
    resultado["id"] = id_
    resultado["creado"] = fila[1]
    return resultado


def limpiar_viejos() -> int:
    limite = (_ahora() - timedelta(hours=HORAS_RETENCION)).isoformat()
    with conexion() as con:
        cur = con.execute("DELETE FROM analisis WHERE creado < ?", (limite,))
        con.execute("DELETE FROM archivos WHERE id NOT IN (SELECT id FROM analisis)")
        return cur.rowcount
