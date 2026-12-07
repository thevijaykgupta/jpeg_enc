"""
ablation.py - separates the effect of coverage feedback from the effect of the
inverse-transform block synthesizer (final-audit experiment).
  CRS : constrained random + synthesized blocks drawn at random (no feedback)
  CDN : coverage-driven feedback for all groups, but entropy blocks drawn from the
        CR pixel families (no synthesizer, no model-predicted ranking)
Same batch size, number of batches, seeds and coverage model as campaign.py.
Usage: python ablation.py <rtl_dir> <nbatches> <frames_per_batch> <seeds...>
"""
import os, sys, json, time, random
sys.path.insert(0, os.path.dirname(__file__))
import vlib as V, stimgen as S, campaign as C


class CRSGen(S.CRGen):
    """CR with an additional primitive: blocks synthesized from a random coefficient target."""
    P_SYNTH = 0.35

    def frame(self):
        f = super().frame()
        r = self.rng
        pix = f['pix']
        out = []
        for b in range((len(pix) + 63) // 64):
            if r.random() < self.P_SYNTH:
                t = [0] * 64
                t[0] = r.randint(-60, 60)
                run, size = r.randint(0, 15), r.randint(1, 7)
                mag = r.randint(1 << (size - 1), (1 << size) - 1)
                t[min(63, 1 + run + r.randint(0, max(0, 62 - run)))] = r.choice((1, -1)) * mag
                out += S.synth_block(t)
            else:
                out += pix[b * 64:(b + 1) * 64]
        f['pix'] = out[:len(pix)]
        return f


class CDNGen(S.CDGen):
    """CD feedback without the synthesizer: entropy blocks come from the CR families."""

    def entropy_target_block(self, cov, prev_dc):
        return S.block_family(self.rng, S.pick_w(self.rng, S.CR_FAMS))


if __name__ == '__main__':
    rtl, nb, k = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    seeds = [int(s) for s in sys.argv[4:]]
    outdir = os.path.join(V.ROOT, 'verification', 'runs', 'ablation')
    os.makedirs(outdir, exist_ok=True)
    vvp = os.path.join(outdir, 'tb.vvp')
    ok, errs = V.compile_tb(os.path.abspath(rtl), vvp); assert ok, errs
    ex, why = C.exclusions()
    res = dict(exclusions=ex, runs=[])
    rp = os.path.join(outdir, 'ablation_results.json')
    for seed in seeds:
        for name, G in (('CRS', CRSGen(seed)), ('CDN', CDNGen(seed, ex))):
            t0 = time.time()
            r = C.closure(G, vvp, name, seed, nb, k, ex, outdir)
            r['wall_s'] = round(time.time() - t0, 1)
            res['runs'].append(r)
            h = r['hist'][-1]
            print(name, seed, 'frames', h['frames'], 'cycles', h['cycles'], 'cov', h['hit'], '/', h['total'],
                  'B', h['hit_B'], 'E', h['hit_E'], 'fails', len(r['fails']), flush=True)
            json.dump(res, open(rp, 'w'))
