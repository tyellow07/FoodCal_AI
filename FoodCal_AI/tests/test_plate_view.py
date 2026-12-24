"""The side photo's camera read off the plate or a bowl's rim: on simulated plates and bowls, and on Gemini's real
answers (numbers only) for one plate photographed from above and twice from the side."""
from io import BytesIO
import math
import random
import unittest
import unittest.mock

from PIL import Image

from src.evaluation import multi_view_sim, plate_sim
from src.portion.multi_view import (front_hidden, multi_view_volume, plate_extent, view_estimate,
                                    view_whole_heights)
from src.portion.plate_view import bowl_view, plate_views
from src.portion.rough_volume import cm_per_px
from src.ui.adapter import FILM_LONG_MM, lens_of
from src.ui.portions import portion_rows, side_views

EXACT = {'box_error': 0.0, 'card_error': (0.0, 0.0)}

# Gemini's boxes on 2026-12-23, the rims as plate_rim.py traces them: {food: (from above, from 37, from 20 degrees)}.
REAL_SIZE, REAL_CARD = (2048, 1152), [[180, 510], [650, 517], [648, 791], [146, 794]]
REAL_RIMS = {'top': [629, 34, 1858, 1217], 37: [539, 252, 1961, 1162], 20: [468, 254, 1935, 801]}
REAL_BOXES = {
    'cabbage': ('mound', [704, 15, 1288, 457], [653, 211, 1245, 509], [608, 168, 1090, 396]),
    'tofu': ('mound', [1204, 40, 1638, 538], [1161, 243, 1610, 566], [1137, 200, 1536, 386]),
    'egg': ('flat', [723, 410, 1114, 847], [649, 411, 1083, 793], [565, 284, 1014, 596]),
    'rice': ('mound', [1002, 371, 1733, 965], [905, 376, 1753, 986], [825, 257, 1376, 715]),
    'chicken': ('mound', [1180, 600, 1686, 1112], [1159, 545, 1812, 1040], [1139, 355, 1792, 738])}
CHICKEN_AND_TOFU = [1132, 202, 1792, 738]  # one box for both, as an older model gave it from 20 degrees


def view_of(scene, **side):
    seen = {**scene['side'], 'hidden': plate_sim.hidden(scene['side']['dishes']), **side}
    return plate_views(scene['top'], seen)


def quarter_turn(photo):
    """What the photo shows after the phone saved it a quarter turn (clockwise) off."""
    width, height = photo['size']

    def box(b):
        return [height - b[3], b[0], height - b[1], b[2]]

    return {'plate': box(photo['plate']), 'size': (height, width), 'card': [[height - y, x] for x, y in photo['card']],
            'dishes': {key: box(b) for key, b in photo['dishes'].items()}}


def page_items(scene):
    """The scene's dishes as the page keeps recognised foods."""
    return [{'detection_id': f'G{key}', 'class_name': 'cooked_rice_region', 'display_name': '白飯', 'container': 'plate',
             'components': [('cooked_rice', 100)], 'cooking_method': 'none', 'shape': scene['looks'][key],
             'bounding_box': dict(zip(('x_min', 'y_min', 'x_max', 'y_max'), box))}
            for key, box in scene['top']['dishes'].items()]


def page_side(scene, **dishes):
    """Gemini's answer on the side photo; dishes: changes to single ones by id."""
    boxes = {f'G{key}': {'food': box, 'container': None, 'rim': None, 'on_food': False}
             for key, box in scene['side']['dishes'].items()}
    return {'boxes': {key: {**box, **dishes.get(key, {})} for key, box in boxes.items()}, 'plate': scene['side']['plate']}


class PlateViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = random.Random(2)
        cls.scenes = [plate_sim.scene(rng, elevation=angle, **EXACT) for angle in (20, 28, 36)]

    def test_camera_is_found_from_the_plate(self):
        for scene in self.scenes:
            found = view_of(scene, lens=None)
            self.assertAlmostEqual(found['elevation_deg'], scene['elevation_deg'], delta=4)
            self.assertAlmostEqual(found['plate_cm'], scene['plate_cm'], delta=0.08 * scene['plate_cm'])
            self.assertEqual(set(found['dishes']), set(scene['top']['dishes']) & set(scene['side']['dishes']))

    def test_top_photo_saved_a_quarter_turn_off(self):
        for scene in self.scenes:
            found, turned = view_of(scene), view_of({**scene, 'top': quarter_turn(scene['top'])})
            self.assertAlmostEqual(turned['elevation_deg'], found['elevation_deg'], delta=2)
            self.assertAlmostEqual(abs(turned['turn_deg'] - found['turn_deg']), 90, delta=8)

    def test_plate_cut_off_by_the_lower_edge(self):
        """Fine as long as front edges of dishes show, which then tell the angle; refused when they are cut off too."""
        sure = unsure = 0
        for scene in self.scenes:
            left, top, right, bottom = scene['side']['plate']
            edge = bottom - 0.12 * (bottom - top)
            dishes = {key: [*box[:3], min(box[3], edge)] for key, box in scene['side']['dishes'].items()}
            try:
                found = view_of(scene, plate=[left, top, right, edge], size=(scene['side']['size'][0], edge), dishes=dishes)
            except ValueError as error:
                self.assertEqual(str(error), 'side_plate_cut')
                unsure += 1
            else:
                self.assertAlmostEqual(found['elevation_deg'], scene['elevation_deg'], delta=5)
                sure += 1
        self.assertTrue(sure and unsure)

    def test_photos_without_a_usable_plate_are_refused(self):
        scene = self.scenes[1]
        left, top, right, bottom = scene['side']['plate']
        below = [left, top, right, top + 0.97 * (right - left)]  # as round as from above
        for side, code in (({'plate': None}, 'side_plate_missing'), ({'dishes': {}}, 'side_plate_missing'),
                           ({'plate': [0, top, right, bottom]}, 'side_plate_cut'),
                           ({'plate': below, 'dishes': {}, 'size': (2048, 4096)}, 'side_plate_missing'),
                           ({'plate': below, 'size': (2048, 4096)}, 'side_photo_angle_out_of_range')):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, code):
                view_of(scene, **side)
        with self.assertRaisesRegex(ValueError, 'side_plate_missing'):
            plate_views({**scene['top'], 'plate': None}, scene['side'])

    def test_dishes_that_lie_elsewhere_are_not_the_same_plate(self):
        scene = max(self.scenes, key=lambda s: len(s['side']['dishes']))
        left, top, right, bottom = scene['side']['plate']
        middle = (left + right) / 2
        heap = [[middle + 0.3 * (right - left) * sign, top, middle + 0.4 * (right - left) * sign, bottom]
                for sign in (1, 1, 1, 1, 1)]
        with self.assertRaisesRegex(ValueError, 'side_photos_differ'):
            view_of(scene, dishes=dict(zip(scene['side']['dishes'], heap)))

    def test_volumes_on_plates_whose_dishes_hide_each_other(self):
        """Heaps come out clearly closer than from the top photo alone, thin foods somewhat; the ranges hold the truth."""
        report = plate_sim.benchmark(scenes=14, seed=3)
        for look, dishes, share in (('mound', 30, 0.75), ('flat', 15, 1.0)):
            with self.subTest(look=look):
                found = report[look]
                self.assertGreater(found['dishes'], dishes)
                self.assertLess(found['plate']['mean'], share * found['top']['mean'])
                self.assertGreater(found['plate']['coverage'], 0.85)
        self.assertLess(report['mound']['plate']['median'], 0.2)


class BowlViewTests(unittest.TestCase):
    """The camera read off a bowl's own rim, so that no card has to lie flat beside it."""

    @classmethod
    def setUpClass(cls):
        rng = random.Random(6)
        cls.bowls = [multi_view_sim.scene('bowl', rng, own_rim=True, box_noise=0, card_scale_noise=0,
                                          card_angle_noise_deg=0) for _ in range(6)]

    @staticmethod
    def view(scene, size=multi_view_sim.IMAGE, **changes):
        boxes = {'rim': scene['side_rim_box'], 'bowl': scene['side_container_box'], **changes}
        x0, y0, x1, y1 = scene['top_box']
        rim_cm = (x1 - x0 + y1 - y0) / 2 * float(cm_per_px(scene['top_card']))
        return bowl_view(rim_cm, boxes['rim'], boxes['bowl'], size)

    def test_camera_is_found_from_the_rim(self):
        for scene in self.bowls:
            self.assertAlmostEqual(self.view(scene)['elevation_deg'], scene['elevation_deg'], delta=1.5)

    def test_volumes_are_clearly_better_than_from_the_top_photo_alone(self):
        report = multi_view_sim.benchmark('bowl', n=20, seed=3, own_rim=True)
        self.assertEqual(report['two_photo_failed'], 0)
        self.assertLess(report['multi']['mape'], 0.6 * report['single']['mape'])
        self.assertGreater(report['multi']['coverage'], 0.9)

    def test_a_bowl_that_is_not_wholly_seen_or_seen_from_above_is_refused(self):
        scene = self.bowls[0]
        left, top, right, bottom = scene['side_container_box']
        half_a_rim = [left, top, right, (scene['side_rim_box'][1] + scene['side_rim_box'][3]) / 2]
        for changes, code in (({'size': (multi_view_sim.IMAGE[0], bottom)}, 'side_container_box_missing'),
                              ({'rim': [left, top, right, top + 0.9 * (right - left)]}, 'side_bowl_not_measurable'),
                              ({'bowl': half_a_rim}, 'side_bowl_not_measurable')):
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, code):
                self.view(scene, **changes)

    def test_bowl_view_accepts_42_to_45_degree_rim_elevation_near_camera(self):
        """A ~43 deg rim view near the camera shifts table-level elevation slightly over 50 deg and stays usable."""
        rim = [809.0, 62.2, 1642.5, 634.8]        # asin(572.6 / 833.5) = 43.4 deg
        bowl = [809.0, 62.2, 1642.5, 669.3]
        view = bowl_view(16.8, rim, bowl, (2048, 1152), lens=0.75)
        self.assertTrue(45.0 <= view['elevation_deg'] <= 58.0, view)
        self.assertGreater(view['cm_per_px'], 0.01)


class ViewHeightTests(unittest.TestCase):
    """Heights from a dish's place on the plate, against shapes whose outline is known exactly."""

    @staticmethod
    def view(elevation, depth, distance=40.0):
        return {'cm_per_px': 0.02, 'front_px': 700.0, 'elevation_deg': elevation, 'depth_cm': (0.9 * depth, 1.1 * depth),
                'camera_cm': distance}

    def test_heap_whose_front_edge_is_hidden(self):
        for height, depth, elevation in ((2.0, 8.0, 20), (4.5, 7.0, 30), (3.0, 9.0, 40)):
            extent = plate_extent(height, depth / 2, 2.0, math.radians(elevation), 40.0)
            seen = [300, 700 - extent / 0.02, 600, 640]  # its lower part is covered
            (low, found, high), (_, volume, _) = view_estimate(seen, self.view(elevation, depth), 'mound', 60.0, None)
            self.assertAlmostEqual(found, height, places=2)
            self.assertTrue(low < height < high)
            self.assertAlmostEqual(volume, height / 2 * 60.0 * 0.725, delta=0.5)  # a paraboloid over 0.725 of its box

    def test_thin_food_is_measured_but_held_to_what_is_usual(self):
        """A cutlet of the usual 1-2 cm, one twice as thick, and an egg that leans on its neighbour and so looks thick."""
        def average(height, usual):
            extent = plate_extent(height, 4.0, 5.0, math.radians(22), 40.0)
            _, volumes = view_estimate([300, 700 - extent / 0.02, 600, 690], self.view(22, 8.0), 'slab', 60.0, usual)
            return [v / (60.0 * 0.725) for v in volumes]

        def shown(height):  # what the outline alone would give: a slab's average is 5/7 of its height
            return height * 5 / 7

        self.assertAlmostEqual(average(2.0, (1, 2))[1], 1.42, delta=0.05)
        low, found, high = average(4.0, (1, 2))
        self.assertTrue(1.42 < found < shown(4.0) <= high)  # thicker than usual, and the range allows for all of it
        low, found, high = average(3.5, (0.8, 1.5))
        self.assertTrue(1.1 < found < 0.65 * shown(3.5))

    def test_whole_item_whose_front_edge_is_hidden(self):
        for height, depth, elevation in ((7.6, 7.6, 20), (4.0, 6.0, 30)):
            t = math.radians(elevation)
            up, back = height / 2 * math.cos(t), depth / 2 * math.sin(t)  # an ellipsoid's outline from the side
            extent = up + back + math.hypot(up, back)
            low, found, high = view_whole_heights([300, 700 - extent / 0.02, 600, 690], self.view(elevation, depth))
            self.assertAlmostEqual(found, height, places=2)
            self.assertTrue(low < height < high)

    def test_a_fruit_almost_touching_the_camera_keeps_its_range_in_order(self):
        """No real photo is like this; it came up with random boxes, the least volume above the greatest."""
        view = {'cm_per_px': 0.0066, 'front_px': 4240, 'camera_cm': 17.7, 'elevation_deg': 73.4, 'depth_cm': (7.8, 9.5)}
        volume = multi_view_volume('x', [268, 487, 448, 1118], REAL_CARD, [411, 99, 1116, 283], view, 'plate', None,
                                   'whole')['volume_ml']
        self.assertTrue(volume['low'] <= volume['mid'] <= volume['high'], volume)

    def test_nothing_above_the_plate_cannot_be_measured(self):
        for measure in (lambda box, view: view_estimate(box, view, 'mound', 60.0, None), view_whole_heights):
            with self.assertRaisesRegex(ValueError, 'side_height_not_measurable'):
                measure([300, 750, 600, 760], self.view(25, 8.0))


class PlateRowsTests(unittest.TestCase):
    """portion_rows with a side photo whose card tells nothing (held in the hand): only the plate does."""

    @classmethod
    def setUpClass(cls):
        rng = random.Random(8)
        while True:  # a plate with a heap whose front edge another dish hides, and a flat food
            cls.scene = scene = plate_sim.scene(rng, **EXACT)
            both = set(scene['top']['dishes']) & set(scene['side']['dishes'])
            cls.behind = [key for key in plate_sim.hidden(scene['side']['dishes']) if scene['looks'][key] == 'mound']
            cls.flat = [key for key in both if scene['looks'][key] == 'flat']
            if cls.behind and cls.flat and len(both) == len(scene['looks']):
                break

    def rows(self, bowl=None, **dishes):
        """The page's rows; bowl: the id of a dish that both photos show in a bowl, dishes: changes to side boxes by id."""
        scene = self.scene
        items = [{**item, 'container': 'bowl'} if item['detection_id'] == bowl else item for item in page_items(scene)]
        side = page_side(scene, **dishes)
        views, plate = side_views(items, scene['top']['card'], scene['top'], side, {'size': scene['side']['size']})
        self.assertAlmostEqual(plate['elevation_deg'], scene['elevation_deg'], delta=4)
        rows, _, _ = portion_rows(items, scene['top']['card'], {}, {}, {**side, 'geometry': None, 'views': views})
        return {row['id']: row for row in rows}

    def test_dishes_behind_others_and_flat_ones_are_measured(self):
        rows = self.rows()
        for key in self.behind + self.flat:
            row, true = rows[f'G{key}'], self.scene['true_ml'][key]
            self.assertEqual((row['volume_method'], row['notes']), ('side', []))
            self.assertTrue(row['volume_ml']['low'] <= true <= row['volume_ml']['high'])

    def test_what_the_side_photo_cannot_measure_keeps_the_single_estimate(self):
        dish = f'G{self.behind[0]}'
        box = page_side(self.scene)['boxes'][dish]['food']
        rim = [box[0], box[1], box[2], box[1] + 0.3 * (box[2] - box[0])]
        seen = {'container': [*box[:3], rim[3] + 0.5 * (box[2] - box[0])], 'rim': rim}
        for note, bowl, changes in (('side_on_food', None, {'on_food': True}),
                                    ('side_front_hidden', dish, seen),  # the foot, from which its depth is read
                                    ('side_container_box_missing', dish, {})):
            with self.subTest(note=note):
                row = self.rows(bowl, **{dish: changes})[dish]
                self.assertEqual((row['volume_method'], row['notes']), ('top', [note]))

    def test_simulated_boxes_hide_as_the_page_sees_it(self):
        boxes = self.scene['side']['dishes']
        self.assertTrue(all(front_hidden(boxes[key], [b for k, b in boxes.items() if k != key]) for key in self.behind))


class RealAnswerTests(unittest.TestCase):
    """Real boxes are rougher than simulated ones: the rice is boxed as far as it shows, which differs by photo."""

    @staticmethod
    def rows(angle, **changes):
        items = [{'detection_id': food, 'class_name': 'visible_fried_egg' if food == 'egg' else food, 'shape': shape,
                  'display_name': food, 'container': 'plate', 'components': [('cooked_rice', 100)],
                  'cooking_method': 'none', 'bounding_box': dict(zip(('x_min', 'y_min', 'x_max', 'y_max'), above))}
                 for food, (shape, above, *_) in REAL_BOXES.items()]
        beside = {food: boxes[2 if angle == 37 else 3] for food, boxes in REAL_BOXES.items()} | changes
        side = {'boxes': {food: {'food': box, 'container': None, 'rim': None, 'on_food': False}
                          for food, box in beside.items() if box}, 'plate': REAL_RIMS[angle], 'traced': True}
        top = {'plate': REAL_RIMS['top'], 'traced': True, 'size': REAL_SIZE}
        views, plate = side_views(items, REAL_CARD, top, side, {'size': REAL_SIZE})
        rows, _, _ = portion_rows(items, REAL_CARD, {}, {}, {**side, 'geometry': None, 'views': views})
        return plate, {row['id']: row for row in rows}

    def test_two_photos_of_one_plate_agree(self):
        seen = {angle: self.rows(angle) for angle in (37, 20)}
        for angle, (plate, _) in seen.items():
            self.assertAlmostEqual(plate['elevation_deg'], angle, delta=2)
            self.assertAlmostEqual(plate['plate_cm'], 22.3, delta=0.2)
        for food in REAL_BOXES:
            with self.subTest(food=food):
                high, low = (seen[angle][1][food]['height_cm'] for angle in (37, 20))
                self.assertAlmostEqual(float(high['mid']), float(low['mid']), delta=0.8)
                self.assertTrue(low['low'] <= high['mid'] <= low['high'])

    def test_a_rim_the_photo_cuts_off_needs_tracing(self):
        """Gemini's own box of the plate from above was up to 10 % too narrow; the outcome then stays usable."""
        for box in ([643, 31, 1794, 1127], [651, 15, 1753, 1113], [633, 21, 1858, 1138]):
            with self.subTest(box=box), unittest.mock.patch.dict(REAL_RIMS, {'top': box}):
                self.assertAlmostEqual(self.rows(20)[0]['elevation_deg'], 20, delta=3)

    def test_two_dishes_in_one_box_are_not_measured_as_one(self):
        """The tofu behind the chicken was not found, and the box of the chicken took it in."""
        _, rows = self.rows(20, tofu=None, chicken=CHICKEN_AND_TOFU)
        self.assertEqual((rows['chicken']['volume_method'], rows['chicken']['notes']), ('top', ['side_mixed']))
        for food in ('cabbage', 'rice', 'egg'):
            self.assertEqual((rows[food]['volume_method'], rows[food]['notes']), ('side', []))
        _, rows = self.rows(20, tofu=None)  # only not found: the chicken's own box is right
        self.assertEqual(rows['chicken']['volume_method'], 'side')


class LensTests(unittest.TestCase):
    @staticmethod
    def photo(fmt, film_mm=None):
        exif, buffer = Image.Exif(), BytesIO()
        exif[0x0112] = 1
        if film_mm:
            exif.get_ifd(0x8769)[0xA405] = film_mm
        image = Image.new('RGB', (640, 480), 'white')
        if fmt == 'HEIC':
            import pillow_heif
            pillow_heif.from_pillow(image).save(buffer, exif=exif.tobytes(), quality=90)
        else:
            image.save(buffer, format=fmt, exif=exif)
        return buffer.getvalue()

    def test_lens_is_read_where_the_camera_noted_it(self):
        for fmt in ('JPEG', 'HEIC', 'PNG', 'WEBP'):
            with self.subTest(format=fmt):
                self.assertAlmostEqual(lens_of(self.photo(fmt, 52)), 52 / FILM_LONG_MM)
                self.assertIsNone(lens_of(self.photo(fmt)))
        self.assertIsNone(lens_of(self.photo('JPEG', 4000)))  # not a lens
        self.assertIsNone(lens_of(b'not a photo'))

    def test_a_zoomed_photo_needs_its_lens(self):
        scene = plate_sim.scene(random.Random(4), zoom=2.0, **EXACT)
        distance = {lens: view_of(scene, lens=lens)['dishes'] for lens in (None, 1.5)}
        known, assumed = (min(v['camera_cm'] for v in distance[lens].values()) for lens in (1.5, None))
        self.assertGreater(known, 1.2 * assumed)  # without it the camera seems nearer than it was


if __name__ == '__main__':
    unittest.main()
