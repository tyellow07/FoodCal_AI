"""Streamlit page: a real photo recognised by Google Gemini, with rough portions and nutrition.

Layout follows the proposal deck: workflow steps and the KEY RULE banner on top. Before a photo is chosen the page
shows one centred upload box with photo tips, and the sample photos apart below it. Once a photo is chosen it has two
columns: the photo on the left and the start card on the right, where an optional side photo can join the top one.
After recognition the left column holds the photo with numbered tags, the tools as buttons right under it (box the
card, add a missed or misnamed food; the photo itself turns into the box picker), the side photo, then the dishes with their
recipes and the numbered ingredients with editable grams (Gemini boxes each visible ingredient, so each portion is
measured from its own box; the cooking method comes from the dish's recipe, never shown as visual proof); the right column holds the nutrition panel (big kcal, macro bar, visible-vs-recipe split). Nothing a
user needs sits in a collapsed section; Gemini's raw answer shows only with ?dev=1 in the address. User images and
results stay in session memory; photos go to Gemini only after the user agrees, with the student card painted over.

Visitors may paste their own Gemini API key in the start card: optional when the page has a shared key (secrets.toml
or GEMINI_API_KEY), required when it has none. A typed key is used first, kept in this session's memory only (never
saved, logged, put in the address or in the result), and a malformed one never falls back to the shared key.

Every text is in the visitor's language (i18n.py, messages.py), picked at the top right; ?lang=ja in the address or
the browser's language sets the first one. Session state keeps codes, not worded messages, so a switch rewords
everything already on screen and keeps the photo, grams and consent.
"""
from functools import lru_cache
from importlib import import_module
import itertools
import logging
from math import dist
import re
import sys
import threading
from hashlib import sha256
from pathlib import Path

# Streamlit executes this file as an entry script, from the documented project root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx
from streamlit.runtime.uploaded_file_manager import UploadedFile
from src.ui import theme
from src.ui.adapter import HEAVY_WORK, MAX_UPLOAD_BYTES, open_photo, prepare_photo
from src.ui.explain import dish_name, food_name, ingredient_name, method_name
from src.ui.i18n import DEFAULT, FALLBACK, LANGUAGES, NOTES_LANGUAGE, from_locale, join, known, language, set_language, t
from src.ui.portions import (LOOKS, dish_components, ingredient_subtitle, left_out, manual_ingredient, note_text,
                             portion_rows, read_food_reference_csv, scale_dish_ingredients, served_in, side_views,
                             with_rim)
from src.portion.card_locator import find_card, load_card_designs, load_card_features, load_card_reference
from src.ui.corner_picker import box_picker, corner_picker
from src.ui.grams_field import NO_SIGNAL, STEP_GRAMS, grams_field, typed_signal
from src.ui.history import history_view
from src.ui.meal_log import log_bar
from src.ui.photo_box import watch_upload
from src.ui.photo_labels import COLORS, data_url, label_data, labelled_photo
from src.ui.result_image import save_button
from src.portion.multi_view import marked_card_geometry, side_view_geometry, vertical_card_scale
from src.portion.nutrition_model import (COOKING_METHODS, INGREDIENTS, NUTRIENTS, add_nutrients, empty_nutrients,
                                         macros_for_grams, nutrients_for_grams)
from src.portion.rough_volume import FOOD_TEMPLATES, cm_per_px
from src.detection.claude_vision import RecognitionError
from src.detection.gemini_vision import (gemini_clients, recognize_foods_gemini, recognize_profile_view,
                                         recognize_side_view, seal_photo, shared_gemini_clients)

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger('foodcal')  # the server's own log; never a photo, a key or anything a visitor typed
PHOTO_ERRORS = ('invalid_upload_size', 'unsupported_image_signature', 'image_too_large', 'invalid_image_content')
SESSION_KEYS = ('result', 'input_key', 'card_box', 'card_source', 'card_auto', 'manual_items', 'dish_edits',
                'photo', 'preview', 'side', 'side_photo', 'profile', 'profile_photo', 'plate_mode')
PER_PHOTO_KEYS = ('result', 'preview', 'card_box', 'card_source', 'card_auto', 'manual_items', 'dish_edits',
                  'side', 'side_photo', 'profile', 'profile_photo', 'plate_mode')
SAMPLE_NAMES = ('campus_buffet', 'white_rice')  # sample photo stems with a name in messages.py (sample.<stem>)
FOOD_REFERENCE_PATH = ROOT / 'data/food_reference/food_reference.csv'
CARD_REFERENCE_DIR = ROOT / 'data/card_reference'
# Both campus card backs as feature points, without a picture or a card number (tools/setup_card_reference.py): what
# computers without the card's pictures go by, the public site among them.
CARD_FEATURES = ROOT / 'src/portion/card_features.txt'
SAMPLES_DIR = ROOT / 'data/samples'  # optional local sample photos (Git-ignored)
ASSETS_DIR = ROOT / 'src/ui/assets'
TOP_GUIDE_PATH = ASSETS_DIR / 'top_photo_guide.jpg'
SIDE_GUIDE_PATH = ASSETS_DIR / 'side_photo_guide.jpg'
PROFILE_GUIDE_PATH = ASSETS_DIR / 'profile_photo_guide.jpg'
OWN_KEY = 'own_api_key'  # session state only: the visitor's own Gemini key is never written anywhere
KEY_ERRORS = ('gemini_key_invalid', 'gemini_quota_exceeded', 'gemini_model_unavailable')  # another key can help
RETAKE = ('side_angle', 'side_plate', 'side_differs')  # what only another side photo can mend


def clear_session():
    for key in SESSION_KEYS:
        st.session_state.pop(key, None)


def input_tag():
    return str(st.session_state.get('input_key', ('none',))[0])[:12]


def photo_error(error):
    """Code for a photo that cannot be used, from decode_upload's error; error_text words it."""
    code = str(error)
    return code if code in PHOTO_ERRORS else 'photo_default'


def error_text(code):
    """An error kept in session state as a code, worded in the page language when it is shown.

    Codes: photo errors, Gemini's RecognitionError codes, side_angle and side_bad_box; an unknown code (an error
    message from elsewhere) shows as it is.
    """
    return t('err.' + code) if known('err.' + code) else code


def page_language():
    """This run's language: the picker's value, else ?lang= in the address, else the browser's language.

    A browser language the page does not have gets English; no browser language at all (tests) gets Chinese.
    """
    if st.session_state.get('lang') not in LANGUAGES:
        wanted = st.query_params.get('lang')
        locale = st.context.locale
        st.session_state['lang'] = (wanted if wanted in LANGUAGES else
                                    from_locale(locale) or (FALLBACK if locale else DEFAULT))
    return st.session_state['lang']


def remember_language():
    """Put the chosen language in the address, so a reload or a shared link keeps it."""
    st.query_params['lang'] = st.session_state['lang']


def language_menu():
    """CSS pins it to the top right of the window."""
    with st.container(key='fc_lang'):
        st.selectbox(t('lang.label'), list(LANGUAGES), format_func=LANGUAGES.get, key='lang',
                     on_change=remember_language, label_visibility='collapsed')


def card_files():
    """(logo template or None, card-back designs, what could not be read) for automatic card finding.

    The designs come from this computer's pictures of the card, else from CARD_FEATURES.
    """
    reference, designs, problems = None, [], []
    try:
        reference = load_card_reference(CARD_REFERENCE_DIR)
    except (ValueError, OSError) as error:
        problems.append(str(error))
    for load, place in ((load_card_designs, CARD_REFERENCE_DIR), (load_card_features, CARD_FEATURES)):
        try:
            designs = load(place)
        except (ValueError, OSError) as error:
            problems.append(str(error))
        if designs:
            break
    return reference, designs, problems


def card_references():
    """(logo template or None, card-back designs) for find_card, which goes by the card's shape without them.

    A file that cannot be read is nothing a diner can mend, so it is not said on the page: it goes to the server's
    log, and developer_details shows it.
    """
    reference, designs, problems = card_files()
    for problem in problems:
        LOG.warning('reference card file cannot be read: %s', problem)
    return reference, designs


_SHARED_TURN = itertools.count()


def parse_keys(value):
    """Split a TOML list/tuple or a comma/newline-separated string into unique, non-empty API keys (order kept)."""
    if value is None:
        return ()
    raw_items = [value] if isinstance(value, str) else list(value) if isinstance(value, (list, tuple)) else [str(value)]
    keys = []
    for item in raw_items:
        for part in re.split(r'[\s,;]+', str(item or '').strip()):
            if part and part not in keys:
                keys.append(part)
    return tuple(keys)


def gemini_keys():
    """Shared Gemini API key(s) from .streamlit/secrets.toml (GEMINI_API_KEY / GEMINI_API_KEYS), else env vars."""
    import os
    from_secrets = ()
    try:
        from_secrets = parse_keys([st.secrets.get('GEMINI_API_KEY') or '', *parse_keys(st.secrets.get('GEMINI_API_KEYS'))])
    except Exception:  # no secrets file yet
        from_secrets = ()
    if from_secrets:
        return from_secrets
    return parse_keys([os.environ.get('GEMINI_API_KEY') or '', *parse_keys(os.environ.get('GEMINI_API_KEYS'))])


def gemini_key():
    """First shared Gemini API key from .streamlit/secrets.toml or environment, or None when none is configured."""
    keys = gemini_keys()
    return keys[0] if keys else None


def clients_for(key):
    """What sends this visitor's photo to Gemini: shared by everyone who uses the page's key(s).
    With multiple shared keys, rotates which key goes first each request while keeping all of them as fallbacks."""
    if own_key():
        return gemini_clients(key)
    clients = shared_gemini_clients(key)
    if len(clients) <= 1:
        return clients
    offset = next(_SHARED_TURN) % len(clients)
    return clients[offset:] + clients[:offset]


def well_formed_key(text):
    """True for text that can be an API key: printable ASCII without spaces; Google checks the rest."""
    return bool(text) and text.isascii() and text.isprintable() and not any(c.isspace() for c in text)


def own_key():
    """The visitor's own Gemini key as typed in the start card, trimmed; '' when none was typed."""
    return str(st.session_state.get(OWN_KEY) or '').strip()


def api_key():
    """(key_or_keys, source) for this run: the visitor's own key when one is typed, else the page's shared key(s).

    source is 'own', 'shared' or None (no key at all). A typed key that cannot be a key gives (None, 'own'), so the
    page waits for a corrected one instead of quietly sending the photo with the shared key.
    """
    typed = own_key()
    if typed:
        return (typed if well_formed_key(typed) else None), 'own'
    shared = gemini_keys()
    if not shared:
        return None, None
    return (shared[0] if len(shared) == 1 else shared), 'shared'


def keyed_error(code):
    """A key or quota error code, worded for the visitor's own key (err.<code>_own) when that key made the call."""
    return code + '_own' if own_key() and known(f'err.{code}_own') else code


def sample_photos():
    if not SAMPLES_DIR.is_dir():
        return []
    return sorted(p for p in SAMPLES_DIR.iterdir() if p.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp'))[:4]


def sample_label(path):
    """Name shown under a sample photo, in the page language: campus_buffet_01.jpg -> 校園自助餐."""
    stem = path.stem.rstrip('0123456789').rstrip('_-')
    return t('sample.' + stem) if stem in SAMPLE_NAMES else stem.replace('_', ' ') or path.stem


def change_photo():
    """Back to the upload step: forget this photo and its results; a fresh upload box replaces the old one."""
    clear_session()
    st.session_state.pop('gemini_error', None)
    st.session_state['upload_generation'] = st.session_state.get('upload_generation', 0) + 1
    st.rerun()


def photo_box(kind, label, key, turn):
    """An upload box, and what sees the chosen photo through when the connection drops (photo_box.py). turn: how many
    photos were chosen here and given up again in this session."""
    words = {name: t('up.' + name) for name in ('sending', 'opening', 'offline', 'again', 'slow', 'failed', 'idle',
                                                'again_button')}
    with st.container(key='fc_box_' + kind, gap=None):
        uploaded = st.file_uploader(label, type=None, key=key, label_visibility='collapsed')
        watch_upload('watch_' + kind, {
            'kind': kind, 'turn': turn, 'limit': MAX_UPLOAD_BYTES,
            'words': {**words, 'too_large': t('err.invalid_upload_size'), 'cancel': t('btn.cancel')}})
    if uploaded is not None:
        # It came along with the first run of a new session (the server restarted, or the phone was away for long). The
        # box had no name yet when this run looked for a photo; now it has.
        st.rerun()


def forget_upload(uploaded):
    """Remove an original file from Streamlit's store once the session has what it needs from it. Streamlit would keep
    it until the tab is closed, and phone photos are 2-6 MB: a class using the public site would fill its 512 MB."""
    ctx = get_script_run_ctx()
    remove = getattr(ctx and ctx.uploaded_file_mgr, 'remove_file', None)
    if remove:
        remove(session_id=ctx.session_id, file_id=uploaded.file_id)


def side_upload_key():
    """Key of the side photo's upload box: new for each top photo, and new again after a side photo is removed."""
    return f"side_upload_{input_tag()}_{st.session_state.get('side_generation', 0)}"


def stage_side_photo():
    """Keep a newly chosen side photo (decoded once, see prepare_photo) in session state.

    Like the top photo, its upload box is not drawn once a side photo is chosen, and a widget that is not drawn
    loses its value.
    """
    uploaded = st.session_state.get(side_upload_key())
    if not isinstance(uploaded, UploadedFile):  # none, or the mark Streamlit leaves for one already taken
        return
    try:
        staged = prepare_photo(uploaded.getvalue())
    except (ValueError, OSError) as error:
        staged = {'error': photo_error(error)}
    st.session_state['side_photo'] = {'name': uploaded.name, **staged}
    st.session_state.pop('side', None)
    forget_upload(uploaded)


def remove_side():
    """Forget the side photo and what it measured; a fresh upload box replaces it."""
    st.session_state.pop('side_photo', None)
    st.session_state.pop('side', None)
    st.session_state['side_generation'] = st.session_state.get('side_generation', 0) + 1
    st.rerun()


def profile_upload_key():
    """Key of the eye-level vertical profile photo upload box."""
    return f"profile_upload_{input_tag()}_{st.session_state.get('profile_generation', 0)}"


def stage_profile_photo():
    """Keep a newly chosen eye-level vertical profile photo (decoded once) in session state."""
    uploaded = st.session_state.get(profile_upload_key())
    if not isinstance(uploaded, UploadedFile):
        return
    try:
        staged = prepare_photo(uploaded.getvalue())
    except (ValueError, OSError) as error:
        staged = {'error': photo_error(error)}
    st.session_state['profile_photo'] = {'name': uploaded.name, **staged}
    st.session_state.pop('profile', None)
    forget_upload(uploaded)


def remove_profile():
    """Forget the vertical profile photo and what it measured; a fresh upload box replaces it."""
    st.session_state.pop('profile_photo', None)
    st.session_state.pop('profile', None)
    st.session_state['profile_generation'] = st.session_state.get('profile_generation', 0) + 1
    st.rerun()


def preview_image(raw):
    """The chosen photo as prepare_photo keeps it, or {'error': code}; made once per photo."""
    preview = st.session_state.get('preview')
    if preview is None:
        try:
            preview = prepare_photo(raw)
        except (ValueError, OSError) as error:  # show why instead of crashing the page
            preview = {'error': photo_error(error)}
        st.session_state['preview'] = preview
        photo = st.session_state.get('photo') or {}
        if photo.get('sha'):  # the original file (up to 20 MB) is not needed any more
            photo['raw'] = preview.get('image', b'unreadable')
    return preview


def current_items(result):
    """(base items left after exclusions, excluded items, items used for portions incl. hand-added ones)."""
    tag = input_tag()
    base = list(result.get('items', []))
    skipped = [d for d in base if st.session_state.get(f"skip_{tag}_{d['detection_id']}")]
    kept = [d for d in base if d not in skipped]
    return kept, skipped, kept + st.session_state.get('manual_items', [])


def _dish_state(dish_id):
    """Per-dish edit & sync state stored in session_state['dish_edits'] (cleared when photo changes)."""
    edits = st.session_state.setdefault('dish_edits', {})
    return edits.setdefault(dish_id, {
        'ing_grams': {},
        'removed': set(),
        'added': [],
        'next_added': 1,
        'total_override': None,
        'last_total_sig': NO_SIGNAL,
        'last_ing_sig': {},
        'total_rev': 0,
        'ing_rev': 0,
        'adding': False,
    })


def _active_ing_ids(item, state):
    components, _ = dish_components(item)
    base_ids = [f'c{i}' for i in range(len(components))] if components else ['c0']
    active = [i for i in base_ids if i not in state['removed']]
    active += [entry['id'] for entry in state['added'] if entry['id'] not in state['removed']]
    return active


def _edits_payload(state):
    if not (state['ing_grams'] or state['removed'] or state['added']):
        return None
    return {'grams': dict(state['ing_grams']), 'removed': set(state['removed']), 'added': list(state['added'])}


def _sync_edits_before_compute(items, card_box, reference, side, profile=None, *, top_photo=None):
    """Synchronize two-way edits between each dish's total grams box and its per-ingredient boxes."""
    tag = input_tag()
    typed_totals, ing_edits, synced_from_ing = {}, {}, set()
    for item in items:
        did = item['detection_id']
        state = _dish_state(did)
        w_total_sig = typed_signal(f'grams_{tag}_{did}')
        w_total = w_total_sig[0]
        if w_total_sig == NO_SIGNAL:  # drawn anew: what was typed before stays, and the next number counts as new
            state['last_total_sig'] = NO_SIGNAL
        active_ids = _active_ing_ids(item, state)
        changed_ings = []
        for ing_id in active_ids:
            w_ing_sig = typed_signal(f'ing_grams_{tag}_{did}_{ing_id}')
            if w_ing_sig == NO_SIGNAL:
                state['last_ing_sig'].pop(ing_id, None)
            elif w_ing_sig != state['last_ing_sig'].get(ing_id):
                changed_ings.append((ing_id, w_ing_sig))

        if changed_ings:
            added_by_id = {e['id']: e for e in state['added']}
            for ing_id, w_ing_sig in changed_ings:
                w_ing = w_ing_sig[0]
                state['last_ing_sig'][ing_id] = w_ing_sig
                if ing_id in added_by_id:
                    added_by_id[ing_id]['grams'] = 0 if w_ing is None else w_ing
                    state['ing_grams'][ing_id] = 0 if w_ing is None else w_ing
                elif w_ing is None:
                    state['ing_grams'].pop(ing_id, None)
                else:
                    state['ing_grams'][ing_id] = w_ing
            state['total_override'] = None
            synced_from_ing.add(did)
        elif w_total_sig != state['last_total_sig']:
            state['last_total_sig'] = w_total_sig
            if w_total is None:
                state['total_override'] = None
                state['ing_grams'].clear()
                for entry in state['added']:
                    entry['grams'] = 0
                state['ing_rev'] += 1
            else:
                state['total_override'] = w_total
                # Proportionally scale all active ingredients so their integer grams sum exactly to w_total.
                prev_edits = _edits_payload(state)
                [preview_row], _, _ = portion_rows([item], card_box, reference, {}, side,
                                                   {did: prev_edits} if prev_edits else None, profile,
                                                   top_photo=top_photo)
                scaled = scale_dish_ingredients(preview_row['ingredients'], w_total)
                added_by_id = {e['id']: e for e in state['added']}
                for ing_id, g in scaled.items():
                    state['ing_grams'][ing_id] = g
                    if ing_id in added_by_id:
                        added_by_id[ing_id]['grams'] = g
                state['ing_rev'] += 1

        payload = _edits_payload(state)
        if payload:
            ing_edits[did] = payload
        typed_totals[did] = state['total_override']
    return typed_totals, ing_edits, synced_from_ing


def top_photo_args(result):
    """Normalized top photo + EXIF lens + traced plate rim for portion_rows, or None when unavailable."""
    preview = st.session_state.get('preview')
    if not isinstance(preview, dict) or 'image' not in preview:
        return None
    plate = (result or {}).get('plate')
    return {**preview, 'plate': plate} if plate else preview


def compute(result):
    """Portion rows, total, macros and other nutrients for the current photo, from session widget values.

    macros carries the other nutrients under 'nutrients'. A dish that is not counted, or has no composition (only a
    per-food kcal from the reference table), adds no nutrients, so every nutrient total is then marked partial.
    """
    try:
        reference = read_food_reference_csv(FOOD_REFERENCE_PATH)
    except ValueError as error:
        st.error(t('reference.bad_format', error=str(error)))
        reference = {}
    _, _, items = current_items(result)
    card_box, side, profile = st.session_state.get('card_box'), side_args(), profile_args()
    top_photo = top_photo_args(result)
    typed, ing_edits, synced_from_ing = _sync_edits_before_compute(items, card_box, reference, side, profile,
                                                                   top_photo=top_photo)
    rows, total, _ = portion_rows(items, card_box, reference, typed, side, ing_edits, profile, top_photo=top_photo)

    # Keep dish total display synchronized when driven by per-ingredient edits, additions, or removals.
    for row in rows:
        did = row['id']
        state = _dish_state(did)
        if did in ing_edits:
            new_total = int(row['grams']['mid']) if row['grams'] is not None else None
            if did in synced_from_ing or state['total_override'] != new_total:
                state['total_override'] = new_total
                state['total_rev'] += 1
        elif did in synced_from_ing:
            # User cleared the last ingredient edit back to empty: return dish total to rough estimate.
            if state['total_override'] is not None:
                state['total_override'] = None
            state['total_rev'] += 1

    macros = {'protein': 0, 'carb': 0, 'fat': 0}
    nutrients = empty_nutrients()
    for row in rows:
        if row['macros'] is not None and row['nutrients'] is not None:
            for name, value in row['macros'].items():
                macros[name] += value
            nutrients = add_nutrients(nutrients, row['nutrients'])
        elif row['nutrition'] is not None and row['grams'] is not None:
            for name, value in macros_for_grams(row['grams'], row['nutrition']).items():
                macros[name] += value
            nutrients = add_nutrients(nutrients, nutrients_for_grams(row['grams'], row['nutrition']))
        else:
            nutrients = {key: {**value, 'partial': True} for key, value in nutrients.items()}
    macros['nutrients'] = nutrients
    return items, rows, total, macros


def start_recognition(raw, key):
    preview = preview_image(raw)
    if 'image' not in preview:
        st.session_state['gemini_error'] = preview['error']
        return
    with st.spinner(t('spin.card')), HEAVY_WORK:
        reference, designs = card_references()
        image = open_photo(preview['image'])
        card = find_card(image, reference, designs)
        outgoing = seal_photo(image, card['quad'] if card else None)
        del image  # the wait for Gemini is long; keep only the bytes to send
    try:
        with st.spinner(t('spin.gemini')):
            found = recognize_foods_gemini(outgoing, clients=clients_for(key),
                                           notes_language=NOTES_LANGUAGE[language()])
    except RecognitionError as error:
        st.session_state['gemini_error'] = keyed_error(str(error))
        return
    for name in PER_PHOTO_KEYS:
        if name not in ('preview', 'side_photo', 'profile_photo'):  # photos stay; extra views are analysed below
            st.session_state.pop(name, None)
    st.session_state['card_auto'] = card or False
    if card:
        st.session_state['card_box'], st.session_state['card_source'] = card['quad'], 'auto'
    st.session_state['result'] = {'engine': 'gemini', 'card_masked': bool(card), 'size': preview['size'],
                                  'key_source': 'own' if own_key() else 'shared', **found}
    if 'image' in (st.session_state.get('side_photo') or {}) and found.get('items'):
        analyse_side_photo(found['items'], key)
    if 'image' in (st.session_state.get('profile_photo') or {}) and found.get('items'):
        analyse_profile_photo(found['items'], key)


def home_info_section():
    """Collapsible FAQ (4 key questions), then the privacy and estimation principles."""
    faqs = [(t(f'faq.q{i}'), t(f'faq.a{i}')) for i in range(1, 5)]
    with st.container(key='fc_home_info'):
        with st.expander(t('home.faq_title'), icon=':material/help_outline:'):
            st.markdown(theme.faq_list(faqs), unsafe_allow_html=True)
        with st.expander(t('home.privacy_title'), icon=':material/shield:'):
            st.markdown(theme.key_rule(), unsafe_allow_html=True)
            st.caption(t('home.privacy_body'))


@lru_cache(maxsize=4)
def guide_data_url(path):
    """Inline JPEG data URL for a bundled shooting guide illustration, or None if missing."""
    return data_url(path.read_bytes()) if path.is_file() else None


def shooting_guides_section():
    """Homepage visual shooting guides: top-down (required), oblique (~30°), and eye-level vertical profile examples."""
    guides = [
        (TOP_GUIDE_PATH, 'guide.top_title', 'guide.top_caption'),
        (SIDE_GUIDE_PATH, 'guide.side_title', 'guide.side_caption'),
        (PROFILE_GUIDE_PATH, 'guide.profile_title', 'guide.profile_caption'),
    ]
    available = [(p, title_key, cap_key) for p, title_key, cap_key in guides if p.is_file()]
    if not available:
        return
    with st.container(key='fc_guides'):
        st.markdown(theme.guides_intro(), unsafe_allow_html=True)
        columns = st.columns(len(available), gap='medium')
        for column, (path, title_key, cap_key) in zip(columns, available):
            with column:
                st.markdown(f'<div class="fc-guide-head">{theme.escape(t(title_key))}</div>', unsafe_allow_html=True)
                st.image(str(path), width='stretch')
                st.markdown(f'<div class="fc-guide-cap">{theme.escape(t(cap_key))}</div>', unsafe_allow_html=True)


def upload_stage(key):
    """No photo yet: one large upload box with photo tips, visual shooting guides, samples, and collapsible FAQ/info."""
    with st.container(key='fc_upload'):
        st.markdown(theme.upload_intro(), unsafe_allow_html=True)
        turn = st.session_state.get('upload_generation', 0)
        photo_box('top', t('upload.label'), f'upload_{turn}', turn)
        st.markdown(theme.photo_tips(), unsafe_allow_html=True)
        if not key and gemini_key() is None:
            st.info(t('key.missing'))  # the visitor's own key goes in the next step
    shooting_guides_section()
    samples = sample_photos()
    if samples:
        st.markdown(theme.or_divider(), unsafe_allow_html=True)
        with st.container(key='fc_samples'):
            st.markdown(theme.samples_intro(), unsafe_allow_html=True)
            columns = st.columns(len(samples), gap='medium')
            for index, (column, path) in enumerate(zip(columns, samples), 1):
                with column:
                    st.image(str(path), width='stretch')
                    st.markdown(f'<div class="fc-sample-name">{theme.escape(sample_label(path))}</div>',
                                unsafe_allow_html=True)
                    if st.button(t('sample.use'), key=f'sample_{index}', width='stretch'):
                        # The file name, not its label, so the label follows a later language switch.
                        st.session_state['photo'] = {'raw': path.read_bytes(), 'name': path.name, 'source': 'sample'}
                        st.rerun()
    home_info_section()


def recognition_caption(result):
    """Where the card came from and which model answered, under the recognised photo."""
    auto, source = st.session_state.get('card_auto'), st.session_state.get('card_source')
    card_text = t('caption.card_auto' if source == 'auto' else 'caption.card_manual' if source == 'manual' else
                  'caption.card_none')
    score = card_method_text(auto) if auto and source == 'auto' else ''
    masked = t('caption.masked') if result.get('card_masked') else ''
    usage = result.get('usage') or {}
    quota = t('caption.key_own' if result.get('key_source') == 'own' else 'caption.key_shared')
    return card_text + score + masked + t('caption.model', model=result.get('model'), seconds=result.get('latency_s'),
                                          tokens_in=usage.get('input_tokens'), tokens_out=usage.get('output_tokens')) + quota


def card_method_text(card):
    """How the card was found, for the caption: '(matched the whole card back, 296 matching points)'."""
    method = card.get('method', 'logo')
    detail = (t('caption.points', n=card['inliers']) if 'inliers' in card else
              t('caption.score', score=f"{card['score']:.2f}") if method == 'logo' and 'score' in card else '')
    return t('caption.how', how=t('card.method.' + method) + detail)


def set_plate_mode(mode):
    st.session_state['plate_mode'] = mode
    st.rerun()


def photo_name(photo):
    """Name under the chosen photo: a sample's label in the page language, else the uploaded file's name."""
    if photo.get('source') == 'sample' and photo.get('name'):
        return sample_label(Path(photo['name']))
    return photo.get('name') or t('photo.fallback_name')


def plate_card(result, raw, items, rows, key):
    """The chosen photo. Before recognition a preview; after it the photo with the food names, the tool buttons and
    the side photo - or, while the card or a missed dish is being marked, the photo as a picker."""
    preview = preview_image(raw)
    photo = st.session_state.get('photo') or {}
    mode = st.session_state.get('plate_mode') if result else None
    chip = ((t('plate_mode.' + mode) if mode in ('card', 'add') else None) if result else
            t('chip.sample') if photo.get('source') == 'sample' else t('chip.chosen'))
    st.markdown(theme.card_head(t('head.plate'), chip), unsafe_allow_html=True)
    if result:
        if mode == 'card':
            card_picker(preview)
        elif mode == 'add':
            add_dish_picker(preview, result)
        else:
            result_photo(preview, items, rows)
            side_section(items, rows, key)
            profile_section(items, rows, key)
        return
    if 'error' in preview:
        st.error(error_text(preview['error']))
    else:
        st.image(preview['shown'], width='stretch')
    st.caption(t('photo.waiting', name=photo_name(photo)))


def named_items(items, rows):
    """The dishes with the name and the short list of ingredients that stand on the photo."""
    row_by_id = {r['id']: r for r in (rows or [])}
    named = []
    for item in items:
        row = row_by_id.get(item['detection_id'])
        sub = ingredient_subtitle(row) if row else ''
        named.append({**item, 'display_name': dish_name(item), **({'subtitle': sub} if sub else {})})
    return named


def result_photo(photo, items, rows=None):
    """The recognised photo with dish names + concise ingredient subtitles and single-line action buttons."""
    named = named_items(items if st.session_state.get('show_boxes', True) else [], rows)
    labelled_photo(photo['shown'], photo['size'], named, key='top_labels', alt=t('head.plate'),
                   card=st.session_state.get('card_box'), card_label=t('image.card'))
    no_card = st.session_state.get('card_box') is None
    if no_card:
        st.warning(t('warn.no_card'))
    elif st.session_state.get('card_source') == 'auto' and (st.session_state.get('card_auto') or {}).get('method') == 'shape':
        st.warning(t('warn.card_shape'))
    with st.container(key='fc_plate_actions'):
        st.toggle(t('toggle.boxes'), key='show_boxes')
        card, add, change = st.columns(3, gap='small')
        if card.button(t('btn.card_box') if no_card else t('btn.card_rebox'), type='primary' if no_card else 'secondary',
                       icon=':material/crop_free:', key='card_mode', width='stretch', help=t('btn.card_help')):
            set_plate_mode('card')
        if add.button(t('btn.add_dish'), icon=':material/add:', key='add_mode', width='stretch', help=t('btn.add_help')):
            set_plate_mode('add')
        if change.button(t('btn.change_photo'), icon=':material/photo_camera:', key='change_photo_done', width='stretch'):
            change_photo()


def corner_labels():
    return {'find': t('pick.card_find'), 'status': t('pick.corners_status'), 'adjust': t('pick.corners_adjust'),
            'smaller': t('pick.smaller'), 'larger': t('pick.larger'), 'reset': t('pick.corners_reset')}


def unlike_a_card(outline):
    """Why an outline marked in the top photo is not one of a card, in the page language, or None."""
    try:
        cm_per_px(outline)
    except ValueError as error:
        return note_text(str(error))
    top, right, bottom, left = (dist(outline[i], outline[(i + 1) % 4]) for i in range(4))
    if max(top, bottom) > 1.5 * min(top, bottom) or max(right, left) > 1.5 * min(right, left):
        return note_text('card_box_shape_not_a_card')  # one corner is elsewhere: a tilted photo makes a quarter at most


def card_picker(photo):
    """The photo to mark the reference card on by its four corners. They begin where the card was found or last marked,
    so that often only one has to be moved; an outline unlike a card is not taken."""
    card = st.session_state.get('card_box')
    with st.container(key='fc_marking'):
        picked = corner_picker(photo['shown'], photo['size'], key='card_corners_' + input_tag(), known=card and _quad(card),
                               labels={**corner_labels(), 'ok': t('pick.corners_ok')}, refuse=unlike_a_card)
    if picked:
        st.session_state['card_box'], st.session_state['card_source'] = picked, 'manual'
        set_plate_mode(None)
    if st.button(t('btn.cancel'), key='card_cancel'):
        set_plate_mode(None)


def manual_food_choice(tag):
    """The hand-added food's fields: one ingredient with its cooking method and look (as Gemini reports ingredients),
    or one of the known dishes with their default recipe. Menus are worded now; one set per language (see main)."""
    lang = language()
    kind = st.radio(t('pick.kind'), ('ingredient', 'dish'), format_func=lambda k: t('pick.kind_' + k),
                    horizontal=True, key=f'manual_kind_{tag}_{lang}')
    if kind == 'dish':
        names = {food: food_name(food) for food in FOOD_TEMPLATES}
        food = st.selectbox(t('pick.which_dish'), list(names), format_func=names.get, key=f'manual_food_{tag}_{lang}')
        return {'class_name': food}
    which, how = st.columns(2)
    ingredient = which.selectbox(t('pick.which_ingredient'), list(INGREDIENTS), format_func=ingredient_name,
                                 key=f'manual_ingredient_{tag}_{lang}')
    method = how.selectbox(t('pick.how_cooked'), list(COOKING_METHODS), format_func=method_name,
                           key=f'manual_method_{tag}_{lang}')
    look = st.radio(t('pick.look'), LOOKS, format_func=lambda k: t('look.' + k), horizontal=True,
                    key=f'manual_look_{tag}_{lang}')
    return manual_ingredient(ingredient, method, look)


def manual_food_box(photo, result, tag):
    """The new food's box: drawn on the photo, or the box of a recognised food that was skipped for now, so a
    wrongly named food is corrected by skipping it and adding the right one in its place."""
    _, skipped, _ = current_items(result)
    by_id = {item['detection_id']: item for item in skipped}
    choice = 'draw'
    if skipped:
        choice = st.radio(t('pick.box_source'), ['draw', *by_id],
                          format_func=lambda o: t('pick.box_draw') if o == 'draw' else
                          t('pick.box_reuse', name=dish_name(by_id[o])),
                          horizontal=True, key=f'manual_box_source_{tag}_{language()}')
    if choice == 'draw':
        box = box_picker(photo['shown'], photo['size'], key='food_box_' + tag,
                         labels={'status': t('pick.box_status'), 'reset': t('pick.corners_reset')})
        return dict(zip(('x_min', 'y_min', 'x_max', 'y_max'), box)) if box else None
    reused = by_id[choice]
    labelled_photo(photo['shown'], photo['size'], [{**reused, 'display_name': dish_name(reused)}],
                   key='reused_label', alt=t('head.plate'),
                   card=st.session_state.get('card_box'), card_label=t('image.card'))
    return dict(reused['bounding_box'])


def add_dish_picker(photo, result):
    """The photo to box a food on that Gemini missed or named wrong."""
    tag = input_tag()
    st.markdown(theme.pick_intro(t('plate_mode.add'), t('pick.add_lead')), unsafe_allow_html=True)
    food = manual_food_choice(tag)
    box = manual_food_box(photo, result, tag)
    add, cancel = st.columns(2)
    if add.button(t('btn.add_this'), type='primary', disabled=box is None, key='manual_add_' + tag, width='stretch'):
        manual = st.session_state.setdefault('manual_items', [])
        number = 1 + max((int(item['detection_id'][1:]) for item in manual), default=0)
        manual.append({'detection_id': f'M{number}', **food, 'bounding_box': box})
        set_plate_mode(None)
    if cancel.button(t('btn.cancel'), key='add_cancel', width='stretch'):
        set_plate_mode(None)


def side_drop():
    """Compact upload box for the optional side photo, with shooting-angle instructions and visual guide tucked in a tip."""
    with st.container(key='fc_side_drop'):
        photo_box('side', t('side.upload_label'), side_upload_key(), st.session_state.get('side_generation', 0))
    st.markdown(theme.side_tip(t('side.guide_title'), t('side.help'),
                               guide_data_url(SIDE_GUIDE_PATH), t('guide.side_title')), unsafe_allow_html=True)


def side_staged(staged, note, remove_key, retake=False):
    """A chosen side photo: thumbnail, name and a delete button, which also says that another photo can be chosen then
    when this one cannot be used."""
    with st.container(key='fc_side_staged'):
        thumb, info = st.columns([1, 2.4], vertical_alignment='center')
        if 'shown' in staged:
            thumb.image(staged['shown'], width='stretch')
        info.markdown(theme.side_staged(staged['name'], t('side.unusable') if staged.get('error') else note),
                      unsafe_allow_html=True)
        if staged.get('error'):
            info.error(error_text(staged['error']))
        if info.button(t('btn.side_retake') if retake or staged.get('error') else t('btn.side_remove'), key=remove_key):
            remove_side()


def profile_drop():
    """Compact upload box for the optional 3rd eye-level vertical profile photo, with visual shooting guide tucked in a tip."""
    with st.container(key='fc_profile_drop'):
        photo_box('profile', t('profile.upload_label'), profile_upload_key(),
                  st.session_state.get('profile_generation', 0))
    st.markdown(theme.side_tip(t('profile.guide_title'), t('profile.help'),
                               guide_data_url(PROFILE_GUIDE_PATH), t('guide.profile_title')), unsafe_allow_html=True)


def profile_staged(staged, note, remove_key, retake=False):
    """A chosen eye-level vertical profile photo: thumbnail, name, state, and delete/retake button."""
    with st.container(key='fc_profile_staged'):
        thumb, info = st.columns([1, 2.4], vertical_alignment='center')
        if 'shown' in staged:
            thumb.image(staged['shown'], width='stretch')
        info.markdown(theme.side_staged(staged['name'], t('side.unusable') if staged.get('error') else note,
                                        title_key='profile.name'),
                      unsafe_allow_html=True)
        if staged.get('error'):
            info.error(error_text(staged['error']))
        if info.button(t('btn.profile_retake') if retake or staged.get('error') else t('btn.profile_remove'),
                       key=remove_key):
            remove_profile()


def key_field():
    """The visitor's own Gemini API key, in view in the start card: optional when the page has a shared key,
    required when it has none. A password box; the key stays in session memory only."""
    shared = gemini_key() is not None
    st.text_input(t('key.label_optional' if shared else 'key.label_required'), type='password', key=OWN_KEY,
                  placeholder=t('key.placeholder_optional' if shared else 'key.placeholder_required'),
                  autocomplete='off')
    typed = own_key()
    if typed and not well_formed_key(typed):
        st.warning(t('key.malformed'))
    elif typed and shared:
        st.caption(t('key.using_own'))
    st.caption(t('key.help'))


def slow_button(label, key, disabled, **options):
    """The button of work that takes seconds; True in the run that should do that work. The button is off meanwhile:
    a second press would stop the work and begin it again, which also uses up another Gemini request."""
    going = st.session_state.pop('going_' + key, False) and not disabled
    st.button(label, key=key, disabled=disabled or going, **{'type': 'primary', **options},
              on_click=lambda: st.session_state.update({'going_' + key: True}))
    return going


def start_card(raw, key):
    """Next to the chosen photo: what starting needs (a key when the page has none, the consent), the start button,
    then what is optional: a side photo, the visitor's own key, another photo."""
    st.markdown(theme.start_intro(), unsafe_allow_html=True)
    shared = gemini_key() is not None
    if not shared:
        key_field()
    consent = st.checkbox(t('consent.label'), key='gemini_consent')
    st.caption(t('consent.privacy'))
    readable = 'image' in preview_image(raw)
    if slow_button(t('btn.start'), 'start', not (readable and consent and key), width='stretch'):
        st.session_state.pop('gemini_error', None)
        start_recognition(raw, key)
        st.rerun()
    if not key and not own_key():  # a typed key that cannot be one is explained at its field
        st.caption(t('key.needed'))
    elif not consent:
        st.caption(t('start.need_consent'))
    if st.session_state.get('gemini_error'):
        st.error(error_text(st.session_state['gemini_error']))
    staged = st.session_state.get('side_photo')
    if staged:
        side_staged(staged, t('side.note_with_top'), 'side_remove_start')
        if not staged.get('error'):
            st.caption(t('start.side_caption'))
    else:
        side_drop()
    staged_profile = st.session_state.get('profile_photo')
    if staged_profile:
        profile_staged(staged_profile, t('profile.note_with_top'), 'profile_remove_start')
        if not staged_profile.get('error'):
            st.caption(t('start.profile_caption'))
    else:
        profile_drop()
    if shared:
        key_field()
    if st.button(t('btn.change_photo'), key='change_photo_start', width='stretch'):
        change_photo()


def dishes_shown(items):
    """The dishes the shown ingredients belong to, in order, each once (hand-added foods have none)."""
    dishes, seen = [], set()
    for item in items:
        dish = item.get('dish')
        if isinstance(dish, dict) and dish.get('id') not in seen:
            seen.add(dish.get('id'))
            dishes.append(dish)
    return dishes


def grams_text(row):
    """A dish's weight, typed or as a rough range, or why it cannot be counted yet."""
    if row['kcal'] is None:
        return ' · '.join(note_text(code) for code in row['notes'])
    if row['grams_source'] == 'user':
        return f"{row['grams']['mid']} g"
    return t('meta.grams_range', low=row['grams']['low'], high=row['grams']['high'])


def dish_kcal(row):
    """A dish's calories with its cooking oil and sugar; None when it is not counted."""
    return row['kcal'] and int(row['kcal']['mid'] + (row['hidden_kcal']['mid'] if row['hidden_kcal'] else 0))


def dish_macros(row):
    """A dish's protein, carbs and fat in grams, with what its cooking adds; empty when it is not counted."""
    if row['kcal'] is None:
        return {}
    if row.get('macros') is not None:
        return row['macros']
    return macros_for_grams(row['grams'], row['nutrition']) if row['nutrition'] else {}


def row_meta(row):
    """Weight only, keeping the recognition list uncluttered. A typed weight also says what it comes to, right where it
    was changed: the total is out of sight on a phone."""
    typed = row['kcal'] is not None and row['grams_source'] == 'user'
    return f'{grams_text(row)} · {dish_kcal(row)} kcal' if typed else grams_text(row)


def localized_notes(text):
    """Return Gemini's free-text note only when it matches the page script (blocks stray English in CJK pages)."""
    note = str(text or '').strip()
    if not note:
        return ''
    lang = language()
    if lang in ('zh-TW', 'ja', 'ko'):
        has_cjk_or_kana = any(
            ('\u4e00' <= c <= '\u9fff') or ('\u3040' <= c <= '\u30ff') or ('\uac00' <= c <= '\ud7af')
            for c in note
        )
        if not has_cjk_or_kana and any('A' <= c <= 'Z' or 'a' <= c <= 'z' for c in note):
            return ''
    return note


def _reset_dish_edits(dish_id, item):
    tag = input_tag()
    state = _dish_state(dish_id)
    prev_ids = set(_active_ing_ids(item, state)) | set(state['ing_grams']) | set(state['last_ing_sig']) | state['removed']
    state['ing_grams'].clear()
    state['removed'].clear()
    state['added'].clear()
    state['total_override'] = None
    state['last_total_sig'] = typed_signal(f'grams_{tag}_{dish_id}')
    state['last_ing_sig'] = {ing_id: typed_signal(f'ing_grams_{tag}_{dish_id}_{ing_id}') for ing_id in prev_ids}
    state['adding'] = False
    state['total_rev'] += 1
    state['ing_rev'] += 1


def dish_edited(row):
    """Whether the visitor changed anything about a dish: its weight, or what is in it."""
    state = _dish_state(row['id'])
    return bool(row.get('ingredients_edited') or state['ing_grams'] or state['removed'] or state['added']
                or state['total_override'] is not None)


def dish_line(number, row, name):
    """A dish's number, name and weight, and what its cooking adds, as HTML."""
    hidden = int(row['hidden_kcal']['mid']) if row.get('hidden_kcal') and 'kcal_missing' not in row['notes'] else 0
    return theme.item_header(number, name, row_meta(row), t('ing.cooking_note', kcal=hidden) if hidden > 0 else None,
                             edited_badge=t('ing.edited_badge') if dish_edited(row) else None)


def ingredient_line(ing):
    return theme.ingredient_row_label(ing['name'], edited=ing['is_edited'] and ing['source'] == 'detected',
                                      added=ing['source'] == 'user_added', zero=ing['grams'] == 0)


def recognition_card(result, rows, items):
    tag = input_tag()
    st.markdown(theme.card_head(t('head.recognition'), t('recog.grams_label')), unsafe_allow_html=True)
    dishes = dishes_shown(items)
    # The title names the dishes; ingredients without a dish (hand-added foods) are named themselves.
    names = join([dish_name(d) for d in dishes] + [dish_name(i) for i in items if not isinstance(i.get('dish'), dict)])
    if not items:
        st.markdown(f'<div class="fc-dish">{theme.escape(names or t("recog.none"))}</div>', unsafe_allow_html=True)
    manual_ids = {i['detection_id'] for i in st.session_state.get('manual_items', [])}
    ingredient_keys = list(INGREDIENTS)
    for index, (row, item) in enumerate(zip(rows, items), 1):
        did = row['id']
        state = _dish_state(did)
        name = row['name'] + (t('recog.manual_tag') if did in manual_ids else '')
        can_weigh = 'kcal_missing' not in row['notes']

        with st.container(key=f'fc_dish_{tag}_{did}'):
            # 1. Dish header: number, name, range/total kcal, separate orange cooking note, and dish total control.
            with st.container(key=f'fc_dh_{tag}_{did}'):
                left, right = st.columns([3.2, 1.3])
                left.markdown(dish_line(index, row, name), unsafe_allow_html=True)
                if can_weigh:
                    rough = row['grams']['mid'] if row['grams'] and row['grams_source'] == 'rough' else None
                    with right:
                        grams_field(
                            f'grams_{tag}_{did}', rough,
                            hint=t('recog.placeholder_grams') if rough is None else
                            t('recog.placeholder_about', grams=rough),
                            label=f"{name} · {t('recog.grams_label')}",
                            less=t('recog.grams_less', step=STEP_GRAMS),
                            more=t('recog.grams_more', step=STEP_GRAMS),
                            value=state['total_override'],
                            rev=state['total_rev'],
                            unit='g',
                        )
                if did in manual_ids:
                    if right.button(t('btn.remove'), key=f'manual_remove_{tag}_{did}', width='stretch'):
                        st.session_state['manual_items'] = [i for i in st.session_state.get('manual_items', [])
                                                            if i['detection_id'] != did]
                        st.session_state.get('dish_edits', {}).pop(did, None)
                        st.rerun()
                else:
                    right.checkbox(t('recog.wrong'), key=f'skip_{tag}_{did}')

            # 2. Expanded per-ingredient rows with individual editable grams and minimal remove button.
            ingredients = row.get('ingredients') or []
            if can_weigh or state['added'] or state['removed']:
                st.markdown(f'<div class="fc-ing-head">{theme.escape(t("ing.list_head"))}</div>',
                            unsafe_allow_html=True)
                if not ingredients:
                    st.markdown(f'<div class="fc-ing-empty">{theme.escape(t("ing.empty"))}</div>',
                                unsafe_allow_html=True)
                for ing in ingredients:
                    ing_id = ing['id']
                    est_g = ing['estimated_grams']
                    ing_val = ing['user_grams'] if ing['is_edited'] else None
                    est_hint = (t('recog.placeholder_about', grams=est_g)
                                if est_g is not None else t('recog.placeholder_grams'))
                    with st.container(key=f'fc_ir_{tag}_{did}_{ing_id}'):
                        c_name, c_grams, c_del = st.columns([2.6, 1.5, 0.42])
                        c_name.markdown(ingredient_line(ing), unsafe_allow_html=True)
                        with c_grams:
                            grams_field(
                                f'ing_grams_{tag}_{did}_{ing_id}', est_g,
                                hint=est_hint,
                                label=f"{ing['name']} · {t('recog.grams_label')}",
                                less=t('recog.grams_less', step=STEP_GRAMS),
                                more=t('recog.grams_more', step=STEP_GRAMS),
                                value=ing_val,
                                rev=state['ing_rev'],
                                compact=True,
                                unit='g',
                            )
                        if c_del.button('×', key=f'ing_del_{tag}_{did}_{ing_id}', help=t('ing.remove_help'),
                                        width='stretch'):
                            if ing['source'] == 'user_added':
                                state['added'] = [e for e in state['added'] if e['id'] != ing_id]
                            else:
                                state['removed'].add(ing_id)
                            state['ing_grams'].pop(ing_id, None)
                            state['last_ing_sig'][ing_id] = typed_signal(f'ing_grams_{tag}_{did}_{ing_id}')
                            state['total_override'] = None
                            state['total_rev'] += 1
                            st.rerun()

            # 3. Inline "+ Add ingredient" form (when open) + bottom action bar.
            if state['adding']:
                with st.container(key=f'fc_add_{tag}_{did}'):
                    pick_col, g_col = st.columns([2.2, 1.1])
                    chosen_key = pick_col.selectbox(
                        t('ing.pick_label'), ingredient_keys, format_func=ingredient_name,
                        key=f'ing_pick_{tag}_{did}_{language()}',
                    )
                    add_grams = g_col.number_input(
                        t('ing.grams_input'), min_value=0, max_value=5000, value=50, step=STEP_GRAMS,
                        key=f'ing_add_g_{tag}_{did}',
                    )
                    ok_col, cancel_col = st.columns(2)
                    if ok_col.button(t('ing.confirm_add'), type='primary', key=f'ing_add_ok_{tag}_{did}',
                                     width='stretch'):
                        new_id = f"u{state['next_added']}"
                        state['next_added'] += 1
                        grams_int = int(add_grams)
                        state['added'].append({'id': new_id, 'ingredient_key': chosen_key, 'grams': grams_int})
                        state['ing_grams'][new_id] = grams_int
                        state['last_ing_sig'][new_id] = typed_signal(f'ing_grams_{tag}_{did}_{new_id}')
                        state['total_override'] = None
                        state['total_rev'] += 1
                        state['adding'] = False
                        st.rerun()
                    if cancel_col.button(t('btn.cancel'), key=f'ing_add_cancel_{tag}_{did}', width='stretch'):
                        state['adding'] = False
                        st.rerun()

            with st.container(key=f'fc_da_{tag}_{did}'):
                a_add, a_reset = st.columns(2)
                if a_add.button(t('ing.add_btn'), key=f'ing_open_add_{tag}_{did}', width='stretch'):
                    state['adding'] = not state['adding']
                    st.rerun()
                if a_reset.button(t('ing.reset_btn'), key=f'ing_reset_{tag}_{did}', disabled=not dish_edited(row),
                                  width='stretch'):
                    _reset_dish_edits(did, item)
                    st.rerun()

    _, skipped, _ = current_items(result)
    for item in skipped:
        st.checkbox(t('recog.excluded', label=dish_name(item)), key=f'skip_{tag}_{item["detection_id"]}')


def empty_nutrition_reason(rows):
    """Why there is no total at all, for a page without a single dish that has calories."""
    waiting, no_data = left_out(rows)
    return (t('nut.reason_no_food', button=t('btn.add_dish')) if not rows else
            t('nut.no_data', names=join(no_data)) if not waiting else
            t('nut.reason_no_card') if st.session_state.get('card_box') is None else
            t('nut.reason_missing', names=join(waiting)))


def left_out_text(rows):
    """Which dishes the total leaves out and what adds them; empty when it holds them all."""
    waiting, no_data = left_out(rows)
    return t('sep.sentence').join([t('nut.left_out', names=join(waiting))] * bool(waiting) +
                                  [t('nut.no_data', names=join(no_data))] * bool(no_data))


def counted_grams(rows):
    return sum(r['grams']['mid'] for r in rows if r['kcal'] is not None)


def summary_html(rows, total, macros):
    rounded = {k: round(macros[k], 1) for k in ('protein', 'carb', 'fat')}
    return theme.result_summary(total, rounded, t('nut.weight', grams=counted_grams(rows)), left_out=left_out_text(rows))


def summary_card(rows, total, macros):
    """First layer on the result page: full-width total calories, visible-vs-cooking split, and 3 macros."""
    st.markdown(theme.result_summary(None, None, '', empty_nutrition_reason(rows)) if total is None else
                summary_html(rows, total, macros), unsafe_allow_html=True)


def picture_data(items, rows, total, macros, size):
    """What result_image draws: the texts and numbers of the result page and, in the pixels of size, the food boxes
    (unless they are switched off) and the outline of the reference card, which the picture hides."""
    boxed = st.session_state.get('show_boxes', True)
    energy, card, nutrients = theme.macro_energy(macros), st.session_state.get('card_box'), macros['nutrients']
    whole = all(row['kcal'] is not None for row in rows)
    seen, cooked = total['visible']['mid'], total['hidden']['mid']

    def dish(number, row, item):
        counted, kcal, grams = row['kcal'] is not None, dish_kcal(row), dish_macros(row)
        return {'number': number, 'name': row['name'], 'color': COLORS[(number - 1) % len(COLORS)],
                'note': grams_text(row) if counted else t('image.not_counted'),
                'cells': [str(grams.get(k, '—')) for k in theme.MACRO_COLORS] + (
                    [str(row['kcal']['mid']), str(kcal - row['kcal']['mid']), f'{kcal} kcal'] if counted else ['—'] * 3),
                'box': [item['bounding_box'][k] for k in ('x_min', 'y_min', 'x_max', 'y_max')] if boxed else None}

    # Numbers from the food seen, from the recipe, and both together: (heading, its colour, the numbers' colour).
    parts = [(t('nut.col_photo'), '', ''), (t('nut.col_recipe'), 'warm-ink', 'warm-ink'), (t('nut.total'), '', '')]
    return {
        'lang': language(), 'title': t('page.title'), 'footer': t('nut.footer').lstrip('*'), 'card_name': t('image.card'),
        'head': t('head.estimate' if whole else 'head.estimate_so_far'), 'kcal': str(total['mid']),
        'weight': t('nut.weight', grams=counted_grams(rows)),
        'pills': [[t('summary.visible_pill', kcal=seen), 'green-soft', 'green-line', 'green'],
                  [t('summary.recipe_pill', kcal=cooked), 'warm-soft', 'warm-line', 'warm-ink']],
        'macros': [{'name': t('macro.' + k), 'grams': str(round(macros[k], 1)), 'share': float(energy[k]), 'color': color}
                   for k, color in theme.MACRO_COLORS.items()],
        'photo': {'width': size[0], 'height': size[1]}, 'card': _quad(card) if card else None,
        'dishes': {'head': t('head.nutrition'),
                   'columns': [(t('macro.' + k) + ' g', color, '') for k, color in theme.MACRO_COLORS.items()] + parts,
                   'apart': len(theme.MACRO_COLORS),  # grams before it, kcal from it on
                   'rows': [dish(n, row, item) for n, (row, item) in enumerate(zip(rows, items), 1)],
                   'sum': {'name': t('nut.total'), 'cells': [str(round(macros[k], 1)) for k in theme.MACRO_COLORS] +
                           [str(seen), str(cooked), f'{seen + cooked} kcal']}},
        'nutrients': {'head': t('nut.other_head'), 'columns': parts,
                      'rows': [{'name': theme.nutrient_name(k),
                                'cells': [str(nutrients[k]['visible']),
                                          str(nutrients[k]['hidden']) if k in theme.RECIPE_PART else '—',
                                          theme.nutrient_amount(k, nutrients[k])]} for k in theme.NUTRIENT_ORDER],
                      'note': t('nut.partial_note') if any(n['partial'] for n in nutrients.values()) else ''},
        'words': {**{k: t('image.' + k) for k in ('button', 'keep', 'close', 'hint', 'failed')},
                  'saved': t('image.saved', name='{name}')},
    }


def meal_data(rows, total, macros):
    """What the log keeps of this meal, to add a day up: each dish as the page shows it, without numbers when it is not
    counted, the kcal of the cooking, and the other nutrients, each with whether some food lacks a value for it. 'photo'
    only tells the browser which logged meal is the one on this page; it is not kept."""
    def dish(row):
        grams = dish_macros(row)
        return {'name': row['name'], 'grams': int(row['grams']['mid']) if row['kcal'] is not None else None,
                'kcal': dish_kcal(row), **{k: float(grams[k]) if k in grams else None for k in theme.MACRO_COLORS}}
    return {'photo': input_tag(), 'dishes': [dish(row) for row in rows], 'cooking': int(total['hidden']['mid']),
            'nutrients': {k: [float(n['visible'] + n['hidden']), n['partial']] for k, n in macros['nutrients'].items()}}


def log_words(*names):
    return {name: t('log.' + name) for name in names}


def kept_page(result, items, rows, total, macros):
    """This result page as the log keeps it, to look at again later (history.py): its parts as HTML, in the language and
    with the numbers they have now, and what is drawn on each photo. The browser adds the photos, which it has already;
    'where' says in which part of the page."""
    def photo(where, name, taken, card, dishes, foot=''):
        return {'where': where, 'head': theme.card_head(name), 'foot': foot, 'card': _quad(card) if card else None,
                'card_name': t('image.card'), **label_data(taken['size'], dishes, name)}

    photos = [photo('fc_plate', t('head.plate'), st.session_state['preview'], st.session_state.get('card_box'),
                    named_items(items, rows))]
    for kind, args in (('side', side_args() or {}), ('profile', profile_args() or {})):
        view, taken = st.session_state.get(kind) or {}, st.session_state.get(kind + '_photo')
        if args and not (view.get('error') or args.get('error')) and taken:
            found, table, unseen = seen_from_the_side(items, rows, view['boxes'], kind)
            photos.append(photo(kind + '_labels', t(kind + '.name'), taken, view.get('card'), found,
                                table + theme.small_print(unseen)))
    dishes = [(dish_line(n, row, row['name']), [(ingredient_line(ing), f"{ing['grams']} g") for ing in row['ingredients']
                                                if ing['grams'] is not None]) for n, row in enumerate(rows, 1)]
    return {'summary': summary_html(rows, total, macros), 'photos': photos,
            'dishes': theme.card_head(t('head.recognition')) + theme.kept_dishes(dishes),
            'nutrition': nutrition_html(rows, total, macros),
            'notes': theme.detail_list([*detail_lines(result, total), t('result.source_body')])}


def history_data(apart=False):
    """What the log needs to show itself: the texts, and the addresses of its own page and of the app. apart: on that
    page, not in the window over the app."""
    lang, units = language(), {key: (unit, -step.as_tuple().exponent) for key, _, unit, step in NUTRIENTS}
    macros = [(k, t('macro.' + k), color, theme.MACRO_KCAL[k]) for k, color in theme.MACRO_COLORS.items()]
    kinds = ('day', 'week', 'month', 'year')
    return {
        'lang': lang, 'apart': apart, 'links': {'home': f'/?lang={lang}', 'apart': f'/history?lang={lang}'},
        'macros': macros, 'nutrients': [(k, theme.nutrient_name(k), *units[k]) for k in theme.NUTRIENT_ORDER],
        'words': {
            **log_words('open', 'title', 'today', 'earlier', 'later', 'total', 'average', 'days', 'left_out', 'none', 'meals',
                        'remove', 'removed', 'undo', 'export', 'clear', 'clear_sure', 'note', 'note_webkit', 'window',
                        'back', 'home', 'no_page', 'missing'),
            'kinds': {kind: t('log.' + kind) for kind in kinds}, 'leads': {kind: t('log.lead_' + kind) for kind in kinds},
            'food': t('summary.visible_pill'), 'cooking': t('summary.recipe_pill'), 'macros_head': t('summary.macros_head'),
            'others': t('nut.other_head'), 'partial': t('nut.partial_note'),
            'empty': t('log.empty', button=t('log.save')), 'cancel': t('btn.cancel'), 'close': t('image.close'),
            'and': t('sep.list'),
            'columns': [t('log.date'), t('log.time'), t('log.dish'), t('log.weight') + ' (g)', 'kcal',
                        *(f'{name} (g)' for _, name, _, _ in macros)]}}


def page_title(leave=None, log_button=True):
    """The title and, level with it, the button that opens the meal log. On every page but the first the title leads
    back to the first one; leave() goes there.

    A button keeps the consent and a typed key, and is quick: loading the site anew takes four seconds on the public
    server. But it would have to wait for an analysis that is running, so meanwhile the title is a link.

    Every step draws it in the same place, so that an open log stays open when the page behind it goes on.
    """
    with st.container(key='fc_title', horizontal=True, vertical_alignment='center'):
        if leave is None:
            st.markdown(theme.title(), unsafe_allow_html=True)
        elif any(key.startswith('going_') for key in st.session_state):
            st.markdown(theme.title(f'/?lang={language()}'), unsafe_allow_html=True)
        elif st.button(t('header.title'), key='go_home', type='tertiary'):
            leave()
        if log_button:
            history_view('history', history_data())


def history_page():
    """The log on a page of its own, /history (pages/history.py)."""
    set_language(page_language())
    st.set_page_config(page_title=f"{t('log.title')} · FoodCal AI", page_icon=':material/restaurant:', layout='wide')
    st.markdown(theme.CSS + theme.lang_css(), unsafe_allow_html=True)
    language_menu()
    page_title(lambda: st.switch_page('app.py', query_params={'lang': language()}), log_button=False)
    history_view('history_page', history_data(apart=True))
    st.markdown(theme.footer(), unsafe_allow_html=True)


def nutrition_html(rows, total, macros):
    per_dish = [(r['name'], r['kcal']['mid'] if r['kcal'] else None, r['hidden_kcal']['mid'] if r['hidden_kcal'] else 0)
                for r in rows]
    return theme.nutrition_details_panel(total, per_dish, nutrients=macros.get('nutrients'))


def nutrition_card(rows, total, macros):
    """Right-column detailed breakdown: per-dish visible-vs-cooking calories and other nutrients."""
    if total is None:
        st.markdown(theme.nutrition_panel(None, None, '', [], empty_nutrition_reason(rows)), unsafe_allow_html=True)
        return
    st.markdown(nutrition_html(rows, total, macros), unsafe_allow_html=True)


def side_args():
    """The side photo for portion_rows, or None before one was analysed: Gemini's boxes in it, 'views' where the plate or
    a bowl tells the camera's place ('plate': what the plate says), 'geometry' when a card that lies flat does, 'error'
    when nothing does."""
    side, result = st.session_state.get('side') or {}, st.session_state.get('result') or {}
    if side.get('boxes') is None:
        return None
    args, card = {'geometry': side.get('geometry'), 'boxes': side['boxes']}, st.session_state.get('card_box')
    if not side['boxes'] or card is None:  # no dish found in it, or no scale before the card is marked
        return args
    everything = result.get('items', []) + st.session_state.get('manual_items', [])  # skipped foods lie there too
    try:
        views, plate = side_views(everything, card, result, side, st.session_state['side_photo'])
    except ValueError as error:
        problem = str(error).split(':')[0]
        if args['geometry'] is None and problem.startswith('side_'):  # else the card in the top photo is the trouble
            args['error'] = 'side_differs' if problem == 'side_photos_differ' else 'side_plate'
        return args
    if not views and args['geometry'] is None:
        args['error'] = 'side_plate'
    return {**args, 'plate': plate, 'views': views}


def shows_a_rim(items):
    """Whether the top photo shows the rim of a plate, a bowl or a cup: the side photo's camera is read off these, so the
    card may be anywhere in it, and is looked for only to be painted over."""
    return bool(st.session_state['result'].get('plate')) or any(served_in(item) != 'plate' for item in items)


def _quad(card):
    if isinstance(card[0], (list, tuple)):
        return card
    x0, y0, x1, y1 = card
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def run_side_view(card, source, items, key):
    """Paint the card in the side photo over, ask Gemini where the plate and each dish are; store the outcome.

    side_args reads the camera's angle off the plate and the bowls. Without any in the top photo only a card that lies
    flat gives it, so nothing is sent when it does not. card: None when the visitor says that none is in the photo.
    """
    side, geometry = {'card': card, 'card_source': source}, None
    try:
        if card:
            geometry = (marked_card_geometry(card, st.session_state['side_photo']['size']) if source == 'manual' else
                        side_view_geometry(card))
    except ValueError as error:
        angle = str(error).split(':')[0] == 'side_photo_angle_out_of_range'
        if not (angle and shows_a_rim(items)):
            side['error'] = 'side_angle' if angle else 'side_bad_box'
            side['need_card'] = source == 'manual' or not angle  # a bad box can be redrawn; a bad angle needs a new photo
            st.session_state['side'] = side
            return
    dishes = [(i['detection_id'], dish_name(i), served_in(i)) for i in items]
    try:
        with st.spinner(t('spin.side')):
            with HEAVY_WORK:
                outgoing = seal_photo(open_photo(st.session_state['side_photo']['image']), _quad(card) if card else None)
            found = recognize_side_view(outgoing, dishes, clients=clients_for(key),
                                        notes_language=NOTES_LANGUAGE[language()])
            with HEAVY_WORK:
                found = with_rim(found, st.session_state['side_photo'])
                if 'traced' not in st.session_state['result']:  # not before: only a side photo needs it
                    st.session_state['result'] = with_rim(st.session_state['result'], st.session_state['preview'], True)
    except RecognitionError as error:
        side['error'] = keyed_error(str(error))
        st.session_state['side'] = side
        return
    st.session_state['side'] = {**side, 'geometry': geometry, **found}


def analyse_side_photo(items, key):
    """Find the card in the side photo, then measure; one that is not found has to be marked, or said not to be there,
    before anything is sent."""
    with st.spinner(t('spin.side_card')), HEAVY_WORK:
        reference, designs = card_references()
        card = find_card(open_photo(st.session_state['side_photo']['image']), reference, designs, side=True)
    if card:
        run_side_view(card['quad'], 'auto', items, key)
    else:
        st.session_state['side'] = {'card': None, 'need_card': True}


def side_section(items, rows, key):
    """Under the recognised photo, always in view: add a side photo, analyse it, or see what it measured.

    The side photo measures how thick the dishes are (multi_view.py) instead of assuming it; with no dish found there
    is nothing to measure.
    """
    if not items:
        return
    tag = input_tag()
    side = st.session_state.get('side') or {}
    staged = st.session_state.get('side_photo')
    args = side_args() or {}
    error = side.get('error') or args.get('error')
    measured = bool(args) and not error
    st.markdown(theme.divider() +
                theme.card_head(t('side.name'), t('chip.measured') if measured else t('chip.optional')),
                unsafe_allow_html=True)
    if measured:
        side_result(items, rows, side, staged)
        if st.button(t('btn.side_remove'), key='side_clear_' + tag):
            remove_side()
        return
    if not staged:
        side_drop()
        return
    note = t('side.note_pending' if not side else 'side.note_need_card' if side.get('need_card') else
             'side.note_unmeasured')
    side_staged(staged, note, 'side_remove_' + tag, retake=error in RETAKE)
    if staged.get('error'):
        return
    consent = st.session_state.get('gemini_consent')
    if not consent:  # normally given before recognition; asked here again only if it was lost
        consent = st.checkbox(t('consent.label'), key='gemini_consent')
    if error:
        st.error(error_text(error))
        if error.startswith(KEY_ERRORS):  # the start card with the key field is gone by now
            key_field()
    if side.get('need_card'):
        only_hide = shows_a_rim(items)
        st.info(t('side.info_hide_card' if only_hide else 'side.info_need_card'))
        box = corner_picker(staged['shown'], staged['size'], key='side_card_' + tag, labels=corner_labels(), side=True)
        if slow_button(t('btn.side_card_go'), 'side_card_go_' + tag, box is None or not (consent and key)):
            run_side_view(box, 'manual', items, key)
            st.rerun()
        if only_hide and slow_button(t('btn.side_no_card'), 'side_no_card_' + tag, not (consent and key),
                                     type='secondary'):
            run_side_view(None, None, items, key)
            st.rerun()
    elif error not in RETAKE:
        if slow_button(t('btn.side_retry') if error else t('btn.side_go'), 'side_go_' + tag, not (consent and key)):
            analyse_side_photo(items, key)
            st.rerun()


def seen_from_the_side(items, rows, boxes, kind):
    """What a side photo (kind 'side') or an eye-level one ('profile') shows: the dishes Gemini found in it, numbered as
    in the list, the table of the grams with and without it as HTML, and a line on the dishes it does not show, or ''."""
    found, unseen = [], []
    for number, item in enumerate(items, 1):
        name, seen = dish_name(item), boxes.get(item['detection_id']) or {}
        box = seen.get('food') or (seen.get('container') if kind == 'profile' else None)
        if box:
            found.append({'detection_id': item['detection_id'], 'display_name': name, 'number': number,
                          'bounding_box': dict(zip(('x_min', 'y_min', 'x_max', 'y_max'), box))})
        else:
            unseen.append(name)
    if kind == 'side':
        table = theme.side_table(rows, [(row['name'], note_text(code)) for row in rows for code in row['notes']
                                        if 'side_' in code])
    else:
        table = theme.side_table(rows, [(row['name'], note_text(code)) for row in rows for code in row['notes']
                                        if code.startswith('profile_')], methods=('profile', '3view'),
                                 col_key='table.with_profile', empty_key='profile.none_measurable',
                                 note_key='profile.table_note')
    return found, table, t(kind + '.unseen', names=join(unseen)) if unseen else ''


def side_result(items, rows, side, photo, kind='side'):
    """A side photo with the dishes Gemini found in it, and the grams with and without it."""
    found, table, unseen = seen_from_the_side(items, rows, side['boxes'], kind)
    labelled_photo(photo['shown'], photo['size'], found, key=kind + '_labels', alt=t(kind + '.name'),
                   card=side.get('card'), card_label=t('image.card'))
    st.markdown(table, unsafe_allow_html=True)  # as wide as the card: the names need the room
    if unseen:
        st.caption(unseen)


def profile_args():
    """Eye-level vertical profile arguments for portion_rows, or None before one was analysed."""
    profile = st.session_state.get('profile') or {}
    if profile.get('boxes') is None or profile.get('geometry') is None:
        return None
    args = {'geometry': profile['geometry'], 'boxes': profile['boxes']}
    photo = st.session_state.get('profile_photo')
    if isinstance(photo, dict) and 'image' in photo:
        args['photo'] = photo
    if profile.get('card') is not None:
        args['card'] = profile['card']
    return args


def run_profile_view(card, source, items, key):
    """Validate upright vertical card scale, mask the card, ask Gemini for bowl/plate silhouette boxes, and store outcome."""
    profile = {'card': card, 'card_source': source}
    try:
        geometry = vertical_card_scale(card)
    except ValueError as error:
        code = str(error).split(':')[0]
        profile['error'] = 'profile_card_tilted' if code == 'card_box_shape_not_a_card' else 'side_bad_box'
        profile['need_card'] = True
        st.session_state['profile'] = profile
        return
    dishes = [(i['detection_id'], dish_name(i), served_in(i)) for i in items]
    try:
        with st.spinner(t('spin.profile')):
            with HEAVY_WORK:
                outgoing = seal_photo(open_photo(st.session_state['profile_photo']['image']), _quad(card))
            found = recognize_profile_view(outgoing, dishes, clients=clients_for(key),
                                           notes_language=NOTES_LANGUAGE[language()])
            if ('traced' not in st.session_state.get('result', {})
                    and 'image' in (st.session_state.get('preview') or {})):
                with HEAVY_WORK:
                    st.session_state['result'] = with_rim(st.session_state['result'], st.session_state['preview'], True)
    except RecognitionError as error:
        profile['error'] = keyed_error(str(error))
        st.session_state['profile'] = profile
        return
    st.session_state['profile'] = {**profile, 'geometry': geometry, **found}


def analyse_profile_photo(items, key):
    """Find the upright card in the vertical profile photo, or ask the user to mark its four corners."""
    with st.spinner(t('spin.profile_card')), HEAVY_WORK:
        reference, designs = card_references()
        card = find_card(open_photo(st.session_state['profile_photo']['image']), reference, designs, side=False)
    if card:
        run_profile_view(card['quad'], 'auto', items, key)
    else:
        st.session_state['profile'] = {'card': None, 'need_card': True}


def profile_section(items, rows, key):
    """Under the oblique side photo section: optional 3rd eye-level vertical profile photo with upright card."""
    if not items:
        return
    tag = input_tag()
    profile = st.session_state.get('profile') or {}
    staged = st.session_state.get('profile_photo')
    args = profile_args() or {}
    error = profile.get('error')
    measured = bool(args) and not error
    is_three_view = measured and any(r.get('volume_method') == '3view' for r in rows)
    chip = t('chip.three_view') if is_three_view else t('chip.profile_measured') if measured else t('chip.optional')
    st.markdown(theme.divider() + theme.card_head(t('profile.name'), chip), unsafe_allow_html=True)
    if measured:
        side_result(items, rows, profile, staged, 'profile')
        if st.button(t('btn.profile_remove'), key='profile_clear_' + tag):
            remove_profile()
        return
    if not staged:
        profile_drop()
        return
    note = t('profile.note_pending' if not profile else 'profile.note_need_card' if profile.get('need_card') else
             'profile.note_unmeasured')
    profile_staged(staged, note, 'profile_remove_' + tag, retake=error == 'profile_card_tilted')
    if staged.get('error'):
        return
    consent = st.session_state.get('gemini_consent')
    if not consent:
        consent = st.checkbox(t('consent.label'), key='gemini_consent')
    if error:
        st.error(error_text(error))
        if error.startswith(KEY_ERRORS):
            key_field()
    if profile.get('need_card'):
        st.info(t('profile.info_need_card'))
        box = corner_picker(staged['shown'], staged['size'], key='profile_card_' + tag, labels=corner_labels(), side=False)
        if slow_button(t('btn.profile_card_go'), 'profile_card_go_' + tag, box is None or not (consent and key)):
            run_profile_view(box, 'manual', items, key)
            st.rerun()
    else:
        if slow_button(t('btn.profile_retry') if error else t('btn.profile_go'), 'profile_go_' + tag,
                       not (consent and key)):
            analyse_profile_photo(items, key)
            st.rerun()


def dev_mode():
    """True with ?dev=1 in the address: the team's view with Gemini's raw answer."""
    return st.query_params.get('dev') == '1'


def developer_details(result):
    """For the team, drawn only in dev mode (it means nothing to a diner): the files this server finds the card with and
    why one cannot be read; after a recognition also Gemini's raw answer and the code tables."""
    logo, designs, problems = card_files()
    with st.container(border=True):
        st.markdown(t('dev.title'))
        found = join(['logo'] * bool(logo) + [f"{d['name']} ({len(d['points'])})" for d in designs])
        st.caption(t('dev.card_files', found=found or t('dev.card_none')))
        for problem in problems:
            st.caption(t('dev.card_unreadable', reason=problem))
        if not result:
            return
        st.json({k: v for k, v in result.items() if k != 'items'}, expanded=False)
        st.json(result.get('items', []), expanded=False)
        st.caption(t('dev.methods') + join(f'{k}={v[0]}' for k, v in COOKING_METHODS.items()))
        st.caption(t('dev.ingredients') + join(f'{k}={v[0]}' for k, v in INGREDIENTS.items()))


def photo_bytes():
    """Raw bytes of the chosen photo (uploaded or a sample), or None before one is chosen.

    The bytes live in session state because the upload box goes away once a photo is chosen (a widget that is not
    drawn loses its value). Per-photo state resets when the photo changes.
    """
    uploaded = st.session_state.get(f"upload_{st.session_state.get('upload_generation', 0)}")
    if isinstance(uploaded, UploadedFile):  # else none, or the mark Streamlit leaves for one already taken
        data = uploaded.getvalue() or b'unreadable'  # an empty file: the next step says that it cannot be read
        st.session_state['photo'] = {'raw': data, 'name': uploaded.name, 'source': 'upload',
                                     'sha': sha256(data).hexdigest()}
        forget_upload(uploaded)
    photo = st.session_state.get('photo')
    raw = photo['raw'] if photo else None
    if raw:
        input_key = (photo.get('sha') or sha256(raw).hexdigest(), False)
        if st.session_state.get('input_key') != input_key:
            for name in PER_PHOTO_KEYS:
                st.session_state.pop(name, None)
            st.session_state.pop('gemini_error', None)
            st.session_state['input_key'] = input_key
    else:
        st.session_state.pop('result', None)
    return raw


def side_caption(args):
    """[one line on the side photo: where the camera was and what says so, the card, the model], or []."""
    side, plate, bowls = st.session_state.get('side') or {}, args.get('plate'), list(args.get('views', {}).values())
    seen = plate or (bowls[0] if bowls else args.get('geometry'))
    if not seen:
        return []
    parts = [t('side.angle', deg=f"{seen['elevation_deg']:.0f}"),
             t('side.by_plate', cm=f"{plate['plate_cm']:.0f}") if plate else t('side.by_bowl' if bowls else 'side.by_card')]
    if side.get('card'):
        parts.append(t('side.card_hidden', card=t('side.card_' + side['card_source'])))
    return [' · '.join([*parts, t('side.model', model=side.get('model'), seconds=side.get('latency_s'))])]


def profile_caption(args):
    """[one line on the vertical profile photo: card orientation & height, masked note, model], or []."""
    profile, geom = st.session_state.get('profile') or {}, args.get('geometry')
    if not geom:
        return []
    orient = t('profile.orient_' + geom.get('orientation', 'landscape'))
    card_note = t('side.card_hidden', card=t('side.card_' + (profile.get('card_source') or 'manual')))
    return [t('profile.summary', orient=orient, cm=f"{geom['card_height_cm']:.1f}", card=card_note,
              model=profile.get('model'), seconds=profile.get('latency_s'))]


def detail_lines(result, total):
    """How the numbers came about: the card and the model, the range, Gemini's note, the side photos."""
    notes = localized_notes(result.get('notes'))
    lines = [recognition_caption(result)]
    if total is not None:
        lines.append(t('result.details_range', low=total['low'], high=total['high']))
    if notes:
        lines.append(notes)
    return lines + side_caption(side_args() or {}) + profile_caption(profile_args() or {})


def result_footer_expanders(result, total):
    """Collapsible bottom sections on the result page: engineering telemetry and consolidated data/source notes."""
    with st.container(key='fc_result_foot'):
        with st.expander(t('result.details_title'), icon=':material/info:'):
            st.markdown(theme.detail_list(detail_lines(result, total)), unsafe_allow_html=True)
        with st.expander(t('result.source_title'), icon=':material/description:'):
            st.markdown(theme.key_rule(), unsafe_allow_html=True)
            st.caption(t('result.source_body'))


def show_what_changed(result):
    """Scroll to what just changed: the top when a photo was chosen or its result is ready (its total is there), the
    photo when the card or a food is to be marked on it. The browser runs the script only when its text changes, so
    typing grams or switching the language does not move the page."""
    mode = st.session_state.get('plate_mode') if result else None
    photo = '.st-key-fc_marking' if mode == 'card' else '.st-key-fc_plate'
    place = f"document.querySelector('{photo}')?.scrollIntoView()" if mode else (
        """document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0)""")
    st.html(f'<script>/* {input_tag()} {bool(result)} {mode} */ {place};</script>', unsafe_allow_javascript=True)


@st.cache_resource(show_spinner=False)
def load_gemini_early():
    """Once per server: load Google's package while the first visitor still chooses a photo. That takes over ten seconds
    on the public site's small server, which would otherwise add to the wait after the start button."""
    timer = threading.Timer(3, import_module, ['google.genai'])
    timer.daemon = True
    timer.start()


def main():
    set_language(page_language())
    st.set_page_config(page_title=t('page.title'), page_icon=':material/restaurant:', layout='wide')
    st.markdown(theme.CSS + theme.lang_css(), unsafe_allow_html=True)
    language_menu()
    for kept in ('gemini_consent', OWN_KEY):  # keep consent and the typed key while their boxes are not drawn
        if kept in st.session_state:
            st.session_state[kept] = st.session_state[kept]
    # On by default, and kept while the switch is hidden (the photo is a box picker then).
    st.session_state['show_boxes'] = st.session_state.get('show_boxes', True)
    key, _ = api_key()
    raw = photo_bytes()
    if raw:
        stage_side_photo()
        stage_profile_photo()
    result = st.session_state.get('result')
    items, rows, total, macros = [], [], None, {}
    if result:
        items, rows, total, macros = compute(result)
    if not raw:
        page_title()
        st.markdown(theme.tagline() + theme.steps(0), unsafe_allow_html=True)
        upload_stage(key)
        if dev_mode():
            developer_details(None)
        st.markdown(theme.footer(), unsafe_allow_html=True)
        show_what_changed(None)
        load_gemini_early()
        return
    # Photo chosen or result ready: only the title, no 3-step cards, result summary immediately at top.
    page_title(change_photo)
    if result:
        summary_card(rows, total, macros)
        preview = preview_image(raw)
        if total is not None:
            with st.container(key='fc_keep', horizontal=True):
                log_bar('log_meal', {'lang': language(), 'meal': meal_data(rows, total, macros),
                                     'page': kept_page(result, items, rows, total, macros),
                                     'words': {**log_words('save', 'saved', 'moved', 'failed', 'follows', 'numbers_only',
                                                           'change', 'date', 'time', 'confirm'),
                                               'cancel': t('btn.cancel')}})
                if 'size' in preview:
                    save_button('save_image', picture_data(items, rows, total, macros, preview['size']))
    left, right = st.columns([1.38, 1], gap='medium')
    with left:
        with st.container(key='fc_plate'):
            plate_card(result, raw, items, rows, key)
        if result:
            with st.container(key='fc_recognition'):
                recognition_card(result, rows, items)
    with right:
        if result:
            nutrition_card(rows, total, macros)
        else:
            with st.container(key='fc_start'):
                start_card(raw, key)
    if result:
        result_footer_expanders(result, total)
    if dev_mode():
        developer_details(result)
    st.markdown(theme.footer(), unsafe_allow_html=True)
    show_what_changed(result)


if __name__ == '__main__':
    main()
