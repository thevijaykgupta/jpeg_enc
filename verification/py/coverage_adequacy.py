"""coverage_adequacy.py - 508-bin coverage-model adequacy report from the canonical closure set (runs/closure_final).
508 bins = 416 feasible + 92 provably unreachable from the 8-bit pixel interface (campaign.exclusions(): exact coefficient bound).
Writes runs/coverage_adequacy.json / .md"""
import os, sys, json, pickle, numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import campaign as C
R = os.path.join(os.path.dirname(__file__), '..', 'runs'); ARMS = ['CR', 'GA', 'CD', 'CDP']; SEEDS = range(1, 11)
ex, why = C.exclusions(); exs = {g: set(v) for g, v in ex.items()}
cov = {a: [pickle.load(open(f'{R}/closure_final/{a}_s{s}.pkl', 'rb'))['cov'] for s in SEEDS] for a in ARMS}
groups = list(cov['CR'][0]); tot508 = sum(len(cov['CR'][0][g]) for g in groups); n_ex = sum(len(v) for v in exs.values())
assert tot508 == 508 and n_ex == 92 and tot508 - n_ex == 416, (tot508, n_ex)
out = dict(total_bins=tot508, excluded=n_ex, feasible=tot508 - n_ex, bound=dict(dc_q_max=why['dc_q_max'], dc_diff_max=why['dc_diff_max'], ac_q_max=why['ac_q_max']), groups={}, arms={}, bins={})
for g in groups:
    feas = [b for b in cov['CR'][0][g] if b not in exs.get(g, set())]
    out['groups'][g] = dict(total=len(cov['CR'][0][g]), excluded=len(exs.get(g, [])), feasible=len(feas),
                            hit_mean={a: float(np.mean([sum(1 for b in feas if c[g][b] > 0) for c in cov[a]])) for a in ARMS})
for a in ARMS:
    fh = [sum(1 for g in groups for b in c[g] if b not in exs.get(g, set()) and c[g][b] > 0) for c in cov[a]]
    out['arms'][a] = dict(feasible_hit_mean=float(np.mean(fh)), feasible_hit_sd=float(np.std(fh, ddof=1)), per_seed=fh, pct_of_416=float(np.mean(fh) / 416 * 100), pct_of_508=float(np.mean(fh) / 508 * 100),
                          union_hit=sum(1 for g in groups for b in cov[a][0][g] if b not in exs.get(g, set()) and any(c[g][b] > 0 for c in cov[a])),
                          hit_in_all10=sum(1 for g in groups for b in cov[a][0][g] if b not in exs.get(g, set()) and all(c[g][b] > 0 for c in cov[a])))
# per feasible bin: number of seeds (of 10) in which it was hit, per arm
for g in groups:
    for b in cov['CR'][0][g]:
        if b in exs.get(g, set()): continue
        out['bins'][f'{g}:{b}'] = {a: sum(1 for c in cov[a] if c[g][b] > 0) for a in ARMS}
unc_all = [k for k, v in out['bins'].items() if all(v[a] == 0 for a in ARMS)]
unc_cdp = [k for k, v in out['bins'].items() if v['CDP'] < 10]
out['feasible_never_hit_by_any_arm_seed'] = unc_all; out['feasible_not_hit_in_every_CDP_seed'] = {k: out['bins'][k] for k in unc_cdp}
out['unhit_by_CD_but_hit_by_CDP'] = [k for k, v in out['bins'].items() if v['CD'] == 0 and v['CDP'] > 0]
json.dump(out, open(f'{R}/coverage_adequacy.json', 'w'), indent=1)
L = ['# Coverage adequacy (508-bin model, canonical stimulus set)', '', f"508 bins = {out['feasible']} feasible + {n_ex} excluded (provably unreachable: DC |q|<={why['dc_q_max']}, DC diff<={why['dc_diff_max']}, AC |q|<={why['ac_q_max']}).", '',
     '| Arm | feasible bins hit (mean +- SD) | % of 416 | % of 508 | union over seeds | hit in all 10 seeds |', '|---|---|---|---|---|---|']
for a in ARMS:
    o = out['arms'][a]; L.append(f"| {a} | {o['feasible_hit_mean']:.1f} +- {o['feasible_hit_sd']:.1f} | {o['pct_of_416']:.1f} | {o['pct_of_508']:.1f} | {o['union_hit']} | {o['hit_in_all10']} |")
L += ['', '| Group | total | excluded | feasible | CR | GA | CD | CD+ |', '|---|---|---|---|---|---|---|---|']
for g, o in out['groups'].items(): L.append(f"| {g} | {o['total']} | {o['excluded']} | {o['feasible']} | " + ' | '.join(f"{o['hit_mean'][a]:.1f}" for a in ARMS) + ' |')
L += ['', f"Feasible bins hit by NO arm in NO seed ({len(unc_all)}): {unc_all}", '', f"Feasible bins not hit in every CD+ seed ({len(unc_cdp)}), hits per arm (of 10 seeds):"] + [f"- {k}: " + ', '.join(f"{a} {v[a]}" for a in ARMS) for k, v in out['feasible_not_hit_in_every_CDP_seed'].items()]
open(f'{R}/coverage_adequacy.md', 'w', encoding='utf-8').write('\n'.join(L)); print('\n'.join(L))
