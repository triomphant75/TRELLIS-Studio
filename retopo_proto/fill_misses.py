"""Fill the texels the colour transfer missed.

usage: python fill_misses.py texture.png mesh.obj

A texel misses when no generated surface lies in front of it (a thumb poking
out of the original hand, the inside of an eye socket or of the mouth): the
bake leaves it pure black. Missed texels, and the background around the UV
islands (so mipmaps do not bleed black into the seams), take the colour of the
nearest baked texels. Baked texels are left untouched.
"""
import sys
import cv2
import numpy as np
from objio import read_obj


def island_mask(vt, ft, h, w):
    mask = np.zeros((h, w), np.uint8)
    for q in ft:
        p = vt[q] * [w, h]
        p[:, 1] = h - p[:, 1]
        cv2.fillConvexPoly(mask, np.round(p * 4).astype(np.int32), 255, shift=2)
    return mask > 0


def push_pull(img, known):
    """Extend the known texels' colours smoothly over the unknown ones."""
    c = img.astype(np.float32) * known[..., None]
    w = known.astype(np.float32)
    levels = []
    while min(w.shape) > 4:
        levels.append((c, w))
        size = (w.shape[1] // 2, w.shape[0] // 2)
        c, w = cv2.resize(c, size, interpolation=cv2.INTER_AREA), cv2.resize(w, size, interpolation=cv2.INTER_AREA)
    mean = c.sum((0, 1)) / max(w.sum(), 1e-8)
    fill = np.where(w[..., None] > 0, c / np.maximum(w, 1e-8)[..., None], mean)
    for c, w in reversed(levels):
        up = cv2.resize(fill, (w.shape[1], w.shape[0]), interpolation=cv2.INTER_LINEAR)
        fill = c + (1 - w)[..., None] * up  # premultiplied "over"
    return fill


def main(png, obj):
    img = cv2.imread(png, cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    _, _, vt, ft = read_obj(obj)
    inside = island_mask(vt, ft, h, w)
    missed = inside & (img.max(-1) == 0)
    # The outermost baked ring is unreliable (rays grazing the UV seams): it is
    # refilled from the texels just inside it.
    known = cv2.erode((inside & ~missed).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    fill = push_pull(img, known)
    out = np.where(known[..., None], img, np.clip(fill + .5, 0, 255).astype(np.uint8))
    if not known.any() or not cv2.imwrite(png, out):
        raise RuntimeError(f'Empty bake or failed texture write: {png}')
    print(f'FILLED {missed.sum()} missed texels ({missed.sum() / inside.sum() * 100:.2f}% of the islands)')


if __name__ == '__main__':
    main(*sys.argv[1:3])
