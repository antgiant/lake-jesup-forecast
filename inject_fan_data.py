"""Splice fan_chart_data.json into fan_chart_artifact.html's `const DATA = {...};` block.
Must find the MATCHING closing '\\n};\\n', not the first newline after 'const DATA = ' - that
first newline lands right after the opening '{' in pretty-printed JSON and corrupts the file
(documented gotcha in AGENTS.md)."""
import datetime, json, os, re

# Both the template/current page and the data it's spliced from live in the sibling dashboard/
# checkout (not this forecast/ repo) - anchored to this script's own location so it works
# regardless of invocation directory.
DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dashboard')
html_path = os.path.join(DASHBOARD_DIR, 'fan_chart_artifact.html')

html = open(html_path, encoding='utf-8').read()
data = json.load(open(os.path.join(DASHBOARD_DIR, 'fan_chart_data.json')))

marker = 'const DATA = '
start = html.index(marker) + len(marker)
close_idx = html.index('\n};\n', start)
end = close_idx + 2  # just past the closing '}', before ';\n'
new_json = json.dumps(data, indent=1)
html = html[:start] + new_json + html[end:]

# SJRWMD's MyDistrictData viewer for Jesup (station 43103) takes ABSOLUTE from/to timestamps, not
# a relative "trailing N days" range - baked in here at GENERATION time (this script runs once per
# cycle, same as everything else on this page), not computed client-side at page-load. That matters
# for a reason beyond simplicity: this same fan_chart_artifact.html is what gets archived verbatim
# into archive/<date>/index.html each day (see email_social_card.py's _update_archive_and_get_links)
# - a client-side "now" would make EVERY historical archived snapshot show TODAY's current 7-day
# window instead of the window that was actually relevant on the day it was archived, silently
# corrupting the archive's own "what did this look like back then" purpose. Baking it in here keeps
# this link consistent with every other number on the page, which is already frozen at generation
# time the same way. Same DST-aware Eastern conversion/format convention as email_social_card.py's
# own _jesup_sjrwmd_url() - small independent copy, not imported, per this project's convention.
def _to_eastern(dt_utc):
    year = dt_utc.year
    def nth_sunday(month, n):
        d = datetime.date(year, month, 1)
        first_sunday = d + datetime.timedelta(days=(6 - d.weekday()) % 7)
        return first_sunday + datetime.timedelta(weeks=n - 1)
    dst_start, dst_end = nth_sunday(3, 2), nth_sunday(11, 1)
    is_dst = dst_start <= dt_utc.date() < dst_end
    return dt_utc + datetime.timedelta(hours=-4 if is_dst else -5)

_now = _to_eastern(datetime.datetime.now(datetime.timezone.utc))
_start = _now - datetime.timedelta(days=7)
_fmt = lambda dt: dt.strftime('%Y%m%dT%H%M%S')
jesup_url = (f'https://mdp.sjrwmd.com/general?from={_fmt(_start)}&amp;to={_fmt(_now)}'
             f'&amp;stationId=43103#Water_Level')
html, n = re.subn(r'(class="jesup-sjrwmd-link" href=")[^"]*(")', rf'\1{jesup_url}\2', html)
if n:
    print(f'updated {n} jesup-sjrwmd-link href(s) with a fresh 7-day window')

open(html_path, 'w', encoding='utf-8').write(html)
print('injected', len(new_json), 'bytes of DATA')
