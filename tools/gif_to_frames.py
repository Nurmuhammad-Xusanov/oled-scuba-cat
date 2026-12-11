#!/usr/bin/env python3
"""
GIF -> 52x52 1-bit OLED frames (PROGMEM header for the SSD1306 sketch).

Pipeline (sharp path)
  1. Read every frame + its duration from the GIF.
  2. Cut the background out at FULL resolution:
       - "rembg" : AI matte (u2net), binary threshold, optional temporal smoothing
       - "line"  : luminance threshold inside a rounded crop (no extra deps)
  3. Square-crop around the union of the foreground masks.
  4. Threshold / detail-cut on the FULL-res image, then downscale the binary
     frame with an area average (BOX) and take a majority vote.  Deciding at
     full resolution is what keeps 1-bit edges crisp — thresholding after the
     downscale is what made the old output look blurry.
  5. Sample the timeline at ~20 FPS (frame hold by default, optional blend).
  6. Emit include/cat_frames.h with PROGMEM bitmaps + cat_frames[].

Usage
  .venv/bin/python tools/gif_to_frames.py \
      --gif ~/Downloads/scuba-scuba-cat.gif \
      --out include/cat_frames.h --fps 20 --size 52
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageSequence
from scipy import ndimage as ndi

try:
    from rembg import remove, new_session
    HAVE_REMBG = True
except Exception:
    HAVE_REMBG = False


# ─────────────────────────────────────────────────────────────────────────────
#  GIF load
# ─────────────────────────────────────────────────────────────────────────────

def load_gif(path):
    im = Image.open(path)
    frames, durations = [], []
    for fr in ImageSequence.Iterator(im):
        frames.append(fr.convert("RGB").copy())
        d = fr.info.get("duration", 0)
        durations.append(d if d and d > 10 else 100)
    return frames, durations


def luminance(rgb):
    a = np.asarray(rgb, dtype=np.float32)
    return 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]


# ─────────────────────────────────────────────────────────────────────────────
#  Foreground masks (FULL resolution — never scale before thresholding)
# ─────────────────────────────────────────────────────────────────────────────

def rembg_alphas(frames, session):
    """Return list of uint8 alpha masks at the source resolution."""
    out = []
    for i, fr in enumerate(frames):
        rgba = np.asarray(remove(fr, session=session, only_mask=True), dtype=np.uint8)
        out.append(rgba)
        print(f"  rembg frame {i + 1}/{len(frames)}", end="\r", flush=True)
    print()
    return out


def smooth_alphas(alphas, radius=1):
    """Temporal moving average to tame AI-frame flicker (0 = off)."""
    if radius <= 0:
        return alphas
    n = len(alphas)
    out = []
    for i in range(n):
        acc = np.zeros(alphas[i].shape, dtype=np.float32)
        for k in range(-radius, radius + 1):
            acc += alphas[(i + k) % n].astype(np.float32)
        out.append((acc / (2 * radius + 1)).astype(np.uint8))
    return out


def line_alphas(lums):
    """Fallback matte: dark pixels inside a rounded crop."""
    h, w = lums[0].shape
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = w / 2, h / 2
    r = min(h, w) * 0.47
    out = []
    for L in lums:
        a = np.where(L < 175, 255, 0).astype(np.uint8)
        a[np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) > r] = 0
        out.append(a)
    return out


# ─────────────────────────────────────────────────────────────────────────────
#  Crop
# ─────────────────────────────────────────────────────────────────────────────

def union_bbox(masks, thr=127):
    ys, xs = [], []
    for m in masks:
        yy, xx = np.where(m > thr)
        if len(xx):
            ys += [yy.min(), yy.max()]
            xs += [xx.min(), xx.max()]
    if not xs:
        return (0, 0, masks[0].shape[1], masks[0].shape[0])
    return (min(xs), min(ys), max(xs), max(ys))


def square_crop(box, img_w, img_h, pad_frac=0.06, zoom=1.0):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    side = max(x1 - x0, y1 - y0) * (1 + pad_frac) / max(zoom, 0.1)
    side = min(side, min(img_w, img_h))
    half = side / 2
    left = max(0, min(img_w - side, cx - half))
    top = max(0, min(img_h - side, cy - half))
    return (int(round(left)), int(round(top)),
            int(round(left + side)), int(round(top + side)))


# ─────────────────────────────────────────────────────────────────────────────
#  Full-res binary decision -> majority-vote downscale
# ─────────────────────────────────────────────────────────────────────────────

def render_mask(alpha, lum, detail_thr=130, rim=2, close_iter=1, fill=True):
    """
    FULL-res white-pixel decision (True = white on the OLED).

    The silhouette and the dark inner details are decided before any scaling;
    only the finished binary frame gets area-averaged down, so edges stay hard.
    """
    m = alpha > 127
    if close_iter:
        m = ndi.binary_closing(m, iterations=close_iter)
    if fill:
        m = ndi.binary_fill_holes(m)

    inner = m.copy()
    for _ in range(rim):
        inner = ndi.binary_erosion(inner)

    detail = (lum < detail_thr) & inner
    return m & ~detail


def mask_to_bits(mask, size, coverage=0.45):
    """Area downscale of a full-res binary map + majority vote."""
    cov = np.asarray(
        Image.fromarray((mask * 255).astype(np.uint8), mode="L")
        .resize((size, size), Image.BOX),
        dtype=np.float32,
    ) / 255.0
    bits = cov >= coverage
    if bits.sum() < 12:          # never ship an empty frame
        bits = cov >= 0.20
    return bits


def render_bits(alpha, lum, size, detail_thr=130, rim=2, coverage=0.45,
                close_iter=1, fill=True):
    """Single-frame convenience wrapper: matte + luminance -> OLED bits."""
    mask = render_mask(alpha, lum, detail_thr, rim, close_iter, fill)
    return mask_to_bits(mask, size, coverage)


def pack_bits(bits, size):
    """Row-major, MSB-first, stride = ceil(size/8)."""
    stride = (size + 7) // 8
    data = bytearray()
    for y in range(size):
        for bx in range(stride):
            byte = 0
            for b in range(8):
                x = bx * 8 + b
                if x < size and bits[y, x]:
                    byte |= 0x80 >> b
            data.append(byte)
    return bytes(data)


# ─────────────────────────────────────────────────────────────────────────────
#  Loop detection (find the cleanest cycle in the source)
# ─────────────────────────────────────────────────────────────────────────────

def find_loop(lums, min_len=8, max_len=14):
    """
    Pick the frame window whose last frame is (nearly) identical to its first,
    i.e. a natural cycle.  Returns (start, length, seam, typical_step).

    length is the number of distinct frames; the wrap transition is
    (start+length-1) -> start and should look like a normal motion step.
    """
    n = len(lums)
    small = [L[::4, ::4].astype(np.float32) for L in lums]

    def dist(i, j):
        return float(np.abs(small[i] - small[j]).mean())

    best = None
    for start in range(n):
        for period in range(min_len + 1, max_len + 2):   # closure at start+period-1
            end = start + period - 1
            if end >= n:
                continue
            seam = dist(end, start)
            if best is None or seam < best[2]:
                best = (start, period - 1, seam)

    start, length, seam = best
    steps = [dist(i, i + 1) for i in range(start, start + length - 1)]
    steps.append(dist(start + length - 1, start))
    typical = float(np.mean(steps[:-1])) if len(steps) > 1 else 0.0
    return start, length, seam, typical


# ─────────────────────────────────────────────────────────────────────────────
#  Motion interpolation (signed-distance morph, decided at full resolution)
# ─────────────────────────────────────────────────────────────────────────────

def signed_distance(mask):
    """Signed distance field: >0 inside the white region, <0 outside."""
    inside = ndi.distance_transform_edt(mask)
    outside = ndi.distance_transform_edt(~mask)
    return (inside - outside).astype(np.float32)


class Synth:
    """
    Frame interpolation on the FULL-res binary decision via signed distance.

    Blending luminance/alpha and thresholding afterwards fuses two edges into a
    ghost band.  Interpolating the signed distance field instead moves the one
    zero level-set, so every in-between frame keeps a single hard boundary.
    """

    def __init__(self, masks, smooth):
        self.masks = masks          # bool, full-res white-pixel decision
        self.smooth = smooth
        self.sdfs = {}

    def _sdf(self, i):
        if i not in self.sdfs:
            self.sdfs[i] = signed_distance(self.masks[i])
        return self.sdfs[i]

    def frame(self, a, b, frac):
        """Interpolated 0..1 ink map `frac` of the way from a to b."""
        ma = self.masks[a]
        if frac <= 0.0 or a == b or self.smooth == "off":
            return ma.astype(np.float32)
        mb = self.masks[b]
        if self.smooth == "blend":
            return (1 - frac) * ma.astype(np.float32) + frac * mb.astype(np.float32)
        d = (1 - frac) * self._sdf(a) + frac * self._sdf(b)
        return (d >= 0).astype(np.float32)


# ─────────────────────────────────────────────────────────────────────────────
#  Timeline (loop window -> fixed FPS)
# ─────────────────────────────────────────────────────────────────────────────

def build_timeline(durations, start, length, fps, wrap=True):
    """
    Returns [(src_a, src_b, frac)] for every output frame of the loop.
    Time is measured through the source durations, so 20 FPS output plays the
    loop at its original speed while flow interpolation fills the gaps.
    """
    idx = [start + i for i in range(length)]
    pairs = []          # (a, b, duration_s)
    for i in range(length):
        if i < length - 1:
            pairs.append((idx[i], idx[i + 1], durations[idx[i]] / 1000.0))
        elif wrap:
            pairs.append((idx[i], idx[0], durations[idx[i]] / 1000.0))
    total = sum(p[2] for p in pairs)
    count = max(2, int(round(total * fps)))

    starts = np.cumsum([0.0] + [p[2] for p in pairs])
    out = []
    for k in range(count):
        t = k * (total / count)
        p = int(np.searchsorted(starts, t, side="right")) - 1
        p = min(max(p, 0), len(pairs) - 1)
        a, b, d = pairs[p]
        frac = (t - starts[p]) / d if d > 0 else 0.0
        out.append((a, b, float(min(max(frac, 0.0), 1.0))))
    return out, total


# ─────────────────────────────────────────────────────────────────────────────
#  Header writer
# ─────────────────────────────────────────────────────────────────────────────

def write_header(path, frames, size, fps, duration_s):
    stride = (size + 7) // 8
    n = len(frames)
    total = sum(len(f) for f in frames)
    with open(path, "w") as f:
        f.write("// Auto-generated by tools/gif_to_frames.py — do not edit by hand.\n")
        f.write(f"// source: scuba cat GIF | {size}x{size} | {fps} FPS | {n} frames | "
                f"{duration_s:.2f}s | {total} bytes\n\n")
        f.write("#pragma once\n#include <Arduino.h>\n\n")
        f.write(f"#define CAT_FRAME_W {size}\n")
        f.write(f"#define CAT_FRAME_H {size}\n")
        f.write(f"#define CAT_FRAME_STRIDE {stride}\n")
        f.write(f"#define CAT_FRAME_BYTES {stride * size}\n")
        f.write(f"#define TOTAL_FRAMES {n}\n\n")
        f.write("// 1-bit, row-major, MSB-first, PROGMEM.\n")
        for i, fr in enumerate(frames):
            f.write(f"static const unsigned char cat_frame_{i:03d}[] PROGMEM = {{\n")
            for j in range(0, len(fr), 16):
                chunk = fr[j:j + 16]
                f.write("  " + ", ".join(f"0x{b:02X}" for b in chunk) + ",\n")
            f.write("};\n\n")
        f.write("// Frame pointer table (matches the requested API).\n")
        f.write("const unsigned char* const cat_frames[] PROGMEM = {\n")
        for i in range(n):
            f.write(f"  cat_frame_{i:03d},\n")
        f.write("};\n\n")
        f.write(f"// Flash cost: {total} bytes of frame data "
                f"({n} x {stride * size} bytes).\n")


# ─────────────────────────────────────────────────────────────────────────────
#  ASCII preview
# ─────────────────────────────────────────────────────────────────────────────

def ascii_preview(bits):
    return "\n".join("".join("#" if v else "." for v in row) for row in bits)


# ─────────────────────────────────────────────────────────────────────────────
#  Matte cache (full-resolution, so threshold tuning stays cheap)
# ─────────────────────────────────────────────────────────────────────────────

def load_matte(args, frames):
    cache = Path(args.cache)
    if cache.exists() and not args.force:
        try:
            z = np.load(cache)
            if (int(z["nframes"]) == len(frames)
                    and str(z["method"]) == args.method
                    and int(z["smooth"]) == args.mask_smooth
                    and tuple(z["shape"]) == lums_shape(frames)):
                alphas = z["alphas"]
                print(f"matte    : cache hit ({cache})")
                return [alphas[i] for i in range(len(frames))]
        except Exception as e:
            print(f"matte    : cache miss ({e})")
    return None


def lums_shape(frames):
    return (frames[0].height, frames[0].width)


def save_matte(args, alphas, frames, durations):
    cache = Path(args.cache)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache,
                        alphas=np.stack(alphas).astype(np.uint8),
                        durations=np.array(durations),
                        nframes=len(frames),
                        shape=np.array(lums_shape(frames)),
                        method=args.method,
                        smooth=args.mask_smooth)
    print(f"matte    : cached -> {cache}")


# ─────────────────────────────────────────────────────────────────────────────
#  main
# ─────────────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gif", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--fps", type=int, default=20)
    ap.add_argument("--size", type=int, default=52)
    ap.add_argument("--method", choices=["auto", "rembg", "line"], default="auto")
    ap.add_argument("--detail-thr", type=int, default=130,
                    help="luminance below this inside the silhouette becomes black detail")
    ap.add_argument("--coverage", type=float, default=0.45,
                    help="majority-vote threshold after the area downscale "
                         "(higher = thinner, lower = fatter)")
    ap.add_argument("--rim", type=int, default=2,
                    help="pixels of silhouette kept around black detail cutouts")
    ap.add_argument("--mask-smooth", type=int, default=0,
                    help="temporal matte smoothing radius (0 = off)")
    ap.add_argument("--smooth", choices=["sdf", "blend", "off"], default="sdf",
                    help="between-frame interpolation: sdf (morphs one crisp "
                         "boundary), blend (ghosty), off (frame hold)")
    ap.add_argument("--loop", default="auto",
                    help="'auto' finds the cleanest cycle, 'S:L' picks frames "
                         "S .. S+L-1, 'off' plays the whole GIF once")
    ap.add_argument("--zoom", type=float, default=1.0,
                    help="tighten the crop around the cat by this factor")
    ap.add_argument("--cache", default="debug/matte_full.npz",
                    help="cache of the (slow) full-res matte pass")
    ap.add_argument("--force", action="store_true", help="ignore the matte cache")
    ap.add_argument("--preview", type=int, default=3, help="number of ASCII frames to print")
    args = ap.parse_args()

    print(f"GIF      : {args.gif}")
    frames, durations = load_gif(args.gif)
    print(f"frames   : {len(frames)}  total {sum(durations) / 1000:.2f}s")

    method = args.method
    if method == "auto":
        method = "rembg" if HAVE_REMBG else "line"
    args.method = method

    lums = [luminance(f) for f in frames]

    alphas = load_matte(args, frames)
    if alphas is None:
        if method == "rembg":
            print("matte    : rembg u2net full-res (first run downloads ~176 MB)")
            session = new_session("u2net")
            alphas = rembg_alphas(frames, session)
            if args.mask_smooth > 0:
                alphas = smooth_alphas(alphas, args.mask_smooth)
                print(f"matte    : temporal smoothing r={args.mask_smooth}")
        else:
            print("matte    : luminance-line fallback")
            alphas = line_alphas(lums)
        save_matte(args, alphas, frames, durations)

    box = union_bbox(alphas)
    crop = square_crop(box, frames[0].width, frames[0].height,
                       pad_frac=0.06, zoom=args.zoom)
    print(f"crop     : {crop}  zoom={args.zoom}  coverage={args.coverage}")

    # ── loop window ──────────────────────────────────────────────────────────
    n = len(frames)
    if args.loop == "off":
        start, length, wrap = 0, n, False
        print(f"loop     : off (full clip, {length} frames)")
    elif args.loop == "auto":
        start, length, seam, typical = find_loop(lums)
        wrap = True
        print(f"loop     : auto -> frames {start}..{start + length - 1} "
              f"({length} frames, {sum(durations[start:start + length]) / 1000:.2f}s)")
        print(f"           closure error {seam:.2f} (typical step {typical:.2f})")
        if typical > 0 and seam > 0.5 * typical:
            print("           warning: weak cycle — check the seam or pick S:L manually")
    else:
        s, l = args.loop.split(":", 1)
        start, length, wrap = int(s), int(l), True
        if start < 0 or length < 2 or start + length > n:
            raise SystemExit(f"--loop {args.loop} out of range (0..{n})")
        print(f"loop     : manual frames {start}..{start + length - 1} ({length} frames)")

    timeline, loop_s = build_timeline(durations, start, length, args.fps, wrap=wrap)
    print(f"timeline : {len(timeline)} frames @ {args.fps} FPS "
          f"smooth={args.smooth} loop={loop_s:.2f}s")

    x0, y0, x1, y1 = crop
    used = sorted({i for a, b, _ in timeline for i in (a, b)})
    cropped_a = {i: alphas[i][y0:y1, x0:x1].astype(np.float32) for i in used}
    cropped_l = {i: lums[i][y0:y1, x0:x1] for i in used}
    masks = {i: render_mask(cropped_a[i], cropped_l[i],
                            args.detail_thr, args.rim)
             for i in used}
    synth = Synth(masks, args.smooth)

    size = args.size
    packed, previews = [], []
    preview_at = {0, len(timeline) // 3, 2 * len(timeline) // 3}
    for k, (a_i, b_i, frac) in enumerate(timeline):
        ink = synth.frame(a_i, b_i, frac)
        bits = mask_to_bits(ink >= 0.5, size, args.coverage)
        packed.append(pack_bits(bits, size))
        if k in preview_at and len(previews) < args.preview:
            previews.append((k, bits))

    for k, bits in previews:
        print(f"\n--- preview #{k} ---")
        print(ascii_preview(bits))

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    write_header(args.out, packed, size, args.fps, loop_s)
    total = sum(len(f) for f in packed)
    print(f"\nwrote    : {args.out}")
    print(f"frames   : {len(packed)} x {len(packed[0])} bytes = {total} bytes")


if __name__ == "__main__":
    sys.exit(main())
