"""Read a self-contained GLB and pose its nodes at any time. Needs only NumPy, no browser."""
from fnmatch import fnmatchcase
import json
from pathlib import Path
import struct

import numpy as np

TYPES = {5120:'i1', 5121:'u1', 5122:'<i2', 5123:'<u2', 5125:'<u4', 5126:'<f4'}
WIDTH = dict(SCALAR=1, VEC2=2, VEC3=3, VEC4=4, MAT2=4, MAT3=9, MAT4=16)
PACKED = ('KHR_draco_mesh_compression', 'EXT_meshopt_compression', 'KHR_meshopt_compression')
REST = dict(translation=(0.,0.,0.), rotation=(0.,0.,0.,1.), scale=(1.,1.,1.))

def rotation_matrix(q):
    """Turn (..., 4) xyzw quaternions into (..., 3, 3) rotations."""
    q = np.asarray(q,float)
    x,y,z,w = np.moveaxis(q/np.linalg.norm(q,axis=-1,keepdims=True),-1,0)
    rows = [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w), 2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w),
            2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]
    return np.stack(rows,-1).reshape(*q.shape[:-1],3,3)

def slerp(a, b, t):
    """Turn from a to b the short way, as glTF players do."""
    dot = (a*b).sum(-1,keepdims=True)
    b, dot = np.where(dot<0,-b,b), np.abs(dot).clip(0,1)
    angle = np.arccos(dot)
    near = np.sin(angle)<1e-6
    size = np.where(near,1,np.sin(angle))
    mixed = np.where(near,1-t,np.sin((1-t)*angle)/size)*a + np.where(near,t,np.sin(t*angle)/size)*b
    return mixed/np.linalg.norm(mixed,axis=-1,keepdims=True)

def outline(points, limit=5000):
    """Keep the points that can be outermost from any direction.

    Small clouds stay exact. Larger ones keep the extremes in 2000 directions, which can
    understate the silhouette by about 0.1% of its radius.
    """
    points = np.unique(np.asarray(points,np.float32),axis=0)
    if len(points)<=limit:
        return points.astype(float)
    i = np.arange(2000)+.5
    z, turn = 1-i/1000, np.pi*(1+5**.5)*i
    ring = np.sqrt(1-z*z)
    way = np.stack([ring*np.cos(turn),ring*np.sin(turn),z]).astype(np.float32)
    best, pick = np.full(2000,-np.inf,np.float32), np.zeros(2000,int)
    for at in range(0,len(points),20000):
        reach = points[at:at+20000]@way
        row = reach.argmax(0)
        reach = reach[row,np.arange(2000)]
        more = reach>best
        best[more], pick[more] = reach[more], row[more]+at
    return points[np.unique(pick)].astype(float)

class Glb:
    def __init__(self, path):
        self.path = Path(path)
        raw = self.path.read_bytes()
        if len(raw)<20 or raw[:4]!=b'glTF' or struct.unpack_from('<II',raw,4)!=(2,len(raw)):
            raise ValueError(f'{self.path.name} is not a complete GLB 2.0 file')
        chunks, at = {}, 12
        while at+8<=len(raw):
            size,kind = struct.unpack_from('<I4s',raw,at)
            if at+8+size>len(raw):
                raise ValueError(f'{self.path.name} is cut short')
            chunks.setdefault(kind,raw[at+8:at+8+size])
            at += 8+size
        self.doc, self.data = json.loads(chunks[b'JSON']), chunks.get(b'BIN\0',b'')
        self.nodes = self.doc.get('nodes',[])
        scenes = self.doc.get('scenes') or [dict(nodes=list(range(len(self.nodes))))]
        self.parent, self.active, seen = {}, [], set()
        stack = list(reversed(scenes[self.doc.get('scene',0)].get('nodes',[])))
        while stack:
            i = stack.pop()
            if i in seen or not 0<=i<len(self.nodes):
                raise ValueError('The scene has a loop or a missing node')
            seen.add(i)
            self.active.append(i)
            for j in reversed(self.nodes[i].get('children',[])):
                self.parent[j] = i
                stack.append(j)
        self.morphing = {c['target'].get('node') for clip in self.doc.get('animations',[])
                         for c in clip['channels'] if c['target']['path']=='weights'}
        self.moving = {c['target'].get('node') for clip in self.doc.get('animations',[])
                       for c in clip['channels'] if c['target']['path']!='weights'}

    def name(self, i):
        return self.nodes[i].get('name') or f'Node {i}'

    def find(self, patterns):
        """Return active nodes by name. Case is ignored, and * stands for any text."""
        patterns = [patterns] if isinstance(patterns,str) else list(patterns)
        found = []
        for text in patterns:
            hits = [i for i in self.active if fnmatchcase(self.name(i).lower(),text.strip().lower())]
            if not hits:
                names = list(dict.fromkeys(self.name(i) for i in self.active))
                raise ValueError(f'No part is named {text!r}. Parts: '+', '.join(names[:30]))
            found += hits
        return list(dict.fromkeys(found))

    def branch(self, tops):
        """Return these nodes and everything below them."""
        stack, found = list(tops), []
        while stack:
            i = stack.pop()
            if i not in found:
                found.append(i)
                stack += self.nodes[i].get('children',[])
        return found

    def view(self, source, count, kind, width):
        view = self.doc['bufferViews'][source['bufferView']]
        dtype = np.dtype(TYPES[kind])
        step = view.get('byteStride') or dtype.itemsize*width
        start = view.get('byteOffset',0)+source.get('byteOffset',0)
        if count and start+(count-1)*step+dtype.itemsize*width>len(self.data):
            raise ValueError('The GLB is missing some of its data')
        return np.ndarray((count,width),dtype,self.data,start,(step,dtype.itemsize))

    def read(self, index):
        """Return an accessor as (count, width), with normalized and sparse values resolved."""
        a = self.doc['accessors'][index]
        count,kind,width = a['count'],a['componentType'],WIDTH[a['type']]
        values = np.zeros((count,width),TYPES[kind]) if 'bufferView' not in a else self.view(a,count,kind,width)
        if 'sparse' in a:
            s, values = a['sparse'], values.copy()
            rows = self.view(s['indices'],s['count'],s['indices']['componentType'],1).ravel()
            values[rows] = self.view(s['values'],s['count'],kind,width)
        if a.get('normalized') and values.dtype.kind!='f':
            values = np.maximum(values/np.iinfo(values.dtype).max,-1)
        return values

    def rest(self, i, p):
        """Return (points, [(number, offsets)]): a primitive with its still shape keys applied, and its animated ones."""
        node, v, moves = self.nodes[i], self.read(p['attributes']['POSITION']).astype(float), []
        weights = node.get('weights',self.doc['meshes'][node['mesh']].get('weights',[]))
        for k,target in enumerate(p.get('targets',[])):
            if 'POSITION' not in target:
                continue
            if i in self.morphing:
                moves.append((k,self.read(target['POSITION']).astype(float)))
            elif k<len(weights) and weights[k]:
                v = v+weights[k]*self.read(target['POSITION'])
        return v,moves

    def clouds(self, nodes, whole=False):
        """Return [(node, points)], each moving rigidly with its node. whole keeps points inside the outline too.

        A skinned vertex always lies between where its joints would put it. So each joint
        carries its own points, and the result can be a little larger than the real skin.

        With animated shape keys, an entry is (node, points, shaper). Then shaper is the node that animates
        them, and points has the shape (1 + keys, count, 3): where they rest, and how far each key moves them.
        """
        reduce = (lambda p: p) if whole else outline
        if any(x in PACKED for x in self.doc.get('extensionsUsed',[])):
            raise ValueError('Cannot measure a GLB with Draco or meshopt compression. Export it without')
        found = []
        for i in nodes:
            node = self.nodes[i]
            if 'mesh' not in node:
                continue
            mesh, points, joints, shaper = self.doc['meshes'][node['mesh']], [], [], i if i in self.morphing else None
            for p in mesh['primitives']:
                at = p['attributes']
                v,moves = self.rest(i,p)
                used = np.unique(self.read(p['indices'])) if 'indices' in p else np.arange(len(v))
                v = v[used]
                if shaper is not None:
                    layers = np.zeros((1+max([len(q.get('targets',[])) for q in mesh['primitives']]),*v.shape))
                    layers[0] = v
                    for k,offset in moves:
                        layers[1+k] = offset[used]
                    v = layers.transpose(1,0,2)   # one row per point, as for plain points
                points.append(v)
                if 'skin' in node and 'JOINTS_0' in at:
                    joints.append((v,self.read(at['JOINTS_0'])[used],self.read(at['WEIGHTS_0'])[used]))
            def place(v, turn, shift):
                """Apply a transform. It turns the offsets of shape keys, but moves only the resting points."""
                v = v@turn.T
                if shaper is None:
                    return v+shift
                v[:,0] += shift
                return v
            def add(anchor, v):
                found.append((anchor,reduce(v)) if shaper is None else (anchor,v.transpose(1,0,2),shaper))
            if joints:
                skin = self.doc['skins'][node['skin']]
                bind = (self.read(skin['inverseBindMatrices']).reshape(-1,4,4).transpose(0,2,1)
                        if 'inverseBindMatrices' in skin else np.tile(np.eye(4),(len(skin['joints']),1,1)))
                for k,joint in enumerate(skin['joints']):
                    mine = [v[((j==k)&(w>1e-4)).any(1)] for v,j,w in joints]
                    mine = np.vstack(mine)
                    if len(mine):
                        add(joint,place(mine,bind[k,:3,:3],bind[k,:3,3]))
                continue
            points = np.vstack(points)
            points = reduce(points) if shaper is None else points
            copies = node.get('extensions',{}).get('EXT_mesh_gpu_instancing')
            if copies:
                at, n = copies['attributes'], None
                part = {k:self.read(at[k.upper()]).astype(float) for k in REST if k.upper() in at}
                n = len(next(iter(part.values())))
                t,r,s = (part.get(k,np.tile(v,(n,1))) for k,v in REST.items())
                points = np.vstack([place(points*s[k],rotation_matrix(r[k]),t[k]) for k in range(n)])
            if len(points):
                add(i,points)
        return found

    def groups(self, nodes, whole=False):
        """Merge parts that move as one. Return entries like clouds(), a list as short as the motion allows."""
        merged, shaped = {}, []
        for i,points,*shaper in self.clouds(nodes,whole):
            while i not in self.moving and i in self.parent:
                m = self.local(i)
                turned = points@m[:3,:3].T
                if shaper:
                    turned[0] += m[:3,3]
                else:
                    turned = turned+m[:3,3]
                points, i = turned, self.parent[i]
            if shaper:
                shaped.append((i,points,*shaper))
            else:
                merged.setdefault(i,[]).append(points)
        return [(i,np.vstack(p) if whole else outline(np.vstack(p))) for i,p in merged.items()]+shaped

    def triangles(self, nodes):
        """Return [(node, corners)] with triangles of shape (count, 3, 3), merged like groups().

        Parts that bend, by a skin or animated shape keys, are left out. deforming() names them.
        """
        merged = {}
        for i in nodes:
            if 'mesh' not in self.nodes[i] or self.deforming([i]):
                continue
            found = []
            for p in self.doc['meshes'][self.nodes[i]['mesh']]['primitives']:
                if p.get('mode',4)==4:
                    v = self.rest(i,p)[0].astype(np.float32)
                    found.append(v[self.read(p['indices']).ravel()] if 'indices' in p else v)
            points = np.vstack(found or [np.zeros((0,3),np.float32)])
            while i not in self.moving and i in self.parent:
                m = self.local(i)
                points, i = (points@m[:3,:3].T+m[:3,3]).astype(np.float32), self.parent[i]
            merged.setdefault(i,[]).append(points[:len(points)//3*3].reshape(-1,3,3))
        return [(i,np.vstack(c)) for i,c in merged.items()]

    def posed(self, i, world):
        """Return [(points, triangles)]: the surface of one part in world space, as the viewer shows it, one entry per primitive.

        world comes from pose([time]). Skins, shape keys and instances count, unlike in triangles(). Lines and points
        have no surface, so their triangles are None.
        """
        if any(x in PACKED for x in self.doc.get('extensionsUsed',[])):
            raise ValueError('compressed geometry')
        node, found = self.nodes[i], []
        weights = self.shape(i,world.times)[0] if i in self.morphing else None
        copies = node.get('extensions',{}).get('EXT_mesh_gpu_instancing',{}).get('attributes')
        for p in self.doc['meshes'][node['mesh']]['primitives']:
            v,moves = self.rest(i,p)
            for k,offset in moves:
                v = v+weights[1+k]*offset
            order, mode = self.read(p['indices']).ravel().astype(int) if 'indices' in p else np.arange(len(v)), p.get('mode',4)
            if mode==4:
                rows = order[:len(order)//3*3].reshape(-1,3)
            elif mode in (5,6):   # a strip, or a fan around its first corner
                rows = np.stack([order[:-2] if mode==5 else np.full(max(0,len(order)-2),order[0]),order[1:-1],order[2:]],1)
            else:
                rows = None
            if 'skin' in node and 'JOINTS_0' in p['attributes']:
                # The joints place a skin. The transform of its own node does not count.
                skin = self.doc['skins'][node['skin']]
                turn = np.stack([world(j)[0] for j in skin['joints']])
                if 'inverseBindMatrices' in skin:
                    turn = turn@self.read(skin['inverseBindMatrices']).reshape(-1,4,4).transpose(0,2,1)
                joint, share = self.read(p['attributes']['JOINTS_0']).astype(int), self.read(p['attributes']['WEIGHTS_0']).astype(float)
                total = share.sum(1,keepdims=True)
                share = np.where(total>0,share/np.where(total>0,total,1),[1.,0,0,0])
                v = sum(share[:,k,None]*((turn[joint[:,k],:3,:3]@v[...,None])[...,0]+turn[joint[:,k],:3,3]) for k in range(4))
            else:
                m = world(i)[0]
                if copies:
                    part = {k:self.read(copies[k.upper()]).astype(float) for k in REST if k.upper() in copies}
                    n = len(next(iter(part.values())))
                    t,r,s = (part.get(k,np.tile(x,(n,1))) for k,x in REST.items())
                    if rows is not None:
                        rows = np.vstack([rows+k*len(v) for k in range(n)])
                    v = np.vstack([(v*s[k])@rotation_matrix(r[k]).T+t[k] for k in range(n)])
                v = v@m[:3,:3].T+m[:3,3]
            found.append((v,rows))
        return found

    def deforming(self, nodes):
        return [i for i in nodes if 'mesh' in self.nodes[i] and ('skin' in self.nodes[i] or i in self.morphing)]

    def local(self, i):
        node, m = self.nodes[i], np.eye(4)
        if 'matrix' in node:
            return np.reshape(node['matrix'],(4,4)).T.astype(float)
        m[:3,:3] = rotation_matrix(node.get('rotation',REST['rotation']))*node.get('scale',REST['scale'])
        m[:3,3] = node.get('translation',REST['translation'])
        return m

    def clips(self):
        """Return [(name, seconds)]. The viewer plays all clips together and loops each."""
        return [(c.get('name') or f'Clip {n+1}',self._length(c)) for n,c in enumerate(self.doc.get('animations',[]))]

    def _length(self, clip):
        return max(float(self.read(s['input']).max()) for s in clip['samplers'])

    def _sample(self, sampler, times, path):
        keys, values = self.read(sampler['input']).ravel().astype(float), self.read(sampler['output']).astype(float)
        mode = sampler.get('interpolation','LINEAR')
        if mode=='CUBICSPLINE':
            values = values.reshape(len(keys),3,-1)
        elif path=='weights':
            values = values.reshape(len(keys),-1)
        i = np.clip(np.searchsorted(keys,times,side='right')-1,0,len(keys)-1)
        j = np.minimum(i+1,len(keys)-1)
        span = (keys[j]-keys[i])[:,None]
        t = np.clip(np.divide((times-keys[i])[:,None],span,out=np.zeros_like(span),where=span>0),0,1)
        if mode=='STEP':
            return values[i]
        if mode=='CUBICSPLINE':
            a,b = values[i],values[j]
            return ((2*t**3-3*t**2+1)*a[:,1]+(t**3-2*t**2+t)*span*a[:,2]
                    +(3*t**2-2*t**3)*b[:,1]+(t**3-t**2)*span*b[:,0])
        return slerp(values[i],values[j],t) if path=='rotation' else values[i]*(1-t)+values[j]*t

    def shape(self, i, times):
        """Return how strongly each layer of animated shape keys counts, per time: (times, 1 + keys). The first is always 1."""
        times, found = np.asarray(times,float), None
        for clip in self.doc.get('animations',[]):
            for c in clip['channels']:
                if c['target'].get('node')!=i or c['target']['path']!='weights':
                    continue
                if found is not None:
                    raise ValueError(f'Two clips shape {self.name(i)}. Combine them into one clip first')
                length = self._length(clip)
                found = self._sample(clip['samplers'][c['sampler']],times%length if length>0 else times*0,'weights')
        keys = max(len(p.get('targets',[])) for p in self.doc['meshes'][self.nodes[i]['mesh']]['primitives'])
        found = np.pad(found[:,:keys],((0,0),(0,max(0,keys-found.shape[1]))))
        return np.hstack([np.ones((len(times),1)),found])

    def pose(self, times):
        """Return a function from node index to its world matrices, one per time, or one if still."""
        times, tracks = np.asarray(times,float), {}
        for clip in self.doc.get('animations',[]):
            local = None
            for c in clip['channels']:
                key = c['target'].get('node'),c['target']['path']
                if key[0] is None or key[1]=='weights':
                    continue
                if key in tracks:
                    raise ValueError(f'Two clips move {self.name(key[0])}. Combine them into one clip first')
                if local is None:
                    length = self._length(clip)
                    local = times%length if length>0 else times*0
                tracks[key] = self._sample(clip['samplers'][c['sampler']],local,key[1])
        done = {}
        def world(i):
            if i in done:
                return done[i]
            node = self.nodes[i]
            if any((i,p) in tracks for p in REST):
                m = np.tile(np.eye(4),(len(times),1,1))
                t,r,s = (np.atleast_2d(tracks.get((i,p),node.get(p,v))) for p,v in REST.items())
                m[:,:3,:3] = rotation_matrix(r)*np.asarray(s,float)[:,None,:]
                m[:,:3,3] = t
            else:
                m = self.local(i)[None]
            done[i] = world(self.parent[i])@m if i in self.parent else m
            return done[i]
        world.times = times
        return world

    def camera(self, name):
        """Return (node, lens) of an embedded camera, by node or camera name."""
        plain = lambda text: str(text).replace('_',' ').strip().lower()
        found = [(i,self.doc['cameras'][self.nodes[i]['camera']]) for i in self.active if 'camera' in self.nodes[i]]
        hits = [(i,c) for i,c in found if plain(name) in (plain(self.name(i)),plain(c.get('name','')))]
        if len(hits)!=1:
            raise ValueError(f'{len(hits)} cameras are named {name!r}. Cameras: '
                             +(', '.join(self.name(i) for i,_ in found) or 'none'))
        if hits[0][1].get('type')!='perspective':
            raise ValueError(f'{name} is not a perspective camera')
        return hits[0]
