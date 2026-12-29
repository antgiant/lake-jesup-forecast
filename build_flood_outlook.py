"""Adds data['flood_outlook'] (see flood_stage_outlook.py) to fan_chart_data.json. Runs after
build_fan_chart_data.py and BEFORE inject_fan_data.py so the website's embedded DATA includes it."""
import json, os
import flood_stage_outlook as fso

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'dashboard', 'fan_chart_data.json')

if __name__ == '__main__':
    data = json.load(open(PATH))
    try:
        data['flood_outlook'] = fso.compute(data)
    except Exception as e:  # never cost the whole cycle for this add-on
        data['flood_outlook'] = None
        print(f'flood outlook failed, continuing without it: {type(e).__name__}: {e}')
    json.dump(data, open(PATH, 'w'), indent=1)
    print('flood_outlook:', json.dumps(data['flood_outlook'], indent=1))
