"""stats_mut.py - analysis of runs/automut/results.json: scores, CIs, paired tests, survivors, coverage-vs-score."""
import json, os, sys, math, pickle
import numpy as np
from scipy import stats
R = os.path.join(os.path.dirname(__file__), '..', 'runs')
SET = sys.argv[1] if len(sys.argv) > 1 else 'automut'
res = json.load(open(f'{R}/{SET}/results.json'))
cand = {c['cid']: c for c in json.load(open(f'{R}/automut/mutants_sample.json'))} if SET == 'automut' else {k: dict(op=v.get('op'), file=v.get('file'), line=0, text=v.get('text'), new_line='') for k, v in res.items()}
ARMS = ['CR', 'CD', 'CDP', 'GA']; SEEDS = range(1, 11)
valid = {k: v for k, v in res.items() if v.get('status') == 'run'}
inval = {k: v for k, v in res.items() if v.get('status') != 'run'}
N = len(valid)
def wilson(k, n, z=1.96):
    if n == 0: return (float('nan'),) * 2
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - h) / d, (c + h) / d
def killed(v, key):
    x = v.get(key)
    return bool(x['det']) if isinstance(x, dict) else bool(x)
ids = sorted(valid)
K = {}                                      # suite -> bool vector
K['DIR'] = np.array([bool(valid[i]['DIR']) for i in ids]); K['IMG'] = np.array([bool(valid[i]['IMG']) for i in ids])
for a in ARMS:
    for s in SEEDS: K[f'{a}_{s}'] = np.array([killed(valid[i], f'{a}_{s}') for i in ids])
out = [f'Mutants evaluated: {len(res)} (valid {N}, invalid/error {len(inval)})', '']
out.append(f"DIR score {K['DIR'].sum()}/{N} = {K['DIR'].mean():.3f} Wilson {tuple(round(x,3) for x in wilson(K['DIR'].sum(), N))}")
out.append(f"IMG score {K['IMG'].sum()}/{N} = {K['IMG'].mean():.3f} Wilson {tuple(round(x,3) for x in wilson(K['IMG'].sum(), N))}")
sc = {}
out += ['', '| Arm | Mutation score mean ± SD (10 seeds) | 95% CI (t) | min-max |', '|---|---|---|---|']
for a in ARMS:
    v = np.array([K[f'{a}_{s}'].mean() for s in SEEDS]); sc[a] = v
    h = stats.t.ppf(.975, 9) * v.std(ddof=1) / math.sqrt(10)
    out.append(f'| {a} | {v.mean():.3f} ± {v.std(ddof=1):.3f} | [{v.mean()-h:.3f}, {v.mean()+h:.3f}] | {v.min():.3f}-{v.max():.3f} |')
anyk = np.zeros(N, bool)
for k in K: anyk |= K[k]
out.append(f'\nKilled by ANY mechanism/suite: {anyk.sum()}/{N} = {anyk.mean():.3f}; survivors {int((~anyk).sum())}')
out.append('\nPaired comparisons (per seed, McNemar exact on per-mutant kill vectors; Wilcoxon signed-rank on 10 paired scores; A12 on scores)')
for x, y in (('CD', 'CR'), ('CDP', 'CR'), ('CDP', 'CD'), ('GA', 'CR'), ('CD', 'GA')):
    sig = 0; ps = []
    for s in SEEDS:
        a, b = K[f'{x}_{s}'], K[f'{y}_{s}']; n10 = int((a & ~b).sum()); n01 = int((~a & b).sum())
        p = stats.binomtest(min(n10, n01), n10 + n01, .5).pvalue if n10 + n01 else 1.0; ps.append(p); sig += p < .05
    try: wp = stats.wilcoxon(sc[x], sc[y]).pvalue
    except ValueError: wp = float('nan')
    g = sum((u > w) + .5 * (u == w) for u in sc[x] for w in sc[y]) / 100
    out.append(f'- {x} vs {y}: seeds with McNemar p<0.05: {sig}/10 (median p {np.median(ps):.3g}); Wilcoxon p={wp:.3g}; A12={g:.2f}; mean diff={np.mean(sc[x])-np.mean(sc[y]):+.3f}')
out.append('\nBy operator (killed by any / valid):')
ops = {}
for i, k in zip(ids, anyk): ops.setdefault(valid[i]['op'], []).append(k)
for o, l in sorted(ops.items()): out.append(f'- {o}: {sum(l)}/{len(l)} = {np.mean(l):.2f}')
out.append('\nDetection mechanism (union over everything) / mean batches to first detection (CD arm):')
bd = [np.mean([valid[i][f"CD_{s}"]['det'] for s in SEEDS if valid[i][f"CD_{s}"]['det']]) for i in ids if any(valid[i][f"CD_{s}"]['det'] for s in SEEDS)]
out.append(f'- CD: {np.mean(bd):.2f} batches over {len(bd)} detected mutants')
# coverage vs mutation score
xs, ys = [], []
for a in ARMS:
    for s in SEEDS:
        h = pickle.load(open(f'{R}/closure_final/{a}_s{s}.pkl', 'rb'))['res']['hist']; xs.append(h[min(9, len(h) - 1)]['hit']); ys.append(K[f'{a}_{s}'].mean())
rho, p = stats.spearmanr(xs, ys); r, pp = stats.pearsonr(xs, ys)
out.append(f'\nCoverage-to-mutation (first 10 batches, 40 arm-seed points): Spearman rho={rho:.2f} (p={p:.2g}); Pearson r={r:.2f} (p={pp:.2g})')
out.append('\nSurvivors (not killed by any suite):')
for i, k in zip(ids, anyk):
    if not k: c = cand[i]; out.append(f"- {i} {c['op']} {c['file']}:{c['line']}  `{c['text']}` -> `{c['new_line'].strip()[:80]}`")
out.append('\nInvalid/error mutants:')
for i, v in inval.items(): out.append(f"- {i} {v.get('status')} {v.get('reason','')[:100]}")
PAIRS = []
for x, y in (('CD', 'CR'), ('CDP', 'CR'), ('CDP', 'CD'), ('GA', 'CR'), ('CD', 'GA')):
    sig = 0; ps = []
    for sd in SEEDS:
        a, b = K[f'{x}_{sd}'], K[f'{y}_{sd}']; n10 = int((a & ~b).sum()); n01 = int((~a & b).sum())
        pv = stats.binomtest(min(n10, n01), n10 + n01, .5).pvalue if n10 + n01 else 1.0; ps.append(pv); sig += pv < .05
    try: wp = float(stats.wilcoxon(sc[x], sc[y]).pvalue)
    except ValueError: wp = float('nan')
    PAIRS.append(dict(a=x, b=y, mcnemar_sig=int(sig), mcnemar_median_p=float(np.median(ps)), wilcoxon_p=wp, a12=float(sum((u > w) + .5 * (u == w) for u in sc[x] for w in sc[y]) / 100), diff=float(np.mean(sc[x]) - np.mean(sc[y]))))
PERM = []
for i, kk in zip(ids, anyk):
    v = valid[i]; row = dict(id=i, op=v.get('op'), file=v.get('file'), text=v.get('text'), DIR=v['DIR'], IMG=v['IMG'], killed=bool(kk))
    for a in ARMS:
        row[a] = sum(1 for sd in SEEDS if killed(v, f'{a}_{sd}'))
        dets = [v[f'{a}_{sd}']['det'] for sd in SEEDS if killed(v, f'{a}_{sd}')]; row[a + '_firstbatch'] = float(np.mean(dets)) if dets else None
    PERM.append(row)
OPS = {o: [int(sum(l)), len(l)] for o, l in ops.items()}
SURV = [dict(id=i, op=cand[i]['op'], file=cand[i]['file'], line=cand[i]['line'], text=cand[i]['text'], new=cand[i]['new_line'].strip()[:100]) for i, kk in zip(ids, anyk) if not kk]
INV = [dict(id=i, status=v.get('status'), reason=v.get('reason', '')[:120]) for i, v in inval.items()]
json.dump(dict(pairs=PAIRS, per_mutant=PERM, ops=OPS, surv=SURV, inv=INV, n_total=len(res), n_valid=N, rho=float(rho), rho_p=float(p), pearson=float(r), pearson_p=float(pp), score_all={a: [float(x) for x in sc[a]] for a in ARMS},
  mean_first_batch=float(np.mean(bd)) if bd else None, n_detected_cd=len(bd)), open(f'{R}/stats_mut_{SET}_full.json', 'w'), indent=1)
json.dump(dict(sc={a: list(map(float, v)) for a, v in sc.items()}, N=N, any=int(anyk.sum()), cov_x=xs, score_y=ys, DIR=float(K['DIR'].mean()), IMG=float(K['IMG'].mean())), open(f'{R}/stats_mut_{SET}.json', 'w'))
open(f'{R}/stats_mut_{SET}.md', 'w', encoding='utf-8').write('\n'.join(out)); print('\n'.join(out[:40]))
