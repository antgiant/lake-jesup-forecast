"""
Parse NOAA's HEFS short-range probabilistic PNG chart into numeric (date, p05, median, p95)
points - the only place real NWS-specific forecast uncertainty exists for these gauges (verified
exhaustively against NWS's own OpenAPI spec: no numeric probabilistic/ensemble endpoint exists
for GENF1/SNFF1's AHPS-style forecast, and the National Water Model's ensemble series is empty
for this basin's reach).

Calibration strategy (no OCR needed - uses only fixed, independently-known reference points):
  Y-axis: the gauge's own flood-category stage thresholds (major/moderate/minor, already fetched
          from the regular NWPS gauges API) are drawn as uniquely-colored horizontal reference
          lines (red=moderate, magenta=major, orange=minor) at KNOWN values - these anchor the
          scale directly; gridline spacing (detected independently) cross-checks it. The NWPS
          gauges API's thresholds (and therefore this whole chart's y-axis) are in NAVD88 - NOT
          the "native"/local-gauge-datum stage the legacy RVF text bulletins use (confirmed
          directly: parsed HEFS values land within ~0.3 ft of real NAVD88 data but ~1.3-1.6 ft off
          real "native" data, matching HARNEY_NAVD88_OFFSET/MONROE_NAVD88_OFFSET almost exactly -
          a wrong "native" assumption here previously caused check_matches_reality to needlessly
          reject good charts, and caused a real, visible offset in build_correction_charts.py's
          PNG overlay). Every value this module returns (fetch_hefs_points, interp_hefs, etc.) is
          NAVD88 - callers should never add/subtract a NAVD88 offset to/from them.
  X-axis: the "Observed" (cyan) / "Days 1-3" (white) / "Days 4-10" (gray) background shading
          transitions mark fixed day offsets (issue time, issue+3d) from the chart's own true
          runtime - preferably read directly off the chart's own printed "Model runtime: ..."
          caption via real OCR (read_model_runtime, below, via pytesseract/Tesseract), since the
          forecast API's issuedTime can't be trusted to match the HEFS chart's own, separate
          generation time (found off by ~9 hours to 4 days at different points this project has
          checked) - falls back to that assumed issuedTime only when OCR itself isn't available on
          this machine (no pip/Tesseract - the a-Shell/iOS deployment, by design) or fails outright.

This is fundamentally fragile (NOAA could change the chart's layout, colors, or dimensions at
any time without notice) - every assumption is checked, and ANY failure raises ParseError rather
than silently returning wrong numbers, so a caller can catch it and fall back cleanly.
"""
import urllib.request, struct, zlib, datetime, json, os, re

class ParseError(Exception):
    pass

# ---------------------------------------------------------------------------
# Minimal PNG decoder (zlib only, no PIL)
# ---------------------------------------------------------------------------
def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc: return a
    if pb <= pc: return b
    return c

def decode_png(data):
    if data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ParseError('not a PNG file')
    pos = 8
    width = height = bitdepth = colortype = None
    idat = bytearray()
    while pos < len(data):
        length = struct.unpack('>I', data[pos:pos+4])[0]
        ctype = data[pos+4:pos+8]
        chunk = data[pos+8:pos+8+length]
        if ctype == b'IHDR':
            width, height, bitdepth, colortype = struct.unpack('>IIBB', chunk[:10])
        elif ctype == b'IDAT':
            idat.extend(chunk)
        elif ctype == b'IEND':
            break
        pos += 8 + length + 4
    if colortype == 6: channels = 4
    elif colortype == 2: channels = 3
    else: raise ParseError(f'unsupported PNG colortype {colortype} (expected RGB/RGBA)')
    if bitdepth != 8:
        raise ParseError(f'unsupported PNG bit depth {bitdepth} (expected 8)')
    raw = zlib.decompress(bytes(idat))
    bpp = channels
    stride = width * bpp
    rows = []
    prev = bytearray(stride)
    i = 0
    for _ in range(height):
        ft = raw[i]; i += 1
        line = bytearray(raw[i:i+stride]); i += stride
        if ft == 1:
            for x in range(bpp, stride): line[x] = (line[x] + line[x-bpp]) & 0xFF
        elif ft == 2:
            for x in range(stride): line[x] = (line[x] + prev[x]) & 0xFF
        elif ft == 3:
            for x in range(stride):
                a = line[x-bpp] if x >= bpp else 0
                line[x] = (line[x] + (a + prev[x]) // 2) & 0xFF
        elif ft == 4:
            for x in range(stride):
                a = line[x-bpp] if x >= bpp else 0
                c = prev[x-bpp] if x >= bpp else 0
                line[x] = (line[x] + _paeth(a, prev[x], c)) & 0xFF
        rows.append(line)
        prev = line
    pixels = []
    for line in rows:
        row = []
        for x in range(width):
            o = x * bpp
            row.append((line[o], line[o+1], line[o+2]))
        pixels.append(row)
    return width, height, pixels

# ---------------------------------------------------------------------------
# Color classification
# ---------------------------------------------------------------------------
BG_COLORS = [(255, 255, 255), (240, 240, 240), (237, 254, 254)]
FLOOD_LINE_COLORS = {
    'major': (201, 38, 201), 'moderate': (242, 38, 38),
    'minor': (242, 160, 79), 'action': (242, 203, 38),
}
MEDIAN_COLOR = (109, 109, 254)  # the saturated blue-purple line, sampled directly off the chart

def _close(c, t, tol):
    return all(abs(c[i] - t[i]) <= tol for i in range(3))

def _is_background(c):
    return any(_close(c, bg, 4) for bg in BG_COLORS)

def _is_gridline_gray(c):
    r, g, b = c
    return abs(r - g) <= 3 and abs(g - b) <= 3 and 160 <= r <= 235

def _is_flood_line(c):
    return any(_close(c, t, 20) for t in FLOOD_LINE_COLORS.values())

def _find_reference_line_colors(pixels, x0, x1, y0, y1):
    """Any row-spanning run of a single solid color covering most of the plot width is a
    reference line (a flood-category threshold, including ones NOT in our known 3 - e.g. an
    "Action stage" line this project doesn't otherwise track) rather than forecast-band data,
    since band fill colors shift continuously with lead time and never hold flat across most of
    the width. These get excluded from band-color classification so they can't masquerade as a
    percentile edge."""
    width = x1 - x0
    colors = []
    for y in range(y0, y1 + 1):
        row = pixels[y][x0:x1]
        best_color, best_run = None, 0
        i = 0
        while i < len(row):
            j = i
            while j < len(row) and _close(row[j], row[i], 10):
                j += 1
            if j - i > best_run:
                best_run, best_color = j - i, row[i]
            i = j
        if best_run > 0.5 * width and not _is_background(best_color) and not _is_gridline_gray(best_color):
            colors.append(best_color)
    return colors

def _is_band_color(c, exclude_colors=()):
    if _is_background(c) or _is_gridline_gray(c) or _is_flood_line(c):
        return False
    if any(_close(c, ec, 20) for ec in exclude_colors):
        return False
    r, g, b = c
    return (max(r, g, b) - min(r, g, b)) > 12  # has real chroma, not near-grayscale

def _is_median_color(c):
    return _close(c, MEDIAN_COLOR, 25)

# ---------------------------------------------------------------------------
# Calibration
# ---------------------------------------------------------------------------
def _find_flood_line_rows(pixels, flood_categories):
    """Returns {category_name: pixel_row} for whichever flood lines are present and match a
    known color, by finding the longest horizontal run of each flood-line color."""
    h = len(pixels)
    found = {}
    for name, color in FLOOD_LINE_COLORS.items():
        if name not in flood_categories:
            continue
        best_row, best_run = None, 0
        for y in range(h):
            run = cur = 0
            for c in pixels[y]:
                if _close(c, color, 15):
                    cur += 1; run = max(run, cur)
                else:
                    cur = 0
            if run > best_run:
                best_run, best_row = run, y
        if best_run > 200:  # must span a meaningful fraction of the plot width
            found[name] = best_row
    return found

def _calibrate_y(pixels, flood_categories):
    rows = _find_flood_line_rows(pixels, flood_categories)
    if len(rows) < 2:
        raise ParseError(f'found only {len(rows)} flood-category reference lines, need >=2 to calibrate y-axis')
    # least-squares line through (y, value) for every reference line found - more robust than
    # trusting any single pair, and lets 3-4 known lines (major/moderate/minor/action) cross-check
    pts = [(rows[n], flood_categories[n]) for n in rows]
    n = len(pts)
    mean_y = sum(y for y, v in pts) / n
    mean_v = sum(v for y, v in pts) / n
    num = sum((y - mean_y) * (v - mean_v) for y, v in pts)
    den = sum((y - mean_y) ** 2 for y, v in pts)
    if den == 0:
        raise ParseError('flood-category reference lines overlap in pixel space - bad calibration')
    slope = num / den  # ft per pixel (negative: value decreases as y increases)
    intercept = mean_v - slope * mean_y
    px_per_ft = -1.0 / slope if slope != 0 else None
    if not px_per_ft or not (20 < abs(px_per_ft) < 300):
        raise ParseError(f'implausible y-axis scale ({px_per_ft} px/ft) - calibration likely wrong')
    # sanity check: every reference line should sit within half a foot of its fitted position
    for n_name, y in rows.items():
        fitted = slope * y + intercept
        if abs(fitted - flood_categories[n_name]) > 0.5:
            raise ParseError(f'reference line "{n_name}" is {abs(fitted - flood_categories[n_name]):.2f}ft off the fitted y-axis - calibration unreliable')

    def y_to_val(y):
        return slope * y + intercept
    return y_to_val

def _find_plot_y_bounds(pixels, x0, x1):
    """The plot interior's vertical extent is bounded by its own gridlines (long horizontal runs
    of the gridline-gray color) - more robust than detecting the axis border or background
    shading directly, since those get confused by the chart's OTHER thin colored reference lines
    (flood categories beyond the ones used for y-calibration, e.g. an "Action stage" line) and by
    sparse axis-label text that doesn't suppress a background-fraction heuristic. A small padding
    beyond the outermost gridline allows headroom for data that exceeds the gridded range."""
    h = len(pixels)
    width = x1 - x0
    gridline_rows = []
    for y in range(h):
        row = pixels[y][x0:x1]
        count = sum(1 for c in row if _is_gridline_gray(c))
        if count > 0.5 * width:
            gridline_rows.append(y)
    if len(gridline_rows) < 3:
        raise ParseError(f'found only {len(gridline_rows)} gridlines - cannot bound plot area reliably')
    pad = 50
    return max(0, min(gridline_rows) - pad), min(h - 1, max(gridline_rows) + pad)

def _calibrate_x(pixels, issued_time):
    """Finds the Observed(cyan)->white and white->Days4-10(gray) transitions on a background-
    only row (scans a few candidate rows in case one is obscured by data)."""
    w = len(pixels[0])
    for y in range(165, 185):
        row = pixels[y]
        labels = []
        for c in row:
            if _close(c, (237, 254, 254), 4): labels.append('O')
            elif _close(c, (240, 240, 240), 4): labels.append('G')
            elif _close(c, (255, 255, 255), 4): labels.append('W')
            else: labels.append('?')
        transitions = []
        prev = labels[0]
        for x in range(1, w):
            if labels[x] != prev and labels[x] != '?':
                transitions.append((x, prev, labels[x]))
                prev = labels[x]
        ow = [t for t in transitions if t[1] == 'O' and t[2] == 'W']
        wg = [t for t in transitions if t[1] == 'W' and t[2] == 'G']
        gw = [t for t in transitions if t[1] == 'G' and t[2] == 'W']
        o_positions = [x for x, lab in enumerate(labels) if lab == 'O']
        if ow and wg and gw and o_positions:
            x_plot_left = o_positions[0]
            x_issue = ow[0][0]
            x_day3 = wg[0][0]
            x_plot_right = next((t[0] for t in gw if t[0] > x_day3), None)
            if x_plot_right is None or not (x_plot_left < x_issue < x_day3 < x_plot_right):
                continue
            px_per_day = (x_day3 - x_issue) / 3.0
            if not (10 < px_per_day < 500):
                continue

            def x_to_date(x):
                return issued_time + datetime.timedelta(days=(x - x_issue) / px_per_day)
            return x_to_date, x_plot_left, x_plot_right
    raise ParseError('could not find Observed/Days1-3/Days4-10 background transitions to calibrate x-axis')

# ---------------------------------------------------------------------------
# Reading the chart's own printed "Model runtime" caption (real OCR)
# ---------------------------------------------------------------------------
def _runtime_dark(c):
    r, g, b = c
    return r < 150 and g < 150 and b < 150

_MONTH_NUM = {'Jan': 1, 'Feb': 2, 'Mar': 3, 'Apr': 4, 'May': 5, 'Jun': 6,
              'Jul': 7, 'Aug': 8, 'Sep': 9, 'Oct': 10, 'Nov': 11, 'Dec': 12}

_RUNTIME_RE = re.compile(
    r'Model\s+runtime:?\s*(\d{1,2}:\d{2})\s*([AP]\.?M\.?)\s*(E[SD]T)\s*([A-Za-z]{3,})\s*(\d{1,2})\W*(\d{4})',
    re.IGNORECASE)

_TESSERACT_CANDIDATES = [
    os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'), 'Tesseract-OCR', 'tesseract.exe'),
    os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Tesseract-OCR', 'tesseract.exe'),
    os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Tesseract-OCR', 'tesseract.exe'),
]

def _load_pytesseract():
    """Lazy, optional import - this project's hard rule (see flood_alert.py's a-Shell setup notes)
    is that hefs_parse.py must still import and work with ZERO pip packages, since it's one of the
    handful of files copied onto a-Shell/iOS for the live alert Shortcut, which has no Tesseract and
    never will. Returns the module with tesseract_cmd pointed at a real local install if it isn't
    already resolvable on PATH, or raises ImportError/OSError - callers treat either exactly like
    any other "can't read this yet" ParseError case, so a-Shell's behavior is completely unchanged
    from before this function existed: same fallback to the assumed issued_time, just via a
    different trigger (import failure instead of an unrecognized token)."""
    import pytesseract
    import shutil
    if shutil.which('tesseract'):
        return pytesseract
    for c in _TESSERACT_CANDIDATES:
        if c and os.path.exists(c):
            pytesseract.pytesseract.tesseract_cmd = c
            return pytesseract
    raise OSError('pytesseract is installed but no tesseract executable was found on PATH or in the '
                   'usual Windows install locations')

def read_model_runtime(pixels):
    """Reads the HEFS chart's own printed "Model runtime: HH:MM AM/PM TZS Mon DD YYYY" caption
    (bottom-right corner) via real OCR (Tesseract, through pytesseract), instead of trusting the
    externally-supplied issuedTime normally used to anchor the x-axis (_calibrate_x) - this project
    found repeatedly that a HEFS chart's real generation time can differ from that assumption by
    anywhere from ~9 hours to 4 days, which silently shifts every extracted date even though the
    pixel math itself "succeeds" (see hefs_parse.py's module docstring and check_matches_reality).

    SUPERSEDES an earlier exact-bitmap-template-matching version of this function: that approach
    required every distinct day-of-month/month/time-of-day token to be hand-added to a committed
    template library before it could be read, and silently fell back to the (possibly wrong)
    assumed issuedTime whenever a genuinely new token showed up - which is exactly what happened
    the first time this project's templates hadn't yet seen day-of-month 25, reintroducing the very
    misalignment this function exists to prevent. Real OCR has no such gap: it reads whatever the
    caption actually says, not just tokens seen before.

    Requires pytesseract + a local Tesseract install, NOT available in the a-Shell/iOS deployment
    (pure-stdlib by design - see flood_alert.py's a-Shell setup notes) - raises ParseError
    immediately there, same as any other "can't read this yet" case, so a-Shell's behavior is
    unchanged from before this function existed. Desktop runs (where Tesseract is installed) get
    the real anchor instead of ever falling back silently.

    Returns an aware UTC datetime, or raises ParseError.
    """
    try:
        pytesseract = _load_pytesseract()
        from PIL import Image
    except (ImportError, OSError) as e:
        raise ParseError(f'OCR unavailable on this machine ({e}) - falling back to the assumed issuance')

    h = len(pixels)
    w = len(pixels[0])
    y_lo = max(0, h - 60)
    dark_rows = [y for y in range(y_lo, h) if any(_runtime_dark(pixels[y][x]) for x in range(w // 2, w))]
    if not dark_rows:
        raise ParseError('could not find the "Model runtime" caption text')
    bands = []
    band_start = prev = dark_rows[0]
    for y in dark_rows[1:]:
        if y - prev > 2:
            bands.append((band_start, prev + 1))
            band_start = y
        prev = y
    bands.append((band_start, prev + 1))
    y0, y1 = bands[0]  # the first (topmost) text band - "Model runtime: ...", above the
                        # "Southeast River Forecast Center" line below it

    # Crop just the caption's own small region (bottom-right quadrant, this text band's rows, plus
    # a little padding) and upscale it - small source text at native resolution is exactly the case
    # Tesseract is least reliable on, and this caption is only ever a few dozen pixels tall.
    pad = 4
    cy0, cy1 = max(0, y0 - pad), min(h, y1 + pad)
    cx0, cx1 = w // 2, w
    crop = Image.new('RGB', (cx1 - cx0, cy1 - cy0))
    crop.putdata([pixels[y][x] for y in range(cy0, cy1) for x in range(cx0, cx1)])
    scale = 4
    crop = crop.resize((crop.width * scale, crop.height * scale), Image.LANCZOS)

    text = pytesseract.image_to_string(crop, config='--psm 7').strip()
    m = _RUNTIME_RE.search(text)
    if not m:
        raise ParseError(f'could not parse OCR\'d runtime caption text ({text!r}) - layout may have changed')
    hhmm, ampm, tz, month, day, year = m.groups()
    ampm = ampm.replace('.', '').upper()
    tz = tz.upper()
    month = month[:3].title()

    try:
        hh, mm = (int(part) for part in hhmm.split(':'))
        if ampm == 'PM' and hh != 12:
            hh += 12
        elif ampm == 'AM' and hh == 12:
            hh = 0
        local_dt = datetime.datetime(int(year), _MONTH_NUM[month], int(day), hh, mm)
    except (KeyError, ValueError) as e:
        raise ParseError(f'could not parse runtime caption tokens ({hhmm!r} {ampm!r} {month!r} {day!r} {year!r}): {e}')

    if tz not in ('EST', 'EDT'):
        raise ParseError(f'unrecognized runtime caption timezone {tz!r}')
    offset_hours = -5 if tz == 'EST' else -4
    return (local_dt - datetime.timedelta(hours=offset_hours)).replace(tzinfo=datetime.timezone.utc)

def fetch_flood_categories(lid, timeout=20):
    """Pulls this gauge's own major/moderate/minor/action stage thresholds (ft) from the
    regular NWPS gauges API - these are what calibrate the HEFS chart's y-axis, and fetching
    them live (rather than hardcoding) means a gauge's thresholds changing doesn't silently
    break the pixel-to-value mapping."""
    url = f'https://api.water.noaa.gov/nwps/v1/gauges/{lid}'
    req = urllib.request.Request(url, headers={'User-Agent': 'jesup-crest-model (research use)'})
    try:
        data = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    except Exception as e:
        raise ParseError(f'failed to fetch flood categories for {lid}: {e}')
    cats = data.get('flood', {}).get('categories', {})
    out = {}
    for name in ('major', 'moderate', 'minor', 'action'):
        stage = cats.get(name, {}).get('stage')
        if isinstance(stage, (int, float)) and stage > -9999:
            out[name] = float(stage)
    if len(out) < 2:
        raise ParseError(f'gauge {lid} has fewer than 2 usable flood-category stages')
    return out

# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
def hefs_points_from_pixels(w, h, px, flood_categories, issued_time):
    """The pixel-decoding half of fetch_hefs_points, split out so a caller who already has a
    decoded chart in hand (render_png_overlay, working from an ARCHIVED PNG - no live fetch
    wanted) can extract the same (date, p05, median, p95) points and run the same
    check_matches_reality sanity check fetch_hefs_points always has, instead of trusting an old
    chart's background rendering unconditionally. Returns a list of (date, p05, median, p95)
    tuples, one per forecast day, or raises ParseError if anything about the chart doesn't match
    expectations. flood_categories is a dict like {'major': 10.0, 'moderate': 9.0, 'minor': 8.0}
    (ft) - at least 2 needed."""
    if w < 500 or h < 400:
        raise ParseError(f'unexpected chart dimensions {w}x{h}')

    # Prefer the chart's own printed runtime (read_model_runtime) over the externally-supplied
    # issued_time to anchor the x-axis - falls back to issued_time exactly as before when OCR isn't
    # available or fails (see read_model_runtime's docstring).
    try:
        anchor_time = read_model_runtime(px)
    except ParseError:
        anchor_time = issued_time

    y_to_val = _calibrate_y(px, flood_categories)
    x_to_date, x0, x1 = _calibrate_x(px, anchor_time)
    y0, y1 = _find_plot_y_bounds(px, x0, x1)
    ref_colors = _find_reference_line_colors(px, x0, x1, y0, y1)

    points = []
    for x in range(x0, x1, 3):  # every 3rd column is plenty of resolution for a 10-day forecast
        d = x_to_date(x)
        if d < anchor_time:
            continue  # observed (historical) region - no forecast uncertainty to extract
        band_ys = [y for y in range(y0, y1 + 1) if _is_band_color(px[y][x], ref_colors)]
        median_ys = [y for y in range(y0, y1 + 1) if _is_median_color(px[y][x])]
        if not band_ys:
            continue
        p95 = y_to_val(min(band_ys))
        p05 = y_to_val(max(band_ys))
        median = y_to_val(sum(median_ys) / len(median_ys)) if median_ys else (p95 + p05) / 2
        if not (p05 <= median <= p95 + 1e-6):
            continue  # inconsistent triple (likely a stray pixel) - skip rather than trust it
        points.append((d, round(p05, 3), round(median, 3), round(p95, 3)))

    if len(points) < 5:
        raise ParseError(f'only found {len(points)} forecast columns with band data - chart may be empty or miscalibrated')
    return points

def fetch_hefs_points(lid, flood_categories, issued_time, timeout=20):
    """Returns a list of (date, p05, median, p95) tuples, one per forecast day, or raises
    ParseError if anything about the chart doesn't match expectations. flood_categories is a
    dict like {'major': 10.0, 'moderate': 9.0, 'minor': 8.0} (ft) - at least 2 needed."""
    url = f'https://water.noaa.gov/resources/probabilistic/short_term/{lid}.shortrange.hefs.png'
    req = urllib.request.Request(url, headers={'User-Agent': 'jesup-crest-model (research use)'})
    try:
        data = urllib.request.urlopen(req, timeout=timeout).read()
    except Exception as e:
        raise ParseError(f'failed to fetch HEFS chart: {e}')

    w, h, px = decode_png(data)
    return hefs_points_from_pixels(w, h, px, flood_categories, issued_time)

def interp_hefs(points, target_dt):
    """Linear interpolation of (p05, median, p95) at target_dt from fetch_hefs_points' output.
    Raises ParseError if target_dt falls outside the chart's own forecast range."""
    if not points:
        raise ParseError('no HEFS points to interpolate')
    if target_dt < points[0][0] or target_dt > points[-1][0]:
        raise ParseError(f'{target_dt} outside HEFS chart range [{points[0][0]}, {points[-1][0]}]')
    for (d0, p05_0, med_0, p95_0), (d1, p05_1, med_1, p95_1) in zip(points, points[1:]):
        if d0 <= target_dt <= d1:
            span = (d1 - d0).total_seconds()
            frac = 0.0 if span == 0 else (target_dt - d0).total_seconds() / span
            return (p05_0 + frac * (p05_1 - p05_0),
                    med_0 + frac * (med_1 - med_0),
                    p95_0 + frac * (p95_1 - p95_0))
    raise ParseError(f'could not interpolate {target_dt}')

def check_matches_reality(points, now_dt, live_value, max_slack=0.5):
    """Sanity-check a parsed HEFS series against a known-good LIVE reading (NAVD88 - same as the
    chart; see this module's own docstring for how that was confirmed) - catches a chart whose
    real generation time doesn't match the `issued_time` it
    was calibrated against. _calibrate_x has no way to discover a chart's true runtime from pixels
    alone - it just anchors every extracted date to whatever `issued_time` the caller supplies, so
    if that's stale or otherwise wrong, EVERY date comes out silently, confidently wrong even
    though the pixel math itself "succeeds" (found 2026-11-24: a stale cached PNG, and separately
    a live-fetched chart paired with an assumed issuance time that didn't match its actual
    generation time, each parsed without error but to the wrong calendar dates).

    The chart's near-zero-lead region should be almost exactly today's live reading - there's
    essentially no time for a real forecast miss to accumulate there. Interpolates at `now_dt`
    (clamped to the series' own start, so a few-hour minimum lead doesn't itself trip this) and
    requires the live value to land within the chart's own band plus `max_slack` ft of headroom -
    generous enough to absorb genuine short-lead wobble (real hourly-scale rises seen during this
    event), but far smaller than the multi-tenths-to-whole-foot gaps a mismatched runtime produces.
    Raises ParseError (same as every other calibration failure here) rather than silently handing
    back a confidently-wrong band - callers should fall back to the model-based uncertainty curve.
    """
    target = max(now_dt, points[0][0])
    p05, median, p95 = interp_hefs(points, target)
    lo, hi = p05 - max_slack, p95 + max_slack
    if not (lo <= live_value <= hi):
        raise ParseError(
            f'live reading ({live_value:.2f}) falls outside this HEFS chart\'s own near-term band '
            f'({p05:.2f}-{p95:.2f} ft, +/-{max_slack} ft slack) at {target.isoformat()} - the '
            f'chart was likely generated at a different time than assumed for calibration')
