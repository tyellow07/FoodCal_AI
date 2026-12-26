"""The meal log lives in the visitor's browser. These run its storage script in node, with a stand-in for localStorage."""
import json
import re
import shutil
import subprocess
import unittest

from src.ui import history, meal_log

STAND_IN = """
const kept = new Map();
const localStorage = { getItem: (k) => kept.get(k) ?? null, removeItem: (k) => kept.delete(k),
  setItem: (k, v) => { if (localStorage.full) throw new Error('full'); kept.set(k, v); } };
const window = new EventTarget();
"""


def meal(at, *dishes, id_='m'):
    return {'id': id_, 'at': at, 'dishes': [
        {'name': name, 'grams': grams, 'kcal': kcal, 'protein': 1.5, 'carb': 2, 'fat': 0} for name, grams, kcal in dishes]}


class MealLogScriptTests(unittest.TestCase):
    def test_nothing_about_a_meal_goes_back_to_the_server(self):
        for script in (meal_log.BAR_JS, history.JS):
            for way in ('setStateValue', 'setTriggerValue', 'fetch(', 'XMLHttpRequest', 'sendBeacon', 'WebSocket', 'cookie'):
                self.assertNotIn(way, script)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_scripts_are_put_together_soundly(self):
        """Both are joined from shared parts: a name defined twice, or a bracket lost, would leave the page without them."""
        for name, script in (('bar', meal_log.BAR_JS), ('history', history.JS)):
            done = subprocess.run(['node', '--check', '--input-type=module', '-'], input=script, capture_output=True,
                                  text=True, encoding='utf-8', timeout=30)
            self.assertEqual(done.returncode, 0, f'{name}: {done.stderr}')

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def run_in_node(self, expression, meals=()):
        script = f'{STAND_IN}{meal_log.STORE_JS}\nconst meals = {json.dumps(meals)};\n' \
                 f'console.log(JSON.stringify({expression}));'
        done = subprocess.run(['node', '--input-type=module', '-'], input=script, capture_output=True, text=True,
                              encoding='utf-8', timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_meals_are_kept_and_only_sound_ones_are_read(self):
        lunch = meal('2026-12-26T12:05', ('白飯', 200, 366))
        self.assertEqual(self.run_in_node('[read(), write(meals), read(), write([]), kept.size]', [lunch]),
                         [[], True, [lunch], True, 0])
        for broken in ('not json', '{}', 'null', '[null, 3, {"id": "a"}, {"id": "a", "at": "20261-12-26T12:0", "dishes": []}]'):
            self.assertEqual(self.run_in_node(f'(kept.set(KEY, {json.dumps(broken)}), read())'), [], broken)
        self.assertEqual(self.run_in_node('(localStorage.full = true, [write(meals), read()])', [lunch]), [False, []])

    def test_days_add_up_and_the_newest_comes_first(self):
        meals = [meal('2026-12-25T19:00', ('牛肉麵', 600, 650)), meal('2026-12-26T08:10', ('吐司', 60, 160)),
                 meal('2026-12-26T12:05', ('白飯', 200, 366), ('仙草凍', None, None))]
        days = self.run_in_node('byDay(meals).map(([day, all]) => [day, all.map(({ at }) => at.slice(11)), energy(all)])', meals)
        self.assertEqual(days, [['2026-12-26', ['12:05', '08:10'], '≥ 526 kcal'], ['2026-12-25', ['19:00'], '650 kcal']])

    def test_csv_has_a_line_for_each_dish_and_no_formulas(self):
        meals = [meal('2026-12-26T12:05', ('白飯', 200, 366), ('仙草凍', None, None)),
                 meal('2026-12-25T19:00', ('=1+1, "麵"', 600, 650))]
        text = self.run_in_node("csv(meals, ['日期', '時間', '菜名'])", meals)
        self.assertTrue(text.startswith('\ufeff'))  # or Excel shows the names as garbage
        self.assertEqual(text[1:].split('\r\n'), [
            '日期,時間,菜名', '2026-12-25,19:00,"\'=1+1, ""麵""",600,650,1.5,2,0', '2026-12-26,12:05,白飯,200,366,1.5,2,0',
            '2026-12-26,12:05,仙草凍,,,1.5,2,0', ''])


if __name__ == '__main__':
    unittest.main()
