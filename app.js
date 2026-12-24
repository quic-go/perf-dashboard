'use strict';
{
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const fmtD = t => { const d = new Date(t); return d.getUTCDate() + ' ' + MON[d.getUTCMonth()]; };
const sorted = a => [...a].sort((x, y) => x - y);
const qt = (s, p) => { const k = (s.length - 1) * p, f = Math.floor(k), c = Math.ceil(k); return s[f] + (s[c] - s[f]) * (k - f); };
const med = a => a && a.length ? qt(sorted(a), .5) : NaN;
// a series entry is null (pairing not measured) or {v: [successful results], failed: count}
const vals = e => e && e.v && e.v.length ? e.v : null;
const mOf = e => { const v = vals(e); return v ? med(v) : NaN; };

const REPO = 'https://github.com/quic-go/quic-go';
const short = sha => sha.slice(0, 7);
const commitURL = sha => `${REPO}/commit/${sha}`;
const compareURL = (a, b) => `${REPO}/compare/${a}...${b}`;

/* ---------- implementations: lines, names and colours all follow from the series keys ---------- */
const QG = 'quic-go';
const NAMES = {'quic-go': 'quic-go', msquic: 'MsQuic', quicly: 'quicly'};
const KNOWN = ['msquic', 'quicly'];  // fixed colour slots; any other peer takes the next slot, in name order
const PAL = ['var(--p1)', 'var(--p2)', 'var(--p3)', 'var(--p4)', 'var(--p5)'];
const nameOf = id => NAMES[id] || id;
const split = key => key.split('<-');
const pairName = key => split(key).map(nameOf).join(' ← ');
let OTHERS = [];
function setPeers(d) {
  const ids = new Set();
  for (const T of Object.values(d.tests)) for (const k of Object.keys(T.series)) for (const id of split(k)) if (id !== QG && !KNOWN.includes(id)) ids.add(id);
  OTHERS = [...ids].sort();
}
const peerRank = id => id === QG ? -1 : KNOWN.includes(id) ? KNOWN.indexOf(id) : KNOWN.length + OTHERS.indexOf(id);
const colour = id => id === QG ? 'var(--qg)' : PAL[Math.max(0, peerRank(id)) % PAL.length];
// quic-go as client: quic-go ← P for every P; as server: P ← quic-go; plus P ← P for every peer as a dashed baseline
function linesFor(series, role) {
  const out = [];
  for (const k of Object.keys(series)) {
    const [c, s] = split(k);
    if (role === 'client' ? c === QG : s === QG) out.push({key: k, peer: role === 'client' ? s : c, base: false});
    else if (c === s) out.push({key: k, peer: c, base: true});
  }
  return out.sort((a, b) => a.base - b.base || peerRank(a.peer) - peerRank(b.peer));
}
const envLabel = (k, v) => k === 'machine' ? String(v) : (k === 'go' ? 'Go' : nameOf(k)) + ' ' + v;
const envRank = k => k === 'go' ? -2 : peerRank(k);

/* ---------- tests ---------- */
const TESTS = [
  {id: 'tput-short', title: 'Throughput, short RTT', unit: 'Gbit/s', f: v => v.toFixed(2), roles: ['receives', 'sends']},
  {id: 'tput-long', title: 'Throughput, long RTT', unit: 'Gbit/s', f: v => v.toFixed(2), roles: ['receives', 'sends']},
  {id: 'hs', title: 'Handshakes', unit: 'handshakes/s', f: v => Math.round(v).toLocaleString('en-US'), roles: null}
];
const fmtBytes = b => b >= 1e9 ? +(b / 1e9).toFixed(1) + ' GB' : b >= 1e6 ? +(b / 1e6).toFixed(1) + ' MB' : b + ' bytes';
function subtitle(T) {
  const r = T.regions, p = T.params, run = [...T.runs].reverse().find(Boolean);
  const what = p.download_bytes ? fmtBytes(p.download_bytes) + ' download'
    : p.concurrency ? `${p.concurrency} concurrent${p.duration_seconds ? ` for ${p.duration_seconds} s` : ''}`
    : p.duration_seconds ? `${p.duration_seconds} s download` : '';
  return [r.server && r.client ? (r.server === r.client ? r.server : r.server + ' → ' + r.client) : '', run && run.env.machine, what].filter(Boolean).join(' · ');
}

/* ---------- data.json, checked so that a bad build shows an error instead of a broken page ---------- */
let DATA = null;
const bad = m => { throw new Error(m); };
const isSha = s => typeof s === 'string' && /^[0-9a-f]{7,40}$/.test(s);
const isTime = s => typeof s === 'string' && Number.isFinite(Date.parse(s));
const isObj = o => o !== null && typeof o === 'object' && !Array.isArray(o);
function check(j) {
  if (!isObj(j)) bad('it is not an object');
  if (!Array.isArray(j.commits)) bad('"commits" must be an array');
  const n = j.commits.length;
  const commits = j.commits.map((c, i) => {
    if (!isObj(c)) bad(`commits[${i}] is not an object`);
    if (!isSha(c.sha)) bad(`commits[${i}]: "sha" is not a commit hash`);
    if (!isTime(c.date)) bad(`commits[${i}] (${short(c.sha)}) has no valid date`);
    const since = c.since ?? null;
    if (since !== null && !(Number.isInteger(since) && since > 0)) bad(`commits[${i}]: "since" must be a positive count or null`);
    return {sha: c.sha, subject: String(c.subject ?? ''), date: c.date, tag: c.tag ? String(c.tag) : null, since};
  });
  const tests = {};
  for (const t of TESTS) {
    const T = isObj(j.tests) ? j.tests[t.id] : null;
    if (T == null) continue;
    if (!isObj(T)) bad(`${t.id} is not an object`);
    const arr = (a, what) => Array.isArray(a) && a.length === n ? a : bad(`${t.id}: ${what} needs one entry per commit (${n})`);
    if (!isObj(T.series)) bad(`${t.id}: "series" is missing`);
    const runs = arr(T.runs, '"runs"').map((r, i) => {
      if (r == null) return null;
      if (!isObj(r) || !isTime(r.at)) bad(`${t.id}: runs[${i}].at is not a time`);
      return {at: r.at, env: Object.fromEntries(Object.entries(isObj(r.env) ? r.env : {}).filter(([, v]) => v != null).map(([k, v]) => [k, String(v)]))};
    });
    const series = {};
    for (const [k, v] of Object.entries(T.series)) {
      if (!/^[\w.-]+<-[\w.-]+$/.test(k)) bad(`${t.id}: series "${k}" is not client<-server`);
      series[k] = arr(v, `series "${k}"`).map((e, i) => {
        if (e == null) return null;
        if (!runs[i]) bad(`${t.id} "${k}"[${i}]: a result without a run`);
        if (!isObj(e) || !Array.isArray(e.v) || !e.v.every(x => typeof x === 'number' && x > 0 && isFinite(x))) bad(`${t.id} "${k}"[${i}]: "v" must be an array of positive numbers`);
        const f = e.failed ?? 0;
        if (!Number.isInteger(f) || f < 0) bad(`${t.id} "${k}"[${i}]: "failed" must be a count`);
        if (!e.v.length && !f) bad(`${t.id} "${k}"[${i}]: no results and no failures; use null`);
        return f ? {v: e.v, failed: f} : {v: e.v};
      });
    }
    const rg = isObj(T.regions) ? T.regions : {}, pr = isObj(T.params) ? T.params : {};
    tests[t.id] = {regions: {server: String(rg.server ?? ''), client: String(rg.client ?? '')},
      params: Object.fromEntries(Object.entries(pr).filter(([, v]) => typeof v === 'number')), runs, series};
  }
  const m = j.master;
  const master = isObj(m) && isSha(m.sha) && Number.isInteger(m.unmeasured) && m.unmeasured >= 0 ? {sha: m.sha, unmeasured: m.unmeasured} : null;
  return {synthetic: j.synthetic === true, built: isTime(j.built) ? j.built : null, master, commits, tests};
}

/* ---------- environment changes between neighbouring runs of a test ---------- */
function envMarks(runs) {
  const out = [], last = {}; let seen = false;
  runs.forEach((r, i) => {
    if (!r) return;
    const ch = [];
    for (const k of Object.keys(r.env).sort((a, b) => envRank(a) - envRank(b))) {
      const v = r.env[k];
      if (seen && last[k] !== v) ch.push(envLabel(k, v));
      last[k] = v;
    }
    if (ch.length) out.push({i, t: ch.join(', ')});
    seen = true;
  });
  return out;
}
// the newest commit with a result in any test, and when that result was measured
function latest(d) {
  let li = -1, t = 0;
  for (const T of Object.values(d.tests)) for (let i = d.commits.length - 1; i > li; i--) if (Object.values(T.series).some(s => vals(s[i]))) { li = i; break; }
  if (li < 0) return null;
  for (const T of Object.values(d.tests)) { const r = T.runs[li]; if (r && Date.parse(r.at) > t) t = Date.parse(r.at); }
  return {li, t};
}
// what a click at commit i opens: GitHub's comparison with the test's previous point, or the commit if it is the only one
function linkOf(T, i) {
  const c = DATA.commits;
  let j = i - 1;
  while (j >= 0 && !T.runs[j]) j--;
  if (j < 0) return {url: commitURL(c[i].sha), n: null, cmp: false};
  let n = 0;
  for (let k = j + 1; k <= i; k++) n = n === null || c[k].since === null ? null : n + c[k].since;
  return n === 1 ? {url: commitURL(c[i].sha), n, cmp: false} : {url: compareURL(c[j].sha, c[i].sha), n, cmp: true};
}
const openURL = url => { const a = document.createElement('a'); a.href = url; a.target = '_blank'; a.rel = 'noopener'; a.click(); };

/* ---------- charts (Apache ECharts) ---------- */
const probe = document.createElement('i'); probe.hidden = true; document.body.append(probe);
const rgb = c => { probe.style.color = c; return getComputedStyle(probe).color; };  // canvas needs real colours, not var()
const FONT = getComputedStyle(document.body).fontFamily;
const TXT = {fontFamily: FONT, fontSize: 13};
const measure = (() => { const c = document.createElement('canvas').getContext('2d'); return (t, w = 400) => { c.font = `${w} 13px ${FONT}`; return c.measureText(t).width; }; })();
const XSYM = 'path://M2,0L5,3L8,0L10,2L7,5L10,8L8,10L5,7L2,10L0,8L3,5L0,2Z';
const fmtT = v => v >= 1000 ? v.toLocaleString('en-US') : v >= 10 ? String(Math.round(v)) : String(+v.toFixed(2));
// 1-2-5 tick values in [y0, y1] (finer if that gives fewer than 4), at least 22 px apart on a plot ph px high
function ticks(y0, y1, ph) {
  const Y = v => ph * (1 - Math.log(v / y0) / Math.log(y1 / y0));
  let c = [];
  for (const ms of [[1, 2, 5], [1, 1.5, 2, 3, 5, 7], [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8]]) {
    c = [];
    for (let e = Math.floor(Math.log10(y0)) - 1; e <= Math.ceil(Math.log10(y1)); e++) for (const m of ms) { const v = +(m * 10 ** e).toPrecision(6); if (v >= y0 && v <= y1) c.push(v); }
    if (c.length >= 4) break;
  }
  const out = []; let last = Infinity;
  for (const v of c.sort((a, b) => a - b)) { const y = Y(v); if (last - y >= 22) { out.push(v); last = y; } }
  return out;
}
const S = {runs: false};
const CHARTS = {}, EC = {};
let TOUCH = false;
const emptyOpt = msg => ({graphic: {type: 'text', left: 'center', top: 'middle', style: {text: msg, fill: rgb('var(--mute)'), font: '13px ' + FONT}}});
const axisText = s => String(s).replace(/[{}|]/g, '');  // canvas rich text: no HTML escaping, and no rich-text syntax
function option(id) {
  const o = CHARTS[id], el = document.getElementById(id), W = el.clientWidth, H = el.clientHeight;
  const d = DATA, T = d.tests[o.test], n = d.commits.length, key = document.getElementById(id + '-k');
  key.innerHTML = ''; o.lines = null; o.cur = -1;
  const empty = msg => { o.aria = `${o.title}, quic-go as ${o.role}: ${msg}`; return emptyOpt(msg); };
  if (!n) return empty('No results yet');
  if (!T) return empty('Not measured');
  const lines = linesFor(T.series, o.role);
  let lo = Infinity, hi = -Infinity, anyFail = false;
  for (const L of lines) for (const e of T.series[L.key]) { const v = vals(e); if (v) for (const x of v) { lo = Math.min(lo, x); hi = Math.max(hi, x); } else if (e && e.failed) anyFail = true; }
  const noVals = !isFinite(lo);
  if (noVals && !anyFail) return empty('No results yet');
  if (noVals) { lo = 1; hi = 10; }  // only × marks to draw
  // each line has a point at every commit where the test ran: its median, or null (a gap) where the pairing has no result;
  // commits where the test didn't run are left out, so the line passes over them
  const per = lines.map(L => {
    const s = T.series[L.key], pts = [];
    for (let i = 0; i < n; i++) if (T.runs[i]) { const v = mOf(s[i]); pts.push([i, Number.isFinite(v) ? v : null]); }
    let lp = -1; pts.forEach((q, k) => { if (q[1] != null) lp = k; });
    return {L, s, pts, lp, last: lp >= 0 ? pts[lp][0] : -1, lv: lp >= 0 ? pts[lp][1] : NaN, c: rgb(colour(L.peer))};
  });
  const ends = per.filter(p => p.lp >= 0).sort((a, b) => b.lv - a.lv);
  // end labels sit in a right margin as wide as the widest one; under 520 px a key below the chart replaces them
  const lw = p => measure(pairName(p.L.key)) + 5 + measure(o.f(p.lv), 600);
  const narrow = W < 520, m = {l: 48, r: narrow ? 12 : Math.ceil(Math.max(60, ...ends.map(lw)) + 14), t: 36, b: 44}, sw = (W - m.l - m.r) / n;
  Object.assign(o, {lines, T, n, m, sw});
  const y0 = lo / 1.12, y1 = hi * 1.1, tv = noVals ? [] : ticks(y0, y1, H - m.t - m.b), yx = y0 * (y1 / y0) ** .04;
  const C = {ink: rgb('var(--ink)'), mute: rgb('var(--mute)'), rule: rgb('var(--rule)'), card: rgb('var(--card)')};
  // x axis: a tick at every tag. Tag names (minor releases first, then the newest) and month names (the longest months first)
  // go where they fit inside the chart without overlapping another one in their row.
  const lab = {}, tagged = [], tagRow = [], monRow = [];
  const fits = (row, a, b) => m.l + a >= 2 && m.l + b <= W - 2 && row.every(([u, v]) => a > v + 6 || b < u - 6);
  const place = (row, k, t, w, kind) => { const x = (k + .5) * sw; if (fits(row, x - w / 2, x + w / 2)) { row.push([x - w / 2, x + w / 2]); (lab[k] = lab[k] || {})[kind] = t; } };
  for (let k = 0; k < n; k++) if (d.commits[k].tag) tagged.push(k);
  const patch = k => !/\.0(,|$)/.test(d.commits[k].tag);
  for (const k of [...tagged].sort((a, b) => patch(a) - patch(b) || b - a)) { const t = axisText(d.commits[k].tag); place(tagRow, k, t, measure(t, 600), 'tag'); }
  const months = [];  // the first commit of each month and how many commits it has; the first month is partial and gets no name
  for (let k = 0; k < n; k++) { const mon = new Date(d.commits[k].date).getUTCMonth(), M = months[months.length - 1]; if (M && M.mon === mon) M.len++; else months.push({k, mon, len: 1}); }
  for (const M of months.slice(1).sort((a, b) => b.len - a.len || b.k - a.k)) place(monRow, M.k, MON[M.mon], measure(MON[M.mon]), 'mon');
  // environment markers: each label goes in the first of two rows above the plot with room for it, or is left out
  const used = [[], []], free = (r, a, b) => used[r].every(([u, v]) => a > v + 8 || b < u - 8), marks = [];
  for (const e of envMarks(T.runs)) {
    const x = m.l + (e.i + .5) * sw, w = measure(e.t), a = Math.max(2, Math.min(W - 2 - w, x - w / 2)), r = [0, 1].find(r => free(r, a, a + w));
    if (r !== undefined) used[r].push([a, a + w]);
    marks.push({xAxis: e.i, label: r === undefined ? {show: false} : {formatter: axisText(e.t), distance: r ? 19 : 5, offset: [a + w / 2 - x, 0]}});
  }
  // series 0 is invisible and defined at every commit: it carries the markers, and linked charts take their crosshair from it
  const series = [{type: 'line', data: Array(n).fill(Math.sqrt(y0 * y1)), symbol: 'none', lineStyle: {opacity: 0}, silent: true, z: 1,
    markLine: {silent: true, symbol: 'none', animation: false, z: 2, lineStyle: {color: C.mute, type: [3, 3], width: 1}, label: {position: 'end', color: C.mute, ...TXT, textBorderColor: C.card, textBorderWidth: 4}, data: marks}}];
  for (const {L, s, pts, lp, last, lv, c} of per) {
    const has = k => k >= 0 && k < pts.length && pts[k][1] != null;
    const dot = k => has(k) && (k === lp || (!has(k - 1) && !has(k + 1)));  // isolated points and the newest one
    series.push({type: 'line', data: pts, z: L.peer === QG ? 5 : L.base ? 3 : 4, silent: true, connectNulls: false, color: c,
      lineStyle: {color: c, width: L.key === 'quic-go<-quic-go' ? 2.4 : L.base ? 1.4 : 1.8, type: L.base ? [5, 3] : 'solid'},
      showSymbol: true, showAllSymbol: true, symbol: (v, p) => dot(p.dataIndex) ? 'circle' : 'none', symbolSize: 5, itemStyle: {color: c}, emphasis: {disabled: true},
      // ECharts puts the label at the line's last point; the distance moves it out to the margin when the line ends early
      endLabel: {show: !narrow && lp >= 0, formatter: () => `${axisText(pairName(L.key))}{b|${o.f(lv)}}`, color: c, ...TXT, distance: 8 + (n - 1 - last) * sw, rich: {b: {...TXT, fontWeight: 600, color: c, padding: [0, 0, 0, 5]}}},
      labelLayout: {moveOverlap: 'shiftY'}});
    // × where every run failed; quic-go's on top
    const xs = []; for (let i = 0; i < n; i++) { const e = s[i]; if (e && e.failed && !vals(e)) xs.push([i, yx]); }
    if (xs.length) series.push({type: 'scatter', data: xs, symbol: XSYM, symbolSize: 10, itemStyle: {color: c}, z: L.peer === QG ? 7 : 6, silent: true});
    // every run, jittered within its commit (not for the baselines)
    if (S.runs && !L.base) {
      const dots = [];
      for (let i = 0; i < n; i++) { const v = vals(s[i]); if (v) v.forEach((x, j) => dots.push([i + (((i * 7919 + j * 104729) % 97) / 97 - .5) * .6, x])); }
      series.push({type: 'scatter', xAxisIndex: 1, data: dots, symbolSize: 3, itemStyle: {color: c, opacity: .4}, z: 2, silent: true, large: true});
    }
  }
  if (narrow) key.innerHTML = ends.map(p => `<span style="color:${colour(p.L.peer)}">${p.L.base ? '╌' : '━'} ${esc(pairName(p.L.key))} <b>${esc(o.f(p.lv))}</b></span>`).join('');
  o.aria = `${o.title}, quic-go as ${o.role}, one line per pairing over ${n} measured commits. ${ends.length ? 'Latest: ' + ends.map(p => pairName(p.L.key) + ' ' + o.f(p.lv)).join(', ') + '.' : 'Every run failed.'} Arrow keys step through the commits, Enter opens the selected one on GitHub.`;
  return {
    animation: false, textStyle: TXT,
    grid: {left: m.l, right: m.r, top: m.t, bottom: m.b, outerBoundsMode: 'none'},
    xAxis: [{type: 'category', data: Array.from({length: n}, (_, k) => String(k)), boundaryGap: true,
      axisLine: {lineStyle: {color: C.ink}},
      axisTick: {show: true, alignWithLabel: true, customValues: tagged, length: 5, lineStyle: {color: C.ink}},
      axisLabel: {interval: 0, margin: 6, formatter: v => { const b = lab[+v]; return b ? (b.tag ? `{b|${b.tag}}` : '') + '\n' + (b.mon ? `{m|${b.mon}}` : '') : ''; },
        rich: {b: {...TXT, fontWeight: 600, color: C.ink, lineHeight: 16}, m: {...TXT, color: C.mute, lineHeight: 16}}},
      axisPointer: {type: 'line', lineStyle: {color: C.ink, opacity: .4, type: 'solid'}, label: {show: false}}},
      {type: 'value', min: -.5, max: n - .5, show: false, axisPointer: {show: false, triggerTooltip: false}}],
    yAxis: {type: 'log', logBase: 10, min: y0, max: y1, axisLine: {show: false}, axisTick: {show: false, customValues: tv},
      axisLabel: {show: !noVals, customValues: tv, formatter: fmtT, color: C.mute, ...TXT, margin: 6}, splitLine: {show: !noVals, lineStyle: {color: C.rule}}, axisPointer: {show: false}},
    tooltip: {trigger: 'axis', triggerOn: 'mousemove|click', className: 'tip', confine: true, transitionDuration: 0,
      extraCssText: `box-shadow:none;background:var(--bg);color:var(--ink);border:1px solid var(--ink);border-radius:0;padding:8px 10px;font:13px/1.45 ${FONT};max-width:min(380px,92vw);white-space:normal`,
      formatter: ps => { const p = [].concat(ps)[0]; if (!p) return ''; o.cur = +p.axisValue; return tipHTML(o, o.cur); }},
    series
  };
}
const sinceText = n => n === 1 ? 'The only commit since the previous point' : n + ' commits since the previous point';
function tipHTML(o, i) {
  const c = DATA.commits[i], ev = envMarks(o.T.runs).find(e => e.i === i), lk = linkOf(o.T, i);
  let h = `<b>${esc(short(c.sha))}</b> · ${fmtD(Date.parse(c.date))}${c.tag ? ' · ' + esc(c.tag) : ''}<br>${esc(c.subject)}`;
  if (lk.n) h += `<br><span class="ms">${sinceText(lk.n)}</span>`;
  if (ev) h += `<br><span class="ms">New: ${esc(ev.t)}</span>`;
  if (!o.T.runs[i]) h += '<br><span class="ms">This test didn\'t run at this commit.</span><br>';
  else {
    h += '<table>';
    for (const L of o.lines) {
      const e = o.T.series[L.key][i], v = vals(e);
      const nf = !e ? 'not measured' : [v ? 'n ' + v.length : '', e.failed ? e.failed + ' failed' : ''].filter(Boolean).join(', ');
      h += `<tr><td style="color:${colour(L.peer)}">${L.base ? '╌' : '━'} ${esc(pairName(L.key))}</td><td>${v ? esc(o.f(med(v))) : '–'}</td><td class="ms">${nf}</td></tr>`;
    }
    h += '</table>';
  }
  return h + `<span class="ms">${TOUCH ? 'Tap again' : 'Click'} to ${lk.cmp ? 'compare with the previous point' : 'open the commit'}</span>`;
}
// the same as text, for screen readers during keyboard navigation
function tipText(o, i) {
  const c = DATA.commits[i], lk = linkOf(o.T, i), ev = envMarks(o.T.runs).find(e => e.i === i);
  const out = [`${short(c.sha)}, ${fmtD(Date.parse(c.date))}${c.tag ? ', ' + c.tag : ''}: ${c.subject}.`];
  if (lk.n) out.push(sinceText(lk.n) + '.');
  if (ev) out.push(`New: ${ev.t}.`);
  out.push(!o.T.runs[i] ? 'This test didn\'t run at this commit.' : o.lines.map(L => {
    const e = o.T.series[L.key][i], v = vals(e);
    return pairName(L.key) + ' ' + (v ? `${o.f(med(v))} ${o.unit}, n ${v.length}${e.failed ? `, ${e.failed} failed` : ''}` : e ? `every run failed (${e.failed})` : 'not measured');
  }).join('; ') + '.');
  return out.join(' ');
}
// a chart with lines is a slider over its commits, so that screen readers pass the arrow keys on and read each commit
function draw(id) {
  const ch = EC[id], el = document.getElementById(id), o = CHARTS[id]; if (!ch || !el.clientWidth) return;
  ch.resize(); ch.setOption(option(id), true);
  el.setAttribute('aria-label', o.aria);
  for (const a of ['aria-valuemin', 'aria-valuemax', 'aria-valuenow', 'aria-valuetext', 'aria-orientation']) el.removeAttribute(a);
  if (!o.lines) { el.setAttribute('role', 'img'); el.removeAttribute('tabindex'); return; }
  el.setAttribute('role', 'slider'); el.tabIndex = 0;
  el.setAttribute('aria-orientation', 'horizontal'); el.setAttribute('aria-valuemin', 0); el.setAttribute('aria-valuemax', o.n - 1);
  if (!o.T.runs[o.kb]) o.kb = o.T.runs.findLastIndex(Boolean);
  el.setAttribute('aria-valuenow', o.kb); el.setAttribute('aria-valuetext', tipText(o, o.kb));
}
const hide = id => { const ch = EC[id]; if (!ch) return; ch.dispatchAction({type: 'hideTip'}); ch.dispatchAction({type: 'updateAxisPointer', currTrigger: 'leave'}); CHARTS[id].cur = -1; };
function bindChart(id) {
  const el = document.getElementById(id), o = CHARTS[id], ch = EC[id];
  let shown = -1;  // the commit whose tooltip was on screen when this tap began
  el.addEventListener('pointerdown', e => { TOUCH = e.pointerType !== 'mouse'; shown = o.cur; }, true);
  ch.on('hidetip', () => { o.cur = -1; });
  ch.getZr().on('click', e => {
    if (!o.lines || !ch.containPixel('grid', [e.offsetX, e.offsetY])) return;
    const i = Math.max(0, Math.min(o.n - 1, Math.floor((e.offsetX - o.m.l) / o.sw)));
    // a mouse click opens at once; on a touch screen the first tap shows the tooltip, and a second one near that commit opens it
    if (!TOUCH) openURL(linkOf(o.T, i).url);
    else if (shown >= 0 && Math.abs(e.offsetX - (o.m.l + (shown + .5) * o.sw)) <= Math.max(16, o.sw)) openURL(linkOf(o.T, shown).url);
  });
  // the arrow keys step through the commits where this test ran, Home and End go to the first and the last
  const step = (i, dir) => { for (let k = i + dir; k >= 0 && k < o.n; k += dir) if (o.T.runs[k]) return k; return i; };
  el.addEventListener('keydown', e => {
    if (!o.lines) return;
    const from = o.cur >= 0 ? o.cur : o.kb;
    const to = {ArrowLeft: () => step(from, -1), ArrowRight: () => step(from, 1), Home: () => step(-1, 1), End: () => step(o.n, -1)}[e.key];
    if (to) {
      e.preventDefault(); TOUCH = false;
      const i = to(); if (i < 0 || i >= o.n) return;
      o.kb = i;
      ch.dispatchAction({type: 'updateAxisPointer', x: o.m.l + (i + .5) * o.sw, y: o.m.t + 30});
      el.setAttribute('aria-valuenow', i); el.setAttribute('aria-valuetext', tipText(o, i));
    } else if (e.key === 'Enter') openURL(linkOf(o.T, o.cur >= 0 ? o.cur : o.kb).url);
    else if (e.key === 'Escape') hide(id);
  });
  el.addEventListener('blur', () => hide(id));
}
// a tap outside a test's two charts hides their tooltips; a mouse move ends touch mode
document.addEventListener('pointerdown', e => {
  const t = Object.keys(CHARTS).find(id => document.getElementById(id).contains(e.target));
  for (const id in CHARTS) if (!t || CHARTS[id].test !== CHARTS[t].test) hide(id);
});
document.addEventListener('pointermove', e => { if (e.pointerType === 'mouse') TOUCH = false; });

/* ---------- page ---------- */
const ro = new ResizeObserver(es => { for (const e of es) draw(e.target.id); });
function buildSections() {
  $('#tests').innerHTML = TESTS.map(t => `<section><div class="hd"><h2>${t.title}</h2><span class="meta" id="m-${t.id}"></span></div><div class="pair">${['client', 'server'].map((role, j) => {
    const id = `c-${t.id}-${role}`;
    CHARTS[id] = {test: t.id, role, f: t.f, title: t.title, unit: t.unit, cur: -1, kb: -1};
    return `<div class="card"><h3><span>quic-go as ${role}${t.roles ? ` <span class="ms">(${t.roles[j]})</span>` : ''}</span><span class="u">${t.unit}, log scale</span></h3><div class="c" id="${id}"></div><div class="lk" id="${id}-k"></div></div>`;
  }).join('')}</div></section>`).join('');
  for (const id in CHARTS) {
    EC[id] = echarts.init(document.getElementById(id), null, {renderer: 'canvas'});
    EC[id].group = 'g-' + CHARTS[id].test;
    bindChart(id); ro.observe(document.getElementById(id));
  }
  for (const t of TESTS) echarts.connect('g-' + t.id);
}
const fmtAge = h => h < 1 ? 'under 1 h' : h < 48 ? Math.round(h) + ' h' : Math.floor(h / 24) + ' days';
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
function header() {
  const d = DATA, L = latest(d);
  $('#synthetic').hidden = !d.synthetic;
  if (!L) $('#status').textContent = 'No results yet';
  else {
    const c = d.commits[L.li], age = (Date.now() - L.t) / 36e5;
    // master commits after the latest result: measured ones without a result, and those not measured yet
    let nw = d.master ? d.master.unmeasured : 0;
    for (let k = L.li + 1; k < d.commits.length; k++) nw += d.commits[k].since || 0;
    const head = d.master ? d.master.sha : 'master';
    const env = (Object.values(d.tests).map(T => T.runs[L.li]).find(Boolean) || {env: {}}).env;
    const vs = Object.keys(env).filter(k => k !== 'machine').sort((a, b) => envRank(a) - envRank(b)).map(k => ' · ' + esc(envLabel(k, env[k]))).join('');
    $('#status').innerHTML = `<span class="dot${age > 36 ? ' old' : ''}" title="amber when the latest result is older than 36 h"></span>Latest result ${fmtAge(age)} ago: <a href="${commitURL(c.sha)}">${esc(short(c.sha))}</a>, ${fmtD(Date.parse(c.date))}` +
      (nw ? ` · <a href="${compareURL(c.sha, head)}">${plural(nw, 'newer commit')}</a> on master without results` : '') + vs;
  }
  for (const t of TESTS) { const el = $('#m-' + t.id); if (el) el.textContent = d.tests[t.id] ? subtitle(d.tests[t.id]) : ''; }
  $('#built').textContent = d.built ? `Built ${fmtD(Date.parse(d.built))} ${new Date(d.built).toISOString().slice(11, 16)} UTC · ` : '';
  if (d.synthetic) $('#source').textContent = 'synthetic data from dashboard/synthetic_data.py';
}
const OK = typeof echarts === 'object';
function render() {
  S.runs = $('#runs').checked;  // a browser may restore the box on reload
  setPeers(DATA);
  if (OK && !Object.keys(CHARTS).length) buildSections();
  header();  // fills in the sections' subtitles, so it comes after them
  if (!OK) return;
  for (const id in CHARTS) draw(id);
}
$('#runs').addEventListener('change', e => { S.runs = e.target.checked; for (const id in CHARTS) draw(id); });
// canvas colours are resolved from the CSS variables, so redraw when the scheme changes
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { if (DATA) render(); });
new MutationObserver(() => { if (DATA) render(); }).observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});

const fail = msg => { $('#status').textContent = ''; $('#tests').innerHTML = `<p class="fail">${msg}</p>`; };
(async () => {
  try {
    const r = await fetch('data.json', {cache: 'no-cache'});
    if (!r.ok) bad(`HTTP ${r.status}`);
    DATA = check(await r.json());
  } catch (e) {
    return fail(`Could not load the data (data.json): ${esc(e.message)}.` + (location.protocol === 'file:' ? ' Open the page through a web server, such as <code>python3 -m http.server</code>.' : ''));
  }
  render();
  if (!OK) $('#tests').innerHTML = '<p class="fail">The charting library (Apache ECharts) could not be loaded.</p>';
})();
}
