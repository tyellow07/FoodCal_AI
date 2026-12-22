"""Rough portion rows for the web page: card-scaled volume x density, or grams the user typed in.

Pure functions only (no Streamlit), so the page logic is unit-tested. Every number here is rough (粗估):
shape templates and published densities, never validated against weighed food. The strict
photo_energy_estimate result is not touched.
"""
import csv
from decimal import Decimal
from pathlib import Path

from src.portion.multi_view import front_hidden, multi_view_volume
from src.portion.plate_view import plate_views
from src.portion.nutrition_model import COOKING_METHODS, DEFAULT_COMPONENTS, INGREDIENTS, energy_for_grams, food_nutrition
from src.portion.rough_volume import REFERENCE_COLUMNS, kcal_for_grams, load_food_reference, rough_portion
from .explain import dish_name
from .i18n import t

NOTES = {
    'card_missing': '先在照片上標出學生證，才能估體積',
    'card_box_shape_not_a_card': '標出的形狀不像學生證（長寬約 1.6 : 1），請拖動角落調整或重點',
    'invalid_card_box': '學生證的位置不正確，請重新標',
    'invalid_food_box': '食物的框不正確，請重新框一次',
    'no_shape_template': '這道菜還沒有形狀模板，請自己填重量',
    'kcal_missing': '食材表裡還沒有，沒算進合計',
    'composition_partly_unknown': '有些成分不在食材表裡，熱量只算認得的部分',
    'side_container_box_missing': '側面照沒有框到整個碗或杯子，這道菜仍用單張照片估',
    'side_height_not_measurable': '側面照量不出這道菜的高度，仍用單張照片估',
    'side_front_hidden': '側面照裡這道菜的前緣被別的菜擋住，仍用單張照片估',
    'side_on_food': '這道菜疊在別的菜上，側面照量不出它自己的高度，仍用單張照片估',
    'side_dish_flat': '這道菜太薄，側面照量不準厚度，仍用單張照片估',
    'side_bowl_not_measurable': '側面照量不出碗或杯子的深度，仍用單張照片估',
    'invalid_side_box': '側面照的框不正確，這道菜仍用單張照片估',
}


def read_food_reference_csv(path):
    """Sourced density / kcal table, or {} when the file does not exist yet."""
    path = Path(path)
    if not path.is_file():
        return {}
    with path.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != REFERENCE_COLUMNS:
            raise ValueError('food_reference_columns_mismatch')
        return load_food_reference(list(reader))


# How a hand-added ingredient lies, as the add-a-dish picker offers it: on a plate heaped, flat or whole (the shapes
# Gemini reports), or filling a bowl or a cup (then the container's volume is used, as for Gemini's bowls and cups).
LOOKS = ('mound', 'flat', 'whole', 'bowl', 'cup')


def manual_ingredient(key, method, look):
    """A hand-added food made of one ingredient of the nutrition table, cooked one way, measured as look says.

    Returns the item fields without detection_id and bounding_box. Like Gemini's ingredients it carries its
    composition and cooking method, so the nutrition model counts it; its class_name never matches a dish template,
    so its volume comes from the container and the look.
    """
    if key not in INGREDIENTS:
        raise ValueError('unknown_ingredient: ' + str(key))
    if look not in LOOKS:
        raise ValueError('unknown_look: ' + str(look))
    container = look if look in ('bowl', 'cup') else 'plate'
    item = {'class_name': 'ingredient_' + key, 'ingredient': key, 'components': [(key, 100)],
            'cooking_method': method if method in COOKING_METHODS else 'none', 'container': container}
    if container == 'plate':
        item['shape'] = look
    return item


def _point(value):
    return {'low': value, 'mid': value, 'high': value}


def nutrition_of(item):
    """Composition (from Gemini, else the default for a known dish) -> food_nutrition result, or None.

    A food Gemini saw whole or in its peel (shape 'whole') is weighed by its outline, so only edible grams count.
    """
    components, method = item.get('components'), item.get('cooking_method')
    if not components and item.get('class_name') in DEFAULT_COMPONENTS:
        components, default_method = DEFAULT_COMPONENTS[item['class_name']]
        method = method or default_method
    return food_nutrition(components, method or 'none', item.get('shape') == 'whole') if components else None


def _scale(interval, factor):
    return {k: (interval[k] * factor).quantize(Decimal('1')) for k in ('low', 'mid', 'high')}


def _sum(intervals):
    return {k: sum(i[k] for i in intervals) for k in ('low', 'mid', 'high')}


def _box(item):
    return [item['bounding_box'][k] for k in ('x_min', 'y_min', 'x_max', 'y_max')]


def _hidden(boxes):
    """Ids of the dishes whose front edge another one hides in the side photo (a bowl's own edge, not its food's)."""
    outlines = {key: seen.get('container') or seen['food'] for key, seen in boxes.items()}
    return {key for key, box in outlines.items() if front_hidden(box, [b for k, b in outlines.items() if k != key])}


def side_from_plate(items, card_box, plate, size, side, photo):
    """plate_view.plate_views for the page: the camera of the side photo, read off the plate both photos show.

    plate, size: the plate's rim in the top photo and that photo's size; side: what recognize_side_view found; photo:
    the side photo as adapter.prepare_photo keeps it. Raises plate_views' errors.
    """
    seen = side['boxes']
    on_food = {key for key, dish in seen.items() if dish.get('on_food')}
    return plate_views({'plate': plate, 'size': size, 'card': card_box,
                        'dishes': {item['detection_id']: _box(item) for item in items}},
                       {'plate': side.get('plate'), 'size': photo['size'], 'lens': photo.get('lens'),
                        'dishes': {key: dish.get('container') or dish['food'] for key, dish in seen.items()},
                        'hidden': _hidden(seen) | on_food,  # where one on other food starts is not on the plate
                        'apart': [key for key, dish in seen.items() if dish.get('container')]})


def _with_side(row, rough, detection, box, card_box, side):
    """Replace the single-photo volume with the two-photo one when the side photo has this dish; keep both.

    A dish on the plate is measured from where the plate says that it starts. What has to be measured from its own front
    edge (a bowl, a cup, a flat dish, any dish when only the card gives the angle) must show that edge.
    """
    detection_id, boxes = detection['detection_id'], (side or {}).get('boxes', {})
    seen, view, flat_card = boxes.get(detection_id), (side or {}).get('views', {}).get(detection_id), None
    if not seen or not (view or side.get('geometry')):
        return rough
    if seen.get('on_food'):
        row['notes'].append('side_on_food')
        return rough
    if detection_id not in _hidden(boxes):
        flat_card = side.get('geometry')
    elif seen.get('container'):
        view = None
    both, problem = None, 'side_front_hidden'
    for geometry in filter(None, (view, flat_card)):
        try:
            both = multi_view_volume(detection['class_name'], box, card_box, seen['food'], geometry,
                                     detection.get('container'), seen.get('container'), detection.get('shape'))
            break
        except ValueError as error:
            problem = str(error).split(':')[0]
    if both is None:
        row['notes'].append(problem)
        return rough
    single_grams = (_scale(rough['volume_ml'], row['nutrition']['density']) if row.get('nutrition') is not None
                    else rough.get('grams'))
    row.update(volume_method='side', single_volume_ml=rough['volume_ml'], single_grams=single_grams,
               height_cm=both['height_cm'], shape=both['shape'])
    rough = {**rough, 'volume_ml': both['volume_ml']}
    density = (rough.get('reference') or {}).get('density')
    if rough.get('grams') is not None and density is not None:
        rough['grams'] = _scale(both['volume_ml'], density)
        kcal = (rough.get('reference') or {}).get('kcal_per_100g')
        rough['kcal'] = _scale(rough['grams'], kcal / 100) if kcal is not None else None
    return rough


def portion_rows(items, card_box, reference, user_grams, side=None):
    """(rows, total or None, missing names) for recognised and hand-added foods.

    Energy is split into 'kcal' (visible ingredients) and 'hidden_kcal' (recipe-based oil and sugar); the total
    carries both under 'visible' and 'hidden' next to its own low/mid/high. Items with a composition use the
    nutrition model; others fall back to the per-food reference table.
    The total adds up the dishes that have calories, None without any; missing names the ones it leaves out, which
    the page must say beside it (left_out says why).
    user_grams maps detection_id -> grams typed by the user (None means not typed; 0 is a weight like any other).
    side: a side photo's {'boxes': {detection_id: {'food': box, 'container': box or None, 'on_food': bool}}, 'views':
    the dishes as plate_view.py places them, 'geometry': side_view_geometry(...) of a flat card}, one of the last two
    or both; dishes it covers get their height measured (multi_view.py) instead of assumed.
    """
    rows = []
    for detection in items:
        class_name, detection_id = detection['class_name'], detection['detection_id']
        box = _box(detection)
        nutrition = nutrition_of(detection)
        row = {'id': detection_id, 'class_name': class_name,
               'name': dish_name(detection),
               'volume_ml': None, 'grams': None, 'grams_source': None, 'kcal': None, 'hidden_kcal': None,
               'nutrition': nutrition, 'notes': [], 'volume_method': 'top', 'single_volume_ml': None,
               'single_grams': None, 'height_cm': None, 'shape': None}
        if card_box is None:
            row['notes'].append('card_missing')
        else:
            try:
                rough = rough_portion(class_name, box, card_box, reference, detection.get('container'),
                                      detection.get('shape'))
            except ValueError as error:
                row['notes'].append(str(error).split(':')[0])
            else:
                rough = _with_side(row, rough, detection, box, card_box, side)
                row['volume_ml'] = rough['volume_ml']
                if nutrition is not None:
                    row['grams'], row['grams_source'] = _scale(rough['volume_ml'], nutrition['density']), 'rough'
                    row['kcal'], row['hidden_kcal'] = energy_for_grams(row['grams'], nutrition)
                elif rough['grams'] is not None:
                    row['grams'], row['grams_source'] = rough['grams'], 'rough'
                    row['kcal'] = rough['kcal']
        typed = user_grams.get(detection_id)
        if typed is not None:
            grams = Decimal(str(typed)).quantize(Decimal('1'))
            row['grams'], row['grams_source'] = _point(grams), 'user'
            if nutrition is not None:
                row['kcal'], row['hidden_kcal'] = energy_for_grams(row['grams'], nutrition)
            else:
                kcal = kcal_for_grams(grams, (reference or {}).get(class_name))
                row['kcal'], row['hidden_kcal'] = (_point(kcal) if kcal is not None else None), None
            row['notes'] = [n for n in row['notes'] if n not in ('card_missing', 'no_shape_template')]
        if nutrition is None and ((reference or {}).get(class_name) or {}).get('kcal_per_100g') is None:
            row['notes'] = ['kcal_missing']  # neither a card nor a typed weight gives it calories, so ask for none
        if nutrition is not None and nutrition['known_share'] < Decimal('0.8'):
            row['notes'].append('composition_partly_unknown')
        rows.append(row)
    missing = [r['name'] for r in rows if r['kcal'] is None]
    total = None
    if len(missing) < len(rows):
        visible = _sum([r['kcal'] for r in rows if r['kcal'] is not None])
        hidden = _sum([r['hidden_kcal'] for r in rows if r['hidden_kcal'] is not None])
        total = {**_sum([visible, hidden]), 'visible': visible, 'hidden': hidden}
    return rows, total, missing


def left_out(rows):
    """Names of the dishes without calories: (those that count once their weight is typed, those without data)."""
    without = [r for r in rows if r['kcal'] is None]
    return ([r['name'] for r in without if 'kcal_missing' not in r['notes']],
            [r['name'] for r in without if 'kcal_missing' in r['notes']])


def range_text(interval, unit):
    if interval is None:
        return '—'
    if interval['low'] == interval['high']:
        return f"{interval['mid']} {unit}"
    return t('portions.range', mid=interval['mid'], unit=unit, low=interval['low'], high=interval['high'])


def note_text(code):
    """A portion note in the page language (the Chinese above is the source); an unknown code shows itself."""
    return t('note.' + code, NOTES[code]) if code in NOTES else code
