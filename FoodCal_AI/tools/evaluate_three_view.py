"""Evaluate FoodCal AI's 3-view (top + oblique + eye-level profile) pipeline on labeled meal sets.

    .venv/bin/python -B -m tools.evaluate_three_view --gt work/three_view_eval/ground_truth.csv --agree

Runs the real production pipeline (prepare_photo -> find_card -> mask_card -> Gemini recognition -> with_rim ->
side_views -> vertical_card_scale -> portion_rows), caching raw Gemini answers under work/three_view_eval/cache/
keyed by (image_sha256, view, prompt_sha256, schema_sha256, dishes_hash). Re-running after local geometry/CV/density
edits reuses the cache deterministically without calling Gemini again.

Photos leave the machine ONLY with --agree and ONLY after the student card is masked. Read-only on ground_truth.csv.
"""
import argparse
import csv
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import time

from src.detection.gemini_vision import (
    PROFILE_SCHEMA, SCHEMA, SIDE_SCHEMA, instructions, profile_instructions,
    recognize_foods_gemini, recognize_profile_view, recognize_side_view,
    seal_photo, shared_gemini_clients, side_instructions,
)
from src.portion.card_locator import find_card, load_card_designs, load_card_features, load_card_reference
from src.portion.multi_view import side_view_geometry, vertical_card_scale
from src.portion.rough_volume import cm_per_px
from src.ui.adapter import open_photo, prepare_photo
from src.ui.explain import dish_name
from src.ui.portions import portion_rows, served_in, side_views, with_rim

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CACHE = ROOT / 'work/three_view_eval/cache'
DEFAULT_REPORT = ROOT / 'work/three_view_eval/reports/latest.json'
NOTES_LANG = 'Traditional Chinese'


def _sha(text):
    return sha256(text.encode('utf-8')).hexdigest()[:16]


def _quad(card):
    if isinstance(card[0], (list, tuple)):
        return card
    x0, y0, x1, y1 = card
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _split_keys(val):
    if val is None:
        return []
    raw = [val] if isinstance(val, str) else list(val) if isinstance(val, (list, tuple)) else [str(val)]
    return [part for item in raw for part in re.split(r'[\s,;]+', str(item or '').strip()) if part]


def load_api_keys(root=ROOT):
    keys = []
    for var in ('GEMINI_API_KEY', 'GEMINI_API_KEYS'):
        keys.extend(_split_keys(os.environ.get(var)))
    secrets = Path(root) / '.streamlit/secrets.toml'
    if not keys and secrets.is_file():
        import tomllib
        data = tomllib.loads(secrets.read_text(encoding='utf-8'))
        for field in ('GEMINI_API_KEY', 'GEMINI_API_KEYS'):
            keys.extend(_split_keys(data.get(field)))
    seen, unique = set(), []
    for k in keys:
        if k not in seen:
            seen.add(k)
            unique.append(k)
    return tuple(unique)


def _cache_path(cache_dir, view, img_sha, prompt_sha, schema_sha, extra_sha=''):
    suffix = f'_{extra_sha}' if extra_sha else ''
    return Path(cache_dir) / f'{view}_{img_sha[:16]}_{prompt_sha}_{schema_sha}{suffix}.json'


def _cached_call(cache_file, fn, *, agree, refresh=False, pause_s=0.0):
    if not refresh and cache_file.is_file():
        return json.loads(cache_file.read_text(encoding='utf-8')), True
    if not agree:
        raise RuntimeError(f'cache_miss_without_agree: {cache_file.name}')
    if pause_s > 0:
        time.sleep(pause_s)
    result = fn()
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_file.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, cache_file)
    return result, False


def _dec(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _dec(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_dec(v) for v in obj]
    return obj


def _resolve_photo(rel_or_abs):
    p = Path(rel_or_abs)
    return p if p.is_absolute() else (ROOT / p)


def _kcal_for_scope(total, gt_scope):
    if not total:
        return None
    if gt_scope == 'visible_only':
        return float(total['visible']['mid'])
    return float(total['mid'])


def evaluate_meal(row, *, ref, designs, clients, cache_dir, agree=False, refresh=False, pause_s=2.0):
    meal_id = row['meal_id']
    gt_kcal = float(row['gt_total_kcal'])
    gt_scope = (row.get('gt_scope') or 'total_label').strip()
    measured_rim = float(row['measured_rim_cm']) if row.get('measured_rim_cm') else None

    top_path = _resolve_photo(row['top_photo'])
    obl_path = _resolve_photo(row['oblique_photo']) if row.get('oblique_photo') else None
    prof_path = _resolve_photo(row['profile_photo']) if row.get('profile_photo') else None

    # 1. Top photo
    top_raw = top_path.read_bytes()
    top_sha = sha256(top_raw).hexdigest()
    top_photo = prepare_photo(top_raw)
    top_img = open_photo(top_photo['image'])
    top_card_found = find_card(top_img, ref, designs, side=False)
    if not top_card_found:
        return {'meal_id': meal_id, 'error': 'top_card_not_found'}
    top_card = top_card_found['quad']
    top_scale = float(cm_per_px(top_card))
    top_cam_c = (top_photo['lens'] * max(top_photo['size']) * top_scale) if top_photo.get('lens') else None

    top_prompt_sha = _sha(instructions(NOTES_LANG))
    top_schema_sha = _sha(json.dumps(SCHEMA, sort_keys=True))
    top_cache = _cache_path(cache_dir, 'top', top_sha, top_prompt_sha, top_schema_sha)
    top_res, top_hit = _cached_call(
        top_cache,
        lambda: recognize_foods_gemini(seal_photo(top_img, _quad(top_card)), clients=clients, notes_language=NOTES_LANG),
        agree=agree, refresh=refresh, pause_s=0.0,
    )
    top_with_rim = {**with_rim(top_res, top_photo, from_above=True), 'size': top_photo['size']}
    items = top_with_rim.get('items', [])
    dishes = [(i['detection_id'], dish_name(i), served_in(i)) for i in items]
    dishes_sha = _sha(json.dumps(dishes, ensure_ascii=False))

    # 2. Oblique photo (optional)
    side_arg = None
    side_diag = {}
    if obl_path and obl_path.is_file() and items:
        obl_raw = obl_path.read_bytes()
        obl_sha = sha256(obl_raw).hexdigest()
        obl_photo = prepare_photo(obl_raw)
        obl_img = open_photo(obl_photo['image'])
        obl_card_found = find_card(obl_img, ref, designs, side=True)
        obl_card = obl_card_found['quad'] if obl_card_found else None
        flat_geom = None
        if obl_card:
            try:
                flat_geom = side_view_geometry(obl_card)
            except ValueError as e:
                side_diag['flat_card_err'] = str(e)
        side_prompt_sha = _sha(side_instructions(NOTES_LANG))
        side_schema_sha = _sha(json.dumps(SIDE_SCHEMA, sort_keys=True))
        side_cache = _cache_path(cache_dir, 'oblique', obl_sha, side_prompt_sha, side_schema_sha, dishes_sha)
        side_res, side_hit = _cached_call(
            side_cache,
            lambda: recognize_side_view(
                seal_photo(obl_img, _quad(obl_card) if obl_card else None),
                dishes, clients=clients, notes_language=NOTES_LANG,
            ),
            agree=agree, refresh=refresh, pause_s=0.0 if top_hit else pause_s,
        )
        side_with_rim = with_rim(side_res, obl_photo, from_above=False)
        views, plate_info = {}, None
        try:
            views, plate_info = side_views(items, top_card, top_with_rim, side_with_rim, obl_photo)
        except ValueError as e:
            side_diag['plate_views_err'] = str(e)
        side_arg = {'geometry': flat_geom, 'boxes': side_with_rim['boxes'], 'views': views, 'plate': plate_info}
        side_diag.update(
            cache_hit=side_hit,
            lens=obl_photo.get('lens'),
            flat_card_elev=round(flat_geom['elevation_deg'], 1) if flat_geom else None,
            plate_traced=bool(side_with_rim.get('traced')),
            plate_info=_dec(plate_info) if plate_info else None,
            boxes=side_with_rim['boxes'],
        )

    # 3. Eye-level vertical profile photo (optional)
    profile_arg = None
    profile_diag = {}
    if prof_path and prof_path.is_file() and items:
        prof_raw = prof_path.read_bytes()
        prof_sha = sha256(prof_raw).hexdigest()
        prof_photo = prepare_photo(prof_raw)
        prof_img = open_photo(prof_photo['image'])
        prof_card_found = find_card(prof_img, ref, designs, side=False)
        if prof_card_found:
            prof_card = prof_card_found['quad']
            prof_geom = vertical_card_scale(prof_card)
            prof_prompt_sha = _sha(profile_instructions(NOTES_LANG))
            prof_schema_sha = _sha(json.dumps(PROFILE_SCHEMA, sort_keys=True))
            prof_cache = _cache_path(cache_dir, 'profile', prof_sha, prof_prompt_sha, prof_schema_sha, dishes_sha)
            prof_res, prof_hit = _cached_call(
                prof_cache,
                lambda: recognize_profile_view(
                    seal_photo(prof_img, _quad(prof_card)),
                    dishes, clients=clients, notes_language=NOTES_LANG,
                ),
                agree=agree, refresh=refresh, pause_s=0.0 if (top_hit and side_diag.get('cache_hit', True)) else pause_s,
            )
            profile_arg = {'geometry': prof_geom, 'boxes': prof_res['boxes'], 'photo': prof_photo, 'card': prof_card}
            prof_cam_d = (prof_photo['lens'] * max(prof_photo['size']) * prof_geom['cm_per_px']) if prof_photo.get('lens') else None
            profile_diag.update(
                cache_hit=prof_hit,
                lens=prof_photo.get('lens'),
                cm_per_px=round(prof_geom['cm_per_px'], 5),
                orientation=prof_geom['orientation'],
                cam_D_cm=round(prof_cam_d, 1) if prof_cam_d else None,
                boxes=prof_res['boxes'],
            )
        else:
            profile_diag['error'] = 'profile_card_not_found'

    # Compare 1-view vs 2-view vs 3-view through exact portion_rows
    top_photo_arg = {**top_photo, 'plate': top_with_rim.get('plate')}
    rows_1v, tot_1v, _ = portion_rows(items, top_card, {}, {}, top_photo=top_photo_arg)
    rows_2v, tot_2v, _ = portion_rows(items, top_card, {}, {}, side=side_arg, top_photo=top_photo_arg)
    rows_3v, tot_3v, _ = portion_rows(items, top_card, {}, {}, side=side_arg, profile=profile_arg, top_photo=top_photo_arg)

    k1 = _kcal_for_scope(tot_1v, gt_scope)
    k2 = _kcal_for_scope(tot_2v, gt_scope)
    k3 = _kcal_for_scope(tot_3v, gt_scope)

    top_plate_box = top_with_rim.get('plate')
    top_plate_cm = None
    if top_plate_box:
        top_plate_cm = round(((top_plate_box[2] - top_plate_box[0]) + (top_plate_box[3] - top_plate_box[1])) / 2 * top_scale, 2)

    dish_summary = []
    for r in rows_3v:
        dish_summary.append({
            'id': r['id'], 'name': r['name'], 'class_name': r['class_name'],
            'method': r['volume_method'], 'shape': r['shape'],
            'single_ml': _dec(r['single_volume_ml']), 'volume_ml': _dec(r['volume_ml']),
            'height_cm': _dec(r['height_cm']), 'grams': _dec(r['grams']),
            'visible_kcal': _dec(r['kcal']), 'hidden_kcal': _dec(r['hidden_kcal']),
            'cooking_method': r['nutrition']['method_key'] if r.get('nutrition') else None,
            'density': float(r['nutrition']['density']) if r.get('nutrition') else None,
            'visible_kcal_per_100g': float(r['nutrition']['visible_kcal_per_100g']) if r.get('nutrition') else None,
            'hidden_kcal_per_100g': _dec(r['nutrition']['hidden_kcal_per_100g']) if r.get('nutrition') else None,
            'parts': r['nutrition']['parts'] if r.get('nutrition') else None,
            'assumptions': _dec(r.get('profile_assumptions')),
            'notes': r['notes'],
        })

    return {
        'meal_id': meal_id,
        'split': row.get('split', 'dev'),
        'gt_scope': gt_scope,
        'gt_kcal': gt_kcal,
        'measured_rim_cm': measured_rim,
        'kcal_1v': k1, 'err_1v': round(k1 - gt_kcal, 1) if k1 is not None else None,
        'kcal_2v': k2, 'err_2v': round(k2 - gt_kcal, 1) if k2 is not None else None,
        'kcal_3v': k3, 'err_3v': round(k3 - gt_kcal, 1) if k3 is not None else None,
        'abs_err_3v': round(abs(k3 - gt_kcal), 1) if k3 is not None else None,
        'within_100': (abs(k3 - gt_kcal) <= 100.0) if k3 is not None else False,
        'total_3v': _dec(tot_3v),
        'top_diag': {
            'cache_hit': top_hit, 'model': top_res.get('model'),
            'cm_per_px': round(top_scale, 5), 'lens': top_photo.get('lens'),
            'cam_C_cm': round(top_cam_c, 1) if top_cam_c else None,
            'plate_traced': bool(top_with_rim.get('traced')),
            'plate_box': top_plate_box, 'plate_cm': top_plate_cm,
        },
        'side_diag': side_diag,
        'profile_diag': profile_diag,
        'dishes_3v': dish_summary,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--gt', type=Path, default=ROOT / 'work/three_view_eval/ground_truth.csv')
    parser.add_argument('--cache', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--out', type=Path, default=DEFAULT_REPORT)
    parser.add_argument('--agree', action='store_true', help='allow masked-card live Gemini API calls on cache miss')
    parser.add_argument('--refresh', action='store_true', help='ignore cache and re-query Gemini')
    parser.add_argument('--pause', type=float, default=2.0)
    args = parser.parse_args(argv)

    with args.gt.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))

    ref_dir = ROOT / 'data/card_reference'
    ref = load_card_reference(ref_dir)
    designs = load_card_designs(ref_dir) or load_card_features(ROOT / 'src/portion/card_features.txt')
    keys = load_api_keys()
    clients = shared_gemini_clients(keys) if (args.agree and keys) else []

    results = []
    for row in rows:
        res = evaluate_meal(row, ref=ref, designs=designs, clients=clients,
                            cache_dir=args.cache, agree=args.agree, refresh=args.refresh, pause_s=args.pause)
        results.append(res)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')

    print('| meal_id | split | gt_kcal | 1-view (err) | 2-view (err) | 3-view (err) | <=100? | top_plate_cm |')
    print('| --- | --- | ---: | ---: | ---: | ---: | :---: | ---: |')
    for r in results:
        if 'error' in r:
            print(f"| {r['meal_id']} | - | - | ERROR: {r['error']} | - | - | NO | - |")
            continue
        ok = 'PASS' if r['within_100'] else 'FAIL'
        print(f"| {r['meal_id']} | {r['split']} | {r['gt_kcal']:.0f} | "
              f"{r['kcal_1v']:.0f} ({r['err_1v']:+.0f}) | "
              f"{r['kcal_2v']:.0f} ({r['err_2v']:+.0f}) | "
              f"{r['kcal_3v']:.0f} ({r['err_3v']:+.0f}) | {ok} | {r['top_diag'].get('plate_cm')} |")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
