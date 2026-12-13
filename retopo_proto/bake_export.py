"""Blender: bake the generated model's colours onto the fitted template and export.
blender -b --factory-startup --python bake_export.py -- source.glb base.obj sub.obj out_dir [size]
Writes out_dir/character.glb (subdivided, textured), out_dir/character.blend
(base cage + subdivided mesh) and out_dir/basecolor.png.
"""
import bpy, sys, os
from mathutils import Vector

a = sys.argv[sys.argv.index('--') + 1:]
src, base_obj, sub_obj, out = a[:4]
size = int(a[4]) if len(a) > 4 else 4096
os.makedirs(out, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0  # no character.blend1 backups
scene = bpy.context.scene

bpy.ops.import_scene.gltf(filepath=src)
source = [o for o in scene.objects if o.type == 'MESH'][0]
source.name = 'Generated_source'


def emit_albedo(obj):
    """Route each material's base colour to an emission shader, so the bake
    reads pure albedo (a metallic chainmail has no 'diffuse' colour).
    Returns a function restoring the original surface links."""
    restore = []
    for slot in obj.material_slots:
        mat = slot.material
        if not mat or not mat.use_nodes:
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        output = next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'), None)
        if not bsdf or not output:
            continue
        emit = nt.nodes.new('ShaderNodeEmission')
        base = bsdf.inputs['Base Color']
        if base.is_linked:
            nt.links.new(base.links[0].from_socket, emit.inputs['Color'])
        else:
            emit.inputs['Color'].default_value = base.default_value
        old = output.inputs['Surface'].links[0].from_socket if output.inputs['Surface'].is_linked else None
        nt.links.new(emit.outputs['Emission'], output.inputs['Surface'])
        restore.append((nt, emit, old, output))

    def undo():
        for nt, emit, old, output in restore:
            if old is not None:
                nt.links.new(old, output.inputs['Surface'])
            nt.nodes.remove(emit)
    return undo


def load(path, name):
    bpy.ops.wm.obj_import(filepath=path, forward_axis='NEGATIVE_Z', up_axis='Y')
    o = bpy.context.selected_objects[0]
    o.name = o.data.name = name
    o.data.materials.clear()
    for p in o.data.polygons:
        p.use_smooth = True
    return o


body = load(sub_obj, 'Character')
cage = load(base_obj, 'Character_base_cage')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from untangle import check_mesh
check_mesh(cage)
check_mesh(body)
height = max(v.co.z for v in source.data.vertices) - min(v.co.z for v in source.data.vertices)

img = bpy.data.images.new('basecolor', size, size, alpha=False)
img.filepath_raw = os.path.join(out, 'basecolor.png')
img.file_format = 'PNG'
mat = bpy.data.materials.new('Character')
mat.use_nodes = True
nodes = mat.node_tree.nodes
tex = nodes.new('ShaderNodeTexImage'); tex.image = img
bsdf = nodes['Principled BSDF']
mat.node_tree.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
bsdf.inputs['Roughness'].default_value = .7
nodes.active = tex
for o in (body, cage):
    o.data.materials.append(mat)


def build_cage(obj, source_obj, reach, shell):
    """Push each vertex outwards by up to `reach`, so rays start in front of
    moustaches, collars or braids, but stop
    - well before any other part of the body (an arm next to the torso), and
    - just past the first generated surface in front (between the two layers of
      its double shell), so a ray never starts inside an overhanging chin."""
    from mathutils.bvhtree import BVHTree
    import bmesh
    bm = bmesh.new(); bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    own = BVHTree.FromBMesh(bm)
    sb = bmesh.new(); sb.from_mesh(source_obj.data); sb.transform(obj.matrix_world.inverted() @ source_obj.matrix_world)
    src_bvh = BVHTree.FromBMesh(sb)
    cage_obj = obj.copy(); cage_obj.data = obj.data.copy(); cage_obj.name = obj.name + '_bake_cage'
    bpy.context.scene.collection.objects.link(cage_obj)
    eps = reach * .02
    for v, cv in zip(bm.verts, cage_obj.data.vertices):
        n = v.normal
        hit = own.ray_cast(v.co + n * eps, n, reach * 3)
        free = (hit[3] + eps) if hit[0] is not None else reach * 3
        out = min(reach, .4 * free)
        hit = src_bvh.ray_cast(v.co + n * eps, n, reach)
        if hit[0] is not None:
            out = min(out, hit[3] + eps + shell)
        cv.co = v.co + n * out
    bm.free(); sb.free()
    return cage_obj


bake_cage = build_cage(body, source, .03 * height, .001 * height)
bake_cage.hide_render = True
scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 1
bake = scene.render.bake
bake.use_selected_to_active = True
bake.use_cage = True
bake.cage_object = bake_cage
bake.max_ray_distance = .06 * height
bake.margin = 16
restore_source = emit_albedo(source)


def bake_onto(target_obj):
    for o in scene.objects:
        o.select_set(False)
    source.select_set(True); target_obj.select_set(True)
    bpy.context.view_layer.objects.active = target_obj
    bpy.ops.object.bake(type='EMIT')


bake_onto(body)
img.save()
print('BAKED', img.filepath_raw)
# Texels with no generated surface in front of them come out black: fill them
# from their surroundings, with the prototype's Python (run.py passes it).
if os.environ.get('RETOPO_PYTHON'):
    import subprocess
    here = os.path.dirname(os.path.abspath(sys.argv[sys.argv.index('--python') + 1]))
    r = subprocess.run([os.environ['RETOPO_PYTHON'], os.path.join(here, 'fill_misses.py'), img.filepath_raw, sub_obj],
                       cwd=here, capture_output=True, text=True)
    print(r.stdout.strip() or r.stderr[-2000:])
    r.check_returncode()
    img.reload()
bpy.data.objects.remove(bake_cage)

# Eyeballs, separate as usual for blinking and gaze, sitting in the fitted sockets.
import json
eyes_file = os.path.join(os.path.dirname(base_obj), 'eyes.json')
eye_objs = []
if os.path.exists(eyes_file):
    eye_img = bpy.data.images.new('eyes', 512, 512, alpha=False)
    eye_img.filepath_raw = os.path.join(out, 'eyes.png'); eye_img.file_format = 'PNG'
    eye_mat = bpy.data.materials.new('Eyes'); eye_mat.use_nodes = True
    et = eye_mat.node_tree.nodes.new('ShaderNodeTexImage'); et.image = eye_img
    eye_mat.node_tree.links.new(et.outputs['Color'], eye_mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'])
    eye_mat.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = .15
    eye_mat.node_tree.nodes.active = et
    for side, e in json.loads(open(eyes_file).read()).items():
        x, y, z = e['centre']
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=e['radius'], location=(x, -z, y))
        eye = bpy.context.active_object
        eye.name = eye.data.name = f'Eye_{side.upper()}'
        bpy.ops.object.shade_smooth()
        eye.data.materials.append(eye_mat)
        eye_objs.append(eye)
    # Both eyes share one texture: lay their UVs side by side.
    for i, eye in enumerate(eye_objs):
        for loop_uv in eye.data.uv_layers.active.data:
            loop_uv.uv.x = loop_uv.uv.x * .5 + .5 * i
    scene.render.bake.use_cage = False
    # Rays start just in front of the eyeball: further out they hit the eyelids.
    scene.render.bake.cage_extrusion = .25 * max(e.dimensions.x for e in eye_objs)
    scene.render.bake.max_ray_distance = .5 * max(e.dimensions.x for e in eye_objs)
    # Selected-to-active fills only the active object: one eye at a time,
    # without clearing the half already baked.
    for i, eye in enumerate(eye_objs):
        scene.render.bake.use_clear = i == 0
        bake_onto(eye)
    scene.render.bake.use_clear = True
    eye_img.save()
    print('BAKED eyes')
restore_source()

# Base cage: what you rig and animate; a subdivision modifier shows the detail.
sub = cage.modifiers.new('Subdivision', 'SUBSURF')
sub.uv_smooth = 'PRESERVE_BOUNDARIES'
sub.levels, sub.render_levels = 1, 2
cage.location.x = -height * .6
source.location.x = height * .6
source.hide_render = True
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, 'character.blend'))

for o in scene.objects:
    o.select_set(o is body or o in eye_objs)
bpy.context.view_layer.objects.active = body
bpy.ops.export_scene.gltf(filepath=os.path.join(out, 'character.glb'), export_format='GLB', use_selection=True)
print('EXPORTED', len(body.data.vertices), 'verts;', len(cage.data.vertices), 'cage verts')
