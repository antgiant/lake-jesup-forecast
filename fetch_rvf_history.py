"""Historical NWS river-forecast reconstruction via IEM's AFOS text-product archive - the piece
missing from the first retrospective attempt. NOAA's own live API (api.weather.gov, the NWPS JSON
endpoint this project normally uses) only exposes the CURRENT forecast with no history, and the
HEFS PNG chart archive this project keeps locally only retains the 2 most recent per gauge. But
NWS's deterministic river forecast is ALSO published as a plain-text bulletin (product code RVF,
"River Forecast"), issued several times a day by the Southeast River Forecast Center under
Melbourne WFO's banner (AFOS PIL RVFMLB) - and the Iowa Environmental Mesonet (IEM) archives EVERY
NWS text product indefinitely, searchable by PIL and date (this project already uses IEM's mesonet
infrastructure for ASOS rain - see fetch_asos_6h.py/predict_jesup_crest.py - just not this archive
before). This is exactly the real historical source this project was missing; confirmed live
before writing any of this (see AGENTS.md).

Format (one block per forecast point per issuance, both GENF1 and SNFF1 appear in the same RVFMLB
bulletin):
    .ER GENF1 1209 E DC202612090820/ DH13/HGIFFZZ/DIH6
    :RIVER FORECAST /   7AM /   1PM /   7PM /   1AM
    .E1    : 1209 :           /  12.0 /  12.0 /  12.0
    .E2    : 1210 :   /  12.0 /  12.0 /  11.9 /  11.9
    ...
Each .E<n> row is one calendar date (MMDD); the 4 columns are fixed Eastern local times 7AM/1PM/
7PM/1AM, where 1AM belongs to the FOLLOWING day (standard meteorological-day grouping) - a blank
slot means that time had already passed by the moment of issuance. Native datum, same as this
project's live NWPS fetch (no NAVD88 offset applied here either).
"""
import json, re, datetime, urllib.request, urllib.error, time

PIL = 'RVFMLB'
SITES = {'harney': 'GENF1', 'monroe': 'SNFF1'}

def _fetch(url, timeout=20, attempts=3):
    last_exc = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'jesup-crest-model (research use)'})
            return urllib.request.urlopen(req, timeout=timeout).read().decode('utf-8', errors='replace')
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            last_exc = e
            if i < attempts - 1:
                time.sleep(1.5 * (i + 1))
    raise last_exc

def list_products(date, pil=PIL):
    """All PIL issuances on this UTC calendar date - [{'entered': iso, 'product_id': ...}, ...]."""
    url = f'https://mesonet.agron.iastate.edu/api/1/nws/afos/list.json?pil={pil}&date={date.isoformat()}'
    data = json.loads(_fetch(url))
    return data.get('data', [])

def fetch_text(product_id):
    url = f'https://mesonet.agron.iastate.edu/api/1/nwstext/{product_id}'
    return _fetch(url)

_ROW_RE = re.compile(r'^\.E(\d+)\s*:\s*(\d{2})(\d{2})\s*:\s*(.*)$')
# Two eras of the "current reading" line, both handled: "LATEST RIVER STAGE 12.8 FT AT 0730 AM EST
# ON NOV 22" (2022+, month-name date) and "LATEST STAGE 11.09 FT AT 830 PM EDT ON 0828" (2008/2017,
# no "RIVER", numeric MMDD date, 3-digit time allowed) - found by checking real bulletins across
# 18 years, not assumed from one format. "M FT M" (gauge offline at issuance time) deliberately
# doesn't match either pattern - returns no match, handled as "no anchor available" upstream.
_LATEST_RE_NAMED = r':LATEST (?:RIVER )?STAGE\s+([\d.]+)\s+FT AT\s+(\d{3,4})\s+(AM|PM)\s+E[SD]T ON\s+([A-Z]{3,})\s+(\d{1,2})'
_LATEST_RE_NUMERIC = r':LATEST (?:RIVER )?STAGE\s+([\d.]+)\s+FT AT\s+(\d{3,4})\s+(AM|PM)\s+E[SD]T ON\s+(\d{2})(\d{2})'

# The 4 forecast slots are printed under a LOCAL-time header (e.g. "7AM/1PM/7PM/1AM" in EST,
# "8AM/2PM/8PM/2AM" in EDT - confirmed these are the SAME four slots, just DST-shifted labels,
# checked directly: Milton 2024 (EDT) prints 8AM/2PM/8PM/2AM, 2026 (EST) prints 7AM/1PM/7PM/1AM,
# and both resolve to the identical UTC grid). Rather than parse the header's own varying labels,
# compute the UTC grid directly - robust across every era and DST state with no label parsing at
# all: slot 0/1/2 are the SAME calendar day at 12:00/18:00/00:00 UTC (00:00 being the start of the
# NEXT UTC day already), slot 3 is 06:00 UTC the day after that.
_UTC_HOUR_BY_SLOT = [12, 18, 0, 6]
_SLOT_DAY_OFFSET = [0, 0, 1, 1]  # slot 2 ("7/8PM") and slot 3 ("1/2AM") land on the next UTC date

def parse_site_block(text, site, issuance_year):
    """Returns [(datetime_utc_naive, value_ft), ...] for this site's river-forecast (HGIFFZZ)
    block, or [] if not present in this bulletin (a site occasionally drops out of an issuance).

    Line-by-line, not a single multi-line regex scan - an earlier version used one regex with
    `{1,4}` repeated capture across the whole block and silently dropped/misaligned rows: `\\s*`
    (which matches newlines by default) let the repeated group's greedy match wander across a row
    boundary, desynchronizing which `.E<n>` line `finditer` resumed from next. Caught by checking
    actual parsed output against the raw bulletin text directly, not assumed correct from the
    regex alone.

    Row alignment: every row has 4 logical slots (7AM/1PM/7PM/1AM-next-day), but a row with fewer
    than 4 real (slash-separated) values is ambiguous about WHICH slots are missing unless you
    know its position - the FIRST row of a bulletin is partial because earlier-in-the-day times
    already passed (missing slots are at the START, so real values right-align to the end); every
    OTHER partial row (always the LAST one, at the forecast horizon's edge) is partial because
    later times haven't been forecast yet (missing slots are at the END, so real values left-align
    from 7AM). Got this wrong in an earlier version (blindly right-aligned every row) and it
    silently mis-dated the single-value last row by a full day - caught by checking the parsed
    output against the raw text by hand, not assumed."""
    # HGIFF (2008/2017-era) vs HGIFFZZ (2022+) - confirmed both exist across real bulletins, not
    # assumed; "ZZ" made optional rather than two separate patterns.
    start_pat = re.compile(r'\.ER\s+' + re.escape(site) + r'\s+\d{4}\s+\w\s+DC\d{12}/\s*DH\d+/HGIFF(?:ZZ)?/DIH6')
    m = start_pat.search(text)
    if not m:
        return []
    rest = text[m.end():]
    lines = rest.split('\n')
    out = []
    row_lines = []
    for line in lines:
        rm = _ROW_RE.match(line)
        if rm is None:
            if line.strip().startswith('.') or line.strip().startswith(':'):
                if row_lines:  # hit the next block (QPF forecast, comments, etc.) - stop
                    break
                continue
            continue
        row_lines.append(rm)
    year, prev_month = issuance_year, None
    for i, rm in enumerate(row_lines):
        month, day = int(rm.group(2)), int(rm.group(3))
        # Rows run forward in time, so a month that DROPS (12 -> 01) means the horizon crossed New
        # Year; without this, January rows were dated in the ISSUANCE year (a year in the past).
        if prev_month is not None and month < prev_month:
            year += 1
        prev_month = month
        vals_str = rm.group(4)
        raw_slots = vals_str.split('/')[1:]  # [0] is whatever precedes the first '/', never real data
        raw_slots = [v.strip() for v in raw_slots]
        n = len(raw_slots)
        if n >= 4:
            slots = raw_slots[-4:]
        elif i == 0:
            slots = [''] * (4 - n) + raw_slots  # first row: missing = earlier times already passed
        else:
            slots = raw_slots + [''] * (4 - n)  # later row: missing = not forecast that far yet
        row_date = datetime.date(year, month, day)
        for slot_i, raw in enumerate(slots):
            raw = raw.strip()
            if not raw or raw.upper() == 'M':
                continue
            try:
                val = float(raw)
            except ValueError:
                continue
            slot_date = row_date + datetime.timedelta(days=_SLOT_DAY_OFFSET[slot_i])
            dt_utc = datetime.datetime.combine(slot_date, datetime.time(_UTC_HOUR_BY_SLOT[slot_i]))
            out.append((dt_utc, val))
    out.sort()
    return out

def _eastern_to_utc_naive(dt_local):
    """DST-aware Eastern->UTC, same convention used throughout this project's other files (e.g.
    build_social_graphic_image.to_eastern, inverted here). Only used for the anchor "current
    reading" timestamp (informational / date-keying) - the forecast grid itself is computed
    directly in UTC above, which is what actually needs to be era/DST-robust."""
    year = dt_local.year
    def nth_sunday(month, n):
        d = datetime.date(year, month, 1)
        first_sunday = d + datetime.timedelta(days=(6 - d.weekday()) % 7)
        return first_sunday + datetime.timedelta(weeks=n - 1)
    dst_start, dst_end = nth_sunday(3, 2), nth_sunday(11, 1)
    is_dst = dst_start <= dt_local.date() < dst_end
    return dt_local + datetime.timedelta(hours=4 if is_dst else 5)

def parse_latest_stage(text, site, issuance_year):
    """The bulletin's own printed 'current reading' for this site, right above its forecast block
    - used as the live anchor for computing this issuance's own bias correction, same role
    predict_jesup_crest.py's live_bias() plays for the current cycle. Handles both the 2022+ format
    ("LATEST RIVER STAGE 12.8 FT AT 0730 AM EST ON NOV 22", month-name date) and the 2008/2017-era
    one ("LATEST STAGE 11.09 FT AT 830 PM EDT ON 0828", no "RIVER", numeric MMDD date) - confirmed
    both exist across real bulletins spanning this project's full named-storm set, not assumed."""
    # HGIFF (2008/2017) vs HGIFFZZ (2022+) - same optional-ZZ fix as parse_site_block.
    pattern = re.compile(r'\.ER\s+' + re.escape(site) + r'\s+\d{4}\s+\w\s+DC\d{12}/\s*DH\d+/HGIFF(?:ZZ)?/DIH6')
    m = pattern.search(text)
    if not m:
        return None
    # Window capped at 500 chars back - plenty for this site's own ACTION/MINOR/MODERATE/MAJOR +
    # LATEST [RIVER] STAGE lines, but short enough to never reach back into the PREVIOUS site's own
    # section (which sits past its own forecast/QPF/comments block + a ':****' divider first) -
    # an earlier version searched unboundedly backward and could cross-contaminate sites when a
    # gap between sections was unusually short in some issuance.
    preceding = text[max(0, m.start() - 500):m.start()]

    named_matches = list(re.finditer(_LATEST_RE_NAMED, preceding))
    if named_matches:
        sm = named_matches[-1]
        val = float(sm.group(1))
        hhmm = sm.group(2).zfill(4)
        ampm = sm.group(3)
        month_name, day = sm.group(4), int(sm.group(5))
        hour, minute = int(hhmm[:-2]), int(hhmm[-2:])
        if ampm == 'PM' and hour != 12:
            hour += 12
        if ampm == 'AM' and hour == 12:
            hour = 0
        month = datetime.datetime.strptime(month_name[:3].title(), '%b').month
        dt_local = datetime.datetime(issuance_year, month, day, hour, minute)
        return _eastern_to_utc_naive(dt_local), val

    numeric_matches = list(re.finditer(_LATEST_RE_NUMERIC, preceding))
    if numeric_matches:
        sm = numeric_matches[-1]
        val = float(sm.group(1))
        hhmm = sm.group(2).zfill(4)
        ampm = sm.group(3)
        month, day = int(sm.group(4)), int(sm.group(5))
        hour, minute = int(hhmm[:-2]), int(hhmm[-2:])
        if ampm == 'PM' and hour != 12:
            hour += 12
        if ampm == 'AM' and hour == 12:
            hour = 0
        dt_local = datetime.datetime(issuance_year, month, day, hour, minute)
        return _eastern_to_utc_naive(dt_local), val

    return None  # e.g. "LATEST RIVER STAGE M FT M" - gauge offline at issuance time, not an error

def fetch_issuance(product_id, issuance_year):
    text = fetch_text(product_id)
    out = {'harney': parse_site_block(text, 'GENF1', issuance_year),
           'monroe': parse_site_block(text, 'SNFF1', issuance_year),
           'harney_now': parse_latest_stage(text, 'GENF1', issuance_year),
           'monroe_now': parse_latest_stage(text, 'SNFF1', issuance_year)}
    return out

def fetch_window(start_date, end_date):
    """All RVFMLB issuances (sorted, deduped by entered-time) between start_date and end_date
    (inclusive, UTC calendar dates)."""
    all_meta = []
    d = start_date
    while d <= end_date:
        items = list_products(d)
        all_meta.extend(items)
        d += datetime.timedelta(days=1)
    seen = set()
    results = []
    for item in sorted(all_meta, key=lambda x: x['entered']):
        pid = item['product_id']
        if pid in seen:
            continue
        seen.add(pid)
        issued = datetime.datetime.fromisoformat(item['entered'].replace('Z', '+00:00'))
        parsed = fetch_issuance(pid, issued.year)
        results.append({'issued_utc': issued.replace(tzinfo=None), 'product_id': pid, **parsed})
    return results

if __name__ == '__main__':
    import sys
    d = datetime.date(2026, 11, 22)
    items = list_products(d)
    print(f'{len(items)} RVFMLB issuances on {d}')
    for it in items:
        parsed = fetch_issuance(it['product_id'], d.year)
        print(f"  {it['entered']}: harney now={parsed['harney_now']}, {len(parsed['harney'])} harney pts, "
              f"monroe now={parsed['monroe_now']}, {len(parsed['monroe'])} monroe pts")
        if parsed['harney']:
            print('    harney sample:', parsed['harney'][:4])
