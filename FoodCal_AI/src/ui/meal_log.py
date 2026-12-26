"""A log of meals in the visitor's own browser: a button on the result page, and a list with what each day adds up to.

Like the picture button (st.components.v2, inline HTML/CSS/JS, no build step) the browser does all of it. The meals stay
in its localStorage and nothing about them comes back to the server, so there is no account and no database, and the
free server, which forgets its files at every restart, has nothing to lose. Clearing the browser's site data clears the
log as well, hence the CSV file.
"""
import streamlit as st

BAR_HTML = ('<div class="fc-log-bar"><button type="button" class="save"><svg viewBox="0 0 24 24" aria-hidden="true">'
            '<path d="M7 3.5v3m10-3v3M4.5 9.5h15M6 5h12a1.5 1.5 0 0 1 1.5 1.5V19a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 '
            '4.5 19V6.5A1.5 1.5 0 0 1 6 5zm6 7v5.5m-2.75-2.75h5.5"/></svg><span></span></button>'
            '<b role="status"></b><input type="datetime-local" min="2000-01-01T00:00" max="2099-12-31T23:59">'
            '<span class="sum"></span><button type="button" class="see"></button><small></small></div>')
LIST_HTML = '<div class="fc-log"></div>'

CSS = """
.fc-log, .fc-log-bar { font-family: inherit; font-size: 15px; line-height: 1.5; color: var(--fc-ink); }
.fc-log button, .fc-log-bar button { box-sizing: border-box; min-height: 40px; padding: 6px 16px; border-radius: 8px;
  border: 1px solid var(--fc-line); background: var(--fc-card); color: var(--fc-ink); font: inherit; cursor: pointer; }
.fc-log button:hover, .fc-log-bar button:hover { border-color: var(--fc-green); color: var(--fc-green); }
.fc-log button:focus-visible, .fc-log-bar button:focus-visible, .fc-log-bar input:focus-visible {
  outline: 2px solid var(--fc-green); outline-offset: 2px; }

.fc-log-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; min-height: 40px; }
.fc-log-bar .save { display: flex; align-items: center; justify-content: center; gap: 8px; font-size: 16px;
  border-color: var(--fc-green-line); color: var(--fc-green); }
.fc-log-bar svg { flex: 0 0 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 1.6;
  stroke-linecap: round; stroke-linejoin: round; }
.fc-log-bar b { color: var(--fc-green); }
.fc-log-bar.logged .save, .fc-log-bar:not(.logged) :is(input, .sum, .see, small) { display: none; }
.fc-log-bar input { box-sizing: border-box; height: 38px; min-width: 0; padding: 0 8px; border-radius: 8px;
  border: 1px solid var(--fc-line); background: var(--fc-card); color: inherit; font: inherit; font-size: 16px; }
.fc-log-bar .sum { font-variant-numeric: tabular-nums; }
.fc-log .undo, .fc-log-bar .see { min-height: 32px; padding: 2px 4px; border: 0; background: none;
  color: var(--fc-green); font-weight: 600; text-decoration: underline; text-underline-offset: 3px; }
.fc-log-bar small { flex: 1 0 100%; font-size: 13.5px; color: var(--fc-muted); }

.fc-log h3 { margin: 0 0 10px; font-size: 18px; font-weight: 700; line-height: 1.35; }
.fc-log .day { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 0 12px; padding: 9px 0 3px;
  border-top: 1px solid var(--fc-line); font-weight: 700; font-variant-numeric: tabular-nums; }
.fc-log small { font-size: 13.5px; font-weight: 400; color: var(--fc-muted); word-break: keep-all; }
.fc-log .day small { flex: 1 0 100%; }
.fc-log .meal { display: grid; grid-template-columns: 42px minmax(0, 1fr) auto 40px; gap: 0 8px; padding: 6px 0;
  font-variant-numeric: tabular-nums; }
.fc-log time { color: var(--fc-muted); }
.fc-log .what { overflow-wrap: anywhere; }
.fc-log .meal b { font-weight: 600; white-space: nowrap; }
.fc-log .meal small { grid-area: 2 / 2 / auto / -1; }
.fc-log .remove { grid-area: 1 / 4; width: 40px; height: 40px; min-height: 0; margin: -9px 0; padding: 0; border: 0;
  background: none; color: var(--fc-muted); font-size: 20px; line-height: 1; }
.fc-log .gone { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0 12px;
  padding: 3px 0; color: var(--fc-muted); overflow-wrap: anywhere; }
.fc-log .tools { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0 10px; }
.fc-log .danger { border-color: var(--fc-protein); color: var(--fc-protein); }
.fc-log .note { margin: 0; font-size: 13.5px; color: var(--fc-muted); }
@media (max-width: 640px) { .fc-log-bar .save { flex: 1 0 100%; } }
"""

# What both parts share. A meal is {id, at, dishes}: at is local time as the date field writes it ('2026-12-26T18:05'),
# and a dish that has no calories holds null for its numbers. Tested with node in tests/test_meal_log.py.
STORE_JS = r"""
const KEY = 'foodcal.meals.v1', CHANGED = 'foodcal-meals';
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
const byDay = (meals) => {  // [[day, its meals], ...], the newest first
  const days = new Map();
  for (const meal of [...meals].sort((a, b) => b.at.localeCompare(a.at))) {
    if (!days.has(dayOf(meal))) days.set(dayOf(meal), []);
    days.get(dayOf(meal)).push(meal);
  }
  return [...days];
};
const sum = (meals, what) => meals.flatMap(({ dishes }) => dishes).reduce((all, dish) => all + (dish[what] ?? 0), 0);
const energy = (meals) => {  // at least so much, when a dish could not be counted
  const some = meals.some(({ dishes }) => dishes.some(({ kcal }) => kcal === null));
  return `${some ? '≥ ' : ''}${Math.round(sum(meals, 'kcal'))} kcal`;
};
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

BAR_JS = STORE_JS + r"""
export default function (component) {
  const { data, parentElement } = component;
  const root = parentElement.querySelector('.fc-log-bar');
  const [save, label, status, when, day, see, small] = ['.save', '.save span', '[role=status]', 'input', '.sum', '.see',
    'small'].map((name) => root.querySelector(name));
  const first = !root.page;
  root.page = data;
  const draw = () => {
    const { meal, words, lang } = root.page;
    const meals = read(), logged = meals.find(({ id }) => id === mine.get(meal.photo));
    if (logged && JSON.stringify(logged.dishes) !== JSON.stringify(meal.dishes)) {
      logged.dishes = meal.dishes;  // a weight was changed after the meal was logged
      if (write(meals)) return;  // which draws this again
    }
    label.textContent = words.save;
    root.classList.toggle('logged', Boolean(logged));
    status.textContent = logged ? '✓ ' + words.saved : root.failed ? words.failed : '';
    if (!logged) return;
    if (when.value !== logged.at) when.value = logged.at;
    when.setAttribute('aria-label', words.when);
    when.title = words.when;
    const same = meals.filter((one) => dayOf(one) === dayOf(logged));
    day.textContent = [dayName(dayOf(logged), lang), fill(words.meals, same.length), energy(same)].join(' · ');
    see.textContent = words.see;
    small.textContent = words.follows;
  };
  if (first) {
    save.addEventListener('click', () => {
      const { meal } = root.page, id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      mine.set(meal.photo, id);
      root.failed = !write([...read(), { id, at: local(new Date()), dishes: meal.dishes }]);
      if (root.failed) root.draw();
    });
    when.addEventListener('change', () => {
      const id = mine.get(root.page.meal.photo);
      if (!when.value || !when.validity.valid) return;  // a year still being typed: 0002, 0020, 0202
      write(read().map((one) => (one.id === id ? { ...one, at: when.value } : one)));
    });
    when.addEventListener('blur', () => root.draw());  // an unfinished date goes back to the one in the log
    see.addEventListener('click', () => (
      document.querySelector('.st-key-fc_log')?.scrollIntoView({ behavior: 'smooth' })));
  }
  root.draw = draw;
  root.stop?.();
  root.stop = follow(draw);
  draw();
  return () => root.stop();
}
"""

LIST_JS = STORE_JS + r"""
const DAYS = 3;  // days with meals shown at first
const webkit = 'GestureEvent' in window;  // Safari, and every browser on an iPhone or iPad

const el = (tag, name, text = '', ...inside) => {
  const node = document.createElement(tag);
  node.className = name;
  node.append(text, ...inside);  // as text: a name is never read as HTML
  return node;
};
const button = (name, text, press) => {
  const node = el('button', name, text);
  node.type = 'button';
  node.addEventListener('click', press);
  return node;
};
const save = async (file) => {
  // On an iPhone the share sheet, as for the picture: a browser inside another app, such as LINE's, ignores a download.
  if (webkit && matchMedia('(pointer: coarse)').matches && navigator.canShare?.({ files: [file] })) {
    try {
      return await navigator.share({ files: [file] });
    } catch (error) {
      if (error.name === 'AbortError') return;  // closed without choosing
    }
  }
  const link = document.createElement('a');
  link.href = URL.createObjectURL(file);
  link.download = file.name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
};

export default function (component) {
  const { data, parentElement } = component;
  const root = parentElement.querySelector('.fc-log');
  root.page = data;
  const draw = () => {
    const { words, lang } = root.page, gone = root.gone, meals = read();
    const empty = !meals.length && !gone;
    root.getRootNode().host?.closest('.st-key-fc_log')?.toggleAttribute('data-full', !empty);  // theme.py hides it else
    if (empty) {
      root.replaceChildren();
      return;
    }
    const names = ({ dishes }) => dishes.map(({ name }) => name).join(words.and);
    const parts = (some) => words.macros.map(([key, name]) => (  // a line breaks between them, never inside one
      `${name} ${Math.round(sum(some, key))} g`.replaceAll(' ', '\u00a0'))).join(' · ');
    const row = (meal) => {
      if (meal === gone) {
        return el('div', 'gone', fill(words.removed, names(meal)), button('undo', words.undo, () => {
          root.gone = null;
          write([...read(), meal]);
        }));
      }
      const remove = button('remove', '×', () => {
        root.gone = meal;
        write(read().filter(({ id }) => id !== meal.id));
        root.querySelector('.undo')?.focus({ preventScroll: true });
      });
      remove.title = fill(words.remove, names(meal));
      remove.setAttribute('aria-label', remove.title);
      return el('div', 'meal', '', el('time', '', meal.at.slice(11)), el('span', 'what', names(meal)),
        el('b', '', energy([meal])), el('small', '', `${Math.round(sum([meal], 'grams'))} g · ${parts([meal])}`), remove);
    };
    const days = byDay(gone ? [...meals, gone] : meals), shown = root.all ? days : days.slice(0, DAYS);
    const blocks = shown.flatMap(([day, all]) => {
      const some = all.filter((meal) => meal !== gone);
      const head = el('div', 'day', el('span', '', dayName(day, lang)));
      if (some.length) head.append(el('span', '', `${fill(words.meals, some.length)} · ${energy(some)}`));
      if (some.length > 1) head.append(el('small', '', parts(some)));  // of one meal they stand right below
      return [head, ...all.map(row)];
    });
    const older = days.slice(shown.length).flatMap(([, all]) => all).length;
    const tools = el('div', 'tools');
    if (older) {
      tools.append(button('', fill(words.more, older), () => {
        root.all = true;
        draw();
      }));
    }
    if (meals.length && !root.sure) {
      tools.append(button('', words.export, () => save(new File([csv(read(), words.columns)],
        `FoodCal_${local(new Date()).slice(0, 10)}.csv`, { type: 'text/csv' }))), button('', words.clear, () => {
        root.sure = true;
        draw();
      }));
    } else if (meals.length) {
      tools.append(button('danger', fill(words.clear_sure, meals.length), () => {
        root.sure = false;
        root.gone = null;
        write([]);
      }), button('', words.cancel, () => {
        root.sure = false;
        draw();
      }));
    }
    root.replaceChildren(el('h3', '', words.title), ...blocks, tools,
      el('p', 'note', words.note + (webkit ? ' ' + words.note_webkit : '')));
  };
  root.stop?.();
  root.stop = follow(draw);
  draw();
  return () => root.stop();
}
"""


def log_bar(key, data):
    """The button that logs the meal on the page. data: see app.meal_data; every text is in the page's language."""
    # Registered on every call, like the corner picker: each Streamlit runtime has its own registry.
    st.components.v2.component('fc_meal_bar', html=BAR_HTML, css=CSS, js=BAR_JS)(key=key, width='stretch', data=data)


def log_list(key, data):
    """The logged meals, by day. The server only sends the texts: what is in the log it never learns."""
    st.components.v2.component('fc_meal_list', html=LIST_HTML, css=CSS, js=LIST_JS)(key=key, width='stretch', data=data)
