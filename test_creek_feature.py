"""Test the user's hypothesis directly: does current/trailing creek discharge (Gee, Soldier,
Howell, Econ - all confirmed flashier than the lakes and reacting a full day before Harney did
during Ian's onset, per check_creek_ian_timing.py) help Harney/Monroe's 1-day (k=4) forecast,
especially on rapid-rise cases, without hurting normal days?

Feature: each creek's current 6h discharge value + its trend (value - value 1 day ago), matching
the convention used for every other cross-series feature tried this session. Tested individually
and combined (sum of all 4, as a simple "total flashy-tributary response" signal) as EXTRA
features added to backtest_personal2.py's existing featset - not replacing anything.
"""
import json, datetime
import backtest_personal2 as bt

K = 4

def load_6h(name):
    raw = json.load(open(f'{name}_6h.json'))
    return {datetime.datetime.fromisoformat(k): v for k, v in raw.items()}

creeks = {name: load_6h(name) for name in ('gee', 'soldier', 'howell', 'econ')}
for name, series in creeks.items():
    print(f'{name}: {len(series)} bins, {min(series) if series else None} to {max(series) if series else None}')

creek_total = {}
for dt in set().union(*creeks.values()):
    # Some cached bins are None sentinels (a chunk fetch that found no real reading in its window -
    # see data_store.py's _fetch_creek_discharge_chunk) - skip them rather than let sum() crash or
    # silently treat a real multi-decade gauge outage (Econ, 1998-2001ish) as a discharge of 0.
    vals = [s[dt] for s in creeks.values() if dt in s and s[dt] is not None]
    if vals:
        creek_total[dt] = sum(vals)

def creek_feats(dt, which):
    if which == 'total':
        v, v1 = creek_total.get(dt), creek_total.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    else:
        s = creeks[which]
        v, v1 = s.get(dt), s.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    if v is None or v1 is None: return None
    return [v, v - v1]

def featset_ext(dt, k, wek_beta, surge_beta, which):
    base = bt.featset(dt, k, wek_beta, surge_beta)
    if base is None: return None
    extra = creek_feats(dt, which)
    if extra is None: return None
    return base + extra

def fit_ext(series, dates, k, wek_beta, surge_beta, which, weighted):
    X, Y, W = [], [], []
    for dt in dates:
        v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
        target = series.get(dt + k * bt.STEP)
        f = featset_ext(dt, k, wek_beta, surge_beta, which)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
        W.append(bt.magnitude_weight(target - v) if weighted else 1.0)
    if len(X) < 10: return None
    return bt.fit_ols(X, Y, W)

def predict_ext(beta, series, dt, k, wek_beta, surge_beta, which):
    v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    f = featset_ext(dt, k, wek_beta, surge_beta, which)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

def run(which):
    wek_beta_ord = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=False)
    wek_beta_st = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022, weighted=True)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=False)
    surge_beta_h_st = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022, weighted=True)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=False)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022, weighted=True)
    if which is None:
        beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_h_ord, weighted=False)
        beta_h_st = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_h_st, weighted=True)
        beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_m_ord, weighted=False)
        beta_m_st = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_m_st, weighted=True)
        pred_h_ord = lambda dt: bt.predict_ahead(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
        pred_h_st = lambda dt: bt.predict_ahead(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st)
        pred_m_ord = lambda dt: bt.predict_ahead(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
        pred_m_st = lambda dt: bt.predict_ahead(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st)
    else:
        beta_h_ord = fit_ext(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_h_ord, which, False)
        beta_h_st = fit_ext(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_h_st, which, True)
        beta_m_ord = fit_ext(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_m_ord, which, False)
        beta_m_st = fit_ext(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_m_st, which, True)
        pred_h_ord = lambda dt: predict_ext(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord, which)
        pred_h_st = lambda dt: predict_ext(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st, which)
        pred_m_ord = lambda dt: predict_ext(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord, which)
        pred_m_st = lambda dt: predict_ext(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st, which)

    test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
    rows = []
    ian_rows = []
    for dt in test_dates:
        now_date = dt.date()
        target_date = (dt + K * bt.STEP).date()
        actual_now = bt.jesup_daily.get(now_date)
        actual_target = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual_now is None or actual_target is None or bias is None: continue
        h_ord, h_st, m_ord, m_st = pred_h_ord(dt), pred_h_st(dt), pred_m_ord(dt), pred_m_st(dt)
        if None in (h_ord, h_st, m_ord, m_st): continue
        if K <= bt.DAY1_STEPS:
            blend = 1.0 if bt.is_storm_regime(dt) else 0.0
        else:
            h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
            sev = max(abs(h_ord - h_now), abs(m_ord - m_now))
            blend = 0.0 if sev <= bt.BLEND_LOW else (1.0 if sev >= bt.BLEND_HIGH else (sev-bt.BLEND_LOW)/(bt.BLEND_HIGH-bt.BLEND_LOW))
        h = blend * h_st + (1 - blend) * h_ord
        m = blend * m_st + (1 - blend) * m_ord
        pred = bt.jesup_translate(h, m) + bias
        err = actual_target - pred
        rows.append((dt, actual_target - actual_now, err))
        if datetime.date(2022, 9, 25) <= dt.date() <= datetime.date(2022, 9, 30):
            ian_rows.append((dt, err))

    cutoff = 0.15
    rapid = [r for r in rows if abs(r[1]) >= cutoff]
    normal = [r for r in rows if abs(r[1]) < cutoff]
    max_rapid = max(abs(r[2]) for r in rapid) if rapid else None
    mean_normal = sum(abs(r[2]) for r in normal) / len(normal) if normal else None
    print(f'\n=== which={which} ===')
    print(f'  RAPID max|err|={max_rapid*12:.1f}in   NORMAL mean|err|={mean_normal*12:.2f}in')
    print('  Ian-window (Sep25-30) issue times:')
    for dt, err in ian_rows:
        print(f'    {dt}  err={err*12:+.1f}in')

run(None)
for which in ('gee', 'soldier', 'howell', 'econ', 'total'):
    run(which)
