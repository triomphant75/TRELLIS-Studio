"""Snap a subdivided fitted mesh back onto the generated surface.
usage: python refine.py model.glb in_sub.obj out.obj
Subdivision shrinks the shape; a short, stiff registration restores it while
keeping the loops evenly spaced.
"""
import sys
from pathlib import Path
import numpy as np
import trimesh
from scipy.spatial import cKDTree
import fit
from deform import smooth_fit
from objio import read_obj, write_obj
from template import quads_to_tris

glb, src, dst = sys.argv[1:4]
target = trimesh.load(glb, force='mesh')
tv, scale, offset = fit.normalise(np.asarray(target.vertices))
faces = np.asarray(target.faces)
keep = fit.outer_faces(tv, faces)
tgt = trimesh.Trimesh(tv, faces[keep], process=False)
pts, fi = trimesh.sample.sample_surface_even(tgt, 800000, seed=1)
nrm = tgt.face_normals[fi]
v, f, vt, ft = read_obj(src)
v = (v - offset) / scale
# Keep the base fit's trust map (fit.py writes it): hidden areas, hands and the
# lower face stay as the base fit placed them. Each subdivided vertex inherits
# the weight of its nearest fitted base vertex.
fitted_base, *_ = read_obj(src.replace('_sub.obj', '.obj'))
_, near = cKDTree((fitted_base - offset) / scale).query(v)
weight = np.load(Path(src).with_name('weight.npy'))[near]
hands = np.load(Path(src).with_name('hands.npy'))[near]
reach = np.full(len(v), .012)
schedule = [(8, 3, 1.), (3, 3, .7), (1, 3, .5)]
goal = fit.register(v, f, quads_to_tris(f), pts, nrm, weight, reach, (np.zeros(0, int), np.zeros((0, 3))), schedule,
                 anchor=(5 * hands, v.copy()))
v = smooth_fit(v, goal, [(.012, 2), (.006, 2)])
from wrist import conform
with np.load(Path(src).with_name('arm_axes.npz')) as axes:
    v = conform(v, pts, axes)
dist, _ = cKDTree(pts).query(v[weight > 0])
print(f'refined {len(v)} verts: median gap {np.median(dist) * 100:.3f}% height, 95th {np.percentile(dist, 95) * 100:.2f}%')
for name, mask in [('all', np.ones(len(v),bool)), ('hands', hands > .5)]:
    if mask.any():
        gap = cKDTree(pts).query(v[mask])[0] * 100
        print(f'refined {name} median {np.median(gap):.3f}% p95 {np.percentile(gap,95):.3f}%')
write_obj(dst, v * scale + offset, f, vt, ft, 'MakeHuman CC0 topology, subdivided and refitted')
