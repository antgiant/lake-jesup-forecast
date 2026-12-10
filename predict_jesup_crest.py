"""
Predict Lake Jesup's near-term crest from Lake Harney + Lake Monroe NWS forecasts.

ALL ELEVATIONS IN THIS PROJECT ARE NAVD88, INCLUDING HARNEY AND MONROE - this was not always
true. Through predict_jesup_crest.py v1, Harney/Monroe's raw USGS "gage height" (parameter 00065)
was used directly - an unlabeled, station-specific local datum, not a geodetic one. Jesup's own
SJRWMD telemetry was separately confirmed to already report in NAVD88 (check_navd88_peaks.py,
cross-validated against the official NWS/USGS Lake Jesup Outlet gauge's own NAVD88-labeled series)
- migrated onto NAVD88 throughout per explicit user request (prompted by the NWS Jesup gauge going
offline and needing to reconcile which datum was "true"). USGS parameter 63160 ("Stream water
level elevation above NAVD 1988") exists for Harney/Monroe (live) and the Jesup Outlet gauge
(2010-2024, since retired) alongside the usual 00065 - comparing the two confirmed an EXACT,
zero-variance constant offset across all 15 years checked (2011-2026): Harney native = NAVD88 +
1.300 ft, Monroe native = NAVD88 + 0.950 ft (check_hm_offset_stability.py) - a pure, lossless unit
conversion, letting the full 28-year 00065-based history be reused via fit_navd88_coefficients.py
rather than refitting on only the NAVD88-labeled series (which would have meant losing 2008 TS Fay,
predating 63160's 2010 start). fit_navd88_coefficients.py first reproduces the OLD hardcoded
constants bit-for-bit as a sanity check on NATIVE inputs, then refits on NAVD88-shifted inputs -
confirmed analytically too (new_BETA_HARNEY = old_BETA_HARNEY + BETA_INTERACTION*0.950,
new_BETA_MONROE = old_BETA_MONROE + BETA_INTERACTION*1.300, BETA_INTERACTION unchanged, matching
the refit to 8 decimal places). All live Harney/Monroe reads (latest_instantaneous, nws_forecast,
and the HEFS chart - which NOAA also plots in native datum by default) now subtract these offsets
before use; see AGENTS.md for the full migration record and which other files/coefficient sets
were affected.

Model: jesup = -0.0436 + 0.2551*harney_navd88 + 0.6538*monroe_navd88 + 0.00923*(harney*monroe)
Fit on 1996-2026 SJRWMD/USGS daily means (excluding 2022 as a held-out test year), NAVD88.
The harney*monroe interaction term matters specifically for storm crests: a plain
Harney+Monroe linear model undershoots every one of the 8 biggest floods in the
28-year record (mean miss +0.20 ft, up to +0.35 ft for Ian), because the real
relationship steepens once both gauges are high at once (compounding backwater at
Jesup's outlet). Adding the interaction term - instead of Harney and Monroe only
being allowed to add linearly - cuts that out-of-sample storm-crest miss roughly
3x, to a mean of 0.07 ft, and removes most of the systematic low bias. Day-to-day
accuracy is unaffected (train RMSE 0.155 ft, barely different from 0.159 ft without it).

This clearly outperformed a Harney-only model (Ian RMSE 0.84 ft) and was roughly as
good as a full model with the three tributary gauges (Econlockhatchee, Howell Creek,
Gee Creek) and rainfall (Ian RMSE 0.25 ft) - Monroe alone captures most of what those
extra inputs would add, likely because Monroe's stage reflects the backwater condition
at Jesup's own outlet near Sanford, not just upstream routing like Harney.

Lead time is fundamentally capped by NOAA/NWS's own forecast horizon for Harney (GENF1)
and Monroe (SNFF1), since that is the only part of this pipeline with real forward-looking
information (weather forecast guidance). Typically ~5 days. Rerun this script at any time
during a future flood to get an updated crest estimate.

Usage: python predict_jesup_crest.py
Requires internet access (USGS NWIS, NOAA NWPS). No API keys needed.
"""
import urllib.request, json, csv, sys, argparse, datetime
import data_store as ds

# Canonical values now live in data_store.py (the centralized data store) - re-exported here under
# their original names so every existing `from predict_jesup_crest import HARNEY_NAVD88_OFFSET`
# (and similar) elsewhere in this project keeps working unchanged.
HARNEY_NAVD88_OFFSET = ds.HARNEY_NAVD88_OFFSET
MONROE_NAVD88_OFFSET = ds.MONROE_NAVD88_OFFSET
JESUP_LKJF1_NATIVE_OFFSET = ds.JESUP_LKJF1_NATIVE_OFFSET

BETA0, BETA_HARNEY, BETA_MONROE, BETA_INTERACTION = (
    -0.04355109920392117, 0.2550947139173086, 0.6537913462343917, 0.00922870017682509)
STORM_RMSE = 0.147   # Ian-window RMSE with the interaction term, ft - storm-conditions uncertainty band
NORMAL_RMSE = 0.155  # all-condition training RMSE, ft

# Storm forward speed as an uncertainty-WIDENING signal (not a point-bias correction) - fit from
# 5 named storms' NHC forward speed (mph, at closest approach to this basin) vs this model's
# actual |miss| (ft): Fay (4.2, 0.14), Ian (8.6, 0.03), Nicole (15.0, 0.55), Irma (16.9, 0.07),
# Milton (18.2, 1.65). Weak (R=0.59, n=5) but directionally consistent and physically sensible:
# a fast-moving storm gives the watershed and our once-daily gauge network less time to register
# what's happening before the forecast window closes. Storm SIZE (NHC 34kt wind radius) and
# track distance from the basin at closest approach were tested too and did NOT correlate with
# |miss| (size r=-0.17, distance r=-0.13, size/distance r=-0.10) - a storm's rain band placement,
# not its overall size or how close its center track passes, is what actually drives the big
# misses (see Milton's hyper-local Sanford/De Bary band above), and that isn't predictable from
# track geometry. Speed is the only one of the three worth using. Given n=5, this is a coarse,
# honestly-caveated heuristic, not a calibrated model: it only ever WIDENS the band (clamped to
# never go below STORM_RMSE), and should not be trusted precisely far outside the 4-18 mph range
# it was fit on.
STORM_SPEED_FIT_SLOPE = 0.0676
STORM_SPEED_FIT_INTERCEPT = -0.362


def widened_storm_rmse(speed_mph):
    fitted = STORM_SPEED_FIT_INTERCEPT + STORM_SPEED_FIT_SLOPE * speed_mph
    return max(STORM_RMSE, fitted)


def fetch(url, timeout=30):
    """Delegates to data_store's _fetch_url for retry-with-backoff (respects a 429's Retry-After
    header; backs off harder on 429 than on an ordinary transient blip) - this project's single
    most-used fetch helper, so this is where that behavior pays off the most."""
    return ds._fetch_url(url, timeout=timeout).decode()


def latest_instantaneous(site, parm='00065', navd88_offset=0.0):
    """navd88_offset: subtracted from the raw USGS reading before returning - pass
    HARNEY_NAVD88_OFFSET/MONROE_NAVD88_OFFSET for Harney/Monroe (parameter 00065 is that
    station's own unlabeled local gage datum, not NAVD88 - see this module's docstring).
    Delegates to data_store's cached Harney/Monroe series for the two sites this is ever actually
    called with in practice; falls back to a direct, uncached fetch for any other site/parm."""
    if parm == '00065' and site == '02234000':
        return ds.harney_series(navd88=False)[-1][1] - navd88_offset
    if parm == '00065' and site == '02234500':
        return ds.monroe_series(navd88=False)[-1][1] - navd88_offset
    url = f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd={parm}&period=P3D&format=rdb'
    text = fetch(url)
    last = None
    for line in text.splitlines():
        if line.startswith('USGS'):
            parts = line.split('\t')
            if len(parts) >= 5 and parts[1] == site and parts[4] not in ('', 'Ice', 'Eqp'):
                last = float(parts[4])
    if last is None:
        raise RuntimeError(f'no recent instantaneous reading for site {site}')
    return last - navd88_offset


def latest_jesup_level():
    """Reads Lake Jesup's level - delegates to data_store.jesup_series() (cached, outlier-rejected;
    see data_store.py for the live incident that fix was built for)."""
    series = ds.jesup_series()
    if not series:
        raise RuntimeError('no usable Jesup reading found')
    dt, height = series[-1]
    return height, dt.astimezone()

def fetch_jesup_series(start_dt):
    """Real Lake Jesup level readings (NAVD88, SJRWMD telemetry) from start_dt through now -
    delegates to data_store.jesup_series() (the Zarr/Blosc/LZ4 decode + outlier rejection now live
    there, not duplicated here). Returns a list of (aware datetime, height) tuples, oldest first."""
    return [(t, v) for t, v in ds.jesup_series() if t >= start_dt]


def nws_forecast(lid, navd88_offset=0.0):
    """navd88_offset: subtracted from every forecast value - NWS publishes GENF1/SNFF1 in each
    station's native gage datum by default (see this module's docstring), not NAVD88."""
    url = f'https://api.water.noaa.gov/nwps/v1/gauges/{lid}/stageflow/forecast'
    data = json.loads(fetch(url))
    return {p['validTime']: p['primary'] - navd88_offset for p in data['data']}, data['issuedTime']


def download_hefs_charts():
    """
    NWS/SERFC also runs a 10-day ensemble (HEFS) forecast for Harney and Monroe that
    captures real forecast uncertainty - a median plus 25-75/10-25/5-10 percentile bands -
    which the single-line 'official forecast' above does not. There is no public numeric
    API for it (only these chart images), so reading percentile values off them is manual:
    open the two PNGs below, read off stage values (ft) for Harney and Monroe at whatever
    future date you care about, and pass them with --harney-pctl / --monroe-pctl to get
    those propagated through to a Jesup range instead of just the single-line estimate.
    """
    urls = {
        'genf1_hefs.png': 'https://water.noaa.gov/resources/probabilistic/short_term/GENF1.shortrange.hefs.png',
        'snff1_hefs.png': 'https://water.noaa.gov/resources/probabilistic/short_term/SNFF1.shortrange.hefs.png',
    }
    paths = {}
    for fn, url in urls.items():
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        data = urllib.request.urlopen(req, timeout=30).read()
        with open(fn, 'wb') as f:
            f.write(data)
        paths[fn] = url
    return paths


def predict(harney, monroe):
    return BETA0 + BETA_HARNEY * harney + BETA_MONROE * monroe + BETA_INTERACTION * harney * monroe


# Algebraic inverses of predict() - solve the same linear-in-one-variable equation for harney (resp.
# monroe) holding the other two readings fixed. Used by data_store.py's cross-lake outlier check: if
# a lake's actual reading disagrees with what the OTHER TWO imply about it (via these), that's the
# signal something's wrong with THAT reading - see data_store.py for the threshold calibration and
# why HARNEY_RESIDUAL_THRESHOLD_FT has to be so much wider than the other two (BETA_HARNEY is small,
# so this inversion amplifies ordinary model noise heavily - this check is a coarse, last-resort net
# for Harney specifically, not a sensitive one).
def invert_harney(monroe, jesup):
    return (jesup - BETA0 - BETA_MONROE * monroe) / (BETA_HARNEY + BETA_INTERACTION * monroe)


def invert_monroe(harney, jesup):
    return (jesup - BETA0 - BETA_HARNEY * harney) / (BETA_MONROE + BETA_INTERACTION * harney)


# ---------------------------------------------------------------------------
# Rainfall-informed, NWS-independent path.
#
# NWS's own forecast is the only part of the main pipeline with real forward-looking
# information, so without it, lead time is normally capped at 1-3 days (see the session
# notes this script came out of). But Harney and Monroe's watershed extends well south of
# Sanford, through the slow, flat Upper St. Johns River Basin toward Melbourne/Cape
# Canaveral - rain that falls there takes days to arrive. Trailing rainfall across that
# basin (see UPPER_BASIN_STATIONS below) measurably improves
# a k-day-ahead forecast of Harney and Monroe THEMSELVES (not Jesup directly - adding it
# straight into the Harney+Monroe->Jesup translation does nothing, since Harney/Monroe's
# own levels already encode what reaches them). Tested against 2022 (RMSE, no-rain vs
# +14-day-trailing-MLB-rain): Harney 10-day 1.017->0.958 ft, 14-day 1.314->1.226 ft;
# Monroe 10-day 0.741->0.705 ft, 14-day 0.957->0.902 ft. Modest (~5-6%) but consistent,
# and it is a genuinely independent forecast path - useful as a cross-check against NWS,
# not a replacement for it.
# ---------------------------------------------------------------------------

def fetch_usgs_dv_series(site, parm='00065', start_date='1996-01-01'):
    """Cached via data_store (fetch-the-gap-only) - this is the shared USGS daily-value fetcher
    most of this project's research/backtest scripts call directly, so caching it here is what lets
    all of them benefit without each needing its own change."""
    def _raw(start):
        url = (f'https://waterservices.usgs.gov/nwis/dv/?sites={site}&parameterCd={parm}'
               f'&statCd=00003&startDT={start}&format=rdb')
        text = fetch(url, timeout=60)
        out = {}
        for line in text.splitlines():
            if line.startswith('#') or not line.strip():
                continue
            parts = line.split('\t')
            if parts[0] == 'agency_cd' or (len(parts) > 1 and parts[1] == '15s'):
                continue
            if len(parts) < 4 or parts[3] == '':
                continue
            try:
                out[datetime.date.fromisoformat(parts[2])] = float(parts[3])
            except ValueError:
                pass
        return out
    return ds.cached_date_dict(f'usgs_dv_{site}_{parm}', _raw, start_date)


# Two distinct rainfall signals, not one blended number - kept as separate features so the
# regression can weigh each on its own:
#
# 1. UPPER_BASIN_STATIONS: three stations spanning Harney's slow, far-upstream contributing
#    watershed (MLB middle reach, VRB the St. Johns Marsh conservation areas - the largest
#    sub-basin, XMR the coastal strip). This captures the "Ian-type" mechanism: rain falling
#    far upstream that takes days to drain down to Harney/Monroe.
#
# 2. LOCAL_STATION (Orlando Sanford Intl, SFB): sits almost exactly between Harney and Monroe.
#    Captures direct, immediate rainfall ON the gauges themselves, which turned out to matter
#    far more than upstream travel time for a storm whose heavy band sits right over Sanford.
#
# Why both: Hurricane Milton (2024) dropped only 3.25 in at Melbourne and a moderate ~4.5 in
# basin-wide average, yet Harney rose 4 ft - because Milton's heaviest band ran through
# Sanford/De Bary/Mount Plymouth (NWS: Seminole County 6-10 in, locally 13 in; FSU state
# climatologist: De Bary 14.73 in, Mount Plymouth 15.01 in), a *local*, not upstream, event.
# The basin-wide stations alone missed this (Milton miss 2.82 ft); adding Sanford as its own
# feature (not blended into the basin average, which would dilute it) cut that to 1.94 ft -
# and improved general day-to-day accuracy more than anything else tried (2022 RMSE at 9-day
# lead: 0.659 -> 0.430). A 651-call systematic 21-point MRMS radar grid was also tested and
# did *not* beat this simple one-station fix (RMSE 0.567, Milton 2.86 ft) - the basin-average
# *concept* was the problem (it dilutes a geographically lopsided storm), not gauge density.
UPPER_BASIN_STATIONS = {'MLB': 0.3, 'VRB': 0.5, 'XMR': 0.2}
UPPER_BASIN_COORDS = {'MLB': (28.1028, -80.6450), 'VRB': (27.6556, -80.4178), 'XMR': (28.4675, -80.5469)}
LOCAL_STATION = 'SFB'
LOCAL_COORDS = (28.78333, -81.25)

# A third, genuinely different signal: the Wekiva River (USGS 02235000), a real NWS forecast
# point (WEKF1) that joins the St. Johns right at Sanford. NWS/SERFC's own model-design paper
# for this river states "68% of the total volume comes from local flow, with 32% from the
# upstream boundary above Lake Harney" - local tributaries like the Wekiva dominate the
# system's volume more than Harney's own upstream basin does. During Milton, Wekiva's
# discharge spiked 374 -> 2150 cfs in two days: a direct, unambiguous measurement of the real
# local surge, vs. a rainfall proxy that has to be converted to runoff by the model itself.
#
# Used as a STAGED model, not thrown in raw: a dedicated Wekiva(t+k) ~ f(rainfall) model is
# fit first, on ~9,000 ordinary days (2001-present) of real Wekiva-basin rainfall - far more
# data than the handful of named storms - and that forecast is what feeds Harney/Monroe, not
# raw Wekiva rainfall/discharge directly. Feeding raw Wekiva discharge (or a discharge trend,
# or raw Wekiva-basin rainfall) straight into the Harney/Monroe regression was tried first and
# rejected: it fixed Milton but made Ian and Irma meaningfully worse, because with only ~7
# storms to calibrate against, the model was partly overfitting to Milton specifically. The
# staged version is more stable across every event (Ian: -0.16 -> -0.00 ft; Irma: stays near
# its original +0.37 -> +0.13 ft) at the cost of a smaller, more honest Milton improvement
# (+1.94 -> +1.76 ft, vs. a deceptive +0.00 ft from the overfit raw version). General 2022
# RMSE at 9-day lead: 0.430 -> 0.408 ft. Normal wet-season accuracy (Jun-Aug) is far better
# still, around 0.24 ft RMSE - the hard cases here are specifically the rare tropical extremes.
WEKIVA_SITE = '02235000'
WEKIVA_RAIN_COORDS = (28.7128, -81.4620)
WEKIVA_RAIN_START_YEAR = 2001  # MRMS reanalysis coverage doesn't reliably start earlier

# A fourth signal: storm surge, propagated up the St. Johns River from the ocean.
#
# Raw/windowed coastal surge and wind features were tried extensively (wind magnitude,
# directional/onshore-vector wind, day-aligned wind-to-surge) and every one either did
# nothing or fixed Milton at the cost of the other storms - because there are only ~6-8
# named storms to calibrate a direct Mayport-surge-to-Harney relationship against, so any
# fit was really just fitting Milton. The fix: reframe it as signal propagation through the
# chain of USGS gauges between the ocean and Harney (several explicitly flagged "ST-TS",
# tidal stream, by USGS), which turns a handful of storms into ~9,300 ORDINARY days where
# the same physics (an ocean-driven pulse propagating upriver with delay and attenuation)
# is measurable at much smaller, routine magnitude. Daily mean surge at Mayport (observed
# minus predicted tide, NOAA 8720218), detrended against each upstream gauge's own trailing
# baseline, correlates cleanly and with physically sensible increasing lag the whole way up:
# Jacksonville (~mi 25) r=0.69 lag 0d, Buffalo Bluff (~mi 85) r=0.62 lag 0d, Astor (~mi 125)
# r=0.53 lag 1d, DeLand (~mi 150) r=0.44 lag 2d, Monroe r=0.29 lag 3d, Harney r=0.18 lag 5d.
# Weak by the time it reaches Harney, but real and - crucially - calibrated on thousands of
# ordinary days rather than overfit to one storm. Using THIS as the surge feature (Mayport's
# own surge value, at the validated 5-day lag, as a predictor of Harney's k-days-ahead
# change) is the first surge-related feature all session to help Milton (1.76 -> 1.65 ft)
# WITHOUT making any other historical storm worse, and it also improves general 2022 RMSE
# at 9-day lead (0.408 -> 0.396 ft). Modest, but genuinely load-bearing rather than overfit.
MAYPORT_SURGE_STATION = '8720218'
SURGE_LAG_DAYS = 5  # Mayport -> Harney propagation delay, from the chain correlation above

# An amplitude-dependent (nonlinear) version of the surge transfer function was also tried -
# storm surge is physically a shallow-water wave (the same wave class as a tsunami), and that
# class of wave genuinely does have amplitude-dependent speed/attenuation, so a fixed linear
# slope calibrated mostly on small ordinary-day pulses could plausibly underpredict a rare large
# one. It didn't help: Milton was unchanged (1.65 -> 1.66 ft) and Ian got meaningfully worse
# (+0.03 -> -0.19 ft), because Ian had the LARGEST raw Mayport surge of all 6 storms yet one of
# the smallest misses - the opposite of what amplitude-dependent amplification would predict.
# Milton's residual error looks driven by its hyper-local rainfall concentration (see
# UPPER_BASIN_STATIONS/LOCAL_STATION above), not surge-wave nonlinearity. Kept the feature linear.

# All five staged sub-models above (Wekiva stage-1, Harney/Monroe surge stage-1, Harney/Monroe
# stage-2) are refit-heavy: each needs the FULL multi-decade history to calibrate properly. Doing
# that on every live run was correct for development/validation but made every run slow (the
# surge history fetch alone is ~60 politely-spaced NOAA calls). Since the coefficients barely
# move once a few more weeks of data are added, they're baked in here instead - computed once by
# bake_coefficients.py from the same held-out-2022 convention as BETA0/BETA_HARNEY/etc above, and
# only refetched/refit for a live run as whatever the forecast genuinely needs fresh: today's
# conditions, trailing rain/surge, and NOAA's QPF forecast. Rerun bake_coefficients.py and paste
# its output back in here if you want to recalibrate against newer data (e.g. after a future storm).
WEK_BETA = {
    1: [11.251570988894455, 0.9328589201695466, 0.45569360239250095, 2.5111885317269027, 26.24683610401341],
    2: [20.001292839801714, 0.8742376712189867, 0.6085743487602165, 1.1299655043676147, 53.68743267518493],
    3: [28.097817960492065, 0.8198956885654178, 0.6422415249067255, -1.3813932115912753, 66.54255373316774],
    4: [35.35691889425545, 0.7709104596696439, 0.6252557311353885, -4.359758896870305, 73.27539783494032],
    5: [42.167318384980625, 0.7256413191902213, 0.5764227134016293, -7.219230810305392, 76.05277312711843],
    6: [48.42794592033872, 0.6845679778505236, 0.5036825088550683, -9.796328401565964, 76.41587328393456],
    7: [53.60141406959528, 0.650225596005602, 0.4236354639094418, -12.323281875449577, 75.65486717007316],
    8: [58.02573922504406, 0.6202116887519179, 0.34704495247053957, -14.495134238283777, 73.99690240616209],
    9: [62.11625996355083, 0.5927074310763364, 0.2778427483965461, -16.133733443816638, 71.5507835133416],
    10: [65.60703298834687, 0.5688458446713807, 0.2082400419418492, -17.45204317484037, 68.8074651346346],
    11: [68.39381959540776, 0.5491451476726636, 0.13422087531025173, -18.52236034931221, 65.91038883037933],
    12: [70.0558378287551, 0.5360108788443474, 0.07484083173108291, -19.738964465390254, 63.18659047542292],
    13: [71.58943795833454, 0.5238674914048453, 0.025016424558857442, -20.482529500128166, 60.283142455809404],
    14: [72.75926956817932, 0.513687161086527, -0.012105489232193789, -21.01099425649749, 57.47097849499807],
}
SURGE_BETA_H = {
    1: [-0.009782115192225698, 0.052163852791009636, 0.0],
    2: [-0.01947004476968247, 0.1030928198272067, 0.0],
    3: [-0.02718176884765713, 0.14432986678789259, 0.0],
    4: [-0.03254536084927237, 0.17315156994139028, 0.0],
    5: [-0.0358585735059569, 0.1906733790138888, 0.0],
    6: [-0.044951608067515345, 0.02016576005416057, 0.21840390999086234],
    7: [-0.055061783962443184, 0.07019703336333014, 0.22071871194050485],
    8: [-0.06205384949018887, 0.09032853192570234, 0.2365792589620157],
    9: [-0.0658884017932608, 0.10412895858104496, 0.243519553222032],
    10: [-0.06800534040532605, 0.11411077530876325, 0.2448954275641206],
    11: [-0.06937179114386903, 0.12029193851712977, 0.2459314106373392],
    12: [-0.07070248514343219, 0.12283081521955426, 0.25074272397959746],
    13: [-0.07160851889337655, 0.1218646155491838, 0.25673086198940204],
    14: [-0.0717598323907892, 0.11971023382106492, 0.25854742030653083],
}
SURGE_BETA_M = {
    1: [-0.010804669315032914, 0.059752990210231095, 0.0],
    2: [-0.019126246412487363, 0.10587010726368366, 0.0],
    3: [-0.02402403996794444, 0.13297906360716327, 0.0],
    4: [-0.026200691746552176, 0.14485255311308934, 0.0],
    5: [-0.026507370425127783, 0.14661708083590017, 0.0],
    6: [-0.0345146524218754, -0.08828066927980968, 0.27926677593750954],
    7: [-0.04297777760867271, -0.024059125011827526, 0.2622641192341271],
    8: [-0.047888288813595865, -0.007238371257911713, 0.27341562387163876],
    9: [-0.05025061592918537, -0.004268185416211059, 0.284098411095716],
    10: [-0.051440642971752035, -0.006000649775064065, 0.2924152527197929],
    11: [-0.05179354371596133, -0.011338150690182486, 0.30043619574885333],
    12: [-0.05189526426970679, -0.017522291477953686, 0.30782035466240293],
    13: [-0.052077662370603336, -0.023620609706692525, 0.315553188083155],
    14: [-0.05183709144218694, -0.03311006919124558, 0.3241968583488155],
}
HARNEY_BETA = {
    1: [-0.003140444397802008, 0.9970933914535224, 0.7526447925115132, 0.002525861130615575, 0.017955045945985338, 0.0022090086548862114, 0.05602444779713889, -2.4799161560192905e-05, 0.2977989034949317],
    2: [-0.021534161536800264, 0.9912386755850754, 1.2744447578847575, 0.005856431582147985, 0.030157101697718215, 0.0016023662960965072, 0.1004328612843298, -5.442905371394145e-06, 0.3744316822884951],
    3: [-0.047508842007413205, 0.9835231660929283, 1.6320599417962485, 0.009435525389392942, 0.04259595443767135, -0.00017629471510778008, 0.1261525911875687, 3.797160153635167e-05, 0.41562045406437925],
    4: [-0.07808853532629653, 0.9747454893996437, 1.8444784444378606, 0.013888863087277936, 0.05181523503093568, -0.0021653498180338815, 0.14822927412851974, 8.131264761349785e-05, 0.4393877644865032],
    5: [-0.11575451190299736, 0.9653864059789857, 1.9553284588361222, 0.018389327893791732, 0.062416590474220386, -0.004341487446265058, 0.1652580852808497, 0.0001361904107665643, 0.44945770891796105],
    6: [-0.15264603700674462, 0.9557685014195889, 2.0526334931697514, 0.02210216099662362, 0.067881390266912, -0.0063129210720933105, 0.1815519499345691, 0.0001853774107261942, 0.5589527564701456],
    7: [-0.19167485815196117, 0.9463714458168108, 2.1145148476725955, 0.026238295629261433, 0.07286785392978887, -0.0086253755759438, 0.19449163658674828, 0.00023184253195907483, 0.553259161331735],
    8: [-0.23460885752633368, 0.9374588342363165, 2.1725480539025126, 0.029970277884104154, 0.0769449819471153, -0.011876575546092701, 0.20494747147440925, 0.00029244257689988487, 0.5430664025419982],
    9: [-0.2800015603266165, 0.9283161681127318, 2.210873745140057, 0.03399101247438191, 0.0817006343576619, -0.01491126152856168, 0.21114565386799766, 0.00036278223205355755, 0.5236274292941363],
    10: [-0.328667070287269, 0.9189545305540848, 2.22366849400814, 0.03729473827225537, 0.08729583916495633, -0.017496851011922616, 0.21501161370703756, 0.00044534490011213416, 0.4993202421001145],
    11: [-0.3766689143988234, 0.9098269409164779, 2.2262178599476776, 0.04014999480588477, 0.09296528310729493, -0.019218905670878025, 0.21797191860537077, 0.0005169747781391513, 0.4780409537467199],
    12: [-0.4241128572310192, 0.9007503822417608, 2.2338491256591886, 0.04297751693388909, 0.09780140356146586, -0.021362993450380813, 0.22053539966758026, 0.0005878706382112619, 0.4651300281216562],
    13: [-0.46905238827567164, 0.8920277482224857, 2.254118424501775, 0.04513886468935304, 0.10307529191456768, -0.022784572220025612, 0.22155593587714342, 0.0006465282155888624, 0.44653834557662203],
    14: [-0.5120720940118229, 0.8830280419611255, 2.2659675645893214, 0.04716891194267728, 0.10889957058148787, -0.02362955806924391, 0.22110423555327885, 0.0006982129612371329, 0.421190893948821],
}
MONROE_BETA = {
    1: [-0.0064646974837373715, 0.9939723777661666, 0.5821509024812621, 0.0023641126700616327, 0.010303461916642928, 0.0018413672929594753, 0.04405808046475493, 1.1335241776765711e-05, 0.3740217374987481],
    2: [-0.028532787202077248, 0.9833173149354812, 0.8568823724767445, 0.005904698652296445, 0.014604855721672774, 0.0012657323691944937, 0.0733837903197691, 8.680187164583332e-05, 0.45644811674727737],
    3: [-0.05850368450370669, 0.9720404184556298, 1.0305217577976613, 0.009340401380419854, 0.020455572391285506, -0.0001867930956403526, 0.08758622578879041, 0.0001888235730847286, 0.46647315418785773],
    4: [-0.09330985392441575, 0.9610877863336927, 1.153526257892999, 0.012572076302276605, 0.026102217900098618, -0.0016887819281543271, 0.09502803920122603, 0.00030169677821250416, 0.44178404616445105],
    5: [-0.12950371287911608, 0.9509837638861866, 1.2585485090910586, 0.015732141217133955, 0.03188921274004597, -0.002971050069174019, 0.09889921557123285, 0.00040821990857842677, 0.3885565652490271],
    6: [-0.157389515618547, 0.9368053115450288, 1.2904056959107497, 0.018496829299851074, 0.0341406386800464, -0.0029615613708843156, 0.0991191165991773, 0.0005165114867216689, 0.6895382615451883],
    7: [-0.17909876800926666, 0.9261774515806679, 1.4213477354552118, 0.021665453044361578, 0.03663012029008618, -0.0036787452505911925, 0.10083729043109046, 0.000573337113367137, 0.7263183084848033],
    8: [-0.2033209042141619, 0.9166602574126829, 1.5396784865105968, 0.025090632552736306, 0.039086047684004796, -0.005177861286922969, 0.10364168877322225, 0.0006276334342428678, 0.7341255960775209],
    9: [-0.2306941045488223, 0.9074856607225117, 1.6070100097823417, 0.028595206376713842, 0.042047342677665356, -0.006334911586706116, 0.10605549588229554, 0.0006824857692296727, 0.7220496091503088],
    10: [-0.2576696902045471, 0.8989992486245135, 1.6728485794587422, 0.031298155077161494, 0.0451118306463301, -0.007417486011833174, 0.10881178022740116, 0.0007285817140676065, 0.7135520878575236],
    11: [-0.28587802612443897, 0.8901404357216531, 1.7045359574666323, 0.034104101688924235, 0.048009776326453146, -0.008389292607519517, 0.11086467861204047, 0.0007794990351880663, 0.7067862513817414],
    12: [-0.3136611975142188, 0.8813274768809524, 1.7360534416264988, 0.03669270891705299, 0.05095845699380125, -0.009775600515055162, 0.1125420763847559, 0.0008297371493059448, 0.7039228434507716],
    13: [-0.33827142885734224, 0.8727900616086716, 1.7680074583147534, 0.03878387685995794, 0.05426712490542113, -0.010937112018985872, 0.11400641737733261, 0.0008636235071911038, 0.6997393269152637],
    14: [-0.3622381720642828, 0.8644811431425728, 1.7965966209559674, 0.040658376834217295, 0.05793551816936103, -0.012066979139139433, 0.11486245140261823, 0.000892077298743916, 0.6925409025880116],
}


def fetch_station_forecast_rain(lat, lon):
    """NOAA's own gridded QPF forecast (quantitativePrecipitation) at one point."""
    import re
    req = urllib.request.Request(f'https://api.weather.gov/points/{lat},{lon}',
                                  headers={'User-Agent': 'jesup-crest-model (research use)'})
    points = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
    grid_url = points['properties']['forecastGridData']
    req2 = urllib.request.Request(grid_url, headers={'User-Agent': 'jesup-crest-model (research use)'})
    grid = json.loads(urllib.request.urlopen(req2, timeout=20).read().decode())
    qpf = grid['properties']['quantitativePrecipitation']['values']

    daily_mm = {}
    for v in qpf:
        start_str, dur = v['validTime'].split('/')
        start = datetime.datetime.fromisoformat(start_str)
        m = re.match(r'PT(\d+)H', dur)
        hours = int(m.group(1)) if m else 1
        val = v['value'] or 0
        for h in range(hours):
            t = start + datetime.timedelta(hours=h) - datetime.timedelta(hours=5)  # approx EST
            daily_mm[t.date()] = daily_mm.get(t.date(), 0.0) + val / hours
    return {d: mm / 25.4 for d, mm in daily_mm.items()}


def fetch_mlb_forecast_rain():
    """Area-weighted mean QPF forecast across the three upper-basin stations."""
    per_station = {name: fetch_station_forecast_rain(*UPPER_BASIN_COORDS[name])
                    for name in UPPER_BASIN_STATIONS}
    return _area_weighted_mean(per_station)


def fetch_local_forecast_rain():
    """NOAA's QPF forecast at Sanford - the local-rainfall signal, kept separate from the
    upper-basin average (see LOCAL_STATION comment above)."""
    return fetch_station_forecast_rain(*LOCAL_COORDS)


def _area_weighted_mean(per_station):
    out = {}
    for d in set().union(*per_station.values()):
        wsum, vsum = 0.0, 0.0
        for name, series in per_station.items():
            if d in series:
                w = UPPER_BASIN_STATIONS[name]
                wsum += w
                vsum += w * series[d]
        if wsum > 0:
            out[d] = vsum / wsum
    return out


def fetch_station_daily_rain(station, start_date=None):
    """Cached via data_store (fetch-the-gap-only)."""
    import time
    def _raw(start):
        now = datetime.date.today()
        url = ('https://mesonet.agron.iastate.edu/cgi-bin/request/daily.py?network=FL_ASOS'
               f'&stations={station}&year1={start.year}&month1={start.month}&day1={start.day}'
               f'&year2={now.year}&month2={now.month}&day2={now.day}')
        text = None
        for attempt in range(5):
            try:
                text = fetch(url, timeout=60)
                break
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    time.sleep(5 * (attempt + 1))
                else:
                    raise
        if text is None:
            raise RuntimeError(f'rate-limited fetching {station} daily rain after 5 attempts')
        time.sleep(1.5)  # respectful spacing before the next station call
        lines = text.splitlines()
        header = lines[0].split(',')
        pi = header.index('precip_in')
        out = {}
        for line in lines[1:]:
            parts = line.split(',')
            if len(parts) <= pi or parts[pi] in ('None', ''):
                continue
            try:
                out[datetime.date.fromisoformat(parts[1])] = float(parts[pi])
            except ValueError:
                pass
        return out
    return ds.cached_date_dict(f'asos_daily_{station}', _raw, start_date or datetime.date(1996, 1, 1))


def fetch_mlb_daily_rain(start_date=None):
    """Area-weighted mean daily rainfall across the three upper-basin stations."""
    per_station = {name: fetch_station_daily_rain(name, start_date) for name in UPPER_BASIN_STATIONS}
    return _area_weighted_mean(per_station)


def fetch_local_daily_rain(start_date=None):
    """Daily rainfall at Sanford - the local-rainfall signal, kept separate from the
    upper-basin average (see LOCAL_STATION comment above)."""
    return fetch_station_daily_rain(LOCAL_STATION, start_date)


def fetch_relevant_rain_daily(start_date=None):
    """{date: total inches} - upper-basin (area-weighted MLB/VRB/XMR) PLUS local (Sanford/SFB)
    daily rain, SUMMED into one number. These two are deliberately kept SEPARATE as regression
    features above (so the model can weigh upstream vs. local rain differently - a Milton-style
    locally-concentrated storm would get diluted by blending them) - that reasoning is about
    PREDICTING height, not about this: a single illustrative "how much relevant rain fell, in
    total" figure for a plain wetter/drier comparison has no such concern. Added for the Jeffrey
    Blair Abbott Predictor's rain-difference arrows, per explicit user request ("include all the
    rain the model found relevant") - replacing the single Open-Meteo point near Jesup's own
    coordinates (JESUP_RAIN_LAT/LON in data_store.py) that chart had used, which isn't actually one
    of the two locations Personal 2.0's own regression found predictive at all."""
    basin = fetch_mlb_daily_rain(start_date)
    local = fetch_local_daily_rain(start_date)
    return {d: basin.get(d, 0.0) + local.get(d, 0.0) for d in set(basin) | set(local)}


def fetch_relevant_rain_forecast():
    """{date: total inches} - upper-basin + local QPF forecast, summed - see
    fetch_relevant_rain_daily()'s own docstring for why summing these two specifically (not a
    single blended regression feature) is the right choice here."""
    basin_fc = fetch_mlb_forecast_rain()
    local_fc = fetch_local_forecast_rain()
    return {d: basin_fc.get(d, 0.0) + local_fc.get(d, 0.0) for d in set(basin_fc) | set(local_fc)}


def fetch_wekiva_discharge(start_date='1996-01-01'):
    """Daily mean Wekiva River discharge (USGS 02235000) - the direct, measured local-inflow
    signal (see WEKIVA_SITE comment above)."""
    return fetch_usgs_dv_series(WEKIVA_SITE, parm='00060', start_date=start_date)


def fetch_wekiva_rain_recent(days=20):
    """MRMS (radar-based) rainfall over the Wekiva basin for just the last few days - a single
    request works fine at this range (see fetch_wekiva_rain_history's docstring for why the
    multi-year version needs year-by-year chunking; that limit doesn't apply at this length).
    Used for the LIVE trailing-rain feature; the full multi-year history is only needed once,
    to bake the stage-1 coefficients (see bake_coefficients.py / WEK_BETA above). Cached via
    data_store (fetch-the-gap-only)."""
    def _raw(start):
        lat, lon = WEKIVA_RAIN_COORDS
        end = datetime.date.today()
        url = f'https://mesonet.agron.iastate.edu/iemre/multiday/{start}/{end}/{lat}/{lon}/json'
        data = json.loads(fetch(url, timeout=30))
        return {datetime.date.fromisoformat(row['date']): row['mrms_precip_in']
                for row in data['data'] if row.get('mrms_precip_in') is not None}
    return ds.cached_date_dict('wekiva_rain_recent', _raw, datetime.date.today() - datetime.timedelta(days=days))


def fetch_wekiva_rain_history():
    """Full MRMS (radar-based) rainfall history over the Wekiva basin specifically, fetched
    year by year since IEM's reanalysis API silently drops this field for ranges over ~1 year.
    ~26 requests, politely spaced - this is what lets the stage-1 rain->discharge model below
    be calibrated on thousands of ordinary days instead of a handful of storms. Only needed to
    (re)bake the WEK_BETA coefficients (see bake_coefficients.py), not for routine live runs.
    Cached via data_store.cached_once - a whole-history pull with no incremental parameter, so a
    rerun within a week reuses the same result instead of repeating ~26 politely-spaced calls."""
    def _raw():
        import time
        lat, lon = WEKIVA_RAIN_COORDS
        out = {}
        this_year = datetime.date.today().year
        for year in range(WEKIVA_RAIN_START_YEAR, this_year + 1):
            url = (f'https://mesonet.agron.iastate.edu/iemre/multiday/{year}-01-01/{year}-12-31/'
                   f'{lat}/{lon}/json')
            for attempt in range(4):
                try:
                    data = json.loads(fetch(url, timeout=30))
                    for row in data['data']:
                        if row.get('mrms_precip_in') is not None:
                            out[datetime.date.fromisoformat(row['date'])] = row['mrms_precip_in']
                    break
                except Exception:
                    time.sleep(5)
            time.sleep(1.5)
        return out
    return ds.cached_once('wekiva_rain_history', _raw, max_age_days=7)


def fetch_wekiva_rain_forecast():
    """NOAA's QPF forecast over the Wekiva basin specifically."""
    return fetch_station_forecast_rain(*WEKIVA_RAIN_COORDS)


def fetch_mayport_surge_history():
    """Daily mean surge (observed hourly tide minus predicted tide) at Mayport, NOAA 8720218 -
    the mouth of the St. Johns River. Fetched year by year: the 6-min water_level/wind products
    cap at 31 days per request, but hourly_height + predictions(interval=h) allow full-year
    requests, so this is ~60 politely-spaced calls instead of ~360. This is what lets the
    propagated-surge model below be calibrated on ~30 years of ordinary days (see the comment
    above MAYPORT_SURGE_STATION). Only needed to (re)bake SURGE_BETA_H/SURGE_BETA_M (see
    bake_coefficients.py), not for routine live runs - those use fetch_mayport_surge_recent.
    Cached via data_store.cached_once - a whole-history pull with no incremental parameter, so a
    rerun within a week reuses the same result instead of repeating ~60 politely-spaced calls."""
    def _raw():
        import time
        obs, pred = {}, {}
        this_year = datetime.date.today().year
        for year in range(1996, this_year + 1):
            for product, json_key, store in (('hourly_height', 'data', obs), ('predictions', 'predictions', pred)):
                params = (f'station={MAYPORT_SURGE_STATION}&product={product}&datum=MLLW&time_zone=gmt'
                          f'&units=english&format=json&begin_date={year}0101&end_date={year}1231')
                if product == 'predictions':
                    params += '&interval=h'
                for attempt in range(4):
                    try:
                        data = json.loads(fetch(
                            f'https://api.tidesandcurrents.noaa.gov/api/prod/datagetter?{params}', timeout=30))
                        for row in data.get(json_key, []):
                            v = row.get('v')
                            if v not in (None, ''):
                                store.setdefault(row['t'][:10], []).append(float(v))
                        break
                    except Exception:
                        time.sleep(4)
                time.sleep(1.0)
        surge = {}
        for d in set(obs) & set(pred):
            surge[datetime.date.fromisoformat(d)] = sum(obs[d]) / len(obs[d]) - sum(pred[d]) / len(pred[d])
        return surge
    return ds.cached_once('mayport_surge_history', _raw, max_age_days=7)


def fetch_mayport_surge_recent(days=10):
    """Preliminary (not-yet-QC'd) 6-min water_level + predictions for just the last few days -
    needed because NOAA's VERIFIED hourly_height product (used for the long calibration history
    in fetch_mayport_surge_history) lags real time by about three weeks pending review, which is
    far too stale for 'today's surge condition' in a live forecast. Cached via data_store
    (fetch-the-gap-only)."""
    def _raw(start):
        end = datetime.date.today()
        base = 'https://api.tidesandcurrents.noaa.gov/api/prod/datagetter'
        params_obs = (f'station={MAYPORT_SURGE_STATION}&product=water_level&datum=MLLW&time_zone=gmt'
                      f'&units=english&format=json&begin_date={start:%Y%m%d}&end_date={end:%Y%m%d}')
        params_pred = (f'station={MAYPORT_SURGE_STATION}&product=predictions&datum=MLLW&time_zone=gmt'
                       f'&units=english&format=json&begin_date={start:%Y%m%d}&end_date={end:%Y%m%d}&interval=h')
        obs = json.loads(fetch(f'{base}?{params_obs}', timeout=30)).get('data', [])
        pred = json.loads(fetch(f'{base}?{params_pred}', timeout=30)).get('predictions', [])
        obs_by_day, pred_by_day = {}, {}
        for row in obs:
            v = row.get('v')
            if v not in (None, ''):
                obs_by_day.setdefault(row['t'][:10], []).append(float(v))
        for row in pred:
            v = row.get('v')
            if v not in (None, ''):
                pred_by_day.setdefault(row['t'][:10], []).append(float(v))
        out = {}
        for d in set(obs_by_day) & set(pred_by_day):
            out[datetime.date.fromisoformat(d)] = (
                sum(obs_by_day[d]) / len(obs_by_day[d]) - sum(pred_by_day[d]) / len(pred_by_day[d]))
        return out
    return ds.cached_date_dict('mayport_surge_recent', _raw, datetime.date.today() - datetime.timedelta(days=days))


def _predict_surge_stage1(beta, surge_hist, d, k):
    """NOAA's verified hourly_height product lags real time by up to ~1-2 days, so 'today'
    (itself the latest USGS daily value, which can also be provisional/same-day) often has no
    exact-match surge entry yet - fall back to the most recent available day instead of failing
    outright. Historical dates almost never need this fallback (verified data has no such gap)."""
    src = None
    for back in range(6):
        src = surge_hist.get(d - datetime.timedelta(days=back))
        if src is not None:
            break
    if src is None:
        return None
    lagged = surge_hist.get(d + datetime.timedelta(days=k - SURGE_LAG_DAYS)) if k >= SURGE_LAG_DAYS else None
    feats = [src, lagged if lagged is not None else 0.0]
    return beta[0] + sum(b * x for b, x in zip(beta[1:], feats))


def _predict_wekiva_stage1_live(beta, wekiva_series, wekiva_rain_hist, wekiva_rain_forecast, today, k):
    """Stage-1 Wekiva(t+k) prediction for TODAY, using trailing actual rain + NOAA's QPF
    forecast for the future portion (falls back to 0 beyond the QPF's own horizon)."""
    v = wekiva_series.get(today)
    v1 = wekiva_series.get(today - datetime.timedelta(days=1))
    rw = _trailing_rain(wekiva_rain_hist, today)
    if v is None or v1 is None or rw is None:
        return None
    frw, any_data = 0.0, False
    for i in range(1, k + 1):
        fv = wekiva_rain_forecast.get(today + datetime.timedelta(days=i))
        if fv is not None:
            frw += fv
            any_data = True
    return beta[0] + beta[1] * v + beta[2] * (v - v1) + beta[3] * rw + beta[4] * frw


def _trailing_rain(rain, d, days=14):
    total, any_data = 0.0, False
    for k in range(days):
        v = rain.get(d - datetime.timedelta(days=k))
        if v is not None:
            total += v
            any_data = True
    return total if any_data else None


def rainfall_informed_forecast(max_horizon=14, bias=None):
    """
    Builds an independent, NWS-free k-day-ahead Jesup forecast: combines Harney(t+k) and
    Monroe(t+k) from current level/trend, trailing/future UPPER-BASIN rainfall, trailing/future
    LOCAL (Sanford) rainfall, a staged WEKIVA RIVER forecast (see WEKIVA_SITE comment above for
    the full story), and a staged chain-PROPAGATED SURGE forecast (see MAYPORT_SURGE_STATION
    comment above), using the baked WEK_BETA/SURGE_BETA_H/SURGE_BETA_M/HARNEY_BETA/MONROE_BETA
    coefficients above - then runs those through the same Jesup model as the NWS-based path.

    Keeping local and basin-wide rainfall as separate features (not one blended average) is
    what fixed this model's biggest known failure, Hurricane Milton (2024). Adding the staged
    Wekiva forecast on top stabilized the model further across every other historical storm
    (Ian: -0.16 -> -0.00 ft) without the overfitting a raw (non-staged) Wekiva feature caused.
    Adding the chain-propagated surge forecast on top of that helped again, including at
    Milton specifically (1.76 -> 1.65 ft), without hurting any other storm - see the comment
    above MAYPORT_SURGE_STATION. General 2022 RMSE at 9-day lead: basin+local only 0.430 ft ->
    +staged Wekiva 0.408 ft -> +propagated surge 0.396 ft; normal wet-season (Jun-Aug) RMSE is
    much better still, ~0.24 ft.

    `bias` is the SAME live current-conditions correction the NWS-based path applies
    (last_jesup - predict(last_harney, last_monroe)) - pass it through if the caller already
    computed it (main() does) to avoid a redundant SJRWMD fetch; otherwise it's computed here.
    Without this, this path visibly disagreed with the NWS-based path right at the handoff
    point where one trajectory picks up from the other, by roughly the full size of the
    translation model's current-conditions bias (~0.26 ft as of Nov 2026) - not a real forecast
    disagreement, just an inconsistency between the two paths' bias handling.

    Returns (traj, today): `today` is THIS path's own reference day - the latest USGS DAILY
    VALUE available for both Harney and Monroe, which is usually ~1 day behind the live
    instantaneous reading the NWS-based path uses (a daily mean isn't finalized until the day
    is over). k=1 in `traj` is a forecast for `today + 1 day`, NOT "1 day from whenever this
    function happens to be called" - callers that label points on a wall-clock time axis (e.g.
    build_fan_chart_data.py) need `today` to place them correctly, especially during a fast-
    moving event where that ~1-day lag is large enough to matter (see the AGENTS.md note on
    this - a wall-clock-labeled k=1 point can visibly "dip" below a live current reading even
    though the model itself is forecasting a continued rise from its own, slightly older,
    reference point).
    """
    print("Fetching today's Harney/Monroe/Wekiva conditions, trailing rain/surge, and NOAA's rain forecasts...")
    recent_start = str(datetime.date.today() - datetime.timedelta(days=20))
    harney_hist = fetch_usgs_dv_series('02234000', start_date=recent_start)
    monroe_hist = fetch_usgs_dv_series('02234500', start_date=recent_start)
    wekiva_hist = fetch_wekiva_discharge(start_date=recent_start)
    basin_hist = fetch_mlb_daily_rain(datetime.date.today() - datetime.timedelta(days=20))
    local_hist = fetch_local_daily_rain(datetime.date.today() - datetime.timedelta(days=20))
    wekiva_rain_hist = fetch_wekiva_rain_recent()
    surge_hist = fetch_mayport_surge_recent()
    basin_forecast = fetch_mlb_forecast_rain()
    local_forecast = fetch_local_forecast_rain()
    wekiva_rain_forecast = fetch_wekiva_rain_forecast()
    today = max(d for d in harney_hist if d in monroe_hist)

    if bias is None:
        last_jesup, _ = latest_jesup_level()
        bias = last_jesup - predict(harney_hist[today] - HARNEY_NAVD88_OFFSET,
                                     monroe_hist[today] - MONROE_NAVD88_OFFSET)
    print(f'  Live bias correction applied: {bias:+.3f} ft (same convention as the NWS-based path above)')

    for label, fc in (('upper-basin', basin_forecast), ('local/Sanford', local_forecast),
                       ('Wekiva basin', wekiva_rain_forecast)):
        days = sorted(fc)
        if days:
            print(f'  NOAA QPF ({label}) covers {days[0]} to {days[-1]} ({sum(fc.values()):.2f} in total)')

    def future_rain_forecast(fc, k):
        total, any_data = 0.0, False
        for i in range(1, k + 1):
            v = fc.get(today + datetime.timedelta(days=i))
            if v is not None:
                total += v
                any_data = True
        return total if any_data else 0.0  # beyond the QPF's own horizon, assume no more rain

    print(f'{"Lead (days)":>12}{"harney":>9}{"monroe":>9}{"jesup (pred)":>14}{"wekiva fcst":>12}{"surge adj":>11}')
    traj = []
    for k in range(1, max_horizon + 1):
        wek_k = _predict_wekiva_stage1_live(WEK_BETA[k], wekiva_hist, wekiva_rain_hist,
                                             wekiva_rain_forecast, today, k)
        if wek_k is None:
            continue
        sf_h = _predict_surge_stage1(SURGE_BETA_H[k], surge_hist, today, k)
        sf_m = _predict_surge_stage1(SURGE_BETA_M[k], surge_hist, today, k)
        if sf_h is None or sf_m is None:
            continue
        beta_h, beta_m = HARNEY_BETA[k], MONROE_BETA[k]
        v_h, v1_h = harney_hist[today], harney_hist[today - datetime.timedelta(days=1)]
        v_m, v1_m = monroe_hist[today], monroe_hist[today - datetime.timedelta(days=1)]
        rb = _trailing_rain(basin_hist, today)
        rl = _trailing_rain(local_hist, today)
        frb = future_rain_forecast(basin_forecast, k)
        frl = future_rain_forecast(local_forecast, k)
        if rb is None or rl is None:
            continue
        # h_k/m_k come out of HARNEY_BETA/MONROE_BETA, which were fit (bake_coefficients.py)
        # against native-datum harney_hist/monroe_hist - convert to NAVD88 before reporting or
        # feeding into predict() (now NAVD88-calibrated). The "v_h - v1_h"/"v_m - v1_m" trend
        # terms above are offset-invariant (a difference of two same-datum values), so only the
        # OUTPUT needs shifting, not HARNEY_BETA/MONROE_BETA themselves.
        h_k = (beta_h[0] + beta_h[1] * v_h + beta_h[2] * (v_h - v1_h) + beta_h[3] * rb + beta_h[4] * frb
               + beta_h[5] * rl + beta_h[6] * frl + beta_h[7] * wek_k + beta_h[8] * sf_h) - HARNEY_NAVD88_OFFSET
        m_k = (beta_m[0] + beta_m[1] * v_m + beta_m[2] * (v_m - v1_m) + beta_m[3] * rb + beta_m[4] * frb
               + beta_m[5] * rl + beta_m[6] * frl + beta_m[7] * wek_k + beta_m[8] * sf_m) - MONROE_NAVD88_OFFSET
        j_k = predict(h_k, m_k) + bias
        traj.append((k, h_k, m_k, j_k))
        print(f'{k:>12}{h_k:>9.2f}{m_k:>9.2f}{j_k:>14.2f}{wek_k:>12.0f}{sf_h:>+11.3f}')
    if traj:
        peak = max(traj, key=lambda row: row[3])
        print()
        print(f'Rainfall-informed (NWS-free) predicted crest: {peak[3]:.2f} ft, {peak[0]} days out')
        print('  This is a genuinely independent cross-check against the NWS-based forecast above -')
        print('  real but modest skill (see the docstring in this function), not a replacement for it.')
    return traj, today


def parse_pctl_arg(s):
    """Parses '12.5,13.9,14.55,15.1,16.3' as low5,low25,median,high75,high95 (ft)."""
    parts = [float(x) for x in s.split(',')]
    if len(parts) != 5:
        raise ValueError('expected 5 comma-separated values: low5,low25,median,high75,high95')
    return dict(zip(['low5', 'low25', 'median', 'high75', 'high95'], parts))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--harney-pctl', type=parse_pctl_arg, default=None,
                     help='Harney HEFS percentiles read off genf1_hefs.png, as "low5,low25,median,high75,high95" (ft), '
                          'all at the SAME future date you want a Jesup range for.')
    ap.add_argument('--monroe-pctl', type=parse_pctl_arg, default=None,
                     help='Monroe HEFS percentiles read off snff1_hefs.png, same format and same date as --harney-pctl.')
    ap.add_argument('--skip-charts', action='store_true', help='Skip downloading the HEFS ensemble chart images.')
    ap.add_argument('--storm-speed', type=float, default=None,
                     help="Current NHC-advisory forward speed (mph) of an approaching system. Widens the "
                          "storm-conditions uncertainty band using a coarse, honestly-caveated fit from 5 "
                          "historical storms (see STORM_SPEED_FIT_SLOPE comment above) - fast movers get a "
                          "wider band, since speed correlated with this model's error but storm size/track "
                          "distance did not. Only ever widens the band, never narrows it.")
    ap.add_argument('--rainfall-forecast', action='store_true',
                     help='Also compute an independent, NWS-free forecast using Harney/Monroe trend, '
                          'basin+local rainfall, and a staged Wekiva River forecast, as a cross-check.')
    args = ap.parse_args()

    print('Fetching current conditions (all elevations NAVD88 - see module docstring)...')
    last_harney = latest_instantaneous('02234000', navd88_offset=HARNEY_NAVD88_OFFSET)
    last_monroe = latest_instantaneous('02234500', navd88_offset=MONROE_NAVD88_OFFSET)
    last_jesup, last_jesup_time = latest_jesup_level()
    print(f'  Harney (USGS 02234000):  {last_harney:.2f} ft NAVD88')
    print(f'  Monroe (USGS 02234500):  {last_monroe:.2f} ft NAVD88')
    print(f'  Jesup  (SJRWMD):         {last_jesup:.2f} ft NAVD88  as of {last_jesup_time}')

    bias = last_jesup - predict(last_harney, last_monroe)
    print(f'  Model bias right now: {bias:+.3f} ft (model-vs-actual at current conditions)')

    print()
    print('Fetching NWS/NWPS forecasts (GENF1 = Harney, SNFF1 = Monroe)...')
    harney_fc, issued_h = nws_forecast('GENF1', navd88_offset=HARNEY_NAVD88_OFFSET)
    monroe_fc, issued_m = nws_forecast('SNFF1', navd88_offset=MONROE_NAVD88_OFFSET)
    print(f'  Harney forecast issued {issued_h}, Monroe forecast issued {issued_m}')

    times = sorted(set(harney_fc) & set(monroe_fc))
    if not times:
        print('No overlapping forecast times available from NWS right now.')
        sys.exit(1)

    print()
    print(f'{"time (UTC)":<22}{"harney":>8}{"monroe":>8}{"jesup (pred)":>14}')
    traj = []
    for t in times:
        h, m = harney_fc[t], monroe_fc[t]
        pred = predict(h, m) + bias
        traj.append((t, h, m, pred))
        print(f'{t:<22}{h:>8.2f}{m:>8.2f}{pred:>14.2f}')

    peak_t, peak_h, peak_m, peak_v = max(traj, key=lambda row: row[3])
    still_rising = traj[-1][3] > traj[-2][3]

    print()
    print(f'Predicted Jesup crest within the forecast window: {peak_v:.2f} ft at {peak_t}')
    if args.storm_speed is not None:
        band = widened_storm_rmse(args.storm_speed)
        print(f'  storm-conditions uncertainty band: roughly +/- {band:.2f} ft '
              f'(widened from the baseline +/- {STORM_RMSE:.2f} ft for a {args.storm_speed:.0f} mph forward '
              f'speed - coarse n=5 heuristic, see STORM_SPEED_FIT_SLOPE comment near the top of this file)')
    else:
        print(f'  (storm-conditions uncertainty band: roughly +/- {STORM_RMSE:.2f} ft; pass --storm-speed MPH '
              f'from the current NHC advisory to widen this for a fast-moving system)')
    if still_rising:
        print('  WARNING: still rising at the end of the NWS forecast window -')
        print('  the true crest is later and HIGHER than this window captures. Rerun in a day or two.')
    else:
        print('  The trajectory has turned over within the forecast window - this is a reasonable crest estimate,')
        print('  assuming no further significant rainfall (check a precipitation forecast separately).')

    if args.harney_pctl and args.monroe_pctl:
        print()
        print('Propagating the HEFS ensemble percentiles you supplied through the same model')
        print('(values read off the chart are that gauge\'s native datum - converting to NAVD88):')
        for k in ['low5', 'low25', 'median', 'high75', 'high95']:
            h = args.harney_pctl[k] - HARNEY_NAVD88_OFFSET
            m = args.monroe_pctl[k] - MONROE_NAVD88_OFFSET
            print(f'  {k:>7}: harney={h:>6.2f}  monroe={m:>6.2f}  -> jesup={predict(h, m) + bias:>6.2f} ft')
        print('  (this is the genuine forecast-uncertainty range NWS/SERFC publishes; the single-line')
        print('   estimate above comes from the deterministic "official forecast" only, which can miss')
        print('   this by a foot or more when the ensemble and the official forecast disagree - compare them.)')
    elif not args.skip_charts:
        print()
        print('Downloading the HEFS 10-day ensemble charts (the official forecast above has no uncertainty range;')
        print('these do)...')
        paths = download_hefs_charts()
        for fn, url in paths.items():
            print(f'  saved {fn}  (source: {url})')
        print('  Open these, read off Harney/Monroe stage values at whatever date you care about for the')
        print('  5th/25th/50th/75th/95th percentile bands, and rerun with --harney-pctl/--monroe-pctl to get')
        print('  a real forecast range instead of just the single-line estimate above.')

    if args.rainfall_forecast:
        print()
        print('=' * 60)
        rainfall_informed_forecast(bias=bias)


if __name__ == '__main__':
    main()
