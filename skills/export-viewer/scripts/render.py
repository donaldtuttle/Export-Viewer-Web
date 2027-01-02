"""Render one reproducible GLB product shot through Export Viewer's own PNG capture."""
import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlsplit

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright, Error as PlaywrightError
from jobs import Rejected, strict
from prepare import APP, DEMO, STUDIO, PACKAGES, SCHEMA, SKILL_VERSION, verified, digest, viewer_revision, record_revision, studio_path, environment_slot

DEFAULT = dict(size=[1000,1000], azimuth=32, elevation=20, fov=32, fill=.78,
               rotation=[0,0,0], offset=[0,0,0], distance=None, background='#e5e6e8',
               hdriRotation=0, environment=1, key=.55, showHDR=False, exposure=1.1,
               lights=[], ground='catcher', reflection=.24, roughness=.2, shadow=.35, ao=.6,
               reflectHDR=False, glass='openpbr', tone='aces', samples=0, transparent='off',
               camera=None, clip=None, fog=None, bloom=None, sun=None, framing=None)
CDN = 'https://cdn.jsdelivr.net/npm/'

def require(ok, message):
    if not ok:
        raise ValueError(message)

def number(n, lo, hi):
    return type(n) in (int, float) and math.isfinite(n) and lo <= n <= hi

def vector(v, k=3, lo=-100, hi=100):
    return isinstance(v,list) and len(v)==k and all(number(i,lo,hi) for i in v)

def color(v):
    return isinstance(v,str) and re.fullmatch(r'#[a-fA-F0-9]{6}', v)

def read_json(text):
    """Read settings from a JSON object on the command line or from a file."""
    found = strict(text if text.lstrip().startswith('{') else Path(text).read_text(encoding='utf-8'))
    require(isinstance(found,dict),'Expected a shot object')
    return found

def group(s, key, allowed, needed=()):
    """Return an optional group of settings, or {} when it is off."""
    found = s[key]
    require(found is None or isinstance(found,dict) and set(needed) <= found.keys() <= set(allowed),
            f'{key} takes '+', '.join(allowed)+(' and needs '+', '.join(needed) if needed else ''))
    return found or {}

def named(v):
    v = [v] if isinstance(v,str) else v
    return isinstance(v,list) and bool(v) and all(isinstance(i,str) and i.strip() for i in v)

def validate_film(s):
    """Check the settings for embedded cameras, atmosphere, sunlight and framing."""
    cam = s['camera']
    require(cam is None or isinstance(cam,str) and cam.strip(),'camera must be the name of a camera in the GLB')
    require(s['clip'] is None or cam and vector(s['clip'],2,1e-6,1e7) and s['clip'][0]<s['clip'][1],
            'clip must be [near, far] in meters and needs an embedded camera')
    fog = group(s,'fog',('color','density'),('color','density'))
    require(not fog or (color(fog['color']) or vector(fog['color'],3,0,100)) and number(fog['density'],0,1e4),
            'fog needs a color, #rrggbb or three linear numbers, and a density per meter')
    glow = group(s,'bloom',('strength','radius','threshold'))
    for key,a,b in (('strength',0,1),('radius',0,1),('threshold',.5,10)):
        require(key not in glow or number(glow[key],a,b), f'bloom {key} must be in [{a}, {b}]')
    sun = group(s,'sun',('direction','color','intensity','reach','depth','map','sheets'),('direction',))
    if sun:
        require(vector(sun['direction']) and any(sun['direction']),'sun direction must point from the scene toward the sun')
        require('color' not in sun or color(sun['color']),'sun color must be #rrggbb')
        for key in ('intensity','reach','depth'):
            require(key not in sun or number(sun[key],0 if key=='intensity' else 1e-6,1e6),'Invalid sun '+key)
        require('reach' not in sun or cam,'sun reach follows an embedded camera. Set camera too')
        require(not {'depth','sheets'} & sun.keys() or 'reach' in sun,'sun depth and sheets need reach')
        require(sun.get('map',2048) in (1024,2048,4096,8192),'sun map must be 1024, 2048, 4096 or 8192')
        require('sheets' not in sun or named(sun['sheets']),'sun sheets must name parts')
    f = group(s,'framing',('subject','exclude','center','margin','limit','smooth','widen','occlusion'))
    for key in ('subject','exclude'):
        require(key not in f or named(f[key]),f'framing {key} must name one or more parts')
    for key,b in (('margin',.45),('limit',90),('smooth',10),('widen',60)):
        require(f.get(key) is None or number(f[key],0,b) and cam,f'framing {key} must be in [0, {b}] with an embedded camera')
    require(type(f.get('center',False)) is bool and not (cam and f.get('center')),
            'framing center is true or false, and only for the automatic camera')
    require(type(f.get('occlusion',False)) is bool and not (f.get('occlusion') and 'subject' not in f),
            'framing occlusion is true or false, and needs a subject')
    film = [k for k in ('clip','fog','bloom','sun') if s[k] is not None]+['framing margin']*(f.get('margin') is not None)
    require(not s['samples'] or not film,', '.join(film)+' need raster. Set samples to 0')
    require(s['transparent']=='off' or s['fog'] is s['bloom'] is None,'A transparent PNG cannot hold fog or bloom')

def validate(s):
    require(s.keys() == DEFAULT.keys(), 'Unknown shot keys: '+', '.join(s.keys()-DEFAULT.keys()))
    require(vector(s['size'],2,96,4096) and all(type(n) is int for n in s['size']), 'Invalid size')
    for k,a,b in [('fov',15,100), ('elevation',-89.95,89.95), ('azimuth',-3600,3600),
                  ('fill',.05,1), ('hdriRotation',-3600,3600), ('exposure',.001,100),
                  ('environment',0,100), ('key',0,100), ('reflection',0,1), ('roughness',0,1),
                  ('shadow',0,1), ('ao',0,1)]:
        require(number(s[k],a,b), f'{k} must be in [{a}, {b}]')
    require(vector(s['rotation'],3,-3600,3600) and vector(s['offset']), 'Invalid rotation or offset')
    require(s['distance'] is None or number(s['distance'],.01,1000), 'Invalid camera distance')
    require(color(s['background']), 'Background must be #rrggbb')
    require(s['glass'] in ('openpbr','strict') and s['tone'] in ('aces','agx','neutral'), 'Invalid glass or tone')
    for k in ['showHDR','reflectHDR']:
        require(type(s[k]) is bool, k+' must be a boolean')
    n = s['samples']
    require(type(n) is int and (n==0 or 4<=n<=65536), 'Use 0 for raster or at least 4 samples for path tracing')
    require(s['ground'] in ['off','catcher','only','lit'], 'Invalid ground mode')
    require(s['ground']!='lit' or n, 'Lit floor requires path tracing')
    require(s['transparent'] in ('off','subject','ground'), 'transparent must be off, subject or ground')
    require(s['transparent']=='off' or not n, 'Transparent PNGs require raster. Set samples to 0')
    require(isinstance(s['lights'],list), 'lights must be an array')
    for light in s['lights']:
        require(isinstance(light,dict) and light.keys() <= {'type','position','color','intensity','size'},
                'Invalid light keys')
        kind = light.get('type')
        require(kind in ['area','spot','point','directional'] and vector(light.get('position'))
                and any(light['position']) and color(light.get('color'))
                and number(light.get('intensity'),0,1e6), 'Invalid light definition')
        require(vector(light.get('size'),2,.001,100) if kind=='area' else 'size' not in light,
                'Only area lights take a required [width,height]')
    validate_film(s)

def inspect_model(path):
    with path.open('rb') as f:
        header = f.read(20)
        require(len(header)==20, 'Truncated GLB')
        magic,version,total,size,kind = struct.unpack('<4sIII4s', header)
        require(magic==b'glTF' and version==2 and total==path.stat().st_size and kind==b'JSON'
                and size<=total-20, 'Expected a valid GLB 2.0 file')
        doc = json.loads(f.read(size))
    for entry in doc.get('images',[])+doc.get('buffers',[]):
        require(entry.get('uri','data:').lower().startswith('data:'), 'Please embed all buffers and images in the GLB')
    return doc['asset'].get('generator','unspecified')

def browser_path(runtime, explicit):
    if explicit:
        return str(explicit.resolve())
    if (runtime/'node_modules/@sparticuz/chromium').is_dir():
        temp = runtime/'shell'
        temp.mkdir(exist_ok=True,mode=0o700)
        js = "import chromium from '@sparticuz/chromium';console.log(await chromium.executablePath());"
        return subprocess.check_output(['node','--input-type=module','-e',js],cwd=runtime,
                env={**os.environ,'TMPDIR':str(temp)},text=True).strip()
    return None

@contextmanager
def serve(files):
    """Offer a few files to this computer's browser, under an address that no other page can guess.

    Passing a large model through Playwright instead makes several copies of it in memory.
    """
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path,mime = files.get(self.path.split('?')[0].removeprefix(root),(None,None))
            if not path:
                return self.send_error(404)
            self.send_response(200)
            self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(path.stat().st_size))
            self.end_headers()
            with path.open('rb') as f:
                shutil.copyfileobj(f,self.wfile,1024*1024)
        def log_message(self, *_):
            pass
    root = f'/{secrets.token_hex(16)}/'
    server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        yield f'http://127.0.0.1:{server.server_port}{root}'
    finally:
        server.shutdown()
        server.server_close()

def load(page, runtime, model, hdr, errors):
    # Intercept all page requests. The app's two startup URLs are local file slots.
    # Only the pinned code, local resources and these exact assets are visible.
    slot, generic = environment_slot(runtime, hdr)
    assets = {
        APP:(verified(runtime,APP),'text/html; charset=utf-8'),
        DEMO:(model,'model/gltf-binary'),
        slot:(hdr,'application/octet-stream'),
    }
    with serve(assets) as base:
        open_viewer(page,runtime,base,{base+name for name in assets},errors, slot if generic else None)

def open_viewer(page, runtime, base, allowed, errors, environment=None):
    modules = runtime/'node_modules'
    prefixes = {}
    for package,version in PACKAGES.items():
        folder = (modules/package).resolve()
        meta = json.loads((folder/'package.json').read_text())
        require(meta['version']==version,'Unexpected package version: '+package)
        prefixes[CDN+package+'@'+version+'/'] = folder
    def intercept(route):
        url = route.request.url
        if url.split('?')[0] in allowed:
            return route.continue_()
        for prefix,folder in prefixes.items():
            if not url.startswith(prefix):
                continue
            file = (folder/urlsplit(url[len(prefix):]).path).resolve()
            if file.is_relative_to(folder) and file.is_file() and file.suffix in ('.js','.wasm'):
                mime = 'application/wasm' if file.suffix=='.wasm' else 'application/javascript'
                return route.fulfill(path=file,content_type=mime,headers={'Access-Control-Allow-Origin':'*'})
        if not url.endswith('/favicon.ico'):
            errors.append('Unresolved request: '+url.split('?')[0][:160])
        return route.abort()
    page.context.route('**/*',intercept)
    page.on('pageerror',lambda exc:errors.append(str(exc)[:500]))
    def log(msg):
        if msg.type=='error' or msg.text.startswith(('Default model not loaded','Screenshot failed','THREE.GLTFLoader: Couldn')):
            errors.append(msg.text[:600])
    page.on('console',log)
    page.add_init_script("localStorage.setItem('gltfViewer.autoDrop','false')")
    page.goto(base+APP+'?mobile=0'+('&environment='+environment if environment else ''),wait_until='domcontentloaded')
    page.wait_for_function('() => window.viewer?.models.length===1 && !!viewer.env.equirect')

# captureFrame submits the canvas synchronously. Read the sample count before
# asynchronous PNG encoding can add more path samples.
# direct.js adds aim() and measure() when a shot needs them. Both must share the draw's task,
# because the viewer's own loop puts its camera and key light back before the next one.
CAPTURE = """async () => {
  const v = viewer, p = v.pt, sent = window.sentAt ??= [];
  // Chromium silently drops an eleventh download within one second.
  const wait = sent.length < 10 ? 0 : sent.shift() + 1050 - performance.now();
  if (wait > 0) await new Promise(resolve => setTimeout(resolve, wait));
  window.aim?.();
  const capture = v.saveScreenshot();
  const samples = p.enabled ? p.tracer.samples : 0;
  const subject = window.measure?.();
  window.rest?.();
  const camera = await capture;
  sent.push(performance.now());
  if (!camera) throw Error('No screenshot returned by viewer');
  return {camera, samples, subject, lost: v.renderer.getContext().isContextLost()};
}"""
READY = """n => {
  const p = viewer.pt;
  return p.enabled && !p.loading && !p.sceneDirty && !p.cameraDirty &&
    !p.tracer.isCompiling && p.tracer.samples >= n;
}"""

def setup(s):
    """Return the settings direct.js needs. A cutout has no backdrop, and a lone subject no ground."""
    if s['transparent']=='off':
        return s
    return {**s,'showHDR':False,'ground':'off' if s['transparent']=='subject' else s['ground']}

VIEW = """([ground,hdr]) => {
  viewer.ground.enabled = ground;
  viewer.applyGround();
  viewer.applyHDRI(hdr);
}"""

def capture(page, s, path, solid=None):
    """Save one PNG through the viewer and return its camera and sample count.

    solid also saves the normal opaque view of a transparent shot.
    """
    def save(target):
        with page.expect_download() as event:
            result = page.evaluate(CAPTURE)
        event.value.save_as(target)
        return result
    if s['transparent']=='off':
        return save(path)
    if solid:
        page.evaluate("c => viewer.setBackgroundColor(c,{save:false,quiet:true})",s['background'])
        save(solid)
        cut = setup(s)
        page.evaluate(VIEW,[cut['ground']!='off',False])
    # The viewer's canvas is opaque. Whatever differs between a black and a white
    # background shows through, which recovers soft shadows, reflections and edges.
    plates, subject = [], None
    with tempfile.TemporaryDirectory() as td:
        for name in ('#000000','#ffffff'):
            page.evaluate("c => viewer.setBackgroundColor(c,{save:false,quiet:true})",name)
            plate = Path(td)/(name[1:]+'.png')
            result = save(plate)
            # White would shine through clear parts and read as blown highlights.
            subject = result['subject'] = subject or result['subject']
            with Image.open(plate) as im:
                plates.append(im.convert('RGB'))
    black,white = plates
    # Tinted glass passes each channel differently, but a PNG has one alpha. The least
    # clear channel sets it, which keeps the tint and matches the white plate exactly.
    r,g,b = ImageChops.subtract(white,black).split()
    clear = ImageChops.darker(ImageChops.darker(r,g),b)
    # White minus the clear part is color times alpha, so convert from premultiplied.
    color = ImageChops.subtract(white,Image.merge('RGB',(clear,)*3))
    Image.merge('RGBa',(*color.split(),ImageChops.invert(clear))).convert('RGBA').save(path)
    result['camera']['look']['color'] = s['background']
    return result

@contextmanager
def studio(args, s, model, hdr, motion=None, parts=None, aim=None):
    """Open a browser with the model placed, lit and framed. Yield the page, its facts and its errors."""
    runtime = args.runtime.resolve()
    errors = []
    shell = browser_path(runtime,args.browser)
    flags = ['--disable-dev-shm-usage']
    if args.software or (shell and not args.browser):
        flags += ['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=shell, args=flags)
        try:
            w,h = s['size']
            page = b.new_page(viewport={'width':w,'height':h},device_scale_factor=1,
                              accept_downloads=True,service_workers='block')
            page.set_default_timeout(args.timeout*1000)
            load(page,runtime,model,hdr,errors)
            require(not errors,'Viewer failed to load')
            require(not motion or motion['kind']!='clips' or page.evaluate('() => !!viewer.models[0].mixer'),
                    'The viewer found no playable clip')
            try:
                stats = page.evaluate(Path(__file__).with_name('direct.js').read_text(encoding='utf-8'),
                                      dict(s=s,modelName=model.name,hdrName=hdr.name,motion=motion,parts=parts or {},aim=aim))
            except PlaywrightError as exc:
                # An error that direct.js raised itself would come back every time.
                message = str(exc).split(': Error: ')
                raise (Rejected(message[1].split('\n')[0]) if len(message)>1 else exc) from exc
            stats['chromium'] = b.version
            yield page,stats,errors
        except Rejected:
            raise
        except (PlaywrightError,ValueError) as exc:
            raise ValueError(str(exc)+' '+' | '.join(errors[:4])) from exc
        finally:
            b.close()

def run(args, s, model, hdr, tmp):
    parts,aim,framed = plan(s,model)
    aim = aim and dict(turn=aim['turn'][0],fov=aim['fov'])
    with studio(args,setup(s),model,hdr,parts=parts,aim=aim) as (page,stats,errors):
        if s['samples']:
            page.wait_for_function(READY,arg=s['samples'])
        result = capture(page,s,tmp)
        require(not errors and not result['lost'],'Rendering failed')
        require(result['samples']>=s['samples'], 'Requested samples were not reached')
        stats['samples'] = result['samples']
        if result['subject']:
            stats['subject'] = result['subject']
        if framed:
            stats['framing'] = {**framed,'turn_deg':aim['turn'] if aim else [0,0]}
        camera = result['camera']
        for key in ('id','name'):
            camera.pop(key,None)
        return camera,stats

def plan(s, model, *timeline):
    """Resolve part names and aim an embedded camera. Plain product shots skip this and need no NumPy."""
    if not (s['camera'] or s['framing'] or s['sun']):
        return {},None,None
    try:
        import framing
    except ImportError:
        raise ValueError('Embedded cameras and framing need NumPy: python3 -m pip install numpy') from None
    return framing.plan(s,model,*timeline)

def read_replay(args, revision, model, hdr):
    if not args.replay:
        return {}
    prior = json.loads(args.replay.read_text(encoding='utf-8'))
    require(record_revision(prior) == revision,
            'Viewer mismatch. Run prepare.py in a new folder with --replay and this JSON, then use that runtime.')
    require(prior['model']['sha256']==digest(model),'Replay requires the same GLB')
    require(args.hdr or prior['hdr']['sha256']==digest(hdr),'Specify --hdr for the previous HDR or its replacement')
    return prior

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runtime',required=True,type=Path)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument('--model',type=Path,help='Self-contained GLB')
    src.add_argument('--demo',action='store_true')
    p.add_argument('--hdr',type=Path,help='Local Radiance HDR or OpenEXR. Default is the verified 2K studio.')
    p.add_argument('--output',type=Path,required=True,help='New PNG. A matching .json is also created.')
    p.add_argument('--shot',default='{}',help='JSON object of shot parameters or path to one')
    p.add_argument('--replay',type=Path,help='Prior shot record. Apply --shot on top of it.')
    p.add_argument('--browser',type=Path,help='Trusted Chromium executable, overriding runtime or Playwright')
    p.add_argument('--software',action='store_true',help='Use SwiftShader')
    p.add_argument('--timeout',type=int,default=180,help='Seconds per browser wait')
    args = p.parse_args()
    model = args.model or verified(args.runtime,DEMO)
    hdr = args.hdr or studio_path(args.runtime)
    require(hdr.suffix.lower() in ('.hdr','.exr') and hdr.is_file(),'Supply a Radiance HDR or OpenEXR file')
    generator = inspect_model(model)
    output = args.output
    record = output.with_suffix('.json')
    require(output.suffix.lower()=='.png' and not output.exists() and not record.exists(),'Choose an unused PNG and JSON basename')
    require(args.timeout>0,'Timeout must be positive')
    s = DEFAULT.copy()
    revision = viewer_revision(args.runtime)
    prior = read_replay(args, revision, model, hdr)
    if prior:
        s.update(prior['settings'])
    s.update(read_json(args.shot))
    validate(s)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as td:
        tmp = Path(td)/'capture.png'
        camera,stats = run(args,s,model,hdr,tmp)
        with Image.open(tmp) as im:
            require(im.format=='PNG' and list(im.size)==s['size'],'Unexpected screenshot format or dimensions')
            require(any(a!=b for a,b in im.getextrema()),'Uniform image. Check lighting, material and framing.')
        data = dict(schema=SCHEMA,viewer=revision,skillVersion=SKILL_VERSION,settings=s,camera=camera,observed=stats,
                    model=dict(name=model.name,sha256=digest(model),generator=generator),
                    hdr=dict(name=hdr.name,sha256=digest(hdr)),png=dict(name=output.name,sha256=digest(tmp)))
        serialized = json.dumps(data,indent=2,allow_nan=False)+'\n'
        with output.open('xb') as f:
            f.write(tmp.read_bytes())
        with record.open('x',encoding='utf-8') as f:
            f.write(serialized)
    print(json.dumps(dict(png=str(output),shot=str(record),size=s['size'],meshes=stats['meshes'],
                     clipped=stats['clipped'],samples=stats['samples'])))

if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,PlaywrightError,subprocess.CalledProcessError,KeyError,TypeError,AttributeError) as exc:
        sys.exit(f'Export Viewer: {exc}')
