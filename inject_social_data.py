"""Splice social_graphic_data.json into social_graphic.html's `const DATA = {...};` block.
Finds the matching closing brace by counting (not a specific newline pattern - robust whether
the current block is pretty-printed, an empty placeholder, or anything else)."""
import json

html = open('social_graphic.html', encoding='utf-8').read()
data = json.load(open('social_graphic_data.json'))

marker = 'const DATA = '
start = html.index(marker) + len(marker)
assert html[start] == '{'
depth = 0
i = start
while True:
    if html[i] == '{': depth += 1
    elif html[i] == '}':
        depth -= 1
        if depth == 0:
            break
    i += 1
end = i + 1  # just past the matching closing '}'
new_json = json.dumps(data, indent=1)
html = html[:start] + new_json + html[end:]
open('social_graphic.html', 'w', encoding='utf-8').write(html)
print('injected', len(new_json), 'bytes of DATA')
