"""Does Gee/Howell/Soldier/Econ creek DISCHARGE show an early, sharp spike before Harney/Monroe
moved during Ian - a genuine early-warning signal - or do they stay flat just as long (meaning
no extra lead time over what the future-rain feature already saw)? Also check discharge's own
correlation with Jesup's level (vs the gage-height backwater-contaminated correlation already
found) to see if discharge is a cleaner signal.
"""
import datetime
import predict_jesup_crest as p1

START = '2022-09-20'
econ_q = p1.fetch_usgs_dv_series('02233500', '00060', START)
howell_q = p1.fetch_usgs_dv_series('02234344', '00060', START)
soldier_q = p1.fetch_usgs_dv_series('02234384', '00060', START)
gee_q = p1.fetch_usgs_dv_series('02234400', '00060', START)

harney = {}
with open('jesup_harney_merged.csv') as f:
    next(f)
    for line in f:
        parts = line.strip().split(',')
        if len(parts) >= 3 and parts[2]:
            harney[datetime.date.fromisoformat(parts[0])] = float(parts[2])

print(f'{"date":<12}{"Econ(cfs)":>11}{"Howell(cfs)":>13}{"Soldier(cfs)":>14}{"Gee(cfs)":>10}{"Harney(ft)":>12}')
for i in range(11):
    d = datetime.date(2022, 9, 20) + datetime.timedelta(days=i)
    row = f'{str(d):<12}'
    for series in (econ_q, howell_q, soldier_q, gee_q):
        v = series.get(d)
        row += f'{v:>11.0f}' if v is not None else f'{"n/a":>11}'
    h = harney.get(d)
    row += f'{h:>12.2f}' if h is not None else f'{"n/a":>12}'
    print(row)
