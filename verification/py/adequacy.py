"""adequacy.py - coverage-to-mutation adequacy analysis.
score@k (arm, seed) = fraction of valid mutants killed within the first k batches of that arm-seed (exact, because replay
stops at the first detecting batch and stores its index).  coverage@k = bins hit after k batches (416-bin feasible model;
also expressed against the 508-bin model with the 92 excluded bins counted as not covered).
Outputs runs/adequacy_<set>.json and figures/fig_adequacy_<set>.png"""
import os, sys, json, pickle, numpy as np
from scipy import stats
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
R = os.path.join(os.path.dirname(__file__), '..', 'runs'); FIG = os.path.join(os.path.dirname(__file__), '..', '..', 'figures')
SET = sys.argv[1] if len(sys.argv) > 1 else 'automut'
res = json.load(open(f'{R}/{SET}/results.json')); ARMS = ['CR', 'GA', 'CD', 'CDP']; SEEDS = range(1, 11)
valid = {k: v for k, v in res.items() if v.get('status') == 'run'}; ids = sorted(valid); N = len(ids)
dets = {a: {s: np.array([(valid[i][f'{a}_{s}']['det'] or 99) for i in ids]) for s in SEEDS} for a in ARMS}
cov = {a: {s: pickle.load(open(f'{R}/closure_final/{a}_s{s}.pkl', 'rb'))['res']['hist'] for s in SEEDS} for a in ARMS}
rows = []
for a in ARMS:
    for s in SEEDS:
        for k in range(1, 11):
            h = cov[a][s][k - 1]; rows.append(dict(arm=a, seed=s, k=k, cov416=h['hit'], cov508=h['hit'] / 508, covB=h['hit_B'], covE=h['hit_E'], score=float((dets[a][s] <= k).mean())))
X = np.array([r['cov416'] for r in rows], float); Y = np.array([r['score'] for r in rows], float)
out = dict(N=N, n_points=len(rows))
def corr(x, y):
    if np.ptp(x) == 0 or np.ptp(y) == 0: return dict(rho=None, p=None)
    r, p = stats.spearmanr(x, y); return dict(rho=float(r), p=float(p))
out['all_points'] = corr(X, Y)
out['by_k'] = {k: corr([r['cov416'] for r in rows if r['k'] == k], [r['score'] for r in rows if r['k'] == k]) for k in (1, 2, 3, 5, 10)}
out['within_arm_k10'] = {a: corr([r['cov416'] for r in rows if r['arm'] == a and r['k'] == 10], [r['score'] for r in rows if r['arm'] == a and r['k'] == 10]) for a in ARMS}
# within-arm (arm x prefix-length cell mean removed) association: does extra coverage *within* a strategy predict extra kills?
def centred(key):
    c = {}
    for a in ARMS:
        for k in range(1, 11):
            cell = [r for r in rows if r['arm'] == a and r['k'] == k]; m = np.mean([r[key] for r in cell])
            for r in cell: c[(a, r['seed'], k)] = r[key] - m
    return c
cc, cs = centred('cov416'), centred('score')
ks = list(cc); out['within_cell_centred'] = corr([cc[k] for k in ks], [cs[k] for k in ks])
out['between_arm_means_k10'] = dict(cov={a: float(np.mean([r['cov416'] for r in rows if r['arm'] == a and r['k'] == 10])) for a in ARMS}, score={a: float(np.mean([r['score'] for r in rows if r['arm'] == a and r['k'] == 10])) for a in ARMS})
out['mean_score_by_arm_k'] = {a: [float(np.mean([r['score'] for r in rows if r['arm'] == a and r['k'] == k])) for k in range(1, 11)] for a in ARMS}
out['mean_cov_by_arm_k'] = {a: [float(np.mean([r['cov416'] for r in rows if r['arm'] == a and r['k'] == k])) for k in range(1, 11)] for a in ARMS}
out['score_k1_by_arm'] = {a: [float(np.mean([r['score'] for r in rows if r['arm'] == a and r['k'] == 1 and r['seed'] == s])) for s in SEEDS] for a in ARMS}
# kill depth: share of killed mutants killed in the first batch (per arm); mutants never killed by any arm in 10 batches
anyk = np.zeros(N, bool)
for a in ARMS:
    for s in SEEDS: anyk |= dets[a][s] < 99
out['killed_any_arm'] = int(anyk.sum())
out['first_batch_share'] = {a: float(np.mean([(dets[a][s][dets[a][s] < 99] == 1).mean() for s in SEEDS])) for a in ARMS}
# per-mutant hardness: number of (arm,seed) of 40 that kill; discriminating mutants = killed by some but not all arm-seeds
cnt = np.array([sum(int(dets[a][s][j] < 99) for a in ARMS for s in SEEDS) for j in range(N)])
out['mutants_killed_by_all_40'] = int((cnt == 40).sum()); out['mutants_partially_killed'] = [dict(id=ids[j], killed_by=int(cnt[j]), **{a: int(sum(dets[a][s][j] < 99 for s in SEEDS)) for a in ARMS}) for j in range(N) if 0 < cnt[j] < 40]
out['never_killed_by_any_arm_seed'] = [ids[j] for j in range(N) if cnt[j] == 0]
out['unique_kills'] = {f'{a}_not_{b}': int(sum(1 for j in range(N) if sum(dets[a][s][j] < 99 for s in SEEDS) >= 5 and sum(dets[b][s][j] < 99 for s in SEEDS) == 0)) for a in ARMS for b in ARMS if a != b}
json.dump(out, open(f'{R}/adequacy_{SET}.json', 'w'), indent=1)
plt.rcParams.update({'font.size': 8, 'font.family': 'serif'}); col = {'CR': '#888888', 'GA': '#d98b2b', 'CD': '#2b6cb0', 'CDP': '#2f855a'}
fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.9))
for a in ARMS:
    ax[0].scatter([r['cov416'] for r in rows if r['arm'] == a and r['k'] == 10], [r['score'] for r in rows if r['arm'] == a and r['k'] == 10], s=14, c=col[a], label={'CDP':'CD+'}.get(a, a), alpha=.85)
    ax[1].plot(range(1, 11), out['mean_score_by_arm_k'][a], c=col[a], marker='o', ms=3, label={'CDP':'CD+'}.get(a, a))
ax[0].set_xlabel('Feasible bins covered after 10 batches (of 416)'); ax[0].set_ylabel('Mutation score'); ax[1].set_xlabel('Batches replayed (10 frames each)'); ax[1].set_ylabel('Mean mutation score')
ax[0].legend(frameon=False, fontsize=7); [x.grid(alpha=.25) for x in ax]; [x.spines[['top', 'right']].set_visible(False) for x in ax]
fig.tight_layout(); fig.savefig(f'{FIG}/fig_adequacy_{SET}.png', dpi=300); fig.savefig(f'{FIG}/fig_adequacy_{SET}.pdf')
print(json.dumps({k: out[k] for k in ('N', 'all_points', 'by_k', 'within_arm_k10', 'within_cell_centred', 'between_arm_means_k10', 'killed_any_arm', 'first_batch_share', 'mutants_killed_by_all_40', 'never_killed_by_any_arm_seed', 'unique_kills')}, indent=1)[:2500])
