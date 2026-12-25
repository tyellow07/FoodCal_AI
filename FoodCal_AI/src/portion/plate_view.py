"""The side photo's camera read off the plate or a bowl: the student card may be anywhere, and dishes may hide each other.

The card gives the camera's angle only when it lies flat on the table, and a height is read up from a dish's front edge,
which on a plate with several dishes is mostly hidden by the dish before it (multi_view.front_hidden). The plate solves
both. The top photo shows how large it is, with the card as the ruler, and where each dish lies on it. plate_rim.py
traces the rim in both photos; where it cannot, Gemini's rough box has to do. When the side photo shows the same plate:

1. Camera. The rim is round (or oval), so its box in the side photo tells where the camera was: its width gives the
   distance, its height against its width the elevation, its place in the photo the direction. The places of the dishes
   add how far the plate is turned between the photos. Everything is fitted together by least squares (fit_camera), so
   a half-hidden dish or a box that is a little off cannot spoil it. When the photo cuts off the near side of the rim,
   the dishes' front edges give the elevation instead; the fit also says when that is too little to go by.
2. Dishes. With the camera known, so is the place of every dish's front edge in the side photo, hidden or not. Only
   the top edge is still read from the photo; multi_view.py turns the two into a height.

A bowl or a cup needs no plate: its own rim is round too, and the top photo shows how wide it is (bowl_view).

A card held upright in the hand is no ruler for the dishes. Hands tilt it towards the phone (by 7 and 35 degrees in two
photos of one meal), and it is nearer to the phone than the food, which it would make 8-38 % too thin.

Assumed, because no photo shows it: how deep the plate is (WELL_CM), and the lens when the photo does not say which one
took it. Checked on simulated plates whose dishes hide each other (src/evaluation/plate_sim.py); no weighed meal has
confirmed it yet (docs/multi_view_volume_v0.md, section 8).
"""
from functools import lru_cache
import math

import numpy as np

from .multi_view import BOWL_BASE_RATIO, CUP_BASE_RATIO, ELEVATION_LIMITS_DEG, PHONE_FOCAL, TOP_CAMERA_CM
from .rough_volume import cm_per_px

WELL_CM = 1.5              # from the rim down to where the food lies: dinner and canteen plates are 1-2 cm deep
CUT_MARGIN = 0.004         # a box this close to the photo's edge (share of its size) is cut off by it
CUT_MARGIN_ABOVE = 0.04    # so is Gemini's box of a plate from above, whose edge it puts up to this far inside
ROUND_TOLERANCE = 0.08     # width and height of the rim this close from above: a round plate
# Expected errors, as a share of the plate's width in the side photo; far larger ones lose their weight in the fit.
RIM_SD, PLACE_SD, FRONT_SD = 0.012, 0.035, 0.03  # an edge of the rim, a dish's middle sideways, its front edge
TURN_SD_DEG, TURN_CAP = 20.0, 6.0    # both photos are mostly taken from one seat, but a phone held flat over the plate
                                     # may save the top photo a quarter turn off, so other turns cost only so much
LENS_SD, KNOWN_LENS_SD = 0.3, 0.1    # log of the focal length: assumed (people zoom in), or noted by the camera
CUT_ELEVATION_DEG = (28.0, 10.0)     # a rim cut off by the photo leaves the elevation open: a usual one, and how loosely
MISFIT_LIMIT = (6.0, 2.5)            # more than this much, plus this much per dish: the camera cannot be right
COVERED = 0.6                        # a box that takes in another dish spans at least this much of its width
UNSURE_LIMIT_DEG = 5.0               # an elevation the fit cannot tell better than this: too much of the plate is cut off
_ANGLES = np.linspace(0, 2 * math.pi, 64, endpoint=False)
_STEPS = np.array([0.01, 0.01, 0.01, 0.0005, 0.002, 0.002])  # of the parameters, for the slopes
_LONGEST = np.array([6.0, 6.0, 6.0, 0.25, 0.3, 0.2])         # change of the parameters in one round


def _turned(x, y, turn):
    return x * np.cos(turn) - y * np.sin(turn), x * np.sin(turn) + y * np.cos(turn)


def _see(x, y, z, camera, focal, size):
    """(across, down, distance along the lens axis) of points in the side photo: px, px, cm.

    x to the right, y away and z up, in cm from the middle of the rim. camera: its x, y, z, how far it looks down (rad),
    the turn of the plate between the photos (rad) and the log of the lens against `focal`.
    """
    cos, sin = math.cos(camera[3]), math.sin(camera[3])
    dx, dy, dz = x - camera[0], y - camera[1], z - camera[2]
    depth = np.maximum(dy * cos - dz * sin, 1.0)
    f = focal * math.exp(camera[5])
    return size[0] / 2 + f * dx / depth, size[1] / 2 - f * (dy * sin + dz * cos) / depth, depth


def _half_depth(half_width, half_height, turn):
    """Half of a dish's (elliptic) footprint along the view, from its half extents in the top photo."""
    return np.hypot(half_width * np.sin(turn), half_height * np.cos(turn))


def _places(dishes, turn):
    """(x, y, half depth) of the dishes on the plate as the side camera meets them."""
    x, y = _turned(dishes[:, 0], dishes[:, 1], turn)
    return x, y, _half_depth(dishes[:, 2], dishes[:, 3], turn)


def fit_camera(rim_px, whole, half_axes, dishes, size, focal, lens_sd=LENS_SD):
    """(camera as in _see, misfit, how sure its elevation is as a standard deviation in degrees) of the side photo.

    rim_px: the box of the plate's rim; whole: for each of its edges, whether it is really the rim's (not the photo's).
    half_axes: half the rim's width and height in the top photo, cm. dishes: one row each, from the top photo x, y, half
    width and half height in cm, from the side photo the middle and the front edge in px (nan: not to be used).
    focal: the lens in px, lens_sd: how sure that is. The misfit is about 1 per measurement for a good fit.
    """
    rim_px, dishes = np.array(rim_px, float), np.array(dishes, float).reshape(-1, 6)
    width, middles, fronts = rim_px[2] - rim_px[0], dishes[:, 4], dishes[:, 5]
    placed, shown = np.isfinite(middles), np.isfinite(fronts)
    rim_cos, rim_sin = half_axes[0] * np.cos(_ANGLES), half_axes[1] * np.sin(_ANGLES)
    is_round = abs(half_axes[0] - half_axes[1]) < 1e-9

    def measured(camera, limit=2.0):
        def soft(error):  # an error of many standard deviations is a mistake, not a measurement
            return error / np.sqrt(1 + (error / limit) ** 2)

        # A round rim is rotationally invariant; turning the 64-gon injects discretization noise into d(rim)/d(turn).
        x, y = (rim_cos, rim_sin) if is_round else _turned(rim_cos, rim_sin, camera[4])
        u, v, _ = _see(x, y, 0.0, camera, focal, size)
        rim = (np.array([u.min(), v.min(), u.max(), v.max()]) - rim_px)[whole] / (RIM_SD * width)
        x, y, half = _places(dishes, camera[4])
        across, _, _ = _see(x, y, 1.0 - WELL_CM, camera, focal, size)
        _, front, _ = _see(x, y - half, -WELL_CM, camera, focal, size)
        return np.concatenate([soft(rim), soft((across - middles)[placed] / (PLACE_SD * width)),
                               soft((front - fronts)[shown] / (FRONT_SD * width))])

    def residuals(camera, limit=2.0):
        assumed = [camera[5] / lens_sd]
        if not whole.all():
            assumed.append((_elevation(camera) - CUT_ELEVATION_DEG[0]) / CUT_ELEVATION_DEG[1])
        return np.concatenate([measured(camera, limit), assumed])

    def turn_cost(turn):
        return np.minimum((np.degrees(np.arctan2(np.sin(turn), np.cos(turn))) / TURN_SD_DEG) ** 2, TURN_CAP)

    best = None
    for camera in _starts(rim_px, whole, half_axes, dishes, focal, size, turn_cost):
        # first with every measurement pulling: far from the solution nearly all of them look like mistakes
        camera = _refine(residuals, _refine(lambda c: residuals(c, 20.0), camera, 6))
        r = residuals(camera)
        cost = r @ r + turn_cost(camera[4])
        if best is None or cost < best[0]:
            best = cost, camera
    camera, r = best[1], measured(best[1])
    slopes = _slopes(residuals, camera, residuals(camera))
    tilt = _slopes(lambda c: np.array([_elevation(c)]), camera, _elevation(camera))[0]
    spread = np.linalg.solve(slopes.T @ slopes + np.diag(np.full(6, 1e-9)), tilt)
    return camera, float(r @ r), math.sqrt(max(0.0, float(tilt @ spread)))


def _starts(rim_px, whole, half_axes, dishes, focal, size, turn_cost):
    """First guesses: the camera from the rim alone, at the two turns that place the dishes best."""
    turns = np.radians(np.arange(-180, 180, 5))
    (placed, shown), (middles, fronts) = np.isfinite(dishes[:, 4:]).T, np.nan_to_num(dishes[:, 4:]).T
    width = rim_px[2] - rim_px[0]
    for longer in ((1.0,) if whole.all() else (1.0, 1.15, 1.35)):  # how much of a cut-off rim may be missing
        x0, y0, x1, y1 = rim_px
        if not whole[3]:
            y1 = y0 + (y1 - y0) * longer
        elif not whole[1]:
            y0 = y1 - (y1 - y0) * longer
        elevation = math.asin(min(0.95, max(0.12, (y1 - y0) * half_axes[0] / (width * half_axes[1]))))
        distance = focal * 2 * half_axes[0] / width
        across, down = (x0 + x1) / 2 - size[0] / 2, (y0 + y1) / 2 - size[1] / 2
        start = np.array([-across * distance / focal, -distance * math.cos(elevation), distance * math.sin(elevation),
                          elevation - math.atan(down / focal), 0.0, 0.0])
        x, y = _turned(dishes[:, 0][None], dishes[:, 1][None], turns[:, None])
        half = _half_depth(dishes[:, 2][None], dishes[:, 3][None], turns[:, None])
        u, _, _ = _see(x, y, 1.0 - WELL_CM, start, focal, size)
        _, v, _ = _see(x, y - half, -WELL_CM, start, focal, size)
        cost = (np.where(placed, np.minimum(((u - middles) / (PLACE_SD * width)) ** 2, 9), 0).sum(1) +
                np.where(shown, np.minimum(((v - fronts) / (FRONT_SD * width)) ** 2, 9), 0).sum(1) + turn_cost(turns))
        first = int(cost.argmin())
        far = np.abs(np.remainder(turns - turns[first] + math.pi, 2 * math.pi) - math.pi) > 0.5
        for index in (first, int(np.where(far, cost, np.inf).argmin())):
            guess = start.copy()
            guess[4] = turns[index]
            yield guess


def _slopes(function, camera, value):
    """How a function of the camera changes with each of its parameters; value: the function there."""
    return np.stack([(function(camera + step) - value) / step.max() for step in np.diag(_STEPS)], 1)


def _refine(residuals, camera, rounds=12):
    """Levenberg-Marquardt: the camera near the guess with the smallest sum of squares."""
    r, damping = residuals(camera), 1e-3
    for _ in range(rounds):
        slopes = _slopes(residuals, camera, r)
        normal = slopes.T @ slopes
        change = -np.linalg.solve(normal + np.diag(np.diag(normal) * damping + 1e-9), slopes.T @ r)
        moved = camera + np.clip(change, -_LONGEST, _LONGEST)
        r_moved = residuals(moved)
        gain = r @ r - r_moved @ r_moved
        if gain > 0:
            camera, r, damping = moved, r_moved, damping / 4
            if gain < 1e-3 * (1 + r @ r):
                break
        else:
            damping *= 6
            if damping > 1e4:
                break
    return camera


def _elevation(camera):
    """Degrees above the plate's rim at which the camera stands, seen from the plate's middle."""
    return math.degrees(math.atan2(camera[2], math.hypot(camera[0], camera[1])))


def _whole(box, size, margin=CUT_MARGIN):
    """For each edge of a box (left, top, right, bottom): True when the photo does not cut it off."""
    return np.array([box[0] > margin * size[0], box[1] > margin * size[1],
                     box[2] < (1 - margin) * size[0], box[3] < (1 - margin) * size[1]])


def _rim_from_above(box, size, traced):
    """(middle x, middle y, half width, half height) of the rim in the top photo, px.

    A plate about as wide as high is round; so is, for want of anything better, one the photo cuts off, whose larger
    side is then the diameter. A traced rim goes on beyond the photo's edge and is never cut off.
    """
    width, height = box[2] - box[0], box[3] - box[1]
    whole = np.ones(4, bool) if traced else _whole(box, size, CUT_MARGIN_ABOVE)
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    if whole.all():
        if abs(width - height) < ROUND_TOLERANCE * max(width, height):
            width = height = (width + height) / 2
        return x, y, width / 2, height / 2
    radius = max(width, height) / 2
    if whole[0] != whole[2]:  # the middle, counted from the edge that is there
        x = box[0] + radius if whole[0] else box[2] - radius
    if whole[1] != whole[3]:
        y = box[1] + radius if whole[1] else box[3] - radius
    return x, y, radius, radius


def plate_views(top, side):
    """Camera and dishes of a side photo that shows the same plate as the top photo.

    top: {'plate': the rim's box, 'traced': whether plate_rim.py found it, 'size': (width, height) of the photo, 'card':
    the card's outline or box, 'dishes': {id: box}}, side: {'plate', 'traced', 'size', 'lens': focal length / long side
    or None, 'dishes': {id: box}, 'hidden': ids whose front edge cannot be seen}. The dishes are those that lie on the
    plate. Boxes are [x0, y0, x1, y1] in px of their photo.

    {'elevation_deg', 'plate_cm', 'turn_deg', 'dishes': {id: view}}, for the dishes in both photos. A view is what
    multi_view.side_view_geometry gives, for the place of that dish ('cm_per_px', 'elevation_deg'), and more:
    'front_px' the height in the photo of its front edge on the plate, 'depth_cm' its extent along the view (low, high),
    'camera_cm' its distance from the camera and 'mixed' whether its box takes in a dish behind it (_mixed).
    Raises ValueError: side_plate_missing, side_plate_cut, side_photo_angle_out_of_range, or side_photos_differ when the
    dishes do not lie on the plate the way the top photo shows it.
    """
    ids = tuple(key for key in top['dishes'] if key in side['dishes'])
    if not top.get('plate') or not side.get('plate') or not ids:
        raise ValueError('side_plate_missing')
    rows = tuple((*top['dishes'][key], *side['dishes'][key], key in side.get('hidden', ())) for key in ids)
    rows += tuple((*box, *[math.nan] * 4, True) for key, box in top['dishes'].items() if key not in side['dishes'])
    return _plate_views(tuple(top['plate']), bool(top.get('traced')), tuple(top['size']), float(cm_per_px(top['card'])),
                        tuple(side['plate']), bool(side.get('traced')), tuple(side['size']), side.get('lens'),
                        ids, rows)


@lru_cache(maxsize=64)  # the page asks again on every click
def _plate_views(plate_top, traced_top, size_top, scale, plate_side, traced_side, size_side, lens, ids, rows):
    whole = np.ones(4, bool) if traced_side else _whole(plate_side, size_side)
    if not (whole[0] and whole[2]) or not (whole[1] or whole[3]):  # without its width, nothing gives the distance
        raise ValueError('side_plate_cut')
    x, y, half_width, half_height = _rim_from_above(plate_top, size_top, traced_top)
    rows = np.array(rows, float)  # the dishes in both photos, then those that Gemini did not find in the side photo
    above, beside = rows[:, :4], rows[:, 4:8]
    hidden = (rows[:, 8] > 0) | (beside[:, 3] >= size_side[1] * (1 - CUT_MARGIN))
    dishes = np.stack([((above[:, 0] + above[:, 2]) / 2 - x) * scale, (y - (above[:, 1] + above[:, 3]) / 2) * scale,
                       (above[:, 2] - above[:, 0]) / 2 * scale, (above[:, 3] - above[:, 1]) / 2 * scale,
                       (beside[:, 0] + beside[:, 2]) / 2, np.where(hidden, np.nan, beside[:, 3])], 1)
    focal = (lens or PHONE_FOCAL) * max(size_side)
    camera, misfit, unsure = fit_camera(plate_side, whole, (half_width * scale, half_height * scale),
                                        dishes[:len(ids)], size_side, focal, KNOWN_LENS_SD if lens else LENS_SD)
    if misfit > MISFIT_LIMIT[0] + MISFIT_LIMIT[1] * len(ids):  # then the camera means nothing either
        raise ValueError('side_photos_differ')
    elevation = _elevation(camera)
    if not ELEVATION_LIMITS_DEG[0] <= elevation <= ELEVATION_LIMITS_DEG[1]:
        raise ValueError('side_photo_angle_out_of_range')
    if unsure > UNSURE_LIMIT_DEG:
        raise ValueError('side_plate_cut')
    mixed = _mixed(dishes, beside, camera, focal, size_side)
    across, away, half = _places(dishes, camera[4])
    _, _, depth = _see(across, away, -WELL_CM, camera, focal, size_side)
    _, front, _ = _see(across, away - half, -WELL_CM, camera, focal, size_side)
    cm_per_px = depth / (focal * math.exp(camera[5]))
    distance = np.sqrt((across - camera[0]) ** 2 + (away - camera[1]) ** 2 + (camera[2] + WELL_CM) ** 2)
    views = {key: {'cm_per_px': float(cm_per_px[i]), 'front_px': float(front[i]), 'camera_cm': float(distance[i]),
                   'elevation_deg': math.degrees(math.asin(min(1.0, (camera[2] + WELL_CM) / distance[i]))),
                   'depth_cm': (float(1.8 * half[i]), float(2.2 * half[i])), 'mixed': bool(mixed[i])}
             for i, key in enumerate(ids)}
    return {'elevation_deg': elevation, 'plate_cm': 2 * max(half_width, half_height) * scale, 'dishes': views,
            'turn_deg': math.degrees(math.remainder(camera[4], 2 * math.pi))}


def _mixed(dishes, beside, camera, focal, size):
    """For each dish: whether its box in the side photo takes in a dish behind it that was not found there.

    Gemini sometimes boxes two foods that look alike as one, which makes the one in front look much too thick. Such a
    box spans most of the missing dish and reaches up over its whole place on the plate; when several do, it is the one
    that reaches farthest above its own place.
    """
    across, away, half = _places(dishes, camera[4])
    half_width = _half_depth(dishes[:, 3], dishes[:, 2], camera[4])
    left, right = (_see(across + side * half_width, away, -WELL_CM, camera, focal, size)[0] for side in (-1, 1))
    _, far_edge, _ = _see(across, away + half, -WELL_CM, camera, focal, size)
    mixed = np.zeros(len(dishes), bool)
    for other in np.flatnonzero(np.isnan(beside[:, 0])):
        shared = np.minimum(beside[:, 2], right[other]) - np.maximum(beside[:, 0], left[other])
        takes_in = (away[other] > away) & (beside[:, 1] < far_edge[other]) & (
            shared > COVERED * (right[other] - left[other]))
        if takes_in.any():
            mixed[np.where(takes_in, far_edge - beside[:, 1], -np.inf).argmax()] = True
    return mixed


def bowl_view(rim_cm, rim_px, bowl_px, size, lens=None, cup=False):
    """Where the side camera stood, read off the rim of a bowl or a cup: for multi_view.multi_view_volume, in the place of
    side_view_geometry of a flat card.

    rim_cm: the rim's diameter in the top photo, at the card's scale. rim_px, bowl_px: the boxes of the rim and of the
    whole bowl in the side photo, size, lens: as in plate_views. The rim's box gives the distance and the elevation as
    the plate's does. The top photo shows the rim too large, because it stands above the table by the bowl's height,
    which the side photo gives; so both are solved for in turn.
    Raises ValueError: side_container_box_missing when the photo cuts the bowl off, side_bowl_not_measurable.
    """
    if not (_whole(rim_px, size).all() and _whole(bowl_px, size).all()):
        raise ValueError('side_container_box_missing')
    focal, width = (lens or PHONE_FOCAL) * max(size), rim_px[2] - rim_px[0]
    sin, height = (rim_px[3] - rim_px[1]) / width, 0.0
    if sin >= math.sin(math.radians(ELEVATION_LIMITS_DEG[1])):
        raise ValueError('side_bowl_not_measurable')
    cos, foot = math.sqrt(1 - sin * sin), sum(CUP_BASE_RATIO if cup else BOWL_BASE_RATIO) / 2
    for _ in range(4):
        radius = rim_cm / 2 * max(0.3, 1 - height / TOP_CAMERA_CM[1])
        distance = 2 * radius * focal / width  # to the middle of the rim
        below = bowl_px[3] - rim_px[1] - focal * radius * sin / (distance + radius * cos)  # from there to the foot, px
        height = (below * (distance - radius * foot * cos) - focal * radius * foot * sin) / (focal * cos - below * sin)
        if height <= 0:
            raise ValueError('side_bowl_not_measurable')
    up, away = distance * sin + height, distance * cos  # from the table under the bowl
    elevation, distance = math.degrees(math.atan2(up, away)), math.hypot(up, away)
    # Rim elevation (< ELEVATION_LIMITS_DEG[1]) is checked above; adding bowl height shifts table-level elevation up
    # by ~5-10 deg when the phone is close, so allow that shift rather than refusing valid 40-48 deg side photos.
    if not ELEVATION_LIMITS_DEG[0] <= elevation <= ELEVATION_LIMITS_DEG[1] + 10.0:
        raise ValueError('side_bowl_not_measurable')
    return {'cm_per_px': distance / focal, 'elevation_deg': elevation, 'camera_cm': distance}
