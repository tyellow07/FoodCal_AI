"""The rim of a plate traced in a photo (src/portion/plate_rim.py), on drawn plates; no network and no real photo."""
import math
import unittest

import cv2
import numpy as np

from src.portion.plate_rim import trace_rim
from src.ui.portions import with_rim


def drawn(middle, axes, tilt=0, size=(2048, 1152), plate=(236, 238, 240), table=(168, 192, 214), hand=None, seed=1):
    """JPEG bytes of a plate on a wooden table with food on it, and something held over a part of its rim."""
    rng = np.random.default_rng(seed)
    image = np.full((size[1], size[0], 3), table, np.float32)
    image += (6 * np.sin(np.arange(size[1]) / 9 + 2 * np.sin(np.arange(size[1]) / 70)))[:, None, None]
    image = image.clip(0, 255).astype(np.uint8).copy()
    cv2.ellipse(image, (middle, axes, tilt), plate, -1, cv2.LINE_AA)
    for colour in ((90, 190, 220), (110, 140, 175), (60, 120, 90), (225, 232, 235), (40, 90, 160)):
        angle, out = rng.uniform(0, 2 * math.pi), rng.uniform(0.1, 0.55)
        spot = (middle[0] + out * axes[0] / 2 * math.cos(angle), middle[1] + out * axes[1] / 2 * math.sin(angle))
        cv2.ellipse(image, (spot, (0.4 * axes[0], 0.36 * axes[1]), rng.uniform(0, 180)), colour, -1, cv2.LINE_AA)
    if hand:
        cv2.rectangle(image, hand[:2], hand[2:], (150, 170, 215), -1)
    image = (image + rng.normal(0, 4, image.shape)).clip(0, 255).astype(np.uint8)
    return cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()


def around(middle, axes, tilt=0):
    """The box around such an ellipse."""
    cos, sin = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    half = math.hypot(axes[0] * cos, axes[1] * sin) / 2, math.hypot(axes[0] * sin, axes[1] * cos) / 2
    return np.array([middle[0] - half[0], middle[1] - half[1], middle[0] + half[0], middle[1] + half[1]])


class RimTests(unittest.TestCase):
    def check(self, jpeg, true, start, from_above=False):
        found = trace_rim(jpeg, start, from_above)
        self.assertIsNotNone(found)
        self.assertLess(np.abs(np.array(found) - true).max(), 0.012 * (true[2] - true[0]))

    def test_found_from_a_rough_box(self):
        """Also with a hand over a part of it, dark on a light table, and aslant as a phone not held level sees it."""
        for name, axes, tilt, extra in (('from above', (980, 940), 20, {}), ('from the side', (1420, 560), 7, {}),
                                        ('hand', (1420, 560), 3, {'hand': (180, 300, 420, 800)}),
                                        ('dark plate', (1000, 960), 0,
                                         {'plate': (120, 80, 40), 'table': (205, 214, 220)})):
            middle, true = (1010, 580), around((1010, 580), axes, tilt)
            size = np.tile(true[2:] - true[:2], 2)
            for off in ((0.05, -0.04, -0.05, 0.03), (-0.04, 0.05, 0.04, -0.05)):  # of Gemini's boxes, the worst
                with self.subTest(name=name, off=off):
                    self.check(drawn(middle, axes, tilt, **extra), true, true + np.array(off) * size)

    def test_goes_on_where_the_photo_cuts_the_plate_off(self):
        middle, axes = (1200, 640), (1240, 1200)
        self.check(drawn(middle, axes), around(middle, axes), [600, 40, 1720, 1120], from_above=True)

    def test_none_where_no_rim_can_be_made_out(self):
        table = drawn((1010, 580), (980, 940), plate=(168, 192, 214))  # the plate has the colour of the table
        self.assertIsNone(trace_rim(table, [520, 110, 1500, 1050]))
        self.assertIsNone(trace_rim(b'no photo', [0, 0, 100, 100]))

    def test_the_page_falls_back_on_geminis_box(self):
        middle, axes, rough = (1010, 580), (980, 940), [560, 130, 1450, 1060]
        found = with_rim({'plate': rough, 'notes': 'x'}, {'image': drawn(middle, axes)}, True)
        self.assertTrue(found['traced'] and found['notes'] == 'x')
        self.assertLess(np.abs(np.array(found['plate']) - around(middle, axes)).max(), 12)
        plain = {'image': drawn(middle, axes, plate=(168, 192, 214))}
        self.assertEqual(with_rim({'plate': rough}, plain), {'plate': rough, 'traced': False})
        self.assertEqual(with_rim({'plate': None}, plain), {'plate': None, 'traced': False})


if __name__ == '__main__':
    unittest.main()
