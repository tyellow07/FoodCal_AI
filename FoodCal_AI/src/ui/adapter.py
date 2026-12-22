"""Memory-only uploaded-image adapter using the existing detector and retriever."""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
import ctypes
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, UnidentifiedImageError
from PIL.PngImagePlugin import PngImageFile
from PIL.JpegImagePlugin import JpegImageFile
from PIL.WebPImagePlugin import WebPImageFile
from src.detection import FoodDetector, ModelConfigurationError, DetectionInferenceError, InvalidImageError
from src.recipes import RecipeRetriever, InvalidDetectionResultError
from src.pipeline.diagnostic_demo import DEFAULT_FIXTURES, run_demo
from src.portion import diagnostic_photo_energy

try:
    import pillow_heif
except ImportError:
    pillow_heif = None


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
# The public site has 512 MB of memory for all visitors together, and a decoded 12 MP photo takes 48 MB. So every photo
# is shrunk to this long side while it is decoded. On 13 real photos the card finder's scale changed by at most 0.11 %
# against full size, and Gemini gets 1568 px anyway.
MAX_LONG_SIDE = 2048
JPEG_DRAFT_SIDE = 2000  # JPEGs decode straight to 1/2, 1/4 or 1/8 size: 4000-4080 px phone photos to about 2016 px
# Largest photo per format. Only baseline JPEGs decode straight to a reduced size; the others need their full size in
# memory first, 5 bytes per pixel (HEIC, PNG) to 18 (JPEG 2000) as measured on Linux. Each limit keeps that under 260 MB.
MAX_PIXELS = {'JPEG': 100_000_000, 'HEIF': 50_000_000, 'PNG': 50_000_000, 'AVIF': 28_000_000, 'WEBP': 16_000_000,
              'JPEG2000': 14_000_000}
MAX_PIXELS_OTHER = 40_000_000  # GIF, TIFF, BMP and progressive JPEG
# Pillow can open many more, but some of its readers start other programs (EPS runs Ghostscript): photo formats only.
OTHER_FORMATS = ('AVIF', 'GIF', 'BMP', 'TIFF', 'JPEG2000', 'PSD', 'PPM')
NORMALIZED_JPEG_QUALITY = 92
DISPLAY_SIDE = 1280  # photos are drawn and shown at this long side: sharp on a phone or in half a laptop screen
DISPLAY_JPEG_QUALITY = 85
# Decoding, card finding and drawing need the most memory; one visitor at a time, so a full class cannot exhaust it.
HEAVY_WORK = threading.BoundedSemaphore(1)


def _give_memory_back():
    """Linux only: make freed photos leave the process at once.

    Streamlit runs every visitor in a new thread, and glibc keeps freed memory in a separate pool per thread, so the
    process would only ever grow. Two pools, and big blocks mapped on their own, keep it at what is in use.
    """
    if sys.platform != 'linux':
        return
    try:
        mallopt = ctypes.CDLL('libc.so.6').mallopt
        mallopt(-8, 2)  # M_ARENA_MAX
        mallopt(-3, 256 * 1024)  # M_MMAP_THRESHOLD
    except (OSError, AttributeError):  # another C library: nothing to tune
        pass


_give_memory_back()


def _to_rgb_flat(image):
    """Convert any PIL image mode to RGB, compositing transparency onto white instead of black."""
    if image.mode == 'RGB':
        return image
    if image.mode in ('RGBA', 'LA') or (image.mode == 'P' and 'transparency' in image.info):
        rgba = image.convert('RGBA')
        white = Image.new('RGB', rgba.size, (255, 255, 255))
        white.paste(rgba, mask=rgba.getchannel('A'))
        return white
    return image.convert('RGB')


def _fit(image):
    """The image within MAX_LONG_SIDE, as RGB on white. Shrinks before converting: a full-size copy costs 48 MB."""
    if max(image.size) > MAX_LONG_SIDE and image.mode in ('RGB', 'RGBA', 'L', 'LA', 'CMYK', 'YCbCr'):
        image.thumbnail((MAX_LONG_SIDE, MAX_LONG_SIDE), Image.LANCZOS)
    image = _to_rgb_flat(image)
    if max(image.size) > MAX_LONG_SIDE:  # palette and other modes cannot be resampled before conversion
        image.thumbnail((MAX_LONG_SIDE, MAX_LONG_SIDE), Image.LANCZOS)
    return image


def _decode_heif(raw):
    """An iPhone photo (HEIC/HEIF) as an upright RGB image; pillow_heif already applies the stored rotation.

    The decoded pixels are shrunk where they are, without a full-size copy: 24 and 48 MP photos are normal on iPhones.
    """
    heif = pillow_heif.open_heif(BytesIO(raw), convert_hdr_to_8bit=True)
    width, height = heif.size
    if width * height > MAX_PIXELS['HEIF']:
        raise ValueError('image_too_large')
    pixels = np.asarray(heif)
    scale = MAX_LONG_SIDE / max(width, height)
    if scale < 1:
        pixels = cv2.resize(pixels, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    return _to_rgb_flat(Image.fromarray(np.ascontiguousarray(pixels)))


def _pillow_decoder_for(raw):
    """Return a Pillow ImageFile factory matching raw's header without invoking global PIL.Image.open."""
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):
        return PngImageFile
    if raw.startswith(b'\xff\xd8\xff'):
        return JpegImageFile
    if raw.startswith(b'RIFF') and raw[8:12] == b'WEBP':
        return WebPImageFile
    Image.init()
    for name in OTHER_FORMATS:
        factory, accept = Image.OPEN.get(name, (None, None))
        if factory is not None and accept is not None and accept(raw[:64]) is True:  # a string means: cannot read it
            return factory
    return None


def _decode_via_sips(raw):
    """Fallback on macOS: convert exotic formats (RAW/DNG/PDF/etc.) to JPEG bytes via built-in sips."""
    sips = shutil.which('sips')
    if not sips or len(raw) < 12:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix='foodcal_sips_') as tmp:
            src = Path(tmp) / 'input'
            dst = Path(tmp) / 'output.jpg'
            src.write_bytes(raw)
            proc = subprocess.run(
                [sips, '-s', 'format', 'jpeg', '-s', 'formatOptions', str(NORMALIZED_JPEG_QUALITY),
                 str(src), '--out', str(dst)],
                capture_output=True, timeout=15, check=False,
            )
            if proc.returncode == 0 and dst.is_file():
                out = dst.read_bytes()
                if out.startswith(b'\xff\xd8\xff'):
                    return out
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def _decode_raw_image(raw):
    """Decode any supported image bytes to an upright RGB PIL Image, at most MAX_LONG_SIDE on its long side."""
    decoder = _pillow_decoder_for(raw)
    if decoder is not None:
        try:
            with decoder(BytesIO(raw)) as source:
                jpeg = decoder is JpegImageFile
                known = MAX_PIXELS.get(source.format, MAX_PIXELS_OTHER)
                if source.width * source.height > (MAX_PIXELS_OTHER if source.info.get('progressive') else known):
                    raise ValueError('image_too_large')
                if jpeg and max(source.size) > MAX_LONG_SIDE:
                    scale = min(JPEG_DRAFT_SIDE, MAX_LONG_SIDE) / max(source.size)
                    source.draft('RGB', (round(source.width * scale), round(source.height * scale)))
                source.load()
                orientation = source.getexif().get(0x0112, 1)  # read first: shrinking may drop the metadata
                image = _fit(source)
                turn = {2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180,
                        4: Image.Transpose.FLIP_TOP_BOTTOM, 5: Image.Transpose.TRANSPOSE,
                        6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE,
                        8: Image.Transpose.ROTATE_90}.get(orientation)
                return image.transpose(turn) if turn is not None else image.copy()
        except ValueError:
            raise
        except (OSError, SyntaxError) as error:
            raise ValueError('invalid_image_content') from error

    if pillow_heif is not None and pillow_heif.is_supported(raw):
        try:
            return _decode_heif(raw)
        except (OSError, SyntaxError, RuntimeError, EOFError, ValueError) as error:
            if str(error) == 'image_too_large':
                raise
            raise ValueError('invalid_image_content') from error

    converted = _decode_via_sips(raw)
    if converted is not None:
        return _decode_raw_image(converted)

    raise ValueError('unsupported_image_signature')


def normalize_to_jpeg(raw, *, quality=NORMALIZED_JPEG_QUALITY):
    """Convert any uploaded image bytes into clean, upright, metadata-free JPEG bytes.

    Errors (ValueError): invalid_upload_size, unsupported_image_signature, image_too_large, invalid_image_content.
    """
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError('invalid_upload_size')
    with HEAVY_WORK:
        return _jpeg(_decode_raw_image(raw), quality)


def _jpeg(image, quality):
    buffer = BytesIO()
    image.save(buffer, format='JPEG', quality=quality)
    return buffer.getvalue()


def open_photo(jpeg):
    """The decoded photo from normalize_to_jpeg's bytes, which is how the page keeps photos between runs."""
    with JpegImageFile(BytesIO(jpeg)) as normalized:
        normalized.load()
        image = normalized.copy()
    image.format = 'JPEG'
    image.info.clear()  # Do not carry user EXIF or filenames into the display object.
    return image


def prepare_photo(raw, shown_side=None):
    """(normalized JPEG bytes, display JPEG bytes) of an upload; errors as in normalize_to_jpeg."""
    jpeg = normalize_to_jpeg(raw)
    with HEAVY_WORK:
        return jpeg, display_jpeg(open_photo(jpeg), shown_side or DISPLAY_SIDE)


def decode_upload(raw):
    """Upright RGB JPEG image without metadata, normalized from any supported uploaded image format.

    Every accepted file (JPG, PNG, WebP, HEIC/HEIF, AVIF, BMP, GIF, TIFF, etc.) is converted to JPEG before
    being returned so preview, student-card detection, and AI recognition all judge the same normalized JPEG.
    Errors (ValueError): invalid_upload_size, unsupported_image_signature, image_too_large, invalid_image_content.
    """
    return open_photo(normalize_to_jpeg(raw))


def display_jpeg(image, side=DISPLAY_SIDE):
    """JPEG bytes of a picture at the size it is shown; the page keeps them, so a rerun does not encode it again."""
    shown = image.convert('RGB') if image.mode != 'RGB' else image
    if max(shown.size) > side:
        shown = shown.copy()
        shown.thumbnail((side, side), Image.LANCZOS)
    return _jpeg(shown, DISPLAY_JPEG_QUALITY)


def fixture_demo():
    result = run_demo()
    snapshot = result['detection_snapshot']
    image = Image.new('RGB', (snapshot['image']['width'], snapshot['image']['height']), '#f2eee5')
    # Bottom-left, so detection labels drawn at the top never hide this notice.
    ImageDraw.Draw(image).text((15, image.height - 30), 'SYNTHETIC CANVAS - not a food photograph', fill='#453d32',
                               font=ImageFont.load_default(size=18))
    return result, image


def analyze_upload(raw, *, enabled=False, fixture_recipes=False, detector_factory=FoodDetector):
    """No file upload save, CLI audit, GT, parsing or nutrient values; the portion contract only reports gaps."""
    result = {'diagnostic_version': 1, 'mode': 'yolo_upload', 'usage': 'diagnostic/test_only',
              'status': 'blocked', 'detection_kind': 'not_executed',
              'recipe_kind': 'synthetic_fixture' if fixture_recipes else 'unavailable',
              'detection_snapshot': None, 'retrieval_snapshot': None, 'objects': [], 'issues': [],
              'stages': {'detection': {'status': 'not_executed'}, 'retrieval': {'status': 'not_executed'},
                         'parsing': {'status': 'blocked', 'reason': 'trusted_recipe_text_unavailable'},
                         'mapping': {'status': 'blocked', 'reason': 'no_trusted_parsing'},
                         'nutrition': {'status': 'blocked', 'reason': 'nutrition_basis_unresolved'}},
              'photo_portion_grams': None, 'calorie_estimate': {'status': 'unavailable', 'value': None},
              'photo_energy_estimate': None,
              'review': {'status': 'not_requested'}, 'trust': {'nutrition_eligible': False,
                                                            'source_authentication': 'not_performed'}}
    if not enabled:
        result['issues'] = [{'code': 'explicit_start_required', 'message': 'Choose an image and explicitly start inference'}]
        return result, None
    try:
        image = decode_upload(raw)
        # Backend messages stay in memory and are discarded; no private path/error text is exposed.
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            detector = detector_factory()
            detected = detector.detect_food(image)
        retriever = RecipeRetriever(DEFAULT_FIXTURES/'catalog.json' if fixture_recipes else None,
                                    include_test_fixtures=fixture_recipes, classes_path=detector.classes_path)
        retrieved = retriever.retrieve(detected)
        detection, retrieval = deepcopy(detected), deepcopy(retrieved)
        reference = 'memory://upload/' + sha256(raw).hexdigest()
        detection['image']['source'] = retrieval['image']['source'] = reference
        digest = detection['model'].get('sha256')
        detection['model']['checkpoint'] = retrieval['detection_model']['checkpoint'] = 'local://configured-model/' + (digest or 'unverified')
        if retrieval['catalog']['path']:
            retrieval['catalog']['path'] = 'fixture://diagnostic-v0/catalog.json'
        result.update(status='partial' if detection['detections'] else 'no_detections',
                      detection_kind='true_model_detection', detection_snapshot=detection, retrieval_snapshot=retrieval,
                      objects=[{'detection_id': o['detection']['detection_id'], 'detection': o['detection'],
                                'retrieval_status': o['status'], 'reason': o['reason'],
                                'recipe_candidates': [{'recipe': c, 'kind': 'synthetic_fixture', 'status': 'blocked',
                                                       'reason': 'trusted_recipe_text_unavailable',
                                                       'parsing_snapshot': None, 'mapping_snapshot': None}
                                                      for c in o['candidates']]} for o in retrieval['objects']])
        result['stages']['detection'] = {'status': 'executed', 'kind': 'true_model_detection'}
        result['stages']['retrieval'] = {'status': 'executed', 'result_status': retrieval['status']}
        result['photo_energy_estimate'] = diagnostic_photo_energy(detection, classes_path=detector.classes_path)
        return result, image
    except FileNotFoundError:
        code = 'local_model_or_taxonomy_missing'
    except ModelConfigurationError:
        code = 'model_taxonomy_mismatch'
    except (UnidentifiedImageError, Image.DecompressionBombError, ValueError, OSError):
        code = 'invalid_upload_or_configuration'
    except (InvalidImageError, DetectionInferenceError, InvalidDetectionResultError):
        code = 'detection_or_retrieval_failed'
    result['issues'] = [{'code': code, 'message': 'Analysis unavailable; no fallback or invented data'}]
    return result, None


def label_layout(draw, font, size, detections):
    """[(text, (left, top, right, bottom))] per detection; later labels move down instead of covering earlier ones."""
    width_limit, height_limit = size
    placed = []
    for prediction in detections:
        box = prediction['bounding_box']
        label = f"#{prediction['detection_id']} {prediction['class_name']} {prediction['confidence']:.2f}"
        bounds = draw.textbbox((0, 0), label, font=font, anchor='lt')
        width, height = bounds[2] + 8, bounds[3] + 8
        left = max(0, min(box['x_min'], width_limit - width))
        top = max(0, min(box['y_min'] - height, height_limit - height))
        for _ in range(len(placed) + 1):
            hits = [r for _, r in placed if left < r[2] and r[0] < left + width and top < r[3] and r[1] < top + height]
            if not hits:
                break
            top = min(max(r[3] for r in hits), height_limit - height)
        placed.append((label, (left, top, left + width, top + height)))
    return placed


def _rect_box(box):
    """Normalised (x0, y0, x1, y1) box coordinates so Pillow never fails on swapped corners."""
    x0, x1 = sorted((float(box['x_min']), float(box['x_max'])))
    y0, y1 = sorted((float(box['y_min']), float(box['y_max'])))
    return x0, y0, x1, y1


def draw_predictions(image, result, card_box=None, manual_items=None):
    """Draw Detection predictions plus the user's card box and hand-added foods. GT fields are deliberately ignored."""
    canvas = image.copy()
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=max(16, min(32, image.width // 40)))
    snapshot = result.get('detection_snapshot') or {}
    if snapshot.get('image', {}).get('width') != image.width or snapshot.get('image', {}).get('height') != image.height:
        raise ValueError('display_coordinate_mismatch')
    detections = snapshot.get('detections', [])
    for prediction in detections:
        draw.rectangle(_rect_box(prediction['bounding_box']), outline='#e36c25', width=3)
    for label, (left, top, right, bottom) in label_layout(draw, font, image.size, detections):
        draw.rectangle((left, top, right - 1, bottom - 1), fill='#171717')
        draw.text((left + 4, top + 4), label, font=font, anchor='lt', fill='white')
    big = ImageFont.load_default(size=max(16, image.width // 45))  # readable after the page scales the photo down
    for item in manual_items or []:
        box = item['bounding_box']
        draw.rectangle(_rect_box(box), outline='#2b6cb0', width=max(3, image.width // 300))
        left, top = box['x_min'] + 4, box['y_min'] + 4
        x0, y0, x1, y1 = draw.textbbox((left, top), item['detection_id'], font=big, anchor='lt')
        draw.rectangle((x0 - 4, y0 - 4, x1 + 4, y1 + 4), fill='#2b6cb0')
        draw.text((left, top), item['detection_id'], font=big, anchor='lt', fill='white')
    if card_box is not None:
        if isinstance(card_box[0], (list, tuple)):  # detected outline TL, TR, BR, BL
            points = [tuple(p) for p in card_box]
        else:
            x0, y0, x1, y1 = card_box
            points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        draw.line(points + points[:1], fill='#1f9d55', width=max(3, image.width // 300), joint='curve')
        draw.text((points[0][0] + 4, points[0][1] + 4), 'CARD', font=font, anchor='lt', fill='#1f9d55')
    return canvas


# Tried in order; the first one that has every letter of the dish names draws the tags. Chinese fonts first (the
# default page language), then Korean (Hangul) and wide-coverage fonts for Vietnamese letters such as ư, ơ, ạ.
LABEL_FONTS = ('/System/Library/Fonts/STHeiti Medium.ttc', '/System/Library/Fonts/Hiragino Sans GB.ttc',
               '/System/Library/Fonts/AppleSDGothicNeo.ttc', '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
               'C:/Windows/Fonts/msjh.ttc', 'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/malgun.ttf',
               'C:/Windows/Fonts/arial.ttf',
               '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc',
               '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
_GLYPHS = {}  # (font path, character) -> whether that font has a glyph for it
# Low-saturation natural palette harmonized with the UI theme:
# sage green (vegetables), warm wheat (carbs), terracotta (protein), slate blue (fat), muted plum, moss teal.
PILLS = (('#ECF3EE', '#5B8A68'), ('#F9F2E4', '#C2954B'), ('#F7ECE8', '#B86852'),
         ('#EBF0F4', '#668499'), ('#F1ECF4', '#8A7296'), ('#EAF3F1', '#568A84'))


def _glyph(font, char):
    image = Image.new('L', (40, 40))
    ImageDraw.Draw(image).text((4, 4), char, font=font, fill=255)
    return image.tobytes()


def _draws(path, text):
    """True when the font at path has a glyph for every visible character of text, not its "missing" box."""
    chars = {char for char in text if not char.isspace()}
    todo = [char for char in chars if (path, char) not in _GLYPHS]
    if todo:
        font = ImageFont.truetype(path, 24)
        missing = _glyph(font, '\U0010FFFD')  # a private-use code point no font draws
        for char in todo:
            _GLYPHS[(path, char)] = _glyph(font, char) != missing
    return all(_GLYPHS[(path, char)] for char in chars)


def label_font(size, text='中文'):
    """(font, True) for the first font on this computer that draws every character of text, else (font, False).

    Without text it looks for a Chinese font, as the tags always did. With no such font the tags fall back to
    detection IDs, never boxes in place of letters.
    """
    from pathlib import Path
    fallback = None
    for path in LABEL_FONTS:
        if not Path(path).is_file():
            continue
        try:
            font = ImageFont.truetype(path, size)
            if _draws(path, text):
                return font, True
        except OSError:
            continue
        fallback = fallback or font
    return fallback or ImageFont.load_default(size=size), False


def _hex_rgba(color, alpha):
    color = color.lstrip('#')
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4)) + (alpha,)


def _wrap_callout_text(draw, font, text, max_width):
    """Split a long dish name onto at most 2 clean lines that fit within max_width."""
    text = text.strip()
    if not text:
        return ['']
    box = draw.textbbox((0, 0), text, font=font, anchor='lt')
    if box[2] - box[0] <= max_width:
        return [text]
    if ' ' in text:
        words = text.split()
        best = None
        for cut in range(1, len(words)):
            first, second = ' '.join(words[:cut]), ' '.join(words[cut:])
            w1 = draw.textbbox((0, 0), first, font=font, anchor='lt')
            w2 = draw.textbbox((0, 0), second, font=font, anchor='lt')
            widest = max(w1[2] - w1[0], w2[2] - w2[0])
            if best is None or widest < best[0]:
                best = (widest, [first, second])
        if best is not None:
            return best[1]
    mid = (len(text) + 1) // 2
    return [text[:mid], text[mid:]]


def _rounded_mask(size, radius):
    """Anti-aliased rounded-rectangle alpha mask via 2x supersampling."""
    w, h = size
    scale = 2
    mask = Image.new('L', (w * scale, h * scale), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * scale - 1, h * scale - 1), radius=radius * scale, fill=255)
    return mask.resize((w, h), Image.LANCZOS)


def _spread_vertical(entries, top_limit, bottom_limit, gap):
    """Resolve vertical collisions among callout cards on one side while staying near each anchor's y."""
    if not entries:
        return []
    entries = sorted(entries, key=lambda e: e['anchor'][1])
    tops = []
    for entry in entries:
        h = entry['card_h']
        y = max(top_limit, min(entry['anchor'][1] - h / 2, bottom_limit - h))
        if tops:
            prev_bottom = tops[-1][0] + tops[-1][1] + gap
            if y < prev_bottom:
                y = prev_bottom
        tops.append([y, h])
    # Sweep upward if the bottom-most card overflowed bottom_limit.
    overflow = (tops[-1][0] + tops[-1][1]) - bottom_limit
    if overflow > 0:
        tops[-1][0] -= overflow
        for i in range(len(tops) - 2, -1, -1):
            max_top = tops[i + 1][0] - gap - tops[i][1]
            if tops[i][0] > max_top:
                tops[i][0] = max_top
        # If still taller than available height, clamp from top_limit so nothing clips at top.
        if tops[0][0] < top_limit:
            shift = top_limit - tops[0][0]
            for item in tops:
                item[0] += shift
    return [round(t[0]) for t in tops]


def _separate_anchors(anchors, boxes, min_dist):
    """Nudge nearly coincident anchor dots slightly apart within their own boxes."""
    result = [list(pt) for pt in anchors]
    for i in range(len(result)):
        for j in range(i):
            dx = result[i][0] - result[j][0]
            dy = result[i][1] - result[j][1]
            if dx * dx + dy * dy < min_dist * min_dist:
                x0, y0, x1, y1 = boxes[i]
                step = min_dist * (1 if i % 2 else -1)
                result[i][1] = max(y0 + 6, min(y1 - 6, result[i][1] + step))
    return [(float(x), float(y)) for x, y in result]


def tag_layout(draw, font, items, size, line, has_names=True):
    """Compute side-margin callout cards (dish name only) and canvas geometry for food items.

    Returns a list of dicts with keys: item, index, text, lines, side, anchor, rect, color, tint.
    For compatibility with layout checks, each dict has a non-overlapping `rect = (left, top, right, bottom)`
    inside the returned canvas bounds (exposed on the layout via `callout_geometry`).
    """
    return callout_geometry(draw, font, items, size, line, has_names)['cards']


def callout_geometry(draw, font, items, size, line, has_names=True):
    """Compute canvas size, photo offset, and non-overlapping left/right dish-name callout cards."""
    photo_w, photo_h = size
    if not items:
        return {'canvas_size': (photo_w, photo_h), 'photo_pos': (0, 0), 'cards': []}

    # Normalized boxes clamped to the photo and anchor points at box centers.
    boxes, anchors = [], []
    for item in items:
        x0, y0, x1, y1 = _rect_box(item['bounding_box'])
        x0 = max(0.0, min(float(photo_w), x0))
        x1 = max(0.0, min(float(photo_w), x1))
        y0 = max(0.0, min(float(photo_h), y0))
        y1 = max(0.0, min(float(photo_h), y1))
        boxes.append((x0, y0, x1, y1))
        anchors.append(((x0 + x1) / 2.0, (y0 + y1) / 2.0))
    anchors = _separate_anchors(anchors, boxes, max(12.0, min(photo_w, photo_h) * 0.03))

    # Assign each item to left or right margin based on its horizontal center;
    # when 2+ items all land on one side, split cleanly left/right by x so cards stay balanced without crossing lines.
    sides = ['left' if ax < photo_w / 2.0 else 'right' for ax, _ in anchors]
    if len(items) >= 2 and len(set(sides)) == 1:
        order = sorted(range(len(items)), key=lambda idx: anchors[idx][0])
        half = len(items) // 2
        for rank, idx in enumerate(order):
            sides[idx] = 'left' if rank < half else 'right'

    has_left = 'left' in sides
    has_right = 'right' in sides

    # Card sizing proportional to the photo so dish names stay crisp after Streamlit scales the image.
    max_text_w = max(120, round(photo_w * 0.25))
    pad_x = max(16, round(font.size * 0.62))
    pad_y = max(11, round(font.size * 0.44))
    line_gap = max(4, round(font.size * 0.24))
    dot_space = max(14, round(font.size * 0.56))  # small accent dot + gap beside dish name

    entries = []
    for pos, (item, box, anchor, side) in enumerate(zip(items, boxes, anchors, sides), 1):
        num = item.get('number', pos)
        tint, color = PILLS[(num - 1) % len(PILLS)]
        name = (str(item.get('display_name') or '').strip() if has_names else '')
        text = name or str(item.get('detection_id') or '')
        lines = _wrap_callout_text(draw, font, text, max_text_w)
        line_metrics = [draw.textbbox((0, 0), ln, font=font, anchor='lt') for ln in lines]
        text_w = max((m[2] - m[0] for m in line_metrics), default=0)
        line_h = max((m[3] - m[1] for m in line_metrics), default=font.size)
        text_h = line_h * len(lines) + line_gap * (len(lines) - 1)
        content_w = dot_space + text_w
        card_w = content_w + pad_x * 2
        card_h = text_h + pad_y * 2
        entries.append({
            'item': item, 'index': num, 'text': text, 'lines': lines, 'line_metrics': line_metrics,
            'line_h': line_h, 'line_gap': line_gap, 'text_h': text_h, 'content_w': content_w,
            'side': side, 'box': box, 'anchor': anchor, 'color': color, 'tint': tint,
            'card_w': card_w, 'card_h': card_h, 'pad_x': pad_x, 'pad_y': pad_y, 'dot_space': dot_space,
        })

    # Uniform card width per side gives the crisp, aligned look of the reference diagram.
    outer_pad = max(18, round(photo_w * 0.030))
    leader_gap = max(24, round(photo_w * 0.052))
    min_card_w = max(96, round(photo_w * 0.16))
    left_entries = [e for e in entries if e['side'] == 'left']
    right_entries = [e for e in entries if e['side'] == 'right']
    left_card_w = max((e['card_w'] for e in left_entries), default=0)
    right_card_w = max((e['card_w'] for e in right_entries), default=0)
    if has_left:
        left_card_w = max(left_card_w, min_card_w)
    if has_right:
        right_card_w = max(right_card_w, min_card_w)

    left_margin = (outer_pad + left_card_w + leader_gap) if has_left else outer_pad
    right_margin = (outer_pad + right_card_w + leader_gap) if has_right else outer_pad
    vert_pad = max(20, round(photo_h * 0.045))

    card_gap = max(14, round(photo_h * 0.03))
    needed_side_h = max(
        sum(e['card_h'] for e in left_entries) + card_gap * max(0, len(left_entries) - 1),
        sum(e['card_h'] for e in right_entries) + card_gap * max(0, len(right_entries) - 1),
        0,
    )
    canvas_w = photo_w + left_margin + right_margin
    canvas_h = max(photo_h + vert_pad * 2, needed_side_h + vert_pad * 2)
    photo_x = left_margin
    photo_y = (canvas_h - photo_h) // 2

    # Position cards cleanly on each side in canvas coordinates. When a side has 2+ cards, gently bias the top and
    # bottom cards outward so leader lines form clean angled elbows like the reference design.
    for side_entries, card_x, card_w in ((left_entries, outer_pad, left_card_w),
                                         (right_entries, photo_x + photo_w + leader_gap, right_card_w)):
        ordered = sorted(side_entries, key=lambda e: e['anchor'][1])
        shifted = []
        for idx, entry in enumerate(ordered):
            target_y = entry['anchor'][1] + photo_y
            if len(ordered) == 2:
                bias = photo_h * 0.085
                target_y += -bias if idx == 0 else bias
            shifted.append({**entry, 'anchor': (entry['anchor'][0] + photo_x, target_y)})
        tops = _spread_vertical(shifted, vert_pad, canvas_h - vert_pad, card_gap)
        for entry, top in zip(ordered, tops):
            entry['rect'] = (card_x, top, card_x + card_w, top + entry['card_h'])
            entry['canvas_anchor'] = (entry['anchor'][0] + photo_x, entry['anchor'][1] + photo_y)

    return {'canvas_size': (canvas_w, canvas_h), 'photo_pos': (photo_x, photo_y), 'cards': entries}


def _draw_thick_polyline(draw, points, color, width):
    """Polyline with smooth circular joints and rounded caps."""
    if len(points) < 2:
        return
    draw.line(points, fill=color, width=width)
    r = width / 2.0
    for x, y in points:
        draw.ellipse((x - r, y - r, x + r, y + r), fill=color)


def draw_items(image, items, card=None, show_boxes=True):
    """Render recognised foods with muted natural highlights, elbow leader lines, and dish-name-only side callouts.

    Only foods are highlighted and labeled (reference cards are intentionally not boxed or labeled on the display
    image). Outer margin canvas is pure white (#FFFFFF) with a subtle border to separate cleanly from #FAF9F6.
    When show_boxes is False or items is empty, returns the clean photo.
    """
    _ = card  # kept in signature for caller compatibility; card outline is intentionally not drawn on display images
    photo = image.convert('RGB').copy()
    if max(photo.size) > DISPLAY_SIDE:  # the layers below are full pictures: at 12 MP they took 600 MB
        scale = DISPLAY_SIDE / max(photo.size)
        photo.thumbnail((DISPLAY_SIDE, DISPLAY_SIDE), Image.LANCZOS)
        items = [{**item, 'bounding_box': {key: value * scale for key, value in item['bounding_box'].items()}}
                 for item in items]
    photo_w, photo_h = photo.size
    line = max(3, min(photo_w, photo_h) // 170)

    if not show_boxes or not items:
        return photo

    # Subtle translucent tinted region + refined colored outline on the photo so food stays uncluttered.
    photo_rgba = photo.convert('RGBA')
    overlay = Image.new('RGBA', photo.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    region_line = max(2, round(line * 0.75))
    for pos, item in enumerate(items, 1):
        _, color = PILLS[(item.get('number', pos) - 1) % len(PILLS)]
        x0, y0, x1, y1 = _rect_box(item['bounding_box'])
        x0, x1 = max(0.0, min(float(photo_w), x0)), max(0.0, min(float(photo_w), x1))
        y0, y1 = max(0.0, min(float(photo_h), y0)), max(0.0, min(float(photo_h), y1))
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        radius = max(12, min(int(min(x1 - x0, y1 - y0) * 0.28), int(min(x1 - x0, y1 - y0) / 2)))
        odraw.rounded_rectangle((x0, y0, x1, y1), radius=radius, fill=_hex_rgba(color, 28))
        odraw.rounded_rectangle((x0, y0, x1, y1), radius=radius, outline=(255, 255, 255, 130), width=region_line + 2)
        odraw.rounded_rectangle((x0, y0, x1, y1), radius=radius, outline=_hex_rgba(color, 195), width=region_line)
    photo = Image.alpha_composite(photo_rgba, overlay).convert('RGB')

    # Pick a font covering all dish names; size proportional to the photo so side cards stay sharp after scaling.
    font_size = max(18, round(min(photo_w, photo_h) * 0.048))
    names = ''.join(str(item.get('display_name') or '') for item in items)
    font, has_names = label_font(font_size, names) if names else label_font(font_size)

    measure = ImageDraw.Draw(photo)
    layout = callout_geometry(measure, font, items, photo.size, line, has_names)
    canvas_w, canvas_h = layout['canvas_size']
    photo_x, photo_y = layout['photo_pos']
    cards = layout['cards']

    # Pure white (#FFFFFF) outer canvas with a subtle hairline border to separate cleanly from #FAF9F6.
    canvas = Image.new('RGBA', (canvas_w, canvas_h), (255, 255, 255, 255))
    photo_radius = max(12, round(min(photo_w, photo_h) * 0.026))
    frame_pad = max(4, round(min(photo_w, photo_h) * 0.008))
    blur_r = max(8, round(min(photo_w, photo_h) * 0.016))
    shadow_dy = max(3, blur_r // 3)

    # Subtle photo drop shadow.
    shadow = Image.new('RGBA', (canvas_w, canvas_h), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (photo_x - frame_pad, photo_y - frame_pad + shadow_dy,
         photo_x + photo_w + frame_pad, photo_y + photo_h + frame_pad + shadow_dy),
        radius=photo_radius + frame_pad // 2, fill=(43, 45, 42, 26),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(blur_r))
    canvas = Image.alpha_composite(canvas, shadow)

    # Clean white frame + subtle warm border behind the rounded photo.
    frame = Image.new('RGBA', (canvas_w, canvas_h), (0, 0, 0, 0))
    ImageDraw.Draw(frame).rounded_rectangle(
        (photo_x - frame_pad, photo_y - frame_pad, photo_x + photo_w + frame_pad, photo_y + photo_h + frame_pad),
        radius=photo_radius + frame_pad // 2, fill=(255, 255, 255, 255),
        outline=_hex_rgba('#E6E2DA', 255), width=max(1, line // 2),
    )
    canvas = Image.alpha_composite(canvas, frame)

    # Paste rounded meal photo.
    photo_layer = photo.convert('RGBA')
    photo_layer.putalpha(_rounded_mask(photo.size, photo_radius))
    canvas.alpha_composite(photo_layer, (photo_x, photo_y))

    # Draw crisp white-haloed elbow leader lines and anchor dots.
    leader_w = max(3, round(min(photo_w, photo_h) * 0.0052))
    halo_w = leader_w + max(4, round(leader_w * 1.1))
    dot_r = max(6, round(min(photo_w, photo_h) * 0.0115))
    dot_halo = dot_r + max(3, round(dot_r * 0.45))
    min_horiz = max(20, round(photo_w * 0.06))

    draw = ImageDraw.Draw(canvas)
    for entry in cards:
        ax, ay = entry['canvas_anchor']
        left, top, right, bottom = entry['rect']
        ty = (top + bottom) / 2.0
        tx = right if entry['side'] == 'left' else left
        dy = abs(ty - ay)
        if entry['side'] == 'left':
            avail = max(0.0, ax - (tx + min_horiz))
            bx = ax - min(dy, avail)
        else:
            avail = max(0.0, (tx - min_horiz) - ax)
            bx = ax + min(dy, avail)
        pts = [(ax, ay), (bx, ty), (tx, ty)] if abs(bx - ax) > 1 or abs(ty - ay) > 1 else [(ax, ay), (tx, ty)]
        _draw_thick_polyline(draw, pts, (255, 255, 255, 235), halo_w)
        _draw_thick_polyline(draw, pts, _hex_rgba(entry['color'], 255), leader_w)
        draw.ellipse((ax - dot_halo, ay - dot_halo, ax + dot_halo, ay + dot_halo), fill=(255, 255, 255, 255))
        draw.ellipse((ax - dot_r, ay - dot_r, ax + dot_r, ay + dot_r), fill=_hex_rgba(entry['color'], 255))

    # Card drop shadows in one composite pass.
    card_radius = max(10, round(font_size * 0.45))
    card_blur = max(6, round(font_size * 0.32))
    card_shadow_dy = max(3, card_blur // 3)
    card_shadow = Image.new('RGBA', (canvas_w, canvas_h), (0, 0, 0, 0))
    csdraw = ImageDraw.Draw(card_shadow)
    for entry in cards:
        l, t, r, b = entry['rect']
        csdraw.rounded_rectangle((l, t + card_shadow_dy, r, b + card_shadow_dy),
                                 radius=card_radius, fill=(31, 42, 36, 30))
    card_shadow = card_shadow.filter(ImageFilter.GaussianBlur(card_blur))
    canvas = Image.alpha_composite(canvas, card_shadow)

    # Draw floating white dish-name cards (dish name only, plus a small color-matched dot).
    draw = ImageDraw.Draw(canvas)
    border_w = max(1, leader_w // 2)
    accent_r = max(4, round(font_size * 0.16))
    for entry in cards:
        l, t, r, b = entry['rect']
        draw.rounded_rectangle((l, t, r, b), radius=card_radius,
                               fill=(255, 255, 255, 255), outline=_hex_rgba('#E6E2DA', 255), width=border_w)
        # Center the [accent dot + dish name] horizontally inside the card for balanced padding.
        start_x = l + ((r - l) - entry['content_w']) / 2.0
        dot_cx = start_x + accent_r
        dot_cy = (t + b) / 2.0
        draw.ellipse((dot_cx - accent_r, dot_cy - accent_r, dot_cx + accent_r, dot_cy + accent_r),
                     fill=_hex_rgba(entry['color'], 255))
        text_x = start_x + entry['dot_space']
        cur_y = t + (b - t - entry['text_h']) / 2.0
        for ln, metrics in zip(entry['lines'], entry['line_metrics']):
            draw.text((text_x - metrics[0], cur_y - metrics[1]), ln, font=font, anchor='lt',
                      fill=_hex_rgba('#2B2D2A', 255))
            cur_y += entry['line_h'] + entry['line_gap']

    # Subtle outer frame separating the pure-white composite from #FAF9F6 page background.
    outer_border = max(2, leader_w // 2)
    draw.rounded_rectangle(
        (outer_border // 2, outer_border // 2, canvas_w - 1 - outer_border // 2, canvas_h - 1 - outer_border // 2),
        radius=photo_radius, outline=_hex_rgba('#E6E2DA', 255), width=outer_border,
    )
    return canvas.convert('RGB')
