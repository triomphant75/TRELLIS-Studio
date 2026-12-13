"""Fit the MakeHuman quad template onto a generated character.

usage: python fit.py model.glb out_dir
Writes out_dir/fitted_tps.obj (coarse) and out_dir/fitted.obj (final), with the
template's quads and UVs, in the generated model's coordinates.
"""
import sys
import time
from pathlib import Path
import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import factorized
from scipy.spatial import cKDTree
from scipy.interpolate import RBFInterpolator
import trimesh
from template import load_template, quads_to_tris, close_fingers
from landmarks import detect, control_points
from face_landmarks import detect_face
from deform import smooth_fit

FACE = ('r_eye', 'l_eye', 'nose_tip', 'r_mouth', 'l_mouth')


def write_obj(path, vertices, t):
    with open(path, 'w', encoding='utf-8') as f:
        f.write('# MakeHuman CC0 topology fitted by the TRELLIS Studio retopo prototype\n')
        f.writelines(f'v {x:.6f} {y:.6f} {z:.6f}\n' for x, y, z in vertices)
        f.writelines(f'vt {u:.6f} {v:.6f}\n' for u, v in t['uvs'])
        for q, uq in zip(t['quads'], t['uv_quads']):
            f.write('f ' + ' '.join(f'{a + 1}/{b + 1}' for a, b in zip(q, uq)) + '\n')


def normalise(v):
    lo, hi = v.min(0), v.max(0)
    scale = hi[1] - lo[1]
    offset = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
    return (v - offset) / scale, scale, offset


def nose_tip(v, points):
    """Most forward point of the face, between the chin and the top of the head."""
    head = v[(v[:, 1] > points['chin'][1]) & (v[:, 1] < points['head_top'][1] - .03) & (np.abs(v[:, 0]) < .03)]
    return head[np.argmax(head[:, 2])]


def hand_frame(points, wrist, tip, thumb=None):
    """Local frame of a hand from its surface points.

    a: wrist -> fingertips; w: across the knuckles, oriented to the thumb side
    (towards `thumb` when given, otherwise towards the front, +Z: hanging or
    T-posed hands usually point their thumbs forwards); k = a x w.
    Returns the frame, the extents along it, and the selected points.
    """
    axis = tip - wrist
    length = np.linalg.norm(axis)
    a = axis / length
    rel = points - wrist
    s = rel @ a / length
    radial = rel - np.outer(rel @ a, a)
    sel = (s > .05) & (s < 1.15) & (np.linalg.norm(radial, axis=1) < .6 * length)
    rad = radial[sel]
    evals, evecs = np.linalg.eigh(np.cov(rad.T))
    w = evecs[:, 2] - (evecs[:, 2] @ a) * a
    w /= np.linalg.norm(w)
    if thumb is not None:
        w *= np.sign((thumb - wrist) @ w)
    elif abs(w[2]) > .3:
        w *= np.sign(w[2])
    k = np.cross(a, w)
    frame = np.stack([a, w, k], axis=1)
    proj = rel[sel] @ frame
    extent = np.percentile(proj, 98, axis=0) - np.percentile(proj, 2, axis=0)
    return frame, extent, sel


def template_hand(t, side):
    """Wrist joint and middle fingertip of the template hand.

    The template's fingers point forwards, so its front silhouette sees them
    a third too short: the template hand is measured on its joints instead."""
    return t['joints'][f'{side}-hand'], t['joints'][f'{side}-finger-3-4']


def farthest_points(p, count):
    """Indices of `count` points of p spread evenly (fingertips included)."""
    idx = [0]
    d = np.linalg.norm(p - p[0], axis=1)
    for _ in range(count - 1):
        idx.append(int(np.argmax(d)))
        d = np.minimum(d, np.linalg.norm(p - p[idx[-1]], axis=1))
    return np.array(idx)


# Palm, fingers and fingertips, as fractions of the wrist-to-fingertip length
# (the thumb sits between the first two and would widen the measure).
HAND_BANDS = ((.15, .35), (.55, .75), (.75, .95))


def band_extents(points, wrist, frame, length):
    """Width and thickness of a hand across each of HAND_BANDS (nan if empty)."""
    loc = (points - wrist) @ frame
    s = loc[:, 0] / length
    near = np.linalg.norm(loc[:, 1:], axis=1) < .6 * length
    out = np.full((len(HAND_BANDS), 2), np.nan)
    for i, (lo, hi) in enumerate(HAND_BANDS):
        b = near & (s > lo) & (s < hi)
        if b.sum() >= 10:
            out[i] = np.percentile(loc[b, 1:], 98, axis=0) - np.percentile(loc[b, 1:], 2, axis=0)
    return out


def hand_controls(t, pg, target_pts, count=40):
    """Template hand points re-posed onto the character's hand.

    Generated hands rarely match the template pose (palm orientation, spread
    fingers). Rotating and scaling the template hand into the character's hand
    frame keeps every finger loop intact; fitting fingers one by one flattens
    them. The thin-plate warp spreads the resulting twist along the forearm.
    """
    v = t['vertices']
    src, dst = [], []
    for side in 'lr':
        wt, tt = template_hand(t, side)
        wg, tg = pg[side + '_wrist'], pg[side + '_fingertip']
        thumb = t['joints'][f'{side}-finger-1-2']
        ft, et, sel_t = hand_frame(v, wt, tt, thumb)
        fg, eg, _ = hand_frame(target_pts, wg, tg)
        # Without thumb evidence, keep the turn under 90 degrees.
        if abs(fg[2, 1]) <= .3 and fg[:, 1] @ ft[:, 1] < 0:
            fg[:, 1:] *= -1
        # Length from wrist to fingertip; width and thickness from the surface,
        # band by band (stylised hands are chunky all along). Curled fingers
        # look thick: the thickness stays close to the width.
        lt, lg = np.linalg.norm(tt - wt), np.linalg.norm(tg - wg)
        across = np.nanmedian(band_extents(target_pts, wg, fg, lg) / band_extents(v, wt, ft, lt), axis=0)
        across = np.where(np.isfinite(across), across, eg[1:] / et[1:])
        scale = np.array([lg / lt, across[0], min(across[1], 1.25 * across[0])])
        idx = np.flatnonzero(sel_t)
        idx = idx[farthest_points(v[idx], count)]
        local = (v[idx] - wt) @ ft
        src.append(v[idx])
        dst.append(wg + (local * scale) @ fg.T)
        turn = np.degrees(np.arccos(np.clip((np.trace(fg @ ft.T) - 1) / 2, -1, 1)))
        print(f'{side} hand: turn {turn:.0f} deg, scale {np.round(scale, 2)}')
    return np.vstack(src), np.vstack(dst)


def hand_weights(t):
    """1 on the hands, fading to 0 just before the wrist."""
    v = t['vertices']
    h = np.zeros(len(v))
    for side in 'lr':
        w, tip = template_hand(t, side)
        axis = tip - w
        s = (v - w) @ axis / (axis @ axis)
        near = np.linalg.norm(v - (w + tip) / 2, axis=1) < .75 * np.linalg.norm(axis)
        h = np.maximum(h, near * np.clip((s + .15) / .2, 0, 1))
    return h


def mouth_controls(t, pt, pg):
    """Lip points moved as one rigid, uniformly scaled piece.

    Stylised chins stretch the face below the mouth; without these points the
    warp tears the lower lip away from the upper one and opens the mouth.
    """
    c0 = (pt['f_l_mouth'] + pt['f_r_mouth']) / 2
    c1 = (pg['f_l_mouth'] + pg['f_r_mouth']) / 2
    s = np.linalg.norm(pg['f_l_mouth'] - pg['f_r_mouth']) / np.linalg.norm(pt['f_l_mouth'] - pt['f_r_mouth'])
    # Depth from the nose: the detected corners may sit on a moustache.
    z1 = pg['f_nose_tip'][2] - s * (pt['f_nose_tip'][2] - c0[2])
    c1 = np.array([c1[0], c1[1], min(c1[2], z1)])
    v = t['vertices']
    lips = np.flatnonzero((np.linalg.norm(v - c0, axis=1) < .014) & (v[:, 2] > c0[2] - .006))
    lips = lips[::max(1, len(lips) // 12)]
    return v[lips], c1 + (v[lips] - c0) * s


def keep_mouth_whole(t, v_warp, v, inner=.022, outer=.035):
    """The two lips share no edge (the mouth slit separates them), so the fine
    fit can drag them apart. Restore the warped mouth and move it as one piece,
    blending into the fitted face around it."""
    d = np.linalg.norm(t['vertices'] - (t['joints']['mouth'] + [0, 0, .045]), axis=1)
    disp = v - v_warp
    ring = (d > inner) & (d < outer)
    shift = disp[ring].mean(0)
    a = np.clip((d - inner) / (outer - inner), 0, 1)
    a = a * a * (3 - 2 * a)
    # The mouth cavity behind the lips travels with them.
    cavity = mouth_cavity(t)
    a[cavity] = 0
    out = v.copy()
    band = (d < outer) | cavity
    out[band] = v_warp[band] + shift * (1 - a[band, None]) + disp[band] * a[band, None]
    # Shrink the cavity into a shallow pocket behind the lips, so a receding
    # neck under a big chin cannot let it poke through the skin.
    lips = d < .012
    centre = out[lips].mean(0)
    out[cavity] = centre + (out[cavity] - centre) * .35
    return out


def uniform_laplacian(n, quads):
    e = np.concatenate([quads[:, [i, (i + 1) % 4]] for i in range(4)])
    e = np.unique(np.sort(e, axis=1), axis=0)
    a = sp.coo_matrix((np.ones(len(e) * 2), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
    deg = np.asarray(a.sum(axis=1)).ravel()
    return (sp.diags(deg) - a).tocsr()


def mouth_cavity(t):
    m = t['joints']['mouth']
    v = t['vertices']
    return (np.linalg.norm(v - m, axis=1) < .03) & (v[:, 2] < m[2] + .045)


def interior_vertices(t):
    """Eye sockets and the mouth cavity: hidden surfaces that must not snap to the skin."""
    v, j = t['vertices'], t['joints']
    hide = mouth_cavity(t)
    for eye in ('l-eye', 'r-eye'):
        hide |= np.linalg.norm(v - j[eye], axis=1) < .0095
    m = j['mouth']
    # Inner lips (not facing forward) must not be pulled apart by a beard or a chin.
    n = trimesh.Trimesh(v, quads_to_tris(t['quads']), process=False).vertex_normals
    hide |= (np.linalg.norm(v - (m + [0, 0, .045]), axis=1) < .02) & (n[:, 2] < .5)
    return hide


def outer_faces(vertices, faces, voxel=1 / 300, step=4, dilation=2):
    """Faces whose front side looks at the outside air.

    TRELLIS meshes are double shells (an outward and an inward copy of each
    surface); the inward copy, and any hidden geometry, must not attract the
    template. The surface is voxelised, the outside air flood-filled from the
    border, and a face is kept when a point slightly in front of it is outside.
    """
    from scipy import ndimage
    mesh = trimesh.Trimesh(vertices, faces, process=False)
    lo = vertices.min(0) - 8 * voxel
    shape = np.ceil((vertices.max(0) + 8 * voxel - lo) / voxel).astype(int)
    count = int(mesh.area / voxel ** 2 * 6)
    pts, _ = trimesh.sample.sample_surface(mesh, count, seed=2)
    grid = np.zeros(shape, bool)
    ijk = np.floor((np.concatenate([pts, vertices]) - lo) / voxel).astype(int)
    grid[ijk[:, 0], ijk[:, 1], ijk[:, 2]] = True
    # A thick wall: finer voxels let the flood fill leak inside the double shell.
    grid = ndimage.binary_dilation(grid, iterations=dilation)
    labels, _ = ndimage.label(~grid)
    border = np.unique(np.concatenate([labels[[0, -1]].ravel(), labels[:, [0, -1]].ravel(), labels[:, :, [0, -1]].ravel()]))
    outside = np.isin(labels, border[border > 0])
    probe = mesh.triangles_center + mesh.face_normals * step * voxel
    ijk = np.clip(np.floor((probe - lo) / voxel).astype(int), 0, shape - 1)
    return outside[ijk[:, 0], ijk[:, 1], ijk[:, 2]]


def register(v, quads, tris, target_pts, target_nrm, weight, reach, landmarks, schedule, anchor=None):
    """weight: per-vertex data weight (0 = hidden); reach: per-vertex search radius;
    anchor: optional (per-vertex weight, positions) holding parts where they are.
    Unanchored parts without data follow their neighbours: a free hand fans
    out when the fitted wrist around it widens."""
    n = len(v)
    lap = uniform_laplacian(n, quads)
    delta = lap @ v
    tree = cKDTree(target_pts)
    lm_idx, lm_pos = landmarks
    aw, apos = anchor if anchor is not None else (np.zeros(n), np.zeros((n, 3)))
    for alpha, iters, shrink in schedule:
        for _ in range(iters):
            nrm = trimesh.Trimesh(v, tris, process=False).vertex_normals
            d, idx = tree.query(v, k=16)
            ok = (target_nrm[idx] * nrm[:, None, :]).sum(-1) > .2  # same-facing surfaces only
            ok &= d < (reach * shrink)[:, None]
            # Move along the normal, not sideways: sliding makes spikes.
            disp = target_pts[idx] - v[:, None, :]
            along = np.abs((disp * nrm[:, None, :]).sum(-1)) / np.maximum(d, 1e-9)
            ok &= (along > .5) | (d < .002)
            first = np.where(ok.any(1), ok.argmax(1), 0)
            has = ok.any(1)
            corr = target_pts[idx[np.arange(n), first]]
            w = weight * has
            w[lm_idx] = 10.
            corr[lm_idx] = lm_pos
            a = sp.diags(w + aw) + alpha * (lap.T @ lap)
            solve = factorized(a.tocsc())
            rhs = w[:, None] * corr + aw[:, None] * apos + alpha * (lap.T @ delta)
            v = np.stack([solve(rhs[:, i]) for i in range(3)], axis=1)
    return v


def main(glb, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    (out/'face_depth.json').write_text('{}')
    t0 = time.time()
    t = load_template()
    # Rest pose with the fingers together, as most generated hands are.
    t['vertices'] = close_fingers(t)
    quads, tris = t['quads'], quads_to_tris(t['quads'])
    target = trimesh.load(glb, force='mesh')
    tv, scale, offset = normalise(np.asarray(target.vertices))
    pt, _ = detect(t['vertices'], tris)
    pg, _ = detect(tv, np.asarray(target.faces))
    write_obj(out / 'template_norm.obj', t['vertices'], t)
    ft, _ = detect_face((out / 'template_norm.obj').resolve(), t['vertices'], pt, 1., (0, 0, 0),
                        (out / 'face_template.png').resolve())
    if ft is None:
        raise RuntimeError('The face detector did not find the template face.')
    fg, _ = detect_face(Path(glb).resolve(), tv, pg, scale, offset, (out / 'face_target.png').resolve())
    face_keys = []
    if fg is not None and all(fg[k] is not None for k in FACE):
        for k in FACE:
            pt['f_' + k], pg['f_' + k] = ft[k], fg[k]
        face_keys = ['f_' + k for k in FACE]
        print(f'face found (score {fg["score"]:.2f})')
    else:
        pt['nose'], pg['nose'] = nose_tip(t['vertices'], pt), nose_tip(tv, pg)
        face_keys = ['nose']
        print('no face detected: nose tip only')
    # The character's outer skin (TRELLIS meshes are double shells).
    keep = outer_faces(tv, np.asarray(target.faces))
    print(f'outer surface: {keep.mean() * 100:.1f}% of faces {time.time() - t0:.1f}s')
    tgt = trimesh.Trimesh(tv, np.asarray(target.faces)[keep], process=False)
    pts, fi = trimesh.sample.sample_surface_even(tgt, 400000, seed=1)
    nrm = tgt.face_normals[fi]

    from wrist import locate, conform
    locate(pg, pts)
    np.savez(out/'arm_axes.npz', **{s+'_'+k:pg[s+'_'+k] for s in 'lr' for k in ('elbow','fingertip')})
    # Hands are re-posed as whole pieces from the wrist joint, so the chain
    # controls stop at the elbow (the silhouette wrist of the template sits
    # off its joint and would fight the hand controls).
    hand_keys = tuple(f'{s}_{k}' for s in 'lr' for k in ('wrist', 'hand', 'fingertip'))
    src, dst = control_points(pt, skip=hand_keys), control_points(pg, skip=hand_keys)
    hs, hd = hand_controls(t, pg, pts)
    src, dst = np.vstack([src, hs]), np.vstack([dst, hd])
    if 'f_l_mouth' in pt:
        ms, md = mouth_controls(t, pt, pg)
        src, dst = np.vstack([src, ms]), np.vstack([dst, md])
    print(f'landmarks ok ({len(src)} control points) {time.time() - t0:.1f}s')

    # 1. Coarse: thin-plate-spline warp driven by the skeleton control points.
    warp = RBFInterpolator(src, dst - src, kernel='thin_plate_spline', smoothing=1e-4, degree=1)
    v = t['vertices'] + warp(t['vertices'])
    from hand_pose import curl
    v = curl(t, warp, v, pts)
    write_obj(out / 'fitted_tps.obj', v * scale + offset, t)

    # 2. Fine: Laplacian-regularised non-rigid ICP, stiff to supple.
    hide = interior_vertices(t)
    weight = (~hide).astype(float)
    # Fingers keep the re-posed template shape: fitting them one by one onto
    # fused or curled generated fingers flattens them.
    hands = hand_weights(t)
    weight *= 1 - hands
    reach = np.full(len(v), .04)
    # Lower face: stay close to the warped template shape, so a moustache or a
    # beard in front of the mouth does not swallow the lips.
    mouth = t['joints']['mouth']
    # Known limit: when a chin juts as far as a moustache (stylised characters),
    # freeing only the lips (radius .022) fits the chin but buries the mouth.
    lower_face = (np.linalg.norm(t['vertices'] - (mouth + [0, 0, .04]), axis=1) < .035)
    # The mouth keeps the warped template shape as one piece: beards and
    # moustaches hide the real lips, and pulling them apart opens the mouth.
    weight[lower_face] = 0
    # refine.py reuses this trust map on the subdivided mesh.
    np.save(out / 'weight.npy', weight)
    np.save(out / 'hands.npy', hands)
    # Mouth corners only steer the coarse warp; eyes and nose are reliable pins.
    pins = [k for k in face_keys if 'mouth' not in k]
    lm_idx = np.array([int(np.argmin(np.linalg.norm(t['vertices'] - pt[k], axis=1))) for k in pins], dtype=int)
    lm_pos = np.array([pg[k] for k in pins]).reshape(-1, 3)
    schedule = [(30, 4, 1.), (10, 4, 1.), (4, 4, .6), (1.5, 4, .4), (.6, 4, .3)]
    v_warp = v.copy()
    # The re-posed hands stay where the warp put them.
    v = register(v, quads, tris, pts, nrm, weight, reach, (lm_idx, lm_pos), schedule, anchor=(5 * hands, v_warp))
    v = keep_mouth_whole(t, v_warp, v)
    v = smooth_fit(v_warp, v, [(.04, 4), (.02, 4), (.01, 3), (.006, 2)])

    v = conform(v, pts, pg)
    # Eyeballs: the template's sockets wrap them; centre and radius from the fitted sockets.
    import json
    eyes = {}
    for side in ('l', 'r'):
        joint = t['joints'][side + '-eye']
        sock = np.linalg.norm(t['vertices'] - joint, axis=1) < .0095
        c0, c1 = t['vertices'][sock].mean(0), v[sock].mean(0)
        r0 = np.median(np.linalg.norm(t['vertices'][sock] - c0, axis=1))
        r1 = np.median(np.linalg.norm(v[sock] - c1, axis=1))
        ratio = r1 / r0
        # Carry the true eye centre and radius through the socket's deformation.
        centre = c1 + (joint - c0) * ratio
        radius = np.min(np.linalg.norm(t['vertices'][sock] - joint, axis=1)) * ratio * .97
        eyes[side] = dict(centre=(centre * scale + offset).tolist(), radius=float(radius * scale))
    if fg is not None and 'f_l_mouth' in pg:
        from face_depth import improve
        eye_positions = (np.array([e['centre'] for e in eyes.values()])-offset)/scale
        v = improve(target, tv, v, eye_positions, out)
    write_obj(out / 'fitted.obj', v * scale + offset, t)
    lips = np.linalg.norm(v[467] - v[493]) / np.linalg.norm(t['vertices'][467] - t['vertices'][493])
    print(f'lip gap ratio {lips:.2f} (1.0 = template mouth)')
    (out / 'eyes.json').write_text(json.dumps(eyes, indent=1))
    dist, _ = cKDTree(pts).query(v[~hide])
    print(f'fit done {time.time() - t0:.1f}s  median gap {np.median(dist) * 100:.2f}% height, '
          f'95th {np.percentile(dist, 95) * 100:.2f}%, max {dist.max() * 100:.2f}%  hidden verts {hide.sum()}')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
