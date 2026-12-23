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
from importlib import import_module
import itertools
import logging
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
from src.ui.adapter import HEAVY_WORK, open_photo, prepare_photo
from src.ui.explain import dish_name, food_name, ingredient_name, method_name
from src.ui.i18n import DEFAULT, FALLBACK, LANGUAGES, NOTES_LANGUAGE, from_locale, join, known, language, set_language, t
from src.ui.portions import (LOOKS, left_out, manual_ingredient, note_text, portion_rows, read_food_reference_csv,
                             served_in, side_views, with_rim)
from src.portion.card_locator import find_card, load_card_designs, load_card_features, load_card_reference
from src.ui.corner_picker import box_picker, corner_picker
from src.ui.grams_field import STEP_GRAMS, grams_field, typed_grams
from src.ui.photo_labels import COLORS, labelled_photo
from src.ui.result_image import save_button
from src.portion.multi_view import marked_card_geometry, side_view_geometry
from src.portion.nutrition_model import (COOKING_METHODS, INGREDIENTS, add_nutrients, empty_nutrients, macros_for_grams,
                                         nutrients_for_grams)
from src.portion.rough_volume import FOOD_TEMPLATES, cm_per_px
from src.detection.claude_vision import RecognitionError
from src.detection.gemini_vision import (gemini_clients, recognize_foods_gemini, recognize_side_view, seal_photo,
                                         shared_gemini_clients)

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger('foodcal')  # the server's own log; never a photo, a key or anything a visitor typed
PHOTO_ERRORS = ('invalid_upload_size', 'unsupported_image_signature', 'image_too_large', 'invalid_image_content')
SESSION_KEYS = ('result', 'input_key', 'card_box', 'card_source', 'card_auto', 'manual_items', 'photo', 'preview',
                'side', 'side_photo', 'plate_mode')
PER_PHOTO_KEYS = ('result', 'preview', 'card_box', 'card_source', 'card_auto', 'manual_items', 'side', 'side_photo',
                  'plate_mode')
SAMPLE_NAMES = ('campus_buffet', 'white_rice')  # sample photo stems with a name in messages.py (sample.<stem>)
FOOD_REFERENCE_PATH = ROOT / 'data/food_reference/food_reference.csv'
CARD_REFERENCE_DIR = ROOT / 'data/card_reference'
# Both campus card backs as feature points, without a picture or a card number (tools/setup_card_reference.py): what
# computers without the card's pictures go by, the public site among them.
CARD_FEATURES = ROOT / 'src/portion/card_features.txt'
SAMPLES_DIR = ROOT / 'data/samples'  # optional local sample photos (Git-ignored)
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


def language_picker():
    """The language menu; CSS pins it to the top right corner of the window."""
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
    tag = input_tag()
    typed = {item['detection_id']: typed_grams(f"grams_{tag}_{item['detection_id']}") for item in items}
    rows, total, _ = portion_rows(items, st.session_state.get('card_box'), reference, typed, side_args())
    macros = {'protein': 0, 'carb': 0, 'fat': 0}
    nutrients = empty_nutrients()
    for row in rows:
        if row['nutrition'] is not None and row['grams'] is not None:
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
        if name not in ('preview', 'side_photo'):  # the photos stay; a side photo is analysed right below
            st.session_state.pop(name, None)
    st.session_state['card_auto'] = card or False
    if card:
        st.session_state['card_box'], st.session_state['card_source'] = card['quad'], 'auto'
    st.session_state['result'] = {'engine': 'gemini', 'card_masked': bool(card), 'size': preview['size'],
                                  'key_source': 'own' if own_key() else 'shared', **found}
    if 'image' in (st.session_state.get('side_photo') or {}) and found.get('items'):
        analyse_side_photo(found['items'], key)


def home_info_section():
    """Collapsible FAQ (4 key questions), then the privacy and estimation principles."""
    faqs = [(t(f'faq.q{i}'), t(f'faq.a{i}')) for i in range(1, 5)]
    with st.container(key='fc_home_info'):
        with st.expander(t('home.faq_title'), icon=':material/help_outline:'):
            st.markdown(theme.faq_list(faqs), unsafe_allow_html=True)
        with st.expander(t('home.privacy_title'), icon=':material/shield:'):
            st.markdown(theme.key_rule(), unsafe_allow_html=True)
            st.caption(t('home.privacy_body'))


def upload_stage(key):
    """No photo yet: one large upload box with photo tips, sample quick-pick cards, and collapsible FAQ/info."""
    with st.container(key='fc_upload'):
        st.markdown(theme.upload_intro(), unsafe_allow_html=True)
        st.file_uploader(t('upload.label'), type=None,
                         key=f"upload_{st.session_state.get('upload_generation', 0)}", label_visibility='collapsed')
        st.markdown(theme.photo_tips(), unsafe_allow_html=True)
        if not key and gemini_key() is None:
            st.info(t('key.missing'))  # the visitor's own key goes in the next step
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
            result_photo(preview, items)
            side_section(items, rows, key)
        return
    if 'error' in preview:
        st.error(error_text(preview['error']))
    else:
        st.image(preview['shown'], width='stretch')
    st.caption(t('photo.waiting', name=photo_name(photo)))


def result_photo(photo, items):
    """The recognised photo with the food names and single-line action buttons (debug details live at bottom)."""
    shown = items if st.session_state.get('show_boxes', True) else []
    labelled_photo(photo['shown'], photo['size'], [{**item, 'display_name': dish_name(item)} for item in shown],
                   key='top_labels', alt=t('head.plate'))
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
    return {'status': t('pick.corners_status'), 'reset': t('pick.corners_reset')}


def card_picker(photo):
    """The photo to click the student card's four corners on; a card-shaped outline is used at once."""
    st.markdown(theme.pick_intro(t('btn.card_box'), t('pick.card_lead')), unsafe_allow_html=True)
    picked = corner_picker(photo['shown'], photo['size'], key='card_corners_' + input_tag(), labels=corner_labels())
    if picked is not None and picked != st.session_state.get('card_box'):
        try:
            cm_per_px(picked)
        except ValueError as error:
            st.warning(note_text(str(error)))
        else:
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
                   key='reused_label', alt=t('head.plate'))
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
    """Compact upload box for the optional side photo, with shooting-angle instructions tucked in a compact tip."""
    with st.container(key='fc_side_drop'):
        st.file_uploader(t('side.upload_label'), type=None, key=side_upload_key(),
                         label_visibility='collapsed')
    st.markdown(theme.side_tip(t('side.guide_title'), t('side.help')), unsafe_allow_html=True)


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


def recognition_card(result, rows, items):
    tag = input_tag()
    st.markdown(theme.card_head(t('head.recognition'), t('recog.grams_label')), unsafe_allow_html=True)
    dishes = dishes_shown(items)
    # The title names the dishes; ingredients without a dish (hand-added foods) are named themselves.
    names = join([dish_name(d) for d in dishes] + [dish_name(i) for i in items if not isinstance(i.get('dish'), dict)])
    if not items:
        st.markdown(f'<div class="fc-dish">{theme.escape(names or t("recog.none"))}</div>', unsafe_allow_html=True)
    manual_ids = {i['detection_id'] for i in st.session_state.get('manual_items', [])}
    for index, (row, item) in enumerate(zip(rows, items), 1):
        left, right = st.columns([3.2, 1.3])
        name = row['name'] + (t('recog.manual_tag') if row['id'] in manual_ids else '')
        left.markdown(theme.item_header(index, name, row_meta(row)), unsafe_allow_html=True)
        if 'kcal_missing' not in row['notes']:  # a weight would change nothing for a dish without calorie data
            rough = row['grams']['mid'] if row['grams'] and row['grams_source'] == 'rough' else None
            with right:
                grams_field(f"grams_{tag}_{row['id']}", rough,
                            hint=t('recog.placeholder_grams') if rough is None else
                            t('recog.placeholder_about', grams=rough),
                            label=f"{name} · {t('recog.grams_label')}",
                            less=t('recog.grams_less', step=STEP_GRAMS), more=t('recog.grams_more', step=STEP_GRAMS))
        if row['id'] in manual_ids:
            if right.button(t('btn.remove'), key=f"manual_remove_{tag}_{row['id']}", width='stretch'):
                st.session_state['manual_items'] = [i for i in st.session_state.get('manual_items', [])
                                                    if i['detection_id'] != row['id']]
                st.rerun()
        else:
            right.checkbox(t('recog.wrong'), key=f"skip_{tag}_{row['id']}")
    _, skipped, _ = current_items(result)
    for item in skipped:
        st.checkbox(t('recog.excluded', label=dish_name(item)), key=f"skip_{tag}_{item['detection_id']}")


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


def summary_card(rows, total, macros):
    """First layer on the result page: full-width total calories, visible-vs-cooking split, and 3 macros."""
    if total is None:
        st.markdown(theme.result_summary(None, None, '', empty_nutrition_reason(rows)), unsafe_allow_html=True)
        return
    rounded = {k: round(macros[k], 1) for k in ('protein', 'carb', 'fat')}
    st.markdown(theme.result_summary(total, rounded, t('nut.weight', grams=counted_grams(rows)),
                                     left_out=left_out_text(rows)), unsafe_allow_html=True)


def picture_data(items, rows, total, macros, size):
    """What result_image draws: the texts and numbers of the result page and, in the pixels of size, the food boxes
    (unless they are switched off) and the outline of the reference card, which the picture hides."""
    boxed = st.session_state.get('show_boxes', True)
    energy, card, nutrients = theme.macro_energy(macros), st.session_state.get('card_box'), macros['nutrients']
    whole = all(row['kcal'] is not None for row in rows)
    seen, cooked = total['visible']['mid'], total['hidden']['mid']

    def dish(number, row, item):
        counted, kcal = row['kcal'] is not None, dish_kcal(row)
        grams = macros_for_grams(row['grams'], row['nutrition']) if counted and row['nutrition'] else {}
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


def nutrition_card(rows, total, macros):
    """Right-column detailed breakdown: per-dish visible-vs-cooking calories and other nutrients."""
    if total is None:
        st.markdown(theme.nutrition_panel(None, None, '', [], empty_nutrition_reason(rows)), unsafe_allow_html=True)
        return
    per_dish = [(r['name'], r['kcal']['mid'] if r['kcal'] else None, r['hidden_kcal']['mid'] if r['hidden_kcal'] else 0)
                for r in rows]
    st.markdown(theme.nutrition_details_panel(total, per_dish, nutrients=macros.get('nutrients')),
                unsafe_allow_html=True)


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
    st.markdown('<div class="fc-divider"></div>' +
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


def side_result(items, rows, side, photo):
    """The side photo with the dishes Gemini found in it, and the grams with and without it."""
    numbered, unseen = [], []
    for index, item in enumerate(items, 1):
        name = dish_name(item)
        seen = side['boxes'].get(item['detection_id'])
        if seen:
            numbered.append({'detection_id': item['detection_id'], 'display_name': name, 'number': index,
                             'bounding_box': dict(zip(('x_min', 'y_min', 'x_max', 'y_max'), seen['food']))})
        else:
            unseen.append(name)
    labelled_photo(photo['shown'], photo['size'], numbered, key='side_labels', alt=t('side.name'))
    why = [(row['name'], note_text(code)) for row in rows for code in row['notes'] if 'side_' in code]
    st.markdown(theme.side_table(rows, why), unsafe_allow_html=True)  # as wide as the card: the names need the room
    if unseen:
        st.caption(t('side.unseen', names=join(unseen)))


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
        data = uploaded.getvalue()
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


def result_footer_expanders(result, total):
    """Collapsible bottom sections on the result page: engineering telemetry and consolidated data/source notes."""
    notes = localized_notes(result.get('notes'))
    with st.container(key='fc_result_foot'):
        with st.expander(t('result.details_title'), icon=':material/info:'):
            lines = [recognition_caption(result)]
            if total is not None:
                lines.append(t('result.details_range', low=total['low'], high=total['high']))
            if notes:
                lines.append(notes)
            lines += side_caption(side_args() or {})
            body = ''.join(f'<div>{theme.escape(line)}</div>' for line in lines)
            st.markdown(f'<div class="fc-detail-list">{body}</div>', unsafe_allow_html=True)
        with st.expander(t('result.source_title'), icon=':material/description:'):
            st.markdown(theme.key_rule(), unsafe_allow_html=True)
            st.caption(t('result.source_body'))


def show_what_changed(result):
    """Scroll to what just changed: the top when a photo was chosen or its result is ready (its total is there), the
    photo when the card or a food is to be marked on it. The browser runs the script only when its text changes, so
    typing grams or switching the language does not move the page."""
    mode = st.session_state.get('plate_mode') if result else None
    place = "document.querySelector('.st-key-fc_plate')?.scrollIntoView()" if mode else (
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
    language_picker()
    for kept in ('gemini_consent', OWN_KEY):  # keep consent and the typed key while their boxes are not drawn
        if kept in st.session_state:
            st.session_state[kept] = st.session_state[kept]
    # On by default, and kept while the switch is hidden (the photo is a box picker then).
    st.session_state['show_boxes'] = st.session_state.get('show_boxes', True)
    key, _ = api_key()
    raw = photo_bytes()
    if raw:
        stage_side_photo()
    result = st.session_state.get('result')
    items, rows, total, macros = [], [], None, {}
    if result:
        items, rows, total, macros = compute(result)
    if not raw:
        st.markdown(theme.header(), unsafe_allow_html=True)
        st.markdown(theme.steps(0), unsafe_allow_html=True)
        upload_stage(key)
        if dev_mode():
            developer_details(None)
        st.markdown(theme.footer(), unsafe_allow_html=True)
        show_what_changed(None)
        load_gemini_early()
        return
    # Photo chosen or result ready: compact header, no 3-step cards, result summary immediately at top.
    st.markdown(theme.header(compact=True), unsafe_allow_html=True)
    if result:
        summary_card(rows, total, macros)
        preview = preview_image(raw)
        if total is not None and 'size' in preview:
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
