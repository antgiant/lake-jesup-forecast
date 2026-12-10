import json

with open('fan_chart_data.json') as f:
    data = json.load(f)
data_json = json.dumps(data, separators=(',', ':'))

HTML = r'''<title>How High, How Likely</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,400;8..60,600;8..60,700&family=Public+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
:root{
  color-scheme: light;
  --page-bg:#f5f8f7; --card-bg:#ffffff;
  --ink:#10191a; --ink-secondary:#445350; --ink-muted:#7c8c88;
  --divider:#d9e3e0; --accent:#1f6f68; --accent-soft:#e3f1ee;
  --live-bg:#fdeeee; --live-fg:#a3302f; --live-dot:#e34948;
  --surface-1:#fcfcfb; --text-primary:#0b0b0b; --text-secondary:#52514e; --muted:#898781;
  --grid:#e1e0d9; --baseline:#c3c2b7;
  --series-actual:#2a78d6; --band-hue:#1baf7a;
}
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"]){
    color-scheme: dark;
    --page-bg:#0c1212; --card-bg:#121a19;
    --ink:#f1f5f4; --ink-secondary:#b9c8c4; --ink-muted:#7f9490;
    --divider:#223432; --accent:#6fd9cb; --accent-soft:rgba(111,217,203,0.12);
    --live-bg:rgba(227,73,72,0.16); --live-fg:#f3a7a6; --live-dot:#e66767;
    --surface-1:#1a1a19; --text-primary:#ffffff; --text-secondary:#c3c2b7; --muted:#898781;
    --grid:#2c2c2a; --baseline:#383835;
    --series-actual:#3987e5; --band-hue:#199e70;
  }
}
:root[data-theme="dark"]{
  color-scheme: dark;
  --page-bg:#0c1212; --card-bg:#121a19;
  --ink:#f1f5f4; --ink-secondary:#b9c8c4; --ink-muted:#7f9490;
  --divider:#223432; --accent:#6fd9cb; --accent-soft:rgba(111,217,203,0.12);
  --live-bg:rgba(227,73,72,0.16); --live-fg:#f3a7a6; --live-dot:#e66767;
  --surface-1:#1a1a19; --text-primary:#ffffff; --text-secondary:#c3c2b7; --muted:#898781;
  --grid:#2c2c2a; --baseline:#383835;
  --series-actual:#3987e5; --band-hue:#199e70;
}
*{box-sizing:border-box;}
html,body{margin:0;}
body{
  background:var(--page-bg); color:var(--ink);
  font-family:'Public Sans', system-ui, -apple-system, "Segoe UI", sans-serif;
  -webkit-font-smoothing:antialiased;
}
.wrap{max-width:1140px; margin:0 auto; padding:3.5rem 1.5rem 5rem;}
.eyebrow{font-family:'IBM Plex Mono', monospace; font-size:0.72rem; letter-spacing:0.12em; text-transform:uppercase; color:var(--accent); font-weight:500;}
.live-badge{
  display:inline-flex; align-items:center; gap:0.5em; background:var(--live-bg); color:var(--live-fg);
  font-family:'IBM Plex Mono',monospace; font-size:0.76rem; font-weight:500; padding:0.3em 0.75em;
  border-radius:999px; margin-bottom:1rem;
}
.live-dot{width:7px; height:7px; border-radius:50%; background:var(--live-dot); animation:pulse 2s infinite;}
@media (prefers-reduced-motion: reduce){ .live-dot{animation:none;} }
@keyframes pulse{0%,100%{opacity:1;}50%{opacity:0.35;}}
h1{
  font-family:'Source Serif 4', Georgia, serif; font-weight:600; font-size:clamp(2rem,4.2vw,2.9rem);
  line-height:1.08; margin:0.5rem 0 1rem; text-wrap:balance; letter-spacing:-0.01em;
}
.lede{max-width:68ch; font-size:1.08rem; line-height:1.65; color:var(--ink-secondary); margin:0 0 2rem;}
.lede b{color:var(--ink); font-weight:600;}
.stats{
  display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:1px;
  background:var(--divider); border:1px solid var(--divider); border-radius:12px; overflow:hidden; margin-bottom:2.5rem;
}
.stat{background:var(--card-bg); padding:1.2rem 1.3rem;}
.stat.hero{box-shadow:inset 3px 0 0 var(--accent);}
.stat .label{font-size:0.72rem; color:var(--ink-muted); text-transform:uppercase; letter-spacing:0.06em;}
.stat .value{font-family:'IBM Plex Mono',monospace; font-variant-numeric:tabular-nums; font-weight:500; font-size:1.5rem; margin:0.25rem 0 0.2rem; color:var(--ink);}
.stat .cap{font-size:0.78rem; color:var(--ink-secondary); line-height:1.4;}
.panel{background:var(--card-bg); border:1px solid var(--divider); border-radius:14px; padding:1.75rem 1.75rem 1.4rem; margin-bottom:1.5rem;}
.panel h2{font-family:'Source Serif 4', Georgia, serif; font-size:1.3rem; font-weight:600; margin:0 0 0.2rem;}
.panel .sub{font-size:0.92rem; color:var(--ink-secondary); margin:0 0 1rem; max-width:72ch; line-height:1.55;}
.legend{display:flex; gap:1.1rem; margin-bottom:0.6rem; flex-wrap:wrap; align-items:center;}
.legend-item{display:flex; align-items:center; gap:0.5em; font-size:0.84rem; color:var(--ink-secondary);}
.legend-dot{width:10px; height:10px; border-radius:50%; flex:none;}
.legend-swatch{width:16px; height:11px; border-radius:2px; flex:none;}
.chart-wrap{position:relative; width:100%;}
svg.chart{display:block; width:100%; height:auto; overflow:visible;}
.gridline{stroke:var(--grid); stroke-width:1;}
.baseline{stroke:var(--baseline); stroke-width:1;}
.axis-label{fill:var(--muted); font-size:11px; font-family:'IBM Plex Mono',monospace;}
.line-actual{fill:none; stroke:var(--series-actual); stroke-width:2;}
.line-median{fill:none; stroke:var(--band-hue); stroke-width:2; stroke-dasharray:5 3;}
.now-line{stroke:var(--ink-muted); stroke-width:1.2; stroke-dasharray:2 3;}
.peak-dot{fill:var(--band-hue);}
.hover-line{stroke:var(--ink-muted); stroke-width:1; pointer-events:none;}
.tooltip{
  position:absolute; pointer-events:none; background:var(--ink); color:var(--page-bg);
  font-family:'IBM Plex Mono',monospace; font-size:0.76rem; padding:0.5em 0.7em; border-radius:8px;
  line-height:1.5; white-space:nowrap; transform:translate(-50%,-110%); opacity:0; transition:opacity 0.08s; z-index:5;
  box-shadow:0 4px 14px rgba(0,0,0,0.22);
}
.tooltip.show{opacity:1;}
.note{font-size:0.86rem; color:var(--ink-secondary); margin-top:0.9rem; line-height:1.55;}
footer.credits{margin-top:2.5rem; font-size:0.8rem; color:var(--ink-muted); line-height:1.6;}
</style>

<div class="wrap">
  <div class="eyebrow">Rainfall-informed, NWS-independent model &middot; updated __TODAY__</div>
  <div class="live-badge"><span class="live-dot"></span>Active flood in progress</div>
  <h1>How high, how likely</h1>
  <p class="lede">
    Same style as NOAA's own ensemble river-level charts: a most-likely path down the middle,
    with nested bands showing how far off that path a real outcome could still reasonably land.
    Lake Jesup is at <b>__LASTJESUP__ ft</b> right now; the median path crests around
    <b>__PEAKVAL__ ft on __PEAKDATE__</b>.
  </p>

  <div class="stats">
    <div class="stat"><div class="label">Jesup, right now</div><div class="value">__LASTJESUP__ ft</div><div class="cap">as of __LASTJESUPTIME__</div></div>
    <div class="stat hero"><div class="label">Median crest</div><div class="value">__PEAKVAL__ ft</div><div class="cap">around __PEAKDATE__</div></div>
    <div class="stat"><div class="label">50% band at crest</div><div class="value">__P25__&ndash;__P75__ ft</div><div class="cap">"most likely" range</div></div>
    <div class="stat"><div class="label">90% band at crest</div><div class="value">__P05__&ndash;__P95__ ft</div><div class="cap">5th&ndash;95th percentile</div></div>
  </div>

  <div class="panel">
    <h2>The next two weeks</h2>
    <p class="sub">Last 10 days observed, then the forecast fan. Bands are built from this model's own historical
      forecast error at each lead time (backtested against 28 years of actual outcomes), the same way NOAA
      builds its ensemble charts &mdash; just with one model's error distribution instead of dozens of ensemble members.</p>
    <div class="legend">
      <div class="legend-item"><span class="legend-dot" style="background:var(--series-actual)"></span>Observed</div>
      <div class="legend-item"><span class="legend-swatch" style="background:var(--band-hue);opacity:.9"></span>Median</div>
      <div class="legend-item"><span class="legend-swatch" style="background:var(--band-hue);opacity:.45"></span>Most likely (25&ndash;75%)</div>
      <div class="legend-item"><span class="legend-swatch" style="background:var(--band-hue);opacity:.22"></span>More likely (10&ndash;25%)</div>
      <div class="legend-item"><span class="legend-swatch" style="background:var(--band-hue);opacity:.1"></span>Less likely (5&ndash;10%)</div>
    </div>
    <div class="chart-wrap" id="chartFan"></div>
    <p class="note">
      One important asymmetry this band doesn't fully capture: in the 8 major floods this model was tested
      against, 7 landed within about a third of a foot of the median at this lead time &mdash; but
      __OUTLIERNOTE__, a fast, low-base flash event, missed by over 3 ft. The current event is the slow,
      upstream-basin-draining kind (like Ian), not the flash kind, so that particular risk is lower here &mdash;
      but it's why the outer 5% tail shouldn't be read as a hard ceiling.
    </p>
  </div>

  <footer class="credits">
    Median path: Harney/Monroe forecast forward from current level, trend, trailing upper-basin
    (Melbourne) rainfall, and NOAA's own QPF rainfall forecast, translated through the Harney&times;Monroe
    Jesup model. Bands: this pipeline's own RMSE by lead time, backtested on 2022 with actual future rainfall
    standing in for a perfect forecast, converted to percentiles assuming a roughly normal error distribution.
  </footer>
</div>

<div class="tooltip" id="tooltip"></div>

<script>
const DATA = __DATA_JSON__;

function makeSVG(container, width, height){
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('class','chart');
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  svg.setAttribute('preserveAspectRatio','none');
  container.appendChild(svg);
  return svg;
}
function el(tag, attrs){
  const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  return e;
}
const tooltip = document.getElementById('tooltip');
function showTooltip(container, x, y, html){
  tooltip.innerHTML = html;
  const rect = container.getBoundingClientRect();
  const wrapRect = document.querySelector('.wrap').getBoundingClientRect();
  tooltip.style.left = (rect.left - wrapRect.left + x) + 'px';
  tooltip.style.top = (rect.top - wrapRect.top + y) + 'px';
  tooltip.classList.add('show');
}
function hideTooltip(){ tooltip.classList.remove('show'); }
function fmtDate(iso){
  const d = new Date(iso + 'T00:00:00Z');
  return d.toLocaleDateString('en-US', {month:'short', day:'numeric', timeZone:'UTC'});
}

function drawFan(){
  const container = document.getElementById('chartFan');
  const W = 980, H = 380;
  const M = {l:48, r:16, t:16, b:30};
  const svg = makeSVG(container, W, H);

  const actual = DATA.recent_actual.map(r => ({t: new Date(r.t).getTime(), v: r.actual}));
  const fan = DATA.points.map(p => ({t: new Date(p.date+'T00:00:00Z').getTime(), ...p}));
  const t0 = actual[0].t, t1 = fan[fan.length-1].t;
  const nowMs = new Date(DATA.last_jesup_time).getTime();
  const x = t => M.l + (t - t0)/(t1 - t0) * (W-M.l-M.r);

  let allV = actual.map(r=>r.v).concat(fan.flatMap(p => [p.p05, p.p95]));
  let ymin = Math.min(...allV), ymax = Math.max(...allV);
  const pad = (ymax-ymin)*0.08;
  ymin -= pad; ymax += pad;
  const y = v => M.t + (1-(v-ymin)/(ymax-ymin)) * (H-M.t-M.b);

  for (let i=0;i<=5;i++){
    const v = ymin + (ymax-ymin)*i/5;
    const yy = y(v);
    svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:yy,y2:yy,class:'gridline'}));
    const lab = el('text',{x:M.l-8,y:yy+3,class:'axis-label','text-anchor':'end'});
    lab.textContent = v.toFixed(1);
    svg.appendChild(lab);
  }
  svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:H-M.b,y2:H-M.b,class:'baseline'}));
  const dayTicks = [];
  let cur = new Date(t0); cur.setUTCHours(0,0,0,0);
  while (cur.getTime() <= t1){ dayTicks.push(cur.getTime()); cur = new Date(cur.getTime()+2*86400000); }
  dayTicks.forEach(t => {
    const xx = x(t);
    const lab = el('text',{x:xx,y:H-M.b+18,class:'axis-label','text-anchor':'middle'});
    lab.textContent = new Date(t).toLocaleDateString('en-US',{month:'short',day:'numeric',timeZone:'UTC'});
    svg.appendChild(lab);
  });
  svg.appendChild(el('line',{x1:x(nowMs),x2:x(nowMs),y1:M.t,y2:H-M.b,class:'now-line'}));

  function bandPath(loKey, hiKey){
    let top = `M${x(fan[0].t).toFixed(1)},${y(fan[0][hiKey]).toFixed(1)} `;
    fan.forEach(p => top += `L${x(p.t).toFixed(1)},${y(p[hiKey]).toFixed(1)} `);
    let bot = '';
    fan.slice().reverse().forEach(p => bot += `L${x(p.t).toFixed(1)},${y(p[loKey]).toFixed(1)} `);
    return top + bot + 'Z';
  }
  [['p05','p95',0.1],['p10','p90',0.22],['p25','p75',0.45]].forEach(([lo,hi,op]) => {
    svg.appendChild(el('path',{d:bandPath(lo,hi), fill:'var(--band-hue)', opacity:op, stroke:'none'}));
  });

  let dMed = `M${x(fan[0].t).toFixed(1)},${y(fan[0].median).toFixed(1)} `;
  fan.forEach(p => dMed += `L${x(p.t).toFixed(1)},${y(p.median).toFixed(1)} `);
  svg.appendChild(el('path',{d:dMed.trim(), class:'line-median'}));

  let dA = ''; actual.forEach((p,i) => dA += `${i===0?'M':'L'}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)} `);
  svg.appendChild(el('path',{d:dA.trim(), class:'line-actual'}));

  const peak = fan.reduce((a,b)=> b.median>a.median?b:a, fan[0]);
  svg.appendChild(el('circle',{cx:x(peak.t), cy:y(peak.median), r:4.5, class:'peak-dot'}));

  const hoverLine = el('line',{class:'hover-line',y1:M.t,y2:H-M.b,x1:-10,x2:-10});
  svg.appendChild(hoverLine);
  const capture = el('rect',{x:M.l,y:M.t,width:W-M.l-M.r,height:H-M.t-M.b,fill:'transparent'});
  svg.appendChild(capture);
  const allPts = actual.map(p => ({t:p.t, kind:'actual', v:p.v})).concat(
    fan.map(p => ({t:p.t, kind:'fan', p})));
  capture.addEventListener('mousemove', (ev) => {
    const box = svg.getBoundingClientRect();
    const px = (ev.clientX-box.left)*(W/box.width);
    const frac = Math.min(1,Math.max(0,(px-M.l)/(W-M.l-M.r)));
    const t = t0 + frac*(t1-t0);
    let idx=0, best=Infinity;
    allPts.forEach((p,i) => { const d=Math.abs(p.t-t); if(d<best){best=d; idx=i;} });
    const p = allPts[idx];
    hoverLine.setAttribute('x1', x(p.t)); hoverLine.setAttribute('x2', x(p.t));
    let html = `<b>${fmtDate(new Date(p.t).toISOString().slice(0,10))}</b><br>`;
    if (p.kind === 'actual'){
      html += `Observed: ${p.v.toFixed(2)} ft`;
      showTooltip(container, x(p.t), y(p.v), html);
    } else {
      html += `Median: ${p.p.median.toFixed(2)} ft<br>50%: ${p.p.p25.toFixed(2)}&ndash;${p.p.p75.toFixed(2)} ft<br>90%: ${p.p.p05.toFixed(2)}&ndash;${p.p.p95.toFixed(2)} ft`;
      showTooltip(container, x(p.t), y(p.p.median), html);
    }
  });
  capture.addEventListener('mouseleave', () => { hideTooltip(); hoverLine.setAttribute('x1',-10); hoverLine.setAttribute('x2',-10); });
}
drawFan();
</script>
'''

HTML = HTML.replace('__DATA_JSON__', data_json)
import datetime
today = datetime.date.today().isoformat()
HTML = HTML.replace('__TODAY__', today)
HTML = HTML.replace('__LASTJESUP__', f"{data['last_jesup']:.2f}")
lt = datetime.datetime.fromisoformat(data['last_jesup_time'])
HTML = HTML.replace('__LASTJESUPTIME__', f"{lt.strftime('%b')} {lt.day}, {lt.strftime('%I%p').lstrip('0')}")
HTML = HTML.replace('__PEAKVAL__', f"{data['peak_val']:.2f}")
pd = datetime.date.fromisoformat(data['peak_date'])
HTML = HTML.replace('__PEAKDATE__', f"{pd.strftime('%b')} {pd.day}")
peak_row = max(data['points'][1:], key=lambda r: r['median'])
HTML = HTML.replace('__P25__', f"{peak_row['p25']:.1f}")
HTML = HTML.replace('__P75__', f"{peak_row['p75']:.1f}")
HTML = HTML.replace('__P05__', f"{peak_row['p05']:.1f}")
HTML = HTML.replace('__P95__', f"{peak_row['p95']:.1f}")
HTML = HTML.replace('__OUTLIERNOTE__', data['storm_outlier_note'])

with open('fan_chart.html', 'w', encoding='utf-8') as f:
    f.write(HTML)
print('wrote fan_chart.html', len(HTML), 'bytes')
