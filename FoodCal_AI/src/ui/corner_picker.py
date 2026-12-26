"""Mark something on the photo by clicking or tapping: the card by its four corners, a food by a box.

A small Streamlit component (st.components.v2, inline HTML/CSS/JS, no build step). The corners are in the photo's own
pixels and go back to Python only once all of them are placed, so placing them does not rerun the page each time. The
card may lie at any angle, so it needs four corners; a food box needs two opposite ones, clicked or dragged.

On a phone the card is about as wide as a thumb, so its photo can be enlarged: with the buttons, with two fingers, or by
tapping the card first. While one of its corners is dragged, a loupe shows the spot that the finger hides.
"""
import streamlit as st

from src.portion.card_locator import order_card_corners
from .photo_labels import data_url

HTML = ('<div class="fc-corners"><p role="status"></p>'
        '<div class="frame"><svg class="photo"><image/><g></g></svg>'
        '<div class="loupe" hidden><svg><image/><g></g></svg></div></div>'
        '<div class="bar"><button type="button" class="smaller"></button><button type="button" class="larger"></button>'
        '<button type="button" class="reset"></button><button type="button" class="ok"></button></div></div>')

CSS = """
.fc-corners { font-family: inherit; font-size: 15px; line-height: 1.5; color: var(--fc-ink); }
.fc-corners p { margin: 0 0 8px; }
.fc-corners p.refused { padding: 6px 12px; border: 1px solid var(--fc-warm-line); border-radius: 8px;
  background: var(--fc-warm-soft); color: var(--fc-warm-ink); }
.fc-corners .frame { position: relative; overflow: hidden; border-radius: 8px;
  -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; }
.fc-corners svg { display: block; width: 100%; height: auto; }
.fc-corners .photo { cursor: crosshair; touch-action: none; }
.fc-corners.looking .photo { touch-action: pan-y; }  /* nothing to drag yet: one finger scrolls the page */
.fc-corners image { pointer-events: none; }  /* or a long press offers to save the picture */
.fc-corners circle { cursor: move; }
.fc-corners .loupe { position: absolute; top: 8px; left: 8px; width: 110px; height: 110px; overflow: hidden;
  border: 3px solid #fff; border-radius: 50%; background: #222; box-shadow: 0 1px 6px rgba(0, 0, 0, 0.45);
  pointer-events: none; }
.fc-corners .loupe.right { left: auto; right: 8px; }
.fc-corners .bar { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.fc-corners button { box-sizing: border-box; min-height: 44px; padding: 6px 14px; border-radius: 8px; cursor: pointer;
  border: 1px solid var(--fc-line); background: var(--fc-card); color: var(--fc-ink); font: inherit;
  touch-action: manipulation; }  /* or two quick presses enlarge the whole page */
.fc-corners button:focus-visible { outline: 2px solid var(--fc-green); outline-offset: 2px; }
.fc-corners .ok { min-width: 84px; border-color: var(--fc-green); background: var(--fc-green); color: #fff;
  font-weight: 600; }
@media (hover: hover) {  /* a phone would leave the last button that was touched like this */
  .fc-corners button:hover { border-color: var(--fc-green); color: var(--fc-green); }
  .fc-corners .ok:hover { background: var(--fc-green-hover); color: #fff; }
}
.fc-corners button:disabled { opacity: 0.45; pointer-events: none; }
@media (max-width: 640px) {
  .fc-corners button { flex: 1 1 auto; }
  .fc-corners [hidden] + .reset { flex: none; }  /* the only one, for the box of a food */
}
"""

# What each touch means, apart from the page: tested with node in tests/test_corner_picker.py. A finger is at [x, y] on
# the screen, in pixels from the frame's upper left; a corner is at [x, y] in the photo.
#
# One finger: a tap puts a corner, a drag moves the corner it began on, and any other drag moves the enlarged photo (or
# draws the box of a food). Two fingers only ever move and zoom the photo: what the first had begun is taken back.
MARKING_JS = r"""
const WANDER = 10;  // a finger that moves less has tapped
const CLOSEST = 8;  // times as large as the whole photo
const CALM = 300;  // ms after the photo moved in which a touch puts no corner: a double tap, or a finger that bounces
const far = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const within = (value, most) => Math.min(Math.max(value, 0), most);

const marking = ([W, H], need, points, touchScreen) => {
  // view: the part of the photo in the frame, by its left, top and width. wide: the frame's width on the screen.
  const me = { points, view: [0, 0, W], wide: W, moving: -1 };
  const fingers = new Map();
  let touch = null, moved = -CALM;
  let known = points.map((_, i) => i), last = -1;  // corners the page gave and nobody has put yet; the one put last

  const unit = () => me.view[2] / me.wide;  // photo pixels in one of the screen
  const under = ([x, y]) => [me.view[0] + x * unit(), me.view[1] + y * unit()];
  const inside = ([x, y]) => [within(x, W), within(y, H)];
  const put = (i, p) => {
    me.points = me.points.map((old, j) => (j === i ? inside(p) : old));
    [known, last] = [known.filter((j) => j !== i), i];
  };
  // The view of this width that has the photo's p at s in the frame, as near as the photo's edges allow.
  const seen = (p, s, width) => {
    const w = Math.min(Math.max(width, W / CLOSEST), W), u = w / me.wide;
    return [within(p[0] - s[0] * u, W - w), within(p[1] - s[1] * u, H - w * H / W), w];
  };
  const middle = () => [me.wide / 2, me.wide * H / W / 2];
  const held = () => {  // the middle of the first two fingers, or the only one, and how far apart they are
    const [a, b = a] = fingers.values();
    return [[(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], far(a, b)];
  };
  const grip = () => {  // from now on the fingers move the photo
    const [s, apart] = held();
    me.moving = -1;
    touch = { photo: under(s), from: s, apart, width: me.view[2] };
  };
  const undo = () => {
    if (touch?.before) [me.points, known] = touch.before;
  };
  const tap = (s) => {
    const p = under(s);
    if (me.points.length < need) me.points = [...me.points, inside(p)];
    else if (need === 2) me.points = [inside(p)];
    else {  // all are there: the nearest comes, but first of all one that nobody has put
      const free = known.length ? known : me.points.map((_, i) => i);
      put(free.reduce((a, b) => (far(me.points[b], p) < far(me.points[a], p) ? b : a)), p);
    }
  };

  me.whole = (view = me.view) => view[2] > W * 0.999;
  me.looking = () => touchScreen && need === 4 && !me.points.length && me.whole();  // for the card: a tap enlarges it
  me.down = (id, s, reach, first, now) => {
    if (first) fingers.clear();  // the page was never told that the finger before was lifted
    else undo();
    fingers.set(id, s);
    if (!first || now - moved < CALM) {
      grip();
      return;
    }
    const gaps = me.points.map((p) => far(p, under(s)) / unit()), i = gaps.indexOf(Math.min(...gaps));
    me.moving = gaps[i] <= reach ? i : -1;
    touch = { from: s, before: [me.points, known] };
    if (me.moving >= 0) touch.off = me.points[i].map((v, axis) => v - under(s)[axis]);  // it moves as the finger does
  };
  me.move = (id, s) => {  // whether that finger is on the photo at all
    if (!fingers.has(id)) return false;
    fingers.set(id, s);
    if (touch.photo) {
      const [at, apart] = held();
      me.view = seen(touch.photo, at, touch.apart ? touch.width * touch.apart / Math.max(apart, 1) : touch.width);
    } else if (me.moving >= 0) {
      put(me.moving, under(s).map((v, axis) => v + touch.off[axis]));
    } else if (far(s, touch.from) > WANDER) {
      if (need === 4) {
        touch = { photo: under(touch.from), from: touch.from, apart: 0, width: me.view[2] };
      } else {  // a box: from where the finger went down, or from the corner that is there already
        me.points = [me.points.length === 1 ? me.points[0] : inside(under(touch.from)), inside(under(s))];
        [me.moving, touch.off] = [1, [0, 0]];
      }
      me.move(id, s);
    }
    return true;
  };
  // A finger is lifted: whether the corners are others now, and the view that the page should go to, if any.
  me.up = (id, now) => {
    const s = fingers.get(id);
    if (!fingers.delete(id)) return {};
    if (touch.photo && (fingers.size || far(s, touch.from) > WANDER)) moved = now;
    if (fingers.size) {
      grip();
      return {};
    }
    const { photo, before } = touch, tapped = me.moving < 0;
    [touch, me.moving] = [null, -1];
    if (photo) return {};
    if (tapped && me.looking()) {
      moved = now;
      return { to: seen(under(s), middle(), W / 2) };
    }
    if (tapped) tap(s);
    const last = need === 4 && before[0].length < 4 && me.points.length === 4, to = last && me.around();
    return { changed: before[0] !== me.points, ...(last && to[2] < me.view[2] ? { to } : {}) };
  };
  me.lost = (id) => {  // the browser takes the finger over, for example to scroll the page
    if (!fingers.delete(id)) return;
    undo();
    if (fingers.size) grip();
    else [touch, me.moving] = [null, -1];
  };
  me.release = () => {  // a button moves the photo: a finger that rests on it means nothing until it comes again
    undo();
    fingers.clear();
    [touch, me.moving] = [null, -1];
  };
  me.clear = () => {
    me.release();
    [me.points, known, last, me.view] = [[], [], -1, [0, 0, W]];
  };
  // A view so many times as large, on what is in the middle. If all corners are there it goes to the one that was put
  // last, or from the whole photo to the card.
  me.zoomed = (times, view = me.view) => {
    const [left, top, width] = view, tall = width * H / W, all = times > 1 && me.points.length === need;
    const inSight = ([x, y]) => x >= left && x <= left + width && y >= top && y <= top + tall;
    const p = all && last >= 0 && inSight(me.points[last]) ? me.points[last]
      : all && me.whole(view) ? [0, 1].map((axis) => me.points.reduce((sum, q) => sum + q[axis], 0) / need)
        : [left + width / 2, top + tall / 2];
    return seen(p, middle(), width / times);
  };
  me.zoomedAt = (s, times) => seen(under(s), s, me.view[2] / times);
  me.around = () => {  // the corners with room around them
    const xs = me.points.map(([x]) => x), ys = me.points.map(([, y]) => y);
    const [left, right, top, bottom] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    return seen([(left + right) / 2, (top + bottom) / 2], middle(), 1.8 * Math.max(right - left, (bottom - top) * W / H));
  };
  return me;
};
"""

JS = MARKING_JS + r"""
const LOUPE = 110;  // as wide as the style has it
const shape = (tag, attrs) => {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attrs)) el.setAttribute(name, value);
  return el;
};
const around = (points) => {  // in order around their middle, so that the lines of four corners never cross
  const [cx, cy] = [0, 1].map((axis) => points.reduce((sum, p) => sum + p[axis], 0) / points.length);
  return [...points].sort((a, b) => Math.atan2(a[1] - cy, a[0] - cx) - Math.atan2(b[1] - cy, b[0] - cx));
};
// The corners and the lines between them. u: photo pixels in one of the screen. In the loupe only the lines.
const outline = (points, need, u, loupe) => {
  const all = points.length === need;
  const look = { fill: all && !loupe ? 'rgba(34,197,94,0.18)' : 'none', stroke: '#22c55e',
    'stroke-width': (loupe ? 2 : 3) * u, 'stroke-linejoin': 'round' };
  const out = [];
  if (need === 2 && all) {
    const [[a, b], [c, d]] = points;
    out.push(shape('rect', { ...look, x: Math.min(a, c), y: Math.min(b, d), width: Math.abs(c - a), height: Math.abs(d - b) }));
  } else if (points.length > 1) {
    out.push(shape(all ? 'polygon' : 'polyline', { ...look, points: (all ? around(points) : points).join(' ') }));
  }
  if (loupe) return out;
  for (const [cx, cy] of points) {
    out.push(shape('circle', { cx, cy, r: 9 * u, fill: 'rgba(255,255,255,0.35)', stroke: '#16a34a', 'stroke-width': 3 * u }));
    out.push(shape('circle', { cx, cy, r: 2 * u, fill: '#16a34a' }));
  }
  return out;
};

const begin = (root) => {
  const { width: W, height: H, need, url, shown_w, corners, known, labels } = root.page.data;
  const [status, frame, photo, loupe, lens, smaller, larger, reset, ok] = ['p', '.frame', '.photo', '.loupe', '.loupe svg',
    '.smaller', '.larger', '.reset', '.ok'].map((name) => root.querySelector(name));
  const card = need === 4, confirmed = 'ok' in labels;
  const model = marking([W, H], need, corners ?? known ?? [], matchMedia('(pointer: coarse)').matches);
  let told = JSON.stringify(corners);  // what Python knows
  let flight = 0, goal = null;
  const marked = () => (model.points.length === need ? model.points.map((p) => p.map(Math.round)) : null);

  // As large as leaves the words above and the buttons below in sight as well (svh: with all of a phone browser's bars).
  for (const h of ['vh', 'svh']) frame.style.maxWidth = `min(${shown_w}px, ${W / H} * max(60${h}, 100${h} - 215px))`;
  for (const image of root.querySelectorAll('image')) {
    for (const [name, value] of Object.entries({ href: url, width: W, height: H, preserveAspectRatio: 'none' })) {
      image.setAttribute(name, value);
    }
  }

  root.draw = () => {
    model.wide = frame.clientWidth || 1;
    const { points, moving, view: [x, y, w] } = model, u = w / model.wide, words = root.page.data.labels;
    photo.setAttribute('viewBox', [x, y, w, w * H / W].join(' '));
    photo.lastElementChild.replaceChildren(...outline(points, need, u, false));
    root.classList.toggle('looking', model.looking());
    const refused = Boolean(words.refused) && JSON.stringify(marked()) === JSON.stringify(root.page.data.corners);
    const text = model.looking() ? words.find : refused ? words.refused
      : (points.length === need && words.adjust) || words.status;
    const now = text.replace('{n}', points.length);
    if (status.textContent !== now) status.textContent = now;
    status.classList.toggle('refused', refused);
    smaller.disabled = model.whole(goal ?? model.view);
    larger.disabled = (goal ?? model.view)[2] <= W / CLOSEST;
    ok.disabled = points.length < need;

    const starts = loupe.hidden;
    loupe.hidden = !card || moving < 0;
    if (loupe.hidden) return;
    const [px, py] = points[moving], half = Math.min(Math.max(W, H) / 32, LOUPE / 3 * u);
    const cross = { d: `M${px - half} ${py}h${2 * half}M${px} ${py - half}v${2 * half}` }, thin = 2 * half / LOUPE;
    lens.setAttribute('viewBox', [px - half, py - half, 2 * half, 2 * half].join(' '));
    lens.lastElementChild.replaceChildren(...outline(points, need, thin, true),
      shape('path', { ...cross, stroke: 'rgba(0,0,0,0.6)', 'stroke-width': 3 * thin }),
      shape('path', { ...cross, stroke: '#fff', 'stroke-width': thin }));
    // It is in an upper corner of the frame, away from the finger, and changes sides when the finger comes near.
    const [sx, sy] = [(px - x) / u, (py - y) / u], right = loupe.classList.contains('right');
    if (starts || (sy < 160 && (right ? sx > model.wide - 160 : sx < 160))) loupe.classList.toggle('right', sx < model.wide / 2);
  };
  const tell = (always) => {
    const all = marked();
    if (!always && JSON.stringify(all) === told) return;
    told = JSON.stringify(all);
    root.page.setStateValue('corners', all);
  };
  const fly = (to) => {  // to another view of the photo
    cancelAnimationFrame(flight);
    const from = model.view, began = performance.now();
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    model.release();
    goal = to;
    const step = (now) => {
      const left = still ? 0 : (1 - within((now - began) / 250, 1)) ** 3;
      model.view = to.map((value, i) => value + (from[i] - value) * left);
      if (left) flight = requestAnimationFrame(step);
      else goal = null;
      root.draw();
    };
    flight = requestAnimationFrame(step);
  };

  const place = (ev) => {
    const box = frame.getBoundingClientRect();
    return [ev.clientX - box.left, ev.clientY - box.top];
  };
  photo.addEventListener('pointerdown', (ev) => {
    if (ev.button || goal) return;  // the mouse's other buttons; or the photo is on its way
    ev.preventDefault();
    photo.setPointerCapture(ev.pointerId);
    model.down(ev.pointerId, place(ev), ev.pointerType === 'mouse' ? 14 : 24, ev.isPrimary, ev.timeStamp);
    root.draw();
  });
  photo.addEventListener('pointermove', (ev) => {
    if (model.move(ev.pointerId, place(ev))) root.draw();
  });
  photo.addEventListener('pointerup', (ev) => {
    model.move(ev.pointerId, place(ev));
    const { changed, to } = model.up(ev.pointerId, ev.timeStamp);
    root.draw();
    if (to) fly(to);
    if (changed && !confirmed) tell();
  });
  photo.addEventListener('pointercancel', (ev) => {
    model.lost(ev.pointerId);
    root.draw();
  });
  photo.addEventListener('touchstart', (ev) => {  // two fingers are for the photo, also while one scrolls the page
    if (ev.touches.length > 1) ev.preventDefault();
  }, { passive: false });
  photo.addEventListener('wheel', (ev) => {  // two fingers on a trackpad come as a wheel with Ctrl
    if (!ev.ctrlKey || !card) return;
    ev.preventDefault();
    model.view = model.zoomedAt(place(ev), Math.exp(-Math.min(Math.max(ev.deltaY, -30), 30) / 60));
    root.draw();
  }, { passive: false });
  larger.addEventListener('click', () => fly(model.zoomed(2, goal ?? model.view)));
  smaller.addEventListener('click', () => fly(model.zoomed(1 / 2, goal ?? model.view)));
  reset.addEventListener('click', () => {
    cancelAnimationFrame(flight);
    goal = null;
    model.clear();
    root.draw();
    tell();
  });
  ok.addEventListener('click', () => {
    tell(true);
    ok.disabled = true;  // it was pressed: until the page answers or a corner is moved
  });
  root.watch = new ResizeObserver(() => { if (frame.clientWidth !== model.wide) root.draw(); });
  if (card && model.points.length === need) fly(model.around());
};

export default function (component) {
  const { data, setStateValue, parentElement } = component;
  const root = parentElement.querySelector('.fc-corners');
  const first = !root.page;
  root.page = { data, setStateValue };  // the next run of the page brings new words; the corners stay as they are
  if (first) begin(root);
  for (const name of ['smaller', 'larger', 'reset', 'ok']) {
    const button = root.querySelector('.' + name);
    button.hidden = !(name in data.labels);
    button.textContent = data.labels[name] ?? '';
  }
  root.draw();
  root.watch.observe(root.querySelector('.frame'));
  return () => root.watch.disconnect();
}
"""


def _mount(**kwargs):
    # Registered on every call: each Streamlit runtime (a server, or a test's AppTest) has its own registry, and
    # registering the same definition again is silent.
    return st.components.v2.component('fc_corner_picker', html=HTML, css=CSS, js=JS)(**kwargs)


def corners_in_card_order(points, side=False):
    """Clicked corners [[x, y]] * 4 in card order (TL, TR, BR, BL), or None when there are not four of them."""
    if not points or len(points) != 4:
        return None
    return order_card_corners(points, first='level' if side else 'long')


def _picked(jpeg, size, key, labels, need, known=None):
    """The corners marked on the photo, [[x, y]] * need in photo pixels, or None before all of them are placed.

    jpeg: the bytes to show; size: the photo's full size, which the corners are measured in; known: corners to begin with.
    """
    width, height = size
    shown_w = round(width * min(540 / width, 600 / height))  # a portrait photo stays on screen
    state = st.session_state.get(key) or {}
    result = _mount(key=key, data={'url': data_url(jpeg), 'width': width, 'height': height, 'shown_w': shown_w,
                                   'corners': state.get('corners'), 'known': known, 'labels': labels, 'need': need},
                    on_corners_change=lambda: None, width='stretch')
    return (result or {}).get('corners')


def corner_picker(jpeg, size, key, labels, side=False, known=None, refuse=None):
    """The photo to mark the card's four corners on; [[x, y]] * 4 in card order in photo pixels, or None.

    labels, in the page language: 'find', 'status' ('... {n}/4 ...') and 'adjust', what to do before the first corner on a
    touch screen, until the last one, and then; 'smaller', 'larger' and 'reset' for the buttons. With 'ok' there is a
    button to confirm the corners, and nothing comes back before it is pressed. known: the outline to begin with.
    refuse(outline): why it cannot be used, which stands above the photo until a corner is moved, or None.
    """
    marked = corners_in_card_order((st.session_state.get(key) or {}).get('corners'), side)
    refused = refuse(marked) if refuse and marked else None
    picked = _picked(jpeg, size, key, {**labels, **({'refused': refused} if refused else {})}, 4, known)
    return None if refused else corners_in_card_order(picked, side)


def box_from_corners(points, size):
    """[x0, y0, x1, y1] inside the photo from two opposite corners in any order; None without two or when flat."""
    if not points or len(points) != 2:
        return None
    xs = sorted(min(max(round(p[0]), 0), size[0]) for p in points)
    ys = sorted(min(max(round(p[1]), 0), size[1]) for p in points)
    return [xs[0], ys[0], xs[1], ys[1]] if xs[0] < xs[1] and ys[0] < ys[1] else None


def box_picker(jpeg, size, key, labels):
    """The photo to box a food on, with two clicks or one drag; [x0, y0, x1, y1] in photo pixels, or None."""
    return box_from_corners(_picked(jpeg, size, key, labels, 2), size)
