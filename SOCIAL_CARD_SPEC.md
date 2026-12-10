# Lake Jesup Forecast Chart — Data Spec

This specifies the **data and calculations** behind the "How High, How Likely" Lake Jesup forecast
chart (the one used in the social-media share card), so another coder/AI agent can reproduce the
same numbers in their own dashboard. It deliberately does **not** prescribe a visual design, chart
library, image format, or layout — that's the receiving dashboard's own call. Everything below is
about what data to fetch, what to compute from it, and what exact facts/copy must stay accurate if
displayed at all.

## 1. What the chart shows

A short-range (~4–5 day) water-level forecast for Lake Jesup, FL, expressed as a time series of:
- a **median** (central estimate) line,
- a **25–75%** uncertainty band,
- a **5–95%** uncertainty band,
- one **observed/current** point (today's actual measured level),
- optionally, a handful of **static historical storm-peak reference values** for context.

Lake Jesup itself has no NWS river forecast of its own. The forecast is **derived**: NOAA's
National Weather Service forecasts two *different*, upstream gauges (Lake Harney and Lake Monroe,
both on the St. Johns River), and this project translates those two forecasts into an estimated
Lake Jesup level via a regression fitted against historical data from all three lakes. This
translation step, and its own added uncertainty, is the one genuinely project-specific piece of
this whole pipeline — everything else is a fairly mechanical read of public data.

## 2. Required data inputs

| What | Source | Notes |
|---|---|---|
| Harney forecast (time series) | `https://api.water.noaa.gov/nwps/v1/gauges/GENF1/stageflow/forecast` | JSON: list of `{validTime, primary}` + an `issuedTime`. `primary` is stage height in the gauge's own **native, non-NAVD88 datum** (see §3). |
| Monroe forecast (time series) | same endpoint, gauge id `SNFF1` | same shape/caveats |
| Harney current reading | USGS instantaneous-values service, site `02234000`, parameter `00065` (gage height) | e.g. `https://waterservices.usgs.gov/nwis/iv/?sites=02234000&parameterCd=00065&period=P3D&format=rdb` — take the most recent valid value in the window |
| Monroe current reading | same service, site `02234500`, parameter `00065` | |
| Lake Jesup current reading | SJRWMD telemetry, station `SW_00141_LJESOV` ("Water_Level") | **Already reports NAVD88** — no offset needed. This project's own fetch of it is unusually involved (a Zarr/Blosc/LZ4-compressed time-series API) purely because that's the only public interface SJRWMD exposes; if your own dashboard already has a live Lake Jesup reading from anywhere else, use that instead — the decode mechanism is incidental, not part of the forecast logic. |
| NWS ensemble uncertainty (optional, for full fidelity) | `https://water.noaa.gov/resources/probabilistic/short_term/GENF1.shortrange.hefs.png` (and `SNFF1...`) | NWS publishes its own forecast-ensemble (HEFS) percentile spread for these two gauges, but **only as a rendered PNG chart image** — there is no numeric API for it (confirmed against NWS's own OpenAPI spec). This project decodes that PNG directly (reads pixel colors off calibrated axes) to recover real percentile values. This is the highest-fidelity uncertainty source, but it's inherently fragile (NOAA could change the chart's layout/colors without notice) and nontrivial to reproduce. **§5 gives a simpler fallback** if you don't want to take this on. |
| Flood-category stage values (only needed if doing the PNG decode above) | `https://api.water.noaa.gov/nwps/v1/gauges/GENF1` (and `SNFF1`) → `flood.categories.{action,minor,moderate,major}.stage` | Used only to calibrate the HEFS chart's y-axis pixel-to-value mapping. Not needed if you use the §5 fallback instead. |

## 3. NAVD88 datum conversion

USGS and NWS both report Harney/Monroe stage in that gauge's own unlabeled **native** datum, which
is *not* NAVD88. Lake Jesup's own SJRWMD telemetry, however, already reports NAVD88. To keep every
number on one consistent vertical datum (required before the two gauges' values can be meaningfully
combined into a single Jesup prediction), subtract a fixed offset from every native-datum Harney/
Monroe reading:

```
HARNEY_NAVD88_OFFSET = 1.300   # ft
MONROE_NAVD88_OFFSET = 0.950   # ft

harney_navd88 = harney_native - HARNEY_NAVD88_OFFSET
monroe_navd88 = monroe_native - MONROE_NAVD88_OFFSET
```

These are **exact constants, not estimates** — confirmed zero-variance across 15 years of USGS's
own parallel-published parameter `63160` ("Stream water level elevation above NAVD 1988") versus
parameter `00065` (native gage height) at both sites. Apply this conversion to *every* Harney/
Monroe value before it enters any calculation below — the forecast series, the current readings,
and (if using the HEFS PNG route) the decoded percentile values.

## 4. The translation formula (Harney + Monroe → Lake Jesup)

```
BETA0            = -0.04355109920392117
BETA_HARNEY      =  0.2550947139173086
BETA_MONROE      =  0.6537913462343917
BETA_INTERACTION =  0.00922870017682509

def predict(harney_navd88, monroe_navd88):
    return (BETA0
            + BETA_HARNEY * harney_navd88
            + BETA_MONROE * monroe_navd88
            + BETA_INTERACTION * harney_navd88 * monroe_navd88)
```

This is an ordinary-least-squares fit (with one multiplicative interaction term) against years of
historical same-time Harney/Monroe/Jesup NAVD88 readings. Reproduce it exactly as given — refitting
your own version from scratch would require this project's full historical dataset, which is not
part of this spec; just use these coefficients directly.

### Live bias anchor

`predict()` alone gives an unconditional estimate; it will not necessarily equal *today's actual*
observed Jesup level (real-world drift, seasonal effects, etc. aren't captured by the regression
input features). Anchor every forecast point to today's true reading with a simple live bias
correction, computed once per run:

```
bias = observed_jesup_today - predict(harney_navd88_today, monroe_navd88_today)
```

Then every forecast point's central estimate is:

```
jesup_median(t) = predict(harney_navd88_forecast(t), monroe_navd88_forecast(t)) + bias
```

This is why the chart's **observed point and the start of the forecast trend must be continuous**
— the bias term is specifically constructed to make them agree exactly at `t=0`. (A past build of
this chart accidentally plotted the observed point and the first forecast point as two disconnected
elements with a visible gap between them — if your series data includes a `t=0` observed value
alongside the forecast series, make sure it's the literal first element the trend line is drawn
through, not a separate annotation floating off to the side.)

## 5. Uncertainty (percentile bands)

### Full-fidelity approach (requires the HEFS PNG decode from §2)
For a given forecast time `t`, decode both gauges' HEFS charts to get each gauge's own 5th/50th/
95th percentile stage (native datum), convert to NAVD88 (§3), run each percentile value through
`predict()` + `bias` (§4) to get a Jesup-space 5th/50th/95th, then derive:

```
sigma_hefs = max(0.01, (jesup_p95 - jesup_median) / 1.645)   # 1.645 = z-score at the 95th percentile
sigma = sqrt(sigma_hefs**2 + translation_rmse(days_ahead)**2)
```

`translation_rmse(days_ahead)` is an empirical curve (see below) capturing how much additional
error the translation step itself (not NWS's own forecast) accumulates as lead time grows — it
starts at 0 on day 0 (the bias anchor is exact at t=0 by construction) and grows slowly:

```
TRANSLATION_RMSE_CURVE = {0: 0.0, 1: 0.0391, 2: 0.0544, 3: 0.061, 4: 0.0647, 5: 0.0678, 6: 0.0704,
                          7: 0.0726, 8: 0.0749, 9: 0.0773, 10: 0.0795, 11: 0.0813, 12: 0.0829,
                          13: 0.0844, 14: 0.0857}
# look up by round(days_ahead), clamped to [0, 14]
```

### Simpler fallback (no PNG decode needed)
If you don't want to reproduce the HEFS chart scrape, use a single empirical RMSE-by-lead-time
curve as `sigma` directly (this project's own fallback for exactly this situation, used whenever
the PNG decode fails for any reason):

```
RMSE_CURVE = {1: 0.1354, 2: 0.1313, 3: 0.1301, 4: 0.1298, 5: 0.1284, 6: 0.1277, 7: 0.1299,
              8: 0.1322, 9: 0.1348, 10: 0.1381, 11: 0.1432, 12: 0.1481, 13: 0.1531, 14: 0.1588,
              15: 0.1656, 16: 0.1720, 17: 0.1784, 18: 0.1853, 19: 0.1935, 20: 0.2013,
              21: 0.2090, 22: 0.2155, 23: 0.2233, 24: 0.2290, 25: 0.2346, 26: 0.2398,
              27: 0.2458, 28: 0.2521, 29: 0.2587, 30: 0.2647, 31: 0.2709, 32: 0.2742}
# indexed by 6-hour step (days_ahead * 4), clamped to [1, 32]
sigma = RMSE_CURVE[clamp(round(days_ahead * 4), 1, 32)]
```

### From sigma to percentile band values
Once you have a `median` and `sigma` for a point (either route above), the band values assuming a
normal distribution are:

```
p05 = median - 1.645 * sigma
p25 = median - 0.6745 * sigma
p75 = median + 0.6745 * sigma
p95 = median + 1.645 * sigma
```

(If you used the full HEFS route, you already have real p05/p95 for the near term from the decode
itself — this formula is for the points where you only have a `sigma`, or for the whole series if
you used the simpler fallback.)

## 6. Derived display values

```
hero_peak   = the point with the highest median across BOTH the forecast series AND the real/
              trailing-history ("observed") points - the big headline number must never understate
              an already-recorded high just because the forecast itself doesn't reach that far
current     = the observed point's median value (today's actual reading)
future_peak = the forecast point with the highest median (search ONLY the forecast series, never
              the observed/trailing-history points)
rise_remaining = future_peak.median - current.median
              → if this is <= ~0.02 ft, the forecast itself isn't projecting further rise from here;
                show that as "receding"/"holding steady" rather than a near-zero rise figure. This
                MUST use future_peak, not hero_peak - if the real trailing history's own past high
                (e.g. a reading from just before a brief gauge outage) sits above the current level
                while the forecast is already declining, hero_peak is that past point and
                "hero_peak.median - current.median" can come out positive even though there is no
                forward-looking rise left at all - a stale high from BEFORE today is not an "amount
                remaining" to rise toward.
```

**Units**: convert every headline decimal-feet number to feet+inches if your audience thinks in
that convention:

```
total_inches = round(value_ft * 12)
feet, inches = divmod(total_inches, 12)
# "8 FT 3 IN"
```

For a delta specifically (e.g. rise remaining), drop to inches-only under one foot rather than
showing "0 FT 4 IN":

```
total_inches = round(value_ft * 12)
if total_inches < 12: "{total_inches} IN"
else: feet, inches = divmod(total_inches, 12); "{feet} FT {inches} IN" (omit "{inches} IN" if 0)
```

## 7. Static reference data: historical storm peaks

Lake Jesup's own gauge-recorded peak level (NAVD88, ft) during each of this project's validated
historical storm events — static constants, not derived from any live fetch:

```
TS Fay 2008:    7.52
Irma 2017:      7.00
Ian 2022:       8.74
Nicole 2022:    6.63
Milton 2024:    6.75
```

If displaying any of these, label clearly which storm/year each belongs to — a bare number with no
label is meaningless out of context.

## 8. Exact facts and copy, if displayed

These are factual/naming requirements, not stylistic ones — get them right regardless of how the
chart is designed:

- **Agency name precision**: the forecast is produced by NOAA's **National Weather Service**, via
  its **National Water Prediction Service**, specifically the **Southeast River Forecast Center**.
  Use the precise sub-system name in any methodology/footnote text; a shorter "NWS" label is fine
  for compact on-chart labels where space is tight, but don't drop the more precise names from any
  full explanatory text. (Verify this from the gauges API's own metadata — it includes an `"rfc"`
  field naming the responsible River Forecast Center — rather than assuming.)
- **River name**: "**St. Johns River**" — no apostrophe. This is the correct, official spelling for
  this specific river (a common pattern for US place names that look possessive but aren't,
  officially — don't assume a dictated or remembered spelling is right; check a primary source like
  USGS if unsure).
- **Datum disclosure**: state once, plainly, that all height/stage figures are **NAVD88** — this
  matters for correctness (a reader comparing this number to a different source reporting a
  different datum would otherwise see an apparent few-foot discrepancy that isn't real).
- **Translation-step honesty**: if describing the methodology, say explicitly that the Harney/
  Monroe → Jesup translation is an **unofficial, project-built regression**, not an official NWS
  product — only the underlying Harney/Monroe forecasts themselves are NWS's official output.
- **Historical peaks provenance**: these come from Lake Jesup's own height-gauge readings, not a
  generic "historical record" — say so if citing them.
- Suggested methodology footnote text (edit only for your own house style, not for accuracy):
  > NOAA's National Weather Service, via its National Water Prediction Service (Southeast River
  > Forecast Center), issues a deterministic river forecast for Lake Harney and Lake Monroe every 6
  > hours (~4–5 day horizon); this is translated to Lake Jesup via an unofficial calibrated
  > regression equation, and the uncertainty shown is the combination of the NWS's HEFS ensemble
  > uncertainty and the regression equation's own uncertainty. Historical storm peaks come from
  > Lake Jesup's own height gauge readings. All height numbers in this graphic are NAVD88.

## 9. Update cadence

NWS reissues the Harney/Monroe forecasts roughly every 6 hours. There's no fixed "N-day forecast"
headline to display — the actual forecast horizon is just whatever the live data covers at fetch
time (typically a little over 4 days) — so compute any day-count or date range you show directly
from the fetched series rather than hardcoding a number anywhere.
