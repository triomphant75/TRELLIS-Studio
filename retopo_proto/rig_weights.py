"""Generate transferable weights on the unposed template, joints on the fitted cage."""
from pathlib import Path
import sys
import json
import numpy as np
from scipy.spatial import cKDTree
from template import load_template
from objio import read_obj
from fit import uniform_laplacian


def bones():
    yield 'Hips', None, 'pelvis', 'spine-4'
    yield 'Spine', 'Hips', 'spine-4', 'spine-2'
    yield 'Spine1', 'Spine', 'spine-2', 'spine-1'
    yield 'Spine2', 'Spine1', 'spine-1', 'neck'
    yield 'Neck', 'Spine2', 'neck', 'head'
    yield 'Head', 'Neck', 'head', 'head-2'
    for s, side in [('l-', 'Left'), ('r-', 'Right')]:
        yield side+'UpLeg', 'Hips', s+'upper-leg', s+'knee'
        yield side+'Leg', side+'UpLeg', s+'knee', s+'ankle'
        yield side+'Foot', side+'Leg', s+'ankle', s+'foot-1'
        yield side+'ToeBase', side+'Foot', s+'foot-1', s+'foot-2'
        yield side+'Shoulder', 'Spine2', s+'clavicle', s+'shoulder'
        yield side+'Arm', side+'Shoulder', s+'shoulder', s+'elbow'
        yield side+'ForeArm', side+'Arm', s+'elbow', s+'hand'
        yield side+'Hand', side+'ForeArm', s+'hand', s+'finger-3-1'
        for k, finger in enumerate(['Thumb','Index','Middle','Ring','Pinky'],1):
            parent = side+'Hand'
            for i in range(1,4):
                name = side+'Hand'+finger+str(i)
                yield name, parent, f'{s}finger-{k}-{i}', f'{s}finger-{k}-{i+1}'
                parent = name


def compute(t, fitted):
    v, joints = t['vertices'], t['joints']
    tree = cKDTree(v)
    def transfer(key):
        point = joints[key]
        d, ids = tree.query(point, k=48 if "finger" in key else 320)
        # Reconstruct the joint in local affine coordinates, including its depth.
        x = np.column_stack((v[ids]-point, np.ones(len(d))))
        w = np.exp(-2*(d/d[-1])**2)
        return np.linalg.lstsq(x*w[:,None], fitted[ids]*w[:,None], rcond=None)[0][-1]
    rig, distances = [], []
    for name,parent,start,end in bones():
        a,b = joints[start], joints[end]
        head,tail = transfer(start),transfer(end)
        if np.linalg.norm(tail-head)<1e-5 or not np.isfinite([head,tail]).all():
            raise ValueError(f'Invalid bone {name}')
        rig.append([name,parent,head.tolist(),tail.tolist()])
        axis = b-a
        u = np.clip((v-a)@axis/(axis@axis), 0, 1)
        distances.append(np.linalg.norm(v-a-u[:,None]*axis,axis=1))
    dist = np.stack(distances,axis=1)
    # Start with nearest segments, diffuse along edges, never through gaps.
    sigma = np.clip(dist.min(1)*.52,.0016,.022)
    logits = -(dist/sigma[:,None])**2
    weights = np.exp(logits-logits.max(1,keepdims=True))
    weights /= weights.sum(1,keepdims=True)
    lap = uniform_laplacian(len(v),t['quads'])
    # Keep the face rigid when turning the head. The template's chin sits
    # below the head pivot and would otherwise follow the neck.
    head = [row[0] for row in rig].index('Head')
    blend = np.clip((v[:,1] - joints['neck'][1] + .006) / .025, 0, 1)
    weights *= 1-blend[:,None]
    weights[:,head] += blend
    # Limit abrupt weight changes on compressed areas of the fitted cage.
    # Measure edge lengths in both shapes, so short folds are smoothed
    # without leaking through space to a neighbouring limb.
    from scipy import sparse
    a,b = lap.nonzero()
    a,b = a[a!=b],b[a!=b]
    relative = np.linalg.norm(fitted[a]-fitted[b],axis=1)/np.ptp(fitted[:,1])
    relative /= np.maximum(np.linalg.norm(v[a]-v[b],axis=1),1e-8)
    adjacency = sparse.csr_matrix((1/np.clip(relative,.2,3),(a,b)),shape=lap.shape)
    degree = adjacency.sum(axis=1).A
    # Preserve the knuckles and tips while broadening shoulder/hip transitions.
    small = np.zeros(len(v),bool)
    for side in ('l','r'):
        small |= np.linalg.norm(v-joints[side+'-hand'],axis=1)<.115
    # Keep the original small-joint diffusion on thumb and hand vertices.
    fine = weights.copy()
    for _ in range(8):
        fine -= .45*(lap@fine)/lap.diagonal()[:,None]
    # Diffuse further along the shoulder and hip girdles, with a smooth
    # transition to the original elbow, knee and facial supports.
    cycles = np.where(small,14,np.where(v[:,1]>.82,46,32))
    for side in 'lr':
        for joint,radius,extra in [('shoulder',.155,86),('upper-leg',.135,48)]:
            distance = np.linalg.norm(v-joints[side+'-'+joint],axis=1)
            cycles += np.rint(extra*np.clip(2-2*distance/radius,0,1)**2).astype(int)
    for step in range(cycles.max()):
        mean = (adjacency@weights)/degree
        weights += .45*(mean-weights)*(step<cycles)[:,None]
    # Fade out the fifth influence before four-weight export, to prevent
    # abrupt switches where several shoulder or hip bones meet.
    fifth = np.partition(weights,-5,axis=1)[:,-5:]
    cutoff = fifth.min(1,keepdims=True)
    weights = np.maximum(weights-.8*cutoff,0)
    thumb = np.minimum.reduce([np.linalg.norm(v-joints[f'{side}-finger-1-{idx}'],axis=1)
                               for side in 'lr' for idx in range(1,5)])
    retain = np.clip((.036-thumb)/.016,0,1)[:,None]
    weights = weights*(1-retain)+fine*retain
    ids = np.argsort(-weights,axis=1)[:,:4]
    w = np.take_along_axis(weights,ids,axis=1)
    w /= w.sum(1,keepdims=True)
    from strain import limit_strain
    limit_strain(fitted,np.column_stack([a[a<b],b[a<b]]),rig,[row[0] for row in rig],ids,w)
    return rig,ids,w


def main(work):
    t = load_template()
    fitted, faces, *_ = read_obj(work/'fitted.obj')
    if not np.array_equal(faces,t['quads']):
        raise ValueError('Expected MakeHuman cage topology')
    rig,ids,w = compute(t,fitted)
    (work/'bones.json').write_text(json.dumps(rig,indent=1))
    np.savez(work/'skin.npz',ids=ids,weights=w)
    print('RIG',len(rig),'body bones')


if __name__ == '__main__':
    main(Path(sys.argv[1]))
