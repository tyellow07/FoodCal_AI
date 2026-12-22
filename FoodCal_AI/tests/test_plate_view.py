"""The side photo's camera read off the plate, on simulated plates whose dishes hide each other (no real photo)."""
from io import BytesIO
import math
import random
import unittest

from PIL import Image

from src.evaluation import plate_sim
from src.portion.multi_view import (front_hidden, multi_view_volume, plate_extent, view_estimate, view_whole_heights)
from src.portion.plate_view import plate_views
from src.ui.adapter import FILM_LONG_MM, lens_of
from src.ui.portions import portion_rows, side_from_plate

EXACT = {'box_error': 0.0, 'card_error': (0.0, 0.0)}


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
    boxes = {f'G{key}': {'food': box, 'container': None, 'on_food': False} for key, box in scene['side']['dishes'].items()}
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

    def test_bowl_beside_the_plate_is_placed_but_does_not_move_the_camera(self):
        scene = self.scenes[1]
        alone = view_of(scene)
        left, top, right, bottom = scene['top']['plate']
        bowl = {'top': [right + 10, top, right + 400, top + 390], 'side': [5, 5, 300, 200]}  # nowhere near each other
        both = {**scene, **{name: {**scene[name], 'dishes': {**scene[name]['dishes'], 'soup': box}}
                            for name, box in bowl.items()}}
        found = view_of(both, apart=['soup'])
        self.assertAlmostEqual(found['elevation_deg'], alone['elevation_deg'], places=3)
        self.assertGreater(found['dishes']['soup']['cm_per_px'], min(v['cm_per_px'] for v in alone['dishes'].values()))

    def test_volumes_on_plates_whose_dishes_hide_each_other(self):
        """Middle values clearly closer than from the top photo alone; the stated range holds the true volume."""
        report = plate_sim.benchmark(scenes=14, seed=3)['mound']
        self.assertGreater(report['dishes'], 30)
        self.assertLess(report['plate']['median'], 0.2)
        self.assertLess(report['plate']['mean'], 0.75 * report['top']['mean'])
        self.assertGreater(report['plate']['coverage'], 0.85)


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
            (low, found, high), (_, volume, _) = view_estimate(seen, self.view(elevation, depth), 'mound', 60.0)
            self.assertAlmostEqual(found, height, places=2)
            self.assertTrue(low < height < high)
            self.assertAlmostEqual(volume, height / 2 * 60.0 * 0.725, delta=0.5)  # a paraboloid over 0.725 of its box

    def test_whole_item_whose_front_edge_is_hidden(self):
        for height, depth, elevation in ((7.6, 7.6, 20), (4.0, 6.0, 30)):
            t = math.radians(elevation)
            up, back = height / 2 * math.cos(t), depth / 2 * math.sin(t)  # an ellipsoid's outline from the side
            extent = up + back + math.hypot(up, back)
            low, found, high = view_whole_heights([300, 700 - extent / 0.02, 600, 690], self.view(elevation, depth))
            self.assertAlmostEqual(found, height, places=2)
            self.assertTrue(low < height < high)

    def test_nothing_above_the_plate_cannot_be_measured(self):
        for measure in (lambda box, view: view_estimate(box, view, 'mound', 60.0), view_whole_heights):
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

    def rows(self, **dishes):
        scene, items = self.scene, page_items(self.scene)
        side = page_side(scene, **dishes)
        plate = side_from_plate(items, scene['top']['card'], scene['top']['plate'], scene['top']['size'], side,
                                {'size': scene['side']['size']})
        rows, _, _ = portion_rows(items, scene['top']['card'], {}, {}, {**side, 'geometry': None, 'views': plate['dishes']})
        return {row['id']: row for row in rows}

    def test_a_dish_behind_another_is_measured_and_a_flat_one_is_not(self):
        rows = self.rows()
        for key in self.behind:
            row, true = rows[f'G{key}'], self.scene['true_ml'][key]
            self.assertEqual((row['volume_method'], row['notes']), ('side', []))
            self.assertTrue(row['volume_ml']['low'] <= true <= row['volume_ml']['high'])
        for key in self.flat:
            self.assertEqual((rows[f'G{key}']['volume_method'], rows[f'G{key}']['notes']), ('top', ['side_dish_flat']))

    def test_what_the_side_photo_cannot_measure_keeps_the_single_estimate(self):
        dish = f'G{self.behind[0]}'
        on_food = self.rows(**{dish: {'on_food': True}})[dish]
        self.assertEqual((on_food['volume_method'], on_food['notes']), ('top', ['side_on_food']))
        bowl = page_side(self.scene)['boxes'][dish]['food']  # its foot, from which its depth is read, is hidden
        hidden = self.rows(**{dish: {'container': bowl}})[dish]
        self.assertEqual((hidden['volume_method'], hidden['notes']), ('top', ['side_front_hidden']))

    def test_simulated_boxes_hide_as_the_page_sees_it(self):
        boxes = self.scene['side']['dishes']
        self.assertTrue(all(front_hidden(boxes[key], [b for k, b in boxes.items() if k != key]) for key in self.behind))

    def test_flat_food_needs_a_view_of_its_own_front_edge(self):
        view = view_of(self.scene)['dishes'][self.flat[0]]
        with self.assertRaisesRegex(ValueError, 'side_dish_flat'):
            multi_view_volume('other', self.scene['top']['dishes'][self.flat[0]], self.scene['top']['card'],
                              self.scene['side']['dishes'][self.flat[0]], view, 'plate', None, 'flat')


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
