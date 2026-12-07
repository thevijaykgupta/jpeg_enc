"""te_analysis.py - analysis of the supplementary table-entry (TE) mutation campaign (runs/tablemut/results.json).
TE mutants flip the last bit of one Huffman code word; they can only be killed by a stimulus that emits that symbol, so the kill
probability of an arm is controlled by how often the arm emits the symbol (symbol coverage). Reports, per arm (10 seeds, first 10 batches):
  - kill fraction over feasible TE mutants, per stratum (A: CR hits the bin in 10/10 seeds, B: 1-9, C: CR 0/10 but CD/CD+ hit it, D: no arm hits it,
    X: EOB/ZRL/feasible DC categories) ; unreachable controls (U/Y) must survive everywhere;
  - paired comparisons over mutants (Wilcoxon signed-rank on per-mutant kill rates, Holm over the 6 pairs);
  - per-arm Spearman correlation between the final-run symbol-hit frequency (coverage_adequacy.json, seeds of 10 in which the bin was hit in
    the full 40-batch run - a proxy, because per-bin hits per prefix are not stored) and the number of seeds in which the mutant was killed.
Outputs runs/te_analysis.json / .md and figures/fig_te.png/.pdf"""
import os, json, numpy as np
from scipy import stats
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
R = os.path.join(os.path.dirname(__file__), '..', 'runs'); FIG = os.path.join(os.path.dirname(__file__), '..', '..', 'figures')
ARMS = ['CR', 'GA', 'CD', 'CDP']; NM = {'CR': 'CR', 'GA': 'GA', 'CD': 'CD', 'CDP': 'CD+'}
res = json.load(open(f'{R}/tablemut/results.json')); meta = {m['cid']: m for m in json.load(open(f'{R}/tablemut/mutants_sample.json'))}
cov = json.load(open(f'{R}/coverage_adequacy.json'))['bins']
rows = []
for k, v in sorted(res.items()):
    m = meta[k]
    if v['status'] != 'run': rows.append(dict(id=k, status=v['status'], reason=v.get('reason'))); continue
    kills = {a: sum(1 for s in range(1, 11) if v[f'{a}_{s}']['det']) for a in ARMS}
    key = None
    if m['symbol'].startswith('run/size'): key = 'E5_ac_run_size_symbol:' + m['symbol'].split()[1]
    elif m['symbol'].startswith('DC category'): key = 'E1_dc_category:c' + m['symbol'].split()[2]
    hit = cov.get(key) if key else None
    rows.append(dict(id=k, status='run', stratum=m['stratum'], symbol=m['symbol'], DIR=bool(v['DIR']), IMG=bool(v['IMG']), kills=kills, hit_seeds=hit,
                     first_batch={a: [v[f'{a}_{s}']['det'] for s in range(1, 11)] for a in ARMS}))
run = [r for r in rows if r['status'] == 'run']; feas = [r for r in run if r['stratum'] not in ('U', 'Y')]; ctrl = [r for r in run if r['stratum'] in ('U', 'Y')]
out = dict(n_total=len(rows), n_run=len(run), n_feasible=len(feas), n_controls=len(ctrl), invalid=[r['id'] for r in rows if r['status'] != 'run'])
out['controls_killed'] = [r['id'] for r in ctrl if r['DIR'] or r['IMG'] or any(r['kills'].values())]
out['strata'] = {}
for st in 'ABCDX':
    g = [r for r in feas if r['stratum'] == st]
    if g: out['strata'][st] = dict(n=len(g), kill_rate={a: float(np.mean([r['kills'][a] / 10 for r in g])) for a in ARMS}, DIR=float(np.mean([r['DIR'] for r in g])), IMG=float(np.mean([r['IMG'] for r in g])),
                                  mutants_never_killed_by_arm={a: sum(1 for r in g if r['kills'][a] == 0) for a in ARMS})
per_seed = {a: np.array([np.mean([r['first_batch'][a][s] is not None for r in feas]) for s in range(10)]) for a in ARMS}
out['per_seed_score'] = {a: dict(mean=float(v.mean()), sd=float(v.std(ddof=1)), vals=[float(x) for x in v]) for a, v in per_seed.items()}
pairs = [('CD', 'CR'), ('CDP', 'CR'), ('CDP', 'CD'), ('GA', 'CR'), ('CD', 'GA'), ('CDP', 'GA')]; ps = []; pr = []
for x, y in pairs:
    kx = np.array([r['kills'][x] / 10 for r in feas]); ky = np.array([r['kills'][y] / 10 for r in feas]); d = kx - ky; nz = d != 0
    p = float(stats.wilcoxon(kx[nz], ky[nz]).pvalue) if nz.sum() else 1.0; ps.append(p)
    pr.append(dict(a=x, b=y, mean_diff=float(d.mean()), a_better=int((d > 0).sum()), b_better=int((d < 0).sum()), p=p))
o = np.argsort(ps); m = len(ps); run_ = 0
for rk, j in enumerate(o): run_ = max(run_, (m - rk) * ps[j]); pr[j]['holm_p'] = min(1.0, run_)
out['pairs'] = pr
out['spearman_hit_vs_kills'] = {}
for a in ARMS:
    xs = [r['hit_seeds'][a] for r in feas if r['hit_seeds']]; ys = [r['kills'][a] for r in feas if r['hit_seeds']]
    if len(set(xs)) > 1 and len(set(ys)) > 1: rho, p = stats.spearmanr(xs, ys); out['spearman_hit_vs_kills'][a] = dict(rho=float(rho), p=float(p), n=len(xs))
    else: out['spearman_hit_vs_kills'][a] = dict(rho=None, p=None, n=len(xs))
json.dump(dict(summary=out, rows=rows), open(f'{R}/te_analysis.json', 'w'), indent=1)
L = ['# Supplementary table-entry (TE) mutation campaign', '', f"{out['n_run']} of {out['n_total']} mutants valid ({len(feas)} feasible symbols + {len(ctrl)} provably unreachable controls); controls killed by any suite: {out['controls_killed'] or 'none'}", '',
     '| Stratum | n | CR kill rate | GA | CD | CD+ | DIR | IMG | never killed by CR/GA/CD/CD+ |', '|---|---|---|---|---|---|---|---|---|']
for st, v in out['strata'].items():
    L.append(f"| {st} | {v['n']} | " + ' | '.join(f"{v['kill_rate'][a]:.3f}" for a in ARMS) + f" | {v['DIR']:.2f} | {v['IMG']:.2f} | " + '/'.join(str(v['mutants_never_killed_by_arm'][a]) for a in ARMS) + ' |')
L += ['', '| Arm | TE mutation score (mean +- SD over 10 seeds) |', '|---|---|'] + [f"| {NM[a]} | {out['per_seed_score'][a]['mean']:.3f} +- {out['per_seed_score'][a]['sd']:.3f} |" for a in ARMS]
L += ['', '| a vs b | mean diff of kill rate | a better / b better (mutants) | p | Holm |', '|---|---|---|---|---|'] + [f"| {NM[p['a']]} vs {NM[p['b']]} | {p['mean_diff']:+.3f} | {p['a_better']}/{p['b_better']} | {p['p']:.3g} | {p['holm_p']:.3g} |" for p in pr]
L += ['', 'Spearman (final-run symbol-hit frequency vs kill count, per arm): ' + '; '.join(f"{NM[a]} rho={v['rho']:.2f} (p={v['p']:.2g}, n={v['n']})" if v['rho'] is not None else f'{NM[a]} n/a' for a, v in out['spearman_hit_vs_kills'].items())]
open(f'{R}/te_analysis.md', 'w', encoding='utf-8').write('\n'.join(L)); print('\n'.join(L))
fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.8)); col = {'CR': '#888888', 'GA': '#d98b2b', 'CD': '#2b6cb0', 'CDP': '#2f855a'}
sts = [s for s in 'ABCDX' if s in out['strata']]; w = .2
for i, a in enumerate(ARMS): ax[0].bar(np.arange(len(sts)) + (i - 1.5) * w, [out['strata'][s]['kill_rate'][a] for s in sts], w, color=col[a], label=NM[a])
ax[0].set_xticks(range(len(sts))); ax[0].set_xticklabels([f'{s} (n={out["strata"][s]["n"]})' for s in sts], fontsize=7); ax[0].set_ylabel('Kill rate over 10 seeds'); ax[0].legend(frameon=False, fontsize=7)
for a in ARMS:
    xs = [r['hit_seeds'][a] + (hash((r['id'], a)) % 7 - 3) * .04 for r in feas if r['hit_seeds']]; ys = [r['kills'][a] for r in feas if r['hit_seeds']]; ax[1].scatter(xs, ys, s=9, c=col[a], alpha=.6, label=NM[a])
ax[1].set_xlabel('Seeds with symbol hit (of 10)'); ax[1].set_ylabel('Seeds with mutant killed')
[x.grid(alpha=.25) for x in ax]; [x.spines[['top', 'right']].set_visible(False) for x in ax]
fig.tight_layout(); fig.savefig(f'{FIG}/fig_te.png', dpi=300); fig.savefig(f'{FIG}/fig_te.pdf')
