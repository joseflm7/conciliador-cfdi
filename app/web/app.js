// Panel web del Conciliador CFDI
const $ = s => document.querySelector(s);
const mxn = new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' });
const mxn0 = new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN', maximumFractionDigits: 0 });
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

let datos = null;
let tab = 'hallazgos';
let filtro = 'todos';
let graficas = [];

// ---------- Carga de archivos ----------
function configuraZona(zonaId, inputId, etiquetaId, multiple) {
  const zona = $(zonaId), input = $(inputId), et = $(etiquetaId);
  const quitar = zona.querySelector('[data-quitar]');
  const actualiza = () => {
    const n = input.files.length;
    et.textContent = n ? (multiple ? `${n} archivo${n > 1 ? 's' : ''} seleccionado${n > 1 ? 's' : ''}` : input.files[0].name) : '';
    zona.classList.toggle('lista', n > 0);
    quitar.hidden = n === 0;
    $('#btn-analizar').disabled = $('#facturas').files.length === 0;
  };
  quitar.addEventListener('click', e => {
    e.stopPropagation();
    input.value = '';
    actualiza();
    $('#error').hidden = true;
  });
  zona.addEventListener('click', () => input.click());
  zona.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } });
  input.addEventListener('change', actualiza);
  ['dragenter', 'dragover'].forEach(ev => zona.addEventListener(ev, e => { e.preventDefault(); zona.classList.add('encima'); }));
  ['dragleave', 'drop'].forEach(ev => zona.addEventListener(ev, e => { e.preventDefault(); zona.classList.remove('encima'); }));
  zona.addEventListener('drop', e => {
    const dt = new DataTransfer();
    [...e.dataTransfer.files].slice(0, multiple ? undefined : 1).forEach(f => dt.items.add(f));
    input.files = dt.files;
    actualiza();
  });
}
configuraZona('#zona-xml', '#facturas', '#n-xml', true);
configuraZona('#zona-banco', '#estado_cuenta', '#n-banco', false);

function muestraError(msg) {
  const e = $('#error');
  e.textContent = msg;
  e.hidden = !msg;
}

async function pide(url, opciones) {
  $('#cargando').hidden = false;
  muestraError('');
  try {
    const r = await fetch(url, opciones);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.detail || `Error ${r.status}`);
    return j;
  } finally {
    $('#cargando').hidden = true;
  }
}

$('#formulario').addEventListener('submit', async e => {
  e.preventDefault();
  const fd = new FormData();
  [...$('#facturas').files].forEach(f => fd.append('facturas', f));
  if ($('#estado_cuenta').files[0]) fd.append('estado_cuenta', $('#estado_cuenta').files[0]);
  fd.append('rfc_empresa', $('#rfc').value.trim());
  try { muestra(await pide('/api/analizar', { method: 'POST', body: fd })); }
  catch (err) { muestraError(err.message); }
});

$('#btn-ejemplo').addEventListener('click', async () => {
  try { muestra(await pide('/api/ejemplo', { method: 'POST' })); }
  catch (err) { muestraError(err.message); }
});

$('#btn-copiar').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(location.href);
    $('#btn-copiar').textContent = 'Enlace copiado';
    setTimeout(() => ($('#btn-copiar').textContent = 'Copiar enlace'), 1800);
  } catch { /* el navegador no permite copiar */ }
});

// ---------- Resultados ----------
function muestra(r) {
  datos = r;
  history.replaceState(null, '', `?id=${r.id}`);
  $('#resultados').hidden = false;
  $('#btn-excel').href = `/api/analisis/${r.id}/excel`;
  const s = r.resumen;
  const per = s.periodo ? ` · facturas del ${fecha(s.periodo.desde)} al ${fecha(s.periodo.hasta)}` : '';
  $('#sub-empresa').textContent = `${s.nombre_empresa || 'Empresa'} · RFC ${s.rfc_empresa}${per}`;
  const aviso = $('#aviso-rfc');
  aviso.hidden = !s.rfc_detectado;
  if (s.rfc_detectado) {
    aviso.textContent = `Tomamos ${s.rfc_empresa} como tu empresa porque es el RFC que más se repite. Si tu RFC es otro, escríbelo arriba y vuelve a analizar.`;
  }
  seleccion.clear();
  preparaIndices(r);
  llenaCategorias(r);
  limpiaFiltros(false);
  kpis(s);
  dibujaGraficas(r);
  $('#c-hallazgos').textContent = r.hallazgos.length;
  $('#c-conciliacion').textContent = r.conciliacion.length;
  $('#c-facturas').textContent = r.facturas.length;
  $('#c-conceptos').textContent = conceptosPlanos.length;
  document.querySelector('[data-tab="conciliacion"]').hidden = r.conciliacion.length === 0;
  preparaOrganizador(r);
  cargaRecientes();
  cambiaTab(r.hallazgos.length ? 'hallazgos' : 'facturas');
  $('#resultados').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function fecha(iso) {
  if (!iso) return '';
  const [a, m, d] = iso.split('-');
  return `${d}/${m}/${a}`;
}

function kpis(s) {
  const c = s.conciliacion;
  const conBanco = s.movimientos > 0;
  const totalConc = c.conciliada + c.probable + c['monto diferente'] + c['sin movimiento'];
  const pct = totalConc ? Math.round((c.conciliada + c.probable) / totalConc * 100) : 0;
  const ivaCargo = s.iva_trasladado - s.iva_acreditable;
  const k = [
    { et: 'Facturas analizadas', val: s.facturas, det: `${s.recibidas} recibidas · ${s.emitidas} emitidas` },
    { et: 'Con errores', val: s.con_error, det: `${s.con_advertencia} con advertencias`, alerta: s.con_error > 0 },
    conBanco
      ? { et: 'Conciliadas con el banco', val: `${pct} %`, det: `${c.conciliada + c.probable} de ${totalConc} facturas` }
      : { et: 'Conciliación', val: '—', det: 'Sube tu estado de cuenta' },
    conBanco
      ? { et: 'Pagos pendientes', val: mxn0.format(s.pendiente_pago), det: 'Facturas de proveedores sin pago' }
      : { et: 'Total de gastos', val: mxn0.format(s.total_gastos), det: 'Facturas recibidas' },
    conBanco
      ? { et: 'Cobros pendientes', val: mxn0.format(s.pendiente_cobro), det: 'Ventas sin depósito' }
      : { et: 'Total de ventas', val: mxn0.format(s.total_ventas), det: 'Facturas emitidas' },
    { et: 'IVA a cargo estimado', val: mxn0.format(ivaCargo), det: `Trasladado ${mxn0.format(s.iva_trasladado)} − acreditable ${mxn0.format(s.iva_acreditable)}` },
  ];
  $('#kpis').innerHTML = k.map(x => `
    <div class="kpi${x.alerta ? ' alerta' : ''}"><span class="et">${esc(x.et)}</span>
    <strong class="val">${esc(x.val)}</strong><span class="det">${esc(x.det)}</span></div>`).join('');
}

function dibujaGraficas(r) {
  graficas.forEach(g => g.destroy());
  graficas = [];
  if (!window.Chart) return;
  const texto = css('--muted'), grid = css('--grid'), s1 = css('--s1'), s2 = css('--s2'), sup = css('--surface'), tx = css('--text');
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.color = texto;
  const tooltip = {
    backgroundColor: tx, titleColor: sup, bodyColor: sup, padding: 10, cornerRadius: 8, displayColors: true, boxPadding: 4,
    callbacks: { label: c => ` ${c.dataset.label}: ${mxn.format(c.parsed.y ?? c.parsed.x)}` }
  };
  $('#leyenda-mes').innerHTML = `<span style="--c:${s1}">Gastos (facturas recibidas)</span><span style="--c:${s2}">Ventas (facturas emitidas)</span>`;
  const sinMes = r.por_mes.length === 0;
  $('#vacio-mes').hidden = !sinMes;
  $('#g-mes').parentElement.hidden = sinMes;
  if (!sinMes) graficas.push(new Chart($('#g-mes'), {
    type: 'bar',
    data: {
      labels: r.por_mes.map(m => m.etiqueta),
      datasets: [
        { label: 'Gastos', data: r.por_mes.map(m => m.gastos), backgroundColor: s1, borderRadius: 4, borderSkipped: 'start', categoryPercentage: .7, barPercentage: .9 },
        { label: 'Ventas', data: r.por_mes.map(m => m.ventas), backgroundColor: s2, borderRadius: 4, borderSkipped: 'start', categoryPercentage: .7, barPercentage: .9 },
      ]
    },
    options: {
      responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
      plugins: { legend: { display: false }, tooltip },
      scales: {
        x: { grid: { display: false }, border: { color: grid } },
        y: { grid: { color: grid }, border: { display: false }, ticks: { callback: v => mxn0.format(v).replace('.00', '') } }
      }
    }
  }));
  const top = r.por_proveedor.slice(0, 7);
  const sinProv = top.length === 0;
  $('#vacio-prov').hidden = !sinProv;
  $('#g-prov').parentElement.hidden = sinProv;
  if (!sinProv) graficas.push(new Chart($('#g-prov'), {
    type: 'bar',
    data: {
      labels: top.map(p => p.nombre.length > 28 ? p.nombre.slice(0, 27) + '…' : p.nombre),
      datasets: [{ label: 'Total', data: top.map(p => p.total), backgroundColor: s1, borderRadius: 4, borderSkipped: 'start', barPercentage: .75 }]
    },
    options: {
      indexAxis: 'y', responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: false }, tooltip: { ...tooltip, displayColors: false, callbacks: { title: i => top[i[0].dataIndex].nombre, label: c => ` ${mxn.format(c.parsed.x)} · ${top[c.dataIndex].facturas} facturas` } } },
      scales: {
        x: { grid: { color: grid }, border: { display: false }, ticks: { callback: v => mxn0.format(v), maxTicksLimit: 5 } },
        y: { grid: { display: false }, border: { color: grid } }
      },
      onClick: (_, el) => { if (el.length) irAFacturas({ q: top[el[0].index].nombre }); },
      onHover: (e, el) => { e.native.target.style.cursor = el.length ? 'pointer' : 'default'; }
    }
  }));

  // Gastos por categoría (clave del SAT de cada partida)
  const cats = (r.por_categoria || []).filter(c => c.gastos > 0).slice(0, 10);
  const sinCat = cats.length === 0;
  $('#vacio-cat').hidden = !sinCat;
  $('#g-cat').parentElement.hidden = sinCat;
  $('#g-cat').parentElement.style.height = `${Math.max(160, cats.length * 34 + 40)}px`;
  if (!sinCat) graficas.push(new Chart($('#g-cat'), {
    type: 'bar',
    data: {
      labels: cats.map(c => c.categoria),
      datasets: [{ label: 'Gasto sin IVA', data: cats.map(c => c.gastos), backgroundColor: s1, borderRadius: 4, borderSkipped: 'start', barPercentage: .7 }]
    },
    options: {
      indexAxis: 'y', responsive: true, maintainAspectRatio: false,
      plugins: { legend: { display: false }, tooltip: { ...tooltip, displayColors: false, callbacks: {
        label: c => ` ${mxn.format(c.parsed.x)} · ${cats[c.dataIndex].conceptos} partidas en ${cats[c.dataIndex].facturas} facturas` } } },
      scales: {
        x: { grid: { color: grid }, border: { display: false }, ticks: { callback: v => mxn0.format(v), maxTicksLimit: 6 } },
        y: { grid: { display: false }, border: { color: grid } }
      },
      onClick: (_, el) => { if (el.length) irAConceptos({ cat: cats[el[0].index].categoria, tipo: 'Recibida' }); },
      onHover: (e, el) => { e.native.target.style.cursor = el.length ? 'pointer' : 'default'; }
    }
  }));
}

// ---------- Tablas ----------
const BADGE = {
  error: ['b-err', 'Error'], advertencia: ['b-warn', 'Advertencia'], ok: ['b-ok', 'Correcta'],
  conciliada: ['b-ok', 'Conciliada'], probable: ['b-info', 'Probable'], 'monto diferente': ['b-warn', 'Monto diferente'],
  'sin movimiento': ['b-err', 'Sin movimiento'], 'sin factura': ['b-warn', 'Sin factura'],
  'sin estado de cuenta': ['b-info', 'Sin banco'], 'no aplica': ['b-info', 'No aplica'],
  Recibida: ['b-neutro', 'Recibida'], Emitida: ['b-neutro', 'Emitida'], Ajena: ['b-warn', 'De otra empresa'],
};
const badge = v => { const [c, t] = BADGE[v] || ['b-info', v]; return `<span class="badge ${c}">${esc(t)}</span>`; };
const din = v => (v === null || v === undefined ? '' : mxn.format(v));
const num = v => new Intl.NumberFormat('es-MX', { maximumFractionDigits: 4 }).format(v);
const norm = t => String(t ?? '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
const contraparte = f => (f.direccion === 'Emitida' ? f.receptor : f.emisor);

// Filtros avanzados (aplican a Facturas y Conceptos)
const F = { tipo: '', cat: '', desde: '', hasta: '', min: '', max: '' };
let indiceFacturas = new Map();   // archivo → factura
let textoFactura = new Map();     // archivo → texto normalizado para buscar
let conceptosPlanos = [];

function preparaIndices(r) {
  indiceFacturas = new Map(r.facturas.map(f => [f.archivo, f]));
  textoFactura = new Map(r.facturas.map(f => [f.archivo, norm([
    f.emisor, f.receptor, f.emisor_rfc, f.receptor_rfc, f.folio, f.uuid, f.archivo, f.fecha, fecha(f.fecha),
    f.direccion, f.tipo, f.moneda, f.metodo_pago_nombre, f.forma_pago_nombre, f.uso_cfdi, f.lugar_expedicion,
    f.condiciones_pago, f.total, f.total.toFixed(2), f.total_mxn.toFixed(2), f.validacion, f.conciliacion,
    ...f.conceptos.flatMap(c => [c.descripcion, c.clave, c.categoria, c.unidad, c.no_identificacion, c.importe.toFixed(2)]),
  ].join(' '))]));
  conceptosPlanos = r.facturas.flatMap(f => f.conceptos.map(c => ({ ...c, factura: f })));
}

// Varias palabras = todas deben aparecer (en cualquier campo)
const palabras = () => norm($('#buscar').value).split(/\s+/).filter(Boolean);
const coincide = (texto, ps) => ps.every(p => texto.includes(p));

function pasaFiltros(f, importe) {
  if (F.tipo && f.direccion !== F.tipo) return false;
  if (F.desde && f.fecha < F.desde) return false;
  if (F.hasta && f.fecha > F.hasta) return false;
  if (F.min !== '' && importe < Number(F.min)) return false;
  if (F.max !== '' && importe > Number(F.max)) return false;
  return true;
}

// Descripción de la partida que coincide con la búsqueda (para mostrarla en la tabla de facturas)
function partidaQueCoincide(f, ps) {
  if (!ps.length) return null;
  return f.conceptos.find(c => coincide(norm(`${c.descripcion} ${c.clave} ${c.categoria} ${c.no_identificacion}`), ps)) || null;
}

const VISTAS = {
  hallazgos: {
    filas: () => datos.hallazgos,
    campo: 'nivel',
    chips: ['todos', 'error', 'advertencia'],
    texto: h => norm(`${h.archivo} ${h.mensaje} ${h.codigo} ${h.uuid} ${contraparte(indiceFacturas.get(h.archivo) || {})}`),
    abre: h => h.archivo,
    cols: [['Nivel', h => badge(h.nivel)], ['Qué pasa', h => esc(h.mensaje)],
      ['Factura', h => { const f = indiceFacturas.get(h.archivo); return f ? `${esc(contraparte(f))}<br><span class="sub">Folio ${esc(f.folio)} · ${fecha(f.fecha)}</span>` : esc(h.archivo); }, 'peq']],
  },
  conciliacion: {
    filas: () => datos.conciliacion,
    campo: 'estado',
    chips: ['todos', 'conciliada', 'probable', 'monto diferente', 'sin movimiento', 'sin factura'],
    texto: c => norm(`${c.contraparte} ${c.folio} ${c.descripcion_banco} ${c.motivo} ${c.factura} ${c.total_factura ?? ''} ${c.monto_banco ?? ''}`),
    abre: c => c.factura,
    cols: [
      ['Estado', c => badge(c.estado)],
      ['Factura', c => c.factura ? `${esc(c.contraparte)}<br><span class="sub">Folio ${esc(c.folio)} · ${fecha(c.fecha_factura)}</span>` : '—'],
      ['Total factura', c => din(c.total_factura), 'num'],
      ['Banco', c => c.descripcion_banco ? `${esc(c.descripcion_banco)}<br><span class="sub">${fecha(c.fecha_banco)} · ${c.tipo_banco}</span>` : '—'],
      ['Monto banco', c => din(c.monto_banco), 'num'],
      ['Detalle', c => esc(c.motivo), 'peq'],
    ],
  },
  facturas: {
    filas: () => datos.facturas,
    campo: 'validacion',
    chips: ['todos', 'error', 'advertencia', 'ok'],
    avanzado: true,
    texto: f => textoFactura.get(f.archivo),
    extra: f => (!F.cat || f.categorias.includes(F.cat)) && pasaFiltros(f, f.total_mxn),
    monto: f => f.total_mxn,
    abre: f => f.archivo,
    cols: [
      ['Fecha', f => fecha(f.fecha), 'nw'], ['Folio', f => esc(f.folio), 'nw'], ['Tipo', f => badge(f.direccion)],
      ['Proveedor / cliente', f => `${esc(contraparte(f))}<br><span class="sub">${esc(f.direccion === 'Emitida' ? f.receptor_rfc : f.emisor_rfc)}</span>`],
      ['Conceptos', f => {
        const m = partidaQueCoincide(f, palabras());
        const c = m || f.conceptos[0];
        if (!c) return '<span class="sub">Sin conceptos</span>';
        const resto = f.conceptos.length - 1;
        return `${m ? '<span class="match">Coincide:</span> ' : ''}${esc(recorta(c.descripcion, 70))}` +
          (resto > 0 ? `<br><span class="sub">y ${resto} partida${resto > 1 ? 's' : ''} más</span>` : '');
      }, 'peq'],
      ['Total', f => din(f.total_mxn) + (f.moneda !== 'MXN' ? `<br><span class="sub">${num(f.total)} ${esc(f.moneda)}</span>` : ''), 'num'],
      ['Validación', f => badge(f.validacion)], ['Conciliación', f => badge(f.conciliacion)],
    ],
  },
  conceptos: {
    filas: () => conceptosPlanos,
    campo: 'categoria',
    chips: ['todos'],
    avanzado: true,
    texto: c => norm(`${c.descripcion} ${c.clave} ${c.categoria} ${c.unidad} ${c.no_identificacion} ${c.importe.toFixed(2)} ${contraparte(c.factura)} ${c.factura.folio} ${c.factura.uuid} ${c.factura.emisor_rfc} ${c.factura.receptor_rfc}`),
    extra: c => (!F.cat || c.categoria === F.cat) && pasaFiltros(c.factura, c.neto_mxn),
    monto: c => c.neto_mxn,
    abre: c => c.factura.archivo,
    cols: [
      ['Fecha', c => fecha(c.factura.fecha), 'nw'],
      ['Proveedor / cliente', c => `${esc(contraparte(c.factura))}<br><span class="sub">${esc(c.factura.direccion)} · Folio ${esc(c.factura.folio)}</span>`],
      ['Descripción', c => `${esc(c.descripcion)}<br><span class="sub">${esc(c.categoria)} · clave ${esc(c.clave)}</span>`],
      ['Cantidad', c => `${num(c.cantidad)} ${esc(c.unidad || c.clave_unidad)}`, 'num'],
      ['Precio unitario', c => din(c.valor_unitario), 'num'],
      ['Importe', c => din(c.importe) + (c.factura.moneda !== 'MXN' ? `<br><span class="sub">${esc(c.factura.moneda)}</span>` : ''), 'num'],
      ['IVA', c => din(c.iva), 'num'],
    ],
  },
};

const recorta = (t, n) => (t.length > n ? t.slice(0, n - 1) + '…' : t);
const ETIQUETA = { hallazgos: ['hallazgo', 'hallazgos'], conciliacion: ['registro', 'registros'], facturas: ['factura', 'facturas'], conceptos: ['partida', 'partidas'] };
const PLACEHOLDER = {
  hallazgos: 'Buscar por proveedor, folio, error o archivo…',
  conciliacion: 'Buscar por proveedor, folio, descripción del banco o monto…',
  facturas: 'Buscar en todo: proveedor, RFC, folio, UUID, producto, clave SAT, monto…',
  conceptos: 'Buscar producto o servicio, clave SAT, categoría, proveedor…',
};

let filasActuales = [];

function cambiaTab(nuevo) {
  tab = nuevo;
  filtro = 'todos';
  document.querySelectorAll('.tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.tab === tab));
  $('#buscar').placeholder = PLACEHOLDER[tab];
  $('#avanzado').hidden = !VISTAS[tab].avanzado;
  pintaTabla();
  pintaSeleccion();
}
document.querySelectorAll('.tabs button').forEach(b => b.addEventListener('click', () => cambiaTab(b.dataset.tab)));
$('#buscar').addEventListener('input', pintaTabla);

// Controles de filtros avanzados
const CONTROLES = { tipo: '#f-tipo', cat: '#f-cat', desde: '#f-desde', hasta: '#f-hasta', min: '#f-min', max: '#f-max' };
Object.entries(CONTROLES).forEach(([k, sel]) => $(sel).addEventListener('input', () => { F[k] = $(sel).value; pintaTabla(); }));
$('#f-limpiar').addEventListener('click', () => limpiaFiltros(true));

function limpiaFiltros(repinta) {
  Object.keys(F).forEach(k => { F[k] = ''; $(CONTROLES[k]).value = ''; });
  $('#buscar').value = '';
  filtro = 'todos';
  if (repinta) pintaTabla();
}

function llenaCategorias(r) {
  const cats = [...new Set(r.facturas.flatMap(f => f.categorias))].sort((a, b) => a.localeCompare(b, 'es'));
  $('#f-cat').innerHTML = '<option value="">Todas las categorías</option>' + cats.map(c => `<option>${esc(c)}</option>`).join('');
}

function aplicaFiltros(destino, valores) {
  limpiaFiltros(false);
  if (valores.q) $('#buscar').value = valores.q;
  ['tipo', 'cat'].forEach(k => { if (valores[k]) { F[k] = valores[k]; $(CONTROLES[k]).value = valores[k]; } });
  cambiaTab(destino);
  $('#tablas').scrollIntoView({ behavior: 'smooth', block: 'start' });
}
const irAFacturas = v => aplicaFiltros('facturas', v);
const irAConceptos = v => aplicaFiltros('conceptos', v);

function pintaTabla() {
  if (!datos) return;
  const v = VISTAS[tab];
  const todas = v.filas();
  const ps = palabras();
  const base = todas.filter(x => (!v.extra || v.extra(x)) && (!ps.length || coincide(v.texto(x), ps)));

  // Chips: en Conceptos agrupan por Recibida/Emitida; en lo demás por estado
  const campo = tab === 'conceptos' ? (x => x.factura.direccion) : (x => x[v.campo]);
  const chips = tab === 'conceptos' ? ['todos', 'Recibida', 'Emitida'] : v.chips;
  const cuenta = k => (k === 'todos' ? base.length : base.filter(x => campo(x) === k).length);
  $('#chips').innerHTML = chips.filter(k => k === 'todos' || cuenta(k) > 0 || k === filtro)
    .map(k => `<button type="button" class="chip" aria-pressed="${k === filtro}" data-k="${esc(k)}">${esc(k === 'todos' ? 'Todos' : (BADGE[k]?.[1] || k))} · ${cuenta(k)}</button>`).join('');
  $('#chips').querySelectorAll('.chip').forEach(b => b.addEventListener('click', () => { filtro = b.dataset.k; pintaTabla(); }));

  const filas = base.filter(x => filtro === 'todos' || campo(x) === filtro);
  filasActuales = filas;
  const MAX = 500;
  const conCasillas = tab === 'facturas';
  const visibles = filas.slice(0, MAX);
  const todasMarcadas = conCasillas && filas.length > 0 && filas.every(f => seleccion.has(f.archivo));
  $('#tabla').innerHTML = `<thead><tr>${conCasillas ? `<th class="sel"><input type="checkbox" id="sel-todas" aria-label="Seleccionar todas las facturas filtradas"${todasMarcadas ? ' checked' : ''}></th>` : ''}${v.cols.map(c => `<th${c[2] === 'num' ? ' class="num"' : ''}>${c[0]}</th>`).join('')}</tr></thead>
    <tbody>${visibles.map((x, i) => {
      const abre = v.abre(x) && indiceFacturas.has(v.abre(x));
      const casilla = conCasillas ? `<td class="sel"><input type="checkbox" data-a="${esc(x.archivo)}" aria-label="Seleccionar factura ${esc(x.folio)}"${seleccion.has(x.archivo) ? ' checked' : ''}></td>` : '';
      return `<tr${abre ? ` class="abre${conCasillas && seleccion.has(x.archivo) ? ' marcada' : ''}" tabindex="0" data-i="${i}" title="Ver detalle de la factura"` : ''}>${casilla}${v.cols.map(c => `<td class="${c[2] || ''}">${c[1](x)}</td>`).join('')}</tr>`;
    }).join('')}</tbody>`;
  $('#tabla').querySelectorAll('tr.abre').forEach(tr => {
    const abrir = () => abreDetalle(v.abre(filas[Number(tr.dataset.i)]));
    tr.addEventListener('click', e => { if (!e.target.closest('td.sel')) abrir(); });
    tr.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target === tr) abrir(); });
  });
  if (conCasillas) {
    $('#tabla').querySelectorAll('td.sel').forEach(td => td.addEventListener('click', e => {
      if (e.target.tagName !== 'INPUT') td.querySelector('input').click();
    }));
    $('#tabla').querySelectorAll('tbody input[type=checkbox]').forEach(cb => cb.addEventListener('change', () => {
      cb.checked ? seleccion.add(cb.dataset.a) : seleccion.delete(cb.dataset.a);
      cb.closest('tr').classList.toggle('marcada', cb.checked);
      pintaSeleccion();
      const sa = $('#sel-todas');
      if (sa) sa.checked = filas.every(f => seleccion.has(f.archivo));
    }));
    $('#sel-todas').addEventListener('change', e => {
      filas.forEach(f => (e.target.checked ? seleccion.add(f.archivo) : seleccion.delete(f.archivo)));
      pintaTabla();
    });
  }
  pintaSeleccion();
  $('#vacio').hidden = filas.length > 0;

  // Resumen de lo que se ve
  const [uno, varios] = ETIQUETA[tab];
  let txt = `Mostrando ${filas.length.toLocaleString('es-MX')} de ${todas.length.toLocaleString('es-MX')} ${todas.length === 1 ? uno : varios}`;
  if (v.monto && filas.length) txt += ` · suman ${mxn.format(filas.reduce((s, x) => s + v.monto(x), 0))}${tab === 'conceptos' ? ' sin IVA' : ''}`;
  if (filas.length > MAX) txt += ` · en pantalla las primeras ${MAX}; el CSV las incluye todas`;
  $('#conteo').textContent = txt;
  const activos = Object.values(F).some(Boolean) || ps.length || filtro !== 'todos';
  $('#f-limpiar').hidden = !activos;
  $('#btn-csv').disabled = filas.length === 0;
}

// ---------- Exportar lo filtrado a CSV ----------
const COLS_CSV = {
  hallazgos: [['Nivel', h => h.nivel], ['Código', h => h.codigo], ['Qué pasa', h => h.mensaje], ['Archivo', h => h.archivo], ['UUID', h => h.uuid]],
  conciliacion: [['Estado', c => c.estado], ['Folio', c => c.folio], ['Proveedor / cliente', c => c.contraparte], ['Fecha factura', c => c.fecha_factura],
    ['Total factura', c => c.total_factura], ['Fecha banco', c => c.fecha_banco], ['Descripción banco', c => c.descripcion_banco],
    ['Monto banco', c => c.monto_banco], ['Diferencia', c => c.diferencia], ['Detalle', c => c.motivo]],
  facturas: [['Fecha', f => f.fecha], ['Folio', f => f.folio], ['Tipo', f => f.direccion], ['RFC emisor', f => f.emisor_rfc], ['Emisor', f => f.emisor],
    ['RFC receptor', f => f.receptor_rfc], ['Receptor', f => f.receptor], ['Subtotal', f => f.subtotal], ['IVA', f => f.iva],
    ['Retenciones', f => f.retenciones], ['Total', f => f.total], ['Moneda', f => f.moneda], ['Total MXN', f => f.total_mxn],
    ['Método de pago', f => f.metodo_pago_nombre], ['Forma de pago', f => f.forma_pago_nombre], ['Uso CFDI', f => f.uso_cfdi],
    ['Categorías', f => f.categorias_texto], ['Validación', f => f.validacion], ['Conciliación', f => f.conciliacion], ['UUID', f => f.uuid]],
  conceptos: [['Fecha', c => c.factura.fecha], ['Folio', c => c.factura.folio], ['Tipo', c => c.factura.direccion],
    ['Proveedor / cliente', c => contraparte(c.factura)], ['Categoría', c => c.categoria], ['Clave SAT', c => c.clave],
    ['Descripción', c => c.descripcion], ['Cantidad', c => c.cantidad], ['Unidad', c => c.unidad || c.clave_unidad],
    ['Precio unitario', c => c.valor_unitario], ['Importe', c => c.importe], ['IVA', c => c.iva], ['Moneda', c => c.factura.moneda],
    ['Importe neto MXN', c => c.neto_mxn], ['UUID', c => c.factura.uuid]],
};
$('#btn-csv').addEventListener('click', () => {
  const cols = COLS_CSV[tab];
  const celda = v => { const t = String(v ?? ''); return /[",\n;]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
  const lineas = [cols.map(c => celda(c[0])).join(','), ...filasActuales.map(x => cols.map(c => celda(c[1](x))).join(','))];
  const blob = new Blob(['\ufeff' + lineas.join('\r\n')], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${tab}-filtrado.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
});

// ---------- Facturas seleccionadas ----------
const seleccion = new Set();

function pintaSeleccion() {
  const n = seleccion.size;
  $('#seleccion').hidden = n === 0 || tab !== 'facturas';
  if (!n) return;
  const total = [...seleccion].reduce((s, a) => s + (indiceFacturas.get(a)?.total_mxn || 0), 0);
  $('#sel-texto').textContent = `${n} ${n === 1 ? 'factura seleccionada' : 'facturas seleccionadas'} · ${mxn.format(total)}`;
}

function nombreDeRespuesta(res, porDefecto) {
  const cd = res.headers.get('Content-Disposition') || '';
  const utf = cd.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf) return decodeURIComponent(utf[1]);
  const simple = cd.match(/filename="([^"]+)"/i);
  return simple ? simple[1] : porDefecto;
}

async function descargaSeleccion(formato, boton) {
  if (!datos || !seleccion.size) return;
  const texto = boton.textContent;
  boton.disabled = true;
  boton.textContent = 'Preparando…';
  try {
    const res = await fetch(`/api/analisis/${datos.id}/facturas`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ archivos: [...seleccion], formato }),
    });
    if (!res.ok) {
      let msg = `Error ${res.status}`;
      try { msg = (await res.json()).detail || msg; } catch { /* sin detalle */ }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = nombreDeRespuesta(res, `facturas.${formato === 'excel' ? 'xlsx' : formato === 'xml' ? 'zip' : 'pdf'}`);
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  } catch (err) {
    muestraError(err.message);
    $('#error').scrollIntoView({ behavior: 'smooth', block: 'center' });
  } finally {
    boton.disabled = false;
    boton.textContent = texto;
  }
}
document.querySelectorAll('[data-sel-formato]').forEach(b => b.addEventListener('click', () => descargaSeleccion(b.dataset.selFormato, b)));
$('#sel-limpiar').addEventListener('click', () => { seleccion.clear(); pintaTabla(); });

// ---------- Detalle de una factura ----------
const dlg = $('#detalle');
let detalleLista = [], detalleIdx = -1;

function abreDetalle(archivo) {
  const v = VISTAS[tab];
  detalleLista = [...new Set(filasActuales.map(x => v.abre(x)).filter(a => indiceFacturas.has(a)))];
  detalleIdx = detalleLista.indexOf(archivo);
  pintaDetalle(archivo);
  if (!dlg.open) dlg.showModal();
}

function pintaDetalle(archivo) {
  const f = indiceFacturas.get(archivo);
  if (!f) return;
  const hall = datos.hallazgos.filter(h => h.archivo === archivo);
  const cd = f.conciliacion_detalle;
  const dato = (et, val, extra = '') => (val === '' || val === null || val === undefined) ? '' :
    `<div class="dato${extra}"><dt>${esc(et)}</dt><dd>${val}</dd></div>`;
  const ps = palabras();
  $('#det-cuerpo').innerHTML = `
    <header class="det-cab">
      <div>
        <p class="kicker">${esc(f.direccion === 'Emitida' ? 'Factura emitida' : f.direccion === 'Recibida' ? 'Factura recibida' : 'Factura de otra empresa')} · ${esc(f.tipo)}</p>
        <h3 id="det-titulo">${esc(contraparte(f) || f.emisor)}</h3>
        <p class="sub">Folio ${esc(f.folio || '—')} · ${fecha(f.fecha)} · CFDI ${esc(f.version)}</p>
      </div>
      <div class="det-total"><span class="sub">Total</span><strong>${din(f.total)}${f.moneda !== 'MXN' ? ` <small>${esc(f.moneda)}</small>` : ''}</strong>
        ${f.moneda !== 'MXN' ? `<span class="sub">${din(f.total_mxn)} al tipo de cambio ${num(f.tipo_cambio)}</span>` : ''}
        <div class="det-badges">${badge(f.validacion)} ${badge(f.conciliacion)}</div></div>
    </header>

    ${hall.length ? `<section class="det-sec"><h4>Qué revisar</h4><ul class="det-hall">${hall.map(h => `<li>${badge(h.nivel)} ${esc(h.mensaje)}</li>`).join('')}</ul></section>` : ''}

    <section class="det-sec">
      <h4>Conceptos <span class="cnt">${f.conceptos.length}</span></h4>
      <div class="tabla-wrap det-tabla"><table>
        <thead><tr><th>Descripción</th><th class="num">Cantidad</th><th class="num">Precio unitario</th><th class="num">Importe</th><th class="num">IVA</th></tr></thead>
        <tbody>${f.conceptos.map(c => {
          const marca = ps.length && coincide(norm(`${c.descripcion} ${c.clave} ${c.categoria} ${c.no_identificacion}`), ps);
          return `<tr${marca ? ' class="marcada"' : ''}><td>${esc(c.descripcion)}<br><span class="sub">${esc(c.categoria)} · clave ${esc(c.clave)}${c.no_identificacion ? ` · código ${esc(c.no_identificacion)}` : ''}</span></td>
          <td class="num">${num(c.cantidad)} ${esc(c.unidad || c.clave_unidad)}</td><td class="num">${din(c.valor_unitario)}</td>
          <td class="num">${din(c.importe)}${c.descuento ? `<br><span class="sub">− ${din(c.descuento)} desc.</span>` : ''}</td><td class="num">${din(c.iva)}</td></tr>`;
        }).join('')}</tbody>
      </table></div>
      <dl class="det-totales">
        ${dato('Subtotal', din(f.subtotal))}${f.descuento ? dato('Descuento', '− ' + din(f.descuento)) : ''}
        ${dato('IVA trasladado', din(f.iva))}${f.retenciones ? dato('Retenciones', '− ' + din(f.retenciones)) : ''}
        ${dato('Total', `<strong>${din(f.total)}</strong>`)}
      </dl>
    </section>

    <section class="det-sec det-grid">
      <div><h4>Emisor</h4><dl>${dato('Nombre', esc(f.emisor))}${dato('RFC', esc(f.emisor_rfc))}${dato('Régimen fiscal', esc(f.emisor_regimen))}</dl></div>
      <div><h4>Receptor</h4><dl>${dato('Nombre', esc(f.receptor))}${dato('RFC', esc(f.receptor_rfc))}${dato('Régimen fiscal', esc(f.receptor_regimen))}${dato('Uso del CFDI', esc(f.uso_cfdi))}</dl></div>
      <div><h4>Pago</h4><dl>${dato('Método', esc(f.metodo_pago_nombre))}${dato('Forma', esc(f.forma_pago_nombre))}${dato('Condiciones', esc(f.condiciones_pago))}${dato('Moneda', esc(f.moneda) + (f.moneda !== 'MXN' ? ` · TC ${num(f.tipo_cambio)}` : ''))}</dl></div>
      <div><h4>Timbrado</h4><dl>${dato('UUID', `<code>${esc(f.uuid || 'Sin timbre')}</code>${f.uuid ? ' <button type="button" class="mini" id="copiar-uuid">Copiar</button>' : ''}`)}
        ${dato('Emitida', esc(f.fecha_hora.replace('T', ' ')))}${dato('Timbrada', esc(f.fecha_timbrado.replace('T', ' ')))}${dato('Lugar de expedición (CP)', esc(f.lugar_expedicion))}${dato('Archivo', esc(f.archivo))}</dl></div>
    </section>

    ${cd ? `<section class="det-sec"><h4>Conciliación con el banco</h4><p>${badge(f.conciliacion)} ${esc(cd.motivo || '')}</p>
      ${cd.descripcion_banco ? `<p class="sub">Movimiento del ${fecha(cd.fecha_banco)}: ${esc(cd.descripcion_banco)} · ${din(cd.monto_banco)}</p>` : ''}</section>` : ''}
  `;
  $('#det-pos').textContent = detalleLista.length > 1 ? `${detalleIdx + 1} de ${detalleLista.length}` : '';
  const base = `/api/analisis/${datos.id}/factura?archivo=${encodeURIComponent(archivo)}&formato=`;
  $('#det-pdf').href = base + 'pdf';
  $('#det-excel').href = base + 'excel';
  $('#det-xml').href = base + 'xml';
  $('#det-ant').disabled = detalleIdx <= 0;
  $('#det-sig').disabled = detalleIdx < 0 || detalleIdx >= detalleLista.length - 1;
  const cu = $('#copiar-uuid');
  if (cu) cu.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(f.uuid); cu.textContent = 'Copiado'; } catch { /* sin permiso */ }
  });
  $('#det-cuerpo').scrollTop = 0;
}

const mueveDetalle = d => {
  const n = detalleIdx + d;
  if (n < 0 || n >= detalleLista.length) return;
  detalleIdx = n;
  pintaDetalle(detalleLista[n]);
};
$('#det-ant').addEventListener('click', () => mueveDetalle(-1));
$('#det-sig').addEventListener('click', () => mueveDetalle(1));
$('#det-cerrar').addEventListener('click', () => dlg.close());
dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
dlg.addEventListener('keydown', e => {
  if (e.key === 'ArrowLeft') mueveDetalle(-1);
  if (e.key === 'ArrowRight') mueveDetalle(1);
});

// ---------- Facturas ordenadas en carpetas ----------
const MESES_N = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'];
const limpioNombre = (t, n) => (String(t || '').replace(/[\\/:*?"<>|.,;]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, n).trim() || 'Sin nombre');

function rutaEjemplo(f, modo, renombrar) {
  const cp = f.direccion === 'Emitida' ? (f.receptor || f.receptor_rfc) : (f.emisor || f.emisor_rfc);
  const partes = [f.direccion === 'Emitida' ? 'Emitidas (ventas)' : 'Recibidas (gastos)'];
  if (modo !== 'contraparte') partes.push(f.fecha ? `${f.fecha.slice(0, 4)}/${f.fecha.slice(5, 7)} ${MESES_N[Number(f.fecha.slice(5, 7)) - 1]}` : 'Sin fecha');
  if (modo !== 'mes') partes.push(limpioNombre(cp, 50));
  const base = renombrar
    ? [f.fecha || 'sin-fecha', limpioNombre(f.folio || (f.uuid || '').slice(0, 8), 24), limpioNombre(cp, 40), f.total.toFixed(2)].join('_')
    : f.archivo.replace(/\.xml$/i, '');
  return { partes, archivo: `${base}.xml` };
}

function actualizaOrganizador() {
  if (!datos) return;
  const modo = $('#org-modo').value, ren = $('#org-renombrar').checked;
  $('#btn-organizado').href = `/api/analisis/${datos.id}/organizado?modo=${modo}&renombrar=${ren}`;
  // Vista previa con una factura recibida y una emitida
  const ejemplos = ['Recibida', 'Emitida'].map(t => datos.facturas.find(f => f.direccion === t && f.validacion !== 'error')).filter(Boolean);
  const lineas = [];
  ejemplos.forEach(f => {
    const { partes, archivo } = rutaEjemplo(f, modo, ren);
    partes.forEach((p, i) => lineas.push(`${'   '.repeat(i)}📁 ${p}`));
    lineas.push(`${'   '.repeat(partes.length)}📄 ${archivo}`);
  });
  const revisar = new Set(datos.hallazgos.filter(h => h.nivel === 'error').map(h => h.archivo)).size;
  if (revisar || datos.resumen.errores_lectura?.length) lineas.push('📁 _Revisar   (errores, duplicadas, de otra empresa)');
  lineas.push('📄 indice.csv');
  $('#org-vista').textContent = lineas.join('\n');
}

function preparaOrganizador(r) {
  const p = r.resumen.pdfs;
  $('#org-pdfs').textContent = !p || !p.total
    ? 'Si subes también los PDF de tus facturas, se guardan junto a su XML (los empareja por nombre de archivo o por UUID).'
    : `Subiste ${p.total} PDF: ${p.emparejados} ${p.emparejados === 1 ? 'queda' : 'quedan'} junto a su XML${p.sin_xml ? ` y ${p.sin_xml} sin pareja ${p.sin_xml === 1 ? 'va' : 'van'} a _Revisar/PDF sin XML` : ''}.`;
  actualizaOrganizador();
}
$('#org-modo').addEventListener('change', actualizaOrganizador);
$('#org-renombrar').addEventListener('change', actualizaOrganizador);

// ---------- Borrar el análisis ----------
$('#btn-borrar').addEventListener('click', async () => {
  if (!datos || !window.confirm('¿Borrar este análisis y sus archivos? No se puede deshacer.')) return;
  try {
    await pide(`/api/analisis/${datos.id}`, { method: 'DELETE' });
    datos = null;
    $('#resultados').hidden = true;
    history.replaceState(null, '', location.pathname);
    cargaRecientes();
  } catch (err) { muestraError(err.message); }
});

// ---------- Versión de escritorio ----------
let modoLocal = false;
async function cargaRecientes() {
  if (!modoLocal) return;
  try {
    const lista = await (await fetch('/api/recientes')).json();
    $('#recientes').hidden = lista.length === 0;
    $('#lista-recientes').innerHTML = lista.map(a => `<li><a href="?id=${esc(a.id)}">${esc(a.nombre_empresa || a.rfc_empresa || 'Empresa')}</a>
      <span class="sub">${a.facturas} facturas · ${a.con_error} con errores · ${new Date(a.creado).toLocaleString('es-MX', { dateStyle: 'medium', timeStyle: 'short' })}</span></li>`).join('');
  } catch { /* sin historial */ }
}
fetch('/api/config').then(r => r.json()).then(cfg => {
  modoLocal = cfg.modo === 'local';
  if (!modoLocal) return;
  document.querySelector('.kicker').textContent = 'Versión de escritorio · CFDI 4.0';
  $('#aviso-modo').textContent = `Versión de escritorio: tus facturas se procesan en esta computadora y no se suben a internet. Los análisis se guardan ${Math.round(cfg.horas_retencion / 24)} días y puedes borrarlos cuando quieras.`;
  cargaRecientes();
}).catch(() => {});

// Si la URL trae ?id=, abre ese análisis
const id = new URLSearchParams(location.search).get('id');
if (id) pide(`/api/analisis/${encodeURIComponent(id)}`).then(muestra).catch(e => muestraError(e.message));

// Repinta las gráficas si cambia el modo claro/oscuro
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => datos && dibujaGraficas(datos));
