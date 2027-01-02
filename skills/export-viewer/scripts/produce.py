"""Render a whole production from one JSON file, check every picture and correct what it may."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from fnmatch import fnmatchcase
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import subprocess
import sys
import threading

from animate import MOTIONS, clip_length, earlier
from jobs import put, read_log, run_jobs, strict, worker_limit
from prepare import SKILL_VERSION, STUDIO, digest, verified, viewer_revision, studio_path
from render import DEFAULT, number, require, validate

SCHEMA = 'artifexia-studio/1'
TIMING = ('motion','seconds','fps','includeEnd')
MOVIE = ('video','audio','loops','crf')
HERE = Path(__file__).resolve().parent
# What each correction may touch. Everything else a check suggests is left to the user.
CORRECTIONS = dict(framing=('fill','framing.center','framing.margin'),exposure=('exposure',),clip=('clip',))

# What the output folder holds besides the pictures, and names that Windows keeps for itself.
RESERVED = ('rejected','production.jsonl','files.jsonl','report.json','review.json','sheet.jpg')
PER_PAGE = 48   # pictures on one page of a contact sheet
LONGEST = 200   # Files get up to 20 more characters, and most disks stop at 255 bytes.
DEVICES = re.compile(r'(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$)',re.IGNORECASE)

def outputs(name, film):
    """Return every file or folder a job may write. Extensions are appended, because a name can hold dots."""
    return [name,name+'.mp4',name+'-sheet.jpg'] if film else [name+'.png',name+'.json']

def slot(path):
    """Two paths with the same slot would be one file on some computer. A sheet can run to several pages."""
    return re.sub(r'(^|-)sheet-\d+\.jpg$',r'\1sheet.jpg',path.lower())

def known(d, keys, what):
    require(isinstance(d,dict),f'{what} must be an object')
    extra = d.keys()-set(keys)
    require(not extra,f'{what} has unknown entries: '+', '.join(sorted(extra)))
    return d

class Production:
    """A production file with its paths resolved and every setting checked."""

    def __init__(self, path, runtime=None):
        self.path, self.folder, self.hashes = Path(path), Path(path).resolve().parent, {}
        self.runtime = runtime
        d = self.data = known(strict(self.path.read_text(encoding='utf-8')),
                              ('schema','name','notes','products','cameras','lighting','outputs','shots','naming','qc','corrections','locked'),
                              'The production')
        require(d.get('schema')==SCHEMA,f'This skill reads productions with "schema": "{SCHEMA}"')
        for key in ('products','cameras','lighting','outputs'):
            require(isinstance(d.get(key),dict) and d[key],f'{key} must list at least one entry')
            for name,entry in d[key].items():
                require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]*',name) and isinstance(entry,dict),
                        f'{key}: use letters, digits, dots and hyphens in names, not {name!r}')
        for name,product in d['products'].items():
            known(product,('file','sha256','variants','notes'),f'Product {name}')
            for key,v in product.get('variants',{}).items():
                known(v,('file','sha256','materials','parts','baked','notes'),f'Variant {key}')
        self.qc = known(d.get('qc',{}),('policy','limits'),'qc')
        fixes = known(d.get('corrections',{}),('allow','retries','max_stops'),'corrections')
        self.allow, self.retries, self.stops = fixes.get('allow',[]), fixes.get('retries',2), fixes.get('max_stops',1)
        require(isinstance(self.allow,list) and set(self.allow)<=CORRECTIONS.keys(),'corrections can allow '+', '.join(CORRECTIONS))
        require(type(self.retries) is int and 0<=self.retries<=10 and type(self.stops) in (int,float) and 0<=self.stops<=5,
                'Use 0 to 10 retries and 0 to 5 stops')
        self.locked = d.get('locked',[])
        require(isinstance(self.locked,list) and all(isinstance(k,str) and k.split('.')[0] in DEFAULT for k in self.locked),
                'locked must list shot settings')
        require(isinstance(d.get('shots'),list) and d['shots'],'shots must list at least one entry')
        self.lengths = {}
        self.jobs = self.expand(d.get('naming','{product}_{variant}_{camera}_{light}_{output}'))

    def asset(self, entry, what):
        """Return a verified file. A changed or missing asset is never replaced by another."""
        require(isinstance(entry,dict) and isinstance(entry.get('file'),str),f'{what} needs a file')
        name = entry['file']
        require(not (Path(name).is_absolute() or PurePosixPath(name).is_absolute() or re.match(r'[A-Za-z]:|\\\\',name)),
                f'{what}: write paths relative to the production file, so it works on every computer')
        path = self.folder/name
        require(path.is_file(),f'{what}: {name} is missing')
        if path not in self.hashes:
            self.hashes[path] = digest(path)
        require(entry.get('sha256'),f'{what}: {name} has no sha256. Add it with --lock')
        require(entry['sha256']==self.hashes[path],f'{what}: {name} is not the file this production was made with')
        return path

    def expand(self, naming):
        d, jobs, taken = self.data, {}, {slot(p):'the production itself' for p in RESERVED}
        def pick(shot, key, source):
            wanted = shot.get(key,['*'])
            wanted = [wanted] if isinstance(wanted,str) else wanted
            found = [n for n in source if any(fnmatchcase(n,w) for w in wanted)]
            lost = [w for w in wanted if not any(fnmatchcase(n,w) for n in source)]
            require(not lost,f'shots: no {key} match '+', '.join(lost))
            return found
        for shot in d['shots']:
            known(shot,('products','variants','cameras','lighting','outputs','settings','notes'),'A shot')
            for product in pick(shot,'products',d['products']):
                variants = d['products'][product].get('variants') or dict(base=d['products'][product])
                for variant in pick(shot,'variants',variants):
                    for camera in pick(shot,'cameras',d['cameras']):
                        for light in pick(shot,'lighting',d['lighting']):
                            for output in pick(shot,'outputs',d['outputs']):
                                job = self.job(product,variant,variants[variant],camera,light,output,shot.get('settings',{}))
                                try:
                                    name = naming.format(product=product,variant=variant,camera=camera,light=light,output=output)
                                except (KeyError,IndexError,ValueError):
                                    raise ValueError('naming can use {product}, {variant}, {camera}, {light} and {output}') from None
                                require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*',name),f'naming gives an unsafe file name: {name}')
                                require(len(name)<=LONGEST,f'naming gives a name of {len(name)} characters. {LONGEST} is the most: {name[:60]}…')
                                require(name not in jobs,f'Two shots would both be named {name}. Put more in "naming"')
                                require(not DEVICES.match(name) and not name.endswith('.'),f'naming gives a name that Windows cannot use: {name}')
                                for path in outputs(name,bool(job['timing'])):
                                    require(slot(path) not in taken,f'{name} and {taken.get(slot(path))} would both write {path}, '
                                            'at least where capitals make no difference. Rename one or put more in "naming"')
                                    taken[slot(path)] = name
                                jobs[name] = dict(job,name=name)
        return jobs

    def timeline(self, job):
        """Return (seconds, frames) of a film, as animate.py will count them."""
        timing, model = job['timing'], job['model']
        if model not in self.lengths:
            self.lengths[model] = clip_length(model)[0]
        seconds = timing.get('seconds',self.lengths[model] or 4)
        return seconds,max(1,round(seconds*timing.get('fps',15)))+timing.get('includeEnd',False)

    def job(self, product, variant, model, camera, light, output, extra):
        """Combine the parts of one shot. Later ones win: camera, lighting, output, then the shot's own settings."""
        d, s, other = self.data, dict(DEFAULT), {}
        for part in (d['cameras'][camera],d['lighting'][light],d['outputs'][output],extra):
            for key,value in part.items():
                if key!='notes':
                    (s if key in DEFAULT else other)[key] = value
        known(other,('hdr',*TIMING,*MOVIE),f'{camera}, {light} or {output}')
        try:
            validate(s)
        except ValueError as exc:
            raise ValueError(f'{camera}, {light}, {output}: {exc}') from None
        require('motion' in other or not other.keys()&{*TIMING,*MOVIE},f'{camera}: add a motion to use '+', '.join(other.keys()-{'hdr'}))
        for key,good,rule in (('motion',lambda v: v in MOTIONS,'must be '+', '.join(MOTIONS)),
                              ('seconds',lambda v: number(v,0,600) and v>0,'must be above 0 and up to 600'),
                              ('fps',lambda v: number(v,1,120),'must be from 1 to 120'),
                              ('loops',lambda v: type(v) is int and v>0,'must be a whole number above 0'),
                              ('crf',lambda v: type(v) is int and 0<=v<=51,'must be a whole number from 0 to 51'),
                              ('includeEnd',lambda v: type(v) is bool,'must be true or false'),
                              ('video',lambda v: type(v) is bool,'must be true or false')):
            require(key not in other or good(other[key]),f'{camera}, {output}: {key} {rule}')
        require(not other.get('audio') or other.get('video'),f'{output}: audio needs "video": true, or the sound would be left out')
        what = f'{product} {variant}'
        require(model.get('file') or not (model.get('materials') or model.get('parts')),
                f'{what} is not baked yet. Run variants.py from ArtIfexia3D on this file first')
        self.fresh(model,d['products'][product],what)
        hdr = self.asset(other['hdr'],f'Lighting {light}') if other.get('hdr') else None
        audio = self.asset(other['audio'],f'Sound of {output}') if other.get('audio') else None
        # Measure every picture, so quality control has numbers to work with.
        s['framing'] = s['framing'] or {}
        return dict(product=product,variant=variant,camera=camera,light=light,output=output,model=self.asset(model,what),
                    hdr=hdr,audio=audio,settings=s,timing={k:other[k] for k in (*TIMING,*MOVIE) if k in other and k!='audio'})

    def fresh(self, variant, product, what):
        """Refuse a GLB that was built for another finish or base model than the one written here, or the one on disk."""
        look, baked = {k:variant[k] for k in ('materials','parts') if variant.get(k)}, variant.get('baked') or {}
        if not look and not baked:
            return   # a model of its own
        require(baked,f'{what} does not say which finish its GLB was built with. Build it again with variants.py from ArtIfexia3D')
        require(look,f'{what} has no finish any more, but its GLB was built with one. To go back to the base model, remove "file", "sha256" '
                f'and "baked". To keep {variant.get("file")} as a model of its own, remove only "baked"')
        require(baked.get('look')==hashlib.sha256(json.dumps(look,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                and baked.get('base')==product.get('sha256'),
                f'{what} changed after its GLB was built. Move {variant["file"]} away, then run variants.py from ArtIfexia3D')
        # Both checksums come from this file. Only the base model itself shows whether it is still the one that was used.
        try:
            self.asset(product,'base model')
        except ValueError as exc:
            raise ValueError(f'{what} cannot be trusted: {exc}. If the new base model is right, move {variant["file"]} away, '
                             'then run variants.py from ArtIfexia3D on the production without these checksums') from None

    def lock(self):
        """Return a copy of the file with the checksum of every asset that has none."""
        data, done = json.loads(json.dumps(self.data)), []
        def visit(node):
            if isinstance(node,dict):
                if isinstance(node.get('file'),str) and not node.get('sha256') and (self.folder/node['file']).is_file():
                    node['sha256'] = digest(self.folder/node['file'])
                    done.append(node['file'])
                for value in node.values():
                    visit(value)
        visit(data)
        return data,done

def preview(jobs):
    """Return a short list that still shows every product, variant, camera, light and output."""
    keys = ('product','camera','light','output')
    need = {(k,j[k]) for j in jobs for k in keys}|{('variant',j['product'],j['variant']) for j in jobs}
    chosen = []
    while need:
        # Ties go to the combination seen least so far, so looks are mixed and not repeated.
        def gain(j):
            new = need&({(k,j[k]) for k in keys}|{('variant',j['product'],j['variant'])})
            return len(new),-sum(j[k]==c[k] for c in chosen for k in keys)
        best = max(jobs,key=gain)
        need -= {(k,best[k]) for k in keys}|{('variant',best['product'],best['variant'])}
        chosen.append(best)
    return chosen

def correct(production, job, settings, findings):
    """Apply the suggestions that are allowed, unlocked and within limits. Returns (settings, changes)."""
    s, changes = json.loads(json.dumps(settings)), {}
    for finding in findings:
        for key,value in (finding.get('fix') or {}).items():
            group = next((g for g,keys in CORRECTIONS.items() if key in keys),None)
            if group not in production.allow or key in changes or {key,key.split('.')[0]}&set(production.locked):
                continue
            if key=='exposure':
                most = 2**production.stops
                base = job['settings']['exposure']
                value = round(min(base*most,max(base/most,value)),4)
            outer,_,inner = key.partition('.')
            old = (s[outer] or {}).get(inner) if inner else s[outer]
            if value is None or old==value:
                continue
            if inner:
                s[outer] = {**(s[outer] or {}),inner:value}
            else:
                s[outer] = value
            changes[key] = [old,value]
    return s,changes

def helps(history):
    """True if the last correction fixed a check or brought its value clearly closer to the limit."""
    last, now = ({f['check']:f for f in h['findings'] if f.get('fix')} for h in history[-2:])
    def off(f):
        limit = f['limit'] if not isinstance(f['limit'],list) else min(f['limit'],key=lambda x:abs(x-f['measured']))
        return abs(f['measured']-limit)
    return any(k not in now or off(now[k])<.75*off(f) for k,f in last.items())

class Studio:
    """Renders and judges the jobs of one production into one folder."""

    def __init__(self, args, production):
        self.args, self.production, self.out = args, production, args.output.resolve()
        self.hdr = studio_path(args.runtime)
        self.log, self.register = self.out/'production.jsonl', self.out/'files.jsonl'
        # The log holds every judged job. The register says whose the files are: the jobs that each run was about
        # to make, written before the first one starts, and the sheets that were drawn.
        self.done, self.owned, self.drawn, self.judged, line = {}, {}, {}, 0, {}
        self.kinds, self.made = {}, {}   # {job: still, film or both}, {page: every checksum it was drawn with}
        for e in read_log(self.log) if self.log.is_file() else ():
            if {'name','key','rules','status','used','attempts'}<=e.keys():
                self.done[e['name']], line[e['name']] = e, self.judged
                self.judged += 1
                self.own({e['name']:(self.out/e['name']).is_dir()})   # for a folder from before there was a register
        for e in read_log(self.register) if self.register.is_file() else ():
            if isinstance(e.get('plan'),dict):
                self.own(e['plan'])
            elif isinstance(e.get('gone'),str):
                self.disown(e['gone'])
                if line.get(e['gone'],0)<e.get('judged',0):   # It may have been made again since.
                    self.done.pop(e['gone'],None)
            elif isinstance(e.get('pages'),dict):
                self.drew(e)
        # A change to the first of these means another picture, to the second only another judgment.
        self.base = [SKILL_VERSION,viewer_revision(args.runtime)]
        self.sums, self.lock = {}, threading.Lock()
        from qc import CHECKS
        self.rules = [production.qc,sorted(production.allow),production.retries,production.stops,sorted(production.locked),CHECKS]

    def own(self, plan):
        """Remember whose the files of these jobs are, and as what each job was ever made here: a still, a film or both."""
        self.owned.update(plan)
        for name,film in plan.items():
            self.kinds.setdefault(name,set()).add(bool(film))

    def disown(self, name):
        self.owned.pop(name,None)
        self.kinds.pop(name,None)

    def drew(self, entry):
        self.drawn[entry.get('sheet')] = entry
        for page,sha in entry['pages'].items():
            self.made.setdefault(page,set()).add(sha)

    def key(self, job):
        files = [production_hash(self.production,job[k]) for k in ('model','hdr','audio')]
        return hashlib.sha256(json.dumps([self.base,files,job['settings'],job['timing']],sort_keys=True).encode()).hexdigest()

    def target(self, job):
        return self.out/outputs(job['name'],bool(job['timing']))[0]

    def movie(self, job):
        return self.out/(job['name']+'.mp4')

    def notes(self, job):
        """Return the record that the renderer writes beside its pictures."""
        return self.target(job)/'animation.json' if job['timing'] else self.out/(job['name']+'.json')

    def note(self, file, **entry):
        with self.lock, file.open('a',encoding='utf-8') as f:
            f.write('\n'*(f.tell()>0)+json.dumps(entry)+'\n')

    def strangers(self, jobs):
        """Return {output path: its owner} for files that are in the way and were not made by the same job."""
        there, makers, found = {slot(p.name):p.name for p in self.out.iterdir()}, {}, {}
        for name,film in self.owned.items():
            for path in outputs(name,film):
                makers[slot(path)] = name
        for job in jobs:
            for path in outputs(job['name'],bool(job['timing'])):
                if slot(path) in there and makers.get(slot(path))!=job['name']:
                    found[there[slot(path)]] = makers.get(slot(path))
        if self.register.is_file():   # Without one, the sheets themselves are compared before they are replaced.
            sheets = [(j['name']+'-sheet',1) for j in jobs if j['timing']]+[('sheet',math.ceil(len(jobs)/PER_PAGE))]
            for name,count in sheets:
                for page in [name+'.jpg'] if count==1 else [f'{name}-{n+1}.jpg' for n in range(count)]:
                    if (self.out/page).exists() and self.stranger(name,page):
                        found.setdefault(page,None)
        return found

    def stranger(self, name, page):
        """True if nothing says that this file is a page that was drawn for this sheet."""
        path = self.out/page
        return page not in self.drawn.get(name,{}).get('pages',{}) and not (path.is_file() and digest(path) in self.made.get(page,()))

    def reserve(self, jobs, replace):
        """Write down which jobs this run makes, before the first one starts. Files of other jobs move only if asked for."""
        taken = self.strangers(jobs)
        say = ', '.join(f'{path}'+(f' of {owner}' if owner else '') for path,owner in list(taken.items())[:3])
        require(not taken or replace,f'Files in the way belong to something else: {say}. Choose a new folder, or add --replace')
        for owner in {o for o in taken.values() if o}:
            # The whole earlier delivery moves, so none of it is left behind under a name that now means something else.
            mine = {slot(path) for path in outputs(owner,self.owned[owner])}
            ends = [p.name[len(owner):] for p in self.out.iterdir() if slot(p.name) in mine]
            for end,place in zip(ends,self.aside(owner,*ends) if ends else []):
                shutil.move(self.out/(owner+end),place)
            self.note(self.register,gone=owner,judged=self.judged)
            self.disown(owner)
            self.done.pop(owner,None)
        for path in taken:
            if (self.out/path).exists():
                shutil.move(self.out/path,self.aside(Path(path).stem,Path(path).suffix)[0])
        plan = {j['name']:bool(j['timing']) for j in jobs}
        if any(self.owned.get(k)!=v for k,v in plan.items()) or not self.register.is_file():
            self.note(self.register,plan=plan,skill=SKILL_VERSION,viewer=self.base[1])
            self.own(plan)

    def record(self, job):
        return json.loads(self.notes(job).read_text(encoding='utf-8'))

    def deliverables(self, job):
        """Return every picture and video that this job has to deliver, whether it is there or not."""
        if not job['timing']:
            return [self.target(job)]
        frames = [self.target(job)/f'frame_{i:04d}.png' for i in range(self.production.timeline(job)[1])]
        return frames+([self.movie(job)] if job['timing'].get('video') else [])

    def checksums(self, paths):
        """Return {path in the output folder: checksum, or None if it cannot be read}. Unchanged files are read once per run."""
        def read(path):
            try:
                facts = path.stat()
                stamp = facts.st_size,facts.st_mtime_ns,facts.st_ctime_ns,facts.st_ino
                if self.sums.get(path,(None,))[0]!=stamp:
                    self.sums[path] = stamp,digest(path)
                return self.sums[path][1]
            except OSError:
                return None
        with ThreadPoolExecutor(min(8,os.cpu_count() or 1)) as pool:
            return {p.relative_to(self.out).as_posix():h for p,h in zip(paths,pool.map(read,paths))}

    def manifest(self, job):
        return self.checksums([*self.deliverables(job),self.notes(job)]+([self.target(job)/'frames.jsonl'] if job['timing'] else []))

    def finished(self, job):
        """True if this exact job is done by today's rules and its files are still the ones that were checked."""
        entry = self.done.get(job['name'])
        return bool(entry) and entry['status']!='error' and not self.trouble(job)

    def trouble(self, job):
        """Return why the files of a judged job cannot be delivered as they are, or None."""
        entry = self.done[job['name']]
        if entry['key']!=self.key(job):
            return 'was made with other settings or files'
        lost = self.lost(job)
        if lost:
            return f'lacks {len(lost)} files, or they changed: '+', '.join(lost[:3])
        return None if entry['rules']==self.rules and 'files' in entry else 'was judged by other rules'

    def lost(self, job):
        """Return the files that are missing or differ from the ones that were judged."""
        entry = self.done[job['name']]
        if 'files' not in entry and not job['timing'] and self.notes(job).is_file():
            return [] if self.print(job)==entry['sha256'] else [self.target(job).name]   # a log from before files were listed
        kept = entry.get('files',{})
        return [path for path,found in self.manifest(job).items() if not found or found!=kept.get(path)]

    def intact(self, job):
        """True if the picture of this exact job is there and unchanged, whatever rules it was judged by."""
        entry = self.done.get(job['name'])
        return bool(entry) and entry['key']==self.key(job) and entry['status']!='error' and not self.lost(job)

    def print(self, job):
        """Return the checksum that identifies a finished picture, or all the frames and the video of a film."""
        from qc import fingerprint
        sums = self.checksums(self.deliverables(job))
        return fingerprint(sums) if job['timing'] else next(iter(sums.values()))

    def resumable(self, job, settings):
        """True if the frames in this folder belong to exactly this film, so animate.py can add what is missing."""
        log, timing = self.target(job)/'frames.jsonl', job['timing']
        if not timing or not log.is_file():
            return False
        seconds,count = self.production.timeline(job)
        model,hdr = (production_hash(self.production,job[k]) for k in ('model','hdr'))
        try:
            earlier(self.target(job),dict(
                skill=SKILL_VERSION,viewer=self.base[1],model=model,hdr=hdr or digest(self.hdr),settings=settings,motion=timing['motion'],
                fps=timing.get('fps',15),seconds=seconds,includeEnd=timing.get('includeEnd',False),frames=[0,count]))
        except ValueError:
            return False
        return True

    def doubt(self, job):
        """Move frames aside that are not the ones judged last time, even if their own log vouches for them."""
        entry = self.done.get(job['name'])
        if not entry or not entry.get('files') or entry['key']!=self.key(job):
            return
        for path in self.lost(job):
            if path.endswith('.png') and (self.out/path).is_file():
                shutil.move(self.out/path,self.aside(f'{job["name"]}-{Path(path).stem}','.png')[0])

    def delivered(self, job, entry):
        """Return the settings behind the delivered picture: the job's own plus the corrections that led to it."""
        s = json.loads(json.dumps(job['settings']))
        for attempt in entry['attempts'][:entry['used']-1]:
            for key,(_,value) in attempt['changed'].items():
                outer,_,inner = key.partition('.')
                s[outer] = {**(s[outer] or {}),inner:value} if inner else value
        return s

    def render(self, job, settings):
        """Run render.py or animate.py in its own process, so a crash stays contained."""
        a, target, timing = self.args, self.target(job), job['timing']
        command = [sys.executable,'-B',str(HERE/('animate.py' if timing else 'render.py')),'--runtime',str(a.runtime.resolve()),
                   '--model',str(job['model']),'--hdr',str(job['hdr'] or self.hdr),'--output',str(target),
                   '--shot',json.dumps(settings),'--timeout',str(a.timeout)]
        command += ['--browser',str(a.browser)] if a.browser else []
        command += ['--software'] if a.software else []
        if timing:
            command += ['--motion',timing['motion'],'--resume','--workers',str(a.workers)]
            for key,flag in (('seconds','--duration'),('fps','--fps'),('loops','--loops'),('crf','--crf')):
                command += [flag,str(timing[key])] if key in timing else []
            command += ['--include-end'] if timing.get('includeEnd') else ['--no-include-end']
            if timing.get('video'):
                command += ['--video',str(self.movie(job))]+(['--audio',str(job['audio'])] if job['audio'] else [])
        # A whole film gets no overall limit. A still that hangs is stopped and tried again.
        limit, spare = None if timing else a.timeout*3, None
        if timing and timing.get('video') and self.movie(job).exists():
            spare = self.aside(job['name'],'.mp4')[0]
            shutil.move(self.movie(job),spare)
        try:
            self.start(command,job,limit)
        finally:
            # Put the earlier video back if there is no new one. Drop it if the new one is the same.
            if spare and not self.movie(job).exists():
                shutil.move(spare,self.movie(job))
            elif spare and digest(spare)==digest(self.movie(job)):
                spare.unlink()

    def start(self, command, job, limit):
        timing = job['timing']
        try:
            done = subprocess.run(command,stdout=subprocess.PIPE,stderr=None if timing else subprocess.PIPE,text=True,errors='replace',timeout=limit)
        except subprocess.TimeoutExpired:
            raise ValueError(f'{job["name"]} took longer than {limit} s') from None
        require(done.returncode==0,f'{job["name"]}: '+next((l for l in reversed((done.stderr or '').splitlines()) if 'Export Viewer:' in l),'rendering failed'))

    def judge(self, job, record):
        from qc import Report, check_path, check_sequence, check_still, check_video, key_frames, turns
        from glb import Glb
        report = Report(self.production.qc.get('policy','catalog'),self.production.qc.get('limits'))
        camera = record['settings'].get('camera')
        if not job['timing']:
            check_still(report,self.target(job),record)
            if camera:
                check_path(report,Glb(job['model']),record,turns(record))
            return report
        good,log = check_sequence(report,self.target(job),record)
        wrong = self.mismatch(job,record)
        report.add('record',wrong,'animation.json does not describe this job. Different: '+', '.join(wrong),wrong)
        model = Glb(job['model'])
        if camera:
            check_path(report,model,record,turns(record,self.target(job)))
        if job['timing'].get('video'):
            check_video(report,self.movie(job),record)
        report.items = key_frames(self.target(job),record,report,good,log,model)
        return report

    def shows(self, items, title, inputs):
        """Return what a contact sheet has to show, as one checksum: the files behind it, their order, labels and verdicts."""
        from qc import fingerprint
        return fingerprint([title,inputs,[(label,status) for _,label,status in items]])

    def sheet(self, name, items, title, inputs):
        """Draw a contact sheet, unless the one that is there shows exactly this and is undamaged. Returns {page: checksum}.

        Only pages that were drawn here and never changed are replaced or removed. A page that someone edited moves to
        rejected/. A file that only has the name of a page stops this, before anything is written.
        """
        from qc import draw_pages
        if not items:
            return {}
        inputs = self.shows(items,title,inputs)
        if not self.stale(name,inputs):
            return self.drawn[name]['pages']
        new = {p.name:data for p,data in draw_pages(items,self.out/f'{name}.jpg',title)}
        sums, old = {k:hashlib.sha256(data).hexdigest() for k,data in new.items()}, self.drawn.get(name,{}).get('pages',{})
        here = {k:digest(self.out/k) if (self.out/k).is_file() else None for k in {*new,*old} if (self.out/k).exists()}
        other = [k for k in new if k in here and here[k]!=sums[k] and self.stranger(name,k)]
        require(not other or self.args.replace,f'Files in the way belong to something else: {", ".join(other[:3])}. '
                'The pictures are safe. Move these files, or add --replace')
        for k in new:
            if k in here and here[k] not in (sums[k],*self.made.get(k,())):
                place = self.aside(Path(k).stem,'.jpg')[0]
                shutil.move(self.out/k,place)
                print(f'{k} was not as it was drawn. It is now rejected/{place.name}',file=sys.stderr,flush=True)
        # Written down first, so a stop in between never leaves a page that seems to belong to nobody.
        entry = dict(sheet=name,inputs=inputs,pages=sums)
        self.note(self.register,**entry)
        for k in old:
            if k not in new and here.get(k)==old[k]:
                (self.out/k).unlink()
        for k,data in new.items():
            put(self.out/k,data)
        self.drew(entry)
        return sums

    def worn(self, name):
        """True if the pages of this sheet are not the ones that were drawn."""
        pages = self.drawn.get(name,{}).get('pages')
        return not pages or any(not (self.out/k).is_file() or digest(self.out/k)!=sha for k,sha in pages.items())

    def stale(self, name, inputs):
        """True if the pages that are here are damaged, or show other pictures, labels or verdicts than these."""
        return self.worn(name) or self.drawn[name].get('inputs')!=inputs

    def mismatch(self, job, record):
        """Return what a film's record says differently from the job. The settings can hold corrections, so they are not compared."""
        (seconds,count), timing, film = self.production.timeline(job), job['timing'], record.get('animation',{})
        wanted = dict(motion=timing['motion'],seconds=seconds,fps=timing.get('fps',15),frames=[0,count],sequence=count,
                      includeEnd=timing.get('includeEnd',False))
        wrong = [k for k,v in wanted.items() if film.get(k)!=v]
        wrong += ['model']*(record.get('model',{}).get('sha256')!=production_hash(self.production,job['model']))
        wrong += ['hdr']*(record.get('hdr',{}).get('sha256')!=(production_hash(self.production,job['hdr']) or digest(self.hdr)))
        wrong += ['video']*(bool(timing.get('video'))!=('video' in record))
        return wrong+['audio']*(record.get('audio',{}).get('sha256')!=production_hash(self.production,job['audio']))

    def aside(self, name, *ends):
        """Return an unused place in rejected/ for each of these extensions, all with the same number."""
        from qc import unused
        return unused(self.out,name,*ends)

    def clear(self, job):
        """Move an earlier attempt aside. Nothing is deleted. Returns [(new place, old place)]."""
        name, ends = job['name'], ('','.png','.json','.mp4')
        # A picture that became a film leaves files behind too. Never touch what belongs to another job, or to nobody.
        mine = {slot(p) for film in self.kinds.get(name,[bool(job['timing'])]) for p in outputs(name,film)}
        others = {slot(p) for n,j in self.production.jobs.items() if n!=name for p in outputs(n,bool(j['timing']))}|{slot(p) for p in RESERVED}
        ends = [e for e in ends if slot(name+e) in mine-others and (self.out/(name+e)).exists()]
        moved = []
        for end,place in zip(ends,self.aside(name,*ends) if ends else []):
            shutil.move(self.out/(name+end),place)
            moved.append((place,self.out/(name+end)))
        return moved

    def repair(self, job):
        """Complete a corrected film with the corrections it was delivered with, instead of working them out again."""
        entry = self.done.get(job['name'])
        if not (job['timing'] and entry and entry['status']!='error' and entry['used']>1
                and entry['key']==self.key(job) and entry['rules']==self.rules):
            return False
        settings = self.delivered(job,entry)
        if not self.resumable(job,settings):
            return False
        self.doubt(job)
        self.render(job,settings)
        report, history = self.judge(job,self.record(job)), json.loads(json.dumps(entry['attempts']))
        history[entry['used']-1]['findings'] = report.findings
        self.keep(job,entry['used'],history,report)
        return True

    def work(self, job):
        """Render one job, then correct and repeat it while that is allowed and helps."""
        if self.intact(job):
            # Only the rules changed. Judge it again. A corrected picture starts over, in case it no longer needs the
            # correction, unless the limits are the same and the newer checks find nothing else.
            entry, report = self.done[job['name']], self.judge(job,self.record(job))
            if entry['used']==1 and not correct(self.production,job,job['settings'],report.findings)[1]:
                return self.keep(job,1,[dict(attempt=1,findings=report.findings,changed={})],report)
            same = json.loads(json.dumps(report.findings))==entry['attempts'][entry['used']-1]['findings']
            if entry['used']>1 and same and entry['rules'][:5]==self.rules[:5]:
                return self.keep(job,entry['used'],entry['attempts'],report)
        if self.repair(job):
            return None
        settings, history, tried = job['settings'], [], []
        # A stopped or damaged film picks up its own frames, unless they belong to a later attempt.
        if not self.resumable(job,settings):
            self.clear(job)
        elif self.done.get(job['name'],{}).get('used')==1:
            self.doubt(job)
        while True:
            self.render(job,settings)
            report = self.judge(job,self.record(job))
            score = sum({'fail':100,'review':1}[f['status']] for f in report.findings)
            history.append(dict(attempt=len(history)+1,findings=report.findings,changed={}))
            tried.append((score,len(tried),report,self.clear(job)))
            better,changes = correct(self.production,job,settings,report.findings)
            if not changes or len(tried)>self.production.retries or len(tried)>1 and not helps(history):
                break
            history[-1]['changed'] = changes
            settings = better
        # Deliver the best attempt. Between equals, that is the one with fewer corrections.
        _,best,report,files = min(tried,key=lambda x: x[:2])
        for aside,place in files:
            shutil.move(aside,place)
        self.keep(job,best+1,history,report)

    def keep(self, job, used, history, report):
        """Write down a judged picture."""
        states = {f['status'] for f in report.findings}
        facts = self.record(job)['observed'].get('subject') or {}
        entry = dict(name=job['name'],key=self.key(job),rules=self.rules,status='fail' if 'fail' in states else 'review' if states else 'pass',
                     sha256=self.print(job),files=self.manifest(job),used=used,attempts=history,margins=facts.get('margins'),passed=report.passed,
                     not_checked=report.skipped)
        sheet = report.items,f'{job["name"]} · {report.policy}',entry['sha256']
        if job['timing']:   # Only now is it certain which attempt is delivered. Say what its sheet has to show, even if a stop comes first.
            entry['sheet'] = self.shows(*sheet)
        self.save(entry)
        if job['timing']:
            try:
                self.sheet(job['name']+'-sheet',*sheet)
            except ValueError as exc:   # The film is good. The report stops for its sheet once every job is done.
                print(f'{job["name"]}: {exc}',file=sys.stderr,flush=True)
        print(f'{len([j for j in self.production.jobs if j in self.done])} done · {job["name"]} · {entry["status"]}',file=sys.stderr,flush=True)

    def save(self, entry):
        self.done[entry['name']] = entry
        self.note(self.log,**entry)
        self.judged += 1

    def report(self, jobs, review=None):
        """Judge the set as a whole and write one report for all of it."""
        from importlib.metadata import version
        from qc import Report, check_asset, check_set, fingerprint, write
        total = Report(self.production.qc.get('policy','catalog'),self.production.qc.get('limits'))
        models = {}
        for j in jobs:
            models.setdefault((j['model'],json.dumps(j['settings']['rotation']),bool(j['settings']['camera'])),j)
        for (model,*_),job in models.items():
            one = Report(total.policy,self.production.qc.get('limits'))
            try:
                check_asset(one,model,job['settings'])
            except ValueError as exc:
                one.add('model',True,str(exc))
            for f in one.findings:
                total.add(f['check'],True,f'{model.name}: {f["message"]}',status=f['status'])
            for skip in one.skipped:
                total.skip(skip['check'],f'{model.name}: {skip["why"]}',[j['name'] for j in jobs if j['model']==model])
            total.passed += [c for c in one.passed if c not in total.passed]
        entries = [self.done[j['name']] for j in jobs if j['name'] in self.done]
        lost = [j['name'] for j in jobs if j['name'] not in self.done]
        total.add('complete',lost,f'{len(lost)} pictures are missing',lost)
        # Look at the files again, in every kind of run. A review without rendering relies on this.
        known_jobs = [j for j in jobs if j['name'] in self.done and self.done[j['name']]['status']!='error']
        unfit = {j['name']:why for j in known_jobs if (why := self.trouble(j))}
        total.add('delivery',unfit,f'{len(unfit)} jobs are not ready to deliver. '+'. '.join(f'{k} {v}' for k,v in list(unfit.items())[:3])
                  +'. Run this again without --review to restore them',list(unfit))
        grouped, skipped = {}, {}
        for e in entries:
            for skip in e.get('not_checked',[]):
                skipped.setdefault((skip['check'],skip['why']),[]).append(e['name'])
            for f in e['attempts'][e['used']-1]['findings']:
                grouped.setdefault((f['check'],f['status']),[]).append((e['name'],f))
            total.passed += [c for c in e['passed'] if c not in total.passed]
        for (check,status),found in grouped.items():
            total.add(check,True,found[0][1]['message']+(f' ({len(found)} pictures, this is the first)' if len(found)>1 else ''),
                      [name for name,_ in found],status,found[0][1].get('fix'))
        for (check,why),names in skipped.items():
            total.skip(check,why,names)
        stills = [(j,self.done[j['name']]) for j in jobs if j['name'] in self.done and not j['timing'] and self.done[j['name']]['status']!='error']
        check_set(total,[dict(variant=j['variant'],place='_'.join((j['product'],j['camera'],j['light'],j['output'])),
                              sha256=e['sha256'],margins=e['margins']) for j,e in stills])
        bad = {f['check'] for f in total.findings}|{s['check'] for s in total.skipped if s['check']=='floating'}
        total.passed = [c for c in total.passed if c not in bad]
        items, wanted = [], {}   # what each sheet has to show today
        for job in jobs:
            entry = self.done.get(job['name'])
            if entry and entry['status']!='error':
                picture = self.target(job)
                if job['timing']:
                    frames = [p for p in self.deliverables(job) if p.suffix=='.png']
                    picture = frames[len(frames)//2]
                    name = job['name']+'-sheet'
                    wanted[name] = entry.get('sheet')
                    if review is None and job['name'] not in unfit and self.stale(name,wanted[name]):   # Only its sheet was lost.
                        self.sheet(name,self.judge(job,self.record(job)).items,f'{job["name"]} · {total.policy}',entry['sha256'])
                items.append((picture,job['name'],entry['status']))
        overview = items,f'{self.production.data.get("name","Production")} · {total.policy}',[self.done[n]['sha256'] for _,n,_ in items]
        wanted = {'sheet':self.shows(*overview),**wanted}
        if review is None and items:
            self.sheet('sheet',*overview)
        # A review speaks about the sheets that are here, so they are never replaced in the same step. Only sheets that
        # show exactly these jobs and takes count, and without all of them there is nothing to answer.
        worn = [n for n in wanted if self.worn(n)]
        other = [n for n in wanted if n not in worn and self.stale(n,wanted[n])]
        sheets = {page:sha for n in wanted if n not in worn+other for page,sha in self.drawn[n]['pages'].items()}
        again = '. Run this again without --review, then look at them'
        doubts = ['Contact sheets are missing or damaged: '+', '.join(worn[:3])+again]*bool(worn) \
            + ['Contact sheets show other pictures than these: '+', '.join(other[:3])+again]*bool(other)
        whole = [j for j in known_jobs if j['name'] not in unfit]
        facts = self.record(whole[0])['observed'] if whole else {}
        # Only corrections that led to the delivered picture count.
        def corrected(e):
            return {k:v for a in e['attempts'][:e['used']-1] for k,v in a['changed'].items()}
        # An approval holds for these jobs, settings and files only. The sums cover pictures and videos, not
        # logs with render times, so it still holds after a lost file came back exactly the same.
        subject = dict(production=dict(name=self.production.data.get('name'),sha256=fingerprint(self.production.data)),
                       jobs={j['name']:fingerprint([self.key(j),self.delivered(j,self.done[j['name']]),self.print(j)])
                             if j in known_jobs else None for j in jobs},
                       sheets=sheets)
        return write(total,self.out,[p.relative_to(self.out).as_posix() for p,*_ in items],[self.out/n for n in sheets],review,subject,doubts,
                     ask=review is None or not doubts,
                     production=dict(name=self.production.data.get('name'),file=self.production.path.name,sha256=digest(self.production.path)),
                     made_with=dict(skill=SKILL_VERSION,viewer=self.base[1],chromium=facts.get('chromium'),graphics=facts.get('gpu'),
                                    python=platform.python_version(),system=platform.platform(),
                                    **{k:version(k) for k in ('numpy','pillow','playwright')}),
                     pictures={e['name']:dict(status=e['status'],files=len(e.get('files',{})),sha256=e['sha256'],attempts=len(e['attempts']),corrected=corrected(e)) for e in entries})

def production_hash(production, path):
    return production.hashes[path] if path else None

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('production',type=Path,help='Production JSON. Its asset paths are relative to this file.')
    p.add_argument('--runtime',type=Path,help='Folder made by prepare.py')
    p.add_argument('--output',type=Path,help='Folder for the pictures. Run the same command again to go on after a stop.')
    p.add_argument('--list',action='store_true',help='Check the file and its assets and list the pictures. Render nothing.')
    p.add_argument('--lock',type=Path,metavar='NEW.json',help='Write a copy with the missing asset checksums filled in')
    p.add_argument('--only',action='append',help='Render names that match, such as "*_hero_*". Repeat for more.')
    p.add_argument('--preview',action='store_true',help='Render a few pictures that show every variant, camera and light at least once')
    p.add_argument('--replace',action='store_true',help='Move pictures made with other settings to rejected and render them again')
    p.add_argument('--review',type=Path,help='The filled-in review.json. Updates the report without rendering.')
    p.add_argument('--workers',default='auto',help='Pictures to render at once. Free memory can keep the number lower.')
    p.add_argument('--browser',type=Path,help='Trusted Chromium executable, overriding runtime or Playwright')
    p.add_argument('--software',action='store_true',help='Use SwiftShader')
    p.add_argument('--timeout',type=int,default=180,help='Seconds per browser wait')
    args = p.parse_args()
    if args.lock:
        require(not args.lock.exists(),'Choose a new file for --lock')
        require(args.lock.resolve().parent==args.production.resolve().parent,'Keep the new file beside the old one, so its paths stay right')
        blank = Production.__new__(Production)
        blank.data, blank.folder = strict(args.production.read_text(encoding='utf-8')), args.production.resolve().parent
        data,done = blank.lock()
        args.lock.write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(dict(production=str(args.lock),locked=done)))
        return
    production = Production(args.production)
    jobs = [j for j in production.jobs.values() if not args.only or any(fnmatchcase(j['name'],o) for o in args.only)]
    require(jobs,'No picture matches --only')
    if args.preview:
        jobs = preview(jobs)
    if args.list:
        print(json.dumps(dict(pictures=len(jobs),names=[j['name'] for j in jobs])))
        return
    require(args.runtime and args.output,'Add --runtime and --output to render')
    worker_limit(args.workers)
    studio = Studio(args,production)
    require(not studio.out.exists() or studio.log.is_file() or studio.register.is_file() or not any(studio.out.iterdir()),'Choose a new or empty output folder')
    studio.out.mkdir(parents=True,exist_ok=True)
    from qc import brief, spare_inputs
    spare_inputs(studio.out,[])
    review = strict(args.review.read_text(encoding='utf-8')) or {} if args.review else None
    todo = [] if args.review else [j for j in jobs if not studio.finished(j)]
    other = [j['name'] for j in todo if j['name'] in studio.done and studio.done[j['name']].get('files')!={}
             and studio.done[j['name']]['key']!=studio.key(j)]
    require(not other or args.replace,f'{len(other)} pictures here were made with other settings, such as {other[:1]}. '
            'Choose a new folder, or add --replace')
    if not args.review:
        studio.reserve(jobs,args.replace)
    def give_up(job, reason):
        # Remember the files that were accepted before, so a failed repair does not make them anybody's.
        before = studio.done.get(job['name'],{})
        files = before.get('files') if before.get('key')==studio.key(job) else None
        studio.save(dict(name=job['name'],used=1,key=studio.key(job),rules=studio.rules,status='error',files=files or {},sha256=None,margins=None,passed=[],not_checked=[],
                         attempts=[dict(attempt=1,findings=[dict(id='render',check='render',status='fail',message=reason)],changed={})]))
    say = lambda text: print(text,file=sys.stderr,flush=True)
    stills = {j['name']:j for j in todo if not j['timing']}
    failed = run_jobs(stills,lambda: nullcontext(lambda name: studio.work(stills[name])),worker_limit(args.workers),2,False,say) if stills else {}
    for name,reason in failed.items():
        give_up(stills[name],reason)
    for job in (j for j in todo if j['timing']):   # Each film uses all the workers itself.
        try:
            studio.work(job)
        except ValueError as exc:
            give_up(job,str(exc))
    data = studio.report(jobs,review)
    print(json.dumps(dict(status=data['status'],approval=brief(data),not_checked=data['not_checked'],pictures=len(jobs),rendered=len(todo),report=str(studio.out/'report.json'),sheets=data['sheets'],
                          corrected=sum(bool(x['corrected']) for x in data['pictures'].values()),
                          findings=[dict(check=f['check'],status=f['status'],message=f['message'],where=f.get('where',[])[:5]) for f in data['findings']])))

if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,KeyError,TypeError,AttributeError) as exc:
        sys.exit(f'Export Viewer: {exc}')
    except KeyboardInterrupt:
        sys.exit('Export Viewer: Stopped. Run the same command to go on')
