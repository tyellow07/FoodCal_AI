"""Pure offline UI adapter tests; optional Streamlit AppTest in UI environment."""
import json
import os
import re
from copy import deepcopy
from decimal import Decimal
from importlib import import_module
from io import BytesIO
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from PIL import Image
from src.detection.gemini_vision import shared_gemini_clients
from src.ui.adapter import analyze_upload, decode_upload, MAX_UPLOAD_BYTES
from src.pipeline.diagnostic_demo import DEFAULT_FIXTURES, run_demo
from src.portion.nutrition_model import INGREDIENTS


def image_bytes():
    buffer = BytesIO()
    Image.new('RGB', (640, 480), 'white').save(buffer, format='PNG')
    return buffer.getvalue()


class UIAdapterTests(unittest.TestCase):

    def test_explicit_start_required_before_factory(self):
        factory = Mock()
        result, image = analyze_upload(image_bytes(), detector_factory=factory)
        self.assertEqual(result['issues'][0]['code'], 'explicit_start_required')
        factory.assert_not_called()
        self.assertIsNone(image)
        self.assertIsNone(result['photo_energy_estimate'])

    def test_upload_prediction_preserved_and_no_persistent_writes(self):
        detected = run_demo()['detection_snapshot']
        detected['model'].update(checkpoint='C:/PRIVATE/path/best.pt', sha256='a' * 64)
        original = deepcopy(detected)
        detector = Mock(classes_path=DEFAULT_FIXTURES/'classes.yaml')
        detector.detect_food.return_value = detected
        factory = Mock(return_value=detector)
        original_open = Path.open
        writes = []
        def open_path(path, mode='r', *args, **kwargs):
            if any(letter in mode for letter in 'wax+'):
                writes.append(path)
            return original_open(path, mode, *args, **kwargs)
        with patch.object(Path, 'open', open_path):
            result, image = analyze_upload(image_bytes(), enabled=True, detector_factory=factory)
        self.assertEqual(writes, [])
        self.assertEqual(result['status'], 'partial')
        detector.detect_food.assert_called_once()
        self.assertIsInstance(detector.detect_food.call_args.args[0], Image.Image)
        self.assertEqual(detected, original)
        self.assertEqual(result['detection_snapshot']['detections'], detected['detections'])
        self.assertIsNone(result['photo_portion_grams'])
        self.assertEqual(result['calorie_estimate']['status'], 'unavailable')
        self.assertFalse(result['trust']['nutrition_eligible'])
        self.assertNotIn('PRIVATE', str(result))
        self.assertEqual(result['stages']['parsing']['status'], 'blocked')
        energy = result['photo_energy_estimate']
        self.assertEqual((energy['status'], energy['energy']), ('unavailable', None))
        self.assertTrue(all(i['reason'] == 'ingredient_level_semantics_unverified'
                            for i in energy['portion_assessment']['items']))

    def test_fixture_priors_explicit_and_unparsed(self):
        detector = Mock(classes_path=DEFAULT_FIXTURES/'classes.yaml')
        detector.detect_food.return_value = run_demo()['detection_snapshot']
        result, _ = analyze_upload(image_bytes(), enabled=True, fixture_recipes=True,
                                   detector_factory=lambda: detector)
        self.assertEqual(len(result['objects'][0]['recipe_candidates']), 5)
        self.assertTrue(all(c['parsing_snapshot'] is None for c in result['objects'][0]['recipe_candidates']))

    def test_missing_weights_safe_no_paths(self):
        result, image = analyze_upload(image_bytes(), enabled=True,
            detector_factory=Mock(side_effect=FileNotFoundError('C:/PRIVATE/model.pt')))
        self.assertEqual(result['status'], 'blocked')
        self.assertEqual(result['issues'][0]['code'], 'local_model_or_taxonomy_missing')
        self.assertNotIn('PRIVATE', str(result))
        self.assertIsNone(image)

    def test_bad_or_large_upload_not_sent_to_detector(self):
        factory = Mock()
        for data in (b'not an image', b'', b'x'*(MAX_UPLOAD_BYTES+1)):
            result, _ = analyze_upload(data, enabled=True, detector_factory=factory)
            self.assertEqual(result['status'], 'blocked')
        factory.assert_not_called()

    def test_decode_never_calls_global_image_open_fallback(self):
        with patch('PIL.Image.open', side_effect=AssertionError('Must not call HEIF fallback')) as fallback:
            self.assertEqual(decode_upload(image_bytes()).size, (640, 480))
            with self.assertRaises(ValueError):
                decode_upload(b'invalid bytes')
            with self.assertRaises(ValueError):
                decode_upload(b'\x89PNG\r\n\x1a\ncorrupt')
            fallback.assert_not_called()

    def test_any_supported_image_format_is_normalized_to_jpeg(self):
        from src.ui.adapter import normalize_to_jpeg
        for fmt in ('PNG', 'WEBP', 'BMP', 'GIF', 'TIFF', 'AVIF', 'JPEG2000', 'PPM'):
            buf = BytesIO()
            Image.new('RGB', (160, 120), (30, 120, 210)).save(buf, format=fmt)
            jpeg_bytes = normalize_to_jpeg(buf.getvalue())
            self.assertTrue(jpeg_bytes.startswith(b'\xff\xd8\xff'), fmt)
            decoded = decode_upload(buf.getvalue())
            self.assertEqual((decoded.format, decoded.mode, decoded.size), ('JPEG', 'RGB', (160, 120)), fmt)
        # Transparent RGBA PNG flattens onto white when converted to JPEG.
        rgba_buf = BytesIO()
        Image.new('RGBA', (64, 64), (0, 0, 0, 0)).save(rgba_buf, format='PNG')
        flat = decode_upload(rgba_buf.getvalue())
        self.assertEqual(flat.format, 'JPEG')
        self.assertGreater(flat.getpixel((32, 32))[0], 240)
        # HEIC / HEIF (iPhone photos) converts cleanly to JPEG in memory; pillow_heif is in requirements.txt.
        import pillow_heif
        heif_buf = BytesIO()
        pillow_heif.from_pillow(Image.new('RGB', (160, 120), (200, 90, 40))).save(heif_buf)
        heif_decoded = decode_upload(heif_buf.getvalue())
        self.assertEqual((heif_decoded.format, heif_decoded.mode, heif_decoded.size), ('JPEG', 'RGB', (160, 120)))

    def test_phone_exif_orientation_applied_then_metadata_dropped(self):
        source = Image.new('RGB', (400, 300), 'white')
        source.paste((255, 0, 0), (0, 0, 40, 40))  # red marker at stored top-left
        exif = Image.Exif()
        exif[0x0112] = 6  # stored sideways; viewers rotate 90 degrees clockwise
        buffer = BytesIO()
        source.save(buffer, format='JPEG', exif=exif.tobytes(), quality=95)
        decoded = decode_upload(buffer.getvalue())
        self.assertEqual(decoded.size, (300, 400))
        red = decoded.getpixel((decoded.width - 10, 10))  # top-left moves to top-right
        self.assertGreater(red[0], 200)
        self.assertLess(red[1], 80)
        self.assertNotIn('exif', decoded.info)
        self.assertEqual(len(decoded.getexif()), 0)

    def test_large_phone_photos_are_shrunk_not_rejected(self):
        from src.ui import adapter
        source = Image.new('RGB', (1600, 1200), 'white')
        source.paste((255, 0, 0), (0, 0, 80, 80))
        exif = Image.Exif()
        exif[0x0112] = 6  # stored sideways, like many phone photos
        buffer = BytesIO()
        source.save(buffer, format='JPEG', exif=exif.tobytes(), quality=90)
        # Scaled-down stand-in for a phone photo (4032 x 3024 or 8064 x 6048) against the 2048 px long side.
        with patch.object(adapter, 'MAX_LONG_SIDE', 800):
            decoded = decode_upload(buffer.getvalue())
        self.assertEqual(decoded.size, (600, 800))  # upright and shrunk to the long-side limit
        self.assertGreater(decoded.getpixel((decoded.width - 10, 10))[0], 200)  # orientation still applied
        self.assertEqual(len(decoded.getexif()), 0)
        with patch.dict(adapter.MAX_PIXELS, JPEG=1_000_000):
            with self.assertRaisesRegex(ValueError, 'image_too_large'):
                decode_upload(buffer.getvalue())
        self.assertEqual(decode_upload(image_bytes()).size, (640, 480))  # small photos keep their size

    def test_large_photos_of_every_format_are_kept_small_and_upright(self):
        # The public site has 512 MB for all visitors: no format may leave a full-size photo in memory.
        import pillow_heif
        from src.ui import adapter
        source = Image.new('RGB', (3000, 2000), 'white')
        source.paste((255, 0, 0), (0, 0, 300, 300))  # red marker at stored top-left
        exif = Image.Exif()
        exif[0x0112] = 6  # stored sideways, like many phone photos
        photos = {}
        for fmt in ('JPEG', 'PNG', 'WEBP', 'TIFF'):
            buffer = BytesIO()
            source.save(buffer, format=fmt, exif=exif)
            photos[fmt] = buffer.getvalue()
        buffer = BytesIO()
        pillow_heif.from_pillow(source).save(buffer, exif=exif.tobytes(), quality=90)
        photos['HEIC'] = buffer.getvalue()
        for name, raw in photos.items():
            with self.subTest(format=name):
                decoded = decode_upload(raw)
                self.assertLessEqual(max(decoded.size), adapter.MAX_LONG_SIDE)
                self.assertGreater(decoded.height, decoded.width)
                red = decoded.getpixel((decoded.width - 20, 20))  # top-left moves to top-right
                self.assertGreater(red[0], 200)
                self.assertLess(red[1], 80)
        buffer = BytesIO()
        source.save(buffer, format='JPEG', progressive=True)
        photos['progressive JPEG'] = buffer.getvalue()
        limits = {name: 1_000_000 for name in ('PNG', 'WEBP', 'HEIF')}  # these decode at full size first
        with patch.dict(adapter.MAX_PIXELS, limits), patch.object(adapter, 'MAX_PIXELS_OTHER', 1_000_000):
            for name in ('PNG', 'WEBP', 'HEIC', 'TIFF', 'progressive JPEG'):
                with self.subTest(too_large=name), self.assertRaisesRegex(ValueError, 'image_too_large'):
                    decode_upload(photos[name])
            self.assertEqual(max(decode_upload(photos['JPEG']).size), adapter.MAX_LONG_SIDE)  # baseline is cheap

    def test_formats_that_start_other_programs_are_refused(self):
        with patch('src.ui.adapter._decode_via_sips', return_value=None), patch('subprocess.Popen') as program:
            with self.assertRaisesRegex(ValueError, 'unsupported_image_signature'):
                decode_upload(b'%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\n%%EndComments\nshowpage\n')
        program.assert_not_called()

    def test_broken_iphone_photo_is_reported_not_raised(self):
        import pillow_heif
        buffer = BytesIO()
        pillow_heif.from_pillow(Image.new('RGB', (640, 480), 'white')).save(buffer)
        with self.assertRaisesRegex(ValueError, 'invalid_image_content'):
            decode_upload(buffer.getvalue()[:-200])

    def test_label_boxes_are_ordered_and_cut_to_the_photo(self):
        from src.ui.photo_labels import COLORS, label_items
        inverted = {'x_min': 300, 'y_min': 240, 'x_max': 120, 'y_max': 80}
        outside = {'x_min': -20, 'y_min': 400, 'x_max': 900, 'y_max': 700}
        shown = label_items([{'detection_id': 'G1', 'display_name': '<b>白飯</b>', 'bounding_box': inverted},
                             {'detection_id': 'G2', 'bounding_box': outside, 'number': 8}], (640, 480))
        self.assertEqual([i['box'] for i in shown], [[120, 80, 300, 240], [0, 400, 640, 480]])
        self.assertEqual([i['name'] for i in shown], ['<b>白飯</b>', 'G2'])  # the browser adds it as text, never as HTML
        self.assertEqual([i['number'] for i in shown], [1, 8])
        self.assertEqual([i['color'] for i in shown], [COLORS[0], COLORS[1]])  # the colour of its number in the list

    def test_card_overlay_handles_bbox_tilted_polygon_clamping_and_missing_card(self):
        import shutil
        import subprocess
        from src.ui import photo_labels, result_image

        self.assertEqual(photo_labels.CARD_OVERLAY_FILL, '#3F6A4E')
        self.assertEqual(photo_labels.CARD_OVERLAY_STROKE, '#2F553D')
        self.assertEqual(photo_labels.CARD_OVERLAY_FILL_ALPHA, 1)  # at 0.92 the card number could be read through it

        # Axis-aligned list bbox & dict bbox (including out-of-bounds and swapped coordinates) -> 4 clamped vertices.
        bbox_ov = photo_labels.card_overlay_data([20, 30, 180, 130], (640, 480), '比例尺卡片')
        self.assertEqual(bbox_ov['points'], [[20.0, 30.0], [180.0, 30.0], [180.0, 130.0], [20.0, 130.0]])
        self.assertEqual((bbox_ov['label'], bbox_ov['fill'], bbox_ov['fill_alpha']), ('比例尺卡片', '#3F6A4E', 1))

        dict_ov = photo_labels.card_overlay_data(
            {'x_min': 700, 'y_min': 520, 'x_max': -15, 'y_max': 400}, (640, 480), 'Reference card')
        self.assertEqual(dict_ov['points'], [[0.0, 400.0], [640.0, 400.0], [640.0, 480.0], [0.0, 480.0]])

        # Tilted 4-vertex polygon given out of order and slightly beyond bottom edge -> ordered & strictly clamped.
        tilted = [[547.4, 779.3], [299.7, 621.4], [297.6, 789.5], [534.7, 613.4]]
        tilted_ov = photo_labels.card_overlay_data(tilted, (1024, 781), '比例尺卡片')
        self.assertEqual(len(tilted_ov['points']), 4)
        for x, y in tilted_ov['points']:
            self.assertTrue(0.0 <= x <= 1024.0 and 0.0 <= y <= 781.0, (x, y))
        self.assertEqual(tilted_ov['points'], [[299.7, 621.4], [534.7, 613.4], [547.4, 779.3], [297.6, 781.0]])

        # Missing, malformed, degenerate, or completely outside card -> safely None without raising.
        for bad in (None, [], [1, 2], [10, 10, 10, 100], [[700, 10], [800, 10], [800, 90], [700, 90]],
                    [[1, 2], [3, 'x'], [4, 5], [6, 7]], [True, 0, 50, 50], {'x_min': 0}):
            self.assertIsNone(photo_labels.card_overlay_data(bad, (640, 480), '比例尺卡片'), bad)
        self.assertNotIn('card_overlay', photo_labels.label_data((640, 480), [], card=None, card_label='比例尺卡片'))

        # Layer order: card overlay is drawn before dish boxes and leader lines; JS parses cleanly in node.
        self.assertLess(photo_labels.DRAW_JS.index('drawCardOverlay('), photo_labels.DRAW_JS.index('items.forEach('))
        if shutil.which('node'):
            for name, script in (('photo_labels', photo_labels.JS), ('result_image', result_image.JS)):
                done = subprocess.run(['node', '--check', '--input-type=module', '-'], input=script,
                                      capture_output=True, text=True, encoding='utf-8', timeout=30)
                self.assertEqual(done.returncode, 0, f'{name}: {done.stderr}')

    def test_nothing_on_the_card_shows_in_a_picture_that_is_kept(self):
        """The saved picture and the photos in the meal log: the cover is opaque and a little larger than the card."""
        import shutil
        import subprocess
        from src.ui import result_image
        if not shutil.which('node'):
            self.skipTest('needs Node')
        done = subprocess.run(['node', '--input-type=module', '-'], input=result_image.PAGE_PHOTO_JS + """
const calls = [], g = new Proxy({ globalAlpha: 1 }, { get: (own, key) => (key in own ? own[key]
  : (...given) => { calls.push({ key, given, alpha: own.globalAlpha, color: own.fillStyle }); return { width: 10 }; }) });
hideCard(g, [[10, 10], [110, 10], [110, 60], [10, 60]], 5, 5, 2, 'Card', { size: 24, family: 'sans-serif' });
console.log(JSON.stringify(calls));
""", capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        calls = json.loads(done.stdout)
        fill = next(call for call in calls if call['key'] == 'fill')
        self.assertEqual((fill['alpha'], fill['color']), (1, '#3F6A4E'))
        xs, ys = zip(*(call['given'] for call in calls if call['key'] in ('moveTo', 'lineTo')))
        self.assertTrue(min(xs) < 25 and max(xs) > 225 and min(ys) < 25 and max(ys) > 125, (xs, ys))  # card: 25 to 225, 25 to 125

    def test_food_box_from_two_corners(self):
        from src.ui.corner_picker import box_from_corners
        self.assertEqual(box_from_corners([[120.6, 80.7], [10.4, 20.2]], (640, 480)), [10, 20, 121, 81])
        self.assertEqual(box_from_corners([[-5, 500], [700, -2]], (640, 480)), [0, 0, 640, 480])
        for bad in (None, [], [[1, 2]], [[5, 5], [5, 90]], [[5, 5], [90, 5]], [[1, 1], [2, 2], [3, 3]]):
            self.assertIsNone(box_from_corners(bad, (640, 480)), bad)

    def test_every_decode_error_has_a_message(self):
        from src.ui.app import PHOTO_ERRORS, error_text, photo_error
        from src.ui.i18n import LANGUAGES, set_language
        self.assertEqual(set(PHOTO_ERRORS), {'invalid_upload_size', 'unsupported_image_signature', 'image_too_large',
                                             'invalid_image_content'})
        self.assertEqual(photo_error(ValueError('something_else')), 'photo_default')
        try:
            for code in LANGUAGES:
                set_language(code)
                for error in PHOTO_ERRORS + ('photo_default',):
                    self.assertNotEqual(error_text(error), error, (code, error))  # worded, not the bare code
                self.assertIn('HEIC', error_text('unsupported_image_signature'))
        finally:
            set_language('zh-TW')

    def test_unknown_class_blocked_before_display(self):
        detector = Mock(classes_path=DEFAULT_FIXTURES/'classes.yaml')
        detection = run_demo()['detection_snapshot'];detection['detections'][0]['class_id'] = 99
        detector.detect_food.return_value = detection
        result, _ = analyze_upload(image_bytes(), enabled=True, detector_factory=lambda: detector)
        self.assertEqual(result['status'], 'blocked')
        self.assertIsNone(result['detection_snapshot'])


try:
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None


@unittest.skipIf(AppTest is None, 'Optional UI environment: install requirements-ui.txt')
class StreamlitOfflineTests(unittest.TestCase):
    def app(self):
        return AppTest.from_file(str(Path(__file__).resolve().parents[1]/'src/ui/app.py'), default_timeout=10).run()

    def test_homepage_has_three_steps_and_collapsible_faq_and_privacy(self):
        app = self.app()
        self.assertFalse(app.exception)
        self.assertTrue(any('平放比例尺卡片拍俯視' in m.value and '選配：斜視量厚度' in m.value
                            and '查看熱量與微調重量' in m.value for m in app.markdown))
        for guide_title in ('① 俯視（必拍）', '② 斜視', '③ 側視'):
            self.assertTrue(any(guide_title in m.value for m in app.markdown), guide_title)
        labels = [e.label for e in app.expander]
        self.assertEqual(labels, ['常見問題（FAQ）', '估算原則與隱私保護說明'])
        for q in ('一定要用學生證嗎？', '為什麼使用卡片而不是硬幣？', '卡片位置會影響熱量嗎？', '需要傳到電腦才能用嗎？'):
            self.assertTrue(any(q in m.value for m in app.markdown), q)

    def test_default_idle_no_model(self):
        with patch('src.detection.model._load_yolo') as load:
            app = self.app()
        self.assertFalse(app.exception)
        self.assertFalse(app.radio)  # one flow: there is no mode to choose
        load.assert_not_called()
        self.assertNotIn('result', app.session_state)
        self.assertFalse(any(b.label == '開始辨識 →' for b in app.button))  # nothing to start before a photo
        self.assertTrue(any('KEY RULE' in m.value for m in app.markdown))
        self.assertTrue(any('class="fc-tips"' in m.value for m in app.markdown))  # the upload step with its photo tips

    def photo_app(self):
        """The page with a chosen photo, before recognition (the upload box is gone by then)."""
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/'src/ui/app.py'), default_timeout=10)
        app.session_state['photo'] = {'raw': image_bytes(), 'name': 'lunch.png', 'source': 'upload'}
        return app.run()

    @staticmethod
    def recognised(app):
        """Session state as a recognition of the chosen photo leaves it: one rice dish and a card box."""
        app.session_state['card_box'], app.session_state['card_source'] = [20, 20, 180, 120], 'manual'
        app.session_state['result'] = {
            'engine': 'gemini', 'card_masked': False, 'model': 'test-model', 'latency_s': 1, 'usage': {}, 'notes': '',
            'items': [{'detection_id': 'G1', 'class_name': 'cooked_rice_region', 'display_name': '白飯',
                       'container': 'plate', 'components': [('cooked_rice', 100)], 'cooking_method': 'none',
                       'bounding_box': {'x_min': 240, 'y_min': 120, 'x_max': 480, 'y_max': 360}}]}
        return app

    def test_chosen_photo_waits_for_consent_and_can_be_changed(self):
        app = self.photo_app()
        self.assertFalse(app.exception)
        self.assertTrue(next(b for b in app.button if b.label == '開始辨識 →').disabled)  # no consent yet
        self.assertTrue(any('lunch.png' in c.value and '還沒開始辨識' in c.value for c in app.caption))
        self.assertFalse(any('class="fc-tips"' in m.value for m in app.markdown))  # the upload step is gone
        next(b for b in app.button if b.label == '換照片').click().run()
        self.assertFalse(app.exception)
        self.assertNotIn('photo', app.session_state)
        self.assertTrue(any('class="fc-tips"' in m.value for m in app.markdown))
        self.assertFalse(any(b.label == '開始辨識 →' for b in app.button))

    def test_result_shows_dishes_under_photo_and_total_beside_it(self):
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app).run()
        self.assertFalse(app.exception)
        self.assertFalse(any(b.label == '開始辨識 →' for b in app.button))
        self.assertTrue(any(b.label == '換照片' for b in app.button))
        self.assertFalse(any('class="fc-steps"' in m.value for m in app.markdown))  # 3-step cards hidden on result page
        self.assertTrue(any('class="fc-hero-kcal fc-kcal"' in m.value for m in app.markdown))  # top hero summary
        self.assertTrue(any('食材 ' in m.value and '烹調油糖 +' in m.value for m in app.markdown))
        self.assertTrue(any('class="fc-name"' in m.value and '白飯' in m.value for m in app.markdown))
        self.assertFalse(any('Gemini 看照片辨識' in m.value for m in app.markdown))
        self.assertFalse(any('克數框不填就用粗估' in c.value for c in app.caption))
        self.assertEqual([e.label for e in app.expander], ['資料來源與估算說明'])
        app.run()  # the consent checkbox is not drawn any more, but the answer stays for the side photo
        self.assertTrue(app.session_state['gemini_consent'])
        self.assertFalse(any(c.key == 'gemini_consent' for c in app.checkbox))

    def test_photos_are_kept_as_jpeg_bytes(self):
        """The public site shares 512 MB between all visitors: no decoded photo may stay in session state."""
        app = self.photo_app()
        self.side_box(app)[0].set_value(('side.png', image_bytes(), 'image/png')).run()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app).run()
        self.assertFalse(app.exception)
        for kept in ('preview', 'side_photo'):
            photo = app.session_state[kept]
            self.assertEqual(photo['size'], (640, 480))
            self.assertTrue(photo['image'].startswith(b'\xff\xd8\xff') and photo['shown'].startswith(b'\xff\xd8\xff'))
        from src.ui.app import SESSION_KEYS
        self.assertFalse([k for k in SESSION_KEYS if k in app.session_state and isinstance(app.session_state[k], Image.Image)])

    def test_labels_are_drawn_by_the_browser(self):
        """The public site's server has no Chinese font, so the page sends names and boxes, not a drawn picture."""
        from src.ui import photo_labels
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        drawn = []
        with patch('src.ui.photo_labels.labelled_photo', side_effect=lambda *a, **k: drawn.append((a, k))):
            app.run()
            app.toggle(key='show_boxes').set_value(False).run()
        self.assertFalse(app.exception)
        (jpeg, size, items), options = drawn[0]
        self.assertEqual((jpeg, size), (app.session_state['preview']['shown'], (640, 480)))
        self.assertEqual(photo_labels.label_items(items, size),
                         [{'name': '白飯', 'number': 1, 'box': [240, 120, 480, 360], 'color': photo_labels.COLORS[0]}])
        self.assertEqual(options['key'], 'top_labels')
        self.assertEqual(drawn[-1][0][2], [])  # labels off: the photo alone

    def test_outside_callout_labels_used_in_all_six_languages(self):
        """Every language uses dot + leader line + outside blank-margin pills (never on-photo or numbers-only)."""
        from src.ui import photo_labels
        self.assertNotIn('on-photo', photo_labels.CSS)
        self.assertNotIn('onPhoto', photo_labels.JS)
        self.assertNotIn('.numbers', photo_labels.CSS)
        self.assertIn('besidePhoto', photo_labels.JS)
        self.assertIn('aboveBelowPhoto', photo_labels.JS)
        self.assertIn('EDGE_X = 16', photo_labels.JS)
        self.assertIn('EDGE_Y = 10', photo_labels.JS)
        self.assertIn('-webkit-line-clamp: 2', photo_labels.CSS)

        localized = {
            'zh-TW': '照燒雞腿肉', 'en': 'Teriyaki chicken thigh', 'ja': '照り焼きチキン',
            'ko': '데리야끼 닭다리살', 'id': 'Paha ayam teriyaki', 'vi': 'Đùi gà sốt teriyaki',
        }
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        app.session_state['result']['items'][0]['names'] = localized
        app.session_state['result']['items'][0]['display_name'] = localized['zh-TW']
        for code, expected in localized.items():
            drawn = []
            with patch('src.ui.photo_labels.labelled_photo', side_effect=lambda *a, **k: drawn.append((a, k))):
                app.selectbox(key='lang').set_value(code).run()
            self.assertFalse(app.exception, msg=code)
            self.assertEqual(photo_labels.label_items(drawn[-1][0][2], drawn[-1][0][1])[0]['name'], expected)

    @staticmethod
    def side_box(app):
        return [u for u in app.file_uploader if u.label == '斜視（選填）']

    @staticmethod
    def profile_box(app):
        return [u for u in app.file_uploader if u.label == '側視（選填）']

    def test_vertical_profile_photo_manual_card_portrait_landscape_and_removal(self):
        app = self.photo_app()
        app.secrets['GEMINI_API_KEY'] = 'test-key'
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        app.session_state['result']['items'][0].update(container='bowl', display_name='滑蛋牛肉燴飯')
        app.run()
        self.assertEqual(len(self.profile_box(app)), 1)
        self.profile_box(app)[0].set_value(('profile.png', image_bytes(), 'image/png')).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['profile_photo']['name'], 'profile.png')

        # Auto card search finds nothing -> waits for manual 4 corners.
        with patch('src.portion.card_locator.find_card', return_value=None):
            next(b for b in app.button if b.label == '分析側視 →').click().run()
        self.assertTrue(app.session_state['profile']['need_card'])
        self.assertTrue(any('直立的標準卡片' in i.value for i in app.info))
        tag = str(app.session_state['input_key'][0])[:12]

        self.assertNotIn('ok', self.corner_picker(app)['labels'])  # the page's own button goes on from here

        # Tilted / square card is rejected without calling Gemini.
        square = {'corners': [[50, 50], [200, 50], [200, 200], [50, 200]]}
        app.session_state['profile_card_' + tag] = square
        app.run()
        app.session_state['profile_card_' + tag] = square  # the browser sends a component's state with every run
        with patch('src.detection.gemini_vision.recognize_profile_view') as ask:
            next(b for b in app.button if b.label == '用這四個角繼續 →').click().run()
        ask.assert_not_called()
        self.assertTrue(any('卡片看起來太斜' in e.value for e in app.error))

        # Upright portrait card (54 x 85.6 ratio) succeeds and updates the page with vertical measurements.
        upright = {'corners': [[40, 100], [148, 100], [148, 271], [40, 271]]}
        app.session_state['profile_card_' + tag] = upright
        app.run()
        app.session_state['profile_card_' + tag] = upright
        profile_answer = {
            'boxes': {'G1': {'food': None, 'container': [220, 140, 560, 280], 'base': [280, 265, 500, 280]}},
            'notes': '', 'model': 'test-model', 'latency_s': 1,
        }
        with patch('src.detection.gemini_vision.gemini_clients', return_value=[]), \
                patch('src.detection.gemini_vision.recognize_profile_view', return_value=profile_answer) as ask:
            next(b for b in app.button if b.label == '用這四個角繼續 →').click().run()
        self.assertFalse(app.exception)
        ask.assert_called_once()
        self.assertEqual(app.session_state['profile']['geometry']['orientation'], 'portrait')
        page = self.page_text(app)
        self.assertIn('已量垂直高度', page)
        self.assertIn('多視角整合', page)
        self.assertIn('卡片直立（高 8.6 cm）', self.team_text(app))

        # Removing the vertical profile photo restores the upload dropzone.
        next(b for b in app.button if b.label == '刪除側視').click().run()
        self.assertNotIn('profile_photo', app.session_state)
        self.assertEqual(len(self.profile_box(app)), 1)

    def test_original_files_leave_the_server_once_prepared(self):
        """Streamlit keeps uploads until the tab is closed; 40 visitors' phone photos would not fit the public site."""
        from streamlit.runtime.memory_uploaded_file_manager import MemoryUploadedFileManager
        from streamlit.testing.v1 import AppTest
        removed, remove = [], MemoryUploadedFileManager.remove_file

        def removing(store, session_id, file_id):
            removed.append([len(f.data) for f in store.get_files(session_id, [file_id])])
            remove(store, session_id, file_id)
            self.assertEqual(store.get_files(session_id, [file_id]), [])

        original = image_bytes() + bytes(300_000)  # like a phone photo: much larger than what the page keeps
        with patch.object(MemoryUploadedFileManager, 'remove_file', removing):
            app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/'src/ui/app.py'), default_timeout=10).run()
            app.file_uploader[0].set_value(('lunch.png', original, 'image/png')).run()
            self.assertEqual(removed, [[len(original)]])
            self.side_box(app)[0].set_value(('side.png', original, 'image/png')).run()
            self.assertEqual(removed, [[len(original)]] * 2)
            app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['photo']['name'], 'lunch.png')
        for kept in (app.session_state['photo']['raw'], app.session_state['side_photo']['image']):
            self.assertLess(len(kept), 50_000)

    def test_an_upload_already_taken_is_not_read_again(self):
        """A quick second event sends the same upload once more, after its file has left the server."""
        from streamlit.runtime.uploaded_file_manager import DeletedFile
        app = self.photo_app()
        app.session_state['upload_0'] = DeletedFile('gone')
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['photo']['name'], 'lunch.png')

    def test_side_photo_can_join_before_the_start_without_opening_anything(self):
        app = self.photo_app()
        self.assertFalse(app.expander)  # nothing a user needs is folded away
        self.assertEqual(len(self.side_box(app)), 1)
        self.assertTrue(any('斜視照用來量菜有多厚' in m.value and '整個盤子或碗都要入鏡' in m.value for m in app.markdown))
        self.side_box(app)[0].set_value(('side.png', image_bytes(), 'image/png')).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['side_photo']['name'], 'side.png')
        self.assertFalse(self.side_box(app))  # the thumbnail replaces the upload box
        self.assertTrue(any('再看斜視照' in c.value for c in app.caption))
        app.run()  # the upload box is gone; the photo stays
        self.assertEqual(app.session_state['side_photo']['name'], 'side.png')
        next(b for b in app.button if b.label == '刪除斜視').click().run()
        self.assertNotIn('side_photo', app.session_state)
        self.assertEqual(len(self.side_box(app)), 1)

    def test_side_photo_chosen_first_is_analysed_right_after_the_top_photo(self):
        app = self.photo_app()
        app.secrets['GEMINI_API_KEY'] = 'test-key'
        self.side_box(app)[0].set_value(('side.png', image_bytes(), 'image/png')).run()
        app.checkbox(key='gemini_consent').check().run()
        found = {'model': 'test-model', 'latency_s': 1, 'usage': {}, 'notes': '',
                 'items': [{'detection_id': 'G1', 'class_name': 'cooked_rice_region', 'display_name': '白飯',
                            'container': 'plate', 'components': [('cooked_rice', 100)], 'cooking_method': 'none',
                            'bounding_box': {'x_min': 240, 'y_min': 120, 'x_max': 480, 'y_max': 360}}]}
        with patch('src.detection.gemini_vision.recognize_foods_gemini', return_value=found), \
                patch('src.detection.gemini_vision.gemini_clients', return_value=[]), \
                patch('src.portion.card_locator.load_card_reference', return_value=None), \
                patch('src.portion.card_locator.load_card_designs', return_value=[]):
            next(b for b in app.button if b.label == '開始辨識 →').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['result']['items'][0]['display_name'], '白飯')
        self.assertTrue(app.session_state['side']['need_card'])  # no card found in it: waits for a drawn box
        self.assertTrue(any('斜視照裡的比例尺卡片' in i.value for i in app.info))
        self.assertTrue(next(b for b in app.button if b.label == '用這四個角繼續 →').disabled)
        tag = str(app.session_state['input_key'][0])[:12]
        app.session_state['side_card_' + tag] = {'corners': [[60, 300], [420, 290], [470, 360], [20, 370]]}
        app.run()
        self.assertFalse(next(b for b in app.button if b.label == '用這四個角繼續 →').disabled)

    HELD_UP = [[60, 420], [50, 100], [250, 100], [260, 410]]  # a card upright in the hand
    FLAT = [[100, 400], [100, 310], [235, 310], [235, 400]]  # one lying on the table, seen from 25 degrees up

    def analysed_side(self, card, press='分析斜視 →', result=None, card_box=None, **answer):
        """The page after 分析斜視 (or the button press names, after that) on a side photo where the finder sees card;
        (app, the request to Gemini). result, card_box: what the top photo gave, instead of one rice dish."""
        app = self.photo_app()
        app.secrets['GEMINI_API_KEY'] = 'test-key'
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        if result:
            app.session_state['result'] = {**app.session_state['result'], **result}
            app.session_state['card_box'] = card_box
        app.run()
        self.side_box(app)[0].set_value(('side.png', image_bytes(), 'image/png')).run()
        found = {'quad': card, 'method': 'card_back', 'inliers': 99} if card else None
        with patch('src.portion.card_locator.find_card', return_value=found), \
                patch('src.detection.gemini_vision.gemini_clients', return_value=[]), \
                patch('src.detection.gemini_vision.recognize_side_view', return_value=answer) as request:
            for label in dict.fromkeys(['分析斜視 →', press]):
                next(b for b in app.button if b.label == label).click().run()
        self.assertFalse(app.exception)
        return app, request

    @staticmethod
    def plate_photos():
        """A simulated plate in 640 x 480 px photos, a flat food in front and heaps partly behind others: (what the top
        photo gives analysed_side, Gemini's side answer)."""
        import random
        from src.evaluation import plate_sim
        from tests.test_plate_view import EXACT, page_items, page_side
        scene, small = plate_sim.scene(random.Random(2), dishes=4, elevation=25, **EXACT), 640 / plate_sim.SIZE[0]

        def shrunk(values):
            return [shrunk(v) if isinstance(v, list) else v * small for v in values]

        for photo in (scene['top'], scene['side']):
            photo.update(plate=shrunk(photo['plate']), dishes={k: shrunk(b) for k, b in photo['dishes'].items()})
        top = {'result': {'items': page_items(scene), 'plate': scene['top']['plate'], 'size': (640, 480)},
               'card_box': shrunk([list(corner) for corner in scene['top']['card']])}
        return top, {**page_side(scene), 'notes': '', 'model': 'test-model', 'latency_s': 1}

    def test_card_held_up_does_not_matter_when_the_plate_shows(self):
        top, answer = self.plate_photos()
        app, request = self.analysed_side(self.HELD_UP, **top, **answer)
        [(photo, *_), _] = request.call_args
        self.assertEqual(photo.size, (640, 480))
        with Image.open(BytesIO(photo.jpeg)) as sent:  # the photo is white, so the grey is what covers the card
            self.assertLess(max(sent.getpixel((150, 250))), 200)
        self.assertFalse(app.error)
        page = self.page_text(app)
        self.assertIn('已量厚度', page)
        self.assertNotIn('相機仰角', page)
        self.assertIn('只用俯視', page)  # the table of what was measured, thin foods too
        self.assertIn('flat', [i['shape'] for i in top['result']['items']])
        self.assertEqual(len(re.findall(r'<td>厚 <b', page)), len(top['result']['items']))
        self.assertTrue([b for b in app.button if b.label == '刪除斜視'])
        self.assertRegex(self.team_text(app), r'斜視：相機仰角約 2\d°.*角度從盤子算出（直徑約 2\d cm） · 比例尺卡片已自動偵測，已在送出前塗掉')

    def test_a_dish_that_leans_on_another_says_why_it_is_not_measured(self):
        top, answer = self.plate_photos()
        thin = next(i['detection_id'] for i in top['result']['items'] if i['shape'] == 'flat')
        answer['boxes'][thin]['on_food'] = True
        page = self.page_text(self.analysed_side(self.HELD_UP, **top, **answer)[0])
        self.assertEqual(page.count('白飯 · 這道菜疊在或靠在別的菜上，斜視照量不出它自己的厚度，仍用單張照片估'), 1)
        self.assertEqual(len(re.findall(r'<td>厚 <b', page)), len(top['result']['items']) - 1)

    def test_a_bowl_is_measured_by_its_own_rim(self):
        """No plate, and the card upright in the hand: a bowl's round rim gives the camera's angle as well."""
        import random
        from src.evaluation import multi_view_sim as sim
        scene, small = sim.scene('bowl', random.Random(6), own_rim=True, box_noise=0), 640 / sim.IMAGE[0]
        top_box, food, bowl, rim = ([v * small for v in scene[key]] for key in ('top_box', 'side_box', 'side_container_box',
                                                                               'side_rim_box'))
        soup = {'detection_id': 'G1', 'class_name': 'beef_noodles', 'display_name': '牛肉麵', 'container': 'bowl',
                'bounding_box': dict(zip(('x_min', 'y_min', 'x_max', 'y_max'), top_box))}
        top = {'result': {'items': [soup], 'plate': None, 'size': (640, 480)},
               'card_box': [[v * small for v in corner] for corner in scene['top_card']]}
        seen = {'food': food, 'container': bowl, 'rim': rim, 'on_food': False}
        answer = {'plate': None, 'notes': '', 'model': 'test-model', 'latency_s': 1}
        app, request = self.analysed_side(self.HELD_UP, **top, boxes={'G1': seen}, **answer)
        request.assert_called_once()
        self.assertFalse(app.error)
        self.assertRegex(self.page_text(app), r'<td>碗深 <b')
        self.assertIn('角度從碗口算出', self.team_text(app))
        app, _ = self.analysed_side(self.HELD_UP, **top, boxes={'G1': {**seen, 'rim': None}}, **answer)
        self.assertTrue(any('整個盤子或碗都要入鏡' in e.value for e in app.error))
        self.assertTrue([b for b in app.button if b.label == '刪除並換一張斜視照'])

    def test_side_photo_without_a_card_is_sent_only_when_said_so(self):
        top, answer = self.plate_photos()
        app, request = self.analysed_side(None, **top, **answer)
        request.assert_not_called()
        self.assertTrue(any('送出前要先塗掉' in i.value for i in app.info))
        app, request = self.analysed_side(None, press='照片裡沒有卡片 →', **top, **answer)
        request.assert_called_once()
        self.assertFalse(app.error)
        self.assertRegex(self.team_text(app), r'角度從盤子算出（直徑約 2\d cm） · 模型 test-model')  # and nothing about a card
        app, _ = self.analysed_side(None)  # no plate and no bowl in the top photo: only a card could give the angle
        self.assertFalse([b for b in app.button if b.label == '照片裡沒有卡片 →'])

    def test_side_photo_that_does_not_show_the_plate_or_another_one(self):
        top, answer = self.plate_photos()
        x0, y0, x1, y1 = answer['plate']
        middle, tenth = (x0 + x1) / 2, (x1 - x0) / 10
        elsewhere = {key: {**box, 'food': [middle + 3 * tenth * side, y0, middle + 4 * tenth * side, y1]}
                     for (key, box), side in zip(answer['boxes'].items(), (1, 1, 1, 1))}
        for changed, words in (({'plate': None}, '整個盤子或碗都要入鏡'), ({'plate': [0, y0, x1, y1]}, '整個盤子或碗都要入鏡'),
                               ({'boxes': elsewhere}, '同一盤菜')):
            with self.subTest(words=words):
                app, _ = self.analysed_side(self.HELD_UP, **top, **{**answer, **changed})
                self.assertTrue(any(words in e.value for e in app.error))
                self.assertTrue([b for b in app.button if b.label == '刪除並換一張斜視照'])
                self.assertFalse([b for b in app.button if b.label == '再分析一次 →'])  # it would answer the same
                self.assertNotIn('已量厚度', self.page_text(app))
        app, _ = self.analysed_side(self.FLAT, **top, **{**answer, 'plate': None})  # then a flat card has to do
        self.assertFalse(app.error)
        self.assertIn('角度從平放的卡片算出', self.team_text(app))

    def test_card_held_up_without_a_plate_is_said_so(self):
        """Found, but upright in the hand: say what is wrong with it, not that it was not found; nothing is sent."""
        app, request = self.analysed_side(self.HELD_UP)
        request.assert_not_called()
        self.assertTrue(any('平放在桌上' in e.value and '拿在手上' in e.value for e in app.error))
        self.assertFalse(any('沒有自動找到' in i.value for i in app.info))
        self.assertFalse([b for b in app.button if b.label == '用這四個角繼續 →'])
        self.assertTrue([b for b in app.button if b.label == '刪除並換一張斜視照'])

    def test_flat_card_with_its_short_side_to_the_camera_is_measured(self):
        """Seen from 25 degrees up, the card lying lengthwise away from the camera."""
        app, request = self.analysed_side(self.FLAT, notes='', model='test-model', latency_s=1,
                                          boxes={'G1': {'food': [250, 200, 450, 330], 'container': None}})
        request.assert_called_once()
        self.assertFalse(app.error)
        self.assertAlmostEqual(app.session_state['side']['geometry']['elevation_deg'], 25, delta=1)
        self.assertTrue([b for b in app.button if b.label == '刪除斜視'])

    def test_tools_are_buttons_under_the_photo(self):
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app).run()
        self.assertEqual([e.label for e in app.expander], ['資料來源與估算說明'])
        self.assertEqual(len(self.side_box(app)), 1)  # the side photo can still be added after recognition
        app.toggle(key='show_boxes').set_value(False).run()
        next(b for b in app.button if b.label == '加菜').click().run()
        self.assertEqual(app.session_state['plate_mode'], 'add')
        self.assertTrue(any(s.label == '哪一樣食材（可以打字找）' for s in app.selectbox))  # ingredients first
        self.assertTrue(next(b for b in app.button if b.label == '加入').disabled)  # nothing boxed yet
        next(b for b in app.button if b.label == '取消').click().run()
        self.assertIsNone(app.session_state['plate_mode'])
        self.assertFalse(app.toggle(key='show_boxes').value)  # kept while the switch was hidden
        next(b for b in app.button if b.label == '重標卡片').click().run()
        self.assertTrue(any('標記卡片' in m.value for m in app.markdown))
        next(b for b in app.button if b.label == '取消').click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any(b.label == '重標卡片' for b in app.button))

    def grams_app(self, *extra):
        """The result page without a card: a rice dish and the extra items."""
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        app.session_state['card_box'], app.session_state['card_source'] = None, None
        rice = app.session_state['result']['items'][0]
        app.session_state['result'] = {**app.session_state['result'], 'items': [rice] + [{**rice, **i} for i in extra]}
        app.run()
        self.assertFalse(app.exception)
        return app

    @staticmethod
    def type_grams(app, **grams):
        """Run the page with what stands in the grams fields; the browser sends a component's state with every run."""
        tag = str(app.session_state['input_key'][0])[:12]
        app.fc_seq = getattr(app, 'fc_seq', 0) + 1  # the field counts what it sends, an emptied field too
        for dish, value in grams.items():
            app.session_state[f'grams_{tag}_{dish}'] = {'grams': value, 'seq': app.fc_seq}
        app.run()

    @staticmethod
    def page_text(app):
        return ' '.join(m.value for m in app.markdown if '<style' not in m.value)

    def team_text(self, app):
        """The same with ?dev=1 in the address, which also tells how the photos were read."""
        app.query_params['dev'] = '1'
        return self.page_text(app.run())

    def test_typed_grams_count_at_once_without_a_card(self):
        egg = {'detection_id': 'G2', 'class_name': 'visible_fried_egg', 'display_name': '荷包蛋',
               'components': [('egg', 100)]}
        app = self.grams_app(egg)
        self.assertNotIn('fc-hero-kcal', self.page_text(app))
        self.assertIn('請標記比例尺卡片，或直接填克數', self.page_text(app))
        self.type_grams(app, G1=150)
        page = self.page_text(app)
        self.assertFalse(app.exception)
        for text in ('目前算到的熱量', '274<small>kcal</small>', '150 g · 274 kcal', '還沒算進去：荷包蛋。填上克數就會一起算。',
                     '<td>荷包蛋</td><td>—</td>'):
            self.assertIn(text, page)
        self.type_grams(app, G1=150, G2=50)
        page = self.page_text(app)
        self.assertIn('這餐總熱量', page)
        self.assertNotIn('還沒算進去', page)
        self.type_grams(app, G1=None, G2=50)  # an emptied field
        self.assertIn('還沒算進去：白飯', self.page_text(app))

    def test_a_food_without_calorie_data_is_named_and_does_not_block_the_total(self):
        unknown = {'detection_id': 'G2', 'class_name': 'other', 'display_name': '仙草凍', 'components': [('other', 100)]}
        with patch('src.ui.grams_field.grams_field') as field_drawn:
            app = self.grams_app(unknown)
        drawn_keys = [c.args[0] for c in field_drawn.call_args_list]
        self.assertTrue(any(k.endswith('_G1') for k in drawn_keys))
        self.assertTrue(any('_G1_c0' in k for k in drawn_keys))
        self.assertFalse(any('_G2' in k for k in drawn_keys))  # a weight would not help G2
        self.assertIn('食材表裡還沒有，沒算進合計', self.page_text(app))
        self.type_grams(app, G1=150)
        page = self.page_text(app)
        for text in ('274<small>kcal</small>', '目前算到的熱量', '算不出熱量：仙草凍（食材表裡還沒有）。'):
            self.assertIn(text, page)
        self.assertNotIn('還沒算進去', page)

    def test_the_result_can_be_kept_as_a_picture(self):
        """The visitor's browser draws it, from the page's texts, the food boxes and where the card is."""
        from src.ui import result_image
        unknown = {'detection_id': 'G2', 'class_name': 'other', 'display_name': '仙草凍', 'components': [('other', 100)]}
        with patch('src.ui.result_image.save_button') as drawn:
            app = self.grams_app(unknown)
            drawn.assert_not_called()  # without a card or a weight there is no total yet
            self.type_grams(app, G1=150)
            data = json.loads(json.dumps(drawn.call_args.args[1]))  # as the browser gets it
            page = ' '.join(m.value for m in app.markdown)
            app.session_state['card_box'] = [[40, 20], [300, 60], [290, 220], [30, 180]]
            app.toggle(key='show_boxes').set_value(False).run()
            hidden = drawn.call_args.args[1]
        self.assertFalse(app.exception)
        self.assertEqual((data['head'], data['kcal'], data['weight']), ('目前算到的熱量', '274', '約 150 g'))
        dishes, nutrients = data['dishes'], data['nutrients']
        self.assertEqual([(d['number'], d['name'], d['note']) for d in dishes['rows']],
                         [(1, '白飯', '150 g'), (2, '仙草凍', '沒算進合計')])  # no advice on what to press
        # Protein, carbs and fat in grams, then the calories of the food, of the cooking and of both.
        self.assertEqual([d['cells'] for d in dishes['rows']], [['4.6', '61.5', '0.4', '274', '0', '274 kcal'], ['—'] * 6])
        self.assertEqual(dishes['sum']['cells'], dishes['rows'][0]['cells'])
        self.assertEqual([row['name'] for row in nutrients['rows']],
                         ['飽和脂肪', '糖', '膳食纖維', '鈉', '膽固醇', '鉀', '鈣', '鐵'])
        for row in nutrients['rows']:
            self.assertIn(f'<b>{row["cells"][-1]}</b>', page)  # the amounts of the page
            self.assertTrue(row['cells'][-1].startswith('≥ '), row)  # one dish has no values
        self.assertIn('≥', nutrients['note'])
        self.assertEqual([row['cells'][1] == '—' for row in nutrients['rows']],
                         [False, False, True, False, True, True, True, True])  # only fat, sugar and salt come with cooking
        for table in (dishes, nutrients):
            self.assertEqual({len(row['cells']) for row in table['rows']}, {len(table['columns'])})
        self.assertEqual((dishes['rows'][0]['box'], data['card']), ([240, 120, 480, 360], None))
        self.assertEqual(data['photo'], {'width': 640, 'height': 480})  # what the boxes are measured in
        self.assertEqual([d['box'] for d in hidden['dishes']['rows']], [None, None])  # names switched off on the page
        self.assertEqual(hidden['card'], [[40, 20], [300, 60], [290, 220], [30, 180]])  # painted over all the same
        for source, given in ((r'data\.(\w+)', data), (r'words\.(\w+)', data['words']), (r'\brow\.(\w+)', dishes['rows'][0])):
            self.assertEqual(set(re.findall(source, result_image.JS)) - set(given), set())  # nothing drawn 'undefined'

    def test_the_picture_adds_up_dish_by_dish(self):
        greens = {'detection_id': 'G2', 'class_name': 'other', 'display_name': '炒青菜',
                  'components': [('leafy_vegetable', 100)], 'cooking_method': 'stir_fried'}
        with patch('src.ui.result_image.save_button') as drawn:
            self.type_grams(self.grams_app(greens), G1=150, G2=120)
            data = drawn.call_args.args[1]
        rows, total = ([[Decimal(cell.removesuffix(' kcal')) for cell in row['cells']] for row in part]
                       for part in (data['dishes']['rows'], [data['dishes']['sum']]))
        self.assertGreater(rows[1][4], 0)  # the oil of the greens
        self.assertEqual([sum(column) for column in zip(*rows)], total[0])
        self.assertEqual([m['grams'] for m in data['macros']] + [data['kcal']], [str(n) for n in total[0][:3] + total[0][5:]])

    def test_a_meal_can_be_logged_in_the_visitors_browser(self):
        """The page hands over this meal's numbers and the texts; what is in the log stays in the browser."""
        from src.ui import history, meal_log, theme
        unknown = {'detection_id': 'G2', 'class_name': 'other', 'display_name': '仙草凍', 'components': [('other', 100)]}
        with patch('src.ui.meal_log.log_bar') as bar, patch('src.ui.history.history_view') as view:
            AppTest.from_file(str(Path(__file__).resolve().parents[1]/'src/ui/app.py'), default_timeout=10).run()
            view.assert_called_once()  # its button is on every page, from the first one on
            app = self.grams_app(unknown)
            bar.assert_not_called()  # without a card or a weight there is nothing to log yet
            self.type_grams(app, G1=150)
            data, log = (json.loads(json.dumps(drawn.call_args.args[1])) for drawn in (bar, view))  # as the browser gets it
        self.assertFalse(app.exception)
        nutrients = data['meal'].pop('nutrients')
        self.assertEqual(data['meal'], {'photo': str(app.session_state['input_key'][0])[:12], 'cooking': 0, 'dishes': [
            {'name': '白飯', 'grams': 150, 'kcal': 274, 'protein': 4.6, 'carb': 61.5, 'fat': 0.4},  # as on the page
            {'name': '仙草凍', 'grams': None, 'kcal': None, 'protein': None, 'carb': None, 'fat': None}]})
        self.assertEqual(set(log), {'lang', 'words', 'apart', 'links', 'macros', 'nutrients'})
        self.assertEqual(set(nutrients), {key for key, *_ in log['nutrients']})  # a day adds up every one it shows
        self.assertTrue(all(value >= 0 and partial for value, partial in nutrients.values()))  # one dish is not counted
        self.assertIn(['sodium_mg', '鈉', 'mg', 0], log['nutrients'])
        self.assertIn(['fat', '脂肪', theme.MACRO_COLORS['fat'], 9], log['macros'])
        self.assertEqual((log['apart'], log['links']), (False, {'home': '/?lang=zh-TW', 'apart': '/history?lang=zh-TW'}))
        self.assertIn('記下這餐', log['words']['empty'])  # an empty log says which button fills it
        self.assertEqual(log['words']['columns'],
                         ['日期', '時間', '菜名', '重量 (g)', 'kcal', '蛋白質 (g)', '醣類 (g)', '脂肪 (g)'])
        for script, words in ((meal_log.BAR_JS, data['words']), (history.JS, log['words'])):
            self.assertEqual(set(re.findall(r'words\.(\w+)', script)), set(words))  # nothing 'undefined', nothing for nothing
        kinds = re.search(r'const KINDS = \[(.+)\]', history.CALENDAR_JS)[1].replace("'", '').split(', ')
        self.assertEqual((list(log['words']['kinds']), list(log['words']['leads'])), (kinds, kinds))

    def test_a_logged_meal_keeps_the_page_it_had(self):
        """The parts of the result page go to the log as they are; the browser adds the photo, which it has already."""
        from src.ui import history, meal_log
        dish = {'detection_id': 'G2', 'class_name': 'visible_fried_egg', 'components': [('egg', 100)],
                'display_name': '<img src=x onerror=alert(1)>蛋'}  # Gemini's words: never HTML
        with patch('src.ui.meal_log.log_bar') as bar:
            app = self.grams_app(dish)
            app.session_state['card_box'], app.session_state['card_source'] = [20, 20, 180, 120], 'manual'
            self.type_grams(app, G1=150, G2=55)
            kept = json.loads(json.dumps(bar.call_args.args[1]['page']))
            self.type_grams(app, G1=160)
            changed = bar.call_args.args[1]['page']
        self.assertFalse(app.exception)
        self.assertEqual(set(kept), {'summary', 'photos', 'dishes', 'nutrition', 'notes'})
        page = self.page_text(app)
        for part in ('summary', 'nutrition'):
            self.assertIn(changed[part], page)  # the very same
            self.assertNotEqual(changed[part], kept[part])  # and it follows a weight changed later
        self.assertIn('<b>150 g</b>', kept['dishes'])
        self.assertIn('<b>160 g</b>', changed['dishes'])
        self.assertIn('衛福部', kept['notes'])  # where the numbers come from, and nothing on the model
        self.assertEqual(kept['notes'].count('<div>'), 1)
        photo, = kept['photos']
        self.assertEqual((photo['where'], photo['width'], photo['height'], len(photo['card'])), ('fc_plate', 640, 480, 4))
        self.assertEqual([item['name'] for item in photo['items']], ['白飯', dish['display_name']])  # drawn as text
        whole = json.dumps([kept[part] for part in ('summary', 'dishes', 'nutrition', 'notes')] + [photo['head'], photo['foot']])
        self.assertNotIn('<img', whole)
        self.assertIn('&lt;img', whole)
        self.assertNotIn('base64', json.dumps(kept))  # no second copy of the photo is sent
        self.assertLessEqual({'where', 'head', 'foot', 'card', 'card_name'}, set(photo))
        for script, fields in ((meal_log.BAR_JS, photo), (history.JS, {**photo, 'url': ''})):
            self.assertLessEqual(set(re.findall(r'\bphoto\.(\w+)', script)), set(fields))

    def test_the_title_leads_back_to_the_first_page(self):
        app = self.photo_app()
        self.assertEqual([b.label for b in app.button if b.key == 'go_home'], ['FoodCal AI 餐點熱量估算'])  # photo chosen
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app).run()
        self.assertTrue(self.page_text(app).count('fc-hero'))
        app.button(key='go_home').click().run()
        self.assertFalse(app.exception)
        self.assertNotIn('result', app.session_state)
        self.assertNotIn('photo', app.session_state)
        self.assertEqual(len(app.file_uploader), 1)  # the upload step again
        self.assertFalse([b for b in app.button if b.key == 'go_home'])  # it is the first page already
        self.assertTrue(app.session_state['gemini_consent'])  # as after "change photo"

    def test_the_log_opens_from_the_title_row_at_every_step(self):
        """The button is level with the title, and always in the same place: an open log would close if it moved when the
        page behind it goes on."""

        def places(node, path=()):
            for index, child in getattr(node, 'children', {}).items():
                if getattr(child, 'value', None) == 'the log':
                    yield (*path, index)
                yield from places(child, (*path, index))

        import streamlit as st
        with patch('src.ui.history.history_view', side_effect=lambda key, data: st.text('the log')):
            app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/'src/ui/app.py'), default_timeout=10).run()
            first = list(places(app.main))
            app = self.photo_app()
            second = list(places(app.main))
            app.checkbox(key='gemini_consent').check().run()
            result = list(places(self.recognised(app).run().main))
        self.assertEqual(len(first), 1)
        self.assertEqual((second, result), (first, first))

    def test_the_title_is_a_link_while_an_analysis_runs(self):
        """Streamlit answers a button only when the running analysis is over; a link works at once."""
        from src.ui import app as page
        with patch.object(page.st, 'session_state', {'going_start': True, 'lang': 'en'}), \
                patch.object(page.st, 'button') as button, patch.object(page.st, 'markdown') as drawn:
            page.set_language('en')
            try:
                page.page_title(self.fail, log_button=False)
            finally:
                page.set_language('zh-TW')
        button.assert_not_called()
        self.assertIn('<a href="/?lang=en" target="_self">FoodCal AI', drawn.call_args.args[0])

    def test_the_log_has_a_page_of_its_own(self):
        """/history, opened directly: Streamlit takes the address from the file's name."""
        page = Path(__file__).resolve().parents[1]/'src/ui/pages/history.py'
        with patch('src.ui.app.history_view') as view:
            app = AppTest.from_file(str(page), default_timeout=10)
            app.query_params['lang'] = 'en'
            app.run()
            self.assertFalse(app.exception)
            view.assert_called_once()  # the log itself, without the button for the window
            log = json.loads(json.dumps(view.call_args.args[1]))
            self.assertEqual((log['apart'], log['lang'], log['links']['home']), (True, 'en', '/?lang=en'))
            app.selectbox(key='lang').set_value('ja').run()
            self.assertEqual(view.call_args.args[1]['links'], {'home': '/?lang=ja', 'apart': '/history?lang=ja'})
        self.assertFalse(app.exception)
        self.assertFalse(app.file_uploader)
        app = AppTest.from_file(str(page.parents[1]/'app.py'), default_timeout=10).run()
        app.switch_page('pages/history.py').run()
        app.button(key='go_home').click().run()  # the title
        self.assertFalse(app.exception)
        self.assertEqual(len(app.file_uploader), 1)

    def test_grams_field_starts_from_the_estimate(self):
        with patch('src.ui.grams_field.grams_field') as field_drawn:
            app = self.photo_app()
            app.checkbox(key='gemini_consent').check().run()
            self.recognised(app).run()
        self.assertFalse(app.exception)
        estimate, words = field_drawn.call_args.args[1], field_drawn.call_args.kwargs
        self.assertGreater(estimate, 0)
        self.assertEqual((words['hint'], words['label'], words['less'], words['more']),
                         (f'約 {estimate}', '白飯 · 克', '減 10 克', '加 10 克'))

    def test_only_a_sensible_weight_is_taken_from_the_browser(self):
        from src.ui import grams_field
        for sent, kept in ((150, 150), (0, 0), (5000, 5000), (62.5, 62), (None, None), (-1, None), (5001, None),
                           (float('nan'), None), (float('inf'), None), ('150', None), (True, None), ([150], None)):
            with patch.object(grams_field.st, 'session_state', {'k': {'grams': sent}}):
                self.assertEqual(grams_field.typed_grams('k'), kept, sent)
        for state in ({}, {'k': None}, {'k': {}}):
            with patch.object(grams_field.st, 'session_state', state):
                self.assertIsNone(grams_field.typed_grams('k'))

    @staticmethod
    def corner_picker(app):
        """What the browser gets to draw the corner picker with."""
        return next(json.loads(e.proto.json) for e in app.get('bidi_component')
                    if e.proto.component_name == 'fc_corner_picker')

    def test_card_marked_by_its_four_corners(self):
        """The card picker begins where the card is known to be and takes four corners (any order, any angle) once they are
        confirmed; for a shape unlike a card it says so and stays."""
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app).run()
        remark = lambda: next(b for b in app.button if b.label == '重標卡片').click().run()
        remark()
        self.assertEqual(self.corner_picker(app)['known'], [[20, 20], [180, 20], [180, 120], [20, 120]])
        self.assertIsNone(self.corner_picker(app)['corners'])  # nothing is confirmed yet
        self.assertEqual(self.corner_picker(app)['labels']['ok'], '確定')
        self.assertNotIn('refused', self.corner_picker(app)['labels'])
        key = 'card_corners_' + str(app.session_state['input_key'][0])[:12]
        app.session_state[key] = {'corners': [[100, 100], [100, 140], [140, 140], [140, 100]]}  # a square
        app.run()
        self.assertEqual(app.session_state['plate_mode'], 'card')  # still picking
        self.assertIn('不像標準卡片', self.corner_picker(app)['labels']['refused'])
        self.assertEqual(app.session_state['card_box'], [20, 20, 180, 120])
        app.session_state[key] = {'corners': [[84, 100], [254, 235], [40, 235], [40, 100]]}  # one corner is elsewhere
        app.run()
        self.assertIn('不像標準卡片', self.corner_picker(app)['labels']['refused'])
        app.session_state[key] = {'corners': [[300, 60], [40, 20], [30, 180], [290, 220]]}  # a tilted card, clicked out of order
        app.run()
        self.assertFalse(app.exception)
        self.assertIsNone(app.session_state['plate_mode'])
        self.assertEqual(app.session_state['card_source'], 'manual')
        tilted = [[40.0, 20.0], [300.0, 60.0], [290.0, 220.0], [30.0, 180.0]]
        self.assertEqual(app.session_state['card_box'], tilted)
        remark()  # and confirmed as it is
        self.assertEqual((app.session_state['plate_mode'], self.corner_picker(app)['known']), ('card', tilted))
        app.session_state[key] = {'corners': tilted}
        app.run()
        self.assertEqual((app.session_state['plate_mode'], app.session_state['card_box']), (None, tilted))

    def test_card_overlay_syncs_with_manual_remark_toggle_side_views_and_languages(self):
        """Green frontend card cover follows auto/manual marks, stays on when labels hide, clears during re-mark,
        works on side photos, translates in all 6 languages, and leaves Gemini's grey API mask untouched."""
        from src.detection.gemini_vision import mask_card, seal_photo
        from src.ui import photo_labels
        from src.ui.i18n import LANGUAGES

        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)

        # 1. Initial display draws green overlay; turning off "顯示標示" hides dish boxes but keeps card covered.
        drawn = []
        with patch('src.ui.photo_labels.labelled_photo', side_effect=lambda *a, **k: drawn.append((a, k))):
            app.run()
            app.toggle(key='show_boxes').set_value(False).run()
        self.assertFalse(app.exception)
        self.assertEqual(drawn[0][1]['card'], [20, 20, 180, 120])
        self.assertEqual(drawn[0][1]['card_label'], '比例尺卡片')
        self.assertEqual(drawn[-1][0][2], [])  # dish labels hidden
        self.assertEqual(drawn[-1][1]['card'], [20, 20, 180, 120])  # card cover stays on for privacy

        # 2. Clicking "重標卡片" shows uncovered photo in corner_picker; completing 4 corners updates overlay immediately.
        next(b for b in app.button if b.label == '重標卡片').click().run()
        self.assertEqual(app.session_state['plate_mode'], 'card')
        picked_calls, after_remark = [], []
        with patch('src.ui.corner_picker.corner_picker', side_effect=lambda *a, **k: (picked_calls.append(a), None)[1]), \
                patch('src.ui.photo_labels.labelled_photo', side_effect=lambda *a, **k: after_remark.append((a, k))):
            app.run()
        self.assertFalse(app.exception)
        self.assertEqual(len(picked_calls), 1)
        self.assertEqual(picked_calls[0][0], app.session_state['preview']['shown'])  # original unmasked photo
        self.assertEqual(after_remark, [])  # green cover not shown while re-marking

        new_quad = [[40.0, 20.0], [300.0, 60.0], [290.0, 220.0], [30.0, 180.0]]
        tag = str(app.session_state['input_key'][0])[:12]
        app.session_state['card_corners_' + tag] = {'corners': [[300, 60], [40, 20], [30, 180], [290, 220]]}
        with patch('src.ui.photo_labels.labelled_photo', side_effect=lambda *a, **k: after_remark.append((a, k))):
            app.run()
        self.assertFalse(app.exception)
        self.assertIsNone(app.session_state['plate_mode'])
        self.assertEqual(after_remark[-1][1]['card'], new_quad)
        ov = photo_labels.label_data((640, 480), [], card=after_remark[-1][1]['card'],
                                     card_label=after_remark[-1][1]['card_label'])['card_overlay']
        self.assertEqual(ov['points'], new_quad)

        # 3. No card -> safely skipped without raising.
        no_card_calls = []
        app.session_state['card_box'], app.session_state['card_source'] = None, None
        with patch('src.ui.photo_labels.labelled_photo', side_effect=lambda *a, **k: no_card_calls.append((a, k))):
            app.run()
        self.assertFalse(app.exception)
        self.assertIsNone(no_card_calls[-1][1]['card'])
        self.assertNotIn('card_overlay', photo_labels.label_data((640, 480), [], card=no_card_calls[-1][1]['card']))

        # 4. All 6 languages pass their own localized card label.
        app.session_state['card_box'] = new_quad
        seen_labels = {}
        for code in LANGUAGES:
            calls = []
            with patch('src.ui.photo_labels.labelled_photo', side_effect=lambda *a, **k: calls.append((a, k))):
                app.selectbox(key='lang').set_value(code).run()
            self.assertFalse(app.exception, code)
            seen_labels[code] = calls[-1][1]['card_label']
        self.assertEqual(seen_labels, {'zh-TW': '比例尺卡片', 'en': 'Reference card', 'ja': '基準カード',
                                       'ko': '기준 카드', 'id': 'Kartu acuan', 'vi': 'Thẻ chuẩn'})

        # 5. Side photo carries its own detected card quad into side_labels (and skips safely when None).
        top, answer = self.plate_photos()
        side_calls = []
        with patch('src.ui.photo_labels.labelled_photo', side_effect=lambda *a, **k: side_calls.append((a, k))):
            self.analysed_side(self.HELD_UP, **top, **answer)
        side_drawn = [k for _, k in side_calls if k.get('key') == 'side_labels']
        self.assertTrue(side_drawn)
        self.assertEqual(side_drawn[-1]['card'], self.HELD_UP)
        self.assertEqual(side_drawn[-1]['card_label'], '比例尺卡片')

        # 6. Backend Gemini preprocessing still paints neutral grey (128, 128, 128) and strips EXIF metadata.
        photo = Image.new('RGB', (400, 300), (250, 240, 230))
        exif = Image.Exif()
        exif[0x010F] = 'TestCam'
        photo.info['exif'] = exif.tobytes()
        masked = mask_card(photo, [[50, 50], [200, 50], [200, 145], [50, 145]])
        self.assertEqual(masked.getpixel((120, 95)), (128, 128, 128))
        sealed = seal_photo(photo, [[50, 50], [200, 50], [200, 145], [50, 145]])
        with Image.open(BytesIO(sealed.jpeg)) as sent:
            self.assertEqual(len(sent.getexif()), 0)
            r, g, b = sent.getpixel((120, 95))
            self.assertTrue(abs(r - 128) <= 3 and abs(g - 128) <= 3 and abs(b - 128) <= 3, (r, g, b))

    def test_mixed_dish_ingredient_editing_state_and_two_way_sync(self):
        """Mixed dishes expand into editable ingredient rows; edits persist across reruns, toggles, and language switches."""
        hui_fan = {
            'detection_id': 'G1', 'class_name': 'other', 'display_name': '什錦燴飯', 'container': 'bowl',
            'bounding_box': {'x_min': 180, 'y_min': 100, 'x_max': 460, 'y_max': 380},
            'components': [('cooked_rice', 55), ('egg', 15), ('pork', 18), ('leafy_vegetable', 12)],
            'cooking_method': 'stir_fried',
        }
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        app.session_state['result'] = {**app.session_state['result'], 'items': [hui_fan]}
        app.run()
        self.assertFalse(app.exception)
        tag = str(app.session_state['input_key'][0])[:12]
        page = self.page_text(app)
        for text in ('什錦燴飯', '食材明細', '白飯', '蛋', '豬肉', '葉菜', '烹調／食譜推估'):
            self.assertIn(text, page)

        # Edit ingredient #1 (rice -> 180 g), then ingredient #2 (egg -> 75 g): ingredient #1 stays 180 g!
        app.session_state[f'ing_grams_{tag}_G1_c0'] = {'grams': 180, 'seq': 1}
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['dish_edits']['G1']['ing_grams']['c0'], 180)
        self.assertIn('已手動調整', self.page_text(app))

        app.session_state[f'ing_grams_{tag}_G1_c1'] = {'grams': 75, 'seq': 1}
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['dish_edits']['G1']['ing_grams']['c0'], 180)
        self.assertEqual(app.session_state['dish_edits']['G1']['ing_grams']['c1'], 75)

        # Toggle photo boxes and switch language: both edited ingredient weights remain intact.
        app.toggle(key='show_boxes').set_value(False).run()
        app.selectbox(key='lang').set_value('en').run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['dish_edits']['G1']['ing_grams']['c0'], 180)
        self.assertEqual(app.session_state['dish_edits']['G1']['ing_grams']['c1'], 75)
        self.assertIn('Ingredients', self.page_text(app))
        app.selectbox(key='lang').set_value('zh-TW').run()

        # Leaving the dish out for now and taking it back draws its fields anew: the edits are still there.
        app.checkbox(key=f'skip_{tag}_G1').check().run()
        app.checkbox(key=f'skip_{tag}_G1').uncheck().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['dish_edits']['G1']['ing_grams'], {'c0': 180, 'c1': 75})

        # Emptying one field in the browser (its seq says so) gives that ingredient back to the estimate.
        app.session_state[f'ing_grams_{tag}_G1_c1'] = {'grams': None, 'seq': 2}
        app.run()
        self.assertEqual(app.session_state['dish_edits']['G1']['ing_grams'], {'c0': 180})

        # Edit dish total directly (300 g): all 4 ingredients scale proportionally to sum to 300.
        app.session_state[f'grams_{tag}_G1'] = {'grams': 300, 'seq': 1}
        app.run()
        self.assertFalse(app.exception)
        ing_map = app.session_state['dish_edits']['G1']['ing_grams']
        self.assertEqual(sum(ing_map[k] for k in ('c0', 'c1', 'c2', 'c3')), 300)

        # Remove ingredient c3 (leafy_vegetable), add an ingredient via "+ 新增食材", then reset back to estimate.
        next(b for b in app.button if b.key == f'ing_del_{tag}_G1_c3').click().run()
        self.assertIn('c3', app.session_state['dish_edits']['G1']['removed'])
        next(b for b in app.button if b.key == f'ing_open_add_{tag}_G1').click().run()
        next(b for b in app.button if b.key == f'ing_add_ok_{tag}_G1').click().run()
        self.assertEqual(len(app.session_state['dish_edits']['G1']['added']), 1)
        next(b for b in app.button if b.key == f'ing_reset_{tag}_G1').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['dish_edits']['G1']['ing_grams'], {})
        self.assertEqual(app.session_state['dish_edits']['G1']['removed'], set())
        self.assertEqual(app.session_state['dish_edits']['G1']['added'], [])
        self.assertIsNone(app.session_state['dish_edits']['G1']['total_override'])

    def test_photo_callout_subtitles_in_all_six_languages(self):
        """Outer photo callout pills carry concise localized ingredient subtitles in all 6 languages with 2-line bounds."""
        from src.ui import photo_labels
        from src.ui.i18n import LANGUAGES
        hui_fan = {
            'detection_id': 'G1', 'class_name': 'other', 'display_name': '什錦燴飯', 'container': 'bowl',
            'bounding_box': {'x_min': 180, 'y_min': 100, 'x_max': 460, 'y_max': 380},
            'components': [('cooked_rice', 55), ('egg', 15), ('pork', 18), ('leafy_vegetable', 12)],
            'cooking_method': 'stir_fried',
        }
        with patch('src.ui.photo_labels.labelled_photo') as drawn:
            app = self.photo_app()
            app.checkbox(key='gemini_consent').check().run()
            self.recognised(app)
            app.session_state['result'] = {**app.session_state['result'], 'items': [hui_fan]}
            for code in LANGUAGES:
                app.selectbox(key='lang').set_value(code).run()
                self.assertFalse(app.exception, code)
                shown_items = drawn.call_args.args[2]
                labels = photo_labels.label_items(shown_items, (640, 480))
                self.assertEqual(len(labels), 1, code)
                self.assertTrue(labels[0].get('subtitle'), f'missing subtitle for {code}')
                self.assertIn(' · ', labels[0]['subtitle'], code)
        # CSS & JS enforce max 2 lines total (1-line main + 1-line subtitle) and never overlap the photo.
        self.assertIn('.tag.has-sub .main', photo_labels.CSS)
        self.assertIn('.tag .sub', photo_labels.CSS)
        self.assertIn('text-overflow: ellipsis', photo_labels.CSS)
        self.assertIn('EDGE_X = 16', photo_labels.JS)
        self.assertNotIn('onPhoto', photo_labels.JS)

    def test_missing_card_points_to_the_button_under_the_photo(self):
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        app.session_state['card_box'], app.session_state['card_source'] = None, None
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(next(b for b in app.button if b.key == 'card_mode').label, '標記卡片')
        self.assertTrue(any('標記卡片' in w.value for w in app.warning))
        self.assertFalse(any('修正工具' in m.value for m in app.markdown))

    def test_a_dish_can_be_skipped_for_now_and_added_back(self):
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app).run()
        tag = str(app.session_state['input_key'][0])[:12]
        box = app.checkbox(key=f'skip_{tag}_G1')
        self.assertEqual(box.label, '暫時取消')
        box.check().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.checkbox(key=f'skip_{tag}_G1').label, '已暫時取消「白飯」（把勾拿掉就加回來）')
        self.assertFalse(any('class="fc-hero-kcal fc-kcal"' in m.value for m in app.markdown))  # no dish left to count
        # The panel says why and how to add a dish, not "after recognition" or "mark the card".
        self.assertTrue(any('class="fc-empty"' in m.value and '沒有要算的食物' in m.value and '加菜' in m.value
                            for m in app.markdown))
        app.checkbox(key=f'skip_{tag}_G1').uncheck().run()
        self.assertEqual(app.checkbox(key=f'skip_{tag}_G1').label, '暫時取消')
        self.assertTrue(any('class="fc-hero-kcal fc-kcal"' in m.value for m in app.markdown))

    def test_no_food_found_says_so_even_without_a_card(self):
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        app.session_state['result'] = {**app.session_state['result'], 'items': [], 'dishes': []}
        app.session_state['card_box'], app.session_state['card_source'] = None, None
        app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any('class="fc-dish"' in m.value and '沒有找到食物' in m.value for m in app.markdown))
        self.assertTrue(any('class="fc-empty"' in m.value and '沒有要算的食物' in m.value for m in app.markdown))
        self.assertFalse(any('class="fc-empty"' in m.value and '還沒有學生證' in m.value for m in app.markdown))

    def test_ingredients_show_only_name_and_weight_without_recipe_box(self):
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        dish = {'id': 'D1', 'names': {'zh-TW': '照燒雞腿飯', 'en': 'Teriyaki chicken rice'}, 'display_name': '照燒雞腿飯',
                'recipe': '雞腿肉煎過後用醬油、味醂、糖收汁。'}
        result = app.session_state['result']
        rice = {**result['items'][0], 'dish': dish}
        chicken = {'detection_id': 'G2', 'class_name': 'teriyaki_chicken', 'display_name': '照燒雞',
                   'names': {'zh-TW': '照燒雞', 'en': 'Teriyaki chicken'}, 'container': 'plate', 'dish': dish,
                   'components': [('chicken', 100)], 'cooking_method': 'sweet_sauce', 'shape': 'flat',
                   'bounding_box': {'x_min': 100, 'y_min': 100, 'x_max': 220, 'y_max': 200}}
        app.session_state['result'] = {**result, 'items': [rice, chicken], 'dishes': [dish]}
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(any('class="fc-recipes"' in m.value for m in app.markdown))
        self.assertFalse(any('屬於照燒雞腿飯' in m.value or '看不到的油、糖約' in m.value for m in app.markdown))
        self.assertTrue(any('class="fc-name">照燒雞<' in m.value and 'g</div>' in m.value for m in app.markdown))
        self.assertTrue(any('class="fc-name">白飯<' in m.value and 'g</div>' in m.value for m in app.markdown))
        app.selectbox(key='lang').set_value('en').run()
        self.assertTrue(any('class="fc-name">Teriyaki chicken<' in m.value and 'g</div>' in m.value
                            for m in app.markdown))
        self.assertFalse(any('part of Teriyaki chicken rice' in m.value for m in app.markdown))

    def test_how_the_photo_was_read_is_only_for_the_team(self):
        """The model, its tokens, the key and how the card was found mean nothing to a diner, nor does Gemini's note."""
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        app.session_state['result'] = {**app.session_state['result'], 'notes': 'The photo shows only plain white rice.'}
        page = self.page_text(app.run())
        self.assertFalse(app.exception)
        for text in ('test-model', 'tokens', '共用金鑰', '粗估區間', 'The photo shows only'):
            self.assertNotIn(text, page)
        self.assertRegex(self.team_text(app), r'<div>比例尺卡片：已手動標記。模型 test-model · 1 秒 · .* tokens（共用金鑰的免費額度）</div>')

    def test_a_wrongly_named_food_is_corrected_in_its_own_box(self):
        """Skip the wrong food, add the right ingredient with its cooking method, reusing the skipped food's box."""
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app).run()
        tag = str(app.session_state['input_key'][0])[:12]
        app.checkbox(key=f'skip_{tag}_G1').check().run()  # Gemini called it rice
        next(b for b in app.button if b.label == '加菜').click().run()
        lang = 'zh-TW'
        self.assertEqual(app.radio(key=f'manual_kind_{tag}_{lang}').value, 'ingredient')
        app.selectbox(key=f'manual_ingredient_{tag}_{lang}').set_value('tofu').run()
        app.selectbox(key=f'manual_method_{tag}_{lang}').set_value('braised').run()
        app.radio(key=f'manual_look_{tag}_{lang}').set_value('flat').run()
        source = app.radio(key=f'manual_box_source_{tag}_{lang}')
        self.assertEqual(source.options, ['自己在照片上框', '沿用「白飯」的框'])
        source.set_value('G1').run()
        self.assertFalse(app.exception)
        add = next(b for b in app.button if b.label == '加入')
        self.assertFalse(add.disabled)  # the reused box is enough
        add.click().run()
        self.assertFalse(app.exception)
        [added] = app.session_state['manual_items']
        self.assertEqual({k: added[k] for k in ('detection_id', 'ingredient', 'components', 'cooking_method', 'shape',
                                                 'container')},
                         {'detection_id': 'M1', 'ingredient': 'tofu', 'components': [('tofu', 100)],
                          'cooking_method': 'braised', 'shape': 'flat', 'container': 'plate'})
        self.assertEqual(added['bounding_box'], {'x_min': 240, 'y_min': 120, 'x_max': 480, 'y_max': 360})
        self.assertIsNone(app.session_state['plate_mode'])
        tofu = INGREDIENTS['tofu'][0]
        self.assertTrue(any(f'class="fc-name">{tofu}（手動加入）<' in m.value and 'g</div>' in m.value
                            for m in app.markdown))
        self.assertTrue(any('class="fc-hero-kcal fc-kcal"' in m.value for m in app.markdown))  # counted with the card's scale
        app.selectbox(key='lang').set_value('en').run()  # the hand-added name follows the language
        self.assertTrue(any('class="fc-name">Tofu' in m.value and 'g</div>' in m.value for m in app.markdown))

    def test_a_whole_dish_can_still_be_added_by_hand(self):
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app).run()
        tag = str(app.session_state['input_key'][0])[:12]
        next(b for b in app.button if b.label == '加菜').click().run()
        app.radio(key=f'manual_kind_{tag}_zh-TW').set_value('dish').run()
        self.assertFalse(app.exception)
        self.assertTrue(any(s.label == '哪一道菜' for s in app.selectbox))
        self.assertFalse(any(r.key == f'manual_box_source_{tag}_zh-TW' for r in app.radio))  # nothing skipped to reuse

    def test_hand_added_dish_has_its_own_remove_button(self):
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        app.session_state['manual_items'] = [{'detection_id': 'M1', 'class_name': 'beef_noodles',
                                              'bounding_box': {'x_min': 40, 'y_min': 300, 'x_max': 200, 'y_max': 460}}]
        app.run()
        self.assertTrue(any('（手動加入）' in m.value for m in app.markdown))
        next(b for b in app.button if b.label == '移除').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['manual_items'], [])

    def test_raw_answer_only_with_dev_in_the_address(self):
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app).run()
        self.assertFalse(app.json)
        app.query_params['dev'] = '1'
        app.run()
        self.assertTrue(app.json)

    # ---- The visitor's own Gemini API key ---------------------------------------------------------------------

    FOUND = {'model': 'test-model', 'latency_s': 1, 'usage': {}, 'notes': '',
             'items': [{'detection_id': 'G1', 'class_name': 'cooked_rice_region', 'display_name': '白飯',
                        'container': 'plate', 'components': [('cooked_rice', 100)], 'cooking_method': 'none',
                        'bounding_box': {'x_min': 240, 'y_min': 120, 'x_max': 480, 'y_max': 360}}]}

    def key_app(self, shared=None):
        """The chosen-photo page with no GEMINI_API_KEY in the environment and, optionally, a shared key.

        The secret is always set, '' meaning none: AppTest reads the real .streamlit/secrets.toml when it has no
        secrets of its own, and a developer's computer may have a key there.
        """
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/'src/ui/app.py'), default_timeout=10)
        app.session_state['photo'] = {'raw': image_bytes(), 'name': 'lunch.png', 'source': 'upload'}
        app.secrets['GEMINI_API_KEY'] = shared or ''
        return app.run()

    @staticmethod
    def start_button(app):
        return next(b for b in app.button if b.label == '開始辨識 →')

    def recognise_with(self, app, **gemini):
        """Click start with Gemini and the card finder mocked; returns the gemini_clients mock."""
        shared_gemini_clients.cache_clear()
        with patch('src.detection.gemini_vision.recognize_foods_gemini', **gemini), \
                patch('src.detection.gemini_vision.gemini_clients', return_value=[]) as clients, \
                patch('src.portion.card_locator.load_card_reference', return_value=None), \
                patch('src.portion.card_locator.load_card_designs', return_value=[]):
            self.start_button(app).click().run()
        return clients

    def test_google_package_loads_while_the_first_visitor_chooses_a_photo(self):
        import streamlit
        from streamlit.testing.v1 import AppTest
        streamlit.cache_resource.clear()
        self.addCleanup(streamlit.cache_resource.clear)
        page = str(Path(__file__).resolve().parents[1]/'src/ui/app.py')
        with patch('threading.Timer') as timer:
            for _ in range(2):  # two visitors
                self.assertFalse(AppTest.from_file(page, default_timeout=10).run().exception)
        self.assertEqual([call.args[1:] for call in timer.call_args_list], [(import_module, ['google.genai'])])

    def test_start_runs_once_per_press(self):
        """The button is off while Gemini works; the press must not linger and start another request later."""
        from src.detection.claude_vision import RecognitionError
        with patch.dict(os.environ, {'GEMINI_API_KEY': ''}):
            app = self.key_app(shared='shared-key')
            app.checkbox(key='gemini_consent').check().run()
            with patch('src.detection.gemini_vision.recognize_foods_gemini',
                       side_effect=RecognitionError('gemini_service_error')) as ask, \
                    patch('src.detection.gemini_vision.gemini_clients', return_value=[]), \
                    patch('src.portion.card_locator.load_card_designs', return_value=[]), \
                    patch('src.portion.card_locator.load_card_reference', return_value=None):
                self.start_button(app).click().run()
                self.assertEqual(ask.call_count, 1)
                self.assertFalse(self.start_button(app).disabled)  # free again after the error
                app.run()
                self.assertEqual(ask.call_count, 1)
                self.start_button(app).click().run()
                self.assertEqual(ask.call_count, 2)
        self.assertFalse(app.exception)

    def test_card_features_stand_in_for_missing_pictures(self):
        """The public site has no picture of the card; it finds the card with the features file."""
        with patch.dict(os.environ, {'GEMINI_API_KEY': ''}):
            app = self.key_app(shared='shared-key')
            app.checkbox(key='gemini_consent').check().run()
            quad = [[20, 20], [180, 20], [180, 121], [20, 121]]
            with patch('src.portion.card_locator.load_card_designs', return_value=[]), \
                    patch('src.portion.card_locator.load_card_features', return_value=['features']) as load, \
                    patch('src.portion.card_locator.find_card', return_value={'quad': quad, 'method': 'card_back'}) as find:
                self.recognise_with(app, return_value={'items': [], 'model': 'm', 'latency_s': 1, 'usage': {}})
        self.assertFalse(app.exception)
        self.assertTrue(load.call_args.args[0].is_file())  # it comes with the code
        self.assertEqual(find.call_args.args[2], ['features'])
        self.assertEqual(app.session_state['card_box'], quad)

    def test_an_unreadable_card_file_is_for_the_log_and_the_team_not_for_a_diner(self):
        from src.ui import app as page
        broken = ValueError('card_features_invalid: card_features.txt, 12 bytes, JSONDecodeError: cut off')
        with patch.object(page, 'load_card_reference', return_value=None), \
                patch.object(page, 'load_card_designs', side_effect=PermissionError(13, 'Permission denied')), \
                patch.object(page, 'load_card_features', side_effect=broken), \
                patch.object(page.st, 'warning') as shown, self.assertLogs('foodcal', 'WARNING') as log:
            self.assertEqual(page.card_references(), (None, []))
        shown.assert_not_called()
        self.assertIn('Permission denied', log.output[0])
        self.assertIn('12 bytes', log.output[1])
        with patch('src.portion.card_locator.load_card_reference', return_value=None), \
                patch('src.portion.card_locator.load_card_designs', return_value=[]), \
                patch('src.portion.card_locator.load_card_features', side_effect=lambda path: (_ for _ in ()).throw(broken)):
            app = self.app()
            self.assertNotIn('12 bytes', str([c.value for c in app.caption]))
            app.query_params['dev'] = '1'
            app.run()  # before any photo, so the team sees at once whether the server has the file
        self.assertFalse(app.exception)
        self.assertTrue(any('讀不到' in c.value and '12 bytes' in c.value for c in app.caption))

    def test_own_key_is_optional_beside_a_shared_key_and_used_first(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': ''}):
            app = self.key_app(shared='shared-key')
            box = app.text_input(key='own_api_key')
            self.assertEqual(box.label, '自己的 Gemini API 金鑰（選填）')
            self.assertFalse(app.expander)  # in view, not folded away
            app.checkbox(key='gemini_consent').check().run()
            self.assertFalse(self.start_button(app).disabled)  # the shared key is enough
            box.input('  AIzaOwnKey_123-x  ').run()  # pasted with stray spaces around it
            self.assertTrue(any('用你的金鑰' in c.value for c in app.caption))
            clients = self.recognise_with(app, return_value=self.FOUND)
            self.assertFalse(app.exception)
            clients.assert_called_once_with('AIzaOwnKey_123-x')
            self.assertEqual(shared_gemini_clients.cache_info().currsize, 0)  # a visitor's own key is not kept
            self.assertEqual(app.session_state['result']['key_source'], 'own')
            app.run()  # the key box is gone after recognition; the key stays for the side photo
            self.assertEqual(app.session_state['own_api_key'].strip(), 'AIzaOwnKey_123-x')
            app.query_params['dev'] = '1'
            app.run()
            self.assertIn('（你的金鑰）', self.page_text(app))
            self.assertTrue(app.json)
            shown = ' '.join(str(j.value) for j in app.json) + ' '.join(str(v) for v in app.query_params.values())
            self.assertNotIn('AIzaOwnKey', shown)  # never in the raw answer or the address

    def test_shared_key_is_used_when_no_own_key_is_typed(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': ''}):
            app = self.key_app(shared='shared-key')
            app.checkbox(key='gemini_consent').check().run()
            clients = self.recognise_with(app, return_value=self.FOUND)
        clients.assert_called_once_with('shared-key')
        self.assertEqual(app.session_state['result']['key_source'], 'shared')

    def test_without_a_shared_key_the_own_key_is_required(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': ''}):
            app = self.key_app()
            self.assertFalse(app.exception)
            self.assertEqual(app.text_input(key='own_api_key').label, '你的 Gemini API 金鑰')
            app.checkbox(key='gemini_consent').check().run()
            self.assertTrue(self.start_button(app).disabled)
            self.assertTrue(any('先在上面貼上' in c.value for c in app.caption))
            app.text_input(key='own_api_key').input('AIzaOwnKey').run()
            self.assertFalse(self.start_button(app).disabled)
            self.assertFalse(any('先在上面貼上' in c.value for c in app.caption))

    def test_upload_step_says_the_key_goes_in_the_next_step(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': ''}):
            app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/'src/ui/app.py'), default_timeout=10)
            app.secrets['GEMINI_API_KEY'] = ''  # not the real secrets.toml (see key_app)
            app.run()
            self.assertTrue(any('下一步貼上你自己的金鑰' in i.value for i in app.info))
            app.secrets['GEMINI_API_KEY'] = 'shared-key'
            app.run()
            self.assertFalse(any('金鑰' in i.value for i in app.info))

    def test_malformed_own_key_never_falls_back_to_the_shared_key(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': ''}):
            app = self.key_app(shared='shared-key')
            app.checkbox(key='gemini_consent').check().run()
            app.text_input(key='own_api_key').input('AIza my key').run()
        self.assertTrue(any('不像 API 金鑰' in w.value for w in app.warning))
        self.assertTrue(self.start_button(app).disabled)

    def test_key_errors_are_worded_for_whose_key_failed(self):
        from src.detection.claude_vision import RecognitionError
        with patch.dict(os.environ, {'GEMINI_API_KEY': ''}):
            app = self.key_app(shared='shared-key')
            app.checkbox(key='gemini_consent').check().run()
            app.text_input(key='own_api_key').input('AIzaOwnKey').run()
            self.recognise_with(app, side_effect=RecognitionError('gemini_key_invalid'))
            self.assertEqual(app.session_state['gemini_error'], 'gemini_key_invalid_own')
            self.assertTrue(any('重新貼上' in e.value for e in app.error))
            self.assertNotIn('result', app.session_state)
            app.text_input(key='own_api_key').input('').run()  # back to the shared key
            self.recognise_with(app, side_effect=RecognitionError('gemini_quota_exceeded'))
            self.assertEqual(app.session_state['gemini_error'], 'gemini_quota_exceeded')
            self.assertTrue(any('自己的 Gemini API 金鑰' in e.value for e in app.error))  # points to the own key

    def test_own_key_survives_a_language_switch_and_a_new_photo(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': ''}):
            app = self.key_app()
            app.text_input(key='own_api_key').input('AIzaOwnKey').run()
            app.selectbox(key='lang').set_value('ja').run()
            self.assertEqual(app.text_input(key='own_api_key').label, 'あなたの Gemini API キー')
            self.assertEqual(app.text_input(key='own_api_key').value, 'AIzaOwnKey')
            next(b for b in app.button if b.key == 'change_photo_start').click().run()
            self.assertEqual(app.session_state['own_api_key'], 'AIzaOwnKey')  # kept for the next photo
            self.assertFalse(any('金鑰' in i.value or 'キー' in i.value for i in app.info))


@unittest.skipIf(AppTest is None, 'Optional UI environment: install requirements-ui.txt')
class OwnKeyHelperTests(unittest.TestCase):
    def test_well_formed_key(self):
        from src.ui.app import well_formed_key
        self.assertTrue(well_formed_key('AIzaSyA-1_b2'))
        for bad in ('', 'AIza key', 'AIza\tkey', '金鑰', 'AIza\x00'):
            self.assertFalse(well_formed_key(bad), repr(bad))

    def test_parse_keys_handles_lists_delimiters_and_deduplication(self):
        from src.ui.app import parse_keys
        self.assertEqual(parse_keys(None), ())
        self.assertEqual(parse_keys('  '), ())
        self.assertEqual(parse_keys('key1, key2\nkey3;key1'), ('key1', 'key2', 'key3'))
        self.assertEqual(parse_keys([' key1 ', 'key2, key3', 'key2', '']), ('key1', 'key2', 'key3'))

    def test_multiple_shared_keys_in_secrets_are_passed_and_rotated(self):
        from src.ui import app as page
        shared_gemini_clients.cache_clear()
        self.addCleanup(shared_gemini_clients.cache_clear)
        with patch.dict(os.environ, {'GEMINI_API_KEY': '', 'GEMINI_API_KEYS': ''}):
            app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/'src/ui/app.py'), default_timeout=10)
            app.session_state['photo'] = {'raw': image_bytes(), 'name': 'lunch.png', 'source': 'upload'}
            app.secrets['GEMINI_API_KEY'] = ''
            app.secrets['GEMINI_API_KEYS'] = ['shared-key-1', 'shared-key-2', 'shared-key-3']
            app.run()
            app.checkbox(key='gemini_consent').check().run()
            seen_orders = []

            def fake_recognize(_photo, *, clients, **_kwargs):
                seen_orders.append([label for label, _ in clients])
                return {'model': 'test-model', 'latency_s': 1, 'usage': {}, 'notes': '', 'items': []}

            with patch('src.detection.gemini_vision.recognize_foods_gemini', side_effect=fake_recognize), \
                    patch('src.detection.gemini_vision.gemini_clients', side_effect=lambda k: [('gemini_api', k)]), \
                    patch('src.portion.card_locator.load_card_reference', return_value=None), \
                    patch('src.portion.card_locator.load_card_designs', return_value=[]):
                next(b for b in app.button if b.label == '開始辨識 →').click().run()
            self.assertFalse(app.exception)
            self.assertEqual(len(seen_orders), 1)
            self.assertEqual(set(seen_orders[0]), {'gemini_api', 'gemini_api_2', 'gemini_api_3'})
            # Calling clients_for repeatedly rotates the starting key across the pool.
            with patch.object(page, 'own_key', return_value=''), \
                    patch('src.detection.gemini_vision.gemini_clients', side_effect=lambda k: [('gemini_api', k)]):
                shared_gemini_clients.cache_clear()
                first_turn = [k for _, k in page.clients_for(('k1', 'k2', 'k3'))]
                second_turn = [k for _, k in page.clients_for(('k1', 'k2', 'k3'))]
                third_turn = [k for _, k in page.clients_for(('k1', 'k2', 'k3'))]
            self.assertEqual({first_turn[0], second_turn[0], third_turn[0]}, {'k1', 'k2', 'k3'})
            self.assertEqual(set(first_turn), {'k1', 'k2', 'k3'})


if __name__ == '__main__':
    unittest.main()
