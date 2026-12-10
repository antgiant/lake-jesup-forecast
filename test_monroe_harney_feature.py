"""Test: does adding Harney's own level+trend (at issue time, zero lead - legitimately "known
now") as an explicit input to MONROE's forecast model close the upstream-propagation-lag gap
diagnosed in diagnose_2026_undershoot.py? Monroe's existing model has no Harney input at all -
just its own level/trend plus the shared rain/wekiva/surge features - which fails specifically
when a large upstream surplus (Harney/Jesup) drains slowly into Monroe over many days after
upstream rain has already stopped (exactly this event's pattern: Harney flat at ~13.0-13.2 the
whole week while Monroe climbs steadily +1.78 ft).

Validated three ways: (1) full 2022 holdout day-by-day metrics - does this help or hurt broadly;
(2) the 2026 event's own peak-accuracy-by-lead table - does the diagnosed gap actually close;
(3) the other 5 named storms - no regression.
"""
import datetime
import backtest_personal2 as bt

STEPS_PER_DAY = 4
CUTOFF_RATE = 0.15

def featset_monroe_ext(dt, k, wek_beta, surge_beta):
    base = bt.featset(dt, k, wek_beta, surge_beta)
    if base is None: return None
    h_now = bt.harney.get(dt)
    h_prev = bt.harney.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    if h_now is None or h_prev is None: return None
    return base + [h_now, h_now - h_prev]

def fit_monroe_ext(dates, k, wek_beta, surge_beta, weighted):
    X, Y, W = [], [], []
    for dt in dates:
        v, v1 = bt.monroe.get(dt), bt.monroe.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
        target = bt.monroe.get(dt + k * bt.STEP)
        f = featset_monroe_ext(dt, k, wek_beta, surge_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
        W.append(bt.magnitude_weight(target - v) if weighted else 1.0)
    if len(X) < 10: return None
    return bt.fit_ols(X, Y, W)

def predict_monroe_ext(beta, dt, k, wek_beta, surge_beta):
    v, v1 = bt.monroe.get(dt), bt.monroe.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    f = featset_monroe_ext(dt, k, wek_beta, surge_beta)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))
