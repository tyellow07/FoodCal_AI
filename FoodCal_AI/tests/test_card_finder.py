"""The chain of ways to find the student card (card_locator.find_card): synthetic card backs and photos only."""
import json
import math
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from src.portion.card_locator import (BAND_OVERLAP, BAND_PIXELS, CARD_H_CM, CARD_W_CM, DESCRIPTOR_STEP, DESIGN_WIDTH_PX,
                                      FEATURE_REGIONS, NUMBER_STRIP_TOP, card_features_text, find_card, find_card_shape, load_card_designs,
                                      load_card_features, order_card_corners)
from src.portion.multi_view import side_view_geometry
from src.portion.rough_volume import cm_per_px
from src.ui.corner_picker import corners_in_card_order
from tests.test_card_locator import card_image, synthetic_logo
from tools.setup_card_reference import measure_reference, write_design, write_features, write_reference
from src.portion.card_locator import load_card_reference

DESIGN_H = round(DESIGN_WIDTH_PX * CARD_H_CM / CARD_W_CM)
CHARS = 'ABCDEFGHJKLMNPQRSTUVWXYZ0123456789#%&@'


def scribble(card, rng, box):
    """Random print (letters, digits, small shapes) inside box = (x0, y0, x1, y1) in pixels of a grey card."""
    x0, y0, x1, y1 = box
    y = y0 + 22
    while y < y1 - 4:
        x = x0 + rng.randint(4, 20)
        while x < x1 - 40:
            text = ''.join(rng.choice(CHARS) for _ in range(rng.randint(2, 6)))
            scale = rng.uniform(0.45, 0.8)
            cv2.putText(card, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, rng.randint(20, 90), rng.choice((1, 2)),
                        cv2.LINE_AA)
            x += int(cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)[0][0]) + rng.randint(10, 30)
            if rng.random() < 0.15:
                cv2.circle(card, (min(x, x1 - 10), y - 8), rng.randint(3, 8), rng.randint(20, 90), -1)
        y += rng.randint(26, 40)


def design(seed, keep=None, keep_box=None):
    """A grey card back DESIGN_WIDTH_PX wide full of unique print; keep_box from keep stays as it is (same print)."""
    rng = random.Random(seed)
    card = np.full((DESIGN_H, DESIGN_WIDTH_PX), 226, np.uint8)
    scribble(card, rng, (10, 0, DESIGN_WIDTH_PX - 10, int(NUMBER_STRIP_TOP * DESIGN_H)))
    if keep is not None:
        x0, y0, x1, y1 = (int(v * s) for v, s in zip(keep_box, (DESIGN_WIDTH_PX, DESIGN_H) * 2))
        card[y0:y1, x0:x1] = keep[y0:y1, x0:x1]
    return card


def food_background(size=(2000, 1500), seed=7):
    """A 'table with food' photo: blobs of colour and some texture, nothing light and card-shaped."""
    rng = np.random.default_rng(seed)
    photo = np.full((size[1], size[0], 3), (95, 80, 70), np.uint8)
    for _ in range(140):
        centre = (int(rng.integers(0, size[0])), int(rng.integers(0, size[1])))
        axes = (int(rng.integers(10, 90)), int(rng.integers(10, 90)))
        colour = tuple(int(v) for v in rng.integers((60, 40, 0), (200, 170, 90)))
        cv2.ellipse(photo, centre, axes, float(rng.integers(0, 180)), 0, 360, colour, -1)
    noise = rng.integers(-18, 18, photo.shape)
    return np.clip(photo.astype(int) + noise, 0, 255).astype(np.uint8)


def place(card_gray, photo_rgb, corners):
    """Warp a card (grey or BGR) onto the photo so its corners (TL, TR, BR, BL) land on corners; returns the photo."""
    card = cv2.cvtColor(card_gray, cv2.COLOR_GRAY2RGB) if card_gray.ndim == 2 else cv2.cvtColor(card_gray, cv2.COLOR_BGR2RGB)
    h, w = card.shape[:2]
    matrix = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), np.float32(corners))
    size = photo_rgb.shape[1::-1]
    warped = cv2.warpPerspective(card, matrix, size, flags=cv2.INTER_AREA)
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), matrix, size)
    out = photo_rgb.copy()
    out[mask > 0] = warped[mask > 0]
    return out


def rotated_corners(centre, width_px, angle_deg, squash=1.0):
    """Card corners TL, TR, BR, BL for a card width_px wide, turned clockwise on screen, squashed vertically."""
    theta = math.radians(angle_deg)
    rot = np.array([[math.cos(theta), -math.sin(theta)], [math.sin(theta), math.cos(theta)]])
    half = np.array([width_px, width_px * CARD_H_CM / CARD_W_CM]) / 2
    local = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * half
    return [list(np.array(centre) + (rot @ p) * (1, squash)) for p in local]


class CardFinderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.data = Path(cls.folder.name) / 'data'
        cls.card = design(1)
        bgr = cv2.cvtColor(cls.card, cv2.COLOR_GRAY2BGR)
        bgr[int(NUMBER_STRIP_TOP * DESIGN_H) + 8:, 120:600] = 30  # a 'card number', to be blanked by the setup
        cls.design_path = write_design(cls.data / 'card_reference', bgr, root=cls.data)
        cls.designs = load_card_designs(cls.data / 'card_reference')
        cls.background = food_background()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def assert_quad(self, found, corners, method, tolerance=0.02):
        self.assertIsNotNone(found)
        self.assertEqual(found['method'], method)
        width = np.linalg.norm(np.subtract(corners[1], corners[0]))
        for got, expected in zip(found['quad'], corners):
            self.assertLess(np.linalg.norm(np.subtract(got, expected)), tolerance * width, (found['quad'], corners))

    def test_setup_blanks_the_card_number(self):
        stored = cv2.imread(str(self.design_path), cv2.IMREAD_GRAYSCALE)
        self.assertEqual(stored.shape, (DESIGN_H, DESIGN_WIDTH_PX))
        strip = stored[int(NUMBER_STRIP_TOP * DESIGN_H):]
        self.assertEqual(int(strip.max()), int(strip.min()))
        with self.assertRaises(ValueError):
            write_design(Path(self.folder.name) / 'elsewhere', cv2.cvtColor(self.card, cv2.COLOR_GRAY2BGR),
                         root=self.data)
        with self.assertRaises(ValueError):
            write_design(self.data / 'x', np.full((500, 500, 3), 200, np.uint8), root=self.data)  # not a card crop
        self.assertEqual(load_card_designs(Path(self.folder.name) / 'nothing'), [])

    def test_features_file_finds_the_card_without_its_pictures(self):
        """The public site has no photo of the card, only this text file (a secret file or one kept with the code)."""
        path = write_features(self.data / 'card_reference')
        designs = load_card_features(path)
        self.assertEqual([(d['name'], d['size']) for d in designs], [('card_back', (DESIGN_WIDTH_PX, DESIGN_H))])
        np.testing.assert_array_equal(designs[0]['points'], self.designs[0]['points'])
        np.testing.assert_allclose(designs[0]['descriptors'], self.designs[0]['descriptors'], atol=DESCRIPTOR_STEP / 2)
        self.assertLess(max(len(line) for line in path.read_text(encoding='utf-8').splitlines()), 200)  # to paste it
        corners = rotated_corners((1000, 760), 620, 37)
        photo = place(self.card, self.background, corners)
        self.assert_quad(find_card(photo, designs=designs), corners, 'card_back')
        self.assertIs(load_card_features(path)[0], designs[0])  # one copy for all visitors
        path.write_text(card_features_text([{**designs[0], 'name': 'new'}]), encoding='utf-8')
        self.assertEqual(load_card_features(path)[0]['name'], 'new')  # until the file changes

    def test_two_card_backs_with_the_same_text_in_different_places(self):
        """The green campus card has the rules and the table of the grey one, printed lower. With only the grey one set up,
        the outline of a green card was a fifth of its height too low, so its top edge stayed uncovered."""
        other, half, lower = design(5), DESIGN_H // 2, DESIGN_H // 5
        other[lower:lower + half] = self.card[:half]
        folder = self.data / 'two_backs'
        write_design(folder, cv2.cvtColor(self.card, cv2.COLOR_GRAY2BGR), root=self.data)
        write_design(folder, cv2.cvtColor(other, cv2.COLOR_GRAY2BGR), 'green', root=self.data)
        path = write_features(folder)
        self.assertLess(path.stat().st_size, 1_000_000)  # what a Render secret file holds
        corners = rotated_corners((1000, 760), 620, 12)
        for card, name in ((self.card, 'card_back'), (other, 'card_back_green')):
            found = find_card(place(card, self.background, corners), designs=load_card_features(path))
            self.assertEqual(found['design'], name)
            self.assert_quad(found, corners, 'card_back')

    def test_the_features_file_in_the_public_repo(self):
        """Both campus card backs, as numbers only, and not one point from the strip with the card number."""
        path = Path(__file__).parents[1] / 'src/portion/card_features.txt'
        for found in json.loads(path.read_text(encoding='utf-8'))['designs']:
            self.assertEqual(set(found), {'name', 'size', 'points', 'step', 'descriptors'})
        designs = load_card_features(path)
        self.assertEqual([d['name'] for d in designs], ['card_back', 'card_back_green'])
        for d in designs:
            self.assertEqual((d['size'], d['descriptors'].shape), ((DESIGN_WIDTH_PX, DESIGN_H), (len(d['points']), 128)))
            self.assertLess(d['points'][:, 1].max(), NUMBER_STRIP_TOP * DESIGN_H)

    def test_a_features_file_written_before_the_steps_still_works(self):
        text = json.loads(card_features_text(self.designs))
        for d in text['designs']:
            d.pop('step')
        path = self.data / 'old_features.txt'
        path.write_text(json.dumps(text), encoding='utf-8')
        self.assertLessEqual(load_card_features(path)[0]['descriptors'].max(), 255 // DESCRIPTOR_STEP + 1)  # taken as they are

    def test_side_photos_are_searched_in_bands_that_fit_a_small_server(self):
        """Stretched 3.2 times, a whole side photo needed over 512 MB at once and stopped the public site."""
        sizes, make = [], cv2.SIFT_create

        class Counting:
            def __init__(self):
                self.sift = make()

            def detectAndCompute(self, image, mask):
                sizes.append(image.shape)
                return self.sift.detectAndCompute(image, mask)

        with patch('src.portion.card_locator.cv2.SIFT_create', Counting):
            for middle in (500, 760, 1010):  # wherever the borders between bands fall on the card
                corners = rotated_corners((1000, middle), 620, 10, squash=0.45)
                photo = place(self.card, self.background, corners)
                self.assert_quad(find_card(photo, designs=self.designs, side=True), corners, 'card_back')
            self.assertIsNone(find_card(self.background, designs=self.designs, side=True))
        self.assertGreater(len(sizes), 9)
        self.assertLessEqual(max(h * w - 2 * BAND_OVERLAP * w for h, w in sizes), BAND_PIXELS + 1000)  # a row at most

    def test_unusable_features_file_is_refused(self):
        self.assertEqual(load_card_features(self.data / 'nothing.txt'), [])
        text = card_features_text(self.designs)
        for broken in ('', 'hello', '{}', '{"designs": [{}]}', text[:len(text) // 2], text.replace('"points"', '"p"')):
            path = Path(self.folder.name) / 'broken.txt'
            path.write_text(broken, encoding='utf-8')
            with self.assertRaisesRegex(ValueError, rf'broken\.txt, {len(broken)} bytes, \w', msg=broken[:40]) as caught:
                load_card_features(path)
            self.assertLess(len(str(caught.exception)), len(str(path)) + 200)  # the reason, not the content
        damaged = text.replace(text[len(text) // 2:len(text) // 2 + 8], 'AAAAAAAA')
        path.write_text(damaged, encoding='utf-8')
        with self.assertRaises(ValueError):  # zlib's checksum
            load_card_features(path)
        with self.assertRaises(ValueError):
            write_features(Path(self.folder.name))  # no card back there yet

    def test_what_a_paste_adds_to_the_features_file_is_ignored(self):
        text = card_features_text(self.designs)
        path = Path(self.folder.name) / 'pasted.txt'
        for pasted in ('\ufeff' + text, '\n ' + text + ' \n\n', text.replace('\n', '\r\n'), text + text,
                       text[:900] + '\n' + text[900:]):
            path.write_bytes(pasted.encode('utf-8'))
            np.testing.assert_allclose(load_card_features(path)[0]['descriptors'], self.designs[0]['descriptors'],
                                       atol=DESCRIPTOR_STEP / 2)

    def test_whole_back_at_any_turn_and_tilt(self):
        for angle in (0, 37, 90, 180, -120):
            corners = rotated_corners((1000, 760), 620, angle)
            photo = place(self.card, self.background, corners)
            self.assert_quad(find_card(photo, designs=self.designs), corners, 'card_back')
        tilted = [[640, 520], [1330, 560], [1390, 1010], [590, 980]]  # held at an angle: a trapezoid
        found = find_card(place(self.card, self.background, tilted), designs=self.designs)
        self.assert_quad(found, tilted, 'card_back')
        self.assertAlmostEqual(float(cm_per_px(found['quad'])), float(cm_per_px(tilted)), delta=0.02 * float(cm_per_px(tilted)))

    def test_another_year_matched_by_a_part_that_stayed(self):
        """Only the top rules stay: the top text finds it; only the EasyCard block stays: that block finds it."""
        for keep_box, method in (((0.0, 0.0, 1.0, 0.25), 'top_text'), ((0.0, 0.66, 0.24, NUMBER_STRIP_TOP), 'easycard')):
            other = design(2, keep=self.card, keep_box=keep_box)
            corners = rotated_corners((1000, 760), 700, 12)
            found = find_card(place(other, self.background, corners), designs=self.designs)
            self.assertIn(found and found['method'], ('card_back', method))  # the whole back may do with that part alone
            self.assert_quad(found, corners, found['method'], tolerance=0.05)
            only_part = find_card(place(other, self.background, corners), designs=[
                {**self.designs[0], 'name': 'part'}], regions=[r for r in FEATURE_REGIONS if r[0] == method])
            self.assert_quad(only_part, corners, method, tolerance=0.05)

    def test_no_card_is_none(self):
        self.assertIsNone(find_card(self.background, designs=self.designs))
        unrelated = design(3)
        photo = place(unrelated, self.background, rotated_corners((1000, 760), 650, 5))
        found = find_card(photo, designs=self.designs)
        self.assertTrue(found is None or found['method'] == 'shape', found)  # another card's print is not ours

    def test_logo_found_on_its_side_and_upside_down(self):
        logo = synthetic_logo()
        reference_card = card_image(logo, 405)
        logo_w = round(0.72 * 405)
        crop = cv2.resize(logo, (logo_w, round(logo_w * logo.shape[0] / logo.shape[1])), interpolation=cv2.INTER_AREA)
        write_reference(self.data / 'logo_ref', crop, measure_reference(reference_card, crop), root=self.data)
        reference = load_card_reference(self.data / 'logo_ref')
        card = card_image(logo, 130)
        table = np.full((1500, 2000, 3), 85, np.uint8)
        for angle in (90, 180, -84):
            corners = rotated_corners((1000, 750), card.shape[1], angle)
            found = find_card(place(card, table, corners), reference=reference)
            self.assert_quad(found, corners, 'logo', tolerance=0.03)

    def test_plain_card_shape_is_the_last_resort(self):
        blank = np.full((DESIGN_H, DESIGN_WIDTH_PX), 232, np.uint8)
        corners = rotated_corners((1000, 760), 600, 20)
        table = np.full((1500, 2000, 3), (90, 70, 55), np.uint8)
        found = find_card(place(blank, table, corners), designs=self.designs)
        self.assertEqual(found['method'], 'shape')
        self.assertAlmostEqual(float(cm_per_px(found['quad'])), CARD_W_CM / 600, delta=0.03 * CARD_W_CM / 600)
        self.assertIsNone(find_card_shape(self.background))
        square = place(np.full((400, 400), 232, np.uint8), table, rotated_corners((1000, 760), 400, 0, 1.586))
        self.assertIsNone(find_card_shape(square))  # light, but not card-shaped
        self.assertIsNone(find_card(place(blank, table, corners), designs=self.designs, side=True))  # no shape in side photos

    def test_side_photo_outline_gives_the_camera_angle(self):
        """Seen from 30 degrees above the table the card is squashed by sin(30) = 0.5; the map keeps that."""
        corners = rotated_corners((1000, 900), 760, 0, squash=0.5)
        found = find_card(place(self.card, self.background, corners), designs=self.designs, side=True)
        self.assert_quad(found, corners, 'card_back')
        geometry = side_view_geometry(found['quad'])
        self.assertAlmostEqual(geometry['elevation_deg'], 30, delta=2)
        self.assertAlmostEqual(geometry['cm_per_px'], CARD_W_CM / 760, delta=0.02 * CARD_W_CM / 760)

    def test_side_photo_angle_whichever_way_the_card_lies(self):
        for turn in (90, 180, -45):  # a short side, the top edge or a corner towards the camera
            corners = rotated_corners((1000, 900), 760, turn, squash=0.5)
            found = find_card(place(self.card, self.background, corners), designs=self.designs, side=True)
            self.assert_quad(found, corners, 'card_back')
            geometry = side_view_geometry(found['quad'])
            self.assertAlmostEqual(geometry['elevation_deg'], 30, delta=2, msg=turn)
            self.assertAlmostEqual(geometry['cm_per_px'], CARD_W_CM / 760, delta=0.03 * CARD_W_CM / 760, msg=turn)

    def test_corners_in_card_order_from_any_click_order(self):
        for angle in (0, 25, 90, -60, 160):
            corners = rotated_corners((500, 400), 300, angle)
            shuffled = [corners[i] for i in (2, 0, 3, 1)]
            ordered = np.array(order_card_corners(shuffled))
            edges = [np.linalg.norm(ordered[(i + 1) % 4] - ordered[i]) for i in range(4)]
            self.assertGreater(edges[0], edges[1] * 1.4, (angle, ordered))  # TL -> TR is a long edge
            area = 0.5 * sum(ordered[i][0] * ordered[(i + 1) % 4][1] - ordered[(i + 1) % 4][0] * ordered[i][1]
                             for i in range(4))
            self.assertGreater(area, 0)  # clockwise on screen, as the card finder returns it
            self.assertAlmostEqual(float(cm_per_px(ordered.tolist())), CARD_W_CM / 300, delta=0.001)


    def test_side_photo_corners_put_the_level_edge_first(self):
        """Seen from the side a card turned 90 degrees can look taller than wide; the level top edge still comes first."""
        clicked = [[540, 700], [100, 100], [640, 100], [0, 700]]  # top edge 540 px, slanted sides about 600 px
        level = corners_in_card_order(clicked, side=True)
        self.assertEqual(level[:2], [[100.0, 100.0], [640.0, 100.0]])
        self.assertNotEqual(corners_in_card_order(clicked)[:2], level[:2])  # top photos: the long edge first
        self.assertIsNone(corners_in_card_order([[0, 0], [10, 0], [10, 10]]))
        self.assertIsNone(corners_in_card_order(None))

if __name__ == '__main__':
    unittest.main()
