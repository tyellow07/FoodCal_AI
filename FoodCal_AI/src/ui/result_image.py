"""A button that turns the result into one picture to keep: date, calories, macros, the photo and every dish.

The visitor's browser draws it (st.components.v2, inline HTML/CSS/JS, no build step, like the corner picker), so the
server does no work, nothing is uploaded, and every page language has its own font. The photo is the one already on the
page; the reference card on it is painted over, since a kept picture is easily passed on.
"""
import json

import streamlit as st

from .photo_labels import CARD_OVERLAY_FILL, CARD_OVERLAY_STROKE, CARD_OVERLAY_STROKE_WIDTH, CARD_OVERLAY_TEXT_COLOR

HTML = ('<div class="fc-save"><button type="button" class="open"><svg viewBox="0 0 24 24" aria-hidden="true">'
        '<path d="M12 4v11m0 0 4.5-4.5M12 15l-4.5-4.5M5 19.5h14"/></svg><span></span></button>'
        '<dialog><img alt=""><p role="status"></p><div class="bar"><button type="button" class="close"></button>'
        '<button type="button" class="keep"></button></div></dialog></div>')

CSS = """
.fc-save { display: flex; justify-content: flex-end; font-family: inherit; }
.fc-save button { box-sizing: border-box; min-height: 40px; padding: 6px 16px; border-radius: 8px; cursor: pointer;
  border: 1px solid var(--fc-line); background: var(--fc-card); color: var(--fc-ink); font: inherit; font-size: 16px; }
.fc-save button:hover { border-color: var(--fc-green); color: var(--fc-green); }
.fc-save button:focus-visible { outline: 2px solid var(--fc-green); outline-offset: 2px; }
.fc-save .open { display: flex; align-items: center; justify-content: center; gap: 8px; }
.fc-save .open:disabled { opacity: 0.6; cursor: progress; }
.fc-save svg { width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 1.8;
  stroke-linecap: round; stroke-linejoin: round; }
.fc-save dialog { box-sizing: border-box; width: min(94vw, 780px); max-height: 94vh; padding: 14px; border: 0;
  border-radius: 16px; background: var(--fc-card); color: var(--fc-ink); }
.fc-save dialog[open] { display: flex; flex-direction: column; gap: 10px; }
.fc-save dialog::backdrop { background: rgba(43, 45, 42, 0.55); }
.fc-save img { flex: 0 1 auto; min-height: 0; max-width: 100%; object-fit: contain; border-radius: 10px;
  -webkit-touch-callout: default; }
.fc-save p { margin: 0; font-size: 14px; line-height: 1.45; text-align: center; color: var(--fc-muted);
  overflow-wrap: anywhere; white-space: pre-line; }
.fc-save .bar { display: flex; gap: 10px; }
.fc-save .bar button { flex: 1 1 0; }
.fc-save .bar .keep { background: var(--fc-green); border-color: var(--fc-green); color: #fff; }
.fc-save .bar .keep:hover { background: var(--fc-green-hover); }
@media (max-width: 640px) { .fc-save .open { width: 100%; } }
"""

# Shared with the meal log, which keeps the photos of a logged meal.
_CARD_STYLE_JS = (
    f'const CARD_STYLE = {json.dumps({"fill": CARD_OVERLAY_FILL, "stroke": CARD_OVERLAY_STROKE, "strokeWidth": CARD_OVERLAY_STROKE_WIDTH, "textColor": CARD_OVERLAY_TEXT_COLOR})};\n'
)

PAGE_PHOTO_JS = _CARD_STYLE_JS + """
// A photo as it stands on the page, with or without names, or being marked. where: the key of what it is drawn in.
const pagePhoto = (where) => {
  for (const host of document.querySelectorAll(`.st-key-${where}, .st-key-${where} *`)) {
    const img = host.shadowRoot?.querySelector('.fc-labels img, .fc-corners img');
    if (img) return img;
  }
  return null;
};
// Covers the reference card on a photo drawn at (x, y), k times the size the card's corners are measured in. name is
// written on it when it fits; size is the maximum label height. These pictures are passed on: the cover is opaque, and a
// little larger than the card, so no edge of it shows.
const hideCard = (g, card, x, y, k, name, { size, family }) => {
  const [mx, my] = [0, 1].map((i) => card.reduce((sum, p) => sum + p[i], 0) / 4);
  const pts = card.map((p) => [x + (mx + (p[0] - mx) * 1.06) * k, y + (my + (p[1] - my) * 1.06) * k]);
  const cx = pts.reduce((sum, p) => sum + p[0], 0) / 4;
  const cy = pts.reduce((sum, p) => sum + p[1], 0) / 4;
  g.save();
  g.beginPath();
  pts.forEach((p, i) => (i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])));
  g.closePath();
  g.fillStyle = CARD_STYLE.fill;
  g.fill();
  g.strokeStyle = CARD_STYLE.stroke;
  g.lineWidth = Math.max(1.5, CARD_STYLE.strokeWidth);
  g.lineJoin = 'round';
  g.stroke();
  const text = String(name || '').trim();
  if (text) {
    const vA = [((pts[1][0] - pts[0][0]) + (pts[2][0] - pts[3][0])) / 2,
                ((pts[1][1] - pts[0][1]) + (pts[2][1] - pts[3][1])) / 2];
    const vB = [((pts[2][0] - pts[1][0]) + (pts[3][0] - pts[0][0])) / 2,
                ((pts[2][1] - pts[1][1]) + (pts[3][1] - pts[0][1])) / 2];
    const lenA = Math.hypot(vA[0], vA[1]), lenB = Math.hypot(vB[0], vB[1]);
    const longVec = lenA >= lenB ? vA : vB, longLen = Math.max(lenA, lenB);
    let area = 0;
    for (let i = 0; i < 4; i += 1) {
      const [ax, ay] = pts[i], [bx, by] = pts[(i + 1) % 4];
      area += ax * by - bx * ay;
    }
    const perpH = longLen > 0 ? Math.abs(area) * 0.5 / longLen : 0;
    const safeW = longLen * 0.80, safeH = perpH * 0.62;
    if (safeW >= 24 && safeH >= 10) {
      let angle = Math.atan2(longVec[1], longVec[0]);
      if (angle > Math.PI / 2) angle -= Math.PI;
      if (angle <= -Math.PI / 2) angle += Math.PI;
      if (Math.abs(angle) < 0.014) angle = 0;
      let px = Math.min(size, Math.max(8.5, Math.min(safeH * 0.62, longLen * 0.16)));
      g.font = `600 ${px}px ${family}`;
      const w = g.measureText(text).width;
      if (w > safeW) px = px * (safeW / w);
      if (px >= 8) {
        g.translate(cx, cy);
        if (angle) g.rotate(angle);
        Object.assign(g, { font: `600 ${px}px ${family}`, fillStyle: CARD_STYLE.textColor,
                           textAlign: 'center', textBaseline: 'middle' });
        g.fillText(text, 0, 0);
      }
    }
  }
  g.restore();
};
"""

JS = PAGE_PHOTO_JS + """
const W = 760, EDGE = 18, GAP = 12, PAD = 14, SHARP = 2;  // width, margin, between and inside cards; pixels per unit

async function draw(data, root) {
  const look = getComputedStyle(root);
  const colour = (name) => look.getPropertyValue('--fc-' + name).trim();  // the page's own
  const [ink, muted, line, white, ground] = ['ink', 'muted', 'line', 'card', 'bg'].map(colour);
  const photo = pagePhoto('fc_plate');
  if (photo && !photo.complete) await photo.decode();
  await document.fonts.ready;
  const canvas = document.createElement('canvas');
  const g = canvas.getContext('2d');

  const rounded = (x, y, w, h, r) => {
    g.beginPath();
    g.moveTo(x + r, y);
    g.arcTo(x + w, y, x + w, y + h, r);
    g.arcTo(x + w, y + h, x, y + h, r);
    g.arcTo(x, y + h, x, y, r);
    g.arcTo(x, y, x + w, y, r);
    g.closePath();
  };
  const paint = (fill, edge, width = 1) => {
    if (fill) { g.fillStyle = fill; g.fill(); }
    if (edge) { g.strokeStyle = edge; g.lineWidth = width; g.stroke(); }
  };
  const font = (size, weight) => { g.font = `${weight} ${size}px ${look.fontFamily}`; };
  // Lines no wider than width: a break may come after a space or between two Chinese, Japanese or Korean characters,
  // but never before a closing mark.
  const parts = /[\\u2E80-\\uFFEF][、。，．：；！？）」』】〉》〜ー％]*|[^\\s\\u2E80-\\uFFEF]+\\s*|\\s+/g;
  const lines = (text, width) => {
    const out = [''];
    for (const part of text.match(parts) || []) {
      if (out[out.length - 1] && g.measureText((out[out.length - 1] + part).trimEnd()).width > width) out.push('');
      out[out.length - 1] += part;
    }
    return out.map((s) => s.trim());
  };
  // Text from top downwards; returns where it ends. align 'right' or 'center' takes x as that edge.
  const write = (text, x, top, size, options = {}) => {
    const { weight = 400, color = ink, align = 'left', width = Infinity, height = 1.4 } = options;
    font(size, weight);
    g.fillStyle = color;
    g.textAlign = align;
    const rows = lines(String(text), width);
    rows.forEach((row, i) => g.fillText(row, x, top + size * height * (i + 0.5) + size * 0.36));
    return top + rows.length * size * height;
  };
  const wide = (text, size, weight = 400) => { font(size, weight); return g.measureText(text).width; };
  const tag = (text, x, top, fill, edge, color) => {  // a rounded label; returns its width
    const w = wide(text, 12, 600) + 22;
    rounded(x, top, w, 25, 12.5);
    paint(fill, edge);
    write(text, x + 11, top + 4.1, 12, { weight: 600, color });
    return w;
  };
  const badge = (number, color, x, y) => {
    g.beginPath();
    g.arc(x, y, 10, 0, 7);
    paint(white, color, 1.8);
    write(number, x, y - 7.7, 11, { weight: 700, color, align: 'center' });
  };
  // A part is drawn from (x, top) in width w and returns where it ends; this only measures it.
  const size = (part, w = 0) => {
    const before = g.globalAlpha;
    g.globalAlpha = 0;
    const end = part(0, 0, w);
    g.globalAlpha = before;
    return end;
  };
  const card = (part) => (x, top, w, tall = 0) => {
    const h = Math.max(tall, size(part, w - 2 * PAD) + 2 * PAD);
    rounded(x, top, w, h, 12);
    paint(white, line);
    part(x + PAD, top + PAD, w - 2 * PAD, h - 2 * PAD);
    return top + h;
  };

  const total = card((x, top, w, tall = 0) => {
    const energy = data.macros.reduce((sum, m) => sum + m.share, 0) || 1;
    const lay = (spread) => {
      const chip = wide(data.weight, 12, 600) + 22;
      tag(data.weight, x + w - chip, top - 2, ground, line, muted);
      let y = write(data.head, x, top, 15, { weight: 700, width: w - chip - 8 });
      y = write(data.kcal, x, y, 42, { weight: 700, height: 1.2 });
      write('kcal', x + wide(data.kcal, 42, 700) + 7, y - 32, 16, { weight: 600, color: muted });
      let at = x;
      y += 2;
      for (const [text, ...tones] of data.pills) {
        if (at > x && at + wide(text, 12, 600) + 22 > x + w) { at = x; y += 30; }
        at += tag(text, at, y, ...tones.map(colour)) + 6;
      }
      y += 38 + spread;
      at = x;
      for (const { share, color } of data.macros) {
        g.fillStyle = color;
        g.fillRect(at, y, Math.max(share / energy * w - 2, 0), 7);
        at += share / energy * w;
      }
      y += 13;
      for (const { name, grams, share, color } of data.macros) {
        y += spread / 2;
        g.beginPath();
        g.arc(x + 4, y + 9.1, 4, 0, 7);
        paint(color);
        write(name, x + 14, y, 13, { color: muted });
        write(Math.round(share / energy * 100) + '%', x + w, y, 13, { color: muted, align: 'right' });
        y = write(grams + ' g', x + w - 52, y - 0.7, 14, { weight: 700, align: 'right' }) + 3 + spread / 2;
      }
      return y - 3;
    };
    return lay(Math.max(0, tall + top - size(() => lay(0))) / 4);
  });

  // Names, each with small print beside it (under it when there is no room), and numbers in columns; the column `apart`
  // stands a little further from the one before it.
  const table = ({ head, columns, rows, sum, note, apart }) => (x, top, w) => {
    const every = sum ? [...rows, sum] : rows;
    const widths = columns.map(([text], i) => (
      (i === apart ? 34 : 14) + Math.max(wide(text, 11, 600), ...every.map((row) => wide(row.cells[i], 13, 700)))));
    const after = (i) => widths.slice(i).reduce((all, one) => all + one, 0);
    const space = w - after(0);
    const shade = (color, usual) => (color ? (color.startsWith('#') ? color : colour(color)) : usual);
    let y = write(head, x, top, 15, { weight: 700, width: space });
    columns.forEach(([text, color], i) => (
      write(text, x + w - after(i + 1), y - 18, 11, { weight: 600, color: shade(color, muted), align: 'right' })));
    y += 3;
    for (const row of every) {
      g.fillStyle = line;
      g.fillRect(x, y, w, 1);
      y += 4;
      row.cells.forEach((cell, i) => {
        const weight = row === sum || i === columns.length - 1 ? 700 : 400;
        const color = cell === '—' ? muted : shade(columns[i][2], ink);
        write(cell, x + w - after(i + 1), y, 13, { weight, color, align: 'right' });
      });
      const from = x + (row.number ? 27 : 0), weight = row === sum ? 700 : 600, name = wide(row.name, 13, weight);
      if (row.number) badge(row.number, row.color, x + 10, y + 9.1);
      let end = write(row.name, from, y, 13, { weight, width: x + space - from });
      if (row.note && from + name + 8 + wide(row.note, 11) <= x + space) {
        write(row.note, from + name + 8, y + 1.7, 11, { color: muted });
      } else if (row.note) {
        end = write(row.note, from, end - 1, 11, { color: muted, width: x + space - from });
      }
      y = end + 4;
    }
    return note ? write(note, x, y + 3, 11, { color: muted, width: w }) : y - 2;
  };
  const halves = ({ rows, note, ...rest }) => (x, top, w) => {  // the same table, side by side in two parts
    const half = (w - 32) / 2, first = Math.ceil(rows.length / 2);
    const y = Math.max(table({ ...rest, rows: rows.slice(0, first) })(x, top, half),
                       table({ ...rest, head: '', rows: rows.slice(first) })(x + half + 32, top, half));
    return note ? write(note, x, y + 5, 11, { color: muted, width: w }) : y;
  };

  const picture = (x, top, w, tall) => {  // as large as fits, in the middle
    const { width, height } = data.photo;  // what the boxes and the card are measured in
    const k = Math.min(w / width, tall / height);
    const across = width * k, down = height * k;
    x += (w - across) / 2;
    top += (tall - down) / 2;
    g.save();
    rounded(x, top, across, down, 12);
    g.clip();
    g.drawImage(photo, x, top, across, down);
    if (data.card) hideCard(g, data.card, x, top, k, data.card_name, { size: 11, family: look.fontFamily, color: muted });
    const boxed = data.dishes.rows.filter((dish) => dish.box);
    for (const { box: b, color } of boxed) {
      const area = [x + b[0] * k, top + b[1] * k, (b[2] - b[0]) * k, (b[3] - b[1]) * k];
      for (const [edge, thick] of [['rgba(255, 255, 255, 0.9)', 4.5], [color, 2.2]]) {
        rounded(...area, Math.min(8, area[2] / 2, area[3] / 2));
        paint(null, edge, thick);
      }
    }
    for (const { box: b, color, number } of boxed) badge(number, color, x + b[0] * k + 12, top + b[1] * k + 12);
    g.restore();
  };

  const page = () => {
    g.fillStyle = ground;
    g.fillRect(0, 0, canvas.width, canvas.height);
    const room = W - 2 * EDGE;
    const dishes = card(table(data.dishes)), nutrients = card(table(data.nutrients)), flat = card(halves(data.nutrients));
    const now = new Intl.DateTimeFormat(data.lang, { dateStyle: 'long', timeStyle: 'short' }).format(new Date());
    let y = write(data.title, EDGE + 2, 13, 16, { weight: 700 });
    if (wide(data.title, 16, 700) + wide(now, 12.5) + 24 < room) {
      write(now, W - EDGE - 2, 16, 12.5, { color: muted, align: 'right' });
    } else {
      y = write(now, EDGE + 2, y, 12.5, { color: muted });
    }
    y += 9;
    if (photo) {
      // An upright photo stands beside the total and the other nutrients, as high as both; a wide one beside the total.
      const shape = data.photo.width / data.photo.height, beside = (w) => size(total, w) + GAP + size(nutrients, w);
      const fits = (w) => Math.min(380, Math.max(236, beside(w) * shape));  // the photo's width beside cards this wide
      let across = fits(room - fits(350) - GAP);  // twice, as wider cards can be lower
      const upright = across / shape > beside(room - across - GAP) - 40;
      if (!upright) across = Math.min(400, size(total, 330) * 1.35 * shape);
      const x = EDGE + across + GAP, w = room - across - GAP;
      const tall = upright ? beside(w) : Math.max(size(total, w), across / shape);
      picture(EDGE, y, across, tall);
      const end = total(x, y, w, upright ? 0 : tall);
      if (upright) nutrients(x, end + GAP, w);
      y = dishes(EDGE, y + tall + GAP, room) + GAP;
      if (!upright) y = flat(EDGE, y, room) + GAP;
    } else {
      for (const part of [total, dishes, flat]) y = part(EDGE, y, room) + GAP;
    }
    const site = /^(localhost|[\\d.]+)$/.test(location.hostname) ? '' : location.hostname;
    y = write(data.footer, W / 2, y - 2, 11, { color: muted, align: 'center', width: room });
    return (site ? write(site, W / 2, y, 11, { color: muted, align: 'center' }) : y) + 12;
  };
  const height = Math.ceil(page());  // once for the height, then for real
  canvas.width = W * SHARP;
  canvas.height = height * SHARP;
  g.scale(SHARP, SHARP);
  page();
  return new Promise((done, fail) => {
    canvas.toBlob((blob) => (blob ? done(blob) : fail(new Error('no picture'))), 'image/jpeg', 0.92);
  });
}

export default function (component) {
  const { data, parentElement } = component;
  const root = parentElement.querySelector('.fc-save');
  const [open, dialog, img, note, close, keep] =
    ['.open', 'dialog', 'img', 'p', '.close', '.keep'].map((name) => root.querySelector(name));
  const first = !root.page;
  root.page = data;
  open.querySelector('span').textContent = data.words.button;
  close.textContent = data.words.close;
  keep.textContent = data.words.keep;
  img.alt = data.words.button;
  dialog.setAttribute('aria-label', data.words.button);
  if (!first) {
    if (open.disabled || dialog.open) root.make();  // a weight typed just before the press reaches the page after it
    return;
  }

  let file = null, turn = 0;
  const touch = matchMedia('(pointer: coarse)').matches;
  // An iPhone keeps a downloaded picture among its files; its share sheet puts it among the photos.
  const iPhone = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);  // an iPad says it is a Mac
  root.make = async () => {
    const mine = ++turn;
    open.disabled = true;
    let made = null;
    try {
      const blob = await draw(root.page, root);
      const d = new Date(), two = (n) => String(n).padStart(2, '0');
      const day = [d.getFullYear(), two(d.getMonth() + 1), two(d.getDate())].join('-');
      made = new File([blob], `FoodCal_${day}_${two(d.getHours())}${two(d.getMinutes())}.jpg`, { type: 'image/jpeg' });
    } catch (error) {
      console.error('FoodCal picture', error);
    }
    if (mine !== turn) return;  // newer numbers are being drawn
    file = made;
    URL.revokeObjectURL(img.src);
    if (file) {
      img.src = URL.createObjectURL(file);
      await img.decode().catch(() => {});  // so the window opens at its size
    }
    img.hidden = keep.hidden = !file;
    note.textContent = file ? (touch ? root.page.words.hint : '') : root.page.words.failed;
    open.disabled = false;
    if (!dialog.open) dialog.showModal();
  };
  open.addEventListener('click', root.make);
  keep.addEventListener('click', async () => {
    if (iPhone && navigator.canShare?.({ files: [file] })) {
      try {
        await navigator.share({ files: [file] });
        dialog.close();
        return;
      } catch (error) {
        if (error.name === 'AbortError') return;  // closed without choosing
      }
    }
    const link = document.createElement('a');
    link.href = img.src;
    link.download = file.name;
    dialog.append(link);
    link.click();
    link.remove();
    // A browser inside another app, such as LINE's, may ignore the download, so the other way stays in sight.
    note.textContent = root.page.words.saved.replace('{name}', file.name) + (touch ? '\\n' + root.page.words.hint : '');
  });
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', (ev) => { if (ev.target === dialog) dialog.close(); });  // beside the picture
}
"""


def save_button(key, data):
    """Draw the button. data: see app.picture_data; every text is already in the page's language."""
    # Registered on every call, like the corner picker: each Streamlit runtime has its own registry.
    st.components.v2.component('fc_result_image', html=HTML, css=CSS, js=JS)(key=key, width='stretch', data=data)
