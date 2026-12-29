"""Polls NWS's Harney/Monroe forecast issuance timestamps; if either has advanced past whatever
was last emailed, regenerates the social share card + dashboard data from a fresh live snapshot
and emails a full report. Meant to run frequently (e.g. every 30 min) via Windows Task Scheduler -
cheap no-op (two small JSON fetches) when nothing new has posted, so frequent polling is safe.

The email body is a static, server-rendered reconstruction of the "How High, How Likely" dashboard
(fan_chart_artifact.html) - NOT the live dashboard's own HTML, because that page's charts/stats
are built client-side by JavaScript, which essentially no email client executes; sending the raw
page would show an empty shell. This instead computes the same stats/summaries directly from
fan_chart_data.json in Python and renders them as plain HTML (no script needed), with the social
share card image inlined at the very top. The interactive line charts (compare/NWS/P2) are instead
sent as static PNGs (build_email_charts.py) rather than linked to a live page.

There IS now a standing live dashboard: every successful email send also publishes the regenerated
dashboard/ checkout to GitHub Pages (see publish_dashboard()) - https://antgiant.github.io/
lake-jesup-dashboard/. An earlier version of this email linked to a live page too, but it was a
Claude Artifact that goes stale/disappears, so that link was removed at the time; GitHub Pages is
a genuinely stable URL instead.

Reuses the SAME Gmail SMTP credentials already configured for the existing "Comics" scheduled
task - read directly from their original location at runtime every run, never copied into this
repo (that file lives outside this project and is not under version control here).
"""
import datetime, email.utils, json, logging, os, re, smtplib, subprocess, sys, urllib.error, urllib.parse, urllib.request, uuid
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import build_social_graphic_data as bsgd

# Personal/deployment-specific config - never shipped with the repo. Copy
# personal_email_config.example.py to ../personal_email_config.py (one directory up from this
# repo's own folder, never inside it) and fill in your own recipients/credentials/paths.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import personal_email_config as _pec
except ImportError:
    raise ImportError(
        "personal_email_config.py not found one directory up from this repo. Copy "
        "personal_email_config.example.py to ../personal_email_config.py and fill in your own "
        "recipients/credentials/paths before running this script.")
NOTIFY_URL = _pec.NOTIFY_URL
NOTIFY_TOKEN = _pec.NOTIFY_TOKEN
PROJECT_DIR = _pec.PROJECT_DIR
EMAIL_CONFIG_PATH = _pec.EMAIL_CONFIG_PATH
DASHBOARD_URL = 'https://jesup.wooleys.us/'  # the live GitHub Pages site (publish_dashboard()
                                              # below) - the email's own "Read online" link target

# Official-source links - per explicit user request, every chart built from (or overlaid onto) a
# government gauge/forecast now links to that same source's own public page, so a skeptical reader
# can cross-check directly rather than take this project's own rendering on faith. Picked by
# matching each chart to the SPECIFIC official source it's actually built from, not just "NOAA" in
# general:
#   - Harney/Monroe's plain height/rate charts (build_trend_charts.py) plot data_store.py's own raw
#     USGS IV-service series (see data_store.py's waterservices.usgs.gov calls) - USGS's own
#     monitoring-location page is the precise match, not NWS (whose gauge page also shows a
#     forecast this specific chart doesn't). The #dataTypeId=continuous-00065-0&period=P7D fragment
#     is USGS's own documented deep-link format (confirmed against a real USGS monitoring-location
#     URL) for gage height (parameter 00065) over the trailing 7 days - the SAME window these height
#     charts plot, per explicit user request ("ideally showing the same range").
#   - Jesup has no USGS gauge of its own (see data_store.py's SJRWMD-sourced series). NOAA's own
#     LKJF1 NWPS gauge page was tried first here, but the user found it no longer works live - the
#     real, working public page is SJRWMD's own MyDistrictData viewer for this exact station (id
#     43103, confirmed live by the user directly: mdp.sjrwmd.com/general?...&stationId=43103#Water_
#     Level) - SJRWMD, not NOAA, since that's literally where data_store.py's own Jesup series
#     comes from (_JESUP_BASE's mdp.sjrwmd.com host) anyway. Its from/to query params are ABSOLUTE
#     timestamps, not a relative "trailing N days" range like USGS's period=P7D (confirmed no
#     documented relative-range alternative exists - this portal, "MyDistrictData," isn't the
#     commercial Aquarius WebPortal product SJRWMD also runs separately at secure.sjrwmd.com/
#     aqportal, and has no public docs of its own). FIXED a real bug from the first version of this
#     link (hardcoded literal from/to dates, copied verbatim from the user's own one-time example -
#     would have been "the last 7 days" only on the day it was written, then drifted further stale
#     every day after) by computing fresh from/to values at RENDER time instead - see
#     _jesup_sjrwmd_url() below, called fresh every time this module builds a report, the same way
#     every other number on this page already gets refreshed each cycle.
#   - Harney/Monroe's NWS-based forecast chart links to each gauge's own NWPS page (water.noaa.gov/
#     gauges/<LID>) - "the page where you can see the forecasts," per explicit user request.
#   - harney_correction.png/monroe_correction.png overlay real data directly onto an ARCHIVED COPY
#     of NOAA's own short-range HEFS probabilistic chart (see build_correction_charts.py's
#     render_png_overlay) - that exact archived snapshot isn't hosted anywhere publicly (only this
#     project's own local archive), so these link to the LATEST live version of that same chart
#     instead, per explicit user instruction ("the latest if that version isn't linkable").
OFFICIAL_SOURCES = {
    'harney_usgs': 'https://waterdata.usgs.gov/monitoring-location/USGS-02234000/#dataTypeId=continuous-00065-0&amp;period=P7D',
    'monroe_usgs': 'https://waterdata.usgs.gov/monitoring-location/USGS-02234500/#dataTypeId=continuous-00065-0&amp;period=P7D',
    'harney_nws': 'https://water.noaa.gov/gauges/GENF1',
    'monroe_nws': 'https://water.noaa.gov/gauges/SNFF1',
    'harney_hefs': 'https://water.noaa.gov/resources/probabilistic/short_term/GENF1.shortrange.hefs.png',
    'monroe_hefs': 'https://water.noaa.gov/resources/probabilistic/short_term/SNFF1.shortrange.hefs.png',
    'navd88': 'https://en.wikipedia.org/wiki/North_American_Vertical_Datum_of_1988',
}
NAVD88_LINK = f'<a href="{OFFICIAL_SOURCES["navd88"]}" style="color:#2a78d6;">NAVD88</a>'

def _jesup_sjrwmd_url():
    """SJRWMD's MyDistrictData viewer for Jesup (station 43103) takes ABSOLUTE from/to timestamps,
    not a relative "trailing N days" range - computed fresh here (now-7d .. now) every time a report
    renders, rather than baked in as a static string, so the link's own window stays current every
    cycle instead of reflecting whatever moment this code happened to be written. Format confirmed
    directly against a real working link the user supplied: YYYYMMDDTHHMMSS, no separators."""
    now = to_eastern(datetime.datetime.now(datetime.timezone.utc))
    start = now - datetime.timedelta(days=7)
    fmt = lambda dt: dt.strftime('%Y%m%dT%H%M%S')
    return (f'https://mdp.sjrwmd.com/general?from={fmt(start)}&amp;to={fmt(now)}'
            f'&amp;stationId=43103#Water_Level')

def _source_link(label, url):
    """A small, visibly-a-link caption under a chart - deliberately not just an invisible <a> wrap
    around the <img> (easy for an email reader to miss entirely that the image is clickable)."""
    return (f'<p style="font-size:11px;color:#8793a6;margin:2px 0 8px;">Official source: '
            f'<a href="{url}" style="color:#2a78d6;">{label}</a></p>')
# Where this script (and the rest of the pipeline's own code) actually lives - every pipeline step
# below is invoked by its full path here, not a bare name relying on cwd, since each step's own
# file I/O is independently anchored to its own location (see each script's own DASHBOARD_DIR) and
# no longer depends on which directory it happened to be launched from.
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# Personal vs. public: the only difference is whether social_graphic_personal.png (the user's own
# property thresholds) is included - everything else in the email is identical either way.
PERSONAL_RECIPIENTS = _pec.PERSONAL_RECIPIENTS
PUBLIC_RECIPIENTS = _pec.PUBLIC_RECIPIENTS

STATE_PATH = f'{PROJECT_DIR}\\social_card_email_state.json'
LOG_PATH = f'{PROJECT_DIR}\\social_card_email.log'

# Two IDENTICAL scheduled tasks (same action/principal/settings), exactly one enabled at a time:
#   LakeJesupSocialCard2        - every 30 min  - used while NWS is actively issuing
#   LakeJesupSocialCard2_Daily  - daily 11:30 ET - used once NWS has gone quiet ("dormant")
# This script flips between them (set_polling_mode). It goes dormant when the NWS forecast has fully
# expired OR the last issuance is older than NWS_QUIET_DAYS; a new issuance (noticed by the daily
# check) flips it straight back to 30-min polling.
#
# While dormant, a run with no new issuance does a website-only refresh (charts + publish, NO email
# or push), on a conditions-based schedule:
#   elevated (a flood-signature rise within the last 30 days)  -> every 24 h
#   normal / little change                                      -> every 7 days
# 11:30 ET is chosen because NWS's recent issuances land ~00:30-01:10 UTC (7:30-8:10 pm ET) and
# ~13:00-16:00 UTC (8-11 am ET), so it falls just after the morning issuance window and picks up
# that cycle's NWS data too.
TASK_NAME = 'LakeJesupSocialCard2'  # the live task (the original \Personal\LakeJesupSocialCard was retired 2026-12-19)
DAILY_TASK_NAME = 'LakeJesupSocialCard2_Daily'
TASK_PATH = '\\'
NWS_QUIET_DAYS = 4   # NWS issues ~every 3 days in calm weather (observed Dec 2026), so a longer gap means "quiet"

# Damage-reach override: the 30-minute task stays on (never goes/stays dormant) whenever the lake
# could theoretically reach damage height within 24 h. Trigger level = lowest damage height
# (personal_thresholds.WATER_METER_FT - the lowest threshold that counts as damage; the shed contact is lower but isn't treated as damage) - MAX_24H_RISE_FT - buffer.
# MAX_24H_RISE_FT is the largest day-over-day Jesup rise in the 1996-2026 daily record: +2.37 ft,
# 2022-09-28 -> 09-29 (Hurricane Ian). Daily means can understate a true rolling-24h peak, which
# is part of what the buffer is for.
MAX_24H_RISE_FT = 2.37
DAMAGE_BUFFER_FT = 0.5   # the extra 6 inches

# "NWS stopped issuing" exception email (one per stoppage, to PERSONAL_RECIPIENTS only; no "resumed"
# email by design). NWS issues roughly every 6-12 h at peak and ~every 3 days in calm weather, so
# what counts as "stopped" depends on conditions: during an event / when damage is reachable, no new
# issuance for NWS_STOPPED_HOURS_ACTIVE; otherwise only after NWS_STOPPED_HOURS_CALM (4 days - the
# same gap that already sends the task dormant), so routine calm-weather gaps never email.
NWS_STOPPED_HOURS_ACTIVE = 18
NWS_STOPPED_HOURS_CALM = NWS_QUIET_DAYS * 24

ELEVATED_REFRESH_HOURS = 24
NORMAL_REFRESH_HOURS = 24 * 7
REFRESH_SLACK_HOURS = 6   # fire when age >= interval - slack so a fixed daily run time doesn't drift later each cycle

logging.basicConfig(filename=LOG_PATH, level=logging.INFO,
                     format='%(asctime)s %(message)s')

# ---------------------------------------------------------------------------
# Local-time formatting (same DST-aware convention used throughout this project)
# ---------------------------------------------------------------------------
def to_eastern(dt_utc):
    year = dt_utc.year
    def nth_sunday(month, n):
        d = datetime.date(year, month, 1)
        first_sunday = d + datetime.timedelta(days=(6 - d.weekday()) % 7)
        return first_sunday + datetime.timedelta(weeks=n - 1)
    dst_start = nth_sunday(3, 2)
    dst_end = nth_sunday(11, 1)
    is_dst = dst_start <= dt_utc.date() < dst_end
    offset = datetime.timedelta(hours=-4 if is_dst else -5)
    return dt_utc + offset

def parse_dt(s):
    return datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))

def _compact_time(dt):
    h = dt.hour
    ampm = 'pm' if h >= 12 else 'am'
    h = h % 12
    if h == 0: h = 12
    return f'{h} {ampm}' if dt.minute == 0 else f'{h}:{dt.minute:02d} {ampm}'

def fmt_date_short(iso_utc):
    """'Nov 23, 10:17 am' - mirrors the dashboard JS's fmtDate(), in Eastern instead of UTC."""
    dt = to_eastern(parse_dt(iso_utc))
    return f"{dt.strftime('%b')} {dt.day}, {_compact_time(dt)}"

def fmt_date_weekday(iso_utc):
    """'Wed (11/26 @ 1 am)' - mirrors the dashboard JS's fmtDateWeekday(), in Eastern not UTC."""
    dt = to_eastern(parse_dt(iso_utc))
    return f"{dt.strftime('%a')} ({dt.month}/{dt.day} @ {_compact_time(dt)})"

def ft_in(value_ft, inches_decimals=0):
    """'8 FT 3 IN' (inches_decimals=0, the default - used bare by the push notification, the only
    remaining whole-inch caller) or '8 FT 3.14 IN' (inches_decimals=2 - used everywhere in the
    email body, including the top summary table, per explicit request). Rounds at the inches
    level using the requested precision BEFORE splitting into feet/inches (not rounding feet and
    inches independently), so a value that rounds up to a full foot of inches carries correctly
    either way (e.g. 0.999999 ft -> '1 FT 0 IN', not '0 FT 12 IN')."""
    total_in = round(value_ft * 12, inches_decimals)
    f = int(total_in // 12)
    i = round(total_in - f * 12, inches_decimals)
    if i >= 12:  # guards float-rounding edge cases the pre-rounded total_in above doesn't catch
        f += 1
        i = round(i - 12, inches_decimals)
    i_str = str(int(round(i))) if inches_decimals == 0 else f'{i:.{inches_decimals}f}'
    return f'{f} FT {i_str} IN'

def ft_in_decimal(value_ft):
    """'8 FT 3.14 IN (8.26 ft)' - the email body's display convention for a single height:
    feet+inches (2 decimal places on the inches, per explicit request) first, decimal feet in
    parentheses after."""
    return f'{ft_in(value_ft, 2)} ({value_ft:.2f} ft)'

def ft_in_range(lo_ft, hi_ft):
    """Same convention as ft_in_decimal() but for a lo-hi band (the forecast table's 5-95% column):
    '7 FT 10.20 IN–8 FT 1.44 IN (7.85–8.12 ft)'."""
    return f'{ft_in(lo_ft, 2)}–{ft_in(hi_ft, 2)} ({lo_ft:.2f}–{hi_ft:.2f} ft)'

# ---------------------------------------------------------------------------
# Report body - computed the same way the dashboard's own JS does, in Python, so it renders
# without needing JavaScript (which essentially no email client runs)
# ---------------------------------------------------------------------------
def peak_of(points):
    return max(points, key=lambda p: p['median'])

# Same threshold build_social_graphic_image.py's hero-stat fix established (~1/4 in - "not a real
# rise", not floating-point noise) - duplicated here rather than imported, since that module does
# real image-drawing work at import time and this script doesn't otherwise depend on it. A peak
# counts as practically "past" either because its own point is literally tagged 'observed', or
# because the rise above the current baseline is below this threshold (a technically-still-ahead
# wobble about to be swamped by a much larger ongoing decline isn't a real "projected peak" to
# headline). ONLY THE WORDING should change on that basis, never the displayed value/date - a REAL
# regression was caught live trying it the other way: swapping the displayed number down to the
# current baseline understated the true historical peak whenever an EARLIER observed point (the
# lake already cresting a bit before "now") sat higher than both current and the trivial future
# wobble, directly contradicting peak_of()'s whole purpose (never report less than what's already
# been measured). Always return the real peak unchanged; only `is_past` should drive label choice.
RISE_EPSILON_FT = 0.02

def effective_peak(peak, baseline):
    is_past = peak['source'] == 'observed' or (peak['median'] - baseline['median']) <= RISE_EPSILON_FT
    return peak, is_past

def _flood_outlook_html(data):
    """Plain-English 'when does flood stage start/end' box (flood_stage_outlook.py). Empty if unavailable."""
    import html as _h
    fo = data.get('flood_outlook')
    if not fo:
        return ''
    e = lambda s: _h.escape(str(s))
    acc = (f'<p style="font-size:12.5px;color:#4c5a70;margin:4px 0 0;"><b>How accurate:</b> {e(fo["accuracy"])}</p>' if fo.get('accuracy') else '')
    return (
        '<div style="border:1px solid #d8e0ea;border-left:5px solid #2a78d6;border-radius:8px;padding:10px 14px;margin:0 0 20px;">'
        '<p style="font-family:ui-monospace,monospace;font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:#8793a6;margin:0 0 4px;">Flood stage outlook</p>'
        f'<p style="font-size:16px;font-weight:600;margin:0 0 4px;">{e(fo["headline"])}</p>'
        f'<p style="font-size:13.5px;color:#4c5a70;line-height:1.5;margin:0;">{e(fo["detail"])}</p>'
        f'{acc}'
        f'<p style="font-size:11px;color:#8793a6;margin:6px 0 0;">NWS publishes no flood stage for Lake Jesup (its gauge is out of service), so {fo["stage_ft"]:.1f} ft is used: '
        'the midpoint of Jesup\'s levels when Lake Harney and Lake Monroe reach their official NWS flood stages. '
        'Entry timing has not been validated against past events.</p>'
        '</div>')

def build_report_html(data, include_personal=True, nonce=''):
    # "_personal" chart variants (storm peaks + property thresholds) for the personal email;
    # plain public variants (storm peaks only) otherwise - see chart_markers.py / build_email_
    # charts.py. The social card itself works the other way around: the personal CARD goes near
    # the top of the personal email (replacing the public one there), and the public card instead
    # moves to the very end (so a personal-email reader can still forward just that one, safely) -
    # the public email is unaffected either way, public card stays at the top, nothing at the end.
    # Both top-of-email cards now always show the Wooley model's forecast (build_social_graphic_data.py
    # defaults to it per explicit user decision); the NWS-forced versions of both card variants are
    # added at the very end of EVERY email (public and personal alike) for reference - see
    # end_card_html below.
    #
    # `nonce`: appended to every cid: reference (and the matching Content-ID in send_email's
    # attachments) so two emails built moments apart - e.g. the personal and public variants of the
    # same cycle, or two validation sends - never reuse the exact same Content-ID string. Content-
    # IDs are only required to be unique WITHIN one message by spec, but some mail clients cache/
    # dedupe inline images across a thread by raw Content-ID value, which can make a later message
    # reusing an earlier one's cid fail to render - found when a same-recipient public+personal
    # validation pair, sent seconds apart, showed broken images in the second (personal) send.
    suffix = '_personal' if include_personal else ''
    def cid(name):
        return f'cid:{name}{nonce}'
    top_card_html = (
        f'<img src="{cid("social_card_personal")}" alt="Lake Jesup forecast share card with property thresholds" '
        'style="width:100%;max-width:460px;display:block;margin:0 auto 24px;border:1px solid #d8e0ea;">'
        if include_personal else
        f'<img src="{cid("social_card")}" alt="Lake Jesup forecast share card" '
        'style="width:100%;max-width:460px;display:block;margin:0 auto 24px;border:1px solid #d8e0ea;">'
    )
    end_card_html = ''
    if include_personal:
        end_card_html = f"""
  <hr style="border:none;border-top:1px solid #d8e0ea;margin:28px 0 16px;">
  <p style="font-size:11px;color:#8793a6;text-align:center;margin:0 0 6px;">Public share card (no property data) - safe to forward:</p>
  <img src="{cid("social_card")}" alt="Lake Jesup forecast share card (public)" style="width:100%;max-width:460px;display:block;margin:0 auto;border:1px solid #d8e0ea;">
"""

    # NWS-forced versions of the card(s) - per explicit user decision, the cards above now always
    # show the Wooley model's own forecast (this project's own model - see AGENTS.md for why it wins
    # historically), so NWS's own guidance is kept visible here at the very end instead of being
    # dropped entirely. Rendered by build_social_graphic_image.py's own 'nws'-forced run (see
    # build_everything.py) into separate files/cids, never mixed with the Wooley model ones above.
    end_card_html += f"""
  <hr style="border:none;border-top:1px solid #d8e0ea;margin:28px 0 16px;">
  <p style="font-size:11px;color:#8793a6;text-align:center;margin:0 0 6px;">For comparison - the same card using NWS's own guidance instead of the Wooley model:</p>
  <img src="{cid("social_card_nws")}" alt="Lake Jesup forecast share card (NWS model)" style="width:100%;max-width:460px;display:block;margin:0 auto;border:1px solid #d8e0ea;">
"""
    if include_personal:
        end_card_html += f"""
  <p style="font-size:11px;color:#8793a6;text-align:center;margin:16px 0 6px;">Same NWS-based card, with property thresholds:</p>
  <img src="{cid("social_card_personal_nws")}" alt="Lake Jesup forecast share card (NWS model, with property thresholds)" style="width:100%;max-width:460px;display:block;margin:0 auto;border:1px solid #d8e0ea;">
"""

    # Unified data source (previously email-only used fan_chart_data.json's thin single-anchor-
    # point view, while the social card separately fetched a richer real trailing history via
    # data_store.jesup_with_fallback() - a real, caught-live inconsistency where the card could
    # find an earlier/higher true historical peak the email had no way to see). Now both go
    # through the exact same augmented_points() - see its own docstring in build_social_graphic_
    # data.py. The richer list has MULTIPLE 'observed' points (real trailing history, oldest
    # first) - "now" is the LATEST one by days_ahead, not just the first match, same convention
    # build_social_graphic_image.py's own `obs_pts[-1]` already uses.
    nws_forecast_pts = bsgd.forecast_points_for(data, 'nws')
    all_points = bsgd.augmented_points(data, nws_forecast_pts)
    observed = max((p for p in all_points if p['source'] == 'observed'), key=lambda p: p['days_ahead'])
    nws_series = [p for p in all_points if p['source'] in ('observed', 'nws')]
    p2_series = data['points_p2_full']
    # bsgd.true_recent_peak(), NOT peak_of(nws_series) - nws_series's own 'observed' points only
    # cover augmented_points()'s short ~1.5-day trailing window (enough for the chart's recent-
    # trend line, not enough to reliably find "the peak so far" - this basin's floods resolve over
    # days). true_recent_peak() searches a real 14-day window instead; see its own docstring in
    # build_social_graphic_data.py for the live incident (a lesser 9.165ft local max reported as
    # "the peak" while the true 9.231ft high sat 3+ days outside the short window). p2_series has
    # no equivalent issue - it carries only ONE anchor point (p2_series[0]), not a multi-point
    # trailing history, so peak_of() over its own forecast points is already correct.
    nws_peak, nws_peak_past = effective_peak(bsgd.true_recent_peak(data, nws_forecast_pts), observed)
    p2_peak, p2_peak_past = effective_peak(peak_of(p2_series), p2_series[0])

    # Lakes listed in river flow order (upstream to downstream): Harney, then Jesup (whose outlet
    # joins the St. Johns between Harney and Monroe, near Sanford), then Monroe - not the order
    # they were fetched/computed in. The single "highest projected crest" cell is split into one
    # row per model (NWS, Wooley model) instead of collapsing to whichever is higher, since which
    # one is higher is itself useful information, not just noise to be hidden.
    stats = [
        ('Harney now', ft_in(data['last_harney'], 2), f'USGS 02234000 · {NAVD88_LINK}'),
        ('Jesup now', ft_in(observed['median'], 2),
         _fmt_last_jesup_time(data['last_jesup_time']) +
         (' · estimated (gauge offline, Harney+Monroe formula)' if data.get('jesup_is_estimated') else '')),
        ('Monroe now', ft_in(data['last_monroe'], 2), f'USGS 02234500 · {NAVD88_LINK}'),
        # No "observed"/"crested"/"projected" verb in the subtext itself - the label alone
        # ("so far (receding)" vs "projected crest") carries that claim. Needed because nws_peak_
        # past/p2_peak_past can be true via the negligible-rise branch, where the peak's own point
        # can still be a few hours in the FUTURE (a trivial about-to-happen wobble, not something
        # already measured) - "Observed/Crested around <a time that hasn't happened yet>" is
        # self-contradictory; a bare date is accurate regardless of which branch made it "past".
        ('NWS peak so far (receding)' if nws_peak_past else 'NWS projected crest',
         ft_in(nws_peak['median'], 2), fmt_date_weekday(nws_peak['date'])),
        ('Wooley model peak so far (receding)' if p2_peak_past else 'Wooley model projected crest',
         ft_in(p2_peak['median'], 2), fmt_date_weekday(p2_peak['date'])),
    ]
    stats_html = ''.join(
        f'<td style="padding:10px 16px;border:1px solid #d8e0ea;vertical-align:top;">'
        f'<div style="font-size:11px;letter-spacing:.04em;text-transform:uppercase;color:#8793a6;">{label}</div>'
        f'<div style="font-family:Georgia,serif;font-size:20px;font-weight:600;color:#131d2e;">{value}</div>'
        f'<div style="font-size:12px;color:#4c5a70;">{sub}</div></td>'
        for label, value, sub in stats
    )

    # Same no-tense-claiming-verb reasoning as the stats table above - "peak of X around <date>"
    # names the peak without asserting it's already been measured, which may not be true yet in
    # the negligible-rise branch.
    if nws_peak_past:
        nws_summary = (f"NOAA/NWS's own hydrologic model shows Lake Jesup is now receding from a peak of "
                       f"{ft_in_decimal(nws_peak['median'])} around {fmt_date_weekday(nws_peak['date'])}, "
                       f"within the window it currently covers.")
    else:
        nws_summary = (f"NOAA/NWS's own hydrologic model projects a peak of {ft_in_decimal(nws_peak['median'])} around "
                       f"{fmt_date_weekday(nws_peak['date'])}, within the window it currently covers.")
    p2_peak_clause = (f"is now receding from a peak of {ft_in_decimal(p2_peak['median'])} around "
                      f"{fmt_date_weekday(p2_peak['date'])}"
                      if p2_peak_past else
                      f"projects a peak of {ft_in_decimal(p2_peak['median'])} around {fmt_date_weekday(p2_peak['date'])}")
    p2_summary = f"The Wooley model, this project's independent model (no NWS input), {p2_peak_clause}."

    rows = []
    for p in all_points:
        dt = to_eastern(parse_dt(p['date']))
        when = f"{dt.strftime('%a')} {dt.month}/{dt.day} {_compact_time(dt)}"
        band = ft_in_range(p['p05'], p['p95']) if 'p05' in p else '\u2014'
        rows.append(
            f'<tr><td style="padding:4px 10px;border-bottom:1px solid #e3e8ef;">{when}</td>'
            f'<td style="padding:4px 10px;border-bottom:1px solid #e3e8ef;">{p["source"]}</td>'
            f'<td style="padding:4px 10px;border-bottom:1px solid #e3e8ef;text-align:right;">{ft_in_decimal(p["median"])}</td>'
            f'<td style="padding:4px 10px;border-bottom:1px solid #e3e8ef;text-align:right;">{band}</td></tr>'
        )
    table_html = (
        '<table style="border-collapse:collapse;font-size:12.5px;width:100%;">'
        '<tr>'
        '<th style="text-align:left;padding:4px 10px;color:#8793a6;font-size:11px;text-transform:uppercase;">When (Eastern)</th>'
        '<th style="text-align:left;padding:4px 10px;color:#8793a6;font-size:11px;text-transform:uppercase;">Source</th>'
        '<th style="text-align:right;padding:4px 10px;color:#8793a6;font-size:11px;text-transform:uppercase;">Median</th>'
        '<th style="text-align:right;padding:4px 10px;color:#8793a6;font-size:11px;text-transform:uppercase;">5\u201395% band</th>'
        '</tr>' + ''.join(rows) + '</table>'
    )

    hefs_note = ''
    if data.get('nws_hefs_fallback_note'):
        hefs_note = (f'<p style="font-size:12px;color:#8793a6;">Note: some NWS forecast points fell back to a '
                     f'model-based uncertainty estimate ({data["nws_hefs_fallback_note"]}).</p>')

    # Previous-forecast-vs-actual-vs-new-forecast charts (build_correction_charts.py) - only on
    # the SECOND email onward (the first one has no "previous forecast" yet to compare against),
    # and only embedded here if that step actually produced both files this run.
    correction_section = ''
    if os.path.exists(f'{PROJECT_DIR}\\harney_correction.png') and os.path.exists(f'{PROJECT_DIR}\\monroe_correction.png'):
        correction_section += f"""
  <h2 style="font-size:16px;margin:24px 0 4px;">How NWS corrected itself this cycle</h2>
  <p style="font-size:13.5px;color:#4c5a70;line-height:1.5;margin:0 0 8px;">Lake Harney and Lake Monroe are NWS's own raw gauge forecasts, straight from NOAA - before any translation or bias correction this project applies. Comparing the previous cycle's forecast against what actually happened, and against the brand-new forecast, shows where NWS was right or wrong last cycle and how much (or little) it adjusted in response.</p>
  <img src="{cid('chart_harney_correction')}" alt="Harney: previous forecast vs actual vs new forecast" style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:4px;">
  {_source_link("NOAA's live short-range HEFS chart for Harney", OFFICIAL_SOURCES['harney_hefs'])}
  <img src="{cid('chart_monroe_correction')}" alt="Monroe: previous forecast vs actual vs new forecast" style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:4px;">
  {_source_link("NOAA's live short-range HEFS chart for Monroe", OFFICIAL_SOURCES['monroe_hefs'])}
"""
    # The Wooley model's own previous-vs-actual-vs-new chart (build_correction_charts.py) - unlike the
    # Harney/Monroe charts above, there's no property data in a Jesup-level forecast-vs-actual
    # comparison, so this always goes in BOTH email variants, not gated by include_personal.
    if os.path.exists(f'{PROJECT_DIR}\\personal2_correction.png'):
        correction_section += f"""
  <h2 style="font-size:16px;margin:24px 0 4px;">How the Wooley model fared against reality this cycle</h2>
  <p style="font-size:13.5px;color:#4c5a70;line-height:1.5;margin:0 0 8px;">The Wooley model's own Jesup-level forecast from last cycle, real Jesup levels since then, and the brand-new forecast - the same before/after comparison as the Harney/Monroe charts above, but for this project's own independent model rather than NWS's raw gauge forecasts.</p>
  <img src="{cid('chart_personal2_correction')}" alt="Wooley model: previous forecast vs actual vs new forecast" style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:8px;">
"""

    # Rate-of-change charts + past-7-days plain height charts (build_trend_charts.py) - none of
    # these carry property-specific data, so (like the Wooley model correction chart) they appear
    # in BOTH email variants, not gated by include_personal. Each image is individually gated on
    # existing, same pattern as the correction charts above. Rate-of-change comes FIRST (per
    # explicit user request) - it's the more immediately actionable "what's it doing right now"
    # read, with the plain height charts below as supporting context.
    trend_section = ''
    rate_imgs = [(lk, f'{lk}_rate.png') for lk in ('harney', 'jesup', 'monroe')] + [('combined', 'rate_combined.png')]
    if any(os.path.exists(f'{PROJECT_DIR}\\{fn}') for _, fn in rate_imgs):
        trend_section += ('\n  <h2 style="font-size:16px;margin:24px 0 4px;">Rate of change (smoothed)</h2>\n'
                           '  <p style="font-size:13.5px;color:#4c5a70;line-height:1.5;margin:0 0 8px;">Each line averages at least 3 consecutive raw readings to cut through normal sensor noise, without resampling into a coarser time window - every point stays at the source\'s own native resolution. Lake Jesup\'s own chart also marks the initial rate of rise reached at the start of each named historical storm already tracked on this project\'s dashboard.</p>\n')
        # Per-lake official-source link (USGS for Harney/Monroe, SJRWMD's own MyDistrictData page
        # for Jesup - see OFFICIAL_SOURCES' own comment for why each was picked) - 'combined' has no
        # single matching source (it's all three lakes at once), so it's left unlinked.
        rate_source = {'harney': ('USGS gauge 02234000', OFFICIAL_SOURCES['harney_usgs']),
                       'monroe': ('USGS gauge 02234500', OFFICIAL_SOURCES['monroe_usgs']),
                       'jesup': ("SJRWMD's gauge data for Lake Jesup", _jesup_sjrwmd_url())}
        for lk, fn in rate_imgs:
            if os.path.exists(f'{PROJECT_DIR}\\{fn}'):
                alt = 'All three lakes' if lk == 'combined' else lk.capitalize()
                trend_section += (f'  <img src="{cid(f"chart_{lk}_rate")}" alt="{alt} rate of change" '
                                   f'style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:4px;">\n')
                if lk in rate_source:
                    trend_section += f'  {_source_link(*rate_source[lk])}\n'
                else:
                    trend_section += '  <div style="margin-bottom:8px;"></div>\n'

    height_imgs = [(lk, f'{lk}_height_7d.png') for lk in ('harney', 'jesup', 'monroe')]  # river-flow order
    height_source = {'harney': ('USGS gauge 02234000', OFFICIAL_SOURCES['harney_usgs']),
                      'monroe': ('USGS gauge 02234500', OFFICIAL_SOURCES['monroe_usgs']),
                      'jesup': ("SJRWMD's gauge data for Lake Jesup", _jesup_sjrwmd_url())}
    if any(os.path.exists(f'{PROJECT_DIR}\\{fn}') for _, fn in height_imgs):
        trend_section += '\n  <h2 style="font-size:16px;margin:24px 0 4px;">Lake levels, past 7 days</h2>\n'
        for lk, fn in height_imgs:
            if os.path.exists(f'{PROJECT_DIR}\\{fn}'):
                trend_section += (f'  <img src="{cid(f"chart_{lk}_height_7d")}" alt="{lk.capitalize()} level, past 7 days" '
                                   f'style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:4px;">\n'
                                   f'  {_source_link(*height_source[lk])}\n')

    predictor_section = ''
    if os.path.exists(f'{PROJECT_DIR}\\jeffrey_predictor.png'):
        predictor_section = f"""
  <h2 style="font-size:16px;margin:24px 0 4px;">Historical Storm Match Model</h2>
  <p style="font-size:13.5px;color:#4c5a70;line-height:1.5;margin:0 0 8px;">Jesup's current rate of rise has matched the initial rise of a named historical storm in the last 30 days. This finds the closest historical analog (by level, rate of rise, and trailing rainfall), height-shifts it to line up with today's real level, and projects the next 7 days as that analog adjusted for the difference between the rain it actually saw and the rain forecast now - arrows show where and how much that rain difference is pulling the projection away from (or back toward) the historical line. A rough analog tool, not a model - a genuine cross-check worth a skeptical read, not a replacement for the forecasts above.</p>
  <img src="{cid('chart_jeffrey_predictor')}" alt="Historical Storm Match Model" style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:8px;">
"""

    # Storm overlay charts (build_storm_overlay_charts.py) - only present while a flood event is
    # active (same gate as the Jeffrey predictor above); each gated independently since a long
    # event with no NWS issuance history found (or vice versa) can still produce the other.
    nws_overlay_img = ''
    if os.path.exists(f'{PROJECT_DIR}\\storm_overlay_nws.png'):
        nws_overlay_img = (f'  <img src="{cid("chart_storm_overlay_nws")}" alt="NWS forecast history vs. reality" '
                            f'style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:8px;">\n')
    wooley_overlay_img = ''
    if os.path.exists(f'{PROJECT_DIR}\\storm_overlay_wooley.png'):
        wooley_overlay_img = (f'  <img src="{cid("chart_storm_overlay_wooley")}" alt="Wooley model forecast history vs. reality" '
                               f'style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:8px;">\n')
    combined_overlay_section = ''
    if os.path.exists(f'{PROJECT_DIR}\\storm_overlay_both.png'):
        combined_overlay_section = f"""
  <h2 style="font-size:16px;margin:24px 0 4px;">Both models vs. reality, this event</h2>
  <p style="font-size:13.5px;color:#4c5a70;line-height:1.5;margin:0 0 8px;">Every forecast either model has issued since this event began, overlaid on the real Jesup trajectory so far - lighter shades are earlier issuances, darker are more recent.</p>
  <img src="{cid('chart_storm_overlay_both')}" alt="Both models vs. reality, this event" style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:8px;">
"""

    byline = (f"Generated <b>{fmt_date_short(data['generated_at'])}</b> from live USGS/NOAA/SJRWMD data &middot; "
              f"NWS guidance issued {fmt_date_short(data['nws_issued_harney'])} &middot; all elevations <b>{NAVD88_LINK}</b> "
              f"&middot; all times Eastern")

    flood_outlook_html = _flood_outlook_html(data)
    update_times = (f"NWS guidance issued <b>{fmt_date_short(data['nws_issued_harney'])}</b> &middot; "
                     f"report generated <b>{fmt_date_short(data['generated_at'])}</b> &middot; Eastern time")
    return f"""
<div style="max-width:760px;font-family:system-ui,-apple-system,sans-serif;color:#131d2e;">
  <p style="font-size:12px;text-align:center;margin:0 0 10px;"><a href="{DASHBOARD_URL}" style="color:#2a78d6;">Read online &rarr;</a></p>
  <p style="font-size:13px;color:#4c5a70;text-align:center;margin:0 0 10px;">{update_times}</p>
  {top_card_html}

  <p style="font-family:ui-monospace,monospace;font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:#8793a6;margin:0 0 4px;">Lake Jesup &middot; St. Johns River Basin</p>
  <h1 style="font-family:Georgia,serif;font-size:28px;margin:0 0 6px;">How High, How Likely</h1>
  <p style="font-size:13px;color:#4c5a70;margin:0 0 20px;">{byline}</p>

  <table style="border-collapse:collapse;width:100%;margin-bottom:20px;"><tr>{stats_html}</tr></table>

  {flood_outlook_html}

  <img src="{cid(f'chart_compare{suffix}')}" alt="Compare the two forecasts" style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:20px;">

  <h2 style="font-size:16px;margin:20px 0 4px;">NWS-based forecast</h2>
  <img src="{cid(f'chart_nws{suffix}')}" alt="NWS-based forecast chart" style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:4px;">
  <p style="font-size:11px;color:#8793a6;margin:2px 0 8px;">See NWS's own forecast: <a href="{OFFICIAL_SOURCES['harney_nws']}" style="color:#2a78d6;">Harney</a> &middot; <a href="{OFFICIAL_SOURCES['monroe_nws']}" style="color:#2a78d6;">Monroe</a></p>
  <p style="font-size:13.5px;color:#4c5a70;line-height:1.5;">{nws_summary}</p>
  {nws_overlay_img}
  <h2 style="font-size:16px;margin:20px 0 4px;">Wooley model</h2>
  <img src="{cid(f'chart_p2{suffix}')}" alt="Wooley model forecast chart" style="width:100%;display:block;border:1px solid #d8e0ea;border-radius:10px;margin-bottom:8px;">
  <p style="font-size:13.5px;color:#4c5a70;line-height:1.5;">{p2_summary}</p>
  {wooley_overlay_img}
  {combined_overlay_section}
  {hefs_note}
  {correction_section}
  {trend_section}
  {predictor_section}

  <div style="margin:20px 0;padding:14px 16px;background:#f6f8fb;border:1px solid #d8e0ea;border-radius:10px;">
    <h3 style="font-size:14px;margin:0 0 6px;">Why two separate forecasts</h3>
    <p style="font-size:12.5px;color:#4c5a70;line-height:1.5;margin:0 0 8px;">Lake Jesup has no NWS forecast point of its own, so the NWS-based forecast is NOAA/NWS's own deterministic forecast for Lake Harney and Lake Monroe, translated to Jesup &mdash; the most authoritative near-term guidance available, issued roughly every 6-12 hours, for about 5 days out.</p>
    <p style="font-size:12.5px;color:#4c5a70;line-height:1.5;margin:0;">The Wooley model is this project's own, entirely independent 6-hourly model (rainfall + staged Wekiva River + chain-propagated ocean surge), extending to 8 days since NWS's own river forecast doesn't reach that far. Across 6 named historical floods it has been more accurate on average than the NWS-translated forecast &mdash; mean error 2.03in vs 3.87in, winning head-to-head on 32 of 42 forecasts compared &mdash; see <a href="https://github.com/antgiant/lake-jesup-forecast">the model's own repo</a> for the full methodology and validation. Where the two disagree, that's real information, not a rendering issue.</p>
  </div>

  <h2 style="font-size:16px;margin:24px 0 8px;">All forecast points (combined)</h2>
  {table_html}

  {end_card_html}
</div>
"""

def _fmt_last_jesup_time(raw):
    """last_jesup_time is already a local (Eastern) timestamp string with its own offset, e.g.
    '2026-11-23 07:00:00-05:00' - from SJRWMD directly, not UTC, so no conversion needed here,
    just reformatting to match this email's compact style."""
    dt = datetime.datetime.fromisoformat(raw)
    return f"{dt.strftime('%b')} {dt.day}, {_compact_time(dt)}"

# ---------------------------------------------------------------------------
def _retry(fn, attempts=3, delay=1.0):
    """Same retry-with-backoff convention used throughout this project's live scripts."""
    last_exc = None
    for i in range(attempts):
        try:
            return fn()
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            last_exc = e
            if i < attempts - 1:
                import time
                time.sleep(delay * (i + 1))
    raise last_exc

def fetch_forecast_summary(lid):
    """Returns (issuedTime, latest validTime as a datetime) - the second is what lets main() tell
    a genuinely EXPIRED forecast (every point now in the past) apart from one that's merely
    unchanged since last check."""
    url = f'https://api.water.noaa.gov/nwps/v1/gauges/{lid}/stageflow/forecast'
    data = json.loads(_retry(lambda: urllib.request.urlopen(url, timeout=20).read()))
    valid_times = [parse_dt(p['validTime']) for p in data['data']]
    latest_valid = max(valid_times) if valid_times else None
    return data['issuedTime'], latest_valid

def set_polling_mode(mode):
    """Switches between the two identical scheduled tasks by enabling one and disabling the other:
    'active' -> the 30-minute task (TASK_NAME) on, the once-daily 11:30 ET task (DAILY_TASK_NAME)
    off; 'dormant' -> the reverse. The one being turned ON is enabled FIRST, so there is never a
    moment with both disabled. Logs and returns False rather than raising on failure - a failed
    switch should never crash the rest of this run (the email/push for a genuinely new forecast
    still matters even if the schedule itself couldn't be changed this time)."""
    on, off = (TASK_NAME, DAILY_TASK_NAME) if mode == 'active' else (DAILY_TASK_NAME, TASK_NAME)
    ps = (f"Enable-ScheduledTask -TaskName '{on}' -TaskPath '{TASK_PATH}' | Out-Null; "
          f"Disable-ScheduledTask -TaskName '{off}' -TaskPath '{TASK_PATH}' | Out-Null")
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', ps],
                             capture_output=True, text=True)
    if result.returncode != 0:
        logging.error(f'failed to switch scheduled tasks to {mode} mode: {result.stderr[-500:]}')
        return False
    return True

def load_state():
    try:
        return json.load(open(STATE_PATH))
    except FileNotFoundError:
        return {}

def save_state(state):
    json.dump(state, open(STATE_PATH, 'w'), indent=1)

def send_email(data, recipients, include_personal=True):
    """recipients: the actual envelope/To: list for this send. include_personal: whether to embed
    social_graphic_personal.png (the variant with the user's own property thresholds) - the ONLY
    difference between the "personal" and "public" email otherwise; everything else (charts,
    stats, methodology) is identical either way."""
    config = json.load(open(EMAIL_CONFIG_PATH))
    subject = f"Lake Jesup Forecast Update \u2014 {fmt_date_weekday(data['nws_issued_harney'])}"

    # Unique per actual send, not just per variant - see build_report_html's nonce docstring note.
    # Without this, the personal and public emails (or two validation sends moments apart) reuse
    # identical Content-ID strings for several shared images (social_card, both correction charts),
    # which some mail clients cache/dedupe across messages by raw Content-ID - found breaking inline
    # rendering in a same-recipient public+personal validation pair sent seconds apart.
    nonce = f'_{uuid.uuid4().hex[:8]}'

    outer = MIMEMultipart('related')
    outer['Subject'] = subject
    outer['From'] = config.get('from') or config['gmailUser']
    outer['To'] = ', '.join(recipients)

    alt = MIMEMultipart('alternative')
    alt.attach(MIMEText(
        f"Lake Jesup forecast update - issued {fmt_date_short(data['nws_issued_harney'])} Eastern.\n"
        f"Open in an HTML-capable mail client to see the full report.\n"
    ))
    alt.attach(MIMEText(build_report_html(data, include_personal, nonce), 'html'))
    outer.attach(alt)

    # The public social card is attached either way - it's used at the TOP of the public email,
    # or at the very END of the personal one (see build_report_html's end_card_html). Chart
    # variants (storm peaks only vs. storm peaks + property thresholds) follow include_personal;
    # social_card_personal is attached only for the personal send, since nothing public-facing
    # ever references it. social_card_nws is attached for every send (both email variants show the
    # NWS-forced card at the end); social_card_personal_nws only alongside the personal variant.
    suffix = '_personal' if include_personal else ''
    images = [
        ('social_card', 'social_graphic.png'),
        ('social_card_nws', 'social_graphic_nws.png'),
        (f'chart_compare{suffix}', f'chart_compare{suffix}.png'),
        (f'chart_nws{suffix}', f'chart_nws{suffix}.png'),
        (f'chart_p2{suffix}', f'chart_p2{suffix}.png'),
        ('chart_harney_correction', 'harney_correction.png'),
        ('chart_monroe_correction', 'monroe_correction.png'),
        ('chart_personal2_correction', 'personal2_correction.png'),
        ('chart_harney_height_7d', 'harney_height_7d.png'),
        ('chart_jesup_height_7d', 'jesup_height_7d.png'),
        ('chart_monroe_height_7d', 'monroe_height_7d.png'),
        ('chart_harney_rate', 'harney_rate.png'),
        ('chart_jesup_rate', 'jesup_rate.png'),
        ('chart_monroe_rate', 'monroe_rate.png'),
        ('chart_combined_rate', 'rate_combined.png'),
        ('chart_jeffrey_predictor', 'jeffrey_predictor.png'),
        ('chart_storm_overlay_nws', 'storm_overlay_nws.png'),
        ('chart_storm_overlay_wooley', 'storm_overlay_wooley.png'),
        ('chart_storm_overlay_both', 'storm_overlay_both.png'),
    ]
    if include_personal:
        images.insert(1, ('social_card_personal', 'social_graphic_personal.png'))
        images.insert(3, ('social_card_personal_nws', 'social_graphic_personal_nws.png'))
    for cid, filename in images:
        path = f'{PROJECT_DIR}\\{filename}'
        if not os.path.exists(path):
            continue  # the correction charts don't exist until the SECOND cycle onward
        with open(path, 'rb') as f:
            img = MIMEImage(f.read(), name=filename)
        img.add_header('Content-ID', f'<{cid}{nonce}>')
        img.add_header('Content-Disposition', 'inline', filename=filename)
        outer.attach(img)

    with smtplib.SMTP('smtp.gmail.com', 587, timeout=30) as server:
        server.starttls()
        server.login(config['gmailUser'], config['gmailAppPassword'].replace(' ', ''))
        server.sendmail(outer['From'], recipients, outer.as_string())

def _wait_for_live_image(url, max_wait=300, interval=5, expected_path=None):
    """Polls `url` with a plain GET (not HEAD - some CDNs/edge configs answer HEAD differently
    than the real GET a fetching client would issue, so HEAD succeeding wouldn't actually confirm
    what matters here) until it returns 200, up to max_wait seconds total. Returns False (never
    raises) if it never does - the caller's job, not this function's, to decide what "no image"
    means for the send that was waiting on it."""
    import time
    deadline = time.monotonic() + max_wait
    while True:
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=10) as r:
                # 200 alone is NOT enough: the PREVIOUS cycle's file also returns 200, so a push fired
                # ~2 s after the git push got last cycle's card (user-caught 2026-12-26: text said
                # 12/26 8:55 am, image said 12/25 8:25 pm). Pages' Last-Modified is the deploy time, so the
                # live file is fresh once Last-Modified >= the local card's mtime (built before the push).
                fresh = True
                if expected_path is not None:
                    lm = r.headers.get('Last-Modified')
                    fresh = bool(lm) and (email.utils.parsedate_to_datetime(lm).timestamp()
                                          >= int(os.path.getmtime(expected_path)))
                if r.status == 200 and fresh:
                    return True
        except Exception:
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(interval)

def send_push_notification(data, image_url=None):
    """image_url: an HTTPS URL the Notify service can fetch itself (its imageUrl parameter is not
    a file upload) - defaults to the Wooley model social card at its now-real public dashboard URL
    (DASHBOARD_URL + 'social_graphic.png'; the plain public card, no property thresholds - same
    file the public email itself uses). This was the long-deferred AGENTS.md "image hosting" item,
    blocked for a long time on having no public URL at all - resolved now that the dashboard is
    genuinely public (jesup.wooleys.us), so the one remaining reason to pass image_url explicitly
    is a caller overriding it (e.g. a future NWS-forced variant), not disabling it outright.

    Checked the real getnotifyapp.com OpenAPI spec directly
    (https://getnotifyapp.com/apidocs/openapi.json) for a tap-to-open/click-action/deep-link
    parameter alongside imageUrl - confirmed /notify-group/{groupId} has none; imageUrl only
    controls the image shown INSIDE an expanded notification, not what opens on tap. DASHBOARD_URL
    is instead appended to the plain notification `body` text below (per explicit user request,
    "if it supports it" - this is the closest the API actually gets): most push surfaces (iOS
    Notification Center included) auto-detect a bare URL in notification text and make it
    tappable/long-press-able even without a dedicated action field."""
    if image_url is None:
        local_card = os.path.join(PROJECT_DIR, 'social_graphic.png')
        # ?v=<mtime> also sidesteps any CDN/Notify-side cache of the bare URL (Pages ignores the query).
        image_url = f'{DASHBOARD_URL}social_graphic.png?v={int(os.path.getmtime(local_card))}'
        # Real bug, user-caught: the FIRST real send after publish_dashboard()+send_push_notification()
        # were reordered fired its push only ~1 SECOND after the git push returned - that confirms
        # the commit landed on GitHub's side, but GitHub Pages' own CDN deploy (even with no Jekyll
        # build needed, per .nojekyll) still isn't instant, and the notification went out with no
        # image attached, not a stale one - consistent with the Notify service's own fetch of this
        # URL failing outright (a timing 404, or hitting its own fetch timeout) rather than serving
        # last cycle's cached file. _wait_for_live_image() gives the CDN a real chance to catch up
        # before firing, but never blocks the push itself past max_wait - a slow/broken image check
        # should cost this one notification's image, never delay or lose the notification's text.
        if not _wait_for_live_image(image_url, expected_path=local_card):
            logging.warning(f'social card image not confirmed live after waiting - sending push without it: {image_url}')
            image_url = None
    # Same unified augmented_points() source as build_report_html() - see that function's own
    # comment for the real card-vs-email inconsistency this fixes.
    nws_forecast_pts = bsgd.forecast_points_for(data, 'nws')
    all_points = bsgd.augmented_points(data, nws_forecast_pts)
    nws_series = [p for p in all_points if p['source'] in ('observed', 'nws')]
    p2_series = data['points_p2_full']
    # NWS is the one to report here, not whichever of NWS/Wooley model happens to peak higher -
    # that picked the Wooley model's own, later, higher peak more often than not, which read as
    # "wrong" next to NWS's own more-authoritative near-term guidance. (Independent of which
    # model the email's own social card images show - see build_report_html's own comments.)
    # Wooley model only as a fallback if NWS genuinely has no forecast points at all.
    # Same past-vs-future distinction (PLUS the negligible-rise check) as build_report_html()'s
    # stats table/summaries - see effective_peak()'s own comment for the real incident this
    # guards against (a technically-still-ahead "peak" that was actually a trivial wobble about
    # to be swamped by a much larger ongoing decline).
    if nws_forecast_pts:
        baseline = max((p for p in nws_series if p['source'] == 'observed'), key=lambda p: p['days_ahead'])
        # true_recent_peak(), not peak_of(nws_series) - same short-trailing-window gap as
        # build_report_html() above; see that call's own comment for the real incident.
        overall_peak, overall_peak_past = effective_peak(bsgd.true_recent_peak(data, nws_forecast_pts), baseline)
    else:
        baseline = p2_series[0]
        overall_peak, overall_peak_past = effective_peak(peak_of(p2_series), baseline)

    if overall_peak_past:
        # Per explicit user request: past peak, lead with where things stand NOW (current height,
        # how far below the peak that is) rather than the peak itself - the peak's own height/date
        # is still the social card/email's job, this notification's job is "where are we right now
        # relative to it." below_in is whole inches, same precision ft_in() itself uses here -
        # never negative in practice (effective_peak() only calls a peak "past" once the current
        # reading is at or below it, give or take its own small RISE_EPSILON_FT noise floor).
        below_in = round((overall_peak['median'] - baseline['median']) * 12)
        body = (f"Current height is {ft_in(baseline['median'])}. Below peak by {below_in} in "
                f"as of {fmt_date_short(baseline['date'])}")
    else:
        body = (f"Peak {ft_in(overall_peak['median'])} around {fmt_date_weekday(overall_peak['date'])} "
                f"· issued {fmt_date_short(data['nws_issued_harney'])}")
    # Appended, not prepended - the height/peak summary is the actual news, the link is "go here
    # for more." Plain bare URL (no markdown/HTML - this is a plain-text push body) so the OS's own
    # URL auto-detection can still linkify it; see this function's own docstring for why this is
    # the fallback rather than a dedicated tap-action field.
    body += f' — {DASHBOARD_URL}'
    params = {'token': NOTIFY_TOKEN, 'title': 'Lake Jesup Forecast Update', 'body': body,
              'groupType': 'lake-jesup'}
    if image_url:
        params['imageUrl'] = image_url
    url = f'{NOTIFY_URL}?{urllib.parse.urlencode(params)}'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    resp = json.loads(urllib.request.urlopen(req, timeout=20).read())
    logging.info(f'push notification sent: successCount={resp.get("successCount")} '
                 f'failureCount={resp.get("failureCount")}')

# Live dashboard publishing - per explicit user request, every email send also updates the public
# GitHub Pages site (https://antgiant.github.io/lake-jesup-dashboard/) so there's finally a stable
# URL that stays current (an earlier version of this email linked to a Claude Artifact instead, but
# those go stale/disappear - see this module's own docstring). A NORMAL commit + push each cycle,
# deliberately NOT force-pushed/amended - per explicit user decision, recent history should stay
# browsable (what did the dashboard look like a few hours ago), not thrown away every cycle. This
# can fire every 30 minutes during an active event, so left unchecked the repo would grow
# indefinitely - see scrub_dashboard_history.py, a SEPARATE, manually/periodically-run script that
# squashes everything older than a retention window into one commit via a one-time force-push,
# instead of this routine per-cycle publish ever needing that (riskier, permission-gated) operation.
# Never raises past this function - a publish failure should not prevent the email that was already
# sent, or block saving state for next cycle (same convention send_push_notification's own caller
# already uses).
ARCHIVE_RETENTION_DAYS = 60  # per explicit user request - "a full storm's worth" (named storms in
                             # this project's own history run 1-3 weeks; 60 days leaves real margin)

def _update_archive_and_get_links():
    """Snapshots today's dashboard state into archive/<YYYY-MM-DD>/ (overwriting any earlier
    snapshot from the same day - one snapshot per CALENDAR day, not one per 30-minute cycle, so 60
    days of retention stays a reasonable ~60 folders, not ~2880), prunes anything older than
    ARCHIVE_RETENTION_DAYS, writes the resulting "previous forecasts" links list into every kept
    archived page (not just today's), and returns that same HTML for the live page's own use."""
    import shutil
    archive_dir = os.path.join(PROJECT_DIR, 'archive')
    os.makedirs(archive_dir, exist_ok=True)
    today = datetime.datetime.now(datetime.timezone.utc).date()
    today_dir = os.path.join(archive_dir, today.isoformat())
    if os.path.exists(today_dir):
        shutil.rmtree(today_dir)
    os.makedirs(today_dir)
    # Snapshot every top-level file EXCEPT the archive folder, git internals, and this same state/
    # log pair already gitignored elsewhere - a full copy (HTML + every PNG/JSON it references), not
    # just the HTML, since an archived page's own relative image links would otherwise silently
    # point at whatever today's images happen to be instead of what they were on that archived day.
    skip = {'archive', '.git', '.gitignore', '.nojekyll', 'CNAME', 'social_card_email_state.json',
            'social_card_email.log'}
    for name in os.listdir(PROJECT_DIR):
        if name in skip:
            continue
        src = os.path.join(PROJECT_DIR, name)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(today_dir, name))
    snap_index = os.path.join(today_dir, 'index.html')
    if os.path.exists(snap_index):  # an archived page should share ITS OWN day's card, not the live one
        h = open(snap_index, encoding='utf-8').read()
        h = h.replace('https://jesup.wooleys.us/social_share_wide.png', f'https://jesup.wooleys.us/archive/{today.isoformat()}/social_share_wide.png')
        h = h.replace('content="https://jesup.wooleys.us/"', f'content="https://jesup.wooleys.us/archive/{today.isoformat()}/"')
        open(snap_index, 'w', encoding='utf-8').write(h)

    cutoff = today - datetime.timedelta(days=ARCHIVE_RETENTION_DAYS)
    kept_dates = []
    for name in sorted(os.listdir(archive_dir)):
        try:
            d = datetime.date.fromisoformat(name)
        except ValueError:
            continue
        if d < cutoff:
            shutil.rmtree(os.path.join(archive_dir, name))
        else:
            kept_dates.append(d)
    kept_dates.sort(reverse=True)

    if not kept_dates:
        return ''
    # %-d (no leading zero) isn't portable to Windows' strftime - build the "Month D, Year" label
    # by hand instead. Today IS included (not excluded) and labeled distinctly - per explicit user
    # feedback that an empty-looking list on day one read as "the feature isn't working," even
    # though a cold start with nothing yet OLDER than today is the expected, correct first state.
    # Per explicit user request, the label also carries the snapshot's own generation TIME, not
    # just its date - a bare date is ambiguous for an archive that (before pruning) can hold more
    # than one meaningfully-different snapshot per day during an active event, and even for a
    # single daily snapshot the hour tells a reader how fresh/stale that day's numbers were.
    snapshot_time_by_date = {}
    for d in kept_dates:
        try:
            snap = json.load(open(os.path.join(archive_dir, d.isoformat(), 'fan_chart_data.json')))
            snapshot_time_by_date[d] = _compact_time(to_eastern(parse_dt(snap['generated_at'])))  # '12:05 pm'
        except (FileNotFoundError, KeyError, ValueError):
            pass

    def _label(d):
        date_label = f'{d.strftime("%B")} {d.day}, {d.year}'
        gen_time = snapshot_time_by_date.get(d)
        if gen_time is not None:
            date_label += f' @ {gen_time}'
        return date_label + (' (today)' if d == today else '')
    items = ''.join(
        f'<li><a href="archive/{d.isoformat()}/index.html">{_label(d)}</a></li>'
        for d in kept_dates
    )
    if not items:
        links_html = ''
    else:
        links_html = (f'<h3 style="font-size:0.92rem;margin:1.5rem 0 0.5rem;">Previous forecasts '
                      f'(last {ARCHIVE_RETENTION_DAYS} days)</h3><ul style="margin:0;padding-left:1.2rem;">{items}</ul>')

    # Per explicit user request, every archived snapshot's own page shows the SAME full, current
    # links list - not just whatever was active at the moment that one snapshot was archived. Each
    # snapshot is otherwise frozen forever once written (today's own folder is the only one
    # refreshed above), so without this, every archived page's previous-forecasts section would
    # stay stuck showing only what existed on the day it was captured - stale, and missing
    # whichever OTHER archived days get added after it. The div's CURRENT content is replaced via
    # regex (not an exact-string match on the pristine empty marker) since a page archived under an
    # earlier version of this feature may already have some older links baked in, not the bare
    # marker.
    marker_re = re.compile(r'<div id="previousForecasts">.*?</div>', re.DOTALL)
    for d in kept_dates:
        snap_index = os.path.join(archive_dir, d.isoformat(), 'index.html')
        try:
            html = open(snap_index, encoding='utf-8').read()
        except FileNotFoundError:
            continue
        new_html, n = marker_re.subn(f'<div id="previousForecasts">{links_html}</div>', html, count=1)
        if n:
            open(snap_index, 'w', encoding='utf-8').write(new_html)

    return links_html

def _apply_share_meta(index_path):
    """Fills the Open Graph / Twitter-card placeholders in index.html: the social card is the share image
    (cache-busted by its mtime so platforms re-fetch each cycle) and the description states the current level."""
    import html as _h
    if not os.path.exists(index_path):
        return
    card = os.path.join(PROJECT_DIR, 'social_share_wide.png')
    version = str(int(os.path.getmtime(card))) if os.path.exists(card) else '0'
    desc = 'Live flood forecast for Lake Jesup, FL: current level, forecast range, and flood-stage outlook.'
    try:
        data = json.load(open(f'{PROJECT_DIR}\\fan_chart_data.json'))
        desc = (f'Lake Jesup is at {ft_in(float(data["last_jesup"]))}. Live forecast range from the Wooley model and NWS, '
                f'with a flood-stage outlook.')
    except Exception:
        logging.warning('share-card description: could not read current level, using the generic text')
    html = open(index_path, encoding='utf-8').read()
    html = html.replace('__OG_VERSION__', version).replace('__OG_DESCRIPTION__', _h.escape(desc, quote=True))
    open(index_path, 'w', encoding='utf-8').write(html)

def publish_dashboard():
    import shutil
    index_path = os.path.join(PROJECT_DIR, 'index.html')
    artifact_path = os.path.join(PROJECT_DIR, 'fan_chart_artifact.html')
    if os.path.exists(artifact_path):
        shutil.copyfile(artifact_path, index_path)  # GitHub Pages serves index.html by default
        _apply_share_meta(index_path)

    links_html = _update_archive_and_get_links()
    if os.path.exists(index_path):
        html = open(index_path, encoding='utf-8').read()
        new_html, n = re.compile(r'<div id="previousForecasts">.*?</div>', re.DOTALL).subn(
            f'<div id="previousForecasts">{links_html}</div>', html, count=1)
        if n:
            open(index_path, 'w', encoding='utf-8').write(new_html)

    status = subprocess.run(['git', 'status', '--porcelain'], cwd=PROJECT_DIR,
                             capture_output=True, text=True)
    if not status.stdout.strip():
        logging.info('dashboard unchanged - nothing to publish')
        return
    subprocess.run(['git', 'add', '-A'], cwd=PROJECT_DIR, check=True)
    subprocess.run(['git', 'commit', '-q', '-m',
                    f'Dashboard update {datetime.datetime.now(datetime.timezone.utc).isoformat()}'],
                   cwd=PROJECT_DIR, check=True)
    result = subprocess.run(['git', 'push', 'origin', 'master'], cwd=PROJECT_DIR,
                             capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f'dashboard push failed: {result.stderr[-2000:]}')
    logging.info('published updated dashboard to GitHub Pages')

def _issuance_key(harney_issued, monroe_issued):
    return f'{harney_issued}|{monroe_issued}'

CHART_STEPS = (('build_fan_chart_data.py', []),
               # Splices the freshly-written fan_chart_data.json into the dashboard artifact's own
               # `const DATA` block - genuinely missing from this list until caught (build_everything.py,
               # the manual one-off runner, had always called it; this live scheduled path never did, so
               # the published dashboard's embedded data was only ever as fresh as the last manual run).
               ('build_flood_outlook.py', []),  # adds data['flood_outlook']; must precede inject_fan_data
               ('inject_fan_data.py', []),
               ('build_correction_charts.py', []),
               ('build_trend_charts.py', []), ('build_jeffrey_predictor.py', []),
               ('build_storm_overlay_charts.py', []),
               ('build_social_graphic_data.py', []), ('build_social_graphic_image.py', []), ('build_social_share_card.py', []),
               ('build_email_charts.py', []),
               # NWS-forced secondary cards for the email's own end-of-message comparison section
               # (see build_report_html's end_card_html).
               ('build_social_graphic_data.py', ['nws']), ('build_social_graphic_image.py', ['nws']))

def run_chart_steps():
    """Runs the whole chart-building chain. Returns True on success; logs and returns False on the
    first failed step (callers retry the whole chain next poll)."""
    for step, args in CHART_STEPS:
        result = subprocess.run([sys.executable, os.path.join(SCRIPT_DIR, step)] + args,
                                 capture_output=True, text=True)
        if result.returncode != 0:
            logging.error(f'{step} {" ".join(args)} failed (exit {result.returncode}): {result.stderr[-2000:]}')
            _note_chart_failure(step, result.stderr)
            return False
    _clear_chart_failure()
    return True

FAILURE_ALERT_PATH = f'{PROJECT_DIR}\\chart_failure_alert.json'
FAILURE_ALERT_AFTER = datetime.timedelta(hours=3)    # persistent failure, not a one-poll blip
FAILURE_ALERT_REPEAT = datetime.timedelta(hours=24)  # then at most one reminder per day

def _clear_chart_failure():
    try:
        os.remove(FAILURE_ALERT_PATH)
    except FileNotFoundError:
        pass

def _note_chart_failure(step, stderr):
    """Emails the owner when the chart chain has been failing continuously for 3+ hours (then once a
    day while it continues), so a silent outage can't go unnoticed for days. Never raises."""
    try:
        now = datetime.datetime.now(datetime.timezone.utc)
        try:
            st = json.load(open(FAILURE_ALERT_PATH))
        except (FileNotFoundError, ValueError):
            st = {}
        first = datetime.datetime.fromisoformat(st['first_failure']) if st.get('first_failure') else now
        last_alert = datetime.datetime.fromisoformat(st['last_alert']) if st.get('last_alert') else None
        due = (now - first >= FAILURE_ALERT_AFTER) and (last_alert is None or now - last_alert >= FAILURE_ALERT_REPEAT)
        if due:
            config = json.load(open(EMAIL_CONFIG_PATH))
            body = (f"The Lake Jesup website/email update has been failing since "
                    f"{first.astimezone().strftime('%Y-%m-%d %H:%M')} local.\n\n"
                    f"Failing step: {step}\n\nLast error output:\n{(stderr or '')[-1500:]}\n\n"
                    f"Nothing is being published or emailed until this is fixed. "
                    f"Log: {LOG_PATH}\nYou will get one reminder per day while it continues.\n")
            msg = MIMEText(body)
            msg['Subject'] = 'Lake Jesup: website/email updates are FAILING'
            msg['From'] = config.get('from') or config['gmailUser']
            msg['To'] = ', '.join(PERSONAL_RECIPIENTS)
            with smtplib.SMTP('smtp.gmail.com', 587, timeout=30) as server:
                server.starttls()
                server.login(config['gmailUser'], config['gmailAppPassword'].replace(' ', ''))
                server.sendmail(msg['From'], PERSONAL_RECIPIENTS, msg.as_string())
            st['last_alert'] = now.isoformat()
            logging.info('sent chart-failure alert email')
        st['first_failure'] = first.isoformat()
        json.dump(st, open(FAILURE_ALERT_PATH, 'w'))
    except Exception as e:
        logging.error(f'chart-failure alert itself failed: {e}')

def _lake_is_elevated():
    """True when a flood-signature rise happened in the last 30 days (chart_markers.is_flooding_now -
    the same gate the Historical Storm Match Model uses). Falls back to True (the MORE frequent
    refresh) if it can't be determined, so a data hiccup never silently stretches updates to a week."""
    try:
        import chart_markers as cm
        import data_store as ds
        return bool(cm.is_flooding_now([(t, v) for t, v, _ in ds.jesup_with_fallback()]))
    except Exception:
        logging.exception('could not determine lake conditions - assuming elevated')
        return True

def send_nws_stopped_email(harney_issued, monroe_issued, latest_valid, issued_age_h, level_detail, why_active):
    config = json.load(open(EMAIL_CONFIG_PATH))
    last = max(parse_dt(harney_issued), parse_dt(monroe_issued))
    expiry = ('already expired' if latest_valid < datetime.datetime.now(datetime.timezone.utc)
              else f'runs through {fmt_date_short(latest_valid.isoformat())} Eastern')
    body = (
        f"NWS has stopped issuing river forecasts for the Lake Jesup gauges (GENF1 and SNFF1).\n\n"
        f"Last issuance: {fmt_date_short(last.isoformat())} Eastern ({issued_age_h:.0f} hours ago).\n"
        f"That forecast {expiry}.\n"
        f"Why this matters now: {why_active}.\n"
        f"Jesup now: {level_detail}\n\n"
        f"What the system is doing: the Wooley model and live gauge data keep updating the website "
        f"(https://antgiant.github.io/lake-jesup-dashboard/) on the slower off-time schedule; "
        f"no more NWS-based emails or push notifications will go out until NWS issues again. "
        f"You will not get another email about this stoppage.\n")
    msg = MIMEText(body)
    msg['Subject'] = 'Lake Jesup: NWS has stopped issuing forecasts'
    msg['From'] = config.get('from') or config['gmailUser']
    msg['To'] = ', '.join(PERSONAL_RECIPIENTS)
    with smtplib.SMTP('smtp.gmail.com', 587, timeout=30) as server:
        server.starttls()
        server.login(config['gmailUser'], config['gmailAppPassword'].replace(' ', ''))
        server.sendmail(msg['From'], PERSONAL_RECIPIENTS, msg.as_string())

def maybe_notify_nws_stopped(state, harney_issued, monroe_issued, latest_valid, issued_age_days):
    """Sends the one-per-stoppage "NWS stopped" email when due; remembers it in
    state['nws_stopped_notified'] (the issuance pair it was sent for), which a new issuance clears."""
    issuance_key = _issuance_key(harney_issued, monroe_issued)
    if state.get('nws_stopped_notified') == issuance_key:
        return
    issued_age_h = issued_age_days * 24
    if issued_age_h < NWS_STOPPED_HOURS_ACTIVE:
        return  # cheap exit on nearly every poll - don't evaluate conditions until it's plausible
    at_risk, level_detail = damage_possible_within_24h()
    if at_risk:
        why = 'the lake is within reach of damage height (record 24-hour rise plus buffer)'
    elif _lake_is_elevated():
        why = 'a flood-signature rise happened in the last 30 days'
    elif issued_age_h >= NWS_STOPPED_HOURS_CALM:
        why = f'no issuance for {NWS_QUIET_DAYS}+ days, longer than the usual calm-weather gap'
    else:
        return
    try:
        send_nws_stopped_email(harney_issued, monroe_issued, latest_valid, issued_age_h, level_detail, why)
    except Exception:
        logging.exception('NWS-stopped email failed - will retry next poll')
        return
    state['nws_stopped_notified'] = issuance_key
    save_state(state)
    logging.info(f'emailed "NWS has stopped issuing" notice ({why})')

def damage_possible_within_24h():
    """(at_risk, detail). True if the current Jesup level plus the record 24 h rise plus the buffer
    reaches the lowest damage height. Fails SAFE: any error reading the level or the thresholds
    counts as at-risk (keeps the more frequent 30-minute polling)."""
    try:
        import personal_thresholds as pt
        import data_store as ds
        level = ds.jesup_with_fallback()[-1][1]
        trigger = pt.WATER_METER_FT - MAX_24H_RISE_FT - DAMAGE_BUFFER_FT
        detail = (f'Jesup {level:.2f} ft vs trigger {trigger:.2f} ft '
                  f'(water meter {pt.WATER_METER_FT:.2f} - record 24h rise {MAX_24H_RISE_FT:.2f} - buffer {DAMAGE_BUFFER_FT:.2f})')
        return level >= trigger, detail
    except Exception:
        logging.exception('could not evaluate damage reach - assuming at risk')
        return True, 'damage-reach check failed (assumed at risk)'

def offtime_refresh_due(state, now_utc):
    """(due, reason). Called only by the daily 11:30 ET task (dormant mode), so no time-of-day check
    is needed here - true once the time since the last publish (a NWS cycle or an earlier refresh)
    reaches the conditions-based interval minus a small slack."""
    last = state.get('last_publish')
    if not last:
        return True, 'no previous publish recorded'
    age_h = (now_utc - parse_dt(last)).total_seconds() / 3600
    elevated = _lake_is_elevated()
    interval = ELEVATED_REFRESH_HOURS if elevated else NORMAL_REFRESH_HOURS
    if age_h >= interval - REFRESH_SLACK_HOURS:
        return True, f'{"elevated" if elevated else "normal"} conditions, last publish {age_h:.0f} h ago (interval {interval} h)'
    return False, f'{"elevated" if elevated else "normal"} conditions, last publish {age_h:.0f} h ago (interval {interval} h)'

def offtime_refresh(state, now_utc):
    """Website-only refresh: rebuild charts + republish the dashboard, NO email and NO push."""
    if not run_chart_steps():
        return
    try:
        publish_dashboard()
    except Exception:
        logging.exception('off-time dashboard publish failed - will retry next poll')
        return
    state['last_publish'] = now_utc.isoformat()
    save_state(state)
    logging.info('off-time refresh published (website only; no email/push)')

def main():
    harney_issued, harney_latest_valid = fetch_forecast_summary('GENF1')
    monroe_issued, monroe_latest_valid = fetch_forecast_summary('SNFF1')
    now = datetime.datetime.now(datetime.timezone.utc)
    state = load_state()
    mode = state.get('task_mode', 'active')  # matches this task's real current interval if unset

    issuance_key = _issuance_key(harney_issued, monroe_issued)
    is_new_issuance = (state.get('harney_issued') != harney_issued or state.get('monroe_issued') != monroe_issued)
    # Resilience/partial-update recovery: a prior run for THIS SAME issuance can have crashed or
    # failed partway through (a bad email send, a flaky git push, a Notify API outage) - `progress`
    # tracks per-step completion for whichever issuance it was last saved against, so a resumed run
    # picks up exactly where the last one left off instead of either silently doing nothing (if it
    # relied solely on is_new_issuance, which only flips once a run fully finishes) or re-sending
    # already-successful emails from scratch (if it just blindly reran everything). Keyed by the
    # issuance pair itself, not trusted blindly, so leftover progress from a since-superseded
    # issuance can never be mistaken for this one's.
    saved_progress = state.get('progress')
    is_resuming = bool(saved_progress) and saved_progress.get('issuance') == issuance_key and not saved_progress.get('complete')

    if not is_new_issuance and not is_resuming:
        latest_valid = max(v for v in (harney_latest_valid, monroe_latest_valid) if v is not None)
        issued_age_days = (now - max(parse_dt(harney_issued), parse_dt(monroe_issued))).total_seconds() / 86400
        maybe_notify_nws_stopped(state, harney_issued, monroe_issued, latest_valid, issued_age_days)
        if mode == 'active':
            # NWS is (or was recently) issuing - the 30-min task stays in charge. Go dormant (hand
            # over to the daily 11:30 ET task) once the forecast has fully expired or NWS has gone
            # quiet for NWS_QUIET_DAYS.
            at_risk, risk_detail = damage_possible_within_24h()
            if at_risk and (latest_valid < now or issued_age_days > NWS_QUIET_DAYS):
                logging.info(f'NWS quiet but damage is reachable within 24 h - staying on 30-minute polling ({risk_detail})')
            elif latest_valid < now or issued_age_days > NWS_QUIET_DAYS:
                if set_polling_mode('dormant'):
                    state['task_mode'] = 'dormant'
                    save_state(state)
                    logging.info(f'NWS quiet (forecast {"expired" if latest_valid < now else "not expired"}, '
                                 f'last issuance {issued_age_days:.1f} days ago) - switched to the daily 11:30 ET task')
                else:
                    logging.info('NWS quiet but the task switch failed - staying on 30-minute polling')
            else:
                logging.info('no new forecast issuance - nothing to do')
        else:
            # Dormant: this is the daily 11:30 ET task. Website-only refresh when due, never email/push.
            at_risk, risk_detail = damage_possible_within_24h()
            if at_risk:
                if set_polling_mode('active'):
                    state['task_mode'] = 'active'
                    save_state(state)
                    logging.info(f'damage reachable within 24 h - back to 30-minute polling ({risk_detail})')
                logging.info('refreshing website now given the damage-reach condition')
                offtime_refresh(state, now)
                return
            due, reason = offtime_refresh_due(state, now)
            if due:
                logging.info(f'dormant, no new NWS issuance - website refresh due ({reason})')
                offtime_refresh(state, now)
            else:
                logging.info(f'dormant, no new NWS issuance - nothing to do ({reason})')
        return

    if is_resuming:
        progress = dict(saved_progress)
        logging.info(f'resuming incomplete cycle for issuance (harney={harney_issued}, monroe={monroe_issued}) '
                     f'- prior progress: {progress}')
    else:
        progress = {'issuance': issuance_key, 'charts_built': False, 'personal_email_sent': False,
                    'public_email_sent': not PUBLIC_RECIPIENTS, 'dashboard_published': False,
                    'push_sent': False, 'complete': False}
        logging.info(f'new forecast detected (harney={harney_issued}, monroe={monroe_issued}) - regenerating card')

    def _save_progress():
        state['progress'] = progress
        save_state(state)

    if not progress['charts_built']:
        if not run_chart_steps():
            _save_progress()  # charts_built still False - next run retries this whole chain
            return
        progress['charts_built'] = True
        _save_progress()

    data = json.load(open(f'{PROJECT_DIR}\\fan_chart_data.json'))

    # Email sends are NOT wrapped in try/except, deliberately: an email failure should still halt
    # this run (same as before) rather than silently continuing to push/publish on stale intent -
    # but each send is now gated on its own progress flag and saved immediately after, so a crash
    # partway (e.g. personal succeeds, public throws) can never re-send the one that already went
    # out on the next resumed run.
    if not progress['personal_email_sent']:
        send_email(data, PERSONAL_RECIPIENTS, include_personal=True)
        logging.info(f'emailed personal report to {len(PERSONAL_RECIPIENTS)} recipient(s)')
        progress['personal_email_sent'] = True
        _save_progress()

    if not progress['public_email_sent']:
        send_email(data, PUBLIC_RECIPIENTS, include_personal=False)
        logging.info(f'emailed public report to {len(PUBLIC_RECIPIENTS)} recipient(s)')
        progress['public_email_sent'] = True
        _save_progress()

    # Dashboard publish BEFORE the push notification, deliberately (per explicit user request) -
    # the push notification's body links to the live dashboard and its imageUrl points at the
    # social card hosted there (see send_push_notification's own docstring), so the git push needs
    # to have actually landed first or that link/image would point at last cycle's stale content.
    if not progress['dashboard_published']:
        try:
            publish_dashboard()
            state['last_publish'] = now.isoformat()
            progress['dashboard_published'] = True
        except Exception:
            logging.exception('dashboard publish failed - will retry next poll')
        _save_progress()

    if not progress['push_sent']:
        try:
            send_push_notification(data)
            progress['push_sent'] = True
        except Exception:
            logging.exception('push notification failed - will retry next poll')
        _save_progress()

    progress['complete'] = all(progress[k] for k in
                                ('charts_built', 'personal_email_sent', 'public_email_sent',
                                 'dashboard_published', 'push_sent'))
    _save_progress()

    if mode != 'active':
        if set_polling_mode('active'):
            state['task_mode'] = 'active'
            logging.info('NWS issued a new forecast while dormant - switched back to the 30-minute task')

    # harney_issued/monroe_issued are updated unconditionally here (even if progress isn't fully
    # complete) - a STALE issuance pair here is what would make is_new_issuance misfire on a later,
    # genuinely-different issuance that happens to arrive before this one's progress finishes
    # resolving; is_resuming (keyed off `progress`, not these fields) is what actually drives retry
    # of an incomplete cycle, independent of this pair.
    state['harney_issued'] = harney_issued
    state['monroe_issued'] = monroe_issued
    save_state(state)

# Heartbeat: pinged at the successful end of EVERY scheduled run (including "no new issuance - nothing
# to do" runs), so the monitor on the other end notices when runs stop arriving or stop succeeding.
# A run counts as successful only if main() returned without raising AND nothing at ERROR level was
# logged during it (failed chart steps, publish/push failures, etc. are all logged as errors).
HEARTBEAT_URL = getattr(_pec, 'HEARTBEAT_URL', '')  # lives in personal_email_config.py (outside the public repo)

class _ErrorSeen(logging.Handler):
    seen = False
    def emit(self, record):
        if record.levelno >= logging.ERROR:
            _ErrorSeen.seen = True

def send_heartbeat():
    if not HEARTBEAT_URL:
        return
    try:
        urllib.request.urlopen(urllib.request.Request(HEARTBEAT_URL, headers={'User-Agent': 'jesup-heartbeat'}),
                               timeout=20).read()
        logging.info('heartbeat ping sent')
    except Exception as e:
        logging.warning(f'heartbeat ping failed: {e}')  # warning, not error: must not recurse into the failure flag

if __name__ == '__main__':
    logging.getLogger().addHandler(_ErrorSeen())
    try:
        main()
    except Exception:
        logging.exception('email_social_card.py failed')
        raise
    if not _ErrorSeen.seen:
        send_heartbeat()
