"""Food height and volume from a second photo taken from the side, on top of the top-down rough volume.

One top-down photo gives each dish's footprint (student card as the ruler) but not how thick it is, so the
single-photo method (rough_volume.py) assumes a thickness per food. A second photo from about 30 degrees above the
table measures it instead (docs/multi_view_volume_v0.md). Where that camera stood is read off the plate or the rim of
a bowl (plate_view.py), and only without either off the card, which then has to lie flat on the table:

1. Card -> camera angle and scale. Locally the table projects affinely: a table direction (X across, Y away) lands
   at ((X + k Y) / s, -Y sin t / s) in the photo, with s the cm per pixel at the card, t the camera's elevation and
   k the lean perspective gives depth lines away from the photo's middle. The card's two edges (8.56 and 5.398 cm,
   turned by any p) give four equations for s, t, p and k, solved exactly (side_view_geometry).
2. Plate dishes are modelled as z = h (1 - r^p) over their footprint (p = 2 a paraboloid heap, larger p a
   flatter-topped slab). For a phone 30-55 cm away (perspective included; the focal length cancels with the card's
   scale), the peak height h is searched for that makes the dish span as many pixels as its box in the side photo.
   Volume = footprint area (top photo: box x fill) x h x p / (p + 2), the mean height for that p. On a plate a thin
   food is not much thicker than the photo can tell, so what is usual for it counts too (_with_usual).
3. Bowl dishes. The bowl's extent in the side photo gives its height, and with it the depth. Looking down into the
   bowl, the far edge of the food surface shows how far below the rim the food sits (or a heap rises above it), so
   the fill level is measured too. The rim, read larger in the top photo because it stands above the table, is
   corrected with the measured height.

Every input carries a tolerance (box edges, card scale, camera angle and distance, footprint depth, shape); the
result is the interval over all of them, and the middle value is the estimate from the central values. On synthetic
scenes (src/evaluation/multi_view_sim.py) this is checked against known true volumes; nothing here was fitted to
weighed food, so results stay rough (粗估) with coverage_validated = False, and the strict photo_energy_estimate path
is not touched.
"""
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from itertools import product
import math

import numpy as np

from .rough_volume import BOWL_FILL, CUP_FILL, FOOD_TEMPLATES, PLATE_FILL, _box, cm_per_px, template_for

D = Decimal
CARD_LONG_CM, CARD_SHORT_CM = 8.56, 5.398
ELEVATION_LIMITS_DEG = (12.0, 50.0)  # flatter: the card is a sliver; steeper: height barely shows (or a top view)
ANGLE_TOLERANCE_DEG = 2.0
PHONE_FOCAL = 0.75                   # focal length / long side of the photo: a phone's main camera (26 mm equivalent)
ANGLE_MISFIT = 0.15                  # what an impossible camera angle costs a reading in marked_card_geometry
SCALE_TOLERANCE = 0.04               # the card and the dish are not exactly the same distance from the camera
BOX_TOLERANCE = (0.03, 4.0)          # side-photo box edges: +-3% of the box height, at least +-4 px
HIDDEN_SHARE = 0.3                   # of a dish's width: more than this behind nearer dishes hides its front edge
FRONT_CM = 0.8                       # how well the plate gives a dish's front edge: its depth, and the dish's place on it
AREA_TOLERANCE = 0.1                 # box and card scale of the top photo, for the area of a dish on the plate
# Plate dishes are modelled as z = h (1 - r^p) over their footprint: p = 2 is a paraboloid heap (mean height h / 2),
# larger p a flatter-topped slab with rounded edges (mean height h p / (p + 2)). (low, nominal, high) per profile.
PROFILE_POWER = {'mound': (1.6, 2.0, 2.6), 'slab': (3.0, 5.0, 10.0), 'generic': (1.6, 3.0, 10.0)}
SLAB_FOODS = frozenset({'Over-easy egg', 'visible_fried_egg', 'deep-fried_chicken_cutlets', 'egg_pancake_roll'})
BOWL_BASE_RATIO = (0.50, 0.78)       # foot (base) diameter / rim diameter (ceramic bowls ~0.50-0.65, flat-bottom takeout/microwave bowls ~0.65-0.78)
BOWL_BOTTOM_CM = (0.3, 0.8)          # outer height minus inner depth
ROUNDED_BOWL = (0.85, 1.0)           # a rounded bowl holds less than the straight-walled frustum of the same size
CUP_BASE_RATIO = (0.42, 0.57)        # straight-walled drink cup: a frustum holding 0.53-0.63 of its cylinder, as
                                     # in the cup makers' tables (rough_volume.CUP_TAPER); no rounding factor
HEAP_FACTOR = (0.5, 0.65)            # heap above a bowl rim: paraboloid-like cap over the rim circle
CAMERA_DISTANCE_CM = (30.0, 42.0, 55.0)  # phone held at arm's length: low, nominal, high (perspective)
SAMPLES = 41                         # points along a silhouette when searching for its top
TOP_CAMERA_CM = (30.0, 40.0, 50.0)   # phone height above the table in the top photo


def _mid(pair):
    return (pair[0] + pair[1]) / 2


def _interval3(low, mid, high, step):
    low, high = sorted((max(0.0, low), max(0.0, high)))  # a fruit almost touching the camera is smaller when taller
    mid = min(max(mid, low), high)
    return {'low': D(str(low)).quantize(step, rounding=ROUND_FLOOR), 'mid': D(str(mid)).quantize(step),
            'high': D(str(high)).quantize(step, rounding=ROUND_CEILING)}


def _points(card):
    if isinstance(card, (list, tuple)) and len(card) == 4 and all(isinstance(p, (list, tuple)) and len(p) == 2
                                                                  for p in card):
        try:
            return [(float(x), float(y)) for x, y in card]
        except (TypeError, ValueError):
            raise ValueError('invalid_side_card') from None
    return None


def _flat_card(points):
    """(cm per px, camera elevation, turn) of a card lying flat, from its corners in card order; angles in degrees.

    Locally the table projects affinely: a table direction (X across, Y away) lands at ((X + k Y) / s, -Y sin t / s)
    in the photo (image y down), where k is the lean that perspective gives depth lines away from the photo's middle.
    With the card turned by p, its long edge (8.56 cm) and short edge (5.398 cm, far side to near side), divided by
    their lengths, land at
        (a, b) = (cos p + k sin p, -sin p sin t) / s      (c, d) = (sin p - k cos p, cos p sin t) / s
    four equations for s, t, p and k:  tan p = -b / d,  1 / s = a cos p + c sin p,  sin t = s |(b, d)|. They hold
    whichever way the card lies, also with a short side or its top edge towards the camera (d is then 0 or negative).
    A turn and a lean are told apart, so an off-centre card does not bias the scale.
    """
    tl, tr, br, bl = points
    a, b = ((tr[i] - tl[i] + br[i] - bl[i]) / 2 / CARD_LONG_CM for i in (0, 1))
    c, d = ((bl[i] - tl[i] + br[i] - tr[i]) / 2 / CARD_SHORT_CM for i in (0, 1))
    turn = math.atan2(-b, d)
    inverse_scale = a * math.cos(turn) + c * math.sin(turn)
    if inverse_scale <= 0:  # mirrored, or not an outline at all
        raise ValueError('invalid_side_card')
    scale = 1 / inverse_scale
    elevation = math.asin(min(1.0, scale * math.hypot(b, d)))
    return scale, math.degrees(elevation), math.degrees(turn)


def side_view_geometry(card):
    """{'cm_per_px', 'elevation_deg', 'azimuth_deg', 'card_source'} from the card in the side photo.

    card: the outline [[x, y]] * 4 in card order (TL, TR, BR, BL: TL->TR is a long edge, as the card finder returns
    it), or an axis-aligned box [x0, y0, x1, y1] drawn by hand, in which case the long side is assumed to face the
    camera. Raises ValueError('side_photo_angle_out_of_range') outside ELEVATION_LIMITS_DEG; a card held up or leaning
    ends there too, because the angle can only be read off a card that lies flat on the table.
    """
    points, source = _points(card), 'outline'
    if points is None:
        try:
            width, height = (float(v) for v in _box(card, 'invalid_side_card'))
        except ValueError:
            raise ValueError('invalid_side_card') from None
        points, source = [(0.0, 0.0), (width, 0.0), (width, height), (0.0, height)], 'box'
    scale, elevation, turn = _flat_card(points)
    if not ELEVATION_LIMITS_DEG[0] <= elevation <= ELEVATION_LIMITS_DEG[1]:
        raise ValueError('side_photo_angle_out_of_range')
    return {'cm_per_px': scale, 'elevation_deg': elevation, 'azimuth_deg': turn, 'card_source': source}


def _perspective_misfit(card, size):
    """0 when four corners are a photo of a card with its long side first; larger the less they can be one.

    The part of the card farther away looks smaller. So the map from the card (cm) to the photo, seen through a
    phone's main camera, has to turn the card's two directions into two equally long ones at right angles; taken the
    wrong way round, the card would have to lie at another angle, and the far side would be smaller than it is.
    """
    focal, rows, seen = PHONE_FOCAL * max(size), [], []
    outline = ((0, 0), (CARD_LONG_CM, 0), (CARD_LONG_CM, CARD_SHORT_CM), (0, CARD_SHORT_CM))
    for (u, v), corner in zip(outline, card):
        x, y = ((corner[i] - size[i] / 2) / focal for i in (0, 1))
        rows += [[u, v, 1, 0, 0, 0, -u * x, -v * x], [0, 0, 0, u, v, 1, -u * y, -v * y]]
        seen += [x, y]
    try:
        m = np.linalg.solve(np.array(rows, float), np.array(seen, float))
    except np.linalg.LinAlgError:
        raise ValueError('invalid_side_card') from None
    along, across = m[[0, 3, 6]], m[[1, 4, 7]]
    lengths = np.linalg.norm(along), np.linalg.norm(across)
    return math.hypot(math.log(lengths[0] / lengths[1]), along @ across / (lengths[0] * lengths[1]))


def marked_card_geometry(card, size):
    """side_view_geometry for four corners marked by hand, which do not say which side of the card is the long one.

    card: the corners clockwise; size: (width, height) of the photo they were marked on. Both readings are tried and
    the one that fits the perspective is taken, so a card held up is not mistaken for one lying the other way round.
    The clicks are a few pixels off, hence a reading with an impossible camera angle has to fit clearly better.
    """
    points = _points(card)
    if points is None:
        raise ValueError('invalid_side_card')

    def misfit(reading):
        possible = ELEVATION_LIMITS_DEG[0] <= _flat_card(reading)[1] <= ELEVATION_LIMITS_DEG[1]
        return _perspective_misfit(reading, size) + (0 if possible else ANGLE_MISFIT)

    return side_view_geometry(min((points, [*points[1:], points[0]]), key=misfit))


def _side_box(box):
    try:
        width, height = (float(v) for v in _box(box, 'invalid_side_box'))
    except ValueError:
        raise ValueError('invalid_side_box') from None
    return width, height


def _distances(geometry):
    """(low, nominal, high) distance of the camera from the dish, cm: known when the plate gave it (plate_view.py)."""
    known = geometry.get('camera_cm')
    return CAMERA_DISTANCE_CM if known is None else (known * 0.8, known, known * 1.25)


def _extent(side_box_px, view):
    """(px, tolerance) from where a dish starts on the plate up to its top in the side photo, whatever hides its front.
    A box that ends clearly below that start shows something else."""
    _, height = _side_box(side_box_px)
    extent, spread = view['front_px'] - float(side_box_px[1]), math.hypot(_spread_px(height), FRONT_CM / view['cm_per_px'])
    if extent < -spread:
        raise ValueError('side_height_not_measurable')
    return max(0.0, extent), spread


def front_hidden(box, others):
    """True when nearer dishes hide the front edge of this one in the side photo.

    Heights are measured up from the front edge. Behind another dish only the top shows, and what is left would pass
    for a much lower dish. The nearer a dish is, the lower it reaches in the photo. box, others: [x0, y0, x1, y1].
    """
    nearer = [o for o in others if o[3] > box[3] > o[1]]
    covered = sum(max(0.0, min(box[2], o[2]) - max(box[0], o[0])) for o in nearer)
    return covered > HIDDEN_SHARE * max(0.0, box[2] - box[0])


def _spread_px(value):
    return max(BOX_TOLERANCE[0] * value, BOX_TOLERANCE[1])


def _scales(geometry):
    return geometry['cm_per_px'] * (1 - SCALE_TOLERANCE), geometry['cm_per_px'] * (1 + SCALE_TOLERANCE)


def _angles(geometry):
    return (math.radians(max(1.0, geometry['elevation_deg'] - ANGLE_TOLERANCE_DEG)),
            math.radians(min(89.0, geometry['elevation_deg'] + ANGLE_TOLERANCE_DEG)))


def footprint_depth(top_width_cm, top_height_cm, side_across_cm):
    """(low, high) footprint extent along the side camera's viewing direction.

    The top photo gives the two footprint extents but not which one points at the side camera; the dish's width in
    the side photo (across the view) tells: the depth is the other one. Round-ish dishes use the mean.
    """
    big, small = max(top_width_cm, top_height_cm), min(top_width_cm, top_height_cm)
    if big - small <= 0.15 * big:
        mid = (big + small) / 2
        spread = (big - small) / 2 + 0.05 * mid
    else:
        width_err = abs(side_across_cm - top_width_cm) / top_width_cm
        height_err = abs(side_across_cm - top_height_cm) / top_height_cm
        mid = top_height_cm if width_err <= height_err else top_width_cm
        spread = 0.1 * mid
    return max(0.1, mid - spread), mid + spread


def _proj(z, y, t, dist):
    """Height of a point in the side photo, in cm at the scale of the table under the dish (the card's scale).

    The point is y cm further from the camera and z cm above the table point under the dish; the camera is `dist` cm
    away from that point and looks down at it at elevation t. The focal length cancels out because heights are
    read with the card's scale.
    """
    sin_t, cos_t = math.sin(t), math.cos(t)
    return dist * (z * cos_t + y * sin_t) / (dist + y * cos_t - z * sin_t)


def _ys(b):
    return [b * (2 * i / (SAMPLES - 1) - 1) for i in range(SAMPLES)]


def _solve(f, target, low, high, iterations=40):
    """Smallest x in [low, high] with f(x) >= target, for a nondecreasing f (high when even f(high) is lower)."""
    if f(low) >= target:
        return low
    if f(high) < target:
        return high
    for _ in range(iterations):
        mid = (low + high) / 2
        low, high = (mid, high) if f(mid) < target else (low, mid)
    return high


def plate_extent(h, b, power, t, dist):
    """Side-photo height (cm, card scale) of a dish z = h (1 - r^power) whose footprint is 2b deep."""
    top = max(_proj(h * (1 - abs(y / b) ** power), y, t, dist) for y in _ys(b))
    return top - _proj(0.0, -b, t, dist)


def peak_height(extent, depth, t, power, dist):
    """(low, high) peak height of a dish of shape power `power` that spans `extent` cm in the side photo.

    A dish too flat to rise above its own far edge in this view could be anything from 0 up to the height at which
    its top starts to show above that edge.
    """
    b = depth / 2
    f = lambda h: plate_extent(h, b, power, t, dist)
    flat = f(0.0)
    if extent <= flat + 1e-9:
        return 0.0, _solve(f, flat + 1e-6, 0.0, 2 * b)
    h = _solve(f, extent, 0.0, 2 * extent + 2 * b)
    return h, h


def _off_one_by_one(value, inputs):
    """(low, nominal, high) of value(*nominals) from inputs [(low, nominal, high)] that are off independently: what each
    of them changes on its own, added up as the root of the sum of squares."""
    nominal = [i[1] for i in inputs]
    middle, down, up = value(*nominal), 0.0, 0.0
    for index, (low, _, high) in enumerate(inputs):
        changes = [value(*nominal[:index], end, *nominal[index + 1:]) - middle for end in (low, high)]
        down, up = down + min(0.0, *changes) ** 2, up + max(0.0, *changes) ** 2
    return max(0.0, middle - math.sqrt(down)), middle, middle + math.sqrt(up)


def _around(value, spread):
    return value - spread, value, value + spread


def _view_inputs(side_box_px, view):
    """What a height from the plate's view depends on, each as (low, nominal, high): extent up from the front edge (px),
    cm per px, elevation (rad), extent along the view (cm), distance of the camera (cm)."""
    return [_around(*_extent(side_box_px, view)), _around(view['cm_per_px'], view['cm_per_px'] * SCALE_TOLERANCE),
            tuple(math.radians(a) for a in _around(view['elevation_deg'], ANGLE_TOLERANCE_DEG)),
            (view['depth_cm'][0], _mid(view['depth_cm']), view['depth_cm'][1]), _distances(view)]


def _with_usual(measured, usual):
    """(low, nominal, high) average thickness of a thin food, cm: the measured one and what is usual for it, (low, high),
    each counting by how sure it is, one over the square of half its range.

    The side photo tells a thickness to about half a centimetre, which is much for an egg or a slice of meat, and one
    that leans on its neighbour looks as high as that. A heap needs no such help and is taken as measured. The range
    takes in what the photo shows, which is right when the food is not a usual one.
    """
    low, high = (float(v) for v in usual)
    sure = [(max(spread, 1e-6) / 2) ** -2 for spread in (measured[2] - measured[0], high - low)]
    middle, spread = (sure[0] * measured[1] + sure[1] * math.sqrt(low * high)) / sum(sure), sum(sure) ** -0.5
    return max(0.0, min(middle - spread, measured[1])), middle, max(middle + spread, measured[1])


def view_estimate(side_box_px, view, profile, area_cm2, usual_cm):
    """plate_estimate for a dish whose place on the plate is known (plate_view.py), hidden front edge or not.

    Its errors have nothing to do with each other, so they are not all taken at their worst at once.
    usual_cm: the food's usual average thickness (rough_volume.template_for), for a thin one.
    """
    def height(extent, scale, elevation, depth, distance, power):
        return _mid(peak_height(max(0.0, extent) * scale, depth, elevation, power, distance))

    def thickness(*inputs):  # on average over the footprint
        return height(*inputs) * inputs[-1] / (inputs[-1] + 2)

    inputs = [*_view_inputs(side_box_px, view), PROFILE_POWER[profile]]
    heights, average = _off_one_by_one(height, inputs), _off_one_by_one(thickness, inputs)
    if heights[2] <= 0.2:
        raise ValueError('side_height_not_measurable')
    if profile == 'slab':
        average, power = _with_usual(average, usual_cm), PROFILE_POWER[profile][1]
        heights = tuple(v * (power + 2) / power for v in average)
    fill = float(PLATE_FILL[0]), float(_mid(PLATE_FILL)), float(PLATE_FILL[1])
    return heights, _off_one_by_one(lambda *factors: math.prod(factors),
                                    [average, _around(area_cm2, area_cm2 * AREA_TOLERANCE), fill])


def plate_estimate(side_box_px, geometry, depth_cm, profile, area_cm2):
    """((low, nominal, high) peak height cm, (low, nominal, high) volume mL) for a plate dish.

    The shape power p sets both how the silhouette reads (heap or slab) and the mean height over the footprint,
    h p / (p + 2), so the two are never guessed independently.
    """
    _, extent_px = _side_box(side_box_px)
    spread = _spread_px(extent_px)
    powers = PROFILE_POWER[profile]
    heights, volumes = [], []
    for e_px, s, t, depth, power, dist in product((extent_px - spread, extent_px + spread), _scales(geometry),
                                                  _angles(geometry), depth_cm, powers,
                                                  (CAMERA_DISTANCE_CM[0], CAMERA_DISTANCE_CM[2])):
        for h in peak_height(e_px * s, depth, t, power, dist):
            heights.append(h)
            volumes.extend(h * area_cm2 * float(fill) * power / (power + 2) for fill in PLATE_FILL)
    power = powers[1]
    h = _mid(peak_height(extent_px * geometry['cm_per_px'], _mid(depth_cm), math.radians(geometry['elevation_deg']),
                         power, CAMERA_DISTANCE_CM[1]))
    if max(heights) <= 0.2:
        raise ValueError('side_height_not_measurable')
    nominal = h * area_cm2 * float(_mid(PLATE_FILL)) * power / (power + 2)
    return (min(heights), h, max(heights)), (min(volumes), nominal, max(volumes))


def frustum_volume(depth_cm, rim_radius, base_radius):
    """mL of a straight-walled bowl from its bottom up to depth_cm (radius grows linearly to rim_radius)."""
    return math.pi * depth_cm / 3 * (base_radius ** 2 + base_radius * rim_radius + rim_radius ** 2)


def _food_rise(q, height, rim_r, base, bottom, t, dist):
    """How far (cm, card scale) the top of the food shows above the bowl's top edge in the side photo.

    q <= 0: the food surface is -q cm below the rim and its far edge shows through the opening; q > 0: a
    paraboloid heap q cm high rises above the rim. Nondecreasing in q.
    """
    rim_top = _proj(height, rim_r, t, dist)
    depth = height - bottom
    if q <= 0:
        z = height + q
        r = rim_r * base + (rim_r - rim_r * base) * (z - bottom) / depth
        return _proj(z, r, t, dist) - rim_top
    top = max(_proj(height + q * (1 - (y / rim_r) ** 2), y, t, dist) for y in _ys(rim_r))
    return max(top, rim_top) - rim_top


def _bowl_food(q, depth, rim_r, base, heap, rounded):
    base_r = rim_r * base
    if q <= 0:
        level = max(0.0, depth + q)
        return frustum_volume(level, base_r + (rim_r - base_r) * level / depth, base_r) * rounded
    return frustum_volume(depth, rim_r, base_r) * rounded + math.pi * rim_r ** 2 * q * heap


def _max_visible_z(y, t, dist):
    """Upper height bound strictly below the camera's perspective projection pole (dist + y cos t) / sin t."""
    sin_t = math.sin(t)
    if sin_t <= 1e-6:
        return 30.0
    return min(30.0, 0.85 * (dist + y * math.cos(t)) / sin_t)


def bowl_volume(rim_cm, side_container_box_px, side_food_box_px, geometry, cup=False, side_rim_box_px=None):
    """((low, nominal, high) food volume mL, (low, nominal, high) inner depth cm) for a bowl dish.

    rim_cm is the rim diameter as read in the top photo with the card's scale. The rim stands H cm above the table,
    closer to the phone than the card, so it looks larger by C / (C - H) for a phone C cm up; once the side photo
    gives H, the rim is corrected (C is not known and spans TOP_CAMERA_CM). The bowl's extent in the side photo gives
    its height; where the top of the food shows relative to the bowl's top edge gives the fill level, or the heap
    above the rim. When side_rim_box_px is given on a bowl with a wide rim lip/flange (where the front lip lifts the
    visible food bottom above rim bottom), the symmetric back-lip offset is removed from the top drop so flanged bowls
    are not mistaken for half-empty ones.

    cup (a drink cup): a tall cup's rim is so high that the top-photo correction is very uncertain, so the rim is
    read from the cup's width in the side photo instead. It is H sin t nearer that camera than the card, so it looks
    larger by dist / (dist - H sin t) for a camera dist cm away (CAMERA_DISTANCE_CM). Cups are straight-walled
    frustums with the cup makers' taper (CUP_BASE_RATIO) instead of the bowl's base ratio and rounding.
    """
    container_w_px, container_px = _side_box(side_container_box_px)
    food_w_px, food_h_px = _side_box(side_food_box_px)
    top_drop = float(side_food_box_px[1]) - float(side_container_box_px[1])
    bot_gap = 0.0
    if not cup and side_rim_box_px is not None and top_drop > 0:
        bot_gap = max(0.0, min(top_drop, float(side_rim_box_px[3]) - float(side_food_box_px[3])))
        # When a wide outer flange narrows visible food width (fw < 0.88 cw) yet food bottom sits near rim bottom,
        # recover the symmetric back-lip vertical projection from the rim ellipse aspect ratio.
        if food_w_px < 0.88 * container_w_px and bot_gap < 0.30 * top_drop:
            sin_rim = (float(side_rim_box_px[3]) - float(side_rim_box_px[1])) / container_w_px
            # Only fall back to camera elevation when rim_box was under-boxed above the food's front edge.
            if float(side_rim_box_px[3]) < float(side_food_box_px[3]):
                sin_rim = max(sin_rim, math.sin(math.radians(geometry['elevation_deg'])))
            lip_est = min(0.10 * container_w_px, (container_w_px - food_w_px) * 0.35) * max(0.2, min(0.85, sin_rim))
            bot_gap = max(bot_gap, min(top_drop, lip_est))
    rise_px = -(top_drop - bot_gap) if top_drop > 0 else -top_drop  # food top above the inner rim edge
    spread = _spread_px(container_px)
    width_spread = _spread_px(container_w_px)
    rim_from_side = cup
    base_ratios, roundings = (CUP_BASE_RATIO, (1.0,)) if cup else (BOWL_BASE_RATIO, ROUNDED_BOWL)
    # Food visibly detected inside an oblique bowl cannot physically lie at the 0% empty floor (occluded by front wall).
    visible_food = food_h_px > 0.15 * container_px

    def solve(e_cm, rise_cm, t, base, bottom, dist, top_camera, rim_seen):
        rim_r = rim_seen / 2
        for _ in range(3):  # the height needs the rim, the rim correction needs the height
            max_h = _max_visible_z(rim_r, t, dist)
            if not rim_from_side:
                max_h = min(max_h, top_camera - 2.0)
            max_h = max(max_h, bottom + 0.2)
            height = _solve(lambda H: _proj(H, rim_r, t, dist) - _proj(0.0, -rim_r * base, t, dist), e_cm,
                            bottom + 0.1, max_h)
            near = (dist - height * math.sin(t)) / dist if rim_from_side else (top_camera - height) / top_camera
            rim_r = rim_seen / 2 * max(0.3, near)
        depth = height - bottom
        f = lambda q: _food_rise(q, height, rim_r, base, bottom, t, dist)
        max_q = min(3 * rim_r, max(0.5, _max_visible_z(0.0, t, dist) - height))
        min_q = -0.75 * depth if visible_food else -depth
        low_q = _solve(f, rise_cm, min_q, max_q)
        high_q = _solve(f, rise_cm + 1e-6, min_q, max_q)  # a heap can hide behind the far rim
        return depth, rim_r, (low_q, high_q)

    s, base = geometry['cm_per_px'], _mid(base_ratios)
    nom_depth, nom_rim_r, (nom_q, _) = solve(container_px * s, rise_px * s, math.radians(geometry['elevation_deg']),
                                             base, _mid(BOWL_BOTTOM_CM), _distances(geometry)[1], TOP_CAMERA_CM[1],
                                             container_w_px * s if rim_from_side else rim_cm)
    nominal = _bowl_food(nom_q, max(nom_depth, 0.6), nom_rim_r, base, _mid(HEAP_FACTOR), sum(roundings) / len(roundings))

    # Reject physically implausible 8-corner extreme combinations where a bowl collapses to a shallow saucer.
    min_depth_floor = max(0.5, min(nom_depth * 0.45, 0.18 * 2.0 * nom_rim_r)) if not cup else 0.5
    widths = (container_w_px - width_spread, container_w_px + width_spread) if rim_from_side else (None,)
    volumes, depths = [], []
    for e_px, s_v, t, b_v, bottom, dist, top_camera, rise, w_px in product(
            (container_px - spread, container_px + spread), _scales(geometry), _angles(geometry), base_ratios,
            BOWL_BOTTOM_CM, _distances(geometry)[::2], (TOP_CAMERA_CM[0], TOP_CAMERA_CM[2]),
            (rise_px - spread, rise_px + spread), widths):
        rim_seen = w_px * s_v if rim_from_side else rim_cm
        depth, rim_r, qs = solve(e_px * s_v, rise * s_v, t, b_v, bottom, dist, top_camera, rim_seen)
        if depth <= min_depth_floor:
            continue
        depths.append(depth)
        volumes.extend(_bowl_food(q, depth, rim_r, b_v, heap, rounded)
                       for q, heap, rounded in product(qs, HEAP_FACTOR, roundings))
    if not depths:
        if nom_depth <= 0.5:
            raise ValueError('side_bowl_not_measurable')
        depths = [max(0.5, nom_depth * 0.6), nom_depth, nom_depth * 1.4]
        volumes = [max(1.0, nominal * 0.5), nominal, nominal * 1.6]
    return (min(volumes), nominal, max(volumes)), (min(depths), nom_depth, max(depths))


def whole_heights(side_box_px, geometry, depth_cm):
    """(low, nominal, high) height of a whole item, an ellipsoid h tall and d deep along the view.

    Unlike a heap, its outline does not reach the table at its front edge: an ellipsoid seen from elevation t spans
    E = sqrt((d sin t)^2 + (h cos t)^2) in the side photo, so h = sqrt(E^2 - (d sin t)^2) / cos t.
    """
    _, extent_px = _side_box(side_box_px)
    spread = _spread_px(extent_px)

    def height(e, d, t):
        return math.sqrt(max(0.0, e * e - (d * math.sin(t)) ** 2)) / math.cos(t)

    heights = [height(e_px * s, d, t) for e_px, s, t, d in product(
        (extent_px - spread, extent_px + spread), _scales(geometry), _angles(geometry), depth_cm)]
    if max(heights) <= 0.2:
        raise ValueError('side_height_not_measurable')
    nominal = height(extent_px * geometry['cm_per_px'], _mid(depth_cm), math.radians(geometry['elevation_deg']))
    return min(heights), nominal, max(heights)


def view_whole_heights(side_box_px, view):
    """whole_heights for an item whose place on the plate is known (plate_view.py), hidden front edge or not.

    The extent E then runs up from the front edge of its footprint: with v = d sin t, h = 2 E (E - v) / ((2 E - v) cos t).
    """
    def height(extent, scale, elevation, depth, _):
        e, v = max(0.0, extent) * scale, depth * math.sin(elevation)
        return 2 * e * (e - v) / ((2 * e - v) * math.cos(elevation)) if e > v else 0.0

    heights = _off_one_by_one(height, _view_inputs(side_box_px, view))
    if heights[2] <= 0.2:
        raise ValueError('side_height_not_measurable')
    return heights


def whole_ellipsoid(top_w, top_h, heights):
    """(low, nominal, high) mL of a whole item: an ellipsoid of the measured height in the top-photo box.

    Its widest part is half its height above the card, so the top photo sees it camera / (camera - h / 2) too wide.
    """
    def volume(h, camera):
        shrink = (camera - h / 2) / camera
        return math.pi / 6 * top_w * shrink * top_h * shrink * h
    low, nominal, high = heights
    return (volume(low, TOP_CAMERA_CM[0]), volume(nominal, TOP_CAMERA_CM[1]), volume(high, TOP_CAMERA_CM[2]))


def profile_for(food, container, gemini_profile=None):
    """'slab', 'mound' or 'generic'; Gemini's look ('flat' or 'mound') wins when it gave one."""
    if gemini_profile in ('flat', 'mound'):
        return 'slab' if gemini_profile == 'flat' else 'mound'
    if food in SLAB_FOODS:
        return 'slab'
    if food in FOOD_TEMPLATES and FOOD_TEMPLATES[food][0] == 'plate':
        return 'mound'
    return 'generic'


def vertical_card_scale(card):
    """{'cm_per_px', 'orientation', 'card_height_cm', 'card_width_cm'} for an upright card parallel to the vertical plane.

    Used for an eye-level horizontal side-profile photo (3rd view): a card standing upright beside the bowl or plate
    keeps its true 85.6 x 53.98 mm proportion (no sin(elevation) foreshortening). Automatically detects landscape
    (resting on long edge, 5.4 cm tall) vs portrait (resting on short edge, 8.56 cm tall).
    Raises ValueError('invalid_card_box' | 'card_box_shape_not_a_card') if the outline is invalid or too tilted.
    """
    scale = float(cm_per_px(card))
    points = _points(card)
    if points is not None:
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        width_px, height_px = max(xs) - min(xs), max(ys) - min(ys)
    else:
        width_px, height_px = (float(v) for v in _box(card, 'invalid_card_box'))
    portrait = height_px > width_px
    return {
        'cm_per_px': scale,
        'orientation': 'portrait' if portrait else 'landscape',
        'card_height_cm': CARD_LONG_CM if portrait else CARD_SHORT_CM,
        'card_width_cm': CARD_SHORT_CM if portrait else CARD_LONG_CM,
    }


def _pinhole_diam(seen_cm, dist_cm):
    """True outer diameter of a round/curved object whose tangent silhouette spans `seen_cm` at distance `dist_cm`."""
    if not dist_cm or dist_cm <= 0:
        return seen_cm
    return seen_cm / math.sqrt(1.0 + (seen_cm / (2.0 * dist_cm)) ** 2)


def _profile_bowl_extent(H, rim_r, base_r, t, dist_cm, z0=2.5):
    """Projected vertical extent (cm at card plane) of a bowl (outer height H, rim_r, base_r) at distance dist_cm."""
    if not dist_cm or dist_cm <= 0:
        return H * math.cos(t) + (rim_r + base_r) * math.sin(t)
    z_aim = min(z0, H * 0.5)
    top = max(_proj(H - z_aim, -rim_r, t, dist_cm), _proj(H - z_aim, rim_r, t, dist_cm))
    bot = min(_proj(-z_aim, -base_r, t, dist_cm), _proj(-z_aim, base_r, t, dist_cm))
    return top - bot


def _profile_plate_extent(h, b, power, t, dist_cm, z0=2.5, z_base=0.0):
    """Projected vertical extent (cm at card plane) of a plate dish z = z_base + h(1 - r^p) seen near eye level."""
    if not dist_cm or dist_cm <= 0:
        return h * math.cos(t) + b * math.sin(t)
    z_aim = min(z0, max(1.0, z_base + h * 0.5))
    top = max(_proj(z_base + h * (1.0 - abs(y / b) ** power) - z_aim, y, t, dist_cm) for y in _ys(b))
    bot = _proj(z_base - z_aim, -b, t, dist_cm)
    return top - bot


def _profile_plate_height(extent_cm, depth_cm, t, power, dist_cm, z_base=0.0):
    """Invert _profile_plate_extent for peak height h >= 0 above z_base."""
    b = max(0.5, depth_cm / 2.0)
    f = lambda h: _profile_plate_extent(h, b, power, t, dist_cm, z_base=z_base)
    flat = f(0.0)
    if extent_cm <= flat + 1e-9:
        return 0.0
    return _solve(f, extent_cm, 0.0, max(1.0, 2.0 * extent_cm + 2.0 * b))


def _solve_plate_rim_z(gap_cm, r_food, r_foot, max_h, t, dist_cm, z0=2.5):
    """Height z_vis in [0, max_h] of a visible food bottom edge sitting `gap_cm` above the plate foot at z=0."""
    if gap_cm <= 0.15 or max_h <= 0.5:
        return 0.0
    if not dist_cm or dist_cm <= 0:
        return min(max_h, max(0.0, (gap_cm + (r_food - r_foot) * math.sin(t)) / max(0.2, math.cos(t))))
    z_aim = min(z0, max(1.0, max_h * 0.6))
    bot_foot = min(_proj(-z_aim, -r_foot, t, dist_cm), _proj(-z_aim, r_foot, t, dist_cm))
    f = lambda zv: _proj(zv - z_aim, -r_food, t, dist_cm) - bot_foot
    return _solve(f, gap_cm, 0.0, max_h)


def _scale_span(px, scale):
    """(low, nominal, high) cm from a pixel span and an eye-level vertical card scale."""
    spread = _spread_px(px)
    s_lo, s_hi = scale * (1 - SCALE_TOLERANCE), scale * (1 + SCALE_TOLERANCE)
    return max(0.1, (px - spread) * s_lo), max(0.1, px * scale), max(0.1, (px + spread) * s_hi)


def profile_measure(profile_box, vertical_card, container='bowl', *, photo_size=None, lens=None,
                    profile_elev_deg=None):
    """Direct eye-level profile dimensions (cm) for one dish from the vertical-card horizontal side photo.

    profile_box: {'food': box|None, 'container': box|None, 'base': box|None, 'plate': box|None} in profile pixels.
    vertical_card: dict returned by vertical_card_scale(...) or a raw 4-corner / [x0,y0,x1,y1] card outline.
    When photo_size is provided, computes camera distance D = f_px * cm_per_px (from EXIF lens or PHONE_FOCAL) and
    inverts close-range pinhole magnification and small eye-level camera tilt (0-8 deg when profile_elev_deg is None).
    """
    geom = vertical_card if isinstance(vertical_card, dict) and 'cm_per_px' in vertical_card else vertical_card_scale(vertical_card)
    scale = geom['cm_per_px']
    cam_cm = (lens or PHONE_FOCAL) * max(photo_size) * scale if photo_size else None
    if profile_elev_deg is not None:
        elev_lo, elev_nom, elev_hi = (max(0.0, profile_elev_deg - 2.0), max(0.0, profile_elev_deg),
                                      min(20.0, profile_elev_deg + 2.0))
    elif cam_cm is not None:
        elev_lo, elev_nom, elev_hi = 0.0, 3.0, 8.0
    else:
        elev_lo, elev_nom, elev_hi = 0.0, 0.0, 0.0

    if container in ('bowl', 'cup'):
        cbox = (profile_box or {}).get('container')
        if cbox is None:
            raise ValueError('side_container_box_missing')
        cw_px, ch_px = _side_box(cbox)
        rim_raw = _scale_span(cw_px, scale)
        rim = tuple(_pinhole_diam(v, cam_cm) for v in rim_raw)
        if rim[2] <= 2.0:
            raise ValueError('side_bowl_not_measurable')
        default_base = CUP_BASE_RATIO if container == 'cup' else BOWL_BASE_RATIO
        base_box = (profile_box or {}).get('base')
        if base_box is not None:
            try:
                bw_px, _ = _side_box(base_box)
                base_cm = _pinhole_diam(bw_px * scale, cam_cm)
                ratio = min(0.95, max(0.35, base_cm / max(0.5, rim[1])))
                base_ratio = (max(0.35, ratio * 0.92), ratio, min(0.95, ratio * 1.08))
            except ValueError:
                base_ratio = (default_base[0], _mid(default_base), default_base[1])
        else:
            base_ratio = (default_base[0], _mid(default_base), default_base[1])

        ext_raw = _scale_span(ch_px, scale)
        if cam_cm is not None:
            def solve_h(e_cm, r_cm, b_rat, t_deg):
                t = math.radians(t_deg)
                max_h = max(1.0, min(25.0, cam_cm * 0.6))
                return _solve(lambda H: _profile_bowl_extent(H, r_cm / 2.0, r_cm * b_rat / 2.0, t, cam_cm),
                              e_cm, 0.3, max_h)
            h_nom = solve_h(ext_raw[1], rim[1], base_ratio[1], elev_nom)
            h_lo = solve_h(ext_raw[0], rim[2], base_ratio[2], elev_hi)
            h_hi = solve_h(ext_raw[2], rim[0], base_ratio[0], elev_lo)
            outer_h = (max(0.5, min(h_lo, h_nom)), max(0.5, h_nom), max(0.5, max(h_hi, h_nom)))
        else:
            outer_h = ext_raw
        if outer_h[2] <= 0.8:
            raise ValueError('side_bowl_not_measurable')

        heap_cm = (0.0, 0.0, 0.0)
        fbox = (profile_box or {}).get('food')
        if fbox is not None:
            try:
                _side_box(fbox)
                rise_px = float(cbox[1]) - float(fbox[1])
                if rise_px > 2.0:
                    spread = _spread_px(ch_px)
                    s_lo, s_hi = scale * (1 - SCALE_TOLERANCE), scale * (1 + SCALE_TOLERANCE)
                    # Peak sits at bowl center (distance cam_cm), whereas near rim sat at cam_cm - rim_r.
                    # Add back the rim perspective lift when food peaks at center above rim.
                    rim_persp = 0.0
                    if cam_cm is not None and outer_h[1] > 2.5:
                        z_aim = min(2.5, outer_h[1] * 0.5)
                        rim_r = rim[1] / 2.0
                        t_r = math.radians(elev_nom)
                        rim_top = max(_proj(outer_h[1] - z_aim, -rim_r, t_r, cam_cm),
                                      _proj(outer_h[1] - z_aim, rim_r, t_r, cam_cm))
                        rim_persp = max(0.0, rim_top - (outer_h[1] - z_aim) * math.cos(t_r))
                    heap_cm = (max(0.0, (rise_px - spread) * s_lo + rim_persp * 0.5),
                               max(0.0, rise_px * scale + rim_persp),
                               max(0.0, (rise_px + spread) * s_hi + rim_persp * 1.2))
            except ValueError:
                pass
        return {'kind': container, 'outer_height_cm': outer_h, 'rim_cm': rim, 'base_ratio': base_ratio,
                'heap_cm': heap_cm, 'cm_per_px': scale, 'orientation': geom['orientation'],
                'camera_cm': cam_cm, 'elev_deg': (elev_lo, elev_nom, elev_hi)}

    fbox = (profile_box or {}).get('food')
    if fbox is None:
        raise ValueError('side_height_not_measurable')
    fw_px, fh_px = _side_box(fbox)
    heights = _scale_span(fh_px, scale)
    if heights[2] <= 0.2:
        raise ValueError('side_height_not_measurable')
    out = {'kind': 'plate', 'height_cm': heights, 'raw_extent_cm': heights, 'width_cm': _pinhole_diam(fw_px * scale, cam_cm),
           'cm_per_px': scale, 'orientation': geom['orientation'], 'camera_cm': cam_cm,
           'elev_deg': (elev_lo, elev_nom, elev_hi)}
    # Optional plate silhouette dimensions if present (for deep-plate cavity modeling).
    pbox = (profile_box or {}).get('plate')
    if pbox is not None:
        try:
            pw_px, ph_px = _side_box(pbox)
            out['plate_width_cm'] = _pinhole_diam(pw_px * scale, cam_cm)
            out['plate_extent_cm'] = ph_px * scale
            out['plate_box'] = pbox
            out['food_box'] = fbox
            bbox_p = (profile_box or {}).get('base')
            if bbox_p is not None:
                bw_px, _ = _side_box(bbox_p)
                out['plate_base_cm'] = _pinhole_diam(bw_px * scale, cam_cm)
        except ValueError:
            pass
    return out


def profile_volume(food, top_box_px, top_card_px, profile_measured, container=None, gemini_profile=None, oblique=None,
                   *, top_photo=None):
    """Volume interval in mL combining top-down + eye-level vertical profile (+ optional 30 deg oblique photo).

    - 3-view bowl/cup (top + oblique + profile): uses pinhole-corrected H, rim diameter, and base ratio from the
      eye-level profile, fuses View 1 cross-section aspect ratio (for oval/squircle bowls) and EXIF top distance,
      and solves inner-cavity radius (removing wide flanges) + 1D fill depth from the oblique view.
    - 2-view bowl/cup (top + profile only): uses measured H, cross-section, and base ratio with usual fill ratio
      (or heap height if food rises above the rim).
    - Plate / whole dishes: inverts close-range pinhole perspective and slight profile elevation tilt.
    """
    shape, usual = template_for(food, container, gemini_profile)
    scale = float(cm_per_px(top_card_px))
    top_w, top_h = (float(v) * scale for v in _box(top_box_px, 'invalid_food_box'))
    top_cam_cm = ((top_photo.get('lens') or PHONE_FOCAL) * max(top_photo['size']) * scale
                  if top_photo and top_photo.get('size') else TOP_CAMERA_CM[1])
    method_label = 'top+oblique+profile' if oblique else 'top+profile'

    if shape == 'plate' and gemini_profile == 'whole':
        shape = 'whole'
        h = profile_measured['height_cm']
        volume = _interval3(*whole_ellipsoid(top_w, top_h, h), D('1'))
        height = _interval3(*h, D('0.1'))
        assumptions = {'profile': 'whole', 'source': method_label, 'card_orientation': profile_measured['orientation']}
        return {'food': food, 'shape': shape, 'method': method_label,
                'box_cm': (D(str(round(top_w, 1))), D(str(round(top_h, 1)))),
                'height_cm': height, 'volume_ml': volume, 'assumptions': assumptions, 'coverage_validated': False}

    if shape == 'plate':
        prof = profile_for(food, container, gemini_profile)
        powers = PROFILE_POWER[prof]
        if profile_measured.get('mound_power') is not None and prof == 'mound':
            mp = float(profile_measured['mound_power'])
            powers = (max(1.0, mp * 0.8), mp, min(4.0, mp * 1.25))
        cam_cm = profile_measured.get('camera_cm')
        raw_ext = profile_measured.get('raw_extent_cm') or profile_measured['height_cm']
        elev_lo, elev_nom, elev_hi = profile_measured.get('elev_deg') or (0.0, 0.0, 0.0)
        p_scale = profile_measured['cm_per_px']

        # Optional measured top-down foreground fill (replaces generic PLATE_FILL when OpenCV contour is available).
        top_fill_meas = profile_measured.get('top_fill')
        if top_fill_meas is not None:
            fill_lo = max(0.30, top_fill_meas * 0.90)
            fill_nom = top_fill_meas
            fill_hi = min(0.95, top_fill_meas * 1.10)
            fills_plate = (fill_lo, fill_hi)
        else:
            fills_plate = (float(PLATE_FILL[0]), float(PLATE_FILL[1]))
            fill_nom = float(_mid(PLATE_FILL))

        # Deep-plate well cavity + above-rim mound: when the profile photo shows the plate exterior extending
        # below the visible food bottom edge (recessed plate well), compute the hidden well cavity and height-correct
        # both View 1 food footprint and View 3 mound base to z_vis above table.
        pbox = profile_measured.get('plate_box')
        fbox = profile_measured.get('food_box')
        plate_w_cm = profile_measured.get('plate_width_cm')
        plate_ext_cm = profile_measured.get('plate_extent_cm')
        plate_base_cm = profile_measured.get('plate_base_cm')

        def plate_ml_for(ext_cm, t_deg, power, fill_f, area_f, wall_bot, rounded):
            t_rad = math.radians(t_deg)
            z_vis = 0.0
            v_well = 0.0
            tw, th = top_w, top_h
            if pbox is not None and fbox is not None and plate_w_cm and plate_ext_cm:
                rp = plate_w_cm / 2.0
                rf = (plate_base_cm / 2.0) if plate_base_cm else (0.62 * rp)
                # Solve plate outer wall height Hp from profile plate silhouette.
                if cam_cm is not None:
                    hp = _solve(lambda H: _profile_bowl_extent(H, rp, rf, t_rad, cam_cm),
                                plate_ext_cm, 0.3, min(12.0, cam_cm * 0.4))
                else:
                    hp = plate_ext_cm
                gap_cm = max(0.0, (float(pbox[3]) - float(fbox[3])) * p_scale)
                # Frontmost envelope radius along the camera line of sight (equals sqrt(A/pi) for circular piles and
                # stays accurate when an irregular lobed pile has lower box fill yet its front edge reaches the rim).
                r_front = min(rp, 0.5 * _mid(footprint_depth(tw, th, profile_measured['width_cm'])))
                z_vis = _solve_plate_rim_z(gap_cm, r_front, rf, hp, t_rad, cam_cm)
                # Only treat as a recessed deep-plate well when the visible food bottom sits clearly above inner floor.
                d_well = max(0.0, z_vis - wall_bot)
                if d_well > 0.35:
                    # Height-correct View 1 food footprint to z_vis above the card plane.
                    top_c = max(0.45, (top_cam_cm - z_vis) / max(5.0, top_cam_cm))
                    tw, th = top_w * top_c, top_h * top_c
                    r_food_top = min(max(1.0, rp - 0.7), math.sqrt(max(1.0, tw * th * fill_f / math.pi)))
                    r_well_bot = min(r_food_top, max(1.0, rf - 0.5))
                    v_well = frustum_volume(d_well, r_food_top, r_well_bot) * rounded
                else:
                    z_vis = 0.0

            if cam_cm is not None:
                depth_lo, depth_hi = footprint_depth(tw, th, profile_measured['width_cm'])
                depth_val = _mid((depth_lo, depth_hi))
                h_above = _profile_plate_height(ext_cm, depth_val, t_rad, power, cam_cm, z_base=z_vis)
            else:
                h_above = ext_cm
            v_mound = h_above * (tw * th * area_f) * fill_f * power / (power + 2.0)
            return v_well + v_mound, h_above + max(0.0, z_vis - wall_bot), z_vis

        nom_vol, nom_h, nom_z_vis = plate_ml_for(raw_ext[1], elev_nom, powers[1], fill_nom, 1.0,
                                                 _mid(BOWL_BOTTOM_CM), _mid(ROUNDED_BOWL))
        if prof == 'slab' and usual is not None and nom_z_vis <= 0.1:
            p_nom = powers[1]
            # Evaluate endpoints to blend slab with usual thickness prior (same as flat-plate behavior).
            _, h_lo_raw, _ = plate_ml_for(raw_ext[0], elev_hi, powers[2], fills_plate[0], 1.0, _mid(BOWL_BOTTOM_CM), 1.0)
            _, h_hi_raw, _ = plate_ml_for(raw_ext[2], elev_lo, powers[0], fills_plate[1], 1.0, _mid(BOWL_BOTTOM_CM), 1.0)
            h_trip = (max(0.1, min(h_lo_raw, nom_h)), max(0.1, nom_h), max(0.1, max(h_hi_raw, nom_h)))
            avg = _with_usual(tuple(v * p_nom / (p_nom + 2) for v in h_trip), usual)
            h = tuple(v * (p_nom + 2) / p_nom for v in avg)
            area = top_w * top_h
            vols = [hv * area * a_f * fill * p / (p + 2)
                    for hv, a_f, fill, p in product((h[0], h[2]), (1 - AREA_TOLERANCE, 1 + AREA_TOLERANCE),
                                                    fills_plate, (powers[0], powers[2]))]
            nom_vol = h[1] * area * fill_nom * powers[1] / (powers[1] + 2)
            height = _interval3(*h, D('0.1'))
            volume = _interval3(min(vols), nom_vol, max(vols), D('1'))
        else:
            vols, heights_all = [], []
            wall_bots = BOWL_BOTTOM_CM if nom_z_vis > 0.1 else (_mid(BOWL_BOTTOM_CM),)
            round_vals = ROUNDED_BOWL if nom_z_vis > 0.1 else (1.0,)
            for ext_v, t_v, p_v, fl_v, af_v, wb_v, rn_v in product(
                    (raw_ext[0], raw_ext[2]), (elev_lo, elev_hi), (powers[0], powers[2]),
                    fills_plate, (1 - AREA_TOLERANCE, 1 + AREA_TOLERANCE), wall_bots, round_vals):
                vv, hh, _ = plate_ml_for(ext_v, t_v, p_v, fl_v, af_v, wb_v, rn_v)
                vols.append(vv)
                heights_all.append(hh)
            volume = _interval3(min(vols), nom_vol, max(vols), D('1'))
            height = _interval3(min(heights_all), nom_h, max(heights_all), D('0.1'))
        assumptions = {'footprint_fill': (round(fills_plate[0], 2), round(fills_plate[1], 2)),
                       'profile': prof, 'shape_power': tuple(round(v, 2) for v in powers),
                       'well_depth_cm': round(max(0.0, nom_z_vis - _mid(BOWL_BOTTOM_CM)), 2),
                       'source': method_label, 'card_orientation': profile_measured['orientation']}
        return {'food': food, 'shape': shape, 'method': method_label,
                'box_cm': (D(str(round(top_w, 1))), D(str(round(top_h, 1)))),
                'height_cm': height, 'volume_ml': volume, 'assumptions': assumptions, 'coverage_validated': False}

    # Bowl or cup: pinhole-corrected H, rim_cm, base_ratio; cross-view aspect & inner-flange cavity recovery!
    cup = shape == 'cup'
    outer_h = profile_measured['outer_height_cm']
    rim_meas = profile_measured['rim_cm']
    base_r_triple = profile_measured['base_ratio']
    heap_meas = profile_measured['heap_cm']
    roundings = (1.0,) if cup else ROUNDED_BOWL
    fills = tuple(float(v) for v in (CUP_FILL if cup else BOWL_FILL))

    # Cross-view View 1 shape & parallax check: height-correct View 1 outer rim extents using EXIF camera height C.
    top_corr_scale = max(0.35, (top_cam_cm - outer_h[1]) / max(5.0, top_cam_cm))
    tw_corr, th_corr = top_w * top_corr_scale, top_h * top_corr_scale
    aspect_ratio = 1.0
    if not cup and min(tw_corr, th_corr) > 1.0:
        # Match profile across-axis to whichever View 1 dimension is closer; other dimension is depth axis.
        if abs(tw_corr - rim_meas[1]) <= abs(th_corr - rim_meas[1]):
            axis_x_top, axis_y_top = tw_corr, th_corr
        else:
            axis_x_top, axis_y_top = th_corr, tw_corr
        if max(tw_corr, th_corr) / min(tw_corr, th_corr) > 1.08:
            aspect_ratio = min(1.50, max(0.55, axis_y_top / max(1.0, axis_x_top)))
        # Cross-view scale fusion when EXIF lens is available: reconciles upright card parallax with View 1 rim.
        if profile_measured.get('camera_cm') is not None and top_photo and top_photo.get('lens'):
            ratio_views = axis_x_top / max(1.0, rim_meas[1])
            if 0.78 <= ratio_views <= 1.28:
                reconcile = math.sqrt(ratio_views)
                rim_meas = tuple(v * reconcile for v in rim_meas)
                outer_h = tuple(v * reconcile for v in outer_h)
                heap_meas = tuple(v * reconcile for v in heap_meas)

    # Optional oblique 30-degree fill & inner-cavity width reading (locked to exact H, rim, base from profile).
    use_oblique = False
    ob_top_drop = ob_spread = ob_cw = ob_fw = ob_ch = ob_fh = 0.0
    ob_elev_deg = 30.0
    ob_dist = CAMERA_DISTANCE_CM[1]
    if oblique and oblique.get('container') is not None and oblique.get('food') is not None:
        try:
            ob_cw, ob_ch = _side_box(oblique['container'])
            ob_fw, ob_fh = _side_box(oblique['food'])
            ob_top_drop = float(oblique['food'][1]) - float(oblique['container'][1])
            ob_spread = _spread_px(ob_ch)
            geom = oblique.get('geometry') or {}
            ob_elev_deg = float(geom.get('elevation_deg') or 30.0)
            ob_dist = float(geom.get('camera_cm') or CAMERA_DISTANCE_CM[1])
            use_oblique = True
        except ValueError:
            use_oblique = False

    def bowl_ml_for(H, rim_d, base, bottom, heap_h, rounded, fill_frac, top_drop_px, elev_deg, dist_cm):
        depth = max(0.5, H - bottom)
        r_out_x = rim_d / 2.0
        r_base_x = r_out_x * base
        if heap_h > 0.05:
            # Estimate inner cavity radius if oblique food width reveals a wide outer flange.
            r_in_x = r_out_x
            if use_oblique and not cup and ob_fw < 0.94 * ob_cw:
                t = math.radians(max(10.0, min(70.0, elev_deg)))
                s_ob_rim = (2.0 * r_out_x) / max(1.0, ob_cw)
                r_cand = (ob_fw / 2.0) * s_ob_rim
                r_in_x = min(r_out_x, max(r_base_x, r_out_x - min(2.5, 0.28 * r_out_x), r_cand))
            base_in = min(0.95, r_base_x / max(0.5, r_in_x))
            return _bowl_food(heap_h, depth, r_in_x, base_in, _mid(HEAP_FACTOR), rounded) * aspect_ratio

        if use_oblique:
            t = math.radians(max(10.0, min(70.0, elev_deg)))
            # Table-plane scale in oblique photo: outer rim at height H is (dist - H sin t) nearer camera.
            rim_near = max(0.3, (dist_cm - H * math.sin(t)) / dist_cm)
            s_ob_table = (2.0 * r_out_x) / (max(1.0, ob_cw) * rim_near)
            rise_cm = -top_drop_px * s_ob_table
            r_out_y = r_out_x * aspect_ratio

            # Coupled exact recovery of inner rim radius r_in_x (removes wide flanges) and fill offset q.
            r_in_x = r_out_x
            q = 0.0
            for _ in range(3):
                r_in_y = r_in_x * aspect_ratio
                r_base_y = r_base_x * aspect_ratio
                rim_top_proj = _proj(H, r_out_y, t, dist_cm)

                def surf_rise(q_val):
                    if q_val <= 0.0:
                        z = H + q_val
                        lam = max(0.0, (depth + q_val) / depth)
                        ry = r_base_y + (r_in_y - r_base_y) * lam
                        return _proj(z, ry, t, dist_cm) - rim_top_proj
                    top = max(_proj(H + q_val * (1.0 - (y / max(0.5, r_in_y)) ** 2), y, t, dist_cm)
                              for y in _ys(max(0.5, r_in_y)))
                    return max(top, rim_top_proj) - rim_top_proj

                max_q = min(3.0 * r_in_x, max(0.5, _max_visible_z(0.0, t, dist_cm) - H))
                min_q = -0.75 * depth if (ob_fh > 0.15 * ob_ch) else -depth
                q = _solve(surf_rise, rise_cm, min_q, max_q)
                if not cup and q <= 0.05 and ob_fw < 0.96 * ob_cw:
                    lam = max(0.2, (depth + min(0.0, q)) / depth)
                    food_near = max(0.3, (dist_cm - (H + min(0.0, q)) * math.sin(t)) / dist_cm)
                    r_food_x = (ob_fw / 2.0) * s_ob_table * food_near
                    r_in_est = (r_food_x - r_base_x * (1.0 - lam)) / lam
                    r_in_x = min(r_out_x, max(r_base_x, r_out_x - min(2.5, 0.28 * r_out_x), r_in_est))
                else:
                    break

            base_in = min(0.95, r_base_x / max(0.5, r_in_x))
            return _bowl_food(q, depth, r_in_x, base_in, _mid(HEAP_FACTOR), rounded) * aspect_ratio
        return frustum_volume(depth, r_out_x, r_base_x) * aspect_ratio * rounded * fill_frac

    vols, depths = [], []
    drop_ends = (ob_top_drop - ob_spread, ob_top_drop + ob_spread) if use_oblique else (0.0,)
    elev_ends = (ob_elev_deg - ANGLE_TOLERANCE_DEG, ob_elev_deg + ANGLE_TOLERANCE_DEG) if use_oblique else (30.0,)
    fill_ends = (fills[0], fills[1]) if not use_oblique and heap_meas[1] <= 0.05 else (_mid(fills),)
    heap_ends = (heap_meas[0], heap_meas[2]) if heap_meas[2] > 0.05 else (0.0,)
    for H, rim_d, base, bottom, hh, rnd, fl, dpx, edeg in product(
            (outer_h[0], outer_h[2]), (rim_meas[0], rim_meas[2]), (base_r_triple[0], base_r_triple[2]),
            BOWL_BOTTOM_CM, heap_ends, roundings, fill_ends, drop_ends, elev_ends):
        depths.append(max(0.5, H - bottom))
        vols.append(bowl_ml_for(H, rim_d, base, bottom, hh, rnd, fl, dpx, edeg, ob_dist))

    nom_depth = max(0.5, outer_h[1] - _mid(BOWL_BOTTOM_CM))
    nom_vol = bowl_ml_for(outer_h[1], rim_meas[1], base_r_triple[1], _mid(BOWL_BOTTOM_CM), heap_meas[1],
                          sum(roundings) / len(roundings), _mid(fills), ob_top_drop, ob_elev_deg, ob_dist)
    method_used = 'top+oblique+profile' if use_oblique else 'top+profile'
    assumptions = {'rim_diameter_cm': round(rim_meas[1], 1), 'outer_height_cm': round(outer_h[1], 1),
                   'base_ratio': round(base_r_triple[1], 2), 'aspect_ratio': round(aspect_ratio, 2),
                   'source': method_used, 'card_orientation': profile_measured['orientation']}
    return {'food': food, 'shape': shape, 'method': method_used,
            'box_cm': (D(str(round(top_w, 1))), D(str(round(top_h, 1)))),
            'height_cm': _interval3(min(depths), nom_depth, max(depths), D('0.1')),
            'volume_ml': _interval3(min(vols), nom_vol, max(vols), D('1')),
            'assumptions': assumptions, 'coverage_validated': False}


def multi_view_volume(food, top_box_px, top_card_px, side_box_px, side_geometry, container=None,
                      side_container_box_px=None, gemini_profile=None, side_rim_box_px=None):
    """Volume interval in mL from the top photo (footprint) and the side photo (height), like rough_volume's output.

    Plate dishes use side_box_px (the food) for the height; bowl dishes and drinks in a cup also need
    side_container_box_px (the whole bowl or cup, rim to base) for the depth, and side_box_px then marks the top of the
    visible food or drink. A whole item (gemini_profile 'whole') is an ellipsoid of the measured height.
    side_geometry: this dish's view from plate_view.py, or side_view_geometry of a flat card.
    """
    shape, usual = template_for(food, container, gemini_profile)
    scale = float(cm_per_px(top_card_px))
    top_w, top_h = (float(v) * scale for v in _box(top_box_px, 'invalid_food_box'))
    side_w_px, _ = _side_box(side_box_px)
    elevation, on_plate = round(side_geometry['elevation_deg'], 1), 'front_px' in side_geometry
    if shape == 'plate' and gemini_profile == 'whole':
        shape = 'whole'
        if on_plate:
            depth, h = side_geometry['depth_cm'], view_whole_heights(side_box_px, side_geometry)
        else:
            depth = footprint_depth(top_w, top_h, side_w_px * side_geometry['cm_per_px'])
            h = whole_heights(side_box_px, side_geometry, depth)
        volume = _interval3(*whole_ellipsoid(top_w, top_h, h), D('1'))
        height = _interval3(*h, D('0.1'))
        assumptions = {'profile': 'whole', 'camera_height_cm': (TOP_CAMERA_CM[0], TOP_CAMERA_CM[2]),
                       'footprint_depth_cm': tuple(round(v, 1) for v in depth), 'elevation_deg': elevation}
    elif shape == 'plate':
        profile = profile_for(food, container, gemini_profile)
        if on_plate:
            depth = side_geometry['depth_cm']
            h, ml = view_estimate(side_box_px, side_geometry, profile, top_w * top_h, usual)
        else:
            depth = footprint_depth(top_w, top_h, side_w_px * side_geometry['cm_per_px'])
            h, ml = plate_estimate(side_box_px, side_geometry, depth, profile, top_w * top_h)
        volume = _interval3(*ml, D('1'))
        height = _interval3(*h, D('0.1'))
        assumptions = {'footprint_fill': PLATE_FILL, 'profile': profile, 'shape_power': PROFILE_POWER[profile],
                       'footprint_depth_cm': tuple(round(v, 1) for v in depth), 'elevation_deg': elevation}
    else:  # a bowl, or a drink cup (a tall, narrow bowl: the same frustum, rim correction and fill level)
        if side_container_box_px is None:
            raise ValueError('side_container_box_missing')
        rim = (top_w + top_h) / 2
        food_ml, depth = bowl_volume(rim, side_container_box_px, side_box_px, side_geometry,
                                     cup=shape == 'cup', side_rim_box_px=side_rim_box_px)
        volume = _interval3(*food_ml, D('1'))
        height = _interval3(*depth, D('0.1'))
        cup = shape == 'cup'
        assumptions = {'rim_diameter_cm': round(rim, 1), 'rim_from': 'side' if cup else 'top',
                       'base_ratio': CUP_BASE_RATIO if cup else BOWL_BASE_RATIO, 'bottom_cm': BOWL_BOTTOM_CM,
                       'rounded_bowl': (1.0,) if cup else ROUNDED_BOWL, 'heap_factor': HEAP_FACTOR,
                       'elevation_deg': elevation}
    return {'food': food, 'shape': shape, 'method': 'top+side',
            'box_cm': (D(str(round(top_w, 1))), D(str(round(top_h, 1)))),
            'height_cm': height, 'volume_ml': volume, 'assumptions': assumptions, 'coverage_validated': False}
