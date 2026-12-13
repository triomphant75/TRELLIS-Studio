"""Blender: orthographic front render of a region, in normalised glTF coordinates.
blender -b --factory-startup --python head_render.py -- mesh out.png scale ox oy oz cx cy size
(normalised = (world - offset) / scale; the camera looks down -Z at (cx, cy)).
"""
import bpy, sys
from mathutils import Vector

a = sys.argv[sys.argv.index('--') + 1:]
mesh, out = a[0], a[1]
scale, ox, oy, oz, cx, cy, size = map(float, a[2:9])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
if mesh.lower().endswith(('.glb', '.gltf')):
    bpy.ops.import_scene.gltf(filepath=mesh)
else:
    bpy.ops.wm.obj_import(filepath=mesh, forward_axis='NEGATIVE_Z', up_axis='Y')
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'TEXTURE'
scene.display.shading.show_cavity = True
scene.render.resolution_x = scene.render.resolution_y = 640
scene.world = bpy.data.worlds.new('w'); scene.world.color = (.6, .6, .6)
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); scene.collection.objects.link(cam); scene.camera = cam
cam.data.type = 'ORTHO'
cam.data.ortho_scale = size * scale
# glTF (x, y, z) -> Blender (x, -z, y)
wx, wy = cx * scale + ox, cy * scale + oy
cam.location = Vector((wx, -(oz + 10 * scale), wy))
cam.rotation_euler = (1.5707963, 0, 0)
cam.data.clip_end = 100 * scale
scene.render.filepath = out
bpy.ops.render.render(write_still=True)
