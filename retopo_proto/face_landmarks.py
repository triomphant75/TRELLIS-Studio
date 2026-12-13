"""Five facial landmarks (eyes, nose, mouth corners) from a front render + YuNet."""
import subprocess
from pathlib import Path
import numpy as np
import cv2

from runtime_paths import blender, detector

HERE = Path(__file__).parent
NAMES = ('r_eye', 'l_eye', 'nose_tip', 'r_mouth', 'l_mouth')  # image left = character right


def front_surface(vertices, x, y, win=.006):
    near = vertices[(np.abs(vertices[:, 0] - x) < win) & (np.abs(vertices[:, 1] - y) < win)]
    return np.array([x, y, near[:, 2].max()]) if len(near) else None


def detect_face(mesh_path, vertices, points, scale, offset, png):
    cy = (points['neck'][1] + points['head_top'][1]) / 2
    size = 1.25 * (points['head_top'][1] - points['neck'][1])
    subprocess.run([blender(), '-b', '--factory-startup', '--python-exit-code', '1', '--python', str(HERE / 'head_render.py'), '--',
                    str(mesh_path), str(png), str(scale), *map(str, offset), '0', str(cy), str(size)],
                   check=True, capture_output=True)
    img = cv2.imread(str(png))
    h, w = img.shape[:2]
    det = cv2.FaceDetectorYN.create(str(detector()), '', (w, h), .5, .3, 5)
    _, faces = det.detect(img)
    if faces is None or not len(faces):
        return None, img
    face = faces[np.argmax(faces[:, 14])]
    pix = face[4:14].reshape(5, 2)
    out = {}
    for name, (px, py) in zip(NAMES, pix):
        x = (px - w / 2) / w * size
        y = cy - (py - h / 2) / h * size
        out[name] = front_surface(vertices, x, y)
        cv2.circle(img, (int(px), int(py)), 4, (0, 0, 255), -1)
        cv2.putText(img, name, (int(px) + 5, int(py) - 5), cv2.FONT_HERSHEY_SIMPLEX, .4, (0, 0, 255), 1)
    out['score'] = float(face[14])
    cv2.imwrite(str(png), img)
    return out, img
