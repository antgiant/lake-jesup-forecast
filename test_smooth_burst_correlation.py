"""Does a smooth 'burstiness' measure correlate with forecast error at least as well as the
current hard future_max24h() (single largest 24h window anywhere in the forecast horizon)? The
hard max is a discrete order statistic - as new data rolls in, the argmax window can flip
entirely from one 24h slice to another even when nothing dramatic happened, which is exactly the
class of instability that caused the (now-fixed) day-5 surge leakage bug, though burst itself
was never shown to have that specific problem.

Candidates, all computed over the SAME future window (1..k steps ahead), same rain series
(basin/local):
  A_max24h          - current shipped feature, baseline
  B_top2_mean       - average of the two largest (not just one) 24h window sums - smoother,
                      doesn't flip entirely to a different window on a tie
  C_softmax_temp1   - softmax-weighted average of ALL 24h window sums, temperature=1/in
  C_softmax_temp3   - same, temperature=3/in (closer to hard max)
  D_pnorm6          - generalized p-norm (p=6) of all 24h window sums - another standard smooth
                      max-surrogate
  E_gini            - Gini-coefficient-style concentration of the 6h bins within the window
                      (relative burstiness, not absolute magnitude) - included for completeness;
                      the ORIGINAL burst/total concentration ratio was already found NOT to
                      correlate (r=0.03), so this is expected to replicate that null result, not
                      beat it.

Correlates each against the REGIME-HYBRID model's actual |forecast error| (not a synthetic proxy)
on the full 2022 holdout, fit on TRAIN_2022_EXCLUDED - the same out-of-sample discipline used
throughout this session, at two representative lead times (K=16/4 days, K=32/8 days).
"""
import backtest_personal2 as bt

def window_sums_24h(series, dt, k):
    """All sliding 4-consecutive-6h-bin (24h) sums within the future window 1..k, same convention
    as bt.future_max24h but returning the full list, not just its max."""
    vals = [series.get(dt + i * bt.STEP) for i in range(1, k + 1)]
    vals = [v for v in vals if v is not None]
    if len(vals) < 4:
        return []
    return [sum(vals[i:i+4]) for i in range(len(vals) - 3)]

def bin_vals(series, dt, k):
    vals = [series.get(dt + i * bt.STEP) for i in range(1, k + 1)]
    return [v for v in vals if v is not None]

def metric_max24h(series, dt, k):
    ws = window_sums_24h(series, dt, k)
    return max(ws) if ws else 0.0

def metric_top2_mean(series, dt, k):
    ws = sorted(window_sums_24h(series, dt, k), reverse=True)
    if not ws: return 0.0
    top = ws[:2]
    return sum(top) / len(top)

def metric_softmax(series, dt, k, temp):
    ws = window_sums_24h(series, dt, k)
    if not ws: return 0.0
    m = max(ws)
    weights = [pow(2.718281828, temp * (w - m)) for w in ws]  # subtract max for numerical stability
    wsum = sum(weights)
    return sum(w_i * w for w_i, w in zip(weights, ws)) / wsum

def metric_pnorm(series, dt, k, p):
    ws = window_sums_24h(series, dt, k)
    if not ws: return 0.0
    return (sum(w ** p for w in ws) / len(ws)) ** (1.0 / p)

def metric_gini(series, dt, k):
    vals = bin_vals(series, dt, k)
    if len(vals) < 2 or sum(vals) <= 0.01:
        return 0.0
    vals = sorted(vals)
    n = len(vals)
    cum = 0.0
    total = sum(vals)
    gini_num = sum((2 * (i + 1) - n - 1) * v for i, v in enumerate(vals))
    return gini_num / (n * total)

CANDIDATES = {
    'A_max24h': metric_max24h,
    'B_top2_mean': metric_top2_mean,
    'C_softmax_temp1': lambda s, dt, k: metric_softmax(s, dt, k, 1.0),
    'C_softmax_temp3': lambda s, dt, k: metric_softmax(s, dt, k, 3.0),
    'D_pnorm6': lambda s, dt, k: metric_pnorm(s, dt, k, 6),
    'E_gini': metric_gini,
}

def corr(xs, ys):
    n = len(xs)
    if n < 3: return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    return sxy / (sxx * syy) ** 0.5 if sxx > 0 and syy > 0 else 0.0

for K in (16, 32):
    print(f'=== K={K} ({K/4:.0f} days) ===')
    excl = bt.EXCLUDE_2022
    wek_beta_ord = bt.wekiva_stage1_beta(K, excl, weighted=False)
    wek_beta_st = bt.wekiva_stage1_beta(K, excl, weighted=True)
    surge_beta_h_ord = bt.surge_stage1_beta(bt.harney, K, excl, weighted=False)
    surge_beta_h_st = bt.surge_stage1_beta(bt.harney, K, excl, weighted=True)
    surge_beta_m_ord = bt.surge_stage1_beta(bt.monroe, K, excl, weighted=False)
    surge_beta_m_st = bt.surge_stage1_beta(bt.monroe, K, excl, weighted=True)
    beta_h_ord = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_h_ord, weighted=False)
    beta_h_st = bt.fit_ahead(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_h_st, weighted=True)
    beta_m_ord = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_ord, surge_beta_m_ord, weighted=False)
    beta_m_st = bt.fit_ahead(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta_st, surge_beta_m_st, weighted=True)

    test_dates = [dt for dt in bt.all_dates if dt.year == 2022]
    rows = []
    for dt in test_dates:
        now_date = dt.date()
        target_date = (dt + K * bt.STEP).date()
        actual_now = bt.jesup_daily.get(now_date)
        actual_target = bt.jesup_daily.get(target_date)
        bias = bt.live_bias(dt)
        if actual_now is None or actual_target is None or bias is None: continue
        h_ord = bt.predict_ahead(beta_h_ord, bt.harney, dt, K, wek_beta_ord, surge_beta_h_ord)
        h_st = bt.predict_ahead(beta_h_st, bt.harney, dt, K, wek_beta_st, surge_beta_h_st)
        m_ord = bt.predict_ahead(beta_m_ord, bt.monroe, dt, K, wek_beta_ord, surge_beta_m_ord)
        m_st = bt.predict_ahead(beta_m_st, bt.monroe, dt, K, wek_beta_st, surge_beta_m_st)
        if None in (h_ord, h_st, m_ord, m_st): continue
        h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
        severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
        if K <= bt.DAY1_STEPS:
            blend = 1.0 if bt.is_storm_regime(dt) else 0.0
        else:
            blend = 0.0 if severity <= bt.BLEND_LOW else (
                1.0 if severity >= bt.BLEND_HIGH else (severity - bt.BLEND_LOW) / (bt.BLEND_HIGH - bt.BLEND_LOW))
        h = blend * h_st + (1 - blend) * h_ord
        m = blend * m_st + (1 - blend) * m_ord
        pred = bt.jesup_translate(h, m) + bt.decayed_bias(bias, K)
        err = abs(actual_target - pred)

        k_qpf = min(K, bt.QPF_HORIZON_STEPS)
        row = {'err': err}
        for name, fn in CANDIDATES.items():
            row[f'{name}_basin'] = fn(bt.basin, dt, k_qpf)
            row[f'{name}_local'] = fn(bt.local, dt, k_qpf)
        rows.append(row)

    print(f'n={len(rows)} usable samples')
    errs = [r['err'] for r in rows]
    print(f'{"metric":<22}{"corr(basin, |err|)":>20}{"corr(local, |err|)":>20}')
    for name in CANDIDATES:
        basin_vals = [r[f'{name}_basin'] for r in rows]
        local_vals = [r[f'{name}_local'] for r in rows]
        print(f'{name:<22}{corr(basin_vals, errs):>20.3f}{corr(local_vals, errs):>20.3f}')
    print()
