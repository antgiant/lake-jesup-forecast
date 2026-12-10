"""Variants on the Harney->Monroe propagation-lag feature, testing the user's head-difference
hypothesis (flow is driven by the HEAD DIFFERENCE between Harney and Monroe, not Harney's
absolute level - a physically cleaner driver, and one that should generalize across different
absolute water levels rather than needing to relearn "high Harney" vs "low Harney" separately)
alongside a longer trailing-accumulation signal (how LONG has Harney been elevated, not just its
instantaneous current reading).
"""
import backtest_personal2 as bt

HEAD_TRAIL_STEPS = 28  # 7 days - longer than TREND_LOOKBACK_STEPS (1 day), to capture sustained
                       # elevation/head difference, not just an instantaneous snapshot

def _head_diff(dt):
    h, m = bt.harney.get(dt), bt.monroe.get(dt)
    if h is None or m is None: return None
    return h - m

def _trailing_mean(fn, dt, steps):
    vals = [fn(dt - i * bt.STEP) for i in range(steps)]
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None

VARIANTS = {}

def register(name):
    def deco(fn):
        VARIANTS[name] = fn
        return fn
    return deco

@register('A_harney_level_trend')
def variant_a(dt):
    """Already tested: Harney's own current level + 1-day trend."""
    h_now = bt.harney.get(dt)
    h_prev = bt.harney.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    if h_now is None or h_prev is None: return None
    return [h_now, h_now - h_prev]

@register('B_head_diff_now_and_trend')
def variant_b(dt):
    """Head difference (Harney - Monroe) now, and its own 1-day trend."""
    hd_now = _head_diff(dt)
    hd_prev = _head_diff(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    if hd_now is None or hd_prev is None: return None
    return [hd_now, hd_now - hd_prev]

@register('C_head_diff_trailing_mean')
def variant_c(dt):
    """Sustained head difference: trailing HEAD_TRAIL_STEPS-mean of (Harney - Monroe), capturing
    DURATION of elevated head, not just an instantaneous reading."""
    hd_now = _head_diff(dt)
    hd_trail = _trailing_mean(_head_diff, dt, HEAD_TRAIL_STEPS)
    if hd_now is None or hd_trail is None: return None
    return [hd_now, hd_trail]

@register('D_harney_trailing_mean')
def variant_d(dt):
    """Sustained Harney elevation (not head difference): trailing HEAD_TRAIL_STEPS-mean of
    Harney's own level, vs its current level - duration-of-elevation without involving Monroe."""
    h_now = bt.harney.get(dt)
    h_trail = _trailing_mean(bt.harney.get, dt, HEAD_TRAIL_STEPS)
    if h_now is None or h_trail is None: return None
    return [h_now, h_trail]

@register('E_head_diff_plus_trailing')
def variant_e(dt):
    """Combine B and C: head difference now, its 1-day trend, AND its trailing mean - the fullest
    picture (instantaneous gradient + is it changing + how long has it been sustained)."""
    hd_now = _head_diff(dt)
    hd_prev = _head_diff(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    hd_trail = _trailing_mean(_head_diff, dt, HEAD_TRAIL_STEPS)
    if hd_now is None or hd_prev is None or hd_trail is None: return None
    return [hd_now, hd_now - hd_prev, hd_trail]

@register('F_trailing_harney_x_level_interaction')
def variant_f(dt):
    """Smooth varying-coefficient version of D: instead of a hard LOW/MID/HIGH regime split (which
    starves the rare high-level regime of data - only 133 historical samples ever reach Harney>11,
    dominated by just Ian and the 2026 event themselves), let the trailing-Harney-elevation
    feature's EFFECTIVE slope scale CONTINUOUSLY with Harney's current absolute level via a
    multiplicative interaction term - same idea as jesup_translate's own harney*monroe interaction,
    just applied here. Uses the FULL dataset's statistical power to estimate how the relationship
    changes with level, rather than restricting to a small high-level-only subsample.
    check_regime_dependent_slope.py found the slope itself moves smoothly and monotonically with
    level (-0.01 at low, -0.19 at mid, -0.32 at high) - exactly the shape an interaction term is
    built to capture, not a sudden threshold jump."""
    h_now = bt.harney.get(dt)
    h_trail = _trailing_mean(bt.harney.get, dt, HEAD_TRAIL_STEPS)
    if h_now is None or h_trail is None: return None
    return [h_trail, h_trail * h_now]

@register('G_trailing_harney_x_head_diff')
def variant_g(dt):
    """Refinement of F: h_now and h_trail are nearly the same quantity (current vs 7-day mean of
    the SAME series), so their product mostly just re-expresses h_trail^2 - not a cleanly
    separable "duration x gap" effect. Interact trailing duration with the CURRENT REMAINING GAP
    to Monroe instead (head_diff_now = harney_now - monroe_now, a genuinely different quantity) -
    physically: how much the sustained elevation matters, scaled by how much further Monroe still
    has to rise to catch up."""
    hd_now = _head_diff(dt)
    h_trail = _trailing_mean(bt.harney.get, dt, HEAD_TRAIL_STEPS)
    if hd_now is None or h_trail is None: return None
    return [h_trail, h_trail * hd_now]

def featset_monroe_ext(variant_fn, dt, k, wek_beta, surge_beta):
    base = bt.featset(dt, k, wek_beta, surge_beta)
    if base is None: return None
    extra = variant_fn(dt)
    if extra is None: return None
    return base + extra

def fit_monroe_ext(variant_fn, dates, k, wek_beta, surge_beta, weighted):
    X, Y, W = [], [], []
    for dt in dates:
        v, v1 = bt.monroe.get(dt), bt.monroe.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
        target = bt.monroe.get(dt + k * bt.STEP)
        f = featset_monroe_ext(variant_fn, dt, k, wek_beta, surge_beta)
        if v is None or v1 is None or target is None or f is None: continue
        X.append([v, v - v1] + f); Y.append(target)
        W.append(bt.magnitude_weight(target - v) if weighted else 1.0)
    if len(X) < 10: return None
    return bt.fit_ols(X, Y, W)

def predict_monroe_ext(variant_fn, beta, dt, k, wek_beta, surge_beta):
    v, v1 = bt.monroe.get(dt), bt.monroe.get(dt - bt.TREND_LOOKBACK_STEPS * bt.STEP)
    f = featset_monroe_ext(variant_fn, dt, k, wek_beta, surge_beta)
    if v is None or v1 is None or f is None or beta is None: return None
    xs = [v, v - v1] + f
    return beta[0] + sum(b * x for b, x in zip(beta[1:], xs))
