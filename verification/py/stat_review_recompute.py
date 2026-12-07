"""stat_review_recompute.py - independent statistical re-check for the statistical review: recomputes the seed-level raw automated mutation scores
from runs/automut/results.json, the unpaired Mann-Whitney (asymptotic and exact permutation), the paired Wilcoxon and the Holm correction for the six pairs."""
import json, os, itertools, numpy as np
from scipy import stats
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
res = json.load(open(f'{ROOT}/verification/runs/automut/results.json')); v = {k: x for k, x in res.items() if x.get('status') == 'run'}; ids = sorted(v)
ARMS = ['CR', 'GA', 'CD', 'CDP']
sc = {a: np.array([np.mean([1 if v[i][f'{a}_{s}']['det'] else 0 for i in ids]) for s in range(1, 11)]) for a in ARMS}
def holm(p):
    o = np.argsort(p); m = len(p); adj = np.empty(m); run = 0
    for r, i in enumerate(o): run = max(run, (m - r) * p[i]); adj[i] = min(1, run)
    return adj
pairs = [('CD', 'CR'), ('CDP', 'CR'), ('CDP', 'CD'), ('GA', 'CR'), ('CD', 'GA'), ('CDP', 'GA')]
asym, exact, paired = [], [], []
for a, b in pairs:
    asym.append(stats.mannwhitneyu(sc[a], sc[b], alternative='two-sided', method='asymptotic').pvalue)
    exact.append(stats.mannwhitneyu(sc[a], sc[b], alternative='two-sided', method='exact').pvalue if len(set(np.r_[sc[a], sc[b]])) == 20 else
                 stats.permutation_test((sc[a], sc[b]), lambda x, y: np.mean(x) - np.mean(y), permutation_type='independent', n_resamples=200000, alternative='two-sided', random_state=1).pvalue)
    d = sc[a] - sc[b]; paired.append(stats.wilcoxon(d, zero_method='wilcox').pvalue if np.any(d != 0) else 1.0)
out = dict(means={a: round(100 * float(sc[a].mean()), 2) for a in ARMS}, pairs=[f'{a} vs {b}' for a, b in pairs], p_mw_asym=[round(float(x), 3) for x in asym], holm_asym=[round(float(x), 3) for x in holm(np.array(asym))],
           p_perm_exact=[round(float(x), 3) for x in exact], holm_perm=[round(float(x), 3) for x in holm(np.array(exact))], p_wilcoxon_paired=[round(float(x), 3) for x in paired], holm_paired=[round(float(x), 3) for x in holm(np.array(paired))])
json.dump(out, open(f'{ROOT}/verification/runs/stat_review_recompute.json', 'w'), indent=1); print(json.dumps(out, indent=1))
