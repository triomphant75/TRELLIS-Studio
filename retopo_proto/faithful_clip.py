"""Append only motion tracks and the optional ball to the verified reference GLB."""
import json,struct,sys
from pathlib import Path
from functools import lru_cache


def read(path):
    raw=path.read_bytes()
    size=struct.unpack_from('<I',raw,12)[0]
    return json.loads(raw[20:20+size]),raw[28+size:]


def build(root,kind,folder=None):
    folder=folder or root/'gestes_fideles'
    source=root/'character_source_skin.glb'
    doc,original=read(source)
    clip,raw=read(folder/(kind+'.motion.glb'))
    data=bytearray(original)
    nodes={n['name']:i for i,n in enumerate(doc['nodes']) if 'name' in n}
    @lru_cache(None)
    def copy_view(i):
        v=clip['bufferViews'][i]
        offset=v.get('byteOffset',0)
        data.extend(bytes(-len(data)%4))
        doc['bufferViews'].append(dict(v,buffer=0,byteOffset=len(data)))
        data.extend(raw[offset:offset+v['byteLength']])
        return len(doc['bufferViews'])-1
    @lru_cache(None)
    def copy_accessor(i):
        a=clip['accessors'][i]
        doc['accessors'].append(dict(a,bufferView=copy_view(a['bufferView'])))
        return len(doc['accessors'])-1
    if kind=='lancer':
        ball,=[n for n in clip['nodes'] if n.get('name')=='Balle']
        mesh=clip['meshes'][ball['mesh']]
        for p in mesh['primitives']:
            p['attributes']={k:copy_accessor(i) for k,i in p['attributes'].items()}
            p['indices']=copy_accessor(p['indices'])
            mat=clip['materials'][p['material']]
            assert mat['name'] in ('Orange','Creme')
            p['material']=len(doc['materials'])
            doc['materials'].append(mat)
        nodes['Balle']=len(doc['nodes'])
        doc['scenes'][doc.get('scene',0)]['nodes'].append(nodes['Balle'])
        doc['nodes'].append(dict(ball,mesh=len(doc['meshes'])))
        doc['meshes'].append(mesh)
    for node in clip['nodes']:
        label=node.get('name')
        if label not in ('BlinkLeft','BlinkRight') or 'mesh' not in node:
            continue
        mesh=clip['meshes'][node['mesh']]
        for p in mesh['primitives']:
            for attrs in [p['attributes'],*p['targets']]:
                for key in attrs:
                    attrs[key]=copy_accessor(attrs[key])
            p['indices']=copy_accessor(p['indices'])
            mat=clip['materials'][p['material']]
            p['material']=len(doc['materials'])
            doc['materials'].append(mat)
        skin=clip['skins'][node['skin']]
        mapped=[nodes[clip['nodes'][i]['name']] for i in skin['joints']]
        binding=dict(joints=mapped,inverseBindMatrices=copy_accessor(skin['inverseBindMatrices']))
        nodes[label]=len(doc['nodes'])
        doc['scenes'][doc.get('scene',0)]['nodes'].append(nodes[label])
        doc['nodes'].append(dict(node,mesh=len(doc['meshes']),skin=len(doc['skins'])))
        doc['meshes'].append(mesh)
        doc['skins'].append(binding)
    anim,=clip['animations']
    anim['name']=kind
    for s in anim['samplers']:
        for k in ('input','output'):
            s[k]=copy_accessor(s[k])
    for c in anim['channels']:
        target=c['target']
        target['node']=nodes[clip['nodes'][target['node']]['name']]
    doc['animations']=[anim]
    data.extend(bytes(-len(data)%4))
    doc['buffers'][0]['byteLength']=len(data)
    desc=json.dumps(doc,separators=(',',':'),allow_nan=False).encode()
    desc+=b' '*(-len(desc)%4)
    dst=folder/(kind+'.glb')
    dst.write_bytes(struct.pack('<4sIIII',b'glTF',2,28+len(desc)+len(data),len(desc),0x4e4f534a)+
                    desc+struct.pack('<II',len(data),0x004e4942)+data)
    base,_=read(source)
    saved,buf=read(dst)
    assert buf[:len(original)]==original
    for k in ('meshes','skins','materials','textures','images','nodes','accessors','bufferViews'):
        assert saved[k][:len(base[k])]==base[k],k
    print('Verified original geometry, skin and textures',dst)


if __name__=='__main__':
    for name in ('lancer','bras_tendu','au_revoir'):
        build(Path(sys.argv[1]),name)
