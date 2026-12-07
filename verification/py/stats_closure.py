"""stats_closure.py - per-arm statistics over seeds 1..10 (closure2 pickles). Writes runs/stats_closure.json + .md"""
import pickle, json, os, math, sys
import numpy as np
from scipy import stats
sys.path.insert(0, os.path.dirname(__file__))
CL = os.path.join(os.path.dirname(__file__), '..', 'runs', 'closure_final')
ARMS = ['CR', 'CD', 'CDP', 'GA']; SEEDS = range(1, 11)

def ci(x):
    x = np.array(x, float); n = len(x); m = x.mean(); sd = x.std(ddof=1)
    h = stats.t.ppf(0.975, n - 1) * sd / math.sqrt(n); return m, sd, m - h, m + h

def a12(x, y):
    x, y = list(x), list(y); g = sum((a > b) + 0.5 * (a == b) for a in x for b in y); return g / (len(x) * len(y))

R = {}
for a in ARMS:
    fin, cyc, frames, f10, fails, t95 = [], [], [], [], [], []
    for s in SEEDS:
        d = pickle.load(open(os.path.join(CL, f'{a}_s{s}.pkl'), 'rb'))['res']; h = d['hist']
        fin.append(h[-1]['hit']); cyc.append(h[-1]['cycles']); frames.append(h[-1]['frames']); fails.append(len(d['fails']))
        f10.append(h[min(9, len(h) - 1)]['hit']); tot = h[-1]['total']
        k = next((x for x in h if x['hit'] >= 0.95 * tot), None); t95.append(k['frames'] if k else float('nan'))
    R[a] = dict(final=fin, cycles=cyc, frames=frames, hit_at_10_batches=f10, golden_fail_batches=fails, frames_to_95=t95, total=tot)
out = ['| Arm | Final bins /%d (mean ± SD) | 95%% CI | Cycles (mean) | Frames to 95%% (reached) | Golden-fail batches |' % tot, '|---|---|---|---|---|---|']
for a in ARMS:
    m, sd, lo, hi = ci(R[a]['final']); r = R[a]
    reached = [x for x in r['frames_to_95'] if x == x]
    out.append(f"| {a} | {m:.1f} ± {sd:.1f} | [{lo:.1f}, {hi:.1f}] | {np.mean(r['cycles']):.0f} | {len(reached)}/10 ({np.mean(reached):.0f} fr.) | {sum(r['golden_fail_batches'])} |" if reached else
               f"| {a} | {m:.1f} ± {sd:.1f} | [{lo:.1f}, {hi:.1f}] | {np.mean(r['cycles']):.0f} | 0/10 | {sum(r['golden_fail_batches'])} |")
out.append(''); out.append('Pairwise (final bins): Mann-Whitney U two-sided p (Holm over 6), Vargha-Delaney A12 (row > column)')
pairs = [(x, y) for i, x in enumerate(ARMS) for y in ARMS[i + 1:]]
ps = [stats.mannwhitneyu(R[x]['final'], R[y]['final'], alternative='two-sided').pvalue for x, y in pairs]
order = np.argsort(ps); holm = [0] * len(ps); run = 0
for rank, i in enumerate(order):
    run = max(run, min(1, ps[i] * (len(ps) - rank))); holm[i] = run
for (x, y), p, hp in zip(pairs, ps, holm):
    out.append(f"- {x} vs {y}: A12={a12(R[x]['final'], R[y]['final']):.2f}, p={p:.2g}, Holm p={hp:.2g}")
json.dump(R, open(os.path.join(CL, '..', 'stats_closure.json'), 'w'), indent=1)
open(os.path.join(CL, '..', 'stats_closure.md'), 'w').write('\n'.join(out)); print('\n'.join(out))
