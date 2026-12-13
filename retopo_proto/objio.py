"""Minimal quad OBJ reader/writer that keeps UVs."""
import numpy as np


def read_obj(path):
    v, vt, f, ft = [], [], [], []
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            if line.startswith('v '):
                v.append([float(x) for x in line.split()[1:4]])
            elif line.startswith('vt '):
                vt.append([float(x) for x in line.split()[1:3]])
            elif line.startswith('f '):
                items = [p.split('/') for p in line.split()[1:]]
                f.append([int(p[0]) - 1 for p in items])
                ft.append([int(p[1]) - 1 for p in items])
    if any(len(q) != 4 for q in f):
        raise ValueError(f'{path} is not all quads.')
    return np.asarray(v), np.asarray(f), np.asarray(vt), np.asarray(ft)


def write_obj(path, v, f, vt, ft, header=''):
    with open(path, 'w', encoding='utf-8') as fh:
        if header:
            fh.write(f'# {header}\n')
        fh.writelines(f'v {x:.6f} {y:.6f} {z:.6f}\n' for x, y, z in v)
        fh.writelines(f'vt {a:.6f} {b:.6f}\n' for a, b in vt)
        for q, uq in zip(f, ft):
            fh.write('f ' + ' '.join(f'{a + 1}/{b + 1}' for a, b in zip(q, uq)) + '\n')
