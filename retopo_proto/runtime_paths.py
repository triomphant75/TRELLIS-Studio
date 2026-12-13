from pathlib import Path
import hashlib
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))


def blender():
    from studio_import import find_blender
    path = find_blender()
    if not path:
        raise FileNotFoundError('Blender not found. Set TRELLIS_BLENDER to the executable.')
    return str(path)


def detector():
    from pixal3d_runtime import load_manifest, verified_face_detector
    try:
        return verified_face_detector(ROOT)
    except RuntimeError:
        local = Path(__file__).with_name('yunet.onnx')
        expected = load_manifest(ROOT)['face_detector']
        if local.is_file() and hashlib.sha256(local.read_bytes()).hexdigest() == expected['sha256']:
            return local
        raise ValueError('Install the verified YuNet detector with Pixal3D.') from None
