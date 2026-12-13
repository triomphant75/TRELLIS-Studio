import bpy, bmesh
from mathutils import Vector

def solid(name,color):
    mat=bpy.data.materials.new(name)
    mat.diffuse_color=(*color,1)
    mat.use_nodes=True
    mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=mat.diffuse_color
    return mat

def setup(scene,body,eyes):
    eye_materials=[solid('Sclera',(.73,.65,.56)),solid('Iris',(.025,.11,.14)),solid('Pupil',(.004,.006,.008))]
    body.data.materials.append(solid('Eyelids',(.365,.159,.113)))
    keys=[]
    body.shape_key_add(name='Basis')
    for side,name in [('l','Left'),('r','Right')]:
        key=body.shape_key_add(name='Blink'+name)
        keys.append(key)
        e=eyes[side]
        a,b,c=e['centre']
        r=e['radius']
        origin=Vector((a,-c,b))
        eye=scene.objects['Eye_'+side.upper()]
        mesh=bmesh.new()
        mesh.from_mesh(eye.data)
        bmesh.ops.subdivide_edges(mesh,edges=list(mesh.edges),cuts=5,use_grid_fill=True)
        for vertex in mesh.verts:
            vertex.co=origin+(vertex.co-origin).normalized()*r
        mesh.to_mesh(eye.data)
        mesh.free()
        eye.data.update()
        eye.data.materials.clear()
        for material in eye_materials:
            eye.data.materials.append(material)
        print(eye.name,len(eye.data.polygons),eye.location,eye.dimensions)
        for poly in eye.data.polygons:
            x,d,z=(eye.matrix_world @ poly.center-origin)/r
            q=(x+(.065 if side=="l" else -.065))**2+(z-.37)**2
            poly.material_index=2 if q<.047 else 1 if q<.179 else 0
        for poly in body.data.polygons:
            x,d,z=(poly.center-origin)/r
            if d<-.29 and x*x+((z-.42)/.88)**2<1.39:
                poly.material_index=len(body.data.materials)-1
        for vertex in body.data.vertices:
            x,depth,z=(vertex.co-origin)/r
            x*=1 if side=='l' else -1
            if abs(x)>1.12 or depth>-.24 or z>1.98 or z<-.96:
                continue
            def ease(t):
                t=max(0,min(1,t))
                return t*t*(3-2*t)
            mid=.40+.31*x-.20*x*x
            line=.13+.29*x+.09*x*x
            # The upper lid sweeps over the cornea. Compress the lid margins
            # into a narrow band and fade the displacement towards the brow.
            k=ease((1.1-abs(x))/.45)*ease((-depth-.24)/.42)
            k*=ease((1.98-z)/.9) if z>mid else ease((z+.96)/.70)
            end=line+.018*(z-mid)
            nz=z+(end-z)*k
            front=max(0,1.08-x*x-nz*nz)**.5
            nd=depth-k*max(0,front+depth+.04)
            key.data[vertex.index].co += Vector((0,(nd-depth)*r,(nz-z)*r))
        for frame,value in [(1,0),(10,0),(13,1),(15,1),(19,0),(71,0),(74,1),(75,1),(79,0),(96,0)]:
            key.value=value
            key.keyframe_insert('value',frame=frame)
    
    return keys
