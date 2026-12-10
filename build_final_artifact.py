import json

with open('final_artifact_data.json') as f:
    data = json.load(f)
data_json = json.dumps(data, separators=(',', ':'))

HTML = r'''<title>Two Gauges Ahead</title>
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
  --series-actual:#2a78d6; --series-harney:#eda100; --series-monroe:#1baf7a;
  --series-h-only:#eb6834; --series-hm:#1baf7a; --series-storm:#e34948;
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
    --series-actual:#3987e5; --series-harney:#c98500; --series-monroe:#199e70;
    --series-h-only:#d95926; --series-hm:#199e70; --series-storm:#e66767;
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
  --series-actual:#3987e5; --series-harney:#c98500; --series-monroe:#199e70;
  --series-h-only:#d95926; --series-hm:#199e70; --series-storm:#e66767;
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
  display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:1px;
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
.legend{display:flex; gap:1.4rem; margin-bottom:0.6rem; flex-wrap:wrap; align-items:center;}
.legend-item{display:flex; align-items:center; gap:0.5em; font-size:0.86rem; color:var(--ink-secondary);}
.legend-dot{width:10px; height:10px; border-radius:50%; flex:none;}
.legend-swatch{width:14px; height:10px; border-radius:2px; flex:none;}
.chart-wrap{position:relative; width:100%;}
svg.chart{display:block; width:100%; height:auto; overflow:visible;}
.gridline{stroke:var(--grid); stroke-width:1;}
.baseline{stroke:var(--baseline); stroke-width:1;}
.axis-label{fill:var(--muted); font-size:11px; font-family:'IBM Plex Mono',monospace;}
.line-actual{fill:none; stroke:var(--series-actual); stroke-width:2;}
.line-pred{fill:none; stroke:var(--series-hm); stroke-width:2; stroke-dasharray:5 3;}
.line-harney{fill:none; stroke:var(--series-harney); stroke-width:2;}
.line-monroe{fill:none; stroke:var(--series-monroe); stroke-width:2;}
.line-honly{fill:none; stroke:var(--series-h-only); stroke-width:1.8; stroke-dasharray:4 3;}
.line-hm{fill:none; stroke:var(--series-hm); stroke-width:2;}
.band{fill:var(--series-hm); opacity:0.13;}
.now-line{stroke:var(--ink-muted); stroke-width:1.2; stroke-dasharray:2 3;}
.peak-dot{fill:var(--series-hm);}
.hover-line{stroke:var(--ink-muted); stroke-width:1; pointer-events:none;}
.tooltip{
  position:absolute; pointer-events:none; background:var(--ink); color:var(--page-bg);
  font-family:'IBM Plex Mono',monospace; font-size:0.76rem; padding:0.5em 0.7em; border-radius:8px;
  line-height:1.5; white-space:nowrap; transform:translate(-50%,-110%); opacity:0; transition:opacity 0.08s; z-index:5;
  box-shadow:0 4px 14px rgba(0,0,0,0.22);
}
.tooltip.show{opacity:1;}
.grid2{display:grid; grid-template-columns:1fr 1fr; gap:1.5rem;}
@media (max-width:760px){ .grid2{grid-template-columns:1fr;} }
.bar{fill:var(--series-hm);}
.bar.base{fill:var(--series-h-only);}
.bar:hover{opacity:0.78;}
table.cmp{width:100%; border-collapse:collapse; font-size:0.86rem; margin-top:1rem;}
table.cmp th, table.cmp td{padding:0.5em 0.8em; text-align:right; border-bottom:1px solid var(--divider); font-family:'IBM Plex Mono',monospace; font-variant-numeric:tabular-nums;}
table.cmp th:first-child, table.cmp td:first-child{text-align:left; font-family:'Public Sans',sans-serif;}
table.cmp thead th{font-family:'Public Sans',sans-serif; font-weight:600; color:var(--ink-secondary); font-size:0.76rem; text-transform:uppercase; letter-spacing:0.04em; border-bottom:2px solid var(--divider);}
table.cmp tr.best td{color:var(--accent); font-weight:600;}
.table-scroll{overflow-x:auto;}
.note{font-size:0.86rem; color:var(--ink-secondary); margin-top:0.9rem; line-height:1.55;}
.toolbox{background:var(--accent-soft); border:1px solid var(--divider); border-radius:12px; padding:1.4rem 1.6rem; margin-top:0.5rem;}
.toolbox code{font-family:'IBM Plex Mono',monospace; font-size:0.85rem; background:rgba(0,0,0,0.06); padding:0.15em 0.4em; border-radius:4px;}
footer.credits{margin-top:2.5rem; font-size:0.8rem; color:var(--ink-muted); line-height:1.6;}
</style>

<div class="wrap">
  <div class="eyebrow">Lake Jesup &middot; crest forecast &middot; updated from NWS/NWPS issuance __ISSUED__</div>
  <div class="live-badge"><span class="live-dot"></span>Active flood in progress &mdash; Lake Harney is in major flood stage right now</div>
  <h1>Two gauges ahead</h1>
  <p class="lede">
    Lake Jesup is at <b>__LASTJESUP__ ft</b> right now and rising. Feeding NOAA's own forecasts for Harney and Monroe
    through a two-input model fit on 30 years of history puts Jesup's crest at roughly
    <b>__PEAKVAL__ ft around __PEAKDATE__</b> &mdash; about as far ahead as this can honestly be forecast, since that's
    the edge of NOAA's own forecast horizon for the two upstream gauges.
  </p>

  <div class="stats">
    <div class="stat"><div class="label">Jesup, right now</div><div class="value">__LASTJESUP__ ft</div><div class="cap">rising</div></div>
    <div class="stat"><div class="label">Harney, right now</div><div class="value">__LASTH__ ft</div><div class="cap">major flood stage</div></div>
    <div class="stat"><div class="label">Monroe, right now</div><div class="value">__LASTM__ ft</div><div class="cap">approaching major</div></div>
    <div class="stat hero"><div class="label">Predicted Jesup crest</div><div class="value">__PEAKVAL__ ft</div><div class="cap">around __PEAKDATE__, &plusmn;__STORMRMSE__ ft</div></div>
  </div>

  <div class="panel">
    <h2>The next five days</h2>
    <p class="sub">Last 10 days of actual Jesup level, followed by the forecast implied by NOAA's Harney &amp; Monroe guidance. Shaded band is the model's typical storm-period error.</p>
    <div class="legend">
      <div class="legend-item"><span class="legend-dot" style="background:var(--series-actual)"></span>Actual</div>
      <div class="legend-item"><span class="legend-swatch" style="background:var(--series-hm);opacity:.6"></span>Forecast (Harney+Monroe model)</div>
    </div>
    <div class="chart-wrap" id="chartHero"></div>
    <p class="note" id="noteHero"></p>
  </div>

  <div class="panel">
    <h2>What's driving that forecast</h2>
    <p class="sub">NOAA's own stage forecasts for the two upstream gauges &mdash; this is the actual forward-looking information in the whole pipeline; everything else is just translating it into a Jesup number.</p>
    <div class="grid2">
      <div>
        <div class="legend"><div class="legend-item"><span class="legend-dot" style="background:var(--series-harney)"></span>Harney (GENF1)</div></div>
        <div class="chart-wrap" id="chartHarney"></div>
      </div>
      <div>
        <div class="legend"><div class="legend-item"><span class="legend-dot" style="background:var(--series-monroe)"></span>Monroe (SNFF1)</div></div>
        <div class="chart-wrap" id="chartMonroe"></div>
      </div>
    </div>
  </div>

  <div class="panel">
    <h2>Why Harney + Monroe, and not something simpler or fancier</h2>
    <p class="sub">Five candidate models, all evaluated on 2022 &mdash; a year held out of training entirely &mdash; specifically on the Hurricane Ian window (Sep 20&ndash;Dec 31, 2022). Lower is better.</p>
    <div class="chart-wrap" id="chartCompare"></div>
    <div class="table-scroll">
      <table class="cmp" id="cmpTable">
        <thead><tr><th>Model</th><th>Inputs</th><th>Train RMSE</th><th>Ian RMSE</th><th>Ian R&sup2;</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
    <p class="note">
      Adding Monroe cuts the Ian-window error by more than 3&times; versus Harney alone &mdash; a bigger jump than adding
      all three tributary creeks and rainfall on top. The simplest explanation: Monroe's stage reflects the backwater
      condition right at Jesup's own outlet near Sanford, which controls how freely Jesup can drain &mdash; a more direct
      physical link to Jesup's level than Harney's upstream routing, or even local rainfall.
    </p>
  </div>

  <div class="panel">
    <h2>The improvement, during the storm that broke the old model</h2>
    <p class="sub">The same Hurricane Ian window from the earlier report, this time with the two-gauge model added.</p>
    <div class="legend">
      <div class="legend-item"><span class="legend-dot" style="background:var(--series-actual)"></span>Actual</div>
      <div class="legend-item"><span class="legend-swatch" style="background:var(--series-h-only);opacity:.6"></span>Harney alone</div>
      <div class="legend-item"><span class="legend-swatch" style="background:var(--series-hm);opacity:.6"></span>Harney + Monroe</div>
    </div>
    <div class="chart-wrap" id="chartIan"></div>
  </div>

  <div class="panel">
    <h2>Doing this again, for the next flood</h2>
    <p class="sub">This whole pipeline is one script: current Harney/Monroe/Jesup readings, NOAA's forecast for the two upstream gauges, the fitted model, and a bias correction anchored to today's actual Jesup reading.</p>
    <div class="toolbox">
      <code>predict_jesup_crest.py</code> &mdash; no arguments, no API keys. Pulls live USGS and NOAA/NWPS data and prints
      the forecast trajectory and implied crest, the same way this report's numbers were produced. Rerun it any time
      Harney or Monroe heads toward flood stage again.
    </div>
  </div>

  <footer class="credits">
    Model: OLS, Jesup daily mean (SJRWMD SW_00141_LJESOV) on Harney (USGS 02234000) and Monroe (USGS 02234500) daily mean
    gage height, same day. Trained on 1996&ndash;2026 excluding 2022; evaluated out-of-sample on 2022. Live forecast uses
    NOAA/NWPS stage forecasts for GENF1 (Harney) and SNFF1 (Monroe), issued __ISSUED__, bias-corrected to the latest
    actual Jesup reading. Tributary gauges: Econlockhatchee River (02233500), Howell Creek (02234344), Gee Creek
    (02234400). Rainfall: Open-Meteo ERA5 reanalysis at the Jesup watershed centroid.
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
function fmtT(iso){
  const d = new Date(iso);
  return d.toLocaleString('en-US', {month:'short', day:'numeric', hour:'numeric', timeZone:'America/New_York'}) + ' ET';
}

const nowMs = new Date(DATA.recent_actual[DATA.recent_actual.length-1].t).getTime();

function heroChart(){
  const container = document.getElementById('chartHero');
  const W = 980, H = 340;
  const M = {l:46, r:16, t:16, b:28};
  const svg = makeSVG(container, W, H);
  const actual = DATA.recent_actual.map(r => ({t: new Date(r.t).getTime(), v: r.actual}));
  const fc = DATA.live.traj.map(r => ({t: new Date(r.t).getTime(), v: r.pred}));
  const t0 = actual[0].t, t1 = fc[fc.length-1].t;
  const x = t => M.l + (t - t0)/(t1 - t0) * (W-M.l-M.r);
  const allV = actual.map(r=>r.v).concat(fc.map(r=>r.v).concat(fc.map(r=>r.v+DATA.live.storm_rmse), fc.map(r=>r.v-DATA.live.storm_rmse)));
  let ymin = Math.min(...allV), ymax = Math.max(...allV);
  const pad = (ymax-ymin)*0.12;
  ymin -= pad; ymax += pad;
  const y = v => M.t + (1-(v-ymin)/(ymax-ymin)) * (H-M.t-M.b);

  for (let i=0;i<=4;i++){
    const v = ymin + (ymax-ymin)*i/4;
    const yy = y(v);
    svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:yy,y2:yy,class:'gridline'}));
    const lab = el('text',{x:M.l-8,y:yy+3,class:'axis-label','text-anchor':'end'});
    lab.textContent = v.toFixed(1);
    svg.appendChild(lab);
  }
  svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:H-M.b,y2:H-M.b,class:'baseline'}));
  [actual[0].t, nowMs, fc[fc.length-1].t].forEach((t,i) => {
    if (i===1){
      svg.appendChild(el('line',{x1:x(t),x2:x(t),y1:M.t,y2:H-M.b,class:'now-line'}));
    }
  });
  const dayTicks = [];
  let cur = new Date(t0); cur.setUTCHours(0,0,0,0); cur.setUTCDate(cur.getUTCDate()+1);
  while (cur.getTime() < t1){ dayTicks.push(cur.getTime()); cur = new Date(cur.getTime()+86400000); }
  dayTicks.forEach(t => {
    const xx = x(t);
    const lab = el('text',{x:xx,y:H-M.b+18,class:'axis-label','text-anchor':'middle'});
    lab.textContent = new Date(t).toLocaleDateString('en-US',{month:'short',day:'numeric',timeZone:'America/New_York'});
    svg.appendChild(lab);
  });

  let bandTop = `M${x(fc[0].t).toFixed(1)},${y(fc[0].v+DATA.live.storm_rmse).toFixed(1)} `;
  fc.forEach(p => bandTop += `L${x(p.t).toFixed(1)},${y(p.v+DATA.live.storm_rmse).toFixed(1)} `);
  let bandBot = '';
  fc.slice().reverse().forEach(p => bandBot += `L${x(p.t).toFixed(1)},${y(p.v-DATA.live.storm_rmse).toFixed(1)} `);
  svg.appendChild(el('path',{d:bandTop+bandBot+'Z', class:'band'}));

  let dA = ''; actual.forEach((p,i) => dA += `${i===0?'M':'L'}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)} `);
  svg.appendChild(el('path',{d:dA.trim(), class:'line-actual'}));
  let dF = `M${x(actual[actual.length-1].t).toFixed(1)},${y(actual[actual.length-1].v).toFixed(1)} `;
  fc.forEach(p => dF += `L${x(p.t).toFixed(1)},${y(p.v).toFixed(1)} `);
  svg.appendChild(el('path',{d:dF.trim(), class:'line-pred'}));

  const peak = fc.reduce((a,b)=> b.v>a.v?b:a, fc[0]);
  svg.appendChild(el('circle',{cx:x(peak.t), cy:y(peak.v), r:4.5, class:'peak-dot'}));

  const hoverLine = el('line',{class:'hover-line',y1:M.t,y2:H-M.b,x1:-10,x2:-10});
  svg.appendChild(hoverLine);
  const allPts = actual.concat(fc);
  const capture = el('rect',{x:M.l,y:M.t,width:W-M.l-M.r,height:H-M.t-M.b,fill:'transparent'});
  svg.appendChild(capture);
  capture.addEventListener('mousemove', (ev) => {
    const box = svg.getBoundingClientRect();
    const px = (ev.clientX-box.left)*(W/box.width);
    const frac = Math.min(1,Math.max(0,(px-M.l)/(W-M.l-M.r)));
    const t = t0 + frac*(t1-t0);
    let idx = 0, best = Infinity;
    allPts.forEach((p,i) => { const d = Math.abs(p.t-t); if (d<best){best=d; idx=i;} });
    const p = allPts[idx];
    hoverLine.setAttribute('x1', x(p.t)); hoverLine.setAttribute('x2', x(p.t));
    const label = p.t > nowMs ? 'forecast' : 'actual';
    showTooltip(container, x(p.t), y(p.v), `<b>${fmtT(new Date(p.t).toISOString())}</b><br>${label}: ${p.v.toFixed(2)} ft`);
  });
  capture.addEventListener('mouseleave', () => { hideTooltip(); hoverLine.setAttribute('x1',-10); hoverLine.setAttribute('x2',-10); });
}
heroChart();

document.getElementById('noteHero').innerHTML =
  `Predicted crest: <b>${DATA.live.peak_val.toFixed(2)} ft</b> around ${fmtT(DATA.live.peak_t)}. ` +
  `Bias correction applied right now: ${DATA.live.bias>=0?'+':''}${DATA.live.bias.toFixed(3)} ft &mdash; small, meaning the model already tracks current conditions closely.`;

function miniChart(containerId, key, cls){
  const container = document.getElementById(containerId);
  const W = 460, H = 180;
  const M = {l:40, r:12, t:10, b:24};
  const svg = makeSVG(container, W, H);
  const pts = DATA.live.traj.map(r => ({t: new Date(r.t).getTime(), v: r[key]}));
  const t0 = pts[0].t, t1 = pts[pts.length-1].t;
  const x = t => M.l + (t-t0)/(t1-t0)*(W-M.l-M.r);
  const vmin = Math.min(...pts.map(p=>p.v)), vmax = Math.max(...pts.map(p=>p.v));
  const pad = (vmax-vmin)*0.15 || 0.1;
  const y = v => M.t + (1-(v-(vmin-pad))/((vmax+pad)-(vmin-pad)))*(H-M.t-M.b);

  for (let i=0;i<=2;i++){
    const v = (vmin-pad) + ((vmax+pad)-(vmin-pad))*i/2;
    const yy = y(v);
    svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:yy,y2:yy,class:'gridline'}));
    const lab = el('text',{x:M.l-6,y:yy+3,class:'axis-label','text-anchor':'end'});
    lab.textContent = v.toFixed(1);
    svg.appendChild(lab);
  }
  svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:H-M.b,y2:H-M.b,class:'baseline'}));
  [pts[0].t, pts[pts.length-1].t].forEach(t => {
    const lab = el('text',{x:x(t),y:H-M.b+15,class:'axis-label','text-anchor':t===pts[0].t?'start':'end'});
    lab.textContent = new Date(t).toLocaleDateString('en-US',{month:'short',day:'numeric',timeZone:'America/New_York'});
    svg.appendChild(lab);
  });
  let d = ''; pts.forEach((p,i) => d += `${i===0?'M':'L'}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)} `);
  svg.appendChild(el('path',{d:d.trim(), class:cls}));

  const hoverLine = el('line',{class:'hover-line',y1:M.t,y2:H-M.b,x1:-10,x2:-10});
  svg.appendChild(hoverLine);
  const capture = el('rect',{x:M.l,y:M.t,width:W-M.l-M.r,height:H-M.t-M.b,fill:'transparent'});
  svg.appendChild(capture);
  capture.addEventListener('mousemove', (ev) => {
    const box = svg.getBoundingClientRect();
    const px = (ev.clientX-box.left)*(W/box.width);
    const frac = Math.min(1,Math.max(0,(px-M.l)/(W-M.l-M.r)));
    const t = t0 + frac*(t1-t0);
    let idx = 0, best = Infinity;
    pts.forEach((p,i) => { const dd = Math.abs(p.t-t); if (dd<best){best=dd; idx=i;} });
    const p = pts[idx];
    hoverLine.setAttribute('x1', x(p.t)); hoverLine.setAttribute('x2', x(p.t));
    showTooltip(container, x(p.t), y(p.v), `<b>${fmtT(new Date(p.t).toISOString())}</b><br>${p.v.toFixed(2)} ft`);
  });
  capture.addEventListener('mouseleave', () => { hideTooltip(); hoverLine.setAttribute('x1',-10); hoverLine.setAttribute('x2',-10); });
}
miniChart('chartHarney', 'harney', 'line-harney');
miniChart('chartMonroe', 'monroe', 'line-monroe');

function drawCompare(){
  const container = document.getElementById('chartCompare');
  const W = 980, H = 260;
  const M = {l:46, r:16, t:14, b:70};
  const svg = makeSVG(container, W, H);
  const items = DATA.comparison;
  const maxR = Math.max(...items.map(d=>d.ian_rmse));
  const bw = (W-M.l-M.r)/items.length;
  const y = v => M.t + (1 - v/maxR) * (H-M.t-M.b);

  for (let i=0;i<=3;i++){
    const v = maxR*i/3;
    const yy = y(v);
    svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:yy,y2:yy,class:'gridline'}));
    const lab = el('text',{x:M.l-8,y:yy+3,class:'axis-label','text-anchor':'end'});
    lab.textContent = v.toFixed(2);
    svg.appendChild(lab);
  }
  svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:H-M.b,y2:H-M.b,class:'baseline'}));

  items.forEach((d,i) => {
    const isBest = d.key === 'harney_monroe';
    const bar = el('rect',{x:M.l+i*bw+bw*0.15, y:y(d.ian_rmse), width:bw*0.7, height:Math.max(H-M.b-y(d.ian_rmse),0),
      class: isBest ? 'bar' : 'bar base'});
    svg.appendChild(bar);
    bar.addEventListener('mousemove', (ev) => {
      const box = svg.getBoundingClientRect();
      showTooltip(container, (ev.clientX-box.left)*(W/box.width), y(d.ian_rmse), `<b>${d.label}</b><br>Ian RMSE ${d.ian_rmse.toFixed(3)} ft<br>Ian R&sup2; ${d.ian_r2.toFixed(3)}`);
    });
    bar.addEventListener('mouseleave', hideTooltip);
    const words = d.label.split(' ');
    words.forEach((w, wi) => {
      const lab = el('text',{x:M.l+i*bw+bw/2,y:H-M.b+16+wi*12,class:'axis-label','text-anchor':'middle'});
      lab.textContent = w;
      svg.appendChild(lab);
    });
  });
}
drawCompare();

const tbody = document.querySelector('#cmpTable tbody');
DATA.comparison.forEach(d => {
  const tr = document.createElement('tr');
  if (d.key === 'harney_monroe') tr.className = 'best';
  tr.innerHTML = `<td>${d.label}</td><td>${d.n_features}</td><td>${d.train_rmse.toFixed(3)}</td><td>${d.ian_rmse.toFixed(3)}</td><td>${d.ian_r2.toFixed(3)}</td>`;
  tbody.appendChild(tr);
});

function drawIan(){
  const container = document.getElementById('chartIan');
  const W = 980, H = 300;
  const M = {l:46, r:16, t:14, b:28};
  const svg = makeSVG(container, W, H);
  const rows = DATA.series;
  const t0 = new Date(rows[0].date+'T00:00:00Z').getTime();
  const t1 = new Date(rows[rows.length-1].date+'T00:00:00Z').getTime();
  const x = t => M.l + (t-t0)/(t1-t0)*(W-M.l-M.r);
  const keys = ['actual','pred_h','pred_hm'];
  let ymin=Infinity, ymax=-Infinity;
  rows.forEach(r => keys.forEach(k => { if (r[k]!=null){ if(r[k]<ymin)ymin=r[k]; if(r[k]>ymax)ymax=r[k]; }}));
  const pad=(ymax-ymin)*0.1; ymin-=pad; ymax+=pad;
  const y = v => M.t + (1-(v-ymin)/(ymax-ymin))*(H-M.t-M.b);

  for (let i=0;i<=4;i++){
    const v = ymin+(ymax-ymin)*i/4;
    const yy=y(v);
    svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:yy,y2:yy,class:'gridline'}));
    const lab = el('text',{x:M.l-8,y:yy+3,class:'axis-label','text-anchor':'end'});
    lab.textContent = v.toFixed(1);
    svg.appendChild(lab);
  }
  svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:H-M.b,y2:H-M.b,class:'baseline'}));
  const months=[]; let cur=new Date(Date.UTC(new Date(t0).getUTCFullYear(), new Date(t0).getUTCMonth(),1));
  while(cur.getTime()<=t1){ months.push(new Date(cur)); cur=new Date(Date.UTC(cur.getUTCFullYear(),cur.getUTCMonth()+2,1)); }
  months.forEach(m => {
    const t=m.getTime(); if (t<t0||t>t1) return;
    const xx=x(t);
    const lab = el('text',{x:xx,y:H-M.b+18,class:'axis-label','text-anchor':'middle'});
    lab.textContent = m.toLocaleDateString('en-US',{month:'short',year:'2-digit',timeZone:'UTC'});
    svg.appendChild(lab);
  });

  function pathFor(key, cls){
    let d=''; let started=false;
    rows.forEach(r => {
      if (r[key]==null) { started=false; return; }
      const t = new Date(r.date+'T00:00:00Z').getTime();
      d += `${started?'L':'M'}${x(t).toFixed(1)},${y(r[key]).toFixed(1)} `;
      started = true;
    });
    svg.appendChild(el('path',{d:d.trim(), class:cls}));
  }
  pathFor('pred_h','line-honly');
  pathFor('pred_hm','line-hm');
  pathFor('actual','line-actual');

  const hoverLine = el('line',{class:'hover-line',y1:M.t,y2:H-M.b,x1:-10,x2:-10});
  svg.appendChild(hoverLine);
  const capture = el('rect',{x:M.l,y:M.t,width:W-M.l-M.r,height:H-M.t-M.b,fill:'transparent'});
  svg.appendChild(capture);
  capture.addEventListener('mousemove', (ev) => {
    const box = svg.getBoundingClientRect();
    const px=(ev.clientX-box.left)*(W/box.width);
    const frac=Math.min(1,Math.max(0,(px-M.l)/(W-M.l-M.r)));
    const t = t0+frac*(t1-t0);
    let idx=0,best=Infinity;
    rows.forEach((r,i)=>{ const rt=new Date(r.date+'T00:00:00Z').getTime(); const dd=Math.abs(rt-t); if(dd<best){best=dd;idx=i;} });
    const r = rows[idx];
    const rt = new Date(r.date+'T00:00:00Z').getTime();
    hoverLine.setAttribute('x1',x(rt)); hoverLine.setAttribute('x2',x(rt));
    let html = `<b>${r.date}</b><br>Actual: ${r.actual.toFixed(2)} ft<br>`;
    if (r.pred_h!=null) html += `Harney only: ${r.pred_h.toFixed(2)} ft<br>`;
    if (r.pred_hm!=null) html += `Harney+Monroe: ${r.pred_hm.toFixed(2)} ft<br>`;
    showTooltip(container, x(rt), y(r.actual), html);
  });
  capture.addEventListener('mouseleave', () => { hideTooltip(); hoverLine.setAttribute('x1',-10); hoverLine.setAttribute('x2',-10); });
}
drawIan();
</script>
'''

HTML = HTML.replace('__DATA_JSON__', data_json)
genf1 = json.load(open('GENF1_forecast.json'))
issued = genf1['issuedTime']
HTML = HTML.replace('__ISSUED__', issued)
HTML = HTML.replace('__LASTJESUP__', f"{data['live']['last_jesup']:.2f}")
HTML = HTML.replace('__LASTH__', f"{data['live']['last_h']:.2f}")
HTML = HTML.replace('__LASTM__', f"{data['live']['last_m']:.2f}")
HTML = HTML.replace('__PEAKVAL__', f"{data['live']['peak_val']:.2f}")
import datetime as _dt
peak_dt = _dt.datetime.fromisoformat(data['live']['peak_t'].replace('Z','+00:00')).astimezone(_dt.timezone(_dt.timedelta(hours=-5)))
HTML = HTML.replace('__PEAKDATE__', '{} {}'.format(peak_dt.strftime('%b'), peak_dt.day))
HTML = HTML.replace('__STORMRMSE__', f"{data['live']['storm_rmse']:.2f}")

with open('two_gauges_ahead.html', 'w', encoding='utf-8') as f:
    f.write(HTML)
print('wrote two_gauges_ahead.html', len(HTML), 'bytes')
