"""Two-photo (top + side) volume: card geometry, height and bowl models, synthetic-scene accuracy, page wiring.

Everything here is synthetic: exact geometry, a pinhole-camera simulator with known true volumes, synthetic card
images and fake Gemini clients. It checks the method's geometry, not its accuracy on real food (that needs weighed
meals, docs/multi_view_volume_v0.md).
"""
from decimal import Decimal
import json
import math
from pathlib import Path
import random
import tempfile
import unittest

import cv2
import numpy as np
from PIL import Image

from src.evaluation import multi_view_sim as sim
from src.portion.card_locator import SIDE_SQUASHES, load_card_reference, locate_card
from src.portion.multi_view import (CARD_LONG_CM, CARD_SHORT_CM, footprint_depth, front_hidden,
                                    marked_card_geometry, multi_view_volume, peak_height,
                                    plate_extent, profile_measure, profile_volume, side_view_geometry,
                                    vertical_card_scale)
from src.portion.rough_volume import rough_volume
from src.ui import theme
from src.ui.corner_picker import corners_in_card_order
from src.ui.portions import portion_rows
from tests.test_card_locator import LOGO_W_CM, card_image, photo_with_card, synthetic_logo
from tests.test_gemini_vision import FakeClient, reply
from tools.setup_card_reference import measure_reference, write_reference

NO_NOISE = {'box_noise': 0.0, 'card_scale_noise': 0.0, 'card_angle_noise_deg': 0.0}


def affine_card(scale, elevation_deg, turn_deg=0.0, lean=0.0, origin=(1000.0, 1500.0)):
    """Card outline TL, TR, BR, BL under the local table->photo map ((X + k Y) / s, -Y sin t / s)."""
    t, p = math.radians(elevation_deg), math.radians(turn_deg)
    out = []
    for x, y in ((-1, 1), (1, 1), (1, -1), (-1, -1)):
        lx, ly = x * CARD_LONG_CM / 2, y * CARD_SHORT_CM / 2
        X, Y = lx * math.cos(p) - ly * math.sin(p), lx * math.sin(p) + ly * math.cos(p)
        out.append([origin[0] + (X + lean * Y) / scale, origin[1] - Y * math.sin(t) / scale])
    return out


class CardGeometryTests(unittest.TestCase):
    def test_scale_and_angle_whatever_the_turn_and_lean(self):
        """Any side of the flat card may face the camera: short sides (90, -90) and the top edge (180) too."""
        for elevation, turn, lean in ((25, 0, 0), (25, 20, 0), (40, -30, 0.2), (18, 10, -0.3), (25, 90, 0.1),
                                      (20, 93, -0.4), (30, 135, 0.3), (25, 180, 0.2), (35, -90, -0.1), (22, -150, 0)):
            g = side_view_geometry(affine_card(0.02, elevation, turn, lean))
            self.assertAlmostEqual(g['elevation_deg'], elevation, places=6)
            self.assertAlmostEqual(g['cm_per_px'], 0.02, places=9)
            self.assertAlmostEqual(math.cos(math.radians(g['azimuth_deg'] - turn)), 1, places=9)

    def test_a_card_held_up_is_refused(self):
        """Upright in the hand it keeps its shape instead of being squashed: no camera angle can be read off it."""
        for card in ([[190, 990], [170, 400], [550, 400], [570, 950]], [[200, 300], [1060, 320], [1050, 850], [190, 830]]):
            with self.assertRaisesRegex(ValueError, 'side_photo_angle_out_of_range'):
                side_view_geometry(card)
            for first in range(4):  # clicked corners: any of them can come first
                with self.assertRaisesRegex(ValueError, 'side_photo_angle_out_of_range'):
                    marked_card_geometry(card[first:] + card[:first], (2048, 1152))

    def test_corners_marked_by_hand_whichever_way_the_card_lies(self):
        """Clicked corners do not say which side is the long one; seen from the side, it often looks shorter."""
        cam = sim.side_camera(25, 42)
        for x in (-11.0, 9.0):
            for turn in range(0, 180, 15):
                corners = sim.project(sim.card_corners((x, 1.0), turn), cam)
                marked = corners_in_card_order([list(corners[i]) for i in (2, 0, 3, 1)], side=True)
                g = marked_card_geometry(marked, sim.IMAGE)
                self.assertAlmostEqual(g['elevation_deg'], 24, delta=3, msg=(x, turn))
        with self.assertRaisesRegex(ValueError, 'invalid_side_card'):
            marked_card_geometry([[0, 0], [10, 0]], sim.IMAGE)
        with self.assertRaisesRegex(ValueError, 'invalid_side_card'):
            marked_card_geometry([[5, 5]] * 4, sim.IMAGE)

    def test_hand_drawn_box_assumes_the_long_side_faces_the_camera(self):
        g = side_view_geometry([100, 200, 100 + 856, 200 + 260])
        self.assertAlmostEqual(g['cm_per_px'], 0.01)
        self.assertAlmostEqual(g['elevation_deg'], math.degrees(math.asin(2.6 / CARD_SHORT_CM)), places=6)
        self.assertEqual(g['card_source'], 'box')

    def test_top_views_and_slivers_are_refused(self):
        for box in ([0, 0, 856, 540], [0, 0, 856, 460], [0, 0, 856, 50]):  # about 90, 58 and 5 degrees
            with self.assertRaisesRegex(ValueError, 'side_photo_angle_out_of_range'):
                side_view_geometry(box)
        with self.assertRaisesRegex(ValueError, 'invalid_side_card'):
            side_view_geometry('card')


class HeightModelTests(unittest.TestCase):
    def test_peak_height_inverts_the_side_view_extent(self):
        t = math.radians(25)
        for h, power in ((4.0, 2.0), (1.5, 6.0), (6.5, 1.8)):
            extent = plate_extent(h, 5.0, power, t, 42.0)
            low, high = peak_height(extent, 10.0, t, power, 42.0)
            self.assertAlmostEqual(low, h, places=3)
            self.assertEqual(low, high)

    def test_a_dish_too_flat_to_show_its_top_gets_a_range_from_zero(self):
        t = math.radians(30)
        low, high = peak_height(plate_extent(0.0, 5.0, 2.0, t, 42.0), 10.0, t, 2.0, 42.0)
        self.assertEqual(low, 0.0)
        self.assertGreater(high, 0.5)

    def test_footprint_depth_picks_the_extent_along_the_view(self):
        self.assertEqual(footprint_depth(12.0, 6.0, 11.8), (5.4, 6.6))   # side width matches 12 -> depth is 6
        self.assertEqual(footprint_depth(6.0, 12.0, 11.8), (5.4, 6.6))
        low, high = footprint_depth(10.0, 9.5, 9.8)                      # round-ish: the mean, wider
        self.assertTrue(low < 9.75 < high)


class SyntheticSceneTests(unittest.TestCase):
    def test_exact_scenes_contain_the_true_volume(self):
        rng = random.Random(3)
        for kind in ('heap', 'slab', 'bowl'):
            for _ in range(6):
                s = sim.scene(kind, rng, **NO_NOISE)
                _, multi = sim.estimate(s)
                self.assertIsNotNone(multi, kind)
                self.assertTrue(float(multi['low']) <= s['true_ml'] <= float(multi['high']), (kind, s['true_ml'], multi))

    def test_side_photo_beats_the_single_photo_on_noisy_scenes(self):
        for kind, max_mape in (('heap', 0.25), ('slab', 0.40), ('bowl', 0.20)):
            report = sim.benchmark(kind, n=25, seed=21)
            self.assertEqual(report['two_photo_failed'], 0, kind)
            self.assertLess(report['multi']['mape'], report['single']['mape'], kind)
            self.assertLess(report['multi']['mape'], max_mape, kind)
            self.assertGreaterEqual(report['multi']['coverage'], 0.9, kind)

    def test_bowl_heap_and_level_are_read_from_the_side(self):
        rng = random.Random(1)
        cam = sim.side_camera(25, 42)
        card = sim.measured_card((-12.5, 0), 0, cam, rng)
        top_cam = sim.top_camera(40)
        top_card = sim.measured_card((-12.5, 0), 0, top_cam, rng)
        for fill, heap in ((0.7, 0.0), (1.0, 3.0)):
            bowl, food, true_ml = sim.bowl_scene_points(6.5, 0.6, 7.0, 0.5, fill, heap)
            top_box = sim.bbox(sim.project(sim._circle(6.5, 7.0, (0.0, 0.0)), top_cam))
            out = multi_view_volume('beef_noodles', top_box, top_card, sim.bbox(sim.project(food, cam)),
                                    side_view_geometry(card), 'bowl', sim.bbox(sim.project(bowl, cam)))
            volume = out['volume_ml']
            self.assertTrue(volume['low'] <= true_ml <= volume['high'])
            self.assertLess(abs(float(volume['mid']) - true_ml) / true_ml, 0.15)
            self.assertTrue(out['height_cm']['low'] <= 6.5 <= out['height_cm']['high'])

    def test_drink_cup_is_read_like_a_tall_bowl(self):
        rng = random.Random(2)
        cam = sim.side_camera(25, 42)
        card = sim.measured_card((-12.5, 0), 0, cam, rng)
        top_cam = sim.top_camera(40)
        top_card = sim.measured_card((-12.5, 0), 0, top_cam, rng)
        cup, drink, true_ml = sim.bowl_scene_points(4.5, 0.56, 17.7, 0.3, 0.9, 0.0)  # a 700 mL cup, 90% full
        top_box = sim.bbox(sim.project(sim._circle(4.5, 17.7, (0.0, 0.0)), top_cam))
        out = multi_view_volume('bubble_milk_tea', top_box, top_card, sim.bbox(sim.project(drink, cam)),
                                side_view_geometry(card), 'cup', sim.bbox(sim.project(cup, cam)))
        self.assertEqual(out['shape'], 'cup')
        self.assertTrue(out['volume_ml']['low'] <= true_ml <= out['volume_ml']['high'], (true_ml, out['volume_ml']))
        single = rough_volume('bubble_milk_tea', top_box, top_card)['volume_ml']
        self.assertTrue(single['low'] <= true_ml <= single['high'], (true_ml, single))
        side_error = abs(float(out['volume_ml']['mid']) - true_ml) / true_ml
        self.assertLess(side_error, 0.1)  # the measured height and rim width beat the cup-size prior
        self.assertLess(side_error, abs(float(single['mid']) - true_ml) / true_ml)

    def test_whole_fruit_height_comes_from_its_outline(self):
        rng = random.Random(4)
        cam = sim.side_camera(25, 42)
        card = sim.measured_card((-12.5, 0), 0, cam, rng)
        top_cam = sim.top_camera(40)
        top_card = sim.measured_card((-12.5, 0), 0, top_cam, rng)
        r = 3.81  # a 7.62 cm apple resting on the table
        sphere = [(r * math.sin(a) * math.cos(b), r * math.sin(a) * math.sin(b), r + r * math.cos(a))
                  for a in (math.pi * i / 24 for i in range(25)) for b in (math.pi * j / 24 for j in range(48))]
        true_ml = 4 / 3 * math.pi * r ** 3
        out = multi_view_volume('mystery_fruit', sim.bbox(sim.project(sphere, top_cam)), top_card,
                                sim.bbox(sim.project(sphere, cam)), side_view_geometry(card), 'plate', None, 'whole')
        self.assertEqual(out['shape'], 'whole')
        self.assertTrue(out['height_cm']['low'] <= 2 * r <= out['height_cm']['high'], out['height_cm'])
        self.assertTrue(out['volume_ml']['low'] <= true_ml <= out['volume_ml']['high'], (true_ml, out['volume_ml']))

    def test_bowl_needs_its_container_box(self):
        with self.assertRaisesRegex(ValueError, 'side_container_box_missing'):
            multi_view_volume('beef_noodles', [0, 0, 400, 400], [[0, 0], [856, 0], [856, 540], [0, 540]],
                              [0, 0, 300, 100], side_view_geometry([0, 0, 856, 260]), 'bowl')

    def test_bowl_volume_near_camera_steep_angle_never_hits_projection_pole(self):
        """A close phone (27-32 cm) at 38-49 deg has projection pole < 60 cm and must never blow up to 59.7 cm / 0 mL."""
        top_card = [[395, 368], [804, 364], [805, 616], [394, 621]]
        top_box = [845, 48, 1665, 825]
        for elev, dist, rim, bowl, food in (
            (39.0, 28.0, [823, 137, 1622, 559], [823, 137, 1622, 665], [897, 253, 1509, 533]),
            (49.0, 27.0, [645, 159, 1497, 733], [645, 159, 1497, 774], [756, 292, 1391, 677]),
        ):
            geom = {'cm_per_px': 0.019, 'elevation_deg': elev, 'camera_cm': dist}
            out = multi_view_volume('other', top_box, top_card, food, geom, container='bowl',
                                    side_container_box_px=bowl, side_rim_box_px=rim)
            self.assertLess(out['height_cm']['high'], Decimal('15.0'), elev)
            self.assertGreater(out['height_cm']['mid'], Decimal('2.0'), elev)
            self.assertGreater(out['volume_ml']['mid'], Decimal('100'), elev)

    def test_bowl_volume_flange_offset_compensates_wide_rim_lip(self):
        """When a wide rim flange lifts food bottom above rim bottom, flange compensation recovers fill depth."""
        top_card = [[395, 368], [804, 364], [805, 616], [394, 621]]
        top_box = [845, 48, 1665, 825]
        geom = {'cm_per_px': 0.020, 'elevation_deg': 35.0, 'camera_cm': 32.0}
        rim = [772, 50, 1657, 452]
        bowl = [772, 50, 1657, 591]
        food_flanged = [868, 168, 1538, 414]  # rim[3] - food[3] = 38 px flange gap
        without_rim = multi_view_volume('other', top_box, top_card, food_flanged, geom, 'bowl', bowl)
        with_rim = multi_view_volume('other', top_box, top_card, food_flanged, geom, 'bowl', bowl, side_rim_box_px=rim)
        self.assertGreater(with_rim['volume_ml']['mid'], without_rim['volume_ml']['mid'])
        # Thin-rim bowl (food bottom >= rim bottom) stays identical.
        food_thin = [800, 168, 1620, 460]
        thin_a = multi_view_volume('other', top_box, top_card, food_thin, geom, 'bowl', bowl)
        thin_b = multi_view_volume('other', top_box, top_card, food_thin, geom, 'bowl', bowl, side_rim_box_px=rim)
        self.assertEqual(thin_a['volume_ml'], thin_b['volume_ml'])


class SideCardFinderTests(unittest.TestCase):
    def test_squashed_card_in_a_side_photo_is_found(self):
        logo = synthetic_logo()
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder) / 'data'
            logo_w = round(LOGO_W_CM * 405)
            small = cv2.resize(logo, (logo_w, round(logo_w * logo.shape[0] / logo.shape[1])), interpolation=cv2.INTER_AREA)
            write_reference(data / 'card_reference', small, measure_reference(card_image(logo, 405), small), root=data)
            reference = load_card_reference(data / 'card_reference')
            card = card_image(logo, 60)
            squash = 0.5  # seen from 30 degrees above the table
            squashed = cv2.resize(card, (card.shape[1], round(card.shape[0] * squash)), interpolation=cv2.INTER_AREA)
            photo, corners = photo_with_card(squashed, 0)
            self.assertIsNone(locate_card(photo, reference))  # the top-view search does not expect a squashed logo
            found = locate_card(photo, reference, SIDE_SQUASHES)
            self.assertIsNotNone(found)
            self.assertEqual(found['outline'], 'traced')  # the logo's squash alone is too coarse for the angle
            g = side_view_geometry(found['quad'])
            self.assertAlmostEqual(g['elevation_deg'], 30, delta=4)
            self.assertAlmostEqual(g['cm_per_px'], 1 / 60, delta=0.1 / 60)
            np.testing.assert_allclose(found['quad'], corners, atol=8)


class SideViewWiringTests(unittest.TestCase):
    def test_gemini_side_answer_maps_numbers_to_dishes(self):
        from src.detection.gemini_vision import recognize_side_view
        answer = {'dishes': [{'number': 1, 'food_box_2d': [400, 100, 600, 500], 'container_box_2d': [], 'rests_on': 'food'},
                             {'number': 2, 'food_box_2d': [300, 550, 500, 900], 'container_box_2d': [280, 520, 800, 950],
                              'rim_box_2d': [280, 520, 420, 950]},
                             {'number': 7, 'food_box_2d': [1, 2, 3, 4], 'container_box_2d': []}],
                  'plate_box_2d': [350, 50, 1000, 950], 'notes': ''}
        client = FakeClient(reply(text=json.dumps(answer)))
        out = recognize_side_view(Image.new('RGB', (1000, 800), 'white'),
                                  [('G1', '白飯', 'plate'), ('G2', '牛肉麵', 'bowl')],
                                  clients=[('gemini_api', client)], models=('gemini-3.5-flash-lite',))
        self.assertEqual(out['boxes']['G1'],
                         {'food': [100.0, 320.0, 500.0, 480.0], 'container': None, 'rim': None, 'on_food': True})
        self.assertEqual(out['boxes']['G2']['container'], [520.0, 224.0, 950.0, 640.0])
        self.assertEqual(out['boxes']['G2']['rim'], [520.0, 224.0, 950.0, 336.0])
        self.assertFalse(out['boxes']['G2']['on_food'])  # an answer without the field
        self.assertNotIn('G7', out['boxes'])
        self.assertEqual(out['plate'], [50.0, 280.0, 950.0, 800.0])
        self.assertIn('02 牛肉麵 (bowl)', client.calls[0]['contents'][1])

    def test_portion_rows_use_the_side_photo_and_keep_the_single_estimate(self):
        rng = random.Random(4)
        s = sim.scene('heap', rng, **NO_NOISE)
        x0, y0, x1, y1 = s['top_box']
        item = {'detection_id': 'G1', 'class_name': 'cooked_rice_region', 'display_name': '白飯', 'container': 'plate',
                'components': [('cooked_rice', 100)], 'cooking_method': 'none',
                'bounding_box': {'x_min': x0, 'y_min': y0, 'x_max': x1, 'y_max': y1}}
        side = {'geometry': side_view_geometry(s['side_card']), 'boxes': {'G1': {'food': s['side_box'], 'container': None}}}
        rows, total, _ = portion_rows([item], s['top_card'], {}, {}, side)
        row = rows[0]
        self.assertEqual(row['volume_method'], 'side')
        self.assertIsNotNone(row['single_volume_ml'])
        self.assertTrue(row['volume_ml']['low'] <= round(s['true_ml']) <= row['volume_ml']['high'])
        self.assertIsNotNone(total)
        html = theme.side_table(rows)
        self.assertIn('只用俯視照', html)
        self.assertIn('白飯', html)
        bad = {'geometry': side['geometry'], 'boxes': {'G1': {'food': [5, 5, 4, 4], 'container': None}}}
        fallback = portion_rows([item], s['top_card'], {}, {}, bad)[0][0]
        self.assertEqual(fallback['volume_method'], 'top')
        self.assertIn('invalid_side_box', fallback['notes'])

    def test_dish_behind_another_keeps_the_single_estimate(self):
        """Only the top of the dish at the back shows above the one in front: its height would come out far too low."""
        s = sim.scene('heap', random.Random(4), **NO_NOISE)
        x0, y0, x1, y1 = s['top_box']
        item = {'class_name': 'cooked_rice_region', 'display_name': '白飯', 'container': 'plate',
                'components': [('cooked_rice', 100)], 'cooking_method': 'none',
                'bounding_box': {'x_min': x0, 'y_min': y0, 'x_max': x1, 'y_max': y1}}
        left, top, right, bottom = s['side_box']
        middle, width = (top + bottom) / 2, right - left
        behind, beside = [left, top, right, middle], [right + 5, middle, right + 5 + width, bottom + 40]
        for nearer, hidden in ((s['side_box'], True), (beside, False), ([right - 0.2 * width, *beside[1:]], False)):
            side = {'geometry': side_view_geometry(s['side_card']),
                    'boxes': {'G1': {'food': behind, 'container': None}, 'G2': {'food': nearer, 'container': None}}}
            rows, _, _ = portion_rows([{**item, 'detection_id': 'G1'}, {**item, 'detection_id': 'G2'}], s['top_card'],
                                      {}, {}, side)
            self.assertEqual(rows[0]['volume_method'], 'top' if hidden else 'side')
            self.assertEqual('side_front_hidden' in rows[0]['notes'], hidden)
            self.assertEqual(rows[1]['volume_method'], 'side')  # nothing stands in front of the nearest dish
        bowl = [left, top, right, bottom + 60]  # the bowl reaches lower than the food in it, and hides what is behind
        self.assertTrue(front_hidden(behind, [bowl]))
        self.assertFalse(front_hidden(bowl, [behind]))

    def test_side_table_keeps_top_only_grams_for_reference_table_dishes(self):
        rng = random.Random(4)
        s = sim.scene('heap', rng, **NO_NOISE)
        x0, y0, x1, y1 = s['top_box']
        item = {'detection_id': 'G1', 'class_name': 'mystery_dish', 'display_name': '家常菜', 'container': 'plate',
                'bounding_box': {'x_min': x0, 'y_min': y0, 'x_max': x1, 'y_max': y1}}
        reference = {'mystery_dish': {'density': Decimal('0.800'), 'kcal_per_100g': Decimal('120'),
                                      'density_source_url': 'https://example.org/d',
                                      'kcal_source_url': 'https://example.org/k'}}
        side = {'geometry': side_view_geometry(s['side_card']), 'boxes': {'G1': {'food': s['side_box'], 'container': None}}}
        rows, total, _ = portion_rows([item], s['top_card'], reference, {}, side)
        self.assertIsNotNone(rows[0]['single_grams'])
        self.assertIsNotNone(total)
        html = theme.side_table(rows)
        self.assertIn(f"{rows[0]['single_grams']['low']}–{rows[0]['single_grams']['high']} g", html)


class VerticalProfileAndThreeViewTests(unittest.TestCase):
    def test_vertical_card_scale_landscape_portrait_and_tilted(self):
        # 10 px per mm => 0.01 cm/px
        land = vertical_card_scale([100, 200, 100 + 856, 200 + 539.8])
        self.assertEqual(land['orientation'], 'landscape')
        self.assertAlmostEqual(land['cm_per_px'], 0.01, places=5)
        self.assertAlmostEqual(land['card_height_cm'], CARD_SHORT_CM, places=3)

        port = vertical_card_scale([[100, 100], [100 + 539.8, 100], [100 + 539.8, 100 + 856], [100, 100 + 856]])
        self.assertEqual(port['orientation'], 'portrait')
        self.assertAlmostEqual(port['cm_per_px'], 0.01, places=5)
        self.assertAlmostEqual(port['card_height_cm'], CARD_LONG_CM, places=3)

        with self.assertRaisesRegex(ValueError, 'card_box_shape_not_a_card'):
            vertical_card_scale([100, 100, 400, 400])
        with self.assertRaisesRegex(ValueError, 'invalid_card_box'):
            vertical_card_scale([100, 100, 100, 400])

    def test_profile_measure_and_3view_bowl_fusion(self):
        # Upright landscape card at 0.02 cm/px (50 px/cm): 428 x 269.9 px.
        vcard = vertical_card_scale([20, 200, 20 + 428, 200 + 269.9])
        # Bowl in eye-level profile: rim 17.0 cm (850 px), outer height 7.0 cm (350 px), base 11.0 cm (550 px).
        pbox = {'food': None, 'container': [500, 150, 1350, 500], 'base': [650, 480, 1200, 500]}
        measured = profile_measure(pbox, vcard, container='bowl')
        self.assertEqual(measured['kind'], 'bowl')
        self.assertAlmostEqual(measured['outer_height_cm'][1], 7.0, delta=0.1)
        self.assertAlmostEqual(measured['rim_cm'][1], 17.0, delta=0.2)
        self.assertAlmostEqual(measured['base_ratio'][1], 11.0 / 17.0, delta=0.02)
        self.assertEqual(measured['heap_cm'][1], 0.0)

        top_card = [0, 0, 856, 539.8]  # 0.01 cm/px
        top_box = [100, 100, 1800, 1800]  # 17 cm top box
        two_view = profile_volume('braised_pork_over_rice', top_box, top_card, measured, container='bowl')
        self.assertEqual(two_view['method'], 'top+profile')
        self.assertAlmostEqual(float(two_view['height_cm']['mid']), 6.45, delta=0.2)  # 7.0 outer - ~0.55 bottom

        # Fuse with oblique 30 deg view: full-ish bowl (food near rim) vs lower-fill bowl (food dropped inside rim).
        ob_full = {'container': [200, 100, 1050, 500], 'food': [220, 125, 1030, 320],
                   'rim': [200, 100, 1050, 320], 'geometry': {'elevation_deg': 30.0}}
        ob_half = {'container': [200, 100, 1050, 500], 'food': [260, 210, 990, 320],
                   'rim': [200, 100, 1050, 320], 'geometry': {'elevation_deg': 30.0}}
        full_3v = profile_volume('braised_pork_over_rice', top_box, top_card, measured, container='bowl', oblique=ob_full)
        half_3v = profile_volume('braised_pork_over_rice', top_box, top_card, measured, container='bowl', oblique=ob_half)
        self.assertEqual(full_3v['method'], 'top+oblique+profile')
        self.assertEqual(half_3v['method'], 'top+oblique+profile')
        self.assertGreater(full_3v['volume_ml']['mid'], half_3v['volume_ml']['mid'])
        self.assertLess(half_3v['volume_ml']['mid'], two_view['volume_ml']['mid'])

        # Heaped bowl above rim is measured directly from profile_measure.
        heaped_pbox = {**pbox, 'food': [550, 50, 1300, 180]}  # rises 100 px = 2.0 cm above rim y=150
        heaped_meas = profile_measure(heaped_pbox, vcard, container='bowl')
        self.assertAlmostEqual(heaped_meas['heap_cm'][1], 2.0, delta=0.1)
        heaped_vol = profile_volume('braised_pork_over_rice', top_box, top_card, heaped_meas, container='bowl')
        self.assertGreater(heaped_vol['volume_ml']['mid'], two_view['volume_ml']['mid'])

        # Plate dish peak height measured directly at eye level.
        plate_meas = profile_measure({'food': [400, 300, 900, 450], 'container': None, 'base': None},
                                     vcard, container='plate')
        self.assertAlmostEqual(plate_meas['height_cm'][1], 3.0, delta=0.1)
        plate_vol = profile_volume('cooked_rice_region', [100, 100, 1300, 1300], top_card, plate_meas,
                                   container='plate', gemini_profile='mound')
        self.assertEqual(plate_vol['method'], 'top+profile')
        self.assertTrue(Decimal(100) <= plate_vol['volume_ml']['mid'] <= Decimal(350))

    def test_portion_rows_profile_and_3view_integration(self):
        top_card = [0, 0, 856, 539.8]
        item = {'detection_id': 'G1', 'class_name': 'braised_pork_over_rice', 'display_name': '牛肉燴飯',
                'container': 'bowl', 'bowl_structure': 'layered',
                'components': [('cooked_rice', 55), ('gravy_sauce', 20), ('beef', 15), ('egg', 10)],
                'cooking_method': 'thickened_gravy',
                'bounding_box': {'x_min': 100, 'y_min': 100, 'x_max': 1800, 'y_max': 1800}}
        vcard = vertical_card_scale([20, 200, 20 + 428, 200 + 269.9])
        profile = {'geometry': vcard,
                   'boxes': {'G1': {'food': None, 'container': [500, 150, 1350, 500], 'base': [650, 480, 1200, 500]}}}
        rows_2v, total_2v, _ = portion_rows([item], top_card, {}, {}, side=None, profile=profile)
        self.assertEqual(rows_2v[0]['volume_method'], 'profile')
        self.assertIsNotNone(total_2v)
        html_2v = theme.side_table(rows_2v, methods=('profile', '3view'), col_key='table.with_profile',
                                   empty_key='profile.none_measurable', note_key='profile.table_note')
        self.assertIn('多視角整合', html_2v)
        self.assertIn('碗深', html_2v)

        side = {'geometry': {'elevation_deg': 30.0},
                'boxes': {'G1': {'container': [200, 100, 1050, 500], 'food': [240, 150, 1010, 320],
                                 'rim': [200, 100, 1050, 320]}}}
        rows_3v, total_3v, _ = portion_rows([item], top_card, {}, {}, side=side, profile=profile)
        self.assertEqual(rows_3v[0]['volume_method'], '3view')
        self.assertIsNotNone(total_3v)


if __name__ == '__main__':
    unittest.main()
