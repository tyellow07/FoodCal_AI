"""The meal log lives in the visitor's browser. These run its storage and its calendar in node, with a stand-in for
localStorage."""
import json
import os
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
    def run_in_node(self, expression, meals=(), zone='Asia/Taipei'):
        script = f'{STAND_IN}{meal_log.STORE_JS}{history.CALENDAR_JS}\nconst meals = {json.dumps(meals)};\n' \
                 f'console.log(JSON.stringify({expression}));'
        done = subprocess.run(['node', '--input-type=module', '-'], input=script, capture_output=True, text=True,
                              encoding='utf-8', timeout=30, env={**os.environ, 'TZ': zone})
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_meals_are_kept_and_only_sound_ones_are_read(self):
        lunch = meal('2026-12-26T12:05', ('白飯', 200, 366))
        self.assertEqual(self.run_in_node('[read(), write(meals), read(), write([]), kept.size]', [lunch]),
                         [[], True, [lunch], True, 0])
        for broken in ('not json', '{}', 'null', '[null, 3, {"id": "a"}, {"id": "a", "at": "20261-12-26T12:0", "dishes": []}]'):
            self.assertEqual(self.run_in_node(f'(kept.set(KEY, {json.dumps(broken)}), read())'), [], broken)
        self.assertEqual(self.run_in_node('(localStorage.full = true, [write(meals), read()])', [lunch]), [False, []])

    def test_a_day_adds_its_meals_up_in_the_order_they_were_eaten(self):
        meals = [meal('2026-12-26T12:05', ('白飯', 200, 366), ('仙草凍', None, None)), meal('2026-12-26T08:10', ('吐司', 60, 160)),
                 meal('2026-12-25T19:00', ('牛肉麵', 600, 650))]
        days = self.run_in_node('[...byDay(meals)].map(([day, all]) => [day, all.map(({ at }) => at.slice(11)), energy(all)])', meals)
        self.assertEqual(sorted(days), [['2026-12-25', ['19:00'], '650 kcal'], ['2026-12-26', ['08:10', '12:05'], '≥ 526 kcal']])
        self.assertEqual(self.run_in_node('leftOut(meals).map(({ name }) => name)', meals), ['仙草凍'])

    def test_csv_has_a_line_for_each_dish_and_no_formulas(self):
        meals = [meal('2026-12-26T12:05', ('白飯', 200, 366), ('仙草凍', None, None)),
                 meal('2026-12-25T19:00', ('=1+1, "麵"', 600, 650))]
        text = self.run_in_node("csv(meals, ['日期', '時間', '菜名'])", meals)
        self.assertTrue(text.startswith('\ufeff'))  # or Excel shows the names as garbage
        self.assertEqual(text[1:].split('\r\n'), [
            '日期,時間,菜名', '2026-12-25,19:00,"\'=1+1, ""麵""",600,650,1.5,2,0', '2026-12-26,12:05,白飯,200,366,1.5,2,0',
            '2026-12-26,12:05,仙草凍,,,1.5,2,0', ''])

    def test_a_period_runs_from_its_first_day_to_the_day_after_its_last(self):
        kinds = self.run_in_node("KINDS.map((kind) => period(kind, '2026-12-30', 0)).map((p) => [p.from, p.until, p.before])")
        self.assertEqual(kinds, [['2026-12-30', '2026-12-31', '2026-12-29'], ['2026-12-27', '2027-01-03', '2026-12-20'],
                                 ['2026-12-01', '2027-01-01', '2026-11-01'], ['2026-01-01', '2027-01-01', '2025-01-01']])
        months = self.run_in_node("['2028-02-29', '2026-03-31', '2026-01-31'].map((day) => period('month', day, 0)).map((p) => [p.before, p.until])")
        self.assertEqual(months, [['2028-01-01', '2028-03-01'], ['2026-02-01', '2026-04-01'], ['2025-12-01', '2026-02-01']])

    def test_changing_the_clock_loses_no_day(self):
        """Some places have a day of 23 hours, or one without midnight."""
        for zone, day in (('America/New_York', '2026-03-08'), ('America/Santiago', '2026-09-06'), ('Asia/Taipei', '2026-12-26')):
            days = self.run_in_node(f"[-1, 0, 1, 2].map((n) => move('{day}', n))", zone=zone)
            self.assertEqual([int(day[-2:]) + n for n in (-1, 0, 1, 2)], [int(d[-2:]) for d in days], zone)

    def test_a_week_begins_as_the_language_has_it(self):
        languages = ['zh-TW', 'en', 'ja', 'ko', 'id', 'vi']
        self.assertEqual(self.run_in_node(f'{json.dumps(languages)}.map(firstWeekday)'), [0, 0, 0, 0, 0, 1])
        self.assertEqual(self.run_in_node("[0, 1].map((first) => period('week', '2026-12-27', first).from)"),
                         ['2026-12-27', '2026-12-21'])  # a Sunday

    def test_a_place_in_the_log_is_an_address(self):
        places = ['2026-12-26', 'w2026-12-20', '2026-12', '2026']
        self.assertEqual(self.run_in_node(f'{json.dumps(places)}.map((where) => placeOf(periodAt(where, 0)))'), places)
        self.assertEqual(self.run_in_node("['w2026-12-23', '2026-02-30'].map((where) => placeOf(periodAt(where, 0)))"),
                         ['w2026-12-20', '2026-03-02'])  # any day of the week; a day that does not exist
        meals = ['1798286668181-jsfbmv', '2026-13', '2026-12-26x', 'list', '']
        self.assertEqual(self.run_in_node(f'{json.dumps(meals)}.map((where) => periodAt(where, 0))'), [None] * 5)

    def test_titles_leave_out_the_year_when_it_is_this_one(self):
        titles = "((year) => KINDS.map((kind) => titleOf(period(kind, `${year}-06-15`, 0), 'en')%s))"
        self.assertEqual(self.run_in_node(titles % ".replace(/\\s/g, ' ')" + '(2020)'),
                         ['Mon, June 15, 2020', 'June 14 – 20, 2020', 'June 2020', '2020'])
        self.assertEqual(self.run_in_node(titles % '.includes(year)' + '(String(new Date().getFullYear()))'),
                         [False, False, True, True])


if __name__ == '__main__':
    unittest.main()
