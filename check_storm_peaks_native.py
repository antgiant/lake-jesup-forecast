"""
For each of the 5 historical storms this project validates against, find the TRUE peak at each
gauge's own NATIVE resolution - Jesup's SJRWMD telemetry (hourly - confirmed earlier this project
has no finer resolution for Jesup specifically, despite 15-min being available for Harney/Monroe),
and Harney/Monroe's USGS 15-minute instantaneous (iv) record. Compares against this project's own
STORM_PEAKS (SJRWMD-daily-aggregate-based) and the NWS/USGS LKJF1 AHPS gauge's independently
published historic crest record for the same dates, to quantify the apparent datum gap between
this project's Jesup number and the official NWS crest record.
"""
import urllib.request, json, struct, math, datetime
import data_store as ds

STORMS = [
    ('2008-09-01', 'TS Fay 2008'),
    ('2017-09-23', 'Irma 2017'),
    ('2022-10-07', 'Ian 2022'),
    ('2022-11-10', 'Nicole 2022'),
    ('2024-10-19', 'Milton 2024'),
]
# This project's own existing STORM_PEAKS (SJRWMD daily-aggregate based, from build_fan_chart_data.py)
PROJECT_PEAKS = {'TS Fay 2008': 7.52, 'Irma 2017': 7.00, 'Ian 2022': 8.74, 'Nicole 2022': 6.63, 'Milton 2024': 6.75}
# NWS/USGS LKJF1 AHPS gauge's own published historic crest record (api.water.noaa.gov/nwps/v1/gauges/LKJF1)
LKJF1_CRESTS = {'TS Fay 2008': 8.66, 'Irma 2017': 7.85, 'Ian 2022': 9.85, 'Nicole 2022': 7.53, 'Milton 2024': 7.79}

# ---------------------------------------------------------------------------
# SJRWMD Zarr navigation (Jesup, hourly native resolution)
# ---------------------------------------------------------------------------
BASE = 'https://mdp.sjrwmd.com/data/internet/timeseries/00141/SW_00141_LJESOV/Water_Level/Cmd_E/'

def sjrwmd_fetch(path):
    return ds._fetch_url(BASE + path, timeout=30)

def lz4(data, expected):
    out = bytearray(); i = 0
    while i < len(data):
        token = data[i]; i += 1
        literal = token >> 4
        if literal == 15:
            while True:
                n = data[i]; i += 1; literal += n
                if n != 255: break
        out.extend(data[i:i+literal]); i += literal
        if i == len(data): break
        offset = data[i] | data[i+1] << 8; i += 2
        if not offset or offset > len(out): raise ValueError('Invalid LZ4 offset')
        length = (token & 15) + 4
        if (token & 15) == 15:
            while True:
                n = data[i]; i += 1; length += n
                if n != 255: break
        for _ in range(length): out.append(out[-offset])
    if len(out) != expected: raise ValueError('Unexpected LZ4 block length')
    return out

def decompress(blob):
    version, codec_version, flags, typesize, nbytes, blocksize, cbytes = struct.unpack_from('<BBBBIII', blob)
    if version != 2 or flags != 33 or typesize not in (4, 8) or cbytes != len(blob):
        raise ValueError('Unsupported Blosc format')
    blocks = (nbytes + blocksize - 1) // blocksize
    result = bytearray()
    for block in range(blocks):
        pos = struct.unpack_from('<I', blob, 16 + block*4)[0]
        size = min(blocksize, nbytes - block*blocksize)
        streams = typesize if size == blocksize else 1
        part_size = size // streams
        shuffled = bytearray()
        for _ in range(streams):
            length = struct.unpack_from('<I', blob, pos)[0]; pos += 4
            data = blob[pos:pos+length]; pos += length
            shuffled.extend(data if length == part_size else lz4(data, part_size))
        unshuffled = bytearray(size)
        for byte in range(typesize):
            unshuffled[byte::typesize] = shuffled[byte*(size//typesize):(byte+1)*(size//typesize)]
        result.extend(unshuffled)
    return result

def read_chunk(chunk_idx):
    times = decompress(sjrwmd_fetch('time/' + str(chunk_idx)))
    values = decompress(sjrwmd_fetch('data/' + str(chunk_idx) + '.0'))
    n = len(times) // 4
    rows = []
    for i in range(n):
        t = struct.unpack_from('<i', times, i*4)[0]
        height, quality = struct.unpack_from('<dd', values, i*16)
        rows.append((t, height, quality))
    return rows

tm = json.loads(sjrwmd_fetch('time/.zarray'))
n_total = tm['shape'][0]
chunk_size = tm['chunks'][0]
n_chunks = (n_total + chunk_size - 1) // chunk_size
first_chunk = read_chunk(0)
last_chunk = read_chunk(n_chunks - 1)
t_start, t_end = first_chunk[0][0], last_chunk[-1][0]
print(f'SJRWMD Jesup telemetry covers {datetime.datetime.fromtimestamp(t_start, datetime.timezone.utc)} '
      f'to {datetime.datetime.fromtimestamp(t_end, datetime.timezone.utc)}\n')

def jesup_peak_native(date_str):
    """Zarr-chunk lookup for one storm's native-resolution peak - cached (cached_blob) since this
    fixed historical window never changes, and the un-cached version re-downloads ~11 chunks per
    call."""
    def _raw():
        target_dt = datetime.datetime.strptime(date_str, '%Y-%m-%d').replace(tzinfo=datetime.timezone.utc)
        target_ts = target_dt.timestamp()
        if target_ts < t_start:
            return None  # predates SJRWMD's telemetry archive
        frac = (target_ts - t_start) / (t_end - t_start)
        est_chunk = int(frac * n_chunks)
        lo, hi = max(0, est_chunk - 5), min(n_chunks - 1, est_chunk + 5)
        rows = []
        for c in range(lo, hi + 1):
            rows.extend(read_chunk(c))
        w0 = (target_dt - datetime.timedelta(days=3)).timestamp()
        w1 = (target_dt + datetime.timedelta(days=4)).timestamp()
        window = [r for r in rows if w0 <= r[0] <= w1 and r[2] != 0 and math.isfinite(r[1])]
        if not window:
            return None
        return list(max(window, key=lambda r: r[1]))
    return ds.cached_blob(f'jesup_peak_native_{date_str}', _raw)

# ---------------------------------------------------------------------------
# USGS 15-minute iv (Harney/Monroe native resolution)
# ---------------------------------------------------------------------------
def usgs_peak_native(site, date_str):
    target_dt = datetime.datetime.strptime(date_str, '%Y-%m-%d')
    start = (target_dt - datetime.timedelta(days=3)).strftime('%Y-%m-%d')
    end = (target_dt + datetime.timedelta(days=4)).strftime('%Y-%m-%d')
    url = f'https://waterservices.usgs.gov/nwis/iv/?sites={site}&parameterCd=00065&startDT={start}&endDT={end}&format=json'
    try:
        data = ds.cached_blob(f'usgs_peak_native_{site}_{date_str}',
                               lambda: json.loads(ds._fetch_url(url, timeout=30).decode()))
    except Exception as e:
        return None, str(e)
    ts_list = data.get('value', {}).get('timeSeries', [])
    if not ts_list:
        return None, 'no data (predates USGS iv archive for this site, or site offline)'
    vals = ts_list[0]['values'][0]['value']
    readings = []
    for v in vals:
        if v['value'] in (None, '', 'Ice', 'Eqp'):
            continue
        readings.append((v['dateTime'], float(v['value'])))
    if not readings:
        return None, 'empty series'
    peak = max(readings, key=lambda r: r[1])
    return peak, None

# ---------------------------------------------------------------------------
print(f'{"Storm":<16}{"Jesup(native,hourly)":>22}{"Project STORM_PEAKS":>21}{"LKJF1/NWS crest":>17}{"Harney(15min)":>15}{"Monroe(15min)":>15}')
for date_str, label in STORMS:
    jp = jesup_peak_native(date_str)
    jesup_str = f'{jp[1]:.3f}@{datetime.datetime.fromtimestamp(jp[0], datetime.timezone.utc).strftime("%m/%d %H:%M")}' if jp else 'n/a (predates archive)'
    h_peak, h_err = usgs_peak_native('02234000', date_str)
    m_peak, m_err = usgs_peak_native('02234500', date_str)
    h_str = f'{h_peak[1]:.2f}' if h_peak else f'ERR:{h_err}'
    m_str = f'{m_peak[1]:.2f}' if m_peak else f'ERR:{m_err}'
    print(f'{label:<16}{jesup_str:>22}{PROJECT_PEAKS[label]:>21.2f}{LKJF1_CRESTS[label]:>17.2f}{h_str:>15}{m_str:>15}')

print()
print('LKJF1 - STORM_PEAKS offset per storm (apparent datum gap):')
for date_str, label in STORMS:
    print(f'  {label}: {LKJF1_CRESTS[label] - PROJECT_PEAKS[label]:+.2f} ft')
