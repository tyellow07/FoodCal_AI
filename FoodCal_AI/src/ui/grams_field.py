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
        '<span class="unit"></span><button type="button">+</button></div>')

# 16 px: an iPhone zooms the page in on a field with smaller text.
CSS = """
.fc-grams { display: flex; align-items: center; height: 40px; box-sizing: border-box; border-radius: 8px; overflow: hidden;
  border: 1px solid #E6E2DA; background: var(--st-secondary-background-color); color: var(--st-text-color);
  font-family: inherit; }
.fc-grams.compact { height: 34px; border-radius: 7px; background: #FFFFFF; }
.fc-grams:focus-within { border-color: var(--st-primary-color); }
.fc-grams input { flex: 1 1 0; width: 0; min-width: 0; padding: 0 1px; border: 0; outline: 0; background: none;
  color: inherit; font: inherit; font-size: 16px; font-variant-numeric: tabular-nums; text-align: center; }
.fc-grams input::placeholder { color: inherit; opacity: 0.65; font-size: 14px; }
.fc-grams.compact input::placeholder { font-size: 13.5px; }
.fc-grams .unit { display: none; flex: 0 0 auto; font-size: 12.5px; color: #636761; padding: 0 2px 0 1px; user-select: none; }
.fc-grams.has-unit .unit { display: inline; }
.fc-grams button { flex: 0 0 30px; height: 100%; padding: 0; border: 0; background: none; color: inherit; font: inherit;
  font-size: 18px; line-height: 1; cursor: pointer; touch-action: manipulation; }
.fc-grams.compact button { flex: 0 0 26px; font-size: 16px; }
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
  const unit = root.querySelector('.unit');
  const [less, more] = root.querySelectorAll('button');
  const first = !root.page;
  // What the page last said; the listeners below are set once and read it from here.
  root.page = { data, setStateValue, estimate: data.estimate ?? root.page?.estimate ?? 0 };
  root.className = 'fc-grams' + (data.compact ? ' compact' : '') + (data.unit ? ' has-unit' : '');
  unit.textContent = data.unit || '';
  input.placeholder = data.hint;
  input.setAttribute('aria-label', data.label);
  less.setAttribute('aria-label', data.less);
  more.setAttribute('aria-label', data.more);
  if (!first) {
    if (data.rev !== root.rev) {  // server-side sync (e.g. total scaled, ingredient changed, or reset to estimate)
      root.rev = data.rev;
      clearTimeout(root.timer);
      root.timer = 0;
      input.value = data.grams ?? '';
      root.sent = data.grams ?? null;
    }
    return root.leave;
  }

  root.rev = data.rev ?? 0;
  root.seq = 0;
  input.value = data.grams ?? '';
  root.sent = data.grams ?? null;
  root.timer = 0;
  const read = () => {  // the number in the field, full-width digits too; null when there is none
    const number = parseFloat(input.value.normalize('NFKC').replace(',', '.').replace(/[^0-9.]/g, ''));
    return Number.isFinite(number) ? Math.min(Math.round(number), root.page.data.max) : null;
  };
  const send = () => {
    clearTimeout(root.timer);
    root.timer = 0;
    const grams = read();
    if (grams === root.sent) return;
    root.sent = grams;
    root.seq += 1;
    root.page.setStateValue('grams', grams);
    root.page.setStateValue('seq', root.seq);
  };
  const later = () => {
    clearTimeout(root.timer);
    root.timer = setTimeout(send, WAIT);
  };
  const done = () => {
    input.value = read() ?? '';
    send();
  };
  const step = (by) => {
    input.value = Math.min(Math.max((read() ?? root.page.estimate) + by, 0), root.page.data.max);
    later();
  };
  input.addEventListener('input', later);
  input.addEventListener('blur', done);
  input.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && !ev.isComposing) done();
    if (ev.key !== 'ArrowUp' && ev.key !== 'ArrowDown') return;
    ev.preventDefault();
    step(ev.key === 'ArrowUp' ? root.page.data.step : -root.page.data.step);
  });
  for (const [button, sign] of [[less, -1], [more, 1]]) {
    button.addEventListener('mousedown', (ev) => ev.preventDefault());  // the field keeps the focus and the number pad
    button.addEventListener('click', () => step(sign * root.page.data.step));
  }
  // A number still waiting goes out before whatever is pressed next, so it cannot interrupt that.
  const elsewhere = (ev) => { if (root.timer && !ev.composedPath().includes(root)) send(); };
  document.addEventListener('pointerdown', elsewhere, true);
  root.leave = () => {
    clearTimeout(root.timer);
    document.removeEventListener('pointerdown', elsewhere, true);
  };
  return root.leave;
}
"""


_UNSET = object()


def typed_grams(key):
    """The weight typed in the field of that key, a whole number from 0 to MAX_GRAMS; None while it is empty."""
    grams = (st.session_state.get(key) or {}).get('grams')
    known = isinstance(grams, (int, float)) and not isinstance(grams, bool) and 0 <= grams <= MAX_GRAMS
    return round(grams) if known else None


NO_SIGNAL = (None, None)


def typed_signal(key):
    """(grams, seq) from the grams_field component so re-typing a previous value after a server sync is still detected.

    NO_SIGNAL: the field has sent nothing since it was drawn, which is also how it reads after it was off the page for a
    while. That is not the person emptying it: an emptied field comes with its seq.
    """
    raw = st.session_state.get(key)
    seq = raw.get('seq') if isinstance(raw, dict) else None
    return typed_grams(key), seq


def grams_field(key, estimate, hint, label, less, more, *, value=_UNSET, rev=0, compact=False, unit='',
                step=STEP_GRAMS):
    """Draw the field. estimate: grams − and + start from (None without one); hint: the text of an empty field;
    label, less and more name the field and its two buttons for a screen reader. rev bumps only when the server
    intentionally overwrites the displayed value (proportional scaling, sum sync, or reset)."""
    shown = typed_grams(key) if value is _UNSET else value
    # Registered on every call, like the corner picker: each Streamlit runtime has its own registry.
    st.components.v2.component('fc_grams_field', html=HTML, css=CSS, js=JS)(
        key=key, width='stretch', on_grams_change=lambda: None, on_seq_change=lambda: None,
        data={'grams': shown, 'estimate': None if estimate is None else int(estimate), 'hint': hint,
              'label': label, 'less': less, 'more': more, 'max': MAX_GRAMS, 'step': step,
              'rev': rev, 'compact': bool(compact), 'unit': unit})
