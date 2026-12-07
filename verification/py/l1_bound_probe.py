"""l1_bound_probe.py - is curated survivor L1 (no bit-buffer headroom gate) reachable through the 8-bit pixel interface?
Relaxed worst case: every one of the 63 AC coefficients at the per-coefficient interface bound (|q| = ac_q_max = 96, size 7) and the
DC alternating between +dc_q_max and -dc_q_max (difference 132, category 8). Such a block is *more* demanding than any jointly reachable
block (the per-coefficient bounds cannot all be met simultaneously). The same blocks, plus the same blocks at every smaller magnitude,
are run through the L1 mutant and the fixed RTL at unit level with BP 0 and 50. Output runs/l1_bound_probe.json"""
import os, sys, json, shutil
sys.path.insert(0, os.path.dirname(__file__))
import vlib as V, automut as A, mutate as MT, huff_unit as H
R = os.path.join(V.ROOT, 'verification', 'runs')
d = os.path.join(R, 'probe_work', 'l1b'); shutil.rmtree(d, ignore_errors=True); shutil.copytree(A.BASE, d); assert not MT.apply('L1', d)
res = {}
for tag, rtl in (('fix', A.BASE), ('L1', d)):
    for mag in (96, 80, 64, 63, 48, 32):
        for bp in (0, 50):
            for sgn in ('alt', 'same'):
                blocks = []
                for k in range(6):
                    dc = 66 if k % 2 == 0 else -66
                    zz = [dc] + [(mag if (i % 2 or sgn == 'same') else -mag) for i in range(1, 64)]
                    blocks.append((k == 5, zz))
                r, _ = H.run_set(f'L1B_m{mag}_{sgn}', blocks, rtl, 'l1b_' + tag, bp)
                res[f'{tag}_mag{mag}_{sgn}_bp{bp}'] = dict(pass_=r['pass_'], overflow=r['overflow_events'], end=r['end'])
json.dump(res, open(f'{R}/l1_bound_probe.json', 'w'), indent=1)
for k, v in res.items(): print(k, v['pass_'], v['overflow'], v['end'])
