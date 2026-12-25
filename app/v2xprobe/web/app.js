// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Christian Wolf
'use strict';
// ---------------------------------------------------------------- Sprache, siehe texte.js
const LANG = document.documentElement.lang, LI = { en: 0, fr: 1 }[LANG];
const fill = (s, a) => { let i = 0; return s.replace(/\{\}/g, () => a[i++]); };
/** Texte der Oberflaeche: T`vor ${n} s` */
const word = k => LI == null ? k : TEXTE.ui[k]?.[LI] || k;
const T = (s, ...a) => fill(word(s.join('{}')), a);
const PATTERNS = Object.keys(TEXTE.dienst).filter(k => k.includes('{}')).sort((a, b) => b.length - a.length)
  .map(k => [new RegExp('^' + k.split('{}').map(x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('(.+?)') + '$', 's'), k]);
/** Texte, die das Programm im Hintergrund auf Deutsch liefert, auch mit eingesetzten Werten */
function tr(s) {
  if (LI == null || !s) return s;
  if (TEXTE.dienst[s]) return TEXTE.dienst[s][LI];
  for (const [re, k] of PATTERNS) { const m = re.exec(s); if (m) return fill(TEXTE.dienst[k][LI], m.slice(1).map(tr)); }
  return s;
}
const model = s => tr(s).replace(/ lang(?=,| …|$)/g, ' ' + T`lang`);
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
$$('[data-t]').forEach(e => { e.textContent = word(e.textContent); });
$$('[data-ta]').forEach(e => e.setAttribute('aria-label', word(e.getAttribute('aria-label'))));
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const num = n => Number(n || 0).toLocaleString('en-US').replace(/,/g, { en: ',', fr: '\u202f' }[LANG] || '.');
const dec = (n, d = 1) => LANG === 'en' ? Number(n).toFixed(d) : Number(n).toFixed(d).replace('.', ',');
const pad = n => String(n).padStart(2, '0');
const dmy = t => { const d = new Date(t * 1000), m = d.getMonth(); return LANG === 'en' ? `${d.getDate()} ${'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')[m]} ${d.getFullYear()}` : [pad(d.getDate()), pad(m + 1), d.getFullYear()].join(LANG === 'fr' ? '/' : '.'); };
const clock = (t, sec) => { const d = new Date(t * 1000); return `${pad(d.getHours())}:${pad(d.getMinutes())}${sec ? ':' + pad(d.getSeconds()) : ''}`; };
const date = (t, sec) => `${dmy(t)}, ${clock(t, sec)}`;
const ago = s => s < 2 ? T`jetzt` : s < 60 ? T`vor ${Math.round(s)} s` : s < 7200 ? T`vor ${Math.round(s / 60)} min` : T`vor ${Math.round(s / 3600)} h`;
const dbm = r => r == null || !r ? '–' : `−${Math.abs(r)} dBm`;
const COL = { auto: '#0b57c2', oeffi: '#d0021b', einsatz: '#0077a8', warnung: '#ffb300', sender: '#6b7a86', andere: '#5b6b3a', ampel: '#17212b' };
const LAMP = { rot: [1, 0, 0], rotgelb: [1, 1, 0], gelb: [0, 1, 0], blinkt: [0, 1, 0], gruen: [0, 0, 1], aus: [0, 0, 0] };
const WORD = { rot: T`Rot`, rotgelb: T`Rot-Gelb`, gelb: T`Gelb`, blinkt: T`Blinkt gelb`, gruen: T`Grün`, aus: T`Kein Signal` };
let S = { live: [] }, mode = 'live', picked = null, detail = null, pageNo = 0;

async function api(name, d = {}) {
  const r = await fetch('/api/' + name, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-V2X': '1' }, body: JSON.stringify(d) });
  const j = await r.json().catch(() => null);
  if (!r.ok) throw new Error(tr(j?.error) || T`Das Programm antwortet nicht.`);
  return j;
}
let toastT;
function toast(t) { const e = $('#toast'); e.textContent = t; e.hidden = false; clearTimeout(toastT); toastT = setTimeout(() => e.hidden = true, 6000); }
const run = fn => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message); } };

// ---------------------------------------------------------------- Symbole
function lampSvg(s, w = 26, h = 64, old) {
  const [r, g, b] = old ? [0, 0, 0] : LAMP[s] || LAMP.aus, c = old ? ['#c9ced2', '#c9ced2', '#c9ced2'] : [r ? '#ff3b30' : '#552523', g ? '#ffc21a' : '#4d4526', b ? '#2ee67a' : '#1f4530'];
  return `<svg class="lamp" width="${w}" height="${h}" viewBox="0 0 26 64" aria-hidden="true"><rect x="1" y="1" width="24" height="62" rx="8" fill="${old ? '#7d878e' : '#17212b'}" stroke="#fff" stroke-width="2"/><circle cx="13" cy="13" r="8" fill="${c[0]}"/><circle cx="13" cy="32" r="8" fill="${c[1]}"/><circle cx="13" cy="51" r="8" fill="${c[2]}"/></svg>`;
}
function vehSvg(c, old) {
  const f = old ? '#8d979e' : c.kind === 'Bus' ? '#6b3fc4' : COL[c.group] || COL.andere, h = c.heading ?? 0;
  const body = c.kind === 'Straßenbahn' || c.kind === 'Bus'
    ? `<rect x="-9" y="-24" width="18" height="48" rx="7" fill="${f}" stroke="#fff" stroke-width="2"/><rect x="-6" y="-19" width="12" height="8" rx="2" fill="#fff"/><path d="M-6 -4H6M-6 5H6M-6 14H6" stroke="#fff" stroke-width="2"/>`
    : `<path d="M0 -19L14 15L0 8L-14 15Z" fill="${f}" stroke="#fff" stroke-width="2"/>`;
  return `<svg width="52" height="52" viewBox="-26 -26 52 52"><g transform="rotate(${h})">${body}</g></svg>`;
}
const warnSvg = old => `<svg width="44" height="40" viewBox="-22 -22 44 40"><path d="M0 -20L20 15H-20Z" fill="${old ? '#a9b1b6' : '#ffb300'}" stroke="${old ? '#6b757c' : '#17212b'}" stroke-width="2.5" stroke-linejoin="round"/><path d="M0 -8V4M0 9V10" stroke="${old ? '#6b757c' : '#17212b'}" stroke-width="3.5" stroke-linecap="round"/></svg>`;
const rsuSvg = old => `<svg width="34" height="40" viewBox="-17 -18 34 40" fill="none" stroke="${old ? '#8d979e' : 'currentColor'}" stroke-width="3.5" stroke-linecap="round"><path d="M0 -4V18M-8 -12a11 11 0 0 0 0 14M8 -12a11 11 0 0 1 0 14"/><circle cy="-5" r="3" fill="${old ? '#8d979e' : 'currentColor'}"/></svg>`;
const main = c => c.light?.groups[c.light.main];
function icon(c, old) {
  let html, size;
  if (c.group === 'ampel') {
    const m = main(c), k = { rot: '#b3261e', rotgelb: '#b3261e', gruen: '#12713b', gelb: '#7a5600', blinkt: '#7a5600' }[m?.s];
    size = old ? [18, 44] : [26, 64];
    html = lampSvg(m?.s, ...size, old || !m) + (!old && m?.rest != null && k ? `<span class="cnt" style="color:${k};border-color:${k}">${m.rest} s</span>` : '');
  } else if (c.group === 'warnung') { size = [44, 40]; html = warnSvg(old); }
  else if (c.group === 'sender') { size = [34, 40]; html = rsuSvg(old); }
  else { size = [52, 52]; html = vehSvg(c, old); }
  if (mode === 'live' && c.group !== 'ampel') {
    const t = old ? `${c.comment || tr(c.title)}, ${ago(Date.now() / 1000 - c.last)}` : (c.comment || tr(c.title)) + (c.speed != null ? ` ${c.speed} km/h` : '');
    html += `<span class="lbl${old ? ' old' : ''}" style="left:${size[0]}px;top:${size[1] / 2 - 13}px">${esc(t.length > 40 ? t.slice(0, 39) + '…' : t)}</span>`;
  }
  return L.divIcon({ className: 'mk' + (c.key === picked ? ' sel' : ''), html, iconSize: size, iconAnchor: [size[0] / 2, size[1] / 2] });
}

// ---------------------------------------------------------------- Karte
const map = L.map('map', { zoomControl: false, preferCanvas: true, maxZoom: 19 });
L.control.zoom({ position: 'bottomright', zoomInTitle: T`Hineinzoomen`, zoomOutTitle: T`Herauszoomen` }).addTo(map);
map.attributionControl.setPrefix(false);
L.tileLayer('/tiles/{z}/{x}/{y}.png', { maxZoom: 19, attribution: `© <a href="https://www.openstreetmap.org/copyright">${T`OpenStreetMap-Mitwirkende`}</a>` }).addTo(map);
let placed = false;
try { const v = JSON.parse(localStorage.view); map.setView(v.slice(0, 2), v[2]); } catch { map.setView([48.2082, 16.3738], 13); }
map.on('moveend', () => { const c = map.getCenter(); try { localStorage.view = JSON.stringify([c.lat, c.lng, map.getZoom()]); } catch { } });
const lay = { track: L.layerGroup().addTo(map), stop: L.layerGroup().addTo(map), old: L.layerGroup().addTo(map), live: L.layerGroup().addTo(map), home: L.layerGroup().addTo(map) };
const marks = new Map();
function color(c) { return !c.fresh ? '#7d878e' : c.kind === 'Bus' ? '#6b3fc4' : COL[c.group] || COL.andere; }
function drawLive() {
  const keep = new Set();
  lay.track.clearLayers(); lay.stop.clearLayers();
  for (const c of S.live) {
    if (c.lat == null) continue;
    keep.add(c.key);
    let m = marks.get(c.key);
    const ic = icon(c, !c.fresh), sig = ic.options.html + ic.options.className;
    if (!m) {
      m = L.marker([c.lat, c.lon], { icon: ic, keyboard: false, zIndexOffset: c.fresh ? 500 : 0 }).on('click', () => pick(c.key)).addTo(lay.live);
      marks.set(c.key, m);
    } else {
      m.setLatLng([c.lat, c.lon]);
      if (m.sig !== sig) m.setIcon(ic);
      m.setZIndexOffset(c.key === picked ? 1000 : c.fresh ? 500 : 0);
    }
    m.sig = sig;
    if ($('#tracks').checked && c.track) L.polyline(c.track, { color: color(c), weight: c.key === picked ? 8 : 6, opacity: c.key === picked ? .9 : document.documentElement.dataset.design === 'dunkel' ? .75 : .45, interactive: false }).addTo(lay.track);
    if (c.stops && map.getZoom() >= 17 && c.light) for (const [a, o, g] of c.stops) {
      const s = c.light.groups[g]?.s, f = { rot: '#ff3b30', rotgelb: '#ff8a1a', gelb: '#ffc21a', blinkt: '#ffc21a', gruen: '#1fd169' }[s] || '#8d979e';
      L.circleMarker([a, o], { radius: 7, color: '#17212b', weight: 2, fillColor: f, fillOpacity: 1 }).bindTooltip(T`Signalgruppe ${g}: ${WORD[s] || T`unbekannt`}`).addTo(lay.stop);
    }
  }
  for (const [k, m] of marks) if (!keep.has(k)) { m.remove(); lay.live.removeLayer(m); marks.delete(k); }
  if (detail && detail.key === picked && !S.live.some(c => c.key === picked) && detail.track && $('#tracks').checked)
    L.polyline(detail.track, { color: '#7d878e', weight: 7, opacity: .7, interactive: false }).addTo(lay.track);
  if (detail?.extra?.wechsel && picked === detail.key) for (const w of detail.extra.wechsel) if (w.ort)
    L.circleMarker(w.ort, { radius: 8, color: '#6b3fc4', weight: 4, fillColor: '#fff', fillOpacity: 1 }).bindTooltip(T`${clock(w.t, true)} neue Identität`, { permanent: true, direction: 'left', offset: [-8, 0] }).addTo(lay.track);
  if (!placed && S.live.length && page() === 'karte') { placed = true; fit(S.live); }
}
function fit(list) { const p = list.filter(c => c.lat != null).map(c => [c.lat, c.lon]); if (p.length) map.fitBounds(L.latLngBounds(p).pad(.15), { maxZoom: 16 }); }
function drawHome() { lay.home.clearLayers(); if (S.home) L.circleMarker(S.home, { radius: 8, color: '#fff', weight: 3, fillColor: '#0b57c2', fillOpacity: 1 }).bindTooltip(T`Eigener Standort`).addTo(lay.home); }
let filter = { groups: null, days: 0, older: 0, text: '' }, all = { rows: [], groups: [], n: 0 };
const loadAll = run(async () => {
  all = await api('search', { limit: 3000, days: filter.days, older: filter.older, text: filter.text });
  drawAll(); if (!detail) side();
});
function drawAll() {
  lay.old.clearLayers();
  if (mode !== 'all') return;
  const now = new Set(S.live.map(c => c.key)), rows = all.rows.filter(c => c.lat != null && !now.has(c.key) && (!filter.groups || filter.groups.has(c.group)));
  for (const c of rows) {
    const m = rows.length > 500 && !['ampel', 'sender', 'warnung'].includes(c.group)
      ? L.circleMarker([c.lat, c.lon], { radius: 5, color: '#fff', weight: 1.5, fillColor: '#7d878e', fillOpacity: 1 })
      : L.marker([c.lat, c.lon], { icon: icon(c, true), keyboard: false });
    m.bindTooltip(esc(c.comment || tr(c.title))).on('click', () => pick(c.key)).addTo(lay.old);
  }
}
function setMode(m) {
  mode = m;
  $$('#mapbox .seg button').forEach(b => { b.classList.toggle('on', b.dataset.mode === m); b.setAttribute('aria-pressed', b.dataset.mode === m); });
  if (m === 'all') loadAll(); else lay.old.clearLayers();
  drawLive(); side();
}
$$('#mapbox .seg button').forEach(b => b.onclick = () => { unpick(); setMode(b.dataset.mode); });
$('#tracks').onchange = drawLive;

// ---------------------------------------------------------------- rechte Spalte
const pick = run(async (key, go) => {
  detail = await api('contact', { key }); picked = key;
  if (page() !== 'karte') location.hash = '#karte';
  if (go && detail.lat != null) setTimeout(() => map.setView([detail.lat, detail.lon], Math.max(16, map.getZoom())), 60);
  drawLive(); side(true);
});
function unpick() { picked = detail = null; drawLive(); }
function live(c) { return S.live.find(x => x.key === c.key); }
function subline(c) {
  if (c.group === 'ampel') { const m = main(c); return m ? WORD[m.s] + (m.rest != null ? T`, noch ${m.rest} s` : '') : T`Zustand unbekannt`; }
  if (!c.fresh) return T`Länger als 5 min nicht gehört`;
  if (c.group === 'warnung') return T`Warnung`;
  const d = S.home ? L.latLng(S.home).distanceTo([c.lat, c.lon]) : null;
  return [c.speed == null ? null : c.speed < 2 ? T`steht` : c.speed + ' km/h', d == null ? null : d < 1000 ? T`${Math.round(d / 10) * 10} m entfernt` : T`${dec(d / 1000)} km entfernt`].filter(Boolean).join(', ') || tr(c.kind);
}
let sideKey = '';
function side(force) {
  const el = $('#side');
  if (page() !== 'karte') return;
  const kind = detail ? 'd' + detail.key : mode;
  if (!force && kind === sideKey && (el.contains(document.activeElement) && /TEXTAREA|INPUT|SELECT/.test(document.activeElement.tagName))) return;
  const top = kind === sideKey ? el.scrollTop : 0; sideKey = kind;
  if (detail) sideDetail(el); else if (mode === 'all') sideAll(el); else sideLive(el);
  el.scrollTop = top;
}
function sideLive(el) {
  const f = S.live.filter(c => c.fresh).length, o = S.live.length - f, now = Date.now() / 1000;
  el.innerHTML = `<div class="head"><h1>${T`Jetzt in Reichweite`}</h1><small>${T`${f} aktuell`}${o ? T`, ${o} grau` : ''}</small></div>` + (S.live.length ? `<div>` + S.live.map(c =>
    `<button type="button" class="item${c.fresh ? '' : ' old'}" data-key="${esc(c.key)}">${c.group === 'ampel' ? lampSvg(main(c)?.s, 16, 39, !c.fresh) : `<i class="bar" style="background:${color(c)}"></i>`}<span class="t"><b>${esc(c.comment || tr(c.title))}</b><small>${esc(subline(c))}</small></span><span class="r">${dbm(c.rssi)}<br>${ago(now - c.last)}</span></button>`).join('') + `</div>`
    : `<p class="muted">${S.link === 'da' ? T`Der Empfänger lauscht. Noch ist nichts zu hören. Am Fenster oder im Freien klappt es besser.` : T`Sobald der Empfänger verbunden ist, erscheint hier alles, was er hört.`}</p>${S.link === 'da' ? '' : `<a class="btn pri" href="#verbinden">${T`Empfänger verbinden`}</a>`}`);
  $$('.item', el).forEach(b => b.onclick = () => pick(b.dataset.key));
}
function sideAll(el) {
  el.innerHTML = `<div class="head"><h1>${T`Alle je gesehenen`}</h1><small>${num(all.n)}</small></div><p class="muted">${T`Bunt ist, was gerade zu hören ist. Alles andere ist grau.`}</p>
  <label class="field">${T`Suchen`}<input type="search" id="a-text" value="${esc(filter.text)}" placeholder="${T`Name, ID, Straße, Kommentar`}"></label>
  <div class="sect"><h2>${T`Auf der Karte zeigen`}</h2>${all.groups.map(g => `<label class="check"><input type="checkbox" value="${g.id}" ${!filter.groups || filter.groups.has(g.id) ? 'checked' : ''}><span style="flex:1">${esc(tr(g.name))}</span><small>${num(g.n)}</small></label>`).join('')}</div>
  <label class="field">${T`Zeitraum`}<select id="a-time">${times(filter)}</select></label>${all.n > all.rows.length ? `<p class="muted">${T`Gezeigt werden die neuesten ${num(all.rows.length)}.`}</p>` : ''}<button type="button" class="btn" id="a-fit">${T`Alles ins Bild`}</button>`;
  $$('input[type=checkbox]', el).forEach(i => i.onchange = () => { filter.groups = new Set($$('input[type=checkbox]:checked', el).map(x => x.value)); drawAll(); });
  $('#a-time').onchange = e => { setTime(filter, e.target.value); loadAll(); };
  let t; $('#a-text').oninput = e => { filter.text = e.target.value; clearTimeout(t); t = setTimeout(loadAll, 300); };
  $('#a-fit').onclick = () => fit(all.rows.filter(c => !filter.groups || filter.groups.has(c.group)));
}
const TIMES = [['', T`Seit Beginn`], ['d1', T`Letzte 24 Stunden`], ['d7', T`Letzte 7 Tage`], ['d30', T`Letzte 30 Tage`], ['o14', T`Älter als 14 Tage`], ['o30', T`Älter als 30 Tage`], ['o90', T`Älter als 90 Tage`]];
const timeKey = f => f.days ? 'd' + f.days : f.older ? 'o' + f.older : '';
const times = f => { const k = timeKey(f), l = TIMES.some(t => t[0] === k) ? TIMES : [...TIMES, [k, f.older ? T`Älter als ${f.older} Tage` : T`Letzte ${f.days} Tage`]]; return l.map(t => `<option value="${t[0]}" ${t[0] === k ? 'selected' : ''}>${t[1]}</option>`).join(''); };
function setTime(f, v) { f.days = v[0] === 'd' ? +v.slice(1) : 0; f.older = v[0] === 'o' ? +v.slice(1) : 0; }
function sideDetail(el) {
  const c = detail, l = live(c), now = Date.now() / 1000, u = l || c, x = c.extra || {}, rows = [];
  const add = (a, b) => b != null && b !== '' && rows.push(`<dt>${a}</dt><dd>${esc(b)}</dd>`);
  add(T`Art`, tr(c.kind));
  if (c.line) add(T`Linie`, c.line);
  if (c.length) add(T`Maße`, `${dec(c.length)} × ${c.width ? dec(c.width) : '?'} m`);
  if (c.guess && c.guess.sure !== 'offen') add(T`Vermutlich`, model(c.guess.text));
  add(T`Rolle`, tr(x.rolle)); if (x.blaulicht) add(T`Blaulicht`, tr(x.blaulicht));
  add(T`Zuletzt gehört`, date(u.last, true)); add(T`Erstmals gehört`, date(c.first));
  add(T`Begegnungen`, c.days === 1 ? T`${num(c.meets)} an 1 Tag` : T`${num(c.meets)} an ${num(c.days)} Tagen`); add(T`Pakete`, num(c.packets));
  add(T`Signal`, T`${dbm(u.rssi)}, bestes ${dbm(c.best)}`);
  if (c.track_m > 20) add(T`Spur`, `${Math.max(1, Math.round(c.track_s / 60))} min, ${c.track_m < 1000 ? Math.round(c.track_m) + ' m' : dec(c.track_m / 1000) + ' km'}`);
  if (S.home && u.lat != null) { const d = L.latLng(S.home).distanceTo([u.lat, u.lon]); add(T`Entfernung`, d < 1000 ? Math.round(d) + ' m' : dec(d / 1000) + ' km'); }
  if (c.group === 'ampel') { add(T`Kreuzungs-ID`, c.key.slice(2).replace('-', ' / ')); add(T`Bezeichnung`, x.kreuzung); add(T`Stations-ID`, x.station); }
  if (u.lat != null) add(T`Position`, T`${dec(u.lat, 5)} N, ${dec(u.lon, 5)} O`);
  add(T`Nachrichten`, c.msgs.map(tr).join(', '));
  if (x.strasse) add(T`Name aus`, 'OpenStreetMap');
  const g = l?.light ? Object.entries(l.light.groups) : [];
  el.innerHTML = `<div><button type="button" class="btn" id="back">${T`Zurück zur Liste`}</button></div>
  <div><h1>${esc(c.comment || tr(c.title))}</h1><p style="margin-top:5px;${u.fresh ? 'color:var(--good);font-weight:500' : 'color:var(--mut)'}">${u.fresh ? T`Aktuell` + (u.speed != null && u.group !== 'ampel' ? `, ${u.speed} km/h` : '') : T`Grau: derzeit nicht zu hören`}</p></div>
  <dl>${rows.join('')}</dl>
  <form id="cf" class="field"><label class="field">${T`Kommentar`}<textarea id="ct" rows="2" maxlength="300" placeholder="${T`z. B. Autobus der Linie 29A`}">${esc(c.comment)}</textarea></label><button class="btn">${T`Kommentar speichern`}</button></form>
  ${c.group === 'auto' ? `<p class="muted" style="font-size:14px">${T`Autos wechseln regelmäßig ihre Kennung. Der Kommentar gehört daher zu dieser einen Fahrt.`}</p>` : ''}
  ${g.length ? `<div class="sect"><h2>${T`Signalgruppen`}</h2>${g.map(([k, v]) => `<label class="check"><input type="radio" name="sg" value="${k}" ${+k === l.light.main ? 'checked' : ''}>${lampSvg(v.s, 14, 34)}<span style="flex:1">${T`Gruppe ${k}: ${WORD[v.s]}`}</span><small>${v.rest != null ? v.rest + ' s' : ''}</small></label>`).join('')}<small>${T`Die gewählte Gruppe steht auf der Karte. Ab Zoomstufe 17 erscheinen alle Haltelinien.`}</small></div>` : ''}
  ${c.all_ids.length ? `<div class="sect"><h2>${c.all_ids.length === 1 ? T`Eine Identität auf dieser Fahrt` : c.group === 'auto' ? T`${c.all_ids.length} Identitäten auf dieser Fahrt` : T`${c.all_ids.length} Identitäten`}</h2><ol class="ids">${c.all_ids.slice(0, 30).map(i => `<li><div><b style="font-weight:500">ID ${i.id}</b><small>${T`${clock(i.from)} bis ${clock(i.to)}`}</small></div><small>MAC ${esc(i.mac)}</small></li>`).join('')}</ol>${(x.wechsel || []).slice(-1).map(w => `<p style="font-size:14px">${T`Wechsel um ${clock(w.t, true)}: ${dec(w.pause)} s Pause, ${dec(w.abstand)} m Abweichung vom erwarteten Ort, gleiche Richtung und Maße.`}</p><button type="button" class="btn" id="split">${T`Zuordnung trennen`}</button>`).join('')}</div>` : ''}
  <button type="button" class="btn bad" id="del">${T`Eintrag löschen`}</button>`;
  $('#back').onclick = () => { unpick(); side(true); if (mode === 'all') drawAll(); };
  $('#cf').onsubmit = run(async e => { e.preventDefault(); await api('comment', { key: c.key, text: $('#ct').value }); toast(T`Kommentar gespeichert.`); await pick(c.key); if (mode === 'all') loadAll(); });
  const sp = $('#split'); if (sp) sp.onclick = run(async () => { await api('split', { key: c.key }); toast(T`Getrennt. Beide Fahrzeuge stehen jetzt einzeln in der Liste.`); await pick(c.key); });
  $$('input[name=sg]').forEach(r => r.onchange = run(() => api('main_light', { key: c.key, group: +r.value })));
  let sure; $('#del').onclick = run(async e => { if (!sure) { sure = 1; e.target.textContent = T`Wirklich löschen?`; return; } await api('remove', { key: c.key }); unpick(); side(true); if (mode === 'all') loadAll(); });
}

// ---------------------------------------------------------------- Seiten
const page = () => (location.hash.slice(1).split('?')[0] || 'karte');
const P = {};
function show(html, grey) { const p = $('#page'); p.className = grey ? 'grey' : ''; p.innerHTML = html; p.scrollTop = 0; return p; }
async function route() {
  const n = page(); pageNo++;
  $$('nav a').forEach(a => { const on = a.hash.slice(1) === ({ import: 'kontakte', aufraeumen: 'kontakte', muster: 'statistik' }[n] || n); a.classList.toggle('on', on); on ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'); });
  $('#page-karte').hidden = n !== 'karte'; $('#page').hidden = n === 'karte';
  if (n === 'karte') { map.invalidateSize(); drawLive(); side(true); if (mode === 'all') loadAll(); }
  else await run(P[n] || P.kontakte)();
}
window.addEventListener('hashchange', route);

let K = { text: '', group: '', days: 0, older: 0, sort: 'last', limit: 300 };
P.kontakte = async () => {
  show(`<div class="stack"><div class="row"><div class="grow"><h1>${T`Kontakte`}</h1><p class="muted" id="k-n"></p></div><a class="btn pri" href="#import">${T`CSV importieren`}</a><button type="button" class="btn" id="k-ex">${T`CSV exportieren`}</button><a class="btn" href="#aufraeumen">${T`Aufräumen`}</a></div>
  <div class="row"><input type="search" id="k-t" class="grow" aria-label="${T`Kontakte durchsuchen`}" placeholder="${T`Name, ID, Straße oder Kommentar suchen`}" value="${esc(K.text)}"><select id="k-g" aria-label="${T`Art`}"></select><select id="k-d" aria-label="${T`Zeitraum`}">${times(K)}</select><select id="k-s" aria-label="${T`Sortierung`}"><option value="last">${T`Neueste zuerst`}</option><option value="meets">${T`Häufigste zuerst`}</option><option value="name">${T`Nach Name`}</option><option value="best">${T`Bestes Signal zuerst`}</option></select><button type="button" class="btn" id="k-m">${T`Treffer auf der Karte zeigen`}</button></div>
  <div class="scroll"><table style="min-width:1000px"><thead><tr><th style="width:12%">${T`Art`}</th><th style="width:22%">${T`Name`}</th><th style="width:22%">${T`Kommentar`}</th><th style="width:9%">${T`Status`}</th><th style="width:16%">${T`Zuletzt gehört`}</th><th style="width:10%">${T`Begegnungen`}</th><th style="width:9%">${T`Signal`}</th></tr></thead><tbody></tbody></table></div><p id="k-more"></p></div>`);
  $('#k-s').value = K.sort;
  const load = run(async () => {
    const r = await api('search', K); if (page() !== 'kontakte') return;
    $('#k-n').textContent = T`${num(r.n)} ${r.n === 1 ? T`Eintrag` : T`Einträge`} in ${r.file.split('/').pop()}`;
    $('#k-g').innerHTML = `<option value="">${T`Alle Arten`}</option>` + r.groups.map(g => `<option value="${g.id}" ${g.id === K.group ? 'selected' : ''}>${esc(tr(g.name))}</option>`).join('');
    $('#page tbody').innerHTML = r.rows.map(c => `<tr data-key="${esc(c.key)}" tabindex="0"><td>${esc(tr(c.kind))}</td><th scope="row">${esc(c.station && c.title === c.kind ? 'ID ' + c.station : tr(c.title))}${c.ids > 1 ? ` <small>(+${c.ids - 1})</small>` : ''}</th><td>${esc(c.comment)}</td><td><span class="st"><i class="dot ${c.fresh ? 'aktuell' : ''}"></i>${c.fresh ? T`Aktuell` : T`Früher`}</span></td><td>${date(c.last, true)}</td><td>${num(c.meets)}</td><td>${dbm(c.rssi)}</td></tr>`).join('') || `<tr><td colspan="7">${T`Nichts gefunden.`}</td></tr>`;
    $('#k-more').innerHTML = r.n > r.rows.length ? `<button type="button" class="btn">${T`Mehr anzeigen`}</button>` : '';
    const b = $('#k-more button'); if (b) b.onclick = () => { K.limit += 500; load(); };
    $$('#page tr[data-key]').forEach(t => { t.onclick = () => pick(t.dataset.key, true); t.onkeydown = e => e.key === 'Enter' && t.onclick(); });
  });
  let t; $('#k-t').oninput = e => { K.text = e.target.value; clearTimeout(t); t = setTimeout(load, 250); };
  $('#k-g').onchange = e => { K.group = e.target.value; load(); };
  $('#k-d').onchange = e => { setTime(K, e.target.value); load(); };
  $('#k-s').onchange = e => { K.sort = e.target.value; load(); };
  $('#k-ex').onclick = run(async () => toast(T`Gespeichert: ${(await api('export')).file}`));
  $('#k-m').onclick = () => { filter = { groups: K.group ? new Set([K.group]) : null, days: K.days, older: K.older, text: K.text }; unpick(); location.hash = '#karte'; setMode('all'); setTimeout(() => fit(all.rows), 600); };
  await load();
};
P.import = async () => {
  const p = show(`<div class="card"><h1>${T`CSV importieren`}</h1><p>${T`Wähle eine Kontaktdatei von wuff's v2x probe, zum Beispiel von einem anderen Rechner oder später vom Android-Telefon. Vorher siehst du, was sich ändert.`}</p><div class="row"><label class="btn pri">${T`Datei wählen`}<input type="file" id="i-f" accept=".csv,text/csv" style="position:absolute;width:1px;height:1px;opacity:0"></label><a class="btn" href="#kontakte">${T`Abbrechen`}</a></div><div id="i-r"></div></div>`, true);
  $('#i-f').onchange = run(async e => {
    const f = e.target.files[0]; if (!f) return;
    const r = await api('import_check', { text: await f.text() }), ok = r.new + r.known, ein = n => n === 1;
    $('#i-r').innerHTML = `<p style="margin-bottom:14px"><b style="font-weight:500">${esc(f.name)}</b> ${T`mit ${num(r.rows)} Einträgen`}${r.first ? T`, gehört vom ${dmy(r.first)} bis ${dmy(r.last)}` : ''}</p>
    <div class="num"><strong>${num(r.new)}</strong><div>${T`neue Kontakte`}<br><small>${T`Werden hinzugefügt.`}</small></div></div><div class="num"><strong>${num(r.known)}</strong><div>${T`schon bekannt`}<br><small>${T`Werden zusammengeführt. Dieselbe Datei zweimal einzulesen zählt nichts doppelt.`}</small></div></div><div class="num"><strong>${num(r.bad_n)}</strong><div>${T`fehlerhafte Zeilen`}<br><small>${r.bad_n ? T`Werden übersprungen: ${r.bad.slice(0, 8).map(b => T`Zeile ${b[0]} (${esc(tr(b[1]))})`).join(', ') + (r.bad_n > 8 ? ' …' : '')}` : T`Alles lesbar.`}</small></div></div>
    <label class="check" style="margin:12px 0"><input type="checkbox" id="i-b" checked>${T`Vorher eine Sicherung der bisherigen Datei anlegen`}</label><button type="button" class="btn pri" id="i-go" ${ok ? '' : 'disabled'}>${T`${num(ok)} ${ein(ok) ? T`Eintrag` : T`Einträge`} übernehmen`}</button>`;
    $('#i-go').onclick = run(async ev => { ev.target.disabled = true; const x = await api('import_apply', { id: r.id, backup: $('#i-b').checked }); toast(T`${num(x.n)} ${ein(x.n) ? T`Eintrag` : T`Einträge`} übernommen.`); location.hash = '#kontakte'; });
  });
};
P.aufraeumen = async () => {
  const G = [['auto', T`Autos`], ['oeffi', T`Straßenbahnen und Busse`], ['einsatz', T`Einsatzfahrzeuge`], ['ampel', T`Ampeln`], ['sender', T`Sender am Straßenrand`], ['warnung', T`Baustellen und Warnungen`], ['andere', T`Andere`]];
  show(`<div class="card"><h1>${T`Alte Einträge aufräumen`}</h1><label class="row" style="font-size:17px">${T`Zuletzt gehört vor mehr als`}<input type="number" id="c-d" value="14" min="1" style="width:90px">${T`Tagen`}</label>
  <div style="border:solid var(--l1);border-width:1px 0;padding:6px 0">${G.map(([g, n]) => `<label class="check"><input type="checkbox" class="c-g" value="${g}" ${g === 'auto' ? 'checked' : ''}><span style="flex:1">${n}</span><small data-n="${g}"></small></label>`).join('')}</div>
  <label class="check"><input type="checkbox" id="c-k" checked><span style="flex:1">${T`Einträge mit Kommentar immer behalten`}</span><small id="c-kn"></small></label><div class="box" id="c-r"></div>
  <div class="row"><button type="button" class="btn" id="c-show">${T`Nur anzeigen`}</button><button type="button" class="btn bad" id="c-del" style="margin-right:auto">${T`Ohne Sicherung löschen`}</button><button type="button" class="btn pri" id="c-go">${T`Sichern und entfernen`}</button></div></div>`, true);
  const arg = mode => ({ days: +$('#c-d').value, groups: $$('.c-g:checked').map(x => x.value), keep: $('#c-k').checked, mode });
  const count = run(async () => {
    if (!(+$('#c-d').value > 0)) { $('#c-r').textContent = T`Bitte eine Anzahl Tage eingeben.`; return; }
    const r = await api('cleanup', arg('zaehlen')); if (page() !== 'aufraeumen') return;
    $$('[data-n]').forEach(e => e.textContent = T`${num(r.per[e.dataset.n])} betroffen`);
    $('#c-kn').textContent = r.kept ? T`${num(r.kept)} bleiben` : '';
    $('#c-r').innerHTML = r.hit ? `<b>${T`${num(r.hit)} von ${num(r.total)} Einträgen werden entfernt.`}</b><br>${T`„Sichern“ legt sie in eine eigene CSV-Datei, die du später wieder importieren kannst. Die Statistik behält die Zahlen.`}` : T`Mit diesen Einstellungen ist nichts zu entfernen.`;
    $('#c-go').disabled = $('#c-del').disabled = !r.hit;
  });
  $$('.c-g,#c-k').forEach(e => e.onchange = count); $('#c-d').oninput = count;
  $('#c-show').onclick = () => { const g = $$('.c-g:checked').map(x => x.value); K = { ...K, text: '', group: g.length === 1 ? g[0] : '', days: 0, older: +$('#c-d').value }; location.hash = '#kontakte'; };
  const done = mode => run(async () => { const r = await api('cleanup', arg(mode)); toast(`${T`${num(r.hit)} Einträge entfernt.`}${r.file ? ' ' + T`Sicherung: ${r.file}` : ''}`); count(); });
  $('#c-go').onclick = done('sichern');
  let sure; $('#c-del').onclick = e => { if (!sure) { sure = 1; e.target.textContent = T`Endgültig löschen?`; setTimeout(() => { sure = 0; if (e.target.isConnected) e.target.textContent = T`Ohne Sicherung löschen`; }, 5000); return; } sure = 0; e.target.textContent = T`Ohne Sicherung löschen`; done('loeschen')(); };
  await count();
};
let statDays = 0;
const statHead = (h, p, on) => `<div class="row"><div class="grow"><h1>${h}</h1><p class="muted">${p}</p></div><div class="seg"><button type="button" class="${on ? '' : 'on'}" data-go="statistik">${T`Übersicht`}</button><button type="button" class="${on ? 'on' : ''}" data-go="muster">${T`Fahrzeugmuster`}</button></div><select id="s-d" aria-label="${T`Zeitraum`}"><option value="0">${T`Seit Beginn`}</option><option value="1">${T`Letzte 24 Stunden`}</option><option value="7">${T`Letzte 7 Tage`}</option><option value="30">${T`Letzte 30 Tage`}</option></select></div>`;
function statWire(fn) { $$('[data-go]').forEach(b => b.onclick = () => location.hash = '#' + b.dataset.go); const s = $('#s-d'); s.value = statDays; s.onchange = () => { statDays = +s.value; run(fn)(); }; }
P.statistik = async () => {
  const r = await api('stats', { days: statDays }), mx = Math.max(1, ...r.kinds.map(k => k.n)), mh = Math.max(1, ...r.hours), top2 = [...r.hours].sort((a, b) => b - a)[0];
  show(`<div class="stack">${statHead(T`Statistik`, T`Eine Begegnung endet, wenn 5 Minuten lang nichts mehr zu hören ist.`, 0)}
  ${r.kinds.length ? `<div class="charts"><section style="flex:1 1 480px;min-width:0"><h2 style="margin-bottom:14px">${T`Kontakte nach Art`}</h2>${r.kinds.map(k => `<div class="hb" title="${T`${esc(tr(k.name))}: ${num(k.n)} Kontakte, ${num(k.meets)} Begegnungen`}"><span>${esc(tr(k.name))}</span><span><span><i style="width:${k.n / mx * 82}%"></i>${num(k.n)}</span></span></div>`).join('')}</section>
  <section style="flex:1 1 560px;min-width:0"><h2 style="margin-bottom:6px">${T`Begegnungen nach Uhrzeit`}</h2><div class="vb">${r.hours.map((v, h) => `<div title="${T`${h} bis ${h + 1} Uhr: ${num(v)} Begegnungen`}"><span>${v && v === top2 ? num(v) : ''}</span><i style="height:${v / mh * 186}px"></i></div>`).join('')}</div><div class="ax">${r.hours.map((_, h) => `<span>${h % 3 ? '' : h}</span>`).join('')}</div></section></div>
  <section><h2 style="margin-bottom:12px">${T`Am öftesten begegnet`}</h2><div class="scroll"><table style="min-width:760px"><thead><tr><th>${T`Name`}</th><th>${T`Art`}</th><th>${T`Begegnungen`}</th><th>${T`An Tagen`}</th><th>${T`Bestes Signal`}</th></tr></thead><tbody>${r.top.map(c => `<tr data-key="${esc(c.key)}" tabindex="0"><th scope="row">${esc(c.comment || tr(c.title))}</th><td>${esc(tr(c.kind))}</td><td>${num(c.meets)}</td><td>${num(c.days)}</td><td>${dbm(c.best)}</td></tr>`).join('')}</tbody></table></div></section>` : `<p>${T`In diesem Zeitraum wurde noch nichts empfangen.`}</p>`}</div>`);
  statWire(P.statistik); $$('#page tr[data-key]').forEach(t => { t.onclick = () => pick(t.dataset.key, true); t.onkeydown = e => e.key === 'Enter' && t.onclick(); });
};
let feats = null;
P.muster = async () => {
  const r = await api('patterns', { days: statDays, features: feats || [] }), on = r.features.filter(f => f.on);
  const W = { wahrscheinlich: T`Wahrscheinlich`, mehrere: T`Mehrere möglich`, offen: T`Offen`, eigene: T`Von dir benannt` }, H = { aussteller: T`Aussteller`, masse: T`Länge × Breite`, version: T`Version`, takt: T`Pakete je Sekunde`, felder: T`Zusatzfelder` };
  const val = (f, v) => !v ? T`unbekannt` : f === 'aussteller' ? '…' + v : f === 'masse' ? v.split('×').map(x => dec(x)).join(' × ') + ' m' : tr(v).replaceAll(',', ', ');
  show(`<div class="stack">${statHead(T`Fahrzeugmuster`, T`${num(r.n)} Autos, nach gleichen technischen Merkmalen gruppiert`, 1)}
  <fieldset style="margin:0;padding:0;border:0" class="row"><legend style="font-weight:700">${T`Merkmale vergleichen`}</legend>${r.features.map(f => `<label class="check" style="margin-right:14px"><input type="checkbox" value="${f.id}" ${f.on ? 'checked' : ''}>${esc(tr(f.name))}</label>`).join('')}</fieldset>
  ${r.rows.length ? `<div class="scroll"><table style="min-width:980px"><thead><tr><th>${T`Muster`}</th>${on.map(f => `<th>${H[f.id]}</th>`).join('')}<th>${T`Autos`}</th><th>${T`Mögliche Zuordnung`}</th><th>${T`Sicherheit`}</th><th>${T`Eigener Name`}</th></tr></thead><tbody>${r.rows.map((m, i) => `<tr><th scope="row">${i + 1}</th>${on.map(f => `<td>${esc(val(f.id, m.values[f.id]))}</td>`).join('')}<td>${num(m.n)}</td><td>${esc(m.sure === 'eigene' ? m.text : model(m.text))}</td><td><span class="st"><i class="dot ${m.sure}"></i>${W[m.sure]}</span></td><td><form data-id="${esc(m.id)}" class="row" style="flex-wrap:nowrap;gap:6px"><input type="text" aria-label="${T`Eigener Name für Muster ${i + 1}`}" maxlength="60" style="width:150px" value="${m.sure === 'eigene' ? esc(m.text) : ''}"><button class="btn" style="padding:0 12px">${T`Speichern`}</button></form></td></tr>`).join('')}</tbody></table></div>` : `<p>${T`Noch keine Autos empfangen.`}</p>`}
  <div class="charts"><section style="flex:1 1 420px"><h2 style="margin-bottom:8px">${T`Woher die Zuordnung kommt`}</h2><p>${T`Aus Länge und Breite, verglichen mit ungefähren Maßen der VW- und Cupra-Modelle, die laut OpenTrafficMap mit 802.11p senden. Das ist eine Vermutung, kein Nachweis. Der Aussteller des Zertifikats zeigt, welche Autos aus derselben Quelle stammen.`}</p></section><section style="flex:1 1 420px"><h2 style="margin-bottom:8px">${T`Was das Werkzeug nicht tut`}</h2><p>${T`Es ordnet Gruppen zu, keine einzelnen Autos. Ein Auto wird an einem anderen Tag nicht wiedererkannt.`}</p></section></div></div>`);
  statWire(P.muster);
  $$('#page fieldset input').forEach(i => i.onchange = () => { feats = $$('#page fieldset input:checked').map(x => x.value); run(P.muster)(); });
  $$('#page form').forEach(f => f.onsubmit = run(async e => { e.preventDefault(); await api('pattern_name', { id: f.dataset.id, text: $('input', f).value }); toast(T`Gespeichert. Der Name gilt für die ganze Gruppe.`); await P.muster(); }));
};
P.verbinden = async () => {
  const me = pageNo, o = await api('options');
  show(`<div class="card"><div><h1>${T`Empfänger verbinden`}</h1><p style="margin-top:8px">${T`Der ESP32-C5 meldet sich über Bluetooth als „v2x probe“. Über die Buchse „USB“ geht es auch mit Kabel, dann hört er durchgehend. Mit Bluetooth wechselt er zwischen Lauschen und Übertragen und verpasst daher einen Teil.`}</p></div>
  <div id="v-now" class="box"></div><div id="v-l"><p class="muted">${T`Suche läuft …`}</p></div><div class="row"><button type="button" class="btn" id="v-s">${T`Neu suchen`}</button><button type="button" class="btn" id="v-off">${T`Verbindung trennen`}</button></div>
  <label class="check"><input type="checkbox" id="v-a" ${o.auto ? 'checked' : ''}>${T`Beim Start automatisch verbinden`}</label>
  <div class="sect"><h2>${T`Weitergabe an OpenTrafficMap`}</h2><p>${T`Ein und aus mit dem Schalter oben rechts. Eine Anmeldung ist zum Senden nicht nötig.`}</p><div class="box" id="v-otm" role="status"></div><div class="row" id="v-nodeb" hidden><span>${T`Kennung deines Empfängers:`} <b id="v-node" style="user-select:all"></b></span><button type="button" class="btn" id="v-copy">${T`Kopieren`}</button></div><form id="v-nn" class="row" style="align-items:flex-end"><label class="field">${T`Node-Name (nur wenn vom Verein vergeben)`}<input type="text" id="v-nni" maxlength="40" autocomplete="off" spellcheck="false" placeholder="${T`leer = Kennung`}" value="${esc(o.node_name)}"></label><button class="btn">${T`Speichern`}</button></form><p>${T`Dein Empfänger selbst erscheint dort erst auf der Karte, wenn der Verein ihn freigeschaltet hat. Schicke ihm dafür die Kennung per E-Mail an die Adresse im Impressum von wiki.opentrafficmap.org. Mit den Zugangsdaten, die du bekommst, kannst du dort „Show on map“ einschalten, Koordinaten eintragen und deine angekommenen Nachrichten ansehen.`}</p></div>
  <div class="sect"><h2>${T`Eigener Standort`}</h2><p>${T`Der Empfänger hat kein GPS. Mit einem Standort zeigt das Programm Entfernungen. Er bleibt auf diesem Rechner.`}</p><div class="row"><button type="button" class="btn" id="v-h">${T`Auf der Karte wählen`}</button>${o.home ? `<button type="button" class="btn" id="v-hx">${T`Standort löschen`}</button>` : ''}</div></div>
  <div class="sect"><h2>${T`Leuchte am Modul`}</h2><p>${T`Grün bis Türkis heißt verbunden, Blau heißt wartet, kurz Rot heißt Paket empfangen.`}</p><div class="row" id="v-led"><button type="button" class="btn" data-k="1">${T`Farbprobe`}</button><button type="button" class="btn" data-k="0">${T`Ausschalten`}</button></div><div class="box" id="v-ledm" role="status" hidden></div><label class="field" style="max-width:360px">${T`Helligkeit im Betrieb`}<input type="range" id="v-hell" min="1" max="100" value="25"></label><p class="muted" id="v-ledt"></p></div>
  <div class="sect"><h2>${T`Firmware aufspielen`}</h2><p>${T`Einmal nötig, bevor der ESP32-C5 empfangen kann. Stecke ihn per USB-Kabel an. Was vorher auf dem Gerät war, wird überschrieben.`}</p><div id="v-f"></div></div></div>`, true);
  const now = () => { const e = $('#v-now'); if (e) e.innerHTML = `<span class="st"><i class="dot ${S.link}"></i>${S.fw ? T`${esc(tr(S.link_text))}, Firmware ${esc(S.fw)}` : esc(tr(S.link_text))}</span>`;
    const ot = $('#v-otm'); if (ot) ot.textContent = !S.otm ? T`Ausgeschaltet.` : S.otm_acked ? `${T`Der Server hat die Anmeldung um ${clock(S.otm_acked)} Uhr bestätigt. Seither gesendet: ${S.otm_sent === 1 ? T`${num(S.otm_sent)} Paket` : T`${num(S.otm_sent)} Pakete`}.`}${S.otm_ready ? '' : ' ' + T`Derzeit getrennt: ${tr(S.otm_why)}`}` : tr(S.otm_why) || tr(S.otm_text) + ' …';
    $('#v-nodeb').hidden = !S.node; $('#v-node').textContent = S.node || '';
    const can = S.link === 'da' && S.led != null; $$('#v-led button').forEach(b => { b.disabled = !can; });
    const hl = $('#v-hell'); if (hl) { hl.disabled = !can || S.led_level == null; if (S.led_level != null && document.activeElement !== hl) hl.value = S.led_level; }
    const t = $('#v-ledt'); if (t) t.textContent = can ? '' : S.link === 'da' ? T`Dafür braucht das Modul die neue Firmware, siehe unten.` : T`Dafür muss das Modul verbunden sein.`; }; now(); P.verbinden.tick = now;
  const flashUi = ports => { $('#v-f').innerHTML = ports.length ? `<div class="row"><select id="v-p" aria-label="${T`Anschluss`}">${ports.map(p => `<option value="${esc(p.port)}">${esc(tr(p.name))} (${esc(p.port)})</option>`).join('')}</select><button type="button" class="btn" id="v-go" ${o.firmware ? '' : 'disabled'}>${T`Firmware aufspielen`}</button></div><pre id="v-log" hidden></pre>` : `<p class="muted">${T`Kein ESP32 an USB gefunden. Anstecken und „Neu suchen“ drücken.`}</p>`; const b = $('#v-go'); if (b) b.onclick = flash; };
  const scan = run(async () => {
    $('#v-l').innerHTML = `<p class="muted">${T`Suche läuft, das dauert ein paar Sekunden …`}</p>`; $('#v-s').disabled = true;
    const r = await api('scan'); if (me !== pageNo) return;
    $('#v-s').disabled = false;
    const d = [...r.ble.map(b => [`v2x probe`, `Bluetooth, ${dbm(b.rssi)}, ${b.address}`, 'ble', b.address]), ...r.usb.filter(u => u.data).map(u => ['ESP32-C5', T`USB-Kabel, ${u.port}`, 'usb', u.port])];
    $('#v-l').innerHTML = (d.map(x => `<div class="dev"><div><b>${x[0]}</b><br><small>${esc(x[1])}</small></div><button type="button" class="btn pri" data-h="${x[2]}" data-a="${esc(x[3])}">${T`Verbinden`}</button></div>`).join('') || `<p>${T`Nichts gefunden. Hat der Empfänger Strom und leuchtet er blau?`}</p>`) + (r.error ? `<p class="muted">${esc(tr(r.error))}</p>` : '');
    $$('#v-l button').forEach(b => b.onclick = run(async () => { await api('connect', { how: b.dataset.h, address: b.dataset.a }); location.hash = '#karte'; }));
    flashUi(r.usb);
  });
  const flash = run(async () => {
    await api('flash', { port: $('#v-p').value }); $('#v-go').disabled = true; const l = $('#v-log'); l.hidden = false;
    for (; ;) { await new Promise(r => setTimeout(r, 500)); const f = await api('flash_state'); if (me !== pageNo) return; l.textContent = f.log.replace(/\r/g, '\n'); l.scrollTop = 1e6; if (!f.run) { $('#v-go').disabled = false; toast(f.ok ? T`Fertig. Der Empfänger startet neu und leuchtet schwach blau.` : T`Das hat nicht geklappt. Halte BOOT gedrückt, tippe auf REST (Neustart) und versuche es nochmals.`); return; } }
  });
  const say = t => { const e = $('#v-ledm'); if (e) { e.hidden = false; e.textContent = t; } };
  const until = async (ok, s) => { for (let i = 0; i < s * 5; i++) { if (me !== pageNo) return false; if (ok()) return true; await new Promise(r => setTimeout(r, 200)); } return ok(); };
  const crash = up => S.up != null && up != null && S.up < up ? ' ' + T`Das Modul ist dabei neu gestartet.` : '';
  $$('#v-led button').forEach(b => b.onclick = run(async () => {
    const k = +b.dataset.k, up = S.up; await api('led', { on: !!k });
    say(await until(() => S.led === k, 6) ? k ? T`Das Modul bestätigt. Es zeigt Rot, Grün, Blau und leuchtet dann normal weiter.` : T`Das Modul bestätigt: Leuchte aus. Mit „Farbprobe“ schaltest du sie wieder ein.` : `${T`Keine Bestätigung vom Modul.`}${crash(up)}`);
  }));
  $('#v-hell').onchange = run(async e => { await api('led', { level: +e.target.value }); e.target.blur(); });
  $('#v-nn').onsubmit = run(async e => { e.preventDefault(); const v = $('#v-nni').value.trim(); await api('node_name', { name: v }); toast(v ? T`Gesendet wird jetzt als „${v}“.` : T`Gesendet wird jetzt mit der Kennung.`); });
  $('#v-copy').onclick = run(async () => { try { await navigator.clipboard.writeText(S.node); toast(T`Kennung kopiert.`); } catch { getSelection().selectAllChildren($('#v-node')); toast(T`Markiert. Mit Strg+C kopieren.`); } });
  $('#v-s').onclick = scan; $('#v-off').onclick = run(() => api('disconnect'));
  $('#v-a').onchange = run(e => api('settings', { auto: e.target.checked }));
  $('#v-h').onclick = () => { unpick(); location.hash = '#karte'; const h = $('#maphint'); h.textContent = T`Klicke auf deinen Standort`; h.hidden = false; map.once('click', run(async e => { h.hidden = true; await api('settings', { home: [e.latlng.lat, e.latlng.lng] }); S.home = [e.latlng.lat, e.latlng.lng]; drawHome(); toast(T`Standort gesetzt.`); })); };
  const hx = $('#v-hx'); if (hx) hx.onclick = run(async () => { await api('settings', { home: null }); S.home = null; drawHome(); hx.remove(); });
  flashUi(o.ports);
  if (S.mode === 'normal' && S.link !== 'da') scan(); else $('#v-l').innerHTML = '';
};
P.info = async () => {
  const o = await api('options');
  show(`<div class="charts" style="max-width:1040px;margin:16px auto"><section style="flex:1 1 320px;display:flex;flex-direction:column;gap:14px"><img src="icon.svg" width="88" height="88" alt=""><h1 style="font-size:34px">wuff's v2x probe</h1><p style="font-size:17px">${T`Version ${esc(o.version)}`}<br>© 2026 Christian Wolf</p><p>${T`Projekt auf GitHub`}: <a href="https://github.com/wwwuff/v2x-probe" target="_blank" rel="noopener">github.com/wwwuff/v2x-probe</a><br>${T`Weitere Projekte`}: <a href="https://github.com/wwwuff" target="_blank" rel="noopener">github.com/wwwuff</a></p><p>${T`Zeigt, was Ampeln, Straßenbahnen und Autos in der Umgebung auf 5,9 GHz aussenden. Das Programm empfängt nur und sendet nichts auf diesem Band.`}</p><div class="row"><button type="button" class="btn" id="n-f">${T`Ordner mit den Dateien öffnen`}</button></div><p class="muted" style="font-size:14px;overflow-wrap:anywhere">${esc(o.folder)}</p></section>
  <section style="flex:1 1 460px;display:flex;flex-direction:column;gap:16px"><h2>${T`Quelloffen`}</h2><dl><dt>${T`Lizenz`}</dt><dd>${T`GPL-3.0 oder neuer, ohne Gewähr`}</dd><dt>${T`Kartendaten`}</dt><dd>${T`© OpenStreetMap-Mitwirkende, ODbL`}</dd><dt>${T`Karte`}</dt><dd>Leaflet (BSD-2-Clause)</dd><dt>${T`Dekoder`}</dt><dd>${T`pycrate (LGPL-2.1), Nachrichten nach ETSI`}</dd><dt>${T`Aufspielen`}</dt><dd>${T`esptool von Espressif (GPL-2.0 oder neuer)`}</dd><dt>${T`Vorarbeit`}</dt><dd>${T`OpenTrafficMap hat gezeigt, wie der ESP32-C5 auf 802.11p hört`}</dd></dl>
  <h2>${T`Was wohin geht`}</h2><p>${T`Kontakte, Kommentare und eigener Standort bleiben in Dateien auf diesem Rechner. Ins Netz geht nur:`}</p><dl><dt>${T`Kartenbilder`}</dt><dd>${T`vom Server von OpenStreetMap, je nach Ausschnitt`}</dd><dt>${T`Straßennamen`}</dt><dd>${T`Position von Ampeln und festen Sendern an OpenStreetMap, nie von Fahrzeugen`}</dd><dt>OpenTrafficMap</dt><dd>${T`nur bei eingeschaltetem Schalter: die empfangenen Pakete und die Kennung des Empfängers`}</dd></dl>
  <h2>${T`Einstellungen`}</h2><div><label class="field" style="max-width:300px;margin-bottom:12px">Sprache / Language / Langue<select id="n-l"><option value="system">${T`Wie Ubuntu eingestellt`}</option><option value="de" lang="de">Deutsch</option><option value="en" lang="en">English</option><option value="fr" lang="fr">Français</option></select></label><label class="field" style="max-width:300px;margin-bottom:8px">${T`Design`}<select id="n-d"><option value="system">${T`Wie Ubuntu eingestellt`}</option><option value="hell">${T`Hell`}</option><option value="dunkel">${T`Dunkel`}</option></select></label><label class="check"><input type="checkbox" data-s="names" ${o.names ? 'checked' : ''}>${T`Straßennamen für Ampeln nachschlagen`}</label><label class="check"><input type="checkbox" data-s="record" ${o.record ? 'checked' : ''}>${T`Alle Pakete zusätzlich als Mitschnitt (.pcap) speichern`}</label></div></section></div>`);
  $('#n-l').value = o.lang; $('#n-l').onchange = run(async e => { await api('settings', { lang: e.target.value }); location.reload(); });
  $('#n-d').value = o.design; $('#n-d').onchange = run(async e => { await api('settings', { design: e.target.value }); setTimeout(poll, 150); });
  $('#n-f').onclick = run(() => api('open_folder'));
  $$('[data-s]').forEach(i => i.onchange = run(() => api('settings', { [i.dataset.s]: i.checked })));
};

// ---------------------------------------------------------------- Kopf und Takt
$('#otm').onclick = run(async () => { await api('otm', { on: !S.otm }); await poll(); });
$('#warn button').onclick = run(async () => { await api('dismiss'); $('#warn').hidden = true; });
const oldFw = () => S.link === 'da' && S.fw && S.fw_new && S.fw !== S.fw_new;
let homeSig = 'x', busy = false, n = 0;
async function poll() {
  if (busy) return; busy = true;
  try {
    const r = await fetch('/api/state'); if (!r.ok) throw 0; S = await r.json();
    $('#conn .dot').className = 'dot ' + S.link; $('#conn span').textContent = tr(S.link_text);
    const b = $('#otm'); b.setAttribute('aria-checked', S.otm); b.classList.toggle('wait', S.otm && !S.otm_ready); $('small', b).textContent = tr(S.otm_text); b.title = tr(S.otm_why) || '';
    $('#f-rate').textContent = T`${dec(S.rate, S.rate < 10 ? 1 : 0)} Pakete/s`; $('#f-total').textContent = T`Kontakte in der Datei: ${num(S.total)}`;
    $('#f-listen').textContent = S.listen != null ? T`Lauscht ${S.listen} % der Zeit` : '';
    $('#f-mode').textContent = S.mode === 'demo' ? T`Beispielbetrieb: alles erfunden, nichts wird gespeichert` : S.mode === 'pcap' ? T`Mitschnitt, wird nicht gespeichert` : S.otm && S.otm_sent ? T`An OpenTrafficMap gesendet: ${num(S.otm_sent)}` : '';
    $('#warn').hidden = !S.warning; $('#warn span').textContent = tr(S.warning);
    const look = { hell: 'hell', dunkel: 'dunkel' }[S.design] || (S.dark == null ? '' : S.dark ? 'dunkel' : 'hell');
    if (document.documentElement.dataset.design !== look) document.documentElement.dataset.design = look;
    const old = oldFw(); $('#fw').hidden = !old; if (old) $('#fw span').textContent = T`Auf dem Modul läuft noch Firmware ${S.fw}. Zum Programm gehört ${S.fw_new}.`;
    $('#f-fw').textContent = S.fw ? `Firmware ${S.fw}` : '';
    const h = JSON.stringify(S.home); if (h !== homeSig) { homeSig = h; drawHome(); }
    if (page() === 'karte') {
      if (picked && ++n % 3 === 0 && !(document.activeElement?.id === 'ct')) detail = await api('contact', { key: picked }).catch(() => (picked = null));
      drawLive(); side();
      if (mode === 'all' && n++ % 20 === 0) loadAll();
    } else if (page() === 'verbinden') P.verbinden.tick?.();
  } catch { $('#conn .dot').className = 'dot fehler'; $('#conn span').textContent = T`Programm antwortet nicht`; }
  busy = false;
}
// ---------------------------------------------------------------- Terminal: was gerade ueber die Leitung geht
let termN = 0, termBusy = false;
const SIGN = { tx: '>', rx: '<', paket: '<', fremd: '<', info: '#', fehler: '!' };
async function term() {
  if (termBusy || page() !== 'karte' || $('#t-top').getAttribute('aria-expanded') === 'false') return;
  termBusy = true;
  try {
    const r = await fetch('/api/log?' + termN); if (!r.ok) throw 0;
    const rows = await r.json(), out = $('#t-out');
    if (rows.length) {
      const stick = out.scrollHeight - out.scrollTop - out.clientHeight < 30;      // wer hochscrollt, liest in Ruhe
      const f = document.createDocumentFragment();
      for (const [n, t, k, raw] of rows) {
        const s = k === 'paket' ? raw.split(' ').map(w => TEXTE.dienst[w] ? tr(w) : w).join(' ') : k === 'rx' ? raw : tr(raw);
        const d = document.createElement('div'), p = k === 'paket' ? s.lastIndexOf(' | ') : -1; d.className = k;
        d.innerHTML = `<time>${clock(t, true)}</time> ${esc(SIGN[k])} ${esc(p < 0 ? s : s.slice(0, p))}${p < 0 ? '' : ` <small>${esc(s.slice(p + 3))}</small>`}`;
        f.append(d); termN = n;
      }
      out.append(f);
      while (out.childElementCount > 300) out.firstChild.remove();
      if (stick) out.scrollTop = out.scrollHeight;
    }
    $('#t-n').textContent = `${S.packets === 1 ? T`${num(S.packets)} Paket` : T`${num(S.packets)} Pakete`}`;
  } catch { }
  termBusy = false;
}
$('#t-top').onclick = e => {
  const b = e.currentTarget, open = b.getAttribute('aria-expanded') === 'false';
  b.setAttribute('aria-expanded', open); $('#t-out').hidden = !open; try { localStorage.term = open ? 1 : 0; } catch { }
};
try { if (localStorage.term === '0') $('#t-top').click(); } catch { }
setInterval(term, 300);

setMode('live'); route(); poll(); setInterval(poll, 1000);
