"""
jpegref.py - Revision-stage bit-accurate reference model of the DUT's intended
behaviour, written independently of the RTL source text.

Independence measures (see manuscript Section V-C):
  * 1-D DCT constants are *computed* as round(128*C(k)*cos((2n+1)k*pi/16)),
    not copied from the RTL ROM.
  * The zig-zag order is *generated* by walking the anti-diagonals, not copied
    from the RTL look-up table.
  * Huffman codes are *derived* from the ISO/IEC 10918-1 Annex K BITS/HUFFVAL
    lists (Tables K.3 and K.5) with the Annex C code-generation procedure, not
    copied from jpeg_huffman_pkg.sv.
Common-mode assumptions that are shared *by design* with the RTL (because the
model must be bit-accurate to the intended fixed-point specification):
  * 8 fractional bits in the 1-D DCT, rounding by +128 then arithmetic >>8,
    16-bit two's-complement wrap of each 1-D output;
  * reciprocal quantisation R = floor(65536/Q), (v*R + 32768) >> 16
    (i.e. round-half-up = floor(x+0.5)), 12-bit wrap;
  * replicate-last-pixel padding of a short final block;
  * DC predictor reset only by rst_n (not by frame TLAST).
Third, *non* bit-accurate cross-checks (float DCT + standard JPEG rounding,
libjpeg decoding via Pillow) are provided in evaluate_images.py.
"""
import math, os
DC_FRAME_RESET = os.environ.get('DC_FRAME_RESET','1') == '1'   # REV2: predictor restarts at every frame (L3 fix)

# ---------------------------------------------------------------- constants
C = [1 / math.sqrt(2)] + [1.0] * 7
DCT_ROM = [[int(round(128 * C[k] * math.cos((2 * n + 1) * k * math.pi / 16))) for n in range(8)] for k in range(8)]

QTAB = [16, 11, 10, 16, 24, 40, 51, 61,
        12, 12, 14, 19, 26, 58, 60, 55,
        14, 13, 16, 24, 40, 57, 69, 56,
        14, 17, 22, 29, 51, 87, 80, 62,
        18, 22, 37, 56, 68, 109, 103, 77,
        24, 35, 55, 64, 81, 104, 113, 92,
        49, 64, 78, 87, 103, 121, 120, 101,
        72, 92, 95, 98, 112, 100, 103, 99]   # ISO/IEC 10918-1 Table K.1


def gen_zigzag():
    order = []
    for s in range(15):
        rng = range(s + 1) if s < 8 else range(s - 7, 8)
        cells = [(i, s - i) for i in rng]          # (row, col)
        if s % 2 == 0:
            cells = [(r, c) for (c, r) in cells]   # even diagonals run bottom-left -> top-right
        for (r, c) in cells:
            order.append(r * 8 + c)
    return order


ZIGZAG = gen_zigzag()

# Annex K Table K.3 (DC luminance) and K.5 (AC luminance)
DC_BITS = [0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0]
DC_VALS = list(range(12))
AC_BITS = [0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 0x7d]
AC_VALS = [
    0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07,
    0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xa1, 0x08, 0x23, 0x42, 0xb1, 0xc1, 0x15, 0x52, 0xd1, 0xf0,
    0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0a, 0x16, 0x17, 0x18, 0x19, 0x1a, 0x25, 0x26, 0x27, 0x28,
    0x29, 0x2a, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3a, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49,
    0x4a, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5a, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69,
    0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7a, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
    0x8a, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3, 0xa4, 0xa5, 0xa6, 0xa7,
    0xa8, 0xa9, 0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3, 0xc4, 0xc5,
    0xc6, 0xc7, 0xc8, 0xc9, 0xca, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda, 0xe1, 0xe2,
    0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea, 0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8,
    0xf9, 0xfa]


def annex_c_codes(bits, vals):
    """ISO/IEC 10918-1 Annex C.2: generate code lengths and codes."""
    sizes = []
    for l in range(16):
        sizes += [l + 1] * bits[l]
    codes, code, si, k = [], 0, sizes[0], 0
    while k < len(sizes):
        while k < len(sizes) and sizes[k] == si:
            codes.append(code); code += 1; k += 1
        code <<= 1; si += 1
    return {v: (c, s) for v, c, s in zip(vals, codes, sizes)}


DC_CODE = annex_c_codes(DC_BITS, DC_VALS)
AC_CODE = annex_c_codes(AC_BITS, AC_VALS)


def wrap(v, bits):
    m = 1 << bits
    v &= m - 1
    return v - m if v >= (m >> 1) else v


def category(v):
    a = abs(v)
    c = 0
    while a:
        a >>= 1; c += 1
    return c


# ---------------------------------------------------------------- datapath
def dct1d(x):
    out = []
    for k in range(8):
        acc = sum(x[n] * DCT_ROM[k][n] for n in range(8))
        out.append(wrap((acc + 128) >> 8, 16))
    return out


def dct2d(block64):
    """block64: 64 pixels in the order they are accepted (row-major 8x8)."""
    xs = [p - 128 for p in block64]
    rows = [dct1d(xs[r * 8:(r + 1) * 8]) for r in range(8)]            # rows[y][u]
    cols = [dct1d([rows[y][u] for y in range(8)]) for u in range(8)]   # cols[u][v]
    return [cols[u][v] for v in range(8) for u in range(8)]             # row-major F[v][u]


def quantize(F):
    return [wrap((F[i] * (65536 // QTAB[i]) + 32768) >> 16, 12) for i in range(64)]


def block_coeffs(block64):
    q = quantize(dct2d(block64))
    return [q[ZIGZAG[i]] for i in range(64)]


def pad_frame(pixels):
    n = len(pixels)
    nb = (n + 63) // 64
    return list(pixels) + [pixels[-1]] * (nb * 64 - n)


# ---------------------------------------------------------------- entropy coding
def encode_block_symbols(zz, prev_dc):
    """Returns list of (kind, symbol, code, length, amp, amplen)."""
    syms = []
    diff = zz[0] - prev_dc
    cat = category(diff)
    c, l = DC_CODE[cat]
    amp = diff if diff >= 0 else diff - 1
    syms.append(('DC', cat, c, l, amp & ((1 << cat) - 1), cat))
    run = 0
    for i in range(1, 64):
        v = zz[i]
        if v == 0:
            run += 1
            continue
        while run >= 16:
            c, l = AC_CODE[0xF0]
            syms.append(('ZRL', 0xF0, c, l, 0, 0)); run -= 16
        cat = category(v)
        sym = (run << 4) | cat
        c, l = AC_CODE[sym]
        amp = v if v >= 0 else v - 1
        syms.append(('AC', sym, c, l, amp & ((1 << cat) - 1), cat))
        run = 0
    if run > 0:
        c, l = AC_CODE[0x00]
        syms.append(('EOB', 0x00, c, l, 0, 0))
    return syms


class BitPacker:
    def __init__(self):
        self.acc = 0; self.n = 0; self.out = []; self.stuffed = 0

    def put(self, code, length):
        if length == 0:
            return
        self.acc = (self.acc << length) | (code & ((1 << length) - 1))
        self.n += length
        while self.n >= 8:
            self.n -= 8
            b = (self.acc >> self.n) & 0xFF
            self.acc &= (1 << self.n) - 1
            self.out.append(b)
            if b == 0xFF:
                self.out.append(0x00); self.stuffed += 1

    def flush(self):
        pad = 0
        if self.n > 0:
            pad = 8 - self.n
            self.put((1 << pad) - 1, pad)
        return pad


def encode_frame(pixels, prev_dc=0):
    """Encode one TLAST-delimited frame. Returns dict with bytes, coeffs, symbols, prev_dc."""
    p = pad_frame(pixels)
    bp = BitPacker()
    blocks, symbols = [], []
    for b in range(len(p) // 64):
        zz = block_coeffs(p[b * 64:(b + 1) * 64])
        s = encode_block_symbols(zz, prev_dc)
        prev_dc = zz[0]
        for (_, _, c, l, a, al) in s:
            bp.put(c, l); bp.put(a, al)
        blocks.append(zz); symbols.append(s)
    pad = bp.flush()
    return dict(bytes=bp.out, coeffs=blocks, symbols=symbols, prev_dc=(0 if DC_FRAME_RESET else prev_dc), pad=pad, stuffed=bp.stuffed)


# ---------------------------------------------------------------- JPEG container (software wrapper)
def jfif_wrap(payload, width, height, ncomp=1, scans=None):
    """Minimal baseline container: SOI, DQT, SOF0, DHT(DC,AC), SOS ..., EOI.
    The DUT produces only the entropy-coded segment; these markers are added in software."""
    import struct
    d = b'\xFF\xD8'
    d += b'\xFF\xDB\x00\x43\x00' + bytes(QTAB[ZIGZAG[i]] for i in range(64))
    d += b'\xFF\xC0' + struct.pack('>HBHHB', 8 + 3 * ncomp, 8, height, width, ncomp)
    for c in range(ncomp):
        d += bytes([c + 1, 0x11, 0])
    d += b'\xFF\xC4' + struct.pack('>H', 3 + 16 + len(DC_VALS)) + b'\x00' + bytes(DC_BITS) + bytes(DC_VALS)
    d += b'\xFF\xC4' + struct.pack('>H', 3 + 16 + len(AC_VALS)) + b'\x10' + bytes(AC_BITS) + bytes(AC_VALS)
    if scans is None:
        scans = [(1, payload)]
    for (cid, data) in scans:
        d += b'\xFF\xDA\x00\x08\x01' + bytes([cid, 0x00]) + b'\x00\x3F\x00' + bytes(data)
    d += b'\xFF\xD9'
    return d


def to_block_order(img2d):
    """Raster image (list of rows, dims multiple of 8) -> 8x8 block-tiled stream
    (the pre-tiling performed upstream of the DUT, cf. scripts/image_to_hex.py)."""
    H, W = len(img2d), len(img2d[0])
    out = []
    for by in range(0, H, 8):
        for bx in range(0, W, 8):
            for y in range(8):
                out.extend(int(v) for v in img2d[by + y][bx:bx + 8])
    return out


if __name__ == '__main__':
    # self-checks against the RTL constants (documented, not used by the model)
    rtl_rom = [91] * 8 + [126, 106, 71, 25, -25, -71, -106, -126]
    assert DCT_ROM[0] == rtl_rom[:8] and DCT_ROM[1] == rtl_rom[8:16]
    assert ZIGZAG[:10] == [0, 1, 8, 16, 9, 2, 3, 10, 17, 24], ZIGZAG[:10]
    assert AC_CODE[0x00] == (0b1010, 4) and AC_CODE[0xF0] == (0x7F9, 11) and DC_CODE[11] == (0x1FE, 9)
    print('jpegref self-check OK')
