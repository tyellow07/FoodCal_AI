"""Compare single-photo and two-photo (top + side) volume estimates on synthetic camera scenes.

    python -B -m tools.benchmark_multi_view [--scenes 200] [--plates 60] [--seed 7] [--exact]

Each scene is a heap, slab or bowl of known size photographed by a pinhole camera from above and from the side
(src/evaluation/multi_view_sim.py), with Gemini-like box errors and card-finder errors unless --exact. Prints a
Markdown table of the middle value's error (MAPE, median), how often the true volume falls inside the stated range,
and the range's width (high / low); bowls also with the camera read off their own rim. Two more tables, one for heaps
and one for thin foods, have plates of three to five dishes that hide each other (src/evaluation/plate_sim.py), where
the camera is read off the plate instead of a card that lies flat.
Synthetic only: it checks geometry and measurement tolerance, not real foods.
"""
import argparse

from src.evaluation import plate_sim
from src.evaluation.multi_view_sim import benchmark

NAMES = {'heap': '堆狀（白飯）', 'slab': '片狀（雞排、蛋）', 'bowl': '碗裝', 'rim': '碗裝，角度看碗口'}
LOOKS = {'mound': '堆狀', 'flat': '薄'}
METHODS = {'top': '只用俯視照', 'card': '加側面照，角度看平放的卡片', 'plate': '加側面照，角度看盤子'}


def table(scenes, seed, exact):
    noise = {'box_noise': 0.0, 'card_scale_noise': 0.0, 'card_angle_noise_deg': 0.0} if exact else {}
    lines = ['| 形狀 | 單張 MAPE | 加側面照 MAPE | 加側面照中位誤差 | 涵蓋率 單張 → 加側面照 | 範圍寬度（高/低）加側面照 |',
             '| --- | --- | --- | --- | --- | --- |']
    for kind in NAMES:
        rim = kind == 'rim'
        r = benchmark('bowl' if rim else kind, n=scenes, seed=seed, own_rim=rim, **noise)
        single, multi = r['single'], r['multi']
        width = '含 0' if multi['median_width'] == float('inf') else f"{multi['median_width']:.2f}"
        lines.append(f"| {NAMES[kind]} | {single['mape']:.0%} | {multi['mape']:.0%} | {multi['median_ape']:.0%} | "
                     f"{single['coverage']:.0%} → {multi['coverage']:.0%} | {width} |")
        if r['two_photo_failed']:
            lines.append(f"|  | （{r['two_photo_failed']} 個場景量不出來） | | | | |")
    return '\n'.join(lines)


def plate_table(scenes, seed, exact):
    report = plate_sim.benchmark(scenes, seed, **({'box_error': 0.0, 'card_error': (0.0, 0.0)} if exact else {}))
    lines = []
    for look, look_name in LOOKS.items():
        lines += [f"| 方法（{report[look]['dishes']} 道{look_name}的菜，互相遮擋） | 中位誤差 | MAPE | 偏差 | 涵蓋率 |",
                  '| --- | --- | --- | --- | --- |']
        lines += [f"| {name} | {r['median']:.0%} | {r['mean']:.0%} | {r['bias']:+.0%} | {r['coverage']:.0%} |"
                  for name, r in ((name, report[look][key]) for key, name in METHODS.items())]
        lines.append('')
    return '\n'.join(lines[:-1])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--scenes', type=int, default=200)
    parser.add_argument('--plates', type=int, default=60)
    parser.add_argument('--seed', type=int, default=7)
    parser.add_argument('--exact', action='store_true', help='no box or card errors')
    args = parser.parse_args(argv)
    print(table(args.scenes, args.seed, args.exact))
    print('\n' + plate_table(args.plates, args.seed, args.exact))


if __name__ == '__main__':
    main()
