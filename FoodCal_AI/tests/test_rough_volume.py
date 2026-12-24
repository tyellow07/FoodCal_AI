"""Rough volume x density for the web page: synthetic boxes and placeholder reference rows, not food data."""
import csv
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from src.portion.rough_volume import (FOOD_TEMPLATES, GENERIC_TEMPLATES, REFERENCE_COLUMNS, SHAPE_THICKNESS,
                                      cm_per_px, kcal_for_grams, load_food_reference, rough_portion, rough_volume)
from src.ui.explain import FOOD_NAMES
from src.ui.portions import (LOOKS, allocate_ingredient_grams, ingredient_subtitle, left_out, manual_ingredient,
                             note_text, portion_rows, range_text, read_food_reference_csv, scale_dish_ingredients)

CARD = [100, 100, 956, 639.8]  # 856 x 539.8 px: exactly 0.01 cm per pixel


def reference_rows():
    """Placeholder numbers with example.org sources, not published values."""
    def row(food, grams='', volume='', kcal=''):
        return {'food': food, 'grams': grams, 'volume_ml': volume,
                'density_source_url': 'https://example.org/d/' + food if grams else '',
                'kcal_per_100g': kcal, 'kcal_source_url': 'https://example.org/k/' + food if kcal else '',
                'retrieved_at': '2026-11-20', 'entered_by': 'synthetic-entry'}
    return [row('cooked_rice_region', '200', '250', '150'), row('beef_noodles', '250', '250', '80'),
            row('cold_noodle', '150', '250')]


def item(detection_id, food, box):
    return {'detection_id': detection_id, 'class_name': food,
            'bounding_box': dict(zip(('x_min', 'y_min', 'x_max', 'y_max'), box))}


class RoughVolumeTests(unittest.TestCase):
    def test_every_class_and_ingredient_has_a_template_and_a_chinese_name(self):
        self.assertEqual(set(FOOD_TEMPLATES), set(FOOD_NAMES))

    def test_card_sets_the_scale(self):
        self.assertEqual(cm_per_px(CARD), Decimal('0.01'))
        for bad, code in (([0, 0, 500, 500], 'card_box_shape_not_a_card'), ([0, 0, 0, 10], 'invalid_card_box'),
                          ([0, 0, 'x', 10], 'invalid_card_box'), ([0, 0, 1], 'invalid_card_box')):
            with self.assertRaises(ValueError) as caught:
                cm_per_px(bad)
            self.assertEqual(str(caught.exception), code)

    def test_plate_food_is_area_times_fill_times_thickness(self):
        volume = rough_volume('cooked_rice_region', [0, 0, 1000, 1000], CARD)  # 10 x 10 cm
        self.assertEqual(volume['shape'], 'plate')
        self.assertEqual(volume['volume_ml'], {'low': Decimal(90), 'mid': Decimal(151), 'high': Decimal(255)})
        self.assertFalse(volume['coverage_validated'])

    def test_container_seen_in_the_photo_wins_over_a_mismatched_key(self):
        as_bowl = rough_volume('braised_napa_cabbage', [0, 0, 1000, 1000], CARD)
        on_plate = rough_volume('braised_napa_cabbage', [0, 0, 1000, 1000], CARD, container='plate')
        self.assertEqual((as_bowl['shape'], on_plate['shape']), ('bowl', 'plate'))

    def test_flat_and_heaped_ingredients_get_their_own_thickness(self):
        # Ingredient boxes (Gemini since 2026-11-26): 10 x 10 cm of teriyaki chicken laid flat is thinner than the
        # same box of heaped stir-fried cabbage, and both differ from the look-unknown generic plate.
        box = [0, 0, 1000, 1000]
        flat = rough_volume('teriyaki_chicken', box, CARD, container='plate', shape='flat')
        mound = rough_volume('stir_fried_cabbage', box, CARD, container='plate', shape='mound')
        unknown = rough_volume('mystery_food', box, CARD, container='plate')
        self.assertEqual(flat['assumptions']['thickness_cm'], SHAPE_THICKNESS['flat'])
        self.assertEqual(mound['assumptions']['thickness_cm'], SHAPE_THICKNESS['mound'])
        self.assertEqual(unknown['assumptions']['thickness_cm'], GENERIC_TEMPLATES['plate'][1])
        self.assertEqual(flat['volume_ml'], {'low': Decimal(30), 'mid': Decimal(71), 'high': Decimal(170)})
        self.assertEqual(mound['volume_ml'], {'low': Decimal(90), 'mid': Decimal(175), 'high': Decimal(340)})
        self.assertLess(flat['volume_ml']['mid'], unknown['volume_ml']['mid'])
        self.assertLess(unknown['volume_ml']['mid'], mound['volume_ml']['mid'])
        # A food's own template knows it better than the look: rice stays rice whatever Gemini calls it.
        rice = rough_volume('cooked_rice_region', box, CARD, container='plate', shape='flat')
        self.assertEqual(rice['assumptions']['thickness_cm'], FOOD_TEMPLATES['cooked_rice_region'][1])
        # A known bowl key seen on a plate uses the generic plate, so the look applies to it too.
        on_plate = rough_volume('braised_napa_cabbage', box, CARD, container='plate', shape='mound')
        self.assertEqual(on_plate['assumptions']['thickness_cm'], SHAPE_THICKNESS['mound'])
        # The look never changes bowls and cups.
        self.assertEqual(rough_volume('mystery_soup', box, CARD, container='bowl', shape='flat')['shape'], 'bowl')

    def test_bowl_food_uses_rim_diameter_depth_and_fill(self):
        volume = rough_volume('beef_noodles', [0, 0, 1600, 1600], CARD)  # 16 cm bowl
        self.assertEqual(volume['assumptions']['rim_diameter_cm'], Decimal('16.0'))
        self.assertEqual((volume['volume_ml']['low'], volume['volume_ml']['high']), (Decimal(392), Decimal(966)))
        with self.assertRaises(ValueError):
            rough_volume('pizza', [0, 0, 10, 10], CARD)

    def test_drink_cup_corrects_the_rim_seen_from_above(self):
        # A 700 mL shop cup (精裕 90U-700: 9 cm rim, 17.7 cm tall) seen from a phone 40 cm up looks 16.1 cm wide at
        # the card's scale; the range must hold what it serves (about 650 mL) without counting that 16 cm rim.
        seen = 9 * 40 / (40 - 17.7)
        volume = rough_volume('bubble_milk_tea', [0, 0, round(seen * 100), round(seen * 100)], CARD)
        self.assertEqual(volume['shape'], 'cup')
        self.assertTrue(volume['volume_ml']['low'] <= 650 <= volume['volume_ml']['high'], volume['volume_ml'])
        self.assertLess(volume['volume_ml']['high'], 1000)  # the uncorrected 16 cm rim would give over 2 L
        on_plate = rough_volume('bubble_milk_tea', [0, 0, 900, 900], CARD, container='plate')
        self.assertEqual(on_plate['shape'], 'plate')  # what the photo shows wins, as for bowls

    def test_whole_item_is_an_ellipsoid_in_its_box(self):
        # A 7.62 cm apple (USDA medium, 3 in) seen from 40 cm: its widest part is 3.8 cm up, so it looks 8.4 cm wide.
        seen = 7.62 * 40 / (40 - 3.81)
        box = [0, 0, round(seen * 100), round(seen * 100)]
        whole = rough_volume('mystery_fruit', box, CARD, container='plate', shape='whole')
        self.assertEqual(whole['shape'], 'whole')
        true_ml = 4 / 3 * 3.14159 * 3.81 ** 3
        self.assertTrue(whole['volume_ml']['low'] <= true_ml <= whole['volume_ml']['high'], whole['volume_ml'])
        flat = rough_volume('mystery_fruit', box, CARD, container='plate')
        self.assertLess(flat['volume_ml']['high'], true_ml)  # the plate layer would miss most of a whole fruit
        cup = rough_volume('bubble_milk_tea', box, CARD, shape='whole')
        self.assertEqual(cup['shape'], 'cup')  # whole applies to plate foods only

    def test_whole_fruit_rows_count_only_the_edible_part(self):
        seen = 7.62 * 40 / (40 - 3.81)
        apple = dict(item(1, 'mystery_fruit', [0, 0, round(seen * 100), round(seen * 100)]), container='plate',
                     shape='whole', components=[('apple', 100)], cooking_method='none')
        rows, total, missing = portion_rows([apple], CARD, {}, {})
        grams = rows[0]['grams']
        self.assertTrue(grams['low'] <= 182 <= grams['high'] + 5, grams)  # USDA 9003: medium apple 182 g edible
        self.assertEqual(rows[0]['nutrition']['density'], Decimal('0.78'))  # 0.95 x (1 - 17.8% core and peel)

    def test_reference_table_needs_sources(self):
        table = load_food_reference(reference_rows())
        self.assertEqual(table['cooked_rice_region']['density'], Decimal('0.800'))
        self.assertEqual(table['cooked_rice_region']['kcal_per_100g'], Decimal('150'))
        self.assertIsNone(table['cold_noodle']['kcal_per_100g'])
        def changed(**values):
            rows = reference_rows()
            rows[0].update(values)
            return rows
        for rows in (changed(density_source_url=''), changed(kcal_source_url='example.org'), changed(grams='0'),
                     changed(grams='10', volume_ml='1'), changed(kcal_per_100g='2000'), changed(retrieved_at='today'),
                     changed(entered_by=''), reference_rows() + reference_rows()[:1], [{'food': 'x'}]):
            with self.assertRaises(ValueError, msg=rows):
                load_food_reference(rows)

    def test_grams_and_kcal_follow_volume(self):
        table = load_food_reference(reference_rows())
        portion = rough_portion('cooked_rice_region', [0, 0, 1000, 1000], CARD, table)
        self.assertEqual(portion['grams'], {'low': Decimal(72), 'mid': Decimal(121), 'high': Decimal(204)})
        self.assertEqual((portion['kcal']['low'], portion['kcal']['high']), (Decimal(108), Decimal(306)))
        self.assertIsNone(rough_portion('cold_noodle', [0, 0, 1000, 1000], CARD, table)['kcal'])
        self.assertIsNone(rough_portion('loofah', [0, 0, 1000, 1000], CARD, table)['grams'])
        self.assertEqual(kcal_for_grams(200, table['cooked_rice_region']), Decimal(300))
        self.assertIsNone(kcal_for_grams(200, table['cold_noodle']))


class PortionRowsTests(unittest.TestCase):
    def setUp(self):
        self.table = load_food_reference(reference_rows())
        self.items = [item(1, 'cooked_rice_region', [0, 0, 1000, 1000]), item('M1', 'beef_noodles', [0, 0, 1600, 1600])]

    def test_without_a_card_only_typed_grams_count(self):
        rows, total, missing = portion_rows(self.items, None, self.table, {})
        self.assertEqual([r['notes'] for r in rows], [['card_missing'], ['card_missing']])
        self.assertIsNone(total)
        self.assertEqual(missing, ['熟米飯（cooked_rice_region）', '牛肉麵（beef_noodles）'])
        # One typed weight counts at once; the dish still without one is named, not waited for.
        rows, total, missing = portion_rows(self.items, None, self.table, {1: 200})
        self.assertEqual((total['mid'], total['hidden']['mid']), (Decimal(366), 0))
        self.assertEqual(missing, ['牛肉麵（beef_noodles）'])
        self.assertEqual(left_out(rows), (['牛肉麵（beef_noodles）'], []))
        rows, total, missing = portion_rows(self.items, None, self.table, {1: 0, 'M1': 500})
        self.assertEqual((rows[0]['grams_source'], rows[0]['kcal']['mid'], missing), ('user', 0, []))  # 0 g is typed too
        self.assertEqual(portion_rows(self.items, CARD, self.table, {1: 0})[0][0]['kcal']['mid'], 0)  # not the estimate
        rows, total, _ = portion_rows(self.items, None, self.table, {1: 200, 'M1': 500.0})
        self.assertEqual(rows[0]['grams_source'], 'user')
        # Known dishes use the nutrition model (TFDA white rice 183 kcal / 100 g), not the placeholder table.
        self.assertEqual(rows[0]['kcal'], {'low': Decimal(366), 'mid': Decimal(366), 'high': Decimal(366)})
        self.assertEqual(rows[0]['hidden_kcal'], {'low': 0, 'mid': 0, 'high': 0})
        self.assertEqual(rows[0]['notes'], [])
        self.assertGreater(rows[1]['hidden_kcal']['high'], rows[1]['hidden_kcal']['low'])  # soup oil range
        self.assertEqual(total['mid'], total['visible']['mid'] + total['hidden']['mid'])

    def test_hand_added_ingredient_counts_like_a_recognised_one(self):
        """An ingredient added by hand (tofu, braised, laid flat) is measured and counted by the nutrition model."""
        tofu = {'detection_id': 'M2', **manual_ingredient('tofu', 'braised', 'flat'),
                'bounding_box': dict(zip(('x_min', 'y_min', 'x_max', 'y_max'), (0, 0, 1000, 1000)))}
        [row], total, missing = portion_rows([tofu], CARD, {}, {})
        self.assertEqual(missing, [])
        self.assertEqual(row['volume_ml'], rough_volume('x', [0, 0, 1000, 1000], CARD, 'plate', 'flat')['volume_ml'])
        self.assertEqual(row['grams']['mid'], row['volume_ml']['mid'])  # TFDA tofu row: density 1.0
        self.assertEqual(row['kcal']['mid'], (row['grams']['mid'] * Decimal('0.88')).quantize(Decimal('1')))  # 88 kcal
        self.assertGreater(row['hidden_kcal']['high'], 0)  # braising sugar, recipe-based
        self.assertEqual(row['name'], '豆腐')
        bowl = manual_ingredient('clear_broth', 'soup', 'bowl')
        self.assertEqual((bowl['container'], 'shape' in bowl), ('bowl', False))
        self.assertEqual(manual_ingredient('tofu', 'no_such_method', 'mound')['cooking_method'], 'none')
        for bad in (('unicorn', 'none', 'flat'), ('tofu', 'none', 'sideways')):
            with self.assertRaises(ValueError):
                manual_ingredient(*bad)
        self.assertEqual(set(LOOKS), {'mound', 'flat', 'whole', 'bowl', 'cup'})

    def test_with_a_card_rough_values_and_total(self):
        rows, total, missing = portion_rows(self.items, CARD, self.table, {1: None})
        self.assertEqual(rows[0]['grams_source'], 'rough')
        self.assertEqual(rows[0]['grams']['mid'], (rows[0]['volume_ml']['mid'] * Decimal('0.79')).quantize(Decimal('1')))
        self.assertEqual(total['low'], sum(r['kcal']['low'] + r['hidden_kcal']['low'] for r in rows))
        self.assertEqual(missing, [])
        mystery = dict(item(2, 'mystery_food', [0, 0, 500, 500]), container='plate')
        for card, typed in ((CARD, {}), (CARD, {2: 90}), (None, {1: 200, 'M1': 500})):
            rows, total, missing = portion_rows(self.items + [mystery], card, self.table, typed)
            self.assertEqual(rows[2]['notes'], ['kcal_missing'])  # neither the card nor a weight would help
            self.assertIsNone(rows[2]['kcal'])
            self.assertEqual(missing, ['mystery_food'])
            self.assertEqual(left_out(rows), ([], ['mystery_food']))
            self.assertEqual(total, portion_rows(self.items, card, self.table, typed)[1])  # the others still add up

    def test_text_helpers(self):
        self.assertEqual(range_text(None, 'g'), '—')
        self.assertEqual(range_text({'low': 1, 'mid': 1, 'high': 1}, 'g'), '1 g')
        self.assertEqual(range_text({'low': 1, 'mid': 2, 'high': 4}, 'g'), '約 2 g（1–4）')
        self.assertIn('比例尺卡片', note_text('card_missing'))
        self.assertNotEqual(note_text('invalid_food_box'), 'invalid_food_box')

    def test_reference_csv(self):
        template = Path(__file__).resolve().parents[1] / 'docs/examples/food_reference_template.csv'
        self.assertEqual(template.read_text(encoding='utf-8').strip().split(','), list(REFERENCE_COLUMNS))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'food_reference.csv'
            self.assertEqual(read_food_reference_csv(path), {})
            with path.open('w', encoding='utf-8', newline='') as handle:
                writer = csv.DictWriter(handle, REFERENCE_COLUMNS)
                writer.writeheader()
                writer.writerows(reference_rows())
            self.assertEqual(read_food_reference_csv(path), self.table)
            path.write_text('food,grams\nx,1\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                read_food_reference_csv(path)

    def test_allocate_ingredient_grams_sums_exactly_and_folds_diff_into_largest(self):
        self.assertEqual(allocate_ingredient_grams(100, [('a', 33), ('b', 33), ('c', 34)]), [33, 33, 34])
        # 101 * (33, 33, 34)% = (33.33, 33.33, 34.34) -> round to (33, 33, 34) = 100, diff +1 absorbed by largest ('c').
        alloc = allocate_ingredient_grams(101, [('a', 33), ('b', 33), ('c', 34)])
        self.assertEqual(sum(alloc), 101)
        self.assertEqual(alloc, [33, 33, 35])
        # Negative rounding diff: 101 split equally (1, 1, 1) -> (34, 34, 34) = 102, diff -1 absorbed by first largest.
        equal_alloc = allocate_ingredient_grams(101, [('a', 1), ('b', 1), ('c', 1)])
        self.assertEqual(sum(equal_alloc), 101)
        self.assertEqual(equal_alloc, [33, 34, 34])
        # 400 g Hui Fan split: 55% / 15% / 18% / 12% -> exact integers 220, 60, 72, 48.
        self.assertEqual(allocate_ingredient_grams(400, [('r', 55), ('e', 15), ('p', 18), ('v', 12)]), [220, 60, 72, 48])
        # Odd total with rounding remainder folds remainder into largest share ('r').
        odd = allocate_ingredient_grams(333, [('r', 55), ('e', 15), ('p', 18), ('v', 12)])
        self.assertEqual(sum(odd), 333)
        self.assertTrue(all(isinstance(v, int) and v >= 0 for v in odd))
        self.assertEqual(allocate_ingredient_grams(0, [('r', 55), ('e', 45)]), [0, 0])
        self.assertEqual(allocate_ingredient_grams(None, [('r', 55), ('e', 45)]), [None, None])

    def test_single_and_missing_components_fallback_to_one_ingredient(self):
        rice = {**item('G1', 'cooked_rice_region', [0, 0, 1000, 1000]),
                'display_name': '白飯', 'components': [('cooked_rice', 100)], 'cooking_method': 'none'}
        custom_ref = {**item('G2', 'custom_cake', [0, 0, 1000, 1000]), 'display_name': '起司蛋糕', 'container': 'plate'}
        ref = {'custom_cake': {'density': Decimal('0.8'), 'kcal_per_100g': Decimal('300')}}
        rows, _, _ = portion_rows([rice, custom_ref], CARD, ref, {})
        # Single-component dish -> 1 ingredient entry matching dish total; subtitle omitted when identical to dish name.
        self.assertEqual(len(rows[0]['ingredients']), 1)
        self.assertEqual(rows[0]['ingredients'][0]['estimated_grams'], int(rows[0]['grams']['mid']))
        self.assertEqual(ingredient_subtitle(rows[0]), '')
        # Dish without components/recipe -> falls back to 1 ingredient row representing the dish itself.
        self.assertEqual(len(rows[1]['ingredients']), 1)
        self.assertEqual(rows[1]['ingredients'][0]['name'], '起司蛋糕')
        self.assertEqual(rows[1]['ingredients'][0]['estimated_grams'], int(rows[1]['grams']['mid']))

    def test_ingredient_edits_recalculate_total_kcal_nutrients_cooking_and_scaling(self):
        hui_fan = {
            **item('G1', 'other', [0, 0, 1200, 1200]),
            'display_name': '什錦燴飯',
            'container': 'bowl',
            'components': [('cooked_rice', 55), ('egg', 15), ('pork', 18), ('leafy_vegetable', 12)],
            'cooking_method': 'stir_fried',
        }
        [base], _, _ = portion_rows([hui_fan], CARD, {}, {})
        self.assertEqual(len(base['ingredients']), 4)
        self.assertEqual(sum(i['estimated_grams'] for i in base['ingredients']), int(base['grams']['mid']))
        self.assertIn('白飯', ingredient_subtitle(base))
        self.assertIn('蛋', ingredient_subtitle(base))

        # 1. Edit a single ingredient (rice -> 150 g): dish total, kcal, macros, nutrients and cooking oil update.
        orig_other = sum(i['estimated_grams'] for i in base['ingredients'][1:])
        [edited], _, _ = portion_rows([hui_fan], CARD, {}, {}, None, {'G1': {'grams': {'c0': 150}}})
        self.assertEqual(edited['grams']['mid'], Decimal(150 + orig_other))
        self.assertEqual(edited['grams_source'], 'user')
        self.assertTrue(edited['ingredients'][0]['is_edited'])
        self.assertFalse(edited['ingredients'][1]['is_edited'])
        self.assertNotEqual(edited['kcal']['mid'], base['kcal']['mid'])
        self.assertGreater(edited['hidden_kcal']['mid'], 0)

        # 2. Add an ingredient with blank TFDA cells (braised_pork_mince, 50 g) -> updates total & flags partial ('≥').
        [added], _, _ = portion_rows(
            [hui_fan], CARD, {}, {}, None,
            {'G1': {'grams': {'u1': 50}, 'added': [{'id': 'u1', 'ingredient_key': 'braised_pork_mince', 'grams': 50}]}},
        )
        self.assertEqual(added['grams']['mid'], base['grams']['mid'] + Decimal(50))
        self.assertTrue(added['nutrients']['sugar_g']['partial'])
        self.assertTrue(added['nutrients']['fiber_g']['partial'])

        # 3. Remove an ingredient (egg = c1) -> drops egg grams and recalculates.
        egg_g = base['ingredients'][1]['estimated_grams']
        [removed], _, _ = portion_rows([hui_fan], CARD, {}, {}, None, {'G1': {'removed': {'c1'}}})
        self.assertEqual(len(removed['ingredients']), 3)
        self.assertEqual(removed['grams']['mid'], base['grams']['mid'] - Decimal(egg_g))

        # 4. Zero an ingredient (c1 = 0 g) -> equivalent gram total and omitted from photo subtitle.
        [zeroed], _, _ = portion_rows([hui_fan], CARD, {}, {}, None, {'G1': {'grams': {'c1': 0}}})
        self.assertEqual(zeroed['grams']['mid'], base['grams']['mid'] - Decimal(egg_g))
        self.assertNotIn('蛋', ingredient_subtitle(zeroed))

        # 5. Direct total override (300 g) scales all 4 ingredients proportionally to integers summing to 300.
        [scaled_row], _, _ = portion_rows([hui_fan], CARD, {}, {'G1': 300})
        self.assertEqual(scaled_row['grams']['mid'], Decimal(300))
        self.assertEqual(sum(i['grams'] for i in scaled_row['ingredients']), 300)
        self.assertEqual([i['grams'] for i in scaled_row['ingredients']], [165, 45, 54, 36])
        self.assertEqual(sum(scale_dish_ingredients(base['ingredients'], 250).values()), 250)

    def test_layered_bowl_rebalancing_only_applies_to_layered_bowls_and_keeps_user_edits(self):
        # Identical bowl box + inflated 2D topping shares (egg 30%, beef 25%, bok_choy 15% = 70% toppings).
        inflated = {
            'detection_id': 'G1', 'class_name': 'beef_egg_rice', 'display_name': '滑蛋牛肉燴飯',
            'container': 'bowl', 'cooking_method': 'thickened_gravy',
            'components': [('cooked_rice', 20), ('gravy_sauce', 10), ('egg', 30), ('beef', 25), ('bok_choy', 15)],
            'bounding_box': {'x_min': 0, 'y_min': 0, 'x_max': 1600, 'y_max': 1600},
        }
        [layered], _, _ = portion_rows([{**inflated, 'bowl_structure': 'layered'}], CARD, {}, {})
        [mixed], _, _ = portion_rows([{**inflated, 'bowl_structure': 'mixed'}], CARD, {}, {})
        [plate], _, _ = portion_rows([{**inflated, 'container': 'plate', 'bowl_structure': 'layered'}], CARD, {}, {})
        g_by_key = lambda row: {i['ingredient_key']: i['grams'] for i in row['ingredients']}
        lay_g, mix_g, plt_g = g_by_key(layered), g_by_key(mixed), g_by_key(plate)
        # Layered bowl caps combined toppings (~1 cm surface layer) and increases rice share compared to mixed/plate.
        self.assertLess(lay_g['egg'] + lay_g['beef'] + lay_g['bok_choy'],
                        mix_g['egg'] + mix_g['beef'] + mix_g['bok_choy'])
        self.assertGreater(lay_g['cooked_rice'], mix_g['cooked_rice'])
        self.assertGreater(plt_g['egg'] / sum(plt_g.values()), 0.25)  # plate dishes stay untouched
        # User edits override rebalanced estimates cleanly.
        [user_edited], _, _ = portion_rows([{**inflated, 'bowl_structure': 'layered'}], CARD, {}, {}, None,
                                           {'G1': {'grams': {'c2': 120}}})
        self.assertEqual(g_by_key(user_edited)['egg'], 120)


if __name__ == '__main__':
    unittest.main()
