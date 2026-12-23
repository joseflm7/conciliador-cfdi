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
  kpis(s);
  dibujaGraficas(r);
  $('#c-hallazgos').textContent = r.hallazgos.length;
  $('#c-conciliacion').textContent = r.conciliacion.length;
  $('#c-facturas').textContent = r.facturas.length;
  document.querySelector('[data-tab="conciliacion"]').hidden = r.conciliacion.length === 0;
  cambiaTab('hallazgos');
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
      }
    }
  }));
}

// ---------- Tablas ----------
const BADGE = {
  error: ['b-err', 'Error'], advertencia: ['b-warn', 'Advertencia'], ok: ['b-ok', 'Correcta'],
  conciliada: ['b-ok', 'Conciliada'], probable: ['b-info', 'Probable'], 'monto diferente': ['b-warn', 'Monto diferente'],
  'sin movimiento': ['b-err', 'Sin movimiento'], 'sin factura': ['b-warn', 'Sin factura'],
  'sin estado de cuenta': ['b-info', 'Sin banco'], 'no aplica': ['b-info', 'No aplica'],
};
const badge = v => { const [c, t] = BADGE[v] || ['b-info', v]; return `<span class="badge ${c}">${esc(t)}</span>`; };
const din = v => (v === null || v === undefined ? '' : mxn.format(v));

const VISTAS = {
  hallazgos: {
    filas: () => datos.hallazgos,
    campo: 'nivel',
    chips: ['todos', 'error', 'advertencia'],
    texto: h => `${h.archivo} ${h.mensaje} ${h.codigo} ${h.uuid}`,
    cols: [['Nivel', h => badge(h.nivel)], ['Qué pasa', h => esc(h.mensaje)], ['Archivo', h => esc(h.archivo), 'peq']],
  },
  conciliacion: {
    filas: () => datos.conciliacion,
    campo: 'estado',
    chips: ['todos', 'conciliada', 'probable', 'monto diferente', 'sin movimiento', 'sin factura'],
    texto: c => `${c.contraparte} ${c.folio} ${c.descripcion_banco} ${c.motivo} ${c.factura}`,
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
    texto: f => `${f.emisor} ${f.receptor} ${f.emisor_rfc} ${f.receptor_rfc} ${f.folio} ${f.uuid} ${f.archivo}`,
    cols: [
      ['Fecha', f => fecha(f.fecha)], ['Folio', f => esc(f.folio)], ['Tipo', f => esc(f.direccion)],
      ['Emisor', f => esc(f.emisor)], ['Receptor', f => esc(f.receptor)],
      ['Total', f => din(f.total_mxn) + (f.moneda !== 'MXN' ? `<br><span class="sub">${f.total} ${esc(f.moneda)}</span>` : ''), 'num'],
      ['Validación', f => badge(f.validacion)], ['Conciliación', f => badge(f.conciliacion)],
    ],
  },
};

function cambiaTab(nuevo) {
  tab = nuevo;
  filtro = 'todos';
  document.querySelectorAll('.tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.tab === tab));
  pintaTabla();
}
document.querySelectorAll('.tabs button').forEach(b => b.addEventListener('click', () => cambiaTab(b.dataset.tab)));
$('#buscar').addEventListener('input', pintaTabla);

function pintaTabla() {
  if (!datos) return;
  const v = VISTAS[tab];
  const todas = v.filas();
  const cuenta = k => (k === 'todos' ? todas.length : todas.filter(x => x[v.campo] === k).length);
  $('#chips').innerHTML = v.chips.filter(k => k === 'todos' || cuenta(k) > 0)
    .map(k => `<button type="button" class="chip" aria-pressed="${k === filtro}" data-k="${esc(k)}">${esc(k === 'todos' ? 'Todos' : (BADGE[k]?.[1] || k))} · ${cuenta(k)}</button>`).join('');
  $('#chips').querySelectorAll('.chip').forEach(b => b.addEventListener('click', () => { filtro = b.dataset.k; pintaTabla(); }));

  const q = $('#buscar').value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const filas = todas.filter(x => (filtro === 'todos' || x[v.campo] === filtro) &&
    (!q || v.texto(x).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').includes(q)));
  $('#tabla').innerHTML = `<thead><tr>${v.cols.map(c => `<th>${c[0]}</th>`).join('')}</tr></thead>
    <tbody>${filas.slice(0, 500).map(x => `<tr>${v.cols.map(c => `<td class="${c[2] || ''}">${c[1](x)}</td>`).join('')}</tr>`).join('')}</tbody>`;
  $('#vacio').hidden = filas.length > 0;
}

// Si la URL trae ?id=, abre ese análisis
const id = new URLSearchParams(location.search).get('id');
if (id) pide(`/api/analisis/${encodeURIComponent(id)}`).then(muestra).catch(e => muestraError(e.message));

// Repinta las gráficas si cambia el modo claro/oscuro
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => datos && dibujaGraficas(datos));
