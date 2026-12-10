import predict_jesup_personal2 as p2
surge = p2.fetch_surge_recent_6h()
dates = sorted(surge)
print('n =', len(dates))
print('min', dates[0], 'max', dates[-1])
import datetime
now = datetime.datetime.utcnow()
future = [d for d in dates if d > now]
print('future-of-now entries:', len(future))
if future:
    print('first few future:', future[:5])
    for d in future[:10]:
        print(' ', d, surge[d])
