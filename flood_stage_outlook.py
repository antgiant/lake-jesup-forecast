"""Flood-stage outlook for Lake Jesup: when will flood stage next be ENTERED or LEFT (whichever comes
next), how sure are we, and - if the lake is below flood stage with no reason to expect a return - say so.

DEFINITION (decided with the user 2026-12-29): NWS publishes NO flood stage for Lake Jesup (gauge
LKJF1 "Lake Jesup Outlet" is out of service and every category - action/minor/moderate/major - is
undefined in the NWPS API). So the project defines one by converting the official NWS flood stages of
the two upstream lakes, using 2007-2026 hourly history (jesup_harney_monroe_outlet_iv_merged.csv;
NWS stage == USGS 00065 gage height, verified against the live NWPS feed):
    Lake Harney minor flood stage 8.0 ft  -> Jesup median 4.74 ft (IQR 4.50-5.12)
    Lake Monroe minor flood stage 5.5 ft  -> Jesup median 5.27 ft (IQR 5.09-5.32)
These disagree by ~0.5 ft; the user chose the midpoint, 5.0 ft NAVD88.

HOW THE PREDICTION IS MADE
  * HIDDEN only while the event's crest is still ahead (pre-peak timing is far less accurate): a significant rise
    (>= 0.3 ft forecast, or >= 0.1 ft/day observed) reaching the 30-day high. Small rain bumps never hide it.
  * Inside the Wooley model's ~8-day horizon: first time its p50 path crosses the line, with the time its
    p05/p25/p75/p95 paths cross as the likely-early / likely-late range.
  * Beyond that horizon (the usual case right after a big flood - exiting 5.0 ft from 7+ ft takes weeks):
    flood_rollout.py - a daily level model rolled forward with climatological rain (years weighted by how
    similar their trailing-30-day rain was to now), 300 sampled futures -> exit-date distribution. Replaced
    the earlier level-analog estimate (kept below as a fallback only if the rollout cannot run).
ACCURACY (EXIT_ACCURACY above) comes from analysis/rollout_exit_backtest.py (leave-one-flood-out, 7 floods)
and, inside 8 days, from comparing archived live Wooley forecasts with reality (this event). Entry-timing
accuracy has NOT been validated; the entry range is the model's own validated per-lead error band."""
import csv, datetime, os
import numpy as np

FLOOD_STAGE_FT = 5.0
PRE_PEAK_RISE_FT = 0.3  # a forecast rise smaller than this is a 'bump', not an unreached crest
BASE = os.path.dirname(os.path.abspath(__file__))
HISTORY_CSV = os.path.join(BASE, 'jesup_harney_merged.csv')

# (lead-time bin in days until the exit, plain-English typical error). From the hindcast (analysis/
# exit_timing_hindcast.py 5.0) for > 8 days; from the live Wooley archive for <= 8 days (error at
# comparable 7-9 ft levels this event: within ~0.5 d inside 3 days; early by ~1-3 d at 4-10 d).
EXIT_ACCURACY = [
    (3,  'within about half a day'),
    (8,  'usually within 1-2 days, though the model has tended to call the exit up to ~3 days early'),
    (14, 'median error about 2 days; the actual date fell within +/-2 days only about half the time'),
    (60, 'median error about a week - future rain decides this and cannot be forecast; treat the date as a rough guide'),
    (999, 'not tested this far out; very rough'),
]
def accuracy_text(lead_days):
    for upper, text in EXIT_ACCURACY:
        if lead_days <= upper:
            return text
    return EXIT_ACCURACY[-1][1]

# ---------------------------------------------------------------------------------------------
def _episodes():
    d = {}
    for r in csv.DictReader(open(HISTORY_CSV)):
        d[datetime.date.fromisoformat(r['date'])] = float(r['jesup_water_level_ft'])
    days = sorted(d)
    full = {}
    for a, b in zip(days, days[1:]):
        full[a] = d[a]
        g = (b - a).days
        if 1 < g <= 4:
            for k in range(1, g):
                full[a + datetime.timedelta(k)] = d[a] + (d[b] - d[a]) * k / g
    full[days[-1]] = d[days[-1]]
    days = sorted(full)
    eps, cur = [], None
    for x in days:
        if full[x] >= FLOOD_STAGE_FT:
            cur = cur or [x, x]
            cur[1] = x
        elif cur:
            eps.append(cur); cur = None
    out = []
    for e in eps:
        seg = [x for x in days if e[0] <= x <= e[1]]
        if max(full[x] for x in seg) < FLOOD_STAGE_FT + 0.5:
            continue
        crest = max(seg, key=lambda x: full[x])
        exit_day = e[1] + datetime.timedelta(1)
        out.append([(x, full[x], (exit_day - x).days) for x in seg if x >= crest])
    return out

def analog_days_to_exit(level):
    """Quantiles [p5, p25, p50, p75, p95] of days from `level` (falling) until the line, over past
    episodes, or None if fewer than 2 episodes ever were at this level."""
    vals = []
    for pts in _episodes():
        cand = [p for p in pts if p[1] >= level]
        if cand and cand[-1][1] - level < 0.3:
            vals.append(cand[-1][2])
    if len(vals) < 2:
        return None
    return [float(x) for x in np.percentile(vals, [5, 25, 50, 75, 95])] + [len(vals)]

# ---------------------------------------------------------------------------------------------
def _parse(s):
    return datetime.datetime.fromisoformat(s)

def _crossing(path, above_is_flood_now):
    """path: [(datetime, value)] ascending. First interpolated time the series goes to the OTHER side of
    the line than where it started. None if it never does."""
    for (t0, v0), (t1, v1) in zip(path, path[1:]):
        if above_is_flood_now and v0 >= FLOOD_STAGE_FT > v1 or (not above_is_flood_now) and v0 < FLOOD_STAGE_FT <= v1:
            f = (FLOOD_STAGE_FT - v0) / (v1 - v0)
            return t0 + (t1 - t0) * f
    return None

def _fmt(dt_utc):
    try:
        import zoneinfo
        loc = dt_utc.astimezone(zoneinfo.ZoneInfo('America/New_York'))
    except Exception:
        loc = dt_utc
    return f'{loc.strftime("%a %b")} {loc.day}'

def _live_inputs():
    """(last4 daily-mean levels t-3..t, 30 daily rain values t-29..t, t, 24h level change ft) from live series.
    t = the last COMPLETE UTC day. Rain days the archive hasn't published yet count as 0."""
    import data_store as ds
    ser = ds.jesup_with_fallback()
    today = datetime.datetime.now(datetime.timezone.utc).date()
    t = today - datetime.timedelta(1)
    by_day = {}
    for ts, v, _ in ser:
        by_day.setdefault(ts.astimezone(datetime.timezone.utc).date(), []).append(v)
    daily = {d: sum(v) / len(v) for d, v in by_day.items()}
    last4 = [daily[t - datetime.timedelta(i)] for i in (3, 2, 1, 0)]
    rain = {ts.astimezone(datetime.timezone.utc).date(): v for ts, v in ds.jesup_rain_recent()}
    rain30 = [rain.get(t - datetime.timedelta(i), 0.0) for i in range(29, -1, -1)]
    latest = max(ser, key=lambda x: x[0])
    ago = [v for ts, v, _ in ser if abs((ts - (latest[0] - datetime.timedelta(hours=24))).total_seconds()) <= 5400]
    change24 = latest[1] - (sum(ago) / len(ago)) if ago else 0.0
    cutoff = latest[0] - datetime.timedelta(days=30)
    recent_max = max(v for ts, v, _ in ser if ts >= cutoff)
    return last4, rain30, t, change24, recent_max

def compute(data):
    """data: the fan_chart_data.json dict. Returns the outlook dict, or None while the lake is still
    rising / has not crested (pre-peak timing is not shown)."""
    level = float(data['last_jesup'])
    now = datetime.datetime.now(datetime.timezone.utc)
    pts = [p for p in data['points_p2_full'] if p['source'] == 'personal2' and p['days_ahead'] > 0]
    horizon_days = max((p['days_ahead'] for p in pts), default=0.0)

    live = None
    try:
        live = _live_inputs()
    except Exception as e:
        print(f'  flood outlook: live inputs unavailable ({type(e).__name__}: {e})')
    change24, recent_max = (live[3], live[4]) if live else (0.0, level)
    max_ahead = max((p['p50'] for p in pts), default=level)
    # PRE-PEAK = the event's crest is still ahead: a SIGNIFICANT rise (>= PRE_PEAK_RISE_FT more, or already rising
    # >= 0.1 ft/day) that would put the lake at/above its highest level of the last 30 days. A small rain bump on
    # a recession, or one that stays below the crest already reached, is NOT pre-peak (user's call 2026-12-29).
    crest_proj = max(level, max_ahead)
    sig_rise = (crest_proj - level >= PRE_PEAK_RISE_FT) or (change24 >= 0.1)
    at_top = crest_proj >= recent_max - 0.05  # would equal/beat the highest level of the last 30 days
    if sig_rise and at_top:
        print(f'  flood outlook hidden: pre-peak (24h change {change24:+.2f} ft, projected crest {crest_proj:.2f} vs now {level:.2f}, 30-day max {recent_max:.2f})')
        return None
    in_flood = level >= FLOOD_STAGE_FT
    line = f'{FLOOD_STAGE_FT:.1f} ft'
    paths = {q: [(_parse(p['date']), p[q]) for p in pts] for q in ('p05', 'p25', 'p50', 'p75', 'p95')}
    paths = {q: [(now, level)] + v for q, v in paths.items()}
    out = {'stage_ft': FLOOD_STAGE_FT, 'level_ft': level, 'in_flood': in_flood, 'horizon_days': round(horizon_days, 1),
           'computed_at': now.isoformat()}

    if in_flood:
        c = {q: _crossing(paths[q], True) for q in paths}
        if c['p50']:
            lead = (c['p50'] - now).total_seconds() / 86400
            early, late = c['p05'] or c['p25'] or c['p50'], c['p95']
            rng = f'likely between {_fmt(early)} and {_fmt(late)}' if late else f'likely no earlier than {_fmt(early)}'
            out.update(state='exit', method='wooley', lead_days=round(lead, 1),
                       headline=f'Flood stage ({line}) expected to END around {_fmt(c["p50"])}',
                       detail=f'The lake is {level - FLOOD_STAGE_FT:.1f} ft above the line now; {rng} (model 5-95% range).',
                       accuracy=f'Typical accuracy for a call about {lead:.0f} day(s) out: {accuracy_text(lead)}.')
            return out
        roll = None
        if live:
            try:
                import flood_rollout as fr
                q, p_exit = fr.exit_distribution(live[0], live[1], live[2], FLOOD_STAGE_FT)
                roll = (q, p_exit, live[2])
            except Exception as e:
                print(f'  flood outlook: rollout failed, falling back to analog ({type(e).__name__}: {e})')
        if roll and roll[0][2] != float('inf'):
            q, p_exit, t_day = roll
            to_dt = lambda d: datetime.datetime.combine(t_day, datetime.time(12), datetime.timezone.utc) + datetime.timedelta(days=d)
            lead = (to_dt(q[2]) - now).total_seconds() / 86400
            lo, hi = q[1], q[3]
            rng = (f'about even odds it falls between {_fmt(to_dt(lo))} and {_fmt(to_dt(hi))}' if hi != float('inf')
                   else f'about even odds it is no earlier than {_fmt(to_dt(lo))}')
            out.update(state='exit', method='rollout', lead_days=round(lead, 1),
                       headline=f'Flood stage ({line}) not expected to end within the next {horizon_days:.0f} days; best estimate {_fmt(to_dt(q[2]))}',
                       detail=(f'The lake is {level - FLOOD_STAGE_FT:.1f} ft above the line. Beyond the model\'s {horizon_days:.0f}-day horizon, '
                               f'simulating the lake\'s fall with typical rainfall for this time of year gives a median exit of {_fmt(to_dt(q[2]))}; {rng}. '
                               f'Actual rain will move this date.'),
                       accuracy=f'Typical accuracy for a call about {lead:.0f} days out: {accuracy_text(lead)}.')
        elif roll:
            out.update(state='exit', method='rollout',
                       headline=f'Flood stage ({line}) not expected to end within the next {horizon_days:.0f} days',
                       detail=(f'The lake is {level - FLOOD_STAGE_FT:.1f} ft above the line, and a simulation with typical rainfall keeps it above '
                               f'the line for more than 4 months.'), accuracy='')
        else:
            a = analog_days_to_exit(level)
            if a:
                med = a[2]; exit_dt = now + datetime.timedelta(days=med)
                out.update(state='exit', method='analog', lead_days=round(med, 1),
                           headline=f'Flood stage ({line}) not expected to end within the next {horizon_days:.0f} days',
                           detail=(f'The lake is {level - FLOOD_STAGE_FT:.1f} ft above the line. Past floods took a median of {med:.0f} days '
                                   f'to fall from this level to {line} (around {_fmt(exit_dt)}); based on only {int(a[5])} past flood(s), '
                                   f'so the true date could easily differ by a week or more.'),
                           accuracy=f'Typical accuracy for a call about {med:.0f} days out: {accuracy_text(med)}.')
            else:
                out.update(state='exit', method='none',
                           headline=f'Flood stage ({line}) not expected to end within the next {horizon_days:.0f} days',
                           detail=f'The lake is {level - FLOOD_STAGE_FT:.1f} ft above the line.', accuracy='')
    else:
        c = {q: _crossing(paths[q], False) for q in paths}
        gap = FLOOD_STAGE_FT - level
        if c['p75'] or c['p95']:
            when = c['p75'] or c['p95']
            odds = 'at least 1 chance in 4' if c['p75'] else 'a small chance (under 1 in 4)'
            out.update(state='entry_possible', method='wooley', lead_days=round((when - now).total_seconds() / 86400, 1),
                       headline=f'Not in flood stage ({level:.1f} ft vs {line}); a return is possible but not expected',
                       detail=f'The forecast\'s upper range touches {line} around {_fmt(when)} - {odds}. The most likely path stays below it.',
                       accuracy='Entry timing has not been validated against past events.')
        else:
            out.update(state='clear', method='wooley',
                       headline=f'Not in flood stage ({level:.1f} ft, {gap:.1f} ft below the {line} line)',
                       detail=f'No return to flood stage is expected in the next {horizon_days:.0f} days - even the forecast\'s upper (95%) range stays below the line.',
                       accuracy='')
    return out

def card_line(fo):
    """(label, value) for the flood-stage row on the share cards (tall + wide), or None when the outlook is hidden.
    e.g. ('FLOOD STAGE (5.0 FT)', 'ENDS ~JAN 30 +/-1 WK')."""
    if not fo:
        return None
    label = f"FLOOD STAGE ({fo['stage_ft']:.1f} FT)"
    st = fo.get('state')
    if st == 'exit':
        lead = fo.get('lead_days')
        if lead is None:
            return label, 'NOT ENDING SOON'
        when = datetime.datetime.fromisoformat(fo['computed_at']) + datetime.timedelta(days=lead)
        try:
            import zoneinfo
            when = when.astimezone(zoneinfo.ZoneInfo('America/New_York'))
        except Exception:
            pass
        err = ' +/-1 WK' if lead > 14 else (' +/-2 DAYS' if lead > 8 else '')
        return label, f"ENDS ~{when.strftime('%b').upper()} {when.day}{err}"
    if st == 'clear':
        return label, 'NOT IN FLOOD'
    if st == 'entry_possible':
        return label, 'RETURN POSSIBLE'
    return None