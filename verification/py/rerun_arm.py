"""rerun_arm.py - replay ONE arm (default CDP) from an alternative closure directory against all valid mutants of a set and
merge the per-seed detections into results.json (backup kept). Usage: python rerun_arm.py <automut|curated> <arm> <closure_dir_name> <workers>"""
import os, sys, json, shutil, pickle, time
sys.path.insert(0, os.path.dirname(__file__))
import vlib as V, automut as A, mutate as MT, mutants as MU
SET, ARM, CDIR, W = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
R = os.path.join(V.ROOT, 'verification', 'runs'); RP = f'{R}/{SET}/results.json'
def load(seed):
    d = pickle.load(open(f'{R}/{CDIR}/{ARM}_s{seed}.pkl', 'rb')); h = d['res']['hist']
    cyc = [h[0]['cycles']] + [h[i]['cycles'] - h[i - 1]['cycles'] for i in range(1, len(h))]
    bad = {f['batch'] for f in d['res']['fails']}
    return [None if i in bad else b for i, b in enumerate(d['batches'])], cyc
def prep(mid):
    d = os.path.join(R, SET, 'work_arm', mid); shutil.rmtree(d, ignore_errors=True); shutil.copytree(A.BASE, d)
    if SET == 'automut':
        c = next(x for x in json.load(open(f'{R}/automut/mutants_sample.json')) if x['cid'] == mid); A.apply_edit(d, c)
    else:
        err = MT.apply(mid, d); assert not err, err
    vvp = os.path.join(d, 'tb.vvp'); ok, e = V.compile_tb(d, vvp); assert ok, e
    return d, vvp
def one(mid):
    t0 = time.time(); d, vvp = prep(mid); out = {}
    for sd in range(1, 11):
        batches, cyc = load(sd); det = None; mech = ''
        for bi in range(min(10, len(batches))):
            if batches[bi] is None: continue
            m = A.check(vvp, batches[bi], os.path.join(d, f'{ARM}{sd}'), max(60000, int(4 * cyc[bi])), sd * 1000 + bi)
            if m: det, mech = bi + 1, m; break
        out[f'{ARM}_{sd}'] = dict(det=det, mech=mech)
    shutil.rmtree(d, ignore_errors=True); return mid, out, round(time.time() - t0, 1)
if __name__ == '__main__':
    from concurrent.futures import ProcessPoolExecutor, as_completed
    res = json.load(open(RP)); bk = f'{R}/{SET}/results_before_{ARM}_swap.json'
    if not os.path.exists(bk): shutil.copy(RP, bk)
    done = f'{R}/{SET}/{ARM}_swap_done.json'; new = json.load(open(done)) if os.path.exists(done) else {}
    todo = [k for k, v in res.items() if v.get('status') == 'run' and k not in new]
    with ProcessPoolExecutor(W) as ex:
        for f in as_completed([ex.submit(one, m) for m in todo]):
            mid, out, w = f.result(); new[mid] = out; json.dump(new, open(done, 'w')); print(mid, sum(1 for v in out.values() if v['det']), '/10', w, flush=True)
    for k, out in new.items(): res[k].update(out)
    json.dump(res, open(RP, 'w'), indent=0); print('merged', len(new))
