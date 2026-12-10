import json

with open('ian_model_data.json') as f:
    data = json.load(f)
data_json = json.dumps(data, separators=(',', ':'))

HTML = r'''<title>The Ian Gap</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,400;8..60,600;8..60,700&family=Public+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
:root{
  color-scheme: light;
  --page-bg:#f5f8f7; --card-bg:#ffffff;
  --ink:#10191a; --ink-secondary:#445350; --ink-muted:#7c8c88;
  --divider:#d9e3e0; --accent:#1f6f68; --accent-soft:#e3f1ee;
  --badge-a-bg:rgba(42,120,214,0.12); --badge-a-fg:#1a4d87;
  --badge-p-bg:rgba(235,104,52,0.14); --badge-p-fg:#a8441c;
  --surface-1:#fcfcfb; --text-primary:#0b0b0b; --text-secondary:#52514e; --muted:#898781;
  --grid:#e1e0d9; --baseline:#c3c2b7;
  --series-a:#2a78d6; --series-p:#eb6834; --series-d:#1baf7a; --series-storm:#e34948;
}
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"]){
    color-scheme: dark;
    --page-bg:#0c1212; --card-bg:#121a19;
    --ink:#f1f5f4; --ink-secondary:#b9c8c4; --ink-muted:#7f9490;
    --divider:#223432; --accent:#6fd9cb; --accent-soft:rgba(111,217,203,0.12);
    --badge-a-bg:rgba(57,135,229,0.18); --badge-a-fg:#a9cdf5;
    --badge-p-bg:rgba(217,89,38,0.22); --badge-p-fg:#f3b48d;
    --surface-1:#1a1a19; --text-primary:#ffffff; --text-secondary:#c3c2b7; --muted:#898781;
    --grid:#2c2c2a; --baseline:#383835;
    --series-a:#3987e5; --series-p:#d95926; --series-d:#199e70; --series-storm:#e66767;
  }
}
:root[data-theme="dark"]{
  color-scheme: dark;
  --page-bg:#0c1212; --card-bg:#121a19;
  --ink:#f1f5f4; --ink-secondary:#b9c8c4; --ink-muted:#7f9490;
  --divider:#223432; --accent:#6fd9cb; --accent-soft:rgba(111,217,203,0.12);
  --badge-a-bg:rgba(57,135,229,0.18); --badge-a-fg:#a9cdf5;
  --badge-p-bg:rgba(217,89,38,0.22); --badge-p-fg:#f3b48d;
  --surface-1:#1a1a19; --text-primary:#ffffff; --text-secondary:#c3c2b7; --muted:#898781;
  --grid:#2c2c2a; --baseline:#383835;
  --series-a:#3987e5; --series-p:#d95926; --series-d:#199e70; --series-storm:#e66767;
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
.lede{max-width:66ch; font-size:1.08rem; line-height:1.65; color:var(--ink-secondary); margin:0 0 2.5rem;}
.badge{
  display:inline-flex; align-items:center; gap:0.4em; font-family:'IBM Plex Mono',monospace;
  font-size:0.78rem; font-weight:500; padding:0.2em 0.6em; border-radius:999px;
}
.badge.a{background:var(--badge-a-bg); color:var(--badge-a-fg);}
.badge.p{background:var(--badge-p-bg); color:var(--badge-p-fg);}
.stats{
  display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:1px;
  background:var(--divider); border:1px solid var(--divider); border-radius:12px; overflow:hidden; margin-bottom:3rem;
}
.stat{background:var(--card-bg); padding:1.25rem 1.3rem;}
.stat.flag{background:var(--card-bg); box-shadow:inset 3px 0 0 var(--series-storm);}
.stat .label{font-size:0.72rem; color:var(--ink-muted); text-transform:uppercase; letter-spacing:0.06em;}
.stat .value{
  font-family:'IBM Plex Mono',monospace; font-variant-numeric:tabular-nums; font-weight:500;
  font-size:1.55rem; margin:0.25rem 0 0.2rem; color:var(--ink);
}
.stat .cap{font-size:0.78rem; color:var(--ink-secondary); line-height:1.4;}
.panel{
  background:var(--card-bg); border:1px solid var(--divider); border-radius:14px;
  padding:1.75rem 1.75rem 1.4rem; margin-bottom:1.5rem;
}
.panel h2{font-family:'Source Serif 4', Georgia, serif; font-size:1.3rem; font-weight:600; margin:0 0 0.2rem;}
.panel .sub{font-size:0.92rem; color:var(--ink-secondary); margin:0 0 1rem; max-width:70ch; line-height:1.55;}
.legend{display:flex; gap:1.4rem; margin-bottom:0.6rem; flex-wrap:wrap; align-items:center;}
.legend-item{display:flex; align-items:center; gap:0.5em; font-size:0.86rem; color:var(--ink-secondary);}
.legend-dot{width:10px; height:10px; border-radius:50%; flex:none;}
.legend-swatch{width:14px; height:10px; border-radius:2px; flex:none;}
.chart-wrap{position:relative; width:100%;}
svg.chart{display:block; width:100%; height:auto; overflow:visible;}
.gridline{stroke:var(--grid); stroke-width:1;}
.baseline{stroke:var(--baseline); stroke-width:1;}
.axis-label{fill:var(--muted); font-size:11px; font-family:'IBM Plex Mono',monospace;}
.line-a{fill:none; stroke:var(--series-a); stroke-width:2;}
.line-p{fill:none; stroke:var(--series-p); stroke-width:2; stroke-dasharray:5 3;}
.line-d{fill:none; stroke:var(--series-d); stroke-width:1.6;}
.area-d{fill:var(--series-d); opacity:0.14;}
.zero-line{stroke:var(--muted); stroke-width:1; opacity:0.6;}
.storm-band{fill:var(--series-storm); opacity:0.07;}
.storm-line{stroke:var(--series-storm); stroke-width:1.2; stroke-dasharray:3 3; opacity:0.85;}
.hover-line{stroke:var(--ink-muted); stroke-width:1; pointer-events:none;}
.tooltip{
  position:absolute; pointer-events:none; background:var(--ink); color:var(--page-bg);
  font-family:'IBM Plex Mono',monospace; font-size:0.76rem; padding:0.5em 0.7em; border-radius:8px;
  line-height:1.5; white-space:nowrap; transform:translate(-50%,-110%); opacity:0; transition:opacity 0.08s;
  z-index:5; box-shadow:0 4px 14px rgba(0,0,0,0.22);
}
.tooltip.show{opacity:1;}
.bar{fill:var(--series-d);}
.bar.flag{fill:var(--series-storm);}
.bar:hover{opacity:0.78;}
.note{font-size:0.86rem; color:var(--ink-secondary); margin-top:0.9rem; line-height:1.55;}
footer.credits{margin-top:2.5rem; font-size:0.8rem; color:var(--ink-muted); line-height:1.6;}
</style>

<div class="wrap">
  <div class="eyebrow">Linear model &middot; Lake Harney &rarr; Lake Jesup &middot; 1996&ndash;2026</div>
  <h1>The Ian gap</h1>
  <p class="lede">
    A model with one input &mdash; <span class="badge a">Jesup actual</span> predicted from
    <span class="badge p">Harney, one day prior</span> &mdash; fit on 30 years of daily levels and tested on
    2022, a year it never saw in training. The fit holds almost perfectly for nine months.
    Then Hurricane Ian makes landfall on September 28, and the model stops tracking the lake.
  </p>

  <div class="stats">
    <div class="stat"><div class="label">Baseline fit</div><div class="value">R&sup2; __TRAINR2__</div><div class="cap">30-yr training set, RMSE __TRAINRMSE__ ft</div></div>
    <div class="stat"><div class="label">2022, full year</div><div class="value">RMSE __FULL2022RMSE__ ft</div><div class="cap">held-out test year &mdash; worst of any year on record</div></div>
    <div class="stat"><div class="label">2022, calm months</div><div class="value">RMSE __RESTRMSE__ ft</div><div class="cap">Jan&ndash;Aug &amp; Dec, excluding the storm window</div></div>
    <div class="stat flag"><div class="label">Sep 20 &ndash; Dec 31, 2022</div><div class="value">RMSE __IANRMSE__ ft</div><div class="cap">__IANRATIO__&times; the calm-month error</div></div>
    <div class="stat flag"><div class="label">Worst single day</div><div class="value">__MAXERR__ ft off</div><div class="cap">Sept 29 &mdash; the day after landfall</div></div>
  </div>

  <div class="panel">
    <h2>Watching the model fall behind</h2>
    <p class="sub">Daily Lake Jesup level: actual vs. what the Harney-only model predicted. The shaded band is the Sept 20 &ndash; Dec 31 window; the dashed red line marks Ian's Florida landfall, Sept 28, 2022.</p>
    <div class="legend">
      <div class="legend-item"><span class="legend-dot" style="background:var(--series-a)"></span>Actual (SJRWMD)</div>
      <div class="legend-item"><span class="legend-swatch" style="background:var(--series-p);opacity:.6"></span>Model prediction</div>
    </div>
    <div class="chart-wrap" id="chartA"></div>
  </div>

  <div class="panel">
    <h2>The error itself</h2>
    <p class="sub">Actual minus predicted. Near zero all year &mdash; then a sustained miss of a foot or more for weeks after landfall.</p>
    <div class="chart-wrap" id="chartB"></div>
    <p class="note" id="noteB"></p>
  </div>

  <div class="panel">
    <h2>Every year, ranked by how wrong the model was</h2>
    <p class="sub">Same model, evaluated year by year. 2022 isn't a marginally bad year &mdash; it's the clear outlier across three decades.</p>
    <div class="chart-wrap" id="chartC"></div>
  </div>

  <footer class="credits">
    Model: ordinary least squares, Jesup daily mean level (SJRWMD) regressed on Harney daily mean gage height (USGS 02234000) one day prior &mdash;
    the lag with peak cross-correlation (r=0.983 vs r=0.982 at zero lag; the two are essentially simultaneous, consistent with both lakes
    responding to the same regional rainfall rather than a slow river-routing delay). Trained on 1996&ndash;2026 excluding 2022 entirely; evaluated
    out-of-sample on 2022. No discharge, no rainfall, no other inputs &mdash; Harney height alone.
  </footer>
</div>

<div class="tooltip" id="tooltip"></div>

<script>
const DATA = __DATA_JSON__;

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

const ZOOM_START = '2022-06-01', ZOOM_END = '2023-02-01';
const zoom = DATA.series.filter(d => d.date >= ZOOM_START && d.date <= ZOOM_END);
const ianStart = DATA.ian_start, ianEnd = DATA.ian_end;
const landfall = '2022-09-28';

function timeAxisChart(containerId, opts){
  const container = document.getElementById(containerId);
  const W = 980, H = opts.height;
  const M = {l:46, r:16, t:14, b:28};
  const svg = makeSVG(container, W, H);
  const rows = zoom;
  const t0 = new Date(rows[0].date+'T00:00:00Z').getTime();
  const t1 = new Date(rows[rows.length-1].date+'T00:00:00Z').getTime();
  const x = t => M.l + (t - t0) / (t1 - t0) * (W - M.l - M.r);

  let ymin = Infinity, ymax = -Infinity;
  opts.keys.forEach(k => rows.forEach(d => {
    const v = d[k]; if (v < ymin) ymin = v; if (v > ymax) ymax = v;
  }));
  const pad = (ymax - ymin) * 0.1 || 0.1;
  ymin -= pad; ymax += pad;
  const y = v => M.t + (1 - (v - ymin)/(ymax - ymin)) * (H - M.t - M.b);

  const bandX0 = x(new Date(ianStart+'T00:00:00Z').getTime());
  const bandX1 = x(new Date(ianEnd+'T00:00:00Z').getTime());
  svg.appendChild(el('rect',{x:bandX0,y:M.t,width:Math.max(bandX1-bandX0,0),height:H-M.t-M.b,class:'storm-band'}));
  const landfallX = x(new Date(landfall+'T00:00:00Z').getTime());
  svg.appendChild(el('line',{x1:landfallX,x2:landfallX,y1:M.t,y2:H-M.b,class:'storm-line'}));

  for (let i=0;i<=4;i++){
    const v = ymin + (ymax-ymin)*i/4;
    const yy = y(v);
    svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:yy,y2:yy,class:'gridline'}));
    const lab = el('text',{x:M.l-8,y:yy+3,class:'axis-label','text-anchor':'end'});
    lab.textContent = v.toFixed(1);
    svg.appendChild(lab);
  }
  if (opts.zeroLine){
    const yy = y(0);
    svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:yy,y2:yy,class:'zero-line'}));
  }
  const months = [];
  let cur = new Date(Date.UTC(new Date(t0).getUTCFullYear(), new Date(t0).getUTCMonth(), 1));
  while (cur.getTime() <= t1){
    months.push(new Date(cur));
    cur = new Date(Date.UTC(cur.getUTCFullYear(), cur.getUTCMonth()+2, 1));
  }
  months.forEach(m => {
    const t = m.getTime();
    if (t < t0 || t > t1) return;
    const xx = x(t);
    const lab = el('text',{x:xx,y:H-M.b+18,class:'axis-label','text-anchor':'middle'});
    lab.textContent = m.toLocaleDateString('en-US',{month:'short',year:'2-digit',timeZone:'UTC'});
    svg.appendChild(lab);
  });
  svg.appendChild(el('line',{x1:M.l,x2:W-M.r,y1:H-M.b,y2:H-M.b,class:'baseline'}));

  opts.series.forEach(s => {
    let d = '';
    rows.forEach((pt,i) => {
      const t = new Date(pt.date+'T00:00:00Z').getTime();
      const cmd = i===0 ? 'M' : 'L';
      d += `${cmd}${x(t).toFixed(1)},${y(pt[s.key]).toFixed(1)} `;
    });
    if (s.area){
      const zeroY = y(0);
      let back = '';
      rows.slice().reverse().forEach(pt => {
        const t = new Date(pt.date+'T00:00:00Z').getTime();
        back += `L${x(t).toFixed(1)},${zeroY.toFixed(1)} `;
      });
      svg.appendChild(el('path',{d:d+back+'Z', class:'area-d'}));
    }
    svg.appendChild(el('path',{d:d.trim(), class:s.cls}));
  });

  const hoverLine = el('line',{class:'hover-line',y1:M.t,y2:H-M.b,x1:-10,x2:-10});
  svg.appendChild(hoverLine);
  const dots = opts.series.map(s => {
    const c = el('circle',{r:3.5});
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
    const idx = bisectDate(rows, t);
    const pt = rows[idx];
    const ptT = new Date(pt.date+'T00:00:00Z').getTime();
    hoverLine.setAttribute('x1', x(ptT)); hoverLine.setAttribute('x2', x(ptT));
    let text = `<b>${fmtDateFull(pt.date)}</b><br>`;
    opts.series.forEach((s,i) => {
      dots[i].setAttribute('cx', x(ptT));
      dots[i].setAttribute('cy', y(pt[s.key]));
      text += `${s.label}: ${pt[s.key].toFixed(2)} ft<br>`;
    });
    showTooltip(container, x(ptT), y(pt[opts.series[0].key]), text);
  });
  capture.addEventListener('mouseleave', () => { hideTooltip(); hoverLine.setAttribute('x1',-10); hoverLine.setAttribute('x2',-10); });
}

timeAxisChart('chartA', {height:320, zeroLine:false,
  series:[{key:'actual', cls:'line-a', colorVar:'--series-a', label:'Actual'},
          {key:'pred', cls:'line-p', colorVar:'--series-p', label:'Predicted'}]});

timeAxisChart('chartB', {height:200, zeroLine:true,
  series:[{key:'resid', cls:'line-d', colorVar:'--series-d', label:'Residual', area:true}]});

document.getElementById('noteB').innerHTML =
  `Peak miss: <b>${DATA.full2022.max_abs_err.toFixed(2)} ft</b> on ${fmtDateFull(DATA.full2022.max_err_date)}. ` +
  `Jesup rose <b>${DATA.actual_rise.toFixed(2)} ft</b> from its pre-storm level to its peak on ${fmtDateFull(DATA.peak_actual_date)}; ` +
  `the model, working only from Harney's lagged level, implied a rise of just <b>${DATA.predicted_rise.toFixed(2)} ft</b> &mdash; ` +
  `it caught about ${Math.round(100*DATA.predicted_rise/DATA.actual_rise)}% of the actual surge, and caught it late.`;

function drawYearly(containerId){
  const container = document.getElementById(containerId);
  const W = 980, H = 260;
  const M = {l:44, r:16, t:14, b:30};
  const svg = makeSVG(container, W, H);
  const years = DATA.yearly;
  const maxR = Math.max(...years.map(y=>y.rmse));
  const bw = (W-M.l-M.r)/years.length;
  const x = i => M.l + i*bw;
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

  years.forEach((yr,i) => {
    const isFlag = yr.year === 2022;
    const bar = el('rect',{x:x(i)+1, y:y(yr.rmse), width:Math.max(bw-2,1), height:Math.max(H-M.b-y(yr.rmse),0),
      class: isFlag ? 'bar flag' : 'bar'});
    svg.appendChild(bar);
    bar.addEventListener('mousemove', (ev) => {
      const box = svg.getBoundingClientRect();
      showTooltip(container, (ev.clientX-box.left)*(W/box.width), y(yr.rmse), `<b>${yr.year}</b><br>RMSE ${yr.rmse.toFixed(3)} ft<br>n=${yr.n} days`);
    });
    bar.addEventListener('mouseleave', hideTooltip);
    if (i % 5 === 0 || isFlag){
      const lab = el('text',{x:x(i)+bw/2,y:H-M.b+16,class:'axis-label','text-anchor':'middle'});
      lab.textContent = "'" + String(yr.year).slice(2);
      svg.appendChild(lab);
    }
  });
}
drawYearly('chartC');
</script>
'''

HTML = HTML.replace('__DATA_JSON__', data_json)
HTML = HTML.replace('__TRAINR2__', f"{data['train_r2']:.3f}")
HTML = HTML.replace('__TRAINRMSE__', f"{data['train_rmse']:.3f}")
HTML = HTML.replace('__FULL2022RMSE__', f"{data['full2022']['rmse']:.3f}")
HTML = HTML.replace('__RESTRMSE__', f"{data['rest_2022']['rmse']:.3f}")
HTML = HTML.replace('__IANRMSE__', f"{data['ian_window']['rmse']:.3f}")
HTML = HTML.replace('__IANRATIO__', f"{data['ian_window']['rmse']/data['rest_2022']['rmse']:.1f}")
HTML = HTML.replace('__MAXERR__', f"{data['full2022']['max_abs_err']:.2f}")

with open('ian_breakdown.html', 'w', encoding='utf-8') as f:
    f.write(HTML)
print('wrote ian_breakdown.html', len(HTML), 'bytes')
