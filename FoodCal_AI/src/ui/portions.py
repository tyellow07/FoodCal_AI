"""Rough portion rows for the web page: card-scaled volume x density, or grams the user typed in.

Pure functions only (no Streamlit), so the page logic is unit-tested. Every number here is rough (粗估):
shape templates and published densities, never validated against weighed food. The strict
photo_energy_estimate result is not touched.
"""
import csv
from decimal import Decimal
from pathlib import Path

from src.portion.multi_view import front_hidden, multi_view_volume
from src.portion.plate_rim import trace_rim
from src.portion.plate_view import bowl_view, plate_views
from src.portion.nutrition_model import COOKING_METHODS, DEFAULT_COMPONENTS, INGREDIENTS, energy_for_grams, food_nutrition
from src.portion.rough_volume import (REFERENCE_COLUMNS, cm_per_px, kcal_for_grams, load_food_reference, rough_portion,
                                      template_for)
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
    'side_height_not_measurable': '側面照量不出這道菜的厚度，仍用單張照片估',
    'side_front_hidden': '側面照裡這道菜的前緣被別的菜擋住，仍用單張照片估',
    'side_mixed': '側面照裡這道菜和後面的菜分不開，仍用單張照片估',
    'side_on_food': '這道菜疊在或靠在別的菜上，側面照量不出它自己的厚度，仍用單張照片估',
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


def served_in(item):
    """'plate', 'bowl' or 'cup': what the top photo shows a food in, or what a dish added by hand usually comes in."""
    try:
        return template_for(item['class_name'], item.get('container'))[0]
    except ValueError:
        return 'plate'


def _hidden(boxes):
    """Ids of the dishes whose front edge another one hides in the side photo (a bowl's own edge, not its food's)."""
    outlines = {key: seen.get('container') or seen['food'] for key, seen in boxes.items()}
    return {key for key, box in outlines.items() if front_hidden(box, [b for k, b in outlines.items() if k != key])}


def with_rim(found, photo, from_above=False):
    """What Gemini found in a photo, with the plate's rim as the photo shows it ('traced') instead of Gemini's rough box
    when it can be made out (plate_rim.py). photo: as adapter.prepare_photo keeps it."""
    rim = trace_rim(photo['image'], found['plate'], from_above) if found.get('plate') else None
    return {**found, 'plate': rim or found.get('plate'), 'traced': bool(rim)}


def side_views(items, card_box, top, side, photo):
    """({detection id: where the side photo's camera stood, for multi_view_volume}, what plate_views says or None).

    The dishes on a plate are placed by the plate both photos show, a bowl or a cup by its own rim. top, side: what
    Gemini found in the two photos (with_rim), top with its photo's 'size'; photo: the side photo as
    adapter.prepare_photo keeps it. Raises plate_views' errors.
    """
    seen, views, on_plate, scale = side['boxes'], {}, {}, float(cm_per_px(card_box))
    for item in items:
        key, box, kind = item['detection_id'], _box(item), served_in(item)
        dish = seen.get(key)
        if kind == 'plate':
            on_plate[key] = box
        elif dish and dish.get('container') and dish.get('rim'):
            try:
                views[key] = bowl_view((box[2] - box[0] + box[3] - box[1]) / 2 * scale, dish['rim'], dish['container'],
                                       photo['size'], photo.get('lens'), cup=kind == 'cup')
            except ValueError:
                pass  # portion_rows says that this one is not measured
    there = {key: seen[key] for key in on_plate if key in seen}
    if not there or not top.get('plate'):
        return views, None
    found = plate_views({**top, 'card': card_box, 'dishes': on_plate},
                        {'plate': side.get('plate'), 'traced': side.get('traced'), 'size': photo['size'],
                         'lens': photo.get('lens'), 'dishes': {key: dish['food'] for key, dish in there.items()},
                         # where one on other food starts is not on the plate
                         'hidden': _hidden(seen) | {key for key, dish in there.items() if dish.get('on_food')}})
    return {**views, **found['dishes']}, found


def _with_side(row, rough, detection, box, card_box, side):
    """Replace the single-photo volume with the two-photo one when the side photo has this dish; keep both.

    A dish on the plate is measured from where the plate says that it starts. A bowl, a cup and any dish for which only
    a flat card gives the angle are measured from their own front edge, which must show.
    """
    side = side or {}
    boxes, views, flat_card = side.get('boxes', {}), side.get('views', {}), side.get('geometry')
    seen, view = boxes.get(detection['detection_id']), views.get(detection['detection_id'])
    in_bowl = served_in(detection) != 'plate'
    if not seen or not (views or flat_card):
        return rough
    try:
        if seen.get('on_food') and not in_bowl:
            raise ValueError('side_on_food')
        if view and view.get('mixed'):
            raise ValueError('side_mixed')
        if not (view or flat_card):
            raise ValueError('side_container_box_missing' if in_bowl else 'side_height_not_measurable')
        if (in_bowl or not view) and detection['detection_id'] in _hidden(boxes):
            raise ValueError('side_front_hidden')
        both = multi_view_volume(detection['class_name'], box, card_box, seen['food'], view or flat_card,
                                 detection.get('container'), seen.get('container'), detection.get('shape'))
    except ValueError as error:
        row['notes'].append(str(error).split(':')[0])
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
    side: a side photo's {'boxes': as recognize_side_view gives them, 'views': as side_views does, 'geometry':
    side_view_geometry(...) of a flat card}, one of the last two or both; dishes it covers get their thickness measured
    (multi_view.py) instead of assumed.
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
