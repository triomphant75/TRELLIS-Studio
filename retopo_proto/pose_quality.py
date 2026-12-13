"""Blender deformation regression. All angles use the world axes of the rest pose."""
import bpy
import sys
import json
from pathlib import Path
import numpy as np
from mathutils import Quaternion, Vector

path = Path(sys.argv[-1]).resolve()
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(path))
scene = bpy.context.scene
arm, = [o for o in scene.objects if o.type=='ARMATURE']
parts = [o for o in scene.objects if (path.stem=='character_source_skin' and o.type=='MESH' and any(m.type=='ARMATURE' for m in o.modifiers)) or o.name in ('Character','UpperGarment','LowerGarment','Footwear')]
assert parts
edges = []
offset = 0
for obj in parts:
    assert all(1<=len(p.groups)<=4 and abs(sum(g.weight for g in p.groups)-1)<1e-4 for p in obj.data.vertices)
    e = np.empty(2*len(obj.data.edges),dtype=np.int32)
    obj.data.edges.foreach_get('vertices',e)
    edges.append(e.reshape(-1,2)+offset)
    offset += len(obj.data.vertices)
i,j = np.vstack(edges).T


def positions():
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    xyz = []
    for o in parts:
        obj = o.evaluated_get(deps)
        v = np.empty(3*len(obj.data.vertices),dtype=np.float32)
        obj.data.vertices.foreach_get('co',v)
        xyz.append(v.reshape(-1,3) @ np.array(obj.matrix_world)[:3,:3].T + np.array(obj.matrix_world)[:3,3])
    return np.vstack(xyz)


rest = positions()
h = np.ptp(rest[:,2])
length = np.linalg.norm(rest[i]-rest[j],axis=1)
assert np.all(length>0)
# All vertices duplicated at UV and garment boundaries must move together.
_,first,inv = np.unique(rest,axis=0,return_index=True,return_inverse=True)
matching = first[inv.ravel()]
poses = {
    'head_nod':[('Head',0,20)],'head_turn':[('Head',2,45)],
    'elbow':[('LeftForeArm',0,-75)],'knee':[('RightLeg',0,75)],
    'raised_arms':[(side+'Arm',1,sign*100) for side,sign in [('Left',-1),('Right',1)]],
    'squat':[(side+bone,0,angle) for side in ('Left','Right') for bone,angle in
             [('UpLeg',-65),('Leg',100),('Foot',-35)]],
    'stride':[('LeftUpLeg',0,-35),('RightUpLeg',0,30),('RightLeg',0,40),('RightArm',0,-30)],
    'fingers':[('LeftHand'+finger+str(n),2,-35) for finger in ('Index','Middle','Ring','Pinky') for n in (1,2,3)],
    'thumb':[('RightHandThumb1',1,30)],
    'left_wrist':[('LeftHand',0,-35)],'right_wrist':[('RightHand',0,35)]
}
report = {}
for label,pose in poses.items():
    for name,axis,degrees in pose:
        bone = arm.pose.bones[name]
        direction = (arm.matrix_world @ bone.bone.matrix_local).to_quaternion().inverted() @ Vector(np.eye(3)[axis])
        bone.rotation_mode='QUATERNION'
        bone.rotation_quaternion=Quaternion(direction,np.deg2rad(degrees))
    v = positions()
    ratio = np.linalg.norm(v[i]-v[j],axis=1)/length
    seam = float(np.linalg.norm(v-v[matching],axis=1).max()/h)
    assert np.isfinite(ratio).all() and np.abs(v-rest).max()>1e-5*h
    assert seam<1e-5, (label,seam)
    report[label] = dict(max_stretch=float(ratio.max()),p999=float(np.percentile(ratio,99.9)),
                         min_ratio=float(ratio.min()),over_150=int((ratio>1.5).sum()),
                         under_50=int((ratio<.5).sum()),max_seam=seam)
    print(label, np.round([ratio.max(),ratio.min(),np.percentile(ratio,99.9)],3), report[label]['over_150'])
    for name,_,_ in pose:
        arm.pose.bones[name].rotation_quaternion=Quaternion()
    assert abs(positions()-rest).max()<h*1e-5
path.with_suffix('.poses.json').write_text(json.dumps(report,indent=2))
print('POSE QUALITY PASSED')
