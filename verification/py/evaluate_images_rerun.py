"""evaluate_images_rerun.py - identical to evaluate_images.py; additionally keeps logs, RTL payloads and the .jpg files."""
"""
evaluate_images.py - multi-image compression evaluation of the RTL.
For each image the RTL (work/sim_rtl_fix; entropy-coded output is byte-identical
to the original RTL, only TLAST timing differs) is simulated, its output is
compared with the reference model, wrapped in a minimal baseline JPEG container
by software (SOI/DQT/SOF0/DHT/SOS/EOI) and decoded with Pillow (libjpeg).
Definitions:
  PSNR  = 10 log10(255^2 / MSE), MSE over all W x H pixels (8-bit luminance)
  SSIM  = skimage.metrics.structural_similarity(data_range=255), default 7x7 window
  CR_payload = (W*H bytes of 8-bit raw luminance) / (RTL entropy-coded bytes, incl. stuffing)
  CR_file    = (W*H) / (bytes of the complete .jpg incl. software headers)
  bpp        = 8 * payload bytes / (W*H)
  nonzero    = number of non-zero quantised coefficients per 8x8 block (with and without DC)
References for comparison (software only, not RTL):
  float_ref  = exact float DCT + round-half-away-from-zero quantisation (ISO/IEC 10918-1 style)
  libjpeg_q50= Pillow JPEG encoder, quality=50 (same Annex K tables at scale 100 %), 4:4:4 / grayscale
Colour case: Y, Cb, Cr planes (JFIF BT.601, 4:4:4, no subsampling) are each passed through the
luminance-only DUT as separate frames (reset between planes) and combined into one 3-component
baseline file with three non-interleaved scans; luminance tables are used for all components.
"""
import os, sys, io, json, math
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np
from PIL import Image
import jpegref as J, vlib as V

OUT = os.path.join(V.ROOT, 'verification', 'runs', 'images_rerun')   # final audit: RTL payloads and logs kept
RTL = os.path.join(V.ROOT, 'work', 'sim_rtl_fix')


def load_images():
    import warnings; warnings.filterwarnings('ignore')
    import skimage.data as d
    rgb = {'astronaut': d.astronaut(), 'coffee': d.coffee(), 'chelsea': d.chelsea()}
    gray = {'camera': d.camera(), 'moon': d.moon(), 'coins': d.coins(), 'text': d.text(), 'page': d.page(), 'clock': d.clock(),
            'brick': d.brick(), 'grass': d.grass(), 'gravel': d.gravel()}
    for k, v in rgb.items():
        gray[k + '_Y'] = np.array(Image.fromarray(v).convert('L'))
    gray['RVCE_original'] = np.array(Image.open(os.path.join(V.ROOT, 'work', 'proj', 'data', 'RVCE.png')).convert('L'))
    out = {}
    for k, v in gray.items():
        H, W = (v.shape[0] // 8) * 8, (v.shape[1] // 8) * 8
        out[k] = v[:H, :W].astype(np.uint8)
    return out, rgb


def rtl_encode(name, plane):
    os.makedirs(OUT, exist_ok=True)
    vvp = os.path.join(OUT, f'tb_{os.getpid()}.vvp')
    if not os.path.exists(vvp):
        ok, e = V.compile_tb(RTL, vvp); assert ok, e
    px = J.to_block_order(plane.tolist())
    fr = [dict(pix=px, gaps=[0] * len(px))]
    st, lg = os.path.join(OUT, f'{name}.stim'), os.path.join(OUT, f'{name}.log')
    V.write_stim(fr, st); V.run_sim(vvp, st, lg, maxcyc=12000000, timeout=5000)
    L = V.parse_log(lg)
    sb = V.scoreboard(fr, L); ck = V.checker_violations(L)
    data = [b for b, tl, c in L['out']]
    ref = J.encode_frame(px)
    open(os.path.join(OUT, f'{name}_rtl_payload.bin'), 'wb').write(bytes(data))
    os.remove(st)
    return dict(data=data, model_match=(data == ref['bytes']), sb=sb, ck={k: len(v) for k, v in ck.items()},
                coeffs=ref['coeffs'], cycles=int(L['end'][0]), tlast=sum(1 for b, tl, c in L['out'] if tl))


def psnr(a, b):
    mse = np.mean((a.astype(float) - b.astype(float)) ** 2)
    return 99.0 if mse == 0 else 10 * math.log10(255 ** 2 / mse)


def float_ref_quant(plane):
    """Exact JPEG-style quantised coefficients (float DCT, round half away from zero)."""
    H, W = plane.shape
    C = np.array([[(math.sqrt(1 / 8) if k == 0 else math.sqrt(2 / 8)) * math.cos((2 * n + 1) * k * math.pi / 16) for n in range(8)] for k in range(8)])
    Q = np.array(J.QTAB).reshape(8, 8)
    out = []
    for by in range(0, H, 8):
        for bx in range(0, W, 8):
            f = plane[by:by + 8, bx:bx + 8].astype(float) - 128
            F = C @ f @ C.T
            q = np.sign(F / Q) * np.floor(np.abs(F / Q) + 0.5)
            out.append(q.astype(int).flatten())
    return out


def eval_gray(args):
    from skimage.metrics import structural_similarity as ssim
    name, plane = args
    H, W = plane.shape
    r = rtl_encode(name, plane)
    jpg = J.jfif_wrap(r['data'], W, H)
    open(os.path.join(OUT, f'{name}_rtl.jpg'), 'wb').write(jpg)
    dec = np.array(Image.open(io.BytesIO(jpg)).convert('L'))
    nzs = [sum(1 for v in zz if v) for zz in r['coeffs']]
    nzac = [sum(1 for v in zz[1:] if v) for zz in r['coeffs']]
    # RTL-vs-float-reference coefficient deviation
    fq = float_ref_quant(plane)
    rq = [[0] * 64 for _ in r['coeffs']]
    for i, zz in enumerate(r['coeffs']):
        for k in range(64): rq[i][J.ZIGZAG[k]] = zz[k]
    diff = np.array([np.array(a) - b for a, b in zip(rq, fq)])
    # libjpeg baseline
    buf = io.BytesIO(); Image.fromarray(plane).save(buf, 'JPEG', quality=50, subsampling=0, optimize=False)
    lj = np.array(Image.open(io.BytesIO(buf.getvalue())).convert('L'))
    return dict(image=name, W=W, H=H, blocks=len(r['coeffs']), rtl_cycles=r['cycles'], rtl_tlast_count=r['tlast'],
                rtl_equals_model=r['model_match'], scoreboard_errors=len(r['sb']), checker_violations=r['ck'],
                payload_bytes=len(r['data']), jpeg_file_bytes=len(jpg),
                CR_payload=round(W * H / len(r['data']), 3), CR_file=round(W * H / len(jpg), 3),
                bpp=round(8 * len(r['data']) / (W * H), 4), psnr_db=round(psnr(plane, dec), 2),
                ssim=round(float(ssim(plane, dec, data_range=255)), 4),
                nonzero_incl_dc_mean=round(float(np.mean(nzs)), 2), nonzero_incl_dc_median=float(np.median(nzs)),
                nonzero_ac_mean=round(float(np.mean(nzac)), 2), nonzero_max=int(max(nzs)), blocks_all_ac_zero=int(sum(1 for v in nzac if v == 0)),
                coeff_diff_vs_float_ref_frac=round(float(np.mean(diff != 0)), 5), coeff_diff_vs_float_ref_maxabs=int(np.max(np.abs(diff))),
                libjpeg_q50_bytes=len(buf.getvalue()), libjpeg_q50_psnr_db=round(psnr(plane, lj), 2),
                libjpeg_q50_ssim=round(float(ssim(plane, lj, data_range=255)), 4))


def eval_color(name, rgb):
    from skimage.metrics import structural_similarity as ssim
    H, W = (rgb.shape[0] // 8) * 8, (rgb.shape[1] // 8) * 8
    rgb = rgb[:H, :W]
    ycc = np.array(Image.fromarray(rgb).convert('YCbCr'))
    scans, total = [], 0
    with ProcessPoolExecutor(3) as ex:
        res = list(ex.map(rtl_encode, [f'{name}_{c}' for c in 'YCbCr'[:1] + 'B' + 'R'], [ycc[:, :, i] for i in range(3)]))
    for i, r in enumerate(res):
        scans.append((i + 1, r['data'])); total += len(r['data'])
    jpg = J.jfif_wrap(None, W, H, ncomp=3, scans=scans)
    open(os.path.join(OUT, f'{name}_YCbCr444_rtl.jpg'), 'wb').write(jpg)
    try:
        im = Image.open(io.BytesIO(jpg)); im.load()
        dec = np.array(im.convert('RGB'))
        ok = True
    except Exception as e:
        return dict(image=name + '_YCbCr444', decodes=False, error=str(e))
    buf = io.BytesIO(); Image.fromarray(rgb).save(buf, 'JPEG', quality=50, subsampling=0, optimize=False)
    lj = np.array(Image.open(io.BytesIO(buf.getvalue())).convert('RGB'))
    return dict(image=name + '_YCbCr444', W=W, H=H, decodes=ok, all_planes_equal_model=all(r['model_match'] for r in res),
                scoreboard_errors=sum(len(r['sb']) for r in res), payload_bytes=total, jpeg_file_bytes=len(jpg),
                CR_payload=round(3 * W * H / total, 3), CR_file=round(3 * W * H / len(jpg), 3), bpp=round(8 * total / (W * H), 4),
                psnr_rgb_db=round(psnr(rgb, dec), 2), psnr_Y_db=round(psnr(ycc[:, :, 0], np.array(Image.fromarray(dec).convert('YCbCr'))[:, :, 0]), 2),
                ssim_rgb=round(float(ssim(rgb, dec, data_range=255, channel_axis=2)), 4),
                libjpeg_q50_444_bytes=len(buf.getvalue()), libjpeg_q50_444_psnr_rgb_db=round(psnr(rgb, lj), 2))


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    gray, rgb = load_images()
    with ProcessPoolExecutor(10) as ex:
        rows = list(ex.map(eval_gray, list(gray.items())))
    for r in rows: print(json.dumps(r), flush=True)
    col = [eval_color('astronaut', rgb['astronaut'])]
    for r in col: print(json.dumps(r), flush=True)
    json.dump(dict(gray=rows, color=col), open(os.path.join(OUT, 'image_results.json'), 'w'), indent=1)
