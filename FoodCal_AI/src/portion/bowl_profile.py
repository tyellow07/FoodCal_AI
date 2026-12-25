"""Lightweight OpenCV profile & top-down silhouette helpers for 3-view volume estimation.

Pure CPU OpenCV/NumPy (no ML weights). Extracts general geometric cues when contrast is clear, returning None
gracefully so callers always fall back to bounding-box geometry without raising:

1. trace_top_fill(jpeg, food_box, plate_box=None):
   Actual foreground occupancy ratio inside a top-down food box relative to the plate surface color, replacing the
   fixed generic PLATE_FILL (0.60-0.85) prior when the dish contrasts cleanly against the plate.
2. trace_profile_vessel(jpeg, food_box, card_quad=None):
   In an eye-level horizontal profile photo of a plated dish, traces the exterior vessel silhouette sitting beneath
   the food box (plate outer rim width, curved bottom foot width, outer height box, and small camera elevation angle
   from the rim lip arc) to detect recessed deep plates vs flat plates.
3. trace_profile_mound_power(jpeg, food_box, y_base=None):
   Measures the 2D silhouette fill ratio f_2d = A_silhouette / (W * H) of a food mound above its visible base/rim
   using per-column background comparison and maps it to the exact power-law shape exponent p = f_2d / (1 - f_2d)
   for z(r) = h (1 - r^p) (cone p=1 -> f_2d=0.50; paraboloid p=2 -> f_2d=0.67; slab p>=4 -> f_2d>=0.80).
"""
from collections import OrderedDict
from hashlib import sha256
import math

import cv2
import numpy as np

WORK_MAX_SIDE = 1024  # downsample large photos for fast (<15 ms) and noise-robust silhouette extraction
_CACHE_MAX = 32       # keyed on (fn, sha256(jpeg), rounded coords): retains zero JPEG memory across reruns
_RESULT_CACHE = OrderedDict()


def _cache_key(fn_name, jpeg, *params):
    return (fn_name, sha256(jpeg).digest(), params) if isinstance(jpeg, (bytes, bytearray)) and jpeg else None


def _cache_get(key):
    if key is None or key not in _RESULT_CACHE:
        return False, None
    _RESULT_CACHE.move_to_end(key)
    val = _RESULT_CACHE[key]
    return True, ({k: (list(v) if isinstance(v, list) else v) for k, v in val.items()} if isinstance(val, dict) else val)


def _cache_put(key, val):
    if key is None:
        return val
    stored = {k: (list(v) if isinstance(v, list) else v) for k, v in val.items()} if isinstance(val, dict) else val
    _RESULT_CACHE[key] = stored
    _RESULT_CACHE.move_to_end(key)
    while len(_RESULT_CACHE) > _CACHE_MAX:
        _RESULT_CACHE.popitem(last=False)
    return val


def _rbox(box):
    return tuple(round(float(v), 1) for v in box) if box is not None else None


def _rquad(quad):
    if quad is None:
        return None
    if isinstance(quad[0], (list, tuple, np.ndarray)):
        return tuple((round(float(p[0]), 1), round(float(p[1]), 1)) for p in quad)
    return _rbox(quad)


def _decode_scaled(jpeg):
    """(BGR image, scale_from_orig_to_work) with long side <= WORK_MAX_SIDE, or (None, 1.0)."""
    if not jpeg:
        return None, 1.0
    data = np.frombuffer(jpeg, np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        return None, 1.0
    h, w = img.shape[:2]
    long_side = max(h, w)
    if long_side > WORK_MAX_SIDE:
        scale = WORK_MAX_SIDE / float(long_side)
        img = cv2.resize(img, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
        return img, scale
    return img, 1.0


def _clamp_box(box, w, h, scale=1.0):
    x0, y0, x1, y1 = (float(v) * scale for v in box)
    x0, x1 = sorted((max(0, int(round(x0))), min(w, int(round(x1)))))
    y0, y1 = sorted((max(0, int(round(y0))), min(h, int(round(y1)))))
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    return x0, y0, x1, y1


def _top_foreground_mask(jpeg, food_box, plate_box=None):
    """(fg_uint8_mask, (fx0, fy0, fx1, fy1), scale) inside `food_box`, or None if contrast is too low."""
    img, sc = _decode_scaled(jpeg)
    if img is None:
        return None
    h, w = img.shape[:2]
    fb = _clamp_box(food_box, w, h, sc)
    if fb is None:
        return None
    fx0, fy0, fx1, fy1 = fb
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)

    bg_pixels = None
    in_plate = None
    if plate_box is not None:
        pb = _clamp_box(plate_box, w, h, sc)
        if pb is not None:
            px0, py0, px1, py1 = pb
            cx, cy = (px0 + px1) / 2.0, (py0 + py1) / 2.0
            rx, ry = max(1.0, (px1 - px0) / 2.0), max(1.0, (py1 - py0) / 2.0)
            yy, xx = np.mgrid[py0:py1, px0:px1]
            rn = np.hypot((xx - cx) / rx, (yy - cy) / ry)
            outside_food = (xx < fx0) | (xx >= fx1) | (yy < fy0) | (yy >= fy1)
            ring_full = (rn > 0.85) & (rn < 0.96)
            ring_out = ring_full & outside_food
            # Keep outside_food rim samples only when they span >= 40% of the rim circumference; otherwise a
            # food box touching one edge biases bg_mad toward only the unshaded side.
            if ring_out.sum() >= max(60, int(0.40 * ring_full.sum())):
                bg_pixels = lab[py0:py1, px0:px1][ring_out]
            elif ring_full.sum() >= 60:
                all_ring = lab[py0:py1, px0:px1][ring_full]
                med0 = np.median(all_ring, axis=0)
                d0 = np.linalg.norm(all_ring - med0, axis=1)
                bg_pixels = all_ring[d0 <= np.percentile(d0, 75)]
            # Pixels outside the circular plate rim (table / background in box corners) cannot be food on the plate.
            fyy, fxx = np.mgrid[fy0:fy1, fx0:fx1]
            in_plate = np.hypot((fxx - cx) / rx, (fyy - cy) / ry) <= 0.95

    if bg_pixels is None:
        # Fallback: thin ring just outside food_box
        pad = max(6, int(round(0.06 * max(fx1 - fx0, fy1 - fy0))))
        ox0, oy0, ox1, oy1 = max(0, fx0 - pad), max(0, fy0 - pad), min(w, fx1 + pad), min(h, fy1 + pad)
        outer = np.ones((oy1 - oy0, ox1 - ox0), dtype=bool)
        outer[fy0 - oy0:fy1 - oy0, fx0 - ox0:fx1 - ox0] = False
        if outer.sum() < 40:
            return None
        bg_pixels = lab[oy0:oy1, ox0:ox1][outer]

    bg_med = np.median(bg_pixels, axis=0)
    bg_dists = np.linalg.norm(bg_pixels - bg_med, axis=1)
    bg_mad = float(np.median(bg_dists))
    if bg_mad > 28.0:  # cluttered / non-uniform plate background: do not trust simple color thresholding
        return None
    thr = max(18.0, min(35.0, bg_mad * 3.5 + 10.0))

    sub = lab[fy0:fy1, fx0:fx1]
    fg = (np.linalg.norm(sub - bg_med, axis=2) > thr).astype(np.uint8)
    if in_plate is not None:
        fg &= in_plate.astype(np.uint8)
    k = max(3, int(round(min(fx1 - fx0, fy1 - fy0) * 0.015)) | 1)
    kernel = np.ones((k, k), np.uint8)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, kernel)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, kernel)
    return fg, (fx0, fy0, fx1, fy1), sc


def trace_top_footprint(jpeg, food_box, plate_box=None):
    """Tight foreground box and occupancy {'fill': float, 'box': [x0, y0, x1, y1]} inside top-down `food_box`, or None.

    Eliminates box-slop bias when a detector draws a loose box spilling over empty plate rim or table corners:
    the returned tight box and its internal fill are invariant to loose box padding.
    """
    ck = _cache_key('top_footprint', jpeg, _rbox(food_box), _rbox(plate_box))
    hit, cached = _cache_get(ck)
    if hit:
        return cached
    res = _top_foreground_mask(jpeg, food_box, plate_box)
    if res is None:
        return _cache_put(ck, None)
    fg, (fx0, fy0, fx1, fy1), sc = res
    raw_fill = float(fg.mean())
    if not 0.25 <= raw_fill <= 0.96:
        return _cache_put(ck, None)
    ys, xs = np.nonzero(fg)
    if xs.size < 25:
        return _cache_put(ck, None)
    tx0, tx1 = int(xs.min()), int(xs.max()) + 1
    ty0, ty1 = int(ys.min()), int(ys.max()) + 1
    tight_area = float((tx1 - tx0) * (ty1 - ty0))
    tight_fill = float(fg[ty0:ty1, tx0:tx1].mean()) if tight_area > 0 else raw_fill
    if not 0.25 <= tight_fill <= 0.96:
        return _cache_put(ck, None)
    tight_box = [(fx0 + tx0) / sc, (fy0 + ty0) / sc, (fx0 + tx1) / sc, (fy0 + ty1) / sc]
    return _cache_put(ck, {'fill': max(0.35, min(0.92, tight_fill)), 'box': tight_box,
                           'raw_fill': max(0.35, min(0.92, raw_fill))})


def trace_top_fill(jpeg, food_box, plate_box=None):
    """Foreground occupancy ratio in [0.35, 0.92] inside top-down `food_box`, or None if contrast is too low."""
    fp = trace_top_footprint(jpeg, food_box, plate_box)
    return fp['raw_fill'] if fp is not None else None


def trace_profile_vessel(jpeg, food_box, card_quad=None):
    """Trace exterior plate/vessel silhouette below `food_box` in an eye-level profile photo, or return None.

    Uses edge-preserving GrabCut seeded from the vessel exterior strip directly beneath `food_box` (foreground) and
    the table / upper background / masked card (background), refined by the horizontal contact-shadow edge where the
    vessel base meets the table. Color-agnostic (works on white, dark, colored, or metallic dishes).

    Returns {'plate': [px0, py0, px1, py1], 'base': [bx0, by0, bx1, by1], 'y_equator': float,
    'y_front_rim': float, 'elev_deg': float} in original photo pixels.
    """
    ck = _cache_key('vessel', jpeg, _rbox(food_box), _rquad(card_quad))
    hit, cached = _cache_get(ck)
    if hit:
        return cached
    img, sc = _decode_scaled(jpeg)
    if img is None:
        return _cache_put(ck, None)
    # Work at <= 640 px long side for fast (~15-25 ms) and smooth GrabCut graph-cut.
    h0, w0 = img.shape[:2]
    if max(h0, w0) > 640:
        gsc = 640.0 / float(max(h0, w0))
        img = cv2.resize(img, (max(1, round(w0 * gsc)), max(1, round(h0 * gsc))), interpolation=cv2.INTER_AREA)
        sc *= gsc
    h, w = img.shape[:2]
    fb = _clamp_box(food_box, w, h, sc)
    if fb is None:
        return None
    fx0, fy0, fx1, fy1 = fb
    fw, fh = fx1 - fx0, fy1 - fy0
    if fw < 24 or fy1 >= h - 10:
        return None

    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)

    blocked = np.zeros((h, w), dtype=bool)
    if card_quad is not None:
        pts = (np.array(card_quad, dtype=np.float32) * sc).reshape(-1, 2)
        cx0, cy0 = max(0, int(np.floor(pts[:, 0].min())) - 2), max(0, int(np.floor(pts[:, 1].min())) - 2)
        cx1, cy1 = min(w, int(np.ceil(pts[:, 0].max())) + 2), min(h, int(np.ceil(pts[:, 1].max())) + 2)
        blocked[cy0:cy1, cx0:cx1] = True

    cx = (fx0 + fx1) // 2
    # Seed the front exterior wall immediately beneath the food center.
    seed_x0, seed_x1 = max(0, int(fx0 + 0.25 * fw)), min(w, int(fx1 - 0.25 * fw))
    seed_y0, seed_y1 = min(h - 2, fy1 + 2), min(h, fy1 + max(6, int(round(0.055 * fw))))
    if seed_x1 - seed_x0 < 10 or seed_y1 - seed_y0 < 4:
        return None
    seed_lab = lab[seed_y0:seed_y1, seed_x0:seed_x1]
    vessel_med = np.median(seed_lab, axis=(0, 1))
    if float(np.median(np.linalg.norm(seed_lab - vessel_med, axis=2))) > 18.0:
        return None

    # Table sample well below vessel.
    tbl_y0, tbl_y1 = max(seed_y1 + 16, int(round(h * 0.80))), min(h, int(round(h * 0.97)))
    if tbl_y1 - tbl_y0 < 6:
        return None
    table_med = np.median(lab[tbl_y0:tbl_y1, seed_x0:seed_x1], axis=(0, 1))
    if float(np.linalg.norm(vessel_med - table_med)) < 14.0:
        return None

    # ROI around and below the plate/food, clipped strictly clear of the card.
    rx0 = max(0, int(fx0 - 0.28 * fw))
    rx1 = min(w, int(fx1 + 0.28 * fw))
    ry0 = max(0, int(fy0 + 0.30 * fh))
    ry1 = min(h, int(fy1 + 0.40 * fw))
    if rx1 - rx0 < 30 or ry1 - ry0 < 20:
        return None

    roi_bgr = np.ascontiguousarray(img[ry0:ry1, rx0:rx1])
    roi_lab = lab[ry0:ry1, rx0:rx1]
    roi_h, roi_w = roi_bgr.shape[:2]
    roi_blocked = blocked[ry0:ry1, rx0:rx1]

    # Locate the ambient-occlusion contact shadow seam directly beneath the vessel center:
    # scanning downward from seed_y0, find the strongest sharp dark trough (minimum of smoothed L*) below vessel front.
    c0 = max(0, seed_x0 - rx0)
    c1 = min(roi_w, seed_x1 - rx0)
    sy0_r = max(0, seed_y0 - ry0)
    sy1_r = min(roi_h, seed_y1 - ry0)
    fy1_r = max(0, min(roi_h - 1, fy1 - ry0))
    prof_L = np.median(roi_lab[sy0_r:, c0:c1, 0], axis=1)
    # Smooth lightly to suppress micro-texture while preserving the sharp vessel-table shadow edge.
    if len(prof_L) < 12:
        return None
    prof_L_s = cv2.GaussianBlur(prof_L.reshape(-1, 1).astype(np.float32), (1, 5), 0).ravel()
    # Contact shadow lies between 0.06*fw and 0.30*fw below seed_y0 (realistic plate/bowl outer wall height below rim).
    sh_lo = max(4, int(round(0.05 * fw)))
    sh_hi = min(len(prof_L_s) - 2, int(round(0.30 * fw)))
    contact_y_r = None
    if sh_hi > sh_lo + 4:
        # Look for sharpest downward drop in L* followed by local minimum (vessel bottom meeting table contact shadow).
        grad_L = np.gradient(prof_L_s)
        # Score each candidate row by darkness relative to vessel & table plus steepness of preceding drop.
        drop_window = np.minimum.reduce([np.roll(grad_L, k) for k in range(1, 5)])
        dark_rel = np.minimum(vessel_med[0], table_med[0]) - prof_L_s
        seam_score = dark_rel + np.maximum(0.0, -drop_window * 2.5)
        best_i = sh_lo + int(np.argmax(seam_score[sh_lo:sh_hi]))
        if dark_rel[best_i] > 8.0 or (-drop_window[best_i] > 4.0):
            contact_y_r = sy0_r + best_i

    # Build GrabCut mask inside ROI:
    # - Definite FG: clean vessel wall strip directly below food center.
    # - Probable FG: central vessel band around food width (NOT the outer margins, so adjacent trays/cups stay BG).
    # - Definite BG: card pixels, food interior above fy1 - 3, outer bottom table strip below contact shadow.
    gc_mask = np.full((roi_h, roi_w), cv2.GC_PR_BGD, dtype=np.uint8)
    fx0_r, fx1_r = max(0, fx0 - rx0), min(roi_w, fx1 - rx0)
    pr_bot = min(roi_h, (contact_y_r + 2) if contact_y_r is not None else int(round(fy1_r + 0.25 * fw)))
    pr_x0 = max(0, int(fx0_r - 0.14 * fw))
    pr_x1 = min(roi_w, int(fx1_r + 0.14 * fw))
    gc_mask[max(0, fy1_r - int(0.45 * fh)):pr_bot, pr_x0:pr_x1] = cv2.GC_PR_FGD
    # Food interior above front rim (center 84% of food width, above fy1_r - 3) is NOT vessel exterior.
    gc_mask[:max(0, fy1_r - 3), max(0, fx0_r + int(0.08 * fw)):min(roi_w, fx1_r - int(0.08 * fw))] = cv2.GC_BGD
    # Definite BG: bottom table below contact shadow (+4 px margin) and outer left/right ROI borders.
    bg_bot = min(roi_h - 4, (contact_y_r + 4) if contact_y_r is not None else int(round(roi_h * 0.85)))
    gc_mask[bg_bot:, :] = cv2.GC_BGD
    if pr_x0 > 4:
        gc_mask[:, :min(4, pr_x0)] = cv2.GC_BGD
    if roi_w - pr_x1 > 4:
        gc_mask[:, max(pr_x1, roi_w - 4):] = cv2.GC_BGD
    # Photometric sanity wall: objects of vastly different luminance (e.g., a black tray beside a white plate or a
    # bright wall beside a dark bowl) or strong unrelated hue cannot be part of the same vessel surface.
    dL_ves = np.abs(roi_lab[:, :, 0] - vessel_med[0])
    dC_ves = np.hypot(roi_lab[:, :, 1] - vessel_med[1], roi_lab[:, :, 2] - vessel_med[2])
    gc_mask[(dL_ves > 90.0) | (dC_ves > 36.0)] = cv2.GC_BGD
    gc_mask[roi_blocked] = cv2.GC_BGD
    # Definite FG: vessel wall seed strip directly below food box.
    gc_mask[sy0_r:sy1_r, c0:c1] = cv2.GC_FGD

    if not ((gc_mask == cv2.GC_FGD).any() and (gc_mask == cv2.GC_BGD).any()):
        return None
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(roi_bgr, gc_mask, None, bgd_model, fgd_model, 3, cv2.GC_INIT_WITH_MASK)
    except cv2.error:
        return None

    vmask_u8 = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 1, 0).astype(np.uint8)
    vmask_u8[roi_blocked] = 0
    vmask_u8 = cv2.morphologyEx(vmask_u8, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    vmask_u8 = cv2.morphologyEx(vmask_u8, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))

    num, labels, _, _ = cv2.connectedComponentsWithStats(vmask_u8)
    if num <= 1:
        return None
    pos = labels[sy0_r:sy1_r, c0:c1]
    pos = pos[pos > 0]
    if pos.size < 10:
        return None
    vals, counts = np.unique(pos, return_counts=True)
    vmask = labels == int(vals[int(np.argmax(counts))])

    ys_all, xs_all = np.nonzero(vmask)
    if ys_all.size < 60:
        return None
    mid_r = cx - rx0
    center_band = np.abs(xs_all - mid_r) <= max(8, int(round(0.18 * fw)))
    if center_band.sum() < 12:
        return None
    y_front_rim_r = float(np.percentile(ys_all[center_band], 2))
    y_bot_r = float(np.percentile(ys_all[center_band], 98))
    if contact_y_r is not None and abs(y_bot_r - contact_y_r) <= 12:
        y_bot_r = float(contact_y_r)

    vh = y_bot_r - int(ys_all.min())
    if vh < 6:
        return None

    def _row_runs(row_mask):
        """Contiguous foreground column runs on a single row."""
        cols = np.flatnonzero(row_mask)
        if cols.size < 8:
            return []
        splits = np.where(np.diff(cols) > max(4, int(round(0.03 * fw))))[0] + 1
        return list(np.split(cols, splits))

    # 1. Estimate bilateral symmetry axis x_axis from the unoccluded lower exterior wall (below front rim).
    axis_mids = []
    foot_rows = []
    lower_y0 = int(round(y_front_rim_r + 0.25 * (y_bot_r - y_front_rim_r)))
    lower_y1 = min(roi_h - 1, int(round(y_bot_r - 0.04 * max(10.0, y_bot_r - y_front_rim_r))))
    for y_r in range(max(int(ys_all.min()), lower_y0), lower_y1 + 1):
        runs = _row_runs(vmask[y_r])
        # Pick the single contiguous run spanning the vessel center mid_r (excludes detached side trays/objects).
        center_runs = [r for r in runs if r[0] <= mid_r <= r[-1] and (r[-1] - r[0]) >= 0.22 * fw]
        if not center_runs:
            continue
        r = center_runs[0]
        x_l, x_r = int(r[0]), int(r[-1])
        if abs((x_l + x_r) / 2.0 - mid_r) <= 0.16 * fw:
            axis_mids.append((x_l + x_r) / 2.0)
            if y_r >= int(round(y_bot_r - 0.25 * max(10.0, y_bot_r - y_front_rim_r))):
                foot_rows.append((x_l, x_r))
    x_axis = float(np.median(axis_mids)) if len(axis_mids) >= 3 else float(mid_r)

    # 2. Measure rim equator half-width symmetrically around x_axis across upper vessel rows.
    #    Guards against both (a) one-sided leak into an adjacent tray/glare and (b) one-sided food overhang.
    rim_rows = []
    upper_end = min(roi_h, int(round(y_front_rim_r + 0.30 * (y_bot_r - y_front_rim_r))) + 1)
    for y_r in range(int(ys_all.min()), upper_end):
        runs = _row_runs(vmask[y_r])
        # Keep runs near the food/vessel envelope (ignore detached background blobs far outside).
        near = [r for r in runs if r[-1] >= fx0_r - 0.18 * fw and r[0] <= fx1_r + 0.18 * fw]
        if not near:
            continue
        x_l_raw, x_r_raw = int(near[0][0]), int(near[-1][-1])
        hl = x_axis - x_l_raw if x_l_raw < x_axis - 0.35 * fw else None
        hr = x_r_raw - x_axis if x_r_raw > x_axis + 0.35 * fw else None
        if hl is not None and hr is not None:
            lo_h, hi_h = min(hl, hr), max(hl, hr)
            if hi_h > 1.10 * lo_h and lo_h >= 0.45 * fw:
                # One side leaked into adjacent background/tray: trust the clean shorter side.
                rad = lo_h
                x_l, x_r = x_axis - rad, x_axis + rad
            else:
                x_l, x_r = float(x_l_raw), float(x_r_raw)
        elif hl is not None and 0.48 * fw <= hl <= 0.72 * fw:
            x_l, x_r = x_axis - hl, x_axis + hl
        elif hr is not None and 0.48 * fw <= hr <= 0.72 * fw:
            x_l, x_r = x_axis - hr, x_axis + hr
        else:
            continue
        rim_rows.append((y_r, x_l, x_r, x_r - x_l))
    if len(rim_rows) < 3:
        return None

    max_w = max(r[3] for r in rim_rows)
    wide_rows = [r for r in rim_rows if r[3] >= 0.96 * max_w]
    px0_r = float(np.median([r[1] for r in wide_rows]))
    px1_r = float(np.median([r[2] for r in wide_rows]))
    y_equator_r = float(np.median([r[0] for r in wide_rows]))
    pw = px1_r - px0_r
    if not (0.95 * fw <= pw <= 1.50 * fw):
        return None
    if abs((px0_r + px1_r) / 2.0 - mid_r) > 0.18 * pw:
        return None

    # 3. Flat bottom foot width from the clean lower-wall runs.
    if foot_rows:
        bx0_r = float(np.median([r[0] for r in foot_rows]))
        bx1_r = float(np.median([r[1] for r in foot_rows]))
        if not (0.40 * pw <= (bx1_r - bx0_r) <= 0.85 * pw):
            bx0_r, bx1_r = x_axis - 0.30 * pw, x_axis + 0.30 * pw
    else:
        bx0_r, bx1_r = x_axis - 0.30 * pw, x_axis + 0.30 * pw

    lip_drop = max(0.0, y_front_rim_r - y_equator_r)
    sin_t = min(0.32, lip_drop / max(10.0, pw / 2.0))
    elev_deg = math.degrees(math.asin(sin_t))

    inv = 1.0 / sc
    px0, px1 = (px0_r + rx0) * inv, (px1_r + rx0) * inv
    y_eq = (y_equator_r + ry0) * inv
    y_front = (y_front_rim_r + ry0) * inv
    py1 = (y_bot_r + ry0) * inv
    py0 = max(0.0, y_eq - (y_front - y_eq))
    bx0, bx1 = (bx0_r + rx0) * inv, (bx1_r + rx0) * inv
    return _cache_put(ck, {
        'plate': [px0, py0, px1, py1],
        'base': [bx0, max(py0, py1 - 12.0), bx1, py1],
        'y_equator': y_eq,
        'y_front_rim': y_front,
        'elev_deg': elev_deg,
    })


def trace_profile_mound_power(jpeg, food_box, y_base=None):
    """Estimate power-law exponent p in [1.0, 3.5] of a mound silhouette z = h(1 - r^p) from its 2D profile shape.

    Uses edge-preserving GrabCut initialized with the background band above and beside the food box (BG) and the
    central lower food interior (FG) to measure the true silhouette area ratio f_2d = p / (p + 1) above y_base.
    Color-agnostic; returns None if the silhouette is fragmented or ambiguous.
    """
    ck = _cache_key('mound_power', jpeg, _rbox(food_box), round(float(y_base), 1) if y_base is not None else None)
    hit, cached = _cache_get(ck)
    if hit:
        return cached
    img, sc = _decode_scaled(jpeg)
    if img is None:
        return _cache_put(ck, None)
    h0, w0 = img.shape[:2]
    if max(h0, w0) > 640:
        gsc = 640.0 / float(max(h0, w0))
        img = cv2.resize(img, (max(1, round(w0 * gsc)), max(1, round(h0 * gsc))), interpolation=cv2.INTER_AREA)
        sc *= gsc
    h, w = img.shape[:2]
    fb = _clamp_box(food_box, w, h, sc)
    if fb is None:
        return None
    fx0, fy0, fx1, fy1 = fb
    if y_base is not None:
        fy1 = min(fy1, max(fy0 + 10, int(round(float(y_base) * sc))))
    fw, fh = fx1 - fx0, fy1 - fy0
    if fw < 24 or fh < 14 or fy0 < 6:
        return None

    pad_x = max(8, int(round(0.12 * fw)))
    pad_top = max(10, int(round(0.28 * fh)))
    rx0, rx1 = max(0, fx0 - pad_x), min(w, fx1 + pad_x)
    ry0, ry1 = max(0, fy0 - pad_top), min(h, fy1 + 2)
    roi = np.ascontiguousarray(img[ry0:ry1, rx0:rx1])
    rh, rw = roi.shape[:2]
    fx0_r, fx1_r = fx0 - rx0, fx1 - rx0
    fy0_r, fy1_r = fy0 - ry0, fy1 - ry0
    if fy0_r < 3:
        return None

    gc = np.full((rh, rw), cv2.GC_PR_BGD, dtype=np.uint8)
    gc[fy0_r:fy1_r, fx0_r:fx1_r] = cv2.GC_PR_FGD
    gc[:max(1, fy0_r - 2), :] = cv2.GC_BGD
    if fx0_r > 3:
        gc[:, :fx0_r - 2] = cv2.GC_BGD
    if rw - fx1_r > 3:
        gc[:, fx1_r + 2:] = cv2.GC_BGD
    # Upper-outer corners of the bounding box are probable background for any tapered mound/dome.
    corner_h = max(2, int(round(0.32 * fh)))
    corner_w = max(2, int(round(0.14 * fw)))
    gc[fy0_r:fy0_r + corner_h, fx0_r:fx0_r + corner_w] = cv2.GC_PR_BGD
    gc[fy0_r:fy0_r + corner_h, max(fx0_r, fx1_r - corner_w):fx1_r] = cv2.GC_PR_BGD
    # Definite foreground: central lower core of the food mound.
    cx0, cx1 = int(fx0_r + 0.28 * fw), int(fx1_r - 0.28 * fw)
    cy0, cy1 = int(fy0_r + 0.50 * fh), min(rh, fy1_r)
    if cx1 - cx0 < 6 or cy1 - cy0 < 4:
        return None
    gc[cy0:cy1, cx0:cx1] = cv2.GC_FGD

    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(roi, gc, None, bgd, fgd, 3, cv2.GC_INIT_WITH_MASK)
    except cv2.error:
        return None

    m = np.where((gc == cv2.GC_FGD) | (gc == cv2.GC_PR_FGD), 1, 0).astype(np.uint8)
    m = m[fy0_r:fy1_r, fx0_r:fx1_r]
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))

    num, lbl, _, _ = cv2.connectedComponentsWithStats(m)
    if num <= 1:
        return None
    pos = lbl[fh // 2:, :]
    pos = pos[pos > 0]
    if pos.size < 30:
        return None
    vals, counts = np.unique(pos, return_counts=True)
    mound = lbl == int(vals[int(np.argmax(counts))])

    has_fg = mound.any(axis=0)
    if has_fg.mean() < 0.50:
        return None
    top_idx = mound.argmax(axis=0)
    col_h = np.where(has_fg, fh - top_idx, 0.0)
    active = col_h[has_fg]
    h_peak = float(np.percentile(active, 97))
    if h_peak < 0.65 * fh:
        return None
    f_2d = float(active.mean()) / max(1.0, h_peak)
    if not 0.42 <= f_2d <= 0.85:
        return None
    p = f_2d / max(0.15, 1.0 - f_2d)
    return _cache_put(ck, max(1.0, min(3.5, p)))
