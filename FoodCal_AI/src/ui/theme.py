"""Productized warm off-white & deep sage green UI theme helpers (pure HTML/CSS, no Streamlit import).

Palette:
  - Main background: #FAF9F6 (warm off-white)
  - Secondary surface / cards / expanders: #F1EFEA (light linen gray)
  - Primary accent: #3F6A4E (deep sage green)
  - Primary ink: #2B2D2A | Secondary ink: #636761
  - Muted natural nutrition & dish palette:
      vegetables #5B8A68 | carbs #C2954B | protein #B86852 | fat #668499

Typography scale:
  - Hero kcal: 52px bold | Macro values: 26px bold | Section titles: 19px bold
  - Dish names, table rows, nutrient list: 16-17px | Body text & buttons: 14-15px
"""
from html import escape

from src.portion.nutrition_model import NUTRIENTS
from .i18n import t

CSS = """
<style>
:root {
  --fc-bg:#FAF9F6; --fc-surface:#F1EFEA; --fc-card:#FFFFFF; --fc-line:#E6E2DA;
  --fc-ink:#2B2D2A; --fc-muted:#636761;
  --fc-green:#3F6A4E; --fc-green-hover:#355B42; --fc-green-soft:#EDF2EE; --fc-green-line:#CFE0D3;
  --fc-warm-soft:#FBF5EB; --fc-warm-line:#EADBC2; --fc-warm-ink:#8E652B;
  --fc-veg:#5B8A68; --fc-carb:#C2954B; --fc-protein:#B86852; --fc-fat:#668499;
}
.stApp { background: var(--fc-bg); color: var(--fc-ink); font-size: 15px; }
.block-container { padding-top: 2.8rem; padding-bottom: 2.5rem; max-width: 1180px; }

/* Harmonious cards with generous breathing room */
.st-key-fc_plate, .st-key-fc_recognition, .st-key-fc_start, .st-key-fc_upload, .st-key-fc_guides, .st-key-fc_samples {
  background: var(--fc-card); border-radius: 16px !important; border: 1px solid var(--fc-line) !important;
  padding: 1.25rem 1.35rem !important; box-shadow: 0 1px 3px rgba(43,45,42,.03); }
.st-key-fc_plate [data-testid="stImage"] img { max-height: 62vh; object-fit: contain; border-radius: 12px; }

/* Homepage centred single-column flow */
.st-key-fc_upload, .st-key-fc_guides, .st-key-fc_samples, .st-key-fc_home_info, .fc-or {
  max-width: 820px; width: 100%; margin-left: auto !important; margin-right: auto !important; }
.st-key-fc_upload, .st-key-fc_guides, .st-key-fc_samples { padding: 1.45rem 1.6rem 1.35rem !important; }
.st-key-fc_guides [data-testid="stImage"] img { border-radius: 12px; border: 1px solid var(--fc-line); }
.fc-guide-head { font-weight: 700; color: var(--fc-ink); font-size: 15px; margin: 0 0 .35rem; }
.fc-guide-cap { color: var(--fc-muted); font-size: 13.5px; line-height: 1.5; margin: .35rem 0 0; }
.st-key-fc_home_info [data-testid="stExpander"],
.st-key-fc_result_foot [data-testid="stExpander"] {
  background: var(--fc-surface); border: 1px solid var(--fc-line) !important; border-radius: 14px !important;
  margin-bottom: .55rem; overflow: hidden; }
.st-key-fc_home_info [data-testid="stExpander"] summary,
.st-key-fc_result_foot [data-testid="stExpander"] summary {
  color: var(--fc-ink); font-weight: 600; font-size: 15px; }
.st-key-fc_home_info [data-testid="stExpander"] details,
.st-key-fc_result_foot [data-testid="stExpander"] details { border: 0; }
.st-key-fc_result_foot { margin-top: 1.15rem; }
.st-key-fc_plate { scroll-margin-top: 4rem; }  /* the fixed bar at the top must not cover it after a scroll */
.st-key-fc_marking { scroll-margin-top: 4.5rem; }
@media (min-height: 820px) { .st-key-fc_marking { scroll-margin-top: 8.5rem; } }  /* there is room for the heading too */

/* Typography */
.fc-title2 { font-size:20px; font-weight:700; color:var(--fc-ink); line-height:1.35; margin:.2rem 0 .25rem; }
.fc-title3 { font-size:18px; font-weight:700; color:var(--fc-ink); line-height:1.35; margin:.15rem 0 .2rem; }
.fc-lead { color:var(--fc-muted); font-size:15px; line-height:1.55; margin-bottom:.55rem; }

/* Upload dropzone */
.st-key-fc_upload [data-testid="stFileUploaderDropzone"] { min-height:200px; border:1.5px dashed #BDD0C2;
  border-radius:14px; background:#F8FAF8; flex-direction:column !important; align-items:center; justify-content:center;
  gap:.6rem; padding:1.5rem 1.2rem; text-align:center; transition:background .15s ease, border-color .15s ease; }
.st-key-fc_upload [data-testid="stFileUploaderDropzone"]:hover { background:var(--fc-green-soft); border-color:var(--fc-green); }
.st-key-fc_upload [data-testid="stFileUploaderDropzone"]::before { content:''; order:0; width:52px; height:52px;
  border-radius:50%; background:var(--fc-green-soft) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%233F6A4E' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M4 8h3l1.5-2h7L17 8h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z'/%3E%3Ccircle cx='12' cy='13' r='3.5'/%3E%3C/svg%3E") center / 26px no-repeat; }
.st-key-fc_upload [data-testid="stFileUploaderDropzoneInstructions"] { order:1; width:100%; margin:0 !important;
  justify-content:center; text-align:center; }
.st-key-fc_upload [data-testid="stFileUploaderDropzoneInstructions"] > div { align-items:center; }
.st-key-fc_upload [data-testid="stFileUploaderDropzoneInstructions"] span { display:none; }
.st-key-fc_upload [data-testid="stFileUploaderDropzoneInstructions"] > div::before { content:var(--fc-t-drop-title);
  color:var(--fc-ink); font-weight:650; font-size:17px; }
.st-key-fc_upload [data-testid="stFileUploaderDropzone"] > span { order:2; }
.st-key-fc_upload [data-testid="stFileUploaderDropzone"]::after { content:var(--fc-t-drop-note);
  order:3; color:var(--fc-muted); font-size:14px; }
.st-key-fc_upload [data-testid="stFileUploaderDropzone"] button { background:var(--fc-green); border-color:var(--fc-green);
  color:#fff; border-radius:10px; padding:.5rem 1.4rem; font-size:15px; }
.st-key-fc_upload [data-testid="stFileUploaderDropzone"] button:hover { background:var(--fc-green-hover); border-color:var(--fc-green-hover); color:#fff; }
.st-key-fc_upload [data-testid="stFileUploaderDropzone"] button p { display:none; }
.st-key-fc_upload [data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"]::after {
  content:var(--fc-t-choose); font-weight:600; font-size:15px; }

/* Tips row under upload box */
.fc-tips { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:1rem; margin:1.05rem 0 1rem; }
.fc-tip { display:flex; gap:.65rem; align-items:flex-start; color:var(--fc-muted); font-size:14px; line-height:1.5; }
.fc-tip svg { flex:0 0 34px; }
.fc-tip b { display:block; color:var(--fc-ink); font-size:15px; font-weight:650; margin-bottom:.1rem; }

.fc-or { display:flex; align-items:center; gap:.8rem; color:var(--fc-muted); font-size:14px; margin:.7rem 0; }
.fc-or::before, .fc-or::after { content:''; flex:1; height:1px; background:var(--fc-line); }
.st-key-fc_samples [data-testid="stImage"] img { height:146px; object-fit:cover; border-radius:10px; }
.fc-sample-name { font-weight:600; color:var(--fc-ink); font-size:15px; margin:.12rem 0 .55rem;
                  white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.fc-divider { height:1px; background:var(--fc-line); margin:.9rem 0 .75rem; }

/* Compact side & eye-level vertical profile photo cards */
.st-key-fc_side_drop [data-testid="stFileUploaderDropzone"],
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzone"] { min-height:70px; border:1.5px dashed #C7D4C9;
  border-radius:12px; background:var(--fc-bg); flex-direction:row !important; align-items:center; gap:.75rem;
  padding:.55rem .85rem; transition:background .15s ease, border-color .15s ease; }
.st-key-fc_side_drop [data-testid="stFileUploaderDropzone"]:hover,
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzone"]:hover { background:var(--fc-green-soft); border-color:var(--fc-green); }
.st-key-fc_side_drop [data-testid="stFileUploaderDropzone"]::before { content:''; order:0; flex:0 0 40px; height:40px;
  border-radius:10px; background:var(--fc-green-soft) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32' fill='none' stroke='%233F6A4E' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M3 26.5h26'/%3E%3Cpath d='M15.5 20.5h13c0 3-2.9 5.5-6.5 5.5s-6.5-2.5-6.5-5.5z'/%3E%3Crect x='2.5' y='8.5' width='9' height='6.5' rx='1.3'/%3E%3Ccircle cx='7' cy='11.75' r='1.6'/%3E%3Cpath d='M12.5 13.5l4.5 4' stroke-dasharray='1.6 1.8'/%3E%3C/svg%3E") center / 28px no-repeat; }
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzone"]::before { content:''; order:0; flex:0 0 40px; height:40px;
  border-radius:10px; background:var(--fc-green-soft) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32' fill='none' stroke='%233F6A4E' stroke-width='1.6' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M2.5 26.5h27'/%3E%3Crect x='4' y='15.5' width='7' height='11' rx='1.2'/%3E%3Cpath d='M14 17.5h14l-2 9h-10z'/%3E%3Cpath d='M21 8.5v7' stroke-dasharray='1.6 1.8'/%3E%3Cpath d='M18.5 11l2.5-2.5 2.5 2.5'/%3E%3C/svg%3E") center / 28px no-repeat; }
.st-key-fc_side_drop [data-testid="stFileUploaderDropzoneInstructions"],
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzoneInstructions"] { order:1; flex:1 1 auto; margin:0 !important;
  text-align:left; }
.st-key-fc_side_drop [data-testid="stFileUploaderDropzoneInstructions"] > div,
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzoneInstructions"] > div { align-items:flex-start; }
.st-key-fc_side_drop [data-testid="stFileUploaderDropzoneInstructions"] span,
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzoneInstructions"] span { display:none; }
.st-key-fc_side_drop [data-testid="stFileUploaderDropzoneInstructions"] > div::before { content:var(--fc-t-side-title);
  color:var(--fc-ink); font-weight:650; font-size:15px; }
.st-key-fc_side_drop [data-testid="stFileUploaderDropzoneInstructions"] > div::after {
  content:var(--fc-t-side-note); color:var(--fc-muted); font-size:14px; }
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzoneInstructions"] > div::before { content:var(--fc-t-profile-title);
  color:var(--fc-ink); font-weight:650; font-size:15px; }
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzoneInstructions"] > div::after {
  content:var(--fc-t-profile-note); color:var(--fc-muted); font-size:14px; }
.st-key-fc_side_drop [data-testid="stFileUploaderDropzone"] > span,
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzone"] > span { order:2; }
.st-key-fc_side_drop [data-testid="stFileUploaderDropzone"] button,
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzone"] button { border-radius:10px; white-space:nowrap !important; }
.st-key-fc_side_drop [data-testid="stFileUploaderDropzone"] button p,
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzone"] button p { display:none; }
.st-key-fc_side_drop [data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"]::after,
.st-key-fc_profile_drop [data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"]::after {
  content:var(--fc-t-choose); font-weight:600; font-size:14px; white-space:nowrap; }

.st-key-fc_start .st-key-fc_side_drop [data-testid="stFileUploaderDropzone"]::before,
.st-key-fc_start .st-key-fc_profile_drop [data-testid="stFileUploaderDropzone"]::before { display:none; }

.fc-side-tip { margin:.35rem 0 1rem; font-size:14px; color:var(--fc-muted); }
.fc-side-tip summary { cursor:pointer; color:var(--fc-green); font-weight:550; font-size:14px; list-style-position:inside; }
.fc-side-tip p { margin:.3rem 0 0; line-height:1.55; color:var(--fc-muted); font-size:14px; }
.fc-side-tip img { display:block; width:100%; height:auto; margin-top:.55rem; border-radius:10px; border:1px solid var(--fc-line); }

.st-key-fc_side_staged, .st-key-fc_profile_staged { background:var(--fc-bg); border:1px solid var(--fc-line); border-radius:12px;
  padding:.6rem .75rem !important; }
.st-key-fc_side_staged [data-testid="stHorizontalBlock"],
.st-key-fc_profile_staged [data-testid="stHorizontalBlock"] { flex-wrap:nowrap !important; gap:.75rem !important; }
.st-key-fc_side_staged [data-testid="stColumn"]:first-child,
.st-key-fc_profile_staged [data-testid="stColumn"]:first-child { flex:0 0 112px !important; width:112px !important;
  min-width:112px !important; }
.st-key-fc_side_staged [data-testid="stColumn"]:last-child,
.st-key-fc_profile_staged [data-testid="stColumn"]:last-child { flex:1 1 auto !important; width:auto !important;
  min-width:0 !important; }
.st-key-fc_side_staged [data-testid="stImage"] img,
.st-key-fc_profile_staged [data-testid="stImage"] img { height:84px; object-fit:cover; border-radius:8px; }
.st-key-fc_side_staged .stButton, .st-key-fc_profile_staged .stButton { margin-top:.35rem; }
.st-key-fc_side_staged .stButton button p,
.st-key-fc_profile_staged .stButton button p { white-space:normal; line-height:1.3; }

/* The language menu, pinned to the top right */
.st-key-fc_lang { position:fixed; top:.6rem; right:3.4rem; width:13rem !important; z-index:999991; }
.st-key-fc_lang [data-testid="stSelectbox"] [role="group"] { padding-left:1.8rem; background-repeat:no-repeat;
  background-position:.65rem center; background-size:16px;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%233F6A4E' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round'%3E%3Ccircle cx='12' cy='12' r='9'/%3E%3Cpath d='M3 12h18'/%3E%3Cpath d='M12 3a14 14 0 0 1 0 18a14 14 0 0 1 0-18'/%3E%3C/svg%3E"); }

/* Readable buttons & checkboxes (14-15px minimum); plate action buttons stay single-line */
[data-testid^="stBaseButton"] [data-testid="stMarkdownContainer"],
[data-testid^="stBaseButton"] [data-testid="stMarkdownContainer"] p {
  font-size:15px !important; line-height:1.3; text-align:center; }
.st-key-fc_plate_actions [data-testid^="stBaseButton"] { padding-left:.7rem !important; padding-right:.7rem !important; }
.st-key-fc_plate_actions [data-testid^="stBaseButton"] [data-testid="stMarkdownContainer"],
.st-key-fc_plate_actions [data-testid^="stBaseButton"] [data-testid="stMarkdownContainer"] p {
  white-space:nowrap !important; word-break:keep-all !important; font-size:15px !important; overflow:visible !important; }
.st-key-fc_plate_actions [data-testid="stCheckbox"] [data-testid="stWidgetLabel"] p {
  white-space:nowrap !important; font-size:15px !important; }
[data-testid="stCheckbox"] [data-testid="stWidgetLabel"] [data-testid="stMarkdownContainer"],
[data-testid="stCheckbox"] [data-testid="stWidgetLabel"] [data-testid="stMarkdownContainer"] p {
  font-size:15px !important; line-height:1.35; }

/* Minimal productized header (no NTHU team header or duplicate badge at top) */
.fc-title { font-size:30px; font-weight:700; color:var(--fc-ink); margin:0; line-height:1.25; letter-spacing:-.01em; }
/* The button that opens the meal log is level with the title, at the other end of its row */
.st-key-fc_title { flex-wrap:nowrap !important; justify-content:space-between; gap:.6rem !important; }
.st-key-fc_title > :first-child { flex:0 1 auto; width:auto !important; min-width:0; }
.st-key-fc_title [data-testid="stMarkdownContainer"] { margin-bottom:0 !important; }  /* else Streamlit lifts a text by half of it */
/* On every page but the first the title leads back there: a button, or a link while an analysis runs. Both look alike. */
.fc-title-compact, .st-key-go_home button, .st-key-go_home button [data-testid="stMarkdownContainer"],
.st-key-go_home button [data-testid="stMarkdownContainer"] p { font-size:24px !important; font-weight:700 !important;
  color:var(--fc-ink); line-height:1.25 !important; letter-spacing:-.01em; text-align:left !important; white-space:normal !important; }
.st-key-go_home button { display:block !important; min-height:0 !important; padding:0 !important; border:0 !important; background:none !important; }
.fc-title-compact a { color:inherit !important; text-decoration:none !important; }
.fc-title-compact:hover, .st-key-go_home button:hover [data-testid="stMarkdownContainer"] p { color:var(--fc-green); }
.fc-title-compact a:focus-visible, .st-key-go_home button:focus-visible { outline:2px solid var(--fc-green) !important; outline-offset:4px;
  border-radius:4px; box-shadow:none !important; }
.fc-tagline { color:var(--fc-muted); font-size:16px; margin:-.45rem 0 1.1rem; line-height:1.5; }

/* 3-step onboarding bar (shown only on homepage before a photo is chosen) */
.fc-steps { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:.8rem; margin:.1rem 0 1.2rem; }
.fc-step { display:flex; gap:.75rem; align-items:flex-start; background:var(--fc-surface);
           border:1px solid var(--fc-line); border-radius:14px; padding:.9rem 1rem; transition:background .15s ease; }
.fc-step.done { background:var(--fc-green-soft); border-color:var(--fc-green-line); }
.fc-step .n { flex:0 0 28px; height:28px; border-radius:50%; background:var(--fc-card);
              border:1px solid var(--fc-line); color:var(--fc-muted); font-size:14px; font-weight:700;
              display:flex; align-items:center; justify-content:center; margin-top:.08rem; }
.fc-step.done .n { background:var(--fc-green); border-color:var(--fc-green); color:#FFFFFF; }
.fc-step .t { font-weight:700; font-size:16px; color:var(--fc-ink); line-height:1.35; }
.fc-step .d { color:var(--fc-muted); font-size:14px; line-height:1.5; margin-top:.2rem; }

/* Soft rule banner inside collapsible info sections */
.fc-rule { display:flex; gap:.85rem; align-items:flex-start; background:var(--fc-card); color:var(--fc-ink);
           border:1px solid var(--fc-line); border-left:3.5px solid var(--fc-green); border-radius:10px;
           padding:.8rem 1rem; margin:.2rem 0 .75rem; }
.fc-rule b { color:var(--fc-green); letter-spacing:.04em; font-size:14px; white-space:nowrap; margin-top:.1rem; }
.fc-rule span { font-size:14px; line-height:1.55; color:var(--fc-ink); }

/* FAQ items inside homepage expander */
.fc-faq { display:flex; flex-direction:column; gap:.75rem; padding:.2rem 0; }
.fc-faq-item { background:var(--fc-card); border:1px solid var(--fc-line); border-radius:12px; padding:.85rem 1rem; }
.fc-faq-q { font-weight:700; color:var(--fc-ink); font-size:15px; margin-bottom:.28rem; }
.fc-faq-a { color:var(--fc-muted); font-size:14px; line-height:1.6; }

/* Top full-width Hero Summary (first layer on result screen — desktop & mobile) */
.fc-hero { background:var(--fc-card); border:1px solid var(--fc-line); border-radius:18px;
           padding:1.4rem 1.6rem; margin:0 0 1.2rem; box-shadow:0 1px 4px rgba(43,45,42,.04); }
.fc-hero-grid { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1.28fr); gap:1.45rem; align-items:center; }
.fc-hero-top { display:flex; justify-content:space-between; align-items:center; gap:.75rem; margin-bottom:.25rem; }
.fc-hero-kcal { font-size:52px; font-weight:700; color:var(--fc-ink); line-height:1.05; letter-spacing:-.02em; margin:.15rem 0 .65rem; font-variant-numeric:tabular-nums; }
.fc-hero-kcal small { font-size:20px; color:var(--fc-muted); font-weight:600; margin-left:.3rem; letter-spacing:0; }
.fc-split-badges { display:flex; flex-wrap:wrap; gap:.55rem; margin:.15rem 0 0; }
.fc-split-pill { display:inline-flex; align-items:center; gap:.4rem; padding:.38rem .85rem; border-radius:999px;
                 font-size:14px; font-weight:650; line-height:1.3; font-variant-numeric:tabular-nums; }
.fc-split-vis { background:var(--fc-green-soft); color:var(--fc-green); border:1px solid var(--fc-green-line); }
.fc-split-rec { background:var(--fc-warm-soft); color:var(--fc-warm-ink); border:1px solid var(--fc-warm-line); }
.fc-left-out { margin-top:.75rem; font-size:15px; line-height:1.5; color:var(--fc-ink); }
.fc-hero-macros { background:var(--fc-surface); border:1px solid var(--fc-line); border-radius:14px; padding:1rem 1.15rem; }
.fc-macro-cards { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:.6rem; margin-top:.75rem; }
.fc-macro-card { background:var(--fc-card); border:1px solid var(--fc-line); border-radius:12px; padding:.65rem .75rem; }
.fc-macro-card .lbl { display:flex; align-items:center; font-size:14px; color:var(--fc-muted); font-weight:600; white-space:nowrap; }
.fc-macro-card .val { font-size:25px; font-weight:700; color:var(--fc-ink); margin-top:.22rem; line-height:1.15; white-space:nowrap; font-variant-numeric:tabular-nums; }
.fc-macro-card .val small { font-size:15px; font-weight:600; color:var(--fc-muted); margin-left:2px; }
.fc-hero-empty { background:var(--fc-surface); border:1px solid var(--fc-line); border-radius:16px;
                 padding:1.1rem 1.35rem; margin:0 0 1.15rem; color:var(--fc-muted); font-size:15px; line-height:1.55; }

/* Card titles (18-20px bold dark ink), dish list (16-17px), nutrition tables (16-17px) */
.fc-label { color:var(--fc-ink); font-size:19px; font-weight:700; letter-spacing:0; line-height:1.3; }
.fc-sublabel { color:var(--fc-muted); font-size:15px; font-weight:650; letter-spacing:0; }
.fc-head { display:flex; justify-content:space-between; align-items:center; gap:.5rem; margin-bottom:.85rem; }
.fc-chip { background:var(--fc-surface); color:var(--fc-muted); border:1px solid var(--fc-line);
           border-radius:999px; padding:4px 12px; font-size:14px; font-weight:600; white-space:nowrap; }
.fc-dish { font-size:20px; font-weight:700; color:var(--fc-ink); line-height:1.35; margin:.1rem 0 .6rem; }
.fc-sub { color:var(--fc-muted); font-size:15px; margin-bottom:.75rem; line-height:1.55; }
.fc-row { display:flex; gap:.8rem; align-items:center; padding:.15rem 0; }
.fc-num { flex:0 0 36px; height:36px; border-radius:50%; border:1.5px solid var(--fc-green-line); background:var(--fc-green-soft);
          display:flex; align-items:center; justify-content:center; font-size:14px; font-weight:700; color:var(--fc-green); }
.fc-name { font-weight:700; color:var(--fc-ink); font-size:17px; line-height:1.3; }
.fc-meta { color:var(--fc-muted); font-size:14px; line-height:1.45; margin-top:.1rem; font-variant-numeric:tabular-nums; }
.fc-hidden { color:var(--fc-warm-ink); font-size:14px; margin-top:.15rem; font-variant-numeric:tabular-nums; }

/* Dish group cards & per-ingredient breakdown rows */
.st-key-fc_recognition [class*="st-key-fc_dish_"] {
  background:var(--fc-bg); border:1px solid var(--fc-line); border-radius:14px;
  padding:.85rem .95rem .7rem !important; margin-bottom:.75rem; }
.st-key-fc_recognition [class*="st-key-fc_dish_"]:last-child { margin-bottom:0; }
.fc-ing-head { font-size:12.5px; font-weight:650; color:var(--fc-muted); letter-spacing:.02em;
               border-top:1px solid var(--fc-line); padding-top:.55rem; margin:.35rem 0 .25rem; }
.fc-ing-label { display:flex; align-items:center; flex-wrap:wrap; gap:.38rem; padding:.32rem 0; min-height:34px;
                box-sizing:border-box; }
.fc-ing-name { font-size:15px; font-weight:550; color:var(--fc-ink); line-height:1.3; }
.fc-ing-name.is-zero { color:var(--fc-muted); text-decoration:line-through; }
.fc-ing-badge { display:inline-flex; align-items:center; padding:1px 7px; border-radius:999px; font-size:11.5px;
                font-weight:600; line-height:1.35; background:var(--fc-green-soft); color:var(--fc-green);
                border:1px solid var(--fc-green-line); white-space:nowrap; }
.fc-ing-est { font-size:12.5px; color:var(--fc-muted); font-variant-numeric:tabular-nums; white-space:nowrap; }
.fc-kept-dish { padding:.8rem 0; border-top:1px solid var(--fc-line); }  /* a logged meal's dishes, to read only */
.fc-kept-ings { margin:.35rem 0 0 calc(36px + .8rem); }
.fc-kept-ing { display:flex; justify-content:space-between; align-items:center; gap:.75rem; }
.fc-kept-ing b { font-size:15px; font-weight:600; white-space:nowrap; font-variant-numeric:tabular-nums; }
.fc-ing-empty { font-size:13.5px; color:var(--fc-muted); padding:.35rem 0 .2rem; line-height:1.5; }

/* Scoped horizontal layouts inside dish group cards (desktop & phone) */
[class*="st-key-fc_dh_"] [data-testid="stHorizontalBlock"] { flex-wrap:nowrap !important; gap:.6rem !important; align-items:flex-start !important; }
[class*="st-key-fc_dh_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child { flex:1 1 0 !important; width:auto !important; min-width:0 !important; }
[class*="st-key-fc_dh_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child { flex:0 0 148px !important; width:148px !important; min-width:148px !important; }

[class*="st-key-fc_ir_"] [data-testid="stHorizontalBlock"] { flex-wrap:nowrap !important; gap:.45rem !important; align-items:center !important; }
[class*="st-key-fc_ir_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(1) { flex:1 1 0 !important; width:auto !important; min-width:0 !important; }
[class*="st-key-fc_ir_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) { flex:0 0 132px !important; width:132px !important; min-width:132px !important; }
[class*="st-key-fc_ir_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) { flex:0 0 36px !important; width:36px !important; min-width:36px !important; }
[class*="st-key-fc_ir_"] [data-testid^="stBaseButton"] { min-height:34px !important; height:34px !important; padding:0 !important;
  border-color:transparent !important; background:transparent !important; color:var(--fc-muted) !important; }
[class*="st-key-fc_ir_"] [data-testid^="stBaseButton"]:hover { color:var(--fc-protein) !important; background:#F7ECE8 !important; }

[class*="st-key-fc_da_"] { margin-top:.35rem; }
[class*="st-key-fc_da_"] [data-testid="stHorizontalBlock"] { flex-wrap:nowrap !important; gap:.45rem !important; }
[class*="st-key-fc_da_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { flex:1 1 0 !important; width:auto !important; min-width:0 !important; }
[class*="st-key-fc_da_"] [data-testid^="stBaseButton"] { min-height:34px !important; padding:.25rem .75rem !important; border-radius:8px !important; }
[class*="st-key-fc_da_"] [data-testid^="stBaseButton"] [data-testid="stMarkdownContainer"] p { font-size:13.5px !important; white-space:nowrap !important; }
[class*="st-key-fc_add_"] { background:var(--fc-card); border:1px solid var(--fc-green-line); border-radius:10px; padding:.65rem .75rem !important; margin:.35rem 0; }

.fc-recipes { border-left:3px solid var(--fc-warm-line); background:var(--fc-warm-soft); border-radius:0 10px 10px 0;
              padding:.6rem .85rem; margin:.15rem 0 .9rem; }
.fc-recipes-head { color:var(--fc-warm-ink); font-size:14px; font-weight:650; line-height:1.4; margin-bottom:.3rem; }
.fc-recipe { color:var(--fc-ink); font-size:14px; line-height:1.45; margin:.15rem 0; }
.fc-recipe b { font-weight:650; margin-right:.35rem; }

/* Right-hand detail nutrition panel */
.fc-panel { background:var(--fc-surface); border:1px solid var(--fc-line); border-radius:16px; padding:1.15rem 1.2rem; }
.fc-panel-card { background:var(--fc-card); border:1px solid var(--fc-line); border-radius:14px; padding:1.1rem 1.15rem; margin-bottom:.95rem; }
.fc-panel-card:last-child { margin-bottom:0; }
.fc-kcal { font-size:48px; font-weight:700; color:var(--fc-ink); line-height:1.05; }
.fc-kcal small { font-size:18px; color:var(--fc-muted); font-weight:500; margin-left:.3rem; }
.fc-bar { display:flex; height:10px; border-radius:999px; overflow:hidden; margin:.65rem 0 .45rem; background:#E2DFD7; gap:2px; }
.fc-macro { display:flex; justify-content:space-between; padding:.5rem 0; border-bottom:1px solid var(--fc-line); font-size:16px; }
.fc-dot { display:inline-block; width:9px; height:9px; border-radius:50%; margin-right:.45rem; flex-shrink:0; }
.fc-note { background:var(--fc-bg); border:1px solid var(--fc-line); border-radius:10px; padding:.7rem .85rem;
           font-size:14px; color:var(--fc-muted); line-height:1.55; margin:.75rem 0; }
.fc-nut-head { margin:0 0 .55rem; color:var(--fc-ink); font-size:19px; font-weight:700; line-height:1.3; }
.fc-nut { display:flex; justify-content:space-between; align-items:flex-start; gap:.75rem; padding:.5rem 0;
          border-bottom:1px solid #ECE8E0; font-size:16px; line-height:1.4; }
.fc-nut:last-of-type { border-bottom:none; padding-bottom:0; }
.fc-nut b { white-space:nowrap; color:var(--fc-ink); font-size:16px; }
table.fc-table { width:100%; border-collapse:collapse; font-size:16px; margin:0; }
table.fc-table th, table.fc-table td { border-width:0 0 1px; }  /* Streamlit draws every side of a cell */
.fc-table th { color:var(--fc-muted); font-weight:600; font-size:14px; text-align:right; padding:.45rem .3rem;
               border-bottom:1px solid var(--fc-line); white-space:nowrap; }
.fc-table th:first-child, .fc-table td:first-child { text-align:left; min-width:4.5em; }
.fc-table td { text-align:right; padding:.55rem .3rem; border-bottom:1px solid #ECE8E0; color:var(--fc-ink); font-size:16px; }
.fc-table td b.fc-range { white-space:nowrap; font-weight:inherit; }  /* 0.8–1.4 stays on one line */
table.fc-side-table th { white-space:normal; line-height:1.3; vertical-align:bottom; }
.fc-table td.fc-col-rec { color:var(--fc-warm-ink); font-weight:600; }
.fc-table tr.total td { font-weight:700; border-bottom:none; padding-top:.65rem; font-size:17px; }
.fc-empty { color:var(--fc-muted); font-size:15px; padding:1rem 0; line-height:1.55; }

/* Low-profile footer for course / project attribution */
.fc-footer { margin-top:2.2rem; padding-top:1rem; border-top:1px solid var(--fc-line);
             text-align:center; color:var(--fc-muted); font-size:13px; letter-spacing:.03em; }

/* Details items inside bottom collapsible sections */
.fc-detail-list { display:flex; flex-direction:column; gap:.45rem; font-size:14px; color:var(--fc-muted); line-height:1.6; }
.fc-detail-list b { color:var(--fc-ink); }

/* Keep mobile_summary helper styled cleanly for backwards compatibility */
.st-key-fc_mobile_summary { display:none !important; }
.fc-mobile-summary { background:var(--fc-green-soft); border:1px solid var(--fc-green-line); border-radius:14px;
                     padding:.85rem 1rem; margin:0 0 .85rem; }
.fc-ms-kcal { font-size:38px; font-weight:700; color:var(--fc-ink); line-height:1.05; margin-top:.15rem; }
.fc-ms-kcal small { font-size:15px; color:var(--fc-muted); font-weight:500; margin-left:.3rem; }
.fc-ms-row { display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:.4rem; margin:.6rem 0 .4rem; }
.fc-ms-row div { background:var(--fc-card); border-radius:8px; padding:.4rem .45rem; font-size:13px; color:var(--fc-muted); }
.fc-ms-row b { display:block; color:var(--fc-ink); font-size:16px; white-space:nowrap; }

/* Portion rows: scoped to dish headers/ingredients above so action buttons stay clean */
@media (max-width: 640px) {
  [class*="st-key-fc_dh_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-child { flex:0 0 136px !important; width:136px !important; min-width:136px !important; }
  [class*="st-key-fc_ir_"] [data-testid="stHorizontalBlock"] { gap:.28rem !important; }
  [class*="st-key-fc_ir_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) { flex:0 0 124px !important; width:124px !important; min-width:124px !important; }
  [class*="st-key-fc_ir_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(3) { flex:0 0 30px !important; width:30px !important; min-width:30px !important; }
  [class*="st-key-fc_da_"] [data-testid^="stBaseButton"] { padding:.25rem .35rem !important; }
  [class*="st-key-fc_da_"] [data-testid^="stBaseButton"] [data-testid="stMarkdownContainer"] p { white-space:normal !important; line-height:1.25 !important; }
  .fc-ing-name { font-size:14px; }
}

/* Tablets and phones: one column, the photo first */
@media (max-width: 900px) {
  .block-container { padding-left:1.5rem; padding-right:1.5rem; }
  [data-testid="stHorizontalBlock"]:has(.st-key-fc_plate) { flex-wrap:wrap !important; gap:1rem !important; }
  [data-testid="stHorizontalBlock"]:has(.st-key-fc_plate) > [data-testid="stColumn"] { flex:1 1 100% !important;
    width:100% !important; min-width:100% !important; }
}
@media (max-width: 820px) {
  .fc-hero-grid { grid-template-columns:1fr; gap:1rem; }
  .fc-steps { grid-template-columns:1fr; gap:.6rem; }
  .fc-title { font-size:26px; }
}
@media (max-width: 640px) {
  .block-container { padding: 2.6rem .85rem 2.2rem !important; }
  .st-key-fc_lang { top:.5rem; right:3rem; width:13.5rem !important; }
  .fc-title, .fc-title-compact, .st-key-go_home button, .st-key-go_home button [data-testid="stMarkdownContainer"],
  .st-key-go_home button [data-testid="stMarkdownContainer"] p { font-size:clamp(19px, 5.4vw, 21px) !important; }  /* the button fits beside it */
  .fc-tagline { font-size:15px; margin:-.5rem 0 .85rem; }
  .fc-steps { gap:.4rem; margin-bottom:.9rem; }
  .fc-step { padding:.45rem .8rem; border-radius:12px; align-items:center; }
  .fc-step .n { margin-top:0; }
  .fc-step .t { font-size:15px; }
  .fc-step .d { display:none; }  /* so the upload button is on the first screen; the tips below it say the same */
  .fc-hero { padding:1.1rem 1.15rem; border-radius:15px; }
  .fc-hero-kcal { font-size:44px; }
  .fc-macro-cards { gap:.45rem; }
  .fc-macro-card { padding:.55rem .55rem; display:flex; flex-direction:column; justify-content:space-between; }
  .fc-macro-card .lbl { font-size:13px; white-space:normal; line-height:1.3; }
  .fc-macro-card .val { font-size:clamp(20px, 5.7vw, 22px); }  /* room for "512.5 g" on a 360 px phone */
  .st-key-fc_plate, .st-key-fc_recognition, .st-key-fc_start, .st-key-fc_samples { padding:1rem 1rem !important; }
  .st-key-fc_upload { padding:1.15rem 1.05rem 1rem !important; }
  .st-key-fc_plate [data-testid="stImage"] img { max-height:32vh; }  /* the start button comes after it */
  .fc-title2 { font-size:18px; }
  .st-key-fc_upload [data-testid="stFileUploaderDropzone"] { min-height:164px; padding:1.1rem .8rem; }
  .st-key-fc_upload [data-testid="stFileUploaderDropzoneInstructions"] > div::before { content:var(--fc-t-drop-title-phone); }
  .st-key-fc_upload [data-testid="stFileUploaderDropzone"]::after { content:var(--fc-t-drop-note-phone); }
  .st-key-fc_upload [data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"]::after {
    content:var(--fc-t-choose-phone); }
  .fc-tips { grid-template-columns:1fr; gap:.65rem; margin:.85rem 0 .45rem; }
  .st-key-fc_plate_actions [data-testid="stHorizontalBlock"] { flex-wrap:wrap !important; gap:.5rem !important; }
  .st-key-fc_plate_actions [data-testid="stColumn"] { flex:1 1 calc(50% - .5rem) !important;
    width:calc(50% - .5rem) !important; min-width:calc(50% - .5rem) !important; }
  .st-key-fc_side_drop [data-testid="stFileUploaderDropzone"]::before,
  .st-key-fc_profile_drop [data-testid="stFileUploaderDropzone"]::before { display:none; }
  .st-key-fc_samples [data-testid="stHorizontalBlock"] { flex-wrap:wrap !important; gap:.6rem !important; }
  .st-key-fc_samples [data-testid="stColumn"] { min-width:calc(50% - .6rem) !important;
    width:calc(50% - .6rem) !important; flex:1 1 calc(50% - .6rem) !important; }
  .st-key-fc_samples [data-testid="stImage"] img { height:112px; }
  .fc-dish { font-size:18px; }
  .fc-name { font-size:16px; }
  .fc-table td, .fc-nut { font-size:15px; }
  .fc-panel { padding:.95rem .95rem; }
  input, textarea { font-size:16px !important; }
}
</style>
"""

# 3-step onboarding flow (shown on homepage only).
STEPS = (('01', 'step3.1'), ('02', 'step3.2'), ('03', 'step3.3'))

MACRO_COLORS = {'protein': '#B86852', 'carb': '#C2954B', 'fat': '#668499'}
MACRO_KCAL = {'protein': 4, 'carb': 4, 'fat': 9}  # of a gram
PILL_COLORS = (('#ECF3EE', '#5B8A68'), ('#F9F2E4', '#C2954B'), ('#F7ECE8', '#B86852'),
               ('#EBF0F4', '#668499'), ('#F1ECF4', '#8A7296'), ('#EAF3F1', '#568A84'))
CSS_TEXTS = {'--fc-t-drop-title': 'css.drop_title', '--fc-t-drop-note': 'css.drop_note', '--fc-t-choose': 'css.choose',
             '--fc-t-side-title': 'css.side_title', '--fc-t-side-note': 'css.side_note',
             '--fc-t-profile-title': 'css.profile_title', '--fc-t-profile-note': 'css.profile_note',
             '--fc-t-drop-title-phone': 'css.drop_title_phone', '--fc-t-drop-note-phone': 'css.drop_note_phone',
             '--fc-t-choose-phone': 'css.choose_phone'}


def _css_string(text):
    return "'" + text.replace('\\', '\\\\').replace("'", "\\'").replace('\n', ' ') + "'"


def lang_css():
    """The wording CSS draws into the upload boxes, in the page language, as the custom properties CSS reads."""
    rules = ' '.join(f'{name}:{_css_string(t(key))};' for name, key in CSS_TEXTS.items())
    return f'<style>:root {{ {rules} }}</style>'


def title(address=None):
    """The title, as on the first page, or as a link to an address; see app.page_title."""
    if address is None:
        return f'<div class="fc-title">{escape(t("header.title"))}</div>'
    return f'<div class="fc-title-compact"><a href="{escape(address)}" target="_self">{escape(t("header.title"))}</a></div>'


def tagline():
    return f'<div class="fc-tagline">{escape(t("header.tagline"))}</div>'


def footer():
    """Low-profile footer carrying course / project attribution at the bottom of the page."""
    return f'<div class="fc-footer">{escape(t("header.brand"))}</div>'


def steps(done):
    """The three onboarding cards shown on the homepage."""
    cards = ''.join(f'<div class="fc-step{" done" if i < done else ""}"><div class="n">{number}</div>'
                    f'<div><div class="t">{escape(t(prefix + ".t"))}</div>'
                    f'<div class="d">{escape(t(prefix + ".d"))}</div></div></div>'
                    for i, (number, prefix) in enumerate(STEPS))
    return f'<div class="fc-steps">{cards}</div>'


def key_rule():
    return f'<div class="fc-rule"><b>KEY RULE</b><span>{escape(t("rule.text"))}</span></div>'


def faq_list(items):
    """Clean list of (question, answer) cards for the homepage FAQ expander."""
    body = ''.join(f'<div class="fc-faq-item"><div class="fc-faq-q">{escape(q)}</div>'
                   f'<div class="fc-faq-a">{escape(a)}</div></div>' for q, a in items)
    return f'<div class="fc-faq">{body}</div>'


def side_tip(title, body, image_url=None, alt=''):
    """Compact inline collapsible hint for side-photo shooting angle, with optional visual guide image."""
    img = f'<img src="{escape(image_url)}" alt="{escape(alt or title)}" loading="lazy">' if image_url else ''
    return f'<details class="fc-side-tip"><summary>{escape(title)}</summary><p>{escape(body)}</p>{img}</details>'


def guides_intro():
    """Heading of the homepage shooting guide card showing top-down and side-photo examples."""
    return (f'<div class="fc-title3">{escape(t("guide.title"))}</div>'
            f'<div class="fc-lead">{escape(t("guide.lead"))}</div>')


ICON_ATTRS = ('width="34" height="34" viewBox="0 0 34 34" fill="none" stroke="#3F6A4E" stroke-width="1.6" '
              'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"')
PHOTO_TIPS = (  # (icon, message key of its title and detail): how to take a photo the page can measure
    (f'<svg {ICON_ATTRS}><circle cx="13" cy="17" r="10"/><circle cx="13" cy="17" r="6" stroke-opacity=".35"/>'
     f'<rect x="25.5" y="11" width="6.5" height="12" rx="1.4"/></svg>',
     'tip.card'),
    (f'<svg {ICON_ATTRS}><rect x="10" y="2.5" width="14" height="9" rx="2"/><circle cx="17" cy="7" r="2"/>'
     f'<path d="M17 14.5v6" stroke-dasharray="2 2"/><path d="M14.5 18.5l2.5 2.5 2.5-2.5"/>'
     f'<ellipse cx="17" cy="27.5" rx="11" ry="3.8"/></svg>',
     'tip.top'),
    (f'<svg {ICON_ATTRS}><rect x="9" y="15" width="16" height="13" rx="2.5"/>'
     f'<path d="M12.5 15v-3.5a4.5 4.5 0 0 1 9 0V15"/><circle cx="17" cy="21.5" r="1.5"/></svg>',
     'tip.private'),
)


def upload_intro():
    """Heading of the upload card shown before a photo is chosen."""
    return (f'<div class="fc-title2">{escape(t("upload.title"))}</div>'
            f'<div class="fc-lead">{escape(t("upload.lead"))}</div>')


def photo_tips():
    """Three short tips under the upload box: card beside the plate, shot from above, photo not kept."""
    tips = ''.join(f'<div class="fc-tip">{icon}<div><b>{escape(t(key + ".title"))}</b>{escape(t(key + ".detail"))}'
                   f'</div></div>' for icon, key in PHOTO_TIPS)
    return f'<div class="fc-tips">{tips}</div>'


def or_divider():
    return f'<div class="fc-or">{escape(t("or"))}</div>'


def samples_intro():
    """Heading of the sample photos, a card of their own below the upload box."""
    return (f'<div class="fc-title3">{escape(t("samples.title"))}</div>'
            f'<div class="fc-lead">{escape(t("samples.lead"))}</div>')


def start_intro():
    """Heading of the start card next to the chosen photo."""
    return (f'<div class="fc-title2">{escape(t("start.title"))}</div>'
            f'<div class="fc-lead">{escape(t("start.lead"))}</div>')


def pick_intro(title, lead):
    """Heading over the photo while it is a box picker (marking the card or adding a missed dish)."""
    return f'<div class="fc-title3">{escape(title)}</div><div class="fc-lead">{escape(lead)}</div>'


def side_staged(name, note, *, title_key='side.name'):
    """Name and state of a chosen side or eye-level profile photo, beside its thumbnail."""
    return (f'<div class="fc-name">{escape(t(title_key))}</div>'
            f'<div class="fc-meta">{escape(name)} · {escape(note)}</div>')


def card_head(label, chip=None):
    chip_html = f'<span class="fc-chip">{escape(chip)}</span>' if chip else ''
    return f'<div class="fc-head"><span class="fc-label">{escape(label)}</span>{chip_html}</div>'


def recipe_list(recipes):
    """Each dish's usual recipe (retained for helper compatibility)."""
    lines = ''.join(f'<div class="fc-recipe"><b>{escape(name)}</b>{escape(recipe)}</div>' for name, recipe in recipes)
    return f'<div class="fc-recipes"><div class="fc-recipes-head">{escape(t("recog.recipes_head"))}</div>{lines}</div>'


def item_header(index, name, meta, hidden=None, *, edited_badge=None):
    fill, edge = PILL_COLORS[(index - 1) % len(PILL_COLORS)]
    badge_html = f' <span class="fc-ing-badge">{escape(edited_badge)}</span>' if edited_badge else ''
    meta_html = f'<div class="fc-meta">{escape(meta)}{badge_html}</div>' if (meta or badge_html) else ''
    hidden_html = f'<div class="fc-hidden">{escape(hidden)}</div>' if hidden else ''
    return (f'<div class="fc-row"><div class="fc-num" style="background:{fill};border-color:{edge};color:{edge}">'
            f'{index:02d}</div><div><div class="fc-name">{escape(name)}</div>'
            f'{meta_html}{hidden_html}</div></div>')


def ingredient_row_label(name, *, edited=False, added=False, zero=False, est_text=''):
    """Compact left-hand label for one ingredient row inside a dish card."""
    cls = 'fc-ing-name is-zero' if zero else 'fc-ing-name'
    badge = ''
    if added:
        badge = f'<span class="fc-ing-badge">{escape(t("ing.added_badge"))}</span>'
    elif edited:
        badge = f'<span class="fc-ing-badge">{escape(t("ing.edited_badge"))}</span>'
    elif est_text:
        badge = f'<span class="fc-ing-est">{escape(est_text)}</span>'
    return f'<div class="fc-ing-label"><span class="{cls}">{escape(name)}</span>{badge}</div>'


def divider():
    return '<div class="fc-divider"></div>'


def small_print(text):
    return f'<div class="fc-meta">{escape(text)}</div>' if text else ''


def detail_list(lines):
    return f'<div class="fc-detail-list">{"".join(f"<div>{escape(line)}</div>" for line in lines)}</div>'


def kept_dishes(dishes):
    """The dishes of a logged meal, to read only. dishes: (item_header, [(ingredient_row_label, its grams), ...])."""
    def one(head, ingredients):
        lines = ''.join(f'<div class="fc-kept-ing">{label}<b>{escape(grams)}</b></div>' for label, grams in ingredients)
        return f'<div class="fc-kept-dish">{head}<div class="fc-kept-ings">{lines}</div></div>'
    return ''.join(one(*dish) for dish in dishes)


NUTRIENT_ORDER = ('sat_fat_g', 'sugar_g', 'fiber_g', 'sodium_mg', 'cholesterol_mg', 'potassium_mg', 'calcium_mg',
                  'iron_mg')
RECIPE_PART = ('sat_fat_g', 'sugar_g', 'sodium_mg')  # nutrients whose recipe-estimated part has its own line


def nutrient_name(key):
    """A nutrient in the page language (the Chinese name stays in nutrition_model.NUTRIENTS)."""
    return t('nutrient.' + key, {k: name for k, name, _, _ in NUTRIENTS}.get(key))


def nutrient_amount(key, value):
    """'≥ 480 mg': the food's own part and the recipe's together; ≥ when an ingredient has no value for it."""
    unit = {k: unit for k, _, unit, _ in NUTRIENTS}[key]
    return f'{"≥ " if value["partial"] else ""}{value["visible"] + value["hidden"]} {unit}'


def nutrient_list(nutrients, *, include_footnote=True):
    """Other nutrients (saturated fat, sugar, fibre, sodium, ...); footnotes can live in the bottom source expander."""
    if not nutrients:
        return ''
    rows = []
    for key in NUTRIENT_ORDER:
        value = nutrients[key]
        recipe = ''
        if key in RECIPE_PART and value['hidden_high'] > 0:
            recipe = t('recipe.' + key, hidden=value['hidden'], low=value['hidden_low'], high=value['hidden_high'])
            recipe = f'<div class="fc-hidden">{escape(recipe)}</div>'
        rows.append(f'<div class="fc-nut"><div>{escape(nutrient_name(key))}{recipe}</div>'
                    f'<b>{nutrient_amount(key, value)}</b></div>')
    footnote = ''
    if include_footnote:
        partial = any(nutrients[k]['partial'] for k in NUTRIENT_ORDER)
        note = (t('nut.partial_note') + t('sep.sentence') if partial else '') + t('nut.source_note')
        footnote = f'<div class="fc-meta" style="margin-top:.55rem">{escape(note)}</div>'
    return f'<div class="fc-nut-head">{escape(t("nut.other_head"))}</div>' + ''.join(rows) + footnote


def side_table(rows, unmeasured=(), *, methods=('side', '3view'), col_key='table.with_side',
               empty_key='side.none_measurable', note_key='side.table_note'):
    """Per dish with a side or vertical profile photo: grams from the top photo alone vs multi-view, and what was measured.
    unmeasured: (name, why) of the dishes it shows but cannot measure."""
    from decimal import Decimal
    body = []
    for row in rows:
        if row.get('volume_method') not in methods:
            continue
        single_grams = row.get('single_grams')
        if single_grams is not None:
            one = f"{single_grams['low']}–{single_grams['high']} g"
        else:
            density, single = (row.get('nutrition') or {}).get('density'), row.get('single_volume_ml')
            one = (f"{(single['low'] * density).quantize(Decimal('1'))}–{(single['high'] * density).quantize(Decimal('1'))} g"
                   if single is not None and density is not None else '—')
        grams = row.get('grams')
        two = (t('meta.typed') if row.get('grams_source') == 'user' else
               f"{grams['low']}–{grams['high']} g" if grams else '—')
        h = row['height_cm']
        measured = t('table.bowl_depth') if row.get('shape') in ('bowl', 'cup') else t('table.height')
        body.append(f'<tr><td>{escape(row["name"])}</td><td><b class="fc-range">{one}</b></td>'
                    f'<td><b class="fc-range">{escape(two)}</b></td>'
                    f'<td>{escape(measured)} <b class="fc-range">{h["low"]}–{h["high"]}</b></td></tr>')
    reasons = ''.join(f'<div class="fc-meta" style="margin-top:.5rem">{escape(name)} · {escape(why)}</div>'
                      for name, why in unmeasured)
    if not body:
        return f'<div class="fc-meta">{escape(t(empty_key))}</div>' + reasons
    head = ''.join(f'<th>{escape(t(key))}</th>' for key in ('table.dish', 'table.top_only', col_key,
                                                            'table.measured'))
    return (f'<table class="fc-table fc-side-table"><tr>{head}</tr>' + ''.join(body) +
            f'</table>{reasons}<div class="fc-meta" style="margin-top:.5rem">{escape(t(note_key))}</div>')


def mobile_summary(total, macros, nutrients=None):
    """Compact summary helper (retained for tests and narrow-card reuse)."""
    if total is None:
        return ''
    cells = [(t('macro.protein'), f"{macros['protein']} g"), (t('macro.carb'), f"{macros['carb']} g"),
             (t('macro.fat'), f"{macros['fat']} g")]
    if nutrients:
        sodium = nutrients['sodium_mg']
        cells.append((nutrient_name('sodium_mg'),
                      f"{'≥ ' if sodium['partial'] else ''}{sodium['visible'] + sodium['hidden']} mg"))
    row = ''.join(f'<div>{escape(name)}<b>{escape(value)}</b></div>' for name, value in cells)
    rough = t('kcal.rough', low=total['low'], high=total['high'])
    return (f'<div class="fc-mobile-summary"><div class="fc-label">{escape(t("head.estimate"))}</div>'
            f'<div class="fc-ms-kcal">{total["mid"]}<small>{escape(rough)}</small></div>'
            f'<div class="fc-ms-row">{row}</div>'
            f'<div class="fc-meta">{escape(t("mobile.more"))}</div></div>')


def macro_energy(macros):
    """kcal of each macronutrient, which its part of the colour bar stands for."""
    return {k: macros[k] * kcal for k, kcal in MACRO_KCAL.items()}


def _macro_bar_html(macros):
    energy = macro_energy(macros)
    whole = sum(energy.values()) or 1
    return ''.join(f'<div style="width:{float(energy[k] / whole * 100):.1f}%;background:{MACRO_COLORS[k]}"></div>'
                   for k in ('protein', 'carb', 'fat'))


def result_summary(total, macros, weight_text, empty_reason=None, left_out=''):
    """Top full-width summary card: clean prominent kcal, concise weight, visible vs oil/sugar badges, and 3 macros.

    left_out names the dishes the total does not hold; the card is then headed "so far".
    """
    if total is None:
        return (f'<div class="fc-hero-empty"><div class="fc-label" style="margin-bottom:.35rem">'
                f'{escape(t("head.estimate"))}</div>{escape(empty_reason or t("nut.reason_wait"))}</div>')
    v, h = total['visible']['mid'], total['hidden']['mid']
    note = f'<div class="fc-left-out">{escape(left_out)}</div>' if left_out else ''
    macro_cards = ''.join(
        f'<div class="fc-macro-card"><div class="lbl"><span class="fc-dot" style="background:{MACRO_COLORS[k]}"></span>'
        f'{escape(t("macro." + k))}</div><div class="val">{macros[k]}<small>g</small></div></div>'
        for k in ('protein', 'carb', 'fat')
    )
    return (
        f'<div class="fc-hero"><div class="fc-hero-grid">'
        f'<div><div class="fc-hero-top"><span class="fc-label">'
        f'{escape(t("head.estimate_so_far" if left_out else "head.estimate"))}</span>'
        f'<span class="fc-chip">{escape(weight_text)}</span></div>'
        f'<div class="fc-hero-kcal fc-kcal">{total["mid"]}<small>kcal</small></div>'
        f'<div class="fc-split-badges">'
        f'<span class="fc-split-pill fc-split-vis">{escape(t("summary.visible_pill", kcal=v))}</span>'
        f'<span class="fc-split-pill fc-split-rec">{escape(t("summary.recipe_pill", kcal=h))}</span>'
        f'</div>{note}</div>'
        f'<div class="fc-hero-macros"><div class="fc-sublabel">{escape(t("summary.macros_head"))}</div>'
        f'<div class="fc-bar">{_macro_bar_html(macros)}</div>'
        f'<div class="fc-macro-cards">{macro_cards}</div></div>'
        f'</div></div>'
    )


def nutrition_details_panel(total, rows, nutrients=None):
    """Clean right-column breakdown: per-dish table + other nutrients (disclaimers live in bottom expander).

    rows: (name, visible kcal, cooking kcal); visible is None for a dish that is not counted, which gets dashes.
    """
    if total is None:
        return ''
    table_rows = ''.join(
        f'<tr><td>{escape(name)}</td><td>{"—" if visible is None else visible}</td>'
        f'<td class="fc-col-rec">{"—" if visible is None else hidden}</td>'
        f'<td>{"—" if visible is None else visible + hidden}</td></tr>'
        for name, visible, hidden in rows
    )
    v, h = total['visible']['mid'], total['hidden']['mid']
    table_rows += (f'<tr class="total"><td>{escape(t("nut.total"))}</td><td>{v}</td>'
                   f'<td class="fc-col-rec">{h}</td><td>{v + h}</td></tr>')
    head = ''.join(f'<th>{escape(t(key))}</th>' for key in ('nut.col_dish', 'nut.col_photo', 'nut.col_recipe', 'nut.total'))
    other_card = (f'<div class="fc-panel-card">{nutrient_list(nutrients, include_footnote=False)}</div>'
                  if nutrients else '')
    return (
        f'<div class="fc-panel">'
        f'<div class="fc-panel-card">'
        f'<div class="fc-nut-head">{escape(t("head.nutrition"))}</div>'
        f'<table class="fc-table"><tr>{head}</tr>{table_rows}</table>'
        f'</div>'
        f'{other_card}'
        f'</div>'
    )


def nutrition_panel(total, macros, weight_text, rows, empty_reason=None, nutrients=None):
    """Full standalone nutrition panel (retained for helper compatibility & tests)."""
    if total is None:
        return (f'<div class="fc-panel"><div class="fc-label">{escape(t("head.nutrition"))}</div>'
                f'<div class="fc-empty">{escape(empty_reason or t("nut.reason_wait"))}</div></div>')
    macro_rows = ''.join(f'<div class="fc-macro"><span><span class="fc-dot" style="background:{MACRO_COLORS[k]}"></span>'
                         f'{escape(t("macro." + k))}</span><b>{macros[k]} g</b></div>' for k in ('protein', 'carb', 'fat'))
    table_rows = ''.join(f'<tr><td>{escape(name)}</td><td>{visible}</td><td class="fc-col-rec">{hidden}</td><td>{visible + hidden}</td></tr>'
                         for name, visible, hidden in rows)
    v, h = total['visible']['mid'], total['hidden']['mid']
    table_rows += (f'<tr class="total"><td>{escape(t("nut.total"))}</td><td>{v}</td>'
                   f'<td class="fc-col-rec">{h}</td><td>{v + h}</td></tr>')
    head = ''.join(f'<th>{escape(t(key))}</th>' for key in ('nut.col_dish', 'nut.col_photo', 'nut.col_recipe', 'nut.total'))
    rough = t('kcal.rough', low=total['low'], high=total['high'])
    return (f'<div class="fc-panel"><div class="fc-label">{escape(t("head.nutrition"))}</div>'
            f'<div class="fc-kcal">{total["mid"]}<small>{escape(rough)}</small></div>'
            f'<div class="fc-bar">{_macro_bar_html(macros)}</div>{macro_rows}'
            f'<div class="fc-macro"><span>{escape(t("nut.weight_label"))}</span><b>{escape(weight_text)}</b></div>'
            f'{nutrient_list(nutrients)}'
            f'<div class="fc-note">{escape(t("nut.split_note", visible=v, hidden=h))}</div>'
            f'<table class="fc-table"><tr>{head}</tr>{table_rows}</table>'
            f'<div class="fc-meta" style="margin-top:.6rem">{escape(t("nut.footer"))}</div></div>')
