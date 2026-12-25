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
from src.evaluation.multi_view_sim import THREE_VIEW_KINDS, benchmark, benchmark_three_view

NAMES = {'heap': '堆狀（白飯）', 'slab': '片狀（雞排、蛋）', 'bowl': '碗裝', 'rim': '碗裝，角度看碗口'}
THREE_VIEW_NAMES = {
    'plate_mound': '平盤堆狀（含微傾與視差）',
    'plate_slab': '平盤片狀（含微傾與視差）',
    'deep_plate': '深盤（凹槽＋上方飯堆）',
    'bowl_round': '圓碗（直立卡＋斜拍）',
    'bowl_flanged': '寬法蘭外賣碗',
    'bowl_noncircular': '橢圓／圓角方碗',
}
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


def three_view_table(scenes, seed, exact):
    noise = {'box_noise': 0.0, 'card_scale_noise': 0.0, 'card_angle_noise_deg': 0.0,
             'parallax_cm': 0.0, 'prof_elev_range': (0.0, 0.0), 'top_card_lift_max_cm': 0.0} if exact else {}
    lines = [f'| 三視角場景（每類 {scenes} 組，共 {scenes * len(THREE_VIEW_KINDS)} 組） | 1-view MAPE | 2-view MAPE | 3-view MAPE | 3-view 中位誤差 | 3-view 偏差 | 3-view 涵蓋率 |',
             '| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    m1_all, m2_all, m3_all = [], [], []
    for idx, kind in enumerate(THREE_VIEW_KINDS):
        r = benchmark_three_view(kind, n=scenes, seed=seed + idx * 17, **noise)
        a, b, c = r['1v'], r['2v'], r['3v']
        m1_all.append(a['mape'])
        m2_all.append(b['mape'])
        m3_all.append(c['mape'])
        fail_note = f" (fail={r['failed']['3v']})" if r['failed']['3v'] else ''
        lines.append(f"| {THREE_VIEW_NAMES[kind]} | {a['mape']:.0%} | {b['mape']:.0%} | {c['mape']:.0%}{fail_note} | "
                     f"{c['median_ape']:.0%} | {c['bias']:+.0%} | {c['coverage']:.0%} |")
    lines.append(f"| **整體平均（{scenes * len(THREE_VIEW_KINDS)} 組）** | **{sum(m1_all)/len(m1_all):.1%}** | "
                 f"**{sum(m2_all)/len(m2_all):.1%}** | **{sum(m3_all)/len(m3_all):.1%}** | — | — | — |")
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--scenes', type=int, default=200)
    parser.add_argument('--plates', type=int, default=60)
    parser.add_argument('--three-view', type=int, default=40, help='scenes per 3-view category (6 categories)')
    parser.add_argument('--seed', type=int, default=7)
    parser.add_argument('--exact', action='store_true', help='no box or card errors')
    args = parser.parse_args(argv)
    print(table(args.scenes, args.seed, args.exact))
    print('\n' + plate_table(args.plates, args.seed, args.exact))
    if args.three_view > 0:
        print('\n' + three_view_table(args.three_view, args.seed, args.exact))


if __name__ == '__main__':
    main()
