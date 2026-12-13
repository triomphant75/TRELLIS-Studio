"""MakeHuman CC0 base mesh ("body" group) as an animation-ready quad template.

Coordinates are returned Y-up, facing +Z, character's left on +X (the glTF
convention TRELLIS outputs use), normalised to feet at y=0 and height 1.
"""
from pathlib import Path
import numpy as np

BASE = Path(__file__).with_name('makehuman_base.obj')


def load_template(path=BASE):
    verts, uvs = [], []
    body_faces, body_uv_faces = [], []
    group = None
    joints = {}
    for line in Path(path).read_text(encoding='utf-8', errors='replace').splitlines():
        if line.startswith('v '):
            verts.append([float(v) for v in line.split()[1:4]])
        elif line.startswith('vt '):
            uvs.append([float(v) for v in line.split()[1:3]])
        elif line.startswith('g '):
            group = line[2:].strip()
        elif line.startswith('f '):
            items = [p.split('/') for p in line.split()[1:]]
            vi = [int(p[0]) - 1 for p in items]
            if group == 'body':
                body_faces.append(vi)
                body_uv_faces.append([int(p[1]) - 1 for p in items])
            elif group and group.startswith('joint-'):
                joints.setdefault(group[6:], set()).update(vi)
    verts = np.asarray(verts, dtype=np.float64)
    faces = np.asarray(body_faces, dtype=np.int64)
    if faces.shape[1] != 4:
        raise ValueError('The template body must be all quads.')
    used = np.unique(faces)
    remap = -np.ones(len(verts), dtype=np.int64)
    remap[used] = np.arange(len(used))
    body = verts[used]
    joint_pos = {k: verts[sorted(v)].mean(axis=0) for k, v in joints.items()}
    # Normalise: feet on the ground, height 1, centred on x/z.
    lo, hi = body.min(axis=0), body.max(axis=0)
    height = hi[1] - lo[1]
    offset = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
    body = (body - offset) / height
    joint_pos = {k: (v - offset) / height for k, v in joint_pos.items()}
    return dict(vertices=body, quads=remap[faces], uvs=np.asarray(uvs), uv_quads=np.asarray(body_uv_faces),
                joints=joint_pos)


def quads_to_tris(quads):
    return np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])


def _rotation(axis, angle):
    axis = axis / np.linalg.norm(axis)
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + np.sin(angle) * k + (1 - np.cos(angle)) * k @ k


def close_fingers(t, amount=.85, sigma=.003, reach=.02):
    """Bring the template's spread fingers together, as a rigging rest pose.

    Generated characters mostly hold their fingers together; the MakeHuman
    base spreads them. Each finger turns about its knuckle towards the middle
    finger (the thumb stays), skinned by distance to the joint chains and
    fading out towards the palm. Returns new vertices; joints are updated.
    """
    v = t['vertices'].copy()
    j = t['joints']
    for side in 'lr':
        chains = {k: np.array([j[f'{side}-finger-{k}-{i}'] for i in range(1, 5)]) for k in range(1, 6)}
        ref = chains[3][-1] - chains[3][0]
        ref /= np.linalg.norm(ref)
        dist, ramps, rots = [], [], []
        for k, c in chains.items():
            pts = np.vstack([c, c[-1] + .6 * (c[-1] - c[-2])])
            best = np.full(len(v), np.inf)
            for a, b in zip(pts[:-1], pts[1:]):
                ab = b - a
                s = np.clip(((v - a) @ ab) / (ab @ ab), 0, 1)
                best = np.minimum(best, np.linalg.norm(v - (a + s[:, None] * ab), axis=1))
            seg = c[1] - c[0]
            along = ((v - c[0]) @ seg) / (seg @ seg)  # 0 at the knuckle, 1 at the next joint
            dist.append(best)
            ramps.append(np.clip((along + .3) / .6, 0, 1) * np.clip((reach - best) / (.5 * reach), 0, 1))
            d = (c[-1] - c[0]) / np.linalg.norm(c[-1] - c[0])
            axis = np.cross(d, ref)
            angle = np.arcsin(np.clip(np.linalg.norm(axis), 0, 1)) * amount if k not in (1, 3) else 0.
            rots.append(_rotation(axis, angle) if angle > 1e-6 else np.eye(3))
        dist = np.array(dist)
        # Soft nearest-finger assignment (webbing between two fingers blends them).
        logits = -(dist / sigma) ** 2
        p = np.exp(logits - logits.max(0))
        p /= p.sum(0)
        w = p * np.array(ramps)
        out = v * (1 - w.sum(0))[:, None]
        for (k, c), wk, rot in zip(chains.items(), w, rots):
            out += wk[:, None] * ((v - c[0]) @ rot.T + c[0])
            for i in range(1, 5):
                j[f'{side}-finger-{k}-{i}'] = (j[f'{side}-finger-{k}-{i}'] - c[0]) @ rot.T + c[0]
        v = out
    return v


if __name__ == '__main__':
    t = load_template()
    v = t['vertices']
    print('verts', len(v), 'quads', len(t['quads']), 'uvs', len(t['uvs']))
    print('bounds', v.min(0).round(3), v.max(0).round(3))
    for name in ('head', 'neck', 'l-shoulder', 'r-shoulder', 'l-elbow', 'l-hand', 'pelvis', 'l-upper-leg', 'l-knee', 'l-ankle'):
        if name in t['joints']:
            print(name, t['joints'][name].round(3))
    feet = v[v[:, 1] < .03]
    print('feet z range (toes should be +z):', feet[:, 2].min().round(3), feet[:, 2].max().round(3))
