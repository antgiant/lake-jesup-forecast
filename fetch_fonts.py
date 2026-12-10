"""Download Barlow Condensed (Bold/ExtraBold) and Barlow (Regular/SemiBold) as actual TTF files
for PIL rendering - Google Fonts' CSS2 API serves WOFF2 to modern browser user-agents, but an
old/unrecognized UA (no woff2 support signaled) gets plain TTF links instead."""
import urllib.request, re, os

OLD_UA = 'Mozilla/5.0 (Linux; U; Android 2.2) AppleWebKit/533.1 (KHTML, like Gecko) Version/4.0 Mobile Safari/533.1'

FAMILIES = {
    'BarlowCondensed-Bold': 'Barlow+Condensed:wght@700',
    'BarlowCondensed-ExtraBold': 'Barlow+Condensed:wght@800',
    'Barlow-Regular': 'Barlow:wght@400',
    'Barlow-SemiBold': 'Barlow:wght@600',
}

os.makedirs('fonts', exist_ok=True)
for name, family in FAMILIES.items():
    out_path = f'fonts/{name}.ttf'
    if os.path.exists(out_path):
        print(name, 'already cached')
        continue
    css_url = f'https://fonts.googleapis.com/css2?family={family}&display=swap'
    req = urllib.request.Request(css_url, headers={'User-Agent': OLD_UA})
    css = urllib.request.urlopen(req, timeout=20).read().decode()
    m = re.search(r'url\((https://fonts\.gstatic\.com/[^)]+)\)', css)
    if not m:
        print(name, '-> no ttf url found, css head:', css[:300])
        continue
    font_url = m.group(1)
    data = urllib.request.urlopen(font_url, timeout=20).read()
    with open(out_path, 'wb') as f:
        f.write(data)
    print(name, '->', len(data), 'bytes from', font_url)
