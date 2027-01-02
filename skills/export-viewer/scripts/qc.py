"""Inspect stills, frame sequences and videos. Writes a report an agent can act on and a sheet to look at."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import io
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from framing import FAR, SIDES, View, listed, subject
from glb import Glb
from jobs import loops, put, read_log, sample_times, strict
from prepare import digest

SCHEMA = 'artifexia-studio/qc/1'
REVIEW = 'artifexia-studio/review/2'   # 2 names the exact files and rules that it approves
CHECKS = 3   # Raise this when a check sees more than before, so produce.py judges earlier pictures again.
# Each limit comes with what happens beyond it. fail blocks delivery, review asks someone to look.
# margin: smallest gap to an edge. center: offset of the outline. fill: size along its tighter axis.
# blown, black: share of the subject without any surface detail, near white or black. mean: its average brightness.
# floating: empty gap in the product's height. clearance: meters from the subject to the scene.
# occluded: share of the subject in the frame that solid parts hide, if "framing" asks to measure it.
# blank: share of the frames of a film that may be one flat color, such as a fade or a slate.
POLICIES = dict(
    catalog=dict(margin=(.05,'fail'),center=(.03,'review'),fill=(.55,'review'),blown=(.01,'fail'),black=(.05,'review'),
                 mean=([.1,.92],'review'),floating=(.005,'fail')),
    advertising=dict(margin=(.03,'fail'),blown=(.03,'review'),black=(.2,'review'),mean=([.04,.94],'review'),floating=(.005,'review')),
    technical=dict(margin=(.06,'fail'),center=(.03,'review'),fill=(.5,'review'),blown=(.005,'fail'),black=(.03,'review'),
                   mean=([.15,.92],'review'),floating=(.005,'review')),
    macro=dict(blown=(.03,'review'),black=(.2,'review'),mean=([.04,.94],'review')),
    cinematic=dict(margin=(0,'review'),blown=(.03,'review'),black=(.3,'review'),clearance=(.5,'review'),jump=(3,'review'),blank=(0,'review')),
)
LOOK = dict(
    catalog=['Is the product complete, with every part solid and in place?','Do the colors and finishes match the brief?',
             'Does the product stand on the ground, with its shadow in contact?'],
    advertising=['Is the product complete and the first thing you notice?','Do highlights shape the form without hiding the label?',
                 'Is the picture free of noise, banding and stray objects?'],
    technical=['Can every part be told apart?','Is the view straight, with no confusing overlap or shadow?'],
    macro=['Is the surface sharp where it should be, without stretched or blurry texture?','Is the crop deliberate and balanced?'],
    cinematic=['Can you follow the subject from shot to shot?','Does anything flicker, pop or pass through something solid?',
               'Do sky, light direction and shadows agree?','Does the camera move the way the brief asks?'],
)

def fingerprint(data):
    """Return one checksum for any JSON data, whatever the order of its keys."""
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()

class Report:
    def __init__(self, policy, limits=None):
        if policy not in POLICIES:
            raise ValueError('Choose a policy: '+', '.join(POLICIES))
        self.policy, self.findings, self.passed, self.skipped = policy, [], [], []
        self.items = []   # what a contact sheet of this film should show
        self.limits = {**dict(jump=(3,'review'),occluded=(.5,'review'),blank=(0,'fail')),**POLICIES[policy]}
        for key,value in (limits or {}).items():
            if key not in ('margin','center','fill','blown','black','mean','floating','clearance','jump','occluded','blank'):
                raise ValueError('Unknown limit '+key)
            if value is None:
                self.limits.pop(key,None)
            else:
                self.limits[key] = (value,self.limits.get(key,(0,'fail'))[1])
        self.active = json.loads(json.dumps(self.limits))

    def add(self, check, bad, message, where=(), status='fail', fix=None, **facts):
        """Record a check. Everything found at once goes into a single finding."""
        if not bad:
            if check not in self.passed:
                self.passed.append(check)
            return
        where = list(where)
        entry = dict(id=f'{check}-{len(self.findings)+1}',check=check,status=status,message=message,**facts)
        if where:
            entry.update(count=len(where),where=where[:50])
        if fix:
            entry['fix'] = fix
        self.findings.append(entry)

    def skip(self, check, why, where=()):
        self.skipped.append(dict(check=check,why=why,**(dict(where=list(where)[:50]) if where else {})))

    def questions(self):
        """Return what the visual review has to answer: every open finding, then the questions of this policy."""
        return [dict(id=f['id'],ask='Is this acceptable here?',message=f['message'],look_at=f.get('where',[])[:12],verdict=None,note='')
                for f in self.findings if f['status']=='review'] \
            + [dict(id='not-checked',ask='Some checks did not run. Is it all right to deliver without them?',
                    message='. '.join(f'{s["check"]}: {s["why"]}' for s in self.skipped),
                    look_at=sorted({x for s in self.skipped for x in s.get('where',[])})[:12],verdict=None,note='')]*bool(self.skipped) \
            + [dict(id=f'look-{n+1}',ask=ask,message='',look_at=[],verdict=None,note='') for n,ask in enumerate(LOOK[self.policy])]

    def approves(self, subject=None):
        """Return everything that an approval is given for. If any of it changes, the approval no longer counts."""
        done = sorted({*self.passed,*(f['check'] for f in self.findings)})
        return json.loads(json.dumps(dict(policy=self.policy,limits=self.active,checks=dict.fromkeys(done,True),**(subject or {}))))

    def problems(self, review, subject=None):
        """Return why a review cannot be used for this report, or [] if it fits. Open verdicts are no problem here.

        write() always passes a subject. Without one, only the policy, its limits and the questions are compared.
        """
        if not isinstance(review,dict) or review.get('schema')!=REVIEW:
            return [f'It is not a {REVIEW} file. Reviews from earlier versions do not say which files they approve']
        found, mine, theirs = [], self.approves(subject), review.get('approves')
        theirs = {k:v for k,v in theirs.items() if subject is not None or k in mine} if isinstance(theirs,dict) else {}
        for key in sorted(mine.keys()|theirs.keys()):
            a,b = mine.get(key),theirs.get(key)
            if a==b:
                continue
            if isinstance(a,dict) and isinstance(b,dict):
                names = sorted(k for k in a.keys()|b.keys() if a.get(k)!=b.get(k))
                found.append(f'Different {key}: '+', '.join(names[:5])+(f' and {len(names)-5} more' if len(names)>5 else ''))
            else:
                found.append(f'Different {key}')
        if review.get('policy')!=self.policy:
            found.append('Different policy')
        if 'sheets' in mine and review.get('sheets')!=list(mine['sheets']):
            found.append('Different list of sheets')
        wanted, answers, seen = {q['id']:q for q in self.questions()}, review.get('questions'), []
        if not isinstance(answers,list) or not all(isinstance(q,dict) and isinstance(q.get('id'),str) for q in answers):
            return [*found,'The questions are missing or damaged']
        for q in answers:
            i = q['id']
            if i in seen:
                found.append(f'{i} is answered twice')
            seen.append(i)
            if i not in wanted:
                found.append(f'{i} was not asked')
            elif any(q.get(k)!=wanted[i][k] for k in ('ask','message','look_at')):
                found.append(f'{i} was answered for something else')
            if 'verdict' not in q or q['verdict'] not in (None,'pass','fail') or not isinstance(q.get('note',''),str):
                found.append(f'{i} needs the verdict "pass" or "fail". A note has to be text')
        return list(dict.fromkeys(found+[f'{i} is missing' for i in wanted if i not in seen]))

    def status(self, review=None, subject=None):
        """Combine the findings with a filled-in visual review. One that does not fit this report changes nothing."""
        answers = {} if review is None or self.problems(review,subject) else {q['id']:q for q in review['questions']}
        for f in self.findings:
            answer = answers.get(f['id'])
            if f['status']=='review' and answer and answer['verdict']:
                f.update(status='accepted' if answer['verdict']=='pass' else 'fail',note=answer.get('note',''))
        states = {f['status'] for f in self.findings}|{q['verdict'] for q in answers.values()}
        if 'fail' in states:
            return 'fail'
        return 'review' if 'review' in states or not answers or None in states else 'pass'

def opened(path, size=None):
    """Return the decoded image, or the reason it cannot be used."""
    try:
        with Image.open(path) as im:
            im.load()
            if size and list(im.size)!=list(size):
                return None,f'is {im.size[0]}x{im.size[1]} instead of {size[0]}x{size[1]}'
            return im.copy(),None
    except (OSError,SyntaxError,ValueError) as exc:
        return None,'is missing' if isinstance(exc,FileNotFoundError) else 'cannot be read'

def check_subject(report, seen, settings, where=None):
    """Judge framing and exposure from the subject pixels measured while rendering. seen is {label: facts}."""
    lim, embedded = report.limits, bool(settings.get('camera'))
    if embedded and not (settings['framing'] or {}).get('subject'):
        lim = {k:v for k,v in lim.items() if k not in ('margin','center','fill')}   # A whole scene has no edges to keep.
    lost = [k for k,f in seen.items() if not f.get('margins')]
    report.add('visible',lost,'The subject is not in the picture',lost)
    seen = {k:f for k,f in seen.items() if f.get('margins')}
    if not seen:
        return
    def worst(key, value, over, message, fix, slack=0):
        """Compare one value per picture with its limit. slack is how finely it can be measured."""
        if key not in lim:
            return
        limit,status = lim[key]
        found = {k:value(f) for k,f in seen.items()}
        bad = [k for k,v in found.items() if (v>limit+slack if over else v<limit-slack)]
        pick = (max if over else min)(found.values())
        report.add(key,bad,message.format(abs(pick)*100,limit*100),bad,status,fix(pick,limit),measured=round(pick,4),limit=limit)
    def refit(pick, limit):
        if embedded:
            # The browser measures in whole pixels of a plate. Aim one of them further in, or an exact fit can read as short.
            w,h = settings['size']
            return {'framing.margin':round(min(.45,limit+1/(min(512,w)*min(1,h/w))),4)}
        return {'fill':round(max(.05,settings['fill']*(1-2*limit-.01)/max(1-2*pick,.01)),3)}
    out = min(min(f['margins']) for f in seen.values())<0
    worst('margin',lambda f: min(f['margins']),False,('The subject leaves the frame by {:.1f}%.' if out else 'The subject comes within {:.1f}% of an edge.')
          +' The margin should be {:.1f}%',refit,.002)
    worst('center',lambda f: max(abs(f['margins'][0]-f['margins'][1]),abs(f['margins'][2]-f['margins'][3]))/2,True,
          'The subject sits {:.1f}% of the frame off center. {:.1f}% is the limit',
          lambda *_: None if embedded else {'framing.center':True})
    worst('fill',lambda f: 1-min(f['margins'][0]+f['margins'][1],f['margins'][2]+f['margins'][3]),False,
          'The subject fills only {:.0f}% of the frame along its longer side. {:.0f}% is the limit',
          lambda pick,limit: None if embedded else {'fill':round(min(1,settings['fill']*limit/max(pick,.01)*1.03),3)})
    dim = lambda *_: {'exposure':round(settings['exposure']*.85,4)}
    worst('blown',lambda f: f['blown'],True,'{:.1f}% of the subject is burnt out to white. {:.1f}% is the limit',dim)
    worst('black',lambda f: f['black'],True,'{:.1f}% of the subject is pure black. {:.1f}% is the limit',
          lambda *_: {'exposure':round(settings['exposure']*1.15,4)})
    hidden = {k:f['occluded'] for k,f in seen.items() if f.get('occluded') is not None}
    if hidden and 'occluded' in lim:
        limit,status = lim['occluded']
        bad = [k for k,v in hidden.items() if v>limit]
        report.add('occluded',bad,f'Other parts hide {max(hidden.values())*100:.0f}% of the subject. {limit*100:.0f}% is the limit',bad,status,
                   measured=max(hidden.values()),limit=limit)
    if 'mean' in lim:
        (low,high),status = lim['mean']
        bad = {k:f['mean'] for k,f in seen.items() if not low<=f['mean']<=high}
        pick = max(bad.values(),key=lambda v:abs(v-(low+high)/2)) if bad else None
        report.add('mean',bad,f'The subject is too {"bright" if bad and pick>high else "dark"} on average',list(bad),status,
                   bad and {'exposure':round(settings['exposure']*(.85 if pick>high else 1.2),4)},measured=pick,limit=[low,high])

def blank(im):
    """True if a picture is one flat color, or shows nothing at all."""
    flat = im.convert('RGBA').getextrema()
    return all(a==b for a,b in flat[:3]) or flat[3][1]==0

def check_still(report, png, record):
    """Check one picture against the record that render.py wrote beside it."""
    s, name = record['settings'], Path(png).name
    im,why = opened(png,s['size'])
    report.add('file',why,f'{name} {why}')
    if not im:
        return
    report.add('checksum',digest(Path(png))!=record['png']['sha256'],f'{name} changed after it was rendered')
    report.add('blank',blank(im),f'{name} is one flat color')
    facts = record['observed'].get('subject')
    if not facts and s['transparent']=='subject' and im.mode=='RGBA':
        box, (w,h) = im.getchannel('A').point(lambda a:255*(a>8)).getbbox(), im.size
        facts = dict(margins=[box[0]/w,1-box[2]/w,box[1]/h,1-box[3]/h] if box else None)
        only = {k:v for k,v in report.limits.items() if k not in ('margin','center','fill')}
        for key in only:
            report.limits.pop(key)
    if facts:
        check_subject(report,{name:facts},s)
    else:
        report.skip('framing and exposure','Render with "framing": {} so the subject is measured')

def check_sequence(report, folder, record):
    """Check that every frame is there, sound and in step with its neighbors. Returns the good frames."""
    s, motion = record['settings'], record['animation']
    span, log = range(*motion['frames']), {}
    if (folder/'frames.jsonl').is_file():
        from animate import job_id
        rows = list(read_log(folder/'frames.jsonl'))
        mine = next((job_id(e['job']) for e in rows if isinstance(e.get('job'),dict)),None)
        for entry in rows:   # A line that names another job belongs to another shot.
            if type(entry.get('frame')) is int and entry.get('of',mine)==mine:
                log[entry['frame']] = entry
    def look(i):
        path = folder/f'frame_{i:04d}.png'
        im,why = opened(path,s['size'])
        if why:
            return i,why,None,None,False
        k = max(1,im.width//160)
        return i,None,digest(path),np.asarray(im.convert('RGB').reduce(k),np.float32),blank(im)
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        seen = list(pool.map(look,span))
    missing, broken = [i for i,why,*_ in seen if why=='is missing'], {i:why for i,why,*_ in seen if why and why!='is missing'}
    report.add('missing',missing,f'{len(missing)} frames are missing',missing,fix=missing and {'resume':True})
    report.add('file',broken,'Some frames cannot be used: '+', '.join(f'{i} {why}' for i,why in list(broken.items())[:5]),broken,
               fix=broken and {'resume':True})
    if log:
        changed = [i for i,why,h,*_ in seen if h and h!=log.get(i,{}).get('sha256')]
        report.add('checksum',changed,'Some frames changed after they were rendered',changed,fix=changed and {'resume':True})
    else:
        report.skip('checksum','frames.jsonl is missing')
    good, flat = [(i,h,a) for i,why,h,a,_ in seen if not why], [i for i,*_,empty in seen if empty]
    share,status = report.limits.get('blank',(1,'fail'))
    if flat and len(flat)==len(good):
        share,status = 0,'fail'   # Nothing at all to see is no fade.
    report.add('blank',len(flat)>share*len(span),f'{len(flat)} frames are one flat color',flat,status)
    if len(good)>1:
        same = [b[0] for a,b in zip(good,good[1:]) if a[1]==b[1] and b[0]==a[0]+1]
        report.add('duplicate',same,f'{len(same)} frames repeat the one before. Motion stops there',same,'review')
        step = np.array([np.abs(a[2]-b[2]).mean() for a,b in zip(good,good[1:])])
        limit,status = report.limits.get('jump',(math.inf,'review'))
        # Compare each step with its neighborhood, so fast and slow passages are judged alike.
        wide = np.pad(step,5,mode='reflect') if len(step)>5 else np.pad(step,5,mode='edge')
        usual = np.median(np.lib.stride_tricks.sliding_window_view(wide,11),1)
        jumps = [good[n+1][0] for n in np.flatnonzero((step>limit*usual)&(step>1))]
        if 'jump' in report.limits:
            report.add('jump',jumps,'The picture changes abruptly here',jumps,status)
        loop = not motion['includeEnd'] and (motion['motion']!='clips' or loops(motion['seconds'],motion['clipSeconds']))
        if loop and len(good)==motion['sequence']>2:
            seam, most = float(np.abs(good[-1][2]-good[0][2]).mean()), float(np.percentile(step,99))
            report.add('loop',seam>max(1,1.5*most),'The last frame does not lead back into the first',status='review',
                       measured=round(seam,2),limit=round(1.5*most,2))
    facts = {i:e['subject'] for i,e in log.items() if 'subject' in e and i in span}
    if facts:
        check_subject(report,facts,s)
        plan = folder/'framing.json'
        if plan.is_file():
            expected = json.loads(plan.read_text(encoding='utf-8'))['margins']
            # The measuring plate ends half a frame outside the picture, so skip a subject that goes beyond.
            off = [i for i,f in facts.items() if f.get('margins') and min(expected[i])>-.45
                   and max(abs(a-b) for a,b in zip(f['margins'],expected[i]))>.01]
            report.add('prediction',off,'Framing in the picture differs from framing in the geometry',off,'review')
    elif motion.get('cropped'):
        report.add('margin',True,'The model leaves the frame',motion['cropped'],report.limits.get('margin',(0,'review'))[1],
                   {'fill':round(s['fill']*.9,3)})
    else:
        report.skip('framing and exposure','Render with "framing": {} so the subject is measured')
    return [i for i,*_ in good], log

def check_asset(report, path, settings=None):
    """Check that a GLB holds everything its picture needs."""
    g = Glb(path)
    missing, bare, plain = set(), set(), set()
    images = {}
    def readable(n):
        if n not in images:
            try:
                image = g.doc['images'][n]
                view = g.doc['bufferViews'][image['bufferView']]
                start = view.get('byteOffset',0)
                with Image.open(io.BytesIO(g.data[start:start+view['byteLength']])) as im:
                    im.load()
                images[n] = True
            except (LookupError,OSError,SyntaxError,ValueError,TypeError):
                images[n] = image.get('mimeType') in ('image/ktx2','image/webp','image/avif') if isinstance(n,int) and n<len(g.doc.get('images',[])) else False
        return images[n]
    for i in g.active:
        if 'mesh' not in g.nodes[i]:
            continue
        for p in g.doc['meshes'][g.nodes[i]['mesh']]['primitives']:
            points = g.read(p['attributes']['POSITION'])
            if not np.isfinite(points).all() or 'indices' in p and len(points)<=g.read(p['indices']).max(initial=0):
                raise ValueError(f'{g.name(i)} has broken geometry')
            if 'material' not in p:
                plain.add(g.name(i))
                continue
            stack = [g.doc['materials'][p['material']]]
            while stack:
                for key,value in stack.pop().items():
                    if not isinstance(value,dict):
                        continue
                    if not key.endswith('Texture'):
                        stack.append(value)
                        continue
                    texture = (g.doc.get('textures',[])[value['index']:value['index']+1] or [{}])[0]
                    source = texture.get('source',next((e['source'] for e in texture.get('extensions',{}).values() if 'source' in e),None))
                    if source is None or not readable(source):
                        missing.add(g.name(i))
                    slot = value.get('extensions',{}).get('KHR_texture_transform',{}).get('texCoord',value.get('texCoord',0))
                    if f'TEXCOORD_{slot}' not in p['attributes']:
                        bare.add(g.name(i))
    report.add('texture',missing,'Textures are missing or unreadable on '+', '.join(sorted(missing)[:8]),sorted(missing))
    report.add('uv',bare,'Textured without the UVs it needs: '+', '.join(sorted(bare)[:8]),sorted(bare))
    report.add('material',plain,'No material on '+', '.join(sorted(plain)[:8]),sorted(plain),'review')
    if 'floating' in report.limits and not (settings or {}).get('camera'):
        limit,status = report.limits['floating']
        gap,unknown = floating(g,(settings or {}).get('rotation',[0,0,0]))
        # A gap counts in any case. But only a product that was measured as a whole can pass.
        if gap>limit or not unknown:
            report.add('floating',gap>limit,f'Part of the product floats. Its height has an empty gap of {gap*100:.1f}%',status=status,
                       measured=round(gap,4),limit=limit)
        if unknown:
            report.skip('floating','The height of these parts cannot be measured: '
                        +', '.join(f'{k} ({why})' for k,why in list(unknown.items())[:5])+(f' and {len(unknown)-5} more' if len(unknown)>5 else ''),unknown)
    return g

def floating(g, rotation):
    """Return the tallest empty gap between parts as a share of the product's height, and {part that has no measure: why}.

    Every part counts in the pose of a still, which is the start of all clips. That includes skins and shape keys.
    """
    p,y,r = np.radians(rotation)
    about = lambda a,i,j: np.array([[math.cos(a) if m==n in (i,j) else float(m==n) if m==n else
                                     -math.sin(a) if (m,n)==(i,j) else math.sin(a) if (m,n)==(j,i) else 0.
                                     for n in range(3)] for m in range(3)])
    up = (about(p,1,2)@about(r,0,1)@about(-math.pi/2,0,2))[1]   # the viewer turns imports by 90 degrees
    spans, unknown, world = [], {}, g.pose([0.])
    for i in g.active:
        if 'mesh' not in g.nodes[i]:
            continue
        try:
            for points,rows in g.posed(i,world):
                if rows is None:
                    unknown[g.name(i)] = 'lines or points'
                elif len(rows):
                    height = (points@up)[rows]
                    spans.append(np.stack([height.min(1),height.max(1)],1))
        except ValueError as exc:
            unknown[g.name(i)] = str(exc)
    if not spans:
        return 0.,unknown or {g.path.name:'no surface'}
    spans = np.vstack(spans)
    spans = spans[np.argsort(spans[:,0])]
    top = np.maximum.accumulate(spans[:,1])
    return float((spans[1:,0]-top[:-1]).max(initial=0)/max(top[-1]-spans[0,0],1e-12)),unknown

def gaps(points, corners):
    """Return the distance from each triangle to the nearest of these points."""
    a,b,c = (corners[:,None,k] for k in range(3))
    p, n = points[None], np.cross(b-a,c-a)
    size = np.linalg.norm(n,axis=-1,keepdims=True)
    n = n/np.maximum(size,1e-12)
    best, inside = np.full((len(corners),len(points)),np.inf), size[...,0]>1e-12
    for u,v in ((a,b),(b,c),(c,a)):
        edge, way = v-u, p-u
        t = ((way*edge).sum(-1)/np.maximum((edge*edge).sum(-1),1e-12)).clip(0,1)
        best = np.minimum(best,np.linalg.norm(way-t[...,None]*edge,axis=-1))
        inside = inside&((np.cross(edge,way)*n).sum(-1)>=0)
    return np.where(inside,np.abs(((p-a)*n).sum(-1)),best).min(1)

def clearance(g, movers, scene, times, reach):
    """Return (meters, frame, part) where moving points come closest to the scene, or None beyond reach.

    movers is [(world matrices, local points)], with the strength of animated shape keys as a third entry. It measures points against whole
    triangles, in world space, because an uneven scale would bend distances inside a part's own space.
    """
    best, world, size, solids = (reach,None,None), g.pose(times), 64, []
    for i in scene:
        for anchor,corners in g.triangles([i]):
            if len(corners):
                where, corners = world(anchor), corners.astype(float)
                still = len(where)==1
                if still:
                    corners = corners@where[0][:3,:3].T+where[0][:3,3]
                # Neighbors share a box, so a frame looks only at the boxes around it.
                middle = corners.mean(1)
                cell = ((middle-middle.min(0))/max(np.ptp(middle,0).max(),1e-12)*15.99).astype(int)
                corners = corners[np.lexsort(cell.T)]
                packs = np.concatenate([corners,np.repeat(corners[-1:],-len(corners)%size,0)]).reshape(-1,size*3,3)
                low,high = packs.min(1),packs.max(1)
                ends = np.stack(np.meshgrid(*np.stack([low.min(0),high.max(0)],1)),-1).reshape(-1,3)
                solids.append((g.name(i),None if still else where,packs,low,high,ends))
    for f in range(len(times)):
        cloud = []
        for m,points,*shape in movers:
            m = m[f if len(m)>1 else 0]
            cloud.append((np.tensordot(shape[0][f],points,1) if shape else points)@m[:3,:3].T+m[:3,3])
        cloud = np.vstack(cloud)
        lo,hi = cloud.min(0),cloud.max(0)
        for name,where,packs,low,high,ends in solids:
            near = best[0]
            if where is None:
                some = packs[((low<hi+near)&(high>lo-near)).all(1)].reshape(-1,3,3)
            else:
                m = where[f]
                box = ends@m[:3,:3].T+m[:3,3]
                if not ((box.min(0)<hi+near)&(box.max(0)>lo-near)).all():
                    continue
                some = packs.reshape(-1,3,3)@m[:3,:3].T+m[:3,3]
            some = some[((some.min(1)<hi+near)&(some.max(1)>lo-near)).all(1)]
            if len(some):
                step = max(1,400_000//len(cloud))
                gap = min(float(gaps(cloud,some[at:at+step]).min()) for at in range(0,len(some),step))
                if gap<near:
                    best = (gap,f,name)
    return None if best[1] is None else best

def turns(record, folder=None):
    """Return the framing correction of each frame in degrees, or None without one."""
    if folder is None:
        turn = (record['observed'].get('framing') or {}).get('turn_deg')
        return [turn] if turn else None
    plan = folder/'framing.json'
    return json.loads(plan.read_text(encoding='utf-8')).get('turn_deg') if plan.is_file() else None

def check_path(report, g, record, turned=None):
    """Check an embedded camera: its near and far planes, and its distance and the subject's from the scene.

    turned holds the framing correction of each frame in degrees. Depth counts along the corrected view.
    """
    s, motion = record['settings'], record.get('animation')
    # Every delivered frame counts, at the time it was rendered, because one is enough to spoil a film.
    times, first = [0.], 0
    if motion:
        count = motion['sequence']
        first,stop = motion.get('frames',[0,count])
        times = sample_times(count,motion['fps'],motion.get('seconds'),motion.get('clipSeconds',0),motion.get('includeEnd',False))[first:stop]
        turned = turned[first:stop] if turned and len(turned)==count else None
    times = np.array(times)
    node,lens = g.camera(s['camera'])
    near,far = s['clip'] or (lens['perspective']['znear'],lens['perspective'].get('zfar',FAR))
    nodes = subject(g,s['framing']) if s['framing'] is not None else []
    if nodes:
        view = View(g,s['camera'],nodes,times,s['size'],s['clip'])
        aim = np.radians(turned) if turned and len(turned)==len(times) else None
        depth,deep = view.depths(aim)
        bad = first+np.flatnonzero(depth<near)
        past = first+np.flatnonzero(deep>far)
        report.add('near plane',bad.size,f'The near plane at {near:g} m cuts into the subject',bad.tolist(),measured=round(float(depth.min()),3),
                   limit=near,fix=bad.size and {'clip':[round(max(float(depth.min())*.8,near*.1),4),far]})
        report.add('far plane',past.size,f'The far plane at {far:g} m cuts off the subject',past.tolist(),measured=round(float(deep.max()),3),
                   limit=far,fix=past.size and {'clip':[near,round(float(deep.max())*1.25,4)]})
        plan = record.get('observed',{}).get('framing') or {}
        report.add('correction',plan.get('framed') is False,'The framing correction does not reach its margin within its limits',status='review')
    # What carries the camera, like a cockpit, may be as close as it likes.
    carrier, i = {node}, node
    while i in g.parent and i not in g.moving:
        i = g.parent[i]
    if i in g.moving:
        carrier |= set(g.branch([i]))
    meshes = [i for i in g.active if 'mesh' in g.nodes[i]]
    bent = [g.name(i) for i in g.deforming(meshes) if i not in carrier and i not in nodes]
    if bent:
        report.skip('clearance of bending parts','Distances to skinned or morphing parts are not measured: '+', '.join(bent[:5]))
    found = clearance(g,[(g.pose(times)(node),np.zeros((1,3)))],[i for i in meshes if i not in carrier],times,near*4)
    hit = found and found[0]<near*1.3
    report.add('camera clearance',hit,f'The camera passes {found[0]:.2f} m from {found[2]}, inside its near plane' if hit else '',
               [first+found[1]] if hit else [],measured=found and round(found[0],3),limit=near*1.3)
    whole = len(nodes)==len(meshes)
    if nodes and 'clearance' in report.limits and not whole:
        limit,status = report.limits['clearance']
        out = set(g.branch(g.find(listed(s['framing']['exclude'])))) if s['framing'].get('exclude') else set()
        movers = [(g.pose(times)(i),thin(points,axis=len(shaper)),*(g.shape(k,times) for k in shaper)) for i,points,*shaper in g.groups(nodes)]
        others = [i for i in meshes if i not in nodes and i not in out]
        found = clearance(g,movers,others,times,limit)
        report.add('clearance',found,f'The subject comes within {found[0]:.2f} m of {found[2]}' if found else '',
                   [first+found[1]] if found else [],status,measured=found and round(found[0],3),limit=limit)

def thin(points, limit=400, axis=0):
    count = points.shape[axis]
    return np.take(points,np.linspace(0,count-1,min(limit,count)).astype(int),axis)

def check_video(report, path, record):
    """Check the frame count, rate, size and sound of a finished video."""
    path, wanted = Path(path), record.get('video',{}).get('sha256')
    report.add('video file',not path.is_file() or wanted and digest(path)!=wanted,
               f'{path.name} '+('changed after it was made' if path.is_file() else 'is missing'))
    if not path.is_file():
        return
    probe = shutil.which('ffprobe')
    if not probe:
        return report.skip('video','Install ffprobe, part of FFmpeg')
    done = subprocess.run([probe,'-v','error','-count_packets','-show_entries',
                           'stream=codec_type,nb_read_packets,avg_frame_rate,width,height,start_time,duration','-of','json',str(path)],
                          capture_output=True,text=True)
    streams = json.loads(done.stdout or '{}').get('streams',[])
    picture = next((x for x in streams if x['codec_type']=='video'),None)
    report.add('video',not picture or done.returncode,f'{path.name} cannot be played')
    if not picture or done.returncode:
        return
    motion, made = record['animation'], record.get('video',{})
    fps, size = motion['fps'], [n+n%2 for n in record['settings']['size']]
    frames = (motion['frames'][1]-motion['frames'][0])*made.get('loops',1)
    a,b = map(int,picture['avg_frame_rate'].split('/'))
    got = (int(picture['nb_read_packets']),round(a/b,3),[picture['width'],picture['height']])
    report.add('video timing',got!=(frames,round(fps,3),size),f'The video has {got[0]} frames at {got[1]:g} fps and {got[2][0]}x{got[2][1]}. '
               f'Expected {frames} at {fps:g} fps and {size[0]}x{size[1]}')
    sound = next((x for x in streams if x['codec_type']=='audio'),None)
    if record.get('audio') or sound:
        off = None if not sound else max(abs(float(sound['duration'])-frames/fps),
                                         abs(float(sound['start_time'])-float(picture['start_time'])))
        report.add('sound',off is None or off>max(1/fps,.05),'The video has no sound' if off is None else
                   f'Sound and picture differ by {off:.3f} s',measured=off and round(off,4),limit=round(max(1/fps,.05),4))

def check_set(report, items):
    """Compare pictures that should differ only in their material. items have variant, place, sha256 and margins."""
    places = {}
    for item in items:
        places.setdefault(item['place'],[]).append(item)
    twins, moved = [], []
    for place,group in places.items():
        seen = {}
        for item in group:
            if item['sha256'] in seen:
                twins.append(f'{place}: {seen[item["sha256"]]} = {item["variant"]}')
            seen.setdefault(item['sha256'],item['variant'])
        known = [x['margins'] for x in group if x.get('margins')]
        if len(known)>1 and np.ptp(np.array(known),axis=0).max()>.01:
            moved.append(place)
    report.add('variants',twins,'Variants that look exactly alike. Their material change had no effect',twins)
    report.add('consistency',moved,'The product moves in the frame from variant to variant',moved,'review')

COLORS = dict(**{'pass':'#3fa66b'},review='#d99a2b',fail='#d1495b')

def sheet(items, path, title, **layout):
    """Lay out [(picture path, label, status)] on one or more pages. Returns the pages."""
    pages = draw_pages(items,path,title,**layout)
    for page,data in pages:
        page.write_bytes(data)
    return [page for page,_ in pages]

def draw_pages(items, path, title, tile=300, columns=6, rows=8):
    """Return [(page, JPEG bytes)] of a contact sheet. Writes nothing, so a caller can look at what is there first."""
    try:
        font, small = ImageFont.load_default(20), ImageFont.load_default(13)
    except TypeError:   # Pillow before 10.1
        font = small = ImageFont.load_default()
    pages, per = [], columns*rows
    for at in range(0,len(items),per):
        group = items[at:at+per]
        first = next((im for im in (opened(p)[0] for p,*_ in group) if im),None)
        high = round(tile*first.height/first.width) if first else tile
        wide, lines = min(columns,len(group)), math.ceil(len(group)/columns)
        page = Image.new('RGB',(wide*(tile+10)+10,lines*(high+34)+46),'#1c1e22')
        draw = ImageDraw.Draw(page)
        more = f' · {at//per+1} of {math.ceil(len(items)/per)}' if len(items)>per else ''
        draw.text((12,11),title+more,'#eceef1',font)
        for n,(picture,label,state) in enumerate(group):
            x,y = 10+n%columns*(tile+10), 42+n//columns*(high+34)
            im,why = opened(picture)
            if im:
                im = im.convert('RGBA')
                im.thumbnail((tile,high))
                back = Image.new('RGBA',(tile,high),'#8a8d92')
                back.alpha_composite(im,((tile-im.width)//2,(high-im.height)//2))
                page.paste(back.convert('RGB'),(x,y))
            else:
                draw.text((x+8,y+8),f'{Path(picture).name}\n{why}',COLORS['fail'],small)
            draw.rectangle((x-2,y-2,x+tile+1,y+high+1),outline=COLORS[state],width=2)
            draw.text((x,y+high+5),label[:tile//7],'#c9ccd2',small)
        target = path if len(items)<=per else path.with_name(f'{path.stem}-{at//per+1}{path.suffix}')
        data = io.BytesIO()
        page.save(data,'JPEG',quality=90)
        pages.append((target,data.getvalue()))
    return pages

def key_frames(folder, record, report, good, log, model=None):
    """Choose frames for the sheet: an even spread, the worst framing, every finding and every event in the GLB."""
    if not good:
        return []
    fps, have, labels = record['animation']['fps'], set(good), {}
    for clip in (model.doc.get('animations',[]) if model else []):
        for event in (clip.get('extras') or {}).get('events',[]):
            labels[round(float(event['at_s'])*fps)] = str(event['name'])[:24]
    pick = {good[round(n*(len(good)-1)/23)] for n in range(24)}|labels.keys()
    pick |= {i for f in report.findings for i in f.get('where',[])[:4]}
    facts = {i:min(e['subject']['margins']) for i,e in log.items() if (e.get('subject') or {}).get('margins')}
    if facts:
        pick.add(min(facts,key=facts.get))
    marks = {}
    for f in report.findings:
        for i in f.get('where',[]):
            marks[i] = 'fail' if 'fail' in (f['status'],marks.get(i)) else 'review'
    return [(folder/f'frame_{i:04d}.png',f'{i} · {i/fps:.2f} s'+(f' · {labels[i]}' if i in labels else ''),marks.get(i,'pass'))
            for i in sorted(pick&have)]

def write(report, folder, shown, pages, review=None, subject=None, doubts=(), ask=True, **facts):
    """Save the report and, until it is answered, the questions for the visual review.

    subject says what is being approved: the production, its jobs and the checksums of their files.
    doubts are other reasons why this review cannot count, such as damaged sheets. Without ask, the pages here do not
    show this delivery. Then nothing is written that could be answered.
    """
    subject = {**(subject or {}),'pictures':shown}
    todo = dict(schema=REVIEW,policy=report.policy,how='Open the sheets, then the listed pictures at full size. '
                'Set every verdict to pass or fail. Use note to say why, above all for a fail. Leave the rest as it is. Run the same command again with --review.',
                approves=report.approves(subject),sheets=[p.name for p in pages],questions=report.questions())
    problems = [*doubts,*report.problems(review,subject)] if review is not None else []
    used = review is not None and not problems
    kept = None if used or not ask else keep_answers(report,folder,subject)
    status = report.status(review if used else None,subject)
    # accepted repeats the one thing that counts: whether this delivery passes. The rest says how far the review got.
    open_ = [q['id'] for q in review['questions'] if q['verdict'] is None] if used else []
    approval = None if review is None else dict(accepted=status=='pass',matches=used,complete=used and not open_,problems=problems[:20],approves=fingerprint(todo['approves']),
                                                **(dict(answers=review['questions']) if used else {}))
    data = dict(schema=SCHEMA,policy=report.policy,status=status,limits=report.active,**facts,approval=approval,findings=report.findings,
                passed=report.passed,not_checked=report.skipped,sheets=[p.name for p in pages])
    put(folder/'report.json',json.dumps(data,indent=2,allow_nan=False)+'\n')
    if ask and not used and not kept:
        put(folder/'review.json',json.dumps(todo,indent=2)+'\n')
    return data

def keep_answers(report, folder, subject):
    """Return True if review.json already holds answers that still count. Move other answers aside, never over them."""
    path = folder/'review.json'
    if not path.is_file():
        return False
    try:
        old = json.loads(path.read_text(encoding='utf-8'))
        if not report.problems(old,subject):
            return True
        answered = any(q.get('verdict') is not None or str(q.get('note') or '').strip() for q in old['questions'])
    except (ValueError,LookupError,TypeError,AttributeError):
        answered = True   # Someone may be able to repair it.
    if answered:
        path.replace(unused(folder,'review','.json')[0])
    return False

def unused(folder, name, *ends):
    """Return an unused place in rejected/ for each of these extensions, all with the same number."""
    aside, n = folder/'rejected', 1
    aside.mkdir(exist_ok=True)
    while any((aside/f'{name}-{n}{end}').exists() for end in ends):
        n += 1
    return [aside/f'{name}-{n}{end}' for end in ends]

def brief(data):
    """Return what the command line says about a review."""
    return data['approval'] and {k:data['approval'][k] for k in ('accepted','matches','complete','problems')}

def spare_inputs(folder, inputs):
    """Refuse an output folder in which the report would replace a file it is about, or any file that is not a report."""
    mine = re.compile(r'\.?(report\.json|review\.json|sheet(-\d+)?\.jpg)',re.IGNORECASE)
    for path in inputs:
        if path and mine.fullmatch(path.name) and path.resolve().parent==folder.resolve():
            raise ValueError(f'The report would replace {path.name}. Choose another --output')
    # A production keeps its own record of its sheets. A single check in its folder would replace them behind its back.
    if inputs and any((folder/name).is_file() for name in ('production.jsonl','files.jsonl')):
        raise ValueError('That folder holds a production. Choose another --output')
    for name,schema in (('report.json',SCHEMA),('review.json',REVIEW)):
        try:
            other = json.loads((folder/name).read_text(encoding='utf-8-sig'))
        except FileNotFoundError:
            continue
        except ValueError:
            if name=='review.json':
                continue   # Someone may be able to repair it, so keep_answers moves it aside.
            other = None
        if not isinstance(other,dict) or str(other.get('schema','')).rpartition('/')[0]!=schema.rpartition('/')[0]:
            raise ValueError(f'{name} in that folder is not from a check. Choose another --output')

def earlier_pages(folder):
    """Return {page: checksums} of the sheets that earlier checks drew into this folder, by their own report and questions."""
    found = {}
    for name,read in (('report.json',lambda d: d['sheet_sums']),('review.json',lambda d: d['approves']['sheets'])):
        try:
            for page,sha in read(json.loads((folder/name).read_text(encoding='utf-8'))).items():
                found.setdefault(page,set()).add(sha)
        except (OSError,ValueError,LookupError,TypeError,AttributeError):
            continue
    return found

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('picture',type=Path,help='PNG from render.py, or a frame folder from animate.py')
    p.add_argument('--policy',default='catalog',choices=list(POLICIES))
    p.add_argument('--limits',default='{}',help='JSON with your own limits, such as {"margin":0.08}. null switches a check off')
    p.add_argument('--model',type=Path,help='The GLB, to check textures, floating parts and camera clearance as well')
    p.add_argument('--video',type=Path,help='The MP4 made from these frames')
    p.add_argument('--inspection',type=Path,help='JSON that the ArtIfexia3D inspect_glb.py script printed for this model')
    p.add_argument('--review',type=Path,help='The filled-in review.json')
    p.add_argument('--output',type=Path,required=True,help='Folder for report.json, review.json and the contact sheet')
    args = p.parse_args()
    report = Report(args.policy,strict(args.limits))
    film, g = args.picture.is_dir(), None
    for path,end in ((args.model,'.glb'),(args.video,'.mp4'),(args.inspection,'.json')):
        if path and path.suffix.lower()!=end:
            raise ValueError(f'{path.name} should be a {end} file')
    notes = args.picture/'animation.json' if film else args.picture.with_suffix('.json')
    spare_inputs(args.output,[args.picture,notes,args.model,args.video,args.inspection])
    record = json.loads(notes.read_text(encoding='utf-8'))
    review = strict(args.review.read_text(encoding='utf-8')) or {} if args.review else None
    args.output.mkdir(parents=True,exist_ok=True)
    if film:
        good,log = check_sequence(report,args.picture,record)
    else:
        check_still(report,args.picture,record)
    if args.model:
        report.add('model',digest(args.model)!=record['model']['sha256'],'This is not the model in the picture')
        g = check_asset(report,args.model,record['settings'])
        if record['settings'].get('camera'):
            check_path(report,g,record,turns(record,args.picture if film else None))
    else:
        report.skip('model','Pass --model to check the GLB')
    if args.video:
        check_video(report,args.video,record)
    elif record.get('video'):
        report.skip('video','Pass --video to check the MP4')
    if args.inspection:
        for text in strict(args.inspection.read_text(encoding='utf-8')).get('warnings',[]):
            report.add('geometry',True,text,status='review')
    if film:
        items = key_frames(args.picture,record,report,good,log,g)
    else:
        worst = max((f['status'] for f in report.findings),key=['review','fail'].index,default='pass')
        items = [(args.picture,args.picture.name,worst)]
    drawn = draw_pages(items,args.output/'sheet.jpg',f'{args.picture.name} · {args.policy}') if items else []
    pages, sheets = [p for p,_ in drawn], {p.name:hashlib.sha256(data).hexdigest() for p,data in drawn}
    # A file name proves nothing. Replace only what an earlier check drew here and nobody changed since.
    shown, mine = {p.name:digest(p) if p.is_file() else 'folder' for p in pages if p.exists()}, earlier_pages(args.output)
    other = [k for k,v in shown.items() if v!=sheets[k] and k not in mine]
    if other:
        raise ValueError(f'{other[0]} in that folder is not from a check. Choose another --output')
    for page,data in drawn:
        if shown.get(page.name,sheets[page.name]) not in (sheets[page.name],*mine.get(page.name,())):
            print(f'{page.name} was changed by hand. It moves to rejected',file=sys.stderr)
            page.replace(unused(args.output,page.stem,page.suffix)[0])
        put(page,data)
    worn = [k for k,v in sheets.items() if shown.get(k)!=v]
    doubts = ['These sheets were not here, or looked different. Look at the new ones: '+', '.join(worn)] if worn else []
    pictures = [args.picture/f'frame_{i:04d}.png' for i in range(*record['animation']['frames'])] if film else [args.picture]
    # Each file counts for its role, so two files with the same name cannot stand in for each other.
    sums = [(role,p.name,digest(p) if p.is_file() else None) for role,group in dict(picture=pictures,video=[args.video],model=[args.model],
            inspection=[args.inspection]).items() for p in group if p]
    facts = {k:fingerprint(record.get(k)) for k in ('settings','camera','animation','model','hdr','video','audio')}
    subject = dict(source=args.picture.name,record=facts,outputs=fingerprint(sums),sheets=sheets)
    data = write(report,args.output,[i[0].name for i in items],pages,review,subject,doubts,source=str(args.picture.name),
                 sheet_sums=sheets,model=record['model'],hdr=record['hdr'])
    print(json.dumps(dict(status=data['status'],approval=brief(data),report=str(args.output/'report.json'),sheets=[str(p) for p in pages],
                          findings=[dict(check=f['check'],status=f['status'],message=f['message'],fix=f.get('fix')) for f in report.findings])))

if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        sys.exit(f'Export Viewer: {exc}')
