"""Render a GLB's animation, a turntable or a camera orbit through Export Viewer's own PNG capture."""
import argparse
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright, Error as PlaywrightError
from prepare import STUDIO, REV, verified, digest
from render import DEFAULT, SCHEMA, VIEW, browser_path, capture, inspect_model, load, require, setup, validate

# Stepping a paused clip bypasses the viewer's own motion tracking. Marking the model
# changed refreshes shadows, contact shading and the path-traced scene for this pose.
STEP = """async ({t, turn, orbit}) => {
  const v = viewer, m = v.models[0], point = new v.THREE.Vector3(), up = new v.THREE.Vector3(0,1,0);
  if (m.mixer) m.mixer.setTime(t);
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
READY = """n => {
  const p = viewer.pt;
  return p.enabled && !p.loading && !p.sceneDirty && !p.cameraDirty &&
    !p.tracer.isCompiling && p.tracer.samples >= n;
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

def find_ffmpeg():
    exe = shutil.which('ffmpeg')
    if not exe:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, RuntimeError):
            raise ValueError('Install ffmpeg or run: python3 -m pip install imageio-ffmpeg') from None
    return exe

def encode(exe, folder, start, fps, loops, video):
    # H.264 in yuv420p plays almost everywhere but needs even dimensions. Players guess
    # the color matrix of an untagged file, so convert to BT.709 and say so.
    subprocess.run([exe,'-v','error','-n','-stream_loop',str(loops-1),'-framerate',str(fps),
                    '-start_number',str(start),'-i',str(folder/'frame_%04d.png'),
                    '-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2,scale=out_color_matrix=bt709:out_range=tv',
                    '-c:v','libx264','-crf','16','-pix_fmt','yuv420p','-colorspace','bt709',
                    '-color_primaries','bt709','-color_trc','bt709','-color_range','tv','-movflags','+faststart',str(video)],check=True)

def run(args, s, model, hdr, times, length, solid):
    runtime, errors, cropped = args.runtime.resolve(), [], []
    shell = browser_path(runtime,args.browser)
    flags = ['--disable-dev-shm-usage']
    if args.software or (shell and not args.browser):
        flags += ['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=shell,args=flags)
        try:
            w,h = s['size']
            page = b.new_page(viewport={'width':w,'height':h},device_scale_factor=1,
                              accept_downloads=True,service_workers='block')
            page.set_default_timeout(args.timeout*1000)
            load(page,runtime,model,hdr,errors)
            require(not errors,'Viewer failed to load')
            require(args.motion!='clips' or page.evaluate('() => !!viewer.models[0].mixer'),
                    'The viewer found no playable clip')
            def turn(t):
                return 0 if args.motion=='clips' else 2*math.pi*t/length
            # This also pauses playback and fits the camera to samples of the whole motion.
            # They depend only on the length, so split jobs share one framing.
            fit = [(t,turn(t)) for t in (length*min(i/24,1-1e-6) for i in range(25))]
            stats = page.evaluate(Path(__file__).with_name('direct.js').read_text(encoding='utf-8'),
                                  dict(s=s if solid else setup(s),modelName=model.name,hdrName=hdr.name,
                                       motion=dict(kind=args.motion,fit=fit)))
            camera = None
            for done,(i,t) in enumerate(times,1):
                if solid:
                    page.evaluate(VIEW,[s['ground']!='off',s['showHDR']])
                if page.evaluate(STEP,dict(t=t,turn=turn(t),orbit=args.motion=='orbit')) > 1.0001:
                    cropped.append(i)
                if s['samples']:
                    page.wait_for_function(READY,arg=s['samples'])
                name = f'frame_{i:04d}.png'
                result = capture(page,s,args.output/name,solid and solid/name)
                camera = camera or result['camera']
                require(not errors and not result['lost'],f'Frame {i} failed')
                print(f'\rFrame {done}/{len(times)}',end='',file=sys.stderr,flush=True)
            print(file=sys.stderr)
            for key in ('id','name'):
                camera.pop(key,None)
            return camera,stats,cropped
        except (PlaywrightError,ValueError) as exc:
            raise ValueError(str(exc)+' '+' | '.join(errors[:4])) from exc
        finally:
            b.close()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runtime',required=True,type=Path)
    p.add_argument('--model',required=True,type=Path,help='Self-contained GLB')
    p.add_argument('--hdr',type=Path,help='Local Radiance HDR. Default is the verified 2K studio.')
    p.add_argument('--output',type=Path,required=True,help='New or empty folder for frames and animation.json')
    p.add_argument('--shot',default='{}',help='JSON object of shot parameters or path to one')
    p.add_argument('--replay',type=Path,help='Shot or animation record to start from. Apply --shot on top.')
    p.add_argument('--motion',choices=('clips','turntable','orbit'),default='clips',
                   help='Play the clips in the GLB, spin the model once or move the camera around it once')
    p.add_argument('--fps',type=float,default=15,help='Frames per second, 1..120')
    p.add_argument('--duration',type=float,help='Seconds to render. Default is the longest clip, or 4 without one.')
    p.add_argument('--include-end',action='store_true',
                   help='Add the final pose. Leave out for loops, where it repeats the first frame.')
    p.add_argument('--frames',help='Part of the sequence as START:STOP, for proofs or split jobs')
    p.add_argument('--video',type=Path,help='Also write a new .mp4 of the normal view. Requires ffmpeg.')
    p.add_argument('--loops',type=int,default=1,help='Times the video repeats the frames')
    p.add_argument('--browser',type=Path,help='Trusted Chromium executable, overriding runtime or Playwright')
    p.add_argument('--software',action='store_true',help='Use SwiftShader')
    p.add_argument('--timeout',type=int,default=180,help='Seconds per browser wait')
    args = p.parse_args()
    model, hdr = args.model, args.hdr or verified(args.runtime,STUDIO)
    require(hdr.suffix.lower()=='.hdr' and hdr.is_file(),'Supply a Radiance HDR file')
    generator = inspect_model(model)
    clip,names = clip_length(model)
    require(names or args.motion!='clips','This GLB has no animation. Add --motion turntable or --motion orbit')
    length = args.duration if args.duration is not None else clip or 4
    require(math.isfinite(length) and 0 < length <= 600,'Use a duration above 0 and up to 600 seconds')
    require(1 <= args.fps <= 120,'Use 1 to 120 frames per second')
    require(args.timeout>0 and args.loops>0,'Timeout and loops must be positive')
    count = max(1,round(length*args.fps)) + args.include_end
    span = frame_range(args.frames,count)
    # At exactly the clip length a looping mixer returns to its first pose.
    end = clip*(1-1e-6)
    last = args.include_end and args.duration is None and clip
    times = [(i, end if last and i==count-1 else i/args.fps) for i in span]
    ffmpeg = None
    if args.video:
        require(args.video.suffix.lower()=='.mp4' and not args.video.exists(),'Choose an unused .mp4 path')
        ffmpeg = find_ffmpeg()
    require(not args.output.exists() or (args.output.is_dir() and not any(args.output.iterdir())),
            'Choose a new or empty output folder')
    s = DEFAULT.copy()
    if args.replay:
        prior = json.loads(args.replay.read_text(encoding='utf-8'))
        require(prior['schema']==SCHEMA and prior['viewer']==REV,'Different viewer or shot version')
        require(prior['model']['sha256']==digest(model),'Replay requires the same GLB')
        require(args.hdr or prior['hdr']['sha256']==digest(hdr),'Specify --hdr for the previous HDR or its replacement')
        s.update(prior['settings'])
    changes = json.loads(args.shot if args.shot.lstrip().startswith('{') else Path(args.shot).read_text(encoding='utf-8'))
    require(isinstance(changes,dict),'Expected a shot object')
    s.update(changes)
    validate(s)
    args.output.mkdir(parents=True,exist_ok=True)
    # MP4 has no transparency, so a transparent shot also renders its normal view for the video.
    with tempfile.TemporaryDirectory(dir=args.output.parent) as td:
        solid = Path(td) if args.video and s['transparent']!='off' else None
        camera,stats,cropped = run(args,s,model,hdr,times,length,solid)
        if args.video:
            args.video.parent.mkdir(parents=True,exist_ok=True)
            encode(ffmpeg,solid or args.output,span.start,args.fps,args.loops,args.video)
    record = args.output/'animation.json'
    data = dict(schema=SCHEMA,viewer=REV,settings=s,camera=camera,observed=stats,
                model=dict(name=model.name,sha256=digest(model),generator=generator),
                hdr=dict(name=hdr.name,sha256=digest(hdr)),
                animation=dict(motion=args.motion,seconds=length,clips=names,clipSeconds=clip,fps=args.fps,frames=[span.start,span.stop],
                               sequence=count,cropped=cropped))
    record.write_text(json.dumps(data,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps(dict(folder=str(args.output),record=str(record),frames=len(times),fps=args.fps,
                          motion=args.motion,seconds=length,clipSeconds=clip,clips=names,cropped=cropped,
                          video=str(args.video) if args.video else None)))

if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,PlaywrightError,subprocess.CalledProcessError,KeyError,TypeError,AttributeError) as exc:
        sys.exit(f'Export Viewer: {exc}')
