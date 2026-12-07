"""
mutate_rerun.py - identical to mutate.py except the output directory and that every log is kept.
mutate.py - mutation / fault-injection campaign.
For every mutant: copy work/sim_rtl_fix, apply the edit, compile, and replay four
fixed stimulus suites generated on the un-mutated design:
  DIR : directed scenarios D1-D5 (AXI-compliant re-implementation of Table III)
  IMG : D6 real-image scenario (256x128 crop of the 992x464 image)
  CR  : 100 constrained-random frames (seed 101)
  CD  : 100 coverage-driven frames (closed loop on the golden design, seed 101)
Per run three checking mechanisms are evaluated separately:
  A = assertion-equivalent checkers (protocol, block-boundary, reset)
  T = liveness / timeout watchdog
  S = transaction-level scoreboard (coefficient + byte level)
and, for IMG, the image-only criterion (decodable + PSNR >= 30 dB).
"""
import os, sys, json, shutil, pickle, io, time
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np
import jpegref as J, vlib as V, stimgen as S, mutants as MU, campaign as C

OUT = os.path.join(V.ROOT, 'verification', 'runs', 'mutation_rerun')   # final-audit reproduction; all logs kept
BASE = os.path.join(V.ROOT, 'work', 'sim_rtl_fix')


def image_crop():
    from PIL import Image
    im = np.array(Image.open(os.path.join(V.ROOT, 'work', 'proj', 'data', 'RVCE.png')).convert('L'))[:464, :992]
    crop = im[160:288, 368:624]
    return crop, J.to_block_order(crop.tolist())


def make_suites():
    p = os.path.join(OUT, 'suites.pkl')
    if os.path.exists(p):
        return pickle.load(open(p, 'rb'))
    crop, px = image_crop()
    suites = dict(DIR=S.directed_suite(), IMG=[dict(name='D6_crop', pix=px, gaps=[0] * len(px))],
                  CR=S.CRGen(101).batch(100))
    ex, _ = C.exclusions()
    vvp = os.path.join(OUT, 'golden.vvp'); ok, e = V.compile_tb(BASE, vvp); assert ok, e
    cd, cov, g = [], V.new_cov(), S.CDGen(101, ex)
    for b in range(10):
        fr = g.batch(10, cov)
        st, lg = os.path.join(OUT, 'cdgen.stim'), os.path.join(OUT, 'cdgen.log')
        V.write_stim(fr, st); V.run_sim(vvp, st, lg, seed=101 + b)
        V.collect_coverage(cov, fr, V.parse_log(lg)); cd += fr
    suites['CD'] = cd
    pickle.dump(suites, open(p, 'wb'))
    return suites


def image_only_check(L, crop):
    from PIL import Image
    data = [b for b, tl, c in L['out']]
    if not data:
        return dict(decodes=False, psnr=None, passed=False)
    try:
        jpg = J.jfif_wrap(data, crop.shape[1], crop.shape[0])
        im = Image.open(io.BytesIO(jpg)); im.load()
        dec = np.array(im.convert('L')).astype(float)
        if dec.shape != crop.shape:
            return dict(decodes=True, psnr=None, passed=False)
        mse = np.mean((dec - crop) ** 2)
        psnr = 99.0 if mse == 0 else 10 * np.log10(255 ** 2 / mse)
        return dict(decodes=True, psnr=round(float(psnr), 2), passed=bool(psnr >= 30.0))
    except Exception as e:
        return dict(decodes=False, psnr=None, passed=False, err=str(e)[:80])


CAPS = {'DIR': 20000, 'IMG': 300000, 'CR': 250000, 'CD': 100000}   # ~3x the golden cycle count of each suite


def evaluate(vvp, suites, crop, tagdir, seed=5):
    res = {}
    for name, fr in suites.items():
        st = os.path.join(OUT, f'{name}.stim')
        if not os.path.exists(st): V.write_stim(fr, st)
        lg = os.path.join(tagdir, f'{name}.log')
        V.run_sim(vvp, st, lg, seed=seed, maxcyc=CAPS[name], timeout=900)
        L = V.parse_log(lg)
        sb = V.scoreboard(fr, L); ck = V.checker_violations(L); to = V.timeout_events(L)
        r = dict(A=sorted(ck.keys()), T=to, S=sorted(set(c for c, d in sb if c != 'SIM_NOT_COMPLETED')),
                 end=L['end'], cycles=int(L['end'][0]) if L['end'] else 0)
        if name == 'IMG':
            r['image_only'] = image_only_check(L, crop)
        res[name] = r
    return res


def apply(mid, d):
    m = next(x for x in MU.M if x['id'] == mid)
    edits = [(m['file'], m['old'], m['new'])] + MU.EXTRA.get(mid, [])
    for f, old, new in edits:
        p = os.path.join(d, f); s = open(p, encoding='utf-8').read()
        if s.count(old) != 1:
            return f'edit target found {s.count(old)}x in {f}'
        open(p, 'w', encoding='utf-8').write(s.replace(old, new))
    return None


def run_one(mid):
    suites = make_suites(); crop, _ = image_crop()
    t0 = time.time()
    d = os.path.join(OUT, mid); shutil.rmtree(d, ignore_errors=True); shutil.copytree(BASE, d)
    err = None if mid == 'GOLDEN' else apply(mid, d)
    if err:
        return mid, dict(status='invalid', reason=err)
    vvp = os.path.join(d, 'tb.vvp'); ok, cerr = V.compile_tb(d, vvp)
    if not ok:
        return mid, dict(status='invalid', reason='compile: ' + '; '.join(cerr[:2]))
    r = evaluate(vvp, suites, crop, d)
    r['status'] = 'run'; r['wall_s'] = round(time.time() - t0, 1)
    for f in os.listdir(d):
        if f.endswith('.vvp'): os.remove(os.path.join(d, f))
    return mid, r


def run_one_safe(mid):
    try:
        return run_one(mid)
    except Exception as e:
        return mid, dict(status='error', reason=repr(e)[:200])


if __name__ == '__main__':
    from concurrent.futures import ProcessPoolExecutor, as_completed
    os.makedirs(OUT, exist_ok=True)
    make_suites()
    for n in ('DIR', 'IMG', 'CR', 'CD'):
        st = os.path.join(OUT, f'{n}.stim')
        if not os.path.exists(st): V.write_stim(make_suites()[n], st)
    rp = os.path.join(OUT, 'mutation_results.json')
    results = json.load(open(rp)) if os.path.exists(rp) else {}
    todo = sys.argv[1:] or [m for m in ['GOLDEN'] + [x['id'] for x in MU.M] if m not in results]
    with ProcessPoolExecutor(12) as ex:
        futs = [ex.submit(run_one_safe, m) for m in todo]
        for f in as_completed(futs):
            mid, r = f.result(); results[mid] = r
            print(mid, r.get('status'), {k: (bool(v['A']), bool(v['T']), bool(v['S'])) for k, v in r.items() if isinstance(v, dict) and 'A' in v},
                  r.get('IMG', {}).get('image_only') if isinstance(r.get('IMG'), dict) else r.get('reason'), r.get('wall_s'), flush=True)
            json.dump(results, open(rp, 'w'), indent=1)
