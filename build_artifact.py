import json

with open('jesup_compare_data.json') as f:
    data = json.load(f)
data_json = json.dumps(data, separators=(',', ':'))

HTML = r'''<title>Two Gages, One Lake</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,400;8..60,600;8..60,700&family=Public+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
:root{
  color-scheme: light;
  --page-bg:#f5f8f7; --card-bg:#ffffff;
  --ink:#10191a; --ink-secondary:#445350; --ink-muted:#7c8c88;
  --divider:#d9e3e0; --accent:#1f6f68; --accent-soft:#e3f1ee;
  --badge-j-bg:rgba(42,120,214,0.12); --badge-j-fg:#1a4d87;
  --badge-o-bg:rgba(235,104,52,0.14); --badge-o-fg:#a8441c;
  --surface-1:#fcfcfb; --text-primary:#0b0b0b; --text-secondary:#52514e; --muted:#898781;
  --grid:#e1e0d9; --baseline:#c3c2b7;
  --series-j:#2a78d6; --series-o:#eb6834; --series-d:#1baf7a;
}
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"]){
    color-scheme: dark;
    --page-bg:#0c1212; --card-bg:#121a19;
    --ink:#f1f5f4; --ink-secondary:#b9c8c4; --ink-muted:#7f9490;
    --divider:#223432; --accent:#6fd9cb; --accent-soft:rgba(111,217,203,0.12);
    --badge-j-bg:rgba(57,135,229,0.18); --badge-j-fg:#a9cdf5;
    --badge-o-bg:rgba(217,89,38,0.22); --badge-o-fg:#f3b48d;
    --surface-1:#1a1a19; --text-primary:#ffffff; --text-secondary:#c3c2b7; --muted:#898781;
    --grid:#2c2c2a; --baseline:#383835;
    --series-j:#3987e5; --series-o:#d95926; --series-d:#199e70;
  }
}
:root[data-theme="dark"]{
  color-scheme: dark;
  --page-bg:#0c1212; --card-bg:#121a19;
  --ink:#f1f5f4; --ink-secondary:#b9c8c4; --ink-muted:#7f9490;
  --divider:#223432; --accent:#6fd9cb; --accent-soft:rgba(111,217,203,0.12);
  --badge-j-bg:rgba(57,135,229,0.18); --badge-j-fg:#a9cdf5;
  --badge-o-bg:rgba(217,89,38,0.22); --badge-o-fg:#f3b48d;
  --surface-1:#1a1a19; --text-primary:#ffffff; --text-secondary:#c3c2b7; --muted:#898781;
  --grid:#2c2c2a; --baseline:#383835;
  --series-j:#3987e5; --series-o:#d95926; --series-d:#199e70;
}
*{box-sizing:border-box;}
html,body{margin:0;}
body{
  background:var(--page-bg); color:var(--ink);
  font-family:'Public Sans', system-ui, -apple-system, "Segoe UI", sans-serif;
  -webkit-font-smoothing:antialiased;
}
.wrap{max-width:1140px; margin:0 auto; padding:3.5rem 1.5rem 5rem;}
.eyebrow{
  font-family:'IBM Plex Mono', monospace; font-size:0.72rem; letter-spacing:0.12em;
  text-transform:uppercase; color:var(--accent); font-weight:500;
}
h1{
  font-family:'Source Serif 4', Georgia, serif; font-weight:600;
  font-size:clamp(2rem,4.2vw,2.9rem); line-height:1.08; margin:0.5rem 0 1rem;
  text-wrap:balance; letter-spacing:-0.01em;
}
.lede{
  max-width:62ch; font-size:1.08rem; line-height:1.65; color:var(--ink-secondary); margin:0 0 2.5rem;
}
.badge{
  display:inline-flex; align-items:center; gap:0.4em; font-family:'IBM Plex Mono',monospace;
  font-size:0.78rem; font-weight:500; padding:0.2em 0.6em; border-radius:999px;
}
.badge.j{background:var(--badge-j-bg); color:var(--badge-j-fg);}
.badge.o{background:var(--badge-o-bg); color:var(--badge-o-fg);}
.stats{
  display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:1px;
  background:var(--divider); border:1px solid var(--divider); border-radius:12px; overflow:hidden; margin-bottom:3rem;
}
.stat{background:var(--card-bg); padding:1.25rem 1.4rem;}
.stat .label{font-size:0.74rem; color:var(--ink-muted); text-transform:uppercase; letter-spacing:0.07em;}
.stat .value{
  font-family:'IBM Plex Mono',monospace; font-variant-numeric:tabular-nums; font-weight:500;
  font-size:1.65rem; margin:0.25rem 0 0.2rem; color:var(--ink);
}
.stat .cap{font-size:0.82rem; color:var(--ink-secondary); line-height:1.4;}
.panel{
  background:var(--card-bg); border:1px solid var(--divider); border-radius:14px;
  padding:1.75rem 1.75rem 1.4rem; margin-bottom:1.5rem;
}
.panel h2{
  font-family:'Source Serif 4', Georgia, serif; font-size:1.3rem; font-weight:600; margin:0 0 0.2rem;
}
.panel .sub{font-size:0.92rem; color:var(--ink-secondary); margin:0 0 1rem; max-width:68ch; line-height:1.55;}
.legend{display:flex; gap:1.4rem; margin-bottom:0.6rem; flex-wrap:wrap;}
.legend-item{display:flex; align-items:center; gap:0.5em; font-size:0.86rem; color:var(--ink-secondary);}
.legend-dot{width:10px; height:10px; border-radius:50%; flex:none;}
.chart-wrap{position:relative; width:100%;}
svg.chart{display:block; width:100%; height:auto; overflow:visible;}
.gridline{stroke:var(--grid); stroke-width:1;}
.baseline{stroke:var(--baseline); stroke-width:1;}
.axis-label{fill:var(--muted); font-size:11px; font-family:'IBM Plex Mono',monospace;}
.line-j{fill:none; stroke:var(--series-j); stroke-width:2;}
.line-o{fill:none; stroke:var(--series-o); stroke-width:2;}
.line-d{fill:none; stroke:var(--series-d); stroke-width:2;}
.area-d{fill:var(--series-d); opacity:0.12;}
.mean-line{stroke:var(--series-d); stroke-width:1.3; stroke-dasharray:4 4; opacity:0.7;}
.zero-line{stroke:var(--muted); stroke-width:1; opacity:0.6;}
.hover-line{stroke:var(--ink-muted); stroke-width:1; pointer-events:none;}
.hover-dot{pointer-events:none;}
.tooltip{
  position:absolute; pointer-events:none; background:var(--ink); color:var(--page-bg);
  font-family:'IBM Plex Mono',monospace; font-size:0.76rem; padding:0.5em 0.7em; border-radius:8px;
  line-height:1.5; white-space:nowrap; transform:translate(-50%,-110%); opacity:0; transition:opacity 0.08s;
  z-index:5; box-shadow:0 4px 14px rgba(0,0,0,0.22);
}
.tooltip.show{opacity:1;}
.tooltip b{color:inherit;}
.grid2{display:grid; grid-template-columns:1fr 1fr; gap:1.5rem;}
@media (max-width:760px){ .grid2{grid-template-columns:1fr;} }
.bar{fill:var(--series-d);}
.bar:hover{opacity:0.75;}
.scatter-dot{fill:var(--series-j); opacity:0.45;}
.trend-line{stroke:var(--series-o); stroke-width:2; stroke-dasharray:0;}
.note{font-size:0.86rem; color:var(--ink-secondary); margin-top:0.9rem; line-height:1.55;}
table.ledger{width:100%; border-collapse:collapse; font-size:0.88rem;}
table.ledger caption{text-align:left; margin-bottom:0.8rem;}
table.ledger th, table.ledger td{
  padding:0.5em 0.9em; text-align:right; border-bottom:1px solid var(--divider);
  font-family:'IBM Plex Mono',monospace; font-variant-numeric:tabular-nums;
}
table.ledger th:first-child, table.ledger td:first-child{text-align:left; font-family:'Public Sans',sans-serif;}
table.ledger thead th{
  font-family:'Public Sans',sans-serif; font-weight:600; color:var(--ink-secondary);
  font-size:0.78rem; text-transform:uppercase; letter-spacing:0.04em; border-bottom:2px solid var(--divider);
}
.table-scroll{overflow-x:auto;}
footer.credits{margin-top:2.5rem; font-size:0.8rem; color:var(--ink-muted); line-height:1.6;}
footer.credits a{color:var(--accent);}
</style>

<div class="wrap">
  <div class="eyebrow">SJRWMD SW_00141 &middot; USGS 02234435 &mdash; Lake Jesup, Florida</div>
  <h1>Two gages, one lake</h1>
  <p class="lede">
    From October 2007 to November 2025, <span class="badge j">SJRWMD telemetry</span> and
    <span class="badge o">USGS outlet gage</span> both measured water level at Lake Jesup &mdash;
    different instruments, different locations on the lake, different vertical datums.
    Here is how closely 18 years of independent readings actually agree.
  </p>

  <div class="stats">
    <div class="stat"><div class="label">Correlation</div><div class="value">__CORR__</div><div class="cap">Pearson r, hourly readings</div></div>
    <div class="stat"><div class="label">Typical offset</div><div class="value">__MEANDIFF__ ft</div><div class="cap">SJRWMD reads lower &mdash; a vertical&#8209;datum difference, not disagreement</div></div>
    <div class="stat"><div class="label">Offset spread</div><div class="value">&plusmn;__SDDIFF__ ft</div><div class="cap">standard deviation, once the offset is removed</div></div>
    <div class="stat"><div class="label">Paired readings</div><div class="value">__NPAIRS__</div><div class="cap">hourly matches, within 20 minutes of each other</div></div>
  </div>

  <div class="panel">
    <h2>Two readings of the same lake</h2>
    <p class="sub">Daily mean water level at each gage. The lines are visibly parallel throughout &mdash; and visibly separated, by a near-constant margin.</p>
    <div class="legend">
      <div class="legend-item"><span class="legend-dot" style="background:var(--series-j)"></span>SJRWMD telemetry (Lake Jesup)</div>
      <div class="legend-item"><span class="legend-dot" style="background:var(--series-o)"></span>USGS outlet gage (02234435)</div>
    </div>
    <div class="chart-wrap" id="chartA"></div>
  </div>

  <div class="panel">
    <h2>The gap between them</h2>
    <p class="sub">SJRWMD reading minus USGS outlet reading, daily mean. The dashed line marks the 18-year average offset, &minus;__MEANDIFF__ ft.</p>
    <div class="chart-wrap" id="chartB"></div>
    <p class="note" id="noteB"></p>
  </div>

  <div class="grid2">
    <div class="panel">
      <h2>Where the gap falls</h2>
      <p class="sub">Distribution of every hourly difference. Most sit tightly around the mean offset; the tail is where the two gages disagree.</p>
      <div class="chart-wrap" id="chartC"></div>
    </div>
    <div class="panel">
      <h2>Still the same line</h2>
      <p class="sub">Daily means, one gage against the other, with the offset line fit through them.</p>
      <div class="chart-wrap" id="chartD"></div>
    </div>
  </div>

  <div class="panel">
    <h2>Year by year</h2>
    <p class="sub">The offset barely moves across 18 years &mdash; consistent with a fixed datum difference between the two gages, not instrument drift.</p>
    <div class="table-scroll">
      <table class="ledger" id="ledger">
        <thead><tr><th>Year</th><th>Paired hours</th><th>Mean offset (ft)</th><th>Spread (ft)</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </div>

  <footer class="credits">
    SJRWMD telemetry via mdp.sjrwmd.com (station SW_00141_LJESOV). USGS data via the NWIS Instantaneous Values web service
    (site 02234435, parameter 00065, gage height). Readings paired by nearest timestamp within a 20-minute tolerance,
    yielding __NPAIRS__ paired readings across the full overlap window.
  </footer>
</div>

<div class="tooltip" id="tooltip"></div>

<script>
const DATA = __DATA_JSON__;

function fmtDate(iso){
  const d = new Date(iso + 'T00:00:00Z');
  return d.toLocaleDateString('en-US', {month:'short', year:'numeric', timeZone:'UTC'});
}
function fmtDateFull(iso){
  const d = new Date(iso + 'T00:00:00Z');
  return d.toLocaleDateString('en-US', {month:'short', day:'numeric', year:'numeric', timeZone:'UTC'});
}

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

function bisectDate(arr, t){
  let lo=0, hi=arr.length-1;
  while(lo<hi){
    const mid=(lo+hi)>>1;
    if (new Date(arr[mid].date+'T00:00:00Z').getTime() < t) lo=mid+1; else hi=mid;
  }
  return lo;
}

function drawTimeSeries(containerId, series, opts){
  const container = document.getElementById(containerId);
  const W = 980, H = opts.height || 320;
  const M = {l:46, r:16, t:14, b:28};
  const svg = makeSVG(container, W, H);
  const daily = DATA.daily;
  const t0 = new Date(daily[0].date+'T00:00:00Z').getTime();
  const t1 = new Date(daily[daily.length-1].date+'T00:00:00Z').getTime();
  const x = t => M.l + (t - t0) / (t1 - t0) * (W - M.l - M.r);

  let ymin = Infinity, ymax = -Infinity;
  series.forEach(s => daily.forEach(d => {
    const v = d[s.key];
    if (v < ymin) ymin = v; if (v > ymax) ymax = v;
  }));
  const pad = (ymax - ymin) * 0.08;
  ymin -= pad; ymax += pad;
  const y = v => M.t + (1 - (v - ymin)/(ymax - ymin)) * (H - M.t - M.b);

  for (let i=0;i<=4;i++){
    const v = ymin + (ymax-ymin)*i/4;
    const yy = y(v);
    svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:yy,y2:yy,class:'gridline'}));
    const lab = el('text',{x:M.l-8,y:yy+3,class:'axis-label','text-anchor':'end'});
    lab.textContent = v.toFixed(1);
    svg.appendChild(lab);
  }
  const years = [];
  for (let yr = new Date(t0).getUTCFullYear(); yr <= new Date(t1).getUTCFullYear(); yr += 2) years.push(yr);
  years.forEach(yr => {
    const t = new Date(Date.UTC(yr,0,1)).getTime();
    if (t < t0 || t > t1) return;
    const xx = x(t);
    const lab = el('text',{x:xx,y:H-M.b+18,class:'axis-label','text-anchor':'middle'});
    lab.textContent = yr;
    svg.appendChild(lab);
  });
  svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:H-M.b,y2:H-M.b,class:'baseline'}));

  if (opts.zeroLine){
    const yy = y(0);
    svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:yy,y2:yy,class:'zero-line'}));
  }
  if (opts.meanLine !== undefined){
    const yy = y(opts.meanLine);
    svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:yy,y2:yy,class:'mean-line'}));
  }

  series.forEach(s => {
    let d = '';
    daily.forEach((pt,i) => {
      const t = new Date(pt.date+'T00:00:00Z').getTime();
      const cmd = i===0 ? 'M' : 'L';
      d += `${cmd}${x(t).toFixed(1)},${y(pt[s.key]).toFixed(1)} `;
    });
    if (s.area){
      let areaD = d + `L${x(t1).toFixed(1)},${y(opts.meanLine!==undefined?opts.meanLine:0).toFixed(1)} `;
      const zero = daily.slice().reverse();
      let back = '';
      zero.forEach(pt => {
        const t = new Date(pt.date+'T00:00:00Z').getTime();
        back += `L${x(t).toFixed(1)},${y(opts.meanLine!==undefined?opts.meanLine:0).toFixed(1)} `;
      });
      svg.appendChild(el('path',{d:d+back+'Z', class:'area-d'}));
    }
    svg.appendChild(el('path',{d:d.trim(), class:s.cls}));
  });

  const hoverLine = el('line',{class:'hover-line',y1:M.t,y2:H-M.b,x1:-10,x2:-10});
  svg.appendChild(hoverLine);
  const dots = series.map(s => {
    const c = el('circle',{r:3.5, class:'hover-dot'});
    c.style.fill = `var(${s.colorVar})`;
    svg.appendChild(c);
    return c;
  });

  const capture = el('rect',{x:M.l,y:M.t,width:W-M.l-M.r,height:H-M.t-M.b,fill:'transparent'});
  svg.appendChild(capture);
  capture.addEventListener('mousemove', (ev) => {
    const box = svg.getBoundingClientRect();
    const px = (ev.clientX - box.left) * (W / box.width);
    const frac = Math.min(1, Math.max(0, (px - M.l) / (W - M.l - M.r)));
    const t = t0 + frac * (t1 - t0);
    const idx = bisectDate(daily, t);
    const pt = daily[idx];
    const ptT = new Date(pt.date+'T00:00:00Z').getTime();
    hoverLine.setAttribute('x1', x(ptT)); hoverLine.setAttribute('x2', x(ptT));
    let rows = `<b>${fmtDateFull(pt.date)}</b><br>`;
    series.forEach((s,i) => {
      dots[i].setAttribute('cx', x(ptT));
      dots[i].setAttribute('cy', y(pt[s.key]));
      rows += `${s.label}: ${pt[s.key].toFixed(2)} ft<br>`;
    });
    showTooltip(container, x(ptT), y(pt[series[0].key]), rows);
  });
  capture.addEventListener('mouseleave', () => { hideTooltip(); hoverLine.setAttribute('x1',-10); hoverLine.setAttribute('x2',-10); });
}

drawTimeSeries('chartA', [
  {key:'j', cls:'line-j', colorVar:'--series-j', label:'SJRWMD'},
  {key:'o', cls:'line-o', colorVar:'--series-o', label:'USGS outlet'}
], {height:320});

const diffDaily = DATA.daily.map(d => ({date:d.date, diff:+(d.j-d.o).toFixed(3)}));
DATA.daily.forEach((d,i) => d.diff = diffDaily[i].diff);
drawTimeSeries('chartB', [
  {key:'diff', cls:'line-d', colorVar:'--series-d', label:'SJRWMD &minus; USGS outlet', area:true}
], {height:220, zeroLine:true, meanLine:DATA.mean_diff});

document.getElementById('noteB').innerHTML =
  'Low-water stretches (2008, 2011&ndash;2012, 2017, 2024&ndash;25) show the outlet gage reading relatively higher than the main lake &mdash; ' +
  'likely because its channel location responds differently than the lake body once levels drop far enough.';

function drawHistogram(containerId){
  const container = document.getElementById(containerId);
  const W = 460, H = 300;
  const M = {l:44, r:12, t:14, b:34};
  const svg = makeSVG(container, W, H);
  const bins = DATA.hist;
  const maxN = Math.max(...bins.map(b=>b.n));
  const x = i => M.l + i/bins.length * (W-M.l-M.r);
  const bw = (W-M.l-M.r)/bins.length;
  const y = n => M.t + (1 - n/maxN) * (H-M.t-M.b);

  for (let i=0;i<=3;i++){
    const n = maxN*i/3;
    const yy = y(n);
    svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:yy,y2:yy,class:'gridline'}));
  }
  svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:H-M.b,y2:H-M.b,class:'baseline'}));

  bins.forEach((b,i) => {
    const bar = el('rect',{x:x(i)+0.5, y:y(b.n), width:Math.max(bw-1,0.5), height:Math.max(H-M.b-y(b.n),0), class:'bar'});
    svg.appendChild(bar);
    bar.addEventListener('mousemove', (ev) => {
      const box = svg.getBoundingClientRect();
      showTooltip(container, (ev.clientX-box.left)*(W/box.width), y(b.n), `${b.x0.toFixed(2)} to ${b.x1.toFixed(2)} ft<br><b>${b.n.toLocaleString()}</b> readings`);
    });
    bar.addEventListener('mouseleave', hideTooltip);
  });

  [-2,-1.5,-1,-0.5,0].forEach(v => {
    if (v < bins[0].x0 || v > bins[bins.length-1].x1) return;
    const frac = (v - bins[0].x0) / (bins[bins.length-1].x1 - bins[0].x0);
    const xx = M.l + frac*(W-M.l-M.r);
    const lab = el('text',{x:xx,y:H-M.b+16,class:'axis-label','text-anchor':'middle'});
    lab.textContent = v.toFixed(1);
    svg.appendChild(lab);
  });
  const meanFrac = (DATA.mean_diff - bins[0].x0) / (bins[bins.length-1].x1 - bins[0].x0);
  const meanX = M.l + meanFrac*(W-M.l-M.r);
  svg.appendChild(el('line',{x1:meanX,x2:meanX,y1:M.t,y2:H-M.b,class:'mean-line'}));
}
drawHistogram('chartC');

function drawScatter(containerId){
  const container = document.getElementById(containerId);
  const W = 460, H = 300;
  const M = {l:46, r:14, t:14, b:34};
  const svg = makeSVG(container, W, H);
  const pts = DATA.daily;
  const xs = pts.map(p=>p.o), ys = pts.map(p=>p.j);
  const xmin=Math.min(...xs), xmax=Math.max(...xs), ymin=Math.min(...ys), ymax=Math.max(...ys);
  const x = v => M.l + (v-xmin)/(xmax-xmin) * (W-M.l-M.r);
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
  [Math.ceil(xmin),Math.floor(xmax)].forEach(v=>{
    const xx = x(v);
    const lab = el('text',{x:xx,y:H-M.b+16,class:'axis-label','text-anchor':'middle'});
    lab.textContent = v.toFixed(0);
    svg.appendChild(lab);
  });

  const n = xs.length;
  const mx = xs.reduce((a,b)=>a+b,0)/n, my = ys.reduce((a,b)=>a+b,0)/n;
  let num=0, den=0;
  for (let i=0;i<n;i++){ num += (xs[i]-mx)*(ys[i]-my); den += (xs[i]-mx)**2; }
  const slope = num/den, intercept = my - slope*mx;
  svg.appendChild(el('line',{
    x1:x(xmin), y1:y(slope*xmin+intercept), x2:x(xmax), y2:y(slope*xmax+intercept), class:'trend-line'
  }));

  const g = el('g',{});
  svg.appendChild(g);
  pts.forEach(p => {
    const c = el('circle',{cx:x(p.o), cy:y(p.j), r:2.6, class:'scatter-dot'});
    g.appendChild(c);
    c.addEventListener('mousemove', (ev) => {
      const box = svg.getBoundingClientRect();
      showTooltip(container, (ev.clientX-box.left)*(W/box.width), (ev.clientY-box.top)*(H/box.height),
        `<b>${fmtDateFull(p.date)}</b><br>USGS outlet: ${p.o.toFixed(2)} ft<br>SJRWMD: ${p.j.toFixed(2)} ft`);
    });
    c.addEventListener('mouseleave', hideTooltip);
  });

  const eqLab = el('text',{x:M.l+6,y:M.t+14,class:'axis-label'});
  eqLab.textContent = `SJRWMD ≈ ${slope.toFixed(2)}×outlet ${intercept>=0?'+':'−'} ${Math.abs(intercept).toFixed(2)}  (r=${DATA.corr})`;
  svg.appendChild(eqLab);
}
drawScatter('chartD');

const tbody = document.querySelector('#ledger tbody');
DATA.yearly.forEach(row => {
  const tr = document.createElement('tr');
  tr.innerHTML = `<td>${row.year}</td><td>${row.n.toLocaleString()}</td><td>${row.mean_diff.toFixed(3)}</td><td>${row.sd_diff.toFixed(3)}</td>`;
  tbody.appendChild(tr);
});
</script>
'''

HTML = HTML.replace('__DATA_JSON__', data_json)
HTML = HTML.replace('__CORR__', str(data['corr']))
HTML = HTML.replace('__MEANDIFF__', f"{abs(data['mean_diff']):.2f}")
HTML = HTML.replace('__SDDIFF__', f"{data['sd_diff']:.3f}")
HTML = HTML.replace('__NPAIRS__', f"{data['n_pairs']:,}")

with open('jesup_compare.html', 'w', encoding='utf-8') as f:
    f.write(HTML)
print('wrote jesup_compare.html', len(HTML), 'bytes')
