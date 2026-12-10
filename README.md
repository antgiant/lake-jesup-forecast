# Lake Jesup, FL Flood Forecasting

An independent, from-scratch flood forecasting model for Lake Jesup, FL (St. Johns River basin),
built because Lake Jesup has no NWS forecast point of its own. Combines Lake Harney's and Lake
Monroe's own NWS river forecasts (translated to Jesup via a calibrated regression) with the
**Wooley model** - this project's own statistical model using upstream basin rainfall, Wekiva River
discharge, and coastal storm-surge propagation, fit against 18+ years of historical data.

Across 6 named historical storms, the Wooley model has been more accurate on average than the
NWS-translated forecast (mean error 2.03in vs 3.87in, winning head-to-head 32/42 times) - see
`AGENTS.md` for the full research history, every investigation (including the ones that didn't
pan out), and the reasoning behind every design decision in this codebase.

## How the Wooley model works

Lake Jesup sits between Lake Harney (upstream) and Lake Monroe (downstream) on the St. Johns
River, with no NWS forecast point of its own. The model predicts Jesup's own level from several
independent pieces, each fit against 18+ years of historical USGS/NOAA data:

1. **Harney and Monroe's own future levels**, forecast directly from their recent trend plus two
   upstream drivers:
   - **Staged Wekiva River discharge** - the Wekiva feeds Lake Harney, and its own discharge is a
     leading indicator of what's about to arrive.
   - **Chain-propagated coastal storm surge** - Atlantic storm surge at the coast propagates up the
     St. Johns River over 1-2 days before reaching this basin; included as a lagged input.
   - **Upstream basin rainfall**, both observed (trailing) and NOAA's own forecast (leading).
2. **Jesup's own level**, translated from Harney and Monroe via a regression fit against the real
   historical relationship between all three gauges (not a simple average - Monroe's downstream
   position gives it roughly 2.5x Harney's weight in the fit).
3. **A live bias correction**, anchored to the real-time difference between the model's own
   translation and Jesup's actual current reading, decayed over the forecast horizon (half-life
   8 days) rather than held constant - a real-time offset that's accurate right now isn't assumed
   to still be exactly right 8 days out.
4. **An ordinary/storm regime blend** - the model fits two separate coefficient sets (quiet
   conditions vs. active storm conditions) and blends between them based on how much the two
   disagree right now, rather than picking one or the other with a hard threshold.

The model runs every 6 hours, 8 days out. NWS's own river forecast is NOT an input anywhere in
this pipeline - it's an entirely independent cross-check, which is what makes a head-to-head
comparison against it meaningful rather than circular.

## Validation

Validated the same way throughout this project: fit on historical data with named storm years
(2022, 2026) held out, then checked against those held-out years AND against all 6 named storms
individually (Fay, Irma, Ian, Nicole, Milton, and the 2026 Thanksgiving flood) - not just a single
aggregate number, since a model can look good on average while still failing badly on the cases
that matter most (a real pitfall caught and corrected more than once during development - see
`AGENTS.md`).

| | Wooley model mean&#124;miss&#124; | NWS mean&#124;miss&#124; |
|---|---|---|
| **Overall (n=42)** | **2.03 in** | 3.87 in |

Every one of the ~150 check/diagnose/test scripts in this repo is a real investigation from that
process - including the ones whose answer was "no, that doesn't work" - left in place rather than
deleted, so the full record of what was tried and why is always available, not just the parts that
worked.

## Caveats

This is an independent research tool, **not an official NOAA/NWS/SJRWMD product**, and should not
be anyone's sole basis for a safety decision during an actual flood.

- **Storm-conditions error can run wider than the validated average above for fast-moving systems
  and for storms with hyper-local rain concentration** that point rain gauges sample poorly - e.g.
  Hurricane Milton (2024), where a fast, intense rain burst arrived right at the edge of the
  forecast window and the model's "total future rain" feature couldn't anticipate it in time (see
  `diagnose_storm_p2.py` / the "burst feature" sections of `AGENTS.md` for the full story and the
  partial fix that followed).
- **The uncertainty bands are this project's own out-of-sample error at each lead time**
  (`per_horizon_rmse_personal2.json`, measured against 2022 held out from training), not a
  physically-derived confidence interval - they describe how wrong this specific model has been
  historically, not a first-principles error propagation.
- **The NWS-based forecast's own band** uses NOAA's real HEFS ensemble uncertainty where available,
  falling back to this project's own error curve only when the HEFS chart image can't be parsed for
  a given point (no public numeric HEFS feed exists for these gauges - see `hefs_parse.py`).
- **Peak-height accuracy and day-to-day accuracy are different, largely uncorrelated skills** - a
  model that tracks day-to-day levels well is not guaranteed to nail the eventual crest height, and
  vice versa (see the "live model selection" investigation in `AGENTS.md` for the full finding).
- Both models can be - and have been - **simultaneously wrong** during a genuinely unusual event;
  see `build_2026_retrospective.py`'s own output for a real example where neither forecast tracked
  the Thanksgiving 2026 flood well in its early days.

## Getting started

This repo is the model/code only - it expects two things to exist one directory up (sibling to
this repo's own folder, never inside it):

1. **`../personal_thresholds.py`** - your own property's flood-elevation measurements, if you want
   the personal alert/chart features. Copy `personal_thresholds.example.py` and fill in your own
   numbers.
2. **`../personal_email_config.py`** - recipients, a push-notification token, and local file paths
   for the scheduled email pipeline, if you want that. Copy `personal_email_config.example.py`.
3. **`../dashboard/`** - a sibling directory (this project's own deployment uses a second repo,
   [lake-jesup-dashboard](https://github.com/antgiant/lake-jesup-dashboard), as a submodule here)
   where generated charts/data land. Create it as a plain empty directory if you just want to run
   the pipeline locally without a second repo.

Run `python build_everything.py` (or `python email_social_card.py` for the full scheduled-email
pipeline) from inside this directory. See `AGENTS.md` for architecture notes and the full history
of what's been tried.

## Layout

- `data_store.py` - centralized, caching data access layer (USGS, NOAA, Open-Meteo)
- `predict_jesup_crest.py` / `predict_jesup_personal2.py` - the two forecast models (the latter is
  the Wooley model; the module/function names still say "personal2" internally - a holdover from
  before the model had its own public name - but nothing user-facing does)
- `backtest_personal2.py` - the validation harness
- `build_*.py` - chart/dashboard/email generation pipeline (see `build_everything.py` for the
  full cycle)
- `check_*.py`, `diagnose_*.py`, `test_*.py`, and the many one-off research scripts - the complete,
  unedited record of every hypothesis tested during development, documented in `AGENTS.md`
