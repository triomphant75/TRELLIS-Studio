"""Render three review angles and export a single animated clip in Blender."""
from pathlib import Path
import bpy
import sys
from mathutils import Vector

out=Path(sys.argv[-1]).resolve()
bpy.ops.wm.open_mainfile(filepath=str(out/'motion_demo.blend'))
scene=bpy.context.scene
cam=scene.camera
arm=scene.objects['Humanoid']
grip=scene.objects['Grip']
scene.frame_set(1)
bpy.ops.object.select_all(action='DESELECT')
for o in scene.objects:
    if o.type in ('MESH','ARMATURE') and not o.hide_render and o.visible_get():
        o.select_set(True)
bpy.context.view_layer.objects.active=arm
bpy.ops.export_scene.gltf(filepath=str(out/'motion_demo.glb'),use_selection=True,
    export_animation_mode='SCENE',export_anim_scene_split_object=False,export_animations=True,export_frame_range=True,
    export_skins=True,export_morph=True,export_morph_animation=True)
frames=out/'work'/'demo_frames'
frames.mkdir(exist_ok=True)
scene.render.film_transparent=False
scene.display.render_aa='16'
scene.display.shading.background_type='WORLD'
scene.world=scene.world or bpy.data.worlds.new("Review")
scene.world.color=(.035,.043,.058)
scene.render.resolution_x,scene.render.resolution_y=960,720
for i,f in enumerate([*range(1,25),*range(1,33),*range(33,97)],1):
    scene.frame_set(f)
    if i<=24:
        center=arm.data.bones['LeftEye'].head_local.copy()
        center.x=0
        center.z-=.026
        width,view=.30,(0,-1,0)
    elif i<=56:
        center=grip.matrix_world.translation
        width,view=.245,(-.76,-.68,-.08)
        cam.data.clip_start=2.935
        for obj in scene.objects:
            if obj.name.startswith(('BeltAttachment','LowerGarment')):
                obj.hide_render=True
    else:
        for obj in scene.objects:
            if obj.name.startswith(('BeltAttachment','LowerGarment')):
                obj.hide_render=False
        center=Vector((.135,0,.68))
        width,view=.93,(1,-1,.10)
        cam.data.clip_start=.1
    direction=Vector(view).normalized()
    cam.location=center+direction*3
    cam.rotation_euler=(-direction).to_track_quat('-Z','Y').to_euler()
    cam.data.ortho_scale=width
    scene.render.filepath=str(frames/f'{i:04d}.png')
    bpy.ops.render.render(write_still=True)
