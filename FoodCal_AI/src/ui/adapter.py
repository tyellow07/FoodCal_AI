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
from PIL import Image, UnidentifiedImageError
from PIL.PngImagePlugin import PngImageFile
from PIL.JpegImagePlugin import JpegImageFile
from PIL.WebPImagePlugin import WebPImageFile
from src.detection import FoodDetector, ModelConfigurationError, DetectionInferenceError, InvalidImageError
from src.recipes import RecipeRetriever, InvalidDetectionResultError
from src.pipeline.diagnostic_demo import DEFAULT_FIXTURES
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
DISPLAY_SIDE = 1280  # photos are shown at this long side: sharp on a phone or in half a laptop screen
DISPLAY_JPEG_QUALITY = 85
FILM_LONG_MM = 34.6  # long side of a 4:3 photo whose diagonal is that of 35 mm film, which phones state lenses against
# Decoding and card finding need the most memory; one visitor at a time, so a full class cannot exhaust it.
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


def lens_of(raw):
    """Focal length / long side of a photo as its camera noted it (EXIF), or None. Only this number is read, for
    plate_view.py: people zoom in, and without it the side photo's distance would come out wrong."""
    decoder = _pillow_decoder_for(raw)
    try:
        if decoder is not None:
            with decoder(BytesIO(raw)) as source:
                camera = source.getexif().get_ifd(0x8769)
        else:
            notes = Image.Exif()
            notes.load(pillow_heif.open_heif(BytesIO(raw)).info['exif'])
            camera = notes.get_ifd(0x8769)
        film_mm = float(camera[0xA405])  # FocalLengthIn35mmFilm
    except Exception:  # none there, or damaged: no reason to refuse the photo
        return None
    return film_mm / FILM_LONG_MM if 10 <= film_mm <= 300 else None


def prepare_photo(raw):
    """An upload as the page keeps it, about 0.7 MB instead of 12 MB decoded, so that a class of visitors fits in the
    public site's memory: {'image': normalized JPEG bytes, 'shown': smaller JPEG bytes to display, 'size': (width,
    height) of image, which every box and corner is measured in, 'lens': lens_of}. Errors as in normalize_to_jpeg."""
    jpeg = normalize_to_jpeg(raw)
    with HEAVY_WORK:
        photo = open_photo(jpeg)
        return {'image': jpeg, 'shown': display_jpeg(photo), 'size': photo.size, 'lens': lens_of(raw)}


def decode_upload(raw):
    """Upright RGB JPEG image without metadata, normalized from any supported uploaded image format.

    Every accepted file (JPG, PNG, WebP, HEIC/HEIF, AVIF, BMP, GIF, TIFF, etc.) is converted to JPEG before
    being returned so preview, student-card detection, and AI recognition all judge the same normalized JPEG.
    Errors (ValueError): invalid_upload_size, unsupported_image_signature, image_too_large, invalid_image_content.
    """
    return open_photo(normalize_to_jpeg(raw))


def display_jpeg(image, side=DISPLAY_SIDE):
    """JPEG bytes of a photo at the size it is shown."""
    shown = image.convert('RGB') if image.mode != 'RGB' else image
    if max(shown.size) > side:
        shown = shown.copy()
        shown.thumbnail((side, side), Image.LANCZOS)
    return _jpeg(shown, DISPLAY_JPEG_QUALITY)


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
