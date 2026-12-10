"""
Test a multiplicative "fudge factor" correction for the systematic ~30% undershoot the
delta-grading analysis found (height_delta_grading.py / "How Much, How Wrong"): across every
change-size bucket, Personal 2.0's predicted CHANGE in level is consistently smaller than the
real change by roughly the same proportion.

FIRST ATTEMPT (kept here for the record, see git history): fit FUDGE by regression-through-origin
(minimizing squared delta error, i.e. sum(actual*pred)/sum(pred^2)) on training data. Result:
fudge ~= 1.01 everywhere - essentially no correction, and barely moved RMSE (0.347 -> 0.344). This
is not actually a contradiction of the original finding - it's a mismatch of loss functions. OLS
targets the conditional MEAN (squared error), which a least-squares-fit model is already close to
optimal for by construction; refitting another least-squares scalar on top of its own output is
close to a no-op. The original ~30% figure is a MEDIAN of per-sample percent errors - a totally
different, order-statistic-based target that squared-error fitting has no reason to get right,
especially with the heavy-tailed, skewed distribution of real deltas this basin produces.

SECOND ATTEMPT (this version): fit FUDGE as the median of per-sample ratios actual_delta/
predicted_delta directly - i.e. target the same median-percent-error metric the grading analysis
reports, on training data only (leave-one-event-out / 2022-holdout, same discipline as always).
This can't help RMSE (it's not what it optimizes for) but should directly address the reported
metric - tested below on both counts, honestly, including whatever tradeoff shows up.
"""
import datetime, statistics
import backtest_personal2 as b2

STEP = b2.STEP
K = b2.K
MIN_DELTA = 0.03  # same floor height_delta_grading.py uses to avoid near-zero blowups

def collect_deltas(dates, k, wek_beta, surge_beta_h, surge_beta_m, beta_h, beta_m):
    rows = []
    for dt in dates:
        h_now, m_now = b2.harney.get(dt), b2.monroe.get(dt)
        target_dt = dt + k * STEP
        h_act, m_act = b2.harney.get(target_dt), b2.monroe.get(target_dt)
        if None in (h_now, m_now, h_act, m_act):
            continue
        h_pred = b2.predict_ahead(beta_h, b2.harney, dt, k, wek_beta, surge_beta_h)
        m_pred = b2.predict_ahead(beta_m, b2.monroe, dt, k, wek_beta, surge_beta_m)
        if h_pred is None or m_pred is None:
            continue
        issue_j = b2.jesup_translate(h_now, m_now)
        actual_delta = b2.jesup_translate(h_act, m_act) - issue_j
        pred_delta = b2.jesup_translate(h_pred, m_pred) - issue_j
        rows.append((dt, actual_delta, pred_delta))
    return rows

def fit_fudge_median_ratio(rows):
    """FUDGE that zeroes the median percent error, found directly from its algebra:
    pct_error(FUDGE) = FUDGE*(pred/actual) - 1, and median() is equivariant under multiplying by
    a positive constant, so median(pct_error)=0 iff FUDGE = 1/median(pred/actual). (Earlier
    version of this function computed median(actual/pred) and used it directly as FUDGE - wrong,
    because median(1/X) != 1/median(X) for a skewed ratio distribution; that bug is why the first
    run of this script found fudge~1 instead of the ~1.4-1.5 the sign of the original -31% median
    percent-error actually implies.)"""
    ratios = [p / a for _, a, p in rows if abs(a) >= MIN_DELTA]
    m = statistics.median(ratios) if ratios else 1.0
    return 1.0 / m if m else 1.0

def pct_error_stats(rows, fudge=1.0):
    errs = []
    for _, a, p in rows:
        if abs(a) < MIN_DELTA:
            continue
        errs.append((fudge * p - a) / a * 100)
    errs.sort()
    n = len(errs)
    med = errs[n // 2]
    within25 = sum(1 for e in errs if abs(e) <= 25) / n * 100
    within50 = sum(1 for e in errs if abs(e) <= 50) / n * 100
    return med, within25, within50, n

def predict_corrected(h_now, m_now, h_pred, m_pred, fudge):
    issue_j = b2.jesup_translate(h_now, m_now)
    pred_delta = b2.jesup_translate(h_pred, m_pred) - issue_j
    return issue_j + fudge * pred_delta

print(f'{"event":<12}{"actual":>8}{"pred":>8}{"miss":>8}{"pred+fudge":>12}{"miss+fudge":>12}{"fudge":>8}')
misses_raw, misses_fudged = [], []
for date_str, label, win in b2.events:
    peak_date = b2.peak_dates[label]
    issue_dt = datetime.datetime.combine(peak_date, datetime.time(12)) - K * STEP
    excl = [b2.exclude_window_for(peak_date)]
    train_dates = [dt for dt in b2.all_dates if not (excl[0][0] <= dt <= excl[0][1])]

    wek_beta = b2.wekiva_stage1_beta(K, excl)
    surge_beta_h = b2.surge_stage1_beta(b2.harney, K, excl)
    surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, excl)
    beta_h = b2.fit_ahead(b2.harney, train_dates, K, wek_beta, surge_beta_h)
    beta_m = b2.fit_ahead(b2.monroe, train_dates, K, wek_beta, surge_beta_m)
    train_rows = collect_deltas(train_dates, K, wek_beta, surge_beta_h, surge_beta_m, beta_h, beta_m)
    fudge = fit_fudge_median_ratio(train_rows)

    h_now, m_now = b2.harney.get(issue_dt), b2.monroe.get(issue_dt)
    h = b2.predict_ahead(beta_h, b2.harney, issue_dt, K, wek_beta, surge_beta_h)
    m = b2.predict_ahead(beta_m, b2.monroe, issue_dt, K, wek_beta, surge_beta_m)
    if h is None or m is None or h_now is None or m_now is None:
        print(f'{label:<12} missing data at issue time {issue_dt}')
        continue
    pred = b2.jesup_translate(h, m)
    pred_fudged = predict_corrected(h_now, m_now, h, m, fudge)
    actual = b2.jesup_daily[peak_date]
    miss = actual - pred
    miss_fudged = actual - pred_fudged
    misses_raw.append((label, miss)); misses_fudged.append((label, miss_fudged))
    print(f'{label:<12}{actual:>8.2f}{pred:>8.2f}{miss:>+8.2f}{pred_fudged:>12.2f}{miss_fudged:>+12.2f}{fudge:>8.2f}')

print(f'\nmean|miss| raw    = {sum(abs(m) for _, m in misses_raw)/len(misses_raw):.3f}')
print(f'mean|miss| fudged = {sum(abs(m) for _, m in misses_fudged)/len(misses_fudged):.3f}')

print('\n--- general accuracy + percent-error metric (2022 held out) ---')
test2022 = [dt for dt in b2.all_dates if dt.year == 2022]
wek_beta = b2.wekiva_stage1_beta(K, b2.EXCLUDE_2022)
surge_beta_h = b2.surge_stage1_beta(b2.harney, K, b2.EXCLUDE_2022)
surge_beta_m = b2.surge_stage1_beta(b2.monroe, K, b2.EXCLUDE_2022)
beta_h = b2.fit_ahead(b2.harney, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h)
beta_m = b2.fit_ahead(b2.monroe, b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_m)
train_rows = collect_deltas(b2.TRAIN_2022_EXCLUDED, K, wek_beta, surge_beta_h, surge_beta_m, beta_h, beta_m)
fudge_general = fit_fudge_median_ratio(train_rows)
print(f'fitted general fudge factor (median-ratio) = {fudge_general:.3f}')

test_rows = collect_deltas(test2022, K, wek_beta, surge_beta_h, surge_beta_m, beta_h, beta_m)

errs_raw, errs_fudged = [], []
for dt in test2022:
    target_date = (dt + K * STEP).date()
    actual = b2.jesup_daily.get(target_date)
    if actual is None: continue
    h_now, m_now = b2.harney.get(dt), b2.monroe.get(dt)
    h = b2.predict_ahead(beta_h, b2.harney, dt, K, wek_beta, surge_beta_h)
    m = b2.predict_ahead(beta_m, b2.monroe, dt, K, wek_beta, surge_beta_m)
    if h is None or m is None or h_now is None or m_now is None: continue
    errs_raw.append(actual - b2.jesup_translate(h, m))
    errs_fudged.append(actual - predict_corrected(h_now, m_now, h, m, fudge_general))

rmse_raw = (sum(e*e for e in errs_raw)/len(errs_raw))**0.5
rmse_fudged = (sum(e*e for e in errs_fudged)/len(errs_fudged))**0.5
print(f'general 2022 RMSE (vs daily Jesup gauge) raw    = {rmse_raw:.3f}  n={len(errs_raw)}')
print(f'general 2022 RMSE (vs daily Jesup gauge) fudged = {rmse_fudged:.3f}')

med_raw, w25_raw, w50_raw, n = pct_error_stats(test_rows, 1.0)
med_f, w25_f, w50_f, _ = pct_error_stats(test_rows, fudge_general)
print(f'\npercent-error metric on held-out 2022 (n={n}):')
print(f'  median %error   raw={med_raw:+.1f}%   fudged={med_f:+.1f}%')
print(f'  within +/-25%   raw={w25_raw:.1f}%   fudged={w25_f:.1f}%')
print(f'  within +/-50%   raw={w50_raw:.1f}%   fudged={w50_f:.1f}%')
