"""What sees a chosen photo through Streamlit's upload box, in the visitor's browser.

On its own the box loses a photo without a word when the connection to the server has dropped, which phones do all the
time: the page sleeps while the camera or the gallery is open, and the photo comes back to a page that is still
reconnecting. This script keeps the chosen photo, says in the page's language what is going on, and gives the photo to
the box again once the connection is back. Streamlit's box still does the sending; the photo goes nowhere else.
"""
import streamlit as st

HTML = """
<div class="fc-watch">
  <span class="ring" aria-hidden="true"></span>
  <span class="now" role="status"></span>
  <span class="more"></span>
  <span class="ways"><button type="button" class="again"></button><button type="button" class="other"></button></span>
</div>
"""

CSS = """
.fc-watch { display:none; }
.fc-watch[data-look] { display:flex; flex-wrap:wrap; align-items:center; gap:.4rem .8rem; font-size:15px; line-height:1.5;
  color:var(--fc-ink); }
[data-fc-busy] [data-testid="stFileUploader"] { display:none; }  /* this takes the box's place meanwhile */
.fc-watch[data-look="busy"] { flex-direction:column; flex-wrap:nowrap; justify-content:center; min-height:200px;
  padding:1.2rem 1rem; text-align:center; border:1.5px dashed #BDD0C2; border-radius:14px; background:#F8FAF8; }
.fc-watch .ring { display:none; flex:0 0 auto; width:34px; height:34px; border-radius:50%; border:3px solid #D5E2D8;
  border-top-color:var(--fc-green); animation:fc-watch-turn 1s linear infinite; }
.fc-watch[data-look="busy"] .ring { display:block; }
@keyframes fc-watch-turn { to { transform:rotate(1turn); } }
@media (prefers-reduced-motion: reduce) { .fc-watch .ring { animation-duration:4s; } }
.fc-watch[data-look="busy"] .now { font-weight:650; max-width:32rem; }
.fc-watch .more { color:var(--fc-muted); font-size:14px; max-width:32rem; }
.fc-watch .ways { display:flex; gap:.6rem; }
.fc-watch button { min-height:40px; padding:.35rem 1.1rem; border-radius:10px; border:1px solid #D9D7D0; background:#fff;
  color:var(--fc-ink); font:inherit; cursor:pointer; }
.fc-watch :is(.more, .ways, button)[hidden] { display:none; }
.fc-watch .again { background:var(--fc-green); border-color:var(--fc-green); color:#fff; font-weight:600; }
.fc-watch[data-look="bad"], .fc-watch[data-look="note"] { margin-top:.6rem; padding:.7rem .9rem; border-radius:12px; }
.fc-watch[data-look="bad"] { background:#FBEDEA; }
.fc-watch[data-look="note"] { background:#F1EFEA; color:var(--fc-muted); }
/* the optional photos have a low box */
.st-key-fc_side_drop .fc-watch[data-look="busy"], .st-key-fc_profile_drop .fc-watch[data-look="busy"] {
  min-height:70px; padding:.7rem .8rem; gap:.3rem; border-color:#C7D4C9; font-size:14px; }
.st-key-fc_side_drop .fc-watch .ring, .st-key-fc_profile_drop .fc-watch .ring { width:22px; height:22px; }
@media (max-width: 640px) { .st-key-fc_upload .fc-watch[data-look="busy"] { min-height:164px; } }
"""

PLAN_JS = r"""
const TRIES = 4;  // how often one photo is handed over before the visitor is asked
// What a chosen photo needs now. tries: how often it was handed over; lost: the connection dropped since.
// linked: connected to the server; row: what the box shows of the photo; busy: the server is working on the page.
// still: ms since any of these changed; asked: ms since the server was last asked whether it is there.
const plan = ({ tries, lost }, { linked, row, busy }, still, asked) => {
  if (!linked) return 'offline';
  if (row === 'sending') return 'sending';  // never cut off: on a slow network it would start over for ever
  const stuck = row === 'failed' ? still > 800 * tries  // refused, or cut off on the way
    : row === 'there' ? !busy && still > 2000           // it arrived, and yet the page did not go on
      : lost || still > 12000;                          // nobody said where to send it
  if (tries >= TRIES && (stuck || row === 'failed')) return 'failed';
  if (stuck) return 'send';
  if (row === 'failed') return 'again';
  if (still > 8000 && asked > 12000) return 'ask';
  return row ? 'opening' : 'sending';
};
"""

JS = PLAN_JS + r"""
const photos = (window.fcPhotos ??= {});  // the photo chosen in each box; it outlives a box that is drawn anew
const PATIENCE = 4000;  // ms; with twelve uploads at once on a tenth of a CPU the server answered within 0.5 s

export default function (component) {
  const { data, parentElement } = component;
  const root = parentElement.querySelector('.fc-watch'), box = root.closest('[class*="st-key-fc_box_"]');
  const first = !root.data, { kind } = data;
  root.data = data;
  if (!first) return () => root.end();
  const [now, more, ways, again, other] = ['.now', '.more', '.ways', '.again', '.other'].map((name) => root.querySelector(name));
  const app = document.querySelector('[data-testid="stApp"]');
  const input = () => box.querySelector('input[type="file"]');
  const clear = () => box.querySelectorAll('[data-testid="stFileChipDeleteBtn"] button').forEach((one) => one.click());
  const seen = () => {
    const chip = [...box.querySelectorAll('[data-testid="stFileChip"]')].at(-1);
    return {
      linked: app.dataset.testConnectionState === 'CONNECTED' && input()?.disabled === false,
      row: !chip ? '' : chip.getAttribute('aria-invalid') === 'true' ? 'failed'
        : chip.querySelector('[data-testid="stFileChipIconSpinner"]') ? 'sending' : 'there',
      busy: app.dataset.testScriptState !== 'notRunning',
    };
  };
  let last = Date.now(), still = 0, asked = 0, sign = '', handing = false, away = 0, says = '', left = false;
  const ask = () => {  // is the connection still alive? Streamlit makes a new one when the server does not answer in time
    asked = 0;
    window.postMessage({ stCommVersion: 1, type: 'SEND_APP_HEARTBEAT', ackTimeoutMilliseconds: PATIENCE },
      window.location.origin);
  };

  const put = (one, text, hidden = !text) => {
    if (one.textContent !== text) one.textContent = text;
    one.hidden = hidden;
  };
  const show = (look, text = '', small = '', offer = []) => {  // look: busy (in the box's place), bad or note (below it)
    if (look) root.dataset.look = look; else delete root.dataset.look;
    box.toggleAttribute('data-fc-busy', look === 'busy');
    put(now, text);
    put(more, small);
    put(again, root.data.words.again_button, !offer.includes('again'));
    put(other, root.data.words.cancel, !offer.includes('other'));
    ways.hidden = again.hidden && other.hidden;
  };
  const hand = (photo) => {  // as if it had just been chosen in the box
    Object.assign(photo, { tries: photo.tries + 1, lost: false });
    still = 0;
    handing = true;
    try {
      const bag = new DataTransfer();
      bag.items.add(photo.file);
      input().files = bag.files;
      input().dispatchEvent(new Event('change', { bubbles: true }));
      ask();
    } catch { photo.tries = TRIES; }  // a browser too old for this: the visitor is asked
    handing = false;
  };
  const look = () => {
    const view = seen(), photo = photos[kind], { words } = root.data;
    const passed = Math.min(Date.now() - last, 1000);  // a phone that slept has not been waiting
    last = Date.now();
    [still, asked] = [still + passed, asked + passed];
    if (sign !== JSON.stringify(view)) [sign, still] = [JSON.stringify(view), 0];
    if (!photo) {
      if (left && view.row) clear();  // the box is itself again; it cannot be cleared while the connection is down
      show(says ? 'bad' : !view.linked && still > 1500 ? 'note' : '', says ? words[says] : words.idle);
      return;
    }
    photo.time += passed;
    let state = photo.over ? 'failed' : plan(photo, view, still, asked);
    if (state === 'offline') photo.lost = true;
    if (state === 'ask') {
      ask();
      state = view.row ? 'opening' : 'sending';
    }
    if (state === 'send') {
      hand(photo);
      state = 'again';
    }
    if (state === 'failed') {
      if (!photo.over) clear();
      photo.over = true;
      show('bad', words.failed, '', ['again']);
      return;
    }
    if (state === 'sending' && photo.tries > 1) state = 'again';
    show('busy', words[state], photo.time > 8000 ? words.slow.replace('{s}', Math.round(photo.time / 1000)) : '',
      [photo.time > 5000 && 'other', state !== 'offline' && still > 45000 && 'again']);
  };
  const chosen = (file) => {
    if (handing || !file) return;
    [says, still] = [file.size > root.data.limit ? 'too_large' : '', 0];
    left = says !== '';
    if (left) delete photos[kind];
    else photos[kind] = { file, turn: root.data.turn, tries: 1, time: 0, lost: false };
    if (!left && seen().linked) ask();
    look();
  };

  // A box drawn anew with an older photo at hand: either the visitor went on to choose another one, or the server knows
  // nothing of it any more (it restarted, or the phone was away for long). Then the photo is sent once more.
  const old = photos[kind];
  if (old && root.data.turn > old.turn) delete photos[kind];
  else if (old) {  // with a new count, unless it was only just sent: a photo may be what brings the server down
    Object.assign(old, { turn: root.data.turn, lost: true, time: 0, tries: Date.now() - old.left > 60000 ? 1 : old.tries });
  }

  const stop = new AbortController(), { signal } = stop;
  box.addEventListener('change', ({ target }) => {
    if (target === input()) chosen(target.files[0]);
  }, { capture: true, signal });
  box.addEventListener('drop', (event) => {
    event.preventDefault();  // the box ignores it without a connection, and the browser would open the photo instead
    chosen(event.dataTransfer?.files[0]);
  }, { capture: true, signal });
  box.addEventListener('dragover', (event) => event.preventDefault(), { signal });
  again.addEventListener('click', () => {
    Object.assign(photos[kind], { over: false, tries: 0, time: 0, lost: true });
    still = 0;
    clear();
    look();
  }, { signal });
  other.addEventListener('click', () => {
    delete photos[kind];
    left = true;
    look();
  }, { signal });
  document.addEventListener('visibilitychange', () => {  // back from the camera
    if (document.hidden) away = Date.now();
    else if (Date.now() - away > 3000 && seen().linked) ask();
  }, { signal });
  const clock = setInterval(look, 250);
  root.end = () => {
    clearInterval(clock);
    stop.abort();
    box.removeAttribute('data-fc-busy');
    if (kind !== 'top') delete photos[kind];
    else if (photos[kind]) photos[kind].left = Date.now();
  };
  look();
  return () => root.end();
}
"""


def watch_upload(key, data):
    """Draw it right after an upload box, both in one container whose key starts with fc_box_.

    data: {'kind': 'top' or the optional photo's name, 'turn': goes up when the visitor chooses another photo, 'limit':
    bytes, 'words': every text in the page's language}, see app.photo_box.
    """
    # Registered on every call, like the corner picker: each Streamlit runtime has its own registry. It shares the
    # page's styles, because it takes the place of a box it does not contain.
    st.components.v2.component('fc_photo_box', html=HTML, css=CSS, js=JS, isolate_styles=False)(
        key=key, width='stretch', data=data)
