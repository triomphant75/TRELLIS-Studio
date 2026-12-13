"""Two fitted lid shells. Keep the original face untouched, including its texture."""
import bpy, math, json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from blink_rig import solid


def install(root,scene,arm):
    eyes=json.loads((root/'work/eyes.json').read_text())
    mira=(root/'mira.json').is_file()
    skin=solid('LidSkin',(.244,.081,.033) if mira else (.357,.155,.112))
    edge=solid('LidMargin',(.078,.024,.016))
    for side,sign in [('l',1),('r',-1)]:
        e=eyes[side]
        a,b,c=e['centre']
        r=e['radius']
        name='Blink'+('Left' if sign==1 else 'Right')
        nx,ny=40,16
        def surface(k):
            verts=[]
            for upper in (True,False):
                for i in range(nx+1):
                    u=i*2/nx-1
                    h=math.sqrt(max(.002,1-u*u))
                    x=1.62*u-.39
                    seam=.28+.13*u+.19*u*u
                    for j in range(ny+1):
                        t=j/ny
                        rim=seam+((1.26 if upper else -.68)*(1-k)+(-.018 if upper else .018)*k)*h
                        outer=seam+(1.45 if upper else -.89)*h
                        y=outer+(rim-outer)*t
                        z=1.32-.46*u-.21*u*u-.24*(y-.52)**2
                        z-=.65*(1-t)**2+.16*u**8
                        if mira:
                            x=2.28*u+(.19 if sign==1 else -.07)
                            seam=(-1.38 if sign==1 else -.84)+.26*u*u
                            outer=seam+(2.36 if upper else (-1.6 if sign==1 else -1.29))*h
                            rim=seam+((1.91 if upper else -1.03)*(1-k)+(-.055 if upper else .055)*k)*h
                            y=outer+(rim-outer)*t
                            z=1.33-.23*u-.40*u*u-.09*(y+.58)**2-.36*(1-t)**3+(.26*(1-t) if sign==1 and not upper else 0)
                        z-=(2.1 if mira else 1.1)*(1-k)**4
                        if upper:z+=.03
                        verts.append((a+sign*x*r,-c-z*r,b+y*r))
            return verts
        faces=[]
        for n in range(2):
            for i in range(nx):
                for j in range(ny):
                    k=(n*(nx+1)+i)*(ny+1)+j
                    face=(k,k+ny+1,k+ny+2,k+1)
                    faces.append(face[::-1] if (n==0)==(sign==1) else face)
        mesh=bpy.data.meshes.new(name)
        mesh.from_pydata(surface(0),[],faces)
        mesh.update()
        mesh.materials.append(skin)
        mesh.materials.append(edge)
        for p in mesh.polygons:
            p.use_smooth=True
            p.material_index=int(p.index<nx*ny and p.index%ny==ny-1)
        obj=bpy.data.objects.new(name,mesh)
        scene.collection.objects.link(obj)
        obj.parent=arm
        obj.vertex_groups.new(name='Head').add(list(range(len(mesh.vertices))),1,'REPLACE')
        obj.modifiers.new('Skin','ARMATURE').object=arm
        obj.shape_key_add(name='Basis')
        for target,amount in [('Half',.5),('Closed',1)]:
            key=obj.shape_key_add(name=name+target)
            for v,co in zip(key.data,surface(amount)):
                v.co=co
            for frame,k in [(1,0),(10,0),(11,.28),(12,.81),(13,1),(14,.98),(15,.72),(16,.36),(18,.05),(19,0),
                            (71,0),(72,.3),(73,.84),(74,1),(75,.93),(76,.62),(77,.29),(79,0),(96,0)]:
                key.value=max(0,1-2*abs(k-amount))
                key.keyframe_insert('value',frame=frame+(.22 if side=='r' and k else 0))
        for layer in obj.data.shape_keys.animation_data.action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for point in curve.keyframe_points:point.interpolation='LINEAR'


if __name__=='__main__':
    import sys
    from mathutils import Vector
    root=Path(sys.argv[-1]).resolve()
    bpy.ops.wm.open_mainfile(filepath=str(root/'character_source_skin.blend'))
    sc=bpy.context.scene
    arm=next(o for o in sc.objects if o.type=='ARMATURE')
    install(root,sc,arm)
    sc.render.engine='BLENDER_WORKBENCH'
    sc.display.shading.color_type='TEXTURE'
    sc.display.shading.light='STUDIO'
    cam=bpy.data.objects.new('Review',bpy.data.cameras.new('Review'))
    sc.collection.objects.link(cam)
    sc.camera=cam
    cam.data.type='ORTHO'
    mid=sum((arm.data.bones[n+'Eye'].head_local for n in ('Left','Right')),Vector())/2
    cam.location=mid+Vector((0,-3,0))
    cam.rotation_euler=Vector((0,1,0)).to_track_quat('-Z','Y').to_euler()
    cam.data.ortho_scale=.145
    sc.render.resolution_x,sc.render.resolution_y=640,300
    sc.render.resolution_percentage=100
    for f in (1,11,12,13,16):
        sc.frame_set(f)
        sc.render.filepath=str(root/f'lids_{f}.png')
        bpy.ops.render.render(write_still=True)
