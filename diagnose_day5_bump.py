import datetime
import predict_jesup_personal2 as p2
from baked_personal2_coefficients import WEK_BETA, SURGE_BETA_H, HARNEY_BETA

harney = p2.fetch_usgs_iv_6h('02234000', '00065')
surge = p2.fetch_surge_recent_6h()
mlb = p2.fetch_rain_recent_6h('MLB'); vrb = p2.fetch_rain_recent_6h('VRB'); xmr = p2.fetch_rain_recent_6h('XMR')
sfb = p2.fetch_rain_recent_6h('SFB')
basin_hist = p2._area_weighted_mean_6h({'MLB': mlb, 'VRB': vrb, 'XMR': xmr})
local_hist = sfb
basin_fc = p2.fetch_basin_forecast_6h()
local_fc = p2.fetch_rain_forecast_6h(*p2.LOCAL_COORDS)

dt = max(harney)
print('reference bin:', dt)
print(f'{"k":>3}{"days":>7}{"rb":>8}{"frb":>8}{"rl":>8}{"frl":>8}{"wf":>8}{"sf":>8}{"burst_b":>9}{"burst_l":>9}')
for k in range(14, 30):
    rb = p2.trailing_sum(basin_hist, dt)
    frb = p2.future_sum(basin_fc, dt, k)
    rl = p2.trailing_sum(local_hist, dt)
    frl = p2.future_sum(local_fc, dt, k)
    wf = p2.wekiva_forecast(WEK_BETA[k], p2.fetch_usgs_iv_6h('02235000','00065'), sfb, dt, k) if False else None
    sf = p2.surge_forecast(SURGE_BETA_H[k], surge, dt, k)
    burst_b = p2.future_max24h(basin_fc, dt, k)
    burst_l = p2.future_max24h(local_fc, dt, k)
    print(f'{k:>3}{k/4:>7.2f}{rb:>8.3f}{frb:>8.3f}{rl:>8.3f}{frl:>8.3f}{"":>8}{sf if sf else 0:>8.3f}{burst_b:>9.3f}{burst_l:>9.3f}')

print()
print('basin_fc date range:', min(basin_fc) if basin_fc else None, 'to', max(basin_fc) if basin_fc else None, 'n=', len(basin_fc))
print('local_fc date range:', min(local_fc) if local_fc else None, 'to', max(local_fc) if local_fc else None, 'n=', len(local_fc))
print('last few basin_fc values near dt+16..+28 steps:')
for k in range(14, 30):
    t = dt + k*p2.STEP
    print(' ', t, 'basin', basin_fc.get(t), 'local', local_fc.get(t))
