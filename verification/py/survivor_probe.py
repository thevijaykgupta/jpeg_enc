"""survivor_probe.py - late-detection stage: replay every survivor against ALL 40 batches of every arm (seeds 1-3, all four arms)
and report whether any batch kills it. Usage: python survivor_probe.py <set automut|curated> <workers>"""
import os, sys, json, shutil, time
sys.path.insert(0, os.path.dirname(__file__))
import vlib as V, automut as A, mutate as MT, mutants as MU
SET = sys.argv[1]; W = int(sys.argv[2]) if len(sys.argv) > 2 else 6
R = os.path.join(V.ROOT, 'verification', 'runs'); res = json.load(open(f'{R}/{SET}/results.json'))
def survivors():
    out = []
    for k, v in res.items():
        if v.get('status') != 'run': continue
        if v['DIR'] or v['IMG']: continue
        if any(isinstance(x, dict) and x.get('det') for x in v.values()): continue
        out.append(k)
    return out
def probe(mid):
    d = os.path.join(R, 'probe_work', mid); shutil.rmtree(d, ignore_errors=True); shutil.copytree(A.BASE, d)
    if SET == 'automut':
        c = next(x for x in json.load(open(f'{R}/automut/mutants_sample.json')) if x['cid'] == mid); A.apply_edit(d, c)
    else:
        err = MT.apply(mid, d); assert not err, err
    vvp = os.path.join(d, 'tb.vvp'); ok, e = V.compile_tb(d, vvp)
    if not ok: return mid, dict(status='invalid')
    kills = []
    for arm in A.ARMS:
        for sd in (1, 2, 3):
            batches, cyc = A.load_arm(arm, sd)
            for bi in range(10, len(batches)):          # the first 10 were already replayed
                if batches[bi] is None: continue
                m = A.check(vvp, batches[bi], os.path.join(d, f'{arm}{sd}'), max(60000, int(4 * cyc[bi])), sd * 1000 + bi)
                if m: kills.append((arm, sd, bi + 1, m)); break
    shutil.rmtree(d, ignore_errors=True); return mid, dict(status='run', kills=kills)
if __name__ == '__main__':
    from concurrent.futures import ProcessPoolExecutor, as_completed
    sv = survivors(); print('survivors', sv, flush=True); out = {}
    with ProcessPoolExecutor(W) as ex:
        for f in as_completed([ex.submit(probe, m) for m in sv]):
            m, r = f.result(); out[m] = r; print(m, r, flush=True)
            json.dump(out, open(f'{R}/survivor_probe_{SET}.json', 'w'), indent=1)
