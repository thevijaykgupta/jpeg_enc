"""
automut.py - automated RTL mutation generation and multi-suite, multi-seed evaluation.

Generation (deterministic, `python automut.py gen`):
  Standard mutation operators are applied mechanically to every eligible single line of the simulation
  RTL (work/sim_rtl_fix; packages / data tables and $display lines are excluded):
    AOR  arithmetic operator replacement     + <-> -
    ROR  relational operator replacement     == <-> !=, >= <-> >, < -> <=
    LOR  logical operator replacement        && <-> ||
    BIT  bitwise operator replacement        & <-> |
    SHF  shift replacement                   >>> <-> >>,  << -> >>
    CNS  constant perturbation               sized decimal literal +-1, comparison constant +-1
    NOT  negation removal                    !x -> x
    CND  condition forcing                   if (c) -> if (1'b1) / if (1'b0)
    SDL  statement deletion                  non-blocking assignment -> ';'
  The candidates are NOT chosen by hand and NOT filtered by any stimulus generator: a stratified
  random sample (seed 2026) is drawn from the full list, and the full list is saved.

Evaluation (`python automut.py run [ids]`): each mutant is compiled and replayed against
  DIR (directed), IMG (real-image crop) and, for each arm in CR, CD, CDP, GA and each seed 1..10, the first
  10 batches (100 frames) generated on the golden RTL by campaign2.py. Replay stops at the first batch
  in which ANY mechanism (A: assertion-equivalent checkers, T: watchdog, S: scoreboard) fires.
  Nothing is discarded: invalid (non-compiling) mutants, survivors and timeouts are all recorded.
"""
import os, sys, re, json, pickle, random, shutil, time, hashlib
sys.path.insert(0, os.path.dirname(__file__))
import jpegref as J, vlib as V, stimgen as S, campaign as C

BASE = os.path.join(V.ROOT, 'work', 'sim_rtl_fix')
OUT = os.environ.get('AUTOMUT_OUT') or os.path.join(V.ROOT, 'verification', 'runs', 'automut')   # AUTOMUT_OUT selects the supplementary table-entry campaign (runs/tablemut)
CL2 = os.path.join(V.ROOT, 'verification', 'runs', 'closure_final')  # single canonical stimulus set: CR/CD/GA from closure2, CD+ from closure2_cdp_repro (deterministic)
FILES = ['block_aligner.sv', 'dct_1d_real.sv', 'dct_2d_real.sv', 'transpose_ram_real.sv', 'quantizer.sv',
         'zigzag_reorder.sv', 'huffman_encoder.sv', 'jpeg_dut_top.sv']
SKIP = re.compile(r'^\s*(logic|reg|wire|typedef|localparam|parameter|input|output|import|module|endmodule|`)')
ARMS = ['CR', 'CD', 'CDP', 'GA']
SEEDS = list(range(1, 11))


# ------------------------------------------------------------------ generation
def split_code(line):
    i = line.find('//')
    return (line, '') if i < 0 else (line[:i], line[i:])


def balanced_cond(code):
    m = re.search(r'\bif\s*\(', code)
    if not m: return None
    i = m.end(); depth = 1
    while i < len(code) and depth:
        depth += (code[i] == '(') - (code[i] == ')'); i += 1
    return (m.end(), i - 1) if depth == 0 else None


def candidates():
    cand = []
    for f in FILES:
        lines = open(os.path.join(BASE, f), encoding='utf-8').read().split('\n')
        for ln, line in enumerate(lines):
            code, cmt = split_code(line)
            if not code.strip() or SKIP.match(code) or '$display' in code or '$write' in code: continue
            def add(op, a, b, new):
                cand.append(dict(file=f, line=ln + 1, op=op, old_line=line, new_line=code[:a] + new + code[b:] + cmt, text=code.strip()[:90]))
            for m in re.finditer(r' \+ ', code): add('AOR', m.start(), m.end(), ' - ')
            for m in re.finditer(r' - ', code): add('AOR', m.start(), m.end(), ' + ')
            for m in re.finditer(r' == ', code): add('ROR', m.start(), m.end(), ' != ')
            for m in re.finditer(r' != ', code): add('ROR', m.start(), m.end(), ' == ')
            for m in re.finditer(r' >= ', code): add('ROR', m.start(), m.end(), ' > ')
            for m in re.finditer(r'(?<![>=<!])  ?> (?!=)', code): add('ROR', m.start(), m.end(), ' >= ')
            for m in re.finditer(r' < ', code): add('ROR', m.start(), m.end(), ' <= ')
            for m in re.finditer(r' && ', code): add('LOR', m.start(), m.end(), ' || ')
            for m in re.finditer(r' \|\| ', code): add('LOR', m.start(), m.end(), ' && ')
            for m in re.finditer(r' & ', code): add('BIT', m.start(), m.end(), ' | ')
            for m in re.finditer(r' \| ', code): add('BIT', m.start(), m.end(), ' & ')
            for m in re.finditer(r' >>> ', code): add('SHF', m.start(), m.end(), ' >> ')
            for m in re.finditer(r' << ', code): add('SHF', m.start(), m.end(), ' >> ')
            for m in re.finditer(r"(\d+)'[dD](\d+)", code):
                w, v = m.group(1), int(m.group(2))
                for d in (1, -1):
                    if v + d >= 0 and (v + d) < (1 << int(w)) and v >= 2: add('CNS', m.start(), m.end(), f"{w}'d{v + d}")
            for m in re.finditer(r'(?<=[=<>] )(\d+)\b(?!\')', code):
                v = int(m.group(1))
                for d in (1, -1):
                    if v + d >= 0 and v >= 2: add('CNS', m.start(), m.end(), str(v + d))
            for m in re.finditer(r'!(?=[A-Za-z_(])', code): add('NOT', m.start(), m.end(), '')
            cb = balanced_cond(code)
            if cb and re.match(r'^\s*(end\s+else\s+)?if\s*\(', code):
                add('CND', cb[0], cb[1], "1'b1"); add('CND', cb[0], cb[1], "1'b0")
            if re.match(r'^\s*[A-Za-z_][\w\.\[\]: +\-]*\s*<=\s*[^;]+;\s*$', code):
                add('SDL', 0, len(code), ' ' * (len(code) - len(code.lstrip())) + ';')
    # remove textual no-ops and duplicates
    out, seen = [], set()
    for c in cand:
        key = (c['file'], c['line'], c['new_line'])
        if c['new_line'] == c['old_line'] or key in seen: continue
        seen.add(key); out.append(c)
    return out


def generate(n=250, seed=2026):
    os.makedirs(OUT, exist_ok=True)
    allc = candidates()
    for i, c in enumerate(allc): c['cid'] = f'X{i:04d}'
    json.dump(allc, open(os.path.join(OUT, 'candidates_all.json'), 'w'), indent=0)
    rng = random.Random(seed)
    by_op = {}
    for c in allc: by_op.setdefault(c['op'], []).append(c)
    tot = len(allc); sample = []
    for op, lst in sorted(by_op.items()):
        k = max(5, round(n * len(lst) / tot)); sample += rng.sample(lst, min(k, len(lst)))
    sample = sample[:n] if len(sample) > n else sample
    sample.sort(key=lambda c: c['cid'])
    json.dump(sample, open(os.path.join(OUT, 'mutants_sample.json'), 'w'), indent=0)
    print('candidates', tot, {k: len(v) for k, v in by_op.items()}, 'sampled', len(sample))
    return sample


# ------------------------------------------------------------------ evaluation
def apply_edit(dirpath, c):
    p = os.path.join(dirpath, c['file'])
    lines = open(p, encoding='utf-8').read().split('\n')
    assert lines[c['line'] - 1] == c['old_line'], 'line mismatch'
    lines[c['line'] - 1] = c['new_line']
    open(p, 'w', encoding='utf-8').write('\n'.join(lines))


def load_arm(arm, seed):
    p = os.path.join(CL2, f'{arm}_s{seed}.pkl')
    d = pickle.load(open(p, 'rb'))
    hist = d['res']['hist']
    cyc = [hist[0]['cycles']] + [hist[i]['cycles'] - hist[i - 1]['cycles'] for i in range(1, len(hist))]
    # batches that already fail on the GOLDEN RTL (scoreboard-model limitation: >1 reset inside one frame,
    # see LIMITATIONS) are invalid for mutant replay - they would be false detections. Recorded, not hidden.
    bad = {f['batch'] for f in d['res']['fails']}
    return [None if i in bad else b for i, b in enumerate(d['batches'])], cyc


def check(vvp, fr, tag, maxcyc, seed):
    st, lg = tag + '.stim', tag + '.log'
    V.write_stim(fr, st); V.run_sim(vvp, st, lg, seed=seed, maxcyc=maxcyc, timeout=600)
    L = V.parse_log(lg)
    sb = V.scoreboard(fr, L); ck = V.checker_violations(L); to = V.timeout_events(L)
    mech = ''.join(m for m, f in (('A', bool(ck)), ('T', bool(to)), ('S', bool([1 for c, d in sb if c != 'SIM_NOT_COMPLETED']) or bool(sb)), ('X', bool(L.get('xseen')))) if f)
    for f in (st, lg):
        try: os.remove(f)
        except OSError: pass
    return mech


def evaluate(mut, nb=10, first_batch=0, arms=ARMS, seeds=SEEDS):
    d = os.path.join(OUT, 'work', mut['cid']); shutil.rmtree(d, ignore_errors=True); shutil.copytree(BASE, d)
    res = dict(cid=mut['cid'], file=mut['file'], line=mut['line'], op=mut['op'], text=mut['text'], status='run')
    try:
        for e in mut['edits']: apply_edit(d, e)
    except Exception as ex:
        res.update(status='invalid', reason=f'apply: {ex}'); return res
    vvp = os.path.join(d, 'tb.vvp'); ok, errs = V.compile_tb(d, vvp)
    if not ok:
        res.update(status='invalid', reason='compile: ' + '; '.join(errs[:2])); shutil.rmtree(d, ignore_errors=True); return res
    suites = {}
    # directed + image
    dirs = S.directed_suite()
    res['DIR'] = check(vvp, dirs, os.path.join(d, 'DIR'), 400000, 5)
    from mutate import image_crop
    crop, px = image_crop()
    res['IMG'] = check(vvp, [dict(name='D6', pix=px, gaps=[0] * len(px))], os.path.join(d, 'IMG'), 600000, 5)
    for arm in arms:
        for sd in seeds:
            batches, cyc = load_arm(arm, sd)
            det = None; mech = ''
            for bi in range(first_batch, min(nb, len(batches))):
                if batches[bi] is None: continue
                m = check(vvp, batches[bi], os.path.join(d, f'{arm}{sd}'), max(60000, int(4 * cyc[bi])), sd * 1000 + bi)
                if m: det, mech = bi + 1, m; break
            res[f'{arm}_{sd}'] = dict(det=det, mech=mech)
    shutil.rmtree(d, ignore_errors=True)
    return res


def run_one(mut):
    t0 = time.time()
    try:
        r = evaluate(mut)
    except Exception as ex:
        r = dict(cid=mut['cid'], status='error', reason=repr(ex)[:200])
    r['wall_s'] = round(time.time() - t0, 1)
    return r


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'gen':
        generate(int(sys.argv[2]) if len(sys.argv) > 2 else 250)
    elif cmd == 'run':
        from concurrent.futures import ProcessPoolExecutor, as_completed
        sample = json.load(open(os.path.join(OUT, 'mutants_sample.json')))
        for m in sample:
            m['edits'] = [dict(file=m['file'], line=m['line'], old_line=m['old_line'], new_line=m['new_line'])]
        rp = os.path.join(OUT, 'results.json')
        results = json.load(open(rp)) if os.path.exists(rp) else {}
        ids = sys.argv[3:] if len(sys.argv) > 3 else []
        workers = int(sys.argv[2]) if len(sys.argv) > 2 else 8
        todo = [m for m in sample if m['cid'] not in results and (not ids or m['cid'] in ids)]
        with ProcessPoolExecutor(workers) as ex:
            futs = [ex.submit(run_one, m) for m in todo]
            for f in as_completed(futs):
                r = f.result(); results[r['cid']] = r
                json.dump(results, open(rp, 'w'), indent=0)
                k = [x for x in r if '_' in x and isinstance(r[x], dict)]
                print(r['cid'], r.get('op'), r['status'], 'DIR', r.get('DIR'), 'IMG', r.get('IMG'),
                      'det', sum(1 for x in k if r[x]['det']), '/', len(k), r['wall_s'], flush=True)
