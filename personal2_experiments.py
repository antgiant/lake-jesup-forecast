"""Testing targeted additions against the REAL Personal 2.0 architecture (Wekiva+surge+burst
already included), not a simplified reconstruction - per-session finding that four different
"fix the long horizon" ideas all broke specifically when tested against a toy harness missing
these stabilizers. Reuses backtest_personal2.py's data/stage-1 fits directly.

Experiment A: routed Harney (current value + 1-day trend) added to MONROE's own featset only -
Harney and Monroe are currently forecast fully independently; never tested in the real
architecture before.

Experiment B: a "late-window rain" feature targeting Nicole's documented, still-unresolved
failure mode (module docstring: "a burst arriving in the very last day and a half of the window,
which the basin hadn't had time to respond to yet"). Existing burst_b/burst_l features find the
single worst 24h window ANYWHERE in the forecast horizon - they don't distinguish an early burst
(basin has days to respond, less dangerous for a K-step-ahead point forecast) from a late one
(no response time left, more dangerous). New feature: rain specifically within the LAST 6 steps
(1.5 days) of the k-window, separate from total/burst-anywhere.
"""
import datetime
import backtest_personal2 as bt

def harney_cross_feats(dt):
    hv, hv1 = bt.harney.get(dt), bt.harney.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    if hv is None or hv1 is None: return None
    return [hv, hv - hv1]

LATE_WINDOW_STEPS = 6  # overridden per-call by late_window_steps below for the sweep

def late_window_rain(series, dt, k, window_steps=6):
    k_qpf = min(k, bt.QPF_HORIZON_STEPS)
    start = max(1, k_qpf - window_steps + 1)
    total, any_data = 0.0, False
    for i in range(start, k_qpf + 1):
        v = series.get(dt + i * bt.STEP)
        if v is not None: total += v; any_data = True
    return total if any_data else 0.0

def featset_ext(dt, k, wek_beta, surge_beta, add_cross, add_late_window, late_window_steps=6):
    base = bt.featset(dt, k, wek_beta, surge_beta)
    if base is None: return None
    extra = []
    if add_cross:
        c = harney_cross_feats(dt)
        if c is None: return None
        extra += c
    if add_late_window:
        extra += [late_window_rain(bt.basin, dt, k, late_window_steps),
                  late_window_rain(bt.local, dt, k, late_window_steps)]
    return base + extra

def fit_ahead_ext(series, dates, k, wek_beta, surge_beta, add_cross, add_late_window, weighted=True, late_window_steps=6):
    X, Y, W = [], [], []
    for dt in dates:
        v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
        target = series.get(dt + k * bt.STEP)
        f = featset_ext(dt, k, wek_beta, surge_beta, add_cross, add_late_window, late_window_steps)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
        W.append(bt.magnitude_weight(target - v) if weighted else 1.0)
    if len(X) < 10: return None
    return bt.fit_ols(X, Y, W)

def predict_ahead_ext(beta, series, dt, k, wek_beta, surge_beta, add_cross, add_late_window, late_window_steps=6):
    v, v1 = series.get(dt), series.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    f = featset_ext(dt, k, wek_beta, surge_beta, add_cross, add_late_window, late_window_steps)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))

K = bt.K

def run(variant_name, harney_cross, harney_late, monroe_cross, monroe_late, window_steps=6):
    print(f'=== {variant_name} (window_steps={window_steps}) ===')
    misses = []
    for date_str, label, win in bt.events:
        peak_date = bt.peak_dates[label]
        issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * bt.STEP
        excl = [bt.exclude_window_for(peak_date)]
        train_dates = [dt for dt in bt.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

        wek_beta = bt.wekiva_stage1_beta(K, excl)
        surge_beta_h = bt.surge_stage1_beta(bt.harney, K, excl)
        surge_beta_m = bt.surge_stage1_beta(bt.monroe, K, excl)
        beta_h = fit_ahead_ext(bt.harney, train_dates, K, wek_beta, surge_beta_h, harney_cross, harney_late, late_window_steps=window_steps)
        beta_m = fit_ahead_ext(bt.monroe, train_dates, K, wek_beta, surge_beta_m, monroe_cross, monroe_late, late_window_steps=window_steps)
        if beta_h is None or beta_m is None:
            print(f'{label}: missing training data'); continue
        h = predict_ahead_ext(beta_h, bt.harney, issue_dt, K, wek_beta, surge_beta_h, harney_cross, harney_late, window_steps)
        m = predict_ahead_ext(beta_m, bt.monroe, issue_dt, K, wek_beta, surge_beta_m, monroe_cross, monroe_late, window_steps)
        if h is None or m is None:
            print(f'{label}: missing data at issue time'); continue
        pred = bt.jesup_translate(h, m)
        actual = bt.jesup_daily[peak_date]
        misses.append((label, actual - pred))
        print(f'  {label:<10} actual={actual:.2f} pred={pred:.2f} miss={actual-pred:+.2f}')
    if misses:
        print(f'  mean|miss| = {sum(abs(m) for _, m in misses)/len(misses):.3f}')

    wek_beta = bt.wekiva_stage1_beta(K, bt.EXCLUDE_2022)
    surge_beta_h = bt.surge_stage1_beta(bt.harney, K, bt.EXCLUDE_2022)
    surge_beta_m = bt.surge_stage1_beta(bt.monroe, K, bt.EXCLUDE_2022)
    beta_h = fit_ahead_ext(bt.harney, bt.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h, harney_cross, harney_late, late_window_steps=window_steps)
    beta_m = fit_ahead_ext(bt.monroe, bt.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_m, monroe_cross, monroe_late, late_window_steps=window_steps)
    test2022 = [dt for dt in bt.all_dates if dt.year == 2022]
    errs = []
    for dt in test2022:
        target_date = (dt + K * bt.STEP).date()
        actual = bt.jesup_daily.get(target_date)
        if actual is None: continue
        h = predict_ahead_ext(beta_h, bt.harney, dt, K, wek_beta, surge_beta_h, harney_cross, harney_late, window_steps)
        m = predict_ahead_ext(beta_m, bt.monroe, dt, K, wek_beta, surge_beta_m, monroe_cross, monroe_late, window_steps)
        if h is None or m is None: continue
        errs.append(actual - bt.jesup_translate(h, m))
    if errs:
        rmse = (sum(e*e for e in errs)/len(errs))**0.5
        print(f'  general 2022 RMSE = {rmse:.3f}  n={len(errs)}')
    print()
    return misses, errs

if __name__ == '__main__':
    for ws in (4, 6, 8, 12, 16):
        run(f'B: late-window rain, window sweep', False, True, False, True, window_steps=ws)
