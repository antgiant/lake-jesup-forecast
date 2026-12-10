import predict_jesup_crest as p
import datetime

recent_start = str(datetime.date.today() - datetime.timedelta(days=20))
harney_hist = p.fetch_usgs_dv_series('02234000', start_date=recent_start)
monroe_hist = p.fetch_usgs_dv_series('02234500', start_date=recent_start)
wekiva_hist = p.fetch_wekiva_discharge(start_date=recent_start)
basin_hist = p.fetch_mlb_daily_rain(datetime.date.today() - datetime.timedelta(days=20))
local_hist = p.fetch_local_daily_rain(datetime.date.today() - datetime.timedelta(days=20))
wekiva_rain_hist = p.fetch_wekiva_rain_recent()
surge_hist = p.fetch_mayport_surge_recent()
basin_forecast = p.fetch_mlb_forecast_rain()
local_forecast = p.fetch_local_forecast_rain()
wekiva_rain_forecast = p.fetch_wekiva_rain_forecast()
today = max(d for d in harney_hist if d in monroe_hist)
print('today (latest USGS DAILY VALUE available) =', today, '-> harney daily mean =', harney_hist[today])
print('compare: the chart\'s "observed, day 0" dot uses the live INSTANTANEOUS reading instead (12.51 ft)')

bias = -0.266  # exact bias from the published chart build (fan_chart_data.json)
print('bias =', round(bias, 3))

for d in sorted(harney_hist)[-6:]:
    print(' harney', d, harney_hist[d])
print()

k = 1
wek_k = p._predict_wekiva_stage1_live(p.WEK_BETA[k], wekiva_hist, wekiva_rain_hist, wekiva_rain_forecast, today, k)
sf_h = p._predict_surge_stage1(p.SURGE_BETA_H[k], surge_hist, today, k)
beta_h = p.HARNEY_BETA[k]
v_h, v1_h = harney_hist[today], harney_hist[today - datetime.timedelta(days=1)]
rb = p._trailing_rain(basin_hist, today)
rl = p._trailing_rain(local_hist, today)

def future_rain_forecast(fc, k):
    total, any_data = 0.0, False
    for i in range(1, k + 1):
        v = fc.get(today + datetime.timedelta(days=i))
        if v is not None:
            total += v
            any_data = True
    return total if any_data else 0.0

frb = future_rain_forecast(basin_forecast, k)
frl = future_rain_forecast(local_forecast, k)

terms = [
    ('intercept', beta_h[0], 1.0),
    ('level v_h', beta_h[1], v_h),
    ('trend (v_h-v1_h)', beta_h[2], v_h - v1_h),
    ('trailing basin rain', beta_h[3], rb),
    ('future basin rain (1d)', beta_h[4], frb),
    ('trailing local rain', beta_h[5], rl),
    ('future local rain (1d)', beta_h[6], frl),
    ('wekiva stage1 forecast', beta_h[7], wek_k),
    ('surge stage1 forecast', beta_h[8], sf_h),
]
print(f'{"term":<26}{"beta":>12}{"value":>10}{"contribution":>14}')
total = 0.0
for name, b, v in terms:
    c = b * v
    total += c
    print(f'{name:<26}{b:>12.5f}{v:>10.3f}{c:>14.3f}')
print(f'{"TOTAL (h_k=1 prediction)":<26}{"":>12}{"":>10}{total:>14.3f}')
print(f'\nactual harney today = {v_h}')
print(f'k=1 predicted harney = {total:.3f}  (change: {total-v_h:+.3f} ft)')
