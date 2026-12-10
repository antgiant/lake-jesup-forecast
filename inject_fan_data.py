"""Splice fan_chart_data.json into fan_chart_artifact.html's `const DATA = {...};` block.
Must find the MATCHING closing '\\n};\\n', not the first newline after 'const DATA = ' - that
first newline lands right after the opening '{' in pretty-printed JSON and corrupts the file
(documented gotcha in AGENTS.md)."""
import json

html = open('fan_chart_artifact.html', encoding='utf-8').read()
data = json.load(open('fan_chart_data.json'))

marker = 'const DATA = '
start = html.index(marker) + len(marker)
close_idx = html.index('\n};\n', start)
end = close_idx + 2  # just past the closing '}', before ';\n'
new_json = json.dumps(data, indent=1)
html = html[:start] + new_json + html[end:]
open('fan_chart_artifact.html', 'w', encoding='utf-8').write(html)
print('injected', len(new_json), 'bytes of DATA')
