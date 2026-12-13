"""Experimental rigid attachments from protruding islands of the textured source."""
import bpy
import bmesh
import json
import numpy as np
import sys
from pathlib import Path
from mathutils.bvhtree import BVHTree
from mathutils import Vector

out = Path(sys.argv[-1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(out/'character_rigged.blend'))
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
body = scene.objects['Character']
arm = scene.objects['Humanoid']
source = scene.objects['Generated_source']
h = body.dimensions.z
z0 = min(p.co.z for p in body.data.vertices)
tree = BVHTree.FromObject(body, bpy.context.evaluated_depsgraph_get())
bm = bmesh.new()
bm.from_mesh(source.data)
matrix = source.matrix_world.copy()
matrix.translation.x -= .6*source.dimensions.z
bm.transform(matrix)
bmesh.ops.remove_doubles(bm, verts=list(bm.verts),dist=h*1e-6)
bm.verts.index_update()
gap = []
for v in bm.verts:
    p,n,_,d = tree.find_nearest(v.co)
    gap.append(d/h if (v.co-p).dot(n)>0 else 0)
faces = {f for f in bm.faces if min(gap[v.index] for v in f.verts)>.002}
chest = set()
colour_path = out/'work/face_depth.json'
if colour_path.exists() and json.loads(colour_path.read_text()) and bm.loops.layers.uv.active and source.active_material and source.active_material.node_tree:
    data = json.loads(colour_path.read_text())
    skin,hair = np.array(data['skin']),np.array(data['hair'])
    eyes = [arm.data.bones[s+'Eye'].head_local for s in ('Left','Right')]
    center = (eyes[0]+eyes[1])*.5
    span = (eyes[0]-eyes[1]).length
    from mathutils.kdtree import KDTree
    samples = np.load(out/'work/face_samples.npz')
    points,colors = samples['points'],samples['rgb'].astype(float)
    colors /= np.maximum(colors.sum(1,keepdims=True),1)
    colour_tree = KDTree(len(points))
    for i,(px,py,pz) in enumerate(points):
        if py>center.z-4.8*span:
            colour_tree.insert((px,-pz,py),i)
    colour_tree.balance()
    chest = set()
    original_surface = BVHTree.FromBMesh(bm)
    neck = arm.data.bones['Neck'].head_local
    for f in bm.faces:
        p = f.calc_center_median()
        x,y,z = (p-neck)/h
        if not (abs(x)<.053 and y<-.035 and -.085<z<-.005 and f.normal.y<-.02):
            continue
        indices = [colour_tree.find(v.co)[1] for v in f.verts]
        c = colors[indices].mean(0)
        # Keep high-chroma trim and dark straps near the centre of the collar.
        if c[0]-c[2]<.085 or (c[0]-c[1]<.067 and abs(x)>.022):
            continue
        hit = original_surface.ray_cast(p-Vector((0,h,0)),Vector((0,1,0)))
        if hit[0] is not None and (hit[0]-p).length<.001*h:
            chest.add(f)
    faces.update(chest)
    for f in bm.faces:
        x,y,z = (f.calc_center_median()-center)/span
        if abs(x)>1.02 or y>.1 or not -1.65<z<.72:
            continue
        chroma = colors[[colour_tree.find(v.co)[1] for v in f.verts]].mean(0)
        if np.linalg.norm(chroma-skin)<np.linalg.norm(chroma-hair):
            faces.discard(f)
        elif min(gap[v.index] for v in f.verts)>.00025:
            faces.add(f)
parts = []
while faces:
    seed = faces.pop()
    component = [seed]
    for f in component:
        for edge in f.edges:
            for neighbor in edge.link_faces:
                if neighbor in faces and (neighbor in chest)==(f in chest):
                    faces.remove(neighbor)
                    component.append(neighbor)
    if seed in chest:
        if len(component)>=12:
            parts.append(('Spine2',component))
        continue
    if len(component)<60:
        continue
    verts = {v for f in component for v in f.verts}
    peak = max(gap[v.index] for v in verts)
    if peak<.003:
        continue
    center = sum((v.co for v in verts), Vector())/len(verts)
    low = (min(v.co.z for v in verts)-z0)/h
    high = (max(v.co.z for v in verts)-z0)/h
    if peak < .015 and low < .9:
        continue
    # Keep only islands in the head region or elongated pieces hanging from the belt.
    if high>.84 and low>.68:
        bone = 'Head'
    elif .38<high<.59 and (high-low>.10 or (low>.44 and high-low>.04 and peak>.018)) and abs(center.x-arm.data.bones['Hips'].head_local.x)<.22*h:
        bone = 'Hips'
    else:
        continue
    parts.append((bone,component))
bpy.ops.object.select_all(action='DESELECT')
for obj in (body,arm,scene.objects['Eye_L'],scene.objects['Eye_R']):
    obj.select_set(True)
bm.faces.index_update()
hair_points = [[v.co.x,v.co.z,-v.co.y] for bone,component in parts if bone=='Head'
               for f in component for v in f.verts]
np.save(out/'work/head_attachments.npy',np.asarray(hair_points).reshape(-1,3))
source_regions = np.full(len(bm.faces),-1,dtype=np.int32)
for i,(bone,component) in enumerate(sorted(parts,key=lambda item:(-len(item[1]),min(f.index for f in item[1])))):
    source_regions[[f.index for f in component]] = i
    ids = {f.index for f in component}
    part = bm.copy()
    part.faces.index_update()
    bmesh.ops.delete(part, geom=[f for f in part.faces if f.index not in ids], context='FACES')
    if bone=='Spine2':
        # Seat trim just above the fitted chest, retaining source UVs and relief.
        shift = 0.
        for v in part.verts:
            p,n,_,d = tree.find_nearest(v.co)
            if (v.co-p).dot(n)<0:
                shift = max(shift,d)
        for v in part.verts:
            v.co.y -= min(shift+.001*h,.012*h)
    mesh = bpy.data.meshes.new(f'Extra_{bone}_{i}')
    part.to_mesh(mesh)
    part.free()
    for mat in source.data.materials:
        mesh.materials.append(mat)
    obj = bpy.data.objects.new(mesh.name,mesh)
    scene.collection.objects.link(obj)
    obj.parent = arm
    obj.vertex_groups.new(name=bone).add(list(range(len(mesh.vertices))),1.,'REPLACE')
    obj.modifiers.new('Skin','ARMATURE').object = arm
    obj.select_set(True)
np.save(out/'work/source_regions.npy',source_regions)
bm.free()
bpy.context.view_layer.objects.active = arm
(out/'work/attachment_count.txt').write_text(str(len(parts)))
print('EXTRAS',len(parts))
if parts:
    bpy.ops.wm.save_as_mainfile(filepath=str(out/'character_rigged_extras.blend'))
    bpy.ops.export_scene.gltf(filepath=str(out/'character_rigged_extras.glb'), export_format='GLB',
                              use_selection=True, export_animations=False, export_skins=True)
