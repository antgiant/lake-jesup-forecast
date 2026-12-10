# Lake Jesup, FL Flood Forecasting

An independent, from-scratch flood forecasting model for Lake Jesup, FL (St. Johns River basin),
built because Lake Jesup has no NWS forecast point of its own. Combines Lake Harney's and Lake
Monroe's own NWS river forecasts (translated to Jesup via a calibrated regression) with "Personal
2.0" - this project's own statistical model using upstream basin rainfall, Wekiva River discharge,
and coastal storm-surge propagation, fit against 18+ years of historical data.

Across 6 named historical storms, Personal 2.0 has been more accurate on average than the
NWS-translated forecast (mean error 2.03in vs 3.87in, winning head-to-head 32/42 times) - see
`AGENTS.md` for the full research history, every investigation (including the ones that didn't
pan out), and the reasoning behind every design decision in this codebase.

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
- `predict_jesup_crest.py` / `predict_jesup_personal2.py` - the two forecast models
- `backtest_personal2.py` - the validation harness
- `build_*.py` - chart/dashboard/email generation pipeline (see `build_everything.py` for the
  full cycle)
- `check_*.py`, `diagnose_*.py`, `test_*.py`, and the many one-off research scripts - the complete,
  unedited record of every hypothesis tested during development, documented in `AGENTS.md`
