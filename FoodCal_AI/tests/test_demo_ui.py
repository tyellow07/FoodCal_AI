"""Pure offline UI adapter tests; optional Streamlit AppTest in UI environment."""
import os
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from PIL import Image
from src.ui.adapter import analyze_upload, decode_upload, draw_predictions, fixture_demo, MAX_UPLOAD_BYTES
from src.pipeline.diagnostic_demo import DEFAULT_FIXTURES, run_demo
from src.portion.nutrition_model import INGREDIENTS


def image_bytes():
    buffer = BytesIO()
    Image.new('RGB', (640, 480), 'white').save(buffer, format='PNG')
    return buffer.getvalue()


class UIAdapterTests(unittest.TestCase):
    def test_fixture_matches_cli_and_no_model_load(self):
        with patch('src.detection.model._load_yolo') as load:
            result, image = fixture_demo()
            load.assert_not_called()
        self.assertEqual(result, run_demo())
        self.assertEqual(image.size, (640, 480))
        self.assertIsNone(result['photo_portion_grams'])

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

    def test_labelled_photo_is_drawn_at_display_size(self):
        from src.ui import adapter
        photo = Image.new('RGB', (2016, 1512), 'white')
        item = {'detection_id': 'G1', 'display_name': 'rice',
                'bounding_box': {'x_min': 200, 'y_min': 200, 'x_max': 1000, 'y_max': 1000}}
        drawn = adapter.draw_items(photo, [item])
        self.assertLess(drawn.height, 1.3 * adapter.DISPLAY_SIDE * 1512 / 2016)
        self.assertEqual(item['bounding_box']['x_max'], 1000)  # the caller's boxes stay in photo pixels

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

    def test_overlay_only_predictions_not_gt(self):
        result, image = fixture_demo()
        result['evaluation'] = {'gt': [{'box': [0, 0, 640, 480]}]}
        before = image.copy()
        rendered = draw_predictions(image, result)
        self.assertEqual(image.tobytes(), before.tobytes())
        self.assertEqual(rendered.getpixel((0, 0)), image.getpixel((0, 0)))
        self.assertNotEqual(rendered.tobytes(), image.tobytes())

    def test_overlay_rejects_wrong_coordinates(self):
        result, image = fixture_demo()
        with self.assertRaises(ValueError):
            draw_predictions(Image.new('RGB', (10, 10)), result)

    def test_overlapping_boxes_get_separate_labels(self):
        from PIL import ImageDraw, ImageFont
        from src.ui.adapter import label_layout
        result, image = fixture_demo()  # the two synthetic boxes overlap almost completely
        detections = result['detection_snapshot']['detections']
        layout = label_layout(ImageDraw.Draw(image.copy()), ImageFont.load_default(size=16), image.size, detections)
        (first_text, a), (second_text, b) = layout
        self.assertEqual((first_text, second_text), ('#1 cold_noodle 0.80', '#2 turkey_rice 0.80'))
        self.assertFalse(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3])
        self.assertTrue(all(0 <= r[1] and r[3] <= image.height for r in (a, b)))
        draw_predictions(image, result)  # still renders

    def test_label_has_dark_background_white_text_and_stays_at_top_edge(self):
        result, image = fixture_demo()
        result['detection_snapshot']['detections'] = result['detection_snapshot']['detections'][:1]
        result['detection_snapshot']['detections'][0]['bounding_box'].update(
            x_min=620, y_min=0, x_max=639, y_max=100)
        before = deepcopy(result)
        rendered = draw_predictions(Image.new('RGB', image.size, 'white'), result)
        self.assertEqual(result, before)
        self.assertEqual(rendered.getpixel((639, 0)), (23, 23, 23))
        self.assertTrue(any(rendered.getpixel((x, y)) != (23, 23, 23)
                            for x in range(500, 635) for y in range(4, 20)))

    def test_unknown_class_blocked_before_display(self):
        detector = Mock(classes_path=DEFAULT_FIXTURES/'classes.yaml')
        detection = run_demo()['detection_snapshot'];detection['detections'][0]['class_id'] = 99
        detector.detect_food.return_value = detection
        result, _ = analyze_upload(image_bytes(), enabled=True, detector_factory=lambda: detector)
        self.assertEqual(result['status'], 'blocked')
        self.assertIsNone(result['detection_snapshot'])

    def test_draw_handles_inverted_box_coordinates(self):
        from src.ui.adapter import draw_items
        result, image = fixture_demo()
        inverted = {'x_min': 300, 'y_min': 240, 'x_max': 120, 'y_max': 80}
        result['detection_snapshot']['detections'][0]['bounding_box'] = inverted
        draw_predictions(image, result, manual_items=[{'detection_id': 'M1', 'bounding_box': inverted}])
        draw_items(image, [{'detection_id': 'G1', 'display_name': '白飯', 'bounding_box': inverted}])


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
        self.assertTrue(any('平放比例尺卡片拍俯視照' in m.value and '選配 15–35° 側面照' in m.value
                            and '查看熱量與微調重量' in m.value for m in app.markdown))
        labels = [e.label for e in app.expander]
        self.assertEqual(labels, ['常見問題（FAQ）', '估算原則與隱私保護說明', '進階設定與體驗模式'])
        for q in ('一定要用學生證嗎？', '為什麼使用卡片而不是硬幣？', '卡片位置會影響熱量嗎？', '需要傳到電腦才能用嗎？'):
            self.assertTrue(any(q in m.value for m in app.markdown), q)

    def test_default_idle_no_model(self):
        with patch('src.detection.model._load_yolo') as load:
            app = self.app()
        self.assertFalse(app.exception)
        self.assertEqual(app.radio[0].value, 'upload')  # the real-photo flow is the default
        load.assert_not_called()
        self.assertNotIn('result', app.session_state)

    def test_fixture_click_renders_diagnostics(self):
        app = self.app()
        app.radio[0].set_value('demo').run()
        next(b for b in app.button if b.label == '顯示展示結果').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['result']['mode'], 'fixture_offline')
        self.assertTrue(app.warning)
        self.assertTrue(app.json)
        self.assertIn('各項目的份量狀態', [e.label for e in app.expander])
        self.assertIn('結果摘要', [s.value for s in app.subheader])
        self.assertTrue(any('熱量：目前無法估算熱量' in m.value for m in app.markdown))
        self.assertTrue(any('整道菜' in m.value for m in app.markdown))

    def test_switch_to_yolo_does_not_infer_and_clears_fixture(self):
        app = self.app()
        app.radio[0].set_value('demo').run()
        next(b for b in app.button if b.label == '顯示展示結果').click().run()
        with patch('src.detection.model._load_yolo') as load:
            app.radio[0].set_value('upload').run()
        self.assertFalse(app.exception)
        load.assert_not_called()
        self.assertNotIn('result', app.session_state)
        self.assertFalse(any(b.label == '開始辨識 →' for b in app.button))  # nothing to start before a photo
        self.assertTrue(any('KEY RULE' in m.value for m in app.markdown))
        self.assertTrue(any('class="fc-tips"' in m.value for m in app.markdown))  # the upload step with its photo tips

    def test_clear_discards_session_results(self):
        app = self.app()
        app.radio[0].set_value('demo').run()
        next(b for b in app.button if b.label == '顯示展示結果').click().run()
        next(b for b in app.button if b.label == '清除本次圖片與結果').click().run()
        self.assertFalse(app.exception)
        self.assertNotIn('result', app.session_state)

    def photo_app(self):
        """The page with a chosen photo, before recognition (the upload box is gone by then)."""
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/'src/ui/app.py'), default_timeout=10)
        app.session_state['mode'] = 'upload'
        app.session_state['photo'] = {'raw': image_bytes(), 'name': 'lunch.png', 'source': 'upload'}
        return app.run()

    @staticmethod
    def recognised(app):
        """Session state as a recognition of the chosen photo leaves it: one rice dish and a card box."""
        app.session_state['image'] = decode_upload(app.session_state['photo']['raw'])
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
        self.assertEqual([e.label for e in app.expander], ['辨識詳情', '資料來源與估算說明'])
        app.run()  # the consent checkbox is not drawn any more, but the answer stays for the side photo
        self.assertTrue(app.session_state['gemini_consent'])
        self.assertFalse(any(c.key == 'gemini_consent' for c in app.checkbox))

    def test_photos_are_kept_as_jpeg_bytes_and_drawn_once(self):
        """The public site shares 512 MB between all visitors: no decoded photo may stay in session state."""
        app = self.photo_app()
        self.assertEqual(sorted(app.session_state['preview']), ['image', 'shown'])
        self.assertTrue(all(isinstance(v, bytes) for v in app.session_state['preview'].values()))
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        app.session_state['image'] = app.session_state['preview']['image']  # as start_recognition leaves it
        app.run()
        self.assertFalse(app.exception)
        self.assertTrue(app.session_state['drawn']['top']['jpeg'].startswith(b'\xff\xd8\xff'))
        with patch('src.ui.adapter.draw_items', side_effect=AssertionError('drawn again')) as draw:
            app.run()
            self.assertFalse(app.exception)
            draw.assert_not_called()
            app.toggle(key='show_boxes').set_value(False).run()  # something on the picture changed
            self.assertTrue(app.exception)

    @staticmethod
    def side_box(app):
        return [u for u in app.file_uploader if u.label == '側面照（選填）']

    def test_side_photo_can_join_before_the_start_without_opening_anything(self):
        app = self.photo_app()
        self.assertFalse(app.expander)  # nothing a user needs is folded away
        self.assertEqual(len(self.side_box(app)), 1)
        self.assertTrue(any('15–35 度' in m.value for m in app.markdown))  # tucked cleanly in compact side tip
        self.side_box(app)[0].set_value(('side.png', image_bytes(), 'image/png')).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state['side_photo']['name'], 'side.png')
        self.assertFalse(self.side_box(app))  # the thumbnail replaces the upload box
        self.assertTrue(any('再看側面照' in c.value for c in app.caption))
        app.run()  # the upload box is gone; the photo stays
        self.assertEqual(app.session_state['side_photo']['name'], 'side.png')
        next(b for b in app.button if b.label == '移除側面照').click().run()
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
        self.assertTrue(any('側面照裡的比例尺卡片' in i.value for i in app.info))
        self.assertTrue(next(b for b in app.button if b.label == '用這四個角繼續 →').disabled)
        tag = str(app.session_state['input_key'][0])[:12]
        app.session_state['side_card_' + tag] = {'corners': [[60, 300], [420, 290], [470, 360], [20, 370]]}
        app.run()
        self.assertFalse(next(b for b in app.button if b.label == '用這四個角繼續 →').disabled)

    def test_tools_are_buttons_under_the_photo(self):
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app).run()
        self.assertEqual([e.label for e in app.expander], ['辨識詳情', '資料來源與估算說明'])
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

    def test_card_marked_by_its_four_corners(self):
        """The card picker takes four clicked corners (any order, any angle); a shape unlike a card is refused."""
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app).run()
        next(b for b in app.button if b.label == '重標卡片').click().run()
        key = 'card_corners_' + str(app.session_state['input_key'][0])[:12]
        app.session_state[key] = {'corners': [[100, 100], [100, 140], [140, 140], [140, 100]]}  # a square
        app.run()
        self.assertEqual(app.session_state['plate_mode'], 'card')  # still picking
        self.assertTrue(any('不像標準卡片' in w.value for w in app.warning))
        app.session_state[key] = {'corners': [[300, 60], [40, 20], [30, 180], [290, 220]]}  # a tilted card, clicked out of order
        app.run()
        self.assertFalse(app.exception)
        self.assertIsNone(app.session_state['plate_mode'])
        self.assertEqual(app.session_state['card_source'], 'manual')
        self.assertEqual(app.session_state['card_box'], [[40.0, 20.0], [300.0, 60.0], [290.0, 220.0], [30.0, 180.0]])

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

    def test_english_gemini_note_is_hidden_on_chinese_page(self):
        app = self.photo_app()
        app.checkbox(key='gemini_consent').check().run()
        self.recognised(app)
        app.session_state['result'] = {
            **app.session_state['result'],
            'notes': 'The photo shows only a serving of plain white rice on a plate, alongside a student ID card.',
        }
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(any('The photo shows only' in m.value for m in app.markdown))
        self.assertTrue(any('class="fc-detail-list"' in m.value for m in app.markdown))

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
        app.session_state['mode'] = 'upload'
        app.session_state['photo'] = {'raw': image_bytes(), 'name': 'lunch.png', 'source': 'upload'}
        app.secrets['GEMINI_API_KEY'] = shared or ''
        return app.run()

    @staticmethod
    def start_button(app):
        return next(b for b in app.button if b.label == '開始辨識 →')

    def recognise_with(self, app, **gemini):
        """Click start with Gemini and the card finder mocked; returns the gemini_clients mock."""
        with patch('src.detection.gemini_vision.recognize_foods_gemini', **gemini), \
                patch('src.detection.gemini_vision.gemini_clients', return_value=[]) as clients, \
                patch('src.portion.card_locator.load_card_reference', return_value=None), \
                patch('src.portion.card_locator.load_card_designs', return_value=[]):
            self.start_button(app).click().run()
        return clients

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
            self.assertEqual(app.session_state['result']['key_source'], 'own')
            self.assertTrue(any('（你的金鑰）' in m.value for m in app.markdown))  # inside bottom details expander
            app.run()  # the key box is gone after recognition; the key stays for the side photo
            self.assertEqual(app.session_state['own_api_key'].strip(), 'AIzaOwnKey_123-x')
            app.query_params['dev'] = '1'
            app.run()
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
        self.assertTrue(any('（共用金鑰的免費額度）' in m.value for m in app.markdown))  # inside bottom details expander

    def test_without_a_shared_key_the_own_key_is_required(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': ''}):
            app = self.key_app()
            self.assertFalse(app.exception)
            self.assertEqual(app.text_input(key='own_api_key').label, '你的 Gemini API 金鑰')
            app.checkbox(key='gemini_consent').check().run()
            self.assertTrue(self.start_button(app).disabled)
            self.assertTrue(any('先在上面貼上' in w.value for w in app.warning))
            app.text_input(key='own_api_key').input('AIzaOwnKey').run()
            self.assertFalse(self.start_button(app).disabled)
            self.assertFalse(any('先在上面貼上' in w.value for w in app.warning))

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

    def test_selection_box_rejects_empty_and_zero_area_selections(self):
        from src.ui.app import selection_box
        self.assertEqual(selection_box({'x': [10.4, 120.6], 'y': [20.2, 80.7]}, 640, 480), [10, 20, 121, 81])
        self.assertEqual(selection_box({'x': [-5, 700], 'y': [-2, 500]}, 640, 480), [0, 0, 640, 480])
        for bad in (None, {}, {'x': [], 'y': []}, {'x': [100.1, 100.4], 'y': [40, 90]},
                    {'x': [40, 90], 'y': [100.1, 100.4]}, {'x': [700, 800], 'y': [10, 50]}):
            self.assertIsNone(selection_box(bad, 640, 480), bad)


if __name__ == '__main__':
    unittest.main()
