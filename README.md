# Conciliador CFDI

Sistema web que **valida facturas electrónicas mexicanas (CFDI 3.3 y 4.0)** y las **concilia contra el estado de cuenta bancario**. Encuentra en segundos lo que a un área contable le toma horas revisar a mano.

**Demo:** https://conciliador-cfdi.onrender.com · *(el plan gratuito tarda ~1 minuto en despertar la primera vez)*

![Panel de resultados](docs/captura.png)

## El problema

Las empresas reciben y emiten cientos de facturas al mes y cada cierre alguien tiene que revisar una por una:
que estén bien calculadas, que no estén repetidas, que sean de la empresa, y cuáles ya se pagaron o cobraron en el banco.
Hacerlo en Excel es lento y propenso a errores que después se convierten en problemas con el SAT o en pagos duplicados.

## Qué hace

**1. Lee y valida las facturas XML** (sueltas o en un ZIP)
- Revisa que el total cuadre: subtotal − descuento + impuestos − retenciones.
- Que la suma de los conceptos coincida con el subtotal y que el IVA declarado coincida con el detalle.
- Detecta facturas **duplicadas** (mismo UUID), **sin timbre fiscal**, **a nombre de otra empresa**, RFC con formato inválido, CFDI 3.3 ya no vigente, fechas futuras, tasas de IVA atípicas y facturas PPD que requieren complemento de pago.

**2. Concilia contra el estado de cuenta** (CSV o Excel de cualquier banco)
- Detecta solo las columnas aunque cada banco las nombre distinto y aunque traiga encabezados arriba de la tabla.
- Empareja gastos con cargos y ventas con abonos por **monto, fecha y evidencia en la descripción** (RFC, nombre, folio o UUID), asignando primero los pares más seguros y sin usar un movimiento dos veces.
- Clasifica cada factura y movimiento: *conciliada*, *probable*, *monto diferente* (anticipos o pagos parciales), *sin movimiento* y *sin factura*, con una sugerencia de qué hacer (por ejemplo, “comisión bancaria” o “pedir la factura al proveedor”).

**3. Organiza el detalle de cada factura**
- Extrae cada concepto (descripción, clave del SAT, cantidad, unidad, precio, importe e IVA), los datos de emisor y receptor con su régimen fiscal, y la forma, el método y el uso del CFDI con su nombre legible.
- Clasifica cada concepto por su **clave de producto o servicio del SAT** (combustibles, renta, software, fletes…) para saber **en qué se gasta**.

**4. Reporte en Excel** con resumen, facturas, **todos los conceptos**, errores, conciliación, totales por mes, por proveedor, por cliente y **por categoría** (con gráficas), e IVA acreditable vs. trasladado.

**5. Panel web**
- Indicadores y gráficas: gastos y ventas por mes, principales proveedores y gasto por categoría. Al dar clic en una barra se filtran sus facturas o conceptos.
- **Buscador que revisa todo el contenido** de cada factura: proveedor, RFC, folio, UUID, productos, claves del SAT y montos. Acepta varias palabras (por ejemplo, `diésel septiembre`) y no distingue acentos.
- **Filtros** por recibidas o emitidas, categoría, rango de fechas y rango de montos, con el total de lo filtrado y descarga en CSV.
- **Ficha de cada factura** con todos sus datos, conceptos, errores y su movimiento en el banco; se recorre con las flechas del teclado.
- Cada análisis tiene su enlace para volver a abrirlo.

## Tecnologías

Python 3.13 · FastAPI · pandas · lxml · openpyxl · SQLite · JavaScript · Chart.js · pytest · GitHub Actions · Render

## Arquitectura

```
app/
├── cfdi/            lector.py (XML → objetos) · validador.py (reglas) · catalogos.py (catálogos del SAT)
├── banco/           lector.py (CSV/Excel de cualquier banco → movimientos)
├── conciliacion/    motor.py (emparejamiento facturas ↔ banco)
├── reportes/        excel.py
├── analisis.py      orquesta todo y arma el resultado
├── db.py            historial en SQLite (se borra a las 24 h)
├── main.py          API REST (FastAPI) · documentación en /docs
└── web/             panel (HTML, CSS, JS)
tests/               26 pruebas automatizadas (pytest)
scripts/generar_ejemplo.py   genera facturas y estado de cuenta ficticios
```

**Seguridad:** el XML se lee sin resolver entidades externas ni acceder a la red (protección contra ataques XXE), hay límites de tamaño por análisis y los resultados se borran solos a las 24 horas.

## API

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/api/analizar` | Recibe `facturas` (XML/ZIP), `estado_cuenta` (opcional) y `rfc_empresa` |
| POST | `/api/ejemplo` | Ejecuta el análisis con los datos de ejemplo |
| GET | `/api/analisis/{id}` | Consulta un análisis |
| GET | `/api/analisis/{id}/excel` | Descarga el reporte |
| GET | `/api/ejemplo/descargar` | ZIP con los archivos de ejemplo |

## Ejecutar en local

```bash
pip install -r requirements-dev.txt
uvicorn app.main:app --reload      # http://localhost:8000
pytest -v                          # pruebas
python scripts/generar_ejemplo.py  # regenera los datos de ejemplo
```

## Datos de ejemplo

`datos_ejemplo/` contiene 62 facturas y un estado de cuenta **ficticios** (empresas, RFC y UUID inventados; no son válidos ante el SAT).
Incluyen errores a propósito: una factura duplicada, una con el total mal calculado, una de otra empresa, una CFDI 3.3, una sin timbre, una en dólares, anticipos parciales y movimientos sin factura.

---

Hecho por [José Francisco López Macías](https://github.com/joseflm7) · Ingeniería en Sistemas Computacionales, Tecnológico de Veracruz.
