"""Blender background animation builder for the fitted Viking."""
import bpy, sys, json, math
from mathutils import Quaternion, Vector
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from blink_rig import setup,solid

args=sys.argv[sys.argv.index('--')+1:]
root=Path(args[0]).resolve()
faithful='rebuilt' not in args
blink='blink' in args
out=root/'gestes_clignement' if blink else root/('gestes_fideles' if faithful else 'gestes')
out.mkdir(exist_ok=True)
bpy.context.preferences.filepaths.save_version=0
def X(n): return Quaternion((1,0,0),math.radians(n))
def Y(n): return Quaternion((0,1,0),math.radians(n))
def Z(n): return Quaternion((0,0,1),math.radians(n))
zero=X(0)

def make(kind):
    bpy.ops.wm.open_mainfile(filepath=str(root/('character_source_skin.blend' if faithful else 'character_parts.blend')))
    sc=bpy.context.scene
    arm=sc.objects['Humanoid']
    if blink:
        from faithful_lids import install
        install(root,sc,arm)
    elif not faithful:
        setup(sc,sc.objects['Character'],json.loads((root/'work/eyes.json').read_text()))
    bones=arm.pose.bones
    sc.frame_start,sc.frame_end=1,96
    sc.render.fps=24
    sc.render.fps_base=1
    toss=kind=='lancer'
    wave=kind=='au_revoir'
    old={}
    def key(name,q,f):
        b=bones[name]
        r=b.bone.matrix_local.to_quaternion()
        local=r.inverted()@q@r
        if name in old and old[name].dot(local)<0:
            local.negate()
        old[name]=local.copy()
        b.rotation_mode='QUATERNION'
        b.rotation_quaternion=local
        b.keyframe_insert('rotation_quaternion',frame=f)

    def pose(f,lift,flex=0,turn=0,swing=0,grasp=0,look=0):
        key('Spine',Z(turn*.36),f)
        key('Spine2',Z(turn*.64)@X(3*lift),f)
        key('Head',Z(look-turn)@X(-5*lift),f)
        key('RightArm',X(turn*1.35)@Y(7*lift),f)
        key('RightForeArm',X(-9-10*lift),f)
        if wave:
            upper=Y(-45)@X(-22)@Z(26)
            lower=Y(-169+swing*.32)@X(-41)@Z(90)
            palm=Y(-171+swing)@X(-9)@Z(90)
            a=zero.slerp(upper,lift)
            b=zero.slerp(upper.inverted()@lower,lift)
            c=zero.slerp(lower.inverted()@palm,lift)
        elif toss:
            a=X(-flex)@Y(-8)@Z(20)
            lower=X(-flex-16)@Z(65)
            b=a.inverted()@lower
            c=lower.inverted()@X(-flex-39-swing)@Z(82)
        else:
            a=zero.slerp(X(-87)@Z(-9),lift)
            lower=X(-68)@Z(-20)
            b=zero.slerp((X(-87)@Z(-9)).inverted()@lower,lift)@X(-flex)
            c=zero.slerp(lower.inverted()@X(-90)@Z(-5),lift)
        key('LeftArm',a,f)
        key('LeftForeArm',b,f)
        key('LeftHand',c,f)
        for k,digit in enumerate(['Index','Middle','Ring','Pinky']):
            for i,angle in enumerate([20,49,32],1):
                spread=(k-1.5)*(5 if wave else 2)*lift if i==1 else 0
                key('LeftHand'+digit+str(i),X(spread)@Y(angle*grasp+5*(1-lift)),f)
        for i,v in enumerate([18,30,27],1):
            key('LeftHandThumb'+str(i),X(v*grasp)@Y(13*grasp+6*lift),f)
    if toss:
        for f,lift,angle,turn,wrist,grasp,look in [
            (1,.25,17,0,0,1,-9),(13,.25,17,0,0,1,-9),
            (28,.2,-39,19,-9,1,-14),(32,.25,-37,18,-8,1,-14),
            (37,.45,-12,6,-11,1,-15),(41,.7,18,-5,-9,.82,-16),
            (44,.88,46,-12,-6,.12,-16),(47,1,67,-16,3,0,-15),
            (53,1,77,-17,7,0,-16),(62,.9,69,-14,4,0,-16),
            (81,.1,1,-1,-11,0,-14),(96,0,-11,0,-15,0,-5)]:
            pose(f,lift,angle,turn,wrist,grasp,look)
    elif wave:
        for f,l,s in [(1,0,0),(7,.025,0),(17,.56,0),(28,1,-8),(36,1,21),(46,.99,-20),
                      (56,1,21),(66,.99,-18),(75,1,9),(81,.89,0),(93,.04,0),(96,0,0)]:
            pose(f,l,turn=-5*l,swing=s,look=6*l)
    else:
        for f,l,b in [(1,0,0),(9,.03,8),(20,.45,29),(34,1,0),(40,.985,1),(62,.985,1),
                      (71,.89,10),(80,.43,26),(93,0,0),(96,0,0)]:
            pose(f,l,b,turn=-9*l,look=-7*l)
    if toss:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=48,ring_count=32,radius=.030)
        ball=bpy.context.object
        ball.name='Balle'
        ball.data.materials.append(solid('Orange',(.98,.115,.014)))
        ball.data.materials.append(solid('Creme',(1,.86,.49)))
        for p in ball.data.polygons:
            p.use_smooth=True
            p.material_index=int(.009<abs(p.center.z)<.012)
        grip=arm.data.bones['LeftHandMiddle1'].head_local+Vector((-.054,.001,-.003))
        rest=arm.data.bones['LeftHand'].matrix_local.inverted()@grip
        release=44
        for f in range(1,97):
            sc.frame_set(f)
            if f<=release:
                pos=arm.matrix_world@bones['LeftHand'].matrix@rest
                origin=pos.copy()
            else:
                t=(f-release)/24
                # Piecewise ballistic flight and damped bounces in body-height units.
                g,vz=5.44,1.58
                z=origin.z
                travel=0
                speed=1.48
                while t>0:
                    hit=(vz+math.sqrt(vz*vz+2*g*max(0,z-.03)))/g
                    dt=min(t,hit)
                    travel+=speed*dt
                    z+=vz*dt-.5*g*dt*dt
                    t-=dt
                    if t<=0:break
                    vz=(g*dt-vz)*.48
                    z=.03
                    speed*=.41
                    if vz<.09:
                        travel+=speed*t
                        break
                pos=Vector((origin.x-.19*travel,origin.y-travel,z))
            ball.location=pos
            ball.rotation_euler.x=-max(0,f-release)*.32
            ball.keyframe_insert('location',frame=f)
            ball.keyframe_insert('rotation_euler',frame=f)
            if f in (28,41,44,47,54,60):print('BALL',f,pos)
    sc.frame_set(1)
    bpy.ops.object.select_all(action='DESELECT')
    for o in sc.objects:
        if o.type in ('MESH','ARMATURE') and not o.hide_render and o.visible_get():
            o.select_set(True)
    bpy.context.view_layer.objects.active=arm
    sc.render.engine='BLENDER_WORKBENCH'
    sc.display.shading.light='STUDIO'
    sc.display.shading.color_type='TEXTURE'
    sc.display.shading.show_specular_highlight=True
    sc.render.resolution_x,sc.render.resolution_y=(1280 if toss else 960),720
    sc.render.resolution_percentage=100
    sc.render.film_transparent=False
    sc.display.render_aa='8'
    sc.display.shading.background_type='WORLD'
    sc.world=sc.world or bpy.data.worlds.new('Studio')
    sc.world.color=(.036,.058,.081)
    cam=bpy.data.objects.new('Camera',bpy.data.cameras.new('Camera'))
    sc.collection.objects.link(cam)
    sc.camera=cam
    cam.data.type='ORTHO'
    center,width,direction={
        'lancer':((.09,-.29,.531),2.16,(1,-.32,.11)),
        'bras_tendu':((.08,-.16,.68),1.04,(1,-.29,.135)),
        'au_revoir':((.105,0,.718),1.06,(.12,-1,.11))
    }[kind]
    view=Vector(direction).normalized()
    cam.location=Vector(center)+view*3
    cam.rotation_euler=(-view).to_track_quat('-Z','Y').to_euler()
    cam.data.ortho_scale=width
    if toss:
        start=cam.location.copy()
        for f,pan in [(1,0),(39,0),(52,.24),(65,.47),(79,.47),(96,.46)]:
            cam.location=start+Vector((0,-pan,0))
            cam.keyframe_insert('location',frame=f)
        # Contact shadows for the video and Blender scene only.
        selected=list(bpy.context.selected_objects)
        for label,point,rx,ry in [('Pieds',(0,0,.001),.225,.17),('Ombre balle',(0,0,.001),.035,.035)]:
            bpy.ops.mesh.primitive_circle_add(vertices=64,fill_type='NGON',location=point)
            disk=bpy.context.object
            disk.name=label
            disk.scale=(rx,ry,1)
            disk.data.materials.append(solid(label,(.009,.014,.022)))
            if label!='Pieds':
                for f in range(1,97):
                    sc.frame_set(f)
                    disk.location=(ball.location.x,ball.location.y,.001)
                    s=rx*(1+.45*ball.location.z)
                    disk.scale=(s,s,1)
                    disk.keyframe_insert('location',frame=f)
                    disk.keyframe_insert('scale',frame=f)
        bpy.ops.object.select_all(action='DESELECT')
        for o in selected:o.select_set(True)
        bpy.context.view_layer.objects.active=arm
    if 'preview' not in args:
        sc.frame_set(1)
        bpy.ops.wm.save_as_mainfile(filepath=str(out/(kind+'.blend')))
        bpy.ops.export_scene.gltf(filepath=str(out/((kind+'.motion' if faithful else kind)+'.glb')),use_selection=True,
            export_animation_mode='SCENE',export_anim_scene_split_object=False,export_animations=True,
            export_frame_range=True,export_skins=True,export_morph=True,export_morph_animation=True)
    if faithful and 'preview' not in args:
        from faithful_clip import build
        build(root,kind,out)
    folder=out/'frames'/kind
    folder.mkdir(exist_ok=True,parents=True)
    frames=range(1,97) if 'movie' in args else [1,28,40,44,50,56,63,70]
    if 'preview' in args:sc.render.resolution_percentage=55
    if 'export_only' in args:return
    for f in frames:
        sc.frame_set(f)
        sc.render.filepath=str(folder/f'{f:04d}.png')
        bpy.ops.render.render(write_still=True)

for name in ['lancer','bras_tendu','au_revoir']:
    if 'all' in args or name in args:
        make(name)
