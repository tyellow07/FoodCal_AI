"""The rim of a plate traced in a photo, starting from the rough box that Gemini gives of it.

Gemini's box of a plate was up to 10 % too narrow in real answers, most of all where the photo cuts the plate
off, which is enough to spoil everything plate_view.py works out from it. The rim itself is plain to see: all around it
the colour changes in the same way, from plate to table, while at the edges of the food it changes in any way. So:

1. Rays go out from the middle of the box, and on each the places are marked where the colour changes most.
2. Ellipses are laid through five marks at a time. The changes of colour along each are added up as vectors, so that
   only equal ones count, and the best few ellipses are kept.
3. These are refined on narrower strips around them, and the best one wins if its edge is clear enough.

An ellipse also goes on where the photo, a hand or food hides the rim. Checked on nine real photos of plates and bowls,
two of them from the side (docs/multi_view_volume_v0.md, section 8).
"""
import math

import cv2
import numpy as np

WORK_SIDE = 1024                      # the photo is halved until its long side is at most 1.5 times this
RAYS, ROUNDS, KEPT = 120, 12000, 6    # rays; sets of five marks drawn; how many of the ellipses are refined
WIDE = (0.20, 0.004, 0.012)           # how far from the ellipse to look, between samples, blur: shares of its radius
FINE = ((0.07, 0.002, 0.007), (0.03, 0.001, 0.004))
WEAK = 5.0                            # a change of colour below this many grey levels does not make an edge
ALIKE = 0.85                          # five marks belong together when their changes add up this well, 1: all equal
CLEAR = 0.45                          # how well the changes must add up, 1: all equal. Real rims 0.53-0.86, others 0.2
CIRCLES = (0.0, 0.5, 1.0)             # of a plate cut off by the top photo: the share missing above rather than below
CUT_SHARE = 0.04                      # a box this close to the photo's edge may be cut off by it; Gemini cannot tell
_ANGLES = np.linspace(0, 2 * math.pi, RAYS, endpoint=False)
_CIRCLE = np.stack([np.cos(_ANGLES), np.sin(_ANGLES)])
_ROWS = np.arange(RAYS)
# An ellipse near another one is a wave around it: its size, its shift across and down, its two ways of being oval.
_WAVES = np.stack([np.ones(RAYS), *_CIRCLE, np.cos(2 * _ANGLES), np.sin(2 * _ANGLES)], 1)
_SAME = np.array([1.0, 0, 0, 0, 0])


def _changes(image, ellipse, reach, step, blur):
    """(places along the rays, change of colour there as a share of the ray's strongest, whether the photo shows it)."""
    (centre, matrix), along = ellipse, np.arange(1 - reach, 1 + reach + step / 2, step)
    x, y = ((matrix @ _CIRCLE)[:, :, None] * along + centre[:, None, None]).astype(np.float32)
    height, width = image.shape[:2]
    colours = cv2.remap(image, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    t = np.arange(-int(3 * blur / step), int(3 * blur / step) + 1)
    kernel = t * np.exp(-0.5 * (t * step / blur) ** 2)
    kernel = (2 * kernel / np.abs(kernel).sum()).astype(np.float32)[None]
    change = cv2.filter2D(colours, cv2.CV_32F, kernel, borderType=cv2.BORDER_REPLICATE)
    shown = ((x > 2) & (y > 2) & (x < width - 3) & (y < height - 3)).astype(np.uint8)
    shown = cv2.erode(shown, np.ones((1, len(t)), np.uint8), borderType=cv2.BORDER_REPLICATE) > 0
    change[~shown] = 0
    strongest = np.linalg.norm(change, axis=2).max(1)
    return along, change / np.maximum(strongest, WEAK)[:, None, None], shown


def _marks(along, change):
    """The three strongest edges of each ray: (their places, their strengths, their changes of colour)."""
    strength = np.linalg.norm(change, axis=2)
    peaks = strength * (strength >= np.roll(strength, 1, 1)) * (strength >= np.roll(strength, -1, 1))
    peaks[:, [0, -1]] = 0
    order = np.argsort(-peaks, 1)[:, :3]
    return along[order], np.take_along_axis(peaks, order, 1), change[_ROWS[:, None], order]


def _clearness(waves, along, change, shown):
    """How well the changes of colour along each wave add up, 0 to 1."""
    index = np.round((waves @ _WAVES.T - along[0]) / (along[1] - along[0])).astype(int)
    valid, index = (index >= 0) & (index < len(along)), np.clip(index, 0, len(along) - 1)
    valid &= shown[_ROWS, index]
    total = np.where(valid[:, :, None], change[_ROWS, index], 0).sum(1)
    return np.linalg.norm(total, axis=1) / np.maximum(valid.sum(1), RAYS / 2)


def _settled(wave, marks, blur):
    """The wave drawn to the marks next to it that change colour the way most of them do."""
    places, strengths, colours = marks
    for width in (3, 2, 2, 2):
        off = np.where(strengths > 0.25, np.abs(places - (_WAVES @ wave)[:, None]) / blur, np.inf)
        common = colours[off < width].sum(0)
        off = np.where(colours @ common > 0.2 * np.linalg.norm(common), off, np.inf)
        nearest, off = off.argmin(1), off.min(1)
        weight = np.where(off < 2 * width, strengths[_ROWS, nearest] / (1 + (off / width) ** 2) ** 2, 0)
        pull = _WAVES * weight[:, None]
        wave = np.linalg.solve(pull.T @ _WAVES + np.eye(5) * 1e-4, pull.T @ places[_ROWS, nearest] + _SAME * 1e-4)
    return wave


def _moved(ellipse, wave):
    centre, matrix = ellipse
    points = matrix @ (_CIRCLE * (_WAVES @ wave)) + centre[:, None]
    middle, axes, tilt = cv2.fitEllipse(points.T.astype(np.float32))
    cos, sin = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    turn = np.array([[cos, -sin], [sin, cos]])
    return np.array(middle), turn @ np.diag(np.array(axes) / 2) @ turn.T


def _from_box(box):
    x0, y0, x1, y1 = box
    return np.array([(x0 + x1) / 2, (y0 + y1) / 2]), np.diag([max(x1 - x0, 1) / 2, max(y1 - y0, 1) / 2])


def _candidates(image, start, rng):
    """[(clearness, ellipse)] of the best ellipses near a first guess that are not nearly the same."""
    along, change, shown = _changes(image, start, *WIDE)
    marks = places, strengths, colours = _marks(along, change)
    rays = np.flatnonzero(strengths[:, 0] > 0.5)
    if len(rays) < RAYS / 4:
        return []
    # one mark from each fifth of the rays, mostly the strongest; all five have to change colour in the same way
    picks = rays[((np.arange(5) + rng.random((ROUNDS, 5))) * len(rays) / 5).astype(int)]
    which = rng.choice(3, picks.shape, p=(0.6, 0.25, 0.15))
    alike = np.linalg.norm(colours[picks, which].sum(1), axis=1) > ALIKE * strengths[picks, which].sum(1)
    alike &= (strengths[picks, which] > 0.3).all(1)
    picks, which = picks[alike], which[alike]
    systems = _WAVES[picks]
    solid = np.abs(np.linalg.det(systems)) > 0.05
    if not solid.any():
        return []
    waves = np.linalg.solve(systems[solid], places[picks, which][solid][:, :, None])[:, :, 0]
    waves = waves[(np.abs(waves - _SAME) < WIDE[0]).all(1)]
    clearness, kept = _clearness(waves, along, change, shown), []
    for index in np.argsort(-clearness)[:200]:
        if len(kept) < KEPT and all(np.abs(waves[index] - waves[other]).max() > 0.02 for other in kept):
            kept.append(index)
    return [(clearness[index], _moved(start, _settled(waves[index], marks, WIDE[2]))) for index in kept]


def trace_rim(jpeg, box, from_above=False):
    """The box around the plate's rim, [x0, y0, x1, y1] in px of the photo, going beyond the photo where that cuts the
    plate off; None when no rim is clear enough.

    jpeg: the photo's bytes. box: roughly where the rim is, in px. from_above: the plate looks about round.
    """
    data, scale = np.frombuffer(jpeg, np.uint8), 1
    image = cv2.imdecode(data, cv2.IMREAD_REDUCED_COLOR_2)  # colours in any order will do
    if image is None:
        return None
    if max(image.shape) * 2 <= 1.5 * WORK_SIDE:
        image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    else:
        scale = 2
    height, width = image.shape[:2]
    x0, y0, x1, y1 = box = [v / scale for v in box]
    starts, side = [box], max(x1 - x0, y1 - y0)
    cut = [x0 < CUT_SHARE * width, y0 < CUT_SHARE * height, x1 > (1 - CUT_SHARE) * width, y1 > (1 - CUT_SHARE) * height]
    if from_above and any(cut):
        across, down = side - (x1 - x0), side - (y1 - y0)
        starts += [[x0 - share * across, y0 - share * down, x1 + (1 - share) * across, y1 + (1 - share) * down]
                   for share in CIRCLES]
    rng, best = np.random.default_rng(0), (CLEAR, None)
    for _, ellipse in sorted((c for start in starts for c in _candidates(image, _from_box(start), rng)),
                             key=lambda candidate: -candidate[0])[:KEPT + 2]:
        for reach, step, blur in FINE:
            along, change, shown = _changes(image, ellipse, reach, step, blur)
            wave = _settled(_SAME, _marks(along, change), blur)
            clearness = float(_clearness(wave[None], along, change, shown)[0])
            ellipse = _moved(ellipse, wave)
        if clearness > best[0]:
            best = clearness, ellipse
    if best[1] is None:
        return None
    centre, half = best[1][0] * scale, np.linalg.norm(best[1][1], axis=1) * scale
    return [float(v) for v in (*(centre - half), *(centre + half))]
