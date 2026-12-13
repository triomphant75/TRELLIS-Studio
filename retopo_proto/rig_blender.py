"""Bind the base cage and its subdivided version, keeping the static files intact."""
import bpy
import sys
import json
from pathlib import Path
import numpy as np
from mathutils import Vector

out = Path(sys.argv[sys.argv.index('--')+1]).resolve()
work = out/'work'
bpy.ops.wm.open_mainfile(filepath=str(out/'character.blend'))
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
cage = scene.objects['Character_base_cage']
body = scene.objects['Character']
cage.location.x = 0
eyes = [scene.objects['Eye_'+s] for s in 'LR']
rig = json.loads((work/'bones.json').read_text())
skin = np.load(work/'skin.npz')
names = [bone[0] for bone in rig]
bpy.ops.object.select_all(action='DESELECT')
for obj in [body,cage,*eyes]:
    obj.select_set(True)
bpy.context.view_layer.objects.active = body
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
bpy.ops.object.select_all(action='DESELECT')
arm = bpy.data.objects.new('Humanoid', bpy.data.armatures.new('Humanoid'))
scene.collection.objects.link(arm)
arm.show_in_front = True
bpy.context.view_layer.objects.active = arm
arm.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
bones = arm.data.edit_bones


def world(p):
    return Vector((p[0], -p[2], p[1]))


for name,parent,a,b in rig:
    bone = bones.new(name)
    bone.head, bone.tail = world(a), world(b)
    if parent:
        bone.parent = bones[parent]
for eye, side in zip(eyes, ['Left','Right']):
    bone = bones.new(side+'Eye')
    bone.parent = bones['Head']
    bone.head = sum((p.co for p in eye.data.vertices), Vector())/len(eye.data.vertices)
    bone.tail = bone.head + Vector((0,-.015*body.dimensions.z,0))
    eye.vertex_groups.new(name=bone.name).add(list(range(len(eye.data.vertices))),1.,'REPLACE')
bpy.ops.object.mode_set(mode='OBJECT')

for obj in [cage,body]:
    for name in names:
        obj.vertex_groups.new(name=name)
for i,(ids,weights) in enumerate(zip(skin['ids'],skin['weights'])):
    for idx,weight in zip(ids,weights):
        if weight>1e-8:
            cage.vertex_groups[int(idx)].add([i],float(weight),'REPLACE')

# Evaluate the same Catmull-Clark stencil used to build fitted_sub.obj.
evaluated = cage.evaluated_get(bpy.context.evaluated_depsgraph_get())
sub = evaluated.data
if len(sub.vertices)!=len(body.data.vertices):
    raise ValueError('Subdivision vertex count mismatch')
with (work/'fitted_sub.obj').open() as stream:
    coords = np.array([list(map(float,line.split()[1:4])) for line in stream if line.startswith('v ')])
if not np.allclose(np.array([v.co[:] for v in sub.vertices]), coords[:,[0,2,1]]*[1,-1,1], atol=2e-6):
    raise ValueError('Subdivision vertex order mismatch')
for v in sub.vertices:
    groups = sorted(v.groups,key=lambda g:g.weight,reverse=True)[:4]
    total = sum(g.weight for g in groups)
    if not total:
        raise ValueError(f'No weights at {v.index}')
    for g in groups:
        body.vertex_groups[g.group].add([v.index],g.weight/total,'REPLACE')
for obj in [cage,body,*eyes]:
    obj.parent = arm
    mod = obj.modifiers.new('Skin','ARMATURE')
    mod.object = arm
    obj.modifiers.move(len(obj.modifiers)-1,0)
cage.hide_render = True
cage.hide_set(True)
scene.objects['Generated_source'].hide_set(True)
bpy.ops.object.select_all(action='DESELECT')
for obj in [arm,body,*eyes]:
    obj.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(out/'character_rigged.blend'))
bpy.ops.export_scene.gltf(filepath=str(out/'character_rigged.glb'), export_format='GLB', use_selection=True,
                          export_animations=False, export_skins=True)
print('RIG EXPORTED',len(arm.data.bones),'bones')
