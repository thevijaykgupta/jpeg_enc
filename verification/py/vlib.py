"""
vlib.py - simulation driver, log parser, transaction-level scoreboard and
functional-coverage model for the revision-stage verification environment.
"""
import os, re, subprocess, random, math, hashlib, json
import jpegref as J

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
# Directory containing iverilog/vvp; empty string = use PATH. Override with the IVERILOG_BIN environment variable.
IVERILOG_BIN = os.environ.get('IVERILOG_BIN', '')
TB = os.path.join(ROOT, 'verification', 'tb', 'tb_jpeg.sv')
RTL_ORDER = ['jpeg_pkg.sv', 'jpeg_huffman_pkg.sv', 'block_aligner.sv', 'dct_1d_real.sv', 'dct_2d_real.sv',
             'transpose_ram_real.sv', 'quantizer.sv', 'zigzag_reorder.sv', 'huffman_encoder.sv', 'jpeg_dut_top.sv']

# =============================================================== simulation
def compile_tb(rtl_dir, out_vvp, tb=TB):
    cmd = [os.path.join(IVERILOG_BIN, 'iverilog'), '-g2012', '-o', out_vvp] + \
          [os.path.join(rtl_dir, f) for f in RTL_ORDER] + [tb]
    r = subprocess.run(cmd, capture_output=True, text=True)
    errs = [l for l in (r.stdout + r.stderr).splitlines()
            if l.strip() and 'cannot be synthesized' not in l and 'constant selects' not in l]
    return r.returncode == 0 and os.path.exists(out_vvp), errs


def write_stim(frames, path):
    nb = sum(len(f['pix']) for f in frames)
    with open(path, 'w') as fo:
        fo.write(f"{len(frames)} {nb}\n")
        for f in frames:
            bp = list(f.get('bp', (0, 0, 0, 0))) + [0, 0, 0, 0]
            rb, rd, rl = f.get('rst') or (-1, 0, 0)
            fo.write(f"F {len(f['pix'])} {bp[0]} {bp[1]} {bp[2]} {bp[3]} {rb} {rd} {rl}\n")
            gaps = f.get('gaps') or [0] * len(f['pix'])
            fo.write(''.join(f"{p:02x} {g}\n" for p, g in zip(f['pix'], gaps)))


def run_sim(vvp, stim, log, seed=1, maxcyc=20000000, timeout=3000):
    cmd = [os.path.join(IVERILOG_BIN, 'vvp'), '-n', vvp, f'+STIM={stim}', f'+LOG={log}', f'+SEED={seed}', f'+MAXCYC={maxcyc}']
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        with open(log, 'a') as f:
            f.write('V 0 HOST_TIMEOUT global\nEND 0 HOST_TIMEOUT\n')


# =============================================================== log parsing
XSENT = -(1 << 24)          # sentinel for an unknown (X/Z) value in a logged field; never equals an expected value


def xd(x, L):
    try: return int(x)
    except ValueError: L['xseen'] = L.get('xseen', 0) + 1; return XSENT


def xh(x, L):
    try: return int(x, 16)
    except ValueError: L['xseen'] = L.get('xseen', 0) + 1; return XSENT


def parse_log(path):
    import builtins

    def int(x, base=10):                     # tolerant int(): X/Z digits in any logged field -> sentinel + flag
        try: return builtins.int(x, base)
        except ValueError:
            L['xseen'] = L.get('xseen', 0) + 1; return XSENT
    L = dict(ifr=[], out=[], viol=[], rst=[], abort=[], S={1: [], 2: [], 3: [], 4: []}, H=[], IS=[], OS=[], BC={}, end=None)
    if not os.path.exists(path):
        L['end'] = ('0', 'NOLOG'); return L
    with open(path) as f:
        for line in f:
            t = line.split()
            if not t: continue
            k = t[0]
            if k == 'O': L['out'].append((xh(t[1], L), int(t[2]), int(t[3])))
            elif k == 'S':
                rec = dict(blk=int(t[2]), first=int(t[3]), last=int(t[4]), lastpos=int(t[5]), n=int(t[6]),
                           vals=[xd(x, L) for x in t[7:]])
                L['S'][int(t[1])].append(rec)
            elif k == 'IFR': L['ifr'].append((int(t[1]), int(t[2]), int(t[3])))
            elif k == 'V': L['viol'].append((int(t[1]), t[2], ' '.join(t[3:])))
            elif k == 'RST':
                iv = lambda x: int(x) if x.lstrip('-').isdigit() else -1      # X/Z values from a faulty reset
                d = dict(cyc=int(t[1]), frame=int(t[3]), beat=int(t[5]), aln_state=iv(t[7]), huf_state=iv(t[9]),
                         aln_cnt=iv(t[11]), mstall=iv(t[13]), bitcnt=iv(t[15]))
                L['rst'].append(d)
            elif k == 'ABORT': L['abort'].append((int(t[1]), int(t[2])))
            elif k == 'H': L['H'].append((int(t[1]), int(t[2])))
            elif k == 'IS': L['IS'].append((int(t[1]), int(t[2])))
            elif k == 'OS': L['OS'].append(tuple(int(x) for x in t[1:7]))
            elif k == 'BC': L['BC'][int(t[1])] = int(t[2])
            elif k == 'END': L['end'] = (t[1], t[2])
    return L


# =============================================================== scoreboard
def _signed(v, bits):
    return J.wrap(v, bits)


def scoreboard(frames, L):
    """Transaction-level comparison. Returns list of (category, detail)."""
    errs = []
    if L['end'] is None or L['end'][1] != 'OK':
        errs.append(('SIM_NOT_COMPLETED', str(L['end'])))
    # ---- build reset epochs -------------------------------------------------
    rst_cycles = [r['cyc'] for r in L['rst']]
    aborted = {fi: nb for fi, nb in L['abort']}
    ifr_cyc = {fi: c for fi, n, c in L['ifr']}
    # assign every frame to an epoch: frames with completed input go to epoch of their IFR cycle;
    # aborted frames to the epoch in which they were cut.
    def epoch_of(c):
        e = 0
        for rc in rst_cycles:
            if c > rc: e += 1
        return e
    nep = len(rst_cycles) + 1
    ep_frames = [[] for _ in range(nep)]
    abort_ep = {}
    for fi in range(len(frames)):
        if fi in ifr_cyc:
            ep_frames[epoch_of(ifr_cyc[fi])].append(fi)
        elif fi in aborted:
            # the RST record that aborted it
            for i, r in enumerate(L['rst']):
                if r['frame'] == fi:
                    abort_ep[fi] = i; ep_frames[i].append(fi); break
        else:
            pass   # frames never started (reset/aborted earlier) - none expected
    # ---- expected per epoch --------------------------------------------------
    out_ep = [[] for _ in range(nep)]
    for b, tl, c in L['out']:
        out_ep[epoch_of(c)].append((b, tl))
    zz_ep = [[] for _ in range(nep)]
    for rec in L['S'][4]:
        zz_ep[epoch_of(rec['first'])].append(rec)
    expected_blocks_all = []
    for e in range(nep):
        prev = 0
        exp_bytes_frames, exp_blocks, last_flags = [], [], []
        partial_prefix = None
        for fi in ep_frames[e]:
            f = frames[fi]
            if fi in aborted:
                nacc = aborted[fi]
                acc = f['pix'][:(nacc // 64) * 64]
                if acc:
                    bp = J.BitPacker()
                    for bi in range(len(acc) // 64):
                        zz = J.block_coeffs(acc[bi * 64:(bi + 1) * 64])
                        for (_, _, cc, ll, a, al) in J.encode_block_symbols(zz, prev):
                            bp.put(cc, ll); bp.put(a, al)
                        prev = zz[0]; exp_blocks.append(zz); last_flags.append(-1)
                    partial_prefix = bp.out
                continue
            r = J.encode_frame(f['pix'], prev)
            prev = r['prev_dc']
            exp_bytes_frames.append(r['bytes'])
            for i, zz in enumerate(r['coeffs']):
                exp_blocks.append(zz); last_flags.append(63 if i == len(r['coeffs']) - 1 else -1)
        final_epoch = (e == nep - 1)
        # ---- coefficient-level comparison ----
        obs = zz_ep[e]
        if len(obs) > len(exp_blocks):
            errs.append(('COEFF_EXTRA_BLOCKS', f'epoch {e}: got {len(obs)} exp {len(exp_blocks)}'))
        if final_epoch and len(obs) < len(exp_blocks):
            errs.append(('COEFF_MISSING_BLOCKS', f'epoch {e}: got {len(obs)} exp {len(exp_blocks)}'))
        nmis = 0
        for i, rec in enumerate(obs[:len(exp_blocks)]):
            got = [_signed(v, 12) for v in rec['vals']]
            if rec['n'] != 64:
                errs.append(('COEFF_BLOCK_LENGTH', f'epoch {e} blk {i} n={rec["n"]}')); continue
            if got != exp_blocks[i]:
                if nmis < 3:
                    pos = next(j for j in range(64) if got[j] != exp_blocks[i][j])
                    errs.append(('COEFF_MISMATCH', f'epoch {e} blk {i} pos {pos} got {got[pos]} exp {exp_blocks[i][pos]}'))
                nmis += 1
            if rec['lastpos'] != last_flags[i]:
                errs.append(('INTERNAL_TLAST_POSITION', f'epoch {e} blk {i} lastpos {rec["lastpos"]} exp {last_flags[i]}'))
        if nmis > 3:
            errs.append(('COEFF_MISMATCH', f'epoch {e}: {nmis} mismatching blocks in total'))
        # ---- byte-level comparison, segmented by TLAST ----
        segs, cur = [], []
        for b, tl in out_ep[e]:
            cur.append(b)
            if tl:
                segs.append(cur); cur = []
        if len(segs) > len(exp_bytes_frames):
            errs.append(('EXTRA_OUTPUT_FRAMES', f'epoch {e}: got {len(segs)} exp {len(exp_bytes_frames)}'))
        for i, (g, x) in enumerate(zip(segs, exp_bytes_frames)):
            if g != x:
                pos = next((j for j in range(min(len(g), len(x))) if g[j] != x[j]), min(len(g), len(x)))
                cat = 'BYTE_MISMATCH' if pos < min(len(g), len(x)) else ('OUTPUT_TRUNCATED' if len(g) < len(x) else 'OUTPUT_EXTRA_BYTES')
                errs.append((cat, f'epoch {e} frame {i} at byte {pos}: got {len(g)} B exp {len(x)} B'))
        if final_epoch:
            if len(segs) < len(exp_bytes_frames):
                errs.append(('MISSING_OUTPUT_FRAMES', f'epoch {e}: got {len(segs)} exp {len(exp_bytes_frames)}'))
            if cur:
                errs.append(('BYTES_WITHOUT_TLAST', f'epoch {e}: {len(cur)} trailing bytes'))
        else:
            # bytes emitted before a reset must be a prefix of what was expected next
            if cur:
                k = len(segs)
                ref = exp_bytes_frames[k] if k < len(exp_bytes_frames) else (partial_prefix or [])
                if cur != ref[:len(cur)]:
                    errs.append(('PRE_RESET_PREFIX_MISMATCH', f'epoch {e}: {len(cur)} bytes'))
        # ---- byte-stuffing rule on raw output ----
        bl = [b for b, _ in out_ep[e]]
        for j in range(len(bl) - 1):
            if bl[j] == 0xFF and bl[j + 1] != 0x00:
                errs.append(('UNSTUFFED_FF', f'epoch {e} byte {j}')); break
        for g in segs:
            if g and g[-1] == 0xFF:
                errs.append(('FRAME_ENDS_WITH_FF', f'epoch {e}')); break
    return errs


def checker_violations(L):
    """Assertion-equivalent checker failures (protocol, boundary, reset, liveness)."""
    names = {}
    for c, n, info in L['viol']:
        if n in ('HOST_TIMEOUT', 'WATCHDOG_MAXCYC', 'LIVENESS_TIMEOUT', 'MISSING_OUTPUT_FRAMES'):
            continue
        names.setdefault(n, []).append((c, info))
    return names


def timeout_events(L):
    return [n for c, n, i in L['viol'] if n in ('HOST_TIMEOUT', 'WATCHDOG_MAXCYC', 'LIVENESS_TIMEOUT', 'MISSING_OUTPUT_FRAMES')]


# =============================================================== coverage model
HSTATE = ['IDLE', 'ENC_DC', 'SCAN_AC', 'ENC_AC', 'SEND_EOB', 'FLUSH']


def dur_bin(d, edges):
    for name, lo, hi in edges:
        if lo <= d <= hi: return name
    return None


GAP_DUR = [('1', 1, 1), ('2-3', 2, 3), ('4-15', 4, 15), ('16+', 16, 10 ** 9)]
IS_DUR = [('1-15', 1, 15), ('16-63', 16, 63), ('64-191', 64, 191), ('192+', 192, 10 ** 9)]
OS_DUR = [('1', 1, 1), ('2-3', 2, 3), ('4-15', 4, 15), ('16-63', 16, 63), ('64+', 64, 10 ** 9)]
BC_BINS = [('0-7', 0, 7), ('8-15', 8, 15), ('16-23', 16, 23), ('24-31', 24, 31), ('32-47', 32, 47), ('48-64', 48, 64)]
AC_LENS = sorted(set(l for (c, l) in J.AC_CODE.values()))
DC_LENS = sorted(set(l for (c, l) in J.DC_CODE.values()))


def define_bins():
    """Returns ordered dict group -> list of bin names."""
    G = {}
    G['B1_term_pixels_in_last_block'] = [f'k{k}' for k in range(1, 65)]
    G['B2_blocks_per_frame'] = ['1', '2', '3-7', '8+']
    G['B3_frame_sequencing'] = ['back_to_back_frames', 'consecutive_tlast_cycles', 'single_pixel_frame']
    G['B4_src_gap_position'] = [f'p{p}' for p in range(64)]
    G['B5_src_gap_duration'] = [n for n, _, _ in GAP_DUR]
    G['B6_gap_at_boundary_x_dur'] = [f'{p}_{n}' for p in ('p0', 'p63') for n, _, _ in GAP_DUR]
    G['B7_dut_input_stall_position'] = [f'p{p}' for p in range(0, 64, 8)]
    G['B8_dut_input_stall_duration'] = [n for n, _, _ in IS_DUR]
    G['B9_out_stall_huffman_state'] = HSTATE[:]
    G['B10_out_stall_duration'] = [n for n, _, _ in OS_DUR]
    G['B11_out_stall_special'] = ['on_tlast_byte', 'on_FF_byte', 'with_stuffing_pending']
    G['B12_reset_recovery'] = ['idle', 'mid_block_input', 'during_padding', 'during_entropy_coding', 'during_output_stall']
    G['E1_dc_category'] = [f'c{c}' for c in range(12)]
    G['E2_dc_diff_sign'] = ['neg', 'zero', 'pos']
    G['E3_ac_run'] = [f'r{r}' for r in range(16)]
    G['E4_ac_size'] = [f's{s}' for s in range(1, 11)]
    G['E5_ac_run_size_symbol'] = [f'{r:X}/{s:X}' for r in range(16) for s in range(1, 11)]
    G['E6_zrl_eob'] = ['zrl_x1', 'zrl_x2', 'zrl_x3', 'eob_present', 'eob_absent_last_coeff_nonzero', 'all_ac_zero']
    G['E7_ac_amplitude_edges'] = [f's{s}_{sg}_{e}' for s in range(1, 11) for sg in ('pos', 'neg') for e in ('min', 'max')]
    G['E8_dc_amplitude_edges'] = [f'c{s}_{sg}_{e}' for s in range(1, 12) for sg in ('pos', 'neg') for e in ('min', 'max')]
    G['E9_ac_codeword_length'] = [f'L{l}' for l in AC_LENS]
    G['E10_dc_codeword_length'] = [f'L{l}' for l in DC_LENS]
    G['E11_byte_stuffing'] = ['ff_emitted', 'ff_as_last_data_byte', 'ff_from_flush_padding', 'two_ff_within_3_bytes']
    G['E12_flush_pad_bits'] = [f'pad{p}' for p in range(8)]
    G['E13_bit_buffer_occupancy'] = [n for n, _, _ in BC_BINS]
    return G


def new_cov():
    return {g: {b: 0 for b in bins} for g, bins in define_bins().items()}


def add_hit(cov, g, b, n=1):
    if g in cov and b in cov[g]:
        cov[g][b] += n


def sample_entropy(cov, zz_blocks_with_dc):
    """zz_blocks_with_dc: list of (zz, prev_dc)."""
    for zz, prev in zz_blocks_with_dc:
        d = zz[0] - prev
        c = J.category(d)
        add_hit(cov, 'E1_dc_category', f'c{c}')
        add_hit(cov, 'E2_dc_diff_sign', 'neg' if d < 0 else ('zero' if d == 0 else 'pos'))
        add_hit(cov, 'E10_dc_codeword_length', f'L{J.DC_CODE[c][1]}')
        if c > 0:
            a = abs(d); sg = 'pos' if d > 0 else 'neg'
            if a == (1 << (c - 1)): add_hit(cov, 'E8_dc_amplitude_edges', f'c{c}_{sg}_min')
            if a == (1 << c) - 1: add_hit(cov, 'E8_dc_amplitude_edges', f'c{c}_{sg}_max')
        syms = J.encode_block_symbols(zz, prev)
        nz = 0
        for kind, sym, code, ln, amp, al in syms:
            if kind == 'AC':
                r, s = sym >> 4, sym & 15
                add_hit(cov, 'E3_ac_run', f'r{r}'); add_hit(cov, 'E4_ac_size', f's{s}')
                add_hit(cov, 'E5_ac_run_size_symbol', f'{r:X}/{s:X}')
                add_hit(cov, 'E9_ac_codeword_length', f'L{ln}')
            elif kind == 'ZRL':
                nz += 1; add_hit(cov, 'E9_ac_codeword_length', f'L{ln}')
            elif kind == 'EOB':
                add_hit(cov, 'E9_ac_codeword_length', f'L{ln}')
        if nz: add_hit(cov, 'E6_zrl_eob', f'zrl_x{min(nz, 3)}')
        if any(k == 'EOB' for k, *_ in syms): add_hit(cov, 'E6_zrl_eob', 'eob_present')
        if zz[63] != 0: add_hit(cov, 'E6_zrl_eob', 'eob_absent_last_coeff_nonzero')
        if all(v == 0 for v in zz[1:]): add_hit(cov, 'E6_zrl_eob', 'all_ac_zero')
        for v in zz[1:]:
            if v:
                s = J.category(v); a = abs(v); sg = 'pos' if v > 0 else 'neg'
                if a == (1 << (s - 1)): add_hit(cov, 'E7_ac_amplitude_edges', f's{s}_{sg}_min')
                if a == (1 << s) - 1: add_hit(cov, 'E7_ac_amplitude_edges', f's{s}_{sg}_max')


def sample_frames_static(cov, frames, accepted_frames):
    """Boundary bins that depend only on the stimulus actually accepted."""
    prev_last_gap0 = False
    for fi in accepted_frames:
        f = frames[fi]
        n = len(f['pix'])
        k = n % 64 or 64
        add_hit(cov, 'B1_term_pixels_in_last_block', f'k{k}')
        nb = (n + 63) // 64
        add_hit(cov, 'B2_blocks_per_frame', '1' if nb == 1 else '2' if nb == 2 else '3-7' if nb <= 7 else '8+')
        gaps = f.get('gaps') or [0] * n
        if n == 1: add_hit(cov, 'B3_frame_sequencing', 'single_pixel_frame')
        if fi > 0 and (fi - 1) in accepted_frames and gaps[0] == 0:
            add_hit(cov, 'B3_frame_sequencing', 'back_to_back_frames')
            if n == 1 and len(frames[fi - 1]['pix']) == 1:
                add_hit(cov, 'B3_frame_sequencing', 'consecutive_tlast_cycles')
        for i, g in enumerate(gaps):
            if g > 0:
                p = i % 64
                add_hit(cov, 'B4_src_gap_position', f'p{p}')
                db = dur_bin(g, GAP_DUR)
                add_hit(cov, 'B5_src_gap_duration', db)
                if p in (0, 63): add_hit(cov, 'B6_gap_at_boundary_x_dur', f'p{p}_{db}')


def sample_dynamic(cov, L, frames):
    for pos, d in L['IS']:
        if pos % 8 == 0: add_hit(cov, 'B7_dut_input_stall_position', f'p{pos}')
        add_hit(cov, 'B8_dut_input_stall_duration', dur_bin(d, IS_DUR))
    for st, ff, last, isff, bits, d in L['OS']:
        if 0 <= st < 6: add_hit(cov, 'B9_out_stall_huffman_state', HSTATE[st])
        add_hit(cov, 'B10_out_stall_duration', dur_bin(d, OS_DUR))
        if last: add_hit(cov, 'B11_out_stall_special', 'on_tlast_byte')
        if isff: add_hit(cov, 'B11_out_stall_special', 'on_FF_byte')
        if ff: add_hit(cov, 'B11_out_stall_special', 'with_stuffing_pending')
    for r in L['rst']:
        if r['mstall']: add_hit(cov, 'B12_reset_recovery', 'during_output_stall')
        if r['aln_state'] == 1: add_hit(cov, 'B12_reset_recovery', 'during_padding')
        elif r['beat'] > 0 and r['aln_cnt'] != 0: add_hit(cov, 'B12_reset_recovery', 'mid_block_input')
        if r['huf_state'] != 0: add_hit(cov, 'B12_reset_recovery', 'during_entropy_coding')
        if r['huf_state'] == 0 and r['bitcnt'] == 0 and r['aln_cnt'] == 0 and r['aln_state'] == 0 and not r['mstall'] and r['beat'] == 0:
            add_hit(cov, 'B12_reset_recovery', 'idle')
    for b, n in L['BC'].items():
        add_hit(cov, 'E13_bit_buffer_occupancy', dur_bin(b, BC_BINS) or '48-64', n)
    # stuffing / flush observed on the DUT output, segmented per frame
    seg = []
    for b, tl, c in L['out']:
        seg.append(b)
        if tl:
            _stuff_bins(cov, seg); seg = []


def _stuff_bins(cov, seg):
    ffs = [i for i in range(len(seg) - 1) if seg[i] == 0xFF and seg[i + 1] == 0x00]
    if ffs: add_hit(cov, 'E11_byte_stuffing', 'ff_emitted')
    if len(seg) >= 2 and seg[-2] == 0xFF and seg[-1] == 0x00:
        add_hit(cov, 'E11_byte_stuffing', 'ff_as_last_data_byte')
    for a, b in zip(ffs, ffs[1:]):
        if b - a <= 3: add_hit(cov, 'E11_byte_stuffing', 'two_ff_within_3_bytes'); break


def sample_flush_from_model(cov, frames, accepted_frames, L):
    rst_cycles = [r['cyc'] for r in L['rst']]
    ifr_c = {fi: c for fi, n, c in L['ifr']}
    prev, ri = 0, 0
    for fi in accepted_frames:
        while ri < len(rst_cycles) and ifr_c.get(fi, 0) > rst_cycles[ri]:
            prev = 0; ri += 1
        r = J.encode_frame(frames[fi]['pix'], prev)
        prev = r['prev_dc']
        add_hit(cov, 'E12_flush_pad_bits', f"pad{r['pad']}")
        b = r['bytes']
        if r['pad'] and len(b) >= 2 and b[-2] == 0xFF and b[-1] == 0x00:
            add_hit(cov, 'E11_byte_stuffing', 'ff_from_flush_padding')


def collect_coverage(cov, frames, L):
    """Sample all groups from one simulation (observed DUT behaviour)."""
    ifr = [fi for fi, n, c in L['ifr']]
    sample_frames_static(cov, frames, set(ifr))
    sample_dynamic(cov, L, frames)
    # entropy bins from the coefficients observed at the Huffman input
    rst_cycles = [r['cyc'] for r in L['rst']]
    prev, ri = 0, 0
    pairs = []
    for rec in L['S'][4]:
        while ri < len(rst_cycles) and rec['first'] > rst_cycles[ri]:
            prev = 0; ri += 1
        zz = [J.wrap(v, 12) for v in rec['vals']]
        if len(zz) == 64:
            pairs.append((zz, prev)); prev = zz[0]
            if J.DC_FRAME_RESET and rec['lastpos'] == 63: prev = 0   # REV2 L3: predictor restarts at frame end
    sample_entropy(cov, pairs)
    # flush padding is computed for the frames that completed (no reset between); approximate per epoch
    sample_flush_from_model(cov, frames, [fi for fi in ifr], L)


def summarize(cov, excluded=None):
    excluded = excluded or {}
    rows, th, tt = [], 0, 0
    for g, bins in cov.items():
        ex = set(excluded.get(g, []))
        act = {b: n for b, n in bins.items() if b not in ex}
        hit = sum(1 for n in act.values() if n > 0)
        rows.append((g, hit, len(act), len(ex)))
        th += hit; tt += len(act)
    return rows, th, tt


def merge_cov(a, b):
    for g in a:
        for k in a[g]:
            a[g][k] += b[g][k]
    return a
