"""What sees a chosen photo through the upload box when the connection drops. Its rules run in node; the page's own part
runs in Streamlit's test session, where a new session gets a photo with its very first run."""
import json
import re
import shutil
import subprocess
import tomllib
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.ui import photo_box
from src.ui.i18n import LANGUAGES, set_language

ROOT = Path(__file__).resolve().parents[1]


class PlanTests(unittest.TestCase):
    """plan(photo, what the page shows, ms since it changed, ms since the server was last asked)."""

    def plan(self, *cases):
        script = f'{photo_box.PLAN_JS}\nconsole.log(JSON.stringify({json.dumps(cases)}.map((one) => plan(...one))));'
        done = subprocess.run(['node', '--input-type=module', '-'], input=script, capture_output=True, text=True,
                              encoding='utf-8', timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def seen(self, row='', *, linked=True, busy=False):
        return {'linked': linked, 'row': row, 'busy': busy}

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_a_photo_on_its_way_is_left_alone(self):
        photo = {'tries': 1, 'lost': False}
        self.assertEqual(self.plan([photo, self.seen(), 300, 300], [photo, self.seen('sending'), 300, 700],
                                   [photo, self.seen('there', busy=True), 300, 900]), ['sending', 'sending', 'opening'])
        # A slow network, or a server that opens one photo after the other: starting over would only make it longer.
        self.assertEqual(self.plan([{'tries': 1, 'lost': True}, self.seen('sending'), 600_000, 600_000],
                                   [photo, self.seen('there', busy=True), 60_000, 5_000]), ['sending', 'opening'])

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_what_got_lost_is_sent_again(self):
        photo, cut = {'tries': 1, 'lost': False}, {'tries': 1, 'lost': True}
        self.assertEqual(self.plan([photo, self.seen(linked=False), 0, 0], [cut, self.seen(linked=False), 99_000, 99_000]),
                         ['offline', 'offline'])                                         # no use before it is back
        self.assertEqual(self.plan([cut, self.seen(), 0, 0]), ['send'])                  # chosen while it was gone
        self.assertEqual(self.plan([photo, self.seen(), 12_500, 12_500]), ['send'])      # nobody said where to send it
        self.assertEqual(self.plan([photo, self.seen('there'), 1_000, 9], [photo, self.seen('there'), 2_500, 9]),
                         ['opening', 'send'])                                            # a server that forgot the file
        self.assertEqual(self.plan([photo, self.seen('failed'), 500, 9], [photo, self.seen('failed'), 900, 9]),
                         ['again', 'send'])

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_it_asks_the_visitor_after_a_few_tries(self):
        last = {'tries': 4, 'lost': False}
        self.assertEqual(self.plan([last, self.seen('failed'), 0, 9], [last, self.seen('there'), 2_500, 9],
                                   [last, self.seen(), 12_500, 12_500]), ['failed'] * 3)
        self.assertEqual(self.plan([last, self.seen(), 500, 500], [last, self.seen('there', busy=True), 9_000, 500]),
                         ['sending', 'opening'])  # the last one may still get through
        self.assertEqual(self.plan([{'tries': 1, 'lost': False}, self.seen('there', busy=True), 13_000, 13_000]), ['ask'])

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_script_is_sound_and_leaves_the_sending_to_streamlit(self):
        done = subprocess.run(['node', '--check', '--input-type=module', '-'], input=photo_box.JS, capture_output=True,
                              text=True, encoding='utf-8', timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        for way in ('fetch(', 'XMLHttpRequest', 'sendBeacon', 'WebSocket', 'localStorage', 'indexedDB', 'FileReader'):
            self.assertNotIn(way, photo_box.JS)


class PhotoBoxTests(unittest.TestCase):
    def app(self):
        from streamlit.testing.v1 import AppTest
        return AppTest.from_file(str(ROOT / 'src/ui/app.py'), default_timeout=10)

    def photo(self):
        picture = BytesIO()
        Image.new('RGB', (64, 48), 'orange').save(picture, format='PNG')
        return picture.getvalue()

    def test_a_photo_that_comes_with_the_first_run_of_a_new_session_is_taken(self):
        """The server restarted, or the phone was away for long: the page is still there, and its photo arrives before
        this session has ever drawn the box. It used to stay in the box without a next step."""
        page = self.app().run()
        page.file_uploader[0].set_value(('lunch.png', self.photo(), 'image/png'))
        after = self.app()
        after._tree = page._tree  # what the browser still shows, and sends along
        after._run(page._tree.get_widget_states())
        self.assertFalse(after.exception)
        self.assertEqual(after.session_state['photo']['name'], 'lunch.png')
        self.assertNotIn('上傳餐點照片（手機可以直接拍照）', [box.label for box in after.file_uploader])

    def test_an_empty_file_gets_an_answer(self):
        """A photo that is still in the cloud can arrive with nothing in it."""
        app = self.app().run()
        app.file_uploader[0].set_value(('cloud.jpg', b'', 'image/jpeg')).run()
        self.assertFalse(app.exception)
        self.assertTrue(any('無法讀取這個檔案' in e.value for e in app.error), [e.value for e in app.error])

    def test_each_box_has_what_it_needs_in_every_language(self):
        import src.ui.app as ui
        used = set(re.findall(r'words\.(\w+)', photo_box.JS)) | {'sending', 'opening', 'offline', 'again', 'too_large'}
        try:
            for code in LANGUAGES:
                set_language(code)
                with patch.object(ui, 'watch_upload') as watch, patch.object(ui.st, 'file_uploader', return_value=None):
                    ui.photo_box('side', 'label', 'some_key', 2)
                key, data = watch.call_args.args
                self.assertEqual((key, data['kind'], data['turn'], data['limit']), ('watch_side', 'side', 2, 20 * 1024 * 1024))
                self.assertIn('{s}', data['words']['slow'])
                self.assertTrue(all(data['words'].values()), code)
                self.assertEqual(set(data['words']), used)
        finally:
            set_language('zh-TW')

    def test_only_our_own_pages_may_ask_whether_the_connection_is_alive(self):
        allowed = tomllib.loads((ROOT / '.streamlit/config.toml').read_text(encoding='utf-8'))['client']['allowedOrigins']
        self.assertIn('https://tyellow.me', allowed)
        for origin in allowed:
            self.assertRegex(origin, r'^(https://(tyellow\.me|nthu-foodcal-ai\.onrender\.com)|http://(localhost|127\.0\.0\.1):\*)$')


if __name__ == '__main__':
    unittest.main()
