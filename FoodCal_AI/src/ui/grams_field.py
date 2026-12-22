"""The weight of one dish: a number field with − and + whose number counts while it is still being typed.

Streamlit's own number field sends its value only after Enter or a tap elsewhere, and its − and + do nothing while it
is empty, so a changed weight looked ignored. This one (st.components.v2, inline HTML/CSS/JS, no build step, like the
corner picker) sends the number shortly after the last key, starts − and + from the estimate, and opens the number pad
on a phone. An emptied field goes back to the estimate.
"""
import streamlit as st

MAX_GRAMS = 5000
STEP_GRAMS = 10

HTML = ('<div class="fc-grams"><button type="button">−</button>'
        '<input type="text" inputmode="numeric" enterkeyhint="done" autocomplete="off">'
        '<button type="button">+</button></div>')

# 16 px: an iPhone zooms the page in on a field with smaller text.
CSS = """
.fc-grams { display: flex; height: 40px; box-sizing: border-box; border-radius: 8px; overflow: hidden;
  border: 1px solid transparent; background: var(--st-secondary-background-color); color: var(--st-text-color);
  font-family: inherit; }
.fc-grams:focus-within { border-color: var(--st-primary-color); }
.fc-grams input { flex: 1 1 0; width: 0; min-width: 0; padding: 0; border: 0; outline: 0; background: none;
  color: inherit; font: inherit; font-size: 16px; text-align: center; }
.fc-grams input::placeholder { color: inherit; opacity: 0.7; }
.fc-grams button { flex: 0 0 38px; padding: 0; border: 0; background: none; color: inherit; font: inherit;
  font-size: 20px; line-height: 1; cursor: pointer; touch-action: manipulation; }
.fc-grams button:hover { color: var(--st-primary-color); }
.fc-grams button:active { background: rgba(128, 128, 128, 0.18); }
.fc-grams button:focus-visible { outline: 2px solid var(--st-primary-color); outline-offset: -2px; }
"""

JS = """
const WAIT = 700;  // ms after the last key or press, so that a number counts once and not digit by digit

export default function (component) {
  const { data, setStateValue, parentElement } = component;
  const root = parentElement.querySelector('.fc-grams');
  const input = root.querySelector('input');
  const [less, more] = root.querySelectorAll('button');
  const first = !root.page;
  // What the page last said; the listeners below are set once and read it from here.
  root.page = { data, setStateValue, estimate: data.estimate ?? root.page?.estimate ?? 0 };
  input.placeholder = data.hint;
  input.setAttribute('aria-label', data.label);
  less.setAttribute('aria-label', data.less);
  more.setAttribute('aria-label', data.more);
  if (!first) return root.leave;  // the number belongs to the person: a rerun of the page never writes over it

  input.value = data.grams ?? '';
  let sent = data.grams ?? null;
  let timer = 0;
  const read = () => {  // the number in the field, full-width digits too; null when there is none
    const number = parseFloat(input.value.normalize('NFKC').replace(',', '.').replace(/[^0-9.]/g, ''));
    return Number.isFinite(number) ? Math.min(Math.round(number), data.max) : null;
  };
  const send = () => {
    clearTimeout(timer);
    timer = 0;
    const grams = read();
    if (grams === sent) return;
    sent = grams;
    root.page.setStateValue('grams', grams);
  };
  const later = () => {
    clearTimeout(timer);
    timer = setTimeout(send, WAIT);
  };
  const done = () => {
    input.value = read() ?? '';
    send();
  };
  const step = (by) => {
    input.value = Math.min(Math.max((read() ?? root.page.estimate) + by, 0), data.max);
    later();
  };
  input.addEventListener('input', later);
  input.addEventListener('blur', done);
  input.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && !ev.isComposing) done();
    if (ev.key !== 'ArrowUp' && ev.key !== 'ArrowDown') return;
    ev.preventDefault();
    step(ev.key === 'ArrowUp' ? data.step : -data.step);
  });
  for (const [button, by] of [[less, -data.step], [more, data.step]]) {
    button.addEventListener('mousedown', (ev) => ev.preventDefault());  // the field keeps the focus and the number pad
    button.addEventListener('click', () => step(by));
  }
  // A number still waiting goes out before whatever is pressed next, so it cannot interrupt that.
  const elsewhere = (ev) => { if (timer && !ev.composedPath().includes(root)) send(); };
  document.addEventListener('pointerdown', elsewhere, true);
  root.leave = () => {
    clearTimeout(timer);
    document.removeEventListener('pointerdown', elsewhere, true);
  };
  return root.leave;
}
"""


def typed_grams(key):
    """The weight typed in the field of that key, a whole number from 0 to MAX_GRAMS; None while it is empty."""
    grams = (st.session_state.get(key) or {}).get('grams')
    known = isinstance(grams, (int, float)) and not isinstance(grams, bool) and 0 <= grams <= MAX_GRAMS
    return round(grams) if known else None


def grams_field(key, estimate, hint, label, less, more):
    """Draw the field. estimate: grams − and + start from (None without one); hint: the text of an empty field;
    label, less and more name the field and its two buttons for a screen reader."""
    # Registered on every call, like the corner picker: each Streamlit runtime has its own registry.
    st.components.v2.component('fc_grams_field', html=HTML, css=CSS, js=JS)(
        key=key, width='stretch', on_grams_change=lambda: None,
        data={'grams': typed_grams(key), 'estimate': None if estimate is None else int(estimate), 'hint': hint,
              'label': label, 'less': less, 'more': more, 'max': MAX_GRAMS, 'step': STEP_GRAMS})
