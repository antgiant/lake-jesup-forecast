import datetime
import predict_jesup_crest as p
import hefs_parse

harney_fc, issued_h = p.nws_forecast('GENF1')
monroe_fc, issued_m = p.nws_forecast('SNFF1')
issued_h_dt = datetime.datetime.fromisoformat(issued_h.replace('Z', '+00:00'))
issued_m_dt = datetime.datetime.fromisoformat(issued_m.replace('Z', '+00:00'))

harney_hefs = hefs_parse.fetch_hefs_points('GENF1', hefs_parse.fetch_flood_categories('GENF1'), issued_h_dt)
monroe_hefs = hefs_parse.fetch_hefs_points('SNFF1', hefs_parse.fetch_flood_categories('SNFF1'), issued_m_dt)

now = datetime.datetime.now(datetime.timezone.utc)
last_harney = p.latest_instantaneous('02234000')
last_monroe = p.latest_instantaneous('02234500')
last_jesup, _ = p.latest_jesup_level()
bias = last_jesup - p.predict(last_harney, last_monroe)

times = sorted(set(harney_fc) & set(monroe_fc))
print(f'{"days_ahead":>10} {"j_det":>7} {"j_hefs_med":>10} {"j_lo":>7} {"j_hi":>7} {"lo_gap":>7} {"hi_gap":>7} {"ratio":>6}')
for t in times:
    tdt = datetime.datetime.fromisoformat(t.replace('Z', '+00:00'))
    days_ahead = (tdt - now).total_seconds() / 86400.0
    if days_ahead <= 0:
        continue
    h, m = harney_fc[t], monroe_fc[t]
    j_det = p.predict(h, m) + bias
    try:
        h_lo, h_med, h_hi = hefs_parse.interp_hefs(harney_hefs, tdt)
        m_lo, m_med, m_hi = hefs_parse.interp_hefs(monroe_hefs, tdt)
        j_lo = p.predict(h_lo, m_lo) + bias
        j_med_hefs = p.predict(h_med, m_med) + bias
        j_hi = p.predict(h_hi, m_hi) + bias
        lo_gap, hi_gap = j_med_hefs - j_lo, j_hi - j_med_hefs
        ratio = hi_gap / lo_gap if lo_gap else float('nan')
        print(f'{days_ahead:>10.3f} {j_det:>7.3f} {j_med_hefs:>10.3f} {j_lo:>7.3f} {j_hi:>7.3f} {lo_gap:>7.4f} {hi_gap:>7.4f} {ratio:>6.2f}')
    except hefs_parse.ParseError as e:
        print(f'{days_ahead:>10.3f} OUT OF RANGE')
