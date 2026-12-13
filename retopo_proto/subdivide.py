"""Blender: Catmull-Clark subdivision of a quad OBJ, keeping UVs.
blender -b --factory-startup --python subdivide.py -- in.obj out.obj levels
"""
import bpy, sys

src, dst, levels = sys.argv[sys.argv.index('--') + 1:][:3]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.obj_import(filepath=src, forward_axis='NEGATIVE_Z', up_axis='Y')
obj = bpy.context.scene.objects[0]
bpy.context.view_layer.objects.active = obj
mod = obj.modifiers.new('sub', 'SUBSURF')
mod.levels = mod.render_levels = int(levels)
mod.uv_smooth = 'PRESERVE_BOUNDARIES'
bpy.ops.object.modifier_apply(modifier=mod.name)
bpy.ops.wm.obj_export(filepath=dst, export_selected_objects=False, export_uv=True, export_normals=False,
                      export_materials=False, forward_axis='NEGATIVE_Z', up_axis='Y', apply_modifiers=True)
print('SUBDIVIDED', len(obj.data.vertices), 'verts', len(obj.data.polygons), 'faces')
