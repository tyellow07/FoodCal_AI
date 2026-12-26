"""Unit tests for 3-view pinhole geometry, deep-plate cavity modeling, OpenCV silhouette tracing,
circular-plate 2-view camera invariance, and TFDA/USDA staple stir-fry physics."""
from decimal import Decimal
import math
import random
import unittest

import cv2
import numpy as np

from src.evaluation import multi_view_sim as sim
from src.portion.bowl_profile import trace_profile_mound_power, trace_profile_vessel, trace_top_fill
from src.portion.multi_view import (
    _pinhole_diam, _profile_bowl_extent, _profile_plate_extent, _profile_plate_height,
    profile_measure, profile_volume, vertical_card_scale,
)
from src.portion import nutrition_model
from src.portion.nutrition_model import (
    INGREDIENTS, STAPLE_STIR_FRY_OIL, STIR_FRIED_RICE_DENSITY, food_nutrition, nutrition_for_ingredients,
)
from src.portion.plate_view import UNSURE_LIMIT_DEG, fit_camera, plate_views

D = Decimal


def _jpg(arr):
    ok, buf = cv2.imencode('.jpg', arr)
    assert ok
    return buf.tobytes()


class PinholeAndDeepPlateGeometryTests(unittest.TestCase):
    def test_pinhole_diam_inverts_close_range_tangent_projection(self):
        # Circle of diameter 20 cm (R=10) at D=30 cm projects to 2 * D * R / sqrt(D^2 - R^2) = 21.213 cm.
        d_true, dist = 20.0, 30.0
        r = d_true / 2.0
        seen = 2.0 * dist * r / math.sqrt(dist ** 2 - r ** 2)
        self.assertAlmostEqual(_pinhole_diam(seen, dist), d_true, places=5)
        self.assertEqual(_pinhole_diam(seen, None), seen)

    def test_profile_plate_height_inverts_extent_at_nonzero_tilt_and_base_height(self):
        for h_true, depth, tilt_deg, power, z_base in (
            (3.2, 16.0, 6.0, 2.0, 0.0),
            (2.8, 15.0, 8.0, 1.8, 2.2),
            (1.4, 12.0, 4.0, 5.0, 0.0),
        ):
            t = math.radians(tilt_deg)
            ext = _profile_plate_extent(h_true, depth / 2.0, power, t, 30.0, z_base=z_base)
            recovered = _profile_plate_height(ext, depth, t, power, 30.0, z_base=z_base)
            self.assertAlmostEqual(recovered, h_true, delta=0.05)

    def test_deep_plate_well_cavity_and_mound_volume_matches_ground_truth(self):
        """Exact 3-view synthetic deep plate recovers well cavity + above-rim mound accurately."""
        rng = random.Random(101)
        errs = []
        covered = 0
        for _ in range(12):
            s = sim.scene_three_view('deep_plate', rng, box_noise=0.0, card_scale_noise=0.0,
                                     card_angle_noise_deg=0.0, prof_elev_range=(0.0, 5.0),
                                     parallax_cm=0.0, top_card_lift_max_cm=0.0)
            _, _, v = sim.estimate_three_view(s)
            self.assertIsNotNone(v)
            errs.append(abs(float(v['mid']) - s['true_ml']) / s['true_ml'])
            if float(v['low']) <= s['true_ml'] <= float(v['high']):
                covered += 1
        self.assertLess(sum(errs) / len(errs), 0.16)
        self.assertGreaterEqual(covered / len(errs), 0.90)

    def test_three_view_benchmark_beats_one_and_two_view_across_all_geometries(self):
        """Anti-overfitting gate across 120 diverse 3-view scenes (6 container/food classes x 20)."""
        categories = ('plate_mound', 'plate_slab', 'deep_plate', 'bowl_round', 'bowl_flanged', 'bowl_noncircular')
        m1, m2, m3 = [], [], []
        for idx, cat in enumerate(categories):
            rep = sim.benchmark_three_view(cat, n=20, seed=500 + idx)
            self.assertEqual(rep['failed']['3v'], 0, cat)
            m1.append(rep['1v']['mape'])
            m2.append(rep['2v']['mape'])
            m3.append(rep['3v']['mape'])
            self.assertGreaterEqual(rep['3v']['coverage'], 0.85, cat)
            if cat in ('deep_plate', 'bowl_round', 'bowl_flanged'):
                self.assertLess(rep['3v']['mape'], 0.18, cat)
        self.assertLess(sum(m3) / len(m3), sum(m2) / len(m2))
        self.assertLess(sum(m3) / len(m3), 0.18)


class BowlProfileOpenCVTests(unittest.TestCase):
    def test_trace_top_fill_measures_actual_dish_coverage(self):
        # White circular plate with colored circular food covering pi*r^2 / (2r)^2 = 0.785 of its bounding box.
        img = np.full((400, 400, 3), (235, 235, 238), dtype=np.uint8)
        cv2.circle(img, (200, 200), 170, (248, 248, 250), -1)
        cv2.circle(img, (200, 200), 110, (60, 120, 180), -1)
        fill = trace_top_fill(_jpg(img), [90, 90, 310, 310], plate_box=[30, 30, 370, 370])
        self.assertIsNotNone(fill)
        self.assertAlmostEqual(fill, math.pi / 4.0, delta=0.06)
        self.assertIsNone(trace_top_fill(b'not-an-image', [0, 0, 100, 100]))

    def test_trace_profile_mound_power_recovers_cone_paraboloid_and_dome(self):
        for p_true in (1.0, 2.0, 3.0):
            canvas = np.full((360, 640, 3), (210, 215, 220), dtype=np.uint8)
            canvas[260:, :] = (160, 180, 200)
            cx, x0, x1, y0, y1 = 320, 160, 480, 140, 240
            pts = [[x, int(round(y1 - (y1 - y0) * (1.0 - abs((x - cx) / 160.0) ** p_true)))]
                   for x in range(x0, x1 + 1)] + [[x1, y1], [x0, y1]]
            cv2.fillPoly(canvas, [np.array(pts, np.int32)], (75, 130, 185))
            measured = trace_profile_mound_power(_jpg(canvas), [x0, y0, x1, y1], y_base=y1)
            self.assertIsNotNone(measured, p_true)
            self.assertAlmostEqual(measured, p_true, delta=0.25)

    def test_trace_profile_vessel_is_color_agnostic_and_resists_adjacent_tray(self):
        for bg_col, tbl_col, ves_col in (
            ((230, 230, 235), (205, 215, 225), (50, 55, 60)),    # dark ceramic plate on bright table
            ((190, 195, 200), (140, 175, 205), (242, 244, 246)),  # white ceramic plate on wood table
        ):
            canvas = np.full((360, 640, 3), bg_col, dtype=np.uint8)
            canvas[230:, :] = tbl_col
            # Add a dark adjacent tray on the right edge to verify bilateral symmetry / photometric rejection.
            canvas[210:290, 535:] = (20, 22, 24)
            cv2.ellipse(canvas, (320, 290), (125, 10), 0, 0, 360, (35, 40, 45), -1)
            poly = np.array([[120, 220], [520, 220], [490, 255], [440, 288], [200, 288], [150, 255]], np.int32)
            cv2.fillPoly(canvas, [poly], ves_col)
            fpts = [[x, int(round(230 - 90 * (1.0 - abs((x - 320) / 165.0) ** 2)))]
                    for x in range(155, 486)] + [[485, 230], [155, 230]]
            cv2.fillPoly(canvas, [np.array(fpts, np.int32)], (70, 140, 195))
            vessel = trace_profile_vessel(_jpg(canvas), [155, 140, 485, 232])
            self.assertIsNotNone(vessel)
            pw = vessel['plate'][2] - vessel['plate'][0]
            self.assertAlmostEqual(pw, 400.0, delta=25.0)
            self.assertAlmostEqual(vessel['plate'][3], 290.0, delta=10.0)


class CircularPlateTwoViewTests(unittest.TestCase):
    def test_single_centered_dish_on_round_plate_has_low_elevation_uncertainty(self):
        """A round rim is rotationally invariant; a single centered dish must not inflate elevation uncertainty."""
        size = (2048, 1152)
        focal = 0.75 * max(size)
        # Simulated 38 deg oblique view of a 22 cm round plate with one centered 18 cm mound.
        rim_px = [730.0, 155.0, 1700.0, 770.0]
        whole = np.ones(4, bool)
        dishes = np.array([[0.3, -0.2, 9.2, 8.8, 1215.0, 735.0]])
        cam, misfit, unsure = fit_camera(rim_px, whole, (11.0, 11.0), dishes, size, focal, lens_sd=0.1)
        self.assertLess(misfit, 4.0)
        self.assertLess(unsure, UNSURE_LIMIT_DEG)
        elev = math.degrees(math.atan2(cam[2], math.hypot(cam[0], cam[1])))
        self.assertTrue(32.0 <= elev <= 44.0, elev)


class StapleStirFryNutritionTests(unittest.TestCase):
    def test_stir_fried_staples_match_tfda_and_usda_without_changing_leafy_greens(self):
        # Stir-fried leafy greens stay unchanged (3-8 g oil / 100 g).
        greens = food_nutrition([('leafy_vegetable', 100)], 'stir_fried')
        self.assertEqual(greens['hidden_fat_g_per_100g'], (D('3'), D('8')))

        # Stir-fried flat rice noodles align closely with TFDA R2100101 炒板條 (149 kcal, 4.2 g fat / 100 g).
        noodles = food_nutrition([('flat_rice_noodles', 75), ('pork_lean', 15), ('bean_sprouts', 10)], 'stir_fried')
        noodle_total_kcal = noodles['visible_kcal_per_100g'] + sum(noodles['hidden_kcal_per_100g']) / 2
        noodle_total_fat = noodles['macros_per_100g']['fat'] + sum(noodles['hidden_fat_g_per_100g']) / 2
        self.assertTrue(D('140') <= noodle_total_kcal <= D('165'), noodle_total_kcal)
        self.assertTrue(D('3.5') <= noodle_total_fat <= D('5.5'), noodle_total_fat)

        # Loose wok-fried rice uses USDA loose granular density (0.65 g/mL), while steamed/braised/gravy rice stay 0.79.
        fried_rice = food_nutrition([('cooked_rice', 100)], 'stir_fried')
        self.assertEqual(fried_rice['density'], STIR_FRIED_RICE_DENSITY)
        self.assertEqual(fried_rice['hidden_fat_g_per_100g'], STAPLE_STIR_FRY_OIL)
        self.assertEqual(food_nutrition([('cooked_rice', 100)], 'none')['density'], INGREDIENTS['cooked_rice'][2])
        self.assertEqual(food_nutrition([('cooked_rice', 100)], 'braised')['density'], INGREDIENTS['cooked_rice'][2])
        self.assertEqual(food_nutrition([('cooked_rice', 100)], 'thickened_gravy')['density'],
                         INGREDIENTS['cooked_rice'][2])

        # nutrition_for_ingredients matches food_nutrition for staple stir-fry hidden calories.
        calc = nutrition_for_ingredients([('cooked_rice', 70), ('egg', 15), ('beef', 10), ('garlic_chives', 5)],
                                         'stir_fried')
        model = food_nutrition([('cooked_rice', 70), ('egg', 15), ('beef', 10), ('garlic_chives', 5)], 'stir_fried')
        expected_mid = (sum(model['hidden_kcal_per_100g']) / 2).quantize(D('1'))
        self.assertAlmostEqual(int(calc['hidden_kcal']['mid']), int(expected_mid), delta=1)

        # Staple-dominant stir-fried main (even a 60/20/20 split) shares the single-wok staple oil rate across mix-ins,
        # rather than stacking leafy-green stir-fry oil (3-8 g/100g) on top of mixed-in egg/meat.
        mixed_60 = food_nutrition([('cooked_rice', 60), ('beef', 20), ('egg', 20)], 'stir_fried')
        self.assertEqual(mixed_60['hidden_fat_g_per_100g'], STAPLE_STIR_FRY_OIL)
        mixed_calc = nutrition_for_ingredients([('cooked_rice', 240), ('beef', 80), ('egg', 80)], 'stir_fried')
        self.assertAlmostEqual(int(mixed_calc['hidden_kcal']['mid']),
                               int((sum(mixed_60['hidden_kcal_per_100g']) / 2 * 4).quantize(D('1'))), delta=1)

        # Non-staple stir-fried side dish (pork + cabbage) still keeps the standard 3-8 g/100g stir-fry oil rate.
        side_dish = food_nutrition([('pork', 50), ('cabbage', 50)], 'stir_fried')
        self.assertEqual(side_dish['hidden_fat_g_per_100g'], (D('3'), D('8')))

    def test_gemini_prompt_and_ingredient_aliases_for_mixed_staples_and_scallions(self):
        from src.detection.gemini_vision import ingredient_key, instructions
        prompt = instructions('Traditional Chinese')
        self.assertIn('60/20/20', prompt)
        self.assertIn('scallion_pancake', prompt)
        for raw in ('scallion', 'Scallions', 'green_onion', 'green onion', 'spring_onion'):
            self.assertEqual(ingredient_key(raw), 'scallion', raw)

    def test_every_ingredient_of_the_table_can_be_recognised(self):
        from src.detection.gemini_vision import ingredient_key
        self.assertEqual([key for key in INGREDIENTS if ingredient_key(key) != key], [])

    def test_recipe_prior_never_drops_an_ingredient_it_has_no_role_for(self):
        """A stir-fried pasta's family has no sauce role: the tomato sauce keeps its share instead of vanishing."""
        for pasta, beef in ((45, 20), (20, 45)):  # a plausible staple share, and one the prior corrects
            fused = dict(nutrition_model.fuse_recipe_prior([('pasta', pasta), ('tomato_sauce', 35), ('beef', beef)], 'stir_fried'))
            self.assertEqual(fused['tomato_sauce'], 35)
            self.assertAlmostEqual(float(sum(fused.values())), 100, delta=0.2)

    def test_untraceable_photo_is_traced_once(self):
        from unittest.mock import patch
        from src.portion import bowl_profile
        jpeg = b'not a photo, first seen in this test'
        with patch.object(bowl_profile, '_decode_scaled', return_value=(None, 1.0)) as decode:
            for trace in (bowl_profile.trace_top_footprint, bowl_profile.trace_profile_vessel,
                          bowl_profile.trace_profile_mound_power):
                self.assertIsNone(trace(jpeg, [10, 10, 90, 90]))
                self.assertIsNone(trace(jpeg, [10, 10, 90, 90]))
        self.assertEqual(decode.call_count, 3)

    def test_unusable_profile_photo_falls_back_with_its_own_note(self):
        """The eye-level photo's failure is not blamed on the oblique photo, which was never taken here."""
        from src.ui.portions import portion_rows
        dish = {'detection_id': 'G1', 'class_name': 'other', 'display_name': '湯', 'container': 'bowl',
                'bounding_box': {'x_min': 100, 'y_min': 100, 'x_max': 300, 'y_max': 300},
                'components': [('clear_broth', 100)], 'cooking_method': 'none'}
        profile = {'geometry': vertical_card_scale([0, 0, 86, 54]),
                   'boxes': {'G1': {'food': [10, 10, 90, 60], 'container': None, 'base': None}}}
        [row], total, _ = portion_rows([dish], [300, 300, 386, 354], {}, {}, None, None, profile)
        self.assertEqual((row['notes'], row['volume_method']), (['profile_not_measurable'], 'top'))
        self.assertIsNotNone(total)


class WebAppThreeViewWiringTests(unittest.TestCase):
    def test_app_profile_args_and_top_photo_args_match_portion_rows_pipeline(self):
        """app.py's profile_args() and top_photo_args() forward image, size, lens, card, and plate into portion_rows."""
        from src.ui import app as web_app
        from src.ui.portions import portion_rows

        # Synthetic top-down plate + profile deep plate JPEGs
        top_canvas = np.full((600, 800, 3), (200, 200, 205), dtype=np.uint8)
        cv2.circle(top_canvas, (450, 300), 220, (248, 248, 250), -1)
        cv2.circle(top_canvas, (450, 300), 150, (70, 125, 180), -1)
        prof_canvas = np.full((360, 640, 3), (190, 195, 200), dtype=np.uint8)
        prof_canvas[230:, :] = (140, 175, 205)
        cv2.ellipse(prof_canvas, (320, 290), (125, 10), 0, 0, 360, (35, 40, 45), -1)
        poly = np.array([[120, 220], [520, 220], [490, 255], [440, 288], [200, 288], [150, 255]], np.int32)
        cv2.fillPoly(prof_canvas, [poly], (242, 244, 246))
        fpts = [[x, int(round(230 - 90 * (1.0 - abs((x - 320) / 165.0) ** 2)))]
                for x in range(155, 486)] + [[485, 230], [155, 230]]
        cv2.fillPoly(prof_canvas, [np.array(fpts, np.int32)], (70, 140, 195))

        top_photo = {'image': _jpg(top_canvas), 'shown': _jpg(top_canvas), 'size': (800, 600), 'lens': 0.75}
        prof_photo = {'image': _jpg(prof_canvas), 'shown': _jpg(prof_canvas), 'size': (640, 360), 'lens': 0.75}
        top_card = [[30, 220], [201.2, 220], [201.2, 328.0], [30, 328.0]]  # 0.05 cm/px
        prof_card = [[10, 140], [10 + 108.0, 140], [10 + 108.0, 140 + 171.2], [10, 140 + 171.2]]  # 0.05 cm/px portrait
        prof_geom = vertical_card_scale(prof_card)
        item = {
            'detection_id': 'G1', 'class_name': 'fried_rice', 'display_name': '炒飯', 'container': 'plate',
            'shape': 'mound', 'components': [('cooked_rice', 75), ('egg', 15), ('beef', 10)],
            'cooking_method': 'stir_fried',
            'bounding_box': {'x_min': 300, 'y_min': 150, 'x_max': 600, 'y_max': 450},
        }
        result = {'items': [item], 'plate': [230.0, 80.0, 670.0, 520.0], 'traced': True}
        prof_state = {'geometry': prof_geom, 'card': prof_card, 'boxes': {'G1': {'food': [155, 140, 485, 232]}}}

        import unittest.mock
        fake_state = {'preview': top_photo, 'profile_photo': prof_photo, 'profile': prof_state,
                      'card_box': top_card, 'result': result}
        with unittest.mock.patch.object(web_app.st, 'session_state', fake_state):
            p_args = web_app.profile_args()
            t_args = web_app.top_photo_args(result)

        self.assertIs(p_args['photo'], prof_photo)
        self.assertEqual(p_args['card'], prof_card)
        self.assertEqual(t_args['plate'], result['plate'])
        self.assertEqual(t_args['lens'], 0.75)

        rows_wired, tot_wired, _ = portion_rows([item], top_card, {}, {}, profile=p_args, top_photo=t_args)
        rows_old, _, _ = portion_rows([item], top_card, {}, {},
                                      profile={'geometry': prof_geom, 'boxes': prof_state['boxes']})
        # Wired web path activates deep-plate cavity & OpenCV top_fill / mound_power (unlike unwired fallback).
        self.assertGreater(rows_wired[0]['profile_assumptions']['well_depth_cm'], 0.5)
        self.assertEqual(rows_old[0]['profile_assumptions']['well_depth_cm'], 0.0)
        self.assertIsNotNone(tot_wired)


class RecipePriorAndBowlBoundsTests(unittest.TestCase):
    def test_recipe_prior_fusion_saucy_and_composite_dishes_without_affecting_simple_foods(self):
        from decimal import Decimal as D
        from src.portion.nutrition_model import food_nutrition, fuse_recipe_prior, infer_dish_family

        # 1. Thickened-gravy rice bowl with severely under-reported (5%) gravy -> lifted to >= 20%
        raw_5 = [('cooked_rice', 70), ('beef', 10), ('egg', 10), ('gravy_sauce', 5), ('leafy_vegetable', 5)]
        self.assertEqual(infer_dish_family(raw_5, 'thickened_gravy', 'bowl'), 'gravy_rice_bowl')
        fused_5 = dict(fuse_recipe_prior(raw_5, 'thickened_gravy', container='bowl', bowl_structure='mixed'))
        self.assertGreaterEqual(float(fused_5['gravy_sauce']), 20.0)
        self.assertLessEqual(float(fused_5['cooked_rice']), 60.0)
        self.assertAlmostEqual(sum(float(v) for v in fused_5.values()), 100.0, delta=0.5)
        # Void-filling density rises vs dry rice (0.79) and energy density drops vs un-fused 5% gravy
        n_raw = food_nutrition(raw_5, 'thickened_gravy')
        n_fused = food_nutrition(list(fused_5.items()), 'thickened_gravy')
        self.assertGreater(n_fused['density'], D('0.90'))
        self.assertLess(n_fused['visible_kcal_per_100g'], n_raw['visible_kcal_per_100g'])
        # Plain steamed rice inside thickened_gravy multi-ingredient bowl is not double-oiled
        self.assertLess(n_fused['hidden_kcal_per_100g'][1], D('10'))

        # 2. Thickened-gravy rice bowl where vision completely omitted gravy_sauce -> injected >= 20%
        raw_0 = [('cooked_rice', 70), ('beef', 15), ('egg', 15)]
        fused_0 = dict(fuse_recipe_prior(raw_0, 'thickened_gravy', container='bowl'))
        self.assertIn('gravy_sauce', fused_0)
        self.assertGreaterEqual(float(fused_0['gravy_sauce']), 20.0)

        # 3. Curry rice with 5% reported curry_sauce -> lifted to >= 20%
        curry_5 = [('cooked_rice', 70), ('chicken', 15), ('potato', 10), ('curry_sauce', 5)]
        self.assertEqual(infer_dish_family(curry_5, 'stewed', 'plate'), 'curry_rice')
        fused_curry = dict(fuse_recipe_prior(curry_5, 'stewed', container='plate'))
        self.assertGreaterEqual(float(fused_curry['curry_sauce']), 20.0)

        # 4. Fried rice: extreme topping-heavy split (40/30/30) pulls back to >= 55% staple; plausible 75/15/8/2 stays exact
        fr_40 = [('cooked_rice', 40), ('beef', 30), ('egg', 30)]
        fused_fr40 = dict(fuse_recipe_prior(fr_40, 'stir_fried', container='plate'))
        self.assertGreaterEqual(float(fused_fr40['cooked_rice']), 55.0)
        self.assertAlmostEqual(float(fused_fr40['beef']), float(fused_fr40['egg']), delta=0.2)
        fr_75 = [('cooked_rice', 75), ('beef', 15), ('egg', 8), ('garlic_chives', 2)]
        fused_fr75 = dict(fuse_recipe_prior(fr_75, 'stir_fried', container='plate'))
        self.assertEqual(float(fused_fr75['cooked_rice']), 75.0)

        # 5. Soup noodles with low 15% broth -> lifted to >= 38%
        noodle_15 = [('noodles', 60), ('beef', 20), ('leafy_vegetable', 5), ('clear_broth', 15)]
        self.assertEqual(infer_dish_family(noodle_15, 'soup', 'bowl'), 'soup_noodle_or_soup')
        fused_soup = dict(fuse_recipe_prior(noodle_15, 'soup', container='bowl'))
        self.assertGreaterEqual(float(fused_soup['clear_broth']), 38.0)

        # 6. A soup without noodles or rice keeps the shares that were seen, however thin or full it is
        for soup, method in (([('clear_broth', 90), ('egg', 7), ('scallion', 3)], 'soup'),
                             ([('clear_broth', 50), ('dumplings', 50)], 'soup'),
                             ([('napa_cabbage', 80), ('clear_broth', 20)], 'braised')):  # a stew with some broth
            self.assertEqual(infer_dish_family(soup, method, 'bowl'), 'soup_noodle_or_soup')
            self.assertEqual(fuse_recipe_prior(soup, method, container='bowl', layers={'egg': 'base'}), soup)
        for seen, broth in ((10, 38.0), (0, 76.5)):  # far too little broth, and none reported
            soup = [('tofu', 60 - seen), ('egg', 40)] + [('clear_broth', seen)] * (seen > 0)
            fused = dict(fuse_recipe_prior(soup, 'soup', container='bowl'))
            self.assertAlmostEqual(float(fused['clear_broth']), broth, delta=0.1)
            self.assertAlmostEqual(float(fused['tofu'] / fused['egg']), (60 - seen) / 40, delta=0.02)
            self.assertAlmostEqual(float(sum(fused.values())), 100, delta=0.2)

        # 7. Anti-regression guards: plain white rice, single side dish, non-staple bento side, and drinks untouched
        for comps, method, cont in [
            ([('cooked_rice', 100)], 'none', 'bowl'),
            ([('cabbage', 100)], 'stir_fried', 'plate'),
            ([('pork', 50), ('cabbage', 50)], 'stir_fried', 'plate'),
            ([('milk_tea', 85), ('tapioca_pearls', 15)], 'drink_half', 'cup'),
        ]:
            self.assertIsNone(infer_dish_family(comps, method, cont), (comps, method, cont))
            self.assertEqual(fuse_recipe_prior(comps, method, container=cont), comps)

    def test_oblique_bowl_volume_never_collapses_to_zero_lower_bound(self):
        from src.portion.multi_view import bowl_volume

        # Moderately filled bowl AND wide-flange bowl (including under-boxed rim_y2 < food_y2) must keep low > 0 mL.
        geom = {'cm_per_px': 0.022, 'elevation_deg': 32.0, 'camera_cm': 34.0}
        cont = [770.0, 250.0, 1460.0, 680.0]
        food = [850.0, 355.0, 1327.0, 545.0]
        for rim in ([770.0, 250.0, 1460.0, 565.0], [770.0, 250.0, 1460.0, 370.0], None):
            vol, depth = bowl_volume(16.0, cont, food, geom, cup=False, side_rim_box_px=rim)
            self.assertGreater(vol[0], 0.0, f'low volume collapsed to 0 for rim={rim}')
            self.assertGreater(vol[1], vol[0])
            self.assertGreater(vol[2], vol[1])
            self.assertGreater(depth[0], 0.5)

    def test_top_footprint_masks_outside_plate_and_is_invariant_to_loose_box(self):
        from src.portion.bowl_profile import trace_top_footprint

        # Wooden table background, white circular plate, brownish food pile inside plate
        canvas = np.full((600, 800, 3), (125, 150, 175), dtype=np.uint8)
        cv2.circle(canvas, (450, 300), 210, (245, 245, 248), -1)
        cv2.ellipse(canvas, (465, 305), (135, 120), 0, 0, 360, (65, 125, 185), -1)
        jpeg = _jpg(canvas)
        plate = [240.0, 90.0, 660.0, 510.0]
        tight_in = [325.0, 180.0, 605.0, 430.0]
        loose_in = [242.0, 175.0, 605.0, 430.0]  # extends left across rim onto table corners

        fp_tight = trace_top_footprint(jpeg, tight_in, plate)
        fp_loose = trace_top_footprint(jpeg, loose_in, plate)
        self.assertIsNotNone(fp_tight)
        self.assertIsNotNone(fp_loose)
        area_t = (fp_tight['box'][2] - fp_tight['box'][0]) * (fp_tight['box'][3] - fp_tight['box'][1]) * fp_tight['fill']
        area_l = (fp_loose['box'][2] - fp_loose['box'][0]) * (fp_loose['box'][3] - fp_loose['box'][1]) * fp_loose['fill']
        # Foreground area & tight box must agree within 5% even when input box spills over rim & table.
        self.assertAlmostEqual(area_t, area_l, delta=area_t * 0.05)
        self.assertAlmostEqual(fp_tight['box'][0], fp_loose['box'][0], delta=8.0)

    def test_gemini_prompt_requests_3d_weight_share_for_sauces_and_bases(self):
        from src.detection.gemini_vision import instructions
        prompt = instructions('Traditional Chinese')
        self.assertIn('3D TOTAL WEIGHT', prompt)
        self.assertIn('gravy_sauce', prompt)


if __name__ == '__main__':
    unittest.main()
