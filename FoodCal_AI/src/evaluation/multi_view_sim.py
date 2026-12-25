"""Synthetic camera scenes for checking the multi-view volume geometry: no photos, no model, known true volumes.

A pinhole camera (focal length in pixels, perspective included) photographs a food of known shape and a flat student
card from above (the top photo) and from the side (the side photo). The boxes and card outlines it produces are what
the recognizer and the card finder would return, optionally with noise, so single-photo and two-photo estimates can
be compared against the true volume. This checks geometry and measurement tolerance only: real foods, real boxes
from Gemini and real cameras still need weighed meals (docs/multi_view_volume_v0.md).

Shapes (x right, y away from the side camera, z up, cm):
- heap or slab: z = h (1 - r^p) over an ellipse with semi-axes a, b; volume = pi a b h p / (p + 2)
  (p = 2 is a paraboloid heap; larger p is a flatter-topped slab);
- bowl: a frustum (rim radius R, foot radius R k, outer height H, inner depth H - bottom) filled to a share of its
  capacity, optionally heaped above the rim with a paraboloid cap.
"""
import math
import random

from src.portion.multi_view import (CARD_LONG_CM, CARD_SHORT_CM, multi_view_volume, profile_measure, profile_volume,
                                    side_view_geometry, vertical_card_scale)
from src.portion.plate_view import bowl_view, plate_views
from src.portion.rough_volume import cm_per_px, rough_volume

IMAGE = (4032, 3024)
FOCAL_PX = 3000.0


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a):
    n = math.sqrt(_dot(a, a))
    return tuple(x / n for x in a)


def camera(position, target, up_hint=(0.0, 0.0, 1.0)):
    forward = _unit(_sub(target, position))
    right = _unit(_cross(forward, up_hint))
    return {'position': position, 'forward': forward, 'right': right, 'up': _cross(right, forward)}


def side_camera(elevation_deg, distance_cm, target=(0.0, 0.0, 0.0)):
    t = math.radians(elevation_deg)
    position = (target[0], target[1] - distance_cm * math.cos(t), target[2] + distance_cm * math.sin(t))
    return camera(position, target)


def top_camera(height_cm, centre=(0.0, 0.0)):
    return camera((centre[0], centre[1], height_cm), (centre[0], centre[1], 0.0), up_hint=(0.0, 1.0, 0.0))


def project(points, cam):
    out = []
    for p in points:
        d = _sub(p, cam['position'])
        z = _dot(d, cam['forward'])
        out.append((IMAGE[0] / 2 + FOCAL_PX * _dot(d, cam['right']) / z,
                    IMAGE[1] / 2 - FOCAL_PX * _dot(d, cam['up']) / z))
    return out


def bbox(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return [min(xs), min(ys), max(xs), max(ys)]


def card_corners(centre, azimuth_deg):
    """TL, TR, BR, BL of a flat card in card order (TL->TR is a long edge; 'top' is the far side)."""
    p = math.radians(azimuth_deg)
    out = []
    for x, y in ((-1, 1), (1, 1), (1, -1), (-1, -1)):
        lx, ly = x * CARD_LONG_CM / 2, y * CARD_SHORT_CM / 2
        out.append((centre[0] + lx * math.cos(p) - ly * math.sin(p), centre[1] + lx * math.sin(p) + ly * math.cos(p),
                    0.0))
    return out


def heap_points(a, b, h, power, centre=(0.0, 0.0), rings=24, spokes=72):
    pts = []
    for i in range(rings + 1):
        r = i / rings
        z = h * (1 - r ** power)
        for j in range(spokes):
            w = 2 * math.pi * j / spokes
            pts.append((centre[0] + a * r * math.cos(w), centre[1] + b * r * math.sin(w), z))
    return pts


def heap_volume(a, b, h, power):
    return math.pi * a * b * h * power / (power + 2)


def _circle(radius, z, centre, spokes=72):
    return [(centre[0] + radius * math.cos(2 * math.pi * j / spokes),
             centre[1] + radius * math.sin(2 * math.pi * j / spokes), z) for j in range(spokes)]


def bowl_scene_points(rim_r, base_ratio, height, bottom, fill, heap_cm, centre=(0.0, 0.0)):
    """(bowl outer points, food points, food volume): frustum bowl filled to `fill` of its capacity."""
    depth = height - bottom
    inner_bottom = rim_r * base_ratio

    def frustum(level):  # capacity from the inner bottom up to `level` cm
        top = inner_bottom + (rim_r - inner_bottom) * level / depth
        return math.pi * level / 3 * (inner_bottom ** 2 + inner_bottom * top + top ** 2)

    capacity = frustum(depth)
    if heap_cm > 0:
        level, volume = depth, capacity + math.pi * rim_r ** 2 * heap_cm / 2
    else:
        lo, hi = 0.0, depth  # level whose frustum volume is fill x capacity
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if frustum(mid) < fill * capacity else (lo, mid)
        level, volume = lo, fill * capacity
    bowl = _circle(rim_r, height, centre) + _circle(rim_r * base_ratio, 0.0, centre)
    surface_r = inner_bottom + (rim_r - inner_bottom) * level / depth
    food = _circle(surface_r, bottom + level, centre)
    if heap_cm > 0:
        food += [(x, y, z + bottom + depth) for x, y, z in heap_points(rim_r, rim_r, heap_cm, 2, centre)]
    return bowl, food, volume


def _noisy(box, rng, share):
    if not share:
        return box
    w, h = box[2] - box[0], box[3] - box[1]
    return [box[0] + rng.uniform(-share, share) * w, box[1] + rng.uniform(-share, share) * h,
            box[2] + rng.uniform(-share, share) * w, box[3] + rng.uniform(-share, share) * h]


def _noisy_quad(quad, rng, px):
    return [[x + rng.uniform(-px, px), y + rng.uniform(-px, px)] for x, y in quad] if px else [list(p) for p in quad]


def measured_card(centre, azimuth_deg, cam, rng, scale_noise=0.0, angle_noise_deg=0.0):
    """Card outline as the card finder reports it: a parallelogram from the card's local scale and squash.

    The finder measures the logo where the card lies and builds the outline from the card's known size, so it has no
    perspective convergence; its errors are a small scale error and a small error in the squash (camera angle).
    """
    eps = 0.01
    origin = (centre[0], centre[1], 0.0)
    o = project([origin], cam)[0]
    jx = [(v - w) / eps for v, w in zip(project([(centre[0] + eps, centre[1], 0.0)], cam)[0], o)]
    jy = [(v - w) / eps for v, w in zip(project([(centre[0], centre[1] + eps, 0.0)], cam)[0], o)]
    k = 1 + (rng.uniform(-scale_noise, scale_noise) if scale_noise else 0.0)
    squash = 1 + (math.radians(rng.uniform(-angle_noise_deg, angle_noise_deg)) if angle_noise_deg else 0.0)
    out = []
    for x, y, _ in card_corners((0.0, 0.0), azimuth_deg):
        out.append([o[0] + k * (jx[0] * x + jy[0] * y * squash), o[1] + k * (jx[1] * x + jy[1] * y * squash)])
    return out


def scene(kind, rng, *, box_noise=0.02, card_scale_noise=0.02, card_angle_noise_deg=1.0, own_rim=False):
    """One random scene -> {'kind', 'food', 'container', 'true_ml', boxes and card outlines for both photos}. own_rim:
    also box a bowl's rim in the side photo, which then gives the camera in the place of the flat card."""
    elevation, distance = rng.uniform(18, 35), rng.uniform(30, 55)
    if kind in ('heap', 'slab'):
        a, b = rng.uniform(4, 7.5), rng.uniform(3, 6)
        if kind == 'heap':
            h, power, food, container = rng.uniform(1.5, 7), rng.uniform(1.6, 2.6), 'cooked_rice_region', 'plate'
        else:
            h, power, food, container = rng.uniform(0.6, 3), rng.uniform(3.5, 10), 'deep-fried_chicken_cutlets', 'plate'
        food_pts, true_ml = heap_points(a, b, h, power), heap_volume(a, b, h, power)
        top_food, side_food, side_bowl, half = food_pts, food_pts, None, a
    else:
        rim, base, height = rng.uniform(5, 8), rng.uniform(0.5, 0.65), rng.uniform(5, 9)
        heap = rng.uniform(1, 4) if rng.random() < 0.3 else 0.0
        bowl, food_pts, true_ml = bowl_scene_points(rim, base, height, rng.uniform(0.4, 0.7), rng.uniform(0.65, 0.95),
                                                    heap)
        top_food, side_food, side_bowl, half = _circle(rim, height, (0.0, 0.0)), food_pts, bowl, rim
        food, container = 'beef_noodles', 'bowl'
    card_centre, card_azimuth = (-(half + rng.uniform(5, 8)), rng.uniform(-3, 3)), rng.uniform(-20, 20)
    top_cam, side_cam = top_camera(rng.uniform(35, 50)), side_camera(elevation, distance)
    out = {'kind': kind, 'food': food, 'container': container, 'true_ml': true_ml, 'elevation_deg': elevation,
           'top_card': measured_card(card_centre, card_azimuth, top_cam, rng, card_scale_noise,
                                     card_angle_noise_deg),
           'top_box': _noisy(bbox(project(top_food, top_cam)), rng, box_noise),
           'side_card': measured_card(card_centre, card_azimuth, side_cam, rng, card_scale_noise,
                                      card_angle_noise_deg),
           'side_box': _noisy(bbox(project(side_food, side_cam)), rng, box_noise),
           'side_container_box': _noisy(bbox(project(side_bowl, side_cam)), rng, box_noise) if side_bowl else None}
    if own_rim and side_bowl:
        out['side_rim_box'] = _noisy(bbox(project(top_food, side_cam)), rng, box_noise)
    return out


def estimate(s):
    """(single-photo volume, two-photo volume) intervals for one scene; the two-photo one is None when it fails."""
    single = rough_volume(s['food'], s['top_box'], s['top_card'], s['container'])['volume_ml']
    try:
        if s.get('side_rim_box'):
            x0, y0, x1, y1 = s['top_box']
            geometry = bowl_view((x1 - x0 + y1 - y0) / 2 * float(cm_per_px(s['top_card'])), s['side_rim_box'],
                                 s['side_container_box'], IMAGE)
        else:
            geometry = side_view_geometry(s['side_card'])
        multi = multi_view_volume(s['food'], s['top_box'], s['top_card'], s['side_box'], geometry, s['container'],
                                  s['side_container_box'])['volume_ml']
    except ValueError:
        multi = None
    return single, multi


def benchmark(kind, n=300, seed=7, **noise):
    """Accuracy of both methods on n random scenes: MAPE of the middle value, median error, coverage, width."""
    rng = random.Random(seed)
    rows = {'single': [], 'multi': []}
    failed = 0
    for _ in range(n):
        s = scene(kind, rng, **noise)
        single, multi = estimate(s)
        if multi is None:
            failed += 1
            continue
        for name, est in (('single', single), ('multi', multi)):
            low, mid, high = (float(est[k]) for k in ('low', 'mid', 'high'))
            rows[name].append((abs(mid - s['true_ml']) / s['true_ml'], low <= s['true_ml'] <= high,
                               high / low if low > 0 else float('inf')))
    report = {'kind': kind, 'scenes': n, 'two_photo_failed': failed}
    for name, values in rows.items():
        errors = sorted(v[0] for v in values)
        widths = sorted(v[2] for v in values)
        report[name] = {'mape': sum(errors) / len(errors), 'median_ape': errors[len(errors) // 2],
                        'coverage': sum(v[1] for v in values) / len(values), 'median_width': widths[len(widths) // 2]}
    return report


THREE_VIEW_KINDS = ('plate_mound', 'plate_slab', 'deep_plate', 'bowl_round', 'bowl_flanged', 'bowl_noncircular')


def _superellipse_ring(rx, ry, z, centre=(0.0, 0.0), exp=2.0, spokes=72):
    """Points along |(x/rx)|^exp + |(y/ry)|^exp = 1 at height z (exp=2 ellipse, exp=4 squircle)."""
    pts = []
    inv = 2.0 / exp
    for j in range(spokes):
        w = 2 * math.pi * j / spokes
        cw, sw = math.cos(w), math.sin(w)
        x = rx * math.copysign(abs(cw) ** inv, cw)
        y = ry * math.copysign(abs(sw) ** inv, sw)
        pts.append((centre[0] + x, centre[1] + y, z))
    return pts


def _superellipse_area(rx, ry, exp=2.0):
    """Exact area of |(x/rx)|^exp + |(y/ry)|^exp <= 1: 4 rx ry Gamma(1 + 1/exp)^2 / Gamma(1 + 2/exp)."""
    g1 = math.gamma(1.0 + 1.0 / exp)
    g2 = math.gamma(1.0 + 2.0 / exp)
    return 4.0 * rx * ry * g1 * g1 / g2


def upright_card_quad(centre, portrait, cam, rng, scale_noise=0.0, corner_px_noise=0.0):
    """Projected 4-corner quad (TL, TR, BR, BL) of a vertical card standing parallel to the X-Z plane at `centre`."""
    w_cm = CARD_SHORT_CM if portrait else CARD_LONG_CM
    h_cm = CARD_LONG_CM if portrait else CARD_SHORT_CM
    cx, cy, cz = centre
    k = 1.0 + (rng.uniform(-scale_noise, scale_noise) if scale_noise else 0.0)
    pts3d = [
        (cx - k * w_cm / 2, cy, cz + k * h_cm),
        (cx + k * w_cm / 2, cy, cz + k * h_cm),
        (cx + k * w_cm / 2, cy, cz),
        (cx - k * w_cm / 2, cy, cz),
    ]
    return _noisy_quad(project(pts3d, cam), rng, corner_px_noise)


def _elevated_card(centre_xyz, azimuth_deg, cam, rng, scale_noise=0.0, angle_noise_deg=0.0):
    """Flat card lying horizontally at height z = centre_xyz[2] (0 on table, >0 if handheld in top photo)."""
    eps = 0.01
    cx, cy, cz = centre_xyz
    origin = (cx, cy, cz)
    o = project([origin], cam)[0]
    jx = [(v - w) / eps for v, w in zip(project([(cx + eps, cy, cz)], cam)[0], o)]
    jy = [(v - w) / eps for v, w in zip(project([(cx, cy + eps, cz)], cam)[0], o)]
    k = 1 + (rng.uniform(-scale_noise, scale_noise) if scale_noise else 0.0)
    squash = 1 + (math.radians(rng.uniform(-angle_noise_deg, angle_noise_deg)) if angle_noise_deg else 0.0)
    out = []
    for x, y, _ in card_corners((0.0, 0.0), azimuth_deg):
        out.append([o[0] + k * (jx[0] * x + jy[0] * y * squash), o[1] + k * (jx[1] * x + jy[1] * y * squash)])
    return out


def scene_three_view(kind, rng, *, box_noise=0.02, card_scale_noise=0.02, card_angle_noise_deg=1.0,
                     parallax_cm=2.0, prof_elev_range=(0.0, 8.0), top_card_lift_max_cm=1.5):
    """Synthetic 3-view scene (top + 18-45 deg oblique + 0-8 deg eye-level profile) with exact ground-truth mL.

    Covers: flat plate mounds & slabs, deep plates (curved well cavity + mound above rim), round bowls,
    wide-flange bowls, and non-circular (oval / squircle) bowls, including upright card parallax & tilt.
    """
    elevation = rng.uniform(18.0, 44.0)
    obl_dist = rng.uniform(28.0, 50.0)
    prof_elev = rng.uniform(*prof_elev_range)
    prof_dist = rng.uniform(24.0, 42.0)
    top_h_cam = rng.uniform(30.0, 48.0)
    top_card_z = rng.uniform(0.0, top_card_lift_max_cm) if top_card_lift_max_cm > 0 else 0.0
    portrait = rng.random() < 0.5
    lens = FOCAL_PX / IMAGE[0]

    top_cam = top_camera(top_h_cam)
    obl_cam = side_camera(elevation, obl_dist)
    prof_cam = side_camera(prof_elev, prof_dist, target=(0.0, 0.0, 2.5))

    top_plate_pts = obl_plate_pts = prof_plate_pts = prof_base_pts = None
    obl_rim_pts = obl_container_pts = prof_container_pts = None
    shape_hint = None

    if kind in ('plate_mound', 'plate_slab'):
        a, b = rng.uniform(4.5, 8.5), rng.uniform(3.5, 7.5)
        if kind == 'plate_mound':
            h, power, food, shape_hint = rng.uniform(2.0, 6.0), rng.uniform(1.2, 2.6), 'cooked_rice_region', 'mound'
        else:
            h, power, food, shape_hint = rng.uniform(0.8, 2.8), rng.uniform(3.5, 9.0), 'deep-fried_chicken_cutlets', 'flat'
        container = 'plate'
        food_pts = heap_points(a, b, h, power)
        true_ml = heap_volume(a, b, h, power)
        plate_r = max(a, b) + rng.uniform(1.5, 3.0)
        plate_rim_z = rng.uniform(1.0, 1.8)
        top_plate_pts = obl_plate_pts = _circle(plate_r, plate_rim_z, (0.0, 0.0))
        prof_plate_pts = _circle(plate_r, plate_rim_z, (0.0, 0.0)) + _circle(plate_r * 0.65, 0.0, (0.0, 0.0))
        prof_base_pts = _circle(plate_r * 0.65, 0.0, (0.0, 0.0))
        top_food_pts = obl_food_pts = prof_food_pts = food_pts
        half_x = plate_r

    elif kind == 'deep_plate':
        # Curved deep ceramic plate (rim diameter 19-24 cm, wall height 2.2-3.8 cm) + food mound rising above rim.
        plate_r = rng.uniform(9.5, 12.0)
        lip_w = rng.uniform(0.8, 1.6)
        inner_r = plate_r - lip_w
        wall_h = rng.uniform(2.2, 3.8)
        bottom_t = rng.uniform(0.5, 0.8)
        well_d = wall_h - bottom_t
        base_k = rng.uniform(0.55, 0.72)
        base_r = plate_r * base_k
        inner_base_r = max(2.0, base_r - 0.5)
        food_r = inner_r * rng.uniform(0.82, 0.98)
        h_above = rng.uniform(1.6, 4.2)
        power = rng.uniform(1.2, 2.4)
        # Numerical volume: filled inner well (up to food_r) + mound rising above rim z=wall_h.
        # Well surface curves smoothly from (inner_base_r, bottom_t) to (food_r, wall_h).
        rounded = rng.uniform(0.88, 0.98)
        v_well = math.pi * well_d / 3.0 * (inner_base_r ** 2 + inner_base_r * food_r + food_r ** 2) * rounded
        v_mound = heap_volume(food_r, food_r, h_above, power)
        true_ml = v_well + v_mound
        food, container, shape_hint = 'cooked_rice_region', 'plate', 'mound'
        top_plate_pts = obl_plate_pts = _circle(plate_r, wall_h, (0.0, 0.0))
        prof_plate_pts = _circle(plate_r, wall_h, (0.0, 0.0)) + _circle(base_r, 0.0, (0.0, 0.0))
        prof_base_pts = _circle(base_r, 0.0, (0.0, 0.0))
        # Visible food: top-down sees mound footprint of radius food_r; oblique/profile sees food from rim lip up to peak!
        mound_pts = [(x, y, z + wall_h) for x, y, z in heap_points(food_r, food_r, h_above, power)]
        top_food_pts = mound_pts
        obl_food_pts = mound_pts
        prof_food_pts = mound_pts
        half_x = plate_r

    else:
        # Bowl variants: bowl_round, bowl_flanged, bowl_noncircular
        food, container = 'beef_noodles', 'bowl'
        rx_in = rng.uniform(6.0, 8.8)
        if kind == 'bowl_noncircular':
            ry_in = rx_in / rng.uniform(1.15, 1.45)
            exp = rng.uniform(2.0, 4.2)  # ellipse to squircle
            flange = rng.uniform(0.0, 0.4)
        elif kind == 'bowl_flanged':
            ry_in = rx_in
            exp = 2.0
            flange = rng.uniform(0.8, 1.6)
        else:
            ry_in = rx_in
            exp = 2.0
            flange = 0.0
        rx_out, ry_out = rx_in + flange, ry_in + flange
        height = rng.uniform(5.2, 9.5)
        bottom = rng.uniform(0.4, 0.8)
        depth = height - bottom
        base_k = rng.uniform(0.52, 0.76)
        fill = rng.uniform(0.45, 0.96)
        heap_h = rng.uniform(1.0, 3.2) if rng.random() < 0.25 else 0.0

        # Exact volume via slice integration along z in [0, depth] using superellipse cross-section.
        n_slices = 60
        dz = depth / n_slices
        cum = [0.0]
        for i in range(1, n_slices + 1):
            frac = (i - 0.5) / n_slices
            s = base_k + (1.0 - base_k) * frac
            cum.append(cum[-1] + _superellipse_area(rx_in * s, ry_in * s, exp) * dz)
        cap = cum[-1]
        if heap_h > 0:
            level = depth
            true_ml = cap + _superellipse_area(rx_in, ry_in, exp) * heap_h * 0.5
        else:
            target_v = fill * cap
            idx = next((i for i, v in enumerate(cum) if v >= target_v), n_slices)
            level = idx * dz
            true_ml = target_v

        surf_s = base_k + (1.0 - base_k) * (level / depth)
        rim_out_pts = _superellipse_ring(rx_out, ry_out, height, exp=exp)
        base_out_pts = _superellipse_ring(rx_in * base_k, ry_in * base_k, 0.0, exp=exp)
        obl_container_pts = prof_container_pts = rim_out_pts + base_out_pts
        obl_rim_pts = rim_out_pts
        prof_base_pts = base_out_pts
        food_surf_pts = _superellipse_ring(rx_in * surf_s, ry_in * surf_s, bottom + level, exp=exp)
        if heap_h > 0:
            food_surf_pts = food_surf_pts + [(x, y, z + height) for x, y, z in heap_points(rx_in, ry_in, heap_h, 2.0)]
        top_food_pts = rim_out_pts  # Gemini boxes the whole bowl rim from above
        obl_food_pts = food_surf_pts
        prof_food_pts = food_surf_pts if heap_h > 0.2 else None
        half_x = rx_out

    card_x = -(half_x + rng.uniform(4.5, 7.5))
    card_y_top = rng.uniform(-2.5, 2.5)
    card_y_prof = rng.uniform(-parallax_cm, parallax_cm) if parallax_cm else 0.0
    azimuth = rng.uniform(-18.0, 18.0)

    out = {
        'kind': kind, 'food': food, 'container': container, 'shape': shape_hint,
        'true_ml': true_ml, 'elevation_deg': elevation, 'profile_elev_deg': prof_elev,
        'lens': lens, 'size': IMAGE,
        'top_card': _elevated_card((card_x, card_y_top, top_card_z), azimuth, top_cam, rng,
                                   card_scale_noise, card_angle_noise_deg),
        'top_box': _noisy(bbox(project(top_food_pts, top_cam)), rng, box_noise),
        'top_plate': _noisy(bbox(project(top_plate_pts, top_cam)), rng, box_noise * 0.5) if top_plate_pts else None,
        'side_card': measured_card((card_x, card_y_top), azimuth, obl_cam, rng,
                                   card_scale_noise, card_angle_noise_deg),
        'side_box': _noisy(bbox(project(obl_food_pts, obl_cam)), rng, box_noise),
        'side_plate': _noisy(bbox(project(obl_plate_pts, obl_cam)), rng, box_noise * 0.5) if obl_plate_pts else None,
        'side_container_box': _noisy(bbox(project(obl_container_pts, obl_cam)), rng, box_noise) if obl_container_pts else None,
        'side_rim_box': _noisy(bbox(project(obl_rim_pts, obl_cam)), rng, box_noise) if obl_rim_pts else None,
        'profile_card': upright_card_quad((card_x, card_y_prof, 0.0), portrait, prof_cam, rng,
                                          card_scale_noise, box_noise * 120.0),
        'profile_box': {
            'food': _noisy(bbox(project(prof_food_pts, prof_cam)), rng, box_noise) if prof_food_pts else None,
            'container': _noisy(bbox(project(prof_container_pts, prof_cam)), rng, box_noise) if prof_container_pts else None,
            'base': _noisy(bbox(project(prof_base_pts, prof_cam)), rng, box_noise) if prof_base_pts else None,
            'plate': _noisy(bbox(project(prof_plate_pts, prof_cam)), rng, box_noise * 0.5) if prof_plate_pts else None,
        },
        'profile_elev_true': prof_elev,
        'top_card_z': top_card_z,
        'card_y_prof': card_y_prof,
    }
    return out


def estimate_three_view(s):
    """(1-view, 2-view, 3-view) volume_ml intervals for a scene_three_view scene."""
    single = rough_volume(s['food'], s['top_box'], s['top_card'], s['container'], s['shape'])['volume_ml']
    # 2-view (top + oblique)
    two_geom = None
    try:
        if s['container'] == 'bowl' and s.get('side_rim_box') and s.get('side_container_box'):
            x0, y0, x1, y1 = s['top_box']
            two_geom = bowl_view((x1 - x0 + y1 - y0) / 2 * float(cm_per_px(s['top_card'])),
                                 s['side_rim_box'], s['side_container_box'], s['size'], s.get('lens'))
        elif s['container'] == 'plate' and s.get('top_plate') and s.get('side_plate'):
            try:
                pv = plate_views(
                    {'plate': s['top_plate'], 'traced': True, 'size': s['size'], 'card': s['top_card'],
                     'dishes': {'G1': s['top_box']}},
                    {'plate': s['side_plate'], 'traced': True, 'size': s['size'], 'lens': s.get('lens'),
                     'dishes': {'G1': s['side_box']}, 'hidden': ()},
                )
                two_geom = pv['dishes'].get('G1')
            except ValueError:
                two_geom = None
        if two_geom is None:
            two_geom = side_view_geometry(s['side_card'])
        two = multi_view_volume(s['food'], s['top_box'], s['top_card'], s['side_box'], two_geom,
                                s['container'], s.get('side_container_box'), s['shape'],
                                side_rim_box_px=s.get('side_rim_box'))['volume_ml']
    except ValueError:
        two = None

    # 3-view (top + oblique + eye-level profile)
    try:
        vcard = vertical_card_scale(s['profile_card'])
        measured = profile_measure(s['profile_box'], vcard, container=s['container'],
                                   photo_size=s['size'], lens=s.get('lens'))
        oblique = {'food': s['side_box'], 'container': s.get('side_container_box'),
                   'rim': s.get('side_rim_box'), 'geometry': two_geom}
        top_meta = {'size': s['size'], 'lens': s.get('lens')}
        three = profile_volume(s['food'], s['top_box'], s['top_card'], measured,
                               s['container'], s['shape'], oblique=oblique, top_photo=top_meta)['volume_ml']
    except ValueError:
        three = None
    return single, two, three


def benchmark_three_view(kind, n=40, seed=11, **noise):
    """Compare 1-view, 2-view, and 3-view accuracy across n random scenes of `kind`."""
    rng = random.Random(seed)
    rows = {'1v': [], '2v': [], '3v': []}
    failed = {'2v': 0, '3v': 0}
    for _ in range(n):
        s = scene_three_view(kind, rng, **noise)
        v1, v2, v3 = estimate_three_view(s)
        for key, est in (('1v', v1), ('2v', v2), ('3v', v3)):
            if est is None:
                if key in failed:
                    failed[key] += 1
                continue
            low, mid, high = (float(est[k]) for k in ('low', 'mid', 'high'))
            rel = (mid - s['true_ml']) / s['true_ml']
            rows[key].append((abs(rel), rel, low <= s['true_ml'] <= high, high / low if low > 0 else float('inf')))
    report = {'kind': kind, 'scenes': n, 'failed': failed}
    for key, vals in rows.items():
        if not vals:
            report[key] = {'mape': float('nan'), 'median_ape': float('nan'), 'bias': float('nan'),
                           'coverage': 0.0, 'median_width': float('inf')}
            continue
        apes = sorted(v[0] for v in vals)
        rels = sorted(v[1] for v in vals)
        widths = sorted(v[3] for v in vals)
        report[key] = {
            'mape': sum(apes) / len(apes),
            'median_ape': apes[len(apes) // 2],
            'bias': rels[len(rels) // 2],
            'coverage': sum(v[2] for v in vals) / len(vals),
            'median_width': widths[len(widths) // 2],
        }
    return report
