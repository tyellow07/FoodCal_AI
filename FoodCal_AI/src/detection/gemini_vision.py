"""Food recognition with Google's Gemini API (free tier), the web page's recognition engine since 2026-11-20.

One request per photo: a downscaled, metadata-free JPEG with the student card painted over (the page finds the
card first), plus instructions; the answer is constrained to a JSON schema in two levels (since 2026-11-26):

- dishes: each dish on the tray, named in every page language (Traditional Chinese, English, Japanese, Korean,
  Indonesian, Vietnamese), with one sentence on its usual recipe (in the page language);
- foods: the visible ingredients, one box each, so every portion is measured from one ingredient's own box. Each
  names its dish, is named with how it is cooked (照燒雞, 白切雞, 滷豆腐, 白飯), and gives a known food key when it
  matches, the container, a box in Gemini's native [ymin, xmin, ymax, xmax] 0-1000 format, a confidence, its
  ingredient keys with shares, the cooking method from the dish's recipe, and a shape. Bowls and cups stay one item:
  their contents are stacked and measured from the bowl.

Only what is visible becomes a food; the recipe explains the cooking method (the hidden oil and sugar) and is never
visual proof. No weights or calories are asked for. Free-text notes come in the page language.

Free-tier terms let Google use submitted content to improve its products, with human review; the page says so
before the user agrees. Keys come from the caller (the visitor's own key typed on the page, else Streamlit
secrets), never from this module or the repo; only a hash of a key is kept, to remember its model order.
"""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from typing import NamedTuple

from PIL import ImageDraw

from src.portion.nutrition_model import COOKING_METHODS, INGREDIENTS
from src.portion.rough_volume import FOOD_TEMPLATES
from .claude_vision import CONFIDENCE, CONTAINERS, GRID, NAME_FIELDS, RecognitionError, items_from_answer, jpeg_bytes
from .ingredient_names import ingredient_key

# Free-tier quotas are per model (2026-11-20, AI Studio): Flash models 5 requests/minute and 20/day each, Flash Lite
# 15/minute and 500/day. On 2026-11-20 the Flash models often answered 503/504 on the free tier while Flash Lite
# answered in seconds, so the models the key can use are listed once and tried Flash Lite first (newest first), then
# Flash; the model that last answered goes first, remembered across restarts in the ignored data/ folder.
MODELS = ('gemini-3.5-flash-lite', 'gemini-3.1-flash-lite')  # used only when the model list cannot be read
STATE_PATH = Path(__file__).resolve().parents[2] / 'data/gemini_state.json'
PER_MODEL_TIMEOUT_MS = 30_000
TOTAL_BUDGET_S = 75
QUOTA_COOLDOWN_S = 60
INVALID_KEY_COOLDOWN_S = 300
_FLASH = re.compile(r'gemini-(\d+(?:\.\d+)?)-flash')
_LITE = re.compile(r'gemini-(\d+(?:\.\d+)?)-flash-lite')
_ORDER_CACHE = {}
_QUOTA_COOLDOWN = {}  # (endpoint cache key, model) -> monotonic time until which a 429 pair is deferred
_KEY_COOLDOWN = {}    # endpoint cache key -> monotonic time until which a rejected key is deferred
# Gemini refuses a schema whose enums branch too much (400 "too much branching for serving"): on 2026-11-26 the
# 226-key ingredient enum broke every request. So ingredient keys are listed in the instructions and checked on
# our side (ingredient_names.py), and every enum left in the schemas stays at most this long (tested).
MAX_ENUM = 64
_LAST_GOOD = {}  # endpoint cache key -> model that answered last time; tried first next time

NAMES = {field: {'type': 'string'} for _, field in NAME_FIELDS}  # name_zh, name_en, ... one per page language

BOX_OR_NONE = {'type': 'array', 'items': {'type': 'integer'}, 'maxItems': 4}  # an empty list: not there
SCHEMA = {
    'type': 'object',
    'properties': {
        'dishes': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {'number': {'type': 'integer'}, **NAMES, 'recipe': {'type': 'string'}},
            'required': ['number', *NAMES, 'recipe']}},
        'foods': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {
                'dish_number': {'type': 'integer'},
                **NAMES,
                'food_key': {'type': 'string', 'enum': sorted(FOOD_TEMPLATES) + ['other']},
                'container': {'type': 'string', 'enum': list(CONTAINERS)},
                'box_2d': {'type': 'array', 'items': {'type': 'integer'}, 'minItems': 4, 'maxItems': 4},
                'confidence': {'type': 'string', 'enum': list(CONFIDENCE)},
                'components': {'type': 'array', 'items': {
                    'type': 'object',
                    'properties': {'ingredient': {'type': 'string'},  # a key from the instructions; see MAX_ENUM
                                   'share_percent': {'type': 'integer'},
                                   'layer': {'type': 'string', 'enum': ['base', 'sauce', 'topping']}},
                    'required': ['ingredient', 'share_percent']}},
                'bowl_structure': {'type': 'string', 'enum': ['layered', 'mixed']},
                'cooking_method': {'type': 'string', 'enum': sorted(COOKING_METHODS)},
                'shape': {'type': 'string', 'enum': ['mound', 'flat', 'whole']},
            },
            'required': ['dish_number', *NAMES, 'food_key', 'container', 'box_2d', 'confidence', 'components',
                         'cooking_method', 'shape']}},
        'notes': {'type': 'string'},
        'plate_box_2d': BOX_OR_NONE,  # last: the foods are written before it, so it cannot change them
    },
    'required': ['dishes', 'foods', 'notes', 'plate_box_2d'],
}

def instructions(notes_language='Traditional Chinese'):
    """The recognition instructions; Gemini writes the recipes and notes in notes_language (the page language)."""
    return f"""You identify the food in one photo of a meal from a Taiwanese university cafeteria, ingredient by
ingredient. Portions are measured from your boxes, so each food box must hold one ingredient.

First list the dishes (dishes), every dish you can see:
- number: 1, 2, 3 ... in the order you list them.
- name_zh: the dish name a Taiwanese cafeteria would use (for example 照燒雞腿飯, 滷肉飯, 炒高麗菜, 番茄炒蛋, 麻婆豆腐,
  白飯). name_en, name_ja, name_ko, name_id, name_vi: the same dish in English, Japanese, Korean, Indonesian and
  Vietnamese, short, as a menu in that language would write it.
- recipe: in {notes_language}, one short sentence on how this dish is usually made: the cooking method and the oil,
  sugar or sauce its recipe usually uses (for example: chicken thigh pan-fried, then glazed with soy sauce, mirin and
  sugar). This is recipe knowledge, not something you see.

Then list the foods (foods), every visible ingredient of those dishes, each with its own box:
- dish_number: the number of the dish it belongs to.
- name_zh: the ingredient named with how it is cooked, the way a menu would say it (for example 白飯, 照燒雞, 白切雞,
  滷豆腐, 荷包蛋, 炒高麗菜, 滷肉燥). name_en, name_ja, name_ko, name_id, name_vi: the same in those languages.
- Split a dish into its ingredients wherever they lie apart or one lies on top of another: the rice and each topping
  of a rice plate, a fried egg on rice, chicken pieces beside the rice, tofu cubes and the sauce around them when you
  can tell them apart. Keep one food when its ingredients are mixed too finely to box apart (fried rice, a stir-fry
  of shredded vegetables, minced pork sauce) and give their shares in components.
- Food in a bowl or a cup (soups, noodle soups, rice bowls, drinks) is one food for the whole bowl or cup: box the
  rim and list what is in it in components with shares. Its contents are stacked, so it is measured from the bowl.
- food_key: one of these keys only when the food is exactly that, otherwise "other":
{chr(10).join(f'  {key}' for key in sorted(FOOD_TEMPLATES))}
  (cooked_rice_region is plain cooked rice, cooked_noodle_region plain noodles, visible_fried_egg a fried egg.)
- container: "bowl" when the food is served in a bowl, "cup" for a drink in a cup, glass or bottle, otherwise "plate".
- box_2d: [ymin, xmin, ymax, xmax] of the tightest box around this food, normalised to 0-{GRID}; for a bowl or a drink,
  box the ENTIRE outer rim all the way around (top, bottom, left and right) as seen from above, not only the food inside.
- confidence: high, medium or low.
- components: estimate the 3D TOTAL WEIGHT composition (percent, summing to about 100) of the whole dish — NOT just
  2D top-surface pixel area! Explicitly account for steamed rice/noodles hidden underneath toppings and translucent
  liquid gravy, curry sauce, donburi sauce or broth soaked into the dish. Usually one key at 100; several only for
  mixed foods and bowls (count the broth of soups, and for saucy/gravy rice bowls such as 燴飯, 滑蛋蓋飯, 丼飯 or 咖哩飯,
  include the absorbed and pooling liquid gravy/sauce share using gravy_sauce or curry_sauce — typically 22-35% of the
  total dish weight, never 5% — instead of inflating solid meat/egg or dry rice shares to fill 100%). For layered rice
  or noodle bowls (燴飯, 蓋飯, 丼飯, 滷肉飯, 雞肉飯, 咖哩飯), toppings like scrambled egg,
  meat slices, braised pork or vegetables form ONLY ONE THIN SURFACE LAYER (~0.8-1.2 cm thick, typically 15-28% of the
  whole bowl's weight combined), while the steamed rice base and soaked sauce underneath make up ~72-85% of the bowl:
  do NOT mistake 2D top-surface area coverage for 3D weight percentage! Also set each component's optional layer to
  "base" (rice/noodles underneath), "sauce" (liquid gravy/broth/curry), or "topping" (surface meat/egg/vegetables).
  For mixed staple dishes (炒飯, 炒麵, 炒米粉, 炒粄條, 義大利麵), estimate realistic visual proportions of the staple
  versus scattered mix-ins rather than defaulting to coarse round splits like 60/20/20: in typical cafeteria stir-fried
  rice or noodles, the rice or noodles make up ~70-85% of the weight, while scattered egg bits, shredded/sliced meat
  and chopped vegetables each take smaller shares (~5-15%) unless visibly loaded with heavy toppings.
  Write each key exactly as listed below; use "other" for anything not listed. For a drink, count the ice
  cubes you can see as ice and the pearls as tapioca_pearls; a shop milk tea is milk_tea unless it is labelled 鮮奶
  (fresh milk). Pick a meat's cut or organ when you can tell it (pork_jowl, beef_brisket, chicken_gizzard); use
  beef_slices only for visibly fatty marbled hotpot/gyudon beef belly, and plain beef for lean beef slices or chunks.
  Likewise pick the fish or seafood when you can tell it (tilapia, saury,
  salmon_sashimi, oyster, crab_stick), otherwise the plain fish, shrimp or squid. Likewise name the vegetable or
  mushroom when you can tell it (cabbage, cauliflower, water_spinach, luffa, king_oyster_mushroom), otherwise
  leafy_vegetable, gourd_vegetable or mushroom; dry seaweed sheets are nori, seaweed in soup is wakame or kelp. A
  condiment you can see on the food (ketchup, soy_paste, shacha_sauce, peanut_powder, white_sesame, fried_shallots) is
  a component with its own small share, usually 1-5%, unless the cooking_method already stands for it (the soy paste of
  blanched_with_oil, the glaze of sweet_sauce). The liquid of a miso soup is miso_soup, never miso_paste. Never
  use scallion_pancake for chopped green onions/scallions (蔥花): those are scallion; scallion_pancake is strictly the
  flatbread (蔥油餅／蔥抓餅). Keys:
{chr(10).join(f'  {key} = {INGREDIENTS[key][0]}' for key in sorted(INGREDIENTS))}
- bowl_structure: for container "bowl", set "layered" when toppings sit as a surface layer on top of rice or noodles
  (燴飯, 蓋飯, 丼飯, 滷肉飯, 雞肉飯, 咖哩飯), and "mixed" when ingredients are evenly mixed or mostly liquid
  (炒飯, 粥, 湯麵, 牛肉麵, 羹湯, 沙拉). For plate/cup items, use "mixed".
- cooking_method: how this ingredient is cooked in its dish's usual recipe (the recipe above), checked against what
  you see (照燒 is sweet_sauce, 白切 is boiled_or_steamed, 滷 is braised; use stir_fried for dry stir-fries, fried rice
  and fried noodles like 炒青菜/炒飯/炒麵, and thickened_gravy for saucy thickened/stewed dishes like 燴飯/滑蛋燴飯/勾芡蓋飯);
  one of the keys below. Plain rice is none. Use boiled_or_steamed only for plain boiled or steamed items with no
  visible drizzled oil or sauce (水煮蛋, 水煮雞胸, 原味清蒸); if steamed fish or blanched greens have hot oil, soy sauce,
  or braised meat sauce poured over them (淋熱油／蒸魚醬油／肉燥的清蒸魚或燙青菜), use blanched_with_oil (or braised when
  heavily sauced).
  For a drink, the sweetness: read it from the cup sticker or label (全糖, 少糖, 半糖, 微糖, 無糖) when you can, use
  drink_sugar_unknown for a shop drink whose sweetness you cannot read, and none for plain milk, black coffee or
  water. Raw fruit is none. A dessert in syrup (豆花, 仙草, 紅豆湯, 刨冰) is sweet_soup; count shaved ice as ice, plus
  its toppings and condensed milk.
{chr(10).join(f'  {key} = {COOKING_METHODS[key][0]}' for key in sorted(COOKING_METHODS))}
- shape: "mound" when the food is piled up into a heap (rice, noodles, heaped vegetables or meat pieces), "flat" when
  it lies in a thin layer (a fried egg, a cutlet, slices laid side by side, a topping spread over rice), "whole" for
  one whole item or a piece still in its peel or rind (a whole banana, apple or orange, a steamed bun, corn on the
  cob, a watermelon wedge), or meat on the bone (a drumstick, chicken wings, spare ribs, pork knuckle), a whole fish,
  or shrimp, crab, clams or mussels still in their shells.

Every food must be visible in the photo. The recipe only explains how a food is cooked; never add a food the photo
does not show (oil, sugar, a sauce soaked in). Do not estimate weights, portions or calories. Ignore plates, trays,
cutlery, hands, the grey painted-over area and other non-food objects. A self-service (自助餐) plate holds separate
dishes that touch each other: list every dish on its own. Boxes may overlap where foods touch or lie on top of each
other, but keep each one tight around its own food. If there is no food, return empty lists. Write all Chinese in
Traditional Chinese characters as used in Taiwan (繁體中文), never Simplified.
- notes: MUST be written strictly in {notes_language} (never in English unless {notes_language} is English); keep it short
  for anything uncertain, or return an empty string "" when nothing is uncertain.
- plate_box_2d: one box for the whole photo, [ymin, xmin, ymax, xmax] of the tightest box around the outer rim of the
  round or oval plate the food lies on, also where food, a hand, cutlery or the grey area covers the rim. An empty list
  when the food is not on such a plate (a lunch box, a tray, only bowls or cups)."""


INSTRUCTIONS = instructions()

BLOCKED = {'SAFETY', 'BLOCKLIST', 'PROHIBITED_CONTENT', 'SPII', 'IMAGE_SAFETY', 'RECITATION', 'LANGUAGE', 'OTHER'}


def mask_card(image, quad):
    """Copy of the photo with the card outline filled grey, so its number never leaves the computer."""
    masked = image.convert('RGB').copy()
    ImageDraw.Draw(masked).polygon([tuple(point) for point in quad], fill=(128, 128, 128))
    return masked


class SealedPhoto(NamedTuple):
    """A photo ready to send: the JPEG bytes and the size its boxes are measured in. A visitor waits 5-30 seconds for
    Gemini, and holding the decoded photo meanwhile takes 24 MB each on a server with 512 MB for everyone."""
    jpeg: bytes
    size: tuple


def seal_photo(image, quad=None):
    """The photo as it goes to Gemini: card painted over when its outline is known, downscaled, no metadata."""
    return SealedPhoto(jpeg_bytes(mask_card(image, quad) if quad else image), image.size)


def _photo_part(photo, types):
    data = photo.jpeg if isinstance(photo, SealedPhoto) else jpeg_bytes(photo)
    return types.Part.from_bytes(data=data, mime_type='image/jpeg')


def gemini_clients(api_key):
    """[(endpoint label, client)] for a Google AI Studio key (Gemini API)."""
    from google import genai
    from google.genai import types
    # One attempt per model: the page moves on to the next model itself instead of waiting on SDK retries.
    options = types.HttpOptions(timeout=PER_MODEL_TIMEOUT_MS, retry_options=types.HttpRetryOptions(attempts=1))
    return [('gemini_api', genai.Client(api_key=api_key, http_options=options))]


@lru_cache(maxsize=1)
def shared_gemini_clients(api_key):
    """gemini_clients for the page's shared key(s): one set for all visitors, as each set takes ~1.5 MB. Accepts a
    single key string or a tuple of backup keys. Never for a key a visitor typed, which must not outlive their visit."""
    if isinstance(api_key, str):
        return gemini_clients(api_key)
    keys = tuple(api_key)
    if len(keys) == 1:
        return gemini_clients(keys[0])
    clients = []
    for index, key in enumerate(keys, 1):
        for endpoint, client in gemini_clients(key):
            clients.append((endpoint if index == 1 else f'{endpoint}_{index}', client))
    return clients


def _thinking(model, types):
    """Short thinking: recognition is perception, and the free tier is slow. Gemini 2.x takes a budget instead."""
    if model.startswith('gemini-2.'):
        return types.ThinkingConfig(thinking_budget=0)
    return types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)


def model_order(names):
    """Generate-capable model names -> Flash Lite models newest first, then Flash models newest first."""
    names = [n.split('/')[-1] for n in names]
    version = lambda name, pattern: float(pattern.fullmatch(name).group(1))
    flash = sorted((n for n in names if _FLASH.fullmatch(n)), key=lambda n: version(n, _FLASH), reverse=True)
    lite = sorted((n for n in names if _LITE.fullmatch(n)), key=lambda n: version(n, _LITE), reverse=True)
    return tuple(lite + flash) or MODELS


def _cache_key(endpoint, client):
    key = getattr(getattr(client, '_api_client', None), 'api_key', None) or repr(client)
    return endpoint, sha256(str(key).encode()).hexdigest()


def _remembered():
    try:
        return json.loads(STATE_PATH.read_text(encoding='utf-8')).get('last_good_model')
    except (OSError, ValueError, AttributeError):
        return None


def _remember(model):
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps({'last_good_model': model}) + '\n', encoding='utf-8')
    except OSError:
        pass  # remembering is a speed-up only


def models_for(endpoint, client):
    """Model order for this client, listed once per key and cached; the last model that answered goes first."""
    cache_key = _cache_key(endpoint, client)
    if cache_key not in _ORDER_CACHE:
        try:
            listed = [m.name for m in client.models.list()
                      if not getattr(m, 'supported_actions', None) or 'generateContent' in m.supported_actions]
        except Exception:  # listing is a convenience; fall back to known names
            listed = []
        _ORDER_CACHE[cache_key] = model_order(listed)
    order, good = _ORDER_CACHE[cache_key], _LAST_GOOD.get(cache_key) or _remembered()
    return (good,) + tuple(m for m in order if m != good) if good in order else order


def _is_network_error(error):
    root = type(error).__module__.split('.')[0]
    return root in ('httpx', 'httpx2', 'httpcore', 'httpcore2') or isinstance(error, (ConnectionError, TimeoutError))


def _parse_json(response):
    """The answer's JSON, after the checks every answer needs (blocked, truncated, not JSON)."""
    feedback = getattr(response, 'prompt_feedback', None)
    if feedback is not None and getattr(feedback, 'block_reason', None):
        raise RecognitionError('gemini_blocked')
    candidates = getattr(response, 'candidates', None) or []
    if not candidates:
        raise RecognitionError('gemini_answer_unreadable')
    reason = getattr(candidates[0].finish_reason, 'name', str(candidates[0].finish_reason or ''))
    if reason == 'MAX_TOKENS':
        raise RecognitionError('gemini_answer_truncated')
    if reason in BLOCKED:
        raise RecognitionError('gemini_blocked')
    try:
        return json.loads(response.text)
    except (TypeError, ValueError):
        raise RecognitionError('gemini_answer_unreadable') from None


def _components_from(food):
    """A food's components with the table's keys: the schema cannot hold those as an enum (see MAX_ENUM).

    When none of them is in the table but the food's own name is (皮蛋, made of 'other'), the food is that ingredient.
    Without any components a known food_key has its usual ones, so the name only counts for the other foods.
    """
    parts = food.get('components')
    parts = [{**part, 'ingredient': ingredient_key(part.get('ingredient'))} for part in parts
             if isinstance(part, dict)] if isinstance(parts, list) else []
    usual = not parts and isinstance(food.get('food_key'), str) and food['food_key'] in FOOD_TEMPLATES
    if not usual and all(part['ingredient'] == 'other' for part in parts):
        for name in (food.get('name_zh'), food.get('name_en')):
            if ingredient_key(name) != 'other':
                return [{'ingredient': ingredient_key(name), 'share_percent': 100}]
    return parts


def _dishes_from(answer):
    """{dish number: {'id': 'D1', 'names': {page language: name}, 'display_name', 'recipe'}} from an answer."""
    dishes = {}
    for dish in answer.get('dishes') if isinstance(answer.get('dishes'), list) else []:
        if not isinstance(dish, dict) or not isinstance(dish.get('number'), int) or dish['number'] in dishes:
            continue
        names = {code: dish[field].strip() for code, field in NAME_FIELDS
                 if isinstance(dish.get(field), str) and dish[field].strip()}
        recipe = dish.get('recipe')
        dishes[dish['number']] = {'id': f"D{dish['number']}", 'names': names,
                                  'display_name': names.get('zh-TW') or names.get('en') or '',
                                  'recipe': recipe.strip() if isinstance(recipe, str) else ''}
    return dishes


def _answer_from(response):
    answer = _parse_json(response)
    if not isinstance(answer, dict) or not isinstance(answer.get('foods'), list):
        raise RecognitionError('gemini_answer_unreadable')
    dishes = _dishes_from(answer)
    foods = []
    for food in answer['foods']:
        box = food.get('box_2d') if isinstance(food, dict) else None
        if not (isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)):
            continue
        y0, x0, y1, x1 = box
        food = {**food, 'components': _components_from(food)}
        dish = dishes.get(food.get('dish_number')) if isinstance(food.get('dish_number'), int) else None
        foods.append({**food, 'box': {'x_min': x0, 'y_min': y0, 'x_max': x1, 'y_max': y1}, 'dish': dish})
    notes = answer.get('notes')
    return {'foods': foods, 'dishes': list(dishes.values()), 'notes': notes.strip() if isinstance(notes, str) else '',
            'plate': answer.get('plate_box_2d')}


def _try_call(endpoint, client, model, contents, instructions, schema, deadline, models_override):
    """Run one (client, model) attempt: ('ok', payload) on success, ('retry'|'dead', error_code) to fall through."""
    from google.genai import errors, types
    if time.perf_counter() > deadline:
        raise RecognitionError('gemini_too_slow')
    started = time.perf_counter()
    config = types.GenerateContentConfig(system_instruction=instructions, response_mime_type='application/json',
                                         response_json_schema=schema, thinking_config=_thinking(model, types))
    cache_key = _cache_key(endpoint, client)
    try:
        response = client.models.generate_content(model=model, contents=contents, config=config)
    except errors.ClientError as error:
        code, text = getattr(error, 'code', None), str(error).lower()
        if code == 404 or 'not found' in text:
            return 'retry', 'gemini_model_unavailable'
        if code == 429 or 'resource_exhausted' in text or 'quota' in text:
            _QUOTA_COOLDOWN[(cache_key, model)] = time.monotonic() + QUOTA_COOLDOWN_S
            return 'retry', 'gemini_quota_exceeded'
        if code in (400, 401, 403) and ('api key' in text or 'api_key' in text or 'permission' in text
                                        or 'unauthenticated' in text or code in (401, 403)):
            _KEY_COOLDOWN[cache_key] = time.monotonic() + INVALID_KEY_COOLDOWN_S
            return 'dead', 'gemini_key_invalid'
        raise RecognitionError('gemini_bad_request') from None
    except errors.ServerError:
        return 'retry', 'gemini_service_error'
    except Exception as error:  # the SDK raises httpx or httpx2 connection errors, depending on its transport
        if _is_network_error(error):
            raise RecognitionError('gemini_network_error') from None
        raise
    latency = time.perf_counter() - started
    _QUOTA_COOLDOWN.pop((cache_key, model), None)
    _KEY_COOLDOWN.pop(cache_key, None)
    if models_override is None:
        _LAST_GOOD[cache_key] = model
        _remember(model)
    return 'ok', (response, model, endpoint, latency)


def _generate(contents, instructions, schema, clients, models=None):
    """(response, model, endpoint, latency) from the first model/key that answers; RecognitionError otherwise.

    Models are tried tier by tier across keys (Flash Lite across all healthy keys before falling back to slower Flash
    models). A missing model, a used-up quota or an overloaded model moves on to the next healthy key/model; a key the
    endpoint refuses is skipped for the rest of the request. Recently rate-limited or rejected pairs are deferred behind
    fresh ones and only retried if every fresh candidate fails.
    """
    last = 'gemini_key_invalid'
    deadline = time.perf_counter() + TOTAL_BUDGET_S
    now = time.monotonic()
    dead, resolved, deferred = set(), {}, []

    def client_models(idx, endpoint, client):
        if idx not in resolved:
            resolved[idx] = tuple(models) if models is not None else tuple(models_for(endpoint, client))
        return resolved[idx]

    tier = 0
    while True:
        any_in_tier = False
        for idx, (endpoint, client) in enumerate(clients):
            if idx in dead:
                continue
            cache_key = _cache_key(endpoint, client)
            if _KEY_COOLDOWN.get(cache_key, 0) > now:
                if tier == 0:
                    deferred.append((idx, endpoint, client, None))
                continue
            model_list = client_models(idx, endpoint, client)
            if tier >= len(model_list):
                continue
            any_in_tier = True
            model = model_list[tier]
            if _QUOTA_COOLDOWN.get((cache_key, model), 0) > now:
                deferred.append((idx, endpoint, client, model))
                continue
            status, payload = _try_call(endpoint, client, model, contents, instructions, schema, deadline, models)
            if status == 'ok':
                return payload
            last = payload
            if status == 'dead':
                dead.add(idx)
        if not any_in_tier:
            break
        tier += 1

    for idx, endpoint, client, model in deferred:
        if idx in dead:
            continue
        for candidate in (model,) if model is not None else client_models(idx, endpoint, client):
            status, payload = _try_call(endpoint, client, candidate, contents, instructions, schema, deadline, models)
            if status == 'ok':
                return payload
            last = payload
            if status == 'dead':
                dead.add(idx)
                break
    raise RecognitionError(last)


def _meta(response, model, endpoint, latency):
    usage = getattr(response, 'usage_metadata', None)
    return {'model': getattr(response, 'model_version', None) or model, 'endpoint': endpoint,
            'usage': {'input_tokens': getattr(usage, 'prompt_token_count', None),
                      'output_tokens': getattr(usage, 'candidates_token_count', None),
                      'thinking_tokens': getattr(usage, 'thoughts_token_count', None)},
            'latency_s': round(latency, 2)}


def recognize_foods_gemini(image, *, clients, models=None, notes_language='Traditional Chinese'):
    """{'items', 'dishes', 'notes', 'plate', 'model', 'endpoint', 'usage', 'latency_s'} for one photo, already
    card-masked: a SealedPhoto, or a PIL image. plate is the box of the plate's rim in px, None without a round one.

    items are the visible ingredients, each with its dish under 'dish' (or None); dishes lists the dishes those items
    belong to, in Gemini's order.
    """
    from google.genai import types
    width, height = image.size
    prompt = (f'List the foods visible in this photo. Write notes strictly in {notes_language} '
              f'(never English unless {notes_language} is English), or leave notes empty.')
    if notes_language == 'Traditional Chinese':
        prompt = '請辨識照片中看得到的食物。notes 欄位請務必只使用台灣繁體中文簡短補充不確定處（絕對不要寫英文），若無需補充請留空字串。'
    contents = [_photo_part(image, types), prompt]
    response, model, endpoint, latency = _generate(contents, instructions(notes_language), SCHEMA, clients, models)
    answer = _answer_from(response)
    items = items_from_answer(answer, width, height, prefix='G')
    used = {item['dish']['id'] for item in items if item.get('dish')}
    return {'items': items, 'dishes': [dish for dish in answer['dishes'] if dish['id'] in used],
            'notes': answer['notes'], 'plate': _pixel_box(answer['plate'], width, height),
            **_meta(response, model, endpoint, latency)}


SIDE_SCHEMA = {
    'type': 'object',
    'properties': {
        'dishes': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {
                'number': {'type': 'integer'},
                'food_box_2d': {'type': 'array', 'items': {'type': 'integer'}, 'minItems': 4, 'maxItems': 4},
                'container_box_2d': BOX_OR_NONE,
                'rim_box_2d': BOX_OR_NONE,
                'rests_on': {'type': 'string', 'enum': ['plate', 'food']},
            },
            'required': ['number', 'food_box_2d', 'container_box_2d', 'rim_box_2d', 'rests_on']}},
        'plate_box_2d': BOX_OR_NONE,
        'notes': {'type': 'string'},
    },
    'required': ['dishes', 'plate_box_2d', 'notes'],
}

def side_instructions(notes_language='Traditional Chinese'):
    """The side photo instructions; Gemini writes its notes in notes_language (the page language)."""
    return f"""You see a second photo of a meal, taken from the side at a low angle to measure how thick each food is. The
foods were already identified in a photo taken from above (each one an ingredient of a dish, or a whole bowl or cup);
the user lists them with their numbers. Below, "dish" means one listed food.

For every listed dish you can see in this side photo, report:
- number: the dish's number from the list.
- food_box_2d: [ymin, xmin, ymax, xmax], normalised to 0-{GRID}, the tightest box around the food itself as seen from
  this angle: from the highest point of the food down to where it meets the plate. For a dish in a bowl or cup, box
  the food you can see inside it (its surface, and any heap rising above the rim).
- container_box_2d: for a dish in a bowl or cup, the box around the whole bowl or cup, from the top of its rim down to
  where it stands on the table; an empty list for dishes on a plate.
- rim_box_2d: for a dish in a bowl or cup, the tightest box around the round rim of its opening only, from the rim's
  leftmost to its rightmost point and from its far edge down to its near edge, also where food covers the rim; an empty
  list for dishes on a plate.
- rests_on: "food" when another listed dish holds this one up: half of it or more lies on top of that dish (meat laid
  over rice), or it is a thin piece that leans on it (a fried egg against a heap of rice). "plate" when it only touches
  its neighbours, and for a bowl or a cup.

Then report once for the whole photo:
- plate_box_2d: the tightest box around the outer rim of the round or oval plate the dishes lie on, from its leftmost to
  its rightmost point and from its far edge down to its near edge, also where food, a hand or the grey area covers the
  rim. Leave out the underside of the plate that shows below the near edge, and cutlery and food that stick out over
  the rim. An empty list when there is no such plate (a lunch box, a tray, only bowls or cups).

Skip listed dishes you cannot see. Report positions only: no sizes, weights or calories. Ignore the grey painted-over
area, cutlery and hands. Write notes strictly in {notes_language} (never English unless {notes_language} is English),
or leave notes empty when nothing is uncertain."""


SIDE_INSTRUCTIONS = side_instructions()


def _pixel_box(box, width, height):
    """Gemini's [ymin, xmin, ymax, xmax] on its grid -> [x0, y0, x1, y1] in px; None for an empty or unusable one."""
    if not (isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)):
        return None
    y0, x0, y1, x1 = (min(GRID, max(0, v)) for v in box)
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    if x1 - x0 < 5 or y1 - y0 < 5:
        return None
    return [round(x0 * width / GRID, 1), round(y0 * height / GRID, 1), round(x1 * width / GRID, 1),
            round(y1 * height / GRID, 1)]


def recognize_side_view(image, dishes, *, clients, models=None, notes_language='Traditional Chinese'):
    """{'boxes': {detection_id: {'food': [x0, y0, x1, y1], 'container': the whole bowl or cup or None, 'rim': the rim of
    its opening or None, 'on_food': whether another dish holds it up}}, 'plate': the box of the plate's rim or None,
    'notes', model meta}.

    image: the side photo, already card-masked. dishes: [(detection_id, name, container)] from the top photo, in
    the page's order; Gemini answers with their numbers (1-based).
    """
    from google.genai import types
    width, height = image.size
    listing = '\n'.join(f'{index:02d} {name} ({container})' for index, (_, name, container) in enumerate(dishes, 1))
    contents = [_photo_part(image, types), 'Dishes from the photo taken from above:\n' + listing]
    response, model, endpoint, latency = _generate(contents, side_instructions(notes_language), SIDE_SCHEMA, clients,
                                                   models)
    answer = _parse_json(response)
    if not isinstance(answer, dict) or not isinstance(answer.get('dishes'), list):
        raise RecognitionError('gemini_answer_unreadable')
    boxes = {}
    for entry in answer['dishes']:
        if not isinstance(entry, dict) or not isinstance(entry.get('number'), int):
            continue
        if not 1 <= entry['number'] <= len(dishes):
            continue
        food = _pixel_box(entry.get('food_box_2d'), width, height)
        if food is None:
            continue
        container, rim = (_pixel_box(entry.get(key), width, height) for key in ('container_box_2d', 'rim_box_2d'))
        boxes[dishes[entry['number'] - 1][0]] = {'food': food, 'container': container, 'rim': rim,
                                                 'on_food': entry.get('rests_on') == 'food'}
    notes = answer.get('notes')
    return {'boxes': boxes, 'plate': _pixel_box(answer.get('plate_box_2d'), width, height),
            'notes': notes.strip() if isinstance(notes, str) else '', **_meta(response, model, endpoint, latency)}


PROFILE_SCHEMA = {
    'type': 'object',
    'properties': {
        'dishes': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {
                'number': {'type': 'integer'},
                'food_box_2d': BOX_OR_NONE,
                'container_box_2d': BOX_OR_NONE,
                'base_box_2d': BOX_OR_NONE,
            },
            'required': ['number', 'food_box_2d', 'container_box_2d', 'base_box_2d']}},
        'notes': {'type': 'string'},
    },
    'required': ['dishes', 'notes'],
}


def profile_instructions(notes_language='Traditional Chinese'):
    """Eye-level vertical profile instructions: measure exact vertical bowl wall, flat base width, and plate peak height."""
    return f"""You see an eye-level horizontal side-profile photo of a meal, taken straight sideways near table height
to measure the exact vertical height of each bowl, cup, or dish (with a standard card standing upright beside it).
The user lists the dishes already identified from above with their numbers.

For every listed dish you can see in this horizontal side-profile photo, report:
- number: the dish's number from the list.
- container_box_2d: for a dish in a bowl or cup, [ymin, xmin, ymax, xmax] normalised to 0-{GRID} of the tightest box
  around the ENTIRE outer silhouette of the bowl or cup, from the very top edge of the rim down to the bottom foot
  resting on the table (exclude cardboard coasters or trays underneath). An empty list for dishes on a flat plate.
- base_box_2d: for a dish in a bowl or cup, the tightest box around ONLY the flat bottom foot/base touching the table
  (so its width gives the bowl's bottom diameter). An empty list for plate dishes or when the base is hidden.
- food_box_2d: for a plate dish, the tightest box around the food from where it rests on the plate up to its highest
  peak. For a bowl or cup, box the visible food ONLY if it rises above the rim (an empty list when all food sits
  inside the bowl below the rim).

Skip listed dishes you cannot see. Report positions only: no sizes, weights or calories. Ignore the grey painted-over
card area, cutlery and hands. Write notes strictly in {notes_language} (never English unless {notes_language} is English),
or leave notes empty when nothing is uncertain."""


PROFILE_INSTRUCTIONS = profile_instructions()


def recognize_profile_view(image, dishes, *, clients, models=None, notes_language='Traditional Chinese'):
    """{'boxes': {detection_id: {'food': box|None, 'container': box|None, 'base': box|None}}, 'notes', model meta}.

    image: the eye-level vertical profile photo, already card-masked. dishes: [(detection_id, name, container)].
    """
    from google.genai import types
    width, height = image.size
    listing = '\n'.join(f'{index:02d} {name} ({container})' for index, (_, name, container) in enumerate(dishes, 1))
    contents = [_photo_part(image, types), 'Dishes from the photo taken from above:\n' + listing]
    response, model, endpoint, latency = _generate(contents, profile_instructions(notes_language), PROFILE_SCHEMA,
                                                   clients, models)
    answer = _parse_json(response)
    if not isinstance(answer, dict) or not isinstance(answer.get('dishes'), list):
        raise RecognitionError('gemini_answer_unreadable')
    boxes = {}
    for entry in answer['dishes']:
        if not isinstance(entry, dict) or not isinstance(entry.get('number'), int):
            continue
        if not 1 <= entry['number'] <= len(dishes):
            continue
        food = _pixel_box(entry.get('food_box_2d'), width, height)
        container = _pixel_box(entry.get('container_box_2d'), width, height)
        base = _pixel_box(entry.get('base_box_2d'), width, height)
        if food is None and container is None:
            continue
        boxes[dishes[entry['number'] - 1][0]] = {'food': food, 'container': container, 'base': base}
    notes = answer.get('notes')
    return {'boxes': boxes, 'notes': notes.strip() if isinstance(notes, str) else '',
            **_meta(response, model, endpoint, latency)}
