"""Marking the card on a photo that can be enlarged. What each touch means runs in node: sequences of fingers, and where
the corners and the photo are afterwards. The frame on the screen is 320 x 240, the photo 1280 x 960: 4 photo pixels each."""
import json
import re
import shutil
import subprocess
import unittest
from unittest.mock import patch

from src.ui import corner_picker
from src.ui.i18n import LANGUAGES, set_language

CARD = [[40, 700], [254, 700], [254, 835], [40, 835]]


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TouchTests(unittest.TestCase):
    def after(self, steps, *, need=4, points=(), touch_screen=True):
        """The corners, the view and what is left to see after some steps in JavaScript. put(id, x, y), slide(id, x, y) and
        lift(id) are fingers on the screen, wait(ms) lets time pass; go() takes the view that a lifted finger asks for."""
        script = corner_picker.MARKING_JS + f'''
          const me = marking([1280, 960], {need}, {json.dumps(list(points))}, {json.dumps(touch_screen)});
          me.wide = 320;
          let now = 5000, fingers = 0, did = {{}};
          const all = [];
          const wait = (ms) => {{ now += ms; }};
          const put = (id, x, y) => {{ wait(16); me.down(id, [x, y], 24, !fingers, now); fingers += 1; }};
          const slide = (id, x, y) => {{ wait(16); me.move(id, [x, y]); }};
          const lift = (id) => {{ wait(16); did = me.up(id, now); fingers -= 1; all.push(did.changed ?? false); }};
          const lost = (id) => {{ me.lost(id); fingers -= 1; }};
          const go = () => {{ if (did.to) me.view = did.to; }};
          const tap = (x, y) => {{ put(1, x, y); lift(1); wait(400); }};
          const pinch = (a, b, x = 160, y = 120) => {{  // two fingers on a level line, from a to b apart
            put(1, x - a / 2, y); put(2, x + a / 2, y);
            for (let i = 1; i <= 10; i += 1) {{ const d = (a + (b - a) * i / 10) / 2; slide(1, x - d, y); slide(2, x + d, y); }}
            lift(2); lift(1);
          }};
          {steps}
          const round = (list) => list.map((v) => Math.round(v * 10) / 10);
          console.log(JSON.stringify({{ corners: me.points.map(round), view: round(me.view), zoom: round([1280 / me.view[2]])[0],
            looking: me.looking(), moving: me.moving, changed: all }}));'''
        done = subprocess.run(['node', '--input-type=module', '-'], input=script, capture_output=True, text=True,
                              encoding='utf-8', timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_on_a_touch_screen_the_card_is_tapped_first_which_enlarges_it(self):
        found = self.after('tap(37, 192);')  # the middle of the card
        self.assertEqual((found['corners'], found['looking']), ([], True))  # no corner; the page goes to the new view:
        found = self.after('tap(37, 192); go();')
        self.assertEqual((found['corners'], found['zoom'], found['looking']), ([], 2, False))
        self.assertEqual(found['view'], [0, 480, 640])  # the card is as near the middle as the photo's edges allow
        four = 'tap(20, 110); tap(127, 110); tap(127, 177.5); tap(20, 177.5);'  # its corners as they are seen now
        found = self.after('tap(37, 192); go();' + four)
        self.assertEqual((found['corners'], found['changed'][-4:]), (CARD, [True] * 4))
        found = self.after('tap(37, 192); go();' + four + 'go();')  # the last one brings the card closer
        self.assertEqual(found['view'], [0, 623.1, 385.2])

    def test_with_a_mouse_a_click_puts_a_corner_at_once(self):
        found = self.after('tap(10, 175); tap(63.5, 175); tap(63.5, 208.75);', touch_screen=False)
        self.assertEqual((found['corners'], found['zoom']), (CARD[:3], 1))

    def test_two_fingers_enlarge_and_never_put_a_corner(self):
        for start in ([], CARD[:2], CARD):
            found = self.after('pinch(60, 180);', points=start)
            self.assertEqual((found['corners'], found['zoom'], found['changed']), (start, 3, [False, False]), start)
            self.assertEqual(found['view'], [426.7, 320, 426.7])  # around the middle of the fingers
            self.assertEqual(self.after('pinch(60, 180); pinch(180, 60);', points=start)['view'], [0, 0, 1280])
        self.assertEqual(self.after('pinch(20, 300);')['zoom'], 8)  # no closer
        self.assertEqual(self.after('pinch(200, 40);')['zoom'], 1)  # the whole photo fills the frame
        found = self.after('put(1, 100, 100); put(2, 200, 100); lift(1); lift(2);', points=CARD)  # they did not even move
        self.assertEqual((found['corners'], found['changed']), (CARD, [False, False]))

    def test_what_the_first_finger_had_begun_is_taken_back_when_a_second_one_comes(self):
        dragged = 'put(1, 12, 176); slide(1, 40, 150); wait(500);'  # the upper left corner, on its way for half a second
        self.assertNotEqual(self.after(dragged, points=CARD)['corners'], CARD)
        found = self.after(dragged + 'put(2, 200, 100); slide(2, 260, 60); lift(1); slide(2, 100, 100); lift(2);', points=CARD)
        self.assertEqual((found['corners'], found['changed'], found['moving']), (CARD, [False, False], -1))
        self.assertGreater(found['zoom'], 1)

    def test_a_finger_that_is_left_or_comes_back_after_zooming_puts_no_corner(self):
        zoomed = 'pinch(60, 180); wait(%d); put(1, 200, 60); lift(1);'
        self.assertEqual(self.after(zoomed % 100)['corners'], [])  # it bounced
        self.assertEqual(self.after(zoomed % 400)['corners'], [[693.3, 400]])  # and this one means it
        one_after_the_other = 'put(1, 100, 100); put(2, 200, 100); slide(2, 260, 100); lift(1); wait(700); lift(2);'
        self.assertEqual(self.after(one_after_the_other)['corners'], [])
        self.assertEqual(self.after('put(1, 50, 50); lift(1); wait(120); put(1, 50, 50); lift(1);')['corners'], [])  # twice

    def test_a_finger_that_does_not_come_first_never_puts_a_corner(self):
        """The first one is somewhere else on the page."""
        found = self.after('me.down(7, [100, 100], 24, false, now); me.up(7, now + 50);', points=CARD[:1])
        self.assertEqual(found['corners'], CARD[:1])

    def test_one_finger_moves_the_enlarged_photo(self):
        found = self.after('pinch(60, 180); put(1, 160, 120); slide(1, 190, 100); lift(1);')
        self.assertEqual((found['corners'], found['view']), ([], [386.7, 346.7, 426.7]))  # 30 right and 20 up, at 1.33 each
        found = self.after('pinch(60, 180); put(1, 10, 10); slide(1, 310, 230); lift(1); put(1, 10, 10); slide(1, 310, 230);')
        self.assertEqual(found['view'], [0, 0, 426.7])  # not beyond its edge
        self.assertEqual(self.after('put(1, 160, 120); slide(1, 60, 20); lift(1);', points=CARD)['view'], [0, 0, 1280])

    def test_a_corner_moves_as_the_finger_does_and_does_not_jump_to_it(self):
        found = self.after('put(1, 20, 185); slide(1, 23, 186); lift(1);', points=CARD)  # beside the corner at 10, 175
        self.assertEqual((found['corners'], found['changed']), ([[52, 704], *CARD[1:]], [True]))
        found = self.after('put(1, 10, 175); slide(1, -90, 400); lift(1);', points=CARD)
        self.assertEqual(found['corners'][0], [0, 960])  # not beyond the photo

    def test_a_tap_brings_the_nearest_corner_and_first_one_that_the_page_gave(self):
        found = self.after('tap(200, 60);', points=CARD)
        self.assertEqual(found['corners'], [CARD[0], [800, 240], *CARD[2:]])
        # The page took something else for the card. Its four corners are tapped, close to each other and far from there.
        there = [[800, 240], [1000, 240], [1000, 360], [800, 360]]
        found = self.after(''.join(f'tap({x / 4}, {y / 4});' for x, y in there), points=CARD)
        self.assertEqual(sorted(found['corners']), sorted(there))

    def test_scrolling_the_page_with_a_finger_on_the_photo_puts_no_corner(self):
        self.assertEqual(self.after('put(1, 100, 100); slide(1, 100, 104); lost(1);', points=CARD[:2])['corners'], CARD[:2])
        self.assertEqual(self.after('put(1, 10, 175); slide(1, 60, 60); lost(1);', points=CARD)['corners'], CARD)

    def test_a_lift_that_the_page_never_heard_of_does_not_block_the_next_tap(self):
        found = self.after('put(1, 100, 100); fingers = 0; wait(900); put(2, 50, 50); lift(2);', points=CARD[:1])
        self.assertEqual(found['corners'], [CARD[0], [200, 200]])

    def test_a_finger_that_rests_on_the_photo_while_a_button_moves_it_puts_no_corner(self):
        zoomed = 'me.release(); me.view = me.zoomed(2); wait(500);'  # as the page does it
        found = self.after('put(1, 100, 100);' + zoomed + 'slide(1, 103, 100); lift(1);', points=CARD[:2])
        self.assertEqual((found['corners'], found['changed']), (CARD[:2], [False]))
        found = self.after('put(1, 10, 175); slide(1, 60, 60);' + zoomed + 'slide(1, 90, 90); lift(1);', points=CARD)
        self.assertEqual((found['corners'], found['moving']), (CARD, -1))
        found = self.after('put(1, 100, 100); me.clear(); wait(500); lift(1); go();', points=CARD)
        self.assertEqual((found['corners'], found['view']), ([], [0, 0, 1280]))  # nor does it enlarge anything
        found = self.after('put(1, 100, 100);' + zoomed + 'lift(1); wait(400); tap(160, 120);')  # and the next tap counts
        self.assertEqual(found['corners'], [[640, 480]])

    def test_the_button_enlarges_what_is_wanted(self):
        self.assertEqual(self.after('me.view = me.zoomed(2);')['view'], [320, 240, 640])  # nothing is known: the middle
        self.assertEqual(self.after('me.view = me.zoomed(2);', points=CARD)['view'], [0, 480, 640])  # the card
        moved = 'put(1, 63, 175); slide(1, 75, 175); lift(1); wait(400);'  # its upper right corner, to 302
        self.assertEqual(self.after(moved + 'me.view = me.zoomed(4);', points=CARD)['view'], [142, 580, 320])
        self.assertEqual(self.after('me.view = me.zoomed(4); me.view = me.zoomed(1 / 2);')['view'], [320, 240, 640])

    def test_start_over_shows_the_whole_photo_without_corners(self):
        found = self.after('pinch(60, 180); me.clear();', points=CARD)
        self.assertEqual((found['corners'], found['view'], found['looking']), ([], [0, 0, 1280], True))

    def test_a_food_is_boxed_by_a_drag_or_two_taps_and_not_by_two_fingers(self):
        box = [[400, 200], [800, 600]]
        self.assertEqual(self.after('put(1, 100, 50); slide(1, 150, 100); slide(1, 200, 150); lift(1);', need=2)['corners'], box)
        self.assertEqual(self.after('tap(100, 50); tap(200, 150);', need=2)['corners'], box)
        self.assertEqual(self.after('tap(100, 50); put(1, 180, 130); slide(1, 200, 150); lift(1);', need=2)['corners'], box)
        self.assertEqual(self.after('tap(20, 20);', need=2, points=box)['corners'], [[80, 80]])  # a new one
        self.assertEqual(self.after('put(1, 200, 150); slide(1, 210, 160); lift(1);', need=2, points=box)['corners'],
                         [[400, 200], [840, 640]])  # a corner of it
        for start in ([], box):
            found = self.after('put(1, 60, 60); slide(1, 90, 90); put(2, 200, 100); slide(2, 260, 140); lift(1); lift(2);',
                               need=2, points=start)
            self.assertEqual(found['corners'], start)

    def test_the_scripts_are_put_together_soundly(self):
        done = subprocess.run(['node', '--check', '--input-type=module', '-'], input=corner_picker.JS, capture_output=True,
                              text=True, encoding='utf-8', timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)


class PageTests(unittest.TestCase):
    def test_every_text_the_tool_uses_is_there_in_every_language(self):
        import src.ui.app as ui
        used = {*re.findall(r'words\.(\w+)', corner_picker.JS), 'smaller', 'larger', 'reset'}
        used -= {'refused'}  # only when there is something to refuse: corner_picker.corner_picker
        try:
            for code in LANGUAGES:
                set_language(code)
                labels = ui.corner_labels()
                self.assertEqual(set(labels), used, code)
                self.assertTrue(all(labels.values()), code)
                self.assertIn('{n}', labels['status'], code)
        finally:
            set_language('zh-TW')

    def test_a_known_card_is_where_the_corners_begin(self):
        with patch.object(corner_picker, '_mount', return_value={'corners': None}) as mount, \
                patch.object(corner_picker.st, 'session_state', {}):
            self.assertIsNone(corner_picker.corner_picker(b'jpeg', (1280, 960), 'k', {}, known=CARD))
        data = mount.call_args.kwargs['data']
        self.assertEqual((data['known'], data['corners'], data['need']), (CARD, None, 4))  # shown, but not an answer yet


if __name__ == '__main__':
    unittest.main()
