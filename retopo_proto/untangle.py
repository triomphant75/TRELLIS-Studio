"""Blender guard against residual self-intersections after smooth fitting."""
from mathutils.bvhtree import BVHTree


def check_mesh(obj):
    mesh = obj.data
    faces = [f.vertices[:] for f in mesh.polygons]
    tree = BVHTree.FromPolygons([v.co[:] for v in mesh.vertices], faces)
    count = sum(1 for a,b in tree.overlap(tree)
                if a < b and set(faces[a]).isdisjoint(faces[b]))
    if count:
        raise ValueError(f'{obj.name}: {count} intersecting face pairs after fitting')
    print('CHECKED', obj.name, 'no nonadjacent intersections')
