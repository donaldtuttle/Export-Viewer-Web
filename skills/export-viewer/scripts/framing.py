"""Measure a subject in an embedded camera's view before rendering, and turn the camera to keep it in frame."""
import argparse
import copy
import json
from pathlib import Path
import sys

import numpy as np

from glb import Glb
from jobs import loops

SIDES = ('left','right','top','bottom')
FAR = 2e6   # The viewer's far plane for a camera that names none, as in three.js
METRIC = 'angle between the original and the corrected viewing direction'

def listed(names):
    return [names] if isinstance(names,str) else list(names or [])

def subject(g, framing):
    """Return the mesh nodes that must stay in frame."""
    framing = framing or {}
    tops = g.find(listed(framing['subject'])) if framing.get('subject') else g.active
    out = set(g.branch(g.find(listed(framing['exclude'])))) if framing.get('exclude') else set()
    nodes = [i for i in g.branch(tops) if i not in out and 'mesh' in g.nodes[i]]
    if not nodes:
        raise ValueError('The framing subject has no mesh')
    return nodes

def names(g, nodes, what):
    """Return the names the browser looks for. They have to tell these parts from all others."""
    chosen = {g.nodes[i].get('name') for i in nodes}
    rest = {g.nodes[i].get('name') for i in g.active if i not in nodes and 'mesh' in g.nodes[i]}
    if None in chosen or chosen & rest:
        raise ValueError(f'{what} needs parts with their own names. Rename: '
                         +', '.join(sorted(map(str,(chosen&rest) or ['unnamed parts'])))[:300])
    return sorted(chosen)

class View:
    """A subject as seen from one camera over time. Turns are [pitch up, yaw left] in radians."""

    def __init__(self, g, camera, nodes, times, size, clip=None):
        self.node, lens = g.camera(camera)
        self.fov = lens['perspective']['yfov']
        self.near, self.far = clip or (lens['perspective']['znear'],lens['perspective'].get('zfar',FAR))
        self.aspect, self.count = size[0]/size[1], len(times)
        world = g.pose(times)
        look = world(self.node)
        size = np.linalg.norm(look[:,:3,:3],axis=1)
        mirrored = np.linalg.det(look[:,:3,:3])<0
        if np.abs(size-1).max()>1e-6 or mirrored.any():
            # The viewer takes a camera's place and direction, not its scale. It reads a mirrored one as x pointing the other way.
            look, size = look.copy(), np.where(mirrored[:,None]&(np.arange(3)==0),-size,size)
            look[:,:3,:3] /= size[:,None]
        if np.abs(look[:,:3,:3].transpose(0,2,1)@look[:,:3,:3]-np.eye(3)).max()>1e-4:
            raise ValueError(f'{g.name(self.node)} is skewed by an uneven scale above it. Apply that scale before exporting')
        look = np.linalg.inv(look)
        # Camera space at each time, in blocks that keep memory small.
        def place(whole=False):
            return [(look@world(i),points,*(g.shape(k,times) for k in shaper)) for i,points,*shaper in g.groups(nodes,whole)]
        self.parts, self.whole = place(), lambda: place(True)

    def points(self, turn=None, parts=None):
        """Yield (frames, points in camera space) with the camera turned."""
        for m,points,*shape in parts or self.parts:   # shape holds the strength of animated shape keys
            m = np.broadcast_to(m,(self.count,4,4))
            if turn is not None:
                m = np.linalg.inv(turned(turn))@m
            step = max(1,2_000_000//(points.size//3))
            for at in range(0,self.count,step):
                block = m[at:at+step]
                if not shape:
                    yield slice(at,at+step), np.einsum('fij,nj->fni',block[:,:3,:3],points)+block[:,None,:3,3]
                else:
                    posed = np.einsum('fk,knj->fnj',shape[0][at:at+step],points)
                    yield slice(at,at+step), posed@block[:,:3,:3].transpose(0,2,1)+block[:,None,:3,3]

    def some(self, frames):
        """Return the same view for a few of its frames."""
        part = copy.copy(self)
        part.count = len(frames)
        def pick(parts):
            few = lambda m: m if len(m)==1 and self.count>1 else m[frames]
            return [(few(m),points,*map(few,shape)) for m,points,*shape in parts]
        part.parts, part.whole = pick(self.parts), lambda: pick(self.whole())
        return part

    def extremes(self, turn, axis):
        """Return the lowest and highest angle from the view axis, across (0) or up (1)."""
        lo,hi = np.full(self.count,np.inf),np.full(self.count,-np.inf)
        for at,q in self.points(turn):
            angle = np.arctan2(q[...,axis],-q[...,2])
            lo[at], hi[at] = np.minimum(lo[at],angle.min(1)), np.maximum(hi[at],angle.max(1))
        return lo,hi

    def margins(self, turn=None, fov=None):
        """Return the gap to each frame edge as a share of the frame, and the nearest depth in meters."""
        half = np.tan((fov or self.fov)/2)*np.array([self.aspect,1])
        lo,hi,near = np.full((self.count,2),np.inf),np.full((self.count,2),-np.inf),np.full(self.count,np.inf)
        for at,q in self.points(turn):
            depth = -q[...,2]
            near[at] = np.minimum(near[at],depth.min(1))
            flat = q[...,:2]/np.maximum(depth,1e-9)[...,None]/half
            lo[at], hi[at] = np.minimum(lo[at],flat.min(1)), np.maximum(hi[at],flat.max(1))
        # A point level with the camera or behind it is outside the frame on every side.
        edge = np.stack([1+lo[:,0],1-hi[:,0],1-hi[:,1],1+lo[:,1]],1)/2
        return np.where(near[:,None]>1e-6,edge.clip(-9,9),-9.), near

    def depths(self, turn=None):
        """Return the nearest and farthest depth of the subject in meters, along the corrected view axis.

        The outline of a large mesh can miss a point by up to an eighth of its radius at worst, such as the
        tip of a flat cone. So frames that come this close to a clipping plane are measured with every point.
        """
        def measure(view, turn, parts):
            near,far = np.full(view.count,np.inf),np.full(view.count,-np.inf)
            for m,points,*shape in parts:
                # Depth needs only one row of each matrix, which keeps millions of points quick.
                row = -np.broadcast_to(m,(view.count,4,4))[:,2] if turn is None else -(np.linalg.inv(turned(turn))@m)[:,2]
                step = max(1,8_000_000//(points.size//3))
                for at in range(0,view.count,step):
                    r, at = row[at:at+step], slice(at,at+step)
                    if shape:
                        deep = (np.einsum('knj,fj->knf',points,r[:,:3])*shape[0][at].T[:,None]).sum(0)+r[:,3]
                    else:
                        deep = points@r[:,:3].T+r[:,3]
                    near[at], far[at] = np.minimum(near[at],deep.min(0)), np.maximum(far[at],deep.max(0))
            return near,far
        near,far = measure(self,turn,self.parts)
        slack = np.zeros(self.count)
        for m,points,*shape in self.parts:
            if not shape:
                radius = np.linalg.norm(points-(points.min(0)+points.max(0))/2,axis=1).max()
                slack = np.maximum(slack,radius/8*np.linalg.norm(m[:,:3,:3],axis=(1,2)))
        close = np.flatnonzero((near-slack<self.near)|(far+slack>self.far))
        if len(close):
            near[close], far[close] = measure(part := self.some(close),None if turn is None else np.asarray(turn)[close],part.whole())
        return near,far

    def beyond(self, normals):
        """Return per frame and plane how far the subject reaches past it, as a sine, and the direction to that point.

        normals has shape (frames, planes, 3), in the space of the camera before it turns.
        """
        most, which = np.full(normals.shape[:2],-np.inf), np.zeros(normals.shape)
        for at,q in self.points():
            q = q/np.maximum(np.linalg.norm(q,axis=-1,keepdims=True),1e-12)
            reach = q@normals[at].transpose(0,2,1)
            row = reach.argmax(1)
            reach = np.take_along_axis(reach,row[:,None],1)[:,0]
            new = reach>most[at]
            most[at] = np.where(new,reach,most[at])
            which[at] = np.where(new[...,None],np.take_along_axis(q,row[...,None],1),which[at])
        return most,which

def turned(turn):
    """Return camera-space rotations: yaw about the camera's up axis, then pitch."""
    (p,y),n = np.asarray(turn,float).T,len(turn)
    cp,sp,cy,sy,o,i = np.cos(p),np.sin(p),np.cos(y),np.sin(y),np.zeros(n),np.ones(n)
    return np.stack([cy,sy*sp,sy*cp,o, o,cp,-sp,o, -sy,cy*sp,cy*cp,o, o,o,o,i],-1).reshape(n,4,4)

def forward(turn):
    """Return the viewing direction after each turn. Without one, it is [0, 0, -1]."""
    p,y = np.asarray(turn,float).T
    return np.stack([-np.sin(y)*np.cos(p),np.sin(p),-np.cos(y)*np.cos(p)],1)

def between(a, b):
    """Return the angles between unit vectors. Exact for tiny angles too, where an arc cosine is not."""
    return np.arctan2(np.linalg.norm(np.cross(a,b),axis=-1),(a*b).sum(-1))

def angles(turn):
    return between(forward(turn),np.array([0.,0.,-1.]))

def bend(turn):
    """Write each turn as a plane vector [up, left] as long as its angle, so distances are viewing angles."""
    f = forward(turn)
    flat = np.stack([f[:,1],-f[:,0]],1)
    size = np.linalg.norm(flat,axis=1)
    return flat*np.where(size>1e-12,angles(turn)/np.maximum(size,1e-12),1)[:,None]

def unbend(plane):
    size = np.linalg.norm(plane,axis=-1)
    up,left = np.moveaxis(plane*np.sinc(size/np.pi)[...,None],-1,0)
    return np.stack([np.arcsin(up.clip(-1,1)),np.arctan2(left,np.cos(size))],-1)

def within(plane, limit):
    """Shorten every turn that exceeds the limit, and keep its direction."""
    size = np.linalg.norm(plane,axis=1)
    return plane*np.minimum(1,limit/np.maximum(size,1e-12))[:,None]

def motion(turn, fps, loop):
    """Describe how far and how fast a correction turns the camera. A loop includes the step back to its start."""
    turn = np.asarray(turn,float)
    path = np.vstack([turn,turn[:1]]) if loop and len(turn)>1 else turn
    view, pose = forward(path), turned(path)[:,:3,:3]
    def spin(a, b):
        c = a.transpose(0,2,1)@b
        axis = np.stack([c[:,2,1]-c[:,1,2],c[:,0,2]-c[:,2,0],c[:,1,0]-c[:,0,1]],1)
        return np.arctan2(np.linalg.norm(axis,axis=1)/2,(np.trace(c,axis1=1,axis2=2)-1)/2)
    steps, rolls = between(view[:-1],view[1:]), spin(pose[:-1],pose[1:])
    line = bend(path)
    change = np.diff(np.vstack([line,line[1:2]]) if loop and len(turn)>1 else line,2,axis=0)
    top = lambda x,k=1: round(float(np.degrees(np.max(x,initial=0))*k),3)
    return dict(metric=METRIC,largest_turn_deg=top(angles(turn)),largest_pitch_deg=top(np.abs(turn[:,0])),
                largest_yaw_deg=top(np.abs(turn[:,1])),largest_rotation_deg=top(spin(np.tile(np.eye(3),(len(turn),1,1)),turned(turn)[:,:3,:3])),
                fastest_turn_deg_s=top(steps,fps),fastest_rotation_deg_s=top(rolls,fps),
                hardest_start_deg_s2=top(np.linalg.norm(change,axis=1),fps*fps),loop_seam_deg_s=top(steps[-1:],fps) if loop and len(turn)>1 else None)

def ease(need, width, loop):
    """Return a smooth curve that reaches every needed value and starts early enough to do so.

    Hold each peak for the whole window, then average over the same window. Every averaged
    sample is then at least as large as the value it has to cover.
    """
    if width<2:
        return need
    half = width//2
    kernel = np.hanning(2*half+3)[1:-1]
    def cover(x):
        x = np.pad(x,2*half,mode='wrap' if loop else 'edge')
        x = np.lib.stride_tricks.sliding_window_view(x,2*half+1).max(1)
        return np.convolve(x,kernel/kernel.sum(),'valid')
    return cover(need.clip(0))-cover((-need).clip(0))

def solve(view, margin, limit, width, widen=0, loop=False):
    """Return a small, smooth turn per frame that leaves this margin: (turns, lens angle, window, fits, method).

    One axis at a time comes first. If that needs only pitch or only yaw, it stays that way, so a level
    move stays level. For that axis the largest turn is the least possible one. If both axes have to turn,
    a joint solution is worked out too, and the better one is used. That one is a good heuristic, not a proven minimum.
    """
    found = [(*stepwise(view,margin,np.radians(limit),width,widen,loop),'one axis after the other')]
    turn,fov,_,fits = found[0][:4]
    if (np.abs(turn).max(0)>1e-7).all() or not fits and view.margins(turn,fov)[0].min()<margin-1e-5:
        # Searched frames turn less on their own. Without the search, neighbors agree better. Keep what suits the shot.
        for search in (True,False):
            found.append((*joint(view,margin,np.radians(limit),width,widen,loop,search),'both axes together'))
    def rank(x):
        turn,fov,window,fits,_ = x
        short = 0 if fits else round(float(margin-view.margins(turn,fov)[0].min()),5)
        # Smoothness was asked for, so a full window comes before a smaller angle.
        return not fits,short,round(fov,6),-window,round(float(np.degrees(angles(turn).max())),3)
    return min(found,key=rank)

def lens(view, turn, target, widen):
    """Return the lens angle that the subject needs at this turn, up to what widen allows."""
    spans = [(hi-lo).max()/2 for lo,hi in (view.extremes(turn,0),view.extremes(turn,1))]
    return min(2*np.arctan(max(np.tan(spans[0])/view.aspect,np.tan(spans[1]))/(1-2*target))*1.0005,view.fov+np.radians(widen))

def stepwise(view, margin, limit, width, widen, loop):
    """Turn sideways as little as possible, then up or down as little as possible."""
    fov, count = view.fov, view.count
    for window in (width,width//2,width//4,0):
        target = margin
        for _ in range(8):
            turn, slack, most = np.zeros((count,2)), np.zeros(count), 0
            # Yaw comes first. Pitch then moves every point by exactly the angle it turns.
            for axis in (0,1):
                lo,hi = view.extremes(turn,axis)
                half = np.arctan(np.tan(fov/2)*(view.aspect if axis==0 else 1)*(1-2*target))
                low,high = (-half-lo,half-hi) if axis==0 else (hi-half,lo+half)
                slack = np.minimum(slack,high-low)
                need = np.where(low>high,(low+high)/2,np.clip(0,low,high))
                most = max(most,np.abs(need).max())
                turn[:,1-axis] = ease(need.clip(-limit,limit),window,loop)
            if slack.min()<0 and widen:
                # Too large to fit at any angle, so open the lens once for the whole shot.
                wide = lens(view,turn,target,widen)
                if wide>fov:
                    fov = wide
                    continue
            over = angles(turn).max()>limit+1e-9
            if over:   # Each axis keeps the limit, both together do not.
                turn = unbend(within(bend(turn),limit))
            short = margin-view.margins(turn,fov)[0].min()
            if short<=1e-5:
                return turn,fov,window,True
            if slack.min()<0 or most>limit or target+short>.49:
                return turn,fov,window,False
            if over:
                break
            target += short*1.02
        # The eased turn pushed the far side out. A shorter lead-in leaves it more room.
    return turn,fov,window,False

def approach(view, fov, target, start, center, limit, rounds=20):
    """Return a turn close to center that keeps the subject inside all four edges, frame by frame.

    Each edge of the frame is a plane through the camera. Near the current turn, the plane's worst point
    limits the turn to one side of a line. The closest point to center that all lines allow is the center
    itself, its foot on one line or a crossing of two. Repeat from there until the turn stands still.
    Lines of the last rounds stay, so two points that take turns as the worst one cannot cause a cycle.
    """
    a = np.tan(fov/2)*np.array([view.aspect,1])*(1-2*target)
    planes = np.array([[1,0,a[0]],[-1,0,a[0]],[0,1,a[1]],[0,-1,a[1]]])/np.sqrt(1+np.repeat(a,2)**2)[:,None]
    count, now, lines = view.count, start.copy(), []
    def normals(plane):   # the four planes, turned with the camera: (frames, 4, 3)
        return planes@turned(unbend(plane))[:,:3,:3].transpose(0,2,1)
    for _ in range(rounds):
        over,way = view.beyond(normals(now))
        slope = np.stack([((normals(now+e)-normals(now-e))*way).sum(-1)/2e-5 for e in 1e-5*np.eye(2)],-1)
        size = np.maximum(np.linalg.norm(slope,axis=-1),1e-9)
        lines = [*lines[-2:],(slope/size[...,None],((slope*now[:,None]).sum(-1)-over)/size)]
        g,b = (np.concatenate(x,1) for x in zip(*lines))   # allowed: g @ turn <= b
        i,j = np.triu_indices(g.shape[1],1)
        cross = g[:,i,0]*g[:,j,1]-g[:,i,1]*g[:,j,0]
        safe = np.where(np.abs(cross)>1e-6,cross,np.nan)
        pairs = np.stack([(b[:,i]*g[:,j,1]-b[:,j]*g[:,i,1])/safe,(g[:,i,0]*b[:,j]-g[:,j,0]*b[:,i])/safe],-1)
        feet = center[:,None]-g*((g*center[:,None]).sum(-1)-b)[...,None]
        options = np.concatenate([center[:,None],feet,pairs],1)
        past = np.nanmax(options@g.transpose(0,2,1)-b[:,None],axis=-1,initial=0)
        past = np.where(np.isfinite(options).all(-1),past,np.inf)
        far = np.linalg.norm(options-center[:,None],axis=-1)
        # With no turn that satisfies every line, take the one that misses by the least.
        best = np.where((past<=1e-9).any(1),np.where(past<=1e-9,far,np.inf).argmin(1),past.argmin(1))
        new = options[np.arange(count),best]
        step = new-now
        now = now+step*np.minimum(1,.5/np.maximum(np.linalg.norm(step,axis=1),1e-12))[:,None]
        if np.abs(step).max()<1e-7:
            if len(lines)==1:
                break
            lines = []   # An outdated line may be what stops it. Confirm with fresh ones.
    return within(now,limit)

def nearest(view, fov, target, start, center, limit, rounds=20):
    """Return a small turn per frame that keeps the subject inside all four edges, looked for on its own.

    approach() can stop where the allowed area curves, at a turn that is the smallest only along its own
    direction. So walk along the edge of that area while a neighbor allows a shorter turn. Frames that
    still miss are searched in every direction. This is a heuristic: it finds shorter turns, and does
    not prove that none is left.
    """
    if np.any(center):
        return approach(view,fov,target,start,center,limit,rounds)
    now = approach(view,fov,target,start,center,np.pi,rounds)
    def room(rows, plane):   # how far inside the margin, as a share of the frame
        return view.some(rows).margins(unbend(plane),fov)[0].min(1)-target
    def spin(plane, degrees):
        a = np.radians(degrees)
        return np.stack([plane[:,0]*np.cos(a)-plane[:,1]*np.sin(a),plane[:,0]*np.sin(a)+plane[:,1]*np.cos(a)],1)
    def best(rows, options):   # the option with the most room, per frame
        found = np.array([room(rows,x) for x in options])
        pick, at = found.argmax(0), np.arange(len(rows))
        return np.array(options)[pick,at],found[pick,at]
    def descend(todo):
        for _ in range(40):
            if not len(todo):
                return
            plane,free = best(todo,[spin(now[todo],d) for a in (40,20,10,5,2,1,.4,.1) for d in (a,-a)])
            good = free>1e-9
            todo, plane = todo[good],plane[good]
            if not len(todo):
                return
            low,high = np.zeros(len(todo)),np.ones(len(todo))   # shares of the length that miss, and that fit
            for _ in range(22):
                middle = (low+high)/2
                fits = room(todo,plane*middle[:,None])>=0
                low,high = np.where(fits,low,middle),np.where(fits,middle,high)
            gain = (1-high)*np.linalg.norm(now[todo],axis=1)
            now[todo] = plane*high[:,None]
            todo = todo[gain>1e-6]
    def missing():
        if not len(both):
            return both
        return both[(room(both,now[both])<-1e-6)|(np.linalg.norm(now[both],axis=1)>limit)]
    both = np.flatnonzero(np.abs(now).min(1)>1e-7)   # a turn about one axis is as short as it can be
    descend(both[room(both,now[both])>=-1e-6] if len(both) else both)
    lost = missing()
    for share in (1,.85,.7,.5):
        if not len(lost):
            break
        plane,free = best(lost,[np.tile([np.cos(a)*limit*share,np.sin(a)*limit*share],(len(lost),1)) for a in np.linspace(0,2*np.pi,72,False)])
        found, now[lost[free>=0]] = lost[free>=0],plane[free>=0]
        descend(found)
        lost = lost[free<0]
    return within(now,limit)

def joint(view, margin, limit, width, widen, loop, search=True):
    """Turn in both directions at once, by a small viewing angle that each frame needs, then smooth the path."""
    fov, still = view.fov, np.zeros((view.count,2))
    best = None
    while True:
        need = nearest(view,fov,margin,still,still,limit) if search else approach(view,fov,margin,still,still,limit)
        wide = lens(view,unbend(need),margin,widen) if widen and view.margins(unbend(need),fov)[0].min()<margin-1e-5 else fov
        if wide<=fov*(1+1e-9):
            break
        fov = wide
    for window in (width,width//2,width//4,0):
        target, plane = margin, np.stack([ease(need[:,k],window,loop) for k in (0,1)],1)
        for _ in range(8):
            plane = within(plane,limit)
            turn = unbend(plane)
            short = margin-view.margins(turn,fov)[0].min()
            if best is None or short<best[0]:
                best = short,turn,window
            if short<=1e-5:
                return turn,fov,window,True
            if target+short>.49 or window==0 and target>margin:
                break
            # Move to the nearest turn that fits, and spread that change over the same window.
            change = approach(view,fov,target,plane,plane,limit,6)-plane
            plane = plane+np.stack([ease(change[:,k],window,loop) for k in (0,1)],1)
            target += max(short,0)*.1
    return best[1],fov,best[2],False

def depth(view, turn=None):
    """Compare the subject's depth with the near and far planes. Each frame is whole, partly clipped or clipped away."""
    near,far = view.depths(turn)
    gone = (far<=view.near)|(near>=view.far)
    part = ~gone&((near<view.near)|(far>view.far))
    found = dict(near=view.near,far=view.far,nearest_m=round(float(near.min()),4),farthest_m=round(float(far.max()),4),
                 whole=not (gone|part).any(),clipped_frames=int(gone.sum()),partly_clipped_frames=int(part.sum()))
    return dict(found,first_clipped_frame=int((gone|part).argmax())) if not found['whole'] else found

def describe(margins):
    worst = margins.min(1)
    at = int(worst.argmin())
    return dict(margin=round(float(worst[at]),5),side=SIDES[int(margins[at].argmin())],frame=at,
                cropped_frames=int((worst<-1e-4).sum()))

def plan(s, model, times=(0.,), fps=1, loop=False):
    """Prepare a shot for direct.js. Returns (part names, {turn, fov} per frame, report)."""
    framing, sun = s['framing'], s['sun'] or {}
    if not (s['camera'] or framing or sun.get('sheets')):
        return {},None,None
    g, parts, report = Glb(model), {}, None
    if s['camera']:
        g.camera(s['camera'])
    if sun.get('sheets'):
        parts['sheets'] = names(g,[i for i in g.branch(g.find(listed(sun['sheets']))) if 'mesh' in g.nodes[i]],'sheets')
    if not framing:
        return parts,None,None
    nodes = subject(g,framing)
    parts['subject'] = names(g,nodes,'framing') if framing.get('subject') or framing.get('exclude') else []
    if framing.get('occlusion') and framing.get('exclude'):   # Parts left out belong to the subject, so they never hide it.
        parts['left_out'] = sorted({g.name(i) for i in g.branch(g.find(listed(framing['exclude'])))})
    if not s['camera']:
        return parts,None,None
    view = View(g,s['camera'],nodes,times,s['size'],s.get('clip'))
    before,near = view.margins()
    # Frame edges and depth are known from geometry. What hides the subject shows only in the picture.
    report = dict(camera=s['camera'],subject=[g.name(i) for i in nodes][:40],before=describe(before),
                  nearest_m=round(float(near.min()),4),depth=depth(view),
                  occlusion='measured in the picture' if framing.get('occlusion') else 'not measured')
    if framing.get('margin') is None:
        return parts,None,dict(report,margins=np.round(before,5).tolist())
    width = round(framing.get('smooth',1)*fps)
    turn,fov,window,framed,method = solve(view,framing['margin'],framing.get('limit',20),width,framing.get('widen',0),loop)
    after, kept = view.margins(turn,fov)[0], depth(view,turn)
    report.update(after=describe(after),depth=kept,framed=framed,fits=framed and kept['whole'],method=method,**motion(turn,fps,loop),
                  smooth_s=round(window/fps,3),turned_frames=int((np.abs(turn).max(1)>1e-9).sum()),
                  fov_deg=round(float(np.degrees(fov)),4),margins=np.round(after,5).tolist())
    aim = dict(turn=np.round(np.degrees(turn),6).tolist(),fov=float(np.degrees(fov)) if fov!=view.fov else None)
    return parts,aim,report

def main():
    from render import DEFAULT, read_json, require, validate
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model',required=True,type=Path)
    p.add_argument('--shot',required=True,help='Shot JSON with camera and framing, as for animate.py')
    p.add_argument('--fps',type=float,default=30)
    p.add_argument('--duration',type=float,help='Seconds. Default is the longest clip, or one frame without one')
    p.add_argument('--output',type=Path,help='New JSON with the margins and turns of every frame')
    args = p.parse_args()
    s = {**DEFAULT,**read_json(args.shot)}
    validate(s)
    require(s['camera'],'Name an embedded camera. Without one, the viewer fits its own camera to the product')
    require(1<=args.fps<=120 and not (args.output and args.output.exists()),'Use 1 to 120 fps and a new output path')
    s['framing'] = s['framing'] or {}
    clip = max((seconds for _,seconds in Glb(args.model).clips()),default=0)
    seconds = args.duration or clip
    times = np.arange(max(1,round(seconds*args.fps)))/args.fps
    _,aim,report = plan(s,args.model,times,args.fps,loops(seconds,clip))
    if args.output:
        args.output.write_text(json.dumps(dict(report,fps=args.fps,turns_deg=aim and aim['turn']))+'\n',encoding='utf-8')
    report.pop('margins')
    print(json.dumps(dict(report,frames=len(times))))

if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,KeyError,TypeError) as exc:
        sys.exit(f'Export Viewer: {exc}')
