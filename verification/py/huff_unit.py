"""huff_unit.py - unit-level entropy-coder campaign (tb_huff_unit.sv)."""
import os, sys, random, subprocess, json, collections
sys.path.insert(0, os.path.dirname(__file__))
import jpegref as J, vlib as V

OUT = os.path.join(V.ROOT, 'verification', 'runs', 'huff_unit')
os.makedirs(OUT, exist_ok=True)
TBU = os.path.join(V.ROOT, 'verification', 'tb', 'tb_huff_unit.sv')


def compile_unit(rtl_dir, vvp):
    cmd = [os.path.join(V.IVERILOG_BIN, 'iverilog'), '-g2012', '-o', vvp,
           os.path.join(rtl_dir, 'jpeg_huffman_pkg.sv'), os.path.join(rtl_dir, 'huffman_encoder.sv'), TBU]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0


def write_blocks(blocks, path):
    with open(path, 'w') as f:
        f.write(f'{len(blocks)}\n')
        for last, zz in blocks:
            f.write(f"{1 if last else 0} " + ' '.join(str(v) for v in zz) + '\n')


def model_frames(blocks):
    frames, cur, bp, prev = [], [], J.BitPacker(), 0
    illegal = 0
    for last, zz in blocks:
        try:
            for (_, _, c, l, a, al) in J.encode_block_symbols(zz, prev):
                bp.put(c, l); bp.put(a, al)
        except KeyError:
            illegal += 1
        prev = zz[0]
        if last:
            if J.DC_FRAME_RESET: prev = 0
            bp.flush(); frames.append(bp.out); bp = J.BitPacker()
    return frames, illegal


def run_set(name, blocks, rtl_dir, tag, bp=0, seed=1):
    vvp = os.path.join(OUT, f'unit_{tag}.vvp')
    if not os.path.exists(vvp):
        assert compile_unit(rtl_dir, vvp)
    inp = os.path.join(OUT, f'{name}.txt'); log = os.path.join(OUT, f'{name}_{tag}_bp{bp}.log')
    write_blocks(blocks, inp)
    subprocess.run([os.path.join(V.IVERILOG_BIN, 'vvp'), '-n', vvp, f'+IN={inp}', f'+LOG={log}', f'+BP={bp}', f'+SEED={seed}'],
                   capture_output=True, timeout=3000)
    segs, cur, viol, end = [], [], [], None
    for line in open(log):
        t = line.split()
        if t[0] == 'O':
            cur.append(int(t[1], 16))
            if t[2] == '1': segs.append(cur); cur = []
        elif t[0] == 'V': viol.append(line.strip())
        elif t[0] == 'END': end = line.strip()
    exp, illegal = model_frames(blocks)
    ok = (segs == exp and not cur)
    nmatch = sum(1 for a, b in zip(segs, exp) if a == b)
    cov = V.new_cov(); prev = 0; pairs = []
    for last, zz in blocks:
        pairs.append((zz, prev)); prev = zz[0]
        if J.DC_FRAME_RESET and last: prev = 0
    try:
        V.sample_entropy(cov, pairs)
    except KeyError:
        pass
    return dict(name=name, tag=tag, bp=bp, frames_exp=len(exp), frames_got=len(segs), frames_match=nmatch,
                trailing_bytes=len(cur), pass_=ok, overflow_events=len([v for v in viol if 'OVERFLOW' in v]),
                first_viol=viol[:2], end=end, illegal_blocks=illegal), cov


def sweep_blocks(seed=11):
    """Symbol / amplitude-edge / DC-category sweep, legal baseline range."""
    r = random.Random(seed)
    blocks = []
    dc = 0
    syms = [(run, size) for run in range(16) for size in range(1, 11)]
    for i, (run, size) in enumerate(syms):
        for edge in ('min', 'max'):
            for sg in (1, -1):
                zz = [0] * 64
                mag = (1 << (size - 1)) if edge == 'min' else (1 << size) - 1
                zz[1 + run] = sg * mag                      # exactly `run` zeros before it
                if r.random() < 0.5 and run + 3 < 63: zz[run + 2 + r.randint(0, 60 - run)] = r.choice((1, -1))
                if r.random() < 0.3: zz[63] = r.choice((1, -1))
                dc_cat = r.randint(0, 11)
                target = 0 if dc_cat == 0 else r.choice((1, -1)) * r.randint(1 << (dc_cat - 1), (1 << dc_cat) - 1)
                nd = dc + target
                if not -2047 <= nd <= 2047: nd = dc - target
                zz[0] = nd; dc = nd
                blocks.append([False, zz])
    # ZRL multiplicity
    for nzr in (1, 2, 3):
        zz = [0] * 64; zz[0] = dc; zz[min(63, 16 * nzr + 1)] = 5; blocks.append([False, zz])
    # DC category edges explicitly
    for c in range(1, 12):
        for sg in (1, -1):
            for mag in ((1 << (c - 1)), (1 << c) - 1):
                base = -sg * (mag // 2)                      # keeps both DC values inside 12 bits
                for d in (base, base + sg * mag):
                    zz = [0] * 64; zz[0] = d; dc = d; blocks.append([False, zz])
    for i in range(0, len(blocks), 17):
        blocks[i][0] = True
    blocks[-1][0] = True
    return [tuple(b) for b in blocks]


def dense_blocks(size, n=4):
    blocks = []
    mag = (1 << size) - 1
    for k in range(n):
        zz = [0] + [mag if (i % 2) else -mag for i in range(1, 64)]
        blocks.append((True, zz))
    return blocks


def cat11_blocks():
    zz = [0] * 64; zz[5] = 1500; zz[9] = -1100; zz[20] = 3
    return [(True, zz)]


if __name__ == '__main__':
    res = []
    covall = V.new_cov()
    for tag, rtl in (('fix', os.path.join(V.ROOT, 'work', 'sim_rtl_fix')), ('r1only', os.path.join(V.ROOT, 'work', 'sim_rtl_r1only')), ('orig', os.path.join(V.ROOT, 'work', 'sim_rtl'))):
        for bp in (0, 50):
            r1, c1 = run_set('U1_symbol_sweep', sweep_blocks(), rtl, tag, bp)
            res.append(r1)
            if tag == 'fix' and bp == 0: V.merge_cov(covall, c1)
        for size in range(1, 11):
            r2, _ = run_set(f'U2_dense_cat{size}', dense_blocks(size), rtl, tag, 0)
            res.append(r2)
        r3, _ = run_set('U3_ac_cat11_out_of_baseline', cat11_blocks(), rtl, tag, 0)
        res.append(r3)
    for r in res:
        print(json.dumps(r))
    rows, h, t = V.summarize(covall)
    with open(os.path.join(OUT, 'unit_results.json'), 'w') as f:
        json.dump(dict(results=res, coverage={g: covall[g] for g in covall if g.startswith('E')}), f, indent=1)
    for row in rows:
        if row[0].startswith('E'): print(row)
