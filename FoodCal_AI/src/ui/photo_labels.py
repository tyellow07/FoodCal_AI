"""The meal photo with every food's name and box, drawn by the visitor's browser.

A small Streamlit component (st.components.v2, inline HTML/CSS/JS, no build step), like the picker in
corner_picker.py. The browser draws the names, not the server, because:
  - the public site's server has no Chinese, Japanese or Korean font, while the visitor's device has them all;
  - the text keeps its size on a phone instead of shrinking with the photo;
  - nothing is redrawn on the server when a visitor clicks something.
With enough room the names stand beside the photo with a line to each food; on a phone, or when they would take too
much of the photo's place (a wide photo, long names), they sit on the photo itself. When they would hide it, only the
numbers of the list below show.
"""
import base64

import streamlit as st

from .i18n import join

HTML = '<div class="fc-labels"></div>'

CSS = """
.fc-labels { position: relative; width: 100%; font-family: inherit; }
.fc-labels img { position: absolute; display: block; border-radius: 12px; box-shadow: 0 2px 12px rgba(43, 45, 42, 0.14); }
.fc-labels svg { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
.fc-labels .tag { position: absolute; display: flex; align-items: center; gap: 6px; max-width: 11em; box-sizing: border-box;
  padding: 5px 10px; border-radius: 9px; border: 1px solid #E6E2DA; background: #fff; color: #2B2D2A;
  font-size: 14px; font-weight: 600; line-height: 1.3; overflow-wrap: anywhere; box-shadow: 0 1px 4px rgba(31, 42, 36, 0.12); }
.fc-labels .tag i { flex: 0 0 7px; height: 7px; border-radius: 50%; background: var(--dish); }
.fc-labels.on-photo .tag { padding: 3px 8px; font-size: 13px; background: rgba(255, 255, 255, 0.94); }
.fc-labels .tag b { display: none; font-weight: 700; color: var(--dish); }
.fc-labels.numbers .tag { padding: 0; width: 24px; height: 24px; justify-content: center; border-radius: 50%;
  border: 2px solid var(--dish); }
.fc-labels.numbers .tag b { display: block; }
.fc-labels.numbers .tag i, .fc-labels.numbers .tag span { display: none; }
"""

JS = """
const NS = 'http://www.w3.org/2000/svg';
const LINE = 28;   // room for the lines between a name and the photo
const GAP = 7;     // smallest space between two names

export default function (component) {
  const { data, parentElement } = component;
  const root = parentElement.querySelector('.fc-labels');
  const items = data.items;
  let img = root.querySelector('img');
  if (!img || img.src !== data.url) {  // keep the picture on screen when only the names change
    img = document.createElement('img');
    img.src = data.url;
    img.draggable = false;
  }
  img.alt = data.alt;
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('aria-hidden', 'true');
  const tags = items.map((item) => {
    const [tag, dot, name, number] = ['div', 'i', 'span', 'b'].map((kind) => document.createElement(kind));
    tag.className = 'tag';
    tag.style.setProperty('--dish', item.color);
    name.textContent = item.name;  // as text, so a name is never read as HTML
    number.textContent = item.number;
    tag.append(dot, name, number);
    return tag;
  });
  root.replaceChildren(img, svg, ...tags);

  const shape = (tag, attrs) => {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    svg.appendChild(el);
  };
  const clamp = (v, low, high) => Math.max(low, Math.min(v, high));

  const sides = (centres) => {  // true: the name goes to the left of the photo
    const left = centres.map(([x]) => x < 0.5);
    if (left.length > 1 && left.every((v) => v === left[0])) {  // all on one side: split them, so both sides are used
      const order = left.map((_, i) => i).sort((a, b) => centres[a][0] - centres[b][0]);
      order.forEach((i, rank) => { left[i] = rank < Math.floor(order.length / 2); });
    }
    return left;
  };
  const stack = (mine, wanted, heights, bottom) => {  // tops near the wanted ones, in order, none overlapping
    const order = [...mine].sort((a, b) => wanted[a] - wanted[b]);
    const top = {};
    let y = 0;
    order.forEach((i) => { top[i] = clamp(wanted[i], y, Math.max(y, bottom - heights[i])); y = top[i] + heights[i] + GAP; });
    let limit = bottom;
    [...order].reverse().forEach((i) => { top[i] = Math.min(top[i], limit - heights[i]); limit = top[i] - GAP; });
    return top;
  };

  const ratio = data.width / data.height;
  const centres = items.map(({ box: b }) => [(b[0] + b[2]) / 2 / data.width, (b[1] + b[3]) / 2 / data.height]);
  const index = items.map((_, i) => i);
  const measure = () => tags.map((tag) => [tag.offsetWidth, tag.offsetHeight]);

  const frame = (x0, y0, w, h, height) => {  // the photo and the boxes on it; returns the middle of every food
    root.style.height = Math.ceil(height) + 'px';
    Object.assign(img.style, { left: x0 + 'px', top: y0 + 'px', width: w + 'px', height: h + 'px' });
    svg.replaceChildren();
    items.forEach(({ box, color }) => {
      const [a, b, c, d] = [box[0] / data.width * w, box[1] / data.height * h, box[2] / data.width * w, box[3] / data.height * h];
      const at = { x: x0 + a, y: y0 + b, width: Math.max(c - a, 1), height: Math.max(d - b, 1), rx: clamp(Math.min(c - a, d - b) * 0.2, 4, 16) };
      shape('rect', { ...at, fill: color, 'fill-opacity': 0.1, stroke: '#fff', 'stroke-opacity': 0.6, 'stroke-width': 4 });
      shape('rect', { ...at, fill: 'none', stroke: color, 'stroke-width': 2 });
    });
    return centres.map(([x, y]) => [x0 + x * w, y0 + y * h]);
  };
  const link = (i, points, spot) => {  // a line from the name to a dot on its food
    const line = points.map((p) => p.join(',')).join(' ');
    shape('polyline', { points: line, fill: 'none', stroke: '#fff', 'stroke-opacity': 0.9, 'stroke-width': 5, 'stroke-linejoin': 'round' });
    shape('polyline', { points: line, fill: 'none', stroke: items[i].color, 'stroke-width': 2, 'stroke-linejoin': 'round' });
    shape('circle', { cx: spot[0], cy: spot[1], r: 5, fill: items[i].color, stroke: '#fff', 'stroke-width': 2.5 });
  };
  const move = (i, x, y) => Object.assign(tags[i].style, { left: x + 'px', top: y + 'px' });

  const besidePhoto = (room, tallest) => {  // false when the names would leave the photo too small
    root.className = 'fc-labels';
    const size = measure();
    const left = sides(centres);
    const group = (isLeft) => index.filter((i) => left[i] === isLeft);
    const margin = (isLeft) => (group(isLeft).length ? Math.max(...group(isLeft).map((i) => size[i][0])) + LINE : 0);
    const need = (isLeft) => group(isLeft).reduce((sum, i) => sum + size[i][1] + GAP, 0);
    const [ml, mr] = [margin(true), margin(false)];
    const w = Math.min(room - ml - mr, tallest * ratio);
    if (w < 0.7 * Math.min(room, tallest * ratio)) return false;
    const h = w / ratio;
    const height = Math.max(h, need(true), need(false));
    const x0 = (room - ml - w - mr) / 2 + ml;
    const spots = frame(x0, (height - h) / 2, w, h, height);
    [true, false].forEach((isLeft) => {
      const mine = group(isLeft);
      const top = stack(mine, spots.map((s, i) => s[1] - size[i][1] / 2), size.map((s) => s[1]), height);
      mine.forEach((i) => {
        const x = isLeft ? x0 - LINE - size[i][0] : x0 + w + LINE;
        const from = isLeft ? x + size[i][0] : x;
        const y = top[i] + size[i][1] / 2;
        const reach = Math.max(0, Math.abs(spots[i][0] - from) - LINE);
        const bend = spots[i][0] + (isLeft ? -1 : 1) * Math.min(Math.abs(y - spots[i][1]), reach);
        move(i, x, top[i]);
        link(i, [[from, y], [bend, y], spots[i]], spots[i]);
      });
    });
    return true;
  };

  const onPhoto = (room, tallest, numbers) => {  // false when the names would hide the photo or each other
    root.className = 'fc-labels on-photo' + (numbers ? ' numbers' : '');
    const size = measure();
    const w = Math.min(room, tallest * ratio);
    const h = w / ratio;
    if (!numbers && size.reduce((sum, s) => sum + s[0] * s[1], 0) > 0.3 * w * h) return false;
    const x0 = (room - w) / 2;
    const placed = [];
    for (const i of [...index].sort((a, b) => centres[a][1] - centres[b][1])) {
      const [tw, th] = size[i];
      const [maxX, maxY] = [Math.max(3, w - tw - 3), Math.max(3, h - th - 3)];
      const home = [clamp(centres[i][0] * w - tw / 2, 3, maxX), clamp(centres[i][1] * h - th / 2, 3, maxY)];
      let best = null;
      for (let y = home[1] % 4; y <= maxY; y += 4) {  // the nearest free spot to the middle of the food
        for (let x = home[0] % 6; x <= maxX; x += 6) {
          const far = Math.hypot(x - home[0], y - home[1]);
          if ((!best || far < best[2]) && x >= 3 && y >= 3 && placed.every((p) => x + tw + 4 < p[0] || p[0] + p[2] + 4 < x || y + th + 4 < p[1] || p[1] + p[3] + 4 < y)) best = [x, y, far];
        }
      }
      if (!numbers && (!best || best[2] > 0.3 * Math.max(w, h))) return false;
      placed.push([...(best || home).slice(0, 2), tw, th, i]);
    }
    const spots = frame(x0, 0, w, h, h);
    placed.forEach(([x, y, tw, th, i]) => {
      move(i, x0 + x, y);
      const middle = [x0 + x + tw / 2, y + th / 2];
      if (Math.abs(middle[0] - spots[i][0]) > tw / 2 || Math.abs(middle[1] - spots[i][1]) > th / 2) link(i, [middle, spots[i]], spots[i]);
    });
    return true;
  };

  const layout = () => {
    const room = root.clientWidth;
    if (!room) return;
    const tallest = window.innerHeight * (room < 460 ? 0.56 : 0.62);
    if (items.length && room >= 460 && besidePhoto(room, tallest)) return;
    if (!onPhoto(room, tallest, false)) onPhoto(room, tallest, true);
  };

  layout();
  let width = root.clientWidth;
  const watch = new ResizeObserver(() => {
    if (root.clientWidth === width) return;  // our own height changes also report here
    width = root.clientWidth;
    layout();
  });
  watch.observe(root);
  document.fonts.ready.then(layout);  // the names were measured in another font if the page's own came late
  return () => watch.disconnect();
}
"""

# Low-saturation natural palette of the page: sage green, warm wheat, terracotta, slate blue, muted plum, moss teal.
COLORS = ('#5B8A68', '#C2954B', '#B86852', '#668499', '#8A7296', '#568A84')


def data_url(jpeg):
    return 'data:image/jpeg;base64,' + base64.b64encode(jpeg).decode('ascii')


def label_items(items, size):
    """What the browser draws per food: its name, its box inside the photo, and its number and colour in the list.

    items: display_name, bounding_box in photo pixels, and optionally the food's number in the list (else its place
    here). Boxes may come with swapped corners or reach over the edge; they are put in order and cut to the photo.
    """
    width, height = size
    shown = []
    for place, item in enumerate(items, 1):
        box = item['bounding_box']
        xs = sorted(min(max(float(box[k]), 0), width) for k in ('x_min', 'x_max'))
        ys = sorted(min(max(float(box[k]), 0), height) for k in ('y_min', 'y_max'))
        number = item.get('number', place)
        shown.append({'name': str(item.get('display_name') or item.get('detection_id') or ''), 'number': number,
                      'box': [round(v, 1) for v in (xs[0], ys[0], xs[1], ys[1])],
                      'color': COLORS[(number - 1) % len(COLORS)]})
    return shown


def labelled_photo(jpeg, size, items, key, alt=''):
    """The photo (JPEG bytes; size is what the boxes are measured in) with the names and boxes of items."""
    shown = label_items(items, size)
    names = join(item['name'] for item in shown)
    # Registered on every call, like the corner picker: each Streamlit runtime has its own registry.
    st.components.v2.component('fc_photo_labels', html=HTML, css=CSS, js=JS)(
        key=key, width='stretch', data={'url': data_url(jpeg), 'width': size[0], 'height': size[1], 'items': shown,
                                        'alt': f'{alt}: {names}' if alt and names else alt or names})
