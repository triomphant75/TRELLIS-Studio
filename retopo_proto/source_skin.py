"""Transfer the fitted skeleton without rebuilding the original GLB mesh or materials."""
import json
import struct
import sys
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
from scipy import sparse
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from glb_data import read,accessor


def interpolate(points,faces,rig,buf,parts,bones):
    attrs = rig['meshes'][0]['primitives'][0]['attributes']
    v,j,w = [accessor(rig,buf,attrs[k]) for k in ('POSITION','JOINTS_0','WEIGHTS_0')]
    names = [rig['nodes'][i]['name'] for i in rig['skins'][0]['joints']]
    source = np.zeros((len(v),len(names)),np.float32)
    np.add.at(source,(np.arange(len(v))[:,None],j),w)
    height = np.ptp(v[:,1])
    q,inv = np.unique(points,axis=0,return_inverse=True)
    inv = inv.ravel()
    tree = cKDTree(v)
    weights = np.empty((len(q),len(names)),np.float32)
    # Interpolate across clustered surface samples, reducing sensitivity
    # to the inner and outer layers of a generated shell.
    for i in range(0,len(q),8192):
        p = q[i:i+8192]
        d,idx = tree.query(p,k=24)
        scale = np.maximum(.003*height,d[:,-1:]*.45)
        kernel = np.exp(-(d**2-d[:,:1]**2)/(2*scale**2))
        weights[i:i+len(p)] = np.einsum('ij,ijk->ik',kernel/kernel.sum(1,keepdims=True),source[idx])
    if parts.is_file():
        doc,raw = read(parts)
        for group,bone in [(('Hair_','Brow_','SideLocks_','FacialHair_'),'Head'),(('BeltAttachment_',),'Hips')]:
            sample = [accessor(doc,raw,p['attributes']['POSITION']) for mesh in doc['meshes']
                      if mesh.get('name','').startswith(group) for p in mesh['primitives']]
            if sample:
                d = cKDTree(np.vstack(sample)).query(q)[0]/height
                strength = np.clip((.01-d)/.007,0,1)
                weights *= 1-strength[:,None]
                weights[:,names.index(bone)] += strength
    # Weld coincident UV seam vertices only in the weight solver.
    f = inv[faces]
    i,j = f.ravel(),np.roll(f,1,axis=1).ravel()
    adj = sparse.csr_matrix((np.ones(len(i),np.float32),(i,j)),shape=(len(q),len(q)))
    adj = adj+adj.T
    # A short edge must not receive a large jump in weights. Inverse
    # edge length also protects tiny triangles on trim and folded areas.
    a,b = adj.nonzero()
    d = np.linalg.norm(q[a]-q[b],axis=1)
    adj.data[:] = np.clip(.002*height/np.maximum(d,1e-8),.2,12)
    degree = np.maximum(adj.sum(1).A,1)
    for _ in range(36):
        weights += .45*((adj@weights)/degree-weights)
    # Additional spatial smoothing over both layers of the source shell.
    # Limit the support to the local scale to preserve separate fingers.
    smooth = np.empty_like(weights)
    tree = cKDTree(q)
    for i in range(0,len(q),4096):
        p = q[i:i+4096]
        d,idx = tree.query(p,k=48)
        kernel = np.exp(-(d/(height*.008))**2)
        smooth[i:i+len(p)] = np.einsum('ij,ijk->ik',kernel/kernel.sum(1,keepdims=True),weights[idx])
    # Spread the head turn into the neck and the shoulder rotation into
    # the sleeve. Avoid smoothing across the thumb and other small joints.
    zone = (q[:,1]-q[:,1].min())/height
    region = np.flatnonzero(zone>.64)
    d,neighbors = tree.query(q[region],k=min(96,len(q)))
    kernel = np.exp(-(d/(.012*height))**2).astype(np.float32)
    local = sparse.csr_matrix((kernel.ravel(),neighbors.ravel(),np.arange(len(region)+1)*d.shape[1]),
                              shape=(len(region),len(q)))
    local = sparse.diags(1/local.sum(1).A1)@local
    strength = np.clip((zone[region]-.64)/.06,0,1)[:,None]
    for _ in range(8):
        smooth[region] += strength*((local@smooth)-smooth[region])
    weights = smooth
    # Blend away the fifth influence before it drops out of the four slots.
    fifth = np.partition(weights,-5,axis=1)[:,-5]
    weights = np.maximum(weights-.99*fifth[:,None],0)
    indices = np.argsort(-weights,axis=1)[:,:4]
    values = np.take_along_axis(weights,indices,axis=1)
    values /= values.sum(1,keepdims=True)
    if not np.isfinite(values).all():
        raise ValueError('Invalid skin weights')
    from strain import limit_strain
    limit_strain(q,np.column_stack([a[a<b],b[a<b]]),bones,names,indices,values)
    return indices[inv].astype('<u2'),values[inv].astype('<f4')


def placement(data):
    from scipy.spatial.transform import Rotation
    nodes = data['nodes']
    index, = [i for i,n in enumerate(nodes) if 'mesh' in n]
    parents = {child:i for i,n in enumerate(nodes) for child in n.get('children',[])}
    world = np.eye(4)
    seen = set()
    while index is not None:
        if index in seen:
            raise ValueError('Invalid placement hierarchy')
        seen.add(index)
        node = nodes[index]
        if 'matrix' in node:
            local = np.asarray(node['matrix']).reshape(4,4).T
        else:
            local = np.eye(4)
            local[:3,:3] = Rotation.from_quat(node.get('rotation',[0,0,0,1])).as_matrix()*node.get('scale',[1,1,1])
            local[:3,3] = node.get('translation',[0,0,0])
        world = local@world
        index = parents.get(index)
    if np.linalg.det(world[:3,:3])<=0:
        raise ValueError('Apply mirrored or singular transforms before rigging.')
    return world


def build(source,out,separate=False):
    data,original = read(source)
    if data.get('skins') or data.get('animations'):
        raise ValueError('Expected an unrigged source in world coordinates')
    if len(data['meshes'])!=1 or len(data['meshes'][0]['primitives'])!=1:
        raise ValueError('Expected one source mesh and one primitive')
    primitive = data['meshes'][0]['primitives'][0]
    if primitive.get('mode',4)!=4 or 'indices' not in primitive or len(data['buffers'])!=1:
        raise ValueError('Expected embedded indexed triangles')
    vertices = accessor(data,original,primitive['attributes']['POSITION'])
    world = placement(data)
    vertices = (vertices@world[:3,:3].T+world[:3,3]).astype('<f4')
    faces = accessor(data,original,primitive['indices']).reshape(-1,3)
    rig,raw = read(out/'character_rigged.glb')
    ids,weights = interpolate(vertices,faces,rig,raw,out/'character_parts.glb',json.loads((out/'work/bones.json').read_text()))
    binary = bytearray(original)
    def append(a,kind,component):
        binary.extend(bytes(-len(binary)%4))
        view = len(data['bufferViews'])
        data['bufferViews'].append(dict(buffer=0,byteLength=a.nbytes,byteOffset=len(binary)))
        binary.extend(a.tobytes())
        data['accessors'].append(dict(bufferView=view,count=len(a),type=kind,componentType=component))
        return len(data['accessors'])-1

    if not np.array_equal(world,np.eye(4)):
        attrs = primitive['attributes']
        attrs['POSITION'] = append(vertices,'VEC3',5126)
        data['accessors'][-1].update(min=vertices.min(0).tolist(),max=vertices.max(0).tolist())
        for key in ('NORMAL','TANGENT'):
            if key in attrs:
                values = accessor(data,original,attrs[key]).astype('<f4')
                m = np.linalg.inv(world[:3,:3]) if key=='NORMAL' else world[:3,:3].T
                xyz = values[:,:3]@m
                values[:,:3] = xyz/np.maximum(np.linalg.norm(xyz,axis=1,keepdims=True),1e-12)
                attrs[key] = append(values,'VEC'+str(values.shape[1]),5126)
        # Bind in world space so the imported transform is applied exactly once.
        old, = [n for n in data['nodes'] if 'mesh' in n]
        data['scenes'][data.get('scene',0)]['nodes'].append(len(data['nodes']))
        data['nodes'].append(dict(mesh=old.pop('mesh')))
    skin = rig['skins'][0]
    ibm = accessor(rig,raw,skin['inverseBindMatrices'])
    skin['inverseBindMatrices'] = append(ibm,'MAT4',5126)
    offset = len(data['nodes'])
    mapping = {n:offset+i for i,n in enumerate(skin['joints'])}
    children = set()
    for n in skin['joints']:
        node = dict(rig['nodes'][n])
        if 'children' in node:
            node['children'] = [mapping[c] for c in node['children']]
            children.update(node['children'])
        data['nodes'].append(node)
    skin['joints'] = list(mapping.values())
    root, = set(skin['joints'])-children
    skin['skeleton'] = root
    data['skins'] = [skin]
    data['scenes'][data.get('scene',0)]['nodes'].append(root)
    mesh, = [node for node in data['nodes'] if 'mesh' in node]
    mesh.update(name='Character',skin=0)
    data['meshes'][0]['name']='Character'
    if separate:
        from source_parts import split
        split(data,binary,out,append,vertices,faces,ids,weights)
    else:
        primitive['attributes'].update(JOINTS_0=append(ids,'VEC4',5123),WEIGHTS_0=append(weights,'VEC4',5126))
    data['buffers'][0]['byteLength']=len(binary)
    desc = json.dumps(data,separators=(',',':'),allow_nan=False).encode()
    desc += b' '*(-len(desc)%4)
    dst = out/'character_source_skin.glb'
    dst.write_bytes(struct.pack('<4sIIII',b'glTF',2,28+len(desc)+len(binary),len(desc),0x4e4f534a)+
                    desc+struct.pack('<II',len(binary),0x004e4942)+binary)
    saved,buf = read(dst)
    if buf[:len(original)]!=original:
        raise RuntimeError('Source buffer changed')
    print('SOURCE SKIN',len(vertices),'vertices',len(faces),'triangles, original buffer unchanged')


if __name__=='__main__':
    build(Path(sys.argv[1]),Path(sys.argv[2]),'--extras' in sys.argv[3:])
