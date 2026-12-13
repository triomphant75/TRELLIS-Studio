"""Anatomical and texture cues for splitting the visible garment surface."""
from pathlib import Path
import numpy as np
from scipy import sparse
import cv2
from objio import read_obj


def classify(out):
    work = out/'work'
    v,quads,uv,ft = read_obj(work/'fitted_sub_refined.obj')
    image = cv2.imread(str(out/'basecolor.png'))
    colors = cv2.cvtColor(image,cv2.COLOR_BGR2LAB)
    h,w = image.shape[:2]
    u,t = uv[ft].mean(1).T
    lab = colors[np.clip(((1-t)*h).astype(int),0,h-1),np.clip((u*w).astype(int),0,w-1)].astype(float)
    centers = v[quads].mean(1)
    import json
    bones = json.loads((work/'bones.json').read_text())
    joints = {name:np.asarray(p) for name,_,p,_ in bones}
    height = np.ptp(v[:,1])
    x,y,z = ((centers-joints['Hips'])/height).T
    x = abs(x)
    def level(name):
        return (joints[name][1]-joints['Hips'][1])/height
    hip = level('LeftUpLeg')
    knee = level('LeftLeg')
    foot = level('LeftFoot')
    neck = level('Neck')
    arm = abs(joints['LeftArm'][0]-joints['Hips'][0])/height
    elbow = level('LeftForeArm')
    # Estimate colours from interior regions only. Refuse labels when
    # the material cannot be distinguished from exposed skin.
    seeds = [(y>neck+.015)&(y<neck+.075)&(x<.045)&(z>.04),
             (x<arm*.57)&(y>.09)&(y<neck-.09),
             (y>knee-.045)&(y<knee+.025)&(x<arm*1.3),
             (y<foot+.014)&(x<arm*1.6)]
    if min(m.sum() for m in seeds)<10:
        return np.zeros(len(quads),int)
    palette = np.stack([np.median(lab[m],axis=0) for m in seeds])
    palette[0] = np.median(lab[(x>arm*1.15)&(y<elbow-.02)&(y>hip+.02)],axis=0) if (
        (x>arm*1.15)&(y<elbow-.02)&(y>hip+.02)).sum()>80 else palette[0]
    dist = np.linalg.norm(lab[:,None]-palette,axis=2)
    limits = [np.ones(len(y),bool),
              (y>hip-.06)&(y<neck+.012)&((x<arm*1.05)|(y>elbow-.02)),
              (y<hip+.08)&(y>foot-.02)&(x<arm*1.28),
              (y<foot+.10)&(x<arm*1.55)]
    score = np.minimum(dist,100.)
    for k in range(1,4):
        if np.linalg.norm(palette[k]-palette[0])<22:
            score[:,k] = 1000
        score[~limits[k],k] = 1000
    score[:,0] += 12*((y<neck-.06)&(x<arm)&(y>knee))
    # Neighbour smoothing on the mesh, across UV seams.
    incidence = sparse.csr_matrix((np.ones(quads.size),(np.arange(len(quads)).repeat(4),quads.ravel())),
                                  shape=(len(quads),len(v)))
    adj = incidence@incidence.T
    adj.setdiag(0)
    adj = adj>=2
    labels = score.argmin(1)
    for _ in range(10):
        votes = adj @ np.eye(4)[labels]
        labels = (score-10*votes).argmin(1)
    for k in range(1,4):
        ids = np.flatnonzero(labels==k)
        if not len(ids):
            continue
        _,group = sparse.csgraph.connected_components(adj[ids][:,ids])
        counts = np.bincount(group)
        labels[ids[counts[group]<max(30,len(ids)*.02)]]=0
    # Fill small unassigned islands within a garment, leaving true openings.
    ids = np.flatnonzero(labels==0)
    if len(ids):
        _,group = sparse.csgraph.connected_components(adj[ids][:,ids])
        for island in np.flatnonzero(np.bincount(group)<100):
            members = ids[group==island]
            neighbors = np.unique(labels[adj[members].indices])
            neighbors = neighbors[neighbors!=0]
            if len(neighbors)==1:
                labels[members] = neighbors[0]
    # Restrict colour repair to the visible upper garment directly behind
    # a detached lock. Do not remove similar colours elsewhere on the model.
    from scipy.spatial import cKDTree
    samples = np.load(work/'head_attachments.npy') if (work/'head_attachments.npy').is_file() else []
    data = json.loads((work/'face_depth.json').read_text())
    if data and len(samples) and (labels==1).any():
        samples = samples[(samples[:,1]<joints['Neck'][1])&(samples[:,2]>joints['Neck'][2])]
        if len(samples)>20:
            distance,idx = cKDTree(samples[:,:2]).query(centers[:,:2])
            behind = samples[idx,2]-centers[:,2]
            affected = (labels==1)&(distance<.008*height)&(behind>0)&(behind<.06*height)
            mask = np.zeros((h,w),np.uint8)
            for q in ft[affected]:
                pts = np.round(uv[q]*[w,-h]+[0,h]).astype(np.int32)
                cv2.fillConvexPoly(mask,pts,255)
            iy,ix = np.nonzero(mask)
            rgb = image[iy,ix,::-1].astype(float)
            chroma = rgb/np.maximum(rgb.sum(1,keepdims=True),1)
            mask[iy,ix] = 255*(np.linalg.norm(chroma-data['hair'],axis=1)<.064)
            mask = cv2.dilate(mask,np.ones((5,5),np.uint8))
            if 0 < cv2.countNonZero(mask) < .02*h*w:
                repaired = cv2.inpaint(image,mask,5,cv2.INPAINT_TELEA)
                if not cv2.imwrite(str(out/'garment_color.png'),repaired):
                    raise RuntimeError('Garment texture write failed')
                (work/'garment_repair.txt').write_text(str(cv2.countNonZero(mask)))
    return labels


if __name__=='__main__':
    import sys
    out = Path(sys.argv[-1])
    (out/'work/garment_repair.txt').write_text('0')
    labels = classify(out)
    np.save(out/'work/garments.npy',labels)
    print('GARMENTS',np.bincount(labels))
