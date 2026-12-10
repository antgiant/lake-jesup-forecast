import json, random

d = json.load(open('height_delta_grading.json'))
results = d['results']

random.seed(42)
sample = random.sample(results, 2500) if len(results) > 2500 else results
scatter = [{'a': r['actual_delta'], 'p': r['predicted_delta'], 'date': r['date']} for r in sample]

out = {
    'scatter': scatter,
    'bins': d['binned_summary'],
    'overall': d['overall'],
    'n_total': len(results),
}
json.dump(out, open('grading_chart_data.json', 'w'))
print('wrote grading_chart_data.json:', len(scatter), 'scatter points,', len(d['binned_summary']), 'bins')
