"""A button that turns the result into one picture to keep: date, calories, macros, the photo and every dish.

The visitor's browser draws it (st.components.v2, inline HTML/CSS/JS, no build step, like the corner picker), so the
server does no work, nothing is uploaded, and every page language has its own font. The photo is the one already on the
page; the reference card on it is painted over, since a kept picture is easily passed on.
"""
import streamlit as st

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
.fc-save dialog { box-sizing: border-box; width: min(94vw, 440px); max-height: 94vh; padding: 14px; border: 0;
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

JS = """
const W = 540, EDGE = 18, PAD = 20, SHARP = 2;  // the picture's width, its margin, a card's padding; pixels per unit

// The photo as it stands on the page, with or without names, or being marked.
const pagePhoto = () => {
  for (const host of document.querySelectorAll('.st-key-fc_plate *')) {
    const img = host.shadowRoot?.querySelector('.fc-labels img, .fc-corners img');
    if (img) return img;
  }
  return null;
};

async function draw(data, root) {
  const look = getComputedStyle(root);
  const colour = (name) => look.getPropertyValue('--fc-' + name).trim();  // the page's own
  const [ink, muted, line, white, ground] = ['ink', 'muted', 'line', 'card', 'bg'].map(colour);
  const photo = pagePhoto();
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
  const tag = (text, x, top, fill, edge, color, size = 14) => {  // a rounded label; returns its width
    const w = wide(text, size, 600) + 22;
    rounded(x, top, w, size + 14, (size + 14) / 2);
    paint(fill, edge);
    write(text, x + 11, top + 7 - size * 0.2, size, { weight: 600, color });
    return w;
  };
  const badge = (dish, x, y) => {
    g.beginPath();
    g.arc(x, y, 13, 0, 7);
    paint(white, dish.color, 2);
    write(dish.number, x, y - 9.1, 13, { weight: 700, color: dish.color, align: 'center' });
  };
  const card = (top, inside) => {  // inside is drawn once unseen, for its height
    g.globalAlpha = 0;
    const end = inside(top + PAD) + PAD;
    g.globalAlpha = 1;
    rounded(EDGE, top, W - 2 * EDGE, end - top, 16);
    paint(white, line);
    inside(top + PAD);
    return end;
  };
  const left = EDGE + PAD, right = W - left, room = right - left;

  const summary = (top) => {
    const chip = wide(data.weight, 14, 600) + 22;
    tag(data.weight, right - chip, top, ground, line, muted);
    let y = write(data.head, left, top, 18, { weight: 700, width: room - chip - 12 });
    y = write(data.kcal, left, y, 52, { weight: 700, height: 1.25 });
    write('kcal', left + wide(data.kcal, 52, 700) + 8, y - 39, 19, { weight: 600, color: muted });
    let x = left;
    y += 4;
    for (const [text, ...tones] of data.pills) {
      if (x > left && x + wide(text, 14, 600) + 22 > right) { x = left; y += 36; }
      x += tag(text, x, y, ...tones.map(colour)) + 8;
    }
    y += 46;
    let at = left;
    const energy = data.macros.reduce((sum, m) => sum + m.share, 0) || 1;
    for (const { share, color } of data.macros) {
      const w = share / energy * room;
      g.fillStyle = color;
      g.fillRect(at, y, Math.max(w - 2, 0), 8);
      at += w;
    }
    y += 16;
    const third = room / data.macros.length;
    return Math.max(...data.macros.map(({ name, grams, color }, i) => {
      const x0 = left + i * third;
      g.beginPath();
      g.arc(x0 + 5, y + 9.5, 5, 0, 7);
      paint(color);
      const under = write(name, x0 + 16, y, 14, { color: muted, width: third - 22 });
      return write(grams + ' g', x0, under, 21, { weight: 700 });
    }));
  };

  const picture = (top) => {
    const { width, height } = data.photo;  // what the boxes and the card are measured in
    const k = Math.min((W - 2 * EDGE) / width, 560 / height);
    const w = width * k, h = height * k, x = (W - w) / 2;
    g.save();
    rounded(x, top, w, h, 14);
    g.clip();
    g.drawImage(photo, x, top, w, h);
    if (data.card) {
      const [cx, cy] = [0, 1].map((i) => data.card.reduce((sum, p) => sum + p[i], 0) / 4);
      g.beginPath();  // a little larger than the card, so no edge of it shows
      data.card.forEach((p) => g.lineTo(x + (cx + (p[0] - cx) * 1.06) * k, top + (cy + (p[1] - cy) * 1.06) * k));
      g.closePath();
      paint('#E4E8E2', '#CBD3CA');
      const span = Math.hypot(data.card[1][0] - data.card[0][0], data.card[1][1] - data.card[0][1]) * k;
      if (wide(data.card_name, 13, 600) < span - 8) {
        write(data.card_name, x + cx * k, top + cy * k - 9.1, 13, { weight: 600, color: muted, align: 'center' });
      }
    }
    const boxed = data.dishes.filter((dish) => dish.box);
    for (const { box: b, color } of boxed) {
      const area = [x + b[0] * k, top + b[1] * k, (b[2] - b[0]) * k, (b[3] - b[1]) * k];
      for (const [edge, thick] of [['rgba(255, 255, 255, 0.9)', 5], [color, 2.5]]) {
        rounded(...area, Math.min(10, area[2] / 2, area[3] / 2));
        paint(null, edge, thick);
      }
    }
    for (const dish of boxed) badge(dish, x + dish.box[0] * k + 15, top + dish.box[1] * k + 15);
    g.restore();
    return top + h;
  };

  const list = (top) => {
    let y = write(data.list_head, left, top, 18, { weight: 700 }) + 4;
    data.dishes.forEach((dish, i) => {
      if (i) { g.fillStyle = line; g.fillRect(left, y, room, 1); }
      const kcal = dish.kcal === null ? '—' : `${dish.kcal} kcal`;
      const space = room - 38 - wide(kcal, 16, 700) - 12;
      badge(dish, left + 13, y + 26);
      write(kcal, right, y + 14, 16, { weight: 700, align: 'right' });
      const under = write(dish.name, left + 38, y + 8, 16, { weight: 700, width: space, height: 1.35 });
      y = write(dish.grams, left + 38, under, 13, { color: muted, width: space }) + 8;
    });
    return y;
  };

  const page = () => {
    g.fillStyle = ground;
    g.fillRect(0, 0, canvas.width, canvas.height);
    let y = write(data.title, left, 18, 17, { weight: 700, width: room });
    const now = new Intl.DateTimeFormat(data.lang, { dateStyle: 'long', timeStyle: 'short' }).format(new Date());
    y = card(write(now, left, y, 14, { color: muted }) + 12, summary);
    if (photo) y = picture(y + 14);
    y = card(y + 14, list);
    const site = /^(localhost|[\\d.]+)$/.test(location.hostname) ? '' : location.hostname;
    y = write(data.footer, W / 2, y + 12, 12, { color: muted, align: 'center', width: room });
    return (site ? write(site, W / 2, y, 12, { color: muted, align: 'center' }) : y) + 16;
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
