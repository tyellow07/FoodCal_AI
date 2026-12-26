"""The meal photo with every food's name and box, drawn by the visitor's browser.

A small Streamlit component (st.components.v2, inline HTML/CSS/JS, no build step), like the picker in
corner_picker.py. The browser draws the names, not the server, because:
  - the public site's server has no Chinese, Japanese or Korean font, while the visitor's device has them all;
  - the text keeps its size on a phone instead of shrinking with the photo;
  - nothing is redrawn on the server when a visitor clicks something.
In every language, every food gets a pin dot on the food with a white-haloed leader line out to a floating white pill
in the blank margin outside the photo (left and right beside the photo whenever width allows, or above and below on
very narrow phone screens with long names) — never placed on top of the photo or reduced to bare numbers.
"""
import base64
import math

import streamlit as st

from .i18n import join

# Frontend reference/student-card privacy overlay (drawn in the browser above the photo, below dish boxes & callouts).
# CARD_OVERLAY_FILL_ALPHA has to stay 1.0: at 0.92 the card number showed faintly through the cover, and could be read
# in full in a screenshot once its contrast was raised.
CARD_OVERLAY_FILL = '#3F6A4E'        # project deep sage green (--fc-green)
CARD_OVERLAY_STROKE = '#2F553D'      # crisp darker sage border
CARD_OVERLAY_FILL_ALPHA = 1.0        # opaque, hiding card numbers & stamps
CARD_OVERLAY_STROKE_WIDTH = 2.5      # border width in screen px
CARD_OVERLAY_TEXT_COLOR = '#FFFFFF'  # centered label color on the green card cover

HTML = '<div class="fc-labels"></div>'

CSS = """
.fc-labels { position: relative; width: 100%; font-family: inherit; box-sizing: border-box; }
.fc-labels img { position: absolute; display: block; border-radius: 12px; box-shadow: 0 2px 12px rgba(43, 45, 42, 0.14); }
.fc-labels svg { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; overflow: visible; }
.fc-labels .tag { position: absolute; display: flex; align-items: center; gap: 6px; box-sizing: border-box;
  padding: 5px 10px; border-radius: 9px; border: 1px solid #E6E2DA; background: #fff; color: #2B2D2A;
  font-size: 14px; font-weight: 600; line-height: 1.28; box-shadow: 0 1px 4px rgba(31, 42, 36, 0.12); }
.fc-labels .tag i { flex: 0 0 7px; height: 7px; border-radius: 50%; background: var(--dish); }
.fc-labels .tag .txt { min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.fc-labels .tag .main { min-width: 0; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2;
  -webkit-box-orient: vertical; overflow: hidden; text-overflow: ellipsis; word-break: normal; overflow-wrap: break-word; }
.fc-labels .tag.has-sub .main { -webkit-line-clamp: 1; line-clamp: 1; }
.fc-labels .tag .sub { min-width: 0; font-size: 11.5px; font-weight: 500; color: #636761; line-height: 1.24;
  display: -webkit-box; -webkit-line-clamp: 1; line-clamp: 1; -webkit-box-orient: vertical;
  overflow: hidden; text-overflow: ellipsis; word-break: normal; overflow-wrap: break-word; }
.fc-labels.compact .tag { padding: 4px 7px; gap: 5px; font-size: 12.5px; line-height: 1.24; border-radius: 8px; }
.fc-labels.compact .tag i { flex: 0 0 6px; height: 6px; }
.fc-labels.compact .tag .sub { font-size: 10.5px; }
"""

DRAW_JS = """
const NS = 'http://www.w3.org/2000/svg';
const GAP = 7;       // minimum vertical/horizontal gap between neighbouring pills
const EDGE_X = 16;   // left & right safe margin so borders and drop shadows never clip
const EDGE_Y = 10;   // top & bottom safe margin so borders and drop shadows never clip

const drawLabels = ({ data, parentElement }) => {  // returns how to stop; history.py draws a logged meal's photo with it too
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
    const [tag, dot, txt, name] = ['div', 'i', 'div', 'span'].map((kind) => document.createElement(kind));
    tag.className = item.subtitle ? 'tag has-sub' : 'tag';
    tag.title = item.subtitle ? `${item.name} — ${item.subtitle}` : item.name;
    tag.style.setProperty('--dish', item.color);
    txt.className = 'txt';
    name.className = 'main';
    name.textContent = item.name;  // as text, so a name is never read as HTML
    txt.append(name);
    if (item.subtitle) {
      const sub = document.createElement('span');
      sub.className = 'sub';
      sub.textContent = item.subtitle;
      txt.append(sub);
    }
    tag.append(dot, txt);
    return tag;
  });
  root.replaceChildren(img, svg, ...tags);

  const shape = (tag, attrs, into = svg) => {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v !== '' && v !== null && v !== undefined) el.setAttribute(k, v);
    }
    into.appendChild(el);
    return el;
  };
  const clamp = (v, low, high) => Math.max(low, Math.min(v, high));
  const clipId = 'fc-photo-clip-' + Math.random().toString(36).slice(2, 9);

  const drawCardOverlay = (ov, x0, y0, w, h) => {
    const pts = ov.points.map(([px, py]) => [x0 + px / data.width * w, y0 + py / data.height * h]);
    const defs = shape('defs', {});
    const clip = shape('clipPath', { id: clipId }, defs);
    shape('rect', { x: x0, y: y0, width: w, height: h, rx: 12, ry: 12 }, clip);
    const group = shape('g', { class: 'card-overlay', 'clip-path': `url(#${clipId})` });
    const poly = pts.map(([px, py]) => `${px.toFixed(1)},${py.toFixed(1)}`).join(' ');
    shape('polygon', {
      points: poly,
      fill: ov.fill,
      'fill-opacity': ov.fill_alpha,
      stroke: ov.stroke,
      'stroke-width': ov.stroke_width,
      'stroke-linejoin': 'round',
    }, group);
    const text = String(ov.label || '').trim();
    if (!text) return;
    const cx = pts.reduce((s, p) => s + p[0], 0) / 4;
    const cy = pts.reduce((s, p) => s + p[1], 0) / 4;
    const vA = [((pts[1][0] - pts[0][0]) + (pts[2][0] - pts[3][0])) / 2,
                ((pts[1][1] - pts[0][1]) + (pts[2][1] - pts[3][1])) / 2];
    const vB = [((pts[2][0] - pts[1][0]) + (pts[3][0] - pts[0][0])) / 2,
                ((pts[2][1] - pts[1][1]) + (pts[3][1] - pts[0][1])) / 2];
    const lenA = Math.hypot(vA[0], vA[1]);
    const lenB = Math.hypot(vB[0], vB[1]);
    const longVec = lenA >= lenB ? vA : vB;
    const longLen = Math.max(lenA, lenB);
    let area = 0;
    for (let i = 0; i < 4; i += 1) {
      const [ax, ay] = pts[i], [bx, by] = pts[(i + 1) % 4];
      area += ax * by - bx * ay;
    }
    area = Math.abs(area) * 0.5;
    const perpH = longLen > 0 ? area / longLen : 0;
    const safeW = longLen * 0.80;
    const safeH = perpH * 0.62;
    if (safeW < 28 || safeH < 11) return;
    let angle = Math.atan2(longVec[1], longVec[0]) * 180 / Math.PI;
    if (angle > 90) angle -= 180;
    if (angle <= -90) angle += 180;
    if (Math.abs(angle) < 0.8) angle = 0;
    let fontSize = clamp(Math.min(safeH * 0.62, longLen * 0.16), 9, 15);
    const labelEl = shape('text', {
      x: cx.toFixed(1),
      y: cy.toFixed(1),
      fill: ov.text_color,
      'font-size': fontSize.toFixed(1) + 'px',
      'font-weight': '600',
      'letter-spacing': '0.02em',
      'text-anchor': 'middle',
      'dominant-baseline': 'central',
      transform: angle ? `rotate(${angle.toFixed(1)} ${cx.toFixed(1)} ${cy.toFixed(1)})` : '',
    }, group);
    labelEl.textContent = text;
    const measured = typeof labelEl.getComputedTextLength === 'function' ? labelEl.getComputedTextLength() : 0;
    if (measured > safeW) {
      fontSize = fontSize * (safeW / measured);
      if (fontSize < 8.5) labelEl.remove();
      else labelEl.setAttribute('font-size', fontSize.toFixed(1) + 'px');
    }
  };

  const sides = (centres) => {  // true: the name goes to the left of the photo
    const left = centres.map(([x]) => x < 0.5);
    if (left.length > 1 && left.every((v) => v === left[0])) {  // all on one side: split them, so both sides are used
      const order = left.map((_, i) => i).sort((a, b) => centres[a][0] - centres[b][0]);
      order.forEach((i, rank) => { left[i] = rank < Math.floor(order.length / 2); });
    }
    return left;
  };
  const stack = (mine, wanted, heights, topBound, bottomBound) => {  // non-overlapping tops inside [topBound, bottomBound]
    const order = [...mine].sort((a, b) => wanted[a] - wanted[b]);
    const top = {};
    let y = topBound;
    order.forEach((i) => {
      top[i] = clamp(wanted[i], y, Math.max(y, bottomBound - heights[i]));
      y = top[i] + heights[i] + GAP;
    });
    let limit = bottomBound;
    [...order].reverse().forEach((i) => {
      top[i] = Math.min(top[i], limit - heights[i]);
      limit = top[i] - GAP;
    });
    return top;
  };

  const ratio = data.width / data.height;
  const centres = items.map(({ box: b }) => [(b[0] + b[2]) / 2 / data.width, (b[1] + b[3]) / 2 / data.height]);
  const index = items.map((_, i) => i);
  const measure = () => tags.map((tag) => [Math.ceil(tag.getBoundingClientRect().width), Math.ceil(tag.getBoundingClientRect().height)]);

  const frame = (x0, y0, w, h, height) => {  // the photo and the boxes on it; returns the middle of every food
    root.style.height = Math.ceil(height) + 'px';
    Object.assign(img.style, { left: x0 + 'px', top: y0 + 'px', width: w + 'px', height: h + 'px' });
    svg.replaceChildren();
    if (data.card_overlay && Array.isArray(data.card_overlay.points) && data.card_overlay.points.length === 4) {
      drawCardOverlay(data.card_overlay, x0, y0, w, h);
    }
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

  const besidePhoto = (room, tallest, compact, force) => {  // outside blank margins on the left & right of the photo
    root.className = compact ? 'fc-labels compact' : 'fc-labels';
    const usable = room - 2 * EDGE_X;
    if (!force && usable < 180) return false;
    const left = sides(centres);
    const leftIds = index.filter((i) => left[i]);
    const rightIds = index.filter((i) => !left[i]);
    const sideCount = (leftIds.length ? 1 : 0) + (rightIds.length ? 1 : 0);

    // Measure natural single-line widths only to balance left vs right budgets — never to abandon besidePhoto.
    tags.forEach((tag) => { Object.assign(tag.style, { left: '0px', top: '0px', maxWidth: 'none' }); });
    const natural = measure();
    const natL = leftIds.length ? Math.max(...leftIds.map((i) => natural[i][0])) : 0;
    const natR = rightIds.length ? Math.max(...rightIds.map((i) => natural[i][0])) : 0;

    const idealPhoto = Math.min(usable, tallest * ratio);
    const minPhoto = Math.min(idealPhoto, Math.max(140, room * 0.45));
    // Shorten leader line first (24 -> 18 -> 16px, or 14px in compact) before shrinking the photo width.
    let lineGap = compact ? 14 : 24;
    if (!compact) {
      if (natL + natR + sideCount * 24 > usable - idealPhoto) lineGap = 18;
      if (natL + natR + sideCount * 18 > usable - minPhoto) lineGap = 16;
    }

    const sideBudget = usable - minPhoto - sideCount * lineGap;
    const minNeeded = compact ? 70 : 88;
    const minCap = (nat) => Math.min(nat, minNeeded);
    const minSide = (leftIds.length ? minCap(natL) : 0) + (rightIds.length ? minCap(natR) : 0);
    if (!force && sideBudget < minSide) return false;

    const effectiveBudget = Math.max(sideCount * 64, sideBudget);
    const maxSingle = Math.min(200, Math.floor(effectiveBudget));
    let capL = leftIds.length ? Math.min(natL, maxSingle) : 0;
    let capR = rightIds.length ? Math.min(natR, maxSingle) : 0;
    if (leftIds.length && rightIds.length && capL + capR > effectiveBudget) {
      const half = effectiveBudget / 2;
      if (capL <= half) {
        capR = Math.floor(effectiveBudget - capL);
      } else if (capR <= half) {
        capL = Math.floor(effectiveBudget - capR);
      } else {
        const shareL = clamp(capL / (capL + capR), 0.35, 0.65);
        capL = Math.floor(effectiveBudget * shareL);
        capR = Math.floor(effectiveBudget - capL);
      }
    }
    if (!force && ((leftIds.length && capL < minCap(natL)) || (rightIds.length && capR < minCap(natR)))) return false;

    tags.forEach((tag, i) => { tag.style.maxWidth = Math.max(48, left[i] ? capL : capR) + 'px'; });
    const size = measure();
    if (!force && compact && tags.some((tag, i) => tag.scrollWidth > (left[i] ? capL : capR) + 2)) return false;

    const ml = leftIds.length ? Math.max(...leftIds.map((i) => size[i][0])) + lineGap : 0;
    const mr = rightIds.length ? Math.max(...rightIds.map((i) => size[i][0])) + lineGap : 0;
    const w = Math.min(usable - ml - mr, tallest * ratio);
    if (!force && (w < minPhoto - 1 || w < 120)) return false;
    const safeW = Math.max(120, w);
    const h = safeW / ratio;

    const need = (mine) => (mine.length ? mine.reduce((sum, i) => sum + size[i][1], 0) + (mine.length - 1) * GAP : 0);
    const innerH = Math.max(h, need(leftIds), need(rightIds));
    const height = Math.ceil(innerH + 2 * EDGE_Y);
    const x0 = EDGE_X + (usable - ml - safeW - mr) / 2 + ml;
    const y0 = EDGE_Y + (innerH - h) / 2;
    const spots = frame(x0, y0, safeW, h, height);

    [true, false].forEach((isLeft) => {
      const mine = isLeft ? leftIds : rightIds;
      const top = stack(mine, spots.map((s, i) => s[1] - size[i][1] / 2), size.map((s) => s[1]), EDGE_Y, height - EDGE_Y);
      mine.forEach((i) => {
        const x = isLeft ? x0 - lineGap - size[i][0] : x0 + safeW + lineGap;
        const from = isLeft ? x + size[i][0] : x;
        const y = top[i] + size[i][1] / 2;
        const reach = Math.max(0, Math.abs(spots[i][0] - from) - lineGap);
        const bend = spots[i][0] + (isLeft ? -1 : 1) * Math.min(Math.abs(y - spots[i][1]), reach);
        move(i, x, top[i]);
        link(i, [[from, y], [bend, y], spots[i]], spots[i]);
      });
    });
    return true;
  };

  const aboveBelowPhoto = (room, tallest) => {  // outside blank margins above & below the photo for very narrow screens
    root.className = 'fc-labels compact';
    const usable = Math.max(120, room - 2 * EDGE_X);
    const vGap = 16;
    const maxTag = Math.min(200, Math.max(96, Math.floor((usable - GAP) / 2)));
    tags.forEach((tag) => { Object.assign(tag.style, { left: '0px', top: '0px', maxWidth: maxTag + 'px' }); });
    const size = measure();
    const upper = centres.map(([, y]) => y < 0.5);
    if (upper.length > 1 && upper.every((v) => v === upper[0])) {
      const order = upper.map((_, i) => i).sort((a, b) => centres[a][1] - centres[b][1]);
      order.forEach((i, rank) => { upper[i] = rank < Math.floor(order.length / 2); });
    }
    const packRows = (mine) => {
      const sorted = [...mine].sort((a, b) => centres[a][0] - centres[b][0]);
      const rows = [];
      let row = [], rowW = 0;
      sorted.forEach((i) => {
        const tw = size[i][0];
        if (row.length && rowW + GAP + tw > usable) {
          rows.push(row);
          row = [i];
          rowW = tw;
        } else {
          rowW += (row.length ? GAP : 0) + tw;
          row.push(i);
        }
      });
      if (row.length) rows.push(row);
      return rows;
    };
    const topRows = packRows(index.filter((i) => upper[i]));
    const botRows = packRows(index.filter((i) => !upper[i]));
    const rowsHeight = (rows) => rows.reduce((sum, r, idx) =>
      sum + Math.max(...r.map((i) => size[i][1])) + (idx ? GAP : 0), 0);
    const topH = topRows.length ? rowsHeight(topRows) + vGap : 0;
    const botH = botRows.length ? rowsHeight(botRows) + vGap : 0;
    const w = Math.min(usable, tallest * ratio);
    const h = w / ratio;
    const x0 = EDGE_X + (usable - w) / 2;
    const y0 = EDGE_Y + topH;
    const totalH = Math.ceil(EDGE_Y + topH + h + botH + EDGE_Y);
    const spots = frame(x0, y0, w, h, totalH);
    const placeRows = (rows, startY, isTop) => {
      let y = startY;
      rows.forEach((r) => {
        const rowH = Math.max(...r.map((i) => size[i][1]));
        const totalW = r.reduce((sum, i) => sum + size[i][0], 0) + (r.length - 1) * GAP;
        let x = EDGE_X + Math.max(0, (usable - totalW) / 2);
        r.forEach((i) => {
          const ty = y + (rowH - size[i][1]) / 2;
          move(i, x, ty);
          const fromX = x + size[i][0] / 2;
          const fromY = isTop ? ty + size[i][1] : ty;
          const reach = Math.max(0, Math.abs(spots[i][1] - fromY) - vGap * 0.6);
          const bendY = spots[i][1] + (isTop ? -1 : 1) * Math.min(Math.abs(fromX - spots[i][0]), reach);
          link(i, [[fromX, fromY], [fromX, bendY], spots[i]], spots[i]);
          x += size[i][0] + GAP;
        });
        y += rowH + GAP;
      });
    };
    placeRows(topRows, EDGE_Y, true);
    placeRows(botRows, y0 + h + vGap, false);
  };

  const layout = () => {
    const room = root.clientWidth;
    if (!room) return;
    const tallest = window.innerHeight * (room < 440 ? 0.56 : 0.62);
    if (!items.length) {
      root.className = 'fc-labels';
      const w = Math.min(Math.max(120, room - 2 * EDGE_X), tallest * ratio);
      const h = w / ratio;
      frame((room - w) / 2, EDGE_Y, w, h, Math.ceil(h + 2 * EDGE_Y));
      return;
    }
    // Two-column desktop/tablet cards (>= 440px): ALWAYS left & right outside callouts.
    if (room >= 440) {
      if (!besidePhoto(room, tallest, false, false)) besidePhoto(room, tallest, true, true);
      return;
    }
    // Narrow phone screens (< 440px): try compact side callouts first, then top/bottom outside blank margins.
    if (!besidePhoto(room, tallest, true, false)) aboveBelowPhoto(room, tallest);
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
};
"""
JS = DRAW_JS + 'export default drawLabels;\n'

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
        entry = {'name': str(item.get('display_name') or item.get('detection_id') or ''), 'number': number,
                 'box': [round(v, 1) for v in (xs[0], ys[0], xs[1], ys[1])],
                 'color': COLORS[(number - 1) % len(COLORS)]}
        subtitle = str(item.get('subtitle') or '').strip()
        if subtitle:
            entry['subtitle'] = subtitle
        shown.append(entry)
    return shown


def _finite_number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def card_polygon(card, size):
    """Normalise a card region into 4 ordered [x, y] vertices clamped to size=(w, h), or None if absent/invalid.

    Supports both tilted 4-vertex polygons [[x, y], ...] and axis-aligned bboxes [x0, y0, x1, y1] or
    {'x_min', 'y_min', 'x_max', 'y_max'} (automatically converted to 4 corners).
    """
    if card is None or not isinstance(size, (list, tuple)) or len(size) != 2:
        return None
    width, height = _finite_number(size[0]), _finite_number(size[1])
    if width is None or height is None or width <= 0 or height <= 0:
        return None

    raw_points = None
    if isinstance(card, dict) and all(k in card for k in ('x_min', 'y_min', 'x_max', 'y_max')):
        vals = [_finite_number(card[k]) for k in ('x_min', 'y_min', 'x_max', 'y_max')]
        if any(v is None for v in vals):
            return None
        x0, x1 = sorted((vals[0], vals[2]))
        y0, y1 = sorted((vals[1], vals[3]))
        raw_points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    elif isinstance(card, (list, tuple)) and len(card) == 4:
        if all(isinstance(p, (list, tuple)) and len(p) == 2 for p in card):
            pts = [(_finite_number(p[0]), _finite_number(p[1])) for p in card]
            if any(x is None or y is None for x, y in pts):
                return None
            raw_points = pts
        else:
            vals = [_finite_number(v) for v in card]
            if any(v is None for v in vals):
                return None
            x0, x1 = sorted((vals[0], vals[2]))
            y0, y1 = sorted((vals[1], vals[3]))
            raw_points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    else:
        return None

    clamped = [(min(max(x, 0.0), width), min(max(y, 0.0), height)) for x, y in raw_points]
    cx = sum(x for x, _ in clamped) / 4.0
    cy = sum(y for _, y in clamped) / 4.0
    ordered = sorted(clamped, key=lambda p: math.atan2(p[1] - cy, p[0] - cx))
    area = 0.5 * abs(sum(
        ordered[i][0] * ordered[(i + 1) % 4][1] - ordered[(i + 1) % 4][0] * ordered[i][1]
        for i in range(4)
    ))
    if area < 1.0:
        return None
    return [[round(x, 1), round(y, 1)] for x, y in ordered]


def card_overlay_data(card, size, label=''):
    """Browser payload for the sage-green reference card overlay, or None when no valid card is present."""
    points = card_polygon(card, size)
    if points is None:
        return None
    alpha = min(max(float(CARD_OVERLAY_FILL_ALPHA), 0.0), 1.0)
    return {
        'points': points,
        'label': str(label or '').strip(),
        'fill': CARD_OVERLAY_FILL,
        'fill_alpha': round(alpha, 3),
        'stroke': CARD_OVERLAY_STROKE,
        'stroke_width': CARD_OVERLAY_STROKE_WIDTH,
        'text_color': CARD_OVERLAY_TEXT_COLOR,
    }


def label_data(size, items, alt='', *, card=None, card_label=''):
    """What drawLabels draws over a photo; size is what the boxes of items are measured in. Only the photo's url is missing."""
    shown = label_items(items, size)
    names = join(item['name'] for item in shown)
    out = {'width': size[0], 'height': size[1], 'items': shown,
           'alt': f'{alt}: {names}' if alt and names else alt or names}
    overlay = card_overlay_data(card, size, card_label)
    if overlay is not None:
        out['card_overlay'] = overlay
    return out


def labelled_photo(jpeg, size, items, key, alt='', *, card=None, card_label=''):
    """The photo (JPEG bytes) with the names, boxes of items, and optional green card overlay; see label_data."""
    # Registered on every call, like the corner picker: each Streamlit runtime has its own registry.
    st.components.v2.component('fc_photo_labels', html=HTML, css=CSS, js=JS)(
        key=key, width='stretch',
        data={'url': data_url(jpeg), **label_data(size, items, alt, card=card, card_label=card_label)})
