"""Studio job adapter. Only the verified rigged GLB leaves the temporary directory."""
from pathlib import Path
import subprocess
import sys
from studio_import import find_blender, validate_glb
from .runtime_paths import detector

HERE = Path(__file__).resolve().parent


def check_source(path,source_skin=False):
    detector()
    if not find_blender() or not (HERE/'makehuman_base.obj').is_file():
        raise ValueError('Install Blender and the topology prototype resources first.')
    data = validate_glb(path)
    if source_skin:
        from .source_skin import placement
        meshes = data.get('meshes',[])
        primitives = meshes[0]['primitives'] if len(meshes)==1 else []
        if (len(primitives)!=1 or primitives[0].get('mode',4)!=4 or 'indices' not in primitives[0]
                or primitives[0].get('targets') or primitives[0].get('extensions')
                or len(data.get('buffers',[]))!=1 or 'uri' in data['buffers'][0]):
            raise ValueError('Original mesh mode needs a single indexed triangle surface with embedded data.')
        placement(data)
    if data.get('skins') or data.get('animations') or sum('mesh' in n for n in data.get('nodes',[])) != 1:
        raise ValueError('Choose a single static humanoid mesh in a frontal A or T pose.')


def run(source, target, progress, extras=False, source_skin=False):
    from glb_data import read, posed_bounds
    check_source(source,source_skin)
    out = target.parent/'retopo'
    cmd = [sys.executable,'-u',str(HERE/'run.py'),str(source),str(out)]
    if extras:
        cmd.append('--extras')
    if source_skin:
        cmd.append('--source-skin')
    steps = [('Fitting the humanoid template',.05),('Subdividing the cage',.31),
             ('Fitting surface details',.35),('Baking textures',.64),
             ('Computing joint weights',.82),('Binding the skeleton',.86),
             ('Extracting accessories',.92)]
    progress(*steps[0])
    with subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors='replace') as proc:
        for line in proc.stdout:
            print(line,end='',flush=True)
            if line.startswith('[extras]'):
                progress('Separating clothing and checking seams',.94)
            elif line.startswith('[parts]'):
                progress('Testing poses',.96)
            for i in range(1,len(steps)):
                if line.startswith(f'[{i}/6 ') and (i < 6 or extras):
                    progress(*steps[i])
        if proc.wait():
            raise ValueError('Topology fitting failed. Check the pose and the finishing log.')
    progress('Checking the exported skeleton',.97)
    output = out/'character_parts.glb' if extras else out/'character_rigged.glb'
    if source_skin:
        output = out/'character_source_skin.glb'
    attached = extras and int((out/'work/attachment_count.txt').read_text())>0
    data, binary = read(output)
    low, high = posed_bounds(data,binary)
    bones = len({j for skin in data.get('skins',[]) for j in skin['joints']})
    if bones != 54:
        raise ValueError('Incomplete humanoid skeleton')
    prims = [p for mesh in data['meshes'] for p in mesh['primitives']]
    acc = data['accessors']
    texture_size = 4096
    if source_skin:
        from glb_data import image
        texture_size = max((max(image(data,binary,i).size) for i in range(len(data.get('images',[])))),default=0)
    output.replace(target)
    return dict(bones=bones, animations=0, texture_size=texture_size, materials=len(data.get('materials',[])),
                source_skin=source_skin,
                height_m=float(high[1]-low[1]), dimensions_m=(high-low).tolist(),
                triangles=sum(acc[p['indices']]['count']//3 for p in prims),
                vertices=sum(acc[p['attributes']['POSITION']]['count'] for p in prims),
                extras=attached, parts=[m.get('name') for m in data['meshes']])
