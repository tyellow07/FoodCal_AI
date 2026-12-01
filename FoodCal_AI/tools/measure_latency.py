"""Response time for rubric 4c (p95 <= 5 s): the web page's Gemini recognition, or the older local YOLO path.

    .venv/bin/python -B -m tools.measure_latency --predictions work/recognition/predictions.json
    .venv/bin/python -B -m tools.measure_latency --image <photo> --runs 20      # local YOLO weights only

--predictions reads the answers tools.run_gemini_batch saved (the page's engine since 2026-11-20): each answered
photo carries the seconds its Gemini request took (latency_s), so nothing is sent again. That is the request alone,
the wait a user sees after pressing start minus finding the card (about 0.1-0.2 s, docs/rough_volume_estimation_v0.md
section 9); photos that failed or were skipped have no time and are counted apart.

--image times the old upload path (decode -> YOLO Detection -> Retrieval -> portion report) N times. It needs the
local YOLO weights and taxonomy (not in Git); the first call, which loads the model, is reported separately and
excluded from the p95. Prints JSON only; nothing is written.
"""
import argparse
from decimal import Decimal
import json
from pathlib import Path
import time

from src.evaluation.meal_metrics import _median
from src.evaluation.recognition_metrics import PREDICTIONS_SCHEMA
from src.evaluation.usability import latency_p95


def measure(raw, *, runs=20, detector_factory=None, clock=time.perf_counter):
    from src.detection import FoodDetector
    from src.ui.adapter import analyze_upload
    detector = (detector_factory or FoodDetector)()
    timings, statuses = [], []
    for _ in range(runs + 1):
        start = clock()
        result, _ = analyze_upload(raw, enabled=True, detector_factory=lambda: detector)
        timings.append(clock() - start)
        statuses.append(result['status'])
    if any(status == 'blocked' for status in statuses):
        raise ValueError('analysis_blocked: ' + str(result['issues']))
    return {'runs': runs, 'first_call_seconds': round(timings[0], 3),
            'p95_seconds': str(round(latency_p95(timings[1:]), 3)),
            'max_seconds': round(max(timings[1:]), 3)}


def gemini_latency(predictions):
    """p95, median and max seconds of the Gemini requests in a tools.run_gemini_batch predictions file."""
    if not isinstance(predictions, dict) or predictions.get('schema') != PREDICTIONS_SCHEMA or \
            not isinstance(predictions.get('images'), dict):
        raise ValueError('predictions_schema_mismatch')
    seconds, models, untimed = [], {}, 0
    for entry in predictions['images'].values():
        value = entry.get('latency_s') if isinstance(entry, dict) and 'items' in entry else None
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
            seconds.append(Decimal(str(value)))
            models[entry.get('model') or 'unknown'] = models.get(entry.get('model') or 'unknown', 0) + 1
        else:
            untimed += 1  # failed, skipped (no card) or saved without a time
    if not seconds:
        raise ValueError('no_latency_samples')
    return {'engine': 'gemini', 'photos_timed': len(seconds), 'photos_without_time': untimed,
            'p95_seconds': str(latency_p95(seconds)), 'median_seconds': str(_median(seconds)),
            'max_seconds': str(max(seconds)), 'models': dict(sorted(models.items())),
            'p95_within_5_seconds': latency_p95(seconds) <= 5}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--predictions', type=Path, help='predictions JSON from tools.run_gemini_batch')
    source.add_argument('--image', type=Path, help='a local PNG/JPEG/WEBP food photo (YOLO path)')
    parser.add_argument('--runs', type=int, default=20, help='YOLO path only')
    args = parser.parse_args(argv)
    if args.predictions:
        report = gemini_latency(json.loads(args.predictions.read_text(encoding='utf-8')))
    else:
        report = measure(args.image.read_bytes(), runs=args.runs)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
