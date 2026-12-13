"""Blender grip, elbow and blink demonstration for the fitted rig."""
import bpy
import bmesh
import sys
import json
import math
from mathutils import Vector, Quaternion
from pathlib import Path
import numpy as np

out = Path(sys.argv[sys.argv.index('--')+1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(out/'character_parts.blend'))
bpy.context.preferences.filepaths.save_version=0
scene=bpy.context.scene
arm=scene.objects['Humanoid']
body=scene.objects['Character']
eyes=json.loads((out/'work/eyes.json').read_text())
scene.frame_start,scene.frame_end=1,96
scene.render.fps=24
scene.render.fps_base=1
sys.path.insert(0,str(Path(__file__).resolve().parent))
from blink_rig import setup
keys=setup(scene,body,eyes)

# A short rounded grip. Its local Z axis lies across the four fingers.
hand=arm.data.bones['LeftHand']
mid=arm.data.bones['LeftHandMiddle1']
unit=(mid.tail_local-mid.head_local).length/.026
grip_center=mid.head_local+Vector((-.037,.003,.006))*unit
radius=.009*unit
bpy.ops.object.select_all(action='DESELECT')
bpy.ops.mesh.primitive_cylinder_add(vertices=48,radius=radius,depth=.145*unit,location=grip_center,
                                    rotation=(math.pi/2,0,0))
grip=bpy.context.object
grip.name='Grip'
mat=bpy.data.materials.new('Jade')
mat.diffuse_color=(.03,.42,.4,1)
mat.use_nodes=True
p=mat.node_tree.nodes.get('Principled BSDF')
p.inputs['Base Color'].default_value=mat.diffuse_color
p.inputs['Roughness'].default_value=.35
grip.data.materials.append(mat)
mod=grip.modifiers.new('Rounded rims','BEVEL')
mod.width=.003*unit
mod.segments=4
bpy.ops.object.modifier_apply(modifier=mod.name)
bpy.context.view_layer.update()
rest=grip.matrix_world.copy()
grip.parent=arm
grip.parent_type='BONE'
grip.parent_bone='LeftHand'
grip.matrix_world=rest

def rotate(name,axis,degrees):
    bone=arm.pose.bones[name]
    direction=bone.bone.matrix_local.to_quaternion().inverted() @ Vector(axis).normalized()
    bone.rotation_mode='QUATERNION'
    bone.rotation_quaternion=Quaternion(direction,math.radians(degrees))
    return bone


fingers=['Index','Middle','Ring','Pinky']
angles=[[24.8,73.8,55],[33.4,73.4,56.3],[23.7,69.7,50],[10.1,46.2,34.2]]
def close(amount):
    for digit,values in zip(fingers,angles):
        for i,degrees in enumerate(values,1):
            rotate('LeftHand'+digit+str(i),(0,1,0),amount*degrees)
    for i,angle in enumerate([20,34,32],1):
        rotate('LeftHandThumb'+str(i),(1,0,0),amount*angle)
        bone=arm.pose.bones["LeftHandThumb"+str(i)]
        bone.rotation_quaternion @= Quaternion(bone.bone.matrix_local.to_quaternion().inverted() @ Vector((0,1,0)),math.radians(16+.83*amount))


def pose(amount,flex):
    close(amount)
    rotate('LeftArm',(0,1,0),-18*flex)
    rotate('LeftForeArm',(-.78,-.63,0),82*flex)
    rotate('LeftHand',(0,1,0),9*flex)
    rotate('Head',(0,0,1),12*flex)
    rotate('RightForeArm',(1,0,0),-12*flex)
    bpy.context.view_layer.update()


def contact():
    obj=body.evaluated_get(bpy.context.evaluated_depsgraph_get())
    v=np.empty(3*len(obj.data.vertices),np.float32)
    obj.data.vertices.foreach_get('co',v)
    matrix=np.asarray(grip.matrix_world.inverted() @ body.matrix_world)
    local=v.reshape(-1,3) @ matrix[:3,:3].T+matrix[:3,3]
    distance=np.linalg.norm(local[:,:2],axis=1)-radius
    distance[abs(local[:,2])>.07*unit]=np.inf
    return [float(distance[ids].min()/unit) for ids in areas]


indices={g.index:g.name for g in body.vertex_groups}
regions={k:[] for k in fingers+['Thumb','Palm']}
for v in body.data.vertices:
    label=indices[max(v.groups,key=lambda g:g.weight).group]
    if label=='LeftHand':
        regions['Palm'].append(v.index)
    elif label.startswith('LeftHand'):
        regions[label[8:-1]].append(v.index)
areas=[np.asarray(ids) for ids in regions.values()]

for frame,amount,flex in [(1,0,0),(9,0,0),(26,1,0),(34,1,0),(54,1,1),(65,1,1),(81,1,0),(94,0,0),(96,0,0)]:
    pose(amount,flex)
    for bone in arm.pose.bones:
        if bone.name.startswith('LeftHand') or bone.name in ('LeftArm','LeftForeArm','Head','RightForeArm'):
            bone.keyframe_insert('rotation_quaternion',frame=frame)
scene.render.engine='BLENDER_WORKBENCH'
scene.display.shading.light='STUDIO'
scene.display.shading.color_type='TEXTURE'
scene.display.shading.show_specular_highlight=True
scene.render.resolution_x,scene.render.resolution_y=720,540
scene.render.resolution_percentage=100
cam=bpy.data.objects.new('ReviewCamera',bpy.data.cameras.new('ReviewCamera'))
scene.collection.objects.link(cam)
scene.camera=cam
cam.data.type='ORTHO'
def camera(center,width,view):
    view=Vector(view).normalized()
    cam.location=center+view*3
    cam.rotation_euler=(-view).to_track_quat('-Z','Y').to_euler()
    cam.data.ortho_scale=width


def shot(frame,kind):
    scene.frame_set(frame)
    if kind=='face':
        center=(arm.data.bones['RightEye'].head_local+arm.data.bones['LeftEye'].head_local)/2
        camera(center,.14*unit,(0,-1,0))
    elif kind=='hand':
        camera(grip.matrix_world.translation,.223*unit,(.17,-1,.12))
    elif kind=='palm':
        camera(grip.matrix_world.translation,.23*unit,(-.84,-.53,.1))
        cam.data.clip_start=2.90
    else:
        camera(Vector((.147,0,.70)),.86,(1,-1,.10))
    scene.render.filepath=str(out/f'{kind}_{frame}.png')
    bpy.ops.render.render(write_still=True)
    cam.data.clip_start=.1


report={}
for frame in range(1,97):
    scene.frame_set(frame)
    report[frame]=dict(zip(regions,contact()))
(out/'grip.json').write_text(json.dumps(report,indent=2))
for kind,frame in [('hand',1),('hand',26),('palm',26),('face',1),('face',14),('upper',54)]:
    shot(frame,kind)
scene.frame_set(54)
bpy.ops.wm.save_as_mainfile(filepath=str(out/'motion_demo.blend'))
