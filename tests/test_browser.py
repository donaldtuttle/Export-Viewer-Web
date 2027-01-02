"""Render for real. Set EXPORT_VIEWER_RUNTIME to a folder from prepare.py --demo to run these tests.

EXPORT_VIEWER_BROWSER can name a Chromium executable. Software graphics are used.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT/'skills/export-viewer/scripts'
sys.path[:0] = [str(SCRIPTS),str(ROOT/'tests')]
from prepare import digest
from samples import Maker, passing, tone

RUNTIME, BROWSER = os.environ.get('EXPORT_VIEWER_RUNTIME'), os.environ.get('EXPORT_VIEWER_BROWSER')
SMALL = dict(size=[320,180])

@unittest.skipUnless(RUNTIME,'set EXPORT_VIEWER_RUNTIME to render')
class BrowserTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_script(self, script, *extra, shot=None, ok=True):
        command = [sys.executable,'-B',str(SCRIPTS/script),'--runtime',RUNTIME,'--software',*map(str,extra)]
        command += ['--browser',BROWSER] if BROWSER else []
        command += ['--shot',json.dumps({**SMALL,**(shot or {})})] if script!='produce.py' else []
        done = subprocess.run(command,capture_output=True,text=True,timeout=900)
        self.assertEqual(done.returncode==0,ok,done.stderr[-600:])
        return json.loads(done.stdout) if ok else done.stderr

    def frames(self, folder):
        return {p.name:digest(p) for p in sorted(folder.glob('frame_*.png'))}

    def test_animated_model_plays(self):
        # Version 1.0.0 stopped here with "Failed to execute 'contains' on 'Node'".
        self.run_script('animate.py','--model',ROOT/'examples/locator_physics_drop.glb','--fps','2','--output',self.dir/'f',
                        shot=dict(tone='neutral'))
        self.assertEqual(len(set(self.frames(self.dir/'f').values())),5)

    def test_quick_frames_are_not_dropped(self):
        # Chromium drops an eleventh download within a second. Version 1.0.0 then waited until it timed out.
        m = Maker()
        m.box('Body')
        self.run_script('animate.py','--model',m.save(self.dir/'a.glb'),'--motion','turntable','--duration','1','--fps','40',
                        '--timeout','40','--output',self.dir/'f',shot=dict(size=[120,120],ground='off'))
        self.assertEqual(len(self.frames(self.dir/'f')),40)
        log = (self.dir/'f/frames.jsonl').read_text()
        self.assertEqual(log.count('"renderer"'),1)

    def test_embedded_camera_framing_workers_and_resume(self):
        model = passing(self.dir/'a.glb',2.6)
        shot = dict(camera='Chase',ground='off',framing=dict(subject='Craft',exclude='Flame'))
        job = ('--model',model,'--fps','8')
        result = self.run_script('animate.py',*job,'--output',self.dir/'f',shot=shot)
        self.assertGreater(result['framing']['before']['cropped_frames'],0)
        seen = {e['frame']:e['subject'] for e in map(json.loads,(self.dir/'f/frames.jsonl').read_text().splitlines()) if 'frame' in e}
        expected = json.loads((self.dir/'f/framing.json').read_text())['margins']
        near = [i for i in seen if min(expected[i])>-.45]
        self.assertTrue(any(min(expected[i])<0 for i in near))
        for i in near:   # pixels agree with geometry, also outside the frame
            self.assertLess(np.abs(np.subtract(seen[i]['margins'],expected[i])).max(),.01,i)
        fixed = {**shot,'framing':{**shot['framing'],'margin':.05}}
        result = self.run_script('animate.py',*job,'--output',self.dir/'g','--workers','2',shot=fixed)
        self.assertEqual(result['framing']['after']['cropped_frames'],0)
        whole = self.frames(self.dir/'g')
        # Damage a frame, lose another and cut the log short, then finish the job.
        (self.dir/'g/frame_0003.png').write_bytes(b'damaged')
        (self.dir/'g/frame_0005.png').unlink()
        with (self.dir/'g/frames.jsonl').open('a') as f:
            f.write('{"frame": 9, "sha2')
        self.run_script('animate.py',*job,'--output',self.dir/'g','--resume',shot=fixed)
        self.assertEqual(self.frames(self.dir/'g'),whole)
        message = self.run_script('animate.py',*job,'--output',self.dir/'g','--resume',shot=shot,ok=False)
        self.assertIn('different job. Changed: settings',message)
        self.assertIn('cameras are named',self.run_script('animate.py',*job,'--output',self.dir/'h',shot=dict(camera='Nose'),ok=False))

    def test_embedded_camera_cut_out_and_path_traced(self):
        model = passing(self.dir/'a.glb')
        shot = dict(camera='Chase',ground='off')
        self.run_script('render.py','--model',model,'--output',self.dir/'cut.png',shot={**shot,'transparent':'subject'})
        with Image.open(self.dir/'cut.png') as im:
            self.assertEqual((im.mode,im.getchannel('A').getextrema()),('RGBA',(0,255)))
        self.run_script('render.py','--model',model,'--output',self.dir/'soft.png',shot={**shot,'samples':16})
        self.run_script('render.py','--model',model,'--output',self.dir/'flat.png',shot=shot)
        masks = []
        for name in ('soft','flat'):   # both renderers look through the same camera
            with Image.open(self.dir/f'{name}.png') as im:
                a = np.asarray(im.convert('RGB')).astype(int)
            masks.append(np.abs(a-np.median(a[:12,:12],(0,1))).sum(2)>60)   # a patch, because path tracing is noisy
        both, either = (masks[0]&masks[1]).sum(), (masks[0]|masks[1]).sum()
        self.assertGreater(both/either,.85)

    @unittest.skipUnless(shutil.which('ffprobe'),'needs ffmpeg and ffprobe')
    def test_transparent_turntable_with_video_and_sound(self):
        m = Maker()
        m.box('Body',(1,.6,.4))
        m.box('Arm',(.4,.1,.1),(.7,.2,0))
        job = ('--model',m.save(self.dir/'a.glb'),'--motion','turntable','--duration','1','--fps','4','--output',self.dir/'f')
        tone(self.dir/'long.wav',3)
        shot = dict(size=[200,160],transparent='ground')
        result = self.run_script('animate.py',*job,'--video',self.dir/'one.mp4','--audio',self.dir/'long.wav','--loops','2',shot=shot)
        self.assertAlmostEqual(result['soundMinusPicture'],2,2)
        frames = self.frames(self.dir/'f')
        with Image.open(self.dir/'f/frame_0000.png') as im:
            low,high = im.getchannel('A').getextrema()
        self.assertEqual((low,high,len(set(frames.values()))),(0,255,4))
        # A later video needs the opaque view again. The transparent frames come out the same.
        self.run_script('animate.py',*job,'--resume','--video',self.dir/'two.mp4',shot=shot)
        self.assertEqual(self.frames(self.dir/'f'),frames)
        self.assertEqual(sorted(p.name for p in (self.dir/'f').iterdir() if p.is_dir()),[])
        out = subprocess.run(['ffprobe','-v','error','-show_entries','stream=codec_type,duration,nb_frames','-of','csv=p=0',
                              str(self.dir/'one.mp4')],capture_output=True,text=True).stdout.split()
        self.assertEqual([line.split(',')[0] for line in out],['video','audio'])
        self.assertEqual(out[0].split(',')[1:],['2.000000','8'])
        self.assertAlmostEqual(float(out[1].split(',')[1]),2,1)

    def test_sun_fog_and_bloom_change_the_picture(self):
        m = Maker()
        m.box('Floor',(30,.1,30),(0,-.05,0))
        m.box('Post',(.5,2,.5),(0,1,0))
        m.camera('Eye',50,translation=[0,2,8])
        model, look = m.save(self.dir/'a.glb'), dict(camera='Eye',ground='off')
        sun = dict(direction=[0,1,1],intensity=6,reach=12)
        shots = dict(plain=look,sun={**look,'sun':sun},other={**look,'sun':{**sun,'direction':[0,1,-1]}},
                     fog={**look,'fog':dict(color='#8899aa',density=.1)},bloom={**look,'exposure':6,'bloom':dict(threshold=.5,strength=1)})
        made = {}
        for name,shot in shots.items():
            self.run_script('render.py','--model',model,'--output',self.dir/f'{name}.png',shot=shot)
            made[name] = digest(self.dir/f'{name}.png')
        self.assertEqual(len(set(made.values())),len(shots))

    def test_framing_centers_and_measures_products(self):
        m = Maker()
        m.box('Body',(1,2,1),(0,1,0))
        m.box('Arm',(2,.2,.2),(1.4,1.8,0))
        model = m.save(self.dir/'a.glb')
        facts = {}
        for name,framing in (('plain',{}),('center',dict(center=True)),('arm',dict(subject='Arm',center=True))):
            self.run_script('render.py','--model',model,'--output',self.dir/f'{name}.png',
                            shot=dict(size=[400,400],elevation=35,fov=60,framing=framing))
            facts[name] = json.loads((self.dir/f'{name}.json').read_text())['observed']['subject']['margins']
        # Measuring works the same while path tracing, and leaves the picture alone.
        for name,framing in (('traced',dict(center=True)),('unmeasured',None)):
            self.run_script('render.py','--model',model,'--output',self.dir/f'{name}.png',
                            shot=dict(size=[200,200],elevation=35,fov=60,samples=4,framing=framing))
        traced = json.loads((self.dir/'traced.json').read_text())
        self.assertLess(np.abs(np.subtract(traced['observed']['subject']['margins'],facts['center'])).max(),.012)
        self.assertGreater(traced['observed']['subject']['mean'],.05)
        off = lambda f: max(abs(f[0]-f[1]),abs(f[2]-f[3]))
        self.assertGreater(off(facts['plain']),.03)
        self.assertLess(off(facts['center']),.012)
        self.assertLess(off(facts['arm']),.012)
        self.assertGreater(min(facts['center']),.09)

    def test_hidden_subject_is_not_the_same_as_a_cropped_one(self):
        def build(*walls):
            m = Maker()
            m.box('Craft',(2,2,.2),(0,0,0))
            m.box('Flame',(3,3,.1),(0,0,1))
            m.camera('Chase',40,translation=[0,0,8])
            for name,size,at in walls:
                m.box(name,size,at)
            return m.save(self.dir/'a.glb')
        shot = dict(camera='Chase',ground='off',framing=dict(subject='Craft',exclude='Flame',occlusion=True))
        facts = {}
        # Half of it, none of it or all of it behind a wall. A part that was left out never hides it.
        for name,walls in (('half',[('Wall',(4,4,.1),(-2,0,2))]),('behind',[('Wall',(4,4,.1),(0,0,-2))]),('all',[('Wall',(4,4,.1),(0,0,2))])):
            self.run_script('render.py','--model',build(*walls),'--output',self.dir/f'{name}.png',shot=shot)
            facts[name] = json.loads((self.dir/f'{name}.json').read_text())['observed']['subject']
        for name,share in (('half',.5),('behind',0),('all',1)):
            self.assertAlmostEqual(facts[name]['occluded'],share,delta=.03)
            self.assertEqual(facts[name]['margins'],facts['half']['margins'])   # the edges cannot tell
        # Measuring it leaves the picture alone, and it is off unless asked for.
        plain = {**shot,'framing':dict(subject='Craft',exclude='Flame')}
        self.run_script('render.py','--model',self.dir/'a.glb','--output',self.dir/'plain.png',shot=plain)
        self.assertEqual(digest(self.dir/'plain.png'),digest(self.dir/'all.png'))
        self.assertNotIn('occluded',json.loads((self.dir/'plain.json').read_text())['observed']['subject'])
        # Beyond the far plane nothing is drawn, although the edges would be fine.
        cut = {**shot,'clip':[.1,5],'framing':dict(subject='Craft',margin=.05)}
        self.run_script('render.py','--model',build(('Post',(.1,.1,.1),(.5,.5,5))),'--output',self.dir/'cut.png',shot=cut)
        seen = json.loads((self.dir/'cut.json').read_text())['observed']
        self.assertIsNone(seen['subject']['margins'])
        self.assertEqual((seen['framing']['framed'],seen['framing']['fits'],seen['framing']['depth']['clipped_frames']),(True,False,1))

    def test_a_turn_in_both_directions_lands_where_it_was_planned(self):
        m = Maker()
        craft = m.node('Craft')
        m.box('Body',(.8,.6,.8),parent=craft)
        m.box('Ground',(60,.1,60),(0,-8,0))
        m.camera('Chase',40,translation=[0,0,8])
        k = np.linspace(0,2,41)
        m.move(craft,'translation',k,np.stack([6.2*np.cos(np.pi*k),3.4*np.cos(np.pi*k),0*k],1))
        result = self.run_script('animate.py','--model',m.save(self.dir/'a.glb'),'--fps','6','--workers','2','--output',self.dir/'f',
                                 shot=dict(camera='Chase',ground='off',framing=dict(subject='Craft',margin=.05,smooth=.5,limit=40)))
        report = result['framing']
        self.assertEqual((report['method'],report['fits'],report['after']['cropped_frames']),('both axes together',True,0))
        plan = json.loads((self.dir/'f/framing.json').read_text())
        self.assertGreater(np.abs(plan['turn_deg']).max(0).min(),2)
        for line in (self.dir/'f/frames.jsonl').read_text().splitlines():
            e = json.loads(line or '{}')
            if 'frame' in e:
                self.assertLess(np.abs(np.subtract(e['subject']['margins'],plan['margins'][e['frame']])).max(),.01)

    def test_film_is_repaired_and_approved(self):
        m = Maker()
        m.box('Body',(1,1.4,.6))
        m.save(self.dir/'box.glb')
        plan = dict(schema='artifexia-studio/1',naming='{camera}',products=dict(box=dict(file='box.glb',sha256=digest(self.dir/'box.glb'))),
                    cameras={'shot.front':dict(azimuth=30),'shot.side':dict(azimuth=100)},lighting=dict(day=dict(ground='off')),
                    outputs=dict(film=dict(size=[160,160],motion='turntable',fps=5,seconds=1,video=True)),shots=[{}],qc=dict(policy='cinematic'))
        (self.dir/'plan.json').write_text(json.dumps(plan))
        args, out = (self.dir/'plan.json','--output',self.dir/'out','--workers','1'), self.dir/'out'
        self.assertEqual((self.run_script('produce.py',*args)['rendered']),2)
        films = ('shot.front.mp4','shot.side.mp4')
        whole = {p.relative_to(out):digest(p) for p in (*out.glob('*/frame_*.png'),*(out/f for f in films))}
        self.assertEqual((len(whole),len(set(whole.values()))),(12,12))
        review = json.loads((out/'review.json').read_text())
        for q in review['questions']:
            q['verdict'] = 'pass'
        (self.dir/'yes.json').write_text(json.dumps(review))
        self.assertEqual(self.run_script('produce.py',*args,'--review',self.dir/'yes.json')['status'],'pass')
        (out/'shot.front/frame_0002.png').unlink()
        (out/films[1]).unlink()
        self.assertEqual(self.run_script('produce.py',*args,'--review',self.dir/'yes.json')['status'],'fail')
        times = {p:p.stat().st_mtime_ns for p in out.glob('*/frame_*.png')}
        self.assertEqual(self.run_script('produce.py',*args)['rendered'],2)
        self.assertEqual({p.relative_to(out):digest(p) for p in (*out.glob('*/frame_*.png'),*(out/f for f in films))},whole)
        self.assertEqual({p:p.stat().st_mtime_ns for p in times},times)   # the good frames were not drawn again
        self.assertEqual(self.run_script('produce.py',*args)['rendered'],0)
        self.assertEqual(self.run_script('produce.py',*args,'--review',self.dir/'yes.json')['status'],'pass')

    @unittest.skipUnless(shutil.which('ffprobe'),'needs ffmpeg and ffprobe')
    def test_corrected_clip_with_sound_is_repaired(self):
        passing(self.dir/'a.glb',2.6)
        tone(self.dir/'a.wav',2)
        entry = lambda name: dict(file=name,sha256=digest(self.dir/name))
        plan = dict(schema='artifexia-studio/1',naming='{camera}',products=dict(box=entry('a.glb')),lighting=dict(day=dict(ground='off')),
                    cameras=dict(chase=dict(camera='Chase',motion='clips',fps=4,framing=dict(subject='Craft',exclude='Flame'))),
                    outputs=dict(film=dict(size=[192,108],video=True,audio=entry('a.wav'))),shots=[{}],
                    qc=dict(policy='cinematic',limits=dict(margin=.05,jump=None)),corrections=dict(allow=['framing']))
        (self.dir/'plan.json').write_text(json.dumps(plan))
        args, out = (self.dir/'plan.json','--output',self.dir/'out','--workers','1'), self.dir/'out'
        result = self.run_script('produce.py',*args)
        self.assertEqual((result['rendered'],result['corrected']),(1,1),result)
        self.assertNotIn('fail',[f['status'] for f in result['findings']])
        whole = {p:digest(p) for p in (*out.glob('chase/frame_*.png'),out/'chase.mp4')}
        self.assertEqual(len(whole),9)
        (out/'chase/frame_0004.png').write_bytes(b'damaged')
        (out/'chase.mp4').unlink()
        times = {p:p.stat().st_mtime_ns for p in out.glob('chase/frame_*.png') if p.name!='frame_0004.png'}
        result = self.run_script('produce.py',*args)
        self.assertEqual((result['rendered'],result['corrected']),(1,1))
        self.assertEqual({p:digest(p) for p in whole},whole)
        self.assertEqual({p:p.stat().st_mtime_ns for p in times},times)
        self.assertEqual(self.run_script('produce.py',*args)['rendered'],0)

    def test_resume_never_mixes_two_cameras(self):   # finding 2
        m = Maker()
        m.box('Body',(1,.6,.4))
        job = ('--model',m.save(self.dir/'a.glb'),'--motion','turntable','--duration','1','--fps','4','--output',self.dir/'f')
        shot = dict(ground='off',azimuth=30)
        self.run_script('animate.py',*job,shot=shot)
        log, record, whole = self.dir/'f/frames.jsonl', (self.dir/'f/animation.json').read_bytes(), self.frames(self.dir/'f')
        lines = log.read_bytes().splitlines(True)
        for text,azimuth,reason in ((lines[1:],79,'which job'),(lines[1:],30,'which job'),([lines[0],b'{\n',*lines[2:]],30,'which browser')):
            log.write_bytes(b''.join(text))
            self.assertIn(reason,self.run_script('animate.py',*job,'--resume',shot={**shot,'azimuth':azimuth},ok=False))
            self.assertEqual(((self.dir/'f/animation.json').read_bytes(),self.frames(self.dir/'f')),(record,whole))

    def test_shape_keys_and_mirrored_cameras_land_where_planned(self):   # findings 7 and 15
        for kind in ('keys','mirrored'):
            m = Maker()
            node = m.box('Box',(.5,)*3,at=(0,0,-4) if kind=='keys' else (4,0,-4))
            m.camera('Lens',60,**(dict(scale=[-1,1,1]) if kind=='mirrored' else {}))
            if kind=='keys':
                mesh = m.doc['meshes'][0]
                mesh['weights'], mesh['primitives'][0]['targets'] = [0.],[dict(POSITION=m.array(np.tile([4.,0.,0.],(36,1)),'VEC3',True))]
                m.doc['animations'] = [dict(name='Slide',channels=[dict(sampler=0,target=dict(node=node,path='weights'))],
                                            samplers=[dict(input=m.array([0.,.5,1.],'SCALAR',True),output=m.array([0.,1.,0.],'SCALAR'))])]
            model = m.save(self.dir/f'{kind}.glb')
            shot = dict(size=[256,256],camera='Lens',ground='off',framing=dict(subject='Box',margin=.05,smooth=0,limit=30))
            if kind=='keys':
                self.run_script('animate.py','--model',model,'--fps','2','--output',self.dir/'k',shot=shot)
                seen = [e['subject'] for e in map(json.loads,(self.dir/'k/frames.jsonl').read_text().splitlines()) if e.get('frame')==1][0]
            else:
                self.run_script('render.py','--model',model,'--output',self.dir/'m.png',shot=shot)
                seen = json.loads((self.dir/'m.json').read_text())['observed']['subject']
            self.assertLess(abs(min(seen['margins'])-.05),.008,kind)
            self.assertGreater(seen['area'],.01,kind)

    def test_faces_that_point_away_hide_nothing(self):   # finding 19
        seen, pictures = {}, {}
        for name,at,turn in (('clear',None,0),('facing',0,0),('half',.5,0),('away',0,1)):
            m = Maker()
            m.box('Box',(1,1,1),at=(0,0,-5))
            m.camera('Lens',40)
            if at is not None:   # one single-sided sheet in front of the box
                corners = np.array([[x+at*2.4,y,-3.] for x,y in ((-1.2,-1.2),(1.2,-1.2),(1.2,1.2),(-1.2,1.2))])
                m.doc['materials'].append(dict(name='Sheet',pbrMetallicRoughness=dict(baseColorFactor=[.1,.4,.8,1])))
                order = np.array([0,1,2,0,2,3],np.uint32)
                part = dict(attributes=dict(POSITION=m.array(corners,'VEC3',True),NORMAL=m.array(np.tile([0.,0.,1.],(4,1)),'VEC3')),
                            indices=m.array(order[::-1].copy() if turn else order,'SCALAR'),material=len(m.doc['materials'])-1)
                m.doc['meshes'].append(dict(name='Sheet',primitives=[part]))
                m.node('Sheet',mesh=len(m.doc['meshes'])-1)
            self.run_script('render.py','--model',m.save(self.dir/f'{name}.glb'),'--output',self.dir/f'{name}.png',
                            shot=dict(size=[256,256],camera='Lens',ground='off',framing=dict(subject='Box',occlusion=True)))
            seen[name] = json.loads((self.dir/f'{name}.json').read_text())['observed']['subject']['occluded']
            pictures[name] = np.asarray(Image.open(self.dir/f'{name}.png').convert('RGB')).astype(int)
        self.assertEqual((seen['clear'],seen['away'],seen['facing']),(0,0,1))
        self.assertTrue(.3<seen['half']<.7,seen)
        unlike = lambda name: np.abs(pictures['clear']-pictures[name]).mean()
        self.assertLess(unlike('away'),unlike('facing')/20)   # only its shadow can be seen from here

    def test_production_from_file_to_report(self):
        for name,color in (('red',(.7,.05,.05)),('blue',(.05,.1,.7))):
            m = Maker()
            m.box('Body',(1,1.4,.6),color=color)
            m.save(self.dir/f'{name}.glb')
        shutil.copy(self.dir/'red.glb',self.dir/'same.glb')
        entry = lambda name: dict(file=f'{name}.glb',sha256=digest(self.dir/f'{name}.glb'))
        plan = dict(schema='artifexia-studio/1',products=dict(box=dict(**entry('red'),variants={k:entry(k) for k in ('red','blue','same')})),
                    cameras=dict(hero=dict(fill=1)),lighting=dict(day={}),outputs=dict(proof=dict(size=[200,200])),shots=[{}],
                    corrections=dict(allow=['framing'],retries=2))
        (self.dir/'plan.json').write_text(json.dumps(plan))
        args = (self.dir/'plan.json','--output',self.dir/'out','--workers','2')
        result = self.run_script('produce.py',*args)
        self.assertEqual((result['rendered'],result['corrected'],result['status']),(3,3,'fail'))
        found = {f['check']:f['where'] for f in result['findings']}
        self.assertEqual(list(found),['variants'])   # framing was corrected, the useless variant was found
        self.assertIn('red = same',found['variants'][0])
        self.assertEqual(self.run_script('produce.py',*args)['rendered'],0)

if __name__=='__main__':
    unittest.main()
