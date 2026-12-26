"""The meal log to look at: a calendar in a window that floats over the app, and the same on a page of its own, /history.

A month shows a photo and the calories of each day, a week and a year compare days and months, and a day adds all its
meals up. A meal opens as the whole result page it had, to read only. The window opens from the button at the top of
every page and after a meal is logged; its own button opens the page (pages/history.py) in a new tab.

The visitor's browser draws all of it from what meal_log.py keeps there. The server only sends the texts, so it never
learns what is in the log.
"""
import streamlit as st

from . import photo_labels
from .meal_log import STORE_JS

HTML = '<div class="fc-history"></div>'

CSS = photo_labels.CSS + """
.fc-history { font-family: inherit; font-size: 15px; line-height: 1.5; color: var(--fc-ink); }
.fc-history [hidden] { display: none !important; }
.fc-history :is(button, .link) { box-sizing: border-box; display: inline-flex; align-items: center; justify-content: center;
  min-height: 40px; margin: 0; padding: 6px 14px; border: 1px solid var(--fc-line); border-radius: 8px;
  background: var(--fc-card); color: var(--fc-ink); font: inherit; text-decoration: none; cursor: pointer; }
.fc-history :is(button, .link):hover { border-color: var(--fc-green); color: var(--fc-green); }
.fc-history :is(button, .link):focus-visible { outline: 2px solid var(--fc-green); outline-offset: 2px; }
.fc-history .opener { gap: 7px; padding: 0 13px; border-color: transparent; background: var(--fc-surface); white-space: nowrap; }
.fc-history :is(.opener, .remove) svg { flex: 0 0 19px; height: 19px; fill: none; stroke: currentColor; stroke-width: 1.6;
  stroke-linecap: round; stroke-linejoin: round; }
.fc-history .opener svg { stroke: var(--fc-green); }

.fc-history dialog { box-sizing: border-box; width: min(94vw, 860px); max-width: none; height: 90vh; height: 90dvh;
  max-height: 860px; padding: 0; overflow: hidden; border: 0; border-radius: 16px; background: var(--fc-bg); color: var(--fc-ink); }
.fc-history dialog[open] { display: flex; flex-direction: column; }
.fc-history dialog.wide { width: min(94vw, 1120px); max-height: none; }
.fc-history dialog::backdrop { background: rgba(43, 45, 42, 0.62); }
.fc-history .bar { flex: 0 0 auto; display: flex; align-items: center; gap: 10px; padding: 12px 16px; }
.fc-history dialog .bar { border-bottom: 1px solid var(--fc-line); background: var(--fc-card); }
.fc-history .nav { flex: 0 0 auto; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 16px;
  padding: 12px 16px 10px; }
.fc-history .turn { display: flex; align-items: center; gap: 4px; }
.fc-history .turn strong { box-sizing: border-box; min-width: 236px; padding: 0 4px; font-size: 17px; line-height: 1.3; text-align: center; }
.fc-history .turn strong::first-letter { text-transform: uppercase; }
.fc-history .step { width: 40px; padding: 0 0 3px; border-color: transparent; background: none; color: var(--fc-green); font-size: 26px;
  line-height: 1; }
.fc-history .step:disabled { border-color: transparent; color: var(--fc-line); cursor: default; }
.fc-history .now { min-height: 34px; padding: 2px 12px; font-size: 14px; }
.fc-history .now:disabled { border-color: transparent; background: none; color: var(--fc-muted); opacity: 0.6; cursor: default; }
.fc-history .kinds { display: flex; padding: 3px; border-radius: 10px; background: var(--fc-surface); }
.fc-history .kinds button { min-height: 34px; padding: 2px 17px; border: 0; background: none; color: var(--fc-muted); font-weight: 600; }
.fc-history .kinds [aria-pressed="true"] { background: var(--fc-card); color: var(--fc-green); box-shadow: 0 1px 3px rgba(43, 45, 42, 0.16); }
.fc-history .bar > :not(h2) { flex: 0 0 auto; }
.fc-history h2 { flex: 1 1 0; min-width: 0; margin: 0; padding: 0; font-size: 19px; font-weight: 700; line-height: 1.35; letter-spacing: 0;
  color: var(--fc-ink); }
.fc-history .bar .link { font-size: 14px; }
.fc-history .back { padding-left: 10px; color: var(--fc-green); font-weight: 600; }
.fc-history .close { width: 40px; padding: 0; font-size: 22px; line-height: 1; }
.fc-history dialog .body { flex: 1 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 4px 16px 18px; }
.fc-history p { margin: 0; }
.fc-history :is(.lead, .note, .plain) { color: var(--fc-muted); font-size: 14px; }
.fc-history .lead { margin-bottom: 8px; text-wrap: pretty; }
.fc-history .empty { padding: 1.5rem 0; color: var(--fc-muted); text-align: center; }

.fc-history small { font-size: 13.5px; font-weight: 400; color: var(--fc-muted); word-break: keep-all; }
.fc-history .photo { display: block; overflow: hidden; border-radius: 9px;
  background: var(--fc-surface) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23B9BDB4' stroke-width='1.4'%3E%3Ccircle cx='12' cy='12' r='8'/%3E%3Ccircle cx='12' cy='12' r='4.6'/%3E%3C/svg%3E") center / 50% 50% no-repeat; }
.fc-history .photo img { display: block; width: 100%; height: 100%; object-fit: cover; }

.fc-history .month { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 6px; margin-bottom: 16px; }
.fc-history .weekday { padding-bottom: 2px; color: var(--fc-muted); font-size: 13px; font-weight: 600; text-align: center; }
.fc-history .date { position: relative; display: block; min-height: 0; padding: 0; border: 0; border-radius: 10px; background: none; }
.fc-history .date::before { content: ''; display: block; aspect-ratio: 3 / 2; border-radius: 10px; background: var(--fc-card); }
.fc-history .date .photo { position: absolute; top: 0; left: 0; right: 0; aspect-ratio: 3 / 2; border-radius: 10px; }
.fc-history .date b { position: absolute; top: 5px; left: 5px; min-width: 20px; box-sizing: border-box; padding: 0 5px; border-radius: 7px;
  background: rgba(255, 255, 255, 0.93); color: var(--fc-ink); font-size: 13px; font-weight: 700; line-height: 20px; text-align: center; }
.fc-history .date.none b { background: none; color: var(--fc-muted); font-weight: 500; }
.fc-history .date.today b { background: var(--fc-green); color: #FFFFFF; font-weight: 700; }
.fc-history .date .kcal { display: block; padding: 2px 0 4px; font-size: 14px; font-weight: 700; line-height: 1.3;
  text-align: center; font-variant-numeric: tabular-nums; }
.fc-history button.date:hover { color: var(--fc-green); }
.fc-history button.date:hover .photo { outline: 2px solid var(--fc-green); }

.fc-history .lines { margin-bottom: 16px; border: 1px solid var(--fc-line); border-radius: 14px; overflow: hidden; background: var(--fc-card); }
.fc-history .lines:empty { display: none; }
.fc-history .line { box-sizing: border-box; display: grid; grid-template-columns: 84px minmax(0, 1fr); gap: 0 12px; align-items: center; width: 100%;
  min-height: 0; padding: 9px 14px; border: 0; border-radius: 0; background: none; text-align: left; }
.fc-history .line + .line { border-top: 1px solid var(--fc-line); }
.fc-history button.line:hover { background: var(--fc-green-soft); color: inherit; }
.fc-history button.line:focus-visible { outline-offset: -2px; }
.fc-history .line b, .fc-history .line small { display: block; line-height: 1.35; }
.fc-history .line.none { padding-top: 5px; padding-bottom: 5px; }
.fc-history .line.none b { color: var(--fc-muted); font-weight: 500; }
.fc-history .line.today b { color: var(--fc-green); font-weight: 700; }
.fc-history .thumbs { display: flex; align-items: center; gap: 6px; margin-bottom: 7px; }
.fc-history .thumbs .photo { width: 48px; height: 48px; }
.fc-history .level { display: flex; align-items: center; gap: 8px; font-size: 14.5px; font-weight: 700; white-space: nowrap;
  font-variant-numeric: tabular-nums; }
.fc-history .level i { flex: 0 0 auto; width: calc((100% - 104px) * var(--part)); min-width: 3px; height: 13px;  /* 104px: its number */
  border-radius: 0 4px 4px 0; background: var(--fc-veg); }

.fc-history .fc-hero { margin-bottom: 14px; }
.fc-history .fc-macro-card { display: flex; flex-direction: column; justify-content: space-between; }
.fc-history .fc-macro-card .lbl { white-space: normal; line-height: 1.3; }  /* the window is narrower than the page */
.fc-history h3 { margin: 0 0 8px; padding: 0; font-size: 17px; font-weight: 700; letter-spacing: 0; color: var(--fc-ink); }
.fc-history h3 small { margin-left: 8px; }
.fc-history .others { margin: 14px 0; padding: 14px 18px 12px; border: 1px solid var(--fc-line); border-radius: 16px; background: var(--fc-card); }
.fc-history .others > div { columns: 2; column-gap: 34px; }
.fc-history .others .fc-nut { break-inside: avoid; border-bottom: 1px solid var(--fc-line); padding: 7px 0; font-size: 15px; }
.fc-history .others .fc-nut b { font-size: 15px; font-variant-numeric: tabular-nums; }
.fc-history .meal { display: flex; align-items: center; gap: 2px; margin-bottom: 8px; border: 1px solid var(--fc-line);
  border-radius: 12px; background: var(--fc-card); font-variant-numeric: tabular-nums; }
.fc-history .meal:hover { border-color: var(--fc-green); }
.fc-history .meal .open { flex: 1 1 auto; min-width: 0; display: grid; grid-template-columns: 76px minmax(0, 1fr) auto 12px;
  gap: 1px 12px; align-content: center; padding: 8px 0 8px 8px; border: 0; background: none; text-align: left; color: inherit; }
.fc-history .meal .photo { grid-area: 1 / 1 / 4 / 2; width: 76px; height: 76px; }
.fc-history .meal time { grid-area: 1 / 2; color: var(--fc-muted); }
.fc-history .meal b { grid-area: 1 / 3; font-size: 16px; font-weight: 700; white-space: nowrap; }
.fc-history .meal i { grid-area: 1 / 4 / 4 / 5; align-self: center; color: var(--fc-green); font-size: 22px; font-style: normal; }
.fc-history .what { grid-area: 2 / 2 / 3 / 4; font-weight: 600; overflow-wrap: anywhere; }
.fc-history .meal small { grid-area: 3 / 2 / 4 / 4; }
.fc-history .remove { flex: 0 0 42px; width: 42px; padding: 0; border: 0; background: none; color: var(--fc-muted); }
.fc-history .remove:hover { color: var(--fc-protein); }
.fc-history .gone { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0 12px;
  padding: 3px 0 8px; color: var(--fc-muted); overflow-wrap: anywhere; }
.fc-history .undo { min-height: 32px; padding: 2px 4px; border: 0; background: none; color: var(--fc-green); font-weight: 600;
  text-decoration: underline; text-underline-offset: 3px; }
.fc-history .tools { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0 10px; }
.fc-history .danger { border-color: var(--fc-protein); color: var(--fc-protein); }

.fc-history .halves { display: grid; grid-template-columns: minmax(0, 1.38fr) minmax(0, 1fr); gap: 1rem; margin: 1rem 0;
  align-items: start; }
.fc-history .card { padding: 1.25rem 1.35rem; border: 1px solid var(--fc-line); border-radius: 16px; background: var(--fc-card); }
.fc-history .card + .card { margin-top: 1rem; }
.fc-history table.plain { width: 100%; margin-top: 10px; border-collapse: collapse; font-variant-numeric: tabular-nums; }
.fc-history .plain :is(td, th) { padding: 7px 5px; border: 0; border-bottom: 1px solid var(--fc-line); text-align: right;
  color: var(--fc-ink); }
.fc-history .plain th { color: var(--fc-muted); font-size: 13px; font-weight: 600; }
.fc-history .plain :is(td, th):first-child { text-align: left; }

.fc-history.apart :is(.bar, .nav) { padding-left: 0; padding-right: 0; }
@media (max-width: 900px) { .fc-history .halves { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 640px) {
  .fc-history .opener { gap: 6px; padding: 0 8px; font-size: 14.5px; }
  .fc-history dialog, .fc-history dialog.wide { width: calc(100vw - 12px); }
  .fc-history .bar { gap: 8px; padding: 10px 12px; }
  .fc-history h2 { font-size: 17.5px; }
  .fc-history.inside dialog .bar .link { width: 40px; padding: 0; }  /* the title needs the room */
  .fc-history.inside dialog .bar .link span { display: none; }
  .fc-history .nav { gap: 6px; padding: 10px 12px 8px; }
  .fc-history .kinds { order: -1; flex: 1 0 100%; }
  .fc-history .kinds button { flex: 1 1 0; padding: 2px 4px; }
  .fc-history .turn { flex: 1 0 100%; }
  .fc-history .turn strong { flex: 1 1 0; min-width: 0; font-size: 16.5px; }
  .fc-history .month { gap: 4px; }
  .fc-history .date::before, .fc-history .date .photo { aspect-ratio: 1; }
  .fc-history .date b { top: 3px; left: 3px; padding: 0 4px; font-size: 12.5px; line-height: 18px; }
  .fc-history .date .kcal { font-size: 13px; }
  .fc-history .line { grid-template-columns: 58px minmax(0, 1fr); padding: 9px 10px; }
  .fc-history .others > div { columns: 1; }
  .fc-history dialog .body { padding: 2px 12px 16px; }
  .fc-history dialog.wide .body { padding: 8px 8px 14px; }  /* as wide as on the page */
  .fc-history .card { padding: 1rem; }
  .fc-history .meal .open { gap: 1px 10px; }
}
"""

# Where in the log a visitor is, as text and as dates. Tested with node in tests/test_meal_log.py, after STORE_JS.
CALENDAR_JS = r"""
// A place in the log is a day ('2026-12-26'), the week of a day ('w2026-12-20'), a month ('2026-12'), a year ('2026'),
// or the id of a meal. Days are texts: they sort, and changing the clock does not move them.
const KINDS = ['day', 'week', 'month', 'year'];
const STEPS = { day: [1, 0], week: [7, 0], month: [0, 1], year: [0, 12] };  // days and months from one to the next
const noon = (day) => new Date(day + 'T12:00');
const move = (day, days, months = 0) => {
  const date = noon(day);
  date.setMonth(date.getMonth() + months);
  date.setDate(date.getDate() + days);
  return local(date).slice(0, 10);
};
const firstWeekday = (lang) => {  // on which a week begins there, 0 for Sunday; also when the browser does not know
  const locale = new Intl.Locale(lang);
  return ((locale.getWeekInfo?.() ?? locale.weekInfo)?.firstDay ?? 7) % 7;
};
const period = (kind, day, first) => {  // the one around a day: from its first day until the day after its last
  const from = { day, week: move(day, -((noon(day).getDay() - first + 7) % 7)), month: day.slice(0, 8) + '01',
    year: day.slice(0, 5) + '01-01' }[kind];
  return { kind, from, until: move(from, ...STEPS[kind]), before: move(from, ...STEPS[kind].map((n) => -n)) };
};
const placeOf = ({ kind, from }) => ({ day: from, week: 'w' + from, month: from.slice(0, 7), year: from.slice(0, 4) })[kind];
const periodAt = (where, first) => {  // null for a meal
  const [all, week, year, month = '01', date = '01'] = /^(w?)(\d{4})(?:-(\d\d))?(?:-(\d\d))?$/.exec(where) ?? [];
  const day = `${year}-${month}-${date}`;
  if (!all || Number.isNaN(Date.parse(day))) return null;
  return period(week ? 'week' : ['year', 'month', 'day'][all.split('-').length - 1], move(day, 0), first);  // move: no 30 February
};
const titleOf = ({ kind, from, until }, lang) => {  // a day or a week of this year goes without the year
  const year = { year: 'numeric' }, date = { month: 'long', day: 'numeric' }, now = local(new Date()).slice(0, 4);
  const options = { day: { ...date, weekday: 'short' }, week: date, month: { ...year, month: 'long' }, year }[kind];
  const format = new Intl.DateTimeFormat(lang, from.slice(0, 4) === now ? options : { ...year, ...options });
  return kind === 'week' ? format.formatRange(noon(from), noon(move(until, -1))) : format.format(noon(from));
};
"""

JS = STORE_JS + CALENDAR_JS + photo_labels.DRAW_JS + r"""
const CLOCK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4.6 12.6a7.5 7.5 0 1 0 1.9-5.6L4.5 9m0-4.5V9H9m3-1.2V12l3 1.9"/></svg>';
const BIN = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4.5 7h15M9.5 7V4.5h5V7m3.2 0-.8 12.5H7.1L6.3 7m4 3.7v5.3m3.4-5.3v5.3"/></svg>';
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
const page = (html, name = '') => {  // a part of a result page, as the server wrote it: every name in it is escaped
  const node = el('div', name);
  node.innerHTML = html;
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

const build = (root) => {  // once; returns how to draw it again and how to open it
  const { apart } = root.page;  // true on the page of its own
  const bar = el('div', 'bar'), nav = el('div', 'nav'), view = el('div', 'view'), one = el('div', 'one');
  const body = el('div', 'body', '', view, one);
  const small = new Map(), labels = [], tops = new Map();  // photos of the calendar, how to stop drawing on those of a meal
  let gone = null, sure = false, before, opened, seen;  // seen: the day looked at last
  const first = () => firstWeekday(root.page.lang), today = () => local(new Date()).slice(0, 10);

  // Where the visitor is: nowhere (the window is closed), or at a place in the log. Going into a day or a meal is a step
  // in the browser's history, so the back button of a phone leads out again instead of leaving the page and its result.
  const newest = (inside) => read().map(dayOf).filter(inside).sort().pop();
  const start = () => placeOf(period('month', newest((day) => day <= today()) ?? today(), first()));  // not an empty month
  const at = () => (apart ? location.hash.slice(1) || (opened ??= start()) : history.state?.foodcal);
  const go = (where) => {
    const deep = (history.state?.deep ?? 0) + 1;
    if (apart) {
      history.pushState({ deep }, '', '#' + where);
    } else {  // without a # in the address, Streamlit runs the app again on the way back, which stops an analysis
      if (!location.href.includes('#')) history.replaceState(history.state, '', '#');
      history.pushState({ foodcal: where, deep }, '');
    }
    draw();
  };
  const turn = (where) => {  // to another period: no step of its own
    if (apart) history.replaceState(history.state, '', '#' + where);
    else history.replaceState({ ...history.state, foodcal: where }, '');
    draw();
  };
  const inside = () => history.state?.deep > (apart ? 0 : 1);
  const back = () => {
    if (inside()) return history.back();
    const meal = read().find(({ id }) => id === at());  // the page was opened at this meal
    turn(meal ? dayOf(meal) : start());
  };
  const leave = () => {
    if (history.state?.deep) history.go(-history.state.deep);
    else box.close();
  };
  const open = () => { if (!at()) go(start()); };

  const opener = button('opener', '', open);
  opener.innerHTML = CLOCK + '<span></span>';
  const box = apart ? root : document.createElement('dialog');
  box.append(bar, nav, body);
  root.classList.toggle('apart', Boolean(apart));
  if (!apart) {
    root.append(opener, box);
    box.addEventListener('click', (ev) => { if (ev.target === box) leave(); });  // beside the window
    box.addEventListener('cancel', (ev) => {  // Esc
      ev.preventDefault();
      leave();
    });
  }
  const scroller = () => (apart ? document.querySelector('[data-testid="stMain"]') : body);

  // The row that turns the pages of the calendar. It is made once, so a button keeps the focus.
  const span = () => periodAt(at(), first());
  const pageTo = (side) => turn(placeOf(period(span().kind, span()[side], first())));
  const title = el('strong'), earlier = button('step', '‹', () => pageTo('before')), later = button('step', '›', () => pageTo('until'));
  const now = button('now', '', () => turn(placeOf(period(span().kind, today(), first()))));
  const kinds = KINDS.map((kind) => button('', '', () => {  // of what is shown now, the one around the day that matters most
    const { from, until } = span(), shown = (day) => day >= from && day < until;
    turn(placeOf(period(kind, [seen, newest(shown), today()].find(shown) ?? from, first())));
  }));
  title.setAttribute('aria-live', 'polite');
  nav.append(el('div', 'turn', '', earlier, title, later, now), el('div', 'kinds', '', ...kinds));
  const drawNav = (shown) => {
    const { words, lang } = root.page, days = [today(), ...read().map(dayOf)];
    title.textContent = titleOf(shown, lang);
    now.textContent = words.today;
    now.disabled = shown.from <= today() && today() < shown.until;
    earlier.disabled = days.every((day) => day >= shown.from);  // nothing to see that way
    later.disabled = days.every((day) => day < shown.until);
    kinds.forEach((node, i) => {
      node.textContent = words.kinds[KINDS[i]];
      node.setAttribute('aria-pressed', KINDS[i] === shown.kind);
    });
    [[earlier, words.earlier], [later, words.later]].forEach(([node, name]) => {
      node.title = name;
      node.setAttribute('aria-label', name);
    });
  };
  let finger;  // a swipe to the side turns the page as well
  body.addEventListener('touchstart', ({ touches }) => { finger = touches.length === 1 ? touches[0] : null; }, { passive: true });
  body.addEventListener('touchend', ({ changedTouches: [end] }) => {
    if (!finger || nav.hidden || window.visualViewport?.scale > 1.01) return;  // zoomed in, it only moves the picture
    const [x, y] = [end.clientX - finger.clientX, end.clientY - finger.clientY];
    if (Math.abs(x) > 60 && Math.abs(x) > 2 * Math.abs(y)) (x > 0 ? earlier : later).click();
  }, { passive: true });

  const names = ({ dishes }) => dishes.map(({ name }) => name).join(root.page.words.and);
  const parts = (some) => root.page.macros.map(([key, name]) => (  // a line breaks between them, never inside one
    `${name} ${Math.round(sum(some, key))} g`.replaceAll(' ', '\u00a0'))).join(' · ');
  const picture = async (id, place) => {
    if (!small.has(id)) {
      const [photo] = await onShelf('readonly', (store, part) => (part === 'small' ? store.get(id) : null)).catch(() => []);
      if (photo) small.set(id, photo);
    }
    if (small.has(id)) place.replaceChildren(Object.assign(new Image(), { src: small.get(id), alt: '' }));
    return small.has(id);
  };
  const remove = (meal) => {
    gone = { meal, kept: onShelf('readwrite', (store) => {  // out of the browser at once; here until it is brought back
      const ask = store.get(meal.id);
      store.delete(meal.id);
      return ask;
    }).catch(() => []) };
    write(read().filter(({ id }) => id !== meal.id));
    view.querySelector('.undo')?.focus({ preventScroll: true });
  };
  const undo = async () => {
    const { meal, kept } = gone;
    gone = null;
    const [photo, whole] = await kept;
    if (whole) {
      await onShelf('readwrite', (store, part) => store.put(part === 'small' ? photo : whole, meal.id)).catch(() => {});
    }
    write([...read(), meal]);
  };
  const cover = async (meals, place) => {  // the photo of a day: its largest meal that has one
    for (const { id } of [...meals].sort((a, b) => sum([b], 'kcal') - sum([a], 'kcal'))) if (await picture(id, place)) return;
  };
  const row = (meal) => {
    const { words } = root.page;
    if (meal === gone?.meal) return el('div', 'gone', fill(words.removed, names(meal)), button('undo', words.undo, undo));
    const photo = el('span', 'photo'), look = button('open', '', () => go(meal.id));
    picture(meal.id, photo);
    look.append(photo, el('time', '', meal.at.slice(11)), el('b', '', energy([meal])), el('span', 'what', names(meal)),
      el('small', '', `${Math.round(sum([meal], 'grams'))} g · ${parts([meal])}`), el('i', '', '›'));
    const bin = button('remove', '', () => remove(meal));
    bin.innerHTML = BIN;
    bin.title = fill(words.remove, names(meal));
    bin.setAttribute('aria-label', bin.title);
    return el('div', 'meal', '', look, bin);
  };

  // All that some meals add up to; for more than a day, what a day with meals has on average.
  const summary = (some, day) => {
    const { words, macros } = root.page, days = new Set(some.map(dayOf)).size, per = day ? 1 : days;
    const kcal = Math.round(sum(some, 'kcal') / per), missing = [...new Set(leftOut(some).map(({ name }) => name))];
    const head = el('div', '', '', el('div', 'fc-hero-top', '', el('span', 'fc-label', day ? words.total : words.average),
      el('span', 'fc-chip', `${fill(words.meals, some.length)} · ${day ? Math.round(sum(some, 'grams')) + ' g' : fill(words.days, days)}`)),
      el('div', 'fc-hero-kcal', least(some) + kcal, el('small', '', 'kcal')));
    if (some.every(({ cooking }) => Number.isFinite(cooking))) {  // not kept with the first logged meals
      const cooked = Math.round(some.reduce((all, { cooking }) => all + cooking, 0) / per);
      head.append(el('div', 'fc-split-badges', '', el('span', 'fc-split-pill fc-split-vis', fill(words.food, kcal - cooked)),
        el('span', 'fc-split-pill fc-split-rec', fill(words.cooking, cooked))));
    }
    if (missing.length) {
      head.append(el('div', 'fc-left-out', fill(words.left_out, missing.slice(0, 5).join(words.and) + (missing[5] ? '…' : ''))));
    }
    const colours = el('div', 'fc-bar'), cards = el('div', 'fc-macro-cards');
    const whole = macros.reduce((all, [key, , , perGram]) => all + sum(some, key) * perGram, 0) || 1;
    for (const [key, name, colour, perGram] of macros) {
      const share = el('div'), dot = el('span', 'fc-dot');
      share.style.cssText = `width:${100 * sum(some, key) * perGram / whole}%;background:${colour}`;
      dot.style.background = colour;
      colours.append(share);
      cards.append(el('div', 'fc-macro-card', '', el('div', 'lbl', '', dot, name),
        el('div', 'val', (sum(some, key) / per).toFixed(1), el('small', '', 'g'))));
    }
    return el('section', 'fc-hero', '', el('div', 'fc-hero-grid', '', head,
      el('div', 'fc-hero-macros', '', el('div', 'fc-sublabel', words.macros_head), colours, cards)));
  };
  const others = (some, day) => {  // the other nutrients, when at least one of the meals has them
    const { words, nutrients } = root.page, known = some.filter((meal) => meal.nutrients);
    if (!known.length) return [];
    const per = day ? 1 : new Set(some.map(dayOf)).size;
    let partial = false;
    const lines = nutrients.map(([key, name, unit, digits]) => {
      const values = some.map((meal) => meal.nutrients?.[key] ?? [0, true]), more = values.some(([, lacks]) => lacks);
      partial ||= more;
      const amount = (values.reduce((all, [value]) => all + value, 0) / per).toFixed(digits);
      return el('div', 'fc-nut', '', el('div', '', name), el('b', '', `${more ? '≥ ' : ''}${amount} ${unit}`));
    });
    const head = el('h3', '', words.others, el('small', '', day ? words.total : words.average));
    return [el('section', 'others', '', head, el('div', '', '', ...lines),
      ...(partial ? [el('p', 'note', words.partial)] : []))];
  };

  const mark = (node, day, some) => {  // what a day of the calendar says besides its photo
    const { words, lang } = root.page;
    if (day === today()) {
      node.classList.add('today');
      node.setAttribute('aria-current', 'date');
    }
    if (some) {
      node.title = [dayName(day, lang), fill(words.meals, some.length), energy(some)].join(' · ');
      node.setAttribute('aria-label', node.title);
    }
    return node;
  };
  const drawMonth = ({ from, until }, days) => {
    const { lang } = root.page, grid = el('div', 'month'), nameOf = new Intl.DateTimeFormat(lang, { weekday: 'short' });
    const begin = period('week', from, first()).from;
    for (let n = 0; n < 7; n += 1) grid.append(el('span', 'weekday', nameOf.format(noon(move(begin, n)))));
    for (let day = begin; day < from; day = move(day, 1)) grid.append(el('span'));
    for (let day = from; day < until; day = move(day, 1)) {
      const some = days.get(day), date = day, node = some ? button('date', '', () => go(date)) : el('span', 'date none');
      const number = el('b', '', String(Number(day.slice(8))));
      if (some) {
        const photo = el('span', 'photo');
        cover(some, photo);
        node.append(photo, number, el('span', 'kcal', least(some).trim() + Math.round(sum(some, 'kcal'))));
      } else {
        node.append(number);
      }
      grid.append(mark(node, day, some));
    }
    return grid;
  };
  const drawLines = (lines) => {  // a bar for each day or month, all on one scale
    const most = Math.max(...lines.map(({ value }) => value));
    return el('div', 'lines', '', ...lines.map(({ name, note, some, value, text, where, thumbs = [] }) => {
      const node = some ? button('line', '', () => go(where)) : el('div', 'line none');
      node.append(el('span', '', '', el('b', '', name), ...(note ? [el('small', '', note)] : [])));
      if (some) {
        const level = el('i');
        level.style.setProperty('--part', value / (most || 1));
        node.append(el('span', '', '', ...(thumbs.length ? [el('span', 'thumbs', '', ...thumbs)] : []),
          el('span', 'level', '', level, text)));
      }
      return node;
    }));
  };
  const drawWeek = ({ from, until }, days) => {
    const lines = [], [nameOf, dateOf] = [{ weekday: 'short' }, { month: 'numeric', day: 'numeric' }].map((options) => (
      new Intl.DateTimeFormat(root.page.lang, options)));
    for (let day = from; day < until; day = move(day, 1)) {
      const some = days.get(day);
      const thumbs = (some ?? []).slice(0, 5).map(({ id }) => {
        const photo = el('span', 'photo');
        picture(id, photo);
        return photo;
      });
      if (some?.length > 5) thumbs.push(el('small', '', `+${some.length - 5}`));
      lines.push({ name: nameOf.format(noon(day)), note: dateOf.format(noon(day)), some, thumbs, where: day,
        value: some ? sum(some, 'kcal') : 0, text: some && energy(some) });
    }
    const node = drawLines(lines);
    [...node.children].forEach((line, i) => mark(line, move(from, i), days.get(move(from, i))));
    return node;
  };
  const drawYear = (_, days) => {  // from the first month with a meal to the last
    const { words, lang } = root.page, nameOf = new Intl.DateTimeFormat(lang, { month: 'short' }), lines = [], logged = [...days.keys()];
    for (let month = logged[0]?.slice(0, 8) + '01'; month <= logged.at(-1); month = move(month, 0, 1)) {
      const inMonth = [...days].filter(([day]) => day.slice(0, 7) === month.slice(0, 7)), some = inMonth.flatMap(([, meals]) => meals);
      const value = sum(some, 'kcal') / (inMonth.length || 1);
      lines.push({ name: nameOf.format(noon(month)), note: some.length ? fill(words.meals, some.length) : '', value,
        some: some.length ? some : undefined, where: month.slice(0, 7), text: `${least(some)}${Math.round(value)} kcal` });
    }
    return drawLines(lines);
  };

  const drawView = (shown) => {
    const { words } = root.page, meals = read(), within = (meal) => dayOf(meal) >= shown.from && dayOf(meal) < shown.until;
    const some = meals.filter(within), days = byDay(some), day = shown.kind === 'day';
    const add = some.length ? [summary(some, day)] : [], parts = [];
    const lead = el('p', 'lead', some.length ? words.leads[shown.kind] : meals.length || gone ? words.none : words.empty);
    if (day) {
      const rows = [...some, ...(gone && within(gone.meal) ? [gone.meal] : [])].sort((a, b) => a.at.localeCompare(b.at)).map(row);
      parts.push(...add, lead, ...rows);
    } else {
      parts.push(lead, { week: drawWeek, month: drawMonth, year: drawYear }[shown.kind](shown, days), ...add);
    }
    const tools = el('div', 'tools');
    if (meals.length && !sure) {
      tools.append(button('', words.export, () => save(new File([csv(read(), words.columns)],
        `FoodCal_${today()}.csv`, { type: 'text/csv' }))), button('', words.clear, () => {
        sure = true;
        draw();
      }));
    } else if (meals.length) {
      tools.append(button('danger', fill(words.clear_sure, meals.length), () => {
        sure = false;
        gone = null;
        onShelf('readwrite', (store) => store.clear()).catch(() => {});
        write([]);
      }), button('', words.cancel, () => {
        sure = false;
        draw();
      }));
    }
    view.replaceChildren(...parts, ...others(some, day), ...(meals.length ? [tools,
      el('p', 'note', words.note + (webkit ? ' ' + words.note_webkit : ''))] : []));
  };

  const numbers = ({ dishes }) => {  // of a meal without its page: logged before pages were kept, or no room for one
    const line = (tag, cells) => el('tr', '', '', ...cells.map((text) => el(tag, '', String(text ?? '—'))));
    return el('table', 'plain', '', line('th', root.page.words.columns.slice(2)), ...dishes.map((dish) => (
      line('td', ['name', 'grams', 'kcal', 'protein', 'carb', 'fat'].map((key) => dish[key])))));
  };
  const drawMeal = async (id) => {
    const { words } = root.page, meal = read().find((some) => some.id === id);
    const [, whole] = meal ? await onShelf('readonly', (store, part) => (part === 'page' ? store.get(id) : null)).catch(() => []) : [];
    if (at() !== id) return;  // left meanwhile
    labels.splice(0).forEach((stop) => stop());
    if (!whole) {
      one.replaceChildren(el('p', meal ? 'plain' : 'empty', meal ? words.no_page : words.missing), ...(meal ? [numbers(meal)] : []));
      return;
    }
    const plate = el('section', 'card');
    const frames = whole.photos.map((photo) => {
      const frame = page('<div class="fc-labels"></div>');
      plate.append(page(photo.head), frame, page(photo.foot));
      return frame;
    });
    one.replaceChildren(page(whole.summary), el('div', 'halves', '',
      el('div', '', '', plate, page(whole.dishes, 'card')), page(whole.nutrition)), page(whole.notes));
    whole.photos.forEach((photo, i) => labels.push(drawLabels({ data: photo, parentElement: frames[i] })));
  };

  const draw = (returned) => {
    const { words, lang, links } = root.page, where = at();
    if (!apart) opener.lastChild.textContent = words.open;
    if (!where) {
      if (box.open) box.close();
      before = undefined;
      return;
    }
    const shown = periodAt(where, first()), meal = shown ? null : read().find(({ id }) => id === where);
    const deep = inside() || !shown;  // there is somewhere to go back to
    const link = el('a', 'link', el('span', '', apart ? words.home : words.window));
    link.href = apart ? links.home : links.apart + '#' + where;
    if (!apart) {
      Object.assign(link, { target: '_blank', rel: 'noopener', title: words.window }).append('\u00a0↗');
      link.setAttribute('aria-label', words.window);  // on a phone only the arrow is left
    }
    bar.replaceChildren(...(deep ? [button('back', '‹ ' + words.back, back)] : []),
      el('h2', '', meal ? `${dayName(dayOf(meal), lang)} ${meal.at.slice(11)}` : words.title), link);
    if (!apart) {
      const close = button('close', '×', leave);
      close.title = words.close;
      close.setAttribute('aria-label', words.close);
      bar.append(close);
      box.setAttribute('aria-label', words.title);
    }
    const moved = before !== where;
    if (moved && before) tops.set(before, scroller().scrollTop);
    if (moved) sure = false;  // asked again: the button to delete everything must not wait on another page
    root.classList.toggle('inside', deep);
    box.classList.toggle('wide', !shown);
    nav.hidden = view.hidden = !shown;
    one.hidden = Boolean(shown);
    if (!apart && !box.open) box.showModal();
    if (shown) {
      if (shown.kind === 'day') seen = shown.from;
      drawNav(shown);
      drawView(shown);
    } else {
      drawMeal(where);
    }
    if (moved) scroller().scrollTop = (returned === true && tops.get(where)) || 0;
    before = where;
  };
  return { draw, open };
};

export default function (component) {
  const { data, parentElement } = component;
  const root = parentElement.querySelector('.fc-history');
  root.page = data;
  const { draw, open } = (root.view ??= build(root));
  root.stop?.();
  const unfollow = follow(() => draw()), step = () => draw(true);
  window.addEventListener('popstate', step);
  window.addEventListener(SHOW, open);
  root.stop = () => {
    unfollow();
    window.removeEventListener('popstate', step);
    window.removeEventListener(SHOW, open);
  };
  draw();
  return () => root.stop();
}
"""


def history_view(key, data):
    """The button at the top of the page with its window or, when data['apart'], the log right on the page. data: see
    app.history_data; the server only sends texts and addresses."""
    # Registered on every call, like the corner picker: each Streamlit runtime has its own registry. It shares the
    # page's styles, which a kept result page needs.
    st.components.v2.component('fc_history', html=HTML, css=CSS, js=JS, isolate_styles=False)(
        key=key, width='stretch' if data['apart'] else 'content', data=data)
