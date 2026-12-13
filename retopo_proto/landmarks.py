"""Silhouette-based humanoid landmarks for A-pose meshes (Y-up, facing +Z, height 1).

The same detector runs on the template and on the generated character, so the
landmarks correspond by construction even where they are only approximate.
"""
import numpy as np
import cv2

R = 1024           # pixels per unit of height
X0, Y1 = .62, 1.02  # image covers x in [-X0, X0], y in [-.02, Y1]


def to_px(x, y):
    return (x + X0) * R, (Y1 - y) * R


def to_xy(col, row):
    return col / R - X0, Y1 - row / R


def silhouette(vertices, triangles):
    w, h = int(2 * X0 * R), int((Y1 + .02) * R)
    img = np.zeros((h, w), np.uint8)
    cx, cy = to_px(vertices[:, 0], vertices[:, 1])
    pts = np.round(np.stack([cx, cy], axis=1)[triangles] * 4).astype(np.int32)
    # One call per triangle: a single fillPoly call would XOR overlapping triangles.
    for tri in pts:
        cv2.fillConvexPoly(img, tri, 255, lineType=cv2.LINE_8, shift=2)
    img = cv2.morphologyEx(img, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    return img > 0


def runs(row, min_width=3):
    d = np.diff(np.concatenate([[0], row.astype(np.int8), [0]]))
    starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    return [(s, e) for s, e in zip(starts, ends) if e - s >= min_width]


def _depth(vertices, x, y, win=.012, mode='mid'):
    near = vertices[(np.abs(vertices[:, 0] - x) < win) & (np.abs(vertices[:, 1] - y) < win)]
    if not len(near):
        return 0.
    return float(near[:, 2].max()) if mode == 'front' else float((near[:, 2].min() + near[:, 2].max()) / 2)


def detect(vertices, triangles):
    mask = silhouette(vertices, triangles)
    rows = np.flatnonzero(mask.any(axis=1))
    top_r, bottom_r = rows[0], rows[-1]
    c0 = int(to_px(0, 0)[0])
    # Torso centre at 60% height.
    r60 = int(to_px(0, .6)[1])
    run = min(runs(mask[r60]), key=lambda s: abs((s[0] + s[1]) / 2 - c0))
    c = int((run[0] + run[1]) / 2)
    # Crotch: first filled pixel of the centre column, from the ground up.
    col = mask[:, c - 2:c + 3].any(axis=1)
    crotch_r = next(r for r in range(bottom_r, top_r, -1) if col[r])
    # Armpit: highest row whose centre run has a run on each side.
    def separated(r):
        rs = runs(mask[r])
        mid = [s for s in rs if s[0] <= c < s[1]]
        if mid and any(s[1] < mid[0][0] for s in rs) and any(s[0] > mid[0][1] for s in rs):
            return mid[0]
        return None

    armpit_r = None
    hold = int(.03 * R)  # the gap must persist over 3% of the height
    for r in range(top_r + 10, crotch_r - hold):
        if all(separated(q) is not None for q in range(r, r + hold)):
            armpit_r, torso = r, separated(r)
            break
    if armpit_r is None:
        raise ValueError('Arms are not separated from the torso: an A-pose is required.')
    _, crotch_y = to_xy(c, crotch_r)
    _, armpit_y = to_xy(c, armpit_r)
    _, top_y = to_xy(c, top_r)
    cx, _ = to_xy(c, 0)
    L = {}
    # Shoulder joint: two thirds of the way from the armpit to the top of the
    # shoulder, measured on the silhouette column just outside the torso edge.
    tops = []
    for edge in (torso[1], torso[0]):
        col_px = int(edge + np.sign(edge - c) * .01 * R)
        r = armpit_r
        while r > top_r and mask[r - 1, col_px]:
            r -= 1
        tops.append(to_xy(col_px, r)[1])
    shoulder_y = armpit_y + .65 * (np.mean(tops) - armpit_y)
    for side, edge in ((1, torso[1]), (-1, torso[0])):
        tag = 'l' if side > 0 else 'r'
        sx, _ = to_xy(edge, armpit_r)
        L[tag + '_shoulder'] = (sx + side * .01, shoulder_y)
        # Track the arm run downwards.
        path, prev, widths_arm = [], None, []
        for r in range(armpit_r, bottom_r):
            rs = [s for s in runs(mask[r]) if not s[0] <= c < s[1]]
            if prev is None:
                cand = [s for s in rs if (s[0] > torso[1] if side > 0 else s[1] < torso[0])]
            else:
                cand = [s for s in rs if s[0] < prev[1] + 2 and s[1] > prev[0] - 2]
            if not cand:
                break
            s = max(cand, key=lambda s: s[0] * side)
            if len(widths_arm) > 10 and s[1] - s[0] > 2.5 * np.median(widths_arm):
                break  # the hand touched the hip or a leg
            widths_arm.append(s[1] - s[0])
            path.append(to_xy((s[0] + s[1]) / 2, r))
            prev = s
        path = np.array([L[tag + '_shoulder']] + path)
        seg = np.linalg.norm(np.diff(path, axis=0), axis=1)
        acc = np.concatenate([[0], np.cumsum(seg)])

        def along(t):
            return tuple(np.array([np.interp(t * acc[-1], acc, path[:, i]) for i in range(2)]))
        L[tag + '_elbow'] = along(.42)
        L[tag + '_wrist'] = along(.76)
        L[tag + '_hand'] = along(.88)
        L[tag + '_fingertip'] = tuple(path[-1])
        # Legs: run nearest the centre gap, from the crotch down.
        widths, inner = [], []
        for r in range(crotch_r + 2, bottom_r + 1):
            rs = [s for s in runs(mask[r]) if (s[0] >= c - 1 if side > 0 else s[1] <= c + 1)]
            if not rs:
                widths.append(np.nan); inner.append(np.nan); continue
            s = min(rs, key=lambda s: abs(s[0] - c) if side > 0 else abs(s[1] - c))
            widths.append(s[1] - s[0]); inner.append(s[0] if side > 0 else s[1])
        widths, inner = np.array(widths, float), np.array(inner, float)
        med = np.nanmedian(widths)

        def leg_x(y):
            r = int(to_px(0, y)[1]) - (crotch_r + 2)
            r = int(np.clip(r, 0, len(inner) - 1))
            lo, hi = max(0, r - 6), min(len(inner), r + 7)
            i, w = np.nanmedian(inner[lo:hi]), min(np.nanmedian(widths[lo:hi]), 1.25 * med)
            return to_xy(i + side * w / 2, 0)[0]
        ankle_y = .09 * crotch_y
        knee_y = ankle_y + .55 * (crotch_y - ankle_y)
        hip_y = crotch_y + .04
        L[tag + '_hip'] = (cx + side * .5 * abs(leg_x(crotch_y - .03) - cx) + side * .01, hip_y)
        L[tag + '_knee'] = (leg_x(knee_y), knee_y)
        L[tag + '_ankle'] = (leg_x(ankle_y), ankle_y)
        L[tag + '_sole'] = (leg_x(.02), .005)
    for k, t in (('pelvis', 0), ('spine1', .33), ('spine2', .66), ('chest', 1)):
        L[k] = (cx, crotch_y + .04 + t * (shoulder_y - crotch_y - .04))
    head = top_y - shoulder_y
    L['neck'] = (cx, shoulder_y + .12 * head)
    L['chin'] = (cx, shoulder_y + .3 * head)
    L['head'] = (cx, shoulder_y + .6 * head)
    L['head_top'] = (cx, top_y - .004)
    # 3D positions: interior joints use the mid depth, extremities the surface.
    points = {}
    for k, (x, y) in L.items():
        if k.endswith('fingertip') or k == 'head_top':
            z = _depth(vertices, x, y, .02)
        else:
            z = _depth(vertices, x, y)
        points[k] = np.array([x, y, z])
    for tag in 'lr':
        foot = vertices[(vertices[:, 1] < .04) & (np.abs(vertices[:, 0] - points[tag + '_sole'][0]) < .05)]
        points[tag + '_toe'] = np.array([points[tag + '_sole'][0], .01, foot[:, 2].max()])
        points[tag + '_heel'] = np.array([points[tag + '_sole'][0], .01, foot[:, 2].min()])
    return points, mask


BONES = [('pelvis', 'spine1'), ('spine1', 'spine2'), ('spine2', 'chest'), ('chest', 'neck'), ('neck', 'chin'),
         ('chin', 'head'), ('head', 'head_top')] + [
    (f'{s}_{a}', f'{s}_{b}') for s in 'lr' for a, b in (
        ('shoulder', 'elbow'), ('elbow', 'wrist'), ('wrist', 'hand'), ('hand', 'fingertip'),
        ('hip', 'knee'), ('knee', 'ankle'), ('ankle', 'sole'), ('ankle', 'toe'), ('ankle', 'heel'))] + [
    ('chest', 'l_shoulder'), ('chest', 'r_shoulder'), ('pelvis', 'l_hip'), ('pelvis', 'r_hip')]


def control_points(points, per_bone=3, skip=()):
    """Joints plus evenly spaced samples along every bone, in a stable order.
    `skip` drops landmarks (and their bones) that other controls replace."""
    out = [points[k] for k in sorted(points) if k not in skip]
    for a, b in BONES:
        if a in skip or b in skip:
            continue
        for t in np.linspace(0, 1, per_bone + 2)[1:-1]:
            out.append(points[a] + t * (points[b] - points[a]))
    return np.array(out)


def draw(mask, points, path):
    img = cv2.cvtColor(mask.astype(np.uint8) * 160, cv2.COLOR_GRAY2BGR)
    for a, b in BONES:
        pa = tuple(int(v) for v in to_px(*points[a][:2])); pb = tuple(int(v) for v in to_px(*points[b][:2]))
        cv2.line(img, pa, pb, (0, 200, 255), 2)
    for k, p in points.items():
        cv2.circle(img, tuple(int(v) for v in to_px(*p[:2])), 5, (0, 0, 255), -1)
    cv2.imwrite(str(path), img)
