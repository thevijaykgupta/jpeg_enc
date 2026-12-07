"""l1_kmin.py - minimum number k of consecutive large AC coefficients (alternating sign, magnitude M) that makes the L1 mutant
differ from the fixed RTL at unit level, and whether a pixel block can reach k coefficients of that size (reference-model hill climb)."""
import os, sys, json, shutil, random
sys.path.insert(0, os.path.dirname(__file__))
import vlib as V, automut as A, mutate as MT, huff_unit as H, jpegref as J
R = os.path.join(V.ROOT, 'verification', 'runs')
d = os.path.join(R, 'probe_work', 'l1k'); shutil.rmtree(d, ignore_errors=True); shutil.copytree(A.BASE, d); assert not MT.apply('L1', d)
out = dict(kmin={})
for mag in (96,):
    for k in (48, 56, 60, 62, 63):
        blocks = []
        for b in range(6):
            zz = [66 if b % 2 == 0 else -66] + [(mag if i % 2 else -mag) if i <= k else 0 for i in range(1, 64)]
            blocks.append((b == 5, zz))
        r, _ = H.run_set(f'L1K_m{mag}_k{k}', blocks, d, 'l1k', 0)
        out['kmin'][f'm{mag}_k{k}'] = dict(L1_detected=not r['pass_'])
        print(mag, k, 'L1 differs from reference:', not r['pass_'], flush=True)
# reference-model hill climb: maximise the number of AC coefficients with |q| >= 64 among all 63 (pixels in 0..255)
rng = random.Random(7)
def nbig(b, thr=64):
    zz = J.block_coeffs(b); return sum(1 for i in range(1, 64) if abs(zz[i]) >= thr)
best = 0; bestb = None; bestmax = 0
for restart in range(60):
    b = [rng.choice((0, 255)) for _ in range(64)]; cur = nbig(b)
    for it in range(6):
        imp = False; order = list(range(64)); rng.shuffle(order)
        for i in order:
            b[i] = 255 - b[i]; s = nbig(b)
            if s > cur: cur = s; imp = True
            else: b[i] = 255 - b[i]
        if not imp: break
    mx = max(abs(J.block_coeffs(b)[i]) for i in range(1, 64)); bestmax = max(bestmax, mx)
    if cur > best: best, bestb = cur, list(b)
out['hillclimb_max_coefficients_with_abs_q_ge_64'] = best
out['largest_single_AC_abs_q_seen_in_climb'] = bestmax
json.dump(out, open(f'{R}/l1_kmin.json', 'w'), indent=1); print('max reachable #AC |q|>=64 (hill-climb, lower bound on the true max):', best)
