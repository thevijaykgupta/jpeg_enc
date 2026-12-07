"""survivor_evidence.py - behavioural-delta evidence for every survivor (automated + curated).
For a fixed evidence stimulus set (12 stored campaign batches + 24 back-pressure-stress batches, all with a golden log) every
survivor is simulated and its log is compared with the golden log on
   O  = output byte stream (data, tlast)          -> functional / interface-observable difference
   S  = internal stage-boundary monitors 1..4      -> internal-only difference (masked before the interface)
   T  = output-beat cycle numbers / END cycle      -> timing-only difference
   V  = checker violations, X = X/Z in any field
A survivor with O-diff = 0 and S-diff = 0 on every stimulus has at least *trace-level* evidence of functional equivalence on
this set; this is evidence, not proof, and is combined with a code-level argument in the classification report.
Usage: python survivor_evidence.py <workers>"""
import os, sys, json, shutil, random
sys.path.insert(0, os.path.dirname(__file__))
import vlib as V, automut as A, mutate as MT, stimgen as S
R = os.path.join(V.ROOT, 'verification', 'runs'); W = int(sys.argv[1]) if len(sys.argv) > 1 else 4
SC = os.path.join(R, 'evidence_work'); os.makedirs(SC, exist_ok=True)


def stimuli():
    st = []
    for arm in A.ARMS:
        batches, cyc = A.load_arm(arm, 1)
        for bi in range(3):
            if batches[bi] is not None: st.append((f'{arm}_s1_b{bi + 1}', batches[bi]))
    r = random.Random(4242); fams = [f for f, _ in S.CR_FAMS]
    for i in range(24):
        frames = []
        for j in range(4):
            nb = r.choice((1, 2, 3)); pix = []
            for b in range(nb): pix += S.block_family(r, r.choice(fams))
            mode = r.choice((1, 1, 2, 3, 4, 5, 6))
            bp = {1: (1, r.choice((30, 50, 70, 85)), 0, 0), 2: (2, r.randint(1, 40), r.randint(50, 200), 0), 3: (3, r.randint(0, 20), r.randint(16, 400), 0),
                  4: (4, r.randint(1, 20), 0, 0), 5: (5, r.randint(2, 30), 0, 0), 6: (6, r.randint(10, 90), r.randint(10, 300), 0)}[mode]
            gaps = [r.choice((0, 0, 0, r.randint(1, 30))) for _ in pix]
            frames.append(dict(pix=pix, gaps=gaps, bp=bp, rst=None))
        st.append((f'STRESS_{i:02d}', frames))
    return st


def run(vvp, frames, tag, seed):
    V.write_stim(frames, tag + '.stim'); V.run_sim(vvp, tag + '.stim', tag + '.log', seed=seed, maxcyc=3000000, timeout=600)
    L = V.parse_log(tag + '.log')
    for e in ('.stim', '.log'):
        try: os.remove(tag + e)
        except OSError: pass
    return L


def sig(L):
    return dict(O=[(h, l) for h, l, c in L['out']], T=[c for h, l, c in L['out']] + [str(L['end'])],
                S={k: [(r['blk'], r['n'], tuple(r['vals'])) for r in v] for k, v in L['S'].items()}, V=[(a, b) for a, b, c in L['viol']], X=L.get('xseen', 0), E=int(L['end'][0]) if str(L['end'][0]).isdigit() else -1)


def build(mid, kind):
    d = os.path.join(SC, mid); shutil.rmtree(d, ignore_errors=True); shutil.copytree(A.BASE, d)
    if kind == 'golden': pass
    elif kind == 'automut':
        c = next(x for x in json.load(open(f'{R}/automut/mutants_sample.json')) if x['cid'] == mid); A.apply_edit(d, c)
    else:
        err = MT.apply(mid, d); assert not err, err
    vvp = os.path.join(d, 'tb.vvp'); ok, e = V.compile_tb(d, vvp); return d, vvp, ok


def survivors(setname):
    res = json.load(open(f'{R}/{setname}/results.json')); out = []
    for k, v in res.items():
        if v.get('status') != 'run' or v['DIR'] or v['IMG']: continue
        if any(isinstance(x, dict) and x.get('det') for x in v.values()): continue
        out.append(k)
    return out


def job(args):
    mid, kind = args
    d, vvp, ok = build(mid, kind)
    if not ok: return mid, dict(status='compile_fail')
    gold = json.load(open(os.path.join(R, 'evidence_golden.json')))
    res = dict(status='run', n=0, O_diff=0, S_diff=0, T_diff=0, V_diff=0, X=0, max_end_shift=0, diff_stimuli=[])
    for i, (name, fr) in enumerate(stimuli_cache()):
        L = run(vvp, fr, os.path.join(d, 'e'), 100 + i); s = sig(L); g = gold[name]
        res['n'] += 1
        o = s['O'] != [tuple(x) for x in g['O']]; sd = {k: v for k, v in s['S'].items()} != {int(k): [(a, b, tuple(c)) for a, b, c in v] for k, v in g['S'].items()}
        t = s['T'] != g['T']; vd = s['V'] != [tuple(x) for x in g['V']]
        res['O_diff'] += o; res['S_diff'] += sd; res['T_diff'] += t; res['V_diff'] += vd; res['X'] += bool(s['X'])
        res['max_end_shift'] = max(res['max_end_shift'], abs(s['E'] - g['E']))
        if o or sd or t or vd: res['diff_stimuli'].append(name)
    shutil.rmtree(d, ignore_errors=True); return mid, res


_ST = None
def stimuli_cache():
    global _ST
    if _ST is None: _ST = stimuli()
    return _ST


if __name__ == '__main__':
    from concurrent.futures import ProcessPoolExecutor
    gp = os.path.join(R, 'evidence_golden.json')
    d, vvp, ok = build('golden', 'golden'); assert ok
    gold = {}
    for i, (name, fr) in enumerate(stimuli_cache()):
        L = run(vvp, fr, os.path.join(d, 'g'), 100 + i); s = sig(L)
        s['S'] = {str(k): [(a, b, list(c)) for a, b, c in v] for k, v in s['S'].items()}; gold[name] = s
    json.dump(gold, open(gp, 'w')); print('golden stimuli', len(gold), flush=True)
    jobs = [(m, 'automut') for m in survivors('automut')] + [(m, 'curated') for m in survivors('curated')]
    out = {}
    with ProcessPoolExecutor(W) as ex:
        for (m, k), (mid, r) in zip(jobs, ex.map(job, jobs)):
            out[f'{k}:{m}'] = r; print(k, m, {a: b for a, b in r.items() if a != 'diff_stimuli'}, flush=True)
            json.dump(out, open(f'{R}/survivor_evidence.json', 'w'), indent=1)
