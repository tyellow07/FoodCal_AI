"""Nutrition model: visible ingredient energy plus recipe-based hidden oil and sugar, kept apart."""
from decimal import Decimal
import unittest

from src.portion.nutrition_model import (BASE_STAPLE_KEYS, BONE_IN_REFUSE, CONDIMENT_KEYS, COOKING_METHODS, DEFAULT_COMPONENTS,
                                         INGREDIENTS, MACROS, MICRO_NOTES, MICROS, NUTRIENTS, SAUCE_LIQUID_KEYS,
                                         SEASONING_SODIUM, WHOLE_REFUSE, add_nutrients, empty_nutrients, energy_for_grams,
                                         food_nutrition, fuse_recipe_prior, macros_for_grams, nutrients_for_grams,
                                         nutrition_for_ingredients, rebalance_layered_bowl_components, whole_density)
from src.portion.rough_volume import FOOD_TEMPLATES

D = Decimal


class NutritionModelTests(unittest.TestCase):
    def test_tables_are_consistent(self):
        self.assertEqual(set(DEFAULT_COMPONENTS), set(FOOD_TEMPLATES))
        for key, (components, method) in DEFAULT_COMPONENTS.items():
            self.assertIn(method, COOKING_METHODS, key)
            self.assertEqual(sum(share for _, share in components), 100, key)
            self.assertTrue(all(name in INGREDIENTS for name, _ in components), key)
        for key, (_, kcal, density, _, source) in INGREDIENTS.items():  # tea and ice are 0 kcal
            self.assertTrue(0 <= kcal < 900 and 0 < density < 2 and source, key)
        self.assertTrue(set(WHOLE_REFUSE) <= set(INGREDIENTS))
        self.assertTrue(all(0 <= refuse < 100 for refuse in WHOLE_REFUSE.values()))

    def test_plain_rice_has_no_hidden_energy(self):
        rice = food_nutrition([('cooked_rice', 100)], 'none')
        self.assertEqual((rice['visible_kcal_per_100g'], rice['hidden_kcal_per_100g'], rice['density']),
                         (D('183.0'), (D('0.0'), D('0.0')), D('0.79')))

    def test_pan_fried_egg_range_covers_the_tfda_oiled_egg(self):
        egg = food_nutrition([('egg', 100)], 'pan_fried')
        low = egg['visible_kcal_per_100g'] + egg['hidden_kcal_per_100g'][0]
        high = egg['visible_kcal_per_100g'] + egg['hidden_kcal_per_100g'][1]
        self.assertTrue(low <= D(192) <= high)  # TFDA K0123201 荷包蛋（加油1小匙）192 kcal / 100 g

    def test_cooked_dish_values_are_not_counted_twice(self):
        egg = food_nutrition([('braised_egg', 100)], 'braised')
        self.assertEqual(egg['hidden_kcal_per_100g'], (D('0.0'), D('0.0')))
        rice_bowl = food_nutrition([('cooked_rice', 80), ('braised_pork_mince', 20)], 'braised')
        rice_only = food_nutrition([('cooked_rice', 100)], 'braised')
        self.assertEqual(rice_bowl['hidden_kcal_per_100g'][1], (rice_only['hidden_kcal_per_100g'][1] * D('0.8')).quantize(D('0.1')))
        self.assertEqual(rice_bowl['visible_kcal_per_100g'], D('225.8'))  # 0.8 x 183 + 0.2 x 397

    def test_stir_fried_greens_and_unknown_parts(self):
        greens = food_nutrition([('leafy_vegetable', 100)], 'stir_fried')
        self.assertEqual(greens['hidden_kcal_per_100g'], (D('26.5'), D('72.6')))  # 3-8 g oil, 0-0.5 g sugar
        partial = food_nutrition([('leafy_vegetable', 50), ('durian', 50)], 'none')
        self.assertEqual((partial['known_share'], partial['visible_kcal_per_100g']), (D('0.50'), D('20.0')))
        self.assertIsNone(food_nutrition([('durian', 100)], 'none'))
        self.assertIsNone(food_nutrition([], 'none'))

    def test_macros_match_energy_and_include_hidden_oil(self):
        self.assertEqual(set(MACROS), set(INGREDIENTS))
        for key, (p, f, c) in MACROS.items():  # Atwater 4/9/4 lands near the stated energy (TFDA uses finer factors)
            kcal, atwater = INGREDIENTS[key][1], p * 4 + f * 9 + c * 4
            if kcal < 10:  # tea, coffee, ice: a relative error means nothing near zero
                self.assertLess(abs(atwater - kcal), 3, key)
            else:
                self.assertLess(abs(atwater - kcal) / kcal, D('0.25'), key)
        greens = food_nutrition([('leafy_vegetable', 100)], 'stir_fried')
        macros = macros_for_grams({'low': D(100), 'mid': D(100), 'high': D(100)}, greens)
        self.assertEqual(macros, {'protein': D('2.0'), 'carb': D('3.6'), 'fat': D('5.8')})  # + 5.5 g oil, 0.25 g sugar

    def test_other_nutrient_tables_are_complete_and_sourced(self):
        self.assertEqual(set(MICROS), set(INGREDIENTS))
        self.assertEqual(set(MICRO_NOTES), set(INGREDIENTS))
        self.assertEqual(set(SEASONING_SODIUM), set(COOKING_METHODS))
        for key, values in MICROS.items():
            self.assertEqual(len(values), len(NUTRIENTS), key)
            self.assertTrue(all(v is None or v >= 0 for v in values), key)
            self.assertTrue(MICRO_NOTES[key], key)
            if None in values:  # every unknown value is explained
                self.assertIn('沒有資料', MICRO_NOTES[key], key)
        for method, ((low, high), note) in SEASONING_SODIUM.items():
            self.assertTrue(0 <= low <= high and note, method)

    def test_spot_values_follow_the_tfda_rows_and_conversions(self):
        names = [key for key, *_ in NUTRIENTS]
        def value(food, nutrient):
            return MICROS[food][names.index(nutrient)]
        self.assertEqual(value('cooked_rice', 'sodium_mg'), D('2'))           # A0550601 白飯
        self.assertEqual(value('instant_noodles', 'sodium_mg'), D('830.8'))   # R2100201 2077 mg x 0.4
        self.assertEqual(value('chicken', 'cholesterol_mg'), D('117.3'))      # I0404302 88 mg / 0.75
        self.assertEqual(value('egg', 'fiber_g'), D('0'))                     # animal food: structural zero
        self.assertIsNone(value('braised_pork_mince', 'fiber_g'))             # not analysed: unknown, not zero

    def test_unknown_values_make_the_food_partial(self):
        bowl = food_nutrition([('cooked_rice', 80), ('braised_pork_mince', 20)], 'none')
        self.assertEqual(bowl['nutrients_partial'], ['fiber_g', 'sugar_g'])
        self.assertEqual(bowl['nutrients_per_100g']['fiber_g'], D('0.480'))  # only the rice part: 0.8 x 0.6
        self.assertEqual(food_nutrition([('cooked_rice', 100)], 'none')['nutrients_partial'], [])

    def test_recipe_adds_sodium_saturated_fat_and_sugar(self):
        greens = food_nutrition([('leafy_vegetable', 100)], 'stir_fried')
        self.assertEqual(greens['hidden_sodium_mg_per_100g'], (D('196.5'), D('520')))  # 0.5 g salt low, 520 mg high
        self.assertEqual(greens['hidden_sat_fat_g_per_100g'], (D('0.483'), D('1.288')))  # 3-8 g soybean oil x 16.1%
        pan = food_nutrition([('egg', 100)], 'pan_fried')
        self.assertEqual(pan['hidden_sodium_mg_per_100g'], (D(0), D('380')))
        boiled = food_nutrition([('egg', 100)], 'boiled_or_steamed')
        self.assertEqual(boiled['hidden_sodium_mg_per_100g'], (D(0), D(0)))
        egg = food_nutrition([('braised_egg', 100)], 'braised')  # TFDA value already holds the braising
        self.assertEqual(egg['hidden_sodium_mg_per_100g'], (D(0), D(0)))
        plain = food_nutrition([('cooked_rice', 100)], 'none')
        self.assertEqual(plain['hidden_sodium_mg_per_100g'], (D(0), D(0)))

    def test_nutrients_for_grams_and_totals(self):
        greens = food_nutrition([('leafy_vegetable', 100)], 'stir_fried')
        part = nutrients_for_grams({'low': D(100), 'mid': D(100), 'high': D(100)}, greens)
        self.assertEqual(part['sodium_mg'], {'visible': D('72'), 'hidden': D('358'), 'hidden_low': D('197'),
                                             'hidden_high': D('520'), 'partial': False})
        self.assertEqual((part['iron_mg']['visible'], part['fiber_g']['visible']), (D('2.2'), D('1.9')))
        bowl = food_nutrition([('cooked_rice', 80), ('braised_pork_mince', 20)], 'none')
        total = add_nutrients(add_nutrients(empty_nutrients(), part),
                              nutrients_for_grams({'low': D(200), 'mid': D(200), 'high': D(200)}, bowl))
        self.assertEqual(total['sodium_mg']['visible'], D('72') + D('380'))  # 200 g x (0.8 x 2 + 0.2 x 941) / 100 = 379.6
        self.assertTrue(total['fiber_g']['partial'])
        self.assertFalse(total['sodium_mg']['partial'])

    def test_sweetness_ranges_cover_the_tfda_shop_drinks(self):
        # TFDA 現調飲料, large cup without ice: total sugar g / 100 g for 微糖, 半糖, 全糖
        measured = {'tea': (D('3.6'), D('4.9'), D('8.2')),        # O0701001-O0701201 烏龍茶
                    'milk_tea': (D('3.8'), D('4.7'), D('8.6')),   # O0701701-O0701901 烏龍奶茶
                    'bubble': (D('5.6'), D('6.4'), D('8.8'))}     # O0702001-O0702201 珍珠奶茶 (liquid part)
        methods = ('drink_light_sugar', 'drink_half_sugar', 'drink_full_sugar')
        for drink, totals in measured.items():
            nutrition = food_nutrition([('tea' if drink == 'tea' else 'milk_tea', 100)], 'none')
            base = nutrition['nutrients_per_100g']['sugar_g']  # the creamer's own sugar
            for method, total in zip(methods, totals):
                low, high = food_nutrition([('tea' if drink == 'tea' else 'milk_tea', 100)], method)['hidden_sugar_g_per_100g']
                self.assertTrue(base + low <= total <= base + high, (drink, method, base, low, high))
        cup = food_nutrition([('tea', 75), ('ice', 25)], 'drink_full_sugar')
        self.assertEqual(cup['hidden_sugar_g_per_100g'], (D('7.1'), D('8.2')))  # per 100 g of the cup, ice included
        self.assertLess(abs(700 * cup['hidden_sugar_g_per_100g'][0] / 100 - 50), 1)  # 台大：全糖超過 50 g / 700 mL
        unknown = food_nutrition([('tea', 100)], 'drink_sugar_unknown')['hidden_sugar_g_per_100g']
        self.assertEqual(unknown, (D(0), D('8.2')))
        self.assertEqual(food_nutrition([('tea', 100)], 'drink_no_sugar')['hidden_kcal_per_100g'], (D('0.0'), D('0.0')))

    def test_milk_tea_energy_covers_the_tfda_measurements(self):
        kcal = {'drink_light_sugar': 59, 'drink_half_sugar': 62, 'drink_full_sugar': 75}  # 烏龍奶茶（去冰）
        for method, measured in kcal.items():
            tea = food_nutrition([('milk_tea', 100)], method)
            low = tea['visible_kcal_per_100g'] + tea['hidden_kcal_per_100g'][0]
            high = tea['visible_kcal_per_100g'] + tea['hidden_kcal_per_100g'][1]
            self.assertTrue(low <= measured <= high, (method, low, high))

    def test_drink_defaults_and_ready_made_sugar(self):
        latte = food_nutrition(*DEFAULT_COMPONENTS['latte'])
        self.assertLess(abs(latte['visible_kcal_per_100g'] - 43) / 43, D('0.05'))  # TFDA O0700301 拿鐵咖啡（無糖）43
        cola = food_nutrition([('cola', 100)], 'drink_full_sugar')  # TFDA value already holds the sugar
        self.assertEqual((cola['hidden_sugar_g_per_100g'], cola['nutrients_per_100g']['sugar_g']),
                         ((D(0), D(0)), D('12.8')))
        iced = food_nutrition([('milk', 50), ('ice', 50)], 'none')
        self.assertEqual(iced['visible_kcal_per_100g'], D('31.5'))  # ice adds weight, not energy

    def test_dessert_syrup_and_converted_rows(self):
        plain = food_nutrition([('douhua', 100)], 'sweet_soup')  # TFDA Q2104201 豆花（未加糖）, sugar 0.5 g
        low, high = plain['hidden_sugar_g_per_100g']
        base = plain['nutrients_per_100g']['sugar_g']
        self.assertTrue(base + low <= D('12.8') <= base + high)  # TFDA Q2104101 豆花（花生，含糖水）12.8 g
        self.assertEqual(INGREDIENTS['red_beans'][1], D('128'))  # TFDA 紅豆（乾）328 x USDA 128/329
        self.assertEqual(INGREDIENTS['pasta'][1], D('158'))      # USDA 20121 cooked pasta
        self.assertEqual(INGREDIENTS['glass_noodles'][1], D('100'))  # TFDA 冬粉（乾）351 / 3.5

    def test_whole_fruit_counts_edible_grams_only(self):
        self.assertEqual(whole_density('banana'), D('0.61'))  # 0.95 x (1 - 35.3% peel, TFDA D08001 廢棄率)
        self.assertEqual(whole_density('toast'), INGREDIENTS['toast'][2])  # nothing to throw away
        cut = food_nutrition([('banana', 100)], 'none')
        whole = food_nutrition([('banana', 100)], 'none', whole=True)
        self.assertEqual((cut['density'], whole['density'], whole['whole']), (D('0.63'), D('0.61'), True))
        self.assertEqual(cut['visible_kcal_per_100g'], whole['visible_kcal_per_100g'])

    def test_meats_by_cut(self):
        """Cuts from TFDA, cooked by the same yield: lean < generic mince < shoulder < belly; organs and bone-in pieces."""
        kcal = {key: INGREDIENTS[key][1] for key in ('pork_lean', 'pork', 'pork_shoulder', 'pork_belly')}
        self.assertEqual(list(kcal.values()), sorted(kcal.values()))
        self.assertEqual(INGREDIENTS['pork'][1], D('283'))  # TFDA I03104 pork mince average 212 / 0.75, no longer assumed
        self.assertEqual(DEFAULT_COMPONENTS['turkey_rice'][0][1][0], 'turkey')
        for key in ('chicken_thigh', 'pork_jowl', 'beef_steak', 'lamb', 'goose', 'chicken_liver', 'pork_intestine',
                    'beef_tripe', 'duck_gizzard', 'jerky', 'luncheon_meat'):
            self.assertIn(key, INGREDIENTS)
            self.assertEqual(MICROS[key][3] is not None, True, key)  # cholesterol is measured for every meat row
        self.assertIsNone(MICROS['chicken_liver'][1])  # sugar not analysed and carbohydrate 3.6 g: left unknown
        self.assertEqual(MICROS['chicken_gizzard'][1], D(0))  # carbohydrate 0.4 g: sugar counted as 0

    def test_meat_on_the_bone_counts_the_meat_only(self):
        """A whole drumstick or wing is measured with its bone; the bone share grows as the meat cooks down."""
        self.assertEqual(BONE_IN_REFUSE['chicken_wing'], D('49.5'))  # raw 42.4 % bone, meat x 0.75 when cooked
        self.assertEqual(BONE_IN_REFUSE['pork_knuckle'], D('37.0'))  # the TFDA row is already stewed
        self.assertEqual(whole_density('chicken_wing'), D('0.53'))   # 1.05 x (1 - 49.5 %)
        self.assertEqual(whole_density('chicken_breast'), INGREDIENTS['chicken_breast'][2])  # boneless
        drumstick = food_nutrition([('chicken', 100)], 'braised', whole=True)
        self.assertEqual(drumstick['density'], D('0.58'))
        self.assertLess(drumstick['density'], food_nutrition([('chicken', 100)], 'braised')['density'])

    def test_seafood(self):
        """Fish and shellfish from TFDA: raw / 0.80, or a cooked or processed row as it is."""
        for key in ('tilapia', 'cod', 'saury', 'hairtail', 'milkfish_belly', 'salmon_sashimi', 'eel', 'oyster', 'crab',
                    'scallop', 'octopus', 'squid_ball', 'kamaboko', 'dried_shrimp'):
            self.assertIn(key, INGREDIENTS)
            self.assertIsNotNone(MICROS[key][4], key)  # sodium is measured for every seafood row
        self.assertEqual(INGREDIENTS['saury'][1], D('346'))    # TFDA J0416501 277 / 0.80
        self.assertEqual(INGREDIENTS['tilapia'][1], D('130'))  # TFDA J0412101 boiled fillet, not divided again
        self.assertTrue(INGREDIENTS['eel'][3])                 # kabayaki already includes its sauce
        self.assertLess(INGREDIENTS['milkfish'][1], INGREDIENTS['milkfish_belly'][1])
        self.assertIsNone(MICROS['octopus'][2])                # saturated fat not analysed: left unknown
        self.assertEqual(MICROS['hairtail'][1], D(0))          # carbohydrate 0 g: sugar counted as 0
        self.assertEqual(DEFAULT_COMPONENTS['fried-spanish_mackerel_thick_soup'][0][1][0], 'spanish_mackerel')

    def test_vegetables(self):
        """Vegetables, mushrooms and seaweeds by name; the group rows stay for what the photo does not show."""
        kcal = {key: INGREDIENTS[key][1] for key in ('cauliflower', 'cabbage', 'water_spinach', 'luffa', 'green_peas', 'enoki')}
        self.assertEqual(list(kcal.values()), [D(23), D(23), D(20), D(19), D(96), D(37)])  # TFDA rows as they are
        self.assertTrue({'leafy_vegetable', 'gourd_vegetable', 'mushroom'} <= set(INGREDIENTS))
        self.assertEqual(INGREDIENTS['amaranth'][1], D(20))        # TFDA white 17 and red 22, averaged
        self.assertEqual(MICROS['cauliflower'][2], D(0))           # fat 0.1 g: saturated fat counted as 0
        self.assertIsNone(MICROS['chayote_shoots'][1])             # sugar not analysed: left unknown
        self.assertIsNone(MICROS['gynura'][2])                     # fat 0.4 g: saturated fat left unknown
        self.assertLess(MICROS['wakame'][4], D(1000))              # soaked, not the salted product (9172 mg sodium)
        self.assertEqual(DEFAULT_COMPONENTS['loofah'][0], [('luffa', 100)])
        self.assertEqual(DEFAULT_COMPONENTS['braised_napa_cabbage'][0][0][0], 'napa_cabbage')
        greens = [food_nutrition([(key, 100)], 'stir_fried') for key in ('leafy_vegetable', 'cabbage', 'bok_choy', 'spinach')]
        self.assertLess(max(g['visible_kcal_per_100g'] for g in greens) - min(g['visible_kcal_per_100g'] for g in greens), 15)

    def test_everyday_foods(self):
        """Eggs, noodles, condiments and pickles of 2026-12-26 (docs section 13): conversions and what stays unknown."""
        self.assertEqual(INGREDIENTS['mee_sua'][1], D(129))        # TFDA dry 350 x 131/356 (USDA somen, cooked / dry)
        self.assertEqual(MICROS['mee_sua'][4], D('65.8'))          # most of the 752 mg sodium stays in the cooking water
        self.assertEqual(INGREDIENTS['oatmeal'][1], D(76))         # cooked in water: 406 x 71/379
        self.assertEqual(INGREDIENTS['rolled_oats'][1], D(406))    # dry, sprinkled on yogurt
        self.assertEqual(whole_density('lemon'), D('0.63'))        # 34 % peel and seeds
        for key, nutrient in (('snow_cabbage', 4), ('ketchup', 1), ('yi_noodles', 2), ('steamed_egg', 1)):
            self.assertIsNone(MICROS[key][nutrient], key)          # not analysed: left unknown
        self.assertEqual(MICROS['ketchup'][2], D(0))               # fat 0.1 g: saturated fat counted as 0
        noodles = food_nutrition([('fried_yi_noodles', 35), ('clear_broth', 65)], 'soup')
        self.assertLess(noodles['visible_kcal_per_100g'], D(80))   # the noodles soaked, not the dry block (479)

    def test_miso_soup_is_salted_by_its_miso_only(self):
        soup = food_nutrition([('miso_soup', 100)], 'soup')
        self.assertEqual(soup['hidden_sodium_mg_per_100g'], (D(0), D(0)))
        self.assertEqual(soup['nutrients_per_100g']['sodium_mg'], D('290.7'))  # 7 % of the paste's 4153, 0.7 % salt

    def test_soy_paste_on_blanched_greens_is_counted_once(self):
        """That cooking method's sodium stands for soy paste, so it goes when the paste is an ingredient of its own."""
        def sodium(paste):
            greens = nutrition_for_ingredients([('water_spinach', 100), ('soy_paste', paste)], 'blanched_with_oil')
            return greens['nutrients']['sodium_mg']
        self.assertGreater(sodium(0)['hidden_low'], D(200))
        self.assertEqual(sodium(5)['hidden_high'], D(0))
        self.assertGreater(sodium(5)['visible'], D(200))
        listed = food_nutrition([('water_spinach', 95), ('soy_paste', 5)], 'blanched_with_oil')
        self.assertEqual(listed['hidden_sodium_mg_per_100g'], (D(0), D(0)))

    def test_condiments_keep_the_share_that_was_seen(self):
        """The recipe priors make up for gravy the rice hides; a spoon of strong sauce or sesame is all there is."""
        self.assertLessEqual(CONDIMENT_KEYS, set(INGREDIENTS))
        self.assertFalse(CONDIMENT_KEYS & (BASE_STAPLE_KEYS | SAUCE_LIQUID_KEYS))
        bowl = [('cooked_rice', 60), ('beef', 22), ('leafy_vegetable', 10), ('shacha_sauce', 8)]
        for layers in (None, {'shacha_sauce': 'sauce'}):  # also when Gemini calls it the sauce layer
            fused = dict(fuse_recipe_prior(bowl, 'thickened_gravy', container='bowl', layers=layers))
            self.assertEqual(fused['shacha_sauce'], 8)
            self.assertGreater(fused['gravy_sauce'], 15)
            self.assertAlmostEqual(float(sum(fused.values())), 100, delta=0.3)
        for seeds in ('white_sesame', 'black_sesame'):
            rice = [('cooked_rice', D(97)), (seeds, D(3))]
            self.assertEqual(fuse_recipe_prior(rice, 'none', container='bowl', bowl_structure='layered'), rice)
        layered = [('cooked_rice', 40), ('egg', 50), ('ketchup', 10)]
        self.assertAlmostEqual(float(sum(share for _, share in rebalance_layered_bowl_components(layered))), 100, delta=0.3)

    def test_whole_fish_and_shellfish_in_the_shell_count_the_meat_only(self):
        """Like meat on the bone: the shell or the head and bones stay the same while the meat cooks down."""
        self.assertEqual(BONE_IN_REFUSE['clam'], D('79.4'))  # raw 75.5 % shell, meat x 0.80 when cooked
        self.assertEqual(whole_density('clam'), D('0.22'))   # 1.05 x (1 - 79.4 %)
        for key in ('shrimp', 'crab', 'mussel', 'saury', 'pomfret'):
            self.assertLess(whole_density(key), INGREDIENTS[key][2], key)
        self.assertEqual(whole_density('tuna_sashimi'), INGREDIENTS['tuna_sashimi'][2])  # nothing to throw away
        whole_saury = food_nutrition([('saury', 100)], 'pan_fried', whole=True)
        self.assertLess(whole_saury['density'], food_nutrition([('saury', 100)], 'pan_fried')['density'])

    def test_energy_for_grams(self):
        greens = food_nutrition([('leafy_vegetable', 100)], 'stir_fried')
        visible, hidden = energy_for_grams({'low': D(100), 'mid': D(150), 'high': D(200)}, greens)
        self.assertEqual(visible, {'low': D(20), 'mid': D(30), 'high': D(40)})
        self.assertEqual((hidden['low'], hidden['high']), (D(26), D(146)))

    def test_malformed_component_shares_are_ignored_safely(self):
        self.assertIsNone(food_nutrition([('cooked_rice', None), ('egg', True), ('pork', 'bad'), 'bad_entry'], 'none'))
        partial = food_nutrition([('cooked_rice', 80), ('other', 'not-a-number'), ('egg', False), ('durian', 20)], 'none')
        self.assertEqual(partial['known_share'], D('0.80'))
        self.assertEqual(partial['parts'], [('白飯', 80)])

    def test_nutrition_for_ingredients_exact_tfda_honest_cooking_and_partial(self):
        # Mixed braised/stir-fried rice bowl: rice + egg + pork + leafy greens.
        hui_fan = [('cooked_rice', 220), ('egg', 60), ('pork', 72), ('leafy_vegetable', 48)]
        calc = nutrition_for_ingredients(hui_fan, 'stir_fried')
        self.assertEqual(calc['grams'], D('400'))
        expected_vis = (D(220) * INGREDIENTS['cooked_rice'][1] + D(60) * INGREDIENTS['egg'][1]
                        + D(72) * INGREDIENTS['pork'][1] + D(48) * INGREDIENTS['leafy_vegetable'][1]) / 100
        self.assertEqual(calc['kcal']['mid'], expected_vis.quantize(D('1')))
        self.assertGreater(calc['hidden_kcal']['mid'], 0)  # oil/sugar kept separate under Honest Calories
        self.assertGreater(calc['nutrients']['sodium_mg']['hidden'], 0)
        self.assertGreater(calc['macros']['protein'], 0)
        self.assertGreater(calc['macros']['carb'], 0)
        self.assertGreater(calc['macros']['fat'], 0)
        self.assertFalse(any(v['partial'] for v in calc['nutrients'].values()))

        # Blank TFDA cells (braised_pork_mince has None for sugar/fiber) stay None -> partial ('≥') and no double oil.
        with_mince = nutrition_for_ingredients([('cooked_rice', 200), ('braised_pork_mince', 50)], 'braised')
        self.assertTrue(with_mince['nutrients']['sugar_g']['partial'])
        self.assertTrue(with_mince['nutrients']['fiber_g']['partial'])
        self.assertEqual(with_mince['known_share'], D('1.00'))
        # Braising cooking estimate applies only to cooked_rice (includes_cooking=False), not braised_pork_mince (True).
        only_rice = nutrition_for_ingredients([('cooked_rice', 200)], 'braised')
        self.assertEqual(with_mince['hidden_kcal'], only_rice['hidden_kcal'])

        # Zeroing the partial ingredient clears its partial flag.
        zeroed = nutrition_for_ingredients([('cooked_rice', 200), ('braised_pork_mince', 0)], 'braised')
        self.assertFalse(zeroed['nutrients']['sugar_g']['partial'])
        self.assertEqual(zeroed['kcal'], only_rice['kcal'])

        # Unknown positive-gram ingredient marks nutrients partial and lowers known_share.
        with_unknown = nutrition_for_ingredients([('cooked_rice', 150), ('mystery_sauce', 50)], 'none')
        self.assertEqual(with_unknown['known_share'], D('0.75'))
        self.assertTrue(all(v['partial'] for v in with_unknown['nutrients'].values()))

    def test_saucy_rice_bowl_with_gravy_sauce_and_thickened_gravy_method(self):
        """gravy_sauce (includes_cooking=True) and thickened_gravy prevent stir-fry oil bloat on saucy rice bowls."""
        bowl = [('cooked_rice', 235), ('gravy_sauce', 120), ('beef', 45), ('egg', 45), ('bok_choy', 25)]
        stewed = nutrition_for_ingredients(bowl, 'thickened_gravy')
        stir = nutrition_for_ingredients(bowl, 'stir_fried')
        self.assertEqual(stewed['grams'], D('470'))
        self.assertLess(stewed['hidden_kcal']['mid'], stir['hidden_kcal']['mid'])
        self.assertTrue(D('500') <= stewed['kcal']['mid'] + stewed['hidden_kcal']['mid'] <= D('750'))
        # gravy_sauce already includes cooking, so adding it does not increase recipe hidden_kcal.
        no_gravy = nutrition_for_ingredients([p for p in bowl if p[0] != 'gravy_sauce'], 'thickened_gravy')
        self.assertEqual(stewed['hidden_kcal'], no_gravy['hidden_kcal'])

    def test_rebalance_layered_bowl_components_caps_inflated_toppings_only(self):
        """Top-down view inflates surface toppings on layered rice bowls; single-layer physics caps only overstated shares."""
        inflated = [('cooked_rice', 20), ('gravy_sauce', 10), ('egg', 30), ('beef', 25), ('bok_choy', 15)]
        rebalanced = dict(rebalance_layered_bowl_components(inflated, rim_cm=16.0, volume_ml=500.0))
        toppings = rebalanced['egg'] + rebalanced['beef'] + rebalanced['bok_choy']
        under = rebalanced['cooked_rice'] + rebalanced['gravy_sauce']
        self.assertLess(toppings, D('35'))  # capped from 70% down to ~23-24% (one ~1 cm surface layer)
        self.assertGreater(rebalanced['cooked_rice'], D('45'))
        self.assertAlmostEqual(float(toppings + under), 100.0, delta=0.5)
        # Relative ratios among toppings and among base+sauce are preserved.
        self.assertAlmostEqual(float(rebalanced['egg'] / rebalanced['bok_choy']), 2.0, delta=0.1)
        self.assertAlmostEqual(float(rebalanced['cooked_rice'] / rebalanced['gravy_sauce']), 2.0, delta=0.1)

        # Already-reasonable topping share (25% <= ~28% default cap) is untouched.
        balanced = [('cooked_rice', 55), ('gravy_sauce', 20), ('egg', 10), ('beef', 10), ('bok_choy', 5)]
        self.assertEqual(rebalance_layered_bowl_components(balanced), [(k, D(v)) for k, v in balanced])

        # Mixed bowl without a staple base or without toppings is untouched.
        soup_only = [('clear_broth', 60), ('beef', 25), ('bok_choy', 15)]
        self.assertEqual(rebalance_layered_bowl_components(soup_only), [(k, D(v)) for k, v in soup_only])

        # Explicit layer annotations override defaults.
        custom = [('potato', 20), ('egg', 50), ('beef', 30)]
        rebal_custom = dict(rebalance_layered_bowl_components(custom, layers={'potato': 'base', 'egg': 'topping',
                                                                              'beef': 'topping'}))
        self.assertGreater(rebal_custom['potato'], D('60'))


if __name__ == '__main__':
    unittest.main()
