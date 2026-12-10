"""Does the model's own RECENT track record predict today's error? Specifically: yesterday, the
model made a 1-day-ahead (k=4) prediction for today - now that today has actually happened, that
prediction's error is fully known and available with zero leakage. Does THAT recent signed error
correlate with how wrong the model's current longer-lead (k=16/32) forecast is likely to be? A
persistent regime misread (e.g. "undershooting a still-accelerating rise") should show up here as
autocorrelated error from one day to the next, which is a genuinely different mechanism than
severity (today's internal regime-disagreement) or antecedent rain volume (both tried and
reported in AGENTS.md).
"""
import datetime
import backtest_personal2 as bt
from baked_personal2_coefficients import (
    WEK_BETA_STORM, SURGE_BETA_H_STORM, SURGE_BETA_M_STORM, HARNEY_BETA_STORM, MONROE_BETA_STORM,
    WEK_BETA_ORDINARY, SURGE_BETA_H_ORDINARY, SURGE_BETA_M_ORDINARY, HARNEY_BETA_ORDINARY, MONROE_BETA_ORDINARY,
)

DAY1_STEPS = 4
BLEND_LOW, BLEND_HIGH = 0.1, 0.5
BIAS_HALF_LIFE_DAYS = 8.0
K_LIST = (16, 32)
RECENT_K = 4  # 1 day - "yesterday's 1-day-ahead call, now resolved"
LAG_STEPS = 4  # how far back to look for a now-resolved short-lead prediction (1 day)

def decayed_bias(bias, k):
    return bias * 0.5 ** ((k / 4) / BIAS_HALF_LIFE_DAYS)

def p2_predict_at(issue_dt, k):
    storm = bt.is_storm_regime(issue_dt)
    bias = bt.live_bias(issue_dt)
    if bias is None:
        return None
    h_ord = bt.predict_ahead(HARNEY_BETA_ORDINARY[k], bt.harney, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_H_ORDINARY[k])
    h_st = bt.predict_ahead(HARNEY_BETA_STORM[k], bt.harney, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_H_STORM[k])
    m_ord = bt.predict_ahead(MONROE_BETA_ORDINARY[k], bt.monroe, issue_dt, k, WEK_BETA_ORDINARY[k], SURGE_BETA_M_ORDINARY[k])
    m_st = bt.predict_ahead(MONROE_BETA_STORM[k], bt.monroe, issue_dt, k, WEK_BETA_STORM[k], SURGE_BETA_M_STORM[k])
    if None in (h_ord, h_st, m_ord, m_st):
        return None
    if k <= DAY1_STEPS:
        blend = 1.0 if storm else 0.0
    else:
        h_now, m_now = bt.harney.get(issue_dt), bt.monroe.get(issue_dt)
        severity = max(abs(h_ord - h_now), abs(m_ord - m_now))
        blend = 0.0 if severity <= BLEND_LOW else (
            1.0 if severity >= BLEND_HIGH else (severity - BLEND_LOW) / (BLEND_HIGH - BLEND_LOW))
    h = blend * h_st + (1 - blend) * h_ord
    m = blend * m_st + (1 - blend) * m_ord
    return bt.jesup_translate(h, m) + decayed_bias(bias, k)

def recent_signed_error(issue_dt):
    """Yesterday's 1-day-ahead prediction FOR today, vs. today's real actual - fully resolved,
    zero leakage, available at issue_dt."""
    prior_issue = issue_dt - LAG_STEPS * bt.STEP
    pred = p2_predict_at(prior_issue, RECENT_K)
    if pred is None:
        return None
    actual_today = bt.jesup_daily.get(issue_dt.date())
    if actual_today is None:
        return None
    return actual_today - pred

print('Sweeping full historical record (every 3rd day, k in 16/32) for recent-error-persistence check...')
all_dates_sorted = sorted(bt.harney)
first_date, last_date = all_dates_sorted[0].date(), all_dates_sorted[-1].date()
samples = []  # (issue_dt, k, recent_signed_error, signed_error_now)
d = first_date
STEP_DAYS = 3
TARGET_HOUR = datetime.time(12)
while d <= last_date:
    target = datetime.datetime.combine(d, TARGET_HOUR)
    issue_dt = min(bt.harney, key=lambda x: abs((x - target).total_seconds()))
    if abs((issue_dt - target).total_seconds()) <= 6 * 3600:
        recent = recent_signed_error(issue_dt)
        if recent is not None:
            for k in K_LIST:
                pred = p2_predict_at(issue_dt, k)
                if pred is None:
                    continue
                target_date = (issue_dt + k * bt.STEP).date()
                actual = bt.jesup_daily.get(target_date)
                if actual is None:
                    continue
                samples.append((issue_dt, k, recent, actual - pred))
    d += datetime.timedelta(days=STEP_DAYS)

print(f'{len(samples)} usable samples')
train = [s for s in samples if s[0].year not in (2022, 2026)]
test_2022 = [s for s in samples if s[0].year == 2022]
test_2026 = [s for s in samples if s[0].year == 2026]
print(f'train n={len(train)}  test_2022 n={len(test_2022)}  test_2026 n={len(test_2026)}')

def corr(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    return sxy / (sxx * syy) ** 0.5 if sxx > 0 and syy > 0 else 0.0

print('\n--- recent (1-day-ago, now-resolved) SIGNED error vs CURRENT signed error (does the bias persist?) ---')
for label, rows in (('TRAIN', train), ('TEST 2022', test_2022), ('TEST 2026', test_2026)):
    recent = [s[2] for s in rows]
    now = [s[3] for s in rows]
    recent_abs = [abs(s[2]) for s in rows]
    now_abs = [abs(s[3]) for s in rows]
    sign_hits = sum(1 for r, n2 in zip(recent, now) if (r > 0) == (n2 > 0))
    print(f'{label:<12} n={len(rows):<6} corr(signed)={corr(recent, now):+.3f}  '
          f'corr(|recent|,|now|)={corr(recent_abs, now_abs):+.3f}  sign-persist={sign_hits}/{len(rows)} ({100*sign_hits/len(rows):.0f}%)')

print('\n--- named-storm cross-check (k=32) ---')
print(f'{"storm":<10}{"issue date":<12}{"recent signed err(in)":>22}{"current signed err(in)":>24}')
for date_str, label, win in bt.events:
    peak_date = bt.peak_dates[label]
    for days_before in (10, 7, 5, 3):
        issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - datetime.timedelta(days=days_before)
        issue_dt = min(bt.harney, key=lambda x: abs((x - issue_dt).total_seconds()))
        recent = recent_signed_error(issue_dt)
        pred = p2_predict_at(issue_dt, 32)
        if recent is None or pred is None:
            continue
        target_date = (issue_dt + 32 * bt.STEP).date()
        actual = bt.jesup_daily.get(target_date)
        if actual is None:
            continue
        print(f'{label:<10}{issue_dt.strftime("%Y-%m-%d"):<12}{recent*12:>22.1f}{(actual-pred)*12:>24.1f}')

print('\n--- 2026 event, by issue date (k=32) ---')
print(f'{"date":<12}{"recent signed err(in)":>22}{"current signed err(in)":>24}')
for dt, k, recent, now in sorted((s for s in samples if s[0].year == 2026 and s[1] == 32), key=lambda s: s[0]):
    print(f'{dt.strftime("%Y-%m-%d"):<12}{recent*12:>22.1f}{now*12:>24.1f}')
