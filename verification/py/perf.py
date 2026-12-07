"""
perf.py - measured end-to-end throughput, latency and stage overlap.
Stimulus: 256x256 crop of skimage 'camera' (1024 blocks) as one frame,
block-ordered upstream of the DUT. Clock period 10 ns (100 MHz simulation clock;
this is NOT a timing-closure result).
Scenarios: continuous traffic, random output backpressure (10..90 % of cycles
TREADY low), bursty backpressure, and a half-rate source (as in jpeg_tb.sv).
"""
import os, sys, json, statistics as st
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np
import jpegref as J, vlib as V

OUT = os.path.join(V.ROOT, 'verification', 'runs', 'perf')


def frame_pixels():
    import warnings; warnings.filterwarnings('ignore')
    import skimage.data as d
    im = d.camera()[128:384, 128:384]
    return J.to_block_order(im.tolist())


SCEN = [('continuous', (0, 0, 0, 0), 0), ('bp10', (1, 10, 0, 0), 0), ('bp30', (1, 30, 0, 0), 0), ('bp50', (1, 50, 0, 0), 0),
        ('bp70', (1, 70, 0, 0), 0), ('bp90', (1, 90, 0, 0), 0), ('burst100of400', (2, 100, 400, 0), 0),
        ('src_half_rate', (0, 0, 0, 0), 1)]


def analyse(L, npix):
    acc_first = L['S'][1][0]['first']; acc_last = L['S'][1][-1]['last']
    blocks = len(L['S'][1])
    starts = [r['first'] for r in L['S'][1]]
    cpb = [b - a for a, b in zip(starts, starts[1:])]
    H = dict(L['H'])
    lat_first = [H[i] - L['S'][1][i]['first'] for i in range(blocks) if i in H]
    lat_last = [H[i] - L['S'][1][i]['last'] for i in range(blocks) if i in H]
    outc = [c for b, tl, c in L['out']]
    nbytes = len(outc)
    res = dict(blocks=blocks, pixels=npix, cycles_input=acc_last - acc_first + 1,
               accept_px_per_cycle=round(npix / (acc_last - acc_first + 1), 4),
               steady_cycles_per_block_median=st.median(cpb[10:]) if len(cpb) > 20 else None,
               cycles_per_block_min=min(cpb), cycles_per_block_max=max(cpb),
               first_in_to_first_out=outc[0] - acc_first, last_in_to_last_out=outc[-1] - acc_last,
               total_cycles_first_in_to_last_out=outc[-1] - acc_first,
               end_to_end_px_per_cycle=round(npix / (outc[-1] - acc_first), 4),
               out_bytes=nbytes, out_bytes_per_cycle=round(nbytes / (outc[-1] - outc[0] + 1), 4),
               block_latency_first_px_to_encoded_min=min(lat_first), block_latency_first_px_to_encoded_median=st.median(lat_first),
               block_latency_first_px_to_encoded_max=max(lat_first),
               block_latency_last_px_to_encoded_min=min(lat_last), block_latency_last_px_to_encoded_max=max(lat_last),
               dut_input_stall_events=len(L['IS']), dut_input_stall_cycles=sum(d for p, d in L['IS']),
               max_bit_count=max(L['BC']) if L['BC'] else None)
    gantt = []
    for i in range(min(6, blocks)):
        row = dict(block=i)
        for iface, nm in ((1, 'aligner_out'), (2, 'dct2d_out'), (3, 'quant_out'), (4, 'zigzag_out')):
            if i < len(L['S'][iface]):
                row[nm] = (L['S'][iface][i]['first'] - acc_first, L['S'][iface][i]['last'] - acc_first)
        if i in H: row['huffman_encoded'] = H[i] - acc_first
        gantt.append(row)
    res['gantt_first_blocks'] = gantt
    return res


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    rtl = os.path.join(V.ROOT, 'work', sys.argv[1] if len(sys.argv) > 1 else 'sim_rtl_fix')
    vvp = os.path.join(OUT, 'tb.vvp'); ok, e = V.compile_tb(rtl, vvp); assert ok, e
    px = frame_pixels()
    allr = {}
    for name, bp, g in SCEN:
        fr = [dict(pix=px, gaps=[g] * len(px), bp=bp)]
        stf, lg = os.path.join(OUT, f'{name}.stim'), os.path.join(OUT, f'{name}.log')
        V.write_stim(fr, stf); V.run_sim(vvp, stf, lg, seed=3, maxcyc=8000000)
        L = V.parse_log(lg)
        sb = V.scoreboard(fr, L); ck = V.checker_violations(L)
        r = analyse(L, len(px)); r['scoreboard_errors'] = sb; r['checker_violations'] = {k: len(v) for k, v in ck.items()}
        allr[name] = r
        print(name, {k: r[k] for k in ('accept_px_per_cycle', 'steady_cycles_per_block_median', 'end_to_end_px_per_cycle',
                                       'first_in_to_first_out', 'block_latency_first_px_to_encoded_median',
                                       'block_latency_first_px_to_encoded_max', 'max_bit_count')}, 'sb', len(sb), 'ck', r['checker_violations'], flush=True)
        json.dump(allr, open(os.path.join(OUT, 'perf_results.json'), 'w'), indent=1)
        os.remove(stf)
