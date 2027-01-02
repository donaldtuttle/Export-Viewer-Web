"""Small GLB files and pictures for the tests, including deliberately broken ones."""
import io
import json
import struct
import wave

import numpy as np
from PIL import Image

CORNERS = np.array([[x,y,z] for x in (-.5,.5) for y in (-.5,.5) for z in (-.5,.5)],np.float32)
FACES = np.array([[0,1,3],[0,3,2],[4,6,7],[4,7,5],[0,4,5],[0,5,1],[2,3,7],[2,7,6],[0,2,6],[0,6,4],[1,5,7],[1,7,3]],np.uint32)

class Maker:
    """Collects nodes, clips and pictures and writes them as one GLB."""

    def __init__(self):
        self.data = bytearray()
        self.doc = dict(asset=dict(version='2.0',generator='test'),scene=0,scenes=[dict(nodes=[])],nodes=[],
                        bufferViews=[],accessors=[],meshes=[],materials=[])

    def view(self, raw):
        self.data.extend(bytes(-len(self.data)%4))
        self.doc['bufferViews'].append(dict(buffer=0,byteOffset=len(self.data),byteLength=len(raw)))
        self.data.extend(raw)
        return len(self.doc['bufferViews'])-1

    def array(self, values, kind, limits=False):
        a = np.asarray(values)
        a = a.astype('<u4' if a.dtype.kind in 'iu' else '<f4')
        entry = dict(bufferView=self.view(a.tobytes()),componentType=5125 if a.dtype.kind=='u' else 5126,count=len(a),type=kind)
        if limits:
            entry.update(min=np.atleast_1d(a.min(0)).tolist(),max=np.atleast_1d(a.max(0)).tolist())
        self.doc['accessors'].append(entry)
        return len(self.doc['accessors'])-1

    def node(self, name, parent=None, **values):
        self.doc['nodes'].append(dict(name=name,**values))
        i = len(self.doc['nodes'])-1
        holder = self.doc['scenes'][0] if parent is None else self.doc['nodes'][parent]
        holder.setdefault('nodes' if parent is None else 'children',[]).append(i)
        return i

    def box(self, name, size=(1,1,1), at=(0,0,0), parent=None, color=(.6,.3,.2), **values):
        """Add a box with flat normals, so lighting has something to work with."""
        v = (CORNERS*size+at)[FACES].reshape(-1,3)
        q = v.reshape(-1,3,3)
        n = np.repeat(np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0]),3,0)
        n = n/np.linalg.norm(n,axis=1,keepdims=True)
        self.doc['materials'].append(dict(name=name,pbrMetallicRoughness=dict(baseColorFactor=[*color,1],metallicFactor=0,roughnessFactor=.6)))
        part = dict(attributes=dict(POSITION=self.array(v,'VEC3',True),NORMAL=self.array(n,'VEC3')),
                    indices=self.array(np.arange(len(v),dtype=np.uint32),'SCALAR'),material=len(self.doc['materials'])-1)
        self.doc['meshes'].append(dict(name=name,primitives=[part]))
        return self.node(name,parent,mesh=len(self.doc['meshes'])-1,**values)

    def camera(self, name, fov=40, parent=None, near=.01, far=100, **values):
        self.doc.setdefault('cameras',[]).append(dict(type='perspective',name=name,perspective=dict(yfov=np.radians(fov),znear=near,zfar=far)))
        return self.node(name,parent,camera=len(self.doc['cameras'])-1,**values)

    def move(self, node, path, times, values, mode='LINEAR', clip=0):
        clips = self.doc.setdefault('animations',[])
        while len(clips)<=clip:
            clips.append(dict(name=f'Clip {len(clips)+1}',channels=[],samplers=[]))
        c = clips[clip]
        c['samplers'].append(dict(input=self.array(np.array(times,float),'SCALAR',True),
                                  output=self.array(np.array(values,float),'VEC4' if path=='rotation' else 'VEC3'),interpolation=mode))
        c['channels'].append(dict(sampler=len(c['samplers'])-1,target=dict(node=node,path=path)))

    def texture(self, raw):
        self.doc.setdefault('images',[]).append(dict(bufferView=self.view(raw),mimeType='image/png'))
        self.doc.setdefault('textures',[]).append(dict(source=len(self.doc['images'])-1))
        return dict(index=len(self.doc['textures'])-1)

    def save(self, path):
        self.data.extend(bytes(-len(self.data)%4))
        self.doc['buffers'] = [dict(byteLength=len(self.data))]
        text = json.dumps({k:v for k,v in self.doc.items() if v}).encode()
        text += b' '*(-len(text)%4)
        path.write_bytes(struct.pack('<4sII',b'glTF',2,28+len(text)+len(self.data))+struct.pack('<I4s',len(text),b'JSON')+text
                         +struct.pack('<I4s',len(self.data),b'BIN\0')+self.data)
        return path

def picture(size=(64,48), color=(120,90,60), box=None, mode='RGB'):
    """Return a picture with a light box in it."""
    im = Image.new(mode,size,color)
    if box:
        im.paste((210,200,190) if mode=='RGB' else (210,200,190,255),box)
    return im

def png(im):
    f = io.BytesIO()
    im.save(f,'PNG')
    return f.getvalue()

def passing(path, drop=0.):
    """A box crosses the view of a still camera. drop lowers it until it leaves the frame at the bottom."""
    m = Maker()
    craft = m.node('Craft')
    m.box('Body',(1,.4,1.6),parent=craft)
    m.box('Flame',(.2,.2,3),(0,0,2.3),parent=craft)
    m.box('Ground',(60,.1,60),(0,-6,0))
    m.camera('Chase',parent=None,translation=[0,1,8])
    times = np.linspace(0,2,21)
    way = np.stack([1.2*np.sin(np.pi*times),-drop*np.exp(-((times-1)/.25)**2),0*times],1)
    m.move(craft,'translation',times,way)
    return m.save(path)

def tone(path, seconds, rate=44100):
    """Write a plain 440 Hz tone."""
    t = np.arange(round(seconds*rate))/rate
    with wave.open(str(path),'wb') as f:
        f.setparams((1,2,rate,0,'NONE',''))
        f.writeframes((9000*np.sin(2*np.pi*440*t)).astype('<i2').tobytes())
