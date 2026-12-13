"""Fit a smooth spatial warp instead of snapping individual loops onto a shell."""
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates


def smooth_fit(start, goal, scales, trust=None):
    v = start.copy()
    height = np.ptp(v[:, 1])
    if trust is None:
        trust = np.ones(len(v))
    for scale, repeats in scales:
        for _ in range(repeats):
            coord = (v - v.min(0)) / (scale * height) + 5
            shape = tuple(np.ceil(coord.max(0)).astype(int) + 6)
            if any(n <= 0 for n in shape) or np.prod(shape,dtype=float)>12_000_000:
                raise ValueError('Unexpected proportions for a standing humanoid.')
            # Trilinear splat onto a uniform grid. Normalized convolution keeps
            # nearby layers of the lips, toes and ears moving together.
            low = coord.astype(int)
            frac = coord - low
            grid = np.zeros((*shape, 4))
            values = np.column_stack((goal - v, np.ones(len(v)))) * trust[:, None]
            for corner in np.ndindex(2, 2, 2):
                weight = np.prod(np.where(corner, frac, 1-frac), axis=1)
                np.add.at(grid, tuple((low + corner).T), values * weight[:, None])
            sample = np.array([map_coordinates(gaussian_filter(g, 1), coord.T, order=1)
                               for g in np.moveaxis(grid, -1, 0)]).T
            shift = sample[:, :3] / np.maximum(sample[:, 3:], 1e-10)
            v += shift * np.minimum(.8, .45 * scale * height / np.maximum(
                np.linalg.norm(shift, axis=1, keepdims=True), 1e-10))
    return v
