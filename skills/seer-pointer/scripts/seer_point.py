# /// script
# dependencies = ["pillow", "numpy"]
# ///
"""Put the Seer mascot on a screenshot and point its hands at targets.

The body goes in free space. Each target gets a hand whose fingertip is on the
target. A drawn arm (flat pink, black outline) connects each hand to the body.
Each arm comes out from under the body with a black shadow and a dither.

The Seer has at least 4 arms. It always gets one hand with a magnifier and one open hand
(palm up), on opposite sides of the body, and a hand with a wand with 1 target. The
magnifier goes to the side where more hands point, when it has room there.
A hand that the Seer does not need to have 4 hands is left out when it has no room.

The body is body_b, which looks to the side where more hands point. It is body_a (front
view, looks down) when no side has more hands and the body is above all its targets.

Usage:
  uv run scripts/seer_point.py --in shot.png --out shot-seer.png --target 810,178 [--target X,Y ...]
      [--keep X0,Y0,X1,Y1 ...] [--seed N] [--body auto|CX,CY] [--body-size PX] [--extras auto|none|open,magnifier,wand]
      [--pad-left PX] [--pad-right PX] [--pad-top PX] [--pad-bottom PX] [--angle DEG ...]
"""

import argparse
import itertools
import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

PARTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'parts')
with open(os.path.join(PARTS, 'manifest.json')) as fh:
    MANIFEST = json.load(fh)

UNIT = 8.0  # px of a part image for each unit of the source art
PINK = np.array([252.0, 29.0, 200.0])
ARM_W = 14 * UNIT  # width of an arm with its outline, in part px (as in the art)
BAND = 4.5 * UNIT  # length of the black shadow where an arm comes out from under the body
BODY_REF_W = 807.0  # width of body_a; one scale for all parts keeps the proportions of the art
BODY_SLOTS = 4
MIN_ARMS = 4
MIN_OUTLINE = 1.4  # px: at a small size the outlines of the art are made thicker, so they stay visible
SLOT_SPACING = 0.21  # distance between two arm roots, in body widths (as in the art)
# Cost of covered UI: the pointing hands, the body, the other hands, the arms (layout), the arms (plan).
# The values are high, so the Seer goes to free space (padding) first and the arms stay off the UI.
UI_COST = (1.2, 4.0, 0.8, 1.5, 2.5)
STEEP_COST = 0.9  # in body widths: an arm that comes straight down into its hand
LAP_COST = 4.0  # in body widths: two hands that point and lie fully on each other
BEND_FREE = 45.0  # degrees: an arm can turn this much at its wrist at no cost
BEND_COST = 2.0  # in body widths: a short arm that comes down to its hand and turns 90 degrees at the wrist
BEND_SHORT, BEND_LONG = 6.5, 8.5  # in arm widths: a shorter arm has the full cost, a longer arm makes a wide bend and has none
BEND_LIMIT = 0.2  # with a sharper turn than this (as a part of 90 degrees), the script adds room behind the hand and tries again
SHARP = 50.0  # degrees: an arm that turns more than this in the last 2.5 arm widths before its wrist gets wide bends
ARM_BEND = (2.4, 2.0, 1.6, 1.3)  # in arm widths: the radius of those wide bends (the widest one that fits)
FOREARM = 1.5  # in arm widths: such an arm runs straight for this length before its wrist
HOOK = 1.15 * math.pi  # a bend that turns more than this is a hook or a loop
HOOK_COST = 3.0  # in body widths for each radian over HOOK: a place of the body from which an arm must make a hook
WIDE_MORE = 10.0  # in arm widths: wide bends are used when they make the arm no longer than this
KINK_COST = (1.5, 3.0)  # in body widths: an arm that still turns over SHARP before its wrist, and for each radian over it
LENS_COST = 3.0  # a magnifier on the side where fewer hands point costs this many body widths
OFF_COST = 2.0  # an arm outside the image counts this many times its length there
LONG_ARM = 3.0  # in body widths: an arm that points and is longer than this gets a warning


def rot(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s], [s, c]])


def unit(v):
    return v / max(np.linalg.norm(v), 1e-6)


class Part:
    """One image of the Seer, with its measured geometry (all in part px)."""

    def __init__(self, name, grow=0):
        self.name = name
        self.img = Image.open(os.path.join(PARTS, name + '.png')).convert('RGBA')
        if grow:
            # Make each black line thicker by 'grow' px on each side.
            px = np.array(self.img)
            dark = (px[..., :3].astype(int).sum(-1) < 150) & (px[..., 3] > 128)
            wide = np.asarray(Image.fromarray((dark * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * grow + 1))) > 0
            px[wide] = (0, 0, 0, 255)
            self.img = Image.fromarray(px)
        self.px = np.asarray(self.img)
        self.alpha = self.px[..., 3] > 128
        man = MANIFEST[name]
        if 'wrist' in man:
            self._measure_wrist(man['wrist'])
        if 'fingertip' in man:
            self._measure_finger()
        ys, xs = np.nonzero(self.alpha[::24, ::24])
        self.cover = np.stack([xs, ys], 1) * 24.0  # points that cover the part

    def _run(self, at, d, perp, delta):
        """Opaque run through the wrist, on a line parallel to the cut and delta px inside the hand."""
        ts = np.arange(-160, 160.01, 0.5)
        q = at - d * delta + perp[None] * ts[:, None]
        xs, ys = q[:, 0].round().astype(int), q[:, 1].round().astype(int)
        ok = (xs >= 0) & (ys >= 0) & (xs < self.alpha.shape[1]) & (ys < self.alpha.shape[0])
        ok[ok] &= self.alpha[ys[ok], xs[ok]]
        mid = len(ts) // 2
        lo = hi = mid
        while lo > 0 and ok[lo - 1]:
            lo -= 1
        while hi < len(ts) - 1 and ok[hi + 1]:
            hi += 1
        dark = self.px[ys[lo:hi + 1], xs[lo:hi + 1], :3].sum(-1) < 200
        return ts[lo], ts[hi], dark

    def _measure_wrist(self, w):
        at, d = np.array(w['at'], float), unit(np.array(w['dir_into_arm'], float))
        perp = np.array([-d[1], d[0]])
        t0, t1, dark = self._run(at, d, perp, 3.0)
        self.wrist = at + perp * (t0 + t1) / 2  # middle of the cut: the arm ends here
        self.wrist_w = t1 - t0  # width with the outline
        self.wrist_dir = d  # from the hand into the arm
        self.wrist_edges = (at + perp * t0, at + perp * t1)
        n = 0
        while n < len(dark) and dark[n]:
            n += 1
        self.outline = n * 0.5

    def _measure_finger(self):
        """Tip and direction of the pointing finger, from the alpha channel."""
        a = self.alpha if self.name.endswith('_left') else self.alpha[:, ::-1]
        cols = np.arange(15, 80)
        mids = np.array([(np.nonzero(a[:, x])[0].min() + np.nonzero(a[:, x])[0].max()) / 2 for x in cols])
        m, b = np.polyfit(cols, mids, 1)
        p = unit(np.array([-1.0, -m]))
        ys, xs = np.nonzero(a[:, :120])
        reach = (np.stack([xs, ys], 1) @ p).max()
        base = np.array([0.0, b])
        tip = base + p * (reach - base @ p - 2.0)  # 2 px inside the outline
        if not self.name.endswith('_left'):
            tip[0], p[0] = a.shape[1] - 1 - tip[0], -p[0]
        self.tip, self.point_dir = tip, p


def place(layer, src, scale, angle, src_anchor, dst_anchor):
    """Draw src on layer: scaled and rotated by angle (radians), with src_anchor (part px) on dst_anchor.

    A pixel center is at a whole number in the two images. The part is drawn k times larger and
    then averaged down. This keeps the exact scale and place (an arm must meet its hand to a part
    of a pixel), and no filter overshoots at the flat cut of a wrist, which would show as a line."""
    k = int(np.clip(round(1 / scale), 2, 6))
    w, h = src.size
    m = rot(angle) * scale  # part px to image px
    corners = (np.array([[0, 0], [w, 0], [0, h], [w, h]], float) - 0.5 - src_anchor) @ m.T + dst_anchor
    x0, y0 = np.maximum(np.floor(corners.min(0)).astype(int) - 1, 0)
    x1, y1 = np.minimum(np.ceil(corners.max(0)).astype(int) + 2, layer.size)
    if x1 <= x0 or y1 <= y0:
        return
    # The fine pixel (u, v) is at the image point (x0 - 0.5 + (u + 0.5) / k, y0 - 0.5 + (v + 0.5) / k).
    inv = np.linalg.inv(m)
    a = inv / k
    c = np.asarray(src_anchor, float) + inv @ (np.array([x0, y0]) - 0.5 - dst_anchor) + 0.5
    fine = src.transform(((x1 - x0) * k, (y1 - y0) * k), Image.AFFINE, (a[0, 0], a[0, 1], c[0], a[1, 0], a[1, 1], c[1]), resample=Image.BILINEAR)
    px = np.asarray(fine, float)
    alpha = px[..., 3:] / 255.0
    pre = np.concatenate([px[..., :3] * alpha, alpha], -1).reshape(y1 - y0, k, x1 - x0, k, 4).mean((1, 3))
    rgba = np.concatenate([pre[..., :3] / np.maximum(pre[..., 3:], 1e-6), pre[..., 3:] * 255.0], -1)
    layer.alpha_composite(Image.fromarray(rgba.round().clip(0, 255).astype(np.uint8), 'RGBA'), (int(x0), int(y0)))


def parse_point(s):
    x, y = s.split(',')
    return np.array([float(x), float(y)])


def pad(img, left, right, top, bottom):
    """Add free space around the image, filled with its most common (background) color."""
    if not (left or right or top or bottom):
        return img
    arr = np.array(img).reshape(-1, 4)
    colors, counts = np.unique(arr, axis=0, return_counts=True)
    bg = tuple(int(c) for c in colors[counts.argmax()])
    out = Image.new('RGBA', (img.width + left + right, img.height + top + bottom), bg)
    out.paste(img, (left, top))
    return out


def ui_mask(img):
    """1 where the screenshot shows UI content, 0 on the page background and on pale row backgrounds."""
    g = np.asarray(img.convert('L'), dtype=float)
    edges = np.zeros_like(g)
    edges[:, 1:] += np.abs(np.diff(g, axis=1))
    edges[1:, :] += np.abs(np.diff(g, axis=0))
    vals, counts = np.unique(g.astype(int), return_counts=True)
    bg = vals[counts.argmax()]
    return ((edges > 12) | (np.abs(g - bg) > 24)).astype(float)


def rect_sum(integral, x0, y0, x1, y1):
    return integral[y1, x1] - integral[y0, x1] - integral[y1, x0] + integral[y0, x0]


def count_crossings(a, b, step=4):
    """Number of places where polylines a and b cross."""
    a, b = a[::step], b[::step]
    p, r = a[:-1, None], (a[1:] - a[:-1])[:, None]
    q, sv = b[None, :-1], (b[1:] - b[:-1])[None]
    cross = r[..., 0] * sv[..., 1] - r[..., 1] * sv[..., 0]
    qp = q - p
    with np.errstate(divide='ignore', invalid='ignore'):
        t = (qp[..., 0] * sv[..., 1] - qp[..., 1] * sv[..., 0]) / cross
        u = (qp[..., 0] * r[..., 1] - qp[..., 1] * r[..., 0]) / cross
    return int(((t >= 0) & (t <= 1) & (u >= 0) & (u <= 1)).sum())


def hose(points, end_tangent, lead):
    """One clamped cubic B-spline (a rubber hose) from the first point to the last point.

    The points between them are handles: they pull the curve, but the curve does not go through
    them. The curve starts toward the first handle and comes into the last point along end_tangent."""
    last = np.asarray(points[-1], float)
    ctrl = np.array([np.asarray(q, float) for q in points[:-1]] + [last - end_tangent * lead, last])
    m, k = len(ctrl), 3
    knots = np.concatenate([np.zeros(k), np.linspace(0, 1, m - k + 1), np.ones(k)])
    u = np.linspace(0, 1, 120 * (len(points) - 1))
    u[-1] = 1 - 1e-9
    basis = ((knots[:-1][None] <= u[:, None]) & (u[:, None] < knots[1:][None])).astype(float)
    for d in range(1, k + 1):
        ld, rd = knots[d:-1] - knots[:-d - 1], knots[d + 1:] - knots[1:-d]
        left = np.where(ld > 0, (u[:, None] - knots[:-d - 1][None]) / np.where(ld > 0, ld, 1), 0) * basis[:, :-1]
        right = np.where(rd > 0, (knots[d + 1:][None] - u[:, None]) / np.where(rd > 0, rd, 1), 0) * basis[:, 1:]
        basis = left + right
    pts = basis @ ctrl
    der = np.gradient(pts, axis=0)
    tang = der / np.maximum(np.linalg.norm(der, axis=1, keepdims=True), 1e-9)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    return pts, tang, np.concatenate([[0], seg.cumsum()])


def ways(p0, h0, p1, h1, r):
    """The shortest way from each start point p0 (direction h0) to p1 (direction h1) that turns no
    tighter than the radius r: an arc, a straight piece, and an arc.

    An arc that turns more than HOOK counts as a much longer way, so a way with no hook wins when
    there is one. Gives back the data of the best way for each start point, as arrays."""
    def perp(v):
        return np.stack([-v[..., 1], v[..., 0]], -1)

    p0, h0, p1, h1 = np.atleast_2d(np.asarray(p0, float)), np.asarray(h0, float), np.asarray(p1, float), np.asarray(h1, float)
    a0, a1 = math.atan2(h0[1], h0[0]), math.atan2(h1[1], h1[0])
    best = None
    for s0, s1 in itertools.product((1, -1), repeat=2):
        c0, c1 = p0 + s0 * r * perp(h0), np.broadcast_to(p1 + s1 * r * perp(h1), p0.shape)
        gap = np.linalg.norm(c1 - c0, axis=1)
        e = (c1 - c0) / np.maximum(gap, 1e-9)[:, None]
        run = gap if s0 == s1 else np.sqrt(np.maximum(gap * gap - 4 * r * r, 0))
        t = e if s0 == s1 else (run[:, None] * e + 2 * s0 * r * perp(e)) / np.maximum(gap, 1e-9)[:, None]
        at = np.arctan2(t[:, 1], t[:, 0])
        f0, f1 = (s0 * (at - a0)) % math.tau, (s1 * (a1 - at)) % math.tau
        f0, f1 = np.where(f0 > math.tau - 1e-6, 0, f0), np.where(f1 > math.tau - 1e-6, 0, f1)
        over = np.maximum(np.maximum(f0, f1) - HOOK, 0)
        cost = np.where((gap > 1e-6) if s0 == s1 else (gap >= 2 * r), r * (f0 + f1) + run + over * r * 8, np.inf)
        new = dict(cost=cost, over=over, f0=f0, f1=f1, s0=np.full(len(p0), float(s0)), s1=np.full(len(p0), float(s1)), c0=c0, c1=c1, at=at, t=t)
        if best is None:
            best = new
        else:
            m = cost < best['cost']
            best = {k: np.where(m if v.ndim == 1 else m[:, None], new[k], v) for k, v in best.items()}
    return best


def bends(p0, h0, p1, h1, r, step):
    """One way of ways(), as points: its cost, how much it is a hook (radians over HOOK), and the
    points of the arc, the straight piece, and the arc."""
    w = {k: v[0] for k, v in ways(p0, h0, p1, h1, r).items()}
    perp_t = np.array([-w['t'][1], w['t'][0]])

    def arc(c, sense, start, sweep):
        a = start + sense * np.linspace(0, sweep, max(2, int(r * sweep / step) + 1))
        return c + sense * r * np.stack([np.sin(a), -np.cos(a)], 1)

    line = np.stack([w['c0'] - w['s0'] * r * perp_t, w['c1'] - w['s1'] * r * perp_t])
    return w['cost'], w['over'], (arc(w['c0'], w['s0'], math.atan2(h0[1], h0[0]), w['f0']), line, arc(w['c1'], w['s1'], w['at'], w['f1']))


def soften(pts, sigma, step):
    """Sample a line of points at even steps and round it a little, so each bend starts and ends softly.
    The two ends must be straight: they stay where they are."""
    pts = pts[np.concatenate([[True], np.linalg.norm(np.diff(pts, axis=0), axis=1) > 1e-6])]
    s = np.concatenate([[0], np.linalg.norm(np.diff(pts, axis=0), axis=1).cumsum()])
    t = np.linspace(0, s[-1], max(8, int(s[-1] / step) + 1))
    p = np.stack([np.interp(t, s, pts[:, 0]), np.interp(t, s, pts[:, 1])], 1)
    h = t[1] - t[0]
    k = max(1, int(3 * sigma / h))
    ker = np.exp(-0.5 * (np.arange(-k, k + 1) * h / sigma) ** 2)
    ker /= ker.sum()
    ext = np.concatenate([p[0] - unit(p[1] - p[0]) * h * np.arange(k, 0, -1)[:, None], p,
                          p[-1] + unit(p[-1] - p[-2]) * h * np.arange(1, k + 1)[:, None]])
    p = np.stack([np.convolve(ext[:, 0], ker, 'valid'), np.convolve(ext[:, 1], ker, 'valid')], 1)
    der = np.gradient(p, axis=0)
    return p, der / np.maximum(np.linalg.norm(der, axis=1, keepdims=True), 1e-9), np.concatenate([[0], np.linalg.norm(np.diff(p, axis=0), axis=1).cumsum()])


def draw_arm(layer, pts, tang, arclen, w0, w1, outline, band_at, shadow, white, white_at):
    """Draw one arm along the sampled curve: black outline, pink fill, shadow band and dither at
    the root, and (when white_at is set) a patch of white dither.

    w0 is the width at the root, w1 the width at the wrist. The end is cut flat, so it joins the
    cut edge of the hand. band_at is the arc length where the black shadow ends. shadow and white
    are the dither textures (alpha arrays at the output scale)."""
    keep = np.concatenate([[True], np.diff(arclen) > 1e-9])
    pts, tang, arclen = pts[keep], tang[keep], arclen[keep]
    s = np.arange(0, arclen[-1], 0.75)
    pts = np.stack([np.interp(s, arclen, pts[:, 0]), np.interp(s, arclen, pts[:, 1])], 1)
    tang = np.stack([np.interp(s, arclen, tang[:, 0]), np.interp(s, arclen, tang[:, 1])], 1)
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-9)
    total = s[-1]
    norm = np.stack([-tang[:, 1], tang[:, 0]], 1)
    wmax = max(w0, w1)
    x0, y0 = np.floor(pts.min(0) - wmax).astype(int)
    x1, y1 = np.ceil(pts.max(0) + wmax).astype(int)
    x0, y0 = max(x0, 0), max(y0, 0)
    x1, y1 = min(x1, layer.width - 1), min(y1, layer.height - 1)
    if x1 <= x0 or y1 <= y0:
        return
    ys, xs = np.mgrid[y0:y1 + 1, x0:x1 + 1]
    p = np.stack([xs.ravel(), ys.ravel()], 1).astype(float)
    best_d = np.full(len(p), np.inf)
    best_i = np.zeros(len(p), dtype=int)
    for start in range(0, len(pts), 64):
        chunk = pts[start:start + 64]
        d = ((p[:, None, :] - chunk[None, :, :]) ** 2).sum(-1)
        i = d.argmin(1)
        dv = d[np.arange(len(p)), i]
        better = dv < best_d
        best_d[better] = dv[better]
        best_i[better] = i[better] + start
    near = best_d < (wmax / 2 + 2) ** 2
    p, best_d, best_i = p[near], best_d[near], best_i[near]
    idx = (ys.ravel()[near], xs.ravel()[near])
    rel = p - pts[best_i]
    dist = np.sqrt(best_d)  # distance to the curve gives the edge, so tight bends stay solid
    across = np.sign((rel * norm[best_i]).sum(1)) * dist
    along = (rel * tang[best_i]).sum(1)
    pos = s[best_i] + along  # arc length of each pixel
    # The width changes to the width of the wrist over the last part of the arm.
    taper = min(w0 * 3, total * 0.6)
    f = np.clip((pos - (total - taper)) / max(taper, 1e-6), 0, 1)
    half = (w0 + (w1 - w0) * f * f * (3 - 2 * f)) / 2
    a_out = np.clip(half - dist + 0.5, 0, 1)
    a_in = np.clip(half - outline - dist + 0.5, 0, 1)
    # Flat cut at the wrist (a little under the hand, so no seam shows), not a round cap.
    a_out *= np.clip(total + 2.5 - pos + 0.5, 0, 1)
    rgb = PINK[None] * a_in[:, None]
    # Black dither below the shadow band. The texture follows the arm.
    v = pos - band_at
    tx = np.clip((shadow.shape[1] / 2 + across).astype(int), 0, shadow.shape[1] - 1)
    ty = np.clip(v.astype(int), 0, shadow.shape[0] - 1)
    dots = np.where((v >= 0) & (v < shadow.shape[0]), shadow[ty, tx], 0.0)
    rgb *= (1 - dots)[:, None]
    rgb *= np.clip(v + 0.5, 0, 1)[:, None]  # the band itself
    if white_at is not None:
        at, turn = white_at
        m = rot(turn)
        uv = np.stack([pos - at, across], 1) @ m.T + np.array(white.shape[::-1]) / 2
        ux, uy = uv[:, 0].astype(int), uv[:, 1].astype(int)
        ok = (ux >= 0) & (uy >= 0) & (ux < white.shape[1]) & (uy < white.shape[0])
        aw = np.where(ok, white[np.clip(uy, 0, white.shape[0] - 1), np.clip(ux, 0, white.shape[1] - 1)], 0.0) * a_in
        rgb = rgb * (1 - aw[:, None]) + 255.0 * aw[:, None]
    out = np.array(layer)
    dst = out[idx].astype(float)
    dst_a = dst[:, 3] / 255.0
    out_a = a_out + dst_a * (1 - a_out)
    mix = (rgb * a_out[:, None] + dst[:, :3] * dst_a[:, None] * (1 - a_out[:, None])) / np.maximum(out_a[:, None], 1e-6)
    out[idx] = np.concatenate([mix, out_a[:, None] * 255], 1).clip(0, 255).astype(np.uint8)
    layer.paste(Image.fromarray(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--target', action='append', required=True, help='X,Y where a fingertip points')
    ap.add_argument('--angle', action='append', type=float, help='hand direction in degrees per target (0 = right, 90 = down)')
    ap.add_argument('--body', default='auto', help='auto, or CX,CY of the body center')
    ap.add_argument('--body-size', type=float, help='body width in px (default: 30%% of the image height without padding, but 100 to 140 px when the image is high enough)')
    ap.add_argument('--keep', action='append', default=[], help='X0,Y0,X1,Y1 of a region the Seer must not cover (for example the text at a target)')
    ap.add_argument('--seed', type=int, help='another number gives another random pose of the hands with no target')
    ap.add_argument('--extras', default='auto', help='the hands with no target: auto, none, or a list such as open,magnifier,wand')
    ap.add_argument('--pad-left', type=int, default=0)
    ap.add_argument('--pad-top', type=int, default=0)
    ap.add_argument('--pad-bottom', type=int, default=0)
    ap.add_argument('--pad-right', type=int, default=0)
    ap.add_argument('--no-expand', action='store_true', help='keep the size of the image when a part of the Seer leaves it (the default makes the image larger)')
    args = ap.parse_args()
    turn, kink, behind, body_w, finish = solve(args)
    if (kink > 0 or turn > BEND_LIMIT) and args.body == 'auto' and not args.no_expand:
        # The body is not behind a hand: a short arm comes down to a hand that points to the side
        # (it looks like a leg and a foot), or an arm turns sharply before its wrist.
        # With room behind the hand, the body can go there.
        room = [0, 0, 0, 0]  # left, top, right, bottom
        room[(2 if behind[0] > 0 else 0) if abs(behind[0]) >= abs(behind[1]) else (3 if behind[1] > 0 else 1)] = int(body_w * 1.3)
        again = solve(args, tuple(room))
        if (again[1], again[0] > BEND_LIMIT) < (kink, turn > BEND_LIMIT):
            turn, kink, finish = again[0], again[1], again[4]
    if kink > 0 or turn > BEND_LIMIT:
        print('warning: an arm turns sharply at its wrist, because the body has no room behind that hand; add padding on that side'
              + (', or do not use --body and --no-expand' if args.body != 'auto' or args.no_expand else ''), file=sys.stderr)
    finish()


def solve(args, room=(0, 0, 0, 0)):
    """Find the place and the pose of the Seer. Give back the sharpest turn of a short arm at its
    wrist, how much the worst arm still turns sharply before its wrist (0 for none), the direction
    behind that hand, the body width, and the function that draws the result.

    room is free space that the script adds by itself (left, top, right, bottom). The part of it
    that the Seer does not use is cut off again."""
    pl, pt, pr, pb = args.pad_left + room[0], args.pad_top + room[1], args.pad_right + room[2], args.pad_bottom + room[3]

    raw = Image.open(args.inp).convert('RGBA')
    shot = pad(raw, pl, pr, pt, pb)
    targets = [parse_point(t) + np.array([pl, pt]) for t in args.target]

    # Small next to the UI: about as wide as 4 to 6 rows of a table are high.
    body_w = args.body_size or min(max(raw.height * 0.3, 100.0), 140.0, raw.height * 0.45)
    scale = body_w / BODY_REF_W
    grow = max(0, round((MIN_OUTLINE / scale - 0.75 * UNIT) / 2))
    part = {name: Part(name, grow) for name in MANIFEST if not MANIFEST[name].get('texture')}
    # The body images: front view, looks to the left, looks to the right.
    views = [part[v] for v in ('body_a', 'body_b_left', 'body_b_right')]
    body_h = views[0].img.height * scale
    # The arms hang as in the art, so their proportions come from the front view.
    limb_h = part['body_a'].img.height * scale
    arm_w = (ARM_W + 2 * grow) * scale
    point = {sd: part['hand_point_' + ('left' if sd < 0 else 'right')] for sd in (-1, 1)}
    hand_len = np.linalg.norm(point[-1].tip - point[-1].wrist) * scale
    tail = arm_w * 0.4  # the arm runs straight for this length before the wrist

    def to_image(pt, src_pts, src_anchor, dst_anchor, angle):
        """Where points of a part land when src_anchor is on dst_anchor."""
        return dst_anchor + ((np.asarray(src_pts, float) - src_anchor) * scale) @ rot(angle).T

    def late_turn(root, wrist, arrive):
        """How sharp an arm that goes down to its hand turns at the wrist: 0 (not) to 2, and 1 is 90 degrees.

        A short arm that comes down to a hand that points to the side looks like a leg and a foot.
        A long arm makes a wide bend, so it counts less."""
        come = wrist - root
        reach = max(float(np.linalg.norm(come)), 1e-6)
        bend = math.degrees(math.acos(min(1.0, max(-1.0, float(come @ arrive) / reach))))
        short = min(max((BEND_LONG - reach / arm_w) / (BEND_LONG - BEND_SHORT), 0.0), 1.0)
        return min(max((bend - BEND_FREE) / (90 - BEND_FREE), 0.0), 2.0) * short

    def point_geom(tip, a):
        """A hand that points in direction a (radians) with its fingertip on tip."""
        pt = point[-1 if math.cos(a) < 0 else 1]
        angle = a - math.atan2(pt.point_dir[1], pt.point_dir[0])
        far = np.linalg.norm(pt.cover - pt.tip, axis=1) > 0.15 * np.linalg.norm(pt.tip - pt.wrist)
        return dict(part=pt, angle=angle, anchor=pt.tip, at=tip, side=math.cos(a),
                    wrist=to_image(pt, pt.wrist, pt.tip, tip, angle), arrive=rot(angle) @ -pt.wrist_dir,
                    pts=to_image(pt, pt.cover[far], pt.tip, tip, angle))

    # Lines of text count as solid UI.
    solid = 2 * int(body_w * 0.06) + 1
    ui = np.asarray(Image.fromarray((ui_mask(shot) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(solid)), dtype=float) / 255
    h, w = ui.shape
    fixed_angles = [math.radians(args.angle[i]) if args.angle and i < len(args.angle) else None for i in range(len(targets))]
    fixed_center = None if args.body == 'auto' else parse_point(args.body) + np.array([pl, pt])
    keep = np.zeros(ui.shape, bool)
    for k in args.keep:
        x0, y0, x1, y1 = (int(float(v)) for v in k.split(','))
        keep[max(y0 + pt, 0):y1 + pt, max(x0 + pl, 0):x1 + pl] = True
    grow = int(arm_w / 2) * 2 + 1  # the keep regions grown by half an arm, so no arm edge touches them
    keep_zone = np.asarray(Image.fromarray(keep.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(grow))) > 0

    # The hands with no target. The same input gives the same pose and the same mix.
    rng = np.random.default_rng(args.seed if args.seed is not None else [int(v) for t in targets for v in t - np.array([room[0], room[1]])])
    if args.extras == 'none':
        kinds = []
    elif args.extras != 'auto':
        kinds = [k.strip() for k in args.extras.split(',')]
    else:
        # One magnifier and one open hand always, and hands with a wand until the Seer has MIN_ARMS hands.
        kinds = list(rng.permutation(['magnifier', 'open'] + ['wand'] * max(0, MIN_ARMS - len(targets) - 2)))
    # The hands that the Seer needs to have MIN_ARMS hands must fit. A hand more than that is left
    # out when it has no room: first the open hand, then the magnifier.
    need = max(0, MIN_ARMS - len(targets)) if args.extras == 'auto' else len(kinds)
    by_rank = sorted(range(len(kinds)), key=lambda k: kinds[k] != 'magnifier')
    fallbacks = [sorted(by_rank[:m]) for m in range(len(kinds) - 1, need - 1, -1)]
    # Tilt (degrees, fingers or lens up), distance from the body and height, for each hand.
    jitter = [dict(open=(rng.uniform(-6, 14), rng.uniform(0.6, 1.1), rng.uniform(-0.05, 0.18)),
                   magnifier=(rng.uniform(10, 30), rng.uniform(0.55, 0.75), rng.uniform(0.08, 0.22))) for _ in kinds]
    tie = int(rng.choice([-1, 1]))
    wobble = [rng.choice([-1.0, 1.0]) * rng.uniform(0.5, 1.0) for _ in targets]
    dither = [(rng.random() < 0.6, rng.uniform(0.35, 0.65), rng.uniform(0, math.tau)) for _ in range(len(targets) + len(kinds))]
    for jit in jitter:  # last, so the other poses of a seed stay as they were
        jit['wand'] = (rng.uniform(-14, 4), rng.uniform(0.8, 1.2), rng.uniform(-0.12, 0.06))

    def on_body(pts, c, bottom, margin):
        """True for points on the body (a triangle with its tip at the top)."""
        top = bottom - body_h
        half = body_w / 2 * np.clip((pts[:, 1] - top) / (body_h * 0.87), 0, 1) + margin
        return (pts[:, 1] > top - margin) & (pts[:, 1] < bottom + margin) & (np.abs(pts[:, 0] - c[0]) < half)

    def extra_geom(kind, sd, c, bottom, lower, jit, stack):
        tilt, gap, rise = jit[kind]
        # The second hand on one side goes lower and further out, so the two arms nest.
        gap, rise = (gap + 0.6 * stack, rise - 0.5 * stack) if kind != 'magnifier' else (gap + 0.15 * stack, rise + 0.4 * stack)
        pt = part[f'hand_{kind}_' + ('left' if sd < 0 else 'right')]
        angle = -sd * math.radians(tilt)  # fingers (or lens, or wand) up by the tilt
        if kind != 'magnifier':
            # Palm up, or wand up, beside the body, the wrist at about the height of the base (as in the art).
            wrist = np.array([c[0] + sd * (body_w / 2 + arm_w * gap), bottom - limb_h * rise + limb_h * lower])
        else:
            # Beside the body and a little below its base, the lens away from the body. So it
            # stays off the way of the arms that point down.
            wrist = np.array([c[0] + sd * body_w * gap, bottom + limb_h * rise + limb_h * lower])
        return dict(part=pt, angle=angle, anchor=pt.wrist, at=wrist, wrist=wrist, arrive=rot(angle) @ -pt.wrist_dir,
                    pts=to_image(pt, pt.cover, pt.wrist, wrist, angle), kind=kind)

    def point_sides(c, hands):
        """The side that each hand points to: -1 is left, 1 is right, 0 is no side.

        A hand counts for the side of the body that its target is on. For a target under or over
        the body, the direction of the finger decides, and a finger that points nearly straight
        down counts for no side."""
        return [int(np.sign(t[0] - c[0])) if abs(t[0] - c[0]) > body_w * 0.3
                else int(np.sign(g['side'])) if abs(g['side']) > 0.35 else 0 for g, t in zip(hands, targets)]

    def extras_fit(c, bottom, hands):
        if not kinds:
            return [(0.0, [])]
        origin = np.array([c[0], bottom + limb_h * 0.25])
        lines = [origin + (hd['pts'].mean(0) - origin) * np.linspace(0, 1, 12)[:, None] for hd in hands]
        left = sum(t[0] < c[0] for t in targets)
        busy = int(np.sign(sum(point_sides(c, hands))))  # the side where more hands point

        def fits(use):
            """The ways to place the hands kinds[k] for k in use, each with a cost."""
            if not use:
                return [(0.0, [])]
            # Each hand with no target goes to the side with fewer arms, so the Seer is in balance.
            count, balanced = {-1: left, 1: len(targets) - left}, []
            for _ in use:
                sd = -1 if count[-1] < count[1] else 1 if count[1] < count[-1] else -balanced[-1] if balanced else tie
                balanced.append(sd)
                count[sd] += 1
            # Other ways to place them, each with a cost: first the ways that keep the Seer in balance
            # (the real arms decide later which way is best). One side holds 2 of these hands at most,
            # and no side holds a magnifier and an open hand.
            def lopsided(combo):
                return abs(left + combo.count(-1) - (len(targets) - left) - combo.count(1))

            def sides(cb, kind):
                return {sd for j, sd in enumerate(cb) if kinds[use[j]] == kind}

            combos = [cb for cb in itertools.product((-1, 1), repeat=len(use))
                      if max(cb.count(-1), cb.count(1)) <= 2 and not sides(cb, 'magnifier') & sides(cb, 'open')]
            combos.sort(key=lambda cb: (lopsided(cb), cb != tuple(balanced)))
            # On one side, the hand with the wand is the upper hand and the magnifier is the lower one.
            order = sorted(range(len(use)), key=lambda j: ('wand', 'open', 'magnifier').index(kinds[use[j]]))
            found = []
            for rank, combo in enumerate(combos):
                lens_cost = LENS_COST if busy and -busy in sides(combo, 'magnifier') else 0.0
                for lower in (0.0, 0.25):
                    for off_arms in (True, False):
                        others = [hd['pts'] for hd in hands] + (lines if off_arms else [])
                        cost, placed, seen = (rank * 0.3 + lens_cost + lower * 1.0 + (not off_arms) * 0.2) * body_w, [], {-1: 0, 1: 0}
                        for j in order:
                            k, sd, stack = use[j], combo[j], seen[combo[j]]
                            seen[sd] += 1
                            # The lower hand of a side goes down in steps until it is clear of the upper one.
                            # A magnifier over the arms that point goes up in steps until it is clear of them.
                            steps = [(nudge, 0.0) for nudge in ((0.0, 0.2, 0.4, 0.6) if stack else (0.0,))]
                            if kinds[k] == 'magnifier' and sd == busy and not stack:
                                steps += [(0.0, lift) for lift in (0.15, 0.3, 0.45, 0.6)]
                            for nudge, lift in steps:
                                g = extra_geom(kinds[k], sd, c, bottom, lower - lift, jitter[k], stack and stack + nudge)
                                pts = g['pts']
                                xs, ys = pts[:, 0].astype(int), pts[:, 1].astype(int)
                                if xs.min() < 0 or ys.min() < 0 or xs.max() >= w or ys.max() >= h or keep[ys, xs].any():
                                    continue
                                if on_body(pts, c, bottom, -arm_w * 0.2).any():
                                    continue
                                if any(np.linalg.norm(pts[:, None] - q[None], axis=-1).min() < arm_w for q in others + [p['pts'] for p in placed]):
                                    continue
                                break
                            else:
                                break
                            placed.append(g)
                            cost += ui[ys, xs].mean() * body_w * UI_COST[2]
                        else:
                            found.append((cost, placed))
                            break
            return found

        found = fits(list(range(len(kinds))))
        for use in fallbacks:
            if found:
                break
            found = [(cost + body_w * 2.0 * (len(kinds) - len(use)), placed) for cost, placed in fits(use)]
        return sorted(found, key=lambda f: f[0])[:4] or None

    def choose_layout():
        """Pick the body center and one hand angle per target.

        Hard rules: nothing covers a keep region, and everything stays in the image.
        Then two costs decide: the length of the arms, and how much other UI the Seer covers.
        So the Seer goes to free space (padding) when the arms do not become much longer."""
        below = limb_h * 0.5  # room under the body where the arms drop before they swoop
        ui_int = np.pad(ui.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        keep_int = np.pad(keep.astype(float).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        options = []
        for i, tip in enumerate(targets):
            # A hand that points up more than 30 degrees looks wrong, so leave those out.
            angs = [fixed_angles[i]] if fixed_angles[i] is not None else [math.radians(a) for a in range(0, 360, 10) if math.sin(math.radians(a)) >= -0.5]
            opts = []
            for a in angs:
                g = point_geom(tip, a)
                xs, ys = g['pts'][:, 0].astype(int), g['pts'][:, 1].astype(int)
                inside = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
                if fixed_angles[i] is None and (not inside.all() or keep[ys, xs].any()):
                    continue
                g['cover'] = ui[ys[inside], xs[inside]].mean() if inside.any() else 1.0
                # An arm that comes straight down into its hand looks stiff: 0 when the arm comes in
                # 30 degrees or more off the vertical, 1 when it comes straight down.
                g['steep'] = max(0.0, 1 - abs(g['arrive'][0]) / 0.5) if g['arrive'][1] > 0 else 0.0
                g['mid'] = g['pts'].mean(0)
                g['rad'] = np.linalg.norm(g['pts'] - g['mid'], axis=1).max()
                opts.append(g)
            if not opts:
                raise SystemExit(f'No room for the hand at target {i + 1}: every direction covers a keep region or leaves the image.')
            options.append(opts)
        # Two hands that point must not lie on each other: how much each pair of options overlaps.
        lap = {}
        for i, j in itertools.combinations(range(len(targets)), 2):
            m = np.zeros((len(options[i]), len(options[j])))
            for a, ga in enumerate(options[i]):
                for b, gb in enumerate(options[j]):
                    if np.linalg.norm(ga['mid'] - gb['mid']) < ga['rad'] + gb['rad'] + arm_w:
                        dist = np.linalg.norm(ga['pts'][:, None] - gb['pts'][None], axis=-1)
                        m[a, b] = (dist.min(1) < arm_w * 0.5).mean() + (dist.min(0) < arm_w * 0.5).mean()
            lap[i, j], lap[j, i] = m, m.T

        if fixed_center is not None:
            centers = [fixed_center]
        else:
            centers = []
            bw, bh = body_w * 1.05, body_h * 1.05 + below
            step = max(6, int(body_w / 14))
            for y in range(0, int(h - bh) + 1, step):
                for x in range(0, int(w - bw) + 1, step):
                    if rect_sum(keep_int, x, y, int(x + bw), int(y + bh)) == 0:
                        centers.append(np.array([x + bw / 2, y + body_h * 1.05 / 2]))
        if not centers:
            raise SystemExit('No room for the body outside the keep regions. Capture a larger region or add padding.')

        # A place of the body from which an arm can only come into its hand with a hook (the hand
        # points at the body, or it is very near) costs more: how much, for each place and each hand.
        spots = np.array(centers)
        base = spots[:, 1] + body_h / 2
        depth = base + 0.1 * limb_h + arm_w * 0.3
        bend, down = arm_w * ARM_BEND[1], np.array([0.0, 1.0])
        snag = []
        for opts in options:
            rows = []
            for g in opts:
                fore = g['wrist'] - g['arrive'] * arm_w * FOREARM
                direct = ways(np.stack([spots[:, 0], depth], 1), down, fore, g['arrive'], bend)['over']
                # A hand beside or above the base: the arm comes up beside the body.
                sd = np.where(g['wrist'][0] >= spots[:, 0], 1.0, -1.0)
                around = ways(np.stack([spots[:, 0] + sd * (body_w / 2 + arm_w * 1.2), depth], 1), -down, fore, g['arrive'], bend)['over']
                rows.append(np.where(g['wrist'][1] < base - arm_w, around, direct))
            snag.append(rows)

        ranked, first = [], []
        for spot, c in enumerate(centers):
            x0, y0 = c[0] - body_w / 2, c[1] - body_h / 2
            bottom = y0 + body_h
            root = np.array([c[0], bottom])
            body_cover = rect_sum(ui_int, max(int(x0), 0), max(int(y0), 0), min(int(x0 + body_w), w), min(int(bottom), h)) / (body_w * body_h)
            costs, swing_of = [], []
            for opts in options:
                row, sw = np.full(len(opts), np.inf), [False] * len(opts)
                for a, g in enumerate(opts):
                    pts, wrist = g['pts'], g['wrist']
                    # The hand must not lie on the body.
                    if ((pts[:, 0] > x0 - arm_w) & (pts[:, 0] < x0 + body_w + arm_w) & (pts[:, 1] > y0 - arm_w) & (pts[:, 1] < bottom + below)).any():
                        continue
                    arm = np.linalg.norm(wrist - root)
                    # A very short arm must bend tighter than its width allows.
                    if arm < body_w * 0.75:
                        continue
                    swing = bool(wrist[1] < bottom - arm_w)
                    if swing:
                        # The arm drops under the base, goes out past the body's side, and rises to the wrist.
                        sd = 1.0 if wrist[0] >= c[0] else -1.0
                        turn = np.array([c[0] + sd * (body_w / 2 + arm_w * 1.2), bottom + limb_h * 0.1])
                        arm = limb_h * 0.1 + abs(turn[0] - root[0]) + np.linalg.norm(wrist - turn)
                        come = wrist - turn
                    else:
                        # Arms first drop under the base: a wrist just below the base costs the way down and back.
                        arm += max(0.0, bottom + below * 0.5 - wrist[1]) * 0.8
                        come = wrist - root
                        arm += late_turn(root, wrist, g['arrive']) * body_w * BEND_COST
                    # An arm that does not come from behind the hand must make a wide turn to get there.
                    arm += (1 - come @ g['arrive'] / max(np.linalg.norm(come), 1e-6)) * hand_len
                    arm += float(snag[len(costs)][a][spot]) * body_w * HOOK_COST
                    # The straight way to the wrist stands in for the arm: it must not go across a
                    # keep region, and it should go across little UI.
                    line = wrist - come * np.linspace(0.1, 0.9, 12)[:, None]
                    lx, ly = np.clip(line[:, 0].astype(int), 0, w - 1), np.clip(line[:, 1].astype(int), 0, h - 1)
                    arm += keep_zone[ly, lx].mean() * body_w * 3 + ui[ly, lx].mean() * np.linalg.norm(come) * UI_COST[3]
                    row[a], sw[a] = arm + g['cover'] * body_w * UI_COST[0] + g['steep'] * body_w * STEEP_COST, swing
                if not np.isfinite(row).any():
                    break
                costs.append(row)
                swing_of.append(sw)
            else:
                # The best hand for each target, then the hands move off each other.
                n = len(costs)
                pick = [int(row.argmin()) for row in costs]
                for _ in range(2 if n > 1 else 0):
                    for i in range(n):
                        pick[i] = int((costs[i] + sum(lap[i, j][:, pick[j]] for j in range(n) if j != i) * body_w * LAP_COST).argmin())
                total = sum(costs[i][pick[i]] for i in range(n)) + sum(lap[i, j][pick[i], pick[j]] for i, j in itertools.combinations(range(n), 2)) * body_w * LAP_COST
                swings = [swing_of[i][pick[i]] for i in range(n)]
                hands = [options[i][pick[i]] for i in range(n)]
                # A hand beside or above the base and another one below it on the same side
                # would make the arms cross.
                if any(len({sw for sw, t in zip(swings, targets) if np.sign(t[0] - c[0]) == sd}) > 1 for sd in (-1, 1)):
                    continue
                first.append((total + body_cover * body_w * UI_COST[1], c, hands, bottom))
        # The hands with no target are slow to place, so only the best places for the body get them.
        first.sort(key=lambda r: r[0])
        for base, c, hands, bottom in first:
            fit = extras_fit(c, bottom, hands)
            if fit is not None:
                ranked.append((base + fit[0][0], c, hands, base, fit))
                if len(ranked) == 120:
                    break
        if not ranked:
            raise SystemExit('No layout keeps the hands off the body and has room for the hands with no target. Capture a larger region or add padding.')
        ranked.sort(key=lambda r: r[0])
        # The best places that are not next to each other, so the caller can compare real arm lengths.
        best = []
        for r in ranked:
            if all(np.abs(r[1] - b[1]).max() > body_w * 0.3 for b in best):
                best.append(r)
                if len(best) == 14:
                    break
        # One candidate for each way to place the hands with no target.
        return [(base + cost, c, hands, extras) for _, c, hands, base, fit in best for cost, extras in fit]

    def plan(layout_cost, center, hands, extras):
        limbs = hands + extras
        n = len(limbs)
        ends, dirs = [g['wrist'] for g in limbs], [g['arrive'] for g in limbs]
        # The eye looks to the side where more hands point. With as many hands to the left as to
        # the right, body_a looks down when the body is above all its targets.
        box_bottom = center[1] + body_h / 2
        above = all(t[1] > box_bottom and abs(t[0] - center[0]) < (t[1] - box_bottom) * 2.0 + body_w * 0.6 for t in targets)
        looks = point_sides(center, hands)
        left, right = looks.count(-1), looks.count(1)
        body = views[1 if left > right else 2 if right > left or not above else 0]
        bw, bh = body.img.width * scale, body.img.height * scale
        body_origin = np.array([center[0] - bw / 2, box_bottom - bh])
        bottom = box_bottom
        body_left, body_right = body_origin[0], body_origin[0] + bw
        body_layer = Image.new('RGBA', shot.size)
        place(body_layer, body.img, scale, 0.0, np.zeros(2), body_origin)
        body_alpha = np.array(body_layer)[..., 3] > 128
        # The body plus a margin of half an arm: no arm may enter it after it has left the base.
        clear = int(arm_w / 2 + 3) * 2 + 1
        body_zone = np.asarray(Image.fromarray((body_alpha * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(clear))) > 0

        # The arms come out from under the base, spread over its width as in the art. The base has
        # room for BODY_SLOTS arms; with more hands, arms share a root.
        slots = min(n, BODY_SLOTS)
        edge = np.where(body.alpha.any(0), body.alpha.shape[0] - 1 - body.alpha[::-1].argmax(0), 0)  # bottom edge per column
        roots = []
        for k in range(slots):
            sx = body.img.width * (0.5 + (k - (slots - 1) / 2) * SLOT_SPACING)
            cols = np.arange(int(sx - ARM_W / 2), int(sx + ARM_W / 2) + 1)
            sy = edge[cols].min() - ARM_W * 0.7  # under the body over the full width of the arm
            roots.append(body_origin + np.array([sx, sy]) * scale)

        def sharp(cv, d):
            """How much the arm turns over SHARP in the last 2.5 arm widths before its wrist, in radians."""
            _, tang, arclen = cv[:3]
            at = [min(int(np.searchsorted(arclen, arclen[-1] - k * arm_w)), len(tang) - 1) for k in (1.5, 2.5)]
            return max(0.0, math.acos(max(-1.0, min(1.0, min(float(tang[j] @ d) for j in at)))) - math.radians(SHARP))

        def wide_curve(i, root, drop, wob):
            """An arm with no sharp turn: straight down out of the base, wide bends, and a straight
            forearm into the wrist. So the arm comes into its hand from behind."""
            end, d = ends[i], dirs[i]
            down = np.array([0.0, 1.0])
            fore = end - d * arm_w * FOREARM
            side = 1.0 if end[0] >= root[0] else -1.0
            step = max(1.0, arm_w * 0.1)
            out, depth = drop, bottom + 0.1 * limb_h + drop + arm_w * 0.3
            for _ in range(12):
                start = np.array([root[0], depth])
                poses = [(start, down)]
                if (end - d * tail)[1] < bottom - arm_w:
                    # The hand is beside or above the base: a round U under the base, out past the
                    # body's side, and up beside it. Higher hands rise closer to the body, so the arms nest.
                    edge_x = body_right if side > 0 else body_left
                    poses.append((np.array([edge_x + side * (arm_w * 1.2 + out), depth]), -down))
                poses.append((fore, d))
                parts, hook = [np.stack([root, start])], 0.0
                for k in range(len(poses) - 1):
                    (p0, h0), (p1, h1) = poses[k], poses[k + 1]
                    # The widest bends that do not make the way much longer.
                    found = [bends(p0, h0, p1, h1, arm_w * r, step) for r in ARM_BEND]
                    _, over, (arc0, line, arc1) = next(f for f in found if f[0] <= found[-1][0] * 1.15 + arm_w)
                    hook = max(hook, float(over))
                    span = line[1] - line[0]
                    reach = np.linalg.norm(span)
                    u = np.linspace(0, 1, max(2, int(reach / step) + 1))
                    straight = line[0] + span * u[:, None]
                    if k == len(poses) - 2 and reach > arm_w * 6:
                        # A long straight piece gets waves from side to side.
                        waves = 1 if reach < arm_w * 10 else 2 if reach < arm_w * 22 else 3
                        amp = min(reach * 0.12, arm_w * 2) * (0.6 if waves == 1 else 0.9) * (wobble[i] if wob is None else wob)
                        fade = np.clip(np.minimum(u, 1 - u) / 0.2, 0, 1)
                        straight = straight + np.array([-span[1], span[0]]) / reach * (amp * np.sin(math.pi * waves * u) * fade * fade * (3 - 2 * fade))[:, None]
                    parts += [arc0, straight, arc1]
                parts.append(np.stack([fore, end]))
                pts, tang, arclen = soften(np.concatenate(parts), arm_w * 0.35, step)
                # After it is one margin below the base, the arm must stay clear of the body.
                below = np.nonzero(pts[:, 1] > bottom + clear / 2)[0]
                rest = pts[below[0]:] if len(below) else pts[:0]
                xs = np.clip(rest[:, 0].astype(int), 0, body_zone.shape[1] - 1)
                ys = np.clip(rest[:, 1].astype(int), 0, body_zone.shape[0] - 1)
                if not body_zone[ys, xs].any():
                    break
                out += arm_w * 0.6
                depth += arm_w * 0.4
            return pts, tang, arclen, hook

        def arm_curve(i, root, drop, wob=None):
            """Down out of the base, then (for hands at or above the base) out past the body's side, then into the wrist."""
            end, d = ends[i], dirs[i]
            down = np.array([0.0, 1.0])
            bend_end = end - d * tail
            exit_pt = np.array([root[0], bottom + 0.1 * limb_h + drop])
            if i >= len(hands):
                # The arm of a hand with no target turns close under the base, so it stays short.
                exit_pt = np.array([root[0], bottom + 0.04 * limb_h + drop * 0.6])
            side = 1.0 if bend_end[0] >= root[0] else -1.0
            out = drop
            for _ in range(12):
                # The arm first goes straight down out of the base (as in the art), then it turns.
                sink = exit_pt + down * arm_w * (2.0 if i >= len(hands) else 2.6)
                way = [root, sink]
                if i < len(hands) and bend_end[1] < bottom - arm_w:
                    # The hand is beside or above the base: turn at the depth of the drop, swing out
                    # past the body's side and rise beside it. Higher hands rise closer to the body,
                    # so the arms nest.
                    edge_x = body_right if side > 0 else body_left
                    way.append(np.array([edge_x + side * (arm_w * 1.2 + out), sink[1]]))
                span = bend_end - way[-1]
                reach = np.linalg.norm(span)
                if i < len(hands) and reach > arm_w * 6:
                    # A long stretch gets waves: handles that alternate from side to side.
                    along = span / reach
                    waves = 1 if reach < arm_w * 10 else 2 if reach < arm_w * 22 else 3
                    amp = min(reach * 0.12, arm_w * 2) * (1.5 if waves == 1 else 2.2) * (wobble[i] if wob is None else wob)
                    start = way[-1]
                    way += [start + span * (j + 1) / (waves + 1) + np.array([-along[1], along[0]]) * amp * (-1) ** j for j in range(waves)]
                way.append(bend_end)
                pts, tang, arclen = hose(way, d, min(arm_w * 1.5, np.linalg.norm(way[-1] - way[-2]) * 0.3))
                # After it is one margin below the base, the arm must stay clear of the body.
                below = np.nonzero(pts[:, 1] > bottom + clear / 2)[0]
                rest = pts[below[0]:] if len(below) else pts[:0]
                xs = np.clip(rest[:, 0].astype(int), 0, body_zone.shape[1] - 1)
                ys = np.clip(rest[:, 1].astype(int), 0, body_zone.shape[0] - 1)
                if not body_zone[ys, xs].any():
                    break
                out += arm_w * 0.6
                exit_pt = exit_pt + down * arm_w * 0.4
            k = 12
            line = bend_end + d * (np.arange(1, k + 1)[:, None] / k) * tail
            cv = (np.concatenate([pts, line]), np.concatenate([tang, np.repeat(d[None], k, 0)]),
                  np.concatenate([arclen, arclen[-1] + np.arange(1, k + 1) / k * tail]))
            if i >= len(hands) or not sharp(cv, d):
                return cv + (0.0,)
            # An arm must not turn sharply before its wrist: it gets wide bends, when these make
            # no hook or loop and do not make the arm much longer.
            wide = wide_curve(i, root, drop, wob)
            if wide[3] == 0 and wide[2][-1] <= cv[2][-1] + arm_w * WIDE_MORE:
                return wide[:3] + (sharp(wide, d),)
            return cv + (sharp(cv, d),)

        # Arms to higher hands leave the base with a shorter drop, so the arms nest and do not cross.
        # Give each hand a root and a drop depth so the arms stay furthest apart (no crossing).
        levels = [k * arm_w * 1.4 for k in range(slots)]
        if n > BODY_SLOTS:
            # Too many arms to search: hands left to right take roots left to right, and
            # arms that share a root share its drop.
            order = sorted(range(n), key=lambda i: ends[i][0])
            shared = [0] * n
            for r, i in enumerate(order):
                shared[i] = r * slots // n
            assignments = [(tuple(shared), tuple(shared))]
        elif n > 3:
            # Too many drop orders to search: higher hands get a shorter drop, so the arms nest.
            by_height = sorted(range(n), key=lambda i: ends[i][1])
            dperm = tuple(by_height.index(i) for i in range(n))
            assignments = [(p, dperm) for p in itertools.permutations(range(n))]
        else:
            assignments = [(p, d) for p in itertools.permutations(range(n)) for d in itertools.permutations(range(n))]
        best, best_key = None, None
        for perm, dperm in assignments:
            drops_try = [levels[dperm[i]] for i in range(n)]
            curves = [arm_curve(i, roots[perm[i]], drops_try[i])[0] for i in range(n)]
            crossings = sum(count_crossings(a, b) for a, b in itertools.combinations(curves, 2))
            lengths = [np.linalg.norm(np.diff(cv, axis=0), axis=1).sum() for cv in curves]
            length = sum(lengths)
            # An arm with no target must not be longer than an arm that points.
            if n <= BODY_SLOTS and len(hands) < n:
                length += 5 * sum(max(0.0, v - min(lengths[:len(hands)])) for v in lengths[len(hands):])
            # Points of one arm that lie on another arm (closer than one arm width).
            overlap = 0
            for ca, cb in itertools.combinations(curves, 2):
                dist = np.linalg.norm(ca[::4, None] - cb[None, ::4], axis=-1)
                overlap += int((dist.min(1) < arm_w * 1.1).sum())
            # Short arms matter most; a crossing or arms on each other only add a small cost.
            key = (-(length + crossings * arm_w * 3 + overlap * arm_w * 0.1), -crossings, -overlap)
            if best_key is None or key > best_key:
                best, best_key = (perm, drops_try), key
        perm, drops = best
        curves = [arm_curve(i, roots[perm[i]], drops[i]) for i in range(n)]

        def covers(cv):
            xs = np.clip(cv[:, 0].astype(int), 0, w - 1)
            ys = np.clip(cv[:, 1].astype(int), 0, h - 1)
            return int(keep_zone[ys, xs].sum()), float(ui[ys, xs].mean())

        # The waves go to the other side when that keeps the arm off a keep region or off UI.
        # An arm that lies on a keep region also tries smaller waves, and no waves.
        for i in range(len(hands)):
            rest = [curves[j][0] for j in range(n) if j != i]
            limit = sum(count_crossings(curves[i][0], o) for o in rest)
            for f in (-1.0, 0.5, -0.5, 0.0):
                now = covers(curves[i][0])
                if f != -1.0 and now[0] == 0:
                    break
                alt = arm_curve(i, roots[perm[i]], drops[i], wobble[i] * f)
                new = covers(alt[0])
                if (new < now if f == -1.0 else new[0] < now[0]) and sum(count_crossings(alt[0], o) for o in rest) <= limit:
                    curves[i] = alt

        overlap = -best_key[2] if n <= BODY_SLOTS else 0
        crossings = -best_key[1]
        # Arms must not lie on another hand.
        on_hand = 0
        for i, j in itertools.permutations(range(n), 2):
            dist = np.linalg.norm(curves[i][0][::4, None] - limbs[j]['pts'][None], axis=-1)
            on_hand += int((dist.min(1) < arm_w).sum())
        # The length of the arms that is outside the image. The image gets larger there, so this is
        # a cost. It is a hard rule when the image must keep its size.
        off = 0.0
        for cv, _, al, _ in curves:
            outside = (cv < arm_w / 2).any(1) | (cv[:, 0] > shot.width - arm_w / 2) | (cv[:, 1] > shot.height - arm_w / 2)
            off += float((np.diff(al) * outside[1:]).sum())
        length = sum(cv[2][-1] for cv in curves)
        overlap = 0 if n == 1 or n > BODY_SLOTS else overlap
        # An arm that arcs over the top of the body looks wrong, too.
        for cv, *_ in curves:
            overlap += int(((cv[:, 0] > body_left - arm_w) & (cv[:, 0] < body_right + arm_w) & (cv[:, 1] < body_origin[1] + bh * 0.5)).sum())
        # Arms should not cover a keep region either (a strong cost, but not a hard rule).
        keep_hits, ui_len = 0, 0.0
        for cv, _, al, _ in curves:
            hits, share = covers(cv)
            keep_hits += hits
            ui_len += share * al[-1]
        # An arm that still turns sharply before its wrist.
        hooks = [curves[i][3] for i in range(len(hands))]
        score = (off if args.no_expand else 0.0, length + off * OFF_COST + ui_len * UI_COST[4] + layout_cost + keep_hits * arm_w * 0.5
                 + crossings * arm_w * 3 + overlap * arm_w * 0.1 + on_hand * arm_w * 2.5 + sum(KINK_COST[0] + k * KINK_COST[1] for k in hooks if k > 0) * body_w)
        return score, dict(limbs=limbs, curves=curves, body=body, body_origin=body_origin, body_size=(bw, bh), hands=len(hands), hooks=hooks)

    _, st = min((plan(*cand) for cand in choose_layout()), key=lambda r: r[0])
    limbs, curves = st['limbs'], st['curves']
    # The sharpest turn at a wrist, for the arms that go down to a hand that points.
    base_y = st['body_origin'][1] + st['body_size'][1]
    turns = [late_turn(curves[i][0][0], curves[i][0][-1], limbs[i]['arrive']) if curves[i][0][-1][1] >= base_y - arm_w else 0.0 for i in range(st['hands'])]
    worst = int(np.argmax(st['hooks'])) if max(st['hooks']) > 0 else int(np.argmax(turns))

    def finish():
        nonlocal shot, limbs, curves
        have = [g['kind'] for g in limbs[st['hands']:]]
        for kind in sorted(set(kinds)):
            if kinds.count(kind) > have.count(kind):
                print(f"warning: the Seer has no {dict(open='open hand', wand='wand').get(kind, 'magnifier')}, because there is no room for it next to the body; "
                      'add padding to get it', file=sys.stderr)

        # All of the Seer must be in the result: the image gets larger on a side where a part leaves it.
        lo = np.minimum.reduce([st['body_origin']] + [cv[0].min(0) - arm_w / 2 for cv in curves] + [g['pts'].min(0) for g in limbs])
        hi = np.maximum.reduce([st['body_origin'] + st['body_size']] + [cv[0].max(0) + arm_w / 2 for cv in curves] + [g['pts'].max(0) for g in limbs])
        over = np.concatenate([-lo, hi - np.array(shot.size)])  # left, top, right, bottom
        more = np.where(over > 0, np.ceil(over + arm_w * 0.4), 0).astype(int)
        shift = np.zeros(2)
        if more.any() and args.no_expand:
            print('warning: a part of the Seer leaves the image; capture a larger region, add padding, or do not use --no-expand', file=sys.stderr)
        elif more.any():
            shot = pad(shot, more[0], more[2], more[1], more[3])
            shift = more[:2].astype(float)
            curves = [(pts + shift, tang, arclen, hook) for pts, tang, arclen, hook in curves]
            limbs = [dict(g, at=g['at'] + shift) for g in limbs]
        body_layer = Image.new('RGBA', shot.size)
        place(body_layer, st['body'].img, scale, 0.0, np.zeros(2), st['body_origin'] + shift)
        body_alpha = np.array(body_layer)[..., 3] > 128

        def texture(name, box=None):
            """Alpha of a dither texture at the output scale."""
            img = Image.open(os.path.join(PARTS, name + '.png')).convert('RGBA').getchannel('A')
            if box:
                img = img.crop(box)
            img = img.resize((max(2, round(img.width * scale)), max(2, round(img.height * scale))), Image.LANCZOS)
            return np.asarray(img, float) / 255.0

        shadow = texture('arm_shadow', (0, MANIFEST['arm_shadow']['shadow_band_height'], *MANIFEST['arm_shadow']['size']))
        white = texture('arm_dither_white')

        out = shot.copy()
        # Which part is on top at each pixel: -1 none, i the arm of limb i, n + 1 + i the hand of limb i.
        n = len(limbs)
        owner = np.full((shot.height, shot.width), -1)

        def lay(layer, ident):
            out.alpha_composite(layer)
            owner[np.array(layer)[..., 3] > 128] = ident

        arms, hands_on = [], []
        for i in range(n):
            pts, tang, arclen, _ = curves[i]
            g = limbs[i]
            if i < st['hands'] and arclen[-1] > body_w * LONG_ARM:
                print(f'warning: the arm to target {i + 1} is long ({arclen[-1] / body_w:.1f} body widths); a Seer near its targets looks better: '
                      'do not move it away with --body, remove keep regions that are not necessary or add padding near the targets', file=sys.stderr)
            # The black shadow starts where the arm comes out from under the body.
            xs = np.clip(pts[:, 0].astype(int), 0, shot.width - 1)
            ys = np.clip(pts[:, 1].astype(int), 0, shot.height - 1)
            outside = np.nonzero(~body_alpha[ys, xs])[0]
            band_at = arclen[outside[0]] + BAND * scale if len(outside) else 0.0
            has_white, where, turn = dither[i]
            white_at = (arclen[-1] * where, turn) if has_white and arclen[-1] > arm_w * 7 else None
            limb = Image.new('RGBA', shot.size)
            draw_arm(limb, pts, tang, arclen, arm_w, g['part'].wrist_w * scale, g['part'].outline * scale, band_at, shadow, white, white_at)
            hand = Image.new('RGBA', shot.size)
            place(hand, g['part'].img, scale, g['angle'], g['anchor'], g['at'])
            arms.append(limb)
            hands_on.append(hand)

        # A limb (arm and hand) lies fully on the limbs before it, so no arm goes under a hand and
        # comes out on top of it. The order hides the least of the hands, and a hidden fingertip
        # counts most. When nothing is hidden, the limbs that point are on top.
        order = sorted(range(n), key=lambda i: i < st['hands'])
        if 1 < n <= 7:
            cover = [np.array(a)[..., 3] > 128 for a in arms]
            solid = [np.array(h)[..., 3] > 128 for h in hands_on]
            yy, xx = np.mgrid[:shot.height, :shot.width]
            hidden = np.zeros((n, n))
            for a, b in itertools.permutations(range(n), 2):
                top = cover[b] | solid[b]
                hidden[a, b] = (solid[a] & top).sum()
                if a < st['hands']:
                    tip = solid[a] & ((xx - limbs[a]['at'][0]) ** 2 + (yy - limbs[a]['at'][1]) ** 2 < (hand_len * 0.45) ** 2)
                    hidden[a, b] += 6 * (tip & top).sum() + (0.5 if b >= st['hands'] else 0)
            order = list(min(itertools.permutations(order), key=lambda seq: sum(hidden[a, b] for k, a in enumerate(seq) for b in seq[k + 1:])))
        for i in order:
            lay(arms[i], i)
            lay(hands_on[i], n + 1 + i)
        # The body is on the roots of the arms, but not on a hand that touches it.
        body_arr = np.array(body_layer)
        body_arr[owner > n, 3] = 0
        out.alpha_composite(Image.fromarray(body_arr))
        # The room that the script added and the Seer does not use is cut off again.
        edge = arm_w * 0.4
        cut = [int(min(max(lo[0] + shift[0] - edge, 0), room[0])), int(min(max(lo[1] + shift[1] - edge, 0), room[1])),
               int(min(max(out.width - (hi[0] + shift[0] + edge), 0), room[2])), int(min(max(out.height - (hi[1] + shift[1] + edge), 0), room[3]))]
        out = out.crop((cut[0], cut[1], out.width - cut[2], out.height - cut[3]))
        grown = [room[0] + (0 if args.no_expand else more[0]) - cut[0], room[1] + (0 if args.no_expand else more[1]) - cut[1],
                 room[2] + (0 if args.no_expand else more[2]) - cut[2], room[3] + (0 if args.no_expand else more[3]) - cut[3]]
        if any(grown):
            sides = ', '.join(f'{name} +{v} px' for name, v in zip(('left', 'top', 'right', 'bottom'), grown) if v)
            print(f'note: the image is larger now ({sides}), so that the Seer has room', file=sys.stderr)
        out.convert('RGB').save(args.out)
        print(args.out)

    return max(turns), max(st['hooks']), -np.asarray(limbs[worst]['arrive']), body_w, finish

if __name__ == '__main__':
    main()
