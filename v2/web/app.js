const $ = id => document.getElementById(id),
    val = id => $(id).value,
    safe = v => String(v ?? '—').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';'),
    pct = v => v == null ? '—' : (100 * v).toFixed(1) + '%',
    pretty = v => '<pre>' + safe(JSON.stringify(v, null, 2)) + '</pre>',
    query = o => new URLSearchParams(o),
    local = s => new Date(s).toLocaleString('es-MX', {
        timeZone: 'America/Mexico_City'
    })
const markets = ['Local', 'Empate', 'Visita', '1X', 'X2', '12', 'Ambos sí', 'Ambos no', 'Local anota', 'Visita anota', ...Array.from({
    length: 5
}, (_, i) => ['Más ' + i + '.5', 'Menos ' + i + '.5']).flat()]
const extra = ['corners > 9.5', 'puerta > 8.5', 'amarillas > 3.5', 'mitad > 0.5', 'segunda mitad > 0.5', 'corners local > 4.5', 'corners visita > 4.5']
for (const id of ['market', 'picks']) $(id).innerHTML = (id === 'market' ? markets.concat(extra) : markets).map(m => '<option>' + m + '</option>').join('')
let leagues = [],
    page = 'calendar',
    games = []
async function api(path, opts) {
    $('error').textContent = ''
    const r = await fetch('/' + path, opts),
        v = await r.json()
    if (!r.ok) throw Error(typeof v.detail === 'string' ? v.detail : 'Revisa los datos introducidos')
    return v
}
window.onunhandledrejection = e => $('error').textContent = e.reason.message
const current = () => leagues.find(l => l.league === val('league'))
async function init() {
    const s = await api('providers'),
        old = val('league')
    leagues = s.leagues.length ? s.leagues : [{
        league: 'E0',
        country: 'Inglaterra',
        n: 0
    }]
    $('league').innerHTML = leagues.map(l => '<option value="' + safe(l.league) + '">' + safe(l.country + ' · ' + l.league) + '</option>').join('')
    if (leagues.some(l => l.league === old)) $('league').value = old
    $('sync').innerHTML = '<h2>Últimos procesos</h2>' + pretty(s.sync)
    if (!val('day')) $('day').value = s.today
    await load()
}
async function load() {
    let l = current()
    $('state').textContent = l.n + ' partidos almacenados · ' + (l.updated ? 'Última carga ' + local(l.updated) : 'Sin datos. Sincroniza en Fuentes y datos.')
    $('export').href = '/export?' + query({
        league: l.league
    })
    $('detail').hidden = true
    $('answer').textContent = ''
    $('list').textContent = 'Consultando…'
    $('game').innerHTML = ''
    const k = val('market')
    games = await api('matches?' + query({
        date: val('day'),
        league: l.league,
        market: k,
        team: val('team')
    }))
    const score = g => val('order') === 'Calidad' ? g.analysis.quality ?? -1 : val('order') === 'Sensibilidad' ? -(g.analysis.sensitivity?.[k] ?? 2) : g.probability ?? -1
    games.sort((a, b) => score(b) - score(a))
    $('list').innerHTML = games.map(g => '<button class="row" data-id="' + g.id + '"><span>' + safe(g.home) + ' · ' + safe(g.away) + '<br><small>' + local(g.kick) + ' · ' + safe(g.source) + (g.h == null ? '' : ' · Final ' + g.h + '–' + g.a) + '</small></span><span>' + safe(g.analysis.reason ?? ('Calidad ' + g.analysis.quality + '/100 · Sensibilidad ' + pct(g.analysis.sensitivity[k]))) + '</span><strong>' + pct(g.probability) + '</strong></button>').join('') || 'Sin partidos para este filtro. Prueba Próxima o última fecha.'
    $('game').innerHTML = games.map(g => '<option value="' + g.id + '">' + safe(g.home + ' · ' + g.away) + '</option>').join('')
    await show(page)
}
$('list').onclick = async e => {
    let b = e.target.closest('button');
    if (!b) return
    const d = await api('analysis/' + b.dataset.id),
        r = d.analysis
    $('game').value = b.dataset.id
    $('detail').innerHTML = '<h2>' + safe(d.match.home + ' · ' + d.match.away) + '</h2>' + (r.reason || ('<p>' + r.model + ' · muestra mínima ' + r.n + ' · ' + r.validation + ' partidos de validación. Sensibilidad ante −15% de goles esperados locales y +15% visitantes. No es un intervalo de confianza.</p>' + Object.entries(r.p).sort((a, b) => b[1] - a[1]).map(([k, v]) => '<div>' + k + ' <meter value="' + v + '"></meter> ' + pct(v) + ' · Δ ' + pct(r.sensitivity[k]) + '</div>').join('') + '<details><summary>Frecuencias adicionales e intervalos Wilson del 95%</summary>' + pretty(r.auxiliary) + '</details><details><summary>Intervalos históricos por banda de probabilidad · mínimo 30 casos</summary>' + pretty(r.intervals) + '</details><h2>Marcadores más probables</h2>' + Object.entries(r.exact).map(([k, v]) => k + ' ' + pct(v)).join(' · '))) + Object.entries(d.teams).map(([k, v]) => '<details><summary>' + safe(k) + ' · promedios y forma</summary>' + pretty(v) + '</details>').join('') + '<details><summary>Enfrentamientos</summary>' + pretty(d.h2h) + '</details>'
    $('detail').hidden = false;
    $('detail').scrollIntoView()
}
async function show(id) {
    page = id
    document.querySelectorAll('section').forEach(s => s.hidden = s.id !== id)
    document.querySelectorAll('nav button').forEach(b => b.classList.toggle('active', b.dataset.page === id))
    if (id === 'models') {
        const m = await api('metrics?' + query({
            league: val('league'),
            market: val('market')
        }))
        $('performance').innerHTML = (m.backtest.map(r => '<details><summary>' + safe(r.model) + ' · n ' + r.n + ' · Brier ' + r.brier.toFixed(4) + ' · Log loss ' + r.logloss.toFixed(4) + (r.drift ? ' · Revisar deterioro' : '') + '</summary>' + pretty(r.calibration) + '</details>').join('') || 'Sin evaluación disponible') + '<h2>Evaluación prospectiva</h2>' + pretty(m.live)
    }
    if (id === 'log') $('history').innerHTML = (await api('history')).map(r => '<details><summary>' + safe(r.home + ' · ' + r.away + ' · ' + r.model + (r.excluded ? ' · Excluido' : '')) + ' · ' + local(r.created) + '</summary>' + pretty(r.forecast) + '</details>').join('') || 'Aún no hay registros previos al inicio.'
}
document.querySelectorAll('nav button').forEach(b => b.onclick = () => show(b.dataset.page))
$('league').onchange = $('market').onchange = load
$('filters').onsubmit = e => {
    e.preventDefault();
    return load()
}
$('last').onclick = () => {
    if (current().upcoming || current().latest) {
        $('day').value = new Intl.DateTimeFormat('sv-SE', {
            timeZone: 'America/Mexico_City'
        }).format(new Date(current().upcoming || current().latest));
        $('team').value = '';
        return load()
    }
}
$('slip').onsubmit = async e => {
    e.preventDefault()
    $('answer').textContent = ''
    const s = await api('calculator', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({
            match: +val('game'),
            markets: Array.from($('picks').selectedOptions, x => x.value),
            odds: +val('price'),
            multiplier: +val('multi'),
            minimum: +val('minimum'),
            target: +val('target'),
            allowed: val('allowed').split(',').map(k => k.trim()).filter(Boolean),
            promotion: val('notes')
        })
    })
    $('answer').textContent = 'Implícita ' + pct(s.implied) + ' · Modelo ' + pct(s.estimated) + ' · Diferencia ' + (100 * s.difference).toFixed(2) + ' pp · Cuota teórica ' + (s.fair?.toFixed(3) ?? '—') + ' · Sensibilidad ' + pct(s.sensitivity) + ' · ' + s.count + ' selecciones · ' + (s.eligible ? 'Cumple filtros' : 'No cumple filtros')
}
async function run(action, body) {
    let params = {
        league: val('league').replace('OF-', ''),
        year: val('year'),
        provider: val('provider')
    }
    if (action === 'backtest') params.league = val('league')
    await api(action + '?' + query(params), {
        method: 'POST',
        headers: {
            Authorization: 'Bearer ' + val('token'),
            'Content-Type': 'text/plain'
        },
        body
    })
    return init()
}
$('admin').onsubmit = e => {
    e.preventDefault();
    return run('update')
}
$('train').onclick = () => run('backtest')
$('upload').onclick = async () => {
    if ($('file').files.length) await run('import', await $('file').files[0].text())
}
init()
