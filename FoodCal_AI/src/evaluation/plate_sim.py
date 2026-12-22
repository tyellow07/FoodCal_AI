"""Synthetic plates with several dishes that hide each other, photographed from above and from the side.

multi_view_sim.py has one dish at a time and nothing in front of it, which is where a height read up from the dish's
front edge works. Here three to five foods share a plate with a raised rim, and the boxes hold only what the camera
sees (every pixel's ray is followed to the first surface), as Gemini's boxes do. Boxes, card and plate carry
errors; the lens, the plate's depth, the photographer's distance and the turn between the photos vary and are not told
to the methods. This checks geometry only: it says nothing about real boxes or real food (docs/multi_view_volume_v0.md,
section 8).
"""
import math
import random

import numpy as np

from src.evaluation import multi_view_sim as sim
from src.portion.multi_view import front_hidden, multi_view_volume, side_view_geometry
from src.portion.plate_view import plate_views
from src.portion.rough_volume import rough_volume

SIZE = (2048, 1536)
FOCAL_PX = 1530.0
RAYS = (200, 140)
METHODS = ('top', 'card', 'plate')


def _turned(x, y, turn):
    return x * math.cos(turn) - y * math.sin(turn), x * math.sin(turn) + y * math.cos(turn)


def surface(plate, dishes, x, y):
    """(height above the table, dish there or -1) at table points; dishes are (x, y, half width, half depth, height,
    shape power, ...) and stand on the plate's floor."""
    r = np.hypot(x, y)
    slope = plate['floor'] + (plate['rim'] - plate['floor']) * (r - plate['well']) / (plate['radius'] - plate['well'])
    z = np.where(r < plate['well'], plate['floor'], np.where(r < plate['radius'], slope, -9.0))
    owner = np.full(np.shape(x), -1)
    for i, (cx, cy, a, b, height, power, *_) in enumerate(dishes):
        reach = np.minimum(np.sqrt(((x - cx) / a) ** 2 + ((y - cy) / b) ** 2), 1)
        top = np.where(reach < 1, plate['floor'] + height * (1 - reach ** power), -9.0)
        owner, z = np.where(top > z, i, owner), np.maximum(z, top)
    return z, owner


def visible_boxes(plate, dishes, camera, focal, region):
    """The box around what the camera sees of each dish, None when next to nothing; region: the px searched."""
    across, down = np.linspace(region[0], region[2], RAYS[0]), np.linspace(region[1], region[3], RAYS[1])
    u, v = np.meshgrid(across, down)
    ray = [camera['forward'][i] + (u - SIZE[0] / 2) / focal * camera['right'][i] -
           (v - SIZE[1] / 2) / focal * camera['up'][i] for i in range(3)]
    seen = np.full(u.shape, -2)
    for z in np.arange(8.0, plate['floor'] - 0.01, -0.1):
        reach = (z - camera['position'][2]) / ray[2]
        height, owner = surface(plate, dishes, *(camera['position'][i] + reach * ray[i] for i in (0, 1)))
        seen = np.where((seen == -2) & (height >= z) & (reach > 0), owner, seen)
    boxes = []
    for i in range(len(dishes)):
        columns, rows = np.flatnonzero((seen == i).any(0)), np.flatnonzero((seen == i).any(1))
        boxes.append([across[columns[0]], down[rows[0]], across[columns[-1]], down[rows[-1]]]
                     if len(columns) > 3 and len(rows) > 3 else None)
    return boxes


def scene(rng, dishes=None, elevation=None, zoom=1.0, noted=False, box_error=0.01, card_error=(0.02, 1.0),
          rim_error=None):
    """One meal: true volumes and everything both photos show of it, with errors (share of a box's size). zoom: of the
    side photo, taken from as much farther away; noted: whether the camera wrote its lens into that photo. rim_error: of
    the plate's box where it differs from the others: about 0.005 for a rim that plate_rim.py traced."""
    radius, floor = rng.uniform(10.5, 13), rng.uniform(0.5, 0.8)
    plate = {'radius': radius, 'well': 0.72 * radius, 'floor': floor, 'rim': floor + rng.uniform(1.0, 2.0)}
    count, start, foods = dishes or rng.choice((3, 4, 5)), rng.uniform(0, 2 * math.pi), []
    for i in range(count):
        angle = start + 2 * math.pi / count * i + rng.uniform(-0.25, 0.25)
        out, flat = rng.uniform(0.33, 0.5) * radius, rng.random() < 0.3
        foods.append((out * math.cos(angle), out * math.sin(angle), rng.uniform(3.2, 5.2), rng.uniform(3.2, 5.2),
                      rng.uniform(0.8, 2) if flat else rng.uniform(1.8, 5),
                      rng.uniform(3.5, 9) if flat else rng.uniform(1.6, 2.6), 'flat' if flat else 'mound'))
    grid = np.meshgrid(np.linspace(-14, 14, 141), np.linspace(-14, 14, 141))
    height, owner = surface(plate, foods, *grid)
    volumes = [float(((height - floor) * (owner == i)).sum() * 0.04) for i in range(count)]

    def off(box, error=box_error):
        return [v + rng.gauss(0, error) * (box[2 + i % 2] - box[i % 2]) for i, v in enumerate(box)]

    elevation = elevation or rng.uniform(18, 40)
    distance, focal, turn = rng.uniform(26, 45) * zoom, FOCAL_PX * rng.uniform(0.88, 1.15) * zoom, rng.gauss(0, 0.14)
    beside = [(*_turned(d[0], d[1], turn), *d[2:]) for d in foods]  # the photographer does not stand quite the same
    cameras = {'top': (sim.top_camera(rng.uniform(36, 50), (rng.uniform(-2, 2), rng.uniform(-2, 2))), FOCAL_PX, foods),
               'side': (sim.side_camera(elevation, distance, (rng.uniform(-3, 3), rng.uniform(-3, 3), 1.0)), focal,
                        beside)}
    out = {'true_ml': volumes, 'looks': [d[6] for d in foods], 'elevation_deg': elevation, 'plate_cm': 2 * radius}
    size, sim_focal = sim.IMAGE, sim.FOCAL_PX
    try:
        for name, (camera, sim.FOCAL_PX, there) in cameras.items():
            sim.IMAGE = SIZE
            rim = sim.bbox(sim.project(sim._circle(radius, plate['rim'], (0.0, 0.0)), camera))
            above = 7 * focal / distance if name == 'side' else 0
            boxes = visible_boxes(plate, there, camera, sim.FOCAL_PX, [rim[0], rim[1] - above, rim[2], rim[3]])
            out[name] = {'plate': off(rim, box_error if rim_error is None else rim_error), 'size': SIZE,
                         'dishes': {i: off(b) for i, b in enumerate(boxes) if b},
                         'card': sim.measured_card((-(radius + 5.5), rng.uniform(-3, 3)), rng.uniform(-20, 20), camera,
                                                   rng, *card_error)}
    finally:
        sim.IMAGE, sim.FOCAL_PX = size, sim_focal
    out['side']['lens'] = zoom * FOCAL_PX / SIZE[0] if noted else None
    return out


def hidden(boxes):
    """The dishes whose front edge another one hides in the side photo."""
    return [key for key, box in boxes.items() if front_hidden(box, [b for other, b in boxes.items() if other != key])]


def estimates(s):
    """{dish: {method: volume interval or None}}: the top photo alone; with the side photo and a flat card, as far as
    nothing hides the dish; and with the side photo and the plate. Both side methods keep the top photo's estimate for a
    dish they do not measure."""
    behind, out = hidden(s['side']['dishes']), {}
    try:
        views = plate_views(s['top'], {**s['side'], 'hidden': behind})['dishes']
    except ValueError:
        views = {}
    try:
        flat_card = side_view_geometry(s['side']['card'])
    except ValueError:
        flat_card = None
    for key, box in s['side']['dishes'].items():
        if key not in s['top']['dishes']:
            continue
        above, look = s['top']['dishes'][key], s['looks'][key]
        row = {'top': rough_volume('other', above, s['top']['card'], 'plate', look)['volume_ml']}
        for method, geometry in (('card', None if key in behind else flat_card), ('plate', views.get(key))):
            try:
                row[method] = (multi_view_volume('other', above, s['top']['card'], box, geometry, 'plate', None,
                                                 look)['volume_ml'] if geometry else row['top'])
            except ValueError:
                row[method] = row['top']
        out[key] = {**row, 'measured': key in views, 'behind': key in behind}
    return out


def benchmark(scenes=100, seed=7, **conditions):
    """Per method the median and mean error of the middle value, its bias and how often the range holds the true
    volume, over all dishes of random plates, over the heaps alone and over the flat foods alone."""
    rng, rows = random.Random(seed), []
    for _ in range(scenes):
        s = scene(rng, **conditions)
        rows += [(s['true_ml'][key], s['looks'][key], row) for key, row in estimates(s).items()]
    report = {}
    for group, chosen in (('all', rows), *((look, [r for r in rows if r[1] == look]) for look in ('mound', 'flat'))):
        report[group] = {'dishes': len(chosen)}
        for method in METHODS:
            off = np.array([float(row[method]['mid']) / true - 1 for true, _, row in chosen])
            inside = [float(row[method]['low']) <= true <= float(row[method]['high']) for true, _, row in chosen]
            report[group][method] = {'median': float(np.median(abs(off))), 'mean': float(abs(off).mean()),
                                     'bias': float(np.median(off)), 'coverage': sum(inside) / len(inside)}
    return report
