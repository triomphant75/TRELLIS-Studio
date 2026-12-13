"""Locate the wrist and match cross sections without moving individual finger loops."""
import numpy as np
from scipy.ndimage import gaussian_filter1d


def frame(elbow, tip):
    axis = tip-elbow
    axis = axis/np.linalg.norm(axis)
    lateral = np.cross([0,0,1],axis)
    lateral /= np.linalg.norm(lateral)
    return np.column_stack((axis,lateral,np.cross(axis,lateral)))


def sections(points, bins, width, minimum):
    result = np.full((len(bins),4),np.nan)
    for i,x in enumerate(bins):
        selected = points[np.abs(points[:,0]-x)<width,1:]
        if len(selected)>=minimum:
            result[i] = np.percentile(selected,[2,98],axis=0).ravel()
    return result


def locate(pg, samples):
    for side in 'lr':
        e,w,t = [pg[side+'_'+name] for name in ('elbow','wrist','fingertip')]
        length = np.linalg.norm(t-e)
        if length<.08:
            continue
        basis = frame(e,t)
        local = (samples-e)@basis/length
        local = local[np.linalg.norm(local[:,1:],axis=1)<.27]
        bins = np.linspace(.27,.75,49)
        q = sections(local,bins,.02,16)
        ok = np.isfinite(q).all(1)
        if ok.sum()<40:
            continue
        sizes = q[ok,2:]-q[ok,:2]
        area = gaussian_filter1d(sizes.prod(1),2)
        i = area.argmin()
        if i<4 or i>len(area)-6 or area[i]>.88*min(area[:i].max(),area[i:].max()):
            continue
        center = (q[ok][i,2:]+q[ok][i,:2])/2
        candidate = e + length*(basis@np.r_[bins[ok][i],center])
        if np.linalg.norm(candidate-w)<.23*length:
            print(side,'hand: wrist at',round(bins[ok][i],3),'of elbow to tip')
            pg[side+'_wrist'] = candidate


def conform(v, samples, pg):
    result = v.copy()
    for side in 'lr':
        e,t = pg[side+'_elbow'],pg[side+'_fingertip']
        length = np.linalg.norm(t-e)
        if length<.08:
            continue
        basis = frame(e,t)
        local = (v-e)@basis/length
        ref = (samples-e)@basis/length
        ids = np.flatnonzero((local[:,0]>.12)&(local[:,0]<1.15)&(np.linalg.norm(local[:,1:],axis=1)<.31))
        ref = ref[np.linalg.norm(ref[:,1:],axis=1)<.3]
        bins = np.linspace(.17,.98,55)
        a,b = sections(local[ids],bins,.032,5),sections(ref,bins,.032,12)
        good = np.isfinite(a+b).all(1)&((a[:,2:]-a[:,:2]).min(1)>.055)
        if good.sum()<30:
            continue
        def profile(values):
            return gaussian_filter1d(np.stack([np.interp(bins,bins[good],col[good])
                                     for col in values.T],axis=1),1.6,axis=0)
        a,b = profile(a),profile(b)
        scale = np.clip((b[:,2:]-b[:,:2])/(a[:,2:]-a[:,:2]),.76,1.58)
        center = (a[:,:2]+a[:,2:])/2
        delta = np.clip((b[:,:2]+b[:,2:])/2-center,-.065,.065)
        # Fused fingers on the source can change width abruptly where the
        # thumb ends. Keep the four finger chains on a common smooth curve.
        influence = np.clip((bins-.48)/.25,0,1)[:,None]
        for arr in (scale,delta):
            arr += (gaussian_filter1d(arr,5,axis=0)-arr)*influence
        x = local[ids,0]
        def interpolate(arr):
            return np.stack([np.interp(x,bins,c) for c in arr.T],1)
        correction = (local[ids,1:]-interpolate(center))*interpolate(scale-1)+interpolate(delta)
        weight = np.clip((x-.17)/.18,0,1)*np.clip((1.04-x)/.26,0,1)
        weight *= np.clip((.31-np.linalg.norm(local[ids,1:],axis=1))/.065,0,1)
        result[ids] += (weight[:,None]*correction)@basis[:,1:].T*length
    return result
