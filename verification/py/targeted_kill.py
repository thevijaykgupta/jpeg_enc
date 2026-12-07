"""targeted_kill.py - POST-HOC directed experiment (not part of CR/GA/CD/CD+ campaigns, not used in their scores).
Purpose: show that survivor X0739 (|v|=128 boundary of DC/AC category 7/8, `abs_v < 129`) is a GENUINE verification miss, i.e.
killable through the integrated interface by a single stimulus that hits the uncovered coverage bin E8:c8_{pos,neg}_min
(DC difference of exactly +/-128). Flat 0 / flat 252 blocks give quantised DC -65 / +63 -> difference 128 (checked with the
Python reference).  The same stimulus is run on the golden RTL (must PASS) and on the mutant."""
import os, sys, json, shutil
sys.path.insert(0, os.path.dirname(__file__))
import vlib as V, automut as A, jpegref as J
R = os.path.join(V.ROOT, 'verification', 'runs')
dc0, dc252 = J.block_coeffs([0] * 64)[0], J.block_coeffs([252] * 64)[0]
assert dc252 - dc0 == 128, (dc0, dc252)
fr = dict(pix=([0] * 64 + [252] * 64) * 2, gaps=[0] * 256, bp=(0, 0, 0, 0), rst=None)
res = dict(stimulus='flat0,flat252,flat0,flat252 (4 blocks, 1 frame)', dc_q=[dc0, dc252])
mut = next(x for x in json.load(open(f'{R}/automut/mutants_sample.json')) if x['cid'] == 'X0739')
for name, edit in (('golden', None), ('X0739', mut)):
    d = os.path.join(R, 'probe_work', 'tk_' + name); shutil.rmtree(d, ignore_errors=True); shutil.copytree(A.BASE, d)
    if edit: A.apply_edit(d, edit)
    vvp = os.path.join(d, 'tb.vvp'); ok, e = V.compile_tb(d, vvp); assert ok, e
    res[name] = A.check(vvp, [fr], os.path.join(d, 'tk'), 60000, 7)      # '' = pass; letters = detection mechanisms
    shutil.rmtree(d, ignore_errors=True)
print(res)
json.dump(res, open(f'{R}/targeted_kill_X0739.json', 'w'), indent=1)
