"""Split the skinned outer surface into independently selectable parts."""
from pathlib import Path
import json
import sys
import bpy
import bmesh
import numpy as np

out = Path(sys.argv[-1]).resolve()
path = out/'character_rigged_extras.blend'
if (out/'work/attachment_count.txt').read_text()=='0':
    path = out/'character_rigged.blend'
bpy.ops.wm.open_mainfile(filepath=str(path))
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
body = scene.objects['Character']
arm = scene.objects['Humanoid']
labels = np.load(out/'work/garments.npy')
assert len(labels)==len(body.data.polygons)
group_names = ('Character','UpperGarment','LowerGarment','Footwear')
parts = []
eyes = [arm.data.bones[s+'Eye'].head_local for s in ('Left','Right')]
center = (eyes[0]+eyes[1])*.5
span = (eyes[0]-eyes[1]).length
for obj in list(scene.objects):
    if not obj.name.startswith('Extra_'):
        continue
    xyz = np.array([v.co[:] for v in obj.data.vertices])
    x,depth,z = (xyz.mean(0)-np.array(center))/span
    if obj.name.startswith('Extra_Spine2'):
        category = 'CollarDetail'
    elif obj.name.startswith('Extra_Hips'):
        category = 'BeltAttachment'
    elif depth<0 and abs(x)<.94 and -1.7<z<-.32:
        category = 'FacialHair'
    elif depth<0 and abs(x)<.98 and -.1<z<.48:
        category = 'Brow'
    elif depth<0 and abs(x)>.94 and z<-.9:
        category = 'SideLocks'
    else:
        category = 'Hair'
    obj.name = category+'_'+obj.name.rsplit('_',1)[1]
    obj.data.name = obj.name
    parts.append(obj)

# Duplicate only boundary vertices. The same UVs, weights and smooth normals
# on both copies of a seam prevent cracks and shading changes.
original = bmesh.new()
original.from_mesh(body.data)
original.verts.index_update()
original.faces.index_update()
normals = [v.normal[:] for v in body.data.vertices]
total = 0
for k in sorted(np.unique(labels),reverse=True):
    piece = original.copy()
    piece.faces.index_update()
    piece.verts.index_update()
    retained = [v for v in piece.verts if any(labels[f.index]==k for f in v.link_faces)]
    smooth = [normals[v.index] for v in retained]
    bmesh.ops.delete(piece,geom=[f for f in piece.faces if labels[f.index]!=k],context='FACES')
    obj = body if k==0 else body.copy()
    if k:
        obj.data = body.data.copy()
        obj.name = obj.data.name = group_names[k]
        scene.collection.objects.link(obj)
    if k==1 and int((out/'work/garment_repair.txt').read_text())>0:
        mat = body.active_material.copy()
        mat.name = 'UpperGarment'
        obj.data.materials[0] = mat
        tex = next(node for node in mat.node_tree.nodes if node.type=='TEX_IMAGE')
        tex.image = bpy.data.images.load(str(out/'garment_color.png'))
        tex.image.pack()
    piece.to_mesh(obj.data)
    piece.free()
    obj.data.update()
    assert len(smooth)==len(obj.data.vertices)
    obj.data.normals_split_custom_set_from_vertices(smooth)
    total += len(obj.data.polygons)
    parts.append(obj)
original.free()
assert total==len(labels)
bpy.ops.object.select_all(action='DESELECT')
for obj in [arm,scene.objects['Eye_L'],scene.objects['Eye_R'],*parts]:
    obj.select_set(True)
bpy.context.view_layer.objects.active = arm
report = {o.name:len(o.data.polygons) for o in parts}
(out/'parts.json').write_text(json.dumps(report,indent=2))
print('PARTS', report)
bpy.ops.wm.save_as_mainfile(filepath=str(out/'character_parts.blend'))
bpy.ops.export_scene.gltf(filepath=str(out/'character_parts.glb'), export_format='GLB', use_selection=True,
                          export_animations=False, export_skins=True)
