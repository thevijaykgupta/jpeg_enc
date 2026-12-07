"""survivor_unit.py - unit-level (entropy-coder) re-evaluation of the survivors that live in huffman_encoder.sv.
Rationale: the integrated DUT interface (8-bit pixels) cannot reach every entropy symbol (DC/AC categories >= 9 etc.),
so survivors in the entropy coder are additionally replayed against the unit-level campaign (U1 symbol sweep at BP 0/50
and U2 dense-category blocks 1..10) that drives the encoder directly. A survivor killed here is 'interface-unreachable /
unit-level detectable', not an equivalent mutant.  Usage: python survivor_unit.py"""
import os, sys, json, shutil
sys.path.insert(0, os.path.dirname(__file__))
# NOTE: workers=1 because huff_unit.run_set writes shared input files (race with parallel workers gave spurious failures)
import vlib as V, automut as A, mutate as MT, huff_unit as H
R = os.path.join(V.ROOT, 'verification', 'runs')
IDS = {'automut': ['X0687', 'X0739', 'X0748', 'X0755', 'X0759', 'X0763', 'X0802', 'X0881'],
       'curated': ['M27', 'L1', 'M14', 'M04', 'M07']}   # curated ones outside huffman_encoder simply compile & pass (reported)


def one(args):
    st, mid = args
    d = os.path.join(R, 'probe_work', 'unit_' + mid); shutil.rmtree(d, ignore_errors=True); shutil.copytree(A.BASE, d)
    if st == 'automut':
        c = next(x for x in json.load(open(f'{R}/automut/mutants_sample.json')) if x['cid'] == mid); A.apply_edit(d, c)
    else:
        err = MT.apply(mid, d)
        if err: return mid, dict(status='apply_error', err=str(err))
    tag = 'mut_' + mid
    vvp = os.path.join(H.OUT, f'unit_{tag}.vvp')
    if os.path.exists(vvp): os.remove(vvp)
    if not H.compile_unit(d, vvp): return mid, dict(status='unit_compile_fail')
    out = dict(status='run', det=[])
    for bp in (0, 50):
        r, _ = H.run_set('U1_symbol_sweep', H.sweep_blocks(), d, tag, bp)
        out[f'U1_bp{bp}'] = dict(pass_=r['pass_'], frames_match=r['frames_match'], frames_exp=r['frames_exp'])
        if not r['pass_']: out['det'].append(f'U1_bp{bp}')
    for size in range(1, 11):
        r, _ = H.run_set(f'U2_dense_cat{size}', H.dense_blocks(size), d, tag, 0)
        out[f'U2_cat{size}'] = dict(pass_=r['pass_'])
        if not r['pass_']: out['det'].append(f'U2_cat{size}')
    shutil.rmtree(d, ignore_errors=True)
    return mid, out


if __name__ == '__main__':
    from concurrent.futures import ProcessPoolExecutor
    jobs = [(s, m) for s, l in IDS.items() for m in l]
    res = {}
    with ProcessPoolExecutor(1) as ex:
        for (s, m), (mid, r) in zip(jobs, ex.map(one, jobs)):
            res[f'{s}:{m}'] = r; print(s, m, r.get('status'), r.get('det'), flush=True)
    json.dump(res, open(f'{R}/survivor_unit.json', 'w'), indent=1)
