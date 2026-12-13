"""Estimate a front depth correction using the colours of the cheeks and crown."""
import json
import numpy as np
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter, map_coordinates

# Distances in interocular units, origin midway between the eyeballs.
STEP = .055
X,Y = np.mgrid[-22:23,-41:19] * STEP
GRID = np.column_stack((X.ravel(),Y.ravel()))


def visible(points):
    keep = (abs(points[:,0])<1.4)&(points[:,1]>-2.5)&(points[:,1]<1.3)&(points[:,2]>-.45)
    ids = np.flatnonzero(keep)
    if len(ids)<80:
        return None
    d,i = cKDTree(points[ids,:2]).query(GRID,k=16)
    z = np.where(d<.105,points[ids[i],2],-np.inf)
    best = ids[i[np.arange(len(i)),z.argmax(1)]]
    return best, np.isfinite(z.max(1))


def ramp(x):
    a = np.clip(x,0,1)
    return a*a*(3-2*a)


def apply(points, field):
    x,y,z = points.T
    dz = map_coordinates(field,[x/STEP+22,y/STEP+41],order=1,mode='constant')
    # One continuous displacement through lips and oral cavity. The fade
    # spans more than twice the maximum displacement to avoid folding.
    out = points.copy()
    out[:,2] += dz*ramp((z+.65)/.95)
    return out


def improve(target, source, fitted, eyes, folder):
    center = np.mean(eyes,axis=0)
    span = np.linalg.norm(eyes[0]-eyes[1])
    if not .023<span<.13:
        return fitted
    src = (source-center)/span
    body = (fitted-center)/span
    surface, current = visible(src),visible(body)
    if surface is None or current is None or target.visual.kind!='texture':
        return fitted
    ids,valid = surface
    j,covered = current
    colors = np.asarray(target.visual.to_color().vertex_colors)
    if colors.ndim!=2 or len(colors)!=len(source) or colors.shape[1]<3:
        return fitted
    rgb = colors[ids,:3].astype(float)
    chroma = rgb / np.maximum(rgb.sum(1,keepdims=True),1)
    x,y = GRID.T
    cheek = valid & (abs(x)>.52)&(abs(x)<.79)&(y<-.18)&(y>-.5)
    crown = valid & (y>.55)&(abs(x)>.28)
    if min(cheek.sum(),crown.sum())<15:
        return fitted
    skin,hair = [np.median(chroma[m],axis=0) for m in (cheek,crown)]
    ds,dh = [np.linalg.norm(chroma-c,axis=1) for c in (skin,hair)]
    if np.linalg.norm(skin-hair)<.035:
        return fitted
    good = valid & covered & (ds<dh) & (ds<.12) & (y<.24) & (y>-2.06) & (abs(x)<1.)
    # Exclude sockets and avoid imposing the contours of eyebrows.
    orbit = np.hypot(abs(x)-.5,y)
    good &= orbit>.29
    delta = src[ids,2]-body[j,2]
    good &= abs(delta)<.65
    hold = good & ((np.arange(len(x))%4)==0)
    train = good & ~hold
    if train.sum()<100 or hold.sum()<25:
        return fitted
    def blur(a):
        return gaussian_filter(a.reshape(X.shape).astype(float),2.1)
    field = blur(np.clip(delta,-.35,.35)*train)/np.maximum(blur(train),.12)
    field *= (ramp((1.04-abs(x))/.38)*ramp((y+2.17)/.38)*ramp((.36-y)/.35)
              *ramp((orbit-.24)/.16)).reshape(X.shape)
    # Re-evaluate the residual after the broad alignment. Use a smaller
    # neighbourhood to preserve the nose bridge and round the chin.
    adjusted = apply(body,field)
    residual = src[ids,2]-adjusted[j,2]
    strength = ramp((1-abs(x))/.42)*ramp((y+2.10)/.30)*ramp((.29-y)/.35)*ramp((orbit-.26)/.17)
    def detail(a):
        return gaussian_filter(a.reshape(X.shape).astype(float),1.35)
    extra = detail(np.clip(residual,-.13,.13)*train)/np.maximum(detail(train),.24)
    candidate = apply(body,np.clip(field+.7*extra*strength.reshape(X.shape),-.41,.41))
    if abs(src[ids[hold],2]-candidate[j[hold],2]).mean()<abs(residual[hold]).mean():
        adjusted = candidate
    before = abs(delta[hold]).mean()
    after = abs(src[ids[hold],2]-adjusted[j[hold],2]).mean()
    report = dict(samples=int(train.sum()),validation=int(hold.sum()),before=float(before*span),
                  after=float(after*span),skin=skin.tolist(),hair=hair.tolist(),accepted=bool(after<before*.95))
    # Pass exact source colours through to the attachment extractor.
    # BMesh can merge UV seams, so match by world position.
    np.savez(folder/'face_samples.npz', points=target.vertices, rgb=colors[:,:3])
    (folder/'face_depth.json').write_text(json.dumps(report,indent=2))
    print('face depth',report)
    if report['accepted']:
        return center + span*adjusted
    return fitted
