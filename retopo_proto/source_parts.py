"""Partition original triangles, copying seam attributes from the same weighted vertex."""
import json
import numpy as np
from scipy.spatial import cKDTree
from glb_data import accessor, read


def partition(out, vertices, faces):
    regions = np.load(out/'work/source_regions.npy')
    if len(regions)!=len(faces):
        raise ValueError('Source triangle count changed during extraction')
    parts = json.loads((out/'parts.json').read_text())
    names = {int(name.rsplit('_',1)[1]):name for name in parts if '_' in name}
    doc,buf = read(out/'character_parts.glb')
    points,labels = [],[]
    clothing = ['Character','UpperGarment','LowerGarment','Footwear']
    for mesh in doc['meshes']:
        if mesh['name'] not in clothing:
            continue
        for p in mesh['primitives']:
            v = accessor(doc,buf,p['attributes']['POSITION'])
            triangles = accessor(doc,buf,p['indices']).reshape(-1,3)
            centers = v[triangles].mean(1)
            points.append(centers)
            labels.append(np.full(len(centers),clothing.index(mesh['name'])))
    # Majority voting reduces isolated cutouts at a seam or between the legs.
    centroids = vertices[faces].mean(1)
    nearest = cKDTree(np.vstack(points)).query(centroids,k=7)[1]
    matches = np.concatenate(labels)[nearest]
    groups = np.stack([(matches==k).sum(1) for k in range(4)],1).argmax(1)
    groups[regions>=0] = regions[regions>=0]+4
    result = {}
    for k in np.unique(groups):
        name = clothing[k] if k<4 else names[k-4]
        result[name] = np.flatnonzero(groups==k)
        if k>=4 and len(result[name])!=parts[name]:
            raise ValueError('Accessory face count mismatch')
    return result


def split(data, original, out, append, vertices, faces, ids, weights):
    groups = partition(out,vertices,faces)
    mesh = data['meshes'][0]
    prim = mesh['primitives'][0]
    arrays = {key:accessor(data,original,value) for key,value in prim['attributes'].items()}
    arrays.update(JOINTS_0=ids,WEIGHTS_0=weights)
    roots = data['scenes'][data.get('scene',0)]['nodes']
    checks = []
    for name,rows in groups.items():
        subset,local = np.unique(faces[rows],return_inverse=True)
        local = local.ravel().astype('<u4')
        attrs = {}
        for key,values in arrays.items():
            a = values[subset]
            joints = key=='JOINTS_0'
            idx = append(a.astype('<u2' if joints else '<f4'),'VEC'+str(a.shape[1]),5123 if joints else 5126)
            if key=='POSITION':
                data['accessors'][idx].update(min=a.min(0).tolist(),max=a.max(0).tolist())
            attrs[key] = idx
        p = dict(prim,attributes=attrs,indices=append(local,'SCALAR',5125))
        if name=='Character':
            mesh['primitives'] = [p]
        else:
            roots.append(len(data['nodes']))
            data['nodes'].append(dict(name=name,skin=0,mesh=len(data['meshes'])))
            data['meshes'].append(dict(name=name,primitives=[p]))
        assert np.array_equal(subset[local].reshape(-1,3),faces[rows])
        checks.append(rows)
    assert 'Character' in groups and np.array_equal(np.sort(np.concatenate(checks)),np.arange(len(faces)))
    np.savez(out/'work/source_faces.npz',**groups)
    (out/'source_parts.json').write_text(json.dumps({k:len(v) for k,v in groups.items()},indent=2))

