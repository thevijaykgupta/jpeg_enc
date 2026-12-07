"""tablemut_gen.py - SUPPLEMENTARY table-entry mutation campaign (TE). The 250-mutant campaign excludes data tables
(jpeg_huffman_pkg.sv), so entropy-symbol coverage bins (E1, E5, E10) have no corresponding mutants there. TE mutants flip the
last bit of one Huffman code-word (same length). A TE mutant can only be killed by a stimulus that EMITS that symbol, i.e. kill
probability is controlled by symbol coverage - this isolates coverage -> detection for the entropy groups.
Stratified, deterministic (seed 2027) sample, strata defined from the CR hit frequency of the symbol's E5/E1 bin:
  A  hit by CR in 10/10 seeds     B  hit by CR in 1-9 seeds     C  CR 0/10 but hit by CD or CD+     D  feasible but hit by no arm
  U  provably unreachable symbol (coefficient bound) - controls (expected to survive)  DCf/DCu  DC categories feasible / unreachable"""
import os, re, json, random
HERE = os.path.dirname(__file__); R = os.path.join(HERE, '..', 'runs'); BASE = os.path.join(HERE, '..', '..', 'work', 'sim_rtl_fix')
import sys; sys.path.insert(0, HERE); import campaign as C
cov = json.load(open(f'{R}/coverage_adequacy.json'))['bins']; ex, why = C.exclusions(); exs = {g: set(v) for g, v in ex.items()}
lines = open(f'{BASE}/jpeg_huffman_pkg.sv', encoding='utf-8').read().split('\n')
ent = []
for i, l in enumerate(lines, 1):
    m = re.match(r"\s*8'h([0-9a-f]{2}): return \{5'd(\d+), 16'h([0-9a-f]{4})\};", l)
    if m: ent.append(('AC', i, int(m.group(1), 16), int(m.group(3), 16), l))
    m = re.match(r"\s*4'd\s*(\d+): return \{5'd(\d+), 16'h([0-9a-f]{4})\};", l)
    if m: ent.append(('DC', i, int(m.group(1)), int(m.group(3), 16), l))
rng = random.Random(2027); strata = {k: [] for k in 'ABCDUXY'}
for kind, i, key, code, l in ent:
    if kind == 'AC':
        if key in (0x00, 0xF0): strata['X'].append((kind, i, key, code, l)); continue          # EOB / ZRL (feasible, special)
        r, s = key >> 4, key & 15
        if s == 0 or s > 10: continue
        b = f'{r:X}/{s:X}'
        if b in exs['E5_ac_run_size_symbol']: strata['U'].append((kind, i, key, code, l)); continue
        h = cov[f'E5_ac_run_size_symbol:{b}']
        st = 'A' if h['CR'] == 10 else 'B' if h['CR'] > 0 else 'C' if (h['CD'] or h['CDP']) else 'D'
        strata[st].append((kind, i, key, code, l))
    else:
        b = f'c{key}'
        if b in exs['E1_dc_category']: strata['Y'].append((kind, i, key, code, l))
        elif key <= 11: strata['X'].append((kind, i, key, code, l))
pick = {'A': 10, 'B': 10, 'C': 16, 'D': 99, 'U': 8, 'X': 99, 'Y': 99}
sel = []
for st, n in pick.items():
    pool = strata[st]; chosen = pool if len(pool) <= n else rng.sample(pool, n)
    sel += [(st,) + c for c in chosen]
muts = []
for st, kind, i, key, code, l in sorted(sel, key=lambda x: (x[0], x[2])):
    new = l.replace(f"16'h{code:04x}", f"16'h{code ^ 1:04x}")
    cid = f'TE_{kind}{key:02X}' if kind == 'AC' else f'TE_DC{key:02d}'
    sym = (f'run/size {key >> 4:X}/{key & 15:X}' if key not in (0, 0xF0) else ('EOB' if key == 0 else 'ZRL')) if kind == 'AC' else f'DC category {key}'
    muts.append(dict(cid=cid, file='jpeg_huffman_pkg.sv', line=i, op='TBL', stratum=st, symbol=sym, text=l.strip()[:80], old_line=l, new_line=new))
os.makedirs(f'{R}/tablemut', exist_ok=True)
json.dump(muts, open(f'{R}/tablemut/mutants_sample.json', 'w'), indent=0)
print(len(muts), {k: sum(1 for m in muts if m['stratum'] == k) for k in 'ABCDUXY'})
