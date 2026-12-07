"""seed_audit.py - (a) cross-seed independence of the stored stimulus; (b) bit-for-bit reproducibility by re-running tasks
in fresh processes (different PYTHONHASHSEED) into a scratch directory. Writes runs/seed_audit.json"""
import os, sys, json, pickle, hashlib, itertools, subprocess
sys.path.insert(0, os.path.dirname(__file__))
R = os.path.join(os.path.dirname(__file__), '..', 'runs'); CL = f'{R}/closure_final'
def fh(f): return hashlib.sha1(json.dumps([f['pix'], f['gaps'], f.get('bp'), f.get('rst')]).encode()).hexdigest()
out = dict(independence={}, repro={})
for arm in ('CR', 'CD', 'CDP', 'GA'):
    H = {}
    for s in range(1, 11):
        d = pickle.load(open(f'{CL}/{arm}_s{s}.pkl', 'rb')); H[s] = [fh(f) for b in d['batches'] for f in b]
    tot = 0; dup = 0; pair_overlap = []
    for a, b in itertools.combinations(range(1, 11), 2):
        sa, sb = set(H[a]), set(H[b]); ov = len(sa & sb) / max(1, min(len(sa), len(sb))); pair_overlap.append(ov)
    out['independence'][arm] = dict(frames_per_seed=len(H[1]), max_pairwise_overlap=max(pair_overlap), mean_pairwise_overlap=sum(pair_overlap) / len(pair_overlap),
                                    unique_frames_per_seed=[len(set(H[s])) for s in range(1, 11)])
# cross-arm same-seed overlap (seeds are shared labels across arms)
x = {}
for s in (1, 2, 3):
    sets = {a: set(fh(f) for b in pickle.load(open(f'{CL}/{a}_s{s}.pkl', 'rb'))['batches'] for f in b) for a in ('CR', 'CD', 'CDP', 'GA')}
    x[s] = {f'{a}-{b}': len(sets[a] & sets[b]) / min(len(sets[a]), len(sets[b])) for a, b in itertools.combinations(sets, 2)}
out['same_seed_cross_arm_overlap'] = x
# reproducibility: re-run in fresh processes
code = r'''
import sys, os, pickle, json
sys.path.insert(0, r"%s")
import campaign2 as C2
C2.OUT = r"%s"; os.makedirs(C2.OUT, exist_ok=True)
arm, seed, nb = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
r = C2.task((arm, seed, nb, 10))
''' % (os.path.dirname(os.path.abspath(__file__)).replace(chr(92), '/'), (os.path.abspath(R) + '/repro_scratch').replace(chr(92), '/'))
for arm, seed, nb, hs in (('CR', 3, 10, '11'), ('CD', 3, 10, '22'), ('CDP', 3, 10, '33'), ('GA', 3, 5, '44')):
    env = dict(os.environ, PYTHONHASHSEED=hs)
    subprocess.run([sys.executable, '-c', code, arm, str(seed), str(nb)], env=env, capture_output=True, text=True)
    a = pickle.load(open(f'{CL}/{arm}_s{seed}.pkl', 'rb')); b = pickle.load(open(f'{R}/repro_scratch/{arm}_s{seed}.pkl', 'rb'))
    same_frames = all(a['batches'][i] == b['batches'][i] for i in range(nb)); ha = [h['hit'] for h in a['res']['hist'][:nb]]; hb = [h['hit'] for h in b['res']['hist'][:nb]]
    ca = [h['cycles'] for h in a['res']['hist'][:nb]]; cb = [h['cycles'] for h in b['res']['hist'][:nb]]
    out['repro'][f'{arm}_s{seed}_{nb}batches'] = dict(frames_identical=same_frames, coverage_identical=ha == hb, cycles_identical=ca == cb, hashseed=hs)
    print(arm, out['repro'][f'{arm}_s{seed}_{nb}batches'], flush=True)
json.dump(out, open(f'{R}/seed_audit.json', 'w'), indent=1); print(json.dumps(out['independence'], indent=0)[:900])
