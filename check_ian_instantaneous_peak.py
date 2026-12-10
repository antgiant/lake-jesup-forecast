"""Find Ian's TRUE instantaneous peak from SJRWMD's raw telemetry (15-min, per the user's own
recollection), not the daily-aggregated value (8.74 ft) this project has used throughout.
Navigates the Zarr chunk store by binary-searching on timestamp."""
import urllib.request, json, struct, math, datetime
import data_store as ds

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

def _raw():
    tm = json.loads(sjrwmd_fetch('time/.zarray'))
    n_total = tm['shape'][0]
    chunk_size = tm['chunks'][0]
    n_chunks = (n_total + chunk_size - 1) // chunk_size
    print(f'total records: {n_total}, chunk size: {chunk_size}, total chunks: {n_chunks}')

    # calibrate: read chunk 0 and the last chunk to get start/end timestamps
    first_chunk = read_chunk(0)
    last_chunk_idx = (n_total - 1) // chunk_size
    last_chunk = read_chunk(last_chunk_idx)
    t_start = first_chunk[0][0]
    t_end = last_chunk[-1][0]
    print(f'first record: {datetime.datetime.fromtimestamp(t_start, datetime.timezone.utc)}')
    print(f'last record:  {datetime.datetime.fromtimestamp(t_end, datetime.timezone.utc)}')

    target = datetime.datetime(2022, 10, 8, tzinfo=datetime.timezone.utc).timestamp()
    frac = (target - t_start) / (t_end - t_start)
    est_chunk = int(frac * n_chunks)
    print(f'estimated chunk for 2022-10-08: {est_chunk} (of {n_chunks})')

    # search a window of chunks around the estimate, refine based on actual timestamps found
    lo, hi = max(0, est_chunk - 5), min(n_chunks - 1, est_chunk + 5)
    best_rows = []
    for c in range(lo, hi + 1):
        rows = read_chunk(c)
        if not rows: continue
        c_start = datetime.datetime.fromtimestamp(rows[0][0], datetime.timezone.utc)
        c_end = datetime.datetime.fromtimestamp(rows[-1][0], datetime.timezone.utc)
        print(f'  chunk {c}: {c_start} to {c_end}, n={len(rows)}')
        best_rows.extend(rows)
    return best_rows

# This fixed Oct 2022 window never changes - cached (cached_blob) so reruns of this one-off
# script don't re-download ~11 Zarr chunks every time.
best_rows = ds.cached_blob('ian_instantaneous_peak_chunks', _raw)

# find the window Oct 5-12 2022 and report the max
window_rows = [r for r in best_rows
               if datetime.datetime(2022,10,5,tzinfo=datetime.timezone.utc).timestamp() <= r[0]
               <= datetime.datetime(2022,10,12,tzinfo=datetime.timezone.utc).timestamp()]
if window_rows:
    valid = [r for r in window_rows if r[2] != 0 and math.isfinite(r[1])]
    peak = max(valid, key=lambda r: r[1])
    print(f'\nn={len(valid)} valid readings Oct 5-12, 2022')
    print(f'PEAK: {peak[1]:.3f} ft at {datetime.datetime.fromtimestamp(peak[0], datetime.timezone.utc)}')
    for r in sorted(valid, key=lambda r: -r[1])[:10]:
        print(f'  {datetime.datetime.fromtimestamp(r[0], datetime.timezone.utc)}  {r[1]:.3f} ft  quality={r[2]}')
else:
    print('\nNo rows found in Oct 5-12 2022 window - need to widen chunk search range')
