"""Single entry point: regenerates the main "How High, How Likely" dashboard AND the social-media
share card from one live data pull, in the right order, so the two never show numbers from two
different moments in time:

  1. build_fan_chart_data.py   - one live fetch (NWS, HEFS, Personal 2.0) -> fan_chart_data.json
  2. inject_fan_data.py        -> splices fan_chart_data.json into fan_chart_artifact.html
  3. build_social_graphic_data.py  -> derives social_graphic_data.json from that SAME
                                       fan_chart_data.json (no second live fetch) - defaults to
                                       Personal 2.0 as the active model per explicit user decision
  4. build_social_graphic_image.py -> renders social_graphic.png/social_graphic_personal.png
  5. build_social_graphic_data.py nws  -> same, forced to NWS -> social_graphic_data_nws.json
  6. build_social_graphic_image.py nws -> renders social_graphic_nws.png/social_graphic_personal_nws.png,
                                           for the email's own end-of-message NWS reference section

Run this instead of the scripts individually. Each step still works fine standalone (e.g. to
re-render just a PNG after a design tweak, without refetching live data) - this just chains them
for the common case of "I changed something, regenerate everything."
"""
import subprocess, sys

STEPS = [
    ('build_fan_chart_data.py', []),
    ('inject_fan_data.py', []),
    ('build_social_graphic_data.py', []),
    ('build_social_graphic_image.py', []),
    ('build_social_graphic_data.py', ['nws']),
    ('build_social_graphic_image.py', ['nws']),
]

for step, args in STEPS:
    label = ' '.join([step] + args)
    print(f'=== {label} ===')
    result = subprocess.run([sys.executable, step] + args)
    if result.returncode != 0:
        print(f'\n{label} failed (exit {result.returncode}) - stopping before later steps run on stale data.')
        sys.exit(result.returncode)

print('\nDone: fan_chart_artifact.html and social_graphic.png both reflect the same live snapshot.')
print('Remember to republish fan_chart_artifact.html (Artifact tool) if the dashboard is live.')
