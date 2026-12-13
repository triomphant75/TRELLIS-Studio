"""Bounded hand pose search, with a neutral fallback for ambiguous targets."""
import numpy as np
from scipy.spatial import cKDTree
from template import _rotation


def curl(t, warp, v, samples):
    out = v.copy()
    for side, sign in [('l', 1), ('r', -1)]:
        chain = np.array([t['joints'][f'{side}-finger-{k}-{i}']
                          for k in range(1,6) for i in range(1,5)])
        joints = (chain + warp(chain)).reshape(5,4,3)
        base = joints[1:,1].mean(0)
        axis = joints[1,1] - joints[4,1]
        forward = joints[2,-1] - joints[2,0]
        length = np.linalg.norm(forward)
        forward /= length
        # The thumb and palm stay fixed. A continuous bend avoids a hard
        # boundary between neighbouring fingers on mitten-like targets.
        along = (v-base) @ forward
        ids = np.flatnonzero((along > -.3*length) & (np.linalg.norm(v-base,axis=1)<1.3*length))
        local = samples[np.linalg.norm(samples-base,axis=1)<1.3*length]
        if len(local)<100 or len(ids)<100:
            continue
        tree = cKDTree(local)
        thumb = cKDTree(joints[0]).query(v[ids])[0]
        w = np.clip(along[ids]/(.45*length)+.5,0,1)*np.clip(thumb/(.3*length)-.7,0,1)
        def pose(angle):
            rotated = (v[ids]-base) @ _rotation(axis, -sign*np.deg2rad(angle)).T + base
            return v[ids] + w[:,None]*(rotated-v[ids])
        def error(p):
            return np.mean(tree.query(p)[0]) + np.mean(cKDTree(p).query(local)[0])
        before = error(v[ids])
        score, angle = min((error(pose(a)), a) for a in range(0, 36, 5))
        if score < .98*before:
            out[ids] = pose(angle)
            print(f'{side} hand: bend {angle} degrees, local Chamfer {before:.5f} -> {score:.5f}')
    return out
