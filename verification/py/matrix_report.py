"""matrix_report.py - detection matrices (CSV + markdown + heat-map) for a mutant set. Usage: python matrix_report.py <automut|curated>"""
import os, sys, json, csv, numpy as np
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
R = os.path.join(os.path.dirname(__file__), '..', 'runs'); FIG = os.path.join(os.path.dirname(__file__), '..', '..', 'figures'); SET = sys.argv[1]
res = json.load(open(f'{R}/{SET}/results.json')); ARMS = ['CR', 'GA', 'CD', 'CDP']
cand = {c['cid']: c for c in json.load(open(f'{R}/automut/mutants_sample.json'))} if SET == 'automut' else {}
cls = json.load(open(f'{R}/survivor_classification_{SET}.json')) if os.path.exists(f'{R}/survivor_classification_{SET}.json') else {}
probe = json.load(open(f'{R}/survivor_probe_{SET}.json')) if os.path.exists(f'{R}/survivor_probe_{SET}.json') else {}
rows = []
for k in sorted(res):
    v = res[k]; c = cand.get(k, {}); r = dict(id=k, op=c.get('op') or v.get('op'), file=v.get('file'), line=c.get('line') or '', original=(c.get('text') or v.get('text') or '')[:80], mutated=(c.get('new_line') or '').strip()[:80], status=v['status'])
    if v['status'] != 'run': r['note'] = v.get('reason', ''); rows.append(r); continue
    r['DIR'] = v['DIR'] or '-'; r['IMG'] = v['IMG'] or '-'
    for a in ARMS:
        d = [v[f'{a}_{s}'] for s in range(1, 11)]; r[a] = sum(1 for x in d if x['det']); mech = ''.join(sorted({ch for x in d for ch in x['mech']})); r[a + '_mech'] = mech or '-'
        ft = [x['det'] for x in d if x['det']]; r[a + '_meanbatch'] = round(float(np.mean(ft)), 2) if ft else ''
    killed = bool(v['DIR'] or v['IMG'] or any(r[a] for a in ARMS)); r['killed_in_replay'] = killed
    if not killed:
        r['probe_40batches'] = ('killed ' + str(probe[k]['kills'][:1])) if k in probe and probe[k].get('kills') else ('none in 40 batches x 4 arms x 3 seeds' if k in probe else 'not probed')
        r['classification'] = cls.get(k, {}).get('class', 'UNCLASSIFIED'); r['reason'] = cls.get(k, {}).get('reason', '')
    rows.append(r)
keys = ['id', 'op', 'file', 'line', 'original', 'mutated', 'status', 'DIR', 'IMG'] + [x for a in ARMS for x in (a, a + '_mech', a + '_meanbatch')] + ['killed_in_replay', 'probe_40batches', 'classification', 'reason', 'note']
with open(f'{R}/detection_matrix_{SET}.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, keys, extrasaction='ignore'); w.writeheader(); w.writerows(rows)
json.dump(rows, open(f'{R}/detection_matrix_{SET}.json', 'w'), indent=1)
M = np.array([[1 if r.get('DIR', '-') != '-' else 0, 1 if r.get('IMG', '-') != '-' else 0] + [r[a] / 10 for a in ARMS] for r in rows if r['status'] == 'run'])
labels = [r['id'] for r in rows if r['status'] == 'run']
if SET == 'curated':
    fig, ax = plt.subplots(figsize=(4.2, 7.6)); im = ax.imshow(M, aspect='auto', cmap='Blues', vmin=0, vmax=1)
    ax.set_xticks(range(6)); ax.set_xticklabels(['DIR', 'IMG', 'CR', 'GA', 'CD', 'CD+'], fontsize=7); ax.set_yticks(range(len(labels))); ax.set_yticklabels(labels, fontsize=6)
    ax.set_title('Curated mutants: detection (arms: fraction of 10 seeds)', fontsize=7.5); fig.colorbar(im, fraction=.04); fig.tight_layout(); fig.savefig(f'{FIG}/fig_matrix_curated.png', dpi=300); fig.savefig(f'{FIG}/fig_matrix_curated.pdf')
print(SET, 'rows', len(rows), 'unclassified survivors', sum(1 for r in rows if r.get('classification') == 'UNCLASSIFIED'))
