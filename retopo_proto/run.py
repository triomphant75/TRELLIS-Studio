"""Whole prototype pipeline: generated model -> animation-ready textured character.

usage: python run.py path/to/model.glb out_dir
"""
import os
import subprocess
import sys
import time
from pathlib import Path
from runtime_paths import blender

HERE = Path(__file__).resolve().parent
PY = sys.executable


def step(name, cmd):
    t0 = time.time()
    r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
    keep = [l for l in (r.stdout + r.stderr).splitlines()
            if any(k in l for k in ('fit done', 'face', 'hand:', 'lip gap', 'refined', 'SUBDIVIDED', 'outer skin', 'BAKED',
                                    'GARMENTS', 'PARTS', 'EXTRAS', 'POSE QUALITY', 'REST VERIFIED', 'SOURCE SKIN', 'FILLED', 'RIG', 'CHECKED', 'EXPORTED', 'Error', 'Traceback'))]
    print(f'[{name}] {time.time() - t0:.0f}s', *keep, sep='\n  ')
    if r.returncode:
        print((r.stdout + r.stderr)[-3000:])
        sys.exit(r.returncode)


def main(glb, out):
    glb, out = Path(glb).resolve(), Path(out).resolve()
    os.environ['RETOPO_PYTHON'] = PY  # bake_export.py fills missed texels with it
    work = out / 'work'
    work.mkdir(parents=True, exist_ok=True)
    step('1/6 fit template', [PY, 'fit.py', str(glb), str(work)])
    step('2/6 subdivide', [blender(), '-b', '--factory-startup', '--python-exit-code', '1', '--python', 'subdivide.py', '--',
                           str(work / 'fitted.obj'), str(work / 'fitted_sub.obj'), '1'])
    step('3/6 refit detail', [PY, 'refine.py', str(glb), str(work / 'fitted_sub.obj'), str(work / 'fitted_sub_refined.obj')])
    step('4/6 bake + export', [blender(), '-b', '--factory-startup', '--python-exit-code', '1', '--python', 'bake_export.py', '--',
                               str(glb), str(work / 'fitted.obj'), str(work / 'fitted_sub_refined.obj'), str(out)])
    step('5/6 rig weights', [PY, 'rig_weights.py', str(work)])
    step('6/6 bind and export', [blender(), '-b', '--factory-startup', '--python-exit-code', '1',
                                '--python', 'rig_blender.py', '--', str(out)])
    if '--extras' in sys.argv[3:]:
        step('extras', [blender(), '-b', '--factory-startup', '--python-exit-code', '1',
                        '--python', 'extras.py', '--', str(out)])
        step('clothes', [PY, 'garments.py', str(out)])
        step('parts', [blender(), '-b', '--factory-startup', '--python-exit-code', '1',
                       '--python', 'parts_blender.py', '--', str(out)])
    name = 'character_parts' if '--extras' in sys.argv[3:] else 'character_rigged'
    step('pose checks', [blender(), '-b', '--factory-startup', '--python-exit-code', '1',
                         '--python', 'pose_quality.py', '--', str(out/(name+'.glb'))])
    if '--source-skin' in sys.argv[3:]:
        step('source skin', [PY, 'source_skin.py', str(glb), str(out)] + (['--extras'] if '--extras' in sys.argv[3:] else []))
        for script,files in [('check_source_skin.py',[str(glb),str(out)]),
                             ('pose_quality.py',[str(out/'character_source_skin.glb')])]:
            step(script, [blender(), '-b', '--factory-startup', '--python-exit-code', '1',
                          '--python', script, '--', *files])
        name = 'character_source_skin'
    print('done:', out/(name+'.glb'), out/(name+'.blend'))


if __name__ == '__main__':
    main(*sys.argv[1:3])



