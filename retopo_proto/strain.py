"""Limit excessive edge stretch by adjusting existing bone influences."""
import numpy as np
from scipy.spatial.transform import Rotation


def limit_strain(v,edges,rig,names,ids,weights):
    # Pose one subtree at a time in the neutral glTF frame. The descendants
    # move together, so each vertex has a single scalar influence to solve.
    hierarchy = {row[0]:row[1] for row in rig}
    hierarchy.update(LeftEye='Head',RightEye='Head')
    pivots = {row[0]:np.asarray(row[2]) for row in rig}
    a,b = edges.T
    for bone,axis,angle in [('Head',1,45),('Head',0,20),('LeftArm',2,100),('RightArm',2,-100),
                            ('LeftUpLeg',0,-65),('RightUpLeg',0,-65),
                            ('LeftForeArm',0,-75),('RightForeArm',0,-75)]:
        group = {bone}
        for name,parent in hierarchy.items():
            if parent in group:
                group.add(name)
        slots = np.array([name in group for name in names])[ids]
        total = (weights*slots).sum(1)
        crossing = (np.maximum(total[a],total[b])>0)&(np.minimum(total[a],total[b])<1)
        if not crossing.any():
            continue
        rows,local = np.unique(edges[crossing],return_inverse=True)
        i,j = local.reshape(-1,2).T
        p = v[rows]-pivots[bone]
        move = Rotation.from_rotvec(np.eye(3)[axis]*np.deg2rad(angle)).apply(p)-p
        target = 1.36*np.linalg.norm(p[i]-p[j],axis=1)
        base = total[rows].astype(float)
        free = (base>1e-6)&(base<1-1e-6)
        value = base.copy()
        for _ in range(32):
            posed = p+move*value[:,None]
            diff = posed[i]-posed[j]
            length = np.linalg.norm(diff,axis=1)
            bad = length>target
            if not bad.any():
                break
            u,w = i[bad],j[bad]
            normal = diff[bad]/np.maximum(length[bad,None],1e-12)
            g = (normal*move[u]).sum(1)*free[u]
            h = -(normal*move[w]).sum(1)*free[w]
            step = (length[bad]-target[bad])/(g*g+h*h+1e-10)
            delta = np.bincount(u,g*step,len(rows))+np.bincount(w,h*step,len(rows))
            count = np.bincount(u,minlength=len(rows))+np.bincount(w,minlength=len(rows))
            value = np.clip(value-.75*delta/np.maximum(count,1),np.maximum(0,base-.12),np.minimum(1,base+.12))
        active = rows[free]
        x,y = base[free,None],value[free,None]
        weights[active] *= np.where(slots[active],y/x,(1-y)/(1-x))
        weights[active] /= weights[active].sum(1,keepdims=True)
    return weights

