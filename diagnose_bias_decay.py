"""live_bias(dt) = actual_jesup_now - jesup_translate(harney_now, monroe_now), projected forward
UNCHANGED for the whole forecast horizon. That's a reasonable approximation when the model-vs-
actual gap is persistent (slow dynamics), but breaks down if the gap itself is rapidly closing -
exactly what you'd expect right after a sudden Harney/Monroe spike that Jesup hasn't caught up to
yet. Compare the bias AT ISSUE TIME against what the bias WOULD HAVE BEEN at the target time (using
actual future Harney/Monroe/Jesup readings) to check if it decays."""
import datetime
import backtest_personal2 as bt

for dt_str, k in [('2022-09-29 00:00:00', 8), ('2022-09-29 18:00:00', 8),
                  ('2022-09-30 00:00:00', 8), ('2022-09-30 06:00:00', 8)]:
    dt = datetime.datetime.fromisoformat(dt_str)
    target_dt = dt + k * bt.STEP

    bias_at_issue = bt.live_bias(dt)
    h_now, m_now = bt.harney.get(dt), bt.monroe.get(dt)
    jesup_now = bt.jesup_daily.get(dt.date())

    h_target, m_target = bt.harney.get(target_dt), bt.monroe.get(target_dt)
    jesup_target = bt.jesup_daily.get(target_dt.date())

    if None in (h_target, m_target, jesup_target):
        print(f'{dt}: missing future actuals, skipping true-bias-at-target calc')
        continue
    true_bias_at_target = jesup_target - bt.jesup_translate(h_target, m_target)

    print(f'--- issue {dt} -> target {target_dt.date()} ---')
    print(f'  bias AT ISSUE TIME (used/projected forward): {bias_at_issue:+.3f} ft')
    print(f'  TRUE bias at target time (actual_jesup - translate(actual_h,actual_m)): {true_bias_at_target:+.3f} ft')
    print(f'  decay: {true_bias_at_target - bias_at_issue:+.3f} ft over {k/4:.1f} days '
          f'({"shrinking" if abs(true_bias_at_target) < abs(bias_at_issue) else "NOT shrinking"})')
    print()
