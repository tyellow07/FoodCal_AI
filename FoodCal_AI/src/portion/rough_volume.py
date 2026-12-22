"""Rough food volume from one top-down photo with a student card, then grams = volume x density.

Method (docs/rough_volume_estimation_v0.md): the ISO ID-1 card (85.60 x 53.98 mm) gives the photo scale, and
each food uses a geometric shape template, as in reference-object + shape-model food volume studies:

- plate foods: volume = box area x footprint fill x average thickness;
- bowl foods:  volume = bowl volume (spherical cap from the rim diameter and a depth ratio) x fill level;
- drinks in a cup: volume = taper x cylinder (rim diameter, height = a ratio of the rim) x fill level. The rim
  stands far above the card, so it looks wider than it is; the true rim is solved for a phone 30-50 cm up;
- whole items (shape 'whole': a fruit, a bun): an ellipsoid in the box, its height a ratio of the shorter side.

Every parameter is a range, so every result is a wide interval with a geometric-mean point value. Nothing
here was fitted to weighed food: results are labeled rough (粗估), carry coverage_validated = False and are
never PortionEstimates, so the strict photo_energy_estimate path is unchanged. Users can always replace the
grams with their own number. Densities and kcal per 100 g come from a sourced reference table people fill
from published data; foods missing from it get a volume only.
"""
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
import math

from .reference_card import CARD_AREA_CM2

D = Decimal
PLATE_FILL = (D('0.6'), D('0.85'))        # food footprint / its box
BOWL_DEPTH_RATIO = (D('0.35'), D('0.5'))  # bowl depth / rim diameter
BOWL_FILL = (D('0.6'), D('0.9'))          # food volume / bowl volume
# Drink cups, from cup makers' tables (達瑞 PP cups 380-890 c.c. with rim and height; 精裕 90U-700 90 x 177 mm):
# height 0.9-2.0 rims (drink cups 360-750 c.c. are 1.1-2.0), capacity 0.53-0.63 of the cylinder of the same rim and
# height. Fill: a sealed shop cup is served a little below its brim capacity (assumption).
CUP_HEIGHT_RATIO = (D('1.1'), D('2.0'))
CUP_TAPER = (D('0.53'), D('0.63'))
CUP_FILL = (D('0.85'), D('0.95'))
CAMERA_HEIGHT_CM = (D('30'), D('50'))     # phone above the table in a top photo (as multi_view.TOP_CAMERA_CM)
WHOLE_HEIGHT_RATIO = (D('0.6'), D('1.0'))  # whole item: height / shorter side of its box (bun ... round fruit)
PI = D(str(math.pi))

# Average thickness (cm) over the food footprint for plate foods; None marks bowl foods. Rough priors for
# Taiwanese campus dishes, to be replaced by measured values when the team has them.
FOOD_TEMPLATES = {
    'Over-easy egg': ('plate', (D('0.8'), D('1.5'))),
    'bawan': ('plate', (D('2.5'), D('4'))),
    'beef_noodles': ('bowl', None),
    'braised_napa_cabbage': ('bowl', None),
    'braised_pork_over_rice': ('bowl', None),
    'chicken_mushroom_soup': ('bowl', None),
    'chinese_pickled_cucumber': ('plate', (D('1'), D('2.5'))),
    'cold_noodle': ('plate', (D('2'), D('4'))),
    'deep-fried_chicken_cutlets': ('plate', (D('1'), D('2'))),
    'egg_pancake_roll': ('plate', (D('1.5'), D('3'))),
    'fried-spanish_mackerel_thick_soup': ('bowl', None),
    'fried_instant_noodles': ('plate', (D('2'), D('4'))),
    'fried_rice_noodles': ('plate', (D('2'), D('4'))),
    'loofah': ('plate', (D('1.5'), D('3'))),
    'turkey_rice': ('bowl', None),
    'cooked_rice_region': ('plate', (D('1.5'), D('3'))),
    'cooked_noodle_region': ('plate', (D('2'), D('4'))),
    'visible_fried_egg': ('plate', (D('0.8'), D('1.5'))),
    'bubble_milk_tea': ('cup', None),
    'milk_tea_drink': ('cup', None),
    'fresh_milk_tea_drink': ('cup', None),
    'tea_drink': ('cup', None),
    'soy_milk_drink': ('cup', None),
    'latte': ('cup', None),
    'americano': ('cup', None),
}
# Foods with no template of their own use one of these, chosen by the container the vision model reports.
GENERIC_TEMPLATES = {'plate': ('plate', (D('1'), D('3'))), 'bowl': ('bowl', None), 'cup': ('cup', None)}
# Average thickness (cm) of a plate food with no template of its own, by the look the vision model reports (since
# 2026-11-26 Gemini boxes each ingredient and says whether it lies flat or is heaped). mound spans the heaped templates
# above (rice 1.5-3, noodles 2-4 cm); flat spans the flat ones (fried egg 0.8-1.5, cutlet 1-2 cm) down to 0.5 cm for a
# topping spread over rice (an assumption). Rough priors like the rest, to be replaced by measured values.
SHAPE_THICKNESS = {'flat': (D('0.5'), D('2')), 'mound': (D('1.5'), D('4'))}
REFERENCE_COLUMNS = ('food', 'grams', 'volume_ml', 'density_source_url', 'kcal_per_100g', 'kcal_source_url',
                     'retrieved_at', 'entered_by')
DENSITY_RANGE = (D('0.05'), D('3'))


def _number(value, code):
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError(code)
    try:
        number = D(str(value).strip())
    except ArithmeticError:
        raise ValueError(code) from None
    if not number.is_finite() or number < 0:
        raise ValueError(code)
    return number


def _number_signed(value):
    """Pixel coordinate of a card corner; a detected outline may stick out of the photo, so negatives are allowed."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError('invalid_card_box')
    try:
        number = D(str(value).strip())
    except ArithmeticError:
        raise ValueError('invalid_card_box') from None
    if not number.is_finite():
        raise ValueError('invalid_card_box')
    return number


def _box(box, code):
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        raise ValueError(code)
    x0, y0, x1, y1 = (_number(v, code) for v in box)
    if not (x0 < x1 and y0 < y1):
        raise ValueError(code)
    return x1 - x0, y1 - y0


def _quad(points):
    """Card outline TL, TR, BR, BL -> (area px^2, long side / short side)."""
    if not isinstance(points, (list, tuple)) or len(points) != 4 or \
            not all(isinstance(p, (list, tuple)) and len(p) == 2 for p in points):
        raise ValueError('invalid_card_box')
    xy = [(_number_signed(p[0]), _number_signed(p[1])) for p in points]
    area = abs(sum(xy[i][0] * xy[i - 3][1] - xy[i - 3][0] * xy[i][1] for i in range(4))) / 2
    sides = [((xy[i][0] - xy[i - 1][0]) ** 2 + (xy[i][1] - xy[i - 1][1]) ** 2).sqrt() for i in range(4)]
    long_side, short_side = (sides[1] + sides[3]) / 2, (sides[0] + sides[2]) / 2
    if area == 0 or min(long_side, short_side) == 0:
        raise ValueError('invalid_card_box')
    return area, max(long_side, short_side) / min(long_side, short_side)


def cm_per_px(card):
    """Photo scale from the card: an axis-aligned box [x0, y0, x1, y1] or an outline [[x, y]] * 4 (TL, TR, BR, BL)."""
    if isinstance(card, (list, tuple)) and card and isinstance(card[0], (list, tuple)):
        area, ratio = _quad(card)
    else:
        width, height = _box(card, 'invalid_card_box')
        area, ratio = width * height, max(width, height) / min(width, height)
    if not D('1.3') <= ratio <= D('1.9'):  # a card is 1.586:1; a very different shape is not a card
        raise ValueError('card_box_shape_not_a_card')
    return (CARD_AREA_CM2 / area).sqrt()


def _cap(diameter, depth):
    radius = diameter / 2
    return D(str(math.pi)) * depth * (3 * radius * radius + depth * depth) / 6


def _interval(low, high, step=D('1')):
    low, high = low.quantize(step, rounding=ROUND_FLOOR), high.quantize(step, rounding=ROUND_CEILING)
    mid = (low * high).sqrt().quantize(step) if low > 0 else (high / 2).quantize(step)
    return {'low': low, 'mid': mid, 'high': high}


def cup_volume(rim_seen_cm):
    """(low, high) mL of a drink whose cup rim measures rim_seen_cm at the card's scale in a top photo.

    The rim is H = ratio x d cm above the card, so a phone C cm up sees it C / (C - H) times wider: the true rim is
    d = seen x C / (C + ratio x seen). Every combination of the ranges is tried.
    """
    volumes = []
    for ratio in CUP_HEIGHT_RATIO:
        for camera in CAMERA_HEIGHT_CM:
            rim = rim_seen_cm * camera / (camera + ratio * rim_seen_cm)
            cylinder = PI / 4 * rim * rim * ratio * rim
            volumes.extend(cylinder * taper * fill for taper in CUP_TAPER for fill in CUP_FILL)
    return min(volumes), max(volumes)


def whole_volume(width_cm, depth_cm):
    """(low, high) mL of an ellipsoid in a width x depth box, its widest part seen from a phone 30-50 cm up."""
    volumes = []
    for ratio in WHOLE_HEIGHT_RATIO:
        for camera in CAMERA_HEIGHT_CM:
            # widest at half its height h = ratio x short side: seen camera / (camera - h / 2) times too wide
            seen_short = min(width_cm, depth_cm)
            shrink = camera / (camera + ratio * seen_short / 2)
            w, d = width_cm * shrink, depth_cm * shrink
            volumes.append(PI / 6 * w * d * ratio * min(w, d))
    return min(volumes), max(volumes)


def template_for(food, container=None, shape=None):
    """(kind, usual average thickness in cm or None) of a food.

    Foods without their own template use the generic plate, bowl or cup template for the container given. shape (from
    the vision model): 'flat' and 'mound' pick the thickness of a plate food that has no template of its own.
    """
    template = FOOD_TEMPLATES.get(food)
    if container in GENERIC_TEMPLATES and (template is None or template[0] != container):
        template = GENERIC_TEMPLATES[container]  # what the photo shows (plate, bowl, cup) wins over a mismatched key
    if template is None:
        raise ValueError('no_shape_template: ' + str(food))
    if template is GENERIC_TEMPLATES['plate'] and shape in SHAPE_THICKNESS:
        template = ('plate', SHAPE_THICKNESS[shape])  # a food's own template stays: it knows that food better
    return template


def rough_volume(food, box_px, card_box_px, container=None, shape=None):
    """Volume interval in mL for one food box, using the card in the same photo for scale (shapes: template_for).

    shape 'whole' (from the vision model) measures a plate food as a whole item, an ellipsoid in its box.
    """
    kind, thickness = template_for(food, container, shape)
    scale = cm_per_px(card_box_px)
    width, height = (v * scale for v in _box(box_px, 'invalid_food_box'))
    if kind == 'plate' and shape == 'whole':
        kind = 'whole'
        volume = _interval(*whole_volume(width, height))
        assumptions = {'height_ratio': WHOLE_HEIGHT_RATIO, 'camera_height_cm': CAMERA_HEIGHT_CM}
    elif kind == 'plate':
        area = width * height
        volume = _interval(area * PLATE_FILL[0] * thickness[0], area * PLATE_FILL[1] * thickness[1])
        assumptions = {'footprint_fill': PLATE_FILL, 'thickness_cm': thickness}
    elif kind == 'cup':
        rim = (width + height) / 2
        volume = _interval(*cup_volume(rim))
        assumptions = {'rim_seen_cm': rim.quantize(D('0.1')), 'height_ratio': CUP_HEIGHT_RATIO, 'taper': CUP_TAPER,
                       'fill_level': CUP_FILL, 'camera_height_cm': CAMERA_HEIGHT_CM}
    else:
        diameter = (width + height) / 2
        volume = _interval(_cap(diameter, diameter * BOWL_DEPTH_RATIO[0]) * BOWL_FILL[0],
                           _cap(diameter, diameter * BOWL_DEPTH_RATIO[1]) * BOWL_FILL[1])
        assumptions = {'rim_diameter_cm': diameter.quantize(D('0.1')), 'depth_ratio': BOWL_DEPTH_RATIO,
                       'fill_level': BOWL_FILL}
    return {'food': food, 'shape': kind, 'box_cm': (width.quantize(D('0.1')), height.quantize(D('0.1'))),
            'volume_ml': volume, 'assumptions': assumptions, 'coverage_validated': False}


def load_food_reference(rows):
    """food -> {'density', 'kcal_per_100g', sources}; a value is accepted only with its source URL."""
    table = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != set(REFERENCE_COLUMNS):
            raise ValueError('food_reference_columns_mismatch')
        row = {k: (row[k] or '').strip() for k in REFERENCE_COLUMNS}
        food = row['food']
        if not food or food in table:
            raise ValueError('food_reference_food_missing_or_duplicate: ' + food)
        if not row['entered_by']:
            raise ValueError('food_reference_entered_by_required: ' + food)
        try:
            date.fromisoformat(row['retrieved_at'])
        except ValueError:
            raise ValueError('food_reference_retrieved_at_must_be_iso_date: ' + food) from None
        entry = {'density': None, 'kcal_per_100g': None, 'density_source_url': None, 'kcal_source_url': None}
        if row['grams'] or row['volume_ml']:
            grams, volume = _number(row['grams'], 'invalid_grams'), _number(row['volume_ml'], 'invalid_volume')
            if not grams or not volume:
                raise ValueError('density_needs_positive_grams_and_volume: ' + food)
            density = (grams / volume).quantize(D('0.001'))
            if not DENSITY_RANGE[0] <= density <= DENSITY_RANGE[1]:
                raise ValueError('implausible_density: ' + food)
            if not row['density_source_url'].startswith(('https://', 'http://')):
                raise ValueError('density_source_url_required: ' + food)
            entry.update(density=density, density_source_url=row['density_source_url'])
        if row['kcal_per_100g']:
            kcal = _number(row['kcal_per_100g'], 'invalid_kcal')
            if not kcal or kcal > 950:  # pure fat is about 900 kcal / 100 g
                raise ValueError('implausible_kcal: ' + food)
            if not row['kcal_source_url'].startswith(('https://', 'http://')):
                raise ValueError('kcal_source_url_required: ' + food)
            entry.update(kcal_per_100g=kcal, kcal_source_url=row['kcal_source_url'])
        table[food] = entry
    return table


def kcal_for_grams(grams, entry):
    if not entry or entry.get('kcal_per_100g') is None:
        return None
    return (_number(grams, 'invalid_grams') * entry['kcal_per_100g'] / 100).quantize(D('1'))


def rough_portion(food, box_px, card_box_px, reference, container=None, shape=None):
    """rough_volume plus grams (volume x density) and kcal when the reference table has them."""
    out = rough_volume(food, box_px, card_box_px, container, shape)
    entry = (reference or {}).get(food)
    out['grams'] = out['kcal'] = None
    if entry and entry['density'] is not None:
        volume = out['volume_ml']
        out['grams'] = _interval(volume['low'] * entry['density'], volume['high'] * entry['density'])
        if entry['kcal_per_100g'] is not None:
            out['kcal'] = _interval(out['grams']['low'] * entry['kcal_per_100g'] / 100,
                                    out['grams']['high'] * entry['kcal_per_100g'] / 100)
    out['reference'] = entry
    return out
