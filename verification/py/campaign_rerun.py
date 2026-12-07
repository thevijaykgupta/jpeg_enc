"""campaign_rerun.py - identical to campaign.py except that stimulus files and logs are kept and the output directory differs."""
"""
campaign.py - DUT-level coverage-closure experiment: conventional constrained-
random (CR) versus coverage-driven (CD) stimulus, several seeds, equal batch size.
Every batch is also checked by the scoreboard and the checkers; any failure is
recorded (the golden design for this experiment is the RTL with fix R1).
Usage: python campaign.py <rtl_dir> <tag> <nbatches> <frames_per_batch> <seeds...>
"""
import os, sys, json, math, time
sys.path.insert(0, os.path.dirname(__file__))
import jpegref as J, vlib as V, stimgen as S


def coefficient_bounds():
    """Exact upper bound of |quantised coefficient| per natural position: the DCT is
    linear, so the extreme is reached by the 0/255 pattern matching the basis sign."""
    b = {}
    for v in range(8):
        for u in range(8):
            m = 0
            for sgn in (1, -1):
                blk = []
                for y in range(8):
                    for x in range(8):
                        w = 1.0 if (u == 0 and v == 0) else math.cos((2 * x + 1) * u * math.pi / 16) * math.cos((2 * y + 1) * v * math.pi / 16)
                        blk.append(255 if sgn * w > 0 else 0)
                q = J.quantize(J.dct2d(blk))
                m = max(m, abs(q[v * 8 + u]))
            b[v * 8 + u] = m + 1          # +1 LSB margin for fixed-point rounding
    return b


def exclusions():
    """Bins that are provably unreachable from the 8-bit pixel interface."""
    b = coefficient_bounds()
    zzb = [b[J.ZIGZAG[i]] for i in range(64)]
    dcmax = zzb[0]
    dcdiff = 2 * dcmax
    ex, why = {}, {}
    ex['E1_dc_category'] = [f'c{c}' for c in range(12) if c > 0 and (1 << (c - 1)) > dcdiff]
    ex['E10_dc_codeword_length'] = sorted({f'L{J.DC_CODE[c][1]}' for c in range(12) if c > 0 and (1 << (c - 1)) > dcdiff} -
                                          {f'L{J.DC_CODE[c][1]}' for c in range(12) if c == 0 or (1 << (c - 1)) <= dcdiff})
    ex['E8_dc_amplitude_edges'] = [f'c{c}_{sg}_{e}' for c in range(1, 12) for sg in ('pos', 'neg') for e in ('min', 'max')
                                   if ((1 << (c - 1)) if e == 'min' else (1 << c) - 1) > dcdiff]
    acmax = max(zzb[1:])
    ex['E4_ac_size'] = [f's{s}' for s in range(1, 11) if (1 << (s - 1)) > acmax]
    ex['E7_ac_amplitude_edges'] = [f's{s}_{sg}_{e}' for s in range(1, 11) for sg in ('pos', 'neg') for e in ('min', 'max')
                                   if ((1 << (s - 1)) if e == 'min' else (1 << s) - 1) > acmax]
    sym = []
    for r in range(16):
        for s in range(1, 11):
            feas = any(zzb[i] >= (1 << (s - 1)) for i in range(r + 1, 64))
            if not feas: sym.append(f'{r:X}/{s:X}')
    ex['E5_ac_run_size_symbol'] = sym
    feas_len = set(); infeas_len = set()
    for r in range(16):
        for s in range(1, 11):
            l = f"L{J.AC_CODE[(r << 4) | s][1]}"
            (infeas_len if f'{r:X}/{s:X}' in sym else feas_len).add(l)
    feas_len |= {f"L{J.AC_CODE[0][1]}", f"L{J.AC_CODE[0xF0][1]}"}
    ex['E9_ac_codeword_length'] = sorted(infeas_len - feas_len)
    why = dict(dc_q_max=dcmax, dc_diff_max=dcdiff, ac_q_max=acmax, per_zigzag_bound=zzb)
    return ex, why


def closure(gen, rtl_vvp, tag, seed, nb, k, ex, outdir):
    cov = V.new_cov()
    hist, fails, frames_total, cycles_total = [], [], 0, 0
    for bi in range(nb):
        fr = gen.batch(k, cov)
        st = os.path.join(outdir, f'{tag}_s{seed}_b{bi}.stim'); lg = os.path.join(outdir, f'{tag}_s{seed}_b{bi}.log')
        V.write_stim(fr, st); V.run_sim(rtl_vvp, st, lg, seed=seed * 1000 + bi, maxcyc=3000000)
        L = V.parse_log(lg)
        sb = V.scoreboard(fr, L); ck = V.checker_violations(L); to = V.timeout_events(L)
        if sb or ck or to:
            fails.append(dict(batch=bi, sb=sb[:5], ck={n: len(v) for n, v in ck.items()}, to=to))
        V.collect_coverage(cov, fr, L)
        frames_total += len(fr); cycles_total += int(L['end'][0]) if L['end'] else 0
        rows, h, t = V.summarize(cov, ex)
        hb = sum(r[1] for r in rows if r[0].startswith('B')); tb = sum(r[2] for r in rows if r[0].startswith('B'))
        he = sum(r[1] for r in rows if r[0].startswith('E')); te = sum(r[2] for r in rows if r[0].startswith('E'))
        hist.append(dict(batch=bi + 1, frames=frames_total, cycles=cycles_total, hit=h, total=t, hit_B=hb, tot_B=tb, hit_E=he, tot_E=te))
    return dict(tag=tag, seed=seed, hist=hist, fails=fails, final=cov)


if __name__ == '__main__':
    rtl, tag, nb, k = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    seeds = [int(s) for s in sys.argv[5:]]
    outdir = os.path.join(V.ROOT, 'verification', 'runs', f'closure_{tag}_rerun')   # final audit: stimulus and logs kept
    os.makedirs(outdir, exist_ok=True)
    vvp = os.path.join(outdir, 'tb.vvp')
    ok, errs = V.compile_tb(os.path.abspath(rtl), vvp); assert ok, errs
    ex, why = exclusions()
    res = dict(exclusions=ex, exclusion_basis=why, runs=[])
    for seed in seeds:
        for name, G in (('CR', S.CRGen(seed)), ('CD', S.CDGen(seed, ex))):
            t0 = time.time()
            r = closure(G, vvp, name, seed, nb, k, ex, outdir)
            r['wall_s'] = round(time.time() - t0, 1)
            res['runs'].append(r)
            h = r['hist'][-1]
            print(name, seed, 'frames', h['frames'], 'cycles', h['cycles'], 'cov', h['hit'], '/', h['total'],
                  'B', h['hit_B'], '/', h['tot_B'], 'E', h['hit_E'], '/', h['tot_E'], 'fails', len(r['fails']), 'wall', r['wall_s'], flush=True)
            with open(os.path.join(outdir, 'closure_results.json'), 'w') as f:
                json.dump(res, f)
