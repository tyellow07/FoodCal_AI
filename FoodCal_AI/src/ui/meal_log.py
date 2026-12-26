"""A log of meals in the visitor's own browser: the button that logs the meal on the page, and how a meal is kept.

Like the picture button (st.components.v2, inline HTML/CSS/JS, no build step) the browser does all of it. A meal's
numbers stay in its localStorage, and the whole result page with its photos in its IndexedDB. Nothing about them comes
back to the server, so there is no account and no database, and the free server, which forgets its files at every
restart, has nothing to lose. Clearing the browser's site data clears the log as well, hence the CSV file. history.py
shows the log.
"""
import streamlit as st

from .result_image import PAGE_PHOTO_JS

BAR_HTML = ('<div class="fc-log-bar"><button type="button" class="save"><svg viewBox="0 0 24 24" aria-hidden="true">'
            '<path d="M7 3.5v3m10-3v3M4.5 9.5h15M6 5h12a1.5 1.5 0 0 1 1.5 1.5V19a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 '
            '4.5 19V6.5A1.5 1.5 0 0 1 6 5zm6 7v5.5m-2.75-2.75h5.5"/></svg><span></span></button>'
            '<b role="status"></b><span class="at"></span><button type="button" class="change"></button>'
            '<form><label><span></span><input type="date" min="2000-01-01" required></label>'
            '<label><span></span><input type="time" required></label>'
            '<div><button class="ok"></button><button type="button" class="back"></button></div></form>'
            '<small></small></div>')

CSS = """
.fc-log-bar { font-family: inherit; font-size: 15px; line-height: 1.5; color: var(--fc-ink); }
.fc-log-bar button { box-sizing: border-box; min-height: 40px; padding: 6px 16px; border-radius: 8px;
  border: 1px solid var(--fc-line); background: var(--fc-card); color: var(--fc-ink); font: inherit; cursor: pointer; }
.fc-log-bar button:hover { border-color: var(--fc-green); color: var(--fc-green); }
.fc-log-bar :is(button, input):focus-visible { outline: 2px solid var(--fc-green); outline-offset: 2px; }

.fc-log-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; min-height: 40px; }
.fc-log-bar .save { display: flex; align-items: center; justify-content: center; gap: 8px; font-size: 16px;
  border-color: var(--fc-green-line); color: var(--fc-green); }
.fc-log-bar svg { flex: 0 0 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 1.6;
  stroke-linecap: round; stroke-linejoin: round; }
.fc-log-bar b { color: var(--fc-green); }
.fc-log-bar.logged .save, .fc-log-bar:not(.logged) :is(.at, .change, small) { display: none; }
.fc-log-bar.editing :is(b, .at, .change, small), .fc-log-bar:not(.editing) form { display: none; }
.fc-log-bar .at { font-variant-numeric: tabular-nums; }
.fc-log-bar small { flex: 1 0 100%; font-size: 13.5px; color: var(--fc-muted); }
/* the day and the time of a meal: large fields that open their calendar wherever they are pressed, and a clear way out */
.fc-log-bar form, .fc-log-bar form div, .fc-log-bar label { display: flex; align-items: center; gap: 8px; }
.fc-log-bar form { flex: 1 1 auto; flex-wrap: wrap; gap: 10px 14px; }
.fc-log-bar label { color: var(--fc-muted); }
.fc-log-bar input { box-sizing: border-box; height: 44px; min-width: 0; margin: 0; padding: 0 10px; border-radius: 8px; cursor: pointer;
  border: 1px solid var(--fc-line); background: var(--fc-card); color: var(--fc-ink); font: inherit; font-size: 16px;
  -webkit-appearance: none; appearance: none; }  /* an iPhone's own look is a grey pill as wide as it likes */
.fc-log-bar input::-webkit-date-and-time-value { margin: 0; text-align: left; }
.fc-log-bar form button { min-height: 44px; min-width: 84px; }
.fc-log-bar .ok { border-color: var(--fc-green); background: var(--fc-green); color: #fff; font-weight: 600; }
.fc-log-bar .ok:hover { background: var(--fc-green-hover); color: #fff; }
@media (max-width: 640px) {
  .fc-log-bar .save, .fc-log-bar form { flex: 1 0 100%; }
  .fc-log-bar label { flex: 1 1 0; min-width: 0; flex-direction: column; align-items: stretch; gap: 2px; }
  .fc-log-bar input { width: 100%; }
  .fc-log-bar form div { flex: 1 0 100%; }
  .fc-log-bar form button { flex: 1 1 0; }
}
"""

# What history.py needs as well. A meal is {id, at, dishes, cooking, nutrients}: at is local time as the date field writes
# it ('2026-12-26T18:05'), and a dish that has no calories holds null for its numbers. The first meals, logged on
# 2026-12-26, have no cooking and nutrients. Tested with node in tests/test_meal_log.py.
STORE_JS = r"""
const KEY = 'foodcal.meals.v1', CHANGED = 'foodcal-meals';  // a key, and an event
// Which logged meal belongs to a photo, for as long as this page is open: that one follows the page.
const mine = (window.foodcalMeals ??= new Map());

const sound = (meal) => meal?.id && /^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(meal.at) && Array.isArray(meal.dishes);
const read = () => {
  try {
    const all = JSON.parse(localStorage.getItem(KEY));
    return Array.isArray(all) ? all.filter(sound) : [];
  } catch {
    return [];  // nothing kept, or a browser that keeps nothing
  }
};
const write = (meals) => {  // whether the browser took them
  try {
    if (meals.length) localStorage.setItem(KEY, JSON.stringify(meals));
    else localStorage.removeItem(KEY);
  } catch {
    return false;
  }
  window.dispatchEvent(new Event(CHANGED));
  return true;
};
// The result page of a meal as it was, photos included, is too big for localStorage. IndexedDB keeps it under the meal's
// id: 'page' is all of it, 'small' a little photo for the list.
const PARTS = ['small', 'page'];
let shelf;
const onShelf = async (mode, use) => {  // use(store, part) asks each part for something; gives both answers when done
  shelf ??= new Promise((done, fail) => {
    const ask = indexedDB.open('foodcal', 1);
    ask.onupgradeneeded = () => PARTS.forEach((part) => ask.result.createObjectStore(part));
    ask.onsuccess = () => done(ask.result);
    ask.onerror = () => fail(ask.error);
  });
  const job = (await shelf).transaction(PARTS, mode);
  const asks = PARTS.map((part) => use(job.objectStore(part), part));
  await new Promise((done, fail) => {
    job.oncomplete = done;
    job.onabort = () => fail(job.error);
  });
  return asks.map((ask) => ask?.result);
};
const follow = (draw) => {  // draw again when the log changes, here or in another tab; returns how to stop
  const other = (ev) => { if (ev.key === KEY || ev.key === null) draw(); };
  window.addEventListener(CHANGED, draw);
  window.addEventListener('storage', other);
  return () => {
    window.removeEventListener(CHANGED, draw);
    window.removeEventListener('storage', other);
  };
};
const two = (n) => String(n).padStart(2, '0');
const local = (d) => [d.getFullYear(), two(d.getMonth() + 1), two(d.getDate())].join('-') +
  `T${two(d.getHours())}:${two(d.getMinutes())}`;
const dayOf = (meal) => meal.at.slice(0, 10);
const fill = (text, value) => text.replace(/\{\w+\}/, () => value);  // a text's one {placeholder}
const byDay = (meals) => {  // a Map of each day to its meals, in the order they were eaten
  const days = new Map();
  for (const meal of [...meals].sort((a, b) => a.at.localeCompare(b.at))) {
    if (!days.has(dayOf(meal))) days.set(dayOf(meal), []);
    days.get(dayOf(meal)).push(meal);
  }
  return days;
};
const sum = (meals, what) => meals.flatMap(({ dishes }) => dishes).reduce((all, dish) => all + (dish[what] ?? 0), 0);
const leftOut = (meals) => meals.flatMap(({ dishes }) => dishes).filter(({ kcal }) => kcal === null);
const least = (meals) => (leftOut(meals).length ? '≥ ' : '');  // at least so much, when a dish could not be counted
const energy = (meals) => `${least(meals)}${Math.round(sum(meals, 'kcal'))} kcal`;
const dayName = (day, lang) => new Intl.DateTimeFormat(lang, {
  month: 'numeric', day: 'numeric', weekday: 'short',
  ...(day.slice(0, 4) === local(new Date()).slice(0, 4) ? {} : { year: 'numeric' }),
}).format(new Date(day + 'T00:00'));
const csv = (meals, head) => {  // one line a dish, the oldest first
  const cell = (value) => {
    let text = String(value ?? '');
    if (/^[=+\-@\t\r]/.test(text)) text = "'" + text;  // a spreadsheet must not run a name as a formula
    return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  const lines = [...meals].sort((a, b) => a.at.localeCompare(b.at)).flatMap(({ at, dishes }) => dishes.map((dish) => (
    [at.slice(0, 10), at.slice(11), dish.name, dish.grams, dish.kcal, dish.protein, dish.carb, dish.fat])));
  return '\ufeff' + [head, ...lines].map((line) => line.map(cell).join(',')).join('\r\n') + '\r\n';  // BOM: for Excel
};
"""

BAR_JS = STORE_JS + PAGE_PHOTO_JS + r"""
const LARGE = 960, SMALL = 320;  // the longest side of a kept photo, on the page and in the list

const shown = async (where) => {  // a photo on this page; one just added is drawn a moment after its numbers
  for (let turn = 0; turn < 40; turn += 1) {
    const img = pagePhoto(where);
    if (img?.naturalWidth) return img;
    await new Promise((on) => { setTimeout(on, 250); });
  }
  throw new Error('no such photo on the page');
};
const copy = (img, { width, card, card_name }, longest) => {  // with the reference card covered, as in a saved picture
  const canvas = document.createElement('canvas'), k = Math.min(1, longest / Math.max(img.naturalWidth, img.naturalHeight));
  [canvas.width, canvas.height] = [img.naturalWidth, img.naturalHeight].map((side) => Math.round(side * k));
  const g = canvas.getContext('2d');
  g.imageSmoothingQuality = 'high';
  g.drawImage(img, 0, 0, canvas.width, canvas.height);
  if (card) {
    hideCard(g, card, 0, 0, canvas.width / width, longest === LARGE ? card_name : '',
      { size: 24, family: 'sans-serif', color: '#636761' });
  }
  return canvas.toDataURL('image/jpeg', 0.78);
};
// The result page as it is now, with its photos, under a logged meal. same(): whether the page still shows that meal.
const keep = async (id, page, same) => {
  const photos = [];
  let small;
  for (const photo of page.photos) {
    const img = await shown(photo.where);
    if (!same()) return;
    small ??= copy(img, photo, SMALL);  // of the first one, the meal from above
    photos.push({ ...photo, url: copy(img, photo, LARGE) });
  }
  if (!read().some((meal) => meal.id === id)) return;  // deleted meanwhile
  const kept = { small, page: { ...page, photos } };
  await onShelf('readwrite', (store, part) => store.put(kept[part], id));
  window.dispatchEvent(new Event(CHANGED));  // the list can show the photo now
};

const facts = ({ dishes, cooking, nutrients }) => ({ dishes, cooking, nutrients });  // of the meal on the page

export default function (component) {
  const { data, parentElement } = component;
  const root = parentElement.querySelector('.fc-log-bar');
  const [save, label, status, at, change, form, date, time, ok, back, small] = ['.save', '.save span', '[role=status]', '.at',
    '.change', 'form', '[type=date]', '[type=time]', '.ok', '.back', 'small'].map((name) => root.querySelector(name));
  const first = !root.page;
  root.page = data;
  const draw = () => {
    const { meal, page, words, lang } = root.page;
    const meals = read(), logged = meals.find(({ id }) => id === mine.get(meal.photo));
    if (logged && JSON.stringify(facts(logged)) !== JSON.stringify(facts(meal))) {
      Object.assign(logged, facts(meal));  // a weight was changed after the meal was logged
      if (write(meals)) return;  // which draws this again
    }
    label.textContent = words.save;
    root.classList.toggle('logged', Boolean(logged));
    if (!logged) root.classList.remove('editing');  // deleted in the log meanwhile
    status.textContent = logged ? `✓ ${logged.at === root.moved ? words.moved : words.saved}` : root.failed ? words.failed : '';
    if (!logged) return;
    const now = logged.id + JSON.stringify(page);
    if (root.kept !== now) {  // just logged, or changed since
      root.kept = now;
      root.work = (root.work ?? Promise.resolve()).then(() => keep(logged.id, page, () => (
        root.isConnected && mine.get(root.page.meal.photo) === logged.id))).then(() => true, () => false).then((whole) => {
        root.bare = !whole;
        root.draw();
      });
    }
    at.textContent = `${dayName(dayOf(logged), lang)} ${logged.at.slice(11)}`;
    change.textContent = words.change;
    [date, time].forEach((field, i) => { field.previousSibling.textContent = [words.date, words.time][i]; });
    [ok.textContent, back.textContent] = [words.confirm, words.cancel];
    small.textContent = root.bare ? words.numbers_only : words.follows;
  };
  if (first) {
    save.addEventListener('click', () => {
      const { meal } = root.page, id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      mine.set(meal.photo, id);
      root.moved = '';
      root.failed = !write([...read(), { id, at: local(new Date()), ...facts(meal) }]);
      if (root.failed) root.draw();
    });
    let keys = false;  // whoever opened the fields with a key finds the button again afterwards
    const edit = (on) => {
      root.classList.toggle('editing', on);
      if (!on && keys) change.focus();
    };
    change.addEventListener('click', ({ detail }) => {
      const logged = read().find(({ id }) => id === mine.get(root.page.meal.photo));
      if (!logged) return;
      [date.value, time.value] = logged.at.split('T');
      date.max = [dayOf(logged), local(new Date()).slice(0, 10)].sort()[1];  // nobody has eaten tomorrow's meal
      keys = !detail;
      edit(true);
      if (keys) date.focus();
    });
    for (const field of [date, time]) {
      field.addEventListener('click', () => {  // a computer opens the calendar only from its small icon
        try { field.showPicker(); } catch { /* an older browser: typing still works */ }
      });
    }
    form.addEventListener('submit', (event) => {  // the button, or Enter; only with a date and a time that can be
      event.preventDefault();
      const id = mine.get(root.page.meal.photo);
      root.moved = `${date.value}T${time.value.slice(0, 5)}`;
      edit(false);
      write(read().map((one) => (one.id === id ? { ...one, at: root.moved } : one)));  // which draws this again
    });
    form.addEventListener('keydown', ({ key }) => { if (key === 'Escape') edit(false); });
    back.addEventListener('click', () => edit(false));
  }
  root.draw = draw;
  root.stop?.();
  root.stop = follow(draw);
  draw();
  return () => root.stop();
}
"""


def log_bar(key, data):
    """The button that logs the meal on the page. data: app.meal_data and app.kept_page; every text is in the page's
    language."""
    # Registered on every call, like the corner picker: each Streamlit runtime has its own registry.
    st.components.v2.component('fc_meal_bar', html=BAR_HTML, css=CSS, js=BAR_JS)(key=key, width='stretch', data=data)

