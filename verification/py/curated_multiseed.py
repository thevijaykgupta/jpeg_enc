"""curated_multiseed.py - replay the preserved 41-mutant benchmark (+ L1, L3 re-introductions) with the
multi-arm / multi-seed protocol of automut.py (golden = work/sim_rtl_fix)."""
import os, sys, json, shutil, time
sys.path.insert(0, os.path.dirname(__file__))
import vlib as V, stimgen as S, automut as A, mutate as MT, mutants as MU
OUT = os.path.join(V.ROOT, 'verification', 'runs', 'curated')

def one(mid):
    t0 = time.time(); m = next(x for x in MU.M if x['id'] == mid)
    d = os.path.join(OUT, 'work', mid); shutil.rmtree(d, ignore_errors=True); shutil.copytree(A.BASE, d)
    res = dict(cid=mid, file=m['file'], line=0, op=m['cat'], text=m['desc'][:90], status='run')
    try:
        err = MT.apply(mid, d)
        if err: res.update(status='invalid', reason=err); return res
        vvp = os.path.join(d, 'tb.vvp'); ok, errs = V.compile_tb(d, vvp)
        if not ok: res.update(status='invalid', reason='compile: ' + '; '.join(errs[:2])); return res
        res['DIR'] = A.check(vvp, S.directed_suite(), os.path.join(d, 'DIR'), 400000, 5)
        crop, px = MT.image_crop()
        res['IMG'] = A.check(vvp, [dict(name='D6', pix=px, gaps=[0] * len(px))], os.path.join(d, 'IMG'), 600000, 5)
        for arm in A.ARMS:
            for sd in A.SEEDS:
                batches, cyc = A.load_arm(arm, sd); det = None; mech = ''
                for bi in range(10):
                    if batches[bi] is None: continue
                    mm = A.check(vvp, batches[bi], os.path.join(d, f'{arm}{sd}'), max(60000, int(4 * cyc[bi])), sd * 1000 + bi)
                    if mm: det, mech = bi + 1, mm; break
                res[f'{arm}_{sd}'] = dict(det=det, mech=mech)
    except Exception as ex:
        res.update(status='error', reason=repr(ex)[:200])
    shutil.rmtree(d, ignore_errors=True); res['wall_s'] = round(time.time() - t0, 1); return res

if __name__ == '__main__':
    from concurrent.futures import ProcessPoolExecutor, as_completed
    os.makedirs(OUT, exist_ok=True); rp = os.path.join(OUT, 'results.json')
    results = json.load(open(rp)) if os.path.exists(rp) else {}
    w = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    todo = [m['id'] for m in MU.M if m['id'] not in results]
    with ProcessPoolExecutor(w) as ex:
        for f in as_completed([ex.submit(one, i) for i in todo]):
            r = f.result(); results[r['cid']] = r; json.dump(results, open(rp, 'w'), indent=0)
            k = [x for x in r if '_' in x and isinstance(r[x], dict)]
            print(r['cid'], r['status'], 'DIR', r.get('DIR'), 'IMG', r.get('IMG'), 'det', sum(1 for x in k if r[x]['det']), '/', len(k), r.get('wall_s'), flush=True)
