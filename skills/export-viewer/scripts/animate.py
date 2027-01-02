"""Render a GLB's animation, a turntable or a camera orbit through Export Viewer's own PNG capture."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import threading
import time

from PIL import Image
from playwright.sync_api import Error as PlaywrightError
from jobs import Rejected, hidden, loops, put, read_log, run_jobs, sample_times, worker_limit
from prepare import DEMO, STUDIO, SKILL_VERSION, verified, digest, viewer_revision, studio_path
from render import (read_replay, read_json, DEFAULT, READY, SCHEMA, VIEW, capture, inspect_model, plan, require,
                    setup, studio, validate)

# Stepping a paused clip bypasses the viewer's own motion tracking. Marking the model
# changed refreshes shadows, contact shading and the path-traced scene for this pose.
STEP = """async ({t, turn, orbit, aim}) => {
  const v = viewer, m = v.models[0], point = new v.THREE.Vector3(), up = new v.THREE.Vector3(0,1,0);
  if (m.mixer) m.mixer.setTime(t);
  window.shotAim = aim;
  if (window.rest) {v.savedCameras.length = 0; return 0;}   // A camera ride is posed in the capture itself.
  const start = window.motionStart ??= {position:m.root.position.clone(), rotation:m.root.quaternion.clone(),
                                        camera:v.camera.position.clone().sub(v.controls.target)};
  if (orbit) {
    v.camera.position.copy(start.camera).applyAxisAngle(up,turn).add(v.controls.target);
    v.controls.update();
  } else {
    const spin = new v.THREE.Quaternion().setFromAxisAngle(up,turn);
    m.root.position.copy(start.position).applyQuaternion(spin);
    m.root.quaternion.copy(start.rotation).premultiply(spin);
  }
  v.setPartVisible(m.inner, true);
  await new Promise(resolve => requestAnimationFrame(resolve));
  if (m.mixer && Math.abs(m.mixer.time - t) > 1e-6) throw Error('Playback did not stay paused');
  v.savedCameras.length = 0; // Each capture saves a view. Keep long sequences light.
  if (aim) return 0;
  let reach = 0;
  m.root.updateMatrixWorld(true);
  m.root.traverseVisible(o => {
    if (!o.isMesh || o.isInstancedMesh) return;
    if (o.isSkinnedMesh) o.skeleton.update();
    const n = o.geometry.attributes.position.count, skip = Math.ceil(n / 20000);
    for (let i = 0; i < n; i += skip) {
      o.getVertexPosition(i, point).applyMatrix4(o.matrixWorld).project(v.camera);
      reach = Math.max(reach, Math.abs(point.x), Math.abs(point.y));
    }
  });
  return reach;
}"""
def clip_length(path):
    """Return the longest clip in seconds. The viewer plays all clips together."""
    with path.open('rb') as f:
        f.seek(12)
        doc = json.loads(f.read(struct.unpack('<I4s', f.read(8))[0]))
    clips = doc.get('animations', [])
    if not clips:
        return 0, []
    ends = [doc['accessors'][s['input']]['max'][0] for c in clips for s in c['samplers']]
    require(max(ends) > 0, 'The animation has no duration')
    return max(ends), [c.get('name', 'Unnamed clip') for c in clips]

def frame_range(text, count):
    if not text:
        return range(count)
    start, _, stop = text.partition(':')
    try:
        span = range(int(start or 0), int(stop or count))
    except ValueError:
        raise ValueError('Use --frames START:STOP') from None
    require(0 <= span.start < span.stop <= count, f'Choose --frames within 0:{count}')
    return span

MOTIONS = ('clips', 'turntable', 'orbit')

def sequence(args, saved, clip):
    """Restore timeline defaults before validating the model or applying frame limits."""
    require(isinstance(saved, dict), 'Expected an animation object in the replay')
    old_fps = saved.get('fps', 15)
    old_seconds = saved.get('seconds', args.duration if args.duration is not None else clip or 4)
    require(type(old_fps) in (int, float) and 1 <= old_fps <= 120, 'Invalid replay FPS')
    require(type(old_seconds) in (int, float) and 0 < old_seconds <= 600, 'Invalid replay duration')
    old_count = max(1, round(old_seconds * old_fps))
    # Older animation records stored only the total sequence length and the selected range.
    # A one-frame difference from the normal count identifies their extra end pose.
    included = saved.get('includeEnd', saved.get('sequence') == old_count + 1)
    require(type(included) is bool, 'Invalid replay includeEnd')
    old_count += included
    if 'sequence' in saved:
        require(type(saved['sequence']) is int and saved['sequence'] == old_count,
                'Inconsistent replay sequence length')
    if args.motion is None:
        args.motion = saved.get('motion', 'clips')
    if args.fps is None:
        args.fps = old_fps
    if args.duration is None:
        args.duration = old_seconds
    if args.include_end is None:
        args.include_end = included
    require(args.motion in MOTIONS, 'Invalid replay motion')
    require(clip or args.motion != 'clips', 'This GLB has no animation. Add --motion turntable or --motion orbit')
    require(0 < args.duration <= 600, 'Use a duration above 0 and up to 600 seconds')
    require(1 <= args.fps <= 120, 'Use 1 to 120 frames per second')
    count = max(1, round(args.duration * args.fps)) + args.include_end
    if args.frames is None and 'frames' in saved:
        frames = saved['frames']
        require(isinstance(frames, list) and len(frames) == 2 and all(type(i) is int for i in frames)
                and 0 <= frames[0] < frames[1] <= old_count, 'Invalid replay frame range')
        # Full-length jobs follow a new FPS or duration. Preserve global frame numbers for split jobs.
        if frames != [0, old_count]:
            args.frames = f'{frames[0]}:{frames[1]}'
    span = frame_range(args.frames, count)
    args.timeline = list(enumerate(sample_times(count, args.fps, args.duration, clip, args.include_end)))
    return count, span, args.timeline[span.start:span.stop]

def find_ffmpeg():
    exe = shutil.which('ffmpeg')
    if not exe:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, RuntimeError):
            raise ValueError('Install ffmpeg or run: python3 -m pip install imageio-ffmpeg') from None
    return exe

def media_length(exe, path):
    """Return the length of a sound or video file in seconds."""
    text = subprocess.run([exe,'-hide_banner','-i',str(path)],capture_output=True,text=True,errors='replace').stderr
    found = re.search(r'Duration: (\d+):(\d+):([\d.]+)',text)
    require(found and ('Audio:' in text or 'Video:' in text),f'ffmpeg cannot read {path.name}')
    return int(found[1])*3600+int(found[2])*60+float(found[3])

def encode(exe, folder, span, fps, loops, video, audio=None, crf=16):
    # H.264 in yuv420p plays almost everywhere but needs even dimensions. Players guess
    # the color matrix of an untagged file, so convert to BT.709 and say so.
    sound, seconds = [], len(span)/fps
    part = hidden(video)   # renamed once it is whole
    if audio:
        # Cut or pad the sound to these exact frames before looping, so it cannot drift.
        sound = ['-filter_complex',f'[1:a]atrim=start={span.start/fps:.6f},asetpts=PTS-STARTPTS,aresample=48000,'
                 f'apad,atrim=duration={seconds:.6f},aloop=loop={loops-1}:size={round(48000*seconds)}[a]',
                 '-map','0:v','-map','[a]','-c:a','aac','-b:a','256k','-t',f'{seconds*loops:.6f}']
    try:
        subprocess.run([exe,'-v','error','-n','-stream_loop',str(loops-1),'-framerate',str(fps),
                        '-start_number',str(span.start),'-i',str(folder/'frame_%04d.png'),*(['-i',str(audio)] if audio else []),
                        '-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2,scale=out_color_matrix=bt709:out_range=tv',*sound,
                        '-c:v','libx264','-crf',str(crf),'-pix_fmt','yuv420p','-colorspace','bt709',
                        '-color_primaries','bt709','-color_trc','bt709','-color_range','tv','-movflags','+faststart',str(part)],check=True)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    part.replace(video)

def job_id(job):
    """Return a short name for a job. 8 and 8.0 are the same number, however a program wrote it."""
    def plain(x):
        if isinstance(x,dict):
            return {k:plain(v) for k,v in x.items()}
        if isinstance(x,(list,tuple)):
            return [plain(v) for v in x]
        return int(x) if isinstance(x,float) and x.is_integer() else x
    return hashlib.sha256(json.dumps(plain(job),sort_keys=True).encode()).hexdigest()[:16]

def earlier(folder, job):
    """Read what an earlier run of this job left: (renderer, facts about the scene, {frame: entry}). Changes nothing.

    Frames count only if the log says which job and which renderer drew them, and if their own line names this job.
    Otherwise the pictures could come from another shot, and nothing in them would show it.
    """
    entries, mine = list(read_log(folder/'frames.jsonl')), job_id(job)
    heads = [e['job'] for e in entries if isinstance(e.get('job'),dict)]
    makers = [e for e in entries if e.get('of')==mine and isinstance(e.get('renderer'),list) and isinstance(e.get('stats'),dict)]
    drawn = any(folder.glob('frame_*.png'))
    require(heads or not drawn,'frames.jsonl does not say which job drew these frames. Choose a new folder')
    for head in heads:
        changed = sorted(k for k in job.keys()|head.keys() if head.get(k)!=job.get(k))
        require(not changed,'This folder holds a different job. Changed: '+', '.join(changed)+'. Choose a new folder')
    if not makers:
        require(not drawn,'frames.jsonl does not say which browser and graphics card drew these frames. Choose a new folder')
        return None,None,{}
    require(all(e['renderer']==makers[0]['renderer'] for e in makers),'These frames come from different renderers. Choose a new folder')
    done = {e['frame']:e for e in entries if e.get('of')==mine and type(e.get('frame')) is int and isinstance(e.get('sha256'),str)}
    return makers[0]['renderer'],makers[0]['stats'],done

class Log:
    """List each finished frame with its checksum, so a stopped job can go on where it left off."""

    def __init__(self, folder, job, resume):
        self.path, self.job, self.id, self.lock = folder/'frames.jsonl', job, job_id(job), threading.Lock()
        self.renderer, self.stats, self.done = earlier(folder,job) if resume and self.path.exists() else (None,None,{})
        if self.renderer is None:
            put(self.path,json.dumps(dict(job=job))+'\n')
        else:
            with self.path.open('a',encoding='utf-8') as f:
                f.write('\n')   # in case the last line was cut short

    def add(self, entry):
        entry['of'] = self.id
        with self.lock, self.path.open('a',encoding='utf-8') as f:
            f.write(json.dumps(entry)+'\n')
            f.flush()
            os.fsync(f.fileno())

    def same_renderer(self, stats):
        """Keep frames from different browsers or graphics cards out of one sequence."""
        mine = [stats['chromium'],stats['gpu']]
        with self.lock:
            new = self.renderer is None
            if new:
                self.renderer, self.stats = mine, stats
        if new:
            self.add(dict(renderer=mine,stats=stats))
        elif self.renderer!=mine:
            raise Rejected(f'These frames were started with {" on ".join(self.renderer)}. '
                           f'This is {" on ".join(mine)}. Choose a new folder')

    def verified(self, folder, i, solid=None):
        """Trust a frame only if the file still has the checksum that was written down."""
        entry, name = self.done.get(i,{}), f'frame_{i:04d}.png'
        return all((place/name).is_file() and digest(place/name)==entry.get(key)
                   for place,key in ((folder,'sha256'),(solid,'solid')) if place)

def run(args, s, model, hdr, times, length, solid, log=None, loop=False):
    """Render the frames. Returns the first camera, facts about the scene and the cropped frames."""
    kind = args.motion
    # Plan the whole sequence even for a few of its frames, so the parts of a split job match.
    parts,aims,framed = plan(s,model,[t for _,t in args.timeline],args.fps,loop) if s['camera'] else plan(s,model)
    def turn(t):
        return 0 if kind=='clips' else 2*math.pi*t/length
    # Opening a shot also pauses playback and fits the camera to samples of the whole motion.
    # They depend only on the length, so split jobs share one framing.
    fit = [(t,turn(t)) for t in (length*min(i/24,1-1e-6) for i in range(25))]
    clock, todo = dict(times), [i for i,_ in times if not log.verified(args.output,i,solid)]
    finished = len(times)-len(todo)

    @contextmanager
    def session():
        with studio(args,s if solid else setup(s),model,hdr,dict(kind=kind,fit=fit),parts,aim_at(0)) as (page,stats,errors):
            log.same_renderer(stats)
            yield lambda i: shoot(page,errors,i)

    def aim_at(i):
        if not s['camera']:
            return None
        return dict(turn=aims['turn'][i],fov=aims['fov']) if aims else dict(turn=[0,0],fov=None)

    def shoot(page, errors, i):
        nonlocal finished
        begun, name = time.monotonic(), f'frame_{i:04d}.png'
        if solid:
            page.evaluate(VIEW,[s['ground']!='off',s['showHDR']])
        reach = page.evaluate(STEP,dict(t=clock[i],turn=turn(clock[i]),orbit=kind=='orbit',aim=aim_at(i)))
        if s['samples']:
            page.wait_for_function(READY,arg=s['samples'])
        # Write beside the final name and rename, so a half-written frame never looks finished.
        part, part2 = args.output/f'.{name}', solid and solid/f'.{name}'
        result = capture(page,s,part,part2)
        require(not errors and not result['lost'],f'Frame {i} failed')
        entry = dict(frame=i,sha256=digest(part),seconds=round(time.monotonic()-begun,3))
        with Image.open(part) as im:
            require(im.format=='PNG' and list(im.size)==s['size'],f'Frame {i} has the wrong format or size')
            im.verify()
        if solid:
            entry['solid'] = digest(part2)
            part2.replace(solid/name)
        part.replace(args.output/name)
        if reach>1.0001:
            entry['cropped'] = True
        if result['subject']:
            entry['subject'] = result['subject']
        if i==times[0][0]:
            entry['camera'] = {k:v for k,v in result['camera'].items() if k not in ('id','name')}
        log.add(entry)
        with log.lock:
            log.done[i] = entry
            finished += 1
            print(f'\rFrame {finished}/{len(times)}',end='',file=sys.stderr,flush=True)

    if todo:
        run_jobs(todo,session,worker_limit(args.workers),say=lambda text: print('\n'+text,file=sys.stderr))
        print(file=sys.stderr)
    stats = log.stats
    if framed:
        frames = dict(fps=args.fps,margins=framed.pop('margins'),turn_deg=aims['turn'] if aims else None)
        put(args.output/'framing.json',json.dumps(frames)+'\n')
        stats['framing'] = framed
    return log.done[times[0][0]].get('camera',{}),stats,[i for i,_ in times if log.done[i].get('cropped')]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runtime',required=True,type=Path)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument('--model',type=Path,help='Self-contained GLB')
    src.add_argument('--demo',action='store_true',help='Use the prepared Locator GLB')
    p.add_argument('--hdr',type=Path,help='Local Radiance HDR or OpenEXR. Default is the verified 2K studio.')
    p.add_argument('--output',type=Path,required=True,help='New or empty folder for frames and animation.json')
    p.add_argument('--shot',default='{}',help='JSON object of shot parameters or path to one')
    p.add_argument('--replay',type=Path,help='Shot or animation record to start from. Apply --shot on top.')
    p.add_argument('--motion',choices=MOTIONS,
                   help='Play the clips in the GLB, spin the model once or move the camera around it once')
    p.add_argument('--fps',type=float,help='Frames per second, 1..120. Default 15 or replay value.')
    p.add_argument('--duration',type=float,help='Seconds to render. Default is the longest clip, or 4 without one.')
    p.add_argument('--include-end',action=argparse.BooleanOptionalAction,
                   help='Add the final pose. Use --no-include-end for loops.')
    p.add_argument('--frames',help='Select START:STOP, or use : to replay the entire sequence')
    p.add_argument('--video',type=Path,help='Also write a new .mp4 of the normal view. Requires ffmpeg.')
    p.add_argument('--loops',type=int,default=1,help='Times the video repeats the frames')
    p.add_argument('--audio',type=Path,help='Sound for the video. It starts with frame 0 and is cut or padded to the picture.')
    p.add_argument('--crf',type=int,default=16,help='Video quality, 0 best to 51. Default 16.')
    p.add_argument('--workers',default='1',help='Browsers to run at once, or auto. Free memory can keep the number lower.')
    p.add_argument('--resume',action='store_true',help='Finish a stopped job. Frames are kept only if their checksums match.')
    p.add_argument('--browser',type=Path,help='Trusted Chromium executable, overriding runtime or Playwright')
    p.add_argument('--software',action='store_true',help='Use SwiftShader')
    p.add_argument('--timeout',type=int,default=180,help='Seconds per browser wait')
    args = p.parse_args()
    model = args.model or verified(args.runtime,DEMO)
    hdr = args.hdr or studio_path(args.runtime)
    require(hdr.suffix.lower() in ('.hdr','.exr') and hdr.is_file(),'Supply a Radiance HDR or OpenEXR file')
    generator = inspect_model(model)
    clip,names = clip_length(model)
    s = DEFAULT.copy()
    revision = viewer_revision(args.runtime)
    prior = read_replay(args, revision, model, hdr)
    if prior:
        s.update(prior['settings'])
    count,span,times = sequence(args, prior.get('animation', {}), clip)
    length = args.duration
    require(args.timeout>0 and args.loops>0,'Timeout and loops must be positive')
    worker_limit(args.workers)
    ffmpeg = sound = None
    if args.video:
        require(args.video.suffix.lower()=='.mp4' and not args.video.exists(),'Choose an unused .mp4 path')
        require(0<=args.crf<=51,'Use a --crf from 0 to 51')
        ffmpeg = find_ffmpeg()
    if args.audio:
        require(args.video,'Add --video to use --audio')
        sound = dict(name=args.audio.name,sha256=digest(args.audio),seconds=media_length(ffmpeg,args.audio))
    s.update(read_json(args.shot))
    validate(s)
    require(not s['camera'] or args.motion=='clips','An embedded camera follows the clips in the GLB. Use --motion clips')
    empty = not args.output.exists() or args.output.is_dir() and not any(args.output.iterdir())
    require(empty or args.resume and (args.output/'frames.jsonl').is_file(),
            'Choose a new or empty output folder, or add --resume to finish a job that animate.py started there')
    args.output.mkdir(parents=True,exist_ok=True)
    model_hash, hdr_hash = digest(model), digest(hdr)
    log = Log(args.output,dict(skill=SKILL_VERSION,viewer=revision,model=model_hash,hdr=hdr_hash,settings=s,motion=args.motion,
                               fps=args.fps,seconds=length,includeEnd=args.include_end,frames=[span.start,span.stop]),args.resume)
    # MP4 has no transparency, so a transparent shot also renders its normal view for the video.
    solid = args.output/'.normal-view' if args.video and s['transparent']!='off' else None
    if solid:
        solid.mkdir(exist_ok=True)
    loop = loops(length,clip,args.include_end)
    camera,stats,cropped = run(args,s,model,hdr,times,length,solid,log=log,loop=loop)
    movie = None
    if args.video:
        args.video.parent.mkdir(parents=True,exist_ok=True)
        encode(ffmpeg,solid or args.output,span,args.fps,args.loops,args.video,args.audio,args.crf)
        movie = dict(name=args.video.name,sha256=digest(args.video),seconds=len(span)*args.loops/args.fps,loops=args.loops,crf=args.crf)
        if solid:
            shutil.rmtree(solid)
    record = args.output/'animation.json'
    data = dict(schema=SCHEMA,viewer=revision,skillVersion=SKILL_VERSION,settings=s,camera=camera,observed=stats,
                model=dict(name=model.name,sha256=model_hash,generator=generator),
                hdr=dict(name=hdr.name,sha256=hdr_hash),
                animation=dict(motion=args.motion,seconds=length,clips=names,clipSeconds=clip,fps=args.fps,frames=[span.start,span.stop],
                               sequence=count,includeEnd=args.include_end,cropped=cropped),
                **(dict(video=movie) if movie else {}),**(dict(audio=sound) if sound else {}))
    put(record,json.dumps(data,indent=2,allow_nan=False)+'\n')
    print(json.dumps(dict(folder=str(args.output),record=str(record),frames=len(times),fps=args.fps,
                          motion=args.motion,seconds=length,clipSeconds=clip,clips=names,cropped=cropped,
                          video=str(args.video) if args.video else None,
                          **(dict(framing=stats['framing']) if 'framing' in stats else {}),
                          **(dict(soundMinusPicture=round(sound['seconds']-span.start/args.fps-len(span)/args.fps,4)) if sound else {}))))

if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,PlaywrightError,subprocess.CalledProcessError,KeyError,TypeError,AttributeError) as exc:
        sys.exit(f'Export Viewer: {exc}')
    except KeyboardInterrupt:
        sys.exit('Export Viewer: Stopped. Run the same command with --resume to go on')
