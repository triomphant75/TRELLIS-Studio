"""Blender round trip. Compare each triangle corner after reassembling the parts."""
import bpy
import sys
import json
import numpy as np
from pathlib import Path

src,out = map(lambda s:Path(s).resolve(),sys.argv[sys.argv.index('--')+1:][:2])


def load(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(path))
    result = {}
    count = 0
    for obj in bpy.context.scene.objects:
        if obj.type!='MESH' or (path!=src and not any(m.type=='ARMATURE' for m in obj.modifiers)):
            continue
        ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        count += len(ev.data.vertices)
        v = np.empty(3*len(ev.data.vertices),np.float32)
        ev.data.vertices.foreach_get('co',v)
        mat = np.asarray(ev.matrix_world)
        world = v.reshape(-1,3)@mat[:3,:3].T+mat[:3,3]
        corners = np.empty(len(ev.data.loops),np.int32)
        ev.data.loops.foreach_get('vertex_index',corners)
        result[obj.data.name] = world[corners.reshape(-1,3)]
    return result,count


original,n = load(src)
a, = original.values()
parts,m = load(out/'character_source_skin.glb')
if len(parts)==1:
    b, = parts.values()
else:
    b = np.empty_like(a)
    with np.load(out/'work/source_faces.npz') as groups:
        assert set(groups.files)==set(parts),set(groups.files)^set(parts)
        assert np.array_equal(np.sort(np.concatenate(list(groups.values()))),np.arange(len(a)))
        for name,triangles in parts.items():
            b[groups[name]] = triangles
assert a.shape==b.shape
err = np.linalg.norm(a-b,axis=2).max()/np.ptp(a[:,:,2])
assert err<1e-5,err
arm, = [o for o in bpy.context.scene.objects if o.type=='ARMATURE']
assert len(arm.data.bones)==54
bpy.context.preferences.filepaths.save_version=0
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(out/'character_source_skin.blend'))
report = dict(triangles=len(a),vertices=m,source_vertices=n,parts=len(parts),max_rest_error=float(err))
(out/'source_check.json').write_text(json.dumps(report,indent=2))
print('REST VERIFIED',report)
