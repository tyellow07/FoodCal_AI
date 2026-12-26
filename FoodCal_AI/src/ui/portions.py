"""Rough portion rows for the web page: card-scaled volume x density, or grams the user typed in.

Pure functions only (no Streamlit), so the page logic is unit-tested. Every number here is rough (粗估):
shape templates and published densities, never validated against weighed food. The strict
photo_energy_estimate result is not touched.
"""
import csv
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path
import pickle
import re

from src.portion.bowl_profile import (trace_profile_mound_power, trace_profile_vessel, trace_top_fill,
                                      trace_top_footprint)
from src.portion.multi_view import front_hidden, multi_view_volume, profile_measure, profile_volume
from src.portion.plate_rim import trace_rim
from src.portion.plate_view import bowl_view, plate_views
from src.portion.nutrition_model import (COOKING_METHODS, DEFAULT_COMPONENTS, INGREDIENTS, empty_nutrients,
                                         energy_for_grams, food_nutrition, fuse_recipe_prior, macros_for_grams,
                                         nutrients_for_grams, nutrition_for_ingredients)
from src.portion.rough_volume import (REFERENCE_COLUMNS, cm_per_px, kcal_for_grams, load_food_reference, rough_portion,
                                      template_for)
from .explain import dish_name, ingredient_name
from .i18n import t

NOTES = {
    'card_missing': '先在照片上標出學生證，才能估體積',
    'card_box_shape_not_a_card': '標出的形狀不像學生證（長寬約 1.6 : 1），請拖動角落調整或重點',
    'invalid_card_box': '學生證的位置不正確，請重新標',
    'invalid_food_box': '食物的框不正確，請重新框一次',
    'no_shape_template': '這道菜還沒有形狀模板，請自己填重量',
    'kcal_missing': '食材表裡還沒有，沒算進合計',
    'composition_partly_unknown': '有些成分不在食材表裡，熱量只算認得的部分',
    'side_container_box_missing': '斜視照沒有框到整個碗或杯子，這道菜仍用單張照片估',
    'side_height_not_measurable': '斜視照量不出這道菜的厚度，仍用單張照片估',
    'side_front_hidden': '斜視照裡這道菜的前緣被別的菜擋住，仍用單張照片估',
    'side_mixed': '斜視照裡這道菜和後面的菜分不開，仍用單張照片估',
    'side_on_food': '這道菜疊在或靠在別的菜上，斜視照量不出它自己的厚度，仍用單張照片估',
    'side_bowl_not_measurable': '斜視照量不出碗或杯子的深度，仍用單張照片估',
    'profile_not_measurable': '側視照量不出這道菜，改用其他照片估',
    'invalid_side_box': '斜視照的框不正確，這道菜仍用單張照片估',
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


def _resolved_components(item, *, rim_cm=None, volume_ml=None):
    """(components, method_key) after general Recipe Prior Fusion (leaves single items and default recipes intact)."""
    raw, method = item.get('components'), item.get('cooking_method')
    from_default = False
    if not raw and item.get('class_name') in DEFAULT_COMPONENTS:
        raw, default_method = DEFAULT_COMPONENTS[item['class_name']]
        method = method or default_method
        from_default = True
    method_key = method if method in COOKING_METHODS else 'none'
    if raw and not from_default:
        raw = fuse_recipe_prior(
            raw, method_key,
            container=item.get('container') or 'plate',
            class_name=item.get('class_name'),
            bowl_structure=item.get('bowl_structure'),
            rim_cm=rim_cm, volume_ml=volume_ml,
            layers=item.get('component_layers'),
        )
    return raw, method_key


def nutrition_of(item, *, rim_cm=None, volume_ml=None):
    """Composition (from Gemini, fused with general dish-family recipe priors, else default) -> food_nutrition or None.

    A food Gemini saw whole or in its peel (shape 'whole') is weighed by its outline, so only edible grams count.
    """
    components, method = _resolved_components(item, rim_cm=rim_cm, volume_ml=volume_ml)
    if not components:
        return None
    return food_nutrition(components, method, item.get('shape') == 'whole')


def short_ingredient_name(key):
    """Concise localized ingredient name without trailing parenthetical qualifiers, for photo pill subtitles."""
    name = ingredient_name(key)
    short = re.sub(r'\s*[（(][^）)]*[）)]\s*$', '', name).strip()
    return short or name


def dish_components(item, *, rim_cm=None, volume_ml=None):
    """Normalized ([(ingredient_key, share), ...], cooking_method) for a dish, merging duplicate keys."""
    raw, method = _resolved_components(item, rim_cm=rim_cm, volume_ml=volume_ml)
    merged = {}
    for entry in raw or []:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        key, raw_share = entry
        if isinstance(raw_share, bool) or raw_share is None:
            continue
        try:
            share = Decimal(str(raw_share).strip())
        except ArithmeticError:
            continue
        if share.is_finite() and share > 0 and key in INGREDIENTS:
            merged[key] = merged.get(key, Decimal(0)) + share
    return list(merged.items()), method


def allocate_ingredient_grams(total_grams, weighted_items):
    """Split integer total_grams across [(id_or_key, weight), ...] so rounded integers sum exactly to total_grams.

    Any rounding remainder is folded into the largest-weight item while keeping every item >= 0.
    """
    if not weighted_items:
        return []
    if total_grams is None:
        return [None] * len(weighted_items)
    target = max(0, int(Decimal(str(total_grams)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)))
    weights = []
    for _, raw in weighted_items:
        try:
            weight = Decimal(str(raw))
        except ArithmeticError:
            weight = Decimal(0)
        weights.append(weight if weight.is_finite() and weight > 0 else Decimal(0))
    total_w = sum(weights, Decimal(0))
    if total_w <= 0:
        weights = [Decimal(1)] * len(weighted_items)
        total_w = Decimal(len(weighted_items))
    if target == 0:
        return [0] * len(weighted_items)
    allocated = [int((Decimal(target) * w / total_w).quantize(Decimal('1'), rounding=ROUND_HALF_UP)) for w in weights]
    diff = target - sum(allocated)
    if diff != 0:
        order = sorted(range(len(weights)), key=lambda i: (-weights[i], i))
        if diff > 0:
            allocated[order[0]] += diff
        else:
            rem = -diff
            for idx in order:
                take = min(allocated[idx], rem)
                allocated[idx] -= take
                rem -= take
                if rem == 0:
                    break
    return allocated


def scale_dish_ingredients(ingredients, new_total):
    """Proportionally scale active ingredient grams to integer new_total; returns {ing_id: int_grams}."""
    active = [ing for ing in ingredients if not ing.get('removed')]
    if not active:
        return {}
    any_edited = any(ing.get('is_edited') for ing in active)
    share_total = sum((ing.get('share') or Decimal(0) for ing in active), Decimal(0))
    use_shares = not any_edited and share_total > 0
    weights = []
    for ing in active:
        if use_shares:
            w = ing.get('share') or Decimal(0)
        else:
            w = ing.get('grams')
            if w is None or w <= 0:
                w = ing.get('estimated_grams') or ing.get('share') or 1
        weights.append((ing['id'], w))
    scaled = allocate_ingredient_grams(new_total, weights)
    return {ing['id']: g for ing, g in zip(active, scaled)}


def _build_dish_ingredients(detection, est_total, edits=None, typed_total=None, *, rim_cm=None, volume_ml=None):
    """Build unified per-ingredient breakdown list for any dish (multi-component, single-ingredient, or fallback).

    Returns (ingredients_list, method_key, has_edits).
    """
    edits = edits or {}
    edited_grams = edits.get('grams') or {}
    removed_ids = set(edits.get('removed') or ())
    added_entries = list(edits.get('added') or ())

    components, method = dish_components(detection, rim_cm=rim_cm, volume_ml=volume_ml)
    base_specs = ([(f'c{i}', key, ingredient_name(key), share) for i, (key, share) in enumerate(components)]
                  if components else [('c0', None, dish_name(detection), Decimal(100))])
    estimated_list = allocate_ingredient_grams(est_total, [(spec[0], spec[3]) for spec in base_specs])

    has_ing_edits = bool(edited_grams or removed_ids or added_entries)
    rows = []
    for (ing_id, key, name, share), est_g in zip(base_specs, estimated_list):
        if ing_id in removed_ids:
            continue
        user_g = edited_grams.get(ing_id)
        if user_g is not None:
            user_g = max(0, int(Decimal(str(user_g)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)))
        grams = user_g if user_g is not None else est_g
        rows.append({
            'id': ing_id, 'ingredient_key': key, 'name': name, 'share': share,
            'estimated_grams': est_g, 'grams': grams, 'user_grams': user_g,
            'is_edited': user_g is not None, 'source': 'detected', 'removed': False,
        })

    for idx, entry in enumerate(added_entries, 1):
        key = entry.get('ingredient_key')
        if key not in INGREDIENTS:
            continue
        ing_id = str(entry.get('id') or f'u{idx}')
        if ing_id in removed_ids:
            continue
        raw_g = edited_grams.get(ing_id, entry.get('grams', 0))
        grams = max(0, int(Decimal(str(0 if raw_g is None else raw_g)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)))
        rows.append({
            'id': ing_id, 'ingredient_key': key, 'name': ingredient_name(key), 'share': Decimal(0),
            'estimated_grams': None, 'grams': grams, 'user_grams': grams,
            'is_edited': True, 'source': 'user_added', 'removed': False,
        })

    # If the user typed a dish total directly without per-ingredient overrides, scale ingredients proportionally.
    if typed_total is not None and not has_ing_edits and rows:
        scaled = scale_dish_ingredients(rows, typed_total)
        for ing in rows:
            g = scaled[ing['id']]
            ing['grams'] = g
            ing['user_grams'] = g
            ing['is_edited'] = True

    return rows, method, has_ing_edits


def ingredient_subtitle(row):
    """Short localized ingredient list for photo outer callout pills (omitted when identical to the dish name)."""
    ingredients = [ing for ing in (row.get('ingredients') or []) if not ing.get('removed') and ing.get('grams') != 0]
    if not ingredients:
        return ''
    names = []
    for ing in ingredients:
        label = short_ingredient_name(ing['ingredient_key']) if ing.get('ingredient_key') in INGREDIENTS else ing['name']
        if label and label not in names:
            names.append(label)
    if len(names) == 1 and names[0].strip().lower() == str(row.get('name') or '').strip().lower():
        return ''
    return ' · '.join(names)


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


@lru_cache(maxsize=512)
def _volume_of(call):
    measure, args, options = pickle.loads(call)
    return measure(*args, **options)


def _volume(measure, *args, **options):
    """measure(...), remembered: the page asks for every dish again on each click, and the angles and outlines that
    span the range take a slow server a while. The result is shared, so it is read and never changed."""
    return _volume_of(pickle.dumps((measure, args, options)))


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
        both = _volume(multi_view_volume, detection['class_name'], box, card_box, seen['food'], view or flat_card,
                       detection.get('container'), seen.get('container'), detection.get('shape'),
                       side_rim_box_px=seen.get('rim'))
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


def _with_profile(row, rough, detection, box, card_box, side, profile, *, top_photo=None):
    """Replace volume with 3-view (top + oblique + vertical profile) or 2-view (top + vertical profile) when available."""
    profile = profile or {}
    p_geom, p_boxes = profile.get('geometry'), profile.get('boxes') or {}
    pbox = p_boxes.get(detection['detection_id'])
    if not p_geom or not pbox:
        return None
    kind = served_in(detection)
    p_photo = profile.get('photo') or {}
    pbox_use = pbox
    prof_elev = None
    mound_power = None
    top_fill = None
    top_box_use = box
    if kind == 'plate':
        p_img = p_photo.get('image')
        fbox_p = pbox.get('food')
        vessel = None
        if p_img and fbox_p is not None and not pbox.get('plate'):
            vessel = trace_profile_vessel(p_img, fbox_p, profile.get('card'))
            if vessel is not None:
                pbox_use = {**pbox, 'plate': vessel['plate'], 'base': vessel['base']}
                prof_elev = vessel['elev_deg']
        if p_img and fbox_p is not None:
            y_base = vessel['y_equator'] if vessel is not None else None
            mound_power = trace_profile_mound_power(p_img, fbox_p, y_base=y_base)
        if top_photo and top_photo.get('image'):
            fp = trace_top_footprint(top_photo['image'], box, top_photo.get('plate'))
            if fp is not None:
                top_fill = fp['fill']
                top_box_use = fp['box']
    try:
        measured = profile_measure(pbox_use, p_geom, container=kind,
                                   photo_size=p_photo.get('size'), lens=p_photo.get('lens'),
                                   profile_elev_deg=prof_elev)
        if mound_power is not None:
            measured['mound_power'] = mound_power
        if top_fill is not None:
            measured['top_fill'] = top_fill
        oblique = None
        if side:
            s_boxes = side.get('boxes') or {}
            seen = s_boxes.get(detection['detection_id'])
            s_view = (side.get('views') or {}).get(detection['detection_id']) or side.get('geometry')
            # How full a bowl is takes the oblique photo's angle and the bowl's whole edge, as in _with_side.
            if seen and (kind == 'plate' or (s_view and detection['detection_id'] not in _hidden(s_boxes))):
                oblique = {'food': seen.get('food'), 'container': seen.get('container'),
                           'rim': seen.get('rim'), 'geometry': s_view}
        both = _volume(profile_volume, detection['class_name'], top_box_use, card_box, measured,
                       detection.get('container'), detection.get('shape'), oblique=oblique,
                       top_photo={k: top_photo.get(k) for k in ('size', 'lens')} if top_photo else None)
    except ValueError:
        row['notes'].append('profile_not_measurable')  # not the oblique photo's codes: that one may still do
        return None
    single_grams = (_scale(rough['volume_ml'], row['nutrition']['density']) if row.get('nutrition') is not None
                    else rough.get('grams'))
    method_tag = '3view' if both['method'] == 'top+oblique+profile' else 'profile'
    row.update(volume_method=method_tag, single_volume_ml=rough['volume_ml'], single_grams=single_grams,
               height_cm=both['height_cm'], shape=both['shape'], profile_assumptions=both.get('assumptions'))
    rough = {**rough, 'volume_ml': both['volume_ml'], 'assumptions': {**(rough.get('assumptions') or {}),
                                                                      **(both.get('assumptions') or {})}}
    density = (rough.get('reference') or {}).get('density')
    if rough.get('grams') is not None and density is not None:
        rough['grams'] = _scale(both['volume_ml'], density)
        kcal = (rough.get('reference') or {}).get('kcal_per_100g')
        rough['kcal'] = _scale(rough['grams'], kcal / 100) if kcal is not None else None
    return rough


def portion_rows(items, card_box, reference, user_grams, side=None, ingredient_edits=None, profile=None, *,
                 top_photo=None):
    """(rows, total or None, missing names) for recognised and hand-added foods.

    Every dish row carries an 'ingredients' breakdown (integer grams summing to the dish total) plus exact 'macros'
    and 'nutrients'. Energy is split into 'kcal' (visible ingredients) and 'hidden_kcal' (recipe-based oil and sugar);
    the total carries both under 'visible' and 'hidden' next to its own low/mid/high.
    user_grams maps detection_id -> grams typed by the user (None means not typed; 0 is a weight like any other).
    ingredient_edits optionally maps detection_id -> {'grams': {ing_id: g}, 'removed': set, 'added': [...]}.
    profile optionally carries eye-level vertical profile {'geometry': vertical_card_scale(...), 'boxes': {...}}.
    """
    ingredient_edits = ingredient_edits or {}
    rows = []
    for detection in items:
        class_name, detection_id = detection['class_name'], detection['detection_id']
        box = _box(detection)
        nutrition = nutrition_of(detection)
        row = {'id': detection_id, 'class_name': class_name,
               'name': dish_name(detection),
               'volume_ml': None, 'grams': None, 'grams_source': None, 'kcal': None, 'hidden_kcal': None,
               'nutrition': nutrition, 'macros': None, 'nutrients': None, 'ingredients': [], 'ingredients_edited': False,
               'notes': [], 'volume_method': 'top', 'single_volume_ml': None,
               'single_grams': None, 'height_cm': None, 'shape': None, 'profile_assumptions': None}
        rim_cm_val = volume_ml_val = None
        if card_box is None:
            row['notes'].append('card_missing')
        else:
            try:
                rough = rough_portion(class_name, box, card_box, reference, detection.get('container'),
                                      detection.get('shape'))
            except ValueError as error:
                row['notes'].append(str(error).split(':')[0])
            else:
                fused = _with_profile(row, rough, detection, box, card_box, side, profile, top_photo=top_photo)
                rough = fused if fused is not None else _with_side(row, rough, detection, box, card_box, side)
                row['volume_ml'] = rough['volume_ml']
                assump = rough.get('assumptions') or {}
                rim_cm_val = assump.get('rim_diameter_cm')
                volume_ml_val = rough['volume_ml']['mid'] if rough.get('volume_ml') else None
                if detection.get('container') == 'bowl' and detection.get('bowl_structure') == 'layered':
                    nutrition = nutrition_of(detection, rim_cm=rim_cm_val, volume_ml=volume_ml_val)
                    row['nutrition'] = nutrition
                    if row['single_volume_ml'] is not None and nutrition is not None:
                        row['single_grams'] = _scale(row['single_volume_ml'], nutrition['density'])
                if nutrition is not None:
                    row['grams'], row['grams_source'] = _scale(rough['volume_ml'], nutrition['density']), 'rough'
                    row['kcal'], row['hidden_kcal'] = energy_for_grams(row['grams'], nutrition)
                elif rough['grams'] is not None:
                    row['grams'], row['grams_source'] = rough['grams'], 'rough'
                    row['kcal'] = rough['kcal']

        est_total = row['grams']['mid'] if row['grams'] is not None else None
        typed = user_grams.get(detection_id)
        edits = ingredient_edits.get(detection_id)
        ingredients, method_key, has_ing_edits = _build_dish_ingredients(
            detection, est_total, edits, typed, rim_cm=rim_cm_val, volume_ml=volume_ml_val
        )
        row['ingredients'] = ingredients
        row['ingredients_edited'] = has_ing_edits or typed is not None

        if has_ing_edits:
            concrete = [ing for ing in ingredients if ing['grams'] is not None]
            all_removed = len(ingredients) == 0
            if all_removed:
                row['grams'], row['grams_source'] = _point(Decimal(0)), 'user'
                row['kcal'], row['hidden_kcal'] = _point(Decimal(0)), _point(Decimal(0))
                row['macros'] = {'protein': Decimal('0.0'), 'carb': Decimal('0.0'), 'fat': Decimal('0.0')}
                row['nutrients'] = empty_nutrients()
                row['nutrition'] = None
                row['notes'] = [n for n in row['notes'] if n not in ('card_missing', 'no_shape_template', 'kcal_missing')]
            elif concrete:
                total_g = sum(ing['grams'] for ing in concrete)
                row['grams'], row['grams_source'] = _point(Decimal(total_g)), 'user'
                tfda_pairs = [(ing['ingredient_key'], ing['grams']) for ing in concrete
                              if ing['ingredient_key'] in INGREDIENTS]
                unknown_pairs = [(ing['ingredient_key'] or ing['name'], ing['grams']) for ing in concrete
                                 if ing['ingredient_key'] not in INGREDIENTS]
                if tfda_pairs:
                    calc = nutrition_for_ingredients(tfda_pairs + unknown_pairs, method_key,
                                                     whole=detection.get('shape') == 'whole')
                    row['kcal'], row['hidden_kcal'] = calc['kcal'], calc['hidden_kcal']
                    row['macros'], row['nutrients'] = calc['macros'], calc['nutrients']
                    row['nutrition'] = calc['nutrition']
                    row['notes'] = [n for n in row['notes']
                                    if n not in ('card_missing', 'no_shape_template', 'kcal_missing')]
                    if calc['known_share'] < Decimal('0.8'):
                        row['notes'].append('composition_partly_unknown')
                else:
                    kcal = kcal_for_grams(Decimal(total_g), (reference or {}).get(class_name))
                    row['kcal'], row['hidden_kcal'] = (_point(kcal) if kcal is not None else None), None
                    row['notes'] = [n for n in row['notes'] if n not in ('card_missing', 'no_shape_template')]
        elif typed is not None:
            grams = Decimal(str(typed)).quantize(Decimal('1'))
            row['grams'], row['grams_source'] = _point(grams), 'user'
            if nutrition is not None:
                row['kcal'], row['hidden_kcal'] = energy_for_grams(row['grams'], nutrition)
            else:
                kcal = kcal_for_grams(grams, (reference or {}).get(class_name))
                row['kcal'], row['hidden_kcal'] = (_point(kcal) if kcal is not None else None), None
            row['notes'] = [n for n in row['notes'] if n not in ('card_missing', 'no_shape_template')]

        if row['macros'] is None and row['nutrition'] is not None and row['grams'] is not None:
            row['macros'] = macros_for_grams(row['grams'], row['nutrition'])
            row['nutrients'] = nutrients_for_grams(row['grams'], row['nutrition'])

        if (not has_ing_edits and nutrition is None
                and ((reference or {}).get(class_name) or {}).get('kcal_per_100g') is None):
            row['notes'] = ['kcal_missing']  # neither a card nor a typed weight gives it calories, so ask for none
        elif (has_ing_edits and row['kcal'] is None
              and ((reference or {}).get(class_name) or {}).get('kcal_per_100g') is None):
            row['notes'] = ['kcal_missing']
        if not has_ing_edits and nutrition is not None and nutrition['known_share'] < Decimal('0.8'):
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
