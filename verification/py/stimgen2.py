"""
stimgen2.py - additional stimulus generators for the Integration-journal revision.

  CDPGen : "CD+" - the existing coverage-driven controller (stimgen.CDGen) plus two hole-specific
           synthesis primitives for the entropy-coding bins that CD leaves open:
             (1) DC-pair synthesis: alternating flat-0 / flat-255 blocks (the only way to reach
                 DC-difference categories 7/8 from an 8-bit pixel interface);
             (2) extreme-pattern hill-climbing: 0/255 pixel patterns whose quantised zig-zag
                 coefficient at the target position reaches the size of a missing run/size symbol
                 while the preceding coefficients are zero.
  GAGen  : an established coverage-directed test generation (CDTG) baseline: a genetic algorithm
           over the generator parameters of the constrained-random primitives. Fitness of an
           individual (one frame) = number of still-uncovered bins that the frame hits when it is
           simulated on the DUT alone (coverage credited is observed DUT coverage). It has NO
           model-guided block synthesis, so it separates 'feedback with a generic optimiser' from
           the proposed 'feedback + model-predicted synthesis'.
"""
import random, copy
import numpy as np
import jpegref as J, vlib as V, stimgen as S


# ------------------------------------------------------------------ CD+
_HC_CACHE = {}


def _flat(v):
    return [v] * 64


def hill_climb_symbol(run, size, rng, iters=14):
    """0/255 block whose quantised zig-zag coefficient at position p=run+1 has |.| >= 2^(size-1)
    with coefficients 1..p-1 equal to zero (best effort). Returns pixel list or None."""
    key = (run, size)
    rng = random.Random(1000 * run + size)   # [REPRO FIX] pure function of (run,size): no dependence on shared RNG state or on the process-wide cache
    if key in _HC_CACHE:
        return _HC_CACHE[key]
    p = run + 1
    if p > 63:
        _HC_CACHE[key] = None; return None
    need = 1 << (size - 1)
    nat = J.ZIGZAG[p]
    v, u = divmod(nat, 8)
    import math
    best_blk, best_score = None, -1e9
    for sgn in (1, -1):
        blk = []
        for y in range(8):
            for x in range(8):
                w = math.cos((2 * x + 1) * u * math.pi / 16) * math.cos((2 * y + 1) * v * math.pi / 16)
                blk.append(255 if sgn * w > 0 else 0)

        def score(b):
            zz = J.block_coeffs(b)
            lead = sum(1 for i in range(1, p) if zz[i] != 0)
            return (-1000 * lead) + min(abs(zz[p]), need + 4) * (1 if abs(zz[p]) >= need else 0.01) - (0 if abs(zz[p]) >= need else 500)
        cur = score(blk)
        for _ in range(iters):
            improved = False
            order = list(range(64)); rng.shuffle(order)
            for i in order:
                blk[i] = 255 - blk[i]
                s = score(blk)
                if s > cur: cur = s; improved = True
                else: blk[i] = 255 - blk[i]
            if not improved: break
        zz = J.block_coeffs(blk)
        ok = abs(zz[p]) >= need and all(zz[i] == 0 for i in range(1, p))
        if cur > best_score: best_score, best_blk = cur, (list(blk) if ok else best_blk)
        if ok: break
    _HC_CACHE[key] = best_blk
    return best_blk


class CDPGen(S.CDGen):
    def __init__(self, seed, excluded=None):
        super().__init__(seed, excluded)
        self.flip = 0

    def batch(self, k, cov):
        out = super().batch(k, cov)
        r = self.rng
        dc_open = any(self.holes(cov, g) for g in ('E1_dc_category', 'E8_dc_amplitude_edges', 'E10_dc_codeword_length'))
        if dc_open:
            a, b = (0, 255) if self.flip % 2 == 0 else (255, 0)
            self.flip += 1
            out[-1] = dict(pix=_flat(a) + _flat(b) + _flat(a) + _flat(b), gaps=[0] * 256, bp=(0, 0, 0, 0), rst=None)
        # extreme-pattern symbols for run/size holes with size >= 6
        sym_h = [h for h in self.holes(cov, 'E5_ac_run_size_symbol') if int(h.split('/')[1], 16) >= 6]
        r.shuffle(sym_h)
        slot = len(out) - 2
        for h in sym_h[:max(0, min(2, slot))]:
            run, size = int(h.split('/')[0], 16), int(h.split('/')[1], 16)
            blk = hill_climb_symbol(run, size, r)
            if blk is not None:
                out[slot] = dict(pix=list(blk), gaps=[0] * 64, bp=(0, 0, 0, 0), rst=None); slot -= 1
        return out


# ------------------------------------------------------------------ GA baseline
FAMS = [f for f, _ in S.CR_FAMS]


def random_genome(r):
    return dict(nb=r.choice((1, 2, 3, 5, 9)), kk=r.choice((64, r.randint(1, 63))),
                w=[r.random() for _ in FAMS], pg=r.choice((0.0, 0.05, 0.2)), gl=r.randint(1, 40),
                gpos=r.choice((None, 0, 63, r.randint(0, 63))),
                bpm=r.choice((0, 1, 2, 3, 4, 5, 6)), bp1=r.randint(1, 85), bp2=r.randint(1, 300),
                rst=r.random() < 0.15, rb=r.random(), rd=r.randint(0, 800), rl=r.randint(1, 8))


def mutate_genome(g, r, pm=0.25):
    g = copy.deepcopy(g)
    for k in list(g):
        if r.random() > pm: continue
        if k == 'nb': g[k] = r.choice((1, 2, 3, 5, 9, 13))
        elif k == 'kk': g[k] = r.choice((64, r.randint(1, 63)))
        elif k == 'w': g[k] = [min(1.0, max(0.0, x + r.gauss(0, 0.3))) for x in g[k]]
        elif k == 'pg': g[k] = r.choice((0.0, 0.05, 0.2, 0.5))
        elif k == 'gl': g[k] = r.randint(1, 60)
        elif k == 'gpos': g[k] = r.choice((None, 0, 63, r.randint(0, 63)))
        elif k == 'bpm': g[k] = r.choice((0, 1, 2, 3, 4, 5, 6))
        elif k == 'bp1': g[k] = r.randint(1, 90)
        elif k == 'bp2': g[k] = r.randint(1, 400)
        elif k == 'rst': g[k] = r.random() < 0.3
        elif k == 'rb': g[k] = r.random()
        elif k == 'rd': g[k] = r.randint(0, 900)
        elif k == 'rl': g[k] = r.randint(1, 8)
    return g


def crossover(a, b, r):
    return {k: (a[k] if r.random() < 0.5 else b[k]) for k in a}


def express(g, r):
    n = (g['nb'] - 1) * 64 + g['kk']
    ws = g['w'] if sum(g['w']) > 0 else [1.0] * len(FAMS)
    pix = []
    for b in range((n + 63) // 64):
        fam = r.choices(FAMS, weights=[x + 1e-3 for x in ws])[0]
        pix += S.block_family(r, fam)
    pix = pix[:n]
    gaps = [0] * n
    for j in range(n):
        if r.random() < g['pg']: gaps[j] = g['gl']
    if g['gpos'] is not None:
        idx = [j for j in range(n) if j % 64 == g['gpos']]
        if idx: gaps[r.choice(idx)] = g['gl']
    bpm = g['bpm']
    bp = {0: (0, 0, 0, 0), 1: (1, g['bp1'], 0, 0), 2: (2, max(1, g['bp1'] // 3), g['bp2'], 0),
          3: (3, r.randint(0, 20), g['bp2'], 0), 4: (4, r.randint(1, 20), 0, 0), 5: (5, r.randint(2, 30), 0, 0),
          6: (6, min(90, g['bp1']), g['bp2'], 0)}[bpm]
    rst = (int(g['rb'] * (n - 1)), g['rd'], g['rl']) if g['rst'] else None
    return dict(pix=pix, gaps=gaps, bp=bp, rst=rst)


class GAGen:
    """Batch interface identical to CRGen/CDGen. `evaluator(frame)` -> set of (group, bin) hit by the DUT."""

    def __init__(self, seed, excluded=None, evaluator=None, pop=10):
        self.rng = random.Random(seed)
        self.excluded = excluded or {}
        self.evaluator = evaluator
        self.pop = [random_genome(self.rng) for _ in range(pop)]
        self.k = pop
        self.fit = None

    def _uncovered(self, cov):
        return {(g, b) for g in cov for b, n in cov[g].items() if n == 0 and b not in set(self.excluded.get(g, []))}

    def batch(self, k, cov):
        r = self.rng
        if self.fit is not None:                   # evolve using the fitness measured on the previous batch
            order = sorted(range(len(self.pop)), key=lambda i: -self.fit[i])
            elite = [self.pop[i] for i in order[:max(2, len(order) // 5)]]
            new = list(elite)
            while len(new) < k:
                def tour():
                    c = r.sample(range(len(self.pop)), 3); return self.pop[max(c, key=lambda i: self.fit[i])]
                new.append(mutate_genome(crossover(tour(), tour(), r), r))
            self.pop = new
        frames = [express(g, r) for g in self.pop[:k]]
        unc = self._uncovered(cov)
        self.fit = []
        for fr in frames:
            hits = self.evaluator(fr) if self.evaluator else set()
            self.fit.append(len(hits & unc))
        return frames
