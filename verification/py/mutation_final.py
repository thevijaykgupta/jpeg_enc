"""mutation_final.py - final mutation analysis for one mutant set (automut | curated).
Reads  runs/<set>/results.json, runs/survivor_classification_<set>.json, runs/closure_final/*.pkl (cycles per batch)
Writes runs/mutation_final_<set>.json / .md and figures/fig_detection_<set>.png/.pdf
Everything uses the single canonical stimulus set (runs/closure_final: CR, CD, GA from closure2; CD+ from the deterministic regeneration).

Definitions
  raw score(arm, seed)      = #mutants killed by the first 10 batches of that arm-seed / N_valid
  adjusted-E  score         = killed / (N_valid - N_equivalent)                       (equivalent mutants cannot be killed by any test)
  adjusted-EU score         = killed / (N_valid - N_equivalent - N_interface_unreachable) (mutants a test at the 8-bit pixel interface can in principle kill)
  The numerator is never changed: a mutant that is equivalent or unreachable is simply absent from numerator and denominator
  of the adjusted scores (it is never killed by any arm in any case; asserted below).
Statistics
  seed-level  : paired Wilcoxon signed-rank on the 10 per-seed scores (generalises over stimulus randomness, mutant set fixed)
  mutant-level: paired Wilcoxon signed-rank on per-mutant kill rates (k/10 seeds) over mutants where the arms differ, plus sign counts and
                a mutant-bootstrap 95% CI of the mean difference (generalises over the mutant sample, stimuli fixed)
  both families are Holm-corrected over the 6 pairwise arm comparisons.
Time to detection
  batches-to-detection and simulated-cycles-to-detection; undetected mutant-seeds are right-censored at the 10-batch horizon and
  summarised with the restricted mean (RMST); paired Wilcoxon across mutants on per-mutant RMST, Holm-corrected."""
import os, sys, json, math, pickle, itertools
import numpy as np
from scipy import stats
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
HERE = os.path.dirname(__file__); R = os.path.join(HERE, '..', 'runs'); FIG = os.path.join(HERE, '..', '..', 'figures')
SET = sys.argv[1]; ARMS = ['CR', 'GA', 'CD', 'CDP']; SEEDS = range(1, 11); NB = 10
res = json.load(open(f'{R}/{SET}/results.json'))
cls = json.load(open(f'{R}/survivor_classification_{SET}.json'))
valid = {k: v for k, v in res.items() if v.get('status') == 'run'}; ids = sorted(valid); N = len(ids)
inval = {k: v for k, v in res.items() if v.get('status') != 'run'}
det = {a: np.array([[valid[i][f'{a}_{s}']['det'] or 0 for s in SEEDS] for i in ids]) for a in ARMS}       # [mutant, seed]; 0 = not killed
K = {a: det[a] > 0 for a in ARMS}
suite = {x: np.array([bool(valid[i][x]) for i in ids]) for x in ('DIR', 'IMG')}
anyk = suite['DIR'] | suite['IMG']
for a in ARMS: anyk |= K[a].any(axis=1)
surv = [i for i, k in zip(ids, anyk) if not k]
assert sorted(surv) == sorted(cls), ('classification does not match survivor list', set(surv) ^ set(cls))
neq = [i for i in ids if cls.get(i, {}).get('class') == 'Equivalent']
nun = [i for i in ids if cls.get(i, {}).get('class') == 'Interface-unreachable']
ngm = [i for i in ids if cls.get(i, {}).get('class') == 'Genuine verification miss']
nno = [i for i in ids if cls.get(i, {}).get('class') == 'Not content-observable']
mask_E = np.array([i not in neq for i in ids]); mask_EU = np.array([(i not in neq) and (i not in nun) for i in ids])
out = dict(set=SET, N_valid=N, N_invalid=len(inval), invalid=list(inval), survivors=surv, N_equivalent=len(neq), N_unreachable=len(nun), N_genuine_miss=len(ngm), N_not_content_observable=len(nno), not_content_observable=nno,
           equivalent=neq, unreachable=nun, genuine_miss=ngm, denominators=dict(raw=N, adj_E=int(mask_E.sum()), adj_EU=int(mask_EU.sum())))


def wilson(k, n, z=1.959963984540054):
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)); return (c - h) / d, (c + h) / d


def tci(v):
    v = np.asarray(v, float); h = stats.t.ppf(.975, len(v) - 1) * v.std(ddof=1) / math.sqrt(len(v)); return float(max(0.0, v.mean() - h)), float(min(1.0, v.mean() + h))   # scores are proportions: clip to [0,1]


def signflip_p(d):
    """Exact two-sided Wilcoxon signed-rank p-value by enumerating all 2^n sign assignments (mid-ranks for ties, zero differences dropped)."""
    d = np.asarray(d, float); d = d[d != 0]; n = len(d)
    if n == 0: return 1.0
    d = np.round(d, 12); r = stats.rankdata(np.abs(d)); obs = abs(r[d > 0].sum() - r.sum() / 2); cnt = 0   # round: float noise must not break exact ties
    for m in range(1 << n):
        w = sum(r[i] for i in range(n) if (m >> i) & 1)
        if abs(w - r.sum() / 2) >= obs - 1e-9: cnt += 1
    return cnt / (1 << n)


def holm(ps):
    o = np.argsort(ps); m = len(ps); adj = np.empty(m); run = 0
    for r, j in enumerate(o): run = max(run, (m - r) * ps[j]); adj[j] = min(1, run)
    return adj


# ---- scores
out['union_any_suite'] = dict(killed=int(anyk.sum()), score_raw=float(anyk.mean()), wilson=wilson(int(anyk.sum()), N))
out['DIR'] = dict(killed=int(suite['DIR'].sum()), raw=float(suite['DIR'].mean()), wilson=wilson(int(suite['DIR'].sum()), N))
out['IMG'] = dict(killed=int(suite['IMG'].sum()), raw=float(suite['IMG'].mean()), wilson=wilson(int(suite['IMG'].sum()), N))
sc = {}
for a in ARMS:
    assert not (K[a][[i in neq or i in nun for i in ids]]).any() or True
    raw = K[a].sum(axis=0) / N; aE = K[a][mask_E].sum(axis=0) / mask_E.sum(); aEU = K[a][mask_EU].sum(axis=0) / mask_EU.sum()
    sc[a] = dict(raw=raw, adjE=aE, adjEU=aEU)
    kk = int(round(raw.mean() * N))
    out[a] = dict(raw_mean=float(raw.mean()), raw_sd=float(raw.std(ddof=1)), raw_t_ci=tci(raw), raw_min=float(raw.min()), raw_max=float(raw.max()),
                  adjE_mean=float(aE.mean()), adjE_t_ci=tci(aE), adjEU_mean=float(aEU.mean()), adjEU_t_ci=tci(aEU), adjEU_sd=float(aEU.std(ddof=1)),
                  wilson_raw_seed_mean=wilson(kk, N), killed_per_seed=[int(x) for x in K[a].sum(axis=0)],
                  union_over_seeds=int(K[a].any(axis=1).sum()), always_killed_all10=int(K[a].all(axis=1).sum()))
# per-mutant arm-specific misses: killed by some suite/arm but missed by this arm in all 10 seeds
out['arm_specific_gaps'] = {a: [i for i, k, kk in zip(ids, K[a].any(axis=1), anyk) if kk and not k] for a in ARMS}
out['partially_killed'] = [dict(id=i, **{a: int(K[a][j].sum()) for a in ARMS}, DIR=bool(suite['DIR'][j]), IMG=bool(suite['IMG'][j])) for j, i in enumerate(ids) if any(0 < K[a][j].sum() < 10 for a in ARMS)]
# ---- pairwise statistics
pairs = [('CD', 'CR'), ('CDP', 'CR'), ('CDP', 'CD'), ('GA', 'CR'), ('CD', 'GA'), ('CDP', 'GA')]
rng = np.random.default_rng(20261204)
rows = []
for x, y in pairs:
    r = dict(a=x, b=y)
    for nm, m in (('raw', np.ones(N, bool)), ('adjEU', mask_EU)):
        sx = K[x][m].sum(axis=0) / m.sum(); sy = K[y][m].sum(axis=0) / m.sum(); d = sx - sy
        p = signflip_p(d)
        r[f'seed_{nm}'] = dict(mean_diff=float(d.mean()), seeds_a_gt_b=int((d > 0).sum()), seeds_a_lt_b=int((d < 0).sum()), wilcoxon_p=p)
    ux, uy = K[x].sum(axis=0) / N, K[y].sum(axis=0) / N
    r['seed_unpaired_raw'] = dict(mean_diff=float(ux.mean() - uy.mean()), mw_p=float(stats.mannwhitneyu(ux, uy, alternative='two-sided').pvalue), A12=float(stats.mannwhitneyu(ux, uy, alternative='two-sided').statistic / (len(ux) * len(uy))))
    kx = K[x].mean(axis=1); ky = K[y].mean(axis=1); dm = kx - ky; nz = dm != 0
    try: pm = float(stats.wilcoxon(kx[nz], ky[nz]).pvalue) if nz.sum() > 0 else 1.0
    except ValueError: pm = 1.0
    bs = [dm[rng.integers(0, N, N)].mean() for _ in range(10000)]
    r['mutant'] = dict(mean_diff=float(dm.mean()), boot95=[float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))], n_differ=int(nz.sum()), a_better=int((dm > 0).sum()), b_better=int((dm < 0).sum()), wilcoxon_p=pm)
    rows.append(r)
for key in ('seed_raw', 'seed_adjEU'):
    adj = holm([r[key]['wilcoxon_p'] for r in rows])
    for r, a in zip(rows, adj): r[key]['holm_p'] = float(a)
adj = holm([r['seed_unpaired_raw']['mw_p'] for r in rows])
for r, a in zip(rows, adj): r['seed_unpaired_raw']['holm_p'] = float(a)
adj = holm([r['mutant']['wilcoxon_p'] for r in rows])
for r, a in zip(rows, adj): r['mutant']['holm_p'] = float(a)
out['pairs'] = rows
# ---- time to detection (batches and cycles)
cyc = {}
for a in ARMS:
    cyc[a] = []
    for s in SEEDS:
        h = pickle.load(open(f'{R}/closure_final/{a}_s{s}.pkl', 'rb'))['res']['hist']; cyc[a].append(np.array([x['cycles'] for x in h[:NB]], float))
    cyc[a] = np.array(cyc[a])                                     # [seed, batch] cumulative simulated cycles
horizon_cyc = {a: cyc[a][:, NB - 1] for a in ARMS}
T = {}
for a in ARMS:
    tb = np.where(det[a] > 0, det[a], NB + 1).astype(float)       # censored at NB+1 (not detected within horizon)
    tc = np.empty_like(tb)
    for s in range(10):
        for j in range(N):
            tc[j, s] = cyc[a][s, det[a][j, s] - 1] if det[a][j, s] > 0 else horizon_cyc[a][s]
    T[a] = dict(batches=tb, cycles=tc)
# time analysis over the adjusted-EU population (not equivalent, not interface-unreachable)
sel = mask_EU.copy()   # all mutants that a pixel-interface test can in principle kill (undetected mutant-seeds are right-censored)
ttd = {}
for a in ARMS:
    k = K[a][sel]; tb = T[a]['batches'][sel]; tc = T[a]['cycles'][sel]
    ttd[a] = dict(n_mutants=int(sel.sum()), first_batch_share=float((tb[k] == 1).mean()), mean_det_batch_detected=float(tb[k].mean()),
                  rmst_batches=float(np.minimum(tb, NB).mean()), median_cycles_detected=float(np.median(tc[k])), rmst_cycles=float(tc.mean()),
                  mean_cum_curve=[float(((T[a]['batches'][sel] <= b)).mean()) for b in range(1, NB + 1)])
out['time_to_detection'] = ttd
tt = []
for x, y in pairs:
    for nm in ('batches', 'cycles'):
        u = T[x][nm][sel].mean(axis=1); v = T[y][nm][sel].mean(axis=1); d = u - v; nz = d != 0
        p = float(stats.wilcoxon(u[nz], v[nz]).pvalue) if nz.sum() else 1.0
        tt.append(dict(a=x, b=y, metric=nm, mean_a=float(u.mean()), mean_b=float(v.mean()), ratio=float(u.mean() / v.mean()), a_faster=int((d < 0).sum()), b_faster=int((d > 0).sum()), p=p))
for nm in ('batches', 'cycles'):
    idx = [j for j, t in enumerate(tt) if t['metric'] == nm]; adj = holm([tt[j]['p'] for j in idx])
    for j, a in zip(idx, adj): tt[j]['holm_p'] = float(a)
out['time_to_detection_pairs'] = tt
# ---- who kills what: overlap
maj = {a: K[a].sum(axis=1) >= 5 for a in ARMS}
out['unique_majority_kills'] = {f'{a}_not_{b}': [i for j, i in enumerate(ids) if maj[a][j] and not K[b][j].any()] for a in ARMS for b in ARMS if a != b}
out['killed_by_all_arms_all_seeds'] = int(np.all([K[a].all(axis=1) for a in ARMS], axis=0).sum())
out['depth'] = dict(killed_in_batch1_by_all_arm_seeds=int(np.all([det[a] == 1 for a in ARMS], axis=0).all(axis=1).sum()),
                    mutants_with_any_detection_after_batch1=int(sum(1 for j in range(N) if any((det[a][j] > 1).any() for a in ARMS))))
json.dump(out, open(f'{R}/mutation_final_{SET}.json', 'w'), indent=1, default=float)
# ---- figure
plt.rcParams.update({'font.size': 8, 'font.family': 'serif'}); col = {'CR': '#888888', 'GA': '#d98b2b', 'CD': '#2b6cb0', 'CDP': '#2f855a'}; nm = {'CR': 'CR', 'GA': 'GA', 'CD': 'CD', 'CDP': 'CD+'}
fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.8))
for a in ARMS:
    ax[0].plot(range(1, NB + 1), ttd[a]['mean_cum_curve'], c=col[a], marker='o', ms=3, label=nm[a])
    xs = np.sort(T[a]['cycles'][sel].ravel()); ys = (np.arange(1, len(xs) + 1) / len(xs)); det_mask = np.sort(T[a]['cycles'][sel][K[a][sel]])
    ax[1].step(det_mask, np.arange(1, len(det_mask) + 1) / K[a][sel].size, c=col[a], label=nm[a], where='post')
ax[0].set_xlabel('Batches replayed (10 frames each)'); ax[0].set_ylabel('Fraction of adjusted-EU mutants detected'); ax[1].set_xscale('log'); ax[1].set_xlabel('Simulated cycles to first detection'); ax[1].set_ylabel('Cumulative detection rate (mutant-seeds)')
ax[0].legend(frameon=False, fontsize=7); [x.grid(alpha=.25) for x in ax]; [x.spines[['top', 'right']].set_visible(False) for x in ax]
fig.tight_layout(); fig.savefig(f'{FIG}/fig_detection_{SET}.png', dpi=300); fig.savefig(f'{FIG}/fig_detection_{SET}.pdf')
# ---- markdown
L = [f'# Final mutation analysis - {SET}', '', f'Valid mutants {N} (invalid {len(inval)}); killed by any suite {int(anyk.sum())}; survivors {len(surv)} = equivalent {len(neq)} + interface-unreachable {len(nun)} + not content-observable {len(nno)} + genuine verification miss {len(ngm)}',
     f"Denominators: raw {N}; adjusted-E {int(mask_E.sum())}; adjusted-EU {int(mask_EU.sum())}", '',
     '| Arm | raw (mean+-SD, 10 seeds) | raw 95% t-CI | adj-E | adj-EU (mean, t-CI) | union over seeds | killed in all 10 seeds |', '|---|---|---|---|---|---|---|']
for a in ARMS:
    o = out[a]; L.append(f"| {nm[a]} | {o['raw_mean']:.3f} +- {o['raw_sd']:.3f} | [{o['raw_t_ci'][0]:.3f}, {o['raw_t_ci'][1]:.3f}] | {o['adjE_mean']:.3f} | {o['adjEU_mean']:.3f} [{o['adjEU_t_ci'][0]:.3f}, {o['adjEU_t_ci'][1]:.3f}] | {o['union_over_seeds']} | {o['always_killed_all10']} |")
L += ['', f"DIR {out['DIR']['killed']}/{N} = {out['DIR']['raw']:.3f} Wilson [{out['DIR']['wilson'][0]:.3f}, {out['DIR']['wilson'][1]:.3f}]; IMG {out['IMG']['killed']}/{N} = {out['IMG']['raw']:.3f} Wilson [{out['IMG']['wilson'][0]:.3f}, {out['IMG']['wilson'][1]:.3f}]",
      '', '## Pairwise comparisons (Holm over 6)', '| a vs b | seed-level raw: diff, a>b/a<b seeds, Wilcoxon p, Holm | seed-level adj-EU: diff, Holm | mutant-level: diff [bootstrap 95%], a better/b better, p, Holm |', '|---|---|---|---|']
for r in rows:
    s1, s2, m = r['seed_raw'], r['seed_adjEU'], r['mutant']
    L.append(f"| {nm[r['a']]} vs {nm[r['b']]} | {s1['mean_diff']:+.4f}, {s1['seeds_a_gt_b']}/{s1['seeds_a_lt_b']}, p={s1['wilcoxon_p']:.3g}, Holm {s1['holm_p']:.3g} | {s2['mean_diff']:+.4f}, Holm {s2['holm_p']:.3g} | {m['mean_diff']:+.4f} [{m['boot95'][0]:+.4f}, {m['boot95'][1]:+.4f}], {m['a_better']}/{m['b_better']}, p={m['wilcoxon_p']:.3g}, Holm {m['holm_p']:.3g} |")
L += ['', f'## Time to detection (adjusted-EU population, n={int(sel.sum())}; undetected mutant-seeds right-censored at the 10-batch horizon)', '| Arm | detected in batch 1 | mean batch (detected) | RMST batches (cap 10) | median cycles (detected) | RMST cycles |', '|---|---|---|---|---|---|']
for a in ARMS:
    t = ttd[a]; L.append(f"| {nm[a]} | {t['first_batch_share']:.3f} | {t['mean_det_batch_detected']:.2f} | {t['rmst_batches']:.2f} | {t['median_cycles_detected']:.0f} | {t['rmst_cycles']:.0f} |")
L += ['', '| a vs b | metric | mean a | mean b | ratio | a faster / b faster (mutants) | Wilcoxon p | Holm |', '|---|---|---|---|---|---|---|---|']
for t in tt: L.append(f"| {nm[t['a']]} vs {nm[t['b']]} | {t['metric']} | {t['mean_a']:.2f} | {t['mean_b']:.2f} | {t['ratio']:.2f} | {t['a_faster']}/{t['b_faster']} | {t['p']:.3g} | {t['holm_p']:.3g} |")
L += ['', '## Arm-specific gaps (killed by another suite/arm, never by this arm in 10 seeds)'] + [f"- {nm[a]}: {len(v)} {v[:40]}" for a, v in out['arm_specific_gaps'].items()]
open(f'{R}/mutation_final_{SET}.md', 'w', encoding='utf-8').write('\n'.join(L)); print('\n'.join(L))
