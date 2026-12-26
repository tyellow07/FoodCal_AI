"""The meal log to look at: a window that floats over the app, and the same on a page of its own, /history.

The window opens from the button at the top of every page and after a meal is logged; its own button opens the page
(pages/history.py) in a new tab. A meal in the list opens as the whole result page it had, to read only.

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

.fc-history dialog { box-sizing: border-box; width: min(94vw, 760px); max-width: none; max-height: 90vh; max-height: 90dvh;
  padding: 0; overflow: hidden; border: 0; border-radius: 16px; background: var(--fc-bg); color: var(--fc-ink); }
.fc-history dialog[open] { display: flex; flex-direction: column; }
.fc-history dialog.wide { width: min(94vw, 1120px); height: 90vh; height: 90dvh; }
.fc-history dialog::backdrop { background: rgba(43, 45, 42, 0.62); }
.fc-history .bar { flex: 0 0 auto; display: flex; align-items: center; gap: 10px; padding: 12px 16px; }
.fc-history dialog .bar { border-bottom: 1px solid var(--fc-line); background: var(--fc-card); }
.fc-history .bar > :not(h2) { flex: 0 0 auto; }
.fc-history h2 { flex: 1 1 0; min-width: 0; margin: 0; padding: 0; font-size: 19px; font-weight: 700; line-height: 1.35; letter-spacing: 0;
  color: var(--fc-ink); }
.fc-history .bar .link { font-size: 14px; }
.fc-history .back { padding-left: 10px; color: var(--fc-green); font-weight: 600; }
.fc-history .close { width: 40px; padding: 0; font-size: 22px; line-height: 1; }
.fc-history dialog .body { flex: 1 1 auto; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 14px 16px 18px; }
.fc-history p { margin: 0; }
.fc-history :is(.lead, .note, .plain) { color: var(--fc-muted); font-size: 14px; }
.fc-history .lead { margin-bottom: 10px; }
.fc-history .empty { padding: 2.2rem 0; color: var(--fc-muted); text-align: center; }

.fc-history .day { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 0 12px; padding: 12px 0 4px;
  font-weight: 700; font-variant-numeric: tabular-nums; }
.fc-history small { font-size: 13.5px; font-weight: 400; color: var(--fc-muted); word-break: keep-all; }
.fc-history .day small { flex: 1 0 100%; }
.fc-history .meal { display: flex; align-items: center; gap: 2px; margin-bottom: 8px; border: 1px solid var(--fc-line);
  border-radius: 12px; background: var(--fc-card); font-variant-numeric: tabular-nums; }
.fc-history .meal:hover { border-color: var(--fc-green); }
.fc-history .meal .open { flex: 1 1 auto; min-width: 0; display: grid; grid-template-columns: 76px minmax(0, 1fr) auto 12px;
  gap: 1px 12px; align-content: center; padding: 8px 0 8px 8px; border: 0; background: none; text-align: left; color: inherit; }
.fc-history .photo { grid-area: 1 / 1 / 4 / 2; width: 76px; height: 76px; overflow: hidden; border-radius: 9px;
  background: var(--fc-surface) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23B9BDB4' stroke-width='1.4'%3E%3Ccircle cx='12' cy='12' r='8'/%3E%3Ccircle cx='12' cy='12' r='4.6'/%3E%3C/svg%3E") center / 38px no-repeat; }
.fc-history .photo img { display: block; width: 100%; height: 100%; object-fit: cover; }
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

.fc-history.apart .bar { padding-left: 0; padding-right: 0; }
@media (max-width: 900px) { .fc-history .halves { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 640px) {
  .fc-history .opener { gap: 6px; padding: 0 8px; font-size: 14.5px; }
  .fc-history dialog, .fc-history dialog.wide { width: calc(100vw - 12px); }
  .fc-history .bar { gap: 8px; padding: 10px 12px; }
  .fc-history h2 { font-size: 17.5px; }
  .fc-history dialog.wide .bar .link { width: 40px; padding: 0; }  /* the date needs the room */
  .fc-history dialog.wide .bar .link span { display: none; }
  .fc-history dialog .body { padding: 12px 12px 16px; }
  .fc-history dialog.wide .body { padding: 8px 8px 14px; }  /* as wide as on the page */
  .fc-history .card { padding: 1rem; }
  .fc-history .meal .open { gap: 1px 10px; }
}
"""

JS = STORE_JS + photo_labels.DRAW_JS + r"""
const DAYS = 14;  // days with meals shown at first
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
  const bar = el('div', 'bar'), list = el('div', 'list'), one = el('div', 'one'), body = el('div', 'body', '', list, one);
  const small = new Map(), labels = [];  // the photos of the list, and how to stop drawing on those of a meal
  let gone = null, all = false, sure = false, before, top = 0;

  // Where the visitor is: nowhere (the window is closed), at the 'list', or at a meal's id. Each is a step in the
  // browser's history, so the back button of a phone closes the window instead of leaving the page and its result.
  const at = () => (apart ? location.hash.slice(1) || 'list' : history.state?.foodcal);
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
  const back = () => {  // from a meal to the list
    if (history.state?.deep) return history.back();
    history.replaceState(null, '', location.pathname + location.search);  // the page was opened at this meal
    draw();
  };
  const leave = () => {
    if (history.state?.deep) history.go(-history.state.deep);
    else box.close();
  };
  const open = () => { if (!at()) go('list'); };

  const opener = button('opener', '', open);
  opener.innerHTML = CLOCK + '<span></span>';
  const box = apart ? root : document.createElement('dialog');
  box.append(bar, body);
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

  const names = ({ dishes }) => dishes.map(({ name }) => name).join(root.page.words.and);
  const parts = (some) => root.page.words.macros.map(([key, name]) => (  // a line breaks between them, never inside one
    `${name} ${Math.round(sum(some, key))} g`.replaceAll(' ', '\u00a0'))).join(' · ');
  const picture = async (id, place) => {
    if (!small.has(id)) {
      const [photo] = await onShelf('readonly', (store, part) => (part === 'small' ? store.get(id) : null)).catch(() => []);
      if (photo) small.set(id, photo);
    }
    if (small.has(id)) place.replaceChildren(Object.assign(new Image(), { src: small.get(id), alt: '' }));
  };
  const remove = (meal) => {
    gone = { meal, kept: onShelf('readwrite', (store) => {  // out of the browser at once; here until it is brought back
      const ask = store.get(meal.id);
      store.delete(meal.id);
      return ask;
    }).catch(() => []) };
    write(read().filter(({ id }) => id !== meal.id));
    list.querySelector('.undo')?.focus({ preventScroll: true });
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

  const drawList = () => {
    const { words, lang } = root.page, meals = read();
    if (!meals.length && !gone) {
      list.replaceChildren(el('p', 'empty', words.empty));
      return;
    }
    const days = byDay(gone ? [...meals, gone.meal] : meals), shown = all ? days : days.slice(0, DAYS);
    const blocks = shown.flatMap(([day, every]) => {
      const some = every.filter((meal) => meal !== gone?.meal);
      const head = el('div', 'day', el('span', '', dayName(day, lang)));
      if (some.length) head.append(el('span', '', `${fill(words.meals, some.length)} · ${energy(some)}`));
      if (some.length > 1) head.append(el('small', '', parts(some)));  // of one meal they stand right below
      return [head, ...every.map(row)];
    });
    const older = days.slice(shown.length).flatMap(([, every]) => every).length;
    const tools = el('div', 'tools');
    if (older) {
      tools.append(button('', fill(words.more, older), () => {
        all = true;
        draw();
      }));
    }
    if (meals.length && !sure) {
      tools.append(button('', words.export, () => save(new File([csv(read(), words.columns)],
        `FoodCal_${local(new Date()).slice(0, 10)}.csv`, { type: 'text/csv' }))), button('', words.clear, () => {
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
    list.replaceChildren(...(meals.length ? [el('p', 'lead', words.lead)] : []), ...blocks, tools,
      el('p', 'note', words.note + (webkit ? ' ' + words.note_webkit : '')));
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

  const draw = () => {
    const { words, lang, links } = root.page, where = at(), listed = where === 'list';
    if (!apart) opener.lastChild.textContent = words.open;
    if (!where) {
      if (box.open) box.close();
      before = undefined;
      return;
    }
    const meal = listed ? null : read().find(({ id }) => id === where);
    const link = el('a', 'link', el('span', '', apart ? words.home : words.window));
    link.href = apart ? links.home : links.apart + (listed ? '' : '#' + where);
    if (!apart) {
      Object.assign(link, { target: '_blank', rel: 'noopener', title: words.window }).append('\u00a0↗');
      link.setAttribute('aria-label', words.window);  // on a phone only the arrow is left
    }
    bar.replaceChildren(...(listed ? [] : [button('back', '‹ ' + words.back, back)]),
      el('h2', '', meal ? `${dayName(dayOf(meal), lang)} ${meal.at.slice(11)}` : words.title), link);
    if (!apart) {
      const close = button('close', '×', leave);
      close.title = words.close;
      close.setAttribute('aria-label', words.close);
      bar.append(close);
      box.setAttribute('aria-label', words.title);
    }
    if (before === 'list' && !listed) top = scroller().scrollTop;
    box.classList.toggle('wide', !listed);
    list.hidden = !listed;
    one.hidden = listed;
    if (!apart && !box.open) box.showModal();
    if (listed) drawList();
    else drawMeal(where);
    if (before !== where) scroller().scrollTop = listed && before ? top : 0;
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
  const unfollow = follow(draw);
  window.addEventListener('popstate', draw);
  window.addEventListener(SHOW, open);
  root.stop = () => {
    unfollow();
    window.removeEventListener('popstate', draw);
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
