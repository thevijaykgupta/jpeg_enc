"""
mutate_ablation.py - final-audit experiment: replays every mutant against two
additional 100-frame suites, CRS (constrained random + random block synthesis,
no feedback) and CDN (coverage feedback without the block synthesizer), to
attribute the CD-only detections to feedback or to the synthesizer.
Uses the same mutants, checking mechanisms and cycle caps as mutate.py.
"""
import os, sys, json, pickle, shutil, time
sys.path.insert(0, os.path.dirname(__file__))
import vlib as V, stimgen as S, campaign as C, mutants as MU, ablation as AB
import mutate as MT

OUT = os.path.join(V.ROOT, 'verification', 'runs', 'mutation_ablation')
MT.CAPS.update({'CRS': 250000, 'CDN': 100000})


def make_suites():
    p = os.path.join(OUT, 'suites.pkl')
    if os.path.exists(p):
        return pickle.load(open(p, 'rb'))
    ex, _ = C.exclusions()
    vvp = os.path.join(OUT, 'golden.vvp'); ok, e = V.compile_tb(MT.BASE, vvp); assert ok, e
    suites = dict(CRS=AB.CRSGen(101).batch(100))
    cd, cov, g = [], V.new_cov(), AB.CDNGen(101, ex)
    for b in range(10):
        fr = g.batch(10, cov)
        st, lg = os.path.join(OUT, 'cdngen.stim'), os.path.join(OUT, 'cdngen.log')
        V.write_stim(fr, st); V.run_sim(vvp, st, lg, seed=101 + b)
        V.collect_coverage(cov, fr, V.parse_log(lg)); cd += fr
    suites['CDN'] = cd
    pickle.dump(suites, open(p, 'wb'))
    for n, fr in suites.items():
        V.write_stim(fr, os.path.join(OUT, f'{n}.stim'))
    return suites


def run_one(mid):
    suites = make_suites()
    MT.OUT = OUT
    d = os.path.join(OUT, mid); shutil.rmtree(d, ignore_errors=True); shutil.copytree(MT.BASE, d)
    err = None if mid == 'GOLDEN' else MT.apply(mid, d)
    if err: return mid, dict(status='invalid', reason=err)
    vvp = os.path.join(d, 'tb.vvp'); ok, cerr = V.compile_tb(d, vvp)
    if not ok: return mid, dict(status='invalid', reason='compile')
    res = {}
    for name, fr in suites.items():
        lg = os.path.join(d, f'{name}.log')
        V.run_sim(vvp, os.path.join(OUT, f'{name}.stim'), lg, seed=5, maxcyc=MT.CAPS[name], timeout=900)
        L = V.parse_log(lg)
        sb = V.scoreboard(fr, L); ck = V.checker_violations(L); to = V.timeout_events(L)
        res[name] = dict(A=sorted(ck.keys()), T=to, S=sorted(set(c for c, _ in sb if c != 'SIM_NOT_COMPLETED')), cycles=int(L['end'][0]) if L['end'] else 0)
    res['status'] = 'run'
    os.remove(vvp)
    return mid, res


if __name__ == '__main__':
    from concurrent.futures import ProcessPoolExecutor, as_completed
    os.makedirs(OUT, exist_ok=True)
    make_suites()
    results = {}
    with ProcessPoolExecutor(12) as ex:
        futs = [ex.submit(run_one, m) for m in ['GOLDEN'] + [x['id'] for x in MU.M]]
        for f in as_completed(futs):
            mid, r = f.result(); results[mid] = r
            print(mid, {k: (bool(v['A']), bool(v['T']), bool(v['S'])) for k, v in r.items() if isinstance(v, dict)}, flush=True)
    json.dump(results, open(os.path.join(OUT, 'mutation_ablation_results.json'), 'w'), indent=1)
