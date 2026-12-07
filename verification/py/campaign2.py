"""campaign2.py - multi-seed closure experiment: CR, CD (existing), CD+ (improved), GA (CDTG baseline).
Golden = work/sim_rtl_fix (R1+L1+L3 fixed). Each (arm, seed) is an independent process with its own RNG seed.
Per batch (10 frames) it records cumulative coverage, frames, simulated cycles, wall-clock; saves the frame
batches so they can be replayed on mutants (verification/runs/closure2/<arm>_s<seed>.pkl).
Usage: python campaign2.py <nbatches> <seeds comma> <arms comma> [workers]"""
import os, sys, json, time, pickle
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(__file__))
import jpegref as J, vlib as V, stimgen as S, stimgen2 as S2, campaign as C

OUT = os.path.join(V.ROOT, 'verification', 'runs', 'closure2')
RTL = os.path.join(V.ROOT, 'work', 'sim_rtl_fix')
os.makedirs(OUT, exist_ok=True)
EX, WHY = C.exclusions()


def frame_cov(vvp, fr, tag, seed):
    st, lg = os.path.join(OUT, f'{tag}_f.stim'), os.path.join(OUT, f'{tag}_f.log')
    V.write_stim([fr], st); V.run_sim(vvp, st, lg, seed=seed, maxcyc=400000)
    L = V.parse_log(lg); cov = V.new_cov()
    V.collect_coverage(cov, [fr], L)
    return {(g, b) for g in cov for b, n in cov[g].items() if n}


def task(args):
    arm, seed, nb, k = args
    tag = f'{arm}_s{seed}'
    vvp = os.path.join(OUT, f'{tag}.vvp')
    ok, e = V.compile_tb(RTL, vvp); assert ok, e
    if arm == 'CR': gen = S.CRGen(seed)
    elif arm == 'CD': gen = S.CDGen(seed, EX)
    elif arm == 'CDP': gen = S2.CDPGen(seed, EX)
    elif arm == 'GA': gen = S2.GAGen(seed, EX, evaluator=lambda fr: frame_cov(vvp, fr, tag, seed), pop=k)
    else: raise ValueError(arm)
    cov = V.new_cov(); hist, fails, batches = [], [], []
    frames_t = cycles_t = 0; t0 = time.time(); gen_time = 0.0
    for bi in range(nb):
        tg = time.time(); fr = gen.batch(k, cov); gen_time += time.time() - tg
        st, lg = os.path.join(OUT, f'{tag}_b.stim'), os.path.join(OUT, f'{tag}_b.log')
        V.write_stim(fr, st); V.run_sim(vvp, st, lg, seed=seed * 1000 + bi, maxcyc=3000000)
        L = V.parse_log(lg)
        sb = V.scoreboard(fr, L); ck = V.checker_violations(L); to = V.timeout_events(L)
        if sb or ck or to: fails.append(dict(batch=bi, sb=sb[:3], ck={n: len(v) for n, v in ck.items()}, to=to))
        V.collect_coverage(cov, fr, L)
        batches.append(fr)
        frames_t += len(fr); cycles_t += int(L['end'][0]) if L['end'] else 0
        rows, h, t = V.summarize(cov, EX)
        hb = sum(r[1] for r in rows if r[0].startswith('B')); he = sum(r[1] for r in rows if r[0].startswith('E'))
        hist.append(dict(batch=bi + 1, frames=frames_t, cycles=cycles_t, hit=h, total=t, hit_B=hb, hit_E=he,
                         wall=round(time.time() - t0, 1)))
    res = dict(arm=arm, seed=seed, hist=hist, fails=fails, wall_s=round(time.time() - t0, 1), gen_s=round(gen_time, 1))
    pickle.dump(dict(res=res, batches=batches, cov=cov), open(os.path.join(OUT, f'{tag}.pkl'), 'wb'))
    for f in os.listdir(OUT):
        if f.startswith(tag) and (f.endswith('.vvp') or f.endswith('.stim') or f.endswith('.log')): os.remove(os.path.join(OUT, f))
    h = hist[-1]
    print(arm, seed, 'frames', h['frames'], 'cycles', h['cycles'], 'cov', h['hit'], '/', h['total'], 'fails', len(fails), 'wall', res['wall_s'], flush=True)
    return res


if __name__ == '__main__':
    nb = int(sys.argv[1]); seeds = [int(s) for s in sys.argv[2].split(',')]; arms = sys.argv[3].split(',')
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else 6
    jobs = [(a, s, nb, 10) for a in arms for s in seeds if not os.path.exists(os.path.join(OUT, f'{a}_s{s}.pkl'))]
    jobs.sort(key=lambda j: 0 if j[0] == 'GA' else 1)    # slowest first
    with Pool(workers) as p:
        for r in p.imap_unordered(task, jobs): pass
