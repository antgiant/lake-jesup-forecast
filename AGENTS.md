# Lake Jesup Flood Forecasting — Agent Briefing

This repo is a from-scratch flood forecasting system for **Lake Jesup, FL** (near Sanford/Oviedo,
part of the St. Johns River basin), built entirely from public government APIs (USGS, NOAA/NWS,
SJRWMD, IEM). No proprietary data, no ML frameworks, no numpy — every regression here is OLS fit
by hand via Gaussian elimination in plain Python. If you're picking this up cold, read this file
before touching anything; it will save you from re-discovering (or re-breaking) things that were
already tried.

## tl;dr for the impatient

Run this to get a live crest forecast:

```
python predict_jesup_crest.py --rainfall-forecast
```

That's the one script that matters for day-to-day use. There's also a second, 6-hourly companion
model, `predict_jesup_personal2.py` ("Personal 2.0" — see its own section below) — a genuine but
imperfect improvement, best treated as a cross-check rather than a replacement. Everything else in
this directory is either (a) a historical data file one of the two production scripts depends on
indirectly via baked-in coefficients, (b) a one-off research/test script kept for reference, or
(c) a published-artifact source file. See "File inventory" below before deleting anything — a lot
of files that look like scratch work are actually load-bearing for `bake_coefficients.py` or
`bake_personal2_coefficients.py`.

To regenerate **both** published deliverables (the "How High, How Likely" dashboard and the social
share card PNG) from one single live data pull, run `python build_everything.py` — it chains
`build_fan_chart_data.py` → `inject_fan_data.py` → `build_social_graphic_data.py` →
`build_social_graphic_image.py` and stops early if any step fails, rather than letting a later step
render against stale/missing data. Still republish `fan_chart_artifact.html` by hand afterward
(Artifact tool) if the live dashboard needs updating — this script only regenerates local files.

## The problem

Lake Jesup has no NWS forecast point of its own (its one candidate gauge, LKJF1, is out of
service). But NWS *does* forecast two gauges immediately upstream: **Lake Harney** (GENF1, USGS
02234000) and **Lake Monroe** (SNFF1, USGS 02234500). The core insight of this whole project:
Jesup's level is a tight, fittable function of Harney's and Monroe's levels — so you can get a
real Jesup forecast by (1) taking NWS's Harney/Monroe forecast, (2) running it through a
Harney+Monroe→Jesup translation fit on 28 years of daily data, (3) optionally extending past
NWS's ~5-day horizon with an independent rainfall/surge model of our own.

## The production model

**`predict_jesup_crest.py`** is the one finished, reusable deliverable. Two independent forecast
paths, both printed when you run it:

1. **NWS-based path** (`main()`, always runs): pulls NWS's live deterministic Harney/Monroe
   forecast (6-hourly, ~5 days out) and runs it through the Jesup translation model:

   ```
   jesup = -0.9849 + 0.2463*harney + 0.6418*monroe + 0.00923*(harney*monroe)
   ```

   The `harney*monroe` interaction term matters a lot for storm crests specifically — a plain
   linear combination undershoots every major flood in the 28-year record because the real
   relationship steepens once both gauges are high at once (compounding backwater at Jesup's
   outlet near Sanford). This is the single most important fact about this model.

2. **Rainfall-informed path** (`--rainfall-forecast` flag, calls `rainfall_informed_forecast()`):
   an independent, NWS-free 14-day forecast built from trailing+forecast rainfall, a staged
   Wekiva River sub-model, and a staged chain-propagated ocean-surge sub-model. Slower-building,
   lower peak skill than the NWS path, but it's the only part of this pipeline with a horizon
   past ~5 days, and it's a useful cross-check against NWS when the two disagree.

Coefficients for path 2 are **baked in as constants** (`WEK_BETA`, `SURGE_BETA_H`,
`SURGE_BETA_M`, `HARNEY_BETA`, `MONROE_BETA`, all dicts keyed by lead-time `k` in days) rather
than refit on every run — that refit used to take several minutes (a ~60-call, 30-year NOAA surge
fetch was the biggest cost); baking it in brought a live run down to ~40 seconds. **If you want to
recalibrate against newer data** (e.g. after a future storm adds a data point worth learning
from), rerun `bake_coefficients.py` (reads the local history files, takes ~1 minute, no network
calls) and paste its printed output back over those five dicts in `predict_jesup_crest.py`. Don't
hand-edit those coefficients; always regenerate them.

Useful flags:
- `--rainfall-forecast` — run the independent 14-day cross-check (see above).
- `--storm-speed MPH` — widen the uncertainty band for a fast-moving system, using a coarse n=5
  heuristic fit to NHC forward speed vs. historical miss (see `STORM_SPEED_FIT_SLOPE` comment in
  the script). Storm *size* and *track distance from the basin* were tested too and did **not**
  correlate with error — don't bother re-adding them without new evidence.
- `--harney-pctl` / `--monroe-pctl` — manually feed in NWS's HEFS ensemble percentiles (read off
  the PNG charts the script downloads; there is no numeric API for HEFS) to get a real forecast
  uncertainty range instead of just the point estimate. `hefs_parse.py` (see below) now reads
  these automatically for `flood_alert.py`/`flood_alert_standalone.py` — this flag remains for
  manual/offline use.
- `--skip-charts` — skip downloading the HEFS PNGs.

### Time resolution — read this before promising more precision than exists

Two genuinely different resolutions are stitched together:
- The **NWS path** is 6-hourly for about 5 days — the finest grain anything in this pipeline can
  offer, because it rides on NWS's own real-time hydrologic model output.
- The **rainfall-informed path** is **daily only**, out to 14 days — every input (rainfall, river
  gauges, surge) is a daily value, and the historical error curve it's calibrated against
  (`per_horizon_rmse.json` / `per_horizon_rmse.py`) was measured at daily resolution. Reporting
  sub-daily numbers from this path would be false precision, not real skill.

`STORM_RMSE` (0.147 ft) and `NORMAL_RMSE` (0.155 ft) are *not* lead-time-dependent — they're the
Harney+Monroe→Jesup translation's own error holding Harney/Monroe at their *actual* observed
values, which has no forecast horizon at all (it's a same-day fit quality number, not a forecast
quality number). The lead-time-growing uncertainty you want for a fan chart comes from
`per_horizon_rmse.json` instead (empirical out-of-sample RMSE at each lead-time `k`, 1–14 days,
computed by `per_horizon_rmse.py` against 2022 held out of training). Regenerate that file (same
command) if you ever change the staged model's features.

**`NORMAL_RMSE` (0.155 ft) is the wrong thing to add as a flat, lead-time-independent floor when
combining with real HEFS uncertainty** - found when a published chart's NWS band looked
suspiciously flat for the first ~2.5 days despite HEFS's own per-gauge widths genuinely growing
over that span (confirmed directly - see `hefs_parse.py`'s section). `NORMAL_RMSE` is a *global,
unconditional* historical RMSE, mixing residuals across 28 years/conditions with no per-point
bias correction - not the right quantity for a forecast that starts from a LIVE bias correction
anchored to *today's* exact observed Jesup level. `check_translation_error_growth.py` measured
the quantity that's actually relevant instead: bias-correct `predict()` at a reference day (same
formula the live bias correction uses), then measure how fast that bias-corrected prediction's
residual grows against the REAL (not forecasted) Harney/Monroe/Jesup as days pass - isolating the
translation model's own local-curvature error from Harney/Monroe forecast uncertainty (which HEFS
already covers separately, so this isn't double-counting). Result (`translation_rmse_by_lag.json`,
10855 historical days, lags 0-14): **0.0 ft at lag 0** (exact by construction - the bias-anchor
day), growing smoothly to only **0.039 ft at 1 day**, **0.065 ft at 4 days**, **0.086 ft at 14
days** - all much smaller than the flat 0.155 ft near-term, which is exactly why the old constant
swamped HEFS's genuinely tiny near-term uncertainty and made the band look static. Both alert
scripts and `build_fan_chart_data.py` now look up `translation_rmse(days_ahead)` from this curve
instead of using `NORMAL_RMSE` directly in the HEFS quadrature combination (`NORMAL_RMSE` itself
is untouched and still correct for its *original* purpose - a same-day fit-quality reference, not
a forecast-combination input). `flood_alert_standalone.py` has the curve's values inlined
(`TRANSLATION_RMSE_CURVE`, rounded to 4 decimals) rather than reading the JSON file, consistent
with its single-file requirement.

**Also found and fixed: the chart's NWS line looked "bumpy" compared to NWS's own hydrograph and
the HEFS chart, neither of which show this.** Root cause (confirmed directly,
`check_bumpiness_detail.py`): NWS's deterministic forecast API rounds Harney and Monroe each to
the nearest 0.1 ft. Each series is individually smooth and monotonic, but their rounding steps
land in different 6-hour slots, so `predict()`'s weighted combination (Monroe weighted ~2.6x
Harney) saws up when Monroe ticks up (+0.076 ft) and down when Harney ticks down (-0.032 ft),
alternating - a real artifact of recombining two independently-quantized sources through a
formula with real sensitivity to each input, not a bug in the combination itself. Neither source
chart does this recombination, so neither shows the artifact. Fixed with a light centered moving
average on the NWS line's `median` only (`build_fan_chart_data.py`, right after the HEFS section):
edge points average with their one neighbor, interior points use a 1-2-1 weighted 3-point average;
every percentile field shifts by the same delta as `median` so the (real, HEFS-derived) band shape
and width are preserved exactly - only the quantization noise in the central line is removed.

## Personal 2.0 — the 6-hourly companion model

**`predict_jesup_personal2.py`** is a second, independent cross-check, built after a user asked
why the model couldn't forecast at finer-than-daily resolution given that the raw source data
(USGS instantaneous values, NOAA CO-OPS, NWS gridded QPF) is all 15-min-to-6-hourly. The honest
answer at the time: Personal 1.0's entire staged architecture — features *and* fitted
coefficients — is built around a one-day step, and the only practical 30-year, multi-site
calibration backbone is USGS's *daily-values* service; building a sub-daily version means
re-deriving the whole staged pipeline against a shorter, sub-daily-only history. The user asked
for exactly that, scoped via plan mode, and it was built on its own branch (`personal-2.0`,
merged back to `master` once validated) to keep it from ever silently mixing resolutions with
Personal 1.0.

**Architecture**: the same staged pattern as Personal 1.0 (Wekiva stage-1 → surge stage-1 →
Harney/Monroe stage-2, same OLS-by-hand `solve_linear`/`fit_ols`), reframed at a **6-hour step**,
matching NWS's own cadence rather than going full-hourly, which would likely be dominated by
wind-setup/evapotranspiration noise for this slow, flat basin. It reuses Personal 1.0's
translation constants and bias convention via direct import (`predict_jesup_personal2.py` does
`import predict_jesup_crest as p1`) so that one piece can never drift between the two models,
but has entirely separate fetch/fit/predict functions, baked coefficients
(`baked_personal2_coefficients.py`), and error curve (`per_horizon_rmse_personal2.json`).
**Forecast horizon is 32 steps = 8 days** (`MAX_HORIZON_STEPS`), truncated down from an original
56 steps/14 days - see "forecast horizon truncated" below for why; this was originally built to
match Personal 1.0's full 14-day reach, but the data didn't support showing that far once the
rain-forecast leakage bug (also below) was fixed.
**Every stage is fit twice, as a regime-switching hybrid** - once with magnitude-weighted least
squares (tuned for storms), once with plain OLS (better in ordinary conditions) - and
`is_storm_regime()` picks which set to use per issue time, from signals available in a real
forecast (current trend, trailing rain, current surge, no future data). See "regime-switching
hybrid deployed" below for the full story and why one fixed setting turned out to be the wrong
design.

**Data reality**: USGS instantaneous-value (iv) archives for Harney/Monroe/Wekiva start ~2008, not
1996 — 18 years instead of 28, costing the "Sept 2002 system" out of the validation set but
keeping Fay (2008), Irma (2017), Ian/Nicole (2022), and Milton (2024). Rainfall at 6-hour
resolution comes from raw ASOS `p01i` reports, deduplicated by taking the **max value per
calendar hour** (SPECI reports mid-hour are partial looks at the same rolling-hour accumulation,
not new rain — verified by reproducing Milton's known Melbourne total, 3.06 in vs. ~3.25 in
previously used, within ~6%) — see `fetch_asos_6h.py`. Wekiva-basin rainfall reuses the Sanford
(SFB) ASOS station as a proxy for Personal 1.0's gridded MRMS source (no clean ASOS-equivalent
station sits at that coordinate) — a documented simplification, not an oversight.

**Validation discipline differs from Personal 1.0's**: leave-one-*event*-out (±45-day windows),
not leave-one-*year*-out — 18 years of history with two storms in 2022 (Ian, Nicole) can't afford
whole-year exclusions the way Personal 1.0's 28 years can.

**Go/no-go result, original build**: general accuracy genuinely improved — 2022 held-out RMSE at
the same 9-day lead, 0.373 ft vs Personal 1.0's 0.396 ft — consistently across the whole 1–14 day
horizon. Storm-crest accuracy was *close to* but not better than Personal 1.0 (mean|miss| 0.558 ft
vs 0.489 ft): Fay/Irma/Milton essentially unchanged, Ian within rounding distance, Nicole the one
real remaining gap with a specific cause — see `diagnose_storm_p2.py`: a fast, ~36-hour rain burst
arriving right at the end of the 9-day forecast window, which the linear "total future rain"
feature couldn't distinguish from the same total spread out over time.

**Rain-burst-magnitude feature (added after this), a genuinely bigger win**: a user noticed that
the Nicole/Milton failure mode — intense, concentrated rain overwhelming the model — isn't a
storm-specific phenomenon in a state known for short, intense bursts, and asked whether searching
for burst events *outside* named storms could improve the model generally. `search_rain_bursts.py`
scanned all ~27,000 ordinary 6-hourly issue times in the 2008–2026 record (not just the 5 named
storms) and found that the single largest 24-hour rainfall burst within the forecast window
correlates with forecast |error| *more* strongly (r=0.44) than the total future rain already used
as a feature (r=0.41) — while a pure concentration ratio (burst ÷ total) does **not** (r=0.03), so
burst *magnitude*, not relative "burstiness," is the real signal. Adding `future_max24h(basin)` and
`future_max24h(local)` as two new stage-2 features (`featset()` in `backtest_personal2.py`,
mirrored in `predict_jesup_personal2.py`'s `predict_ahead`) and rebaking: **Milton's miss dropped
from 1.66 to 1.42 ft**, general RMSE improved at *every* lead time tested (0.4% at 1 day, growing
to 12.4% at 14 days — see `burst_feature_multi_k_test.py`), current 9-day numbers are **0.347 ft
general RMSE** and **0.509 ft storm mean|miss|**, both now better than or essentially tied with
Personal 1.0's 0.396/0.489. Nicole (−0.65 ft) is essentially unchanged — its failure mode is the
burst arriving too late in the window for *any* same-window feature to anticipate, which is a
different problem (forecast lead time vs. feature shape) than the one this fix targets. **Treat
Personal 2.0 as a second opinion, not a strict upgrade** — where it and NWS disagree, that
disagreement is itself informative, which is why the fan chart's drag-to-compare view uses
Personal 2.0 (not Personal 1.0) to complete the picture past NWS's own horizon; see the "Published
artifacts" entry below for why Personal 1.0 was removed from that chart specifically.

If you want to push this further: `search_rain_bursts.py`'s framework (scan thousands of ordinary
periods, correlate a candidate feature against |error|, only then test it in the real model) is
reusable for other candidate features — e.g. a burst feature with a shorter window (6h/12h instead
of 24h) to see if it helps Nicole's specific late-arriving-burst problem, or testing burst features
on the Wekiva/surge stage-1 models too (only stage-2 Harney/Monroe has them so far).

**Multiplicative "fudge factor" tested against the delta-grading finding, NOT deployed — a genuine
tradeoff, not a bug.** "How Much, How Wrong" (see Published artifacts) found Personal 2.0's
predicted *change* in level undershoots the real change by ~31% at the median, fairly flat across
change-size buckets — evidence of a pure multiplicative bias (OLS attenuation toward the mean
given noisy predictors), not a broken feature. Tried fixing it with `fudge_factor_test.py`:
`predicted_level_corrected = issue_level + FUDGE * (raw_predicted_level - issue_level)`, FUDGE
fit on training data only (same leave-one-event-out / 2022-holdout discipline as every other test
here). Two traps hit while building this, both worth not repeating:
1. First attempt fit FUDGE by regression-through-origin (minimizing squared delta error). Got
   FUDGE ≈ 1.01 — looked like "no bias exists," which would have *contradicted* the original
   finding. It doesn't: squared-error (RMSE) and median-percent-error are different loss
   functions. A least-squares-fit model is already close to optimal for squared error by
   construction, so rescaling its own output to again minimize squared error is close to a
   no-op. It says nothing about the median-ratio metric, which squared-error fitting has no
   reason to get right.
2. Second attempt fit FUDGE as `median(actual_delta/predicted_delta)` directly and used it as-is.
   Got FUDGE ≈ 0.97 — again looked like no bias, and again wrong, this time from a cleaner
   algebra mistake: `median(1/X) != 1/median(X)` for a skewed ratio distribution. The right
   closed form (median is equivariant under multiplying by a positive constant):
   `FUDGE = 1 / median(predicted_delta/actual_delta)`. That gives **FUDGE ≈ 1.44–1.47** —
   consistent with the original −31% finding, as it should be.
With the corrected FUDGE ≈ 1.45 (fit on 2022-excluded training data, applied to held-out 2022):
median percent-error −31.5% → **−0.7%**, within-±25% 26.1% → 36.1%, and general RMSE (vs the real
daily Jesup gauge) actually *improved slightly*, 0.347 → 0.328 ft.

**First storm check was too thin, and got corrected after a user question.** Checking the 5 named
storms initially used `backtest_personal2.py`'s own single-point convention — one forecast per
storm, the one whose 9-day-ahead target lands exactly on that storm's historically-recorded peak
date. By that check, fudging made the 5-storm backtest *worse on average* (mean|miss| 0.509 →
0.716 ft): Milton improved a lot (1.42 → 0.43 ft) but Fay, Ian, and Nicole got worse. That looked
like "storms are already accurate, don't need the correction" - until a user asked a sharp,
correct question: are there *really* enough independent events to justify the chart's big-delta
buckets, and if storms are the dominant source of big deltas, why did the per-storm check show
something different from the bucket medians? Checking both things properly
(`check_bucket_independence.py`, `fudge_factor_full_window_test.py`):
- The buckets are real, not an artifact of one slow event getting counted many times as
  overlapping 6-hourly samples: date-clustering the 0.5–1ft/1–2ft/2ft+ buckets into contiguous
  episodes finds 170/35/8 *independent* episodes respectively (not just the 5 named storms), and
  taking one median per episode (equal weight per event, not per sample) still gives −32%/−24%/
  −29% - the undershoot is broad, not a counting trick.
- But the single-point-per-storm check was itself the misleading part: evaluating *every*
  6-hourly forecast made during each storm's full window (337 forecasts across all 5 storms,
  not 5 cherry-picked points) found the fudge factor makes storm-window accuracy worse on
  average **again, now on much firmer footing**: mean|miss| 0.256 → 0.316 ft combined, and worse
  for Fay (0.079→0.440), Nicole (0.279→0.365), and Milton (0.319→0.368) specifically, not just a
  noisy artifact of which single day each storm's official "peak" happened to fall on.
So the corrected, better-supported conclusion matches the original one: the ~31% undershoot is
real and broad - including in the general vicinity of storms - but a single global multiplicative
correction still trades away storm-window accuracy for everyday/aggregate accuracy, consistent
with this project's earlier, separate finding (item 10 in "what was tried and ruled out") that no
single scalar "how wrong will I be" signal transfers cleanly across storms. **Not baked into
production** pending a decision on which failure mode matters more for this project's actual
purpose (flood warning during storms, where the degradation lands, vs. everyday accuracy, where
the improvement lands) — ask before deploying a global version of this; a per-storm-type or
magnitude-gated version might split the difference but hasn't been tried.

Follow-up investigation (a user asking "what % of the predicted change comes from rain vs
everything else") found the SAME root cause showing up a third way: decomposing the linear model's
own terms, β₁ (the coefficient on the current level, which should be ~1 under pure persistence) is
0.937 for Harney and 0.900 for Monroe — classic OLS shrinkage again, this time visible directly in
a fitted coefficient rather than in an aggregate error metric. That pointed at the real fix.

**SUPERSEDED: weighted least squares, deployed to production.** Rather than rescaling the fudged
model's OUTPUT (the problem above — can't tell at forecast time which case needs correcting),
`fit_ols()` in `backtest_personal2.py` now takes optional per-sample weights, and
`wekiva_stage1_beta`/`surge_stage1_beta`/`fit_ahead` all weight each training sample by
`magnitude_weight(delta) = max(0.1, |delta|)` — the size of that sample's own real change. This
fixes the FIT itself: the ~27,000 ordinary-day samples no longer swamp the few hundred storm-scale
ones in the normal equations. Validated on the same robust full-storm-window test used to correct
the fudge-factor analysis above (337 forecasts across all 5 storms' full windows) — and unlike the
fudge factor, it's a genuine win on **both** axes: general 2022 RMSE 0.347 → **0.305 ft**, AND
storm-window mean|miss| 0.256 → **0.231 ft** (improved, not worsened). Per storm: Milton 0.319 →
0.185 ft and Ian 0.434 → 0.317 ft improve a lot; Fay, Irma, and Nicole each get mildly worse, but
the net across all 337 forecasts is a real improvement, not a wash. Baked and deployed (see
`predict_jesup_personal2.py`'s updated docstring for current numbers); the fudge-factor section
above is kept for the record since it's what led here, but is no longer a live consideration.
`WEIGHT_FLOOR = 0.1` ft is a first guess, not something tuned — if you revisit this, trying a
higher power (`|delta|^2` instead of `|delta|`) to weight storms even more heavily is a natural
next experiment, as is checking whether a lower floor changes the Fay/Irma/Nicole regression.

**Quantile (median/L1) regression tested as the "heavier lift" alternative, rejected.** On branch
`quantile-regression-experiment`: replaced the magnitude weighting with IRLS-based median
regression (minimize absolute error instead of squared error) - worse on every metric tested,
including worse than the ORIGINAL unweighted model on some (Milton miss +1.94 ft, vs weighted
LS's +0.45 ft and the original +1.42 ft; general RMSE 0.424 ft vs weighted LS's 0.305 ft).
Makes sense: median regression is explicitly designed to be *robust to* (downweight) outliers,
exactly backwards from what this problem needs - more sensitivity to rare large events, not less.
Branch kept unmerged as a documented negative result.

**Day-5 chart "bump" - diagnosed wrong once, then found to be a real leakage bug.** A user spotted
a sharp bump/dip around day 5 in the published chart and asked to fix it. First diagnosis: the
surge sub-model's `lagged` term switched on with a hard if/else exactly at
`k == SURGE_LAG_STEPS` (20 steps = 5 days), and the single-point lookup was aliasing the ~12.4h
semidiurnal tidal cycle into the forecast. Fixed that (smoothed the lookup over a +/-2-step
window, ramped the term in over steps 12-28) - backtested fine (no regression), but a user then
reported the live chart was now MORE volatile, not less. Re-diagnosis found the real, deeper bug:
for `k > SURGE_LAG_STEPS`, the lookup `surge.get(dt + (k - SURGE_LAG_STEPS) * STEP)` reaches for a
Mayport reading *between* the issue time and the target time - unknowable at real forecast time.
Backtesting (full hindsight over historical data) let this silently work, which is a form of
leakage into every `k > 20` fit; confirmed empirically that live production's surge fetch never
has data past "now", so this term always degenerates toward 0 in deployment - but the *number of
still-valid points* in the smoothing window shrinks unpredictably (3 -> 2 -> 1 -> 0) as more of it
crosses into the future, and THAT instability (not the original hard-switch) was what was actually
swinging `SURGE_BETA_H[k][1]` from +0.94 to -0.52 to -0.81 across k=18-21 and producing the bump.
**Fix**: clamp the lookup offset so it never looks past `issue_time + SURGE_CENTER_FLOOR`
(`SURGE_CENTER_FLOOR = -(SURGE_LAG_STEPS - SURGE_RAMP_START) = -8`), chosen specifically so the
clamp's own transition point lands exactly where the ramp's blend weight is still zero - any
coefficient discontinuity sitting at that boundary now contributes nothing to the output. Checked
directly against the live chart (not just the backtest) this time: `predict_jesup_personal2.py`'s
printed 56-step trajectory is now smooth from day 0 through day 14, no residual bump anywhere.
**Honest accuracy cost**: general 2022 RMSE 0.305 -> 0.316 ft, full-window storm mean|miss| 0.231
-> 0.242 ft - the earlier numbers were partly inflated by the leakage, so these are worse but
correct. Worth remembering: this is now the SECOND time in this project an "obviously cosmetic"
chart artifact turned out to trace back to a real correctness bug (the first was the SVG rendering/
data-corruption bugs earlier in the fan-chart build) - don't assume a visual glitch is purely
cosmetic without checking the underlying feature computation.

**Discharge (streamflow, cfs) feature tested, REJECTED - a clean negative result.** A user
hypothesized that flow rate at each site's own USGS gauge (both Harney 02234000 and Monroe
02234500 report discharge, confirmed via direct API query, full 2008+ history fetched into
`harney_discharge_6h.json`/`monroe_discharge_6h.json`) should be a faster leading indicator than
stage height, since a flat, lake-dominated system's level lags behind flow - the water has to
accumulate before the lake visibly rises, while flow itself is measurable immediately. Tested
three ways, documented in `backtest_personal2.py`'s featset comment and `discharge_multi_k_test.py`:
1. Current discharge + discharge trend, raw cfs: destabilized the fit badly (full-window storm
   mean|miss| 0.233 -> 0.321 ft, general RMSE 0.304 -> 0.322 ft).
2. Scaled to kcfs: identical numbers - confirms this wasn't a numerical conditioning issue, it's
   genuine collinearity (raw discharge is tightly linked to the level itself via the channel's
   rating curve).
3. Discharge TREND only (dropping the absolute level): recovered most of the damage (0.233 ->
   0.255 ft) but still not an improvement, and testing at every lead time from 1 to 9 days found
   no meaningful signal anywhere - differences from the no-discharge model are in the 4th decimal
   place (noise) at 1-7 days, worse at 9 days.
Conclusion: if level and discharge are related through a roughly fixed rating curve, their TRENDS
are redundant too, not just their absolute values - discharge isn't carrying information the
level trend doesn't already have. Not deployed. The fetched discharge data files are kept (legit,
reusable, cheap) but the production code does not use them.

**Rain-forecast leakage - a BIGGER version of the surge leakage bug, found when a user asked
"do you have a similar leakage problem with rain predictions?" right after the surge fix.**
`future_sum`/`future_max24h` pulled from the SAME historical rain series used for trailing sums,
with no distinction between "known" and "would-be-forecast" - so during backtesting (full
hindsight), the "future rain" features saw the REAL rain that fell during the ENTIRE k-step
window, for every k up to 56 (14 days). Live production only ever has a real NOAA QPF forecast
out to ~31 steps (7.75 days, confirmed empirically against the live API - `fetch_basin_forecast_6h`
simply has no data past that) and assumes zero further rain beyond that - so backtesting was
scoring against information no real forecast at lead times beyond ~8 days could ever have had.
Quantified (`rain_leakage_test.py`, capping the lookahead at the real QPF horizon and comparing):

| lead time | oracle (as reported) | honest (capped at real QPF horizon) |
|---|---|---|
| 9 days | 0.316 ft | 0.333 ft |
| 11 days | 0.361 ft | 0.474 ft (+31%) |
| 14 days | 0.420 ft | 0.685 ft (+63%) |

Fixed by capping every future-rain lookup (`future_sum`, `future_max24h`, in both the Wekiva
stage-1 model and the main stage-2 featset) at `QPF_HORIZON_STEPS = 31`, in training as well as
prediction - the true `k` is still used for the TARGET being predicted, only the rain-lookahead
is capped. This is rain's analog of the surge fix above: align what the model is fit against
with what a real forecast would actually have, rather than secretly rewarding it for using
information from the future.

**Forecast horizon truncated from 14 days to 8 days (32 steps) - a user's call, backed by data,
self-corrected once.** With the rain leakage fixed, the honest per-horizon RMSE curve was
finally trustworthy enough to ask the real question: how far out is this actually worth
showing? Day-over-day RMSE increments: 4→5d +0.033, 5→6d +0.031, 6→7d +0.026, **7→8d +0.022**
(a local MINIMUM - the smoothest point on the entire curve), 8→9d +0.042 (nearly doubles), 9→10d
+0.066, 10→11d +0.075. That minimum lands exactly at the edge of the real ~7.75-day QPF horizon
above - not a coincidence, the mechanistic cause is the same thing. *First pass at this
recommended 9 days instead of 8 - caught and corrected by the user as motivated reasoning: 9 was
anchored on this project's longstanding "9-day" reporting habit (Personal 1.0's own convention),
not on what the curve itself does. The data points to 8, not 9, and 8 is what shipped.*
Cross-checked against naive baselines so "big RMSE number" wasn't read as "worthless" by
reflex - at 14 days the model (0.685 ft) still beats persistence (1.245 ft) and trend-
extrapolation (2.216 ft) by a wide margin (`persistence_baseline_test.py`), so the far end of the
old horizon wasn't noise, it just wasn't *decision-grade* (a 0.685 ft RMSE implies a ~±1.1 ft 90%
band, wide enough to span "near-normal" to "near-record" at once). `MAX_HORIZON_STEPS` in both
`backtest_personal2.py` and `predict_jesup_personal2.py` is now 32; `K` (the standard reporting
lead time used throughout `backtest_personal2.py`'s own validation code) is now 32, not 36.
Anything elsewhere in this codebase still describing "14 days" or a "9-day" Personal 2.0 lead
(decomposition/grading-scheme scripts run before this change, mostly) is describing a prior
state, not a bug to fix retroactively - no need to regenerate those unless specifically asked.

**Regime-switching hybrid deployed - "which single setting?" turned out to be the wrong
question.** A user noticed Personal 2.0 had visibly drifted further from NWS's own forecast
since weighted least squares was deployed, and asked what could close that gap. Comparing the
live model against 3 earlier git checkpoints run against today's identical live conditions
pinned the cause precisely: the original model and the model with the burst feature added were
both within 0.00-0.04 ft of NWS at days 2-3; weighted least squares opened that to ~0.10 ft and
nothing since has closed it. The first question that raised - is there a way to get both
accuracy and NWS-closeness? - led to re-testing weighted vs unweighted across 7 different
holdout years instead of just 2022 (which happens to contain 2 of the 5 named storms, and was
the only year ever tested up to that point):

| year | weighted RMSE | unweighted RMSE | weighted's edge |
|---|---|---|---|
| 2010 (quiet) | 0.312 | 0.277 | **-13%** |
| 2015 (quiet) | 0.228 | 0.225 | -2% |
| 2017 (Irma) | 0.272 | 0.317 | **+14%** |
| 2019 (quiet) | 0.215 | 0.218 | +1% |
| 2021 (quiet) | 0.272 | 0.237 | **-15%** |
| 2022 (Ian+Nicole) | 0.291 | 0.331 | **+12%** |
| 2024 (Milton) | 0.254 | 0.263 | +3% |

Weighted least squares wins clearly in every storm year and loses in the quiet ones - a genuine
bias-variance tradeoff (it deliberately specializes the fit toward rare large deltas), not the
universal improvement the original 2022-only test made it look like. Most years in this 18-year
record have no named storm, so "always weighted" quietly costs accuracy most of the time in
exchange for doing better during the rare events this project cares about most.

The fix a user proposed - detect which regime you're in and switch, closer to how NWS's own
ensemble guidance works than one fixed model - required a detector built only from signals a
real forecast actually has (no future data): current trend, trailing rain, current surge.
**Important correction made while calibrating it**: a detector based on future rain (burst/
total within the real QPF horizon) completely missed Ian - both were exactly 0.0, because Ian's
catastrophic rise came from rain that had *already fallen* far upstream and was propagating down
the river chain, not rain still ahead of the forecast window. Switching to trend/trailing signals
caught Ian clearly instead (`trend_h` = 1.83 ft/day at its K=32 issue time vs a p99 of 0.37
across the whole historical record). Final detector (`is_storm_regime()` in
`backtest_personal2.py`, `STORM_THRESHOLDS`): flag storm regime if ANY of trend_h >= 0.17,
trend_m >= 0.12, trailing_basin >= 5.74 in, trailing_local >= 5.56 in, or surge >= 1.11 ft (each
value is that signal's own 95th percentile across ~27,400 historical issue times). Fires on
17.5% of all days, tracking sensibly by year (7.3% in quiet 2010, 26.7% in 2022). Catches Fay,
Irma, Ian, and Milton at their own K=32 issue times; **Nicole remains undetectable by design, not
by flaw** - her driving burst arrives too late in the window to show up 8 days ahead, the same
timing problem documented earlier in this file, which no precursor signal can fix.

Validated across the same 7 holdout years (`hybrid_validation_test.py`): the hybrid lands within
~1% of the better single-mode choice in 5 of 7 years, and actually **beats pure weighted LS** in
2022 and 2024 (0.274 vs 0.291; 0.252 vs 0.254) by picking the right coefficients for specific
issue times within those years rather than one fixed setting for the whole year. The one real
weak spot: **Irma, where the hybrid underperforms pure weighted LS by ~10%** - her own precursor
signal was borderline on every input (trend_h only 0.079, well below threshold; only trailing
rain and trend_m cleared it), likely causing the regime to flicker across her own forecast
window instead of staying consistently in "storm" mode. Worth revisiting if a cleaner Irma
signal turns up, but not blocking deployment - it's one weak point against five storms the old
single-regime approach handled no better overall (and often worse, since the single-regime
model costs quiet-year accuracy everywhere, every year, not just the one week a borderline storm
occurs).

Deployed: `baked_personal2_coefficients.py` now stores two full coefficient sets per k, suffixed
`_STORM`/`_ORDINARY` (`WEK_BETA_STORM`, `HARNEY_BETA_ORDINARY`, etc. - 10 dicts total).
`personal2_forecast()` in `predict_jesup_personal2.py` computes the regime once, at the issue
time, and uses that one set for the whole 8-day trajectory (not re-decided per lead-time step -
a forecaster decides "today looks stormy," not "today looks stormy for day 3 specifically but
not day 5"). `per_horizon_rmse_personal2.py` now also uses the hybrid, so the published chart's
percentile bands describe what the deployed model actually produces. Current baked numbers:
general 2022 RMSE 0.274 ft (improved from 0.291), full-window 5-storm mean|miss| 0.242 ft (a
small regression from 0.231, worth it for the general-accuracy gain and the much closer NWS
tracking in ordinary conditions - the majority of the time).

One honest caveat found while checking this against live conditions: as of this writing, current
real-world conditions are themselves flagged as storm regime (`trend_h` = 0.80 ft/day, well
above threshold - a genuinely active, elevated rise, not a calm baseline day) - so the hybrid
does NOT resolve the specific NWS gap visible in the chart *right now*. It's doing what it's
designed to do: using the storm-tuned coefficients because current conditions genuinely look
elevated by every signal checked, independent of whether any agency has named the event. The
benefit shows up across the many ordinary periods this project's data says make up most of the
historical record, not necessarily today specifically.

**One real bug found and fixed along the way, worth not repeating**: USGS `iv`'s legacy RDB format
reports timestamps in **local time** (EST or EDT depending on season) with the zone in a separate
column that's easy to silently ignore — mixing that with the UTC-keyed surge/rain series would
misalign them by up to 5 hours against a 6-hour bin, nearly a full step. Fixed by switching to the
`format=json` (WaterML) output instead, whose `dateTime` field embeds the UTC offset directly
(`'2022-06-01T00:00:00.000-04:00'`), parsed with `datetime.fromisoformat()` +
`astimezone(UTC)` — no lookup table, no ambiguity. Both `fetch_usgs_6h.py` (historical) and
`predict_jesup_personal2.py`'s `fetch_usgs_iv_6h` (live) use this now. If you ever add another
USGS iv fetch anywhere in this project, use the JSON format from the start.

## Data sources (all public, no API keys)

**Before writing a new fetch against any of these: check `data_store.py` first, and extend it
there if what you need isn't already covered - never a standalone script with its own
`urllib.request`/`json.dump`.** See "Working conventions" below for the real incident (a lost-
progress near-miss on a 40-year creek-discharge backfill) that made this a hard rule, not a
preference.

| Source | What it's used for | Notes |
|---|---|---|
| USGS NWIS (`waterservices.usgs.gov/nwis/{dv,iv,site}`) | Daily/instantaneous gauge height & discharge for Harney, Monroe, Wekiva, and the up-river chain gauges | `dv` = daily values, `iv` = instantaneous (last ~120 days only) |
| NOAA NWPS (`api.water.noaa.gov/nwps/v1`) | NWS's own deterministic Harney/Monroe forecast (GENF1/SNFF1) | 6-hourly, ~5 day horizon |
| NOAA HEFS charts (`water.noaa.gov/resources/probabilistic/...`) | Ensemble forecast uncertainty | **PNG images only, no numeric API** (verified exhaustively against NWS's own OpenAPI spec and the National Water Model's ensemble endpoint — see `hefs_parse.py`'s docstring). Read automatically by `hefs_parse.py`; `--harney-pctl`/`--monroe-pctl` remain for manual entry |
| NOAA gridded forecast (`api.weather.gov/points/{lat,lon}` → `forecastGridData`) | QPF (rainfall) and wind (speed/direction/gust) forecasts | ISO8601 duration-coded time series; needs a `User-Agent` header |
| IEM Iowa Mesonet (`mesonet.agron.iastate.edu`) | (a) `/cgi-bin/request/daily.py` — deduplicated daily ASOS rainfall; (b) `/iemre/multiday/.../json` — MRMS radar rainfall reanalysis | See gotchas below — both have real bugs/limits you need to route around |
| NOAA CO-OPS Tides & Currents (`api.tidesandcurrents.noaa.gov/api/prod/datagetter`) | Mayport (station 8720218) water level / predicted tide / wind, to compute storm surge | See gotchas — several product/latency traps |
| SJRWMD telemetry (`mdp.sjrwmd.com/data/internet/timeseries/...`) | Lake Jesup's own live level (no USGS gauge covers it) | Custom Zarr/Blosc/LZ4 binary format, decoded from scratch in `latest_jesup_level()` — no external libs |
| NHC HURDAT2 (`nhc.noaa.gov/data/hurdat/...`) | Historical storm track, forward speed, size (wind radii) | Plain fixed-width-ish CSV, one block per storm |
| SJRWMD / Seminole County reports (various PDFs) | Background research on watershed control structures, local flood resiliency | Read via `pypdf`; `WebFetch` fails on large/compressed PDFs — download and extract locally instead |

### API gotchas worth not re-discovering

- **IEM `daily.py`**: raw 6-minute ASOS summing double-counts rainfall, because storms trigger
  extra "special" (SPECI) reports. Always use the `precip_in` column from `daily.py`, which is
  already deduplicated — never sum raw 6-minute obs yourself.
- **IEM `iemre/multiday`**: silently drops the `mrms_precip_in` field (no error, just empty) for
  date ranges longer than ~1 year. Always chunk into ≤365-day requests when building a long
  history. Short (~20 day) live-use requests are fine as a single call.
- **NOAA CO-OPS 31-day limit**: 6-minute products (`water_level`, `wind`, etc.) hard-cap at 31
  days per request (explicit 400 error). `hourly_height` + `predictions&interval=h` allow
  full-year requests instead — use those for building long history.
- **NOAA CO-OPS `predictions` response key**: the JSON comes back under `"predictions"`, not
  `"data"` (unlike every other product). Easy to get this wrong and silently fetch nothing.
- **NOAA CO-OPS `datum` parameter**: `hourly_height`/`predictions` requests need an explicit
  `datum=MLLW` or they can fail silently. Always pass it.
- **NOAA CO-OPS verified vs. preliminary data**: the `hourly_height` *verified* product (used for
  long calibration history) lags real time by **about three weeks** pending NOAA's QC review —
  nowhere near fresh enough for "today's surge." Live use needs the `water_level` *preliminary*
  6-minute product instead (see `fetch_mayport_surge_recent()`), merged on top of the verified
  history.
- **USGS NWIS rate limits**: fire enough requests back-to-back and you'll get 429s. Always retry
  with backoff and add a small (~1.5s) politeness delay before each new station call — the user
  explicitly asked for this to be respected, and it's just good citizenship against a public,
  unauthenticated government API. This is now centralized: `data_store._retry()`/`_fetch_url()`
  give a 429 specifically respectful treatment (honor a `Retry-After` header if the server sends
  one, otherwise back off harder than for an ordinary transient blip), and every fetch routed
  through `data_store` — which as of the "centralized data store" update below is nearly all of
  them, including `predict_jesup_crest.py`'s own shared `fetch()` helper — gets this for free. See
  that section for the full story, including the two places that had ZERO retry logic at all
  before this (not just missing 429 handling) until this pass found them.
- **Personal 1.0 (the rainfall-informed path) runs ~1-1.5 days behind wall-clock "now"**:
  `rainfall_informed_forecast()`'s own reference day (`today` in its code, now part of its
  return value) is the latest USGS DAILY MEAN available for both Harney and Monroe - which
  lags the live instantaneous reading by up to ~1.5 days, since a day's mean isn't finalized
  until the day is over. Its k=1 is a forecast for `today + 1 day`, not "1 day from whenever
  you happen to call the function." An earlier version of `build_fan_chart_data.py` labeled
  Personal 1.0's points using wall-clock `now + k days` instead, which silently shifted its
  whole trajectory ~1.5 days too far into the future on the chart - during the active rise in
  Nov 2026 that was enough to make a point that was actually forecasting a RISE from its own
  reference day look like a decline relative to the live reading (a user caught this by asking
  "why does the prediction start lower than reality", which traced back to this exact mislabel,
  not a real forecasting error). Fixed by having the function return `(traj, today)` and having
  the caller compute dates/day-offsets from that `today`, not wall-clock `now`. This also means
  Personal 1.0's own chart can legitimately show a `days_ahead` slightly below 0 (its own last
  known data point, before its first real forecast) - the chart's scale-building code handles a
  non-zero-starting domain for exactly this reason; don't re-introduce an assumption that every
  series starts at day 0.
- **Re-injecting data into `fan_chart_artifact.html`**: it holds its data as a literal
  `const DATA = {...pretty-printed JSON...};` block. If you ever need to swap that data via a
  quick string-splice script instead of a clean find-the-placeholder-and-replace, locate the
  **matching closing `};`**, not the first `\n` after `const DATA = ` — the JSON is multi-line, so
  the first newline lands right after the opening `{`. Getting this wrong once left the entire old
  data block dangling as orphaned, syntactically invalid object-literal fragments right after the
  new one, which silently aborted the whole `<script>` tag (visible as the page never updating past
  its static placeholder text, with a generic "Script error." in the console and no useful stack
  trace). Prefer rebuilding from the `__FAN_CHART_DATA__` placeholder + a plain `.replace()` (see
  how the first publish does it) over ad hoc re-splicing.
- **`WebFetch` on big PDFs**: fails outright (`maxContentLength` exceeded, or silently mangles
  compressed PDF streams). Download with `urllib`/`PowerShell` and extract text with `pypdf`
  (`pip install pypdf` if not present) instead.

## Methodology — what was tried, what worked, what didn't

Read this before re-attempting something that's already been ruled out. Full narrative detail is
in the git history / original conversation, but the short version:

1. **Harney alone → Jesup**: an okay baseline, but notably bad during storm crests specifically
   (Ian RMSE 0.84 ft).
2. **Harney + Monroe + interaction term → Jesup**: the actual production model. The interaction
   term is what fixes storm crests; it exists because Jesup's outlet backs up disproportionately
   once *both* upstream lakes are high at once, not just either one.
3. **Rainfall added directly to the Harney/Monroe→Jesup translation**: did nothing — Harney and
   Monroe's own levels already encode whatever rainfall reached them. Rainfall only helps when
   added to a *k-days-ahead forecast of Harney/Monroe themselves*, not to the translation step.
4. **Hurricane Milton (Oct 2024) was this model's worst miss** (originally +2.82 ft using a
   basin-wide rainfall average). Diagnosed via news research + NWS's own model-design papers:
   Milton's heaviest rain band sat hyper-locally over Sanford/De Bary (NWS: 6–13 in; FSU
   climatologist: De Bary 14.73 in), not spread across the basin. A 651-call, 21-point systematic
   MRMS radar grid was tried and did **not** beat a much simpler fix: adding Sanford (SFB ASOS
   station) as its **own separate feature**, not blended into the basin-wide average (which
   dilutes exactly this kind of geographically lopsided storm). This was the single biggest
   accuracy win in the project (2022 RMSE at 9-day lead: 0.659 → 0.430 ft) and the core lesson:
   **basin averaging is the problem for lopsided storms, not gauge density.**
5. **Wekiva River (USGS 02235000) added as a staged sub-model**: NWS/SERFC's own paper states 68%
   of this river's volume is local flow, not upstream-Harney — the Wekiva, joining right at
   Sanford, is a big piece of that local signal. Feeding Wekiva's *raw* discharge/rainfall
   straight into the Harney/Monroe regression fixed Milton but broke Ian and Irma (overfitting to
   one storm with only ~7 to calibrate against). The fix that stuck: fit a dedicated
   Wekiva(t+k) ~ rainfall model on ~9,000 *ordinary* days first, and feed *that forecast* (not raw
   rainfall/discharge) into Harney/Monroe's regression. This "staged" pattern — calibrate a
   forcing→response relationship on abundant ordinary days, then feed the forecast rather than
   the raw forcing downstream — is the single most important architectural idea in this project
   and is reused for surge (next item).
6. **Storm surge / wind**: tried extensively and mostly failed before the breakthrough. Raw wind
   magnitude: ~zero correlation (ignoring direction cancels onshore/offshore). Directional/vector
   wind (projected onto the ~85° onshore bearing at the St. Johns inlet): correctly signed but
   still didn't help the actual forecast. Day-aligned wind-to-surge (fixing a suspected temporal
   misalignment): didn't help either, and confirmed the real problem wasn't alignment — it was
   **sample size**: only 6–8 named storms exist to fit a direct Mayport→Harney relationship
   against, so every fit was really just fitting Milton (or whichever storm was in the training
   window). **The fix that worked**: reframe the problem as signal *propagation through the chain
   of USGS gauges* between the ocean and Harney (Jacksonville → Buffalo Bluff → Astor → DeLand →
   Monroe → Harney; several explicitly flagged "ST-TS", tidal stream, by USGS) rather than as a
   direct ocean→Harney fit. That turns a handful of storms into ~9,300 *ordinary* days where the
   same propagation physics (delay + attenuation) is measurable at small, routine magnitude.
   Fit that way, the surge signal correlates cleanly with physically sensible, monotonically
   increasing lag the whole way upriver (Jacksonville r=0.69 lag 0d → Harney r=0.18 lag 5d) and,
   used as a staged feature exactly like Wekiva, is the first surge-related feature all project
   to help Milton (1.76 → 1.65 ft) **without** hurting any other historical storm. This is now in
   production (`SURGE_BETA_H`/`SURGE_BETA_M`/`MAYPORT_SURGE_STATION` in `predict_jesup_crest.py`).
7. **Nonlinear (amplitude-dependent) surge transfer function**: storm surge is physically a
   shallow-water wave (same wave class as a tsunami), and that class of wave genuinely has
   amplitude-dependent speed/attenuation — a plausible reason a linear fit on small ordinary
   pulses might underpredict a rare large one. Tested directly: it didn't help. Milton was
   unchanged (1.65 → 1.66 ft) and Ian got meaningfully *worse* (+0.03 → −0.19 ft), because Ian had
   the **largest** raw Mayport surge of all 6 storms yet one of the smallest misses — the opposite
   of what amplitude-driven amplification would predict. **Conclusion: Milton's residual error is
   not a surge-wave-nonlinearity problem.** Don't re-try this without new evidence.
8. **Direct multi-step vs. recursive (chained 1-day-step) forecasting**: recursive loses on
   average (error compounds) — general RMSE 0.408 → 0.466 ft — though it wins at 3 of 6 storms
   including Milton (1.76 → 1.58 ft). An *oracle* best-of-both-methods selector only buys ~5%
   RMSE improvement, meaning the two methods make highly correlated errors, not complementary
   ones — there's no real free lunch here, and building a real (non-oracle) selector would hit
   the same small-sample wall as everything else. Not pursued further.
9. **Does a "perfect Monroe oracle" help Harney's own forecast?** Yes, dramatically (Milton Harney
   miss 1.53 → 0.52 ft) — but only using Monroe's *future* value. Today's (realistically knowable)
   Monroe level+trend did **nothing** (RMSE unchanged). Conclusion: the oracle result reflects
   Harney and Monroe sharing the same future storm forcing, not an exploitable backwater channel
   from Monroe into Harney. Not a usable lever as-is; would require improving Monroe's *own*
   forecast and feeding that forecast (not an oracle) into Harney's model — untried.
10. **"Fudge factor" from precursor rainfall/surge magnitude**: tested correlating |miss| against
    trailing rainfall totals and surge-feature magnitude across the 6 historical storms. Neither
    works (rainfall correlates the *wrong* direction; surge magnitude is weak and contradicted by
    Ian, same as item 7). No clean scalar "how wrong will I be" signal exists from magnitude
    alone.
11. **Storm forward speed / size / track distance as an uncertainty-widening signal** (tested
    against real NHC HURDAT2 track data, n=5 storms): forward speed correlates with |miss| (r=
    +0.59) — Milton (18.2 mph) and Nicole (15.0 mph) are the fastest *and* worst-predicted; Fay
    (4.2 mph), a famously slow soaker, is both the slowest and best-predicted. Storm **size**
    (NHC 34kt wind radius) and **track distance** from the basin at closest approach do **not**
    correlate (r = −0.17, −0.13) — a storm's rain-band *placement* drives the real misses, not its
    geometric size or how close its center track passes, and that isn't predictable from track
    data. This is now wired in as `--storm-speed` (widens the band only, never narrows it; n=5
    heuristic, don't over-trust the exact numbers far outside the 4–18 mph range it was fit on).
12. **Watershed control structures / dams / locks**: researched directly — SJRWMD's own
    documentation states they do **not** control water levels on the St. Johns River mainstem at
    all between Harney and the ocean. The only dams/locks they operate (Apopka-Beauclair, Moss
    Bluff, Burrell) are on the separate Ocklawaha River system, unrelated to this basin. Ruled out
    as a cause of Milton's residual error.
13. **Floodplain/wetland connectivity nonlinearity** (the idea that the watershed behaves
    differently above some water-level threshold, e.g. floodplain wetlands becoming hydraulically
    connected): plausible, **genuinely untested** — a 230-page Seminole County flood-resiliency
    report was pulled and scanned, but it's a local road/culvert stormwater model that treats Lake
    Harney's own stage as a simple external boundary condition, not an answer either way. This is
    an open hypothesis, not a ruled-out one. If you want to chase it, you'd need USGS/USACE
    hydraulic model documentation for the mainstem itself, not a local tributary study.

### What's still unresolved

Milton's residual error (~+1.65 ft Jesup crest, 9-day lead, after the current production surge
feature) looks dominated by its hyper-local rainfall concentration over Sanford/De Bary — a
genuine, NWS-corroborated compound-flooding phenomenon — and that specific kind of miss is not
obviously fixable by more surge-propagation sophistication (item 7 above ruled that out) or by a
simple magnitude-based correction (items 10–11). The honest summary: this project's architecture
is very good at sustained, basin-wide forcing (ordinary rain seasons, most named storms) and
structurally weak at rare, hyper-local, fast-moving events — which is also, not coincidentally,
exactly the category NWS's own hydrology papers describe as their hardest remaining compound-flood
problem too.

**Not yet started, explicitly flagged by the user as a promising next direction**: using the
intermediate river-chain gauges (Jacksonville, Buffalo Bluff, Astor, DeLand — see item 6) not just
as a relay for *surge* propagation, but as a much larger general validation dataset for *any*
water-level pulse propagating upriver (ordinary tidal/wind fluctuations as well as storms), with
the idea that a propagation model learned from that abundant data could in turn inform
improvements to the Harney/Monroe-level model. Item 6 above is the surge-specific version of this
that's already done; a fuller treatment (e.g. explicitly modeling attenuation/lag as a function of
gauge-to-gauge distance, or testing whether *rainfall* pulses show a similar chain-propagation
signature) has not been attempted.

## Reading the HEFS chart's own runtime caption (exact template matching) — SUPERSEDED

**This section describes the original design, since replaced by real OCR — see "Reading the HEFS
chart's own runtime caption, take two: real OCR" below for why and what changed.** Kept for the
historical record of why template-matching was picked in the first place.

The correction charts (`build_correction_charts.py`'s Harney/Monroe "previous vs. actual vs. new
forecast" PNG overlays) were visibly misaligned — the real-data green line didn't sit exactly on
NOAA's own black "observed" line, by varying amounts per gauge/cycle. Root cause, confirmed
directly: `render_png_overlay`'s x-axis calibration anchored on the deterministic forecast's
`issuedTime`, but the HEFS chart is generated by a *separate* process (SERFC's ensemble run) at its
own time, which this project had already found (see the alert-script notes above) can differ from
`issuedTime` by anywhere from ~9 hours to 4 days. The pixel math was never wrong — the calendar
date it was anchored to was.

Before building anything, inspected a real downloaded chart directly (not guessed) and found NOAA
prints the exact answer already: a "Model runtime: HH:MM AM/PM TZS Mon DD YYYY" caption, fixed
position, bottom-right corner. Considered two ways to read it: cross-correlating the chart's own
drawn observed-line shape against real USGS history to infer the best-fitting anchor time
(approximate, can be thrown off by flat/featureless real data), vs. template-matching OCR on the
caption text itself (exact, no inference). Checked which was actually true before picking: cropped
and compared the caption's token bitmaps across 4 real charts (2 gauges × 2 days) and found every
repeated token (e.g. "AM", "EST", "Nov", "07:00") renders **pixel-identical** across all of them —
same server-side renderer, no antialiasing drift — so exact template matching is fully reliable,
not an approximation. Picked that over cross-correlation.

`hefs_parse.read_model_runtime(pixels)` segments the caption into 8 space-separated tokens (a
column-gap scan with threshold 4 — picked empirically: this font's widest *intra*-word kerning gap
measured 3px, real inter-word spaces measured 5-7px) and looks each token's trimmed bitmap up in
`hefs_runtime_templates.json`, a small committed reference file (NOT gitignored — this is
permanent reference data, not transient run state). Returns an aware UTC datetime, or raises
`ParseError` — an **expected**, not exceptional, outcome — when a token isn't in the library yet
(a day-of-month, month, or time not yet seen; PM/EDT haven't been observed at all) or the caption's
basic shape doesn't match (`Model`/`runtime:` prefix check). Callers (`fetch_hefs_points`,
`render_png_overlay`) catch this and fall back to the assumed `issuedTime`, exactly as every other
calibration step here already does on failure — this is a strict improvement with no regression
path, never worse than before, just sometimes not able to improve on it yet.

**Deliberately does not self-expand the template library at runtime.** An unrecognized glyph has
no way to safely infer its own correct label — a wrong guess would be worse than the old silent
anchor, since it could confidently mislabel that exact token forever after. The library only grows
from hand-verified real samples (bootstrap: downloaded live GENF1/SNFF1 charts plus the two then-
archived `hefs_archive/*.png` files, read the caption text with my own eyes, and recorded those
9 tokens — `Model`, `runtime:`, `07:00`, `AM`, `EST`, `Nov`, `23`, `24`, `2026`). This fully covers
real usage *today*; a new day-of-month, a new month, or ever seeing `PM`/`EDT` will need a quick
manual addition later (crop the caption, confirm by eye, add the token) — same low-cost, calibrated
process this project already uses for everything else here (nothing here trusts an assumption it
hasn't independently checked). Verified the fix directly: re-ran `render_png_overlay` against the
real archived Harney/Monroe charts and the green actual-data line now lands essentially exactly on
NOAA's own black observed line on both, where Monroe previously showed a visibly offset ~33-hour
gap.

**Also found and fixed, while investigating**: a long dormancy between storms (one storm's
forecasts fully expire, scheduled task goes dormant, a new storm arrives months later — see
`email_social_card.py`'s active/dormant polling) left the correction-chart subsystem with a
months-old saved "previous" cycle to compare against. Empirically timed USGS's IV service
(`fetch_actual_series`) across period lengths: 7d/30d/90d completed in 6.8s/10.0s/13.5s, but a
180d request did not complete *or* raise within its own 25s `urlopen` timeout — still running past
5 minutes before being killed (the `timeout` kwarg only bounds gaps between individual socket
reads, not total transfer time, so a slow trickling response evades it entirely). Worse: if that
stall/failure happened partway through the comparison, `save_history()`/`save_p2_history()` never
ran, so the same ancient reference would be retried forever — the gap only growing larger on every
subsequent attempt, never recovering on its own. Fixed with `build_correction_charts.MAX_GAP` (14
days): a saved "previous" cycle older than that is treated exactly like "no history yet" — reseed
the baseline immediately, skip that one chart this cycle — instead of attempting the slow/huge
comparison. SJRWMD's Jesup telemetry (Personal 2.0's own actual-data source) doesn't have the slow-
request problem (its Zarr backend chunks ~2.85 years each), but the same cap still applies there,
since a multi-month "previous vs. actual" chart would be pointless either way.

## Reading the HEFS chart's own runtime caption, take two: real OCR

**The bitmap-template scheme above failed exactly the way its own docstring warned it eventually
would, and a user caught the visible result.** Nov 25, 2026 was the first time this project's
templates were ever asked to read day-of-month "25" (the bootstrap only ever recorded "23"/"24" —
see the superseded section above) — `read_model_runtime` raised its documented, expected
`ParseError`, and `render_png_overlay` silently fell back to the assumed `issuedTime` exactly as
designed... except that fallback IS the ~9-hour-to-4-day misalignment this whole mechanism exists
to prevent, so Harney's correction chart came out visibly wrong. The user reported "both your
Harney and Monroe comparison to reality graphics are completely misaligned" — Harney's cause was
this anchor fallback; Monroe's was a **second, independent bug** found while diagnosing: `pts_px`
in `render_png_overlay` was clipped to the whole image's bounds (`0 <= x <= w-1`, `0 <= y <= h-1`)
instead of the chart's own plot box (`x0 <= x <= x1` from `_calibrate_x`, `y0 <= y <= y1` from
`hefs_parse._find_plot_y_bounds`) — so any actual-data point dated before the chart's own displayed
"Observed" window (always true for the first several points, since `fetch_actual_series` is
deliberately called `OVERLAY_LOOKBACK` days before the stored issuance, to avoid a visible gap at
the join) got drawn into the left margin, outside the axes, overlapping the y-axis tick labels.
Fixed the clipping bug directly (now bounds to the real plot box on both axes).

For the anchor bug, the user's direction was explicit: stop patching the template library one
token at a time and use **real OCR** instead. Tesseract (`winget install tesseract-ocr.tesseract`)
+ `pytesseract` now does the actual reading: crop just the caption's own small region, upscale 4x
(small source text is exactly where Tesseract is least reliable), run `image_to_string`, regex-parse
the result. No template library, no "unrecognized token" failure mode at all — it reads whatever
the caption actually says, the same way a person would.

**One hard constraint shaped the implementation**: `hefs_parse.py` is one of the handful of files
copied onto a-Shell/iOS for the live `flood_alert.py` alert Shortcut (see that file's setup notes),
and that deployment has zero pip packages and never will. `pytesseract` is therefore a **lazy,
optional import** (`_load_pytesseract()`) — unavailable there, `read_model_runtime` raises
`ParseError` immediately, caught by the exact same fallback-to-`issued_time` path every caller
already had. a-Shell's behavior is completely unchanged from before this file existed; only
desktop runs (where Tesseract is actually installed) get the real anchor, every time, with no
"token not seen yet" gap ever again. `hefs_runtime_templates.json` and the bitmap-matching helpers
(`_bitmap_key`/`_trim_bitmap`/`_segment_text_row`) are deleted — nothing else referenced them.

Verified directly: re-ran `render_png_overlay` against the real archived Nov 25/26 2026 Harney and
Monroe charts. Harney's runtime now OCRs correctly as `2026-11-25 12:00 UTC` (07:00 AM EST — the
exact caption that broke the old template scheme), Monroe's as `2026-11-24 12:00 UTC`, and both
charts' green actual-data lines now stay fully inside the plot box with no margin bleed.

**Still not enough — a third, bigger bug, caught when the user reported "the graphs are still
wrong" after both fixes above.** `render_png_overlay` was never drawing the brand-new forecast at
all. Its signature only ever took `actual_native_series` — there was no parameter for a new
forecast, and once an archived previous-cycle PNG exists (true for every cycle after the first),
`main()` always takes the overlay branch, so the hand-drawn `build_chart()` fallback (which DOES
draw all three series correctly) never runs in practice. Confirmed directly: searched the current
`harney_correction.png`/`monroe_correction.png` pixel-by-pixel for `NWS_LINE` blue (42,120,214, the
color `build_chart()` draws the new forecast in) — zero matches in either file. The chart had
silently been showing only NOAA's own baked-in previous forecast plus the actual-data line, missing
the entire "how the new cycle corrected for it" comparison the chart exists for, for as long as the
overlay path has existed.

Fixed by giving `render_png_overlay` two new optional parameters, `new_native_series` and
`new_issued_iso`: converts the already-computed `harney_new_points`/`monroe_new_points` (NAVD88,
same values `build_chart()` already had) back to each gauge's native datum (`+ navd88_offset` — the
overlay's y-axis is native, calibrated off the chart's own flood-category lines, not NAVD88) via a
new `_to_native_series()` helper, plots it in `NWS_LINE` blue with the same clip-to-plot-box
discipline as the actual-data line, and extends the bottom-left caption box to a second line
("New forecast (issued ...)") when it's present. Verified directly against live data: both charts
now show all three series — NOAA's own previous forecast (background), the real actual-data green
line, and the new blue forecast line, visibly diverging from the old one on Monroe exactly where
the new cycle revised its outlook upward.

**Still wrong, a user caught it again: "you just overlaid your prediction on the graph and still
didn't get the alignment right."** This time it wasn't pixel math at all. Measured the archived
Harney chart's own y-axis independently of its flood-category calibration — every one of its 17
background gridlines lands on an exact 0.5ft round number (16.01, 15.50, 15.01, ... 6.51 ft, all
within 0.02 ft) — which rules out a calibration bug categorically; the axis is exactly right. So
the green actual-data line (and the new blue forecast line) really were being placed at their true,
correct values — the chart's own BACKGROUND was wrong. Confirmed three ways: (1) raw USGS 00065
for Harney held flat at 13.1–13.2 ft for the full two days before and after the archived chart's
model runtime — no sudden jump to explain away as a real forecast miss; (2) NWS's own LIVE
deterministic forecast feed (`api.water.noaa.gov/.../GENF1/stageflow/forecast`) agreed, reporting
13.2 ft at the same moment; (3) only the archived HEFS PNG's own background disagreed, showing
~11.6–11.9 ft — a stale ensemble run, generated on its own slower cadence separate from the
deterministic model, that simply hadn't caught up to this record-challenging event (Jesup's own
level, 8.78 ft and still rising as of this writing, has already passed Ian's 8.74 ft `STORM_PEAKS`
entry). This project already had a mechanism built for exactly this — `hefs_parse.
check_matches_reality`, which compares a parsed HEFS series against a live reading and raises
ParseError on a mismatch — but it was only ever wired into the numeric extraction path
(`fetch_hefs_points`, used for the published fan chart's uncertainty band), never into
`render_png_overlay`, which blindly trusted the archived PNG's background no matter how stale.

Fixed by splitting `fetch_hefs_points` into a new `hefs_points_from_pixels(w, h, px,
flood_categories, issued_time)` (the pixel-decoding half) plus a thin fetch-and-call wrapper, so
`render_png_overlay` — which already has the archived PNG decoded in hand, no live fetch wanted —
can run the identical `check_matches_reality` sanity check against a fresh live reading before
trusting the background at all. On a mismatch it now returns `False` instead of drawing anything,
sending the caller to the hand-drawn `build_chart()` reconstruction — fresh data throughout, never
a stale image — exactly the existing fallback contract every other calibration failure here already
uses. Verified live: Harney's overlay now correctly refuses the stale archived chart and falls
back; Monroe's (whose archived chart DID still match reality) continues using the overlay exactly
as before. Self-healing with no added state — the check reruns fresh every cycle, so the overlay
resumes automatically once HEFS catches back up to reality.

**Both the new-forecast-line addition and the reality-check fallback above were REVERTED by
explicit user direction**: "you are overlaying your prediction on top of the real prediction. That
is not what I want at all. I want the real data and only the real data overlaid properly on the
real png file." `render_png_overlay` is back to its minimal form: decode the archived PNG, anchor
via OCR (falling back to the assumed issuance only if OCR fails), clip the REAL actual-data line to
the plot box, draw it, save — nothing else drawn, and no swapping to a different hand-drawn chart
style under any circumstance. If it can't place the real data correctly, it draws nothing and
returns `False` (caller's existing fallback), full stop. The Harney/reality finding above is still
true and still worth knowing (NOAA's own archived HEFS background can genuinely lag a fast-moving
event by ~1.3 ft) but is no longer acted on inside this function - if Harney's green actual line
visibly diverges from the chart's own purple/blue background band, that's real data revealing a
real forecast gap, not a bug to paper over. `hefs_points_from_pixels` (the `fetch_hefs_points`
refactor) stayed, since it's a harmless internal split still used by `fetch_hefs_points` itself;
only its NEW call site inside `render_png_overlay` was removed. One more thing caught while
reverting: the brief non-blocking version of the reality check added its own live
`p.latest_instantaneous` network call inside `render_png_overlay` - a transient connection error
there (`WinError 10054`, seen live) propagated as an uncaught non-`ParseError` exception, which
still triggered the undesired fallback via the caller's broader `except Exception`. Worth
remembering if anything like this is ever revisited: an "informational only" check that performs
its own I/O is not actually side-effect-free.

**Root cause of the Harney gap finally nailed down: it's NOAA's own published chart, not this
project's code, full stop.** After the revert above, the user asked directly whether the ~1.5 ft
gap was a NAVD88-vs-native datum bug, since it was a suspiciously round-ish number and Monroe (same
code path) wasn't showing it. Investigated properly instead of re-asserting the earlier "stale
HEFS" theory: live-fetched both gauges' HEFS charts fresh and compared model-runtime age against
how well each matched a live reading — Monroe's chart was actually OLDER (1 day 15h vs Harney's
15h) yet matched reality almost exactly (+0.02 ft), which directly falsifies "staler = more wrong."
Pulled Harney's raw USGS history across the model-runtime window instead: the gauge was already at
13.15 ft at the exact moment the Nov 25 run initialized and stayed flat (13.1-13.2 ft) the whole
time since — it never rose into the gap, ruling out "hasn't caught up yet" too. The real smoking
gun: downloaded the LIVE Harney HEFS PNG straight from `water.noaa.gov` (zero overlay, zero
modification from this project) and measured its own pixels at the observed/forecast boundary —
NOAA's own BLACK observed line reads 13.14-13.17 ft right up to the model runtime, and NOAA's own
PURPLE forecast median starts at 11.70-11.72 ft at that exact same instant. NOAA's own chart doesn't
connect to itself. The user confirmed this matched what they'd seen independently: a 2:30pm email
using Harney's *previous* model cycle (Nov 24 run, visible in its own runtime caption) looked
"perfect" — no gap — because that run's own forecast initialization wasn't broken. Sometime between
then and now, NOAA cycled to a new run (Nov 25) whose forecast initialization doesn't match its own
observed trace, for Harney specifically; Monroe's current run has no such defect. Nothing in this
project changed between those two emails - this is an upstream NOAA data defect, visible in their
own raw PNG before any of this project's pixel math ever touches it, and well outside anything this
project can or should correct (per the user's own standing instruction: show the real data, exactly
as it really is).

**OCR re-verified clean as of this writing**: re-ran `hefs_parse.read_model_runtime` directly
against both gauges' current archived PNGs - Harney's caption parses to `2026-11-25 12:00:00 UTC`,
Monroe's to `2026-11-24 12:00:00 UTC`, neither needing the assumed-issuance fallback. The real
actual-data line on both committed charts is anchored off the real OCR'd runtime, not an assumption
- confirmed directly, not inferred.

## iOS Shortcuts alert scripts + real NWS error bars

`flood_alert.py` (multi-file, imports the rest of this project) and
`flood_alert_standalone.py` (single file, zero imports, pure stdlib — the one to actually copy
onto a phone) check the live NWS and Personal 2.0 forecasts against this user's own property
elevations and print ONE plain-text line for an iOS Shortcut to use as a notification: whichever
threshold tier (shed/garage/house) is currently most severe, with both models' percentages shown
if both show meaningful risk. `HOUSE_FT` is defined as `GARAGE_FT + 12.5/12`, not a separate
hardcoded number. Keep the two files' alert logic in sync — they should always produce the same
line for the same live data; `flood_alert_standalone.py` is a verbatim-copied snapshot of the
other scripts' logic as of when it was last regenerated, so it drifts silently if you fix
something in `predict_jesup_crest.py`/`predict_jesup_personal2.py` and forget to re-port it.

**Retired 2026-11-29**: both files above are archived under `archive/` and no longer run or
maintained — the user only uses `flood_alert_standalone_long.py` day-to-day now, so there's no
second/third file left to keep in sync with. The rest of this section's history is left as-is
below since it documents real findings (the HEFS uncertainty work, the concurrency fixes) that
also apply to `flood_alert_standalone_long.py`'s own copy of the same logic.

**Real NWS forecast uncertainty, not borrowed from Personal 2.0's own error curve.** Both alert
scripts used to size the NWS forecast's probability-of-exceedance using Personal 2.0's own
per-horizon RMSE curve as a stand-in sigma — a reasonable placeholder, but not actually NWS's own
uncertainty. `hefs_parse.py` fixes this by reading the real thing straight off NOAA's HEFS
probabilistic chart image (the only place it exists — see the data-sources table above):

- **Y-axis calibration**: the gauge's own major/moderate/minor/action flood-category stage
  values (fetched live from the NWPS gauges API, not hardcoded) are drawn as uniquely-colored
  horizontal reference lines on the chart; a least-squares fit across whichever of those 2-4
  lines are found calibrates pixel-row → stage value, with a sanity check that every line sits
  within 0.5 ft of the fitted line (catches a bad read rather than silently trusting it).
- **X-axis calibration**: the chart's "Observed" (cyan) / "Days 1-3" (white) / "Days 4-10" (gray)
  background-shading transitions mark fixed day offsets from the chart's own true runtime —
  preferably read directly off the chart's own printed "Model runtime: ..." caption
  (`hefs_parse.read_model_runtime`, real OCR via pytesseract/Tesseract — see "Reading the HEFS
  chart's own runtime caption, take two: real OCR" below), falling back to the forecast's
  deterministic `issuedTime` only when OCR itself isn't available on this machine (a-Shell/iOS) or
  fails outright.
- **Band/median extraction**: scans each column between the calibrated axes for the chart's
  percentile-fill colors (tan/green/blue-purple — anything with real chroma that isn't a
  reference line) and the median-line's specific color; outermost colored pixel = p95/p05,
  median-colored pixels averaged = the median. A dynamically-detected "reference line color"
  exclusion list (any solid color spanning >50% of the plot width in a row) stops a reference
  line NOT in the known flood categories — found the hard way: NOAA draws an unlabeled yellow
  "Action stage" line that isn't in the usual major/moderate/minor set — from masquerading as a
  percentile edge.
- **Found genuinely asymmetric, physically sensible bands**: during a receding limb, the lower
  tail (p05) sits very close to the median (confident recession) while the upper tail (p95) is
  much wider (uncertain "what if more rain falls") — not a symmetric fan. The alert scripts use
  the upper tail specifically (`(p95-median)/1.645` as sigma) since flood-risk questions are
  upper-tail questions.
- **The HEFS ensemble median and NWS's single-valued deterministic forecast are NOT the same
  number** — cross-validated against the live deterministic API and found a smooth, monotonically
  growing divergence (near 0 at issue time, growing to several tenths of a foot by day 5). This
  looks like genuine model-to-model divergence (ensemble statistical post-processing vs. a single
  deterministic hydrologic run), not a parsing bug — the pixel calibration is independently
  triple-validated against known flood-category values. The alert scripts still use the
  deterministic forecast as the *central* estimate (consistent with the rest of this project) and
  only take the HEFS chart's *uncertainty* (its band width), so this divergence doesn't itself
  corrupt the reported percentages — but it's worth knowing about if you ever want the chart's own
  median as the central value instead.
- **Combined in quadrature** with the Harney/Monroe→Jesup translation-step error to get the final
  sigma fed into `prob_exceeds()` — **not** the flat `NORMAL_RMSE` (0.155 ft) constant; see the
  dedicated "wrong floor" finding below (`translation_rmse(days_ahead)` / `translation_rmse_by_lag.json`),
  which replaced it everywhere this combination happens.
- **Fallback, not silent failure**: every assumption above raises `HefsParseError`/`ParseError` if
  it doesn't hold (wrong image dimensions, can't find ≥2 reference lines, can't find the
  background transitions, too few columns with band data, etc.). Both alert scripts catch it and
  fall back to the old RMSE-curve-based sigma — and print a `(note: NWS error bars fell back to
  model-based estimate - ...)` line so the fallback is visible, not silent, exactly as the user
  asked. If NOAA ever changes the HEFS chart's layout or colors, this is what will tell you.
- **Performance — parallelized to fit iOS Shortcuts' timeout.** A live run used to take ~100-116s
  serially (profiled: ~20s for the three `latest_*` reads, ~13s for both HEFS charts, ~80s for
  `personal2_forecast()`'s own ~17 fetches) — too slow for a phone-triggered Shortcut, which times
  out well before that. Nearly everything in both alert scripts is independent HTTP I/O against
  different hosts (USGS, NOAA CO-OPS, IEM ASOS, api.weather.gov, SJRWMD, NOAA's HEFS chart CDN),
  so it's safe to run concurrently with `concurrent.futures.ThreadPoolExecutor` (threads, not
  processes — this is I/O wait, not CPU work, so the GIL doesn't cost anything). Fixed in two
  places:
  - `personal2_forecast()`'s ~10 internal live fetches (harney/monroe/wekiva USGS iv, surge,
    4 ASOS rain stations, basin/local QPF forecast) now run in one thread pool instead of serially
    — same fix applied inside `fetch_basin_forecast_6h()`'s own 3 sub-fetches.
  - `main()`'s top-level fetches are split into two phases: Phase 1 (the three `latest_*` reads,
    both `nws_forecast()` calls, both `hefs_fetch_flood_categories()` calls — none depend on each
    other) all run concurrently; Phase 2 (`personal2_forecast()` itself and both gauges'
    `hefs_fetch_points()` chart parses — these don't depend on each other, only on Phase 1's
    results) also run concurrently, nested inside the outer pool.
  - **Also found and fixed a real waste**: `fetch_usgs_iv_6h()` defaulted to pulling 20 days of
    USGS instantaneous data when only `TREND_LOOKBACK_STEPS` (4 steps = 1 day) of history is ever
    read back. USGS's `iv` JSON endpoint's latency scales with the days requested (empirically
    ~13-15s for a 4-day window vs ~5-7s for 1-3 days, on this project's connection — highly
    variable, this is an external service, not something to tune further) — the live calls inside
    `personal2_forecast()` now request `days=3`, matching the precedent already set by
    `build_fan_chart_data.py`'s own `fetch_usgs_iv_6h(..., days=3)` call.
  - **A `_retry()` wrapper** (3 attempts, linear backoff) wraps every concurrently-launched fetch,
    since concurrent requests to the same host are more prone to a transient connection
    reset/timeout than the old fully-serial version was — caught one mid-development
    (`ConnectionResetError` from USGS under concurrent load).
  - **Net result**: ~100-116s down to roughly 35-55s end to end, depending on live USGS/NOAA
    response variance on the day — a real, large improvement, but still bounded by external
    service latency (especially USGS's `iv` endpoint and `personal2_forecast()`'s slowest single
    fetch) that this project can't engineer away further. If a specific iOS Shortcuts/a-Shell
    timeout figure is known, that's the number to measure this runtime against — this note
    doesn't claim to have hit any particular hard limit, just to have cut the baseline
    substantially.
  - `flood_alert_standalone.py`'s inlined copies of all of the above were updated identically —
    check both files if touching this logic again.

## File inventory

**Production:**
- `predict_jesup_crest.py` — the deliverable. Self-contained, no non-stdlib deps except `pypdf`
  (only needed for the PDF-research helper, not for normal runs).
- `data_store.py` — the centralized cache/fetch layer everything else in this repo (except
  `flood_alert_standalone_long.py`, see below) now routes through. See the dedicated "Nov 2026
  update: centralized data store" section near the end of this file before touching any caching
  logic, adding a new live fetch anywhere, or wondering why a script's data looks "stale."
- `bake_coefficients.py` — regenerates the five baked coefficient dicts from local history files.
  Run this, not a live refetch, to recalibrate.
- `per_horizon_rmse.py` / `per_horizon_rmse.json` — the empirical lead-time-dependent error curve
  used for fan-chart uncertainty bands. Regenerate if the staged model's features change.
- `build_trend_charts.py` — the scheduled email's 7-day height charts + smoothed rate-of-change
  charts (3 lakes + 1 combined). `build_jeffrey_predictor.py` — the "Jeffrey Blair Abbott Predictor"
  historical-analog chart (Jesup only, flood-gated). `live_series_cache.py` — the shared live-fetch
  cache both of the above use. See the dedicated "Nov 2026 update: rate-of-change charts..." section
  above for the full design/debugging story before touching any of these three.

**Core historical datasets** (what `bake_coefficients.py` and most test scripts read):
- `jesup_harney_merged.csv` — daily Jesup level + Harney gage height/discharge, 1996–2026.
- `monroe_dv.rdb`, `wekiva_dv.rdb` — USGS daily-value RDB for Monroe (02234500) and Wekiva
  (02235000).
- `mlb_daily_correct.csv`, `vrb_daily.csv`, `xmr_daily.csv`, `sfb_daily.csv` — deduplicated daily
  ASOS rainfall (Melbourne, Vero Beach, Cape Canaveral, Sanford) via IEM `daily.py`.
- `wekiva_basin_mrms.json` — Wekiva-basin daily MRMS radar rainfall, 2001–2026.
- `mayport_surge_full.json` — Mayport daily mean surge (observed − predicted tide), 1996–2026.
- `mayport_wind_vector.json` — Mayport daily onshore-projected wind (mean/gust), 2000–2026.
  (`mayport_wind_daily.json` is the superseded non-directional version — kept for reference only.)
- `jax_dv.rdb`, `buffalo_bluff_dv.rdb`, `astor_dv.rdb`, `deland_dv.rdb` — the up-river gauge chain
  used for the surge-propagation lag/attenuation analysis (item 6 above).
- `hurdat2.txt` — full NHC Atlantic hurricane best-track database (used for the storm speed/size
  analysis, item 11).

**Personal 2.0 (6-hourly) files** — see its own section above for the full story:
- `predict_jesup_personal2.py` — the production tool. `bake_personal2_coefficients.py` /
  `baked_personal2_coefficients.py` — its baked 56-step coefficients, analogous to
  `bake_coefficients.py`. `backtest_personal2.py` — fitting + leave-one-event-out backtest
  (importable without side effects; guarded under `__main__`). `per_horizon_rmse_personal2.py` /
  `.json` — its empirical error curve. `fetch_usgs_6h.py` / `fetch_asos_6h.py` / `fetch_surge_6h.py`
  — the three historical 6-hourly data pullers (river gauges, rainfall, surge respectively).
  `harney_6h.json` / `monroe_6h.json` / `wekiva_6h.json` / `mlb_6h.json` / `vrb_6h.json` /
  `xmr_6h.json` / `sfb_6h.json` / `mayport_surge_6h.json` — the resulting 6-hourly datasets
  (2008–2026 for the river gauges, 1996–2026 for surge/rain). `diagnose_ian_p2.py` /
  `diagnose_storm_p2.py` — ad hoc term-contribution decomposition scripts used to root-cause the
  Ian and Nicole findings above; reusable for diagnosing any future storm this model misses.

**Published artifacts** (source HTML + the live claude.ai links — update in place by republishing
the same local file with `url=` set to these links, don't create new ones):
- "How High, How Likely" — percentile fan chart, kept live/current. Shows NWS and Personal 2.0
  only (Personal 1.0 was removed from the chart by user request once Personal 2.0 proved a
  reasonable substitute - Personal 1.0 still exists and runs fine via `predict_jesup_crest.py
  --rainfall-forecast`, it's just not featured here) as separate cards plus a drag-to-compare
  view where Personal 2.0 completes the picture past NWS's own ~5-day horizon —
  https://claude.ai/code/artifact/531b2611-7e32-4b77-b29c-e9dea56b0c8b
  (source: `fan_chart_artifact.html`, data built by `build_fan_chart_data.py`). X-axis ticks show
  date+weekday under the "Nd" label, and dashed historical-storm-peak reference lines (Fay/Irma/
  Ian/Nicole/Milton) are drawn whenever a peak falls within whatever range the chart currently
  plots (`DATA.storm_peaks`, computed in `build_fan_chart_data.py`) — not forced into view.
  **NWS's band now uses real HEFS uncertainty** (via `hefs_parse.py`, same mechanism and same
  upper/lower-asymmetric-sigma-in-quadrature-with-translation-error approach as the alert scripts
  — see the dedicated HEFS section above) instead of borrowing Personal 2.0's RMSE curve, with the
  same fallback-and-say-so behavior if the chart doesn't parse. Each NWS point's JSON row carries
  `nws_sigma_source` (`'hefs'` or `'model'`); the top-level JSON carries `nws_hefs_points_used`,
  `nws_hefs_points_total`, and `nws_hefs_fallback_note` so a full fallback is visible in the data
  even though the chart's UI doesn't yet surface it visually — worth adding a small indicator if
  this ever needs to be user-visible, rather than just inferred from the data.
- **Social share card** — a separate, small shareable graphic (user's explicit request: "only
  the NWS block", sized/styled for social media, not the full multi-chart page). **Not published as
  its own claude.ai artifact** — it's a plain PNG file (`social_graphic.png`). It IS now embedded
  directly in the "How High, How Likely" dashboard's own content (a "Share this forecast" section,
  `<img src="social_graphic.png">`), published as a multi-file artifact (`files={"social_graphic.png":
  "social_graphic.png"}` on the `Artifact` publish call) so the embed actually resolves on the live
  page, not just when viewing the HTML locally from the same directory. (An earlier HTML/SVG version of this
  card, `social_graphic.html` + `inject_social_data.py`, *was* published at
  `https://claude.ai/code/artifact/17255a23-23f2-496f-8cce-f72ead2e0298` and linked from the
  dashboard — both the publish and the link were removed once the card moved to a rasterized PNG,
  per explicit user request: sharing a full HTML page on social media is impractical. That old URL
  still technically resolves but is stale and no longer maintained; the two source files are kept
  on disk only as legacy reference, not part of the active pipeline.)
  Current pipeline: `build_social_graphic_data.py` derives `social_graphic_data.json` from the
  already-written `fan_chart_data.json` (no separate live fetch — reuses whatever the main chart
  build most recently pulled), then `build_social_graphic_image.py` renders it straight to a PNG
  via Pillow (no browser/headless-render dependency) — see `SOCIAL_CARD_SPEC.md` for the full
  data/calculation spec (written for another coder/AI agent to reproduce this chart's *data* in
  their own dashboard; deliberately **not** a layout/design spec — per explicit user instruction,
  the recipient picks their own visual treatment, so the spec covers fetches, the translation
  formula, uncertainty derivation, and exact required copy/facts only, nothing about colors/fonts/
  positioning). `build_everything.py` (see tl;dr above) runs the whole chain in one command.
  NWS median + 5-95%/25-75% percentile band only (no Personal 2.0, no compare slider).
  **This went through three real rounds of user feedback after first publish (back when it was
  still HTML/SVG) - read all three before touching it again, the lessons compound:**
  1. **Y-domain expansion, twice**. First version: a flat 1 ft allowance (either side, independently,
     to pull in a historical storm-peak reference line sitting just outside the natural range) -
     this flattened the real forecast trend whenever the forecast's own day-to-day variation was
     small (normal for this slow lake, not an edge case): only ~27% of the chart height was real
     data. Retuned to `min(1.0, 0.6 * natural_span)` - proportional to the data's own range, not a
     flat number - landing on ~55% occupancy while still showing the single most relevant peak
     (`tune_expansion_cap.py` has the comparison table). Then the user asked for a further
     refinement: a peak pulled into range should sit at the *exact* plot edge, no added margin
     beyond it ("no extra space needed for them") - removed the extra 0.15 ft the first version
     added past the peak value. The chart's pixel-space margins (not the data domain) keep the
     dashed reference line and its label tag off the plot border; the label tag flips to sit
     *inside* the plot (below the line if the peak anchors the top edge, above it if the bottom)
     so it's never clipped now that there's no data-space headroom left to draw it in.
  2. **A full visual redesign** - the user's words: "this chart design screams default AI design."
     Researched the actual genre (NWS/agency flood-bulletin and local-news weather-graphic
     conventions) rather than guessing from memory. Replaced: a soft rounded "SaaS card" floating
     on a neutral page (border-radius, hairline border, drop shadow) with a flat, full-bleed,
     hard-edged bulletin layout (solid-color header/footer bands, no rounded corners); a serif
     display face paired with a monospace "eyebrow" label (a very common AI-generated pairing) with
     a single grotesk family doing both jobs - **Barlow Condensed** (bold, condensed, caps) for
     headlines/numbers and **Barlow** for body text, loaded from Google Fonts (the one external
     host the artifact CSP allows); a pill-shaped colored "badge" UI element (another SaaS-y tell)
     with plain-text disclosure in the footer instead.
  3. **Information hierarchy fix**, same round: the user correctly identified that the NAVD88
     disclosure (a badge in the header) was competing with the actual forecast number for
     attention, backwards from what matters. The projected peak level is now the single largest,
     boldest element on the page (a dedicated hero section, ~5.4rem numeral) and NAVD88 is now a
     plain sentence inside the footer footnote - present and clear, but not louder than the number
     that actually answers "how high."
  - **Naming precision, same round**: the user had been calling the data source "NWS" and asked to
    be corrected if that was imprecise. It isn't wrong - NWS (National Weather Service) is the
    correct parent agency - but the specific system issuing this forecast is NOAA's **National
    Water Prediction Service (NWPS)**, via the **Southeast River Forecast Center (SERFC)** (visible
    directly in the gauge metadata: `gauges/{lid}` returns `"rfc": {"abbreviation": "SERFC", "name":
    "Southeast River Forecast Center"}`). The card's footnote now names NWPS/SERFC explicitly;
    short on-card labels still say "NWS" where space is tight, since that's accurate, just less
    specific - not incorrect.
  - **Colorblind-safe palette, actually computed, not eyeballed**: this environment has no Node.js
    runtime, so `dataviz` skill's `validate_palette.js` can't run directly - **`validate_palette.py`
    is a verbatim line-by-line port** (OKLab conversion, Machado-Oliveira-Fernandes CVD simulation
    matrices, the same thresholds), cross-checked against the skill's own documented reference
    numbers before trusting it (fed it the reference 8-color palette and confirmed it reproduces
    the documented "9.1 worst adjacent CVD ΔE light / 19.6 worst normal-vision ΔE light" exactly).
    The redesign's new navy/white header-band colors were re-validated the same way (all four
    text/surface contrast pairs checked, 8.87-13.75:1 - comfortably clear of the 4.5:1 text floor).
    If this card's palette is ever revised again, rerun `validate_palette.py` against the new
    hexes before shipping - don't eyeball it, the whole point of pulling in this validator was to
    not have to.
  - **Two implementation bugs caught on first real use** (fixed before the redesign, still true of
    the current version): percentile bands must be styled via CSS classes (`.band-outer`/
    `.band-inner`), not a raw SVG `fill="var(--x)"` presentation attribute set via `setAttribute` -
    unreliable in this rendering context; and the chart's container needs a *guaranteed* fixed
    height (not `flex:1` inside a fixed-aspect-ratio, `overflow:hidden` parent), or header content
    can squeeze it to zero and hide the graph entirely.
  - **Chart text was an "eye test"**: the `<svg viewBox="0 0 1000 520">` renders at roughly half
    scale on screen (card is ~530px wide, not 1000) - the original axis/tag font-sizes (12-15px in
    SVG units) were chosen as if 1 SVG unit = 1 screen pixel, rendering at only ~6-8px actual.
    Bumped to 20-26px in SVG units (~11-14px actual) and widened the chart's own margins
    (`M.left`/`M.bottom`) and the storm-peak tag's box to match, so nothing clips. Lesson: when
    sizing SVG text in a `viewBox`'d chart, work out the actual on-screen scale factor
    (`rendered_width / viewBox_width`) first - don't pick a font-size number that would look right
    only if the SVG rendered at 1:1.
  - **Round 4: HTML/SVG → PNG, plus a batch of content/copy fixes.** User's explicit call: sharing
    a full HTML page on social media is impractical, so `build_social_graphic_image.py` replaced
    `social_graphic.html`/`inject_social_data.py` entirely - pure Pillow, no browser/headless-render
    dependency, same validated palette (hexes unchanged, no re-validation needed). Fonts (Barlow
    Condensed + Barlow, same pair as the HTML version) are fetched once as real TTF files by
    `fetch_fonts.py` and cached in `fonts/` - Google Fonts' CSS2 API serves WOFF2 to modern browser
    user-agents and (worse) EOT to old-IE user-agents, neither usable by PIL/FreeType; an
    old-Android user-agent string gets served genuine TTF instead (confirmed via magic bytes).
    Same round:
    - **Feet+inches throughout** (`ft_in()`/`delta_in()` helpers), replacing decimal feet on every
      headline number - hero stat, current level, rise-remaining, on-chart peak label, storm-peak
      tags. Converting every one of these (not just some) matters: a reader seeing "8.26 FT" next
      to "8 FT 3 IN" for the same value reads as a mistake even though both are correct.
    - **Current level + rise-remaining sub-stats added** below the hero peak number (falls back to
      a plain "RECEDING" label instead of a near-zero/negative delta once the lake is past its
      forecast peak).
    - **"Projected Peak Level (NWS Forecast)"** label (was just "Projected Peak Level" - ambiguous
      once more than one model exists in this project); the chart's section title used to claim a
      fixed "N-Day NWS Trend", which was simply false (NWS's own deterministic horizon isn't fixed
      run to run) - removed rather than parameterized, since the x-axis's own dates already show
      the real span with no separate claim needed.
    - **"St. Johns River"** (no apostrophe) - the correct, official spelling; verify this kind of
      thing against a primary source (USGS) rather than trusting a dictated/remembered spelling.
    - **Updated footnote wording** to be explicit that the regression is *unofficial* and to name
      both contributing uncertainty sources (NWS's own HEFS ensemble uncertainty, and the
      regression's own translation-step uncertainty) rather than one unexplained combined number.
    - **A real, easy-to-miss Unicode bug**: a `f'{peak_ft} FT {peak_in} IN'`-style string ended up
      containing a THIN SPACE (U+2009) instead of a plain space in at least one spot, rendering as
      a visible "tofu" box since the display font has no glyph for it - looked identical to a
      normal space in the editor, and would NOT reproduce in isolated hand-typed test strings (only
      caught via an in-situ `repr()` print on the actual failing value). Also recurred while writing
      the *fix* for it. **Lesson: when a generated string's correctness depends on an exact ASCII
      space, construct it with `chr(0x20)` (and `chr(0x2009)` if a thin space is ever genuinely
      wanted elsewhere) rather than a literal typed character** - immune to this class of silent
      substitution. Scanned the whole project afterward for other instances (found none).
    - **Chart made content-driven, not fixed-aspect-ratio**: draws onto an oversized scratch canvas,
      tracks a running y-cursor through each section, then crops to the real final content height -
      avoids both clipping (the earlier HTML version's `overflow:hidden` failure mode) and wasted
      whitespace, since there's no padding being reserved for a size that didn't account for actual
      content length. Rendered at 2x internal scale then LANCZOS-downsampled for crisp text on
      high-DPI phones.
    - Two bugs caught and fixed in a later pass, after first handing this card out: (1) the
      observed/current point and the start of the forecast median line were two disconnected
      elements with a visible gap between them - the median line's point list didn't include the
      observed point at all. Fixed by prepending it. This matters here specifically because the
      live bias-correction (§ above, "Live bias anchor") is constructed to make the two agree
      exactly at day 0 - a visible gap between two things that are mathematically continuous reads
      as a rendering bug, which it was. (2) **every displayed date/time was raw UTC passed straight
      through and mislabeled as if already Eastern local time** - `build_social_graphic_image.py`
      had no timezone conversion at all, unlike `flood_alert_standalone.py`'s `to_eastern()` (DST-
      aware, used elsewhere in this project already). A caught example: NWS's `02:01Z` issue time
      rendered as "2:01 am" when it's actually 9:01 pm Eastern the *previous evening*. Fixed by
      porting the same `to_eastern()` function and applying it at every point a UTC datetime gets
      formatted for display (hero "projected around" line, footer issued/generated line, chart
      x-axis weekday/date ticks) - NOT at the geometric/pixel-position layer, which still operates
      on real UTC elapsed time and must stay untouched. (The HTML dashboard, `fan_chart_artifact.html`,
      was never affected by either bug - it resolves time client-side via the browser's own
      `toLocaleString`, which is correct by construction, and its median line was always built from
      the full combined `points` array including the observed anchor.)
    - **A third, separate x-axis bug, caught by the user eyeballing where the peak plotted**: even
      after the Eastern-time fix above, the peak (truthfully "Thu 11/26 @ 1am") visually plotted to
      the LEFT of the "Thu" gridline, inside what read as the "Wed" column. Root cause wasn't a
      timezone issue - it was that x-axis ticks were spaced evenly across the *total elapsed span*
      (`span/n_ticks`), not snapped to actual midnights. Since the span rarely divides evenly, each
      tick landed progressively earlier in the day than the last (e.g. 11:37am, then 10:40am, then
      9:45am, then **8:50am for the "Thu" tick** - not midnight) - so a point at 1am Thursday (before
      8:50am) plotted left of that gridline even though it's already Thursday. Fixed by generating
      ticks from actual Eastern-midnight boundaries (walk forward by whole days from the next
      midnight after "now") instead of evenly dividing the span - every gridline is now a true
      calendar-day boundary, so a point's side of any gridline always matches its real day. (The
      HTML dashboard's own JS chart does NOT have this bug - its ticks step by whole 24h multiples
      from a fixed anchor instant, so every tick lands on the same hour-of-day with no drift, even
      though that hour isn't midnight either - a different, already-safe approach that happened not
      to need this fix.)
    - **Rise-remaining didn't match "peak minus current" by hand**: caught by the user doing that
      exact subtraction off the two displayed feet+inches numbers and getting a different answer
      than the card's own "RISE REMAINING" stat (3 in vs. a displayed 2 in). Cause: "RISE REMAINING"
      was computed by rounding the raw decimal gap (`peak.median - observed.median`) independently,
      while the peak and current-level numbers shown are each independently rounded to the nearest
      inch too - two individually-correct roundings (peak rounded UP ~0.46in, current rounded DOWN
      ~0.06in) don't necessarily agree with a third, separately-rounded number for their difference.
      Fixed by deriving rise-remaining from the SAME already-rounded whole-inch totals the other two
      stats display (`peak_total_in - obs_total_in`), not a fresh rounding of the unrounded gap -
      guarantees the three displayed numbers are always mutually consistent by simple subtraction,
      which is what a reader actually expects from three numbers shown side by side. General lesson
      (same spirit as "convert every headline number to ft+in, not just some" from Round 4): when
      several displayed numbers are arithmetically related, derive the relationship from the
      displayed (rounded) values, not from higher-precision values that then get rounded separately
      - otherwise the displayed numbers can contradict each other even though each one is correct.
    - **"TREND: RECEDING" shown on a card whose own chart was still flat, not declining** - caught
      by a user comparing the label against the chart right next to it. Cause: the ELSE branch of
      `rise_remaining_in > 0` always said "RECEDING" - i.e. "the current level is at or above the
      forecast's own single GLOBAL peak (over the WHOLE multi-day window)" was being treated as
      synonymous with "actively declining right now," which it isn't: the live case had current
      level exactly equal to the displayed peak (both 8 FT 11 IN, zero rise remaining), with the
      median line staying essentially flat for several more days before any real decline started -
      correctly "at the peak, holding," not "receding." Fixed by adding a near-term check
      (`receding_now` in `build_social_graphic_image.py`): compares the current level against the
      first forecast point at least 18h out (not exactly 24h - NWS points land on a 6-hourly grid),
      using the same already-rounded whole-inch-totals discipline as `rise_remaining_in` itself (see
      the finding just above - for the same reason, an independent rounding could disagree with the
      displayed numbers). Three-way outcome now: "RISE REMAINING" (still below the peak), "TREND:
      RECEDING" (past the peak AND genuinely dropping in the next ~18-24h), or "TREND: HOLDING
      STEADY" (at/past the peak but not yet declining - the live case). Verified against live data
      immediately after the fix: printed `rise_remaining=0.044ft (HOLDING STEADY)` and the
      regenerated card now reads "HOLDING STEADY," matching its own still-flat chart.
    - **That very fix then produced its OWN contradiction, caught immediately**: a user looked at
      the regenerated card and asked why it said "HOLDING STEADY" when the chart was visibly
      sloping upward from the current-level dot to the peak. Cause: `receding_now`/the branch
      choice above used `rise_remaining_in` - the ROUNDED whole-inch difference - to decide
      whether there was "rise remaining" at all, not just to format the displayed magnitude. The
      real gap was 0.044 ft (~0.5 in, clearly visible as a slope on the chart's own zoomed-in
      y-axis) but rounded away to 0 inches because peak and current both happened to round to the
      SAME displayed total (8 FT 11 IN each) - using that rounded 0 to pick the branch mislabeled a
      real, chart-visible rise as flat. Fixed by deciding the branch from the RAW
      `rise_remaining` (with a small `RISE_EPSILON_FT` ~1/4in guard against genuine float noise,
      not against small real rises) while still formatting the displayed magnitude from the
      rounded totals - falling back to "< 1 IN" on the rare occasion a real rise rounds to 0.
      Verified live: now prints `rise_remaining=0.044ft (< 1 IN)` and the card reads "RISE
      REMAINING: < 1 IN" instead of "HOLDING STEADY", matching the chart's visible upward slope.
    - **Added ~12h of real trailing history to the chart**, by request, so the card shows where
      the level has actually BEEN leading up to "now," not just a single current-level dot with no
      sense of recent motion - the same real-data-before-forecast convention the correction charts
      (`build_correction_charts.py`) already use. Fetched in `build_social_graphic_data.py` via
      `predict_jesup_crest.fetch_jesup_series()` (SJRWMD telemetry, the same source
      `latest_jesup_level()` uses for the single current reading) - a small, deliberate extra live
      call scoped to this card specifically, rather than threading a second data source through
      `fan_chart_data.json`, which also feeds the dashboard, a different consumer this change
      wasn't meant to touch. Added as additional `source: 'observed'` points with negative
      `days_ahead` (before the current-moment anchor at `days_ahead=0`); `build_social_graphic_image
      .py`'s `observed` now means "the LATEST of possibly several observed points" (`obs_pts[-1]`)
      rather than assuming there's only ever one, and draws the full trailing history as its own
      line in INK (black), distinct from the forecast's NAVY, sharing its last point with the
      forecast line's first so the two segments meet with no gap or color jump. The x-axis's
      existing `min(0, *all_days)` domain calculation already supported a left edge before "now" (
      built for Personal 1.0's own occasionally-negative `days_ahead` elsewhere in this project),
      so no scale changes were needed beyond that. Verified live: both public and personal cards
      now show a real (slightly noisy, as raw telemetry actually looks) trailing line leading into
      the smooth forecast median.
    - **Trailing history extended to the start of the previous Eastern calendar day** (from the
      original fixed 12h window), by explicit follow-up request. Implemented as a genuine calendar
      boundary, not just a bigger fixed duration - "midnight, yesterday" relative to the anchor's
      own Eastern date, computed with the same DST-aware shift-and-read-the-date-fields trick
      `build_social_graphic_image.py`'s own `to_eastern()` already uses (duplicated locally in
      `build_social_graphic_data.py` as `_to_eastern_shifted()`, consistent with this project's
      established pattern of small independent copies rather than importing across files for a
      one-off need). A fixed-hours window would otherwise drift earlier/later within "yesterday"
      depending on what time of day the card happens to be generated, which isn't what "the
      previous day" means. Also added BACKWARD midnight ticks to the chart's own x-axis (it
      previously only ever walked forward from "today" to label the forecast portion) - without
      these the newly-longer real history plotted correctly but with no day labels under it at
      all. Mirrors the existing forward-tick logic exactly (same actual-midnight snapping, same
      reasoning), with both directions' ticks collected then sorted before the existing overlap-
      skip pass, since that pass depends on a clean descending sweep that simple append order no
      longer guaranteed once backward ticks (appended closest-to-today-first, i.e. ascending
      through increasingly-negative values) were being added after the forward ones. Verified
      live: the chart now correctly labels "Thu 11/26" and "Fri 11/27" under the real history
      ahead of "Sat 11/28," the forecast's first full day.
    - **A separate user question, answered by checking live rather than guessing**: "are there
      really no prediction updates since about 8:30 am this morning?" Queried NWS's own API
      directly rather than assuming either way - both GENF1 and SNFF1 confirmed `issuedTime:
      2026-11-27T13:35:00Z` (8:35am EST) as of a same-day check made at 5:56pm EST, ~9.3 hours
      later with nothing newer. Genuine NWS cadence for these two gauges, not a caching bug or a
      stale fetch in this project's own pipeline - the forecast's own 6-hourly internal step size
      (how far apart its PREDICTED points are) is a different thing from how often NWS re-ISSUES a
      brand new run for a given gauge, which for Harney/Monroe is closer to 1-2x/day in practice.
    - `flood_alert_standalone.py` trimmed to **NWS-only** (Personal 2.0's full live staged-model
      pipeline - regime detector, both STORM/ORDINARY baked coefficient sets, ASOS rain dedup -
      removed entirely, not just disabled) because Personal 2.0's own live fetch was the dominant
      cost of running this script (profiled at ~80s of a ~100s+ total) and iOS Shortcuts' "Run
      Script" action has a hard execution-time limit this script was blowing past. Kept: the HEFS
      PNG-decode uncertainty path and its `RMSE_CURVE` fallback (both cheap, no live model fit) -
      `RMSE_CURVE` is literally `per_horizon_rmse_personal2.json`'s numbers, reused purely as a
      lookup table now, not because this file still runs Personal 2.0. `flood_alert.py` (the
      multi-file version) was deliberately left untouched and still runs both models - use that one
      if the dual-model comparison in the alert text is wanted and the longer runtime is acceptable.
    - **Dec 2026: hero "peak" could show BELOW the "current level" stat right next to it** - caught
      by a user ("the projected peak on the social card is lower than the current height... current
      wording is very confusing"). Cause: `build_social_graphic_image.py`'s own `peak =
      max(nws_pts, ...)` searched ONLY the NWS forecast points, never `obs_pts` (current reading +
      trailing history) - whenever NWS's own forecast trajectory projects a decline from here (the
      live reading has already exceeded its near-term guidance, exactly the live situation at the
      time), the hero number silently showed a smaller value than reality's own already-measured
      high point. Fixed by searching `nws_pts + obs_pts` together, so the number can never again sit
      below what's already been recorded. The wording needed to change too, not just the number:
      the hero label/sub-caption ("PROJECTED PEAK LEVEL (NWS FORECAST)" / "Projected around...")
      now read "PEAK LEVEL SO FAR (OBSERVED)" / "Observed at..." instead, whenever the true max
      (`peak['source'] == 'observed'`) already happened rather than being a genuine future forecast
      point - calling an already-measured reading "projected" was exactly the "very confusing"
      wording the user flagged, a second half of the same underlying bug, not a separate issue.
      Verified live: the card now shows "PEAK LEVEL SO FAR (OBSERVED) · 9 FT 3 IN" matching "CURRENT
      LEVEL · 9 FT 3 IN" exactly, with "TREND: RECEDING" correctly agreeing with the chart's own
      visibly declining median line - no remaining contradiction between the three.
- "How Much, How Wrong" — the delta-grading report. For every usable historical 9-day-ahead
  Personal 2.0 forecast (~25,300 of them, 2008-2026, ordinary periods and storms alike),
  `pct_error = (predicted_delta - actual_delta) / actual_delta * 100` where both deltas are the
  height *change* relative to the same real starting level (not the absolute level). Forecasts
  where the real change was under 0.03 ft are excluded - dividing by a near-zero real change
  blows up the percentage regardless of raw forecast quality. Finding: the model is *directionally
  honest* (scatter plot sits clearly on the right side of zero) but **systematically undershoots
  the size of real changes by roughly 30% at the median**, consistently across every change-size
  bucket from quarter-foot wobbles to multi-foot storm surges (not just a small-number artifact -
  the 1-2ft and 2ft+ bins show the same -30ish% median with a much tighter IQR). This is a
  genuinely new, fairly stable finding, not previously surfaced by this project's usual RMSE-style
  reporting - RMSE on the absolute level doesn't expose a *proportional* damping bias like this one
  does. Worth a look if pursuing further model improvement: a multiplicative correction (scale
  predicted_delta by ~1.3-1.4x) might be a cheap, well-targeted fix, though it should be validated
  per-bin rather than applied as one global constant given the bins aren't perfectly uniform.
  https://claude.ai/code/artifact/f1280024-d6fa-4061-8270-dc87543ffb5e
  (source: `grading_chart_artifact.html`; data pipeline `height_delta_grading.py` ->
  `build_grading_chart_data.py`)
- "Two Gages, One Lake" — https://claude.ai/code/artifact/fb6cd88c-a22f-47a9-b78c-a8533b2f9f15
- "The Ian Gap" — https://claude.ai/code/artifact/e1a3e1d7-390f-4dab-bd0f-35b108ad5acc
- "Two Gauges Ahead" — https://claude.ai/code/artifact/50b7b69c-9f6b-4eeb-a60d-ae8cbf6863ee
- **"Jesup Equation Error"** — histogram of the Harney+Monroe→Jesup translation equation's daily
  prediction error across the full available history (1996-2026, 10,855 usable days): mean
  −0.039 in, RMSE 1.853 in (matches the already-documented 0.155 ft flat training RMSE exactly),
  range −9.05 to +7.75 in. Error here is same-day actual Harney/Monroe through `predict()` minus
  the real recorded Jesup level — no live bias correction — so this is the regression's own fit
  error, not a forecast-horizon error (that's `translation_rmse_by_lag.json`/`per_horizon_rmse.json`
  instead). https://claude.ai/code/artifact/3b7d6619-39ab-4214-a751-40b98e4515a3 (source:
  `jesup_error_histogram.html`; data computed/injected by `jesup_equation_error_histogram.py`,
  which rewrites the file between its `/* DATA START */`/`/* DATA END */` markers — re-run it
  after `jesup_harney_merged.csv`/`monroe_dv.rdb` grow, don't hand-edit the embedded numbers).

**Scheduled email of the social card** (`email_social_card.py`) — user asked for an automated
email of a fresh share card as soon as possible after each new NWS forecast posts. Determining
the actual issuance frequency first: SERFC's own published schedule says river forecasts update
"four times a day" (~6-hourly) in general, but **directly observing it this session told a
different story** - Harney's (`GENF1`) `issuedTime` stayed completely unchanged for at least 9.6
hours straight when checked live, and the handful of issuance timestamps collected this session
(02:01Z, then 14:16-15:17Z for Harney/Monroe) are roughly 12-13 hours apart, not 6 - suggesting
these two specific gauges' deterministic forecasts may actually post closer to twice daily, or on
an irregular schedule, not the documented 4x/day. Rather than hardcode either number, the script
sidesteps the question entirely: it polls both gauges' `issuedTime` cheaply (two small JSON
fetches) every 30 minutes via a Windows Scheduled Task (`\Personal\LakeJesupSocialCard`,
`Register-ScheduledTask`, repeats indefinitely), compares against whatever was last emailed
(`social_card_email_state.json`, gitignored - pure runtime state, not committed), and only runs
the full regenerate-and-email path when either timestamp has actually advanced - so it's correct
regardless of what the real schedule turns out to be, and catches an update within 30 minutes of
it posting either way.

Reuses Gmail SMTP sending credentials from a pre-existing local scheduled task (path configured via
`personal_email_config.py` - see `personal_email_config.example.py`, not committed here) - read
directly from that original location at runtime every run, never copied into this repo. Recipients
grew over time (the exact list lives in each user's own `personal_email_config.py`) into
`PERSONAL_RECIPIENTS` and an as-yet-empty `PUBLIC_RECIPIENTS` list, ready for whenever a
public-safe audience exists - see the personal/
public split below. Does NOT touch or republish the live dashboard artifact (`fan_chart_artifact.html`)
since republishing is an interactive Artifact-tool action this background script has no access to.
Logs every poll's outcome to `social_card_email.log` (gitignored) - on a pipeline failure (caught
live in testing: a transient IEM/ASOS fetch error, the same kind of flakiness seen elsewhere in
this project) it logs the error and returns without emailing stale data or updating state, so the
next poll retries cleanly rather than needing manual intervention.

**Self-moderating poll interval**: the 30-minute poll above is appropriate while a storm's forecast
is actively updating, but wasteful once it has fully expired (every `validTime` in the past) and
stays that way for weeks between storms. `main()` tracks a `task_mode` ('active'/'dormant') in
`social_card_email_state.json`: once both gauges' forecasts have no remaining future `validTime`,
it calls `set_task_interval()` (shells out to PowerShell's `Set-ScheduledTask`/
`New-ScheduledTaskTrigger`) to drop the Windows Scheduled Task to once-daily, and switches back to
30-minute polling immediately on the next new issuance it sees - **still sending that triggering
email first**, before switching the interval back, so a wake-up from dormancy is never silent.

**Personal vs. public email split**: `send_email(data, recipients, include_personal)` - the ONLY
difference between the two is whether property-specific content appears: the personal email gets
a second social-card variant (`social_graphic_personal.png`, in-range property thresholds drawn
alongside the historical storm peaks - see `chart_markers.py`, the single source of truth both the
social card and the NWS/Personal 2.0/Compare charts import from so "which lines show where" can
never drift between them) near the top in place of the public card, the public card again at the
very end (`<hr>` + "safe to forward" caption) so a personal-email reader can still forward just
that one safely, and the NWS/Personal 2.0/Compare charts' `_personal` variants (property thresholds
included) instead of the plain public ones. All current recipients get the personal variant;
`PUBLIC_RECIPIENTS` is wired up and ready but empty.

**Previous-vs-actual-vs-new correction charts** (`build_correction_charts.py` - Harney, Monroe, and
Personal 2.0's own Jesup-level trajectory; full story in the dedicated section above) are embedded
once they exist on disk: the Harney/Monroe pair only in the personal email (they're shown alongside
the personal-only marker lines' framing), the Personal 2.0 chart in BOTH (no property data in a
Jesup-level forecast-vs-actual comparison, so no reason to gate it).

**Every image gets a per-send-unique Content-ID**, not just a per-variant one: `send_email`
generates a `uuid4` nonce per call and appends it to every `cid:` reference and attached image's
Content-ID (`build_report_html` gained a `nonce` parameter, default `''` for backward
compatibility). Found necessary by actually sending validation samples (public + personal, to the
same test recipient, seconds apart) and seeing the second email's images fail to render - the two
emails reused identical Content-ID strings for several shared images (the public social card, both
Harney/Monroe correction charts), and Content-IDs are only required to be unique WITHIN one message
by spec; some mail clients cache/dedupe inline images across a thread by raw Content-ID value,
which broke rendering on the reused ones. This recurs every real cycle too, not just in validation
sends, once `PUBLIC_RECIPIENTS` is ever populated (personal + public go out in the same batch every
cycle) - not just a one-off test artifact.

**Top stats table**: lists Harney/Jesup/Monroe in river flow order (upstream to downstream - Jesup's
outlet joins the St. Johns between Harney and Monroe, near Sanford) rather than the order they
happen to be computed in, and shows NWS's and Personal 2.0's projected crests as two separate cells
instead of collapsing to whichever model was higher - which model is higher is itself useful
information worth keeping visible, not noise to hide.

**2026-11-29: heights switched to feet+inches (decimal in parentheses), except the top stats
table.** User: *"Please change the text of both emails to show the heights in feet and inches and
have the decimal height in parentheses behind it. (Except in the summary table at the top, that
should only be feet and inches)"* Every height in the body text (the NWS/Personal 2.0
peak-projection sentences) and the "All forecast points" table's median and 5-95% band column now
reads like `9 FT 0 IN (9.01 ft)` (a band: `8 FT 8 IN–9 FT 5 IN (8.70–9.40 ft)`) - the same
feet+inches-first convention every other height in this project shows a person, with the decimal
figure kept alongside for anyone cross-referencing the dashboard's own numbers. The top stats table
above is the one explicit exception - feet+inches only, no parenthetical, so it stays a clean
at-a-glance row. Added `ft_in_decimal()`/`ft_in_range()` alongside the pre-existing `ft_in()`
(which the push notification and the stats table both still use bare, unchanged). Verified by
rendering `build_report_html` with synthetic data and checking the stats table's divs and the
forecast table's rows directly - confirmed the exception held and every other occurrence picked up
the parenthetical.

**Same day, immediate follow-up: inches bumped to 2 decimal places everywhere above.** User:
*"Please update the inches to have two decimal points of precision everywhere you just modified."*
`ft_in()` gained an `inches_decimals` parameter (default `0`, preserving the push notification's
existing whole-inch output unchanged - it's the one caller that never passes the new argument);
`ft_in_decimal()`/`ft_in_range()` and the top stats table's own `ft_in()` calls now all pass
`inches_decimals=2`, so a height reads `9 FT 0.12 IN` (the top table too, not just the
parenthetical body text) instead of `9 FT 0 IN`. Rounds at the inches level using the requested
precision BEFORE splitting into feet/inches, not rounding feet and inches independently, so a
value that rounds up to a full foot of inches still carries correctly regardless of precision.
Verified with a synthetic near-carry case (`0.999999 ft` -> `1 FT 0.00 IN`, not `0 FT 12.00 IN`
or a dropped foot) plus a full `build_report_html` render check confirming every body/table value
and the stats table picked up the extra precision while the push notification did not.

**Upgraded to a full report, by request**: subject line now includes the forecast's own issuance
date/time (`fmt_date_weekday()`, Eastern); the email body is a static, server-rendered
reconstruction of the dashboard's content (stats, NWS/Personal 2.0 summaries, the "why two
forecasts"/"where the bands come from" notes, a full combined-points table) with the share card
image inlined at the very top. **Deliberately not the live dashboard's own HTML** - that page's
charts and stats are built by client-side JavaScript, which essentially no email client executes,
so sending the raw page would render as an empty shell. Every timestamp in the email (byline,
stat sub-labels, peak times, the data table) is converted to Eastern via the same DST-aware
`to_eastern()` used everywhere else in this project - none shown in raw UTC. (This "interactive
charts can't be reproduced in email" limitation was real at the time but is now fixed - see
`build_email_charts.py` below; the email no longer links anywhere for that, since there's no
longer a gap to link around. An earlier version of this paragraph's own email footer linked to the
live dashboard for those charts - that link was later removed outright, not just redirected: it
pointed at a Claude Artifact, which goes stale/disappears over time, not a real standing page, and
by the time it was removed the static chart PNGs had long since made the link redundant anyway.)
Also corrected a stale claim copied from the dashboard's own "where the bands come from" note while
rewriting it for the email - that note still said the NWS chart borrows Personal 2.0's RMSE curve
for its band, which stopped being true once real HEFS uncertainty was wired in (see the HEFS
section above); the email's version says so correctly. (The live dashboard's own copy of that note
is still stale and could use the same fix - not done yet, out of scope for this round.)

**User caught a real gap immediately**: the first version of this report had no actual charts -
just text summaries, since the dashboard's real charts are JS-built and can't render in email.
Fixed properly instead of leaving it as a known limitation: `build_email_charts.py` renders three
static PNGs (Compare/NWS/Personal 2.0) with Pillow, styled to the dashboard's own CSS tokens
(`--accent-line`/`--accent-line-alt`/`--band-05`/`--band-25` etc., not the social card's bulletin
look), same Eastern-midnight-tick-with-overlap-avoidance x-axis as `build_social_graphic_image.py`.
Added as a 4th pipeline step and inlined via `cid:` references (`chart_compare`, `chart_nws`,
`chart_p2`) in the right spots in the report. **Bug caught before shipping**: the band-drawing
code originally required *every* point in a series to have `p05`/`p95` before drawing any band at
all - silently drew NO band whatsoever, since the series always includes the observed/anchor point
(a single live reading, not a probabilistic forecast, so it never has band fields by definition).
Fixed by filtering to just the points that actually carry band data, rather than requiring the
whole series to. Caught by actually rendering and looking at the output, not just checking it ran
without an error - same lesson this project keeps re-learning (see Personal 2.0's live sanity-
check story elsewhere in this doc).

**Push notification on every send** (`send_push_notification()`, via getnotifyapp.com's
`/notify-group/{groupId}` API - full OpenAPI spec at `https://getnotifyapp.com/apidocs/
openapi.json`, needed a `User-Agent` header to get past Cloudflare, same as fetching that spec
itself did). Fires right after a successful email send (its own try/except - a notification
failure never blocks saving state or un-does the already-sent email). **Text only for now** - the
API's `imageUrl` parameter needs a public HTTPS URL it can fetch itself, not a file upload, and
this project has no public URL for `social_graphic.png` yet (no git remote configured; the
published dashboard artifact is private by default).

**Two fixes from live user feedback on the actual delivered notification**:
- Decimal feet replaced with the same feet+inches format (`ft_in()`) the social card uses - the
  notification is short/casual like the card, not the detailed dashboard, so it should match that
  convention, not the email report's decimal-feet one.
- **Was picking whichever of NWS/Personal 2.0 had the higher peak** (`overall_peak = nws_peak if
  nws_peak['median'] >= p2_peak['median'] else p2_peak`) - this read as "wrong" (a date that didn't
  match the share card's own NWS-only peak) specifically because Personal 2.0's peak is both later
  and often higher, so it won most of the time. First reported as "the notification is in UTC" -
  it wasn't actually a timezone bug (re-verified the formatting code directly produces correct
  Eastern times); the real issue was surfacing Personal 2.0's own later peak date, which read as
  wrong against the expectation set by the NWS-only share card. Fixed to always prefer NWS (the
  same forecast the share card itself uses) and only fall back to Personal 2.0 if NWS genuinely
  has zero forecast points.

**Image hosting deliberately deferred, not forgotten**: audited this repo's history for what a
public GitHub repo would actually expose - the house-specific flood thresholds
(`SHED_FT`/`GARAGE_FT`/`HOUSE_FT` in `flood_alert.py`/`flood_alert_standalone.py`), both personal
email addresses, and the Notify group token together appear across **18 lines spread over 60
commits**, not just the current file versions - so simply fixing the latest commit and pushing
this repo as-is would still leave every prior value sitting in history, public forever. Right
call if image notifications are ever wanted: a brand-new, separate repo containing only the
public-safe output files (dashboard HTML, card/chart PNGs) written by a small publish script -
never this repo's own history. Blocked on `gh` CLI not being installed/authenticated here; user
chose to stick with text-only notifications for now rather than set that up.

**iOS Shortcuts alert scripts** — see the dedicated section above for the full story. The first two
below are **retired as of 2026-11-29** (moved to `archive/`, no longer run or maintained — the user
only uses `flood_alert_standalone_long.py` going forward); their entries are left in place because
they're still useful history for anyone reading this file inventory top to bottom.
- `archive/flood_alert.py` — multi-file version, imports `predict_jesup_crest`, `predict_jesup_personal2`,
  `hefs_parse`. Easiest to keep correct (no copy-paste drift), needs all the project's files
  present alongside it.
- `archive/flood_alert_standalone.py` — single-file version with everything inlined (including
  `hefs_parse.py`'s PNG decoder/calibration/extraction, prefixed `_hefs_*`) — the one to actually
  copy onto a phone for a-Shell. **NWS-only** — Personal 2.0's full live staged-model pipeline was
  removed entirely (not just disabled) because it was the dominant cost of running this script and
  iOS Shortcuts' time limit couldn't absorb it; see the social-share-card "Round 4" entry above for
  the full story and exactly what stayed vs. went. `flood_alert.py` still runs both models, and so
  does `flood_alert_standalone_long.py` below (a-Shell's newer "execute long" mode removes the
  time pressure this one was built around). **Snapshot,
  not a live link** — regenerate by hand-porting changes from the other files, it won't error if it
  silently drifts out of date.
  - **Still timing out after the Personal 2.0 removal - a second, real speedup found by actually
    profiling it** (don't guess at performance, measure it - instrumented a throwaway copy with
    wall-clock timestamps around each phase rather than assuming where the time went): the script
    ran two back-to-back phases - (1) USGS/Jesup/NWS-forecast fetches, all genuinely concurrent,
    ~13s bounded by the slowest leg; THEN (2) the HEFS PNG fetch+parse for both gauges, also
    genuinely concurrent with each other, another ~13s - but phase 2 only *started* after phase 1
    fully finished, even though the HEFS fetch doesn't actually depend on anything slow in phase 1
    (it only needs that gauge's own forecast-issued-time and flood-category stages, both fast calls
    available almost immediately). Root cause: the code was simply never restructured to let it
    overlap when Personal 2.0 was removed - the original two-phase shape dates from a version
    where there were other reasons to tier things. Fixed by merging into one single wave of
    concurrent tasks: `_gauge_pipeline()` does each gauge's forecast fetch + flood-category fetch +
    HEFS PNG fetch+parse as ONE task, submitted alongside the USGS/Jesup fetches in the same
    executor, so the slow HEFS downloads start immediately instead of waiting their turn. Measured
    before/after on this dev machine: ~24-26s -> ~12-13s, consistently, across repeated runs - cut
    essentially in half. (CPU time, e.g. the pure-Python HEFS PNG decoder, was confirmed via
    `cProfile` to be negligible - 23.9 of 24.0s was literal thread-lock wait, i.e. genuine network
    latency, not computation - so there was no CPU-bound work left worth optimizing, only the
    artificial serialization between the two phases.)
- `flood_alert_standalone_long.py` — **the only alert script still in active use** (as of
  2026-11-29, now that the two above are retired), for a-Shell's newer "execute long" command
  (a noninteractive command with extended background runtime; iOS kills the task if it goes more
  than 30 seconds without reporting progress - confirmed on-device, not documented anywhere
  findable in advance). Now that the time-limit reason `flood_alert_standalone.py` cut Personal
  2.0 for no longer applies to THIS launch mode, this file restores it in full (regime detector,
  both STORM/ORDINARY baked coefficient sets, ASOS rain dedup — all inlined verbatim, same as
  `flood_alert.py` already runs) and reports liveness via a background daemon thread that calls
  `progress` every 10s (a 3x safety margin under the 30s kill window) for the whole run,
  independent of which specific fetch happens to be slow at any moment (Personal 2.0's own live
  fetch wave is the dominant cost, ~80s, with no finer-grained sub-progress available from inside
  it — `_set_progress()` is called at each phase boundary instead, and the heartbeat just repeats
  the latest value/label between boundaries). Harmless to run anywhere `progress` isn't on PATH
  (this desktop project included) — the heartbeat silently no-ops instead of crashing the real
  alert check.

  **Found and fixed: this file's inlined `personal2_forecast()` had drifted from production,
  running a meaningfully OLDER algorithm despite its own docstring's "verbatim adaptation" claim.**
  Caught while auditing "are production scripts using the latest equations" after a session of
  Personal 2.0 investigation - `predict_jesup_personal2.py`/`backtest_personal2.py` were unchanged,
  but nobody had checked this file's own separate inlined copy (required for single-file a-Shell
  portability - see above) against them in a while. Three real gaps found, all missing because this
  copy predates the fixes that added them:
  1. **No late-window-rain feature** - `predict_ahead()` here only had 10 stage-2 features (missing
     `late_b`/`late_l`), and the inlined `HARNEY_BETA`/`MONROE_BETA`/etc. tables were the OLDER
     11-coefficient generation fit without it - the Nicole fix (82% miss cut) was never present in
     this file's live alerts.
  2. **No day-1-binary/day-2+-continuous-severity blend** - this file picked ONE regime
     (`is_storm_regime()`) for the ENTIRE 8-day trajectory, the ORIGINAL pre-hybrid behavior; the
     validated blend (cuts rapid-max 3.4-4.5in at every day 2-8) was never ported here.
  3. **No bias decay** - `j_k = predict(h_k, m_k) + bias` applied the live bias anchor as a flat
     constant across all 8 days, the pre-decay-fix behavior; `decayed_bias()`'s half-life=8.0 was
     never ported here either.
  **Fixed properly, not patched around**: synced all 10 baked coefficient tables verbatim from
  `baked_personal2_coefficients.py` (programmatic block-replace, not hand-retyped - a 36KB table is
  not something to transcribe by hand), added `late_window_rain()`/`LATE_WINDOW_STEPS`, updated
  `predict_ahead()`'s feature vector, and rewrote `personal2_forecast()`'s blend/bias logic to match
  `predict_jesup_personal2.py` line-for-line (plus the out-of-envelope flag, for full parity).
  **Verified two ways, not just "it runs"**: (a) fed IDENTICAL historical 6-hourly data into both
  files' `predict_ahead()` for several (k, regime) combinations - bit-for-bit identical output
  (diff=0.0 exactly), confirming the ported feature math is correct independent of any live-fetch
  timing; (b) ran both files' `personal2_forecast()` live back-to-back - predicted crests agreed to
  0.01 ft (9.00 vs 9.01 ft) despite landing on different "today" reference bins (prod's cache was
  6h stale relative to this file's always-fresh, zero-cache fetch - a pre-existing, unrelated
  characteristic of the two fetch paths, not a bug introduced by this fix).
  **Scope check**: `flood_alert.py` and `flood_alert_standalone.py` are both already retired to
  `archive/` (NWS-only / not in active use - see above) and were not touched; this file is the only
  one actually in use.

  **Eight real on-device findings in one sitting, each correcting the previous guess - this
  mechanism was undocumented anywhere findable, so every detail here came from the user actually
  testing it, not from research**:
  1. First guess: a bare `progress` call, no arguments - wrong.
  2. Corrected after the user's own on-device test ("it appears that progress takes a number for
     percent complete") to `progress <percent>` - still incomplete.
  3. Corrected again when the user dug up the real signature: `progress <value> <label>` (a short
     status string alongside the percent), invoked via `os.system(shlex.join([...]) + " > /dev/null
     2>&1")` — NOT `subprocess`, because a-Shell's sandboxed Python can't do real fork/exec the way
     desktop Python does; `os.system` is what actually reaches a-Shell's own command table. The
     user also found the real kill-window number (30s, not just "iOS may cancel eventually") in the
     same pass.
  4. Corrected again: `value` is on a 0-1000 scale, not 0-100 - "Python maps the script's phases
     onto a 1,000-unit scale." `_set_progress()`'s call sites were rescaled (50/150/300/900/1000
     instead of 5/15/30/90/100) to match.
  5. Corrected again: the author's own recommended usage formats `value` as a literal "N/1000"
     fraction STRING (e.g. `progress 420/1000 "Downloading"`), not a bare integer -
     `report_progress()` now takes a pre-formatted `fraction` string and the heartbeat builds
     `f'{_progress_value}/1000'` before calling it.
  6. A run with all five fixes above STILL timed out at 30s, with a-Shell's own UI stuck showing
     "0 of 1" the whole time - consistent with a `0/1000` first call never registering as real
     progress (a-Shell may ignore/not count a zero value). Root cause: the heartbeat thread's very
     first tick can race ahead of `main()`'s own first `_set_progress(50, ...)` call - thread
     scheduling is nondeterministic, so there was no actual guarantee the real first phase-boundary
     value landed before the background thread's own first report. Fixed two ways at once: (a)
     `_progress_value` now starts at 1 and is never clamped back down to 0 by `_set_progress`, and
     (b) `main()` now calls `report_progress('1/1000', 'starting')` once, synchronously, before the
     heartbeat thread is even started - a guaranteed, race-free non-zero first signal, independent
     of any thread-scheduling luck.
  7. STILL timed out at 30s even with fix #6 - this time the UI showed "0% completed, starting"
     the entire time, i.e. exactly the guaranteed synchronous first call's value/label, never
     updating. That's the real tell: the ONE call that visibly landed was the synchronous one made
     from the main thread before the background heartbeat thread was even started; every one of
     the heartbeat thread's own later ticks was silently ineffective. Confirmed against the
     project's actual GitHub issue (holzschu/a-shell#1060) rather than guessing further - it
     documents the `value/total "label"` + `os.system` mechanism and an `--indeterminate` mode for
     work with no measurable total (e.g. `progress --indeterminate "Muxing"`), but doesn't address
     threading at all, consistent with this being an a-Shell implementation detail nobody had
     written down: a-Shell's progress mechanism apparently only registers calls made from the MAIN
     thread (plausible for a sandboxed iOS shell, where UI-touching operations are commonly
     main-thread-only). **Removed the background heartbeat thread entirely** - replaced with
     `_wait_for(future, pct, label, poll=8.0)`, which blocks on `future.result(timeout=poll)` in a
     loop instead of a single call, reporting progress from the MAIN thread both before the first
     wait and again after every poll timeout. Every `.result()` call in `main()` now goes through
     this helper instead.
  8. This run SUCCEEDED end to end, but the user reported it made them nervous: during Personal
     2.0's own ~80s wait (no finer-grained sub-progress available from inside it, so `_wait_for`
     kept reporting the same static "300/1000, running Personal 2.0 model" every 8s), the number
     never moved for the entire 80 seconds - indistinguishable, to a person watching it, from a
     hung script, even though it was fine. Fixed by switching that ONE wait (not the faster ones,
     which finish in a few seconds and don't need it) to the `--indeterminate` mode noted in
     finding #7 - `report_progress_indeterminate()` + `_wait_for(..., indeterminate=True)` - which
     correctly communicates "actively working, no measurable percentage" instead of a frozen
     number that looks stuck.
  `report_progress()` and the call sites at each phase boundary ("starting live fetches" → "fetching
  Harney/Monroe gauge" → "fetching Jesup level" → "fetching NWS forecast + HEFS chart" per gauge →
  "running Personal 2.0 model (~80s)" [indeterminate] → "Personal 2.0 model complete" → "done")
  were all rewritten across these corrections.

  **The HEFS-mismatch note simplified by request, in all three alert scripts, after a real run hit
  it.** The raw `check_matches_reality` exception text ("live reading (13.17) falls outside this
  HEFS chart's own near-term band (11.68-11.72 ft, +/-0.5 ft slack) at 2026-11-26T.../- the chart
  was likely generated at a different time than assumed for calibration") is a developer-facing
  diagnostic - band bounds, an ISO timestamp, a guess about calibration - not something a person
  reading an alert notification needs. Replaced with a plain-English one line, per the user's own
  requested template: "The entire NWS predicted range is below the actual current height for
  Harney. Current height is 13.17 ft." `_range_mismatch_note()` recomputes the same p05/p95
  comparison independently (rather than parsing the original message's text) to build this, falling
  back to the raw exception text only if the failure wasn't actually a range mismatch (e.g.
  `hefs_interp` itself raised because the target time fell outside the chart's own range - a
  different, rarer failure mode this can't meaningfully simplify).

  **Caught and fixed a direction bug before it ever reached a real user-facing message**: the first
  version wrote `direction = 'below' if live_value < p05 else 'above'` - backwards. The question is
  which way the PREDICTED RANGE sits relative to the current height, not the other way around: when
  the live reading is above the chart's own upper bound (p95) — this project's actual live case,
  where NWS's stale Harney forecast under-predicted reality — the correct description is that the
  range sits *below* the current height, not above it. Caught immediately by actually running the
  fixed code against live data and reading the output rather than trusting the logic by inspection:
  the very first live run printed "...is above the actual current height..." for a case that was
  obviously the opposite (13.17 ft actual vs. an 11.68-11.72 ft predicted band - the band is clearly
  below, not above). Fixed to `direction = 'below' if live_value > p95 else 'above'` in all three
  files; re-verified live afterward, now prints "below" correctly.

  **`flood_alert.py` needed a bigger structural fix to support this message, not just a swap** -
  unlike the two standalone files, it had always checked both gauges inside ONE shared
  `try`/`except`, so (a) the raw exception text never said which gauge failed, since whichever
  check raised first aborted the block before the second one ran, and (b) a LATENT pre-existing
  bug surfaced while fixing this: if only the second gauge checked raised, the first gauge's own
  `_hefs` variable was left holding its real (valid) points - correct - but if the exception came
  from fetching/checking the SECOND gauge, nothing ever reset that gauge's own `_hefs` back to
  `None`, so a gauge whose reality-check had just FAILED could still get treated as a trustworthy
  HEFS source downstream (the `if harney_hefs is not None and monroe_hefs is not None:` gate would
  incorrectly pass). Restructured into the same per-gauge try/except pattern the standalone files
  already used - fetch and reality-check each gauge independently, invalidating (`None`) exactly
  the one that failed - which both enables the new per-gauge message AND fixes the latent bug as a
  side effect. Verified live: `flood_alert.py` now runs cleanly end to end with the same corrected
  message as the other two.

  Separately, the user's FIRST attempt to run it at all failed with a generic, traceback-free
  "Command exited with status 2" from iOS Shortcuts - traced to the user having typed a capital
  `Python3` in their Shortcut action instead of lowercase `python3`, which fails before the script
  ever runs at all (explaining the total absence of any script output, even a partial line) - not a
  bug in this file, but the module docstring's SETUP section now calls out the exact case-sensitive
  command and what that specific failure mode looks like, so it's not mysterious a second time.

  Also adds reporting a prior gap never closed in any of the three alert scripts: when the single
  most severe active tier's threshold has ALREADY been exceeded by the real, live Jesup reading
  (not a forecast — actual telemetry) and no higher tier has any odds, it now reports "already
  past shed contact by 0.23 ft" instead of a percentage framing — "100% chance of shed contact on
  a day in the past" is a confusing way to describe something that has already happened. Verified
  live against real current data (Jesup level past `SHED_FT`, Garage not yet active):
  printed exactly `⚠️ Already past shed contact by 0.23 ft (current level [redacted], threshold
  [redacted])`. The "always picks the single highest-severity tier with any odds, and the already-passed
  framing never applies where a higher tier is also genuinely active" guarantee isn't just
  asserted in a comment — `reporting_sanity_check()` runs synthetic cases through the exact
  tier-selection logic at import time, every time, and raises immediately if the invariant ever
  breaks, rather than trusting that a future edit to this logic won't quietly violate it.
- `fetch_jesup_level.py` — standalone (self-contained, stdlib-only, same single-file convention as
  `flood_alert_standalone_long.py`) single-reading Jesup level lookup, built for an iOS Shortcut
  rather than this project's own scheduled pipeline. Prints one line of JSON (`height_ft`, `date`,
  `time`, `datetime_iso`, `method`) so Shortcuts' "Get Dictionary from Input" can read it directly,
  per explicit user request to make the output shortcut-friendly rather than the original
  plain-text two-line message. Applies the same true-preferred/impossible-ignored/estimated-
  fallback convention as `data_store.jesup_with_fallback()`/`flood_alert_standalone_long.py`'s
  `cross_check_lakes()`: the live SJRWMD reading is used as-is only when it's both fresh (within
  `JESUP_OFFLINE_GAP`) and plausible (within `JESUP_RESIDUAL_THRESHOLD_FT` of what live
  Harney+Monroe jointly imply); an implausible reading is ignored outright, not even trusted as a
  bias anchor; otherwise falls back to the Harney+Monroe translation formula, bias-corrected
  against the last real reading when THAT reading was itself plausible at the time it was taken.
  The `method` field always says which of the two was used and why. Harney/Monroe are fetched
  concurrently (`concurrent.futures.ThreadPoolExecutor`) rather than sequentially — per explicit
  user observation that they were the slow leg next to Jesup's own much lighter Zarr-chunk fetch —
  with the requested USGS period sized to just cover the actual Jesup gap (1 day in the common
  fresh-reading case, widening up to 3 only during a real multi-day outage) instead of a flat 3
  days every call. Also carries the same a-Shell "execute long" progress-reporting convention as
  `flood_alert_standalone_long.py` (`report_progress`/`_report`, `progress <value>/1000 "<label>"`
  via `os.system`) at each fetch stage, though — unlike that file's ~80s Personal 2.0 run — nothing
  here is slow enough to need the background-thread/future-polling machinery, so a single `_report()`
  call around each step is enough.
- `hefs_parse.py` — standalone HEFS chart PNG parser (`fetch_hefs_points`, `fetch_flood_categories`,
  `interp_hefs`, `read_model_runtime`, raises `ParseError`). Importable on its own for any future
  use beyond the alert scripts (e.g. feeding the published fan chart real NWS uncertainty instead
  of the borrowed Personal 2.0 curve — not yet done).
- `hefs_runtime_templates.json` — **removed**. Held hand-verified bitmap→label pairs for the old
  exact-template-matching version of `hefs_parse.read_model_runtime`, superseded by real OCR
  (pytesseract/Tesseract) — see "Reading the HEFS chart's own runtime caption, take two: real OCR"
  above. Nothing references this file anymore.
- `check_resolution_gap.py` / `check_resolution_gap2.py` — quantified whether aggregating
  Harney/Monroe to 6-hour bins loses real sub-bin peak signal (vs. their native 15-minute USGS
  `iv` resolution). Found negligible (0.003-0.033 ft mean-vs-max gap within a bin, both Ian and
  Milton) — these are slow-responding lakes without sharp sub-6-hour peaks, so 6-hourly
  aggregation is not a meaningful error source. A negative result, kept for the record.
- `check_ian_instantaneous_peak.py` — navigated SJRWMD's Zarr chunk store directly to find Ian's
  true instantaneous Jesup peak (8.750 ft @ 2022-10-08 17:00 UTC, hourly resolution — Jesup's own
  telemetry is hourly, not 15-minute, unlike Harney/Monroe). Still below the 8.82 ft value the
  user recalled from memory; gap not fully explained — worth revisiting if a source for that
  number turns up.
- `check_storm_peaks_native.py` — generalizes the above to all 5 validated storms, and adds
  Harney/Monroe's true 15-minute USGS `iv` peaks for comparison. Confirms Jesup's hourly native
  resolution loses no real signal vs. this project's existing daily-aggregate `STORM_PEAKS` (all
  5 storms agree within ~0.01-0.1 ft). **Found a separate, much bigger thing**: there's an
  official NWS/USGS AHPS gauge directly on Lake Jesup (`LKJF1`, USGS 02234435, sitting exactly
  between Harney/GENF1 and Monroe/SNFF1 in the river chain — `api.water.noaa.gov/nwps/v1/gauges/
  LKJF1`) with its own published historic crest record, currently "out of service" for live data
  (which is presumably why this project uses SJRWMD telemetry instead). Its crests for the same
  5 storm dates ran ~0.85-1.14 ft higher than this project's SJRWMD-based peaks — **resolved
  below**, this was a datum artifact, not a real level difference.
- **Datum mystery solved** (`check_navd88_peaks.py`): USGS parameter code `63160` ("Stream water
  level elevation above NAVD 1988, in ft") exists for 02234435 (the Jesup outlet/LKJF1 gauge
  itself, 2010-10-01 onward, though no longer live now that the gauge is out of service),
  Harney (02234000, currently live), and Monroe (02234500, currently live) — alongside the usual
  `00065` ("Gage height, ft", relative to each station's own unlabeled local gage datum, which is
  what this whole project has always used for Harney/Monroe/the translation). Converting LKJF1's
  native-datum crests to NAVD88 via `63160` gives an **exact, constant -1.03 ft offset for every
  one of the 4 storms checked** (Irma, Ian, Nicole, Milton — Fay predates `63160`'s 2010 start):
  native crest minus 1.03 ft = NAVD88 crest, with no meaningful residual. And NAVD88-vs-this-
  project's-SJRWMD-peak is now tiny and sign-flipping (Irma -0.18, Ian +0.08, Nicole -0.13,
  Milton +0.01 ft) — consistent with ordinary measurement noise between two separate physical
  gauges, not a systematic gap. **Conclusion: SJRWMD's Jesup telemetry (what this project uses
  throughout) reports in NAVD88** (or something indistinguishable from it to within ~0.1 ft) —
  confirmed, not just inferred. This also resolves the earlier loose thread about the user's
  recalled Ian peak: **8.82 ft is exactly LKJF1's NAVD88-converted Ian crest** (8.82, from this
  check) — the user was recalling the correct, NAVD88-referenced official number; this project's
  own SJRWMD-based Ian figure (8.74-8.75 ft) is simply a different, independent gauge reading
  ~0.08 ft off, not a datum problem.

- **Full project migration to NAVD88** (user's explicit request, prompted by the NWS Jesup gauge
  going offline and needing to reconcile "which number is true" with only SJRWMD left). Every
  elevation in this project is now NAVD88, including Harney and Monroe:
  - **Feasibility confirmed first** (`check_hm_offset_stability.py`): native minus NAVD88 (via
    USGS parameter `63160`, confirmed live for both gauges) is an **exact, zero-variance constant**
    across all 15 years sampled, 2011-2026 — Harney 1.300 ft, Monroe 0.950 ft. A pure, lossless
    unit conversion, not a real relationship that could drift — meaning the full 28-year
    `00065`-based history could be reused via a conversion rather than refitting on only the
    NAVD88-labeled series (which would have meant losing 2008 TS Fay, predating `63160`'s 2010
    start).
  - **`fit_navd88_coefficients.py`** refits `BETA0`/`BETA_HARNEY`/`BETA_MONROE`/`BETA_INTERACTION`
    two ways as a built-in sanity check: first on NATIVE inputs (reproduces the old hardcoded
    constants bit-for-bit — confirms the script's data loading matches the original fit exactly),
    then on NAVD88-shifted inputs. New constants: `BETA0=-0.04355109920392117`,
    `BETA_HARNEY=0.2550947139173086`, `BETA_MONROE=0.6537913462343917`,
    `BETA_INTERACTION=0.00922870017682509` (unchanged — see why below). Train RMSE identical
    (0.155488 ft) — expected for a lossless reparametrization, not a new fit.
  - **The algebra matches the refit exactly** (also useful for understanding *why* this works):
    for `predict(h,m) = B0 + BH·h + BM·m + BI·h·m` with `h = h_navd + oH`, `m = m_navd + oM`,
    expanding gives `new_BH = BH + BI·oM`, `new_BM = BM + BI·oH`, `new_BI = BI` (unchanged — the
    interaction coefficient is invariant under additive shifts), `new_B0 = B0 + BH·oH + BM·oM +
    BI·oH·oM` — matches the refit's bit-for-bit reproduction above exactly, confirming the
    reparametrization is algebraically lossless, not just empirically close.

## Feeder-creek predictability (exploratory - no model built, just a feasibility check)

User asked whether predicting the height of Lake Jesup's three named tributary creeks would be
easy or hard. Identified via USGS site inventory (`check_feeder_creek_predictability.py`) as the
three named streams gauged closest to the lake: **Econlockhatchee River** near Chuluota
(02233500, 1935-2026 — by far the longest record in the whole project, predating even the Jesup
daily series), **Howell Creek** at Hwy 434 near Oviedo (02234344, 1999-2026), and **Soldier
Creek** near Longwood (02234384, 1972-2026). All three also have NWS/NWPS gauge pages (`ECCF1`,
`HOWF1`, `SCLF1` respectively, all under SERFC) — but **no active forecast product** on any of
them (`floodCategory: fcst_not_current`, 0 forecast points, no defined flood-category stages
either) — unlike Harney/Monroe, there's no official NWS guidance to translate here; any model
would have to be built from scratch (rainfall -> creek stage), the way Personal 2.0 already does
internally for Wekiva and basin rainfall.

**Measured, not guessed, via 2015-2026 daily discharge/gage-height + this project's own Jesup
daily series:**
- **All three are genuinely flashier than the lake** — flashiness index (sum of day-to-day change
  / sum of level above baseline) of 0.070-0.126 vs. Jesup's own 0.024, i.e. roughly 3-5x spikier.
  Biggest single-day rises seen: Econlockhatchee 7.01 ft, Soldier Creek 4.79 ft, Howell Creek
  3.62 ft — multi-foot swings within a single day that daily-mean data would blur the true peak
  timing/magnitude of, the same "resolution gap" problem this project already identified and
  dismissed as negligible for Harney/Monroe (`check_resolution_gap.py`) — except these smaller,
  faster-responding creek catchments are exactly the case where that gap would NOT be negligible.
- **Each creek gauge is substantially backwater-controlled by the lake itself, not independent**:
  same-day correlation between creek gage height and Jesup's own level is r=0.64-0.77 across all
  three (Econlockhatchee 0.735, Howell 0.640, Soldier 0.772) — these gauges sit near their mouths,
  close enough to the lake that a real chunk of what they read is just the lake pushing back up
  into the creek, not the creek's own upstream flow. This means naively predicting "creek height"
  from rainfall alone would be confounded by circularity (you'd partly be re-predicting the lake's
  own level, which is the actual quantity this project already forecasts) unless the model
  explicitly separates creek stage from the backwater component.
- **A genuine multi-day lagged signal also exists on top of the backwater effect**: the single
  best-correlating lag between creek level and Jesup's level is 3-5 days out (not day 0) for all
  three (Econlockhatchee r=0.780 @ 5 days, Soldier Creek r=0.788 @ 3 days, Howell r=0.683 @ 5 days)
  — consistent with this project's already-established multi-day basin response timescale, i.e.
  there IS real predictive signal here beyond the backwater artifact, just entangled with it.

**Verdict: harder than it looks, for two compounding reasons** — flashiness (daily resolution
loses real peak information these small catchments actually have) and backwater entanglement
(creek "height" near the mouth isn't a clean, independent signal — predicting it well either
requires separating out the lake's own contribution first, or accepting you're partly just
reforecasting the lake). Data availability itself is not a blocker (all three have decades of
clean daily record, NAVD88-convertible the same way Harney/Monroe are via parameter `63160` since
2010) — the difficulty is in what the signal actually represents, not in getting the numbers.

**First-pass model actually tried, Soldier Creek only** (`soldier_creek_rain_test.py`): OLS,
same `solve_linear`/`fit_ols` convention as the rest of this project, using only data already in
the repo (SFB/Sanford daily rain, already used as `LOCAL_STATION` for Jesup's own local-basin rain
in Personal 2.0). Features: today's level, 1-day trend, and a trailing rain sum (tried both 14-day
and 3-day windows — made essentially no difference). Honest out-of-sample backtest, not a training
fit: trained on 1996-2020, tested on 2021-2026 (includes Ian/Nicole 2022 and Milton 2024).

**Result: barely beats a naive "assume no change tomorrow" baseline, at every lead time tried.**

| lead | model RMSE | naive persistence RMSE | improvement | out-of-sample R² |
|---|---|---|---|---|
| 1 day | 0.289 ft | 0.291 ft | +1.0% | 0.896 |
| 3 days | 0.465 ft | 0.481 ft | +3.3% | 0.724 |
| 7 days | 0.621 ft | 0.658 ft | +5.6% | 0.509 |

The high R² at 1 day is almost entirely the persistence term doing the work (`lvl0` coefficient
0.85-0.96 across every lead tested) — the explicit rain coefficient is small and, suspiciously,
**consistently negative** (more rain -> predicted *lower* future level) at every lead and both
window lengths tried, which is physically backwards. That's a sign this particular feature isn't
capturing real signal, not that rain doesn't matter - most likely because (a) a flat daily/multi-
day rain **total** throws away exactly the burst/intensity information a flashy catchment like
this responds to (same lesson already learned the opposite way for Harney/Monroe's `burst_b`/
`burst_l` features in Personal 2.0 - those exist precisely because a plain trailing sum wasn't
enough there either), and (b) single-station point rain doesn't capture the backwater-from-the-
lake component already identified above, which a rain feature can't address by construction.
**Conclusion**: this first pass essentially confirms the harder-than-it-looks verdict empirically,
not just correlationally - a real improvement would need burst/short-window rain features (this
project already has the code pattern for this, just not pointed at Soldier Creek) and/or explicitly
modeling out the backwater component first, neither of which has been attempted yet.

**Follow-up: does a real soil-dryness index help?** (`soldier_creek_pdsi_test.py`) — user had seen
a social-media claim that soil dryness is a major factor in rain becoming runoff vs. being
absorbed (a real, well-established hydrology concept - it's the basis of the SCS Curve Number
method's antecedent-moisture-condition adjustment), and asked whether adding it actually helps
these models. Tested with a real measure, not a rainfall-sum proxy: NOAA NCEI's monthly Palmer
Drought Severity Index for FL Climate Division 03 (North Central - covers Seminole County),
added to the same Soldier Creek backtest harness above (same train/test split, same OLS
convention). Three feature sets compared head-to-head:

| lead | A: level+trend+rain14 | B: + PDSI | C: + PDSI + rain×PDSI interaction |
|---|---|---|---|
| 1 day | +1.1% vs. naive | +1.2% | +1.2% |
| 3 days | +3.6% | +3.8% | +3.8% |
| 7 days | +6.0% | +6.6% | +6.5% |

**Verdict: no meaningful improvement.** Adding PDSI buys at most 0.6 percentage points of
improvement over the naive baseline, at any lead tested - likely not distinguishable from noise.
The interaction term (rain mattering more when already wet) doesn't help further, and actually
makes 7-day slightly worse than PDSI alone. More tellingly, **PDSI's own coefficient is
consistently wrong-signed** (−0.0013 to −0.0258 at every lead) - wetter conditions (higher PDSI)
predicting a *lower* future level, backwards from the real mechanism - the same red flag already
seen with the plain rain14 coefficient in the test above. Likely explanations, not mutually
exclusive: (1) today's actual level + its recent trend already implicitly encode most of "how
saturated is everything" - there's little independent information left for a separate antecedent-
moisture term to add; (2) PDSI is monthly and regional (one number for a multi-county climate
division) - too coarse in both time and space to usefully refine a daily, local creek-level model;
(3) this basin's response is already established elsewhere in this project as dominated by multi-
day basin-wide accumulation and lake backwater dynamics rather than classic fast surface-runoff
generation, which is the specific mechanism antecedent soil moisture most directly governs - so
the claim may well be true in general hydrology without being the missing piece for *this*
particular basin's models.

**Same question, tested on the actual river/lake gauges instead** (`pdsi_interaction_test.py`):
does PDSI blunt or enhance the INITIAL rain hit on Harney, Monroe, and Jesup themselves? Model:
`level(t+lead) = b0 + b1*level(t) + b2*trend + b3*rain3 + b4*PDSI + b5*(rain3*PDSI)` - `b5`'s sign
is the direct answer (positive = dry soil blunts the hit, the classic mechanism; negative = dry
soil enhances it). Deliberately used a **3-day** rain window here, not Soldier Creek's 14-day one
— a 3-day window actually captures "the initial hit" instead of smoothing it away, which may be
part of why this test found something the Soldier Creek one didn't. Harney/Monroe use this
project's own established upper-basin rain aggregate (MLB/VRB/XMR, weighted 0.3/0.5/0.2, same as
`predict_jesup_crest.py`'s rainfall-informed path); Jesup uses its own local SFB rain. Same
train-1996-2020/test-2021-2026 discipline.

**Result: consistently right-signed in all six tests** (Harney and Monroe at 1-day and 3-day lead,
Jesup at 1-day and 3-day lead) - every single one says dry soil blunts the hit, not one
contradicting case. Effective rain sensitivity (rain coefficient + interaction×PDSI) roughly
**doubles** going from dry antecedent conditions (PDSI≈-3) to wet (PDSI≈+3), fairly consistently
across all three targets and both leads (ratios 1.4x-2.4x). That consistency across six
independent fits is itself evidence this is a real effect, not a fluke - contrast with the
Soldier Creek PDSI coefficient, which was wrong-signed in every variant tried.

**But overall RMSE still barely moves** (same pattern as Soldier Creek) - most days sit near
PDSI's climatological middle, where the effect is small, so the 2x swing only shows up at the
genuine wet/dry extremes and a whole-dataset RMSE number doesn't highlight it. **Conclusion:**
soil dryness doesn't make these models meaningfully more *accurate* in aggregate, but it does
explain *why* - the same rainfall produces a measurably different initial bump depending on how
saturated the basin already was, and that effect is real and consistently signed, just not large
enough across the whole record to move the overall error number much. Worth revisiting if this
project ever specifically needs to explain an unusually large or small response to a particular
storm, rather than as a blanket feature to add to every forecast.

**Revisited exactly that, for Ian specifically** - the "worth revisiting" case above arrived:
Ian's Harney/Monroe rise was undershot by both the ordinary and storm-regime forecasts even with
the bias-decay fix in place (see "live_bias() isn't persistent" section below), so checked whether
unusually wet antecedent soil - which this project's own data confirms roughly DOUBLES rain
sensitivity - could be part of why. `data_store.pdsi_fl03()`, August 2022 (the last month
genuinely prior to Ian's Sept 28 landfall - September's own PDSI is contaminated by Ian's own
rain, so using it would be circular): **-0.78**, against a full-record mean of -0.22 and stdev of
2.10 - about 0.27 standard deviations dry, nowhere near either extreme (±3) where the established
effect actually matters. **Clean negative result**: Ian's antecedent soil conditions were
unremarkable, so the undershoot isn't a soil-moisture-amplification story. Consistent with the
already-established explanation (future 1-day local rain was at the 99.7th+ percentile of the
entire 2008-2026 record) - the extremity lived entirely in the rain volume itself, not in how
efficiently that rain converted to runoff. PDSI remains real-but-small in aggregate, and this is
the second independent check (after the basin-shape investigation) to come back negative when
applied to this project's single most extreme error case specifically.

**Third idea chased the same way, also negative**: a rainfall RATE-OF-CHANGE/acceleration feature
(`test_rain_acceleration.py`) - distinct from `late_window_rain` (rain landing late in the window)
- motivated by Harney/Monroe's trend sitting completely flat right up until Ian's onset. Added as
an extra feature (last-24h rain total minus the prior-24h total, both basin and local) alongside
the existing featset at K=4, tested on the full 2022 holdout, not just Ian. Result: makes things
marginally WORSE across the board (RAPID max 17.2->17.4 in, RAPID mean 2.1->2.2 in, NORMAL mean
0.34->0.35 in). Makes sense on reflection, same root cause as the other two negatives: this
project's future-rain features (`future_sum`, capped at the real QPF horizon - see module
docstring's "rain leakage" fix) already give the model the true forecast rain MAGNITUDE before the
target time arrives; Ian's problem was never "the model didn't know rain was coming," it's that a
linear coefficient fit on the other 99.7% of the record can't correctly extrapolate to a value
that far outside its training range, regardless of which transform of "how much rain" is fed in
(already shown directly for quadratic/hinge terms above). An acceleration feature is just another
reparameterization of the same magnitude information, so it hits the same wall - and the fit cost
of one more correlated feature pushed every metric slightly the wrong way instead.

**Summary of the three ideas chased, in priority order, after the bias-decay fix shipped**: (1)
bias-decay - real mechanism, real fix, shipped (see section above); (2) PDSI for Ian specifically -
clean negative, antecedent conditions were unremarkable; (3) rain acceleration - clean negative,
redundant with information the model already has. The remaining single-worst-case residual (Ian's
undershoot at the exact moment of onset) is confirmed, independently, three separate ways now to
be a genuine out-of-training-distribution extrapolation limit on one historically unprecedented
event - not a missing feature, not a missing antecedent-condition signal, not a missing timing
signal. Further incremental feature engineering on this same linear-regression paradigm is
unlikely to close it; closing it further would need a fundamentally different approach (e.g. a
nonlinear model class, or explicitly modeling the extreme tail separately) rather than another
feature added to the existing OLS featset.

## Second round of ideas, after the user asked "what are we missing" again

Five more candidates, chased in priority order:

**(1) Re-test the continuous day-1 blend, now that bias-decay shipped** - the earlier rejection
(regressed vs the binary switch) predates bias-decay, which changed the whole error landscape.
`test_continuous_blend_day1_v2.py`: still rejected, same shape as before - continuous trades a
much worse rapid-max (17.2->21.3 in) for a trivial normal-mean gain (0.34->0.32 in). Confirmed,
not just assumed, that the earlier call still holds.

**(2) Regime-conditional bias-decay half-life** (fast decay in storm regime, slow/persistent in
ordinary conditions, instead of one flat 8-day half-life everywhere) - `test_regime_conditional_
decay.py` swept several (storm_hl, ordinary_hl) combos. Mixed, not a clear win: helps rapid-MEAN
at short horizons and rapid-max at long horizons, but normal-mean (which has an explicit target)
gets slightly worse almost everywhere, and day-1 rapid-max gets worse too. By the metrics that
actually have stated targets, the flat 8-day half-life already shipped is at least as good.
Not adopted.

**(3) Re-sweep BLEND_LOW/BLEND_HIGH (the biggest win of this round) - SHIPPED.** These thresholds
(previously 1.0/2.5 ft) were tuned before bias-decay existed, against an error surface that no
longer applies. `test_blend_thresholds_resweep.py` found the rapid-side metrics (max AND mean)
PLATEAU completely once BLEND_HIGH drops below ~0.5 ft - shrinking the thresholds further does
nothing more for rapid error, while normal-day error keeps gradually getting worse with no further
benefit. **BLEND_LOW=0.1, BLEND_HIGH=0.5** sits right at that plateau's edge - the best point with
no wasted normal-day cost. This is NOT "always use storm coefficients": normal-day severity
routinely sits well under even this much lower floor, so the hybrid still meaningfully
discriminates regimes, just at a smaller severity scale than the original 1.0/2.5 sweep assumed.

Full 2022 holdout, before -> after (days 2-8; day 1 is untouched - it uses the separate binary
switch, not this parameter):

| day | rapid max (in) | normal mean (in) |
|---|---|---|
| 2 | 24.0 -> **20.0** | 0.60 -> 0.63 |
| 3 | 24.5 -> **20.7** | 0.85 -> 0.89 |
| 4 | 24.4 -> **20.8** | 1.11 -> 1.17 |
| 5 | 24.3 -> **20.1** | 1.37 -> 1.46 |
| 6 | 25.2 -> **21.3** | 1.63 -> 1.75 |
| 7 | 25.0 -> **20.5** | 1.88 -> 2.03 |
| 8 | 28.4 -> **25.0** | 2.11 -> 2.25 |

3.4-4.5 in cut off rapid-rise MAX error at every single day 2-8, for a modest, gradually-growing
normal-day cost (+0.03 to +0.14 in) - exactly the trade the user's own stated priorities favor
(explicit target is on rapid-rise MAX and normal-day MEAN; the user has separately said they're
more tolerant of error at longer horizons). Shipped to `backtest_personal2.py` and
`predict_jesup_personal2.py`.

**(4) Out-of-training-envelope flag - SHIPPED, as a confidence signal, not a point-forecast fix.**
Since Ian's onset-moment undershoot is now confirmed three independent ways (bias-decay, PDSI,
rain-acceleration) to be a genuine out-of-training-distribution extrapolation limit rather than a
fixable feature gap, the highest-value remaining lever is honest uncertainty communication, not
another accuracy attempt. `test_envelope_flag.py`: flagging whenever live forecast rain (basin or
local) exceeds the max ever seen in training AT THAT LEAD TIME correctly identifies Ian's onset
window (3 of its 6-hourly issue times) with **zero false positives across 1,381 normal-day
samples** in the 2022 holdout. Baked per-lead-time training maxima via `bake_rain_envelope.py`
(`TRAIN_FRB_MAX`/`TRAIN_FRL_MAX`, k=1..32) and wired into `personal2_forecast()` - prints an
explicit warning naming which lead times are extrapolating beyond the model's validated range,
without touching the point forecast itself. Verified live (no false alarm on the actual current
gentle/ordinary event, consistent with that event not resembling Ian - see below).

**(5) NWS ensemble spread as a live input signal** - the user asked specifically how the model
compares against the NWS ensemble "at this point." A full historical backtest of ensemble spread
as a FEATURE isn't feasible: NOAA's HEFS chart archive doesn't retain enough history to re-fetch
ensemble data for ~1,600 individual past issue times across the 2022 holdout. Scoped down to what
real data supports: (a) the harness's own existing named-storm comparison (`backtest_personal2.py`
`__main__`) already gives a clean historical answer - Personal 2.0 (independent, no NWS input)
beats the pure NWS-translated path (Personal 1.0) by a wide margin on the same 5 named storms,
mean|miss| **0.167 ft vs 0.489 ft** (lead times differ slightly, 8 vs 9 days, but the gap is far
too large for that to explain it), and general RMSE 0.260 ft vs 0.396 ft; (b) a live snapshot
comparison (today's actual HEFS percentiles vs Personal 2.0's current trajectory, both in
`fan_chart_data.json`) shows the two agree on DIRECTION (both receding) but diverge on magnitude -
Personal 2.0 predicts a faster/deeper recession, drifting outside NWS's own 90% band by day 7.
Can't yet say which is more correct (the event is still unfolding), but worth watching. Using
ensemble SPREAD specifically as a regime-detection input (rather than this after-the-fact
comparison) remains untested and would need either a live-only forward test or a much smaller
historical sample where archived HEFS charts are actually available.

**Is the current event (peaking ~Dec 1 2026) similar to Ian, and does that help?** Checked
directly via `data_store.harney_series()`: Harney rose at roughly **1.2-1.4 ft/day** at its
sharpest point this event (Nov 19-21), cresting smoothly and receding gently at just -0.04 to
-0.10 ft/day through Dec 4 - no sharp swings anywhere. Ian, by contrast, rose at roughly **2-3
ft/day** at its sharpest point (a multi-foot jump within 18-24 hours) with an equally sharp
recession. Despite reaching a comparable-or-higher final stage, the current event's DYNAMICS are
much gentler - closer to Fay's documented "slow extended soaker" profile than Ian's hurricane
spike. Confirms the out-of-envelope flag correctly stayed silent on this event (no false alarm)
and means an Ian-based analog correction would not have been the right tool here even if one had
been built - a slower historical event would be the correct analog, not Ian.

## Found but NOT YET SHIPPED: jesup_translate itself has real, validated room to improve - a naive swap doesn't clean up end to end, needs joint re-tuning

User asked two things directly: what's left to tighten rapid-rise error, and is there improvement
to be squeezed from the Harney/Monroe->Jesup translate formula itself (not just the forecasting
of Harney/Monroe). The second question turned up something real.

**The translate formula's own documented +1.06 in persistent same-day bias was never actually
investigated for WHY it exists** - the live bias anchor was added to correct for it at prediction
time, but the formula itself was never revisited. `check_translate_refit_v2.py`: refitting
`jesup_translate` (currently baked `JB0/JBH/JBM/JBI`) on the FULL available data, using the EXACT
convention the live pipeline actually applies it under (6-hourly instantaneous Harney/Monroe vs.
same-day Jesup, matching `live_bias()`'s own convention) - not the once-daily-row convention a
first, naive refit attempt used (which reproduced the current coefficients almost exactly and
found nothing wrong) - eliminates the +1.06 in bias entirely (-> 0.00 in) and cuts RMSE by **35%**
(0.1377 -> 0.0895 ft). The refit coefficients are substantially DIFFERENT from the baked ones
(BH: 0.246->0.161, BM: 0.642->0.850, BI: 0.0092->0.0021), not a tiny nudge - strong evidence the
current baked formula was originally fit on a different data convention (likely once-daily
readings) than the 6-hourly-instantaneous convention it's actually evaluated and applied against
in this project's own live pipeline.

**Validated out-of-sample, not just in-sample overfitting** (`check_translate_refit_holdout.py`):
refit on `TRAIN_2022_EXCLUDED` only, tested on 2022 alone (the project's standard holdout) - mean
bias +1.19 in -> -0.29 in, RMSE 0.1359 -> 0.1032 ft (24% reduction) on genuinely held-out data.
This is real, not spurious.

**But a naive end-to-end swap doesn't cleanly help** (`test_translate_refit_e2e.py`: monkey-patch
just the translate coefficients, leave bias-decay half-life=8.0 and BLEND_LOW/HIGH=0.1/0.5
unchanged, rerun the full day-by-day metrics): rapid-max improves modestly at every horizon (e.g.
day7: 20.5->19.8 in) but normal-mean gets substantially WORSE, growing from +0.06 in at day 1 to
+0.29 in at day 8. Likely explanation: `BIAS_HALF_LIFE_DAYS` and `BLEND_LOW`/`BLEND_HIGH` were
both specifically tuned around the OLD formula's error characteristics - changing the formula
changes the whole downstream error landscape, so the surrounding hyperparameters almost certainly
need joint re-tuning alongside it, not a drop-in swap with everything else held fixed. **Not yet
done** - would mean re-sweeping bias-decay half-life and blend thresholds again, together, against
the new formula, which is a substantial additional compute investment on top of everything already
swept this session. Flagging this as a confirmed, validated opportunity with a concrete next step,
not something to ship as-is.

**What's actually left for the rapid-rise residual specifically** (beyond the joint re-tune
above, which would help broadly, not just this one case): the Ian onset-moment undershoot itself
is closed as "more features on the current linear-regression paradigm won't fix it" (3 independent
negative checks). Genuinely different-in-kind options that remain untried: (1) switch to an
analog/nearest-neighbor prediction (this project already has bend-aware analog matching built
for a different predictor) specifically when the out-of-envelope flag fires, instead of trusting
the linear extrapolation; (2) an asymmetric or quantile loss that specifically penalizes
under-predicting a crest, rather than OLS's symmetric squared-error objective; (3) a hard split
between ordinary/storm regime fits (two genuinely separate models) rather than the current
magnitude-weighted single fit, which still lets ordinary data pull the "storm" coefficients
toward normal behavior. All three are bigger architectural changes than anything tried this
session, not incremental features - and single-event (Ian) extremity limits how confidently any
of them could be validated given how few comparably extreme events exist in the record.

## Joint re-tune attempted, concluded NOT worth shipping - the translate formula's static improvement doesn't propagate to forecasting accuracy

Followed through on the "confirmed opportunity, needs joint re-tuning" flag above
(`joint_retune_harness.py`, coordinate descent: translate formula fixed, sweep bias-decay
half-life, then sweep blend thresholds with that half-life fixed).

**Stage 1 (half-life) gave a genuinely clean result**: with the new, bias-fixed translate
formula, the optimal half-life INVERTS from the old formula's 8.0 days to effectively **no decay
at all** (`None` ties or beats every tested half-life 1-64 days on every single metric). This
makes complete sense: the old formula's bias was a large, quickly-decaying artificial spike (the
+1.06 in structural offset) riding on top of genuine transient drift; once that structural offset
is fixed at the source, what's left behaves like ordinary persistent bias again, so the original
bias-anchor-fix rationale (hold it constant) applies cleanly, no decay needed.

**Stage 2 (blend thresholds) found the already-shipped 0.1/0.5 remains optimal** even under the
new formula - re-sweeping (0.05-1.0, 0.25-2.5) found nothing better; 0.1/0.5 still sits right at
the rapid-max plateau's edge, unchanged.

**But the fully joint-retuned system (new formula + half_life=None + blend=0.1/0.5) still loses
to the currently-shipped system on normal-mean, at every single horizon including day 1** (your
highest-priority horizon): rapid-max improves modestly everywhere (0.1-0.6 in), but normal-mean
gets WORSE everywhere (day 1: 0.34->0.38 in, day 8: 2.25->2.42 in, growing with lead time). This
isn't a tuning failure - it's as good as this formula can be made to perform end to end, and it's
still a net loss against the current system by the metrics with actual stated targets.

**Why the static 24%-RMSE win doesn't propagate, investigated directly, not just hand-waved: a
first hypothesis (Monroe's own forecast is noisier than Harney's, so the new formula's much
heavier Monroe weighting - 0.856 vs 0.642 - amplifies more uncertainty) was tested and
DISPROVEN** (`check_hm_forecast_accuracy.py`): Monroe's own k-day-ahead forecast is consistently
MORE accurate than Harney's at every horizon tested (day 8: Harney RMSE=0.423 ft vs Monroe
RMSE=0.317 ft), the opposite of what that hypothesis needed. The real mechanism remains
unconfirmed - plausibly some other interaction between the formula's fitted sensitivities and how
Harney/Monroe's forecast ERRORS (not just their noise magnitude) are structured or correlated at
various lead times - but the empirical conclusion holds regardless of a full mechanistic
explanation.

**Also tried and clearly rejected: a hybrid split** (`joint_retune_hybrid.py` - new formula for
`live_bias()` only, since it's always applied to TRUE same-day values where the new formula
genuinely wins, keeping the OLD formula for the actual k-ahead translation). This was WORSE than
either pure option (day 1 normal-mean jumps to 1.37-1.40 in, far worse than both 0.34 and 0.38).
Lesson: the bias anchor and the main translation must use the SAME formula - computing "how far
off is formula A right now" and then applying that correction on top of formula B's own
predictions measures the wrong gap entirely, worse than being consistently wrong with either
formula alone.

**Conclusion: this translate-formula investigation is now closed as a real, validated, but
ultimately not-worth-shipping finding.** The formula genuinely has a fixable same-day bias and a
genuinely better static fit is achievable - this isn't in question. But "better at predicting
Jesup from TRUE, perfectly-known Harney/Monroe values" and "better at predicting Jesup from
FORECASTED Harney/Monroe values with their own uncertainty" are different objectives, and this
project's actual job is the second one. The currently-shipped formula/hyperparameters remain in
place, unchanged.

## User's refinement of idea #3 (hard regime split): look for a bend in accuracy at a MODERATE rainfall threshold, not just Ian - found a REAL one, with a genuine but bounded win

Original concern with idea #3 was statistical power: only one truly extreme event (Ian) exists in
the record, so a storm-only fit would have little to calibrate against. User's refinement: maybe
there's an observable bend in accuracy well below Ian's extremity, with real population behind it.

**Confirmed directly** (`find_rain_accuracy_bend.py`, `bend_threshold_by_day.py`): binning the
ORDINARY-ONLY model's error (no regime blending at all) by total forecast rain volume
(`future_sum` basin+local) reveals a genuine, non-Ian-exclusive bend at days 2-8:
**~12-15 in for days 2-4, shifting to ~15-18 in for days 5-8** (longer windows need more
accumulated rain for the same severity - a physically sensible shift, not noise). Mean|err|
roughly doubles right at this threshold, with reasonable sample sizes (n=16-92 depending on day/
bucket) either side of it. `check_bend_event_diversity.py` confirmed this bend is populated by
**genuine diversity, not Ian in disguise** - the 12-15in bucket at k=16 spans 10 distinct storms
across 2008, 2009, 2011, 2017 (Irma), 2018, 2022 (Ian), 2024 (Milton), and 2026. Day 1 doesn't
have enough extreme samples to characterize reliably on its own (a 1-day window rarely
accumulates this much rain) and keeps its existing separate onset detector unchanged.

**Built and tested a genuine hard split** (`test_rain_volume_regime.py`): unweighted OLS fit ONLY
on the rain-volume-defined subset (not magnitude-weighting everything together, a real
architectural difference from the current shipped approach), with rain volume itself (not H/M
predicted delta) as the live trigger, ramped continuously across the threshold rather than a hard
discontinuity. Result, days 2-8 vs the current shipped H/M-severity blend:

| day | rapid max: current -> rain-vol split | normal mean: current -> rain-vol split |
|---|---|---|
| 2 | 20.0 -> 20.9 (worse) | 0.63 -> 0.60 (better) |
| 3 | 20.7 -> **19.8** (better) | 0.89 -> 0.85 (better) |
| 4 | 20.8 -> **16.9** (much better) | 1.17 -> 1.11 (better) |
| 5 | 20.1 -> 24.3 (worse) | 1.46 -> 1.37 (better) |
| 6 | 21.3 -> 26.7 (worse) | 1.75 -> 1.63 (better) |
| 7 | 20.5 -> 34.5 (MUCH worse) | 2.03 -> 1.88 (better) |
| 8 | 25.0 -> 36.0 (MUCH worse) | 2.25 -> 2.10 (better) |

**Normal-mean improves at every single day** - a clean, consistent win on a stated-target metric.
Rapid-max is genuinely, substantially better at days 3-4 (the stated-target metric, at the
threshold's most data-rich range) but catastrophically worse at days 5-8.

**Diagnosed the day 5-8 blowup directly, not hand-waved** (`diagnose_rainvol_blowup.py`): the
hard-split population's own fitted coefficients show the classic small-sample-leverage signature -
the trend-term coefficient at k=32 is -4.6955, wildly out of line with -0.26 and 0.39 at
neighboring k=24/16, despite 200 training samples. Tried the obvious fix (a reduced, less-
collinear feature set - just v/trend/frb/frl/wf/sf, dropping burst/late-window terms): did NOT
fix it (day 8 rapid-max actually got slightly WORSE, 36.0->38.6). This rules out collinearity as
the root cause - it's more fundamental: a small, rain-selected sample (125-200 points) containing
a few genuinely extreme targets (Ian chief among them) makes plain OLS highly sensitive to those
few points' leverage, regardless of feature-set size. Not something a simple feature reduction
fixes; would need real safeguards (robust/trimmed regression, or far more extreme-event data) to
use safely at the longer horizons.

**Recommendation: scope this to days 3-4 only**, where the win is substantial, real, and not
riding on an unstable fit - keep the current H/M-severity blend for days 2, 5-8 (and day 1,
unchanged throughout). Day 2 itself is a wash (rapid-max 20.0->20.9, slightly worse; normal-mean
slightly better) - not clearly worth switching either way. This is the user's hypothesis
substantially VALIDATED, with the scope honestly bounded by where the data can support it safely -
not shipped yet, pending confirmation this scoped version is what to ship.

User correctly rejected shipping it anyway: "there is no physical reason for those random days to
work better" - picking days 3-4 specifically because they looked best on this one 2022 holdout,
with no mechanism explaining why 2/5/6/7/8 wouldn't ALSO benefit, is model-selection-on-the-test-
set dressed up as a scoped recommendation. Idea #3 closes here: real phenomenon, confirmed
diverse population, but no principled way to ship a hard split given the instability at longer
horizons - not something to force through by cherry-picking the days that happen to look good.

## Found and fixed: the real bug behind stale backtest data, plus a genuine per-storm peak-accuracy answer

User asked "where do we stand predicting each storm's peak from 1-8 days out" - a direct,
per-storm, per-lead-day question the bucketed rapid/normal tables used throughout this session
don't actually answer. Building it (`peak_accuracy_by_lead.py`, reusing this project's own
`events`/`peak_dates` convention from `backtest_personal2.py`'s `__main__`) surfaced a real,
previously-undiagnosed bug, exactly matching what the user suspected: "the data system is
supposed to save it... fix whatever bug is causing emails not to save date[a] in the data system."

**The bug, found and fixed**: NOT a live-pipeline failure - `harney_series()`/`monroe_series()`/
`jesup_with_fallback()` were already correctly current (confirmed live through Dec 4-5) every time
this was checked. The actual gap: `jesup_harney_daily()`/`harney_daily()`/`monroe_daily()` instead
read straight from STATIC files (`jesup_harney_merged.csv`, `monroe_dv.rdb`) baked once, long ago,
with zero connection to the live pipeline - nothing had ever extended them since, and
`backtest_personal2.py`'s own `harney`/`monroe`/`jesup_daily`/`mlb`/`vrb`/`xmr`/`sfb`/`wekiva`/
`mayport_surge` all loaded from equally-static root-level JSON snapshots the same way. A `{date:
value}` or `{datetime: value}` dict with thousands of historical rows looks completely valid even
when nothing current has ever been added - no error, no warning, just silent staleness (confirmed:
these stopped Nov 20-22 2026 while the live cache was weeks ahead).

**Fixed at the source, not just patched for one script**: `jesup_harney_daily()`/`harney_daily()`/
`monroe_daily()` in `data_store.py` now seed once from their static files (deep history, free -
a local read) and self-extend live past wherever the static file stops - `harney_daily()`/
`monroe_daily()` via a new `_fetch_usgs_dv()` (USGS's daily-value service, same JSON convention as
the existing `_fetch_usgs_iv()`), `jesup_harney_daily()` via `jesup_with_fallback()`'s own real/
estimated series (daily mean) - so a current SJRWMD gauge outage gets the SAME gauge-offline-
estimate-from-the-other-lakes treatment used everywhere else in this project, per explicit user
request, rather than leaving a gap. `backtest_personal2.py` now calls these (plus the equivalent
live extension for harney/monroe 6h, mlb/vrb/xmr/sfb rain, wekiva, and mayport surge, reusing
`predict_jesup_personal2.py`'s own already-data_store-backed live fetchers rather than
re-implementing a third copy) immediately after loading its static files - the harness fixes
itself on every import now, with no separate refresh step to remember.

**A real bug caught in my OWN fix while building it, not hand-waved**: the first version of the
mlb/vrb/xmr/sfb/wekiva/mayport-surge extension computed `if dt > max(target): target[dt] = v`
inside a loop that was ALSO mutating `target` on that same line - recomputing `max(target)` fresh
every iteration while simultaneously growing it means that once one later timestamp gets inserted
first (dict iteration order isn't chronological), every earlier still-pending timestamp fails the
bound check and gets silently skipped, leaving new gaps baked into the very fix meant to close
them. Caught via `scan_cache_gaps.py` (written to check every `cache/series/*.json` file for
internal holes generally, not just this one) finding a genuine Nov 22-28 hole in the live wekiva
cache. Fixed by freezing the bound once before the loop starts, same safe two-phase pattern the
harney/monroe extension already used correctly.

**That specific hole, once found, turned out to be real** (confirmed directly against raw USGS
data - 768 genuine 15-min readings exist for that week, no gauge outage), caused by a design
mismatch rather than a fetch failure: `usgs_iv_6h_02235000_00060`'s cache was built for
`predict_jesup_personal2.py`'s own live, short-trailing-window needs (`days=3`) and never had deep
history to begin with - extending `backtest_personal2.py`'s own deep-history `wekiva` dict from it
necessarily left the gap between the static file's last point and this thin cache's first point.
Patched directly (`patch_wekiva_gap.py`) by fetching the missing week from USGS and writing it
straight into the persisted cache file, fixed for every future reader, not just this session.

**The actual answer, now computed correctly** (per-storm `exclude_window_for` exclusion, NOT the
blanket `TRAIN_2022_EXCLUDED` - a first version of this script used the latter and left Fay/Irma/
Milton's own storm fit on data that includes that very storm, an in-sample leak caught and fixed
before trusting these numbers):

| day | TS Fay | Irma | Ian | Nicole | Milton | 2026 event |
|---|---|---|---|---|---|---|
| 1 | n/a | -0.0in | -0.1in | -2.9in | +0.5in | -0.1in |
| 2 | n/a | +0.8in | -0.3in | -3.2in | +1.0in | +1.4in |
| 3 | n/a | +0.7in | +0.3in | -1.6in | +1.3in | +2.8in |
| 4 | n/a | +1.2in | -0.5in | -1.1in | +1.0in | +3.5in |
| 5 | n/a | +0.2in | n/a | -1.3in | +0.4in | +3.2in |
| 6 | n/a | +0.2in | n/a | -2.4in | -2.3in | +7.2in |
| 7 | -3.6in | +1.6in | n/a | -2.8in | -14.0in | +10.4in |
| 8 | -5.3in | +2.2in | -3.6in | -2.4in | +2.1in | +10.8in |

(peaks: Fay 7.52ft, Irma 7.00ft, Ian 8.74ft, Nicole 6.30ft, Milton 6.75ft, 2026 event 9.21ft;
`n/a` = data gap in the historical archive at that lead time, not a model failure)

Reconciles something important about every "16-28in miss" quoted all session for Ian: Ian itself
is actually GOOD here (0.1-0.6in at every lead with data) - those catastrophic misses were
concentrated at specific mid-event issue times (the onset moment, or the post-crest recession),
not "from N days before the true crest, how close was the predicted crest value." Different
question, much better answer. Nicole is a persistent, standing weak spot at EVERY lead time
(worst at the SHORTEST lead, -2.9 to -3.2in at days 1-2, not growing with distance the way normal
forecast uncertainty would) - not yet separately diagnosed. Milton has one sharp, isolated day-7
outlier (-14.0in, clean at every other lead) worth its own look. The 2026 event (a slow, gentle
soaker - confirmed earlier not to resemble Ian's dynamics) shows a real, growing UNDERSHOOT with
lead time, reaching +10.4 to +10.8in at 7-8 days out - a genuine, substantial miss pattern for
this specific event, now rigorously confirmed (not an in-sample artifact) and worth its own
dedicated investigation alongside Nicole's and Milton's.

**Follow-up (user: "the production system has no n/a - it uses estimated height when the meter is
offline, please do the same for this table"):** the `n/a`s traced to Harney specifically (not
Jesup) - genuine historical gauge gaps, confirmed directly against raw USGS data (2008-08-28 04:30
to 2008-09-02 05:00 right before TS Fay's own peak; a similar gap around Ian's 2022-10-01/02).
First checked whether these corrupted anything: they didn't - `fit_ahead`/`predict_ahead` already
skip a missing value (`if v is None: continue`) rather than using a wrong one, so the only effect
was a few specific samples silently absent from training and from this table, never a wrong
number. Fixed for real architectural parity with `jesup_with_fallback()`: when Harney (or Monroe)
is missing at a timestamp where the OTHER lake's real reading and that day's real Jesup level are
both available, estimate it via `predict_jesup_crest.invert_harney()`/`invert_monroe()` - the
algebraic inverse of the same translate formula, the same cross-lake-estimate mechanism Jesup's
own fallback already uses, just applied in the other direction.

Complete table, no `n/a`s:

| day | TS Fay | Irma | Ian | Nicole | Milton | 2026 event |
|---|---|---|---|---|---|---|
| 1 | -2.3in | -0.9in | -1.6in | -3.2in | -1.4in | -0.7in |
| 2 | -0.5in | +0.4in | -1.1in | -3.8in | +0.1in | +1.3in |
| 3 | -1.3in | -0.0in | -0.8in | -1.9in | -0.0in | +2.7in |
| 4 | -2.0in | +0.2in | -2.0in | -1.5in | -1.0in | +3.4in |
| 5 | -2.6in | -1.1in | -1.2in | -1.8in | -1.2in | +3.1in |
| 6 | -2.8in | -1.7in | +3.9in | -2.9in | -2.2in | +7.3in |
| 7 | -4.7in | -0.7in | +4.0in | -3.3in | -13.9in | +10.9in |
| 8 | -6.3in | +0.3in | +1.0in | -2.6in | +2.7in | +12.0in |

Not just cosmetic - filling the gaps revealed two genuinely new things: **TS Fay has a complete
row for the first time** (previously invisible at days 1-6), showing a clean, textbook undershoot
growing steadily with lead time (-2.3 -> -6.3in) - a believable forecast-uncertainty curve, unlike
Nicole's. **Ian's days 6-7 are revealed** (previously hidden by its own gap) and look different in
character from days 1-4 - a mild undershoot rather than the overshoot at day 8. Every other value
also shifted slightly even where data wasn't missing (expected - filling the gaps added real
training samples, shifting the fit coefficients a bit, same drift already noted elsewhere in this
file from a growing training window).
    BI·oH·oM`. Verified to 8+ decimal places against the direct refit.
  - **Personal 2.0's `HARNEY_BETA`/`MONROE_BETA` (and Personal 1.0's own `--rainfall-forecast`
    staged `HARNEY_BETA`/`MONROE_BETA`) needed NO re-baking at all** — their formulas predict each
    gauge's own future stage from its own native-datum history/rain/Wekiva/surge features, with
    *no cross-term with the other gauge*. For a formula with no cross-term, "predict native from
    native inputs" and "subtract a fixed constant from the output" are exactly equivalent to
    "predict NAVD88 from NAVD88 inputs" — confirmed by also deriving it algebraically. So instead
    of touching any of the ~15 baked coefficient dicts (`baked_coefficients.py`,
    `baked_personal2_coefficients.py` — both files are untouched by this migration), every
    production consumer just subtracts `HARNEY_NAVD88_OFFSET`/`MONROE_NAVD88_OFFSET` from the
    *final* `h_k`/`m_k` output right before it's handed to `predict()`.
  - **End-to-end verification, not just unit math**: before vs. after the migration,
    `personal2_forecast()`'s full 32-step Jesup-space trajectory came back **bit-for-bit
    identical** (same live data), while Harney/Monroe shifted exactly -1.300/-0.950 as expected —
    confirms the migration is correct through the *entire* staged pipeline (storm-regime
    detection, Wekiva/surge stage-1, everything), not just the core formula in isolation.
  - **Live reads needing the offset** (`HARNEY_NAVD88_OFFSET`/`MONROE_NAVD88_OFFSET`, defined once
    in `predict_jesup_crest.py` and mirrored as literals in `flood_alert_standalone.py`):
    `latest_instantaneous()` and `nws_forecast()` both take an optional `navd88_offset=0.0` param
    (0.0 default — explicit opt-in at each call site, not a hidden per-site lookup); the HEFS
    chart (plotted in native datum by default, same as the deterministic forecast) needs the same
    shift applied to its extracted percentiles before `predict()`; `--harney-pctl`/`--monroe-pctl`
    (manually transcribed off the native-datum chart) get the same treatment. Features computed as
    a *difference* of two same-datum readings (trend terms, `v - v1`) are offset-invariant and
    were correctly left untouched.
  - **A real bug caught mid-migration, worth remembering**: `flood_alert_standalone.py` has its
    own fully inlined copy of `personal2_forecast()` (required for single-file a-Shell
    portability) — fixing the canonical `predict_jesup_personal2.py` does NOT automatically fix
    this copy. Missing it produced a nonsensical live result (12% chance of reaching the garage
    threshold when the predicted peak was 1.5 ft below it) — caught by sanity-checking the output
    against the predicted peak rather than just checking "did it run without an error." **Whenever
    touching Personal 2.0's core logic, grep for `def personal2_forecast` to find both copies.**
  - **Also fixed while here**: `latest_instantaneous()`'s lookback window was `P1D` — too narrow
    to survive a telemetry gap longer than a day, which is exactly what happened live during this
    work (Harney's own gauge had a ~19-hour reporting gap). Widened to `P3D`; same "return the
    single most recent valid reading" logic, just more resilient to a short gap.
  - **Still native, by design, lower priority**: Wekiva's own stage (used only as an intermediate
    feature in the staged Wekiva sub-model, never displayed or compared to any threshold) was not
    converted — its own datum doesn't affect any user-facing number's correctness. Revisit only if
    a future change makes Wekiva's own value user-facing.
  - **Chart labeling**: once Harney/Monroe's live values were actually converted (not before — a
    label claiming NAVD88 while two of four stat cards were still native would have been wrong),
    `fan_chart_artifact.html`'s byline, stat-card subs, data-table header, and caption were all
    updated to say NAVD88 explicitly.
  - `verify_navd88_migration.py` is a standalone numerical check (no live fetch needed) confirming
    `old_predict(native_h, native_m) == new_predict(native_h - offset_H, native_m - offset_M)` to
    floating-point precision — rerun this first if the migration is ever touched again.

**Everything else** (`*_test.py`, `fetch_*.py`, miscellaneous `.json`/`.rdb`/`.csv`/`.txt`) is
exploratory/research scratch work from the methodology narrative above — kept for reference and
reusable fetch/parse patterns, not wired into production. If you need to know what a specific one
did, grep it for its own docstring/comments first; most are self-explanatory single-purpose
scripts named after what they tested (e.g. `nonlinear_surge_test.py`, `monroe_oracle_and_fudge_test.py`,
`storm_speed_size_test.py`).

## Systematic re-test for stale local-minima: did fixing bias-anchor/bias-decay/blend-resweep/data-staleness reverse any OTHER old rejection, besides Harney-in-Monroe?

User's question after the Harney-in-Monroe retest reversed a 3x-rejected idea: is this a pattern -
are other discarded ideas stuck in a local minimum because the surrounding architecture they were
tested against has since changed? Scanned every documented rejection in this file and sorted each
by whether its rejection reasoning depended on since-changed machinery (bias anchor, bias-decay,
blend-threshold values) or was architecture-independent (a structural/statistical argument that
doesn't care what the surrounding hyperparameters are).

**Architecture-independent, correctly settled, not re-tested**: discharge feature (genuine
collinearity with level - a rating-curve relationship, not a hyperparameter artifact), quantile/
median regression (robust-regression is structurally backwards for a problem that needs MORE
sensitivity to rare large events, not less), short `TREND_LOOKBACK_STEPS` at k=4 (noise-
amplification argument). None of these turn on what the blend thresholds or bias-decay happen to
be set to.

**Re-tested directly, both confirmed NOT stale:**

1. **Hinge-on-extreme-rain term at day 1** (`test_hinge_rain_k4_current_arch.py`) - the original
   `test_quad_rain_1day.py` rejection ("only marginal help", 20.7->19.9in) was found, on inspection,
   to predate the live bias-anchor entirely (it calls `jesup_translate(h,m)` directly with no
   `live_bias()`/`decayed_bias()` anywhere in the file) - a real candidate for staleness. Re-run
   with the bias anchor correctly applied: baseline day-1 rapid-max 16.5in -> 15.8in with the hinge
   terms, rapid-mean 1.8in -> 1.7in, normal-mean unchanged at 0.41in. Still just marginal - the
   verdict holds under the corrected architecture. Not adopted.

2. **Rain-volume signal as a smooth blend-TRIGGER augmentation, not a hard split**
   (`test_rain_volume_blend_augment.py`) - idea #3's hard split was rejected for small-sample
   leverage instability at days 5-8, not because the underlying rain-volume bend is fake (it's
   confirmed real and diverse). Hypothesis: maybe the bend's signal could be captured by adding
   rain volume as a SECOND trigger alongside the existing H/M-predicted-delta severity trigger -
   `blend = max(existing_blend, rain_volume_blend)` - reusing the SAME already-fit, full-dataset
   weighted/unweighted betas, so there's no new small-sample fit and no leverage risk. Result: **a
   true no-op** - identical rapid_max/rapid_mean/normal_mean to the decimal at every single day
   2-8. The rain-volume trigger never once fired harder than the existing H/M-severity trigger on
   any 2022 holdout sample. This is actually informative, not just negative: it means idea #3's
   real days-3-4 win was never about triggering the weighted fit more often (the existing trigger
   was never under-firing relative to rain volume) - it was specifically about the hard split's
   DIFFERENT FITTED COEFFICIENTS on a rain-selected population producing better numbers for that
   population. A trigger-only fix structurally cannot capture a coefficient-level effect, which is
   exactly why this came back flat rather than regressed or improved.

**Also re-confirmed (already done earlier this session, included here for completeness)**: the
smooth Harney-level/head-diff interaction term in Monroe's model (`monroe_feature_variants.py`
variant G), tested as a full replacement for the existing ordinary/storm blend rather than an
addition to both sides of it - a single magnitude-weighted fit using the interaction term reproduces
the two-model blend's performance almost exactly at every horizon (e.g. day 4 rapid-mean 3.5in vs
3.5in, day 8 6.4in vs 6.4in). Confirms the blend's two-model split is largely redundant with plain
magnitude-weighting for this particular feature, not a competing mechanism it's losing to - a
simplification opportunity, not a precision win.

**Conclusion**: the "stale local minimum" pattern is real but narrower than it might have looked
after just one hit. Only Harney-in-Monroe actually reversed under a changed landscape (it was
rejected three times against a harness that, at various points, lacked the bias anchor, pre-dated
bias-decay, and pre-dated the blend-threshold resweep). Everything else checked this round was
either already correctly settled for architecture-independent reasons, or re-tested clean under
the current architecture and held. The blend/trigger mechanism itself is not under-triggering
anywhere tested - additional trigger signals (rain volume, Harney-level/head-diff interactions)
don't move it because it was never the bottleneck. Where real remaining gains exist, they're in
needing different fitted COEFFICIENTS for extreme, data-scarce subpopulations (133 high-Harney
samples; 125-200 high-rain-volume samples) - a data-scarcity ceiling, not a feature-engineering
one, consistent with the "3 independent negative checks: more features on the current linear-
regression paradigm won't fix it" conclusion already reached for Ian's onset specifically.

## Architecture questions on the staged pipeline: Wekiva's special-case treatment, and smoothing the hard-max burst feature

User, reviewing the full shipped equation (`predict_jesup_personal2.py`'s pipeline laid out in
full for the first time this session), flagged two things that looked odd: Wekiva being treated
differently from Harney/Monroe, and the burst feature (`future_max24h`) being a hard max rather
than something smoother.

**Wekiva's staged treatment is not an asymmetry with Harney/Monroe specifically - it's the same
treatment surge gets, and it's deliberate.** Feeding Wekiva's raw rainfall/discharge directly into
Harney/Monroe's regression was tried early in this project and fixed Milton while breaking Ian and
Irma (overfitting to one storm with only ~7 to calibrate against directly - see "Methodology"
section, item 5). The fix that stuck, reused for surge for the identical reason (item 6): calibrate
the forcing's own response relationship on thousands of *ordinary* days, then feed that forecast
(not the raw forcing) downstream as a single compressed feature. Harney and Monroe don't get this
treatment because they aren't forcing inputs to something else - they're the two gauges with the
actual validated path to Jesup, so they get the full regime/blend treatment instead. One real gap
this surfaced, already flagged in AGENTS.md but worth restating: burst/late-window rain features
have only ever been added to Harney/Monroe's stage-2 regression, never to Wekiva's or surge's own
stage-1 sub-models - untried, not rejected.

**Smoothing the hard-max burst feature: tested properly, confirmed the hard max is correct, not
an accident.** Built several smooth "sliding scale" burstiness candidates and ran the SAME two-
phase validation the original burst feature itself used (`search_rain_bursts.py`'s correlate-then-
confirm-in-the-real-model pattern):

1. **Correlation scan** (`test_smooth_burst_correlation.py`) against the regime-hybrid model's own
   |forecast error| on the 2022 holdout, K=16 and K=32: top-2-window-mean and a p=6 generalized
   norm both tied the current hard max (differences in the 3rd decimal, e.g. basin corr at K=32:
   max=0.396, top2=0.399, pnorm6=0.395) - a softmax-weighted average came in slightly behind at
   both temperatures tried. A Gini-style relative-concentration measure replicated the ORIGINAL
   concentration-ratio null result (r=0.10-0.14, consistent with the original burst/total ratio's
   r=0.03) - confirms (again) that absolute burst MAGNITUDE is the signal, not relative burstiness.
2. **End-to-end swap** (`test_smooth_burst_e2e.py`): took the tied-best candidate (top-2-window
   mean) into the real `featset()`/`fit_ahead()` in place of `future_max24h`, refit on
   `TRAIN_2022_EXCLUDED`, backtested on the standard day-by-day rapid/normal metrics AND the named-
   storm peak-miss table. Result: a **consistent regression**, not a wash - rapid-max worsens at
   every single day 2-8 (e.g. day 4: 20.4in → 21.0in, day 8: 24.8in → 25.0in), and Milton - the
   storm this feature exists to help - gets meaningfully worse (+2.7in → +4.6in miss, nearly
   doubling). Mechanism: averaging in the second-largest 24h window dilutes exactly the single-
   extreme-event signal the feature is FOR; Milton's defining characteristic is one uniquely
   intense 24h slug of rain, and a hard max is the statistically correct tool for "did something
   extreme happen" specifically because it refuses to let a second, merely-elevated window average
   the outlier down.

**Conclusion: not adopted, and shouldn't be revisited without new evidence.** The aggregate-
correlation tie was real but measured the wrong thing (general error-tracking, not extreme-event
detection); the end-to-end test is the one that actually matters here and it regressed cleanly.
The hard max stays. The day-to-day live-stability question (does the live argmax window flip
discontinuously between runs the way the old surge-lag lookup did) remains technically open but is
now a bad trade to chase via smoothing - only worth checking if there's actual evidence of a live
chart artifact, not preemptively.

## Social card gained a previous-forecast overlay, so accuracy is visible at a glance

User: *"update the social card to overlay the previous prediction over the real data so that it is
more clear how accurate they have been."* `build_correction_charts.py` already does exactly this
concept for the email (previous-vs-actual-vs-new charts), persisting a saved forecast history
across runs - reused that same pattern rather than inventing a new one, applied to the social
card's own NWS-translated-to-Jesup series specifically (a different series than either correction
chart keeps: Harney/Monroe's own native-datum history there vs. this card's already-translated
Jesup-space numbers).

**`build_social_graphic_data.py`**: new `HISTORY_PATH` (`cache/forecast/social_card_forecast_
history.json`, gitignored via the blanket `cache/` rule - pure runtime state, same convention as
`nws_forecast_history.json`/`p2_forecast_history.json`), `MAX_GAP=14 days` (identical stale-
dormancy guard to `build_correction_charts.py`, same rationale - an ancient saved cycle is treated
as "no history" rather than compared against). Each run: loads last cycle's saved Jesup-space NWS
forecast, and if it exists / isn't stale / has a DIFFERENT issuance than this cycle (i.e. something
actually changed), converts its points to `days_ahead` relative to TODAY's anchor and keeps only
the portion that's now `<= 0` (in the past - the whole point is comparing a past prediction against
what the real trailing-history line already shows happened) and `>= ` the chart's own visible
trailing-window start (never extends the overlay off the left edge of the plot). Always re-saves
the CURRENT cycle's forecast as the next baseline at the end, regardless of whether this cycle drew
an overlay - same unconditional-save pattern `build_correction_charts.py` uses.

**`build_social_graphic_image.py`**: draws `previous_forecast` (when non-empty) as a dashed muted-
gray line (`PREV_FORECAST_COLOR = (140,140,140)` - distinct from every color already on this card,
chosen to read as "faded/superseded"), in the SHARED top section (applies to both public and
personal variants identically) BEFORE the real trailing-history/current-forecast lines are drawn,
so those stay fully prominent on top and the overlay reads as background context, not competing
data. Legend gains a conditional entry (`'previous forecast (issued ...)'`) only when there's
actually something to show - first run, a long dormancy, or simply no new issuance since last cycle
all correctly produce zero overlay points and no legend clutter, same quiet-skip convention as
everywhere else in this project.

**Verified by simulating a real divergence**, not just "it runs": hand-wrote a fake saved-history
file with an earlier issuance and a forecast trajectory that diverges from what the real trailing
data shows happened, confirmed the dashed overlay renders correctly inside the plot bounds with a
correct legend/date label on both card variants, then regenerated cleanly from real state only
before committing (first real overlay will appear automatically once the next genuine NWS issuance
lands - nothing further to do).

## Three quick fixes: more Harney/Monroe rate-smoothing, rate-of-change moved above the 7-day height charts, and a real staleness bug in storm-peak auto-detection

**Harney/Monroe rate-of-change smoothing increased again** (`build_trend_charts.py`,
`RATE_SMOOTH_MINUTES_BY_LAKE`) - user: *"smooth the Harney and Monroe rate of change graphs a bit
more... I would like them to more closely match Jesup."* Both were 1440 (24h); rendered and
eyeballed several candidates directly against Jesup's own chart (this project's established
verification method for this exact constant - see that dict's own comment for the prior round of
the same process) rather than guessing: 2880 (matching Jesup's own value) was still visibly
blockier - Harney/Monroe's 15-min USGS cadence quantizes in coarse +/-0.01 ft steps, so matching
Jesup's smoothing DURATION doesn't produce the same visual smoothness at a much denser native
sampling rate. 4320 was closer; **5760 (96h/4 days)** is where both lakes' combined chart reads as
one consistent texture alongside Jesup's line rather than one standing out as blockier - settled
there. Jesup itself unchanged at 2880.

**Rate-of-change section moved above the plain 7-day height charts** in the email
(`email_social_card.py`'s `trend_section` builder) - swapped which block gets appended first; no
other logic changed (both sections still individually gate on whichever PNGs actually exist).
Confirmed this is the ONLY place that orders these charts - no separate live-dashboard HTML keeps
its own independent copy to go stale.

**Real bug found and fixed while verifying "will this flood's peak show on future graphs":
`detect_new_storm_peaks()` (`build_fan_chart_data.py`) was reading `jesup_harney_merged.csv`
directly** - the same static, disconnected-from-live-pipeline file already found and fixed once
this session for `backtest_personal2.py` (see "Found and fixed: the real bug behind stale backtest
data" above), caught again here at a second, independent call site that read the raw CSV itself
instead of going through `data_store`. That file's own last row is 2026-11-20 - **10 days before
the actual 2026 flood's own crest (~2026-11-30)** - so the auto-detection scan would never have
seen this event's peak at all, regardless of how long it's been over. Fixed by switching to
`data_store.jesup_harney_daily()` (the already-self-extending accessor) instead of a raw `open()`+
`csv.DictReader` read. **Verified directly, not just "should work now"**: called
`detect_new_storm_peaks()` after the fix and confirmed it now returns
`[{'label': 'Thanksgiving 2026 ("Kyle")', 'value': 9.21}]` - the event has genuinely crested (real
data confirms a decline since the peak), so this result is live-correct today, not merely "will
work once it crests." `csv` import removed from `build_fan_chart_data.py` as dead code once this
was its only use.

## One-off retrospective: Personal 2.0 vs. reality across the full 2026 Thanksgiving ("Kyle") flood

User asked for one-off images showing how Personal 2.0 and NWS compared to reality across the two
weeks before this flood's crest (2026-11-30) through now, plus a consolidated overlay.
**`build_2026_retrospective.py`** (not part of the regular pipeline - a one-time analysis script,
images handed to the user directly, not committed): for 8 issue times ~3 days apart spanning
2026-11-16 through 2026-12-07, reconstructs Personal 2.0's own full 8-day trajectory exactly as the
live system would have produced it at that moment - reuses `backtest_personal2.py`'s own feature/
predict machinery (verified bit-for-bit identical to production earlier this session) but fed the
**actual frozen production baked coefficients** (`baked_personal2_coefficients.py`), not a fresh
refit. This matters: `backtest_personal2.py`'s own series are now self-extending (this session's
data-staleness fix) and so already include this event's own data - a fresh refit on "all data
except 2022" would leak the event's own shape into its own retrospective coefficients. The baked
coefficients were frozen well before this event and never touched since, so this has zero leakage
and is also more historically honest - genuinely what the live system would have said, not an
approximation of it.

**First version wrongly claimed NWS history was unrecoverable - the user corrected this directly
("you can't use the text product history for NWS?"), and they were right.** `cache/hefs/`'s PNG
archive and `nws_forecast_history.json` really are both dead ends (2 most recent / 1 cycle only),
and NOAA's live NWPS JSON API really has no history endpoint - but NWS's deterministic river
forecast is ALSO published as a plain-text bulletin (product code `RVF`, "River Forecast", issued
several times a day by the Southeast River Forecast Center under Melbourne WFO's banner, AFOS PIL
`RVFMLB`), and the Iowa Environmental Mesonet (IEM) archives every NWS text product indefinitely by
PIL and date - confirmed live before writing any parser (`https://mesonet.agron.iastate.edu/api/1/
nws/afos/list.json?pil=RVFMLB&date=<day>` lists that day's issuances; `/api/1/nwstext/<product_id>`
fetches one). This project already uses IEM's mesonet infrastructure for ASOS rain
(`fetch_asos_6h.py`) - just never this particular archive before.

**`fetch_rvf_history.py`** parses the bulletin's fixed-width SHEF-style forecast blocks (one per
gauge per issuance: `.ER GENF1 ... HGIFFZZ` followed by `.E1`/`.E2`/... rows, each a calendar date
with up to four 6-hourly Eastern-local values). Two real parsing bugs caught by checking output
against the raw bulletin text directly, not assumed correct from the regex alone: (1) a single
multi-line regex with a `{1,4}`-repeated capture let `\s*` (which matches newlines) wander across a
row boundary, silently dropping and misdating rows - fixed by switching to line-by-line parsing;
(2) a partial first-row-vs-last-row ambiguity (missing values are at the START of a row for the
bulletin's very first date, because earlier-in-the-day times already passed, but at the END for
every later row, because later times simply haven't been forecast that far yet) was originally
always right-aligned, which silently mis-dated the forecast-horizon's final single-value row by a
full day. Cross-validated the fixed parser against today's own live NWPS reading before trusting it
for history (12.0 ft parsed vs. 11.99 ft live - matches).

**`build_2026_retrospective.py`** translates each historical issuance's paired Harney+Monroe
bulletin into a Jesup-space trajectory using the SAME convention this project's live NWS path has
always used (`build_fan_chart_data.py`): `jesup_translate(harney, monroe) + bias`, a FLAT bias
anchor (no decay - bias-decay was always a Personal-2.0-only fix). A second real bug, caught by
noticing printed issuance dates didn't match the date being labeled: building the P2.0 and NWS
trajectory lists independently (skipping a candidate date when one side had no data) and then
zipping them by position silently shifted every pairing after the first gap (one missing NWS
issuance, from a mid-bulletin transmission with an empty site section, meant every later image
compared the wrong two dates against each other). Fixed by keying both to the same per-candidate
slot explicitly, and by trying each day's issuances nearest-first rather than giving up on the
single closest one if it turned out to be empty.

**The resulting images tell a clean, honest story for BOTH models, not just Personal 2.0**: every
forecast issued during the rapid-rise phase (Nov 16-28) - NWS and Personal 2.0 alike - undershot the
eventual crest, the undershoot shrinking as the event got closer to actually cresting (classic
still-accelerating-event extrapolation limit, same story already documented elsewhere in this file
for Ian); both models track the real recession closely from Dec 1 onward. Scripts are committed for
reproducibility; the PNGs are a one-off deliverable, not pipeline state.

**Follow-up: the combined consolidated chart's color encoding wasn't distinct enough** - it first
shipped with the SAME color per issue date for both models (solid=P2.0, dashed=NWS only), and the
user asked for a clearer visual difference between the two. Fixed per the dataviz skill's own
color-by-job principle: model identity is a categorical distinction and belongs on hue family, not
on line style alone - switched to `_shade_ramp()`, two light-to-dark ramps anchored on this
project's own established `P2_LINE` orange and `NWS_LINE` blue, with shade-within-family (light =
earlier issuance, dark = more recent) carrying the secondary issue-date dimension. Dashing kept on
NWS as a non-load-bearing reinforcing cue, not the only thing separating the two models anymore.
The two single-model consolidated charts (`retrospective_consolidated_p2.png`/`_nws.png`) kept
their original per-date rainbow ramp unchanged - that distinction was never the problem; only the
combined chart needed it.

## Social card: live, continuously re-evaluated model selection - not a static switch

User's correction after the historical 6-storm comparison above: *"I was actually asking if on the
current storm whatever that happens to be let's see which is performing better as soon as we have
real data for the current storm and then use the better performing one."* A genuinely different
mechanism from a one-time static switch - re-evaluated every cycle, per-event, not decided once from
history.

**Implementation (`build_social_graphic_data.py`)**: both models' current forecast trajectories are
saved every cycle (NWS already was, for the previous-forecast overlay; added a parallel save for
Personal 2.0 using `points_p2_full`, which `fan_chart_data.json` already computes in full every
cycle regardless of which model the card shows). Each cycle, whichever portion of EACH saved
trajectory has now resolved against real data gets turned into a mean-absolute-error number for
that cycle, appended to a small rolling log (`model_selector_log.json`, gitignored, pruned to the
last `ROLLING_WINDOW_DAYS=10`) - reusing the exact same resolve-against-reality mechanism the
previous-forecast overlay already established, just accumulated instead of discarded after one
cycle. Once there are at least `MIN_RESOLVED_FOR_SWITCH=3` paired comparisons in the rolling
window, whichever model has the lower rolling average becomes the active source; before that
(event just started, or no event at all), it defaults to NWS - deliberately conservative, so the
card doesn't assume Personal 2.0 wins just because it usually has historically (a different,
already-answered question - see the section above) before the CURRENT situation has actually said
so.

**Never mixes sources** - per explicit user request. `fcst_pts` (renamed from the old hardcoded
`nws_pts`) is filtered to whichever model is active, and EVERY downstream use (median line,
percentile band, future-peak/rise-remaining calculations, legend, footnote) reads from it - a real
bug caught before shipping: `build_social_graphic_image.py` had `nws_pts` hardcoded in 5 separate
places, which would have silently rendered an EMPTY forecast line and band the first time Personal
2.0 became active (filtering `points` for `source=='nws'` when nothing in `points` has that source
anymore). Each point's own p05/p25/p75/p95 fields already come from the correct model (NWS's real
HEFS ensemble vs. Personal 2.0's own validated per-horizon RMSE curve - computed that way already
in `build_fan_chart_data.py`), so once `fcst_pts` is correct, the band is automatically correct too.

**Transparency, per explicit user request** - switching to Personal 2.0 isn't silent. The
methodology footnote, hero label, legend, and source line are all model-specific text (two full
footnote variants, not one generic one), and the Personal 2.0 variant states the real comparison
numbers verbatim (`active_model_reason`, e.g. "Personal 2.0 more accurate over the last 4
comparisons - avg error Personal 2.0 1.2in vs NWS 3.1in") - caught and fixed one genuine wording
ambiguity before shipping (a user: *"that wording is unclear, is it supposed to be giving how far
off each was?"* - the original `(1.2in vs 3.2in avg)` phrasing didn't say which number belonged to
which model; fixed to name both explicitly).

**Simulated against the real 2026 event** (`simulate_live_selector_2026.py`) before trusting it -
replays the identical selection logic day-by-day from 2 weeks before the crest through now, using
real NWS bulletins and Personal 2.0's frozen production coefficients for both models' actual
1-day-ahead accuracy each day:

| | mean 1-day-ahead \|error\| |
|---|---|
| Always NWS | 1.19 in |
| Always Personal 2.0 | 0.71 in |
| **Live selector (the actual mechanism)** | **0.72 in** |

The selector switched exactly ONCE (Nov 18 -> 19, three days in, right when it first had enough
paired data) and correctly stayed on Personal 2.0 for the rest of the event - landing
indistinguishably close to "always Personal 2.0" (the better static choice) while starting from a
conservative NWS default, not needing to know in advance which model would win. Verified the
rendering end-to-end on both branches with a synthetic log before relying on real data to exercise
it (the real event only produces a live switch once enough of IT resolves, which takes a few days
- a synthetic log was necessary to confirm the Personal-2.0-active path renders correctly at all
before the first real switch happens).

## Personal 2.0 vs. NWS, evaluated across all 6 flood events on REAL historical NWS forecasts - not Personal 1.0's reuse of current conditions

User: *"during a flood event please evaluate how accurate the personal model has been performing
against reality compared to the NWS model. If the personal model is performing better I would be
interested in switching the social card from NWS to the personal model."* This needed the real
historical NWS forecast, not an approximation - `fetch_rvf_history.py` (built for the 2026
retrospective) already does this, but had only ever been validated against 2026-era bulletins.

**Extended `fetch_rvf_history.py` for real cross-era format drift, found by actually fetching 2008/
2017/2024 bulletins and comparing them byte-for-byte to the 2022-2026 ones the parser was built
against - not assumed stable over 18 years**: `HGIFF` (2008/2017) vs `HGIFFZZ` (2022+) in the
`.ER` block header (made the `ZZ` optional); `LATEST STAGE` (2008, no "RIVER") vs
`LATEST RIVER STAGE` (2017+) for the current-reading line, each with EITHER a numeric MMDD date
(2008/2017) or a month-name one (2022+) - two new regexes, tried in order. **The forecast-slot
time columns themselves differ by era too** (`7AM/1PM/7PM/1AM` in EST-issued bulletins vs
`8AM/2PM/8PM/2AM` in EDT-issued ones, e.g. Milton 2024) - rather than parse the header's own
varying local-time labels, worked out that all 4 slots land on the SAME fixed UTC grid
(12:00/18:00/00:00+1/06:00+1) regardless of DST state, confirmed by checking Milton's EDT labels
against 2026's EST ones resolve to identical UTC times - so the parser now computes the UTC grid
directly and never needs to parse a time label at all, which is also simpler and more robust than
the per-era label parsing it replaced. Verified against all 6 storms after the fix: Fay/Irma/Ian/
2026 fully parse; Nicole and Milton each have a couple of genuinely gauge-offline or empty-bulletin
issuances (confirmed by reading the raw text, not a parsing bug) correctly skipped by the existing
nearest-available-issuance fallback.

**Comparison (`compare_p2_vs_nws_during_floods.py`)**: for each of the 6 named storms, at issue
times 1-8 days before that storm's own actual peak (`exclude_window_for`'d, same leakage
discipline as everywhere else), computed each model's implied peak-level prediction - Personal 2.0
via the frozen production baked coefficients (zero leakage, same as the 2026 retrospective), NWS
via the REAL nearest historical bulletin (falling back to the next-nearest if the closest is
empty/offline) - and compared both to the real recorded peak.

| | Personal 2.0 mean\|miss\| | NWS mean\|miss\| |
|---|---|---|
| **Overall (n=42)** | **2.03 in** | 3.87 in |
| TS Fay | 1.57 in | 2.30 in |
| Irma | 0.61 in | 2.67 in |
| Ian | 0.90 in | 3.70 in |
| Nicole | 1.21 in | 1.46 in |
| Milton | 2.36 in | 5.76 in |
| 2026 ("Kyle") | 4.87 in | 5.83 in |

Head-to-head: **Personal 2.0 more accurate in 32 of 42 comparisons (76%), NWS in 10 (24%), no
ties** - and Personal 2.0 wins at EVERY single lead day from 1 through 8 (day 1: 0.44in vs 1.20in;
day 8: 4.12in vs 7.41in), with the margin widening, not narrowing, at longer leads. Personal 2.0
is the better forecast on every storm's own average too, including 2026 itself (the one event
where both struggled badly in absolute terms - see the earlier retrospective section - Personal
2.0 was still less wrong than NWS there on average).

**Caveats stated honestly**: this evaluates POINT accuracy (peak-level miss) only, matching what
the social card's own median line shows - it does NOT evaluate the UNCERTAINTY BAND, which the
social card currently sources from NWS's real HEFS ensemble (near-term, highest fidelity) with a
historical-RMSE fallback; Personal 2.0 has its own validated per-horizon RMSE curve
(`per_horizon_rmse_personal2.json`, already computed and used elsewhere in this project) that
would need to become the band's source if the card switches, a separate design decision from "which
model's center line is more accurate." Sample size is real but modest at the per-storm level (3-8
points each, 6 storms) - a broad, consistent pattern across every lead day and storm, not a
large-N statistical certainty.

## Residual-prediction investigation: can Personal 2.0 flag its own likely error in advance? Three failures, one real signal, shipped

User, after seeing how badly both NWS and Personal 2.0 missed the 2026 flood: *"how can the
personal model be updated to detect that and warn of bad prediction likely... find and validate a
way to predict the magnitude of the error... even better would be if it could estimate the
direction."* Confirmed first (not assumed) that the existing out-of-envelope rain flag was no
help here - it never fired at Nov 16/19/22 despite misses up to 4 feet, because this event's
problem was sustained antecedent wetness, not forecast rain volume.

**Four approaches tried, tested the same way every time**: fit/derive on a full historical sweep
(2008-2026, every 3rd day, k=16/32 steps) excluding 2022 and 2026, then validate on the 2022
holdout AND on 2026 itself (never seen during fitting), AND cross-check against all 5 named storms
individually - a signal that only works on 2026 alone is exactly the kind of fluke this project has
been burned by before (see the rain-volume-regime and trail_rain30 findings below).

1. **Signed-residual regression** (`build_error_predictor.py`) - antecedent features (trailing
   rain, level, trend, PDSI) predicting signed error directly. **Failed**: weak correlation
   everywhere (train +0.27, 2022 holdout +0.07, 2026 +0.10), sign-match 53-58% (barely above
   chance), and - worse than useless - **wrong-signed at Nov 19 and Nov 22**, the two moments a
   warning would have mattered most. Not adopted.

2. **Trailing-30-day rain volume threshold** (binned diagnostic in the same file) - looked
   promising on 2026 ALONE (a clean, monotonic ~2.4x increase in error from driest to wettest
   quartile, holding on 2026's own held-out data). **Failed the cross-storm check**
   (`check_rain30_across_storms.py`): Nicole had LOW trailing rain and a HUGE error (7.3-12.0in) -
   directly backwards from the hypothesis - and nearly every real named storm sits in the "top
   quartile" by rain volume alone, so the flag would fire constantly and not discriminate which
   storm actually fools the model. Root cause: different storms fail for genuinely different
   reasons (Nicole: a late-arriving burst with no response time, already fixed via late-window-rain;
   Ian: sudden onset with no precedent; 2026: sustained saturation) - no single antecedent-rain
   scalar can flag all three. Not adopted.

3. **Recent-forecast-error persistence** (`check_recent_error_persistence.py`) - user's own
   suggestion: does the model's own very recent (1-day-ahead, already-resolved) track record
   predict how wrong its current longer-lead forecast will be? **Failed, most tellingly on the
   real target**: corr(recent,now) = +0.07 train, +0.21 2022 holdout, but **-0.06 on 2026** -
   flips sign and vanishes exactly where it matters. Sign-persistence 56-57% everywhere (coin-flip).
   Makes sense in hindsight: the model's 1-day-ahead accuracy was fine throughout this event (the
   "normal day" error target was never the problem) - the failure was specifically in long-lead
   extrapolation into unprecedented territory, which a short-lead check structurally cannot see
   coming. Not adopted.

4. **SHIPPED: severity (the model's own internal ordinary/storm disagreement) as an expected-error
   calibration.** `severity = max(|Δharney_ordinary|, |Δmonroe_ordinary|)` is NOT a new feature -
   it's the exact quantity `personal2_forecast()` already computes every cycle to set the blend
   weight between its ordinary and storm-regime fits (large severity = the regime call matters a
   lot right now = the ordinary and storm fits disagree sharply about what's about to happen).
   Tested whether severity ITSELF (not just as a blend input) predicts |error|:

   | | TRAIN (n=4036) | 2022 holdout (n=244) | 2026 (n=203) |
   |---|---|---|---|
   | corr(severity, \|error\|) | +0.401 | +0.343 | **+0.686** |

   **Strengthens out-of-sample rather than degrading** - the opposite of what overfitting looks
   like, and the single most reassuring property any of these checks showed. Cross-checked against
   the 5 named storms (`build_error_predictor_v2.py`): good support from Fay/Irma/Ian (severity and
   error track each other within each storm's own set of issue times), flat/uninformative for
   Nicole (expected - her failure mode isn't a regime-disagreement problem, it's a late-burst
   timing problem), mixed for Milton. Net: the best-supported signal found, not a perfect one.

   **Calibrated**, not just correlated - fit `|error|(in) = A + B*severity + C*k` on TRAIN, checked
   whether the predicted number actually separates real error magnitudes out of sample:

   | | lowest-predicted-quartile actual avg | highest-predicted-quartile actual avg |
   |---|---|---|
   | TRAIN | 1.16in | 2.65in |
   | 2022 holdout | 1.01in | 2.96in |
   | 2026 | 1.37in | **4.52in** |

   Separation GROWS on both held-out sets rather than shrinking - a trustworthy calibration, not
   an in-sample artifact. Coefficients: `A=0.091, B=1.856, C=0.0478`.

   **Shipped to both `predict_jesup_personal2.py` and `flood_alert_standalone_long.py`** (synced
   deliberately this time, per the lesson from this session's earlier iOS-drift bug): `severity` is
   now computed for every lead step regardless of k (previously only computed for k>DAY1_STEPS,
   where the continuous blend needs it), and whenever it exceeds `BLEND_HIGH` (already an
   established threshold - "fully in storm mode" - not a new number invented for this), a
   `CONFIDENCE NOTE` prints with the flagged lead day(s) and their calibrated expected-error
   estimate, alongside the existing rain-envelope warning. Verified live: fires on neither copy
   during today's calm/receding conditions (a true-negative sanity check, not just "it runs").

   **Honest limits, stated plainly**: this flags WHEN to distrust the forecast more, not which
   DIRECTION it's wrong in - direction prediction (idea 1) did not validate and isn't shipped.
   Nicole-style late-burst failures won't be caught by this (a different mechanism, already has its
   own fix). The calibration also visibly under-predicts the most extreme days by raw magnitude
   (Nov 16/19 2026: calibration ~5.6-5.9in vs. real 12.2/17.6in) - linear extrapolation into a
   sparse tail, the same limitation found everywhere else in this project - but it still correctly
   ranks those days as the highest-risk ones in the whole record, which is what a confidence flag
   needs to do, not hit the exact inch count.

## Nov 2026 update: STORM_PEAKS gained two entries, auto-detection, and a threshold correction

**Frances/Jeanne 2004 added to `STORM_PEAKS`** (`build_fan_chart_data.py`) after a user asked
whether other storms besides the 5 already there should be in the list. A full-record rescan
(every episode >=5 ft, not just the 8 dates `storm_history_check.py` already checks) turned up a
genuine gap: Sept-Nov 2004 peaked at 6.70 ft (Oct 2-4), between Nicole and Milton, with no entry
at all. The daily trace shows two distinct local maxima three weeks apart - a ~6.0 ft plateau
Sept 14-18 (Frances, Sept 5 landfall, crawled across the state for days) and a higher Oct 2-4 peak
(Jeanne, Sept 25-26 landfall, nearly the same track, compounding on already-saturated ground) - so
this got two entries, `Frances 2004` (6.01 ft) and `Jeanne 2004` (6.70 ft), the same convention
already used for Ian/Nicole 2022 rather than merging close-together storms into one line. The
1998/1999/2002 non-tropical events `storm_history_check.py` also validates (5.3-5.7 ft) were
deliberately left out - they're well below this list's existing entries, consistent with
`STORM_PEAKS` being a curated "major/named event" list, not every historical high-water episode.

**`detect_new_storm_peaks()` added** (same file) so future storms don't need a hand edit at all:
scans `jesup_harney_merged.csv` for any contiguous episode (gap <=3 days) after 2024 (the last
hand-curated entry, Milton) crossing `NEW_PEAK_THRESHOLD_FT = 6.0` ft - just under Nicole's 6.63
ft, ~p97-98 of the full 1996-2026 daily record. Runs every time the script runs and extends
`STORM_PEAKS` in-memory; the 7 hand-curated entries are never touched since the scan only looks at
post-2024 dates. **Only adds an episode once it has actually crested** - skips any episode whose
peak-so-far is still the most recent day in the whole record, since that's indistinguishable from
"still rising" (caught before shipping: an early version would have shown a line creeping upward
every run during an active rise, before any real crest happened). Labels are date-based:
`Thanksgiving <year>` within +/-10 days of that year's Thanksgiving, else `Mon YYYY`. The live
Nov 2026 event (still rising, Jesup at 8.7+ ft as of this writing) triggered a special case: media
(CNN, Fox Weather, weather.com) widely floated "Subtropical Storm Kyle" for this exact system while
NHC was tracking it, but formation odds dropped to ~10% and NHC never issued advisories, so it
never became official. Per the user's own call, 2026 specifically gets labeled
`Thanksgiving 2026 ("Kyle")` once it crests - other years don't get a speculative-name suffix,
since there's no way to know in advance whether some future event gets one at all.

**`SHED_FT` revised, one inch lower** (`flood_alert.py`/`flood_alert_standalone.py`) - the
user's own re-measurement. Both files updated together per this project's existing
"keep the two in sync" rule; `GARAGE_FT`/`HOUSE_FT` are unaffected (`HOUSE_FT` is derived from
`GARAGE_FT`, not `SHED_FT`). All charts/data regenerated afterward (`build_everything.py` +
`build_email_charts.py`) so no stale PNG/JSON still shows the old shed line.

**Three new property-feature thresholds added, by request, and two existing ones revised to more
precise measurements** - `flood_alert.py`/`flood_alert_standalone.py`/
`flood_alert_standalone_long.py` each gained `WATER_METER_FT`, `WELL_PUMP_FT`,
and `BACK_PORCH_FT` (real values are this user's own property measurements - see
`personal_thresholds.example.py`, not committed here); `GARAGE_FT` and `HOUSE_FT` were also
revised to more precise re-measurements. Scoped deliberately: these three new
constants are NOT added to `THRESHOLDS` (the 3-tier shed/garage/house list the alert scripts'
percentage/"already past" reporting actually uses) - the request was specifically "for the
personal items," matching `chart_markers.py`'s `PERSONAL_THRESHOLDS` by name, not a request to
make the alert text itself more granular. `chart_markers.py`'s `PERSONAL_THRESHOLDS` is the only
place all six now appear together (shed, water meter, well pump, garage, back porch, house, in
ascending order) - the single source every personal-variant chart (`build_email_charts.py`,
`build_social_graphic_image.py`) already drew its reference lines from, so no other file needed
touching for the new lines to show up everywhere they should.

**`HOUSE_FT` stopped being a formula** (`GARAGE_FT + 12.5in`) **and became its own number** - the
user's precise re-measurement of both no longer sits that same fixed 12.5in apart (11.82in apart
now), so the derivation's own founding assumption no longer holds. The module docstring's old claim
("HOUSE is defined as GARAGE + 12.5 inches... so the two stay correctly related if GARAGE_FT
changes") was removed from all three alert scripts rather than left to silently describe a
relationship that's no longer true.

Verified: `chart_markers.PERSONAL_THRESHOLDS` imports cleanly with all six expected labels/values
in order; regenerated `build_email_charts.py`'s personal charts and the social card's personal
variant and confirmed "WATER METER · 9 FT 2 IN" renders correctly at its real position (the other
four sit above the currently-plotted range and correctly don't show yet - same "only draw what's
actually in the plotted y-domain" behavior every other reference line already has, not a bug).

**Social card y-axis gridlines looked unevenly spaced - caught by a user noticing it, and the
cause wasn't the gridlines themselves.** `Y_TICKS` used to be `y_min + (y_max-y_min)*i/4` for
`i in range(5)` - 5 values perfectly evenly spaced in real feet, and `Y()`'s mapping from value to
pixel is linear, so the gridlines themselves WERE pixel-perfectly even. The problem was the
*labels*: each tick's decimal-feet value gets rounded independently to the nearest whole inch for
display, and the naive per-tick increment is essentially never a whole number of inches (a real
example: `y_min=8.68, y_max=9.28` gives a 0.15ft = 1.8in per-tick step) - rounding four of those
independently produced `8'8", 8'10", 9'0", 9'2", 9'3"`: three consecutive +2in gaps, then a final
+1in gap, even though the four underlying ticks are exactly equally spaced. Same root cause as the
earlier "rise-remaining didn't match peak minus current by hand" bug (independent rounding of
related numbers not agreeing with each other) - just showing up on the axis instead of a stat.

Fixed properly rather than patched: `_nice_y_ticks()` picks a tick STEP from a fixed list of nice
whole-inch values (1/2/3/4/6/12/18/24/36in, etc. - the standard "round numbers" approach any
charting library uses) closest to a ~4-tick ideal, then generates ticks starting from the nearest
multiple of that step at or above `y_min`. Every tick this produces is an exact whole-inch value by
construction, so consecutive labels are always the same number of inches apart - eliminates the
rounding artifact entirely rather than special-casing around it. Tradeoffs (both standard for a
"nice round numbers" axis in any charting library, not unique to this fix): the resulting tick
COUNT isn't always exactly the target (3 ticks for the 7.2in-span example above, not 5), and ticks
don't necessarily touch `y_min`/`y_max` exactly. Verified against live data: the same real domain
that used to produce the uneven 8'8"/8'10"/9'0"/9'2"/9'3" now produces exactly `8'10", 9'0", 9'2"`
- three ticks, each a clean 2 inches apart.

**2026-11-29: the same nice-tick treatment extended to every other chart, and given variable
precision for narrow spans.** User: *"Please update the y axis scale on charts this process
generates be feet and inches (no decimal in parenthesis) and the digits of precision should vary
depending on the scale."* Until now, `_nice_y_ticks()`/`ft_in()` lived only in
`build_social_graphic_image.py` (the social card); `build_email_charts.py`'s own `draw_chart()` -
used for the Compare/NWS/Personal 2.0 charts AND, via `build_correction_charts.py`'s import of it,
the Harney/Monroe/Personal 2.0 correction charts - still labeled its y-axis with raw,
independently-rounded decimal feet (`f'{v:.2f}'`, no FT/IN conversion at all). Moved the
tick-selection and labeling logic into `chart_markers.py` (`nice_y_ticks()`/`ft_in_tick()`) as the
one shared implementation every chart now calls, so the axis convention can never drift between
them - the same principle that module's `PERSONAL_THRESHOLDS` already applies to marker lines.

Also generalized the step selection itself: the original whole-inch-only step list (1/2/3/.../120in)
could leave a chart zoomed into a span of a few inches or less with too few ticks (a defensive
single-tick fallback could even fire). `NICE_Y_STEPS_IN` now pairs each candidate step with how
many decimal places it needs (0 for 1in+ steps, 1-2 for sub-inch steps down to 0.01in), so a
narrow-span chart automatically gets finer, fractional-inch ticks with the decimal precision to
show them distinctly (e.g. `9 FT 1.25 IN` / `9 FT 1.50 IN` / `9 FT 1.75 IN` for a ~1in span)
instead of being stuck with whole inches that can't resolve it. No decimal-feet parenthetical on
axis labels - unlike the email body's `ft_in_decimal()` two entries up, which the user explicitly
wanted one, this stays compact per this request. `build_email_charts.py`'s old fixed `M['left']`
margin (sized for short decimal labels) was replaced with a per-chart dynamic margin
(`EDGE_PAD_LEFT + max_label_w`, the same pattern the social card already used), since FT/IN labels
are meaningfully wider and would otherwise clip off the left edge.

Verified: unit-tested `nice_y_ticks()`/`ft_in_tick()` across five span sizes from several feet down
to ~0.6in, confirming whole inches above a 1in span (matching the pre-existing social-card
behavior exactly) and automatic decimal precision below it; regenerated `fan_chart_data.json`, the
social card, and all six Compare/NWS/Personal 2.0 chart PNGs end to end and visually confirmed
clean FT/IN axis labels with no clipping. The three correction charts weren't regenerated this
round - `build_correction_charts.py` only redraws them when a genuinely new NWS/Personal 2.0
issuance exists to compare against, and none had posted - but they share the exact same
`draw_chart()` and will pick up the new axis automatically on their next real cycle.

**`flood_alert_standalone_long.py`'s "already past" framing went silent about the next threshold
up - a user caught it live.** A real run printed only `Already past shed contact by 0.47 ft
(current level [redacted], threshold [redacted])` with nothing at all about water meter, the very
next property feature up, even though the water level was closing in on it. Root
cause was the deliberate scoping decision recorded just above: `WATER_METER_FT`/`WELL_PUMP_FT`/
`BACK_PORCH_FT` were added as `chart_markers.py` reference lines only, never added to this file's
own `THRESHOLDS` list, so the alert-tier logic had no way to know these three property features
existed at all - it wasn't that the next tier had "no odds," it was that there was no next tier to
check. The user's own words: *"It seems to me it should be warning me about water meter or
something else going under or telling me that the next thing (water meter?) is not predicted to
go under."* That's a correction of the earlier scoping call, specific to this file (the a-Shell
"execute long" variant actually run day-to-day) - `flood_alert.py`/`flood_alert_standalone.py`
keep the original 3-tier (shed/garage/house) list and their comments correctly still say "chart
marker only, not an alert tier" for the other three, since neither of those files was ever asked
to change.

Fixed: `THRESHOLDS` in `flood_alert_standalone_long.py` now has all six tiers in ascending order
(shed, water meter, well pump electric, garage, back porch, house), each with its own emoji.
`_report_worst_tier()` gained a second line for the `already_passed` case: it looks up
`tier_results[worst_idx + 1]` (the tier immediately above the one just passed) and reports it
exactly like any other forecast tier - a percentage/date if either model gives it ≥1% odds, or an
explicit `No predicted risk of water meter submersion.` if not - rather than saying nothing. This
relies on the same "last active tier wins" invariant `reporting_sanity_check()` already asserts:
by construction, the tier right after `worst` is always the SAME tier chosen if it had become
active instead, so it's safe to always report on it without a separate activeness check.

**Same user message, mid-fix, added a second instruction: "those heights should be in feet and
inches like all the other measurements."** The margin/current-level/threshold numbers in the
"Already past X" line were still raw decimal feet (`9.08 ft`) while literally everything else the
project shows a person (social card, chart tags) is FT+IN. Added `ft_in()` (whole feet+inches,
e.g. `9 FT 1 IN`) and `_format_delta_inches()`/`delta_ft_in()` (compact delta form - `6 IN` or
`1 FT 4 IN`, no leading `0 FT`) to `flood_alert_standalone_long.py`, following the exact pattern
`build_social_graphic_image.py` already established. The line now reads `Already past shed
contact by 6 IN (current level 9 FT 1 IN, threshold 8 FT 7 IN)`.

Verified: compiled clean, ran live against real data (correctly landed on the "still a forecast"
branch this time - well pump electric came up as the worst active tier at 1% - confirming the new
6-tier `THRESHOLDS` list is wired in end to end), then directly exercised the `already_passed`
+ next-tier branch with synthetic data for both outcomes (a real next-tier percentage, and the "No
predicted risk" fallback) since live data didn't happen to land on that exact branch this run.

**The "what's next" line above only checked the literally-adjacent tier - a correction, not a bug
report.** User: *"It should always show the highest predicted item not just whatever is next. So
if it is touching shed but there is any prediction of [...] garage it should not mention [...]
water pump, just entering garage."* The first version read `tier_results[worst_idx + 1]` only. In
practice this can't currently misbehave - probabilities are computed as a running max over a
single forecast trajectory, which makes them provably non-increasing as threshold rises (for any
fixed point in time, a lower threshold is at least as likely to be exceeded as a higher one; taking
the max over time preserves that ordering) - so whatever tier directly follows `worst` is already
guaranteed to be the most severe still-inactive one. But the code didn't express that reasoning,
it just assumed adjacency, which would quietly go wrong the moment that invariant ever stopped
holding (e.g. a future change to how probabilities are computed, or the two models disagreeing in
a way that isn't actually monotonic). Fixed by replacing the single lookup with a forward scan
(`for i in range(worst_idx + 1, len(tier_results))`, keeping the LAST active tier found - same
"overwrite as you go" pattern `main()` already uses to pick `worst` itself) so the reported "next"
item is always the single most severe one with real odds, wherever it actually sits, not whichever
one happens to be next in the list. Added a new `reporting_sanity_check()` case (Case E) that
builds a tier list with an inactive tier directly adjacent to `worst` and an active one two further
up, and asserts the scan finds the distant active one, not the adjacent inactive one.

Verified: compiled clean; synthetic test with shed passed + water meter/well pump both inactive +
garage active (7%) correctly printed the garage line, skipping the two inactive ones in between;
re-ran the all-inactive case to confirm the "No predicted risk" fallback still names the nearest
tier when truly nothing above is active; live run completed without error.

**That same fix immediately introduced a regression: the "already past" note disappeared
whenever a HIGHER tier also had forecast odds.** User: *"Closer but now it has lost the note of
what it is already past. Please add that without dropping any of the current info."* Root cause:
`_report_worst_tier()` was still built around picking ONE "worst" tier (the single highest-severity
ACTIVE tier, where "active" means either model shows odds - and a tier that's already been passed
in reality always shows ~100% odds, since the forecast trajectory starts from/near the live
reading) and branching on whether THAT tier happened to already be passed. The moment a tier
further up ALSO had real model odds (e.g. shed already passed in reality, well pump electric
separately showing a 1% chance ahead), `worst` became well pump - which correctly isn't
"already passed" itself, so the function took the plain forecast-line branch and never checked
whether some LOWER tier had already been passed. "Already past" and "has forecast odds ahead"
were coded as if they were mutually exclusive outcomes for a single chosen tier, when they're
really two independent facts that can both be true at once.

Fixed by restructuring around that independence instead of patching the symptom: `main()` now
computes `highest_passed_idx` directly from `last_jesup` against THRESHOLDS (a fact about
reality, computed before and separately from any model odds), and `_report_worst_tier()` became
`_report_flood_status()`, which ALWAYS prints the "Already past X" line when `highest_passed_idx`
is set, THEN separately finds and prints the single most severe tier (via the same
`_most_severe_active()` scan, now pulled out into its own function both the real code and
`reporting_sanity_check()` call directly rather than testing a duplicated copy) starting just
above whatever's already passed - falling back to "No predicted risk of X" only when nothing in
that remaining range has any odds at all. The two lines are independent prints, not a two-way
branch, so neither can suppress the other.

Verified: four synthetic cases - (1) shed passed + well pump has 1% odds → both the "already
past shed" line AND the well pump forecast line print together, confirming the fix; (2) shed
passed + nothing above has any odds → "already past" + "No predicted risk" fallback, unchanged
from before; (3) nothing passed yet, well pump has odds → plain forecast line, matching the
original pre-regression behavior; (4) BOTH shed and water meter already passed in reality →
reports only water meter (the highest actually passed), not a redundant separate mention of shed.
Live run completed clean.

**2026-11-29: "most severe tier only" was itself the wrong scope - a correction, not a bug
report.** User: *"I want to know the odds and dates for everything that has odds as well as the
last one it[']s past... I also want to know the odds and dates of the things in between water
meter, pump, etc."* Every fix up to this point (including the two entries directly above) had
been refining HOW to pick the single most-severe active tier to report, on the assumption that
showing just one forecast line was the right scope - a user correction overturned that
assumption directly: every tier with real odds from either model should get its own line, not
just the worst one, so a run touching shed with real odds further out at both water meter and
garage should say so about both, not silently imply water meter from garage's presence (even
though that implication is mathematically true, per the monotonicity argument two entries up -
true but not what was wanted here).

Fixed in `flood_alert_standalone_long.py`: removed `_most_severe_active()` (the single-tier scan)
entirely and replaced its one call site in `_report_flood_status()` with a plain forward loop
over every tier above whatever's already passed, printing a forecast line for each one that's
active - still in increasing-severity order, still skipping inactive tiers in between without
letting them break the scan (same case `reporting_sanity_check()`'s old Case D guarded, just
asserting "both get a line" now instead of "only the farther one does"). The "No predicted risk
of X" fallback is unchanged - it still fires only when *nothing* above the passed point has any
odds at all. `reporting_sanity_check()` was rewritten to capture `_report_flood_status()`'s real
stdout (via `contextlib.redirect_stdout`) rather than testing a scan function in isolation, since
there's no longer a standalone "pick the one tier" function to unit-test directly - it now proves
the actual printed output lists every active tier, skips inactive ones, and still falls back
correctly when nothing's active. Module and function docstrings were updated to describe
"one line per active tier" instead of "single most severe tier," since the old text actively
described the now-wrong behavior.

Verified: compiled clean; the rewritten `reporting_sanity_check()` passes at import.

**Same conversation: `flood_alert.py` and `flood_alert_standalone.py` retired.** The user said
they won't be using them going forward, so both were moved to `archive/` (`git mv`, history
preserved) rather than deleted outright - reversible, and the two-vs-three-file "keep these in
sync" rule that ran through most of the entries above no longer applies to anything.
`flood_alert_standalone_long.py` is now the only alert script in active use; its own module
docstring, the "iOS Shortcuts alert scripts" section above, and the "File inventory" entries below
were all updated to point at `archive/` and say so, rather than silently leaving stale
cross-file-sync instructions in place for files nobody runs anymore.

## Nov 2026 update: rate-of-change charts, 7-day height charts, and the Jeffrey Blair Abbott Predictor

Three new chart families added to the scheduled email, by explicit user request: per-lake 7-day
height charts, per-lake (+ combined) smoothed rate-of-change charts, and a new Jesup-only analog
chart the user named the **"Jeffrey Blair Abbott Predictor"**. All three went through several real
rounds of user-caught bugs, not just polish - read the whole section before touching any of this
again, the lessons compound the same way they do everywhere else in this file.

**New files**: `build_trend_charts.py` (height + rate-of-change charts), `build_jeffrey_predictor.py`
(the analog chart), `live_series_cache.py` (shared fetch cache, see below). `chart_markers.py`
gained the rate-of-change math + named-storm signatures; `build_email_charts.py`'s `draw_chart`
gained `dashed`/`anchor_dot`/`arrows`/`crest_marker`/`show_backward_ticks`/`relative_ticks` -
all opt-in, zero effect on any existing caller's output. `predict_jesup_crest.py` gained
`JESUP_LKJF1_NATIVE_OFFSET = 1.03` (see below). Wired into `email_social_card.py`'s pipeline and
report body the same way `build_correction_charts.py` already was - soft-fail, `os.path.exists`-
gated sections, shown in BOTH personal/public email variants (none of this carries property-
specific data).

**Resolution discipline - corrected once, this is now the load-bearing rule for all three charts**:
an early draft of the plan proposed resampling the live Harney/Monroe/Jesup series into 6-hour or
daily bins before computing rates. The user rejected this immediately and explicitly: *"This plan
wrongly averages to day or six hour windows for the graphs. I want the highest resolution possible.
These graphs are used to make decisions about flooding and waiting 24+ hours to see data available
now is bad."* Every live computation in this feature now operates on whatever resolution the source
actually returns (USGS iv ~15min for Harney/Monroe, SJRWMD telemetry ~60min for Jesup, both
irregular at times) - `chart_markers.rate_of_change()` only ever looks at consecutive-pair spacing,
never an assumed fixed step, and "smoothing" means a rolling average over N *raw readings*, never a
time bucket. The one exception, and it's a deliberate, documented one: `storm_rate_markers()`'s
historical signatures are necessarily DAILY (the only resolution locally available back to
Frances/Jeanne 2004 and Fay 2008) - a one-time historical computation, not something ever applied to
live data.

**Smoothing window tuned per-lake, empirically, across three rounds of direct user feedback** - not
a single shared constant. Harney/Monroe's native USGS 15-min gage-height readings turned out to
jitter +/-0.01 ft step to step (confirmed directly against the live cache: `...11.70, 11.69, 11.70,
11.69...`), which at a 15-min step alone is a spurious ~+/-1 ft/day apparent rate - real sensor
quantization, not a real rate of rise, and a small point-count window barely dents it. Jesup's
SJRWMD telemetry has no comparable quantization artifact. `chart_markers.rate_of_change()` takes a
`target_minutes` duration instead of a raw point count (`RATE_SMOOTH_MINUTES = 300`, used by
`is_flooding_now()`'s gate) and converts it to a point-count window sized to THAT series' own
detected native spacing - so every lake gets smoothed over roughly the same real-world DURATION
regardless of how often its own source happens to report, with zero added latency either way (the
newest reading always immediately produces an updated output point; only the look-around kernel is
wider). `build_trend_charts.RATE_SMOOTH_MINUTES_BY_LAKE` holds the DISPLAY tuning specifically (a
separate, wider constant from the gate's own `RATE_SMOOTH_MINUTES`): started at 300 min for all
three, then Harney/Monroe needed much more (1440 min / 24h) to stop looking like a blocky staircase,
then - once those two were fixed - Jesup itself turned out to be the outlier and needed its own bump
too (1440 min, same as the other two in the end - picked by directly rendering and eyeballing each
lake's chart against the others each round, not from variance alone, since variance understated how
"jagged" Harney/Monroe's quantization-driven texture actually looked).

**Live-data caching (`live_series_cache.py`)** - added per explicit user request ("please don't
refetch data you already have... cache live data and only fetch needed new data"), since the 30-min
scheduled poll would otherwise re-ask for the full ~35-day Harney/Monroe/Jesup history (and trailing
rainfall) from scratch every single cycle. One small JSON cache file per series
(`harney_iv_cache.json`/`monroe_iv_cache.json`/`jesup_iv_cache.json`/`jesup_rain_recent_cache.json`,
gitignored runtime state, same convention as `nws_forecast_history.json`), `load_or_fetch()` fetches
only from `(last_cached_timestamp - a small overlap)` through now, merges+dedupes by exact
timestamp, and prunes anything past the retention window - never resamples or discards resolution,
only avoids re-asking for a range already on disk.

**Flood gate: rate of rise vs. a named storm's own signature, not a height percentile** - an
explicit user correction to the original plan. Asked how to define "the current flooding
situation" (both for showing the Jeffrey predictor chart at all, and for which historical days are
even eligible as analog candidates), the user's answer: *"I want to use rate of change as the
predictor. Please look at the currently tracked named storms. Their initial rate of change should
have distinct markers. If those markers are visible within the last 30 days consider us in the
flooding situation. (I am only really concerned about the initial rise to crest, so I am fine with
losing the long fade to normal.)"* `chart_markers.storm_rate_markers()` computes, once per process
and cached, each of the 7 hand-curated `NAMED_STORM_PEAKS`' own fastest smoothed rate of rise in the
`STORM_RATE_LOOKBACK_DAYS = 14` days before its crest (found by locating that crest date in
`jesup_harney_merged.csv`, closest-value match within the labeled year). `is_flooding_now()` is true
when the live smoothed rate has, at any point in the last 30 days, reached at least the WEAKEST of
those signatures. Per later explicit instruction ("Rate of change graphs should not have historical
comparisons"), these markers are used ONLY for the gate/eligibility floor and the Jeffrey predictor's
own analog search - they are NOT drawn on the plain per-lake rate-of-change charts.

**Analog matching - corrected once, after a user caught a real alignment problem.** Candidates:
every historical day with a full -7..+7 window available, more than 45 days before today, whose own
instantaneous smoothed rate clears the same flood-rate floor above. Similarity: z-scored Euclidean
distance over [height, rate feature, trailing-7-day rainfall] against the full historical
distribution's own mean/std. The RATE feature was originally the matched day's own single
instantaneous smoothed rate - the user caught this directly (*"the rate of change doesn't seem to be
very aligned in this case"*), and checking the actual numbers confirmed why: a single day's
instantaneous rate can coincidentally equal "now"'s even when the whole WEEK around that day looked
nothing like the current week's own shape (e.g. that day sits at a brief lull mid-rise). Switched the
rate feature to each candidate's own trailing-7-day AVERAGE rate (`trailing_rate()`, same aggregation
window already used for the rainfall feature) - this reflects the whole week's trajectory shape, not
one instant of it, and visibly fixed the alignment (re-matched the SAME event, 2008-09-02 inside TS
Fay 2008, but with the observed/historical slopes now tracking closely rather than diverging).
Eligibility's floor check still uses the instantaneous rate (a different question - "was this day
part of a storm-caliber event at all" - from "how similar does its trajectory shape look to now").

**Height-shift + rain-adjustment**: `offset = current_height_now - historical_height_at_matched_day`
applied uniformly across the historical window. A quick hand-rolled single-variable OLS slope
(`fit_rain_to_level()`, `height(t+1)-height(t) ~ a + b*rain(t)`, same by-hand-regression spirit as
the rest of this project - only the slope is needed since the projection only ever applies a
DIFFERENCE in rain, so the intercept cancels) gives `FT_PER_INCH_RAIN` (currently ~+0.138 ft/in).
The "Observed" line (solid, real data) and "Historical analog" line (solid, gray, the shifted
analog's own real trajectory, -7..+7) are both genuine; the "Projected" line (dashed, red, 0..+7
only) is `historical_shifted[k] + cumulative((forecast_rain_now[k] - historical_rain[k]) *
FT_PER_INCH_RAIN)` - literally "the curve of historical plus the appropriate rain offset," per the
original spec. **Found and quantified a real, counter-intuitive result while diagnosing a user
question about this**: of a live ~0.29 ft projected 7-day decline, only ~0.03 ft (about 12%) traced
to the rain-adjustment term - the other ~88% was simply the historical analog's OWN real post-peak
decline, carried forward almost unchanged. The dashed line tracking close to the gray line is
usually "reproducing history with a minor rain tweak," not "rain is driving this" - worth checking
numerically (print both the pure-historical and rain-adjusted trajectories) before assuming
otherwise on any future question like this.

**Rainfall arrows - three real bugs found by the user, in sequence, worth not repeating:**
1. *First version pointed arrows FROM the historical line TO a point derived from the full
   historical-vs-observed gap.* The user was "highly suspicious" the arrow length exactly matched
   the line-gap - correctly: that gap reflects the WHOLE match quality (height/rate/rain/everything
   else the analog can't capture), not rain alone, so labeling it "+X.XX in rain" overclaimed credit.
   Fixed by computing a `cumulative`/`cumulative_past` rain-only offset (via `ft_per_inch`) and
   drawing arrows to/from a point derived from THAT, not the raw observed value.
2. *Then the user asked to "base the arrows off of now instead of the historical storm"* - anchor
   (the non-arrowhead end) moved from the historical line to the real/current-side line
   (`observed_val`/`projected_val`).
3. *That still left a THIRD bug, caught by "why is the arrow length so misaligned"*: the arrow's
   geometry still used the CUMULATIVE running total (needed for the Projected LINE's own position),
   while the LABEL showed only that single day's own rain diff - two different quantities, so a tiny
   single-day label could sit on a long arrow (or vice versa) depending on the running total's size
   by that point. Fixed by using each day's own `single_day_delta` for the arrow's geometry (length
   AND direction AND color), while `cumulative` is still used ONLY for the Projected line's actual
   position. This also fixed a direction/color bug the user caught in the same round ("+ should
   point up, negative should point down... confused on color selection") - pixel-space vs.
   value-space sign had been getting conflated once the anchor moved; tying geometry directly to
   `single_day_delta`'s own sign removed the ambiguity entirely. Current convention: `ARROW_WETTER`
   (blue, points up) / `ARROW_DRIER` (orange, points down) - a direct, literal sign mapping, replacing
   an earlier "away/toward historical" framing that didn't survive step 2's anchor change intact.
   Each arrow also carries a fly-out label (the signed inches, per explicit request) - rendered as a
   multi-line pill (narrowed from one wide line after the user noted it obscured the chart) that
   auto-positions against every other tag already drawn (`occupied_rects`/`_overlaps()` in
   `draw_chart`) rather than a fixed above/below placement.

**Single crest marker** (`crest_marker` param on `draw_chart`) - shows the chart's own highest point
(height + date/time + the old LKJF1 gauge's native-datum decimal in parentheses, see below),
whichever side of "now" it falls on, per explicit request ("I want that displayed no matter if it
is predicted or actual"). **Caught a real bug this way too**: picking the max of the raw OBSERVED
points directly sometimes selected a single noisy hourly SJRWMD reading as "the crest" (confirmed
live: one run's readings ran `...9.1995, 9.2155, 9.2112...` - a lone +0.016 ft blip, almost
certainly ordinary sensor noise) - the user asked "is that really the right crest point?" and it
wasn't. Fixed by smoothing the observed series first (`chart_markers.smooth_series`, same "average
at least 3" convention as everywhere else) purely to pick WHICH time index is a genuine sustained
high, then displaying that index's real, unsmoothed value - never a fabricated smoothed number.

**`JESUP_LKJF1_NATIVE_OFFSET = 1.03`** (`predict_jesup_crest.py`) - the old, now out-of-service
NWS/USGS Lake Jesup gauge's (`LKJF1`, USGS 02234435) own native datum, `native = NAVD88 + 1.03 ft`,
exact/zero-residual across all 4 storms checked via USGS parameter `63160` (`check_navd88_peaks.py`,
documented earlier in this file under "Datum mystery solved"). Display-only - nothing in this
project's live forecast pipeline reads LKJF1 (it's been offline for years); this just lets the crest
marker show a height in that old gauge's own familiar numbers alongside the NAVD88 figure, per
explicit request.

**Legend gained explanatory entries for the arrows and crest dot** - neither is a plotted series, so
neither had a legend entry by default; the user asked for one after the chart otherwise shipped with
unlabeled chart elements. `draw_chart` gained a `legend_extra` parameter (list of
`{'line_color', 'label'}`, rendered as additional legend swatches with no corresponding line) rather
than overloading `series` itself, since a real series entry assumes `points`/plotting logic the
arrows and crest marker don't have. `ARROW_WETTER`/`ARROW_DRIER` were promoted from `draw_chart`-local
constants to module-level ones in the same change, so `build_jeffrey_predictor.py`'s legend entries
reference the exact same color values the chart itself draws with, rather than duplicating hex codes
that could silently drift apart later.

**Follow-up: Jesup's own SJRWMD gauge can go offline for hours, and these charts now estimate
through the gap instead of showing stale data** - per explicit user request ("when the lake Jesup
meter is offline please use the formula to guess the height and just mark it as a different color
with a note in the legend"). Confirmed live while building this: one run's gauge sat ~7.5 hours
stale (last real reading 3am, checked again at 10:35am with nothing newer) - genuinely common
enough to design around, not a hypothetical. `build_trend_charts.jesup_with_fallback()` checks the
gap since the last real SJRWMD reading against `JESUP_OFFLINE_GAP = 2 hours` (SJRWMD normally posts
hourly; one missed update could just be ordinary lag, two+ is a real gap) and, if exceeded, estimates
every point after that using the project's own Harney+Monroe->Jesup translation formula
(`predict_jesup_crest.predict()`), bias-corrected against the last real Jesup reading the exact same
way every other live bias-correction in this project works. Harney/Monroe telemetry essentially
never goes offline the same way, so the estimated series inherits their own native ~15-min
resolution for as long as the real Jesup gauge stays down. The estimated segment is drawn as its own
series (`ESTIMATED_COLOR`, dashed, continuing with no visual gap from the last real point) with an
explanatory legend label ("... — ESTIMATED (gauge offline, Harney+Monroe formula)") - never silently
blended into the real line. Applied to `build_trend_charts.py`'s Jesup height/rate charts and
`build_jeffrey_predictor.py`'s "Observed" line + every numeric calculation downstream of "now"
(the flood gate, current height/rate, the analog search).

**Second follow-up, same day: extended to the core forecast pipeline, the social card, and the
NWS/Personal 2.0/Compare charts** - the user asked for exactly the scope originally called out of
bounds above ("please include the social card and forecast graphics in this change"). This mattered
for more than display: `build_fan_chart_data.py`'s own `last_jesup`/`bias` previously came from
`predict_jesup_crest.latest_jesup_level()` directly (whatever the gauge's API last returned, stale
or not) and fed the ENTIRE NWS-based forecast's bias correction - a stale reading would have quietly
biased every downstream number, not just one displayed dot. Fixed by having `build_fan_chart_data.py`
import `build_trend_charts` and call `get_jesup_with_fallback()` (reusing the exact same cached
Harney/Monroe/Jesup series and fallback logic, not a second implementation) to get `last_jesup`/
`last_jesup_time`/a new `jesup_is_estimated` flag - `last_jesup_time` is explicitly converted via
`.astimezone()` (no args) to match `latest_jesup_level()`'s own local/Eastern-aware convention,
since `fetch_jesup_series()` (which the fallback machinery is built on) returns UTC-aware datetimes
instead - a real, easy-to-miss representation mismatch between those two functions in the same
file, caught before it could silently mislabel `email_social_card.py`'s stats-table time (which
assumes the local/Eastern string format, per that function's own docstring).

The single `'observed'` point in `fan_chart_data.json` now carries its own `'estimated'` flag
(propagated from the SAME fallback computation), which three more consumers key off of, each in a
way appropriate to what it draws:
- `build_social_graphic_data.py`'s own ~24-36h trailing-history fetch (a SEPARATE live call from
  `build_fan_chart_data.py`'s single point) gained the identical `jesup_with_fallback()` treatment,
  reusing `build_trend_charts.get_series()`'s already-cached Harney/Monroe series rather than a
  fresh fetch - `build_social_graphic_image.py` splits the resulting trailing line into real (INK)
  and estimated (`ESTIMATED` amber, matching the same hex as `build_trend_charts.ESTIMATED_COLOR`,
  duplicated per this project's small-independent-copy convention) segments, colors the single
  anchor dot the same way, adds a wrapping legend row for the estimated swatch (the existing
  3-item legend had no wrap logic at all before this - needed one since a 4th item doesn't always
  fit on the same row), and swaps "OBSERVED"/"Projected around" for "ESTIMATED"/"Estimated at" in
  the hero label and "CURRENT LEVEL" sub-stat wherever the underlying point itself is an estimate
  (not just whenever the peak happens to already be in the past - a real reading that's already
  happened is still "observed," only a formula-derived one is "estimated").
- `build_email_charts.py`'s `draw_chart` colors a series' own anchor dot `ESTIMATED_COLOR` instead
  of the usual `OBSERVED` ink whenever that series' earliest point carries `estimated: True` - this
  is fully data-driven (the dot just reads the flag already present on the point from
  `fan_chart_data.json`), so no changes were needed to the NWS/Compare charts' own call sites beyond
  passing a `legend_extra` note when `data['jesup_is_estimated']` is set. Personal 2.0's own series
  does NOT carry this flag (its anchor is a model output, not the raw Jesup reading) even though it
  transparently inherits the same corrected `bias` (`personal2_forecast(bias=bias)` was already
  threading the caller's bias through rather than re-fetching its own - no change needed there).

Verified throughout by actually running each script against live data (no mocking, consistent with
every other script in this project) and visually inspecting the rendered PNGs after every change,
not just checking for exceptions - most of the bugs above were only visible that way.

## Nov 2026 update: centralized data store (`data_store.py`)

A user noticed that this repo had multiple independent, uncoordinated live fetches of the SAME
data within one scheduled-email cycle alone — Harney/Monroe USGS readings pulled three separate
ways (`predict_jesup_crest.latest_instantaneous()`, `build_correction_charts.fetch_actual_series()`,
`build_trend_charts.get_series()`), and the HEFS forecast PNG downloaded 2-3 times per cycle for
the exact same URL/issuance — plus ~80 one-off research scripts each re-parsing the same local
historical files or re-fetching the same fixed historical date windows from USGS/NOAA/SJRWMD on
every rerun. Asked for "a centralized repository of historical data that everything uses and
ideally make it smart enough to handle repeated refresh requests by knowing if it is reasonable to
actually perform the network request or not." Scoping went through one explicit correction: first
scoped to "scheduled pipeline only," then the user said "I changed my mind, please update the plan
to include all one off and the predict Jesup personal2, but not the iOS shortcut file" — the
project-wide scope below is that corrected, final one. **`flood_alert_standalone_long.py` is the
one file that must NEVER import `data_store`** — it has to stay single-file/standalone for iOS
Shortcuts execution; this was checked directly (empty `git diff`, import list still just stdlib)
after every other file in this change landed.

**The key design decision that made "everything" tractable without rewriting ~80 files**: most
one-off scripts don't make their own network calls — they call `predict_jesup_crest.py`'s or
`predict_jesup_personal2.py`'s already-shared `fetch_*` functions, or read a static local file.
Pushing the caching down INTO those shared functions themselves (wrap the existing function body
in a nested `_raw(start)` closure, then one `ds.cached_*(...)` call around it) means every existing
caller — one-off scripts included — gets caching for free, with zero changes to the caller's own
code. Only the smaller set of scripts with their OWN direct `urllib` calls needed a real per-file
edit.

**`data_store.py` itself** is a strict LEAF module — imports only stdlib plus `live_series_cache`
and `hefs_parse` (both themselves leaves) — specifically so `predict_jesup_crest.py` /
`predict_jesup_personal2.py` can import it with no risk of a circular import; a function that needs
`predict_jesup_crest.predict()` (e.g. `nws_forecast()`) does a function-local import, not a
module-level one, to guarantee that. Everything lives under one gitignored `cache/` directory
(`cache/series/`, `cache/once/`, `cache/hefs/`, `cache/forecast/` — replacing six individual flat
`*_cache.json` files + `hefs_archive/`, all deleted). Five caching primitives, each a thin wrapper
— all the real logic lives here once, not duplicated per caller:
- `cached_series(name, fetch_fn, retention_days, overlap)` — the original per-lake live-chart
  cache (`live_series_cache.load_or_fetch`), now used by name for every (dt, value) series
  project-wide, not just Harney/Monroe/Jesup's trend charts.
- `cached_date_dict(name, fetch_fn, start, overlap_days=3, max_age_days=1)` — for the many
  `fetch_*` functions that return `{date: value}` (USGS daily values, ASOS daily rain, Wekiva/
  Mayport recent windows): skips the fetch entirely if the cache's newest key is already within
  `max_age_days`, otherwise fetches only from `(newest_cached - overlap_days)` forward. **Backward
  extension (asking for an EARLIER `start` than anything cached) isn't handled** — no caller in
  this project moves `start` backward across calls, so this is a documented limit, not a bug.
- `cached_once(name, fetch_fn, max_age_days=1)` — whole-result `{date: value}` cache for a fetch
  with no incremental parameter at all (`fetch_wekiva_rain_history()`, `fetch_mayport_surge_
  history()` — each ~26-60 politely-spaced yearly calls, only needed to rebake coefficients, not
  for routine live runs).
- `cached_datetime_dict(name, fetch_fn, start, overlap, max_age)` — the same idea as
  `cached_date_dict` but keyed by full `datetime` (not `date`), for Personal 2.0's 6-hour-binned
  `fetch_usgs_iv_6h` / `fetch_surge_recent_6h` / `fetch_rain_recent_6h` — `cached_date_dict` itself
  can't serve these (it does `datetime.date` arithmetic directly against its keys, which breaks on
  a full `datetime`), hence the separate primitive rather than overloading one function for both.
- `cached_blob(name, fetch_fn, max_age_days=30)` — whole-result cache for a one-off script's
  bespoke fetch whose result ISN'T a `{date: value}` dict (a raw USGS/NOAA JSON response, a tuple,
  a scalar) — stores whatever `fetch_fn()` returns as-is (must be JSON-serializable), no key
  transformation. Added specifically for the Tier-3 one-off scripts below, most of which return a
  `(dateTime_str, value)` peak tuple or a raw parsed-JSON blob, not a date-keyed dict. A **failed**
  fetch is never cached (the exception just propagates out of `fetch_fn()`), so a transient network
  blip doesn't get stuck returning an error for `max_age_days` — only a genuine successful result
  ever gets written to disk.

**Specific accessors built on those primitives** (replacing today's ad hoc per-script fetching):
`harney_series(navd88=True)` / `monroe_series(navd88=True)` / `jesup_series()` / `latest_harney()`
/ `latest_monroe()` / `latest_jesup()`, `jesup_with_fallback()` (returns one combined, already-
chronological real+estimated series - each point carries its own `estimated` flag; callers that
need the two-color chart line pass it straight to `build_email_charts.draw_chart()`'s
`estimated_color` series key rather than pre-splitting into two series - see that function's
docstring for why the earlier `split_estimated()` approach broke) / `ESTIMATED_COLOR` /
`JESUP_OFFLINE_GAP` (moved verbatim from `build_trend_charts.py`),
`hefs_png_bytes()` / `hefs_points()` / `flood_categories()` (one disk-cached PNG + decode per real
issuance, shared by every consumer), `jesup_harney_daily()` / `jesup_rainfall_daily()` (memoized
local-file accessors, replacing 3 independent copies of the same CSV-parsing logic), a single
authoritative `NAMED_STORM_PEAKS` list, `nws_forecast()` (thin memoized passthrough), and
`pdsi_fl03()` (NOAA climdiv PDSI for FL division 03 — was independently fetched by BOTH
`pdsi_interaction_test.py` and `soldier_creek_pdsi_test.py` before this).

**A subtlety that would have silently broken the "shared" HEFS cache**: `cache_hefs_points()`'s
key is the exact issuance string, and `build_fan_chart_data.py` / `build_correction_charts.py` must
both pass the IDENTICAL raw ISO string — not a value reparsed through `datetime` and reformatted —
or the two call sites compute different cache keys for the same real issuance and end up with two
separate caches instead of one shared one. `build_correction_charts.py`'s `fetch_gauge_hefs()` was
changed to take that raw string directly (its caller stopped wrapping it through `parse_dt()`
first) specifically to guarantee this.

**Native-datum trick for Harney/Monroe**: the cache stores NATIVE (not NAVD88-shifted) values; the
NAVD88 offset is subtracted at READ time via a `navd88=True/False` flag, so one on-disk series
serves both the HEFS-overlay code (needs native, since HEFS forecasts are published in native
datum) and everything else (needs NAVD88) without fetching twice.

**Live hotfix absorbed into this same module, later generalized**: mid-session, Lake Jesup's gauge
came back online after an outage with a single false ~10 ft reading that broke the live
predictions/email. The first fix was a Jesup-only rate/jump rule (compare each new point to the
last ACCEPTED one, capped at a hard 1.0 ft ceiling). That was then replaced, per explicit user
request, with a general cross-lake "2 of 3 votes" check (`_cross_validated()`, `_formula_corrected()`
and the `*_RESIDUAL_THRESHOLD_FT` constants): the Harney/Monroe/Jesup translation formula
(`predict_jesup_crest.predict()` plus its two new algebraic inverses, `invert_harney()`/
`invert_monroe()`) ties all three lakes together, so any ONE reading that disagrees with what the
OTHER TWO imply about it is almost certainly the bad one — drop it, use the formula's own implied
value instead. Thresholds are calibrated from the real 30-year Harney/Monroe/Jesup daily-mean
record (not guessed): Jesup/Monroe give well-conditioned checks (worst-ever daily residual 0.75 ft
/ 1.04 ft respectively, both on Ian 2022-09-29), but Harney's inversion divides by its own small
regression coefficient and amplifies ordinary model noise ~4x (worst-ever 2.53 ft on the SAME date)
— so Harney's threshold (3.0 ft) is deliberately wide, a coarse last-resort net rather than a
sensitive detector. Checks run Jesup-first against raw Harney/Monroe (the only failure mode this
project's live history has ever produced), then Harney and Monroe each against each other plus the
now-corrected Jesup, so a bad Jesup point can't loop back and falsely implicate a good Harney/Monroe
reading. `harney_series()`/`monroe_series()`/`jesup_series()` are now all three derived from one
shared `_cross_validated()` result instead of being fetched/corrected independently (a Jesup-fetch
failure is caught and treated as "no cross-check input available," never allowed to block
Harney/Monroe — see `_jesup_raw_safe()`), applied on every read (not just at raw-fetch time), so a
bad point that entered the cache before this protection existed is still cleaned up on the next
read. The same check (`cross_check_lakes()`) was duplicated — not imported, per the standalone rule
below — into `flood_alert_standalone_long.py`, applied to both of that file's independent
Harney/Monroe/Jesup bias-anchor reads (`main()`'s own, and `personal2_forecast()`'s separate one).

**Tier 3 — the one-off research scripts with their own direct fetches** (surveyed via grep +
direct reading of ~16 candidates; 6 turned out to make no live call at all — just importing shared
constants or reading local files — and needed no change):
- `check_navd88_peaks.py`, `check_hm_offset_stability.py`, `check_resolution_gap.py`,
  `check_resolution_gap2.py` — each made its own direct USGS `iv` fetch for a fixed historical
  window (a storm's peak, a calibration sample). Wrapped with `ds.cached_blob`, keyed by
  site/param/date-range, so a rerun of the script is a pure cache hit.
- `check_storm_peaks_native.py`, `check_ian_instantaneous_peak.py` — both duplicate the SJRWMD
  Zarr/Blosc/LZ4 decoder also centralized in `data_store._fetch_jesup_raw`. **Deliberately did NOT
  swap them onto `ds.jesup_series()`** — that cache is retention-pruned to 35 days (a correct
  design choice for the live trend charts, which only ever need a recent trailing window), while
  these two scripts look up storm peaks back to 2008/2022; swapping would have silently returned
  nothing for any date outside the trailing 35 days. Instead wrapped the expensive per-storm
  chunk-walk/peak-lookup calls themselves with `ds.cached_blob`, leaving the decoder duplicated on
  purpose (a correctness-safe choice, not an oversight) rather than reusing a cache with a
  retention window wrong for this use case.
- `check_feeder_creek_predictability.py`, `soldier_creek_pdsi_test.py`,
  `soldier_creek_rain_test.py` — swapped their own bespoke USGS daily-value fetchers for
  `predict_jesup_crest.fetch_usgs_dv_series()` (already `cached_date_dict`-wrapped) rather than
  adding a second caching layer. **Caught a key-type mismatch doing this**: the shared fetcher
  returns `{datetime.date: value}`, but `check_feeder_creek_predictability.py`'s own downstream
  logic (correlation against a local CSV read with string keys) assumed ISO-STRING keys throughout
  — a naive swap would have silently returned empty set-intersections everywhere. Fixed with a
  thin shim at the call site converting keys back to strings, so none of the script's own
  correlation/lag logic needed to change. Worth remembering for any future swap onto a shared
  fetcher: check what KEY TYPE the rest of the script assumes, not just whether the values match.
- `pdsi_interaction_test.py`, `soldier_creek_pdsi_test.py` — both independently fetched the exact
  same NOAA climdiv PDSI file; both now call the one new `data_store.pdsi_fl03()` accessor instead.

**429/rate-limit hardening, done in the same pass** (the user explicitly re-emphasized respecting
429 backoff partway through verifying this change): auditing every fetch touched by this migration
found `data_store._retry()` already retried on generic `URLError`/`OSError`/`TimeoutError` with a
flat backoff, but didn't give an HTTP 429 any SPECIAL treatment, and — more importantly — found
**two call sites with ZERO retry logic at all**, not just missing 429-awareness:
`data_store._fetch_jesup_raw`'s own `sjrwmd_fetch()` (the live pipeline's real, regularly-run
Jesup fetch) and `predict_jesup_crest.py`'s shared `fetch()` helper (used by nearly every `fetch_*`
function in both production files — the single most heavily-called network function in this whole
project). `_retry()` now gives 429 specifically respectful handling: honors the server's
`Retry-After` header when it sends one, otherwise backs off harder (10s × attempt) than for an
ordinary transient blip (1s/2s/3s); a non-retryable 4xx (anything but 429) now raises immediately
instead of burning attempts on something retrying can't fix. Both previously-bare call sites, plus
every raw `urllib.request.urlopen()` introduced by the Tier-3 wrapping above, now route through
`data_store._fetch_url()` to get this for free.

**Verification**: ran every modified script standalone against live data (not mocked, consistent
with this project's convention) — `predict_jesup_crest.py` and `predict_jesup_personal2.py` both
end-to-end (matching crest numbers, 9.19 ft, across a cold run and a cache-hit rerun), and all ~10
touched Tier-3 scripts individually, checking output against their own hardcoded reference values
where available (e.g. `check_navd88_peaks.py`'s LKJF1/project-peak comparison). `check_storm_peaks_
native.py`'s full rerun dropped from several minutes (cold, ~55 Zarr chunk fetches + 10 USGS calls)
to 1.9 seconds (cache hit), with byte-identical printed output. Confirmed `flood_alert_standalone_
long.py` has an empty `git diff` and an import list still limited to stdlib — the one file this
whole change was never allowed to touch.

## Dec 2026 update: cross-lake outlier rejection, gap-backfilling, and the real/estimated chart-line rewrite

Prompted by a real incident: Jesup's SJRWMD gauge came back online after a ~30h outage with two
bad (~1.4 ft too-high) readings, which at the time the only protection (`_reject_jesup_outliers`, a
Jesup-only rate/jump rule) had just been built for. Per explicit user request, that rule was
replaced wholesale with something more general, then several more bugs surfaced as its downstream
effects got reviewed end to end.

**1. Cross-lake outlier rejection** (`data_store._cross_validated()`, `_formula_corrected()`,
`predict_jesup_crest.invert_harney()`/`invert_monroe()`) — see the "Cross-lake outlier rejection"
block in `data_store.py` and this doc's existing note under the HEFS/datum migration section above
for the full design and threshold calibration (30-year residual analysis: Jesup/Monroe directions
are well-conditioned, Harney's is deliberately coarse since `BETA_HARNEY` is small enough that
inverting the formula for it amplifies ordinary model noise ~4x). Checks run Jesup-first against
raw Harney/Monroe, then Harney and Monroe each against each other plus the now-corrected Jesup.
Duplicated (not imported — this file must stay standalone for iOS Shortcuts) into
`flood_alert_standalone_long.py` as `cross_check_lakes()`, applied to both of that file's
independent Harney/Monroe/Jesup bias-anchor reads (`main()`'s own, and `personal2_forecast()`'s
separate one — the two were never sharing a single live read to begin with).

**2. `jesup_with_fallback()` only ever covered the TRAILING gap.** Correct while an outage was still
ongoing, but once the gauge recovered, a chart generated afterward showed a silent void (no real
data, no estimate) for the whole stretch the gauge was down — the function never backfilled a gap
that had already closed. Rewritten to walk the full real series and backfill EVERY gap over
`JESUP_OFFLINE_GAP`, each with its own locally-anchored bias (not one global bias, since the
Harney/Monroe-to-Jesup relationship drifts across days of different conditions).

**3. `data_store.split_estimated()` broke the instant (2) could produce more than one separate
estimated run.** It split a triples list into two parallel (real, estimated) lists and re-stitched
them by prepending "the last real point" to the estimated list — fine when there was exactly one
trailing run, but with an earlier historical gap ALSO present, the prepended anchor was the wrong,
chronologically-LATER point: the estimated line drew backward across most of the chart, plus
another spurious connector straight across the genuinely-real data sitting between the two
separate estimated runs. Symptom reported live: "stacked estimated over nonexistent data" on the
height chart and the Jeffrey predictor chart, and the real (non-estimated) line had the identical
problem in miniature — a fake flat connector straight across the gap, since it never checked
elapsed time between consecutive points either.

**Fix, per explicit user suggestion** (rather than patching the stitching further): stop splitting
at all. `jesup_with_fallback()` already returns one continuous, chronologically-ordered series with
each point carrying its own `estimated` flag — so render it as ONE line, colored per-SEGMENT by
whichever endpoint(s) are estimated, instead of two lists needing a seam. Landed in three places
that each have their own independent drawing code (no shared chart-drawing module covers all of
them):
- `build_email_charts.draw_chart()` — new opt-in `estimated_color`/`estimated_label` series keys;
  `_draw_flagged_line()` does the per-segment switch. Used by `build_trend_charts.py`'s height chart
  and `build_jeffrey_predictor.py`'s observed line.
- `build_trend_charts.draw_rate_chart()` — its own separate drawing loop (different axis/units, not
  shared with `draw_chart`), given the identical per-segment treatment plus a nearest-timestamp
  lookup (`to_rate_points_flagged`) since a rate point sits at the midpoint between two raw
  readings, not on one itself.
- `build_social_graphic_image.py`'s trailing-history line — had its own undetected copy of the same
  split-and-reconnect bug (never touched by the `draw_chart` refactor since it doesn't use that
  function at all). Same fix: one line, per-segment color.

`data_store.split_estimated()` itself was deleted once nothing called it anymore.

**4. Jeffrey Blair Abbott Predictor — bend-aware analog matching.** *(Superseded the same day by the
full curve-matching rewrite below - kept here for the record of how the problem was first
diagnosed.)* The similarity feature vector (height, trailing-WEEK-average rate, trailing rain)
couldn't distinguish "still rising steadily at this week's pace" from "rose fast then just crested
and is turning over" — two very different shapes that can share a similar week-average number.
Added a 4th feature, `bend` (a `BEND_WINDOW_DAYS = 2` short-term rate minus the week-average rate —
negative means decelerating/already turning over relative to the week trend), z-scored like the
other three. Moved a real match from 3 days post-crest to 1 day post-crest on the live data this
was built against (tighter visual alignment through the crest on the chart, not just a
coincidentally-close number) — but still only a single-point snapshot comparison, not a curve one;
see below for why that ceiling mattered enough to replace the whole approach.

**5. Crest-marker tag box had no visual link to its own point.** `draw_chart`'s anti-overlap search
(trying several above/below/shifted candidate positions for the tag box) could leave the box
sitting well to the side of the crest dot with nothing connecting them. Added a thin leader line
from the dot to whichever edge of the box ends up facing it, drawn after the anti-overlap search
finishes (so it points at wherever the box actually landed) and before the box itself (so the box's
own fill cleanly covers the line's far end).

**6. Social card `rise_remaining` used the wrong "peak."** The hero number's `peak` deliberately
searches BOTH the forecast AND the real/trailing-history points (an earlier, separate fix — see
this stat's own history further up in this doc — so the headline number can never understate an
already-recorded high). But `rise_remaining` reused that SAME combined `peak` to decide "is there
still rise ahead" — so a past historical high sitting just above the current level, with the
forecast already clearly declining, still produced a small positive `rise_remaining` and the card
said "RISE REMAINING: 1 IN" over a visibly-declining chart. Split into a separate `future_peak`
(forecast series only, matching what `SOCIAL_CARD_SPEC.md` always specified for this particular
stat) used only for the rise-remaining/receding decision; the hero number's own `peak` is unchanged.

## Dec 2026 update: Jeffrey Blair Abbott Predictor rewritten to match full storm CURVES (DTW), not a single-point snapshot

Prompted by the user asking for a Gamma/unit-hydrograph parametric fit, then - after seeing a
second opinion on the tradeoffs - explicitly choosing direct curve comparison instead. The
rejected alternative is worth recording: fitting a Richards/Gamma curve to this basin's storms
first, then comparing fitted parameters, was considered and dropped because (a) Jesup's level is
governed as much by St. Johns River backwater (Harney/Monroe) as by local rain, producing messy,
asymmetric shapes a generic equation would distort before the comparison even started, and (b) this
project doesn't need a fitted equation to extrapolate anyway — the projection has always borrowed
the matched analog's own REAL continuation, never a synthetic curve, so curve-fitting would only
ever have helped the matching step, which direct comparison does more simply.

**New method** (`build_jeffrey_predictor.py`, `find_storm_analog()`/`dtw_align()`/`find_onset()`/
`build_sequence()`): candidates are the 7 `NAMED_STORM_PEAKS` ("all the storms on record"), each
represented as its own onset-to-(crest + `STORM_POST_CREST_DAYS=10`) CURVE, not a single day's
snapshot — and matched against the live event's own onset-to-now curve, whatever length that
currently is ("as many days as needed to capture the full curve," per the user's own words).
- **Onset-aligned, baseline-subtracted**: t=0 at `find_onset()` (see below), delta_y = height minus
  height at onset — two storms with the same net rise from different starting lake levels compare
  as alike, rather than by absolute elevation.
- **Compared via Dynamic Time Warping** (`dtw_align()`, hand-rolled — no scipy/dtaidistance) over
  `(delta_y, rate-of-rise, Harney-minus-Monroe)` triples, z-scored across the pool of points
  actually being compared (this match set only, not the whole 30-year record). DTW lets one storm's
  rise run faster/slower than another's and still align correctly.
- **Plus a separate antecedent-stage term**: the absolute difference between each storm's own
  starting lake level, z-scored across the 7 candidates and summed with the (also z-scored) DTW
  distance — per explicit user instruction, since Jesup's floodplain storage geometry changes once
  water spreads out of the main channel, so similar-shaped rises from very different base levels
  aren't equally good analogs.
- The Harney-minus-Monroe dimension needed two new `data_store.py` accessors neither of which
  existed before: `harney_daily()` (the merged CSV already had an `harney_gage_height_ft` column,
  but `jesup_harney_daily()` never exposed it) and `monroe_daily()` (no merged file at all for
  Monroe — loads `monroe_dv.rdb` directly, same RDB-parsing pattern `fit_navd88_coefficients.py`'s
  own `load_dv_simple()` already used). `chart_markers.storm_crest_dates()` is a small new public
  accessor for the crest-date cache `storm_rate_markers()`/`storm_label_for_day()` already build.

**`find_onset()`'s real subtlety** (worth remembering if this ever needs touching again): a naive
"walk backward from end_day while the rate stays above a floor" doesn't work, because end_day (a
storm's crest, or "now" sitting at/just past its own crest) typically has a rate near ZERO by
definition — that's what makes it a crest. Walking back from there terminates almost immediately.

## Late-window rain feature (Personal 2.0) + a backtest/live validation gap found and fixed

**Nicole's documented, long-standing worst miss is fixed**: -0.83 ft -> -0.15 ft (regime-hybrid
numbers, i.e. what's actually live), an 82% cut. Mechanism: `burst_b`/`burst_l` (the existing
worst-24h-anywhere-in-window features) can't distinguish a burst early in the forecast window
(the basin has days left to respond before the target time) from one landing in the last day
(no response time left) - exactly Nicole's documented failure mode. New `late_window_rain()`
feature (`backtest_personal2.py`, mirrored in `predict_jesup_personal2.py`): total rain
specifically within the last `LATE_WINDOW_STEPS` of the k-step horizon. Window length swept at
1/1.5/2/3/4 days via leave-one-event-out backtest; 1 day (4 steps) won clearly on storm-crest
accuracy (the explicit goal), and also improved general RMSE despite not being tuned for it.
Baked into `baked_personal2_coefficients.py` for all k=1..32, both STORM/ORDINARY regimes.

**Also tested and rejected**: adding routed Harney (current value + trend) as an extra feature to
Monroe's own forecast - the THIRD independent test harness this session (after two simplified
reconstructions) where this specific idea hurt Ian. Retired for good.

**Found while diagnosing Fay's miss (now the single worst case, -0.41 ft): `backtest_personal2.py`'s
own `__main__` validation never actually exercised the regime-switching hybrid** described in the
"regime-switching hybrid deployed" section above - it always called `fit_ahead`/`*_stage1_beta`
with their `weighted=True` default, silently validating "what if we always weighted" rather than
what `personal2_forecast()` actually does live (compute the regime ONCE per issue time via
`is_storm_regime()`, use that single weighted/unweighted choice for both gauges). A real gap
between this file's reported numbers and deployed behavior that predates this session's changes.
Fixed by adding `regime_hybrid_predict()` and a second reporting section that mirrors live
behavior exactly; the true live-equivalent numbers turn out even better than the pure-weighted
ones first reported: mean|miss| 0.210 ft (vs 0.214 pure-weighted), general 2022 RMSE 0.268 ft
(vs 0.284 pure-weighted) - both also better than the documented pre-feature regime-hybrid
baseline (0.242 / 0.274).

Diagnosed Fay's remaining miss directly (`diagnose_fay_miss.py`): her issue time IS detected as
storm regime, but the WEIGHTED Harney fit overshoots badly for her specifically (12.29 ft
predicted vs ~10.95 ft actual, which barely moves for her entire 8-day window - she's a slow,
extended soaker, not a sharp riser) while the unweighted fit nearly nails it (11.71 vs the same
~10.95, small enough that Monroe's accurate prediction carries Jesup to a -0.02 ft miss instead
of -0.41). Tested forcing Harney alone to always use unweighted coefficients regardless of regime
(`test_harney_always_unweighted.py`) - fixes Fay (-0.41 -> -0.22) but breaks Milton worse
(+0.26 -> +0.63, since Milton genuinely needs weighted Harney), net mean|miss| 0.210 -> 0.253.
Rejected: the existing same-regime-for-both-gauges design is already the better overall choice;
Fay is simply the one case where the detector's binary call doesn't suit the storm it fired on -
an accepted cost of a binary, not continuous, regime switch, not a new bug to chase further
without a different idea (e.g. a continuous blend weight rather than an on/off switch, untried).

**Continuous blend weight tried next (`test_continuous_regime_blend.py`) and rejected -
worse than the binary switch, not better.** Blended weighted/unweighted predictions by how far
the single worst-exceeded signal sat above its own threshold (`excess_ratio`), swept scale=1/2/4.
Result: Fay only partially improves even at scale=4 (-0.41 -> -0.25, still blend=0.59 - her
`excess_ratio` of 3.37 saturates the blend toward full-weighted at every scale tried) while
**Milton gets dramatically worse** (+0.26 -> +1.06 to +1.14 across all three scales) - his own
triggering signal barely clears its threshold (`excess_ratio`=1.11) despite Milton being the
most severe storm in the set, so the blend starves him of the weighted fit he actually needs.
Root cause: "ratio above whichever single threshold fired" is a poor severity proxy - it reflects
which signal happened to cross first, not how much weighting the event actually warrants (a
sustained-rain trailing-sum signal like Fay's is naturally prone to large ratios for any long
soak, while a sharp riser like Milton can clear its threshold by only a little despite being far
more severe overall). Not revisited further this round; a real fix would need a properly
validated severity measure (e.g. a trained regression target, not an ad hoc ratio), not a
different scale on this same proxy.

**Delta-magnitude severity blend tried next and works well** (`test_delta_severity_blend.py`):
severity = max(|unweighted-predicted Harney delta|, |unweighted-predicted Monroe delta|) instead
of excess-over-threshold. Correctly separates Milton/Ian (large, ~2-3.6 ft predicted delta) from
Fay (modest, ~0.9 ft) - the OPPOSITE of what excess_ratio showed - because it mirrors the actual
mechanism magnitude-weighted fitting exists for (weighting training samples by |actual delta|),
not an arbitrary threshold crossing. Swept (low, high) blend-ramp bounds: (1.0, 2.5) ft wins
clearly, mean|miss| 0.210 -> **0.140** ft at K=32 (pre-bias-anchor-fix numbers, see below) with
Fay nearly perfect (-0.02 ft). **Not yet integrated into production** - `personal2_forecast()`
currently computes the regime ONCE per issue time for the whole trajectory; this severity measure
is k-specific (an unweighted Harney/Monroe delta computed AT a particular k), so wiring it in
requires a real decision about whether severity/blend should be computed per-k or still once per
trajectory (using which k as the representative one). Left as a validated, promising, pending
architecture decision rather than rushed in.

## Found and fixed: the live bias-anchor was never replicated in backtest_personal2.py - affects every number this project has ever reported from this harness

While diagnosing the K=4 (1-day) "normal day" error (1.07 in mean vs the user's 0.25 in target,
discovered while investigating the user's clarification that their accuracy targets are for the
1-day horizon specifically, not 8 days), found the mean error was almost entirely a constant
+1.00 in SIGNED bias, not noise. Traced to: `personal2_forecast()` anchors EVERY live forecast
with `bias = actual_jesup_now - jesup_translate(harney_now, monroe_now)`, added to every future
k's prediction - but `backtest_personal2.py`'s own `__main__` validation NEVER applied this
anchor, for any K, at any point in this project's history. `check_translate_same_day_bias.py`
confirmed the raw translate formula itself carries a persistent **+1.06 in same-day bias across
all 18 years of data** (2008-2026, n=6801) - not a forecast-model artifact, baked into the fixed
JB0/JBH/JBM/JBI coefficients - which the live anchor was always correcting for and this backtest
was not. (Verified the translate formula itself is NOT the bug: `jesup_translate`'s native-datum
coefficients and `predict_jesup_crest.py`'s `p1.predict` on NAVD88-adjusted inputs produce
IDENTICAL output on real data to 3 decimals - just two equivalent parameterizations, no
discrepancy there.)

Fixed via `live_bias(issue_dt)`, wired into all four `backtest_personal2.py` validation sections
(pure-weighted and regime-hybrid, both event-miss and general-RMSE). Corrected K=4 (1-day)
numbers: NORMAL mean|error| **1.07 -> 0.37 in** (much closer to the 0.25 in target - most of the
gap was this harness bug, not a real model deficiency), RAPID max|error| 20.7 -> 16.9 in (the
Ian-onset outlier, see below, persists but shrinks). Corrected K=32 (8-day) regime-hybrid numbers:
Fay -0.41 -> -0.32 (better), Milton +0.26 -> +0.13 (better), but **Ian +0.00 -> -0.33 (worse)** -
the anchor is a snapshot taken at issue time, and over a full 8 days that snapshot can go stale in
either direction; it isn't a universal improvement at long lead, consistent with it being a
real, already-deployed design trade-off rather than a bug to chase further. Net K=32 regime-hybrid
mean|miss|: 0.210 -> 0.250 ft; general RMSE: 0.268 -> 0.274 ft (both slightly worse at this long
horizon, while K=4 improves enormously) - the late-window-rain feature's RELATIVE benefit over no-
feature is unaffected (bias is a constant added equally to both, computed independently of which
downstream feature set produced h/m), so that earlier win stands; only the absolute baseline
numbers this project has quoted for 18+ months are revised by this fix.

**User's 1-day target context, now that this is fixed**: NORMAL conditions sit at 0.37 in average
error, within striking distance of the 0.25 in target. RAPID-RISE max error is 16.9 in, almost
entirely driven by Hurricane Ian's literal onset (2022-09-28 00:00 UTC) - a single historically
unprecedented event (future 1-day local rain = 6.52 in, around the 99.7th+ percentile of the
entire 2008-2026 record) where Harney/Monroe were still completely flat (trend ~0.01-0.02 ft)
right before the rise began. Excluding just that one event's 8 correlated samples, the worst
remaining rapid-rise case drops to 6.6 in (a non-tropical system, 2022-04-01) - most of the 66
rapid-rise samples in 2022 already sit near or under the 3 in target (median 2.5 in, p75 3.2 in).
Tried hinge terms on extreme future-rain (`test_quad_rain_1day.py`, after a raw quadratic term
first caused catastrophic numerical instability from collinearity with the linear rain term -
coefficients blew up to the thousands of feet, a pure fitting artifact, not a real finding) -
only marginal help on the Ian-onset case (20.7 -> 19.9 in before the bias fix). This specific
outlier looks like a genuine out-of-training-distribution extrapolation limit, not something
incremental feature engineering closes easily - worth flagging honestly rather than continuing to
chase with more features on the same linear-regression paradigm.

**Also tried and rejected at K=4: a shorter TREND_LOOKBACK_STEPS** (`test_short_trend_lookback_
k4.py`). `TREND_LOOKBACK_STEPS=4` (24h) is applied uniformly to every k, chosen for the 8-day
model specifically to avoid noise amplification when extrapolated far - hypothesized that a
fresher 1-2-step (6-12h) trend reading might help at k=4 specifically, where there's no long
extrapolation to amplify noise into. Result: WORSE at every shorter lookback tested, on both
metrics - NORMAL mean error 0.37 -> 0.41-0.44 in, RAPID max error 16.9 -> 17.1-17.4 in. The
24h lookback's noise-damping benefit apparently outweighs freshness even at the shortest
practical horizon; not revisited further.

**State of the user's 1-day targets after this round**: NORMAL 0.37 in (vs 0.25 in target - a
1.5x gap that resisted the two most obvious fixes tried, and may be close to this architecture's
practical noise floor). RAPID max 16.9 in, but driven almost entirely by one historically
unprecedented event (Ian's literal onset); median of the 66 rapid-rise samples is 2.5 in,
already under the 3 in target. The honest framing: most of the 1-day accuracy problem turned out
to be a measurement bug (the missing bias anchor, now fixed), not a modeling deficiency - what's
left is a much smaller, harder residual, concentrated in one extreme outlier rather than spread
broadly.
## Found and fixed: live_bias() isn't persistent - it spikes and decays on a ~day timescale during extreme events, not a constant offset

The "Ian +0.00 -> -0.33 (worse)" result noted just above (the K=32 bias-anchor fix helping at
short lead but hurting at 8-day lead) was the first hint of this, dismissed at the time as "a
real, already-deployed design trade-off." Chasing WHY rapid-rise error grows with lead time (user:
"yes please keep chasing") surfaced a second, distinct facet beyond the already-known Ian-onset
undershoot: a RECESSION-phase overshoot - the model predicts Jesup staying elevated for longer
than it actually does, once a forecast is issued at/after Ian's crest. `diagnose_rapid_growth.py`
showed this isn't noise: every worst rapid-rise sample with a target date AT the crest
(2022-09-29/09-30) is a large UNDERSHOOT (actual higher than predicted), while every one with a
target date AFTER the crest (2022-10-01 onward) is a large OVERSHOOT - two cleanly separated
failure modes, not one.

`diagnose_recession_overshoot.py` isolated the cause: issuing from right after the crest (fresh,
already-correctly-declining real Harney/Monroe in hand), BOTH the ordinary and storm-regime
(weighted) Harney/Monroe forecasts were reasonable - the overshoot came from `live_bias()` itself.
`live_bias(issue_dt) = actual_jesup_now - jesup_translate(harney_now, monroe_now)` is a single
snapshot, added UNCHANGED to every k-ahead prediction - a correct approximation when the model-vs-
actual gap is persistent (the ordinary-conditions regime this was validated against), but wrong
whenever the gap itself is transient. `diagnose_bias_decay.py` confirmed this directly: at issue
2022-09-29 00:00, `live_bias`=+2.067 ft; the TRUE bias at the target time just 2 days later
(computed from the actual future Harney/Monroe/Jesup readings) was only +0.357 ft - 83% of the
snapshot had already decayed away, and projecting it forward unchanged explains most of that
sample's -14.4 in error by itself. `check_bias_decay_systematic.py` confirmed this generally, not
just for one cherry-picked sample: across 136 rapid-rise samples (days 2/4/6/8, 2022), correlation
between realized error and (true_bias_at_target - bias_used_at_issue) = **0.638**. This also
explains the EARLIER-known undershoot the same way, just mirrored: issued well before the crest,
`live_bias` is still near zero (the gap hasn't opened yet) while the TRUE bias at the target time
(right at the crest) is large and positive - the model has no way to anticipate a gap that hasn't
opened yet, so it undershoots. Same root cause, both directions, visible at different points along
the event's timeline.

**Fix**: decay `live_bias()` over the forecast horizon instead of applying it at full strength
regardless of lead time - `decayed_bias(bias, k) = bias * 0.5**((k/STEPS_PER_DAY)/BIAS_HALF_LIFE_DAYS)`
in `backtest_personal2.py` (mirrored inline in `predict_jesup_personal2.py`'s
`personal2_forecast()`, per that file's no-dependency-on-the-validation-harness convention).
`test_bias_decay_fix.py` swept half-lives 0.5-64 days against the full day-by-day metrics (not
just Ian): shorter than ~2 days actively HURTS normal-day accuracy (the original bias-anchor fix
correctly relies on persistence in ordinary conditions, and a too-fast decay throws that away);
**8.0 days dominates or ties every other candidate** on both rapid-mean and normal-mean error at
every single horizon day 1-8. `check_nicole_with_decay.py` confirmed the fix isn't an Ian-specific
curve-fit - it improves nearly every Nicole sample checked too, with only trivial (<0.2 in)
exceptions.

## Live model selection for the social card: built, validated, then superseded by a simpler fixed default

Built a live rolling comparison (`choose_active_model()` in `build_social_graphic_data.py`) that
re-evaluates, every cycle, which of NWS/Personal 2.0 has been more accurate over the trailing
`ROLLING_WINDOW_DAYS=10` days of the CURRENT event specifically (not historically), and switches
the social card's displayed forecast to match. `simulate_live_selector_2026.py` validated it
against the real 2026 event: Always-NWS 1.19in, Always-P2.0 0.71in, live selector 0.72in (1 switch,
Nov 18->19) - essentially matches the better model with only a single day's lag, for 1-day-ahead
accuracy specifically.

**But 1-day-ahead accuracy and peak-height accuracy are different, uncorrelated skills** -
`check_selector_peak_accuracy.py` found the live selector's day-to-day pick agreed with whichever
model was actually the better PEAK predictor only 9/23 days (39%), and scored worse on mean peak
miss (10.10in) than simply always showing Personal 2.0 (7.47in) - because Personal 2.0 wins on
peak accuracy specifically more often than its short-term wobbles would suggest, and the live
selector's resolved-error criterion has no way to know that in advance (a peak can't be scored
until after it's happened). Tried to fix this several ways, each tested against the real 2026 data
(and the adaptive-lead idea additionally against all 6 named storms, having been burned before by
single-event conclusions - see the rain30/adaptive-lead notes elsewhere in this file):
- **Longer resolution lead** (`check_selector_resolve_lead.py`): 1/3/4-day leads instead of 1-day -
  10.10in/9.96in/10.17in mean peak miss, 39%/48%/35% agreement. None beat always-P2.0's 7.47in.
- **Adaptive lead via rate-of-change** (`check_adaptive_lead_multi_storm.py`): fast-rising ->
  longer/wider lead, slow -> shorter/tighter, tested across all 6 storms, not just 2026 - 4.41in
  mean miss / 33% agreement, actually WORSE than a plain fixed 1-day lead (3.72in / 57%), and both
  worse than always-P2.0 (2.84in).
- **Flipping the live selector's default** from NWS to Personal 2.0 while under the minimum-
  comparisons threshold (`check_default_flip_2026.py`): for 2026, this just degenerates to
  always-P2.0 (P2.0 won from day 1, so the rolling comparison never had a reason to switch away) -
  0.71in day-to-day / 7.47in peak miss / 0 switches, vs the shipped default=NWS's 0.72in / 10.10in
  / 1 switch. Better on both axes for this event, but only because P2.0 happened to win
  immediately; doesn't change the fundamental peak-vs-day-to-day mismatch above.
- **Weighted ensemble instead of winner-take-all** (`check_weighted_ensemble_2026.py`): inverse-
  rolling-error blending beats the winner-take-all pick on 1-day-ahead accuracy (0.63in vs 0.72in)
  but is very slightly WORSE on peak accuracy (7.59in vs 7.47in) - the day-to-day and peak metrics
  pull in different directions even under blending, not just under a hard switch.

**Conclusion, and what shipped instead**: no variant of "pick live based on recent resolved
error" reliably improves peak accuracy, because peak accuracy fundamentally can't be scored until
the peak has already happened - by the time there's enough resolved same-event data to trust a
live comparison, the window where it would have mattered for THIS peak has often already passed.
Per explicit user decision, the email's own social-card images now skip the live-selector pick
entirely: `build_social_graphic_data.py`'s `__main__` takes an optional `'nws'`/`'personal2'` CLI
arg (default `'personal2'`) that forces which model's forecast gets rendered, bypassing
`choose_active_model()`'s result (that function and its rolling log are kept running every cycle
regardless, for any future research - just no longer wired to what gets displayed). Personal 2.0
was chosen as the fixed default per the earlier, separately-validated historical backtest
(`compare_p2_vs_nws_during_floods.py`): mean|miss| 2.03in vs NWS's 3.87in across 6 named storms,
winning head-to-head on 32/42 forecasts - a real, stable edge, as opposed to the current-event-only
live comparison above which turned out not to track the thing (peak accuracy) that matters most for
the card's own headline stat. `build_social_graphic_image.py` takes the same CLI arg (reads/writes
the matching `_nws`-suffixed files) so a second, NWS-forced rendering of both card variants (public
and personal/property-threshold) can be generated alongside the default Personal-2.0 ones -
`build_everything.py` now runs both. `email_social_card.py`'s email body shows the Personal-2.0
cards at the top (as before) and the NWS-forced cards appended at the very end of every email (both
public and personal sends), for direct comparison - see `build_report_html`'s `end_card_html`.

## Real bug: NOAA's HEFS chart is NAVD88, not "native" - caused a false HEFS-reject AND a visible email offset

User-reported ("you draw real data on the nws prediction png files, please fix the offset") after
independently noticing the email's correction charts (`harney_correction.png`/`monroe_correction.
png`) showed the green "actual" overlay sitting well above NOAA's own forecast line, and separately
suspecting the live dashboard's NWS data generally. Investigated both - the dashboard's absolute
values turned out fine (NWS's JSON API already converts to NAVD88 explicitly; the historical
backtest scripts' bias-anchoring design cancels out any constant datum offset by construction -
confirmed by checking the actual math), but the correction-chart overlay was a real, separate bug.

**Root cause**: every consumer of `hefs_parse.py`'s parsed HEFS chart values (`check_matches_
reality`, `build_fan_chart_data.py`, `build_correction_charts.py`, `flood_alert_standalone_long.
py`) assumed the chart's y-axis was in NOAA's "native"/local-gauge-datum stage (the same
convention the legacy RVF text bulletins use, and the same one `harney_series(navd88=False)`/
`monroe_series(navd88=False)` return) - a documented assumption, never actually verified.
**It's wrong**: the HEFS chart is calibrated off the NWPS gauges API's flood-category thresholds,
which are in NAVD88. Confirmed directly (`check_offset` investigation): parsed HEFS median values
land within ~0.3 ft of real NAVD88 data at matching dates, but ~1.5-1.8 ft off real "native" data -
far too large to be genuine short-lead forecast error, and matching `HARNEY_NAVD88_OFFSET`/
`MONROE_NAVD88_OFFSET` almost exactly.

**Two real consequences, one cosmetic-but-harmless one**:
1. `check_matches_reality` compared a "native" live value against the (actually NAVD88) chart,
   so it was failing on essentially every real chart (`live reading (11.96) falls outside this
   HEFS chart's own near-term band (10.35-10.38 ft...)` - seen live this session) - needlessly
   discarding real NWS ensemble uncertainty and falling back to the plainer model-based curve far
   more often than necessary.
2. `build_correction_charts.py`'s `render_png_overlay` placed the real-data green line using this
   same wrong "native" convention while the pixel calibration it draws onto is genuinely NAVD88 -
   a direct, visible ~1.5-1.8 ft vertical offset between the green "actual" line and NOAA's own
   forecast line on `harney_correction.png`/`monroe_correction.png`, confirmed by rendering before/
   after: the green line now sits right alongside NOAA's own line instead of floating ~1.5 ft above
   it.
3. The `h_lo/h_med/h_hi` NAVD88-offset subtraction inside `build_fan_chart_data.py`'s and
   `flood_alert_standalone_long.py`'s own HEFS-band-width code was harmless (applied identically to
   lo/med/hi, so it canceled out in the lo-to-med / med-to-hi differences that actually get used) -
   removed anyway for correctness/clarity, not because it was silently wrong.

**Fix**: `hefs_parse.py`'s module docstring and `check_matches_reality`'s docstring now state NAVD88
explicitly (with the confirming numbers, so this doesn't get re-assumed wrong again). Every call
site that was adding/subtracting a NAVD88 offset around a HEFS-parsed value had that removed;
every call site comparing a "live value" against a HEFS chart now passes the plain NAVD88 reading
(`last_harney`/`last_monroe`/`ds.harney_series(navd88=True)`, not `+ HARNEY_NAVD88_OFFSET`).
Fixed in both the live pipeline (`build_fan_chart_data.py`, `build_correction_charts.py`) and the
standalone iOS alert script (`flood_alert_standalone_long.py`, kept in sync per this project's
established convention) - left `archive/`'s copies alone (dead code).

## Personal 2.0 chart bands never used the severity-based error predictor - only a printed warning

User-reported ("I am suspicious of the error bars on the personal graph... not including the new
error prediction info"), correctly. The severity calibration built earlier this session (`|error|
(in) = 0.091 + 1.856*severity + 0.0478*k`, from `build_error_predictor_v2.py`) was only ever wired
into `predict_jesup_personal2.py`'s printed "CONFIDENCE NOTE" warning - never into the actual chart
band width. `build_fan_chart_data.py`'s Personal 2.0 band comes purely from `rmse_at_p2(step)`, a
static lookup into `per_horizon_rmse_personal2.json` keyed ONLY by lead time, blending calm and
storm days into one historical average with zero sensitivity to current conditions - confirmed
concretely too wide at short lead during confirmed-calm regime (k=1, 6 hours out: ~1.6in RMSE,
non-monotonic versus k=2-6, an artifact of averaging calm+storm days together).

v2's calibration formula couldn't just be dropped in as a replacement, though: it was only fit on
k=16/32 (4/8-day) samples, and extrapolating it to short k gave WORSE numbers than the existing
static curve (checked directly: 0.282 ft predicted at k=4 vs the static curve's own 0.130 ft -
backwards from what's needed). `build_error_predictor_v3.py` refits the same `a + b*severity + c*k`
form across the full k=1..32 range actually used by the chart (every 3rd day, 2008-2026, same
train/holdout split as every other check this session - 2022 and 2026 excluded from fitting, tested
out-of-sample on both): `|error|(in) = 0.155 + 1.883*severity + 0.0452*k`. Calibration MAE 0.76in
(train) / 0.85in (2022) / 0.89in (2026) - consistent, no overfitting collapse out-of-sample. At
k=1 (6h out) specifically: real mean|error| is 0.18in and the new formula predicts 0.20in at
severity=0 - compare the static curve's 1.63in for the same lead time, the exact overstatement that
prompted this fix. Severity is rarely high at short lead (median severity at k=1 is 0.014, p90 is
only 0.035 - BLEND_HIGH=0.5), so most of the time the short-lead band is now correctly tight; it
still widens properly at longer lead and/or elevated severity (at k=32, severity=0.6: 2.73in vs the
static curve's 3.29in - closer to actual, not narrower across the board).

**Wired in**: `personal2_forecast()` (`predict_jesup_personal2.py`, mirrored in
`flood_alert_standalone_long.py`) now returns `severity` as a 5th element of each `traj` tuple
(`(k, h_k, m_k, j_k, severity)` - was a 4-tuple; every consumer updated, archive/ left alone).
`build_fan_chart_data.py`'s new `p2_band_ft(k, severity)` uses the v3 calibration directly for
Personal 2.0's own chart band; `rmse_at_p2()`/`per_horizon_rmse_personal2.json` are UNCHANGED and
still used for NWS's own fallback band when HEFS can't be parsed - a different, unrelated use of
the same curve, not touched by this fix. Verified visually: the live chart's band is now visibly
tight near "now" and widens through the forecast horizon and around the secondary predicted rise,
instead of the previous near-uniform width regardless of lead time or current conditions.

## Installed real Tesseract OCR - fixes the runtime-caption anchor, but a smaller residual gap remains

After the NAVD88 datum fix above, user reported the correction-chart overlay still looked "off by a
bit." Investigated further: `hefs_parse.py`'s `read_model_runtime()` (real OCR via pytesseract) was
already written specifically for this class of problem, but `pytesseract` the Python package was
installed with no actual Tesseract binary behind it - every call silently raised and fell back to
the assumed `issued_iso`. Confirmed this was live and consequential: for the current cycle, the
chart's own printed "Model runtime" caption reads Dec 8, 7:00 AM EST, while the assumed `issued_iso`
was Dec 9, 7:42 PM EST - a 36.7-hour anchor error, well inside the "~9 hours to 4 days" range this
project's own comments already anticipated.

**Fixed**: installed Tesseract OCR (`winget install UB-Mannheim.TesseractOCR`, resolved automatically
via `hefs_parse.py`'s existing `_TESSERACT_CANDIDATES` fallback path - no code change needed).
Verified `read_model_runtime()` now returns the correct anchor (confirmed against the caption text
read directly off the image) and that it measurably changes the overlay's pixel placement (diagnostic
script: the same real data point lands at a completely different x-pixel - e.g. x=36 vs x=-54 - under
the two anchors, with 382/428 vs 236/428 points surviving the plot-bounds clip).

**Honest remaining gap**: after this fix, a smaller (~0.5-0.7 ft, down from ~1.5-1.8 ft) visual gap
still shows at the handoff between NOAA's own plotted "observed" portion and this project's green
overlay on `harney_correction.png`. Tried to pin down the exact source by sampling the chart's own
"observed" black-line pixel color directly (bypassing `hefs_points_from_pixels`, which only decodes
the colored forecast band) - inconclusive: the near-black pixels found at a given column mixed in
axis-label text and gridline artifacts along with the actual trace, and didn't resolve to a
physically sane value. The FORECAST portion of the same chart (blue/purple band) does agree with
real NAVD88 data to ~0.25-0.3in (see the NAVD88 fix above) using the exact same y-calibration this
gap-check also used, which argues against a remaining bug in our own pixel math specifically for the
forecast region - so if there's a real residual issue, it's most likely isolated to how NOAA's own
"observed" portion is sourced/assimilated (possibly a different, more-processed feed than the live
USGS instantaneous reading this project fetches independently), not a repeat of the same datum bug.
**Resolved - NOAA's own chart, not ours; AND found the real reason the overlay still doesn't line
up with NOAA's own black line specifically.** Per the user's own suggestion ("generate the nws png
files, perhaps that will clarify things"), pulled the cached GENF1 HEFS PNG directly - NOAA's own
unmodified chart, no overlay of ours anywhere near it - and the gap between NOAA's own "observed"
(black) and "forecast" (blue) lines is visibly there already, confirming it isn't something our
code introduces. Checked SNFF1 (Monroe) the same way: its observed-to-forecast handoff is seamless,
no gap - so it's not a universal HEFS quirk, it's specific to GENF1 at this issuance.

Went further (user asked directly: "do your overlays align with observed?") and isolated NOAA's
own black line's true pixel trajectory (scanned many x-columns across the Observed region,
filtered out scattered text/gridline artifacts by keeping only the cluster that varies smoothly
and continuously across every column - the real line, not a label). Converting that trajectory
through this project's own `y_to_val` calibration and comparing to real NAVD88 data at the same
dates: a remarkably consistent **+1.17 to +1.20 ft** gap across 9 independently-sampled columns -
not noise, a real systematic offset, and close to `HARNEY_NAVD88_OFFSET` (1.300). Strong evidence
that **NOAA draws the Observed portion of this chart in native/local-gauge datum but the Forecast
portion in NAVD88 - two different datums in the same image.** This is consistent with everything
seen so far: the forecast portion (calibrated via the same category-line y_to_val) agrees with
real NAVD88 data to ~0.25-0.3in (see the datum fix above), while the observed portion does not and
never will, through no fault of this project's own calibration or `render_png_overlay` placement -
our green overlay is plotted correctly, consistently, in NAVD88 everywhere; NOAA's own pre-issuance
line simply isn't in the same datum as their own post-issuance line. Not something to "fix" by
splitting our own overlay into two datums depending on x-position - that would make it internally
inconsistent relative to the forecast portion, which is the actually load-bearing comparison. Could
optionally stop drawing the overlay into NOAA's own pre-issuance x-range at all (avoiding the
visual gap entirely by just not extending that far left) if the cosmetic mismatch is worth more
than the extra few hours of trailing context - not done yet, flagging as a real option if asked.

## Dashboard auto-publish to GitHub Pages

Per explicit user request, every successful email send now also publishes the regenerated
`dashboard/` checkout to GitHub Pages - live at https://antgiant.github.io/lake-jesup-dashboard/
(`email_social_card.py`'s new `publish_dashboard()`, called right after the email sends). Copies
`fan_chart_artifact.html` to `index.html` (GitHub Pages' default landing page) and pushes. Needed
a `.nojekyll` file at the dashboard repo's root - GitHub Pages runs everything through Jekyll by
default, which was rendering `README.md` as the site instead of serving the real `index.html` raw;
`.nojekyll` disables that processing entirely.

**Force-push was the first design, reverted per explicit user decision.** The original plan
amended a single commit and force-pushed every cycle (zero history growth regardless of how often
it fires) - but `git push --force` is specifically blocked by this environment's permission
classifier (reasonably: force-push is a hard-to-reverse operation), which would have blocked the
routine, fully-unattended 30-minute cycle every single time. User's call: `publish_dashboard()`
does a plain `git commit` + `git push` each cycle instead (recent history stays normally browsable,
matching the user's own stated preference - "keep a history of previous posts accessible"), and a
SEPARATE script, `scrub_dashboard_history.py`, squashes everything older than a retention window
(default 7 days) into one synthetic commit via a one-time force-push - meant to be run
manually/periodically, not wired into the automatic cycle, so the one genuinely risky operation in
this whole pipeline stays something a human actually triggers.

## Public repo split: lake-jesup-forecast + lake-jesup-dashboard

Per explicit user request, split into two public repos (this one, and a sibling `dashboard/`
holding only generated output), with a local-only private parent (`Scratch1`) that is never pushed
anywhere, holding `personal_thresholds.py`/`personal_email_config.py` (real values) one directory
above both. Every script's file I/O anchored to its own location (`os.path.dirname(os.path.
abspath(__file__))`), not cwd, so the pipeline runs correctly regardless of invocation directory -
see each script's own `DASHBOARD_DIR`/`BASE_DIR` comment. Full privacy sweep done before any push
(grepped every text file for the real threshold values, email addresses, and push-notification
token/group-id; found and scrubbed several AGENTS.md mentions the first pass missed - a real email
address and the real threshold values had been documented inline in the project history). The
Windows scheduled task and personal_email_config.py's PROJECT_DIR were updated to point at the new
paths - verified via a full 9-step pipeline smoke test (including both NWS-forced variants) before
either repo was pushed.

Before -> after (half_life=8.0 days), full 2022 holdout, `daily_breakdown_all_days.py`:

| day | rapid max (in) | rapid mean (in) | normal mean (in) |
|---|---|---|---|
| 1 | 16.9 -> 17.2 | 2.2 -> 2.1 | 0.37 -> **0.34** |
| 2 | 24.0 -> 24.0 | 3.2 -> 3.2 | 0.66 -> **0.60** |
| 3 | 24.4 -> 24.5 | 3.7 -> 3.6 | 0.94 -> **0.85** |
| 4 | 24.3 -> 24.4 | 4.6 -> **4.4** | 1.22 -> **1.11** |
| 5 | 24.1 -> 24.3 | 5.3 -> 5.3 | 1.50 -> **1.37** |
| 6 | 25.0 -> 25.2 | 6.3 -> **6.0** | 1.77 -> **1.63** |
| 7 | 24.6 -> 25.0 | 7.1 -> **6.7** | 2.03 -> **1.88** |
| 8 | 27.9 -> 28.4 | 7.1 -> **6.8** | 2.27 -> **2.11** |

Normal-day mean error improves at every single horizon (biggest gains at longer lead, where the
snapshot-bias problem is worst). Rapid-rise mean error improves or ties at every horizon. The one
cost: rapid-rise MAX ticks up slightly (+0.1 to +0.5 in) at every horizon except day 1 improving -
that single worst-case sample at each horizon is the UNDERSHOOT case (bias was already near zero
at issue time, so decay literally cannot change it; the small degradation comes from a different,
second-worst sample shifting slightly under decay). Per the user's own stated priority ("error
targets are for one day out, willing to accept larger error for further out horizons"), trading a
trivial day-3+ max-tail cost for a consistent mean-error win at every horizon including day 1 is
the right call - day 1 rapid max is actually slightly worse too (16.9->17.2) but this is noise-
level against a number that was never approaching its 3 in target anyway (dominated entirely by
Ian's own physical extremity, not anything this fix touches).

**What this does NOT fix**: the single worst undershoot case at each horizon (Ian's very onset,
target dates right at the 2022-09-29/09-30 crest) - decay only affects an EXISTING nonzero bias,
it can't manufacture advance knowledge of a gap that hasn't opened yet. That residual remains
exactly what it was identified as before this investigation: a genuine out-of-training-distribution
extrapolation limit tied to one historically unprecedented event, not something this fix (or
further feature engineering on the same linear-regression paradigm) closes.

The fix: find the single fastest-rate day within the lookback window FIRST (the steepest part of
the rise), then walk backward from THAT day until the rate drops below floor. This also correctly
separates a genuinely new rise from an earlier, separate minor bump within the same lookback
window (confirmed live: the actual Nov 2026 event had a small bump 11/02-11/06, a lull back near
zero 11/12-11/15, then the real rise from 11/16 — the fixed version correctly finds onset=11/16,
not the much-earlier, unrelated bump).

A second subtlety, also confirmed live: `find_onset()` needed its OWN threshold
(`ONSET_RATE_FLOOR = 0.05` ft/day), NOT `storm_rate_markers()`'s own eligibility floor (the min of
the 7 storms' own peak rates) — that floor is dragged slightly NEGATIVE by Nicole 2022's own
unusually gradual signature, which made it useless for onset detection: walking backward from a
day near a floor that low almost never finds a day below it, so onset search just hit the 30-day
cap every time instead of finding where the rise actually began.

`matched_equiv_day` (the anchor the rest of the file projects forward from, via the matched storm's
own real continuation) is NOT that storm's crest date — it's whichever historical day the DTW
alignment actually lines up with "today" (the live curve's last point), which can sit before or
after that storm's own crest depending on how the warping stretched; recovered by backtracking the
DTW alignment path, not by any fixed offset.

**Verified live, and then found to still be visually wrong** (the user caught it, not a passive
code-review catch): before this fix, the match (on the live Nov 2026 event, a live onset
mis-detected as 30 days back due to the floor bug above) landed on an arbitrary, unnamed day; after
both onset fixes, it correctly detected the real 16-day onset-to-now rise and matched it to Ian
2022 — but the CHART looked terrible ("visually that curve match is terrible... x axis
misalignment?"), which led to two more real bugs and one real weighting problem, all found the same
session:

1. **`dtw_align()` forced BOTH sequences' endpoints to align** (classic/"global" DTW). That means
   "today" (the live curve's last point) was ALWAYS reported as matching whichever day happened to
   be each candidate's own window END (`crest + STORM_POST_CREST_DAYS`) — by construction,
   regardless of whether the shapes actually matched there. For Ian specifically, that forced
   "today" onto a day deep in Ian's OWN post-crest decline. Fixed with the standard "open-end"/
   subsequence DTW relaxation: fix the start (still meaningfully onset-aligned), let the end float
   to whichever point in the candidate actually minimizes cost (`best_j = min(range(1, m+1), key=
   lambda j: cost[n][j])`).
2. **The display was still a naive fixed calendar-day slice around the single matched day**, not
   actually following the DTW warp path — so even with (1) fixed, two storms running at different
   real-world SPEEDS wouldn't visually line up, since the chart ignored that DTW had warped them to
   correspond at all. Fixed by threading the full alignment path back out of `find_storm_analog()`
   (`warped_day_map()`) and using it to look up, for every live day, the HISTORICAL day the
   alignment actually paired it with — not a fixed day-for-day calendar offset. The future
   projection (no live data exists yet to warp against) still uses a real calendar continuation
   from whichever day aligns with "today," unchanged.
3. **Even after (1) and (2), the combined score (equal-weighted DTW distance + antecedent-stage
   diff) still picked Ian over TS Fay 2008 — and Fay was visually the dramatically better match**
   (shown to the user side by side: Fay's curve tracks the live curve almost exactly end to end).
   The cause: Fay started its 2008 rise from a drought-era ~0.9 ft base, 4+ ft below today's ~5.3 ft
   level — a real difference, but equal-weighting let it override an otherwise clearly-better shape
   match. A hard antecedent-stage filter (e.g. only consider storms within 1 ft of today's level)
   was tested and rejected — it excludes ALL 7 named storms for this live event. Fix, confirmed with
   the user via a direct side-by-side: `Y0_WEIGHT = 0.25` — antecedent-stage now a soft tiebreaker
   between near-equal shape matches, not able to override a clearly better-shaped candidate.
4. **A genuine, pre-existing data problem, surfaced (not caused) by this feature**: with Y0_WEIGHT
   reduced, the match flipped to Nicole 2022 — whose chart ALSO looked wrong (a nearly flat line).
   Cause: `storm_rate_markers()`'s crest-date lookup (closest Jesup level to that storm's own
   recorded peak VALUE, searched across that storm's whole calendar YEAR — not chronologically
   ordered) picked a day that's actually in the middle of IAN's long recession (the much bigger,
   immediately-prior 2022 storm), which happens to cross Nicole's own recorded peak height by pure
   coincidence. `find_onset()` then built Nicole's "rise" entirely out of Ian's tail end. Confirmed
   by checking each storm's recorded crest height against its own window's real peak height: Nicole
   was 2.11 ft off; every other storm was ≤0.42 ft off. Fixed with a sanity check in
   `build_jeffrey_predictor.main()` (`CREST_SANITY_TOLERANCE_FT = 1.0`) that excludes any candidate
   whose own window doesn't actually peak near its recorded crest date, rather than trying to fix
   `storm_rate_markers()`'s crest-date lookup itself (used elsewhere, out of scope for this fix).

**Final result, verified live**: with all four fixes in place, the match is Irma 2017, with the
analog line tracking the observed curve closely across the entire onset-to-crest rise AND the
post-crest decline into the projection — the best-looking match produced across this whole session,
and the first one that survived a direct visual check rather than just a plausible-looking number.

**Crest-marker anti-overlap now prefers vertical movement over horizontal**, per explicit user
request: `draw_chart`'s candidate-position search (`build_email_charts.py`) used to exhaust every
horizontal shift at one vertical position (above) before ever trying the other (below) - swapped
the loop nesting so both vertical options are tried at each horizontal position before moving
horizontally at all. Reasoning: a vertically-moved tag still reads as "pointing at the same thing
near it," a horizontally-shifted one more easily reads as pointing at something else nearby.

That alone wasn't enough, though - the user then caught the marker landing FAR to the left despite
the new preference. Cause: the Jeffrey predictor's crest often sits near the chart's own RIGHT
edge (a near-term crest), where every RIGHTWARD horizontal candidate clamps to the exact same
pinned position as the centered one (no room left to actually move right) - collapsing most of the
horizontal options into duplicates of each other. With only 2 vertical options (one above, one
below) and the near-marker ones both colliding with an arrow tag, the only genuinely different
fallback left was the single most-extreme LEFTWARD shift - not a modest nearby nudge. Fixed by
adding a second, farther-spaced tier in each vertical direction (`dy_options`, 4 total) so a
same-horizontal-position vertical move can resolve most collisions - plenty of genuinely open space
existed just a bit further below in this exact case - before any horizontal shift is tried at all.

**X-axis tick spacing was visibly uneven** on the longer (now variable-length, since-onset)
Jeffrey predictor window - a run of evenly-spaced days with one surprising shorter gap in the
middle. Cause: `compute_x_ticks()`'s greedy collision check compared each candidate tick's OWN
label width against its already-kept right neighbor - since label width varies by day (a single-
digit day-of-month like "12/1" is narrower than a two-digit one like "11/17"), some days could
legally sit closer to their neighbor than others, producing uneven spacing without any single
"wrong" decision - each individual keep/drop was locally correct, just not globally consistent.
Fixed by picking ONE uniform day-step (sized to the WIDEST label among every candidate, not each
tick's own) and keeping every tick on that fixed grid instead of greedily deciding per-label.

That alone still left one bent boundary: the always-shown "now" tick (dday=0.0, the exact live
moment) doesn't share the regular midnight grid's phase, so forcing it in on top of that grid still
broke the rhythm right next to "today" - confirmed live, twice (first as a short gap, then - after
trying to just drop the forced tick - as an even WIDER gap, since the forward grid's phase starts
counting from TOMORROW's midnight while the backward grid's starts from TODAY's, a half-step
mismatch with each other that a missing "now" tick doesn't fix on its own). The actual fix, per
explicit user choice ("drop today's own label if it doesn't land on the grid" - only when there's
no cost to doing so): "now" keeps its exact fractional position ONLY when it's an EDGE of the
plotted range (forward-only forecast charts, past-only trend charts - simply the first/last point,
nothing to desync from). When it's INTERIOR instead (the Jeffrey predictor's case: real past data
behind it AND a projection ahead), the whole grid is anchored on TODAY's own midnight rather than
on the exact "now" moment - today then becomes an entirely ordinary, non-special grid point
(0 % step is always 0, so it's unconditionally kept), uniformly spaced on both sides with nothing
to drop or special-case at all. Spacing is now provably uniform everywhere, including straight
through "today," confirmed on the live chart.

**Rain-arrows got their own length scale, and their comparison window widened to 14 days.** Two
separate, explicit user requests:

1. The arrow's LENGTH used to be a height-equivalent (rain-diff inches × `ft_per_inch`, ~0.14
   ft/in) plotted through the chart's own Y() - squeezed onto a multi-foot height axis, a trivial
   rain difference and a decent one drew nearly identical-looking arrows. `build_email_charts.py`'s
   `draw_chart` now takes `{'base_value', 'delta_in'}` arrow dicts instead of `{'y_from', 'y_to'}` -
   only the BASE position uses Y() (to anchor at the right point on the curve); the LENGTH is
   `delta_in` on its own fixed `ARROW_PX_PER_INCH` scale, entirely independent of the height axis.
2. The arrows' rain comparison needed to "include all the rain the model found relevant," per
   explicit user request. First tried expanding the TIME window instead of the location set - a
   trailing `RAIN_ARROW_WINDOW_DAYS = 14` day sum (the same window this project's own rainfall-to-
   level regressions, Personal 1.0/2.0, use throughout, duplicated across ~30 research scripts as
   `trailing_sum(rain, d, days=14)`) - but the user clarified after seeing it that this wasn't what
   they wanted: arrows should stay single-day, just drawing on a wider SET OF LOCATIONS, not a
   wider time window (a trailing sum also made adjacent arrows highly correlated/slow-moving
   instead of reading as "that day's own weather," which was confusing on its own). Reverted the
   time-window change entirely (`trailing_sum()`/`RAIN_ARROW_WINDOW_DAYS` deleted).

   The LOCATION expansion is what actually landed: `data_store.jesup_rain_recent()`/
   `jesup_rainfall_daily()` (a single Open-Meteo point near Jesup's own coordinates) were replaced
   with two new `predict_jesup_crest.py` accessors, `fetch_relevant_rain_daily()`/
   `fetch_relevant_rain_forecast()` - upper-basin (area-weighted MLB/VRB/XMR) PLUS local (Sanford/
   SFB) rain, SUMMED - the actual two locations Personal 2.0's own regression established as
   predictive (`UPPER_BASIN_STATIONS`/`LOCAL_STATION`, already defined there), not a third, simpler
   point that chart had been using independently. Those two are deliberately kept SEPARATE as
   regression FEATURES elsewhere (blending them dilutes a geographically lopsided storm like
   Milton - see UPPER_BASIN_STATIONS' own comment) - that reasoning is about predicting height, not
   about this: a single illustrative "how much relevant rain fell, in total" figure for a plain
   wetter/drier comparison has no such concern, so summing them here is fine. `fetch_relevant_rain_
   daily()` covers 1996-present in one call (cached incrementally per-station), so it now serves
   BOTH the historical-analog lookup AND the live/recent lookup - the separate `rain_recent` dict
   building this chart used to need is gone.

These two changes compounded: once the rain figure doubled up (2 summed locations) AND arrows drew
on their own independent scale, the ORIGINAL `ARROW_PX_PER_INCH` (picked for single-day, single-
location-sized differences) sent occasional large differences (a real hurricane-landfall day in a
matched analog, e.g. Irma 2017, can be 10+ in) clean off the top/bottom of the chart - recalibrated
smaller, and the arrow+label clamped to the plot bounds (reserving room for the label's own size,
computed before the clamp) as a hard guarantee neither can ever render off-chart regardless of how
large a difference turns out to be.

**Social card's x-axis ticks went uneven again - because it had its own independent copy of the
exact bug `compute_x_ticks()` was already fixed for, above.** User: "please make sure that the x
axis lines are uniform... Social card is not again." Cause: `build_social_graphic_image.py` never
actually called the shared `compute_x_ticks()` - it carried its own separate implementation of the
same greedy, right-to-left per-label collision check that produced uneven spacing (the exact
failure mode already documented and fixed for the Jeffrey predictor/trend charts). Since the fix
only ever touched `build_email_charts.py`'s copy, the social card's own independent copy kept
reproducing the identical bug, undetected until the user noticed it again on a live card.

Fixed by generalizing `compute_x_ticks()` to accept optional `font_axis`/`font_axis_sub`/`scale`/
`text_w_fn` (defaulting to this module's own `F`/`SCALE`/`text_w` - every existing caller's actual
behavior is unchanged) so a caller with its own fonts can still use the one real algorithm instead
of a second, independently-maintained copy free to drift back out of sync with it -
`build_trend_charts.py` already shares `build_email_charts`'s `F`/`SCALE` directly and didn't need
this, but the social card has always had its own separate fonts/SCALE and never shared them.
`build_social_graphic_image.py` now imports `build_email_charts as bec` and calls
`bec.compute_x_ticks(..., font_axis=F['axis'], font_axis_sub=F['axis_sub'], scale=SCALE)` directly
- its local duplicate is gone.

**"Now" vertical reference line added to both the social card and the Jeffrey predictor**, per
explicit user request. `NOW_LINE_COLOR` (teal/green, `(27, 175, 122)` - the dataviz skill's 3rd
categorical slot, already used for Jesup's own line in `build_trend_charts.py`'s 7-day charts, but
not anywhere on either of THESE two charts' own existing palettes - navy/ink, amber, blue, orange,
dark red, gray) draws as a dashed vertical line at `days_ahead=0`, with its own "Now" legend entry.
`draw_chart()` gained an opt-in `show_now_line` param (default `False`, so `build_trend_charts.py`/
`build_correction_charts.py`/`build_email_charts.py`'s own NWS/P2/Compare charts are unaffected) -
wired on only for the Jeffrey predictor, where it's most useful: "now" sits INTERIOR to that chart's
plotted range (real history on one side, a projection on the other), unlike every forward-only
forecast chart where "now" is simply the edge. The social card draws its own Pillow code directly
rather than going through `draw_chart`, so it draws the equivalent line itself, reusing
`build_email_charts`'s private dash helper and color constant (`bec._draw_dashed_line`,
`bec.NOW_LINE_COLOR`) rather than a third independent copy.

## Working conventions

- **No numpy/sklearn/pandas** — every regression is OLS via hand-rolled Gaussian elimination
  (`solve_linear`/`fit_ols`, duplicated near-identically across most scripts — this was a
  deliberate choice to keep the whole pipeline dependency-free, not an oversight).
- **Always leave-one-year-out when backtesting** a storm (Personal 1.0): exclude that storm's own
  year from training before evaluating it, every time, no exceptions. Most of the false "fixes"
  discovered during this project (items 5, 6 above) were caught specifically because this
  discipline was followed and the fix was checked against *every* historical storm, not just the
  one motivating it. Personal 2.0 uses leave-one-*event*-out (±45-day windows) instead of whole
  calendar years, since its shorter 18-year history can't afford to lose a full year per test the
  way Personal 1.0's 28 years can — same discipline, adapted to less data.
- **Be respectful of rate limits** on USGS/NOAA/IEM — these are free, unauthenticated public
  services. Add politeness delays (~1–1.5s) between station-level calls and retry-with-backoff on
  429s rather than hammering them. Centralized in `data_store._retry()`/`_fetch_url()` — route any
  new live fetch through those (or through a `predict_jesup_crest.py`/`predict_jesup_personal2.py`
  function that already does) rather than a bare `urllib.request.urlopen()` with no retry at all.
- **ALL fetched data goes through `data_store.py` - no standalone one-off fetch scripts that write
  their own JSON, ever, even for a "quick" research pull.** Real incident this rule exists because
  of: a one-off `fetch_creek_6h.py` script pulled ~40 years of feeder-creek discharge year-by-year,
  but only wrote its accumulated dict to disk ONCE PER SITE, after that site's entire year-loop
  finished - a crash, kill, or unrecoverable 429 partway through would have silently discarded
  everything fetched so far for that site (and was actively about to, having to be stopped mid-
  Soldier-Creek backfill to fix properly). `data_store.cached_date_dict()`/`cached_datetime_dict()`/
  `cached_series()` already solve this correctly (persist to disk after *every* call, fetch only
  the gap next time) - the mistake was bypassing them for a "just this once" historical pull
  instead of adding a thin new accessor function to `data_store.py` (see `creek_discharge_6h()`
  for the pattern: wrap the cache function with a `fetch_fn` bounded to a SMALL chunk - one year,
  not forty - so "persists after every call" actually means frequent checkpoints during a long
  backfill, not one checkpoint at the very end). A full historical backfill is "call the new
  `data_store` accessor in a loop from a short driver script until it reaches `now`" - never
  "accumulate everything in a Python dict across one giant fetch, write once at the end."
  Before writing `urllib.request`/`json.dump` directly in any new script, check whether
  `data_store.py` already has what's needed, and if it doesn't, extend it there first.
- **`cache/` (where `data_store.py` persists everything) is entirely gitignored** - correct for
  the live/trailing-window caches (cheap to regenerate, e.g. "last 3 days of Harney"), WRONG for
  a genuinely expensive multi-decade historical backfill, which would then never get committed
  and could be lost if the working directory is ever recreated elsewhere. Fix used for the creek
  discharge backfill: let `data_store` do the real work in `cache/series/` (safe, incremental,
  never re-fetches), then do one cheap, freely-repeatable local copy to a root-level
  `{name}_6h.json` file (mirroring the existing `harney_6h.json`/`monroe_6h.json` convention) and
  commit THAT. Only the network fetch needs protecting from loss; a local file copy is free to
  redo as many times as needed, so do the copy-to-root step last and don't worry about making it
  incremental too.
- **PowerShell, not bash** — this is a Windows environment. `Get-ChildItem` not `ls`, no bash
  control flow, etc.
- **This rule isn't just for time series.** A later incident, same root cause: a Lake Jesup
  stage-area/basin-geometry investigation pulled DEM tiles (USGS 3DEP lidar) and an NHD waterbody
  polygon straight from the source into the session's own EPHEMERAL scratch directory - not
  through `data_store.py`, caught live by the user ("please tell me you are not doing one of data
  pulls again"). The data wasn't a growing time series (no "gap since last fetch" to track), but it
  was still an expensive, slow fetch (several requests, including 504 retries) of something that
  will NEVER change once fetched - exactly what `cached_blob`/`cached_once` already exist for,
  just for binary content (GeoTIFF) rather than JSON. Fix: added `cached_geo_file()` (same
  immutable-key-is-a-free-lookup idea, stores whatever bytes `fetch_fn()` returns to
  `cache/geo/{name}.{ext}`, `max_age_days` defaults to effectively-forever since a DEM tile for a
  fixed bbox is permanent) plus named accessors (`jesup_dem_tile()`, `jesup_wide_dem_tile()`,
  `jesup_nhd_polygon()`) wrapping the specific bbox/resolution/query used. General rule: "fetched
  through `data_store.py`" applies to ANY non-trivial fetch, not just the time-series ones that
  already had a dedicated caching pattern - if what you're fetching doesn't fit `cached_series`/
  `cached_date_dict`/`cached_datetime_dict`, check `cached_blob`/`cached_once`/`cached_geo_file`
  before reaching for a bare `urllib.request` in a one-off script.
- **Finding: Lake Jesup/Harney/Monroe have no separate basins to delineate at all.** Investigating
  whether nonlinear "basin shape" explains extreme-rain misses, a flood-fill from each lake's own
  DEM pixel (binary-searched over candidate stage) found Jesup connects to BOTH Harney and Monroe
  at ~0.5 ft NAVD88 - essentially normal pool, not some high flood threshold. These aren't three
  basins that merge during floods; they're three named wide spots on one continuously flat river,
  with no dividing ridge between them at any stage this project has ever modeled. This is the
  literal, physical version of the SJRWMD finding already documented elsewhere in this file ("lake
  stage follows river stage, not watershed inflows") - not just statistically coupled, there is no
  dry-land gap to begin with. Practical implications: (1) "Lake Jesup's own stage-area curve,
  separate from its neighbors" is not a well-posed question above ~0.5 ft - any such curve is
  necessarily for the COMBINED system, not Jesup alone; (2) this retroactively explains why the
  1990 Snyder et al. stage-area-volume table (SJRWMD SJ92-SP16, `NGVD29`, -8 to +7 ft, needs a
  ~-0.4 ft shift to this project's NAVD88) didn't closely match a lidar-based flood-fill estimate
  over their shared elevation range - the 1990 table almost certainly used the lake's official
  mapped/legal boundary, not a physically-contiguous flooded extent, so the two were measuring
  different things, not disagreeing about the same thing; (3) this is independent confirmation
  that translating Harney/Monroe stage directly to Jesup stage (this project's actual approach)
  is the structurally correct response to the system's real hydraulic topology, not a workaround
  for missing data.
- **Finding: the combined Harney-Jesup-Monroe system has no bounded area-elevation curve either -
  "basin shape" is now a fully closed, rejected hypothesis.** Built the combined-system stage-area
  curve the above finding implies is the only well-posed version of this question (flood-fill from
  Jesup's own DEM pixel, no neighbor exclusion, over a bbox spanning all three lakes). Result: it
  STILL touches every edge of that wide bbox by ~5 ft stage, area still climbing (25,300 acres at
  0.75 ft to 76,900+ acres at 12 ft) with no sign of leveling off against the box boundary. This
  isn't an under-sized box to fix - it means the system isn't an enclosed basin at all. Harney-
  Jesup-Monroe is a short stretch of a famously flat, continuous river corridor that keeps
  extending both upstream and downstream with no natural edge; a bigger box just finds more
  connected river/marsh indefinitely, so "total area at a given stage" doesn't converge to a
  stable answer the way it would for a true isolated lake. Real nonlinear marsh-fringe geometry
  DOES exist (confirmed by both the 1990 table and lidar), but it's concentrated between -4 and
  +1 ft NAVD88 - well below this project's entire operating range (typical ~1.4-1.9 ft, historic
  flood peaks 8.75-9.23 ft). Above there, the 1990 table's own area values (10,011 ac at 1 ft NGVD
  to 14,546 ac at 7 ft NGVD) grow almost linearly - roughly constant ~760 acres/ft - across the
  entire stage range this project actually forecasts into.
  **Modeling implication, i.e. "can this improve prediction accuracy": no, and that's itself the
  useful result.** A nonlinear basin-geometry feature (e.g. a stage-dependent capacitance term,
  1/A(H), as an input alongside Harney/Monroe) was the whole point of this investigation, and it
  doesn't survive contact with the actual data: (1) the area curve is already close to linear
  across the entire range the model operates in, so a physically-motivated nonlinear transform
  wouldn't add information a linear/interaction term doesn't already capture; (2) there's no
  containing boundary at flood stage to produce a detectable "saturation" signature in the first
  place - don't expect rises to decelerate at extreme highs because "the basin widens and absorbs
  more," since there IS no basin past ~1 ft, just open floodplain. The one concrete, actionable
  takeaway is interpretive rather than a new feature: rule OUT basin-widening deceleration as an
  explanation for any future extreme-event miss, and don't build a regime switch around it - the
  existing magnitude-based severity blend (continuous, driven by predicted-delta magnitude, not
  basin geometry) remains the right tool for days 2+, and Hurricane Ian's miss remains correctly
  attributed to rainfall/routing onset speed, not basin capacitance changing character. This
  closes the loop on the original "very high rainfall events change the basin shape" hypothesis
  from early in this investigation - tested directly with real lidar data, not just inferred from
  error patterns, and rejected.

## Real bug: Jeffrey Blair Abbott Predictor's onset detection drifted later over a long event

User report: "Initially the rise curve aligned really well but it keeps pulling the historical
line to the right and now that initial curve looks quite unaligned." Confirmed directly: the
live event's detected onset moved from 2026-11-16 to 2026-11-18 between two runs less than a day
apart, with no new storm in between.

**Root cause**: `find_onset()` finds the single FASTEST-rate day within a SLIDING 30-day lookback
ending at "today" (not at the event's own start), then walks backward from there. Called fresh
every cycle, this is unstable two ways for a long-running event (this flood: 24+ days and
counting, far longer than a typical quick tropical-storm rise): (1) a later secondary rain pulse
with a higher instantaneous rate than the original onset's own rise silently re-anchors the
"fastest day" search onto itself, moving the detected onset forward; (2) the walk-back's stopping
point is a hard threshold (`ONSET_RATE_FLOOR`) - Nov 18's rate (+0.080 ft/day) sits only
marginally above it (0.05), making the exact onset date sensitive to ordinary data-revision noise
in the trailing daily-mean values, not just genuine new storm activity. Either way, every cycle
re-bases the live curve's own t=0 reference point, which is what visually reads as "the historical
overlay keeps getting pulled to the right" - it's the LIVE curve's anchor moving, not the
historical one.

**Fix**: `get_stable_onset()` persists the detected onset (`cache/forecast/jeffrey_onset_state.
json`, same established pattern as this project's other cross-cycle state files) and reuses it
unchanged for the rest of one continuous event, recomputing fresh via `find_onset()` only the
first time or after a gap long enough (`ONSET_STATE_MAX_GAP_DAYS=3`) to imply the previous event
truly ended. Seeded the live state with the earlier, better-aligned 2026-11-16 value (observed
directly, earlier the same day, before the drift) rather than freezing on the already-drifted
2026-11-18. Verified visually after the fix: the historical analog (Irma 2017) once again tracks
the real curve closely through the rise and crest.

## Website + email overhaul (user-requested batch)

Large batch of user-requested changes to both the email and the GitHub Pages dashboard
(`https://antgiant.github.io/lake-jesup-dashboard/`, custom domain `jesup.wooleys.us`), in one
pass:

- **Renamed "Personal 2.0" to "the Wooley model"** everywhere user-facing (web page, email,
  social-card PNGs, chart titles/legends) - internal code/module names (`predict_jesup_personal2.
  py`, `p2_series`, etc.) deliberately left alone, see README's own note on this.
- **Fixed a real color bug**: `build_social_graphic_image.py`'s median forecast line (and its peak
  label) were always drawn in a single hardcoded NAVY regardless of `active_model` - the NWS-forced
  and Wooley-model-forced social cards were visually indistinguishable by color alone, despite the
  dataviz palette's own NWS_LINE (blue)/P2_LINE (orange) slots sitting right there unused (the
  comment describing them was already in the file). Now keys off `active_model` like every other
  per-model color choice already does. Also unified the web dashboard's own `--accent-line-alt`
  (previously a different purple, inconsistent with the email/PNG's validated blue/orange pair) to
  the exact same orange, and fixed the explicit dark-theme block, which was missing
  `--accent-line-alt` entirely.
- **Storm-peak label style on the web dashboard's SVG charts now matches the email/PNG charts**
  exactly - black rounded box, white centered text, same stacking-to-avoid-overlap logic - replacing
  the previous plain dashed-line-plus-gray-text style that read as a visually different language
  from the email.
- **Added every chart the email sends that the web page was missing**: the Harney/Monroe/Wooley
  correction charts, the rate-of-change and 7-day-height charts, the Jeffrey Blair Abbott Predictor,
  and an NWS-forced social card for direct comparison at the bottom.
- **Moved the share card to the top of the page** (previously near the bottom, after everything
  else).
- **Both surfaces now link to the public model repo** (`github.com/antgiant/lake-jesup-forecast`)
  wherever the Wooley model is introduced, and the repo's own README was expanded with a real
  "how the model works" explanation, a validation section, and a "Caveats" section (the web
  footer's "project notes" link points directly at it).
- **Removed two stale/humility-framed sentences** (from before the model was validated as more
  accurate than NWS on average) from both the web page's dynamic summary text and the email's
  `p2_summary`, and rewrote "Why two separate forecasts" on both surfaces to state the real
  validated comparison instead of the old "NWS's fuller hydrologic model is the one to trust more"
  framing.
- **Removed the "Where the bands come from" note** from both surfaces entirely (content now lives
  in the repo's own Caveats section instead, per explicit user request - "it makes no sense here").
- **Rewrote the web footer** to the user's exact requested wording, with a real link.
- **Dashboard auto-publish now also maintains a dated archive** (`archive/<YYYY-MM-DD>/`, one
  snapshot per calendar day - not per 30-minute cycle - overwritten if called again the same day) of
  the full page plus every image it references (not just the HTML - an archived page's own relative
  image links would otherwise silently point at whatever today's images happen to be), pruned past
  `ARCHIVE_RETENTION_DAYS=60` ("a full storm's worth," per explicit user request, these named storms
  running 1-3 weeks), with a "Previous forecasts" links list spliced into the live page. `scrub_
  dashboard_history.py`'s own default retention raised to match.
- **Custom domain**: `jesup.wooleys.us` configured via a `CNAME` file plus the GitHub Pages API
  (`cname` field) - DNS itself was already pointed there by the user; this just told GitHub Pages
  to serve it and verify/certificate the domain.

## Dec 19 2026 update: relocation fallout, colorblind charts, rename, model gate, scheduling

**Relocation fallout (real bug).** The project moved from `D:\AI\Scratch1` to `D:\AI\lake-jesup` on
2026-12-16, but `../personal_email_config.py` (private, outside the repos) still had
`PROJECT_DIR = D:\AI\Scratch1\dashboard`, so every scheduled run failed at startup (log/state paths
didn't exist) from the move until 2026-12-19. Fixed to `D:\AI\lake-jesup\dashboard`. The Windows task
for the old path (`\Personal\LakeJesupSocialCard`) is deleted; `LakeJesupSocialCard2` is the live one.
`TASK_NAME`/`TASK_PATH` in `email_social_card.py` were also pointing at the old task (in the
`\Personal\` folder - which is why name-only edits of it failed earlier); now `\LakeJesupSocialCard2`.

**Colorblind-safe "Actual" colour.** The dark red `(191,42,42)` for actual/projected lines was
indistinguishable from the orange forecast lines for red-green colorblind readers (user-reported).
Actual now uses `bec.NOW_LINE_COLOR` (aqua, validated slot) in `build_correction_charts.py`,
`build_storm_overlay_charts.py` (+ `DARK_NOW_LINE_COLOR` for dark mode) and
`build_2026_retrospective.py`; the Jeffrey/Historical Storm Match "Projected" line is `bec.P2_LINE`
(orange). Checked with a deuteranopia simulation (Machado matrix): actual/Wooley/NWS stay separable.

**Rate-of-change smoothing.** `chart_markers.smooth_series_live_tapered()` shrinks the averaging
window near "now" so a direction change shows up at the live edge. First version floored the window
at 3 raw points, which on 15-min Harney/Monroe data is pure quantization noise and made the chart
tails plunge/spike ("unusable"). Floor is now a third of the tuned half-width (min 2 points).

**Rename.** "Jeffrey Blair Abbott Predictor" -> **"Historical Storm Match Model"** (chart title, web
page heading, email section, comments). File names (`build_jeffrey_predictor.py`,
`jeffrey_predictor.png`, `jeffrey_onset_state.json`) and old `archive/` pages deliberately unchanged.

**Projection gate in the Historical Storm Match Model.** After the crest the analog is only
peak-aligned, so a storm that recedes at a different speed drifts away from the real lake, and the
old code then projected from the drifted analog line (a spurious one-day jump at "now" while the rain
arrows said drier). Now: if the analog (height-shifted) differs from the observed level at "now" by
more than `PROJECTION_DIVERGENCE_FT` (0.5 ft), the projected line is WITHHELD; the analog overlay and
the rain-difference arrows stay (arrows seat on the analog line) and the legend says so. Re-anchoring
the analog to today instead was rejected - it shifts the whole curve match.

**Update scheduling (replaces the old "forecast expired -> task goes daily" interval switch).**
Two identical Windows tasks, exactly one enabled at a time, flipped by `set_polling_mode()`:
`LakeJesupSocialCard2` (every 30 min) and `LakeJesupSocialCard2_Daily` (daily 11:30 ET - just after
NWS's morning issuance window; NWS issues ~00:30-01:10 UTC and ~13:00-16:00 UTC). Active -> dormant
when the NWS forecast has fully expired OR the last issuance is > `NWS_QUIET_DAYS` (4) old (NWS issues
~every 3 days in calm weather, ~every 6-12 h at peak) - unless damage is reachable (below).
Dormant -> active on any new issuance. While dormant, with no new issuance, the daily run does a
WEBSITE-ONLY refresh (charts + publish; no email, no push) every 24 h if a flood-signature rise
occurred in the last 30 days (`chart_markers.is_flooding_now`), else every 7 days
(`offtime_refresh_due`, `state['last_publish']`). Email/push still only go out on a new NWS issuance.
Known limit: while dormant a new issuance is noticed only at the next 11:30 run.

**Damage-reach override.** `damage_possible_within_24h()`: 30-minute polling stays on (and a dormant
daily run switches back to it and refreshes the site) whenever the current Jesup level is at or above
`personal_thresholds.WATER_METER_FT` (the lowest threshold treated as damage; the shed contact is lower but is not counted as damage, per the owner) minus `MAX_24H_RISE_FT` (2.37 ft, the
record day-over-day rise, Ian 2022-09-28 -> 09-29) minus `DAMAGE_BUFFER_FT` (0.5 ft). Fails safe (error
=> at risk). Historically the lake is above that trigger on only ~2% of days (1996-2026). Daily means
can understate a true rolling-24h rise; hourly data only exists since 2026-11-14 (max 0.74 ft/24h there).
The property elevations themselves are private (`../personal_thresholds.py`) and must NEVER be written
into this public repo's docs, code or commits - not even derived values like the trigger level.
**Not built (offered, not requested):** "NWS stopped issuing"/"resumed" exception emails. Other
open items: `retrospective_*.png` outputs from `build_2026_retrospective.py` are intentionally
untracked.

**NWS-stopped email (added 2026-12-19).** `maybe_notify_nws_stopped()` runs on every no-new-issuance
poll. One plain-text email per stoppage to `PERSONAL_RECIPIENTS` only, when no new issuance has
arrived for `NWS_STOPPED_HOURS_ACTIVE` (18 h) while a flood-signature rise is recent or damage is
reachable, or for `NWS_STOPPED_HOURS_CALM` (4 days) otherwise - so normal ~3-day calm-weather gaps
don't email. Dedupe key is the last issuance pair (`state['nws_stopped_notified']`), so it can fire
again only after NWS has issued and then stopped again. No "resumed" email by design.
**Property thresholds updated (2026-12-19; private `../personal_thresholds.py`, values deliberately not
recorded here).** The well pump electric entry was raised ~one sideways concrete block; two new optional
thresholds were added - back porch A/C unit and septic tank - derived from the Nov 30 2026 crest plus the
owner's estimates (approximate; refine if measured). Both are optional (`getattr` in
`flood_alert_standalone_long.py`, listed as optional in the example template), appear as personal chart
lines and in the alert ladder, and `THRESHOLDS`/`PERSONAL_THRESHOLDS` are now sorted ascending. The
damage-reach trigger keys off the water meter threshold (see above), not the shed.

## Dec 29 2026 update: flood-stage outlook (email + website)

**Definition.** NWS publishes no flood stage for Lake Jesup (NWPS gauge LKJF1 is out of service; action/minor/
moderate/major are all -9999). Converted the official stages of the upstream lakes using 2007-2026 hourly
history (NWS stage == USGS 00065 native gage height; native = NAVD88 + 1.30 Harney / + 0.95 Monroe): Harney minor
8.0 ft -> Jesup median 4.74 ft; Monroe minor 5.5 ft -> 5.27 ft. They disagree by ~0.5 ft, so the user chose the
midpoint: `flood_stage_outlook.FLOOD_STAGE_FT = 5.0` (NAVD88).

**Feature.** `build_flood_outlook.py` (new CHART_STEP, before `inject_fan_data.py`) adds `data['flood_outlook']` to
fan_chart_data.json via `flood_stage_outlook.compute()`: next transition only (exit if in flood, else entry),
from the Wooley model's p05..p95 paths inside its ~8-day horizon, else a level-analog recession estimate from
past episodes; "Not in flood stage ... none expected" when even p95 stays below the line. Rendered by
`_flood_outlook_html()` in email_social_card.py and the `#floodOutlook` card in dashboard/fan_chart_artifact.html.

**Accuracy (stated in the text; regenerate with `analysis/exit_timing_hindcast.py 5.0`).** Exit timing, leave-one-
episode-out over only 7 past floods: median error 0.5 d (<3 d out), 1 d (3-7), 2.5 d (7-14), 5 d (14-30); the
model's 50%/90% bands under-cover. Archived live Wooley forecasts this event (at 7-9 ft): within ~0.5 d inside 3
days, early by 1-3 d at 4-10 d. ENTRY timing has NOT been validated (no hindcast) - say so wherever shown.

**Dec 29 2026 (later): rollout replaces the analog; pre-peak hidden.** Beyond the Wooley 8-day horizon the exit
date now comes from `flood_rollout.py` (daily gradient-boosted level model + climatological rain futures, years
weighted by trailing-30-day rain similarity, 300 members). Back-tested leave-one-flood-out by
`analysis/rollout_exit_backtest.py` (7 floods, ~120 issue dates): median error 1.0 d (<7 d out), 2.0 d (7-14),
7 d (14-30), 6.8 d (30-60); 50% range caught the true date ~50% (calibrated), 90% range only ~75%. The level-analog
(`analog_days_to_exit`) stays only as a fallback. `compute()` returns None (box hidden on site and email) while
the event's crest is still AHEAD: a significant rise (forecast >= 0.3 ft, or observed >= 0.1 ft/day) that would
equal/beat the 30-day high. Small rain bumps on a recession never hide it (user correction 2026-12-29: the first
version hid on any rise > 0.02/0.05 ft). Pre-peak timing is far less accurate, hence the hiding. Keep `flood_rollout.py` and the backtest script in sync (features, rain weights).

**Share previews (Dec 29 2026).** `dashboard/fan_chart_artifact.html` now starts with Open Graph + Twitter-card meta tags whose
share image is the social card (`https://jesup.wooleys.us/social_graphic.png?v=<mtime>`, 1080x1884). `publish_dashboard()`
calls `_apply_share_meta()` to fill `__OG_VERSION__` (cache-bust so platforms re-fetch each cycle) and `__OG_DESCRIPTION__`
(current level); each archive snapshot is rewritten to share ITS OWN folder's card. The card is portrait, so landscape-only
previews (X / Facebook large image) crop it - a 1200x630 variant would be the fix if that matters.

**Peak-so-far fix (Dec 29 2026).** `build_social_graphic_data.true_recent_peak()` looked back a fixed 14 days, so after 12/15 every
card/email/push reported the wrong "peak so far" (8 FT 6 IN) instead of the event's real crest (9 FT 3 IN, 12/1). While a flood
event is active (`jeffrey_onset_state.json`) the window now reaches back to the event onset, and the highest reading seen is
remembered in `cache/forecast/event_peak_state.json` (the live Jesup cache only keeps ~35 days). Wide share card:
`build_social_share_card.py` (preview in analysis/previews, not yet wired into the cycle pending user approval).

**Flood-stage row on the cards (Dec 29 2026).** The tall card (build_social_graphic_image.py, Wooley/personal variants only - not the NWS-forced one) and the wide share card show FLOOD STAGE (5.0 FT) / ENDS ~JAN 30 +/-1 WK via lood_stage_outlook.card_line(); no row while the outlook is hidden (pre-peak). o['computed_at'] anchors the date.
