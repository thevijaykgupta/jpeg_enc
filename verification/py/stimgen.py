"""
stimgen.py - stimulus for the revision-stage campaign.
  directed_suite()      : AXI-compliant re-implementation of the six original
                          directed scenarios (Table III).
  CRGen                 : conventional constrained-random generator with fixed
                          distributions (no feedback).
  CDGen                 : coverage-driven controller - same generator primitives,
                          but each batch is steered towards the bins that are still
                          un-hit, using (a) parameter targeting for boundary/stall/
                          reset bins and (b) reference-model-predicted coverage to
                          select among candidate pixel blocks for entropy bins.
"""
import random, math
import numpy as np
import jpegref as J
import vlib as V

# --------------------------------------------------------------- pixel families
_TILES = None


def natural_tiles():
    global _TILES
    if _TILES is None:
        import warnings
        warnings.filterwarnings('ignore')
        import skimage.data as d
        imgs = [d.camera(), d.moon(), d.coins(), d.text(), d.brick(), d.grass(), d.gravel(), d.clock()]
        t = []
        for im in imgs:
            H, W = (im.shape[0] // 8) * 8, (im.shape[1] // 8) * 8
            for by in range(0, H, 8):
                for bx in range(0, W, 8):
                    t.append(im[by:by + 8, bx:bx + 8].flatten().tolist())
        _TILES = t
    return _TILES


def block_family(rng, fam):
    if fam == 'uniform': return [rng.randrange(256) for _ in range(64)]
    if fam == 'flat': v = rng.randrange(256); return [v] * 64
    if fam == 'gradient':
        a, b, c = rng.uniform(-30, 30), rng.uniform(-30, 30), rng.uniform(0, 255)
        return [int(min(255, max(0, c + a * x + b * y))) for y in range(8) for x in range(8)]
    if fam == 'checker':
        lo, hi = rng.randrange(0, 64), rng.randrange(192, 256)
        return [hi if (x + y) % 2 else lo for y in range(8) for x in range(8)]
    if fam == 'extreme': return [rng.choice((0, 255)) for _ in range(64)]
    if fam == 'natural': return list(rng.choice(natural_tiles()))
    raise ValueError(fam)


CR_FAMS = [('natural', 40), ('uniform', 15), ('flat', 10), ('gradient', 15), ('checker', 5), ('extreme', 15)]


def pick_w(rng, items):
    tot = sum(w for _, w in items); r = rng.uniform(0, tot)
    for v, w in items:
        r -= w
        if r <= 0: return v
    return items[-1][0]


def synth_block(target_zz):
    """Inverse model: pixels whose quantised zig-zag coefficients approximate target_zz."""
    F = np.zeros(64)
    for i, v in enumerate(target_zz):
        F[J.ZIGZAG[i]] = v * J.QTAB[J.ZIGZAG[i]]
    F = F.reshape(8, 8)
    C = np.array([[(math.sqrt(1 / 8) if k == 0 else math.sqrt(2 / 8)) * math.cos((2 * n + 1) * k * math.pi / 16)
                   for n in range(8)] for k in range(8)])
    f = C.T @ F @ C + 128
    return [int(min(255, max(0, round(v)))) for v in f.flatten()]


# --------------------------------------------------------------- directed suite (Table III)
def directed_suite(seed=7, image_pixels=None):
    rng = random.Random(seed)
    fr = []
    g1 = lambda n: [1] * n     # one idle cycle before each beat (pace of the original send_pixel task)
    fr.append(dict(name='D1_single_block', pix=[(i * 4) & 255 for i in range(64)], gaps=g1(64)))
    for b in range(3):
        fr.append(dict(name='D2_multi_block', pix=[rng.randrange(256) for _ in range(64)], gaps=g1(64)))
    fr.append(dict(name='D3_frame_padding', pix=[i * 10 for i in range(10)], gaps=g1(10)))
    fr.append(dict(name='D4_backpressure', pix=[rng.randrange(256) for _ in range(64)] + [0], gaps=g1(65), bp=(3, 0, 60, 0)))
    for b in range(5):
        fr.append(dict(name='D5_random_burst', pix=[rng.randrange(256) for _ in range(64)], gaps=g1(64)))
    if image_pixels is not None:
        fr.append(dict(name='D6_real_image', pix=list(image_pixels), gaps=[0] * len(image_pixels)))
    return fr


# --------------------------------------------------------------- constrained random
class CRGen:
    def __init__(self, seed):
        self.rng = random.Random(seed)

    def frame(self):
        r = self.rng
        nb = pick_w(r, [(1, 30), (2, 20), (r.randint(3, 7), 35), (r.randint(8, 16), 15)])
        n = nb * 64 if r.random() < 0.5 else (nb - 1) * 64 + r.randint(1, 63)
        pix = []
        for b in range((n + 63) // 64):
            pix += block_family(r, pick_w(r, CR_FAMS))
        pix = pix[:n]
        pg = r.choice((0.0, 0.0, 0.05, 0.2))
        gaps = [(int(r.expovariate(0.3)) + 1 if r.random() < pg else 0) for _ in range(n)]
        bpm = r.choice((0, 0, 1, 1, 2, 6))
        bp = {0: (0, 0, 0, 0), 1: (1, r.choice((10, 30, 50, 70)), 0, 0), 2: (2, r.randint(1, 40), r.randint(50, 200), 0),
              6: (6, r.choice((10, 30)), r.randint(50, 300), 0)}[bpm]
        rst = None
        if r.random() < 0.04:
            rst = (r.randrange(n), r.randint(0, 600), r.randint(1, 8))
        return dict(pix=pix, gaps=gaps, bp=bp, rst=rst)

    def batch(self, k, cov=None):
        return [self.frame() for _ in range(k)]


# --------------------------------------------------------------- coverage-driven controller
class CDGen(CRGen):
    """Uses the same primitives as CRGen but chooses parameters from coverage holes."""

    def __init__(self, seed, excluded=None):
        super().__init__(seed)
        self.excluded = excluded or {}

    def holes(self, cov, g):
        ex = set(self.excluded.get(g, []))
        return [b for b, n in cov[g].items() if n == 0 and b not in ex]

    def entropy_target_block(self, cov, prev_dc):
        """Candidate search guided by model-predicted coverage."""
        r = self.rng
        cands = []
        ac_h = self.holes(cov, 'E5_ac_run_size_symbol')
        edge_h = self.holes(cov, 'E7_ac_amplitude_edges')
        for _ in range(12):
            t = [0] * 64
            t[0] = r.randint(-60, 60)
            mode = r.random()
            if ac_h and mode < 0.6:
                sym = r.choice(ac_h); run, size = int(sym.split('/')[0], 16), int(sym.split('/')[1], 16)
                pos = r.randint(1, max(1, 63 - run))
                mag = r.randint(1 << (size - 1), (1 << size) - 1)
                t[min(63, pos + run)] = mag * r.choice((1, -1))
                if r.random() < 0.5 and pos > 1: t[pos - 1] = r.choice((1, -1))
            elif edge_h and mode < 0.8:
                e = r.choice(edge_h); s = int(e.split('_')[0][1:]); sg = 1 if 'pos' in e else -1
                mag = (1 << (s - 1)) if e.endswith('min') else (1 << s) - 1
                t[r.randint(1, 10)] = sg * mag
            else:
                for i in range(1, 64):
                    if r.random() < 0.15: t[i] = r.choice((1, -1)) * r.randint(1, 3)
            cands.append(synth_block(t))
        for _ in range(4):
            cands.append(block_family(r, pick_w(r, CR_FAMS)))
        best, bs = None, -1
        for c in cands:
            zz = J.block_coeffs(c)
            tmp = V.new_cov()
            V.sample_entropy(tmp, [(zz, prev_dc)])
            score = sum(1 for g in tmp for b, n in tmp[g].items() if n and cov[g][b] == 0)
            if score > bs: best, bs = c, score
        return best

    def batch(self, k, cov):
        r = self.rng
        out = []
        term_h = self.holes(cov, 'B1_term_pixels_in_last_block')
        nb_h = self.holes(cov, 'B2_blocks_per_frame')
        gp_h = self.holes(cov, 'B4_src_gap_position')
        gd_h = self.holes(cov, 'B5_src_gap_duration') + self.holes(cov, 'B6_gap_at_boundary_x_dur')
        seq_h = self.holes(cov, 'B3_frame_sequencing')
        os_h = self.holes(cov, 'B9_out_stall_huffman_state') + self.holes(cov, 'B10_out_stall_duration') + self.holes(cov, 'B11_out_stall_special')
        rs_h = self.holes(cov, 'B12_reset_recovery')
        is_h = self.holes(cov, 'B8_dut_input_stall_duration')
        ent_open = any(self.holes(cov, g) for g in ('E1_dc_category', 'E5_ac_run_size_symbol', 'E7_ac_amplitude_edges', 'E8_dc_amplitude_edges', 'E6_zrl_eob'))
        prev_dc = 0
        for i in range(k):
            # ---- frame length (B1/B2)
            if term_h:
                kk = int(term_h.pop(r.randrange(len(term_h)))[1:])
            else:
                kk = r.choice((64, r.randint(1, 63)))
            nb = r.choice((1, 2))
            if nb_h:
                want = nb_h.pop(0); nb = {'1': 1, '2': 2, '3-7': r.randint(3, 7), '8+': r.randint(8, 12)}[want]
            n = (nb - 1) * 64 + kk
            # sequencing holes: single-pixel back-to-back frames
            if seq_h and i < k - 1 and r.random() < 0.5:
                seq_h = []
                out.append(dict(pix=[r.randrange(256)], gaps=[0], bp=(0, 0, 0, 0)))
                out.append(dict(pix=[r.randrange(256)], gaps=[0], bp=(0, 0, 0, 0)))
                continue
            pix = []
            for b in range((n + 63) // 64):
                if ent_open and r.random() < 0.7:
                    blk = self.entropy_target_block(cov, prev_dc)
                else:
                    blk = block_family(r, pick_w(r, CR_FAMS))
                pix += blk
                prev_dc = J.block_coeffs(blk)[0]
            pix = pix[:n]
            # ---- source gaps (B4-B6)
            gaps = [0] * n
            for _ in range(min(6, len(gp_h) + len(gd_h))):
                if gp_h:
                    p = int(gp_h.pop(r.randrange(len(gp_h)))[1:])
                else:
                    p = r.choice((0, 63))
                d = r.choice((1, 2, 3, 5, 9, 20))
                if gd_h:
                    want = gd_h.pop(r.randrange(len(gd_h)))
                    if '_' in want:
                        p = int(want.split('_')[0][1:]); want = want.split('_')[1]
                    d = {'1': 1, '2-3': r.randint(2, 3), '4-15': r.randint(4, 15), '16+': r.randint(16, 40)}[want]
                idx = [j for j in range(n) if j % 64 == p]
                if idx: gaps[r.choice(idx)] = d
            # ---- backpressure (B8-B11)
            bp = (0, 0, 0, 0)
            if os_h or is_h:
                h = (os_h + is_h)[r.randrange(len(os_h) + len(is_h))]
                if h == 'on_tlast_byte': bp = (5, r.randint(2, 30), 0, 0)
                elif h in ('on_FF_byte', 'with_stuffing_pending'): bp = (4, r.randint(1, 20), 0, 0)
                elif h in ('64+', '192+', '64-191'): bp = (3, r.randint(0, 5), r.randint(200, 400), 0)
                elif h in ('16-63',): bp = (3, r.randint(0, 20), r.randint(16, 63), 0)
                elif h in ('1', '2-3', '4-15', '1-15'): bp = (1, 50, 0, 0)
                else: bp = (1, r.choice((50, 70, 85)), 0, 0)
            # ---- reset recovery (B12)
            rst = None
            if rs_h and r.random() < 0.5:
                h = rs_h.pop(r.randrange(len(rs_h)))
                if h == 'idle': rst = (n - 1, 3000 + 300 * nb, 3)
                elif h == 'mid_block_input': rst = (r.randint(1, max(1, n - 2)), 0, 3)
                elif h == 'during_padding':
                    if n % 64 == 0 or n % 64 > 40: n = (nb - 1) * 64 + r.randint(1, 20); pix = pix[:n]; gaps = gaps[:n]
                    rst = (n - 1, r.randint(1, 10), 3)
                elif h == 'during_entropy_coding': rst = (n - 1, r.randint(450, 650), 3)
                elif h == 'during_output_stall':
                    bp = (3, 0, 300, 0); rst = (n - 1, r.randint(600, 800), 3)
            out.append(dict(pix=pix, gaps=gaps, bp=bp, rst=rst))
        return out
