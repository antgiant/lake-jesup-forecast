"""Wide (1200x630, ~1.91:1) share-preview card for link unfurls (Open Graph / Twitter large image).
The tall social_graphic.png gets cropped by X/Facebook; this one is built to fit. Same data
(social_graphic_data.json), fonts and palette as build_social_graphic_image.py, trimmed to: current level
(or projected peak while rising), trend, peak so far, flood-stage line, and a compact forecast chart.

Usage: python build_social_share_card.py [out_path]     (default: ../dashboard/social_share_wide.png)
"""
import datetime, json, os, sys
import chart_markers as cm
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.join(HERE, '..', 'dashboard')
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(DASH, 'social_share_wide.png')

data = json.load(open(os.path.join(DASH, 'social_graphic_data.json')))
try:
    fo = json.load(open(os.path.join(DASH, 'fan_chart_data.json'))).get('flood_outlook')
except Exception:
    fo = None
pts = data['points']
model = data.get('active_model', 'personal2')
fc = sorted([p for p in pts if p['source'] == model], key=lambda p: p['days_ahead'])
obs = sorted([p for p in pts if p['source'] == 'observed'], key=lambda p: p['days_ahead'])
now_pt = obs[-1]
MODEL_LABEL = {'nws': 'NWS', 'personal2': 'Wooley model'}[model]

def parse(s): return datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))
def east(dt):
    try:
        import zoneinfo; return dt.astimezone(zoneinfo.ZoneInfo('America/New_York'))
    except Exception:
        return dt - datetime.timedelta(hours=5)
def ft_in(v):
    f, i = divmod(round(v * 12), 12); return f'{f} FT {i} IN'
def when(dt):
    d = east(dt); h = d.hour % 12 or 12
    return f"{d.strftime('%a')} {d.month}/{d.day} @ {h}{'' if d.minute == 0 else f':{d.minute:02d}'} {'pm' if d.hour >= 12 else 'am'}"

# ---- headline logic (mirrors the tall card) ----
EPS = 0.02
obs_in = round(now_pt['median'] * 12)
peak = data['true_peak']; peak_in = round(peak['median'] * 12)
future_peak = max(fc, key=lambda p: p['median']) if fc else None
rise_remaining = (future_peak['median'] - now_pt['median']) if future_peak else -1.0
past_peak = peak['source'] == 'observed' or rise_remaining <= EPS
anchor = parse(now_pt['date'])
near = [p for p in fc if parse(p['date']) >= anchor + datetime.timedelta(hours=18)]
receding = bool(near) and round(near[0]['median'] * 12) < obs_in
if past_peak:
    hero_label = 'CURRENT LEVEL' + (' (ESTIMATED)' if now_pt.get('estimated') else '')
    hero_total, hero_when = obs_in, f'As of {when(anchor)}'
    sub1_label, sub1_val = 'PEAK SO FAR' + (' (ESTIMATED)' if peak.get('estimated') else ''), ft_in(peak['median'])
else:
    hero_label = f'PROJECTED PEAK ({MODEL_LABEL.upper()})'
    hero_total, hero_when = round(future_peak['median'] * 12), f'Around {when(parse(future_peak["date"]))}'
    sub1_label, sub1_val = 'CURRENT LEVEL', ft_in(now_pt['median'])
if rise_remaining > EPS:
    sub2_label, sub2_val = 'TREND', 'RISING'
elif receding:
    sub2_label, sub2_val = 'TREND', 'RECEDING'
else:
    sub2_label, sub2_val = 'TREND', 'HOLDING STEADY'
hf, hi = divmod(hero_total, 12)

# flood-stage line (only when the outlook exists - it is hidden pre-peak)
import flood_stage_outlook as fso
flood_line = fso.card_line(fo)

# ---- canvas ----
S = 2
W, H = 1200 * S, 630 * S
NAVY, WHITE, INK, MUTED, RULE, PAPER = (11, 46, 82), (255, 255, 255), (11, 11, 11), (90, 89, 84), (215, 210, 199), (252, 252, 251)
BAND_O, BAND_I, LINE = (250, 217, 204), (241, 149, 113), (235, 104, 52)
NOW_GREEN = (31, 170, 120)
def font(name, size): return ImageFont.truetype(os.path.join(HERE, 'fonts', name), size * S)
F = dict(kick=font('BarlowCondensed-Bold.ttf', 24), place=font('BarlowCondensed-ExtraBold.ttf', 56),
         lab=font('BarlowCondensed-Bold.ttf', 22), hero=font('BarlowCondensed-ExtraBold.ttf', 104),
         when=font('Barlow-SemiBold.ttf', 22), sublab=font('BarlowCondensed-Bold.ttf', 20), subval=font('BarlowCondensed-ExtraBold.ttf', 34),
         axis=font('Barlow-SemiBold.ttf', 20), axs=font('Barlow-Regular.ttf', 17), title=font('BarlowCondensed-ExtraBold.ttf', 26),
         foot=font('Barlow-Regular.ttf', 18))
img = Image.new('RGB', (W, H), PAPER); d = ImageDraw.Draw(img)
LEFT_W = 470 * S
d.rectangle([0, 0, LEFT_W, H], fill=NAVY)
px = 40 * S
d.text((px, 30 * S), 'ST. JOHNS RIVER FORECAST', font=F['kick'], fill=(176, 196, 222))
d.text((px, 56 * S), 'LAKE JESUP, FL', font=F['place'], fill=WHITE)
d.text((px, 140 * S), hero_label, font=F['lab'], fill=(176, 196, 222))
d.text((px, 160 * S), f'{hf} FT {hi} IN', font=F['hero'], fill=WHITE)
d.text((px, 282 * S), hero_when, font=F['when'], fill=(205, 218, 235))
d.line([(px, 330 * S), (LEFT_W - 40 * S, 330 * S)], fill=(60, 96, 140), width=2 * S)
col2 = px + 222 * S
d.text((px, 346 * S), sub1_label, font=F['sublab'], fill=(176, 196, 222)); d.text((col2, 346 * S), sub2_label, font=F['sublab'], fill=(176, 196, 222))
d.text((px, 370 * S), sub1_val, font=F['subval'], fill=((255, 214, 150) if (past_peak and peak.get('estimated')) else WHITE)); d.text((col2, 370 * S), sub2_val, font=F['subval'], fill=WHITE)
if flood_line:
    d.text((px, 436 * S), flood_line[0], font=F['sublab'], fill=(176, 196, 222))
    d.text((px, 460 * S), flood_line[1], font=F['subval'], fill=(255, 214, 150))
d.text((px, 574 * S), 'jesup.wooleys.us', font=F['foot'], fill=(176, 196, 222))
card_when = parse(data['generated_at'])
d.text((px, 548 * S), f'Updated {when(card_when)}', font=F['foot'], fill=(140, 166, 198))

# ---- chart (right) ----
cx0, cx1 = LEFT_W + 140 * S, W - 40 * S
cy0, cy1 = 100 * S, H - 92 * S
d.text((LEFT_W + 40 * S, 30 * S), f'FORECAST RANGE ({MODEL_LABEL.upper()})', font=F['title'], fill=INK)
d.text((LEFT_W + 40 * S, 62 * S), 'Shaded: 25-75% (dark) and 5-95% (light) of likely levels', font=F['axs'], fill=MUTED)
recent = [p for p in obs if p['days_ahead'] >= -2.0]
xs_min = min(p['days_ahead'] for p in recent); xs_max = max(p['days_ahead'] for p in fc)
vals = [p['median'] for p in recent] + [p.get('p05', p['median']) for p in fc] + [p.get('p95', p['median']) for p in fc]
lo, hi_v = min(vals), max(vals); pad = max(0.08, (hi_v - lo) * 0.12); lo -= pad; hi_v += pad
# same y-domain as the tall card (it already stretches to pull in the nearest historical peaks), so the same peak lines appear
lo, hi_v = min(lo, data.get('y_min', lo)), max(hi_v, data.get('y_max', hi_v))
X = lambda t: cx0 + (t - xs_min) / (xs_max - xs_min) * (cx1 - cx0)
Y = lambda v: cy1 - (v - lo) / (hi_v - lo) * (cy1 - cy0)
# y ticks at whole inches steps: pick ~4 ticks at multiples of 0.25 ft (3 in)
step = 0.25 if (hi_v - lo) < 2.0 else 0.5
t = int(lo / step + 1) * step
while t < hi_v:
    d.line([(cx0, Y(t)), (cx1, Y(t))], fill=RULE, width=S)
    lab = ft_in(t); d.text((cx0 - 8 * S - d.textlength(lab, font=F['axs']), Y(t) - 10 * S), lab, font=F['axs'], fill=MUTED)
    t += step
# day ticks (Eastern midnights)
now_dt = parse(data['last_jesup_time'].replace(' ', 'T')) if 'last_jesup_time' in data else anchor
base = east(anchor).replace(hour=0, minute=0, second=0, microsecond=0)
k = 0
while True:
    mid = base + datetime.timedelta(days=k)
    dd = (mid - east(anchor)).total_seconds() / 86400.0
    if dd > xs_max: break
    if dd >= xs_min:
        x = X(dd)
        d.line([(x, cy0), (x, cy1)], fill=RULE, width=S)
        if k % 2 == 0 or (xs_max - xs_min) < 8:
            d.text((x - 24 * S, cy1 + 8 * S), mid.strftime('%a'), font=F['axis'], fill=MUTED)
            d.text((x - 20 * S, cy1 + 32 * S), f'{mid.month}/{mid.day}', font=F['axs'], fill=MUTED)
    k += 1
def poly(upper, lower, color):
    d.polygon([(X(t), Y(v)) for t, v in upper] + [(X(t), Y(v)) for t, v in reversed(lower)], fill=color)
f0 = [(0.0, now_pt['median'])]
if fc and 'p05' in fc[0]:
    poly(f0 + [(p['days_ahead'], p['p95']) for p in fc], f0 + [(p['days_ahead'], p['p05']) for p in fc], BAND_O)
    poly(f0 + [(p['days_ahead'], p['p75']) for p in fc], f0 + [(p['days_ahead'], p['p25']) for p in fc], BAND_I)
d.line([(X(t), Y(v)) for t, v in f0 + [(p['days_ahead'], p['median']) for p in fc]], fill=LINE, width=4 * S, joint='curve')
d.line([(X(p['days_ahead']), Y(p['median'])) for p in recent], fill=INK, width=4 * S, joint='curve')
d.line([(X(0), cy0), (X(0), cy1)], fill=NOW_GREEN, width=2 * S)
r = 7 * S
est = (168, 124, 24) if now_pt.get('estimated') else INK
d.ellipse([X(0) - r, Y(now_pt['median']) - r, X(0) + r, Y(now_pt['median']) + r], fill=est, outline=WHITE, width=2 * S)
d.text((X(0) + 8 * S, cy0 - 2 * S), 'now', font=F['axs'], fill=NOW_GREEN)
# ---- previous storm peaks: every one inside the plotted range, stacked so tags never overlap (same as the tall card) ----
F['tag'] = font('BarlowCondensed-Bold.ttf', 17)
next_top = cy0
markers = list(reversed(cm.in_range_markers(lo, hi_v, data['storm_peaks'], [])))
for value, label_text, color in markers:          # pass 1: all dashed lines, so no later line strikes through an earlier tag
    yy = Y(value)
    for sx in range(int(cx0), int(cx1), 14 * S):
        d.line([(sx, yy), (min(sx + 8 * S, cx1), yy)], fill=color, width=2 * S)
for value, label_text, color in markers:          # pass 2: tags, stacked top-to-bottom without overlapping each other
    yy = Y(value)
    label = f'{label_text} · {ft_in(value)}'
    tw = d.textlength(label, font=F['tag'])
    tag_w, tag_h = tw + 18 * S, 28 * S
    tag_x = cx1 - tag_w
    tag_y = min(max(yy - tag_h, next_top), cy1 - tag_h)
    next_top = tag_y + tag_h + 3 * S
    d.rounded_rectangle([tag_x, tag_y, tag_x + tag_w, tag_y + tag_h], radius=5 * S, fill=color)
    d.text((tag_x + 9 * S, tag_y + (tag_h - F['tag'].size) / 2 - 2 * S), label, font=F['tag'], fill=PAPER)
img = img.resize((W // S, H // S), Image.LANCZOS)
img.save(OUT)
print('wrote', OUT)
