"""The merge blockers of the RC3 review with real pictures. Set EXPORT_VIEWER_RUNTIME as for test_browser.py.

Each test holds its valid counterpart. On RC3 the faulty half fails.
"""
import json
import shutil
import subprocess
import sys
import unittest

import numpy as np
from PIL import Image, ImageDraw

import test_browser
from test_browser import RUNTIME, SCRIPTS
from prepare import digest
from samples import Maker

def blue(pixels):
    """Count the pixels of the blue insert."""
    p = np.asarray(pixels,float)
    return int((p[...,2]-p[...,0]>35).sum())

@unittest.skipUnless(RUNTIME,'set EXPORT_VIEWER_RUNTIME to render')
class RenderTests(test_browser.BrowserTests):
    def plan(self, model, cameras, name='job', policy='cinematic', **output):
        path = self.dir/f'{name}.json'
        path.write_text(json.dumps(dict(schema='artifexia-studio/1',name='Test',naming='{camera}',products=dict(part=dict(file=model.name,sha256=digest(model))),
            cameras=cameras,lighting=dict(day={}),outputs=dict(proof=output or dict(size=[192,192])),shots=[{}],qc=dict(policy=policy))))
        return path

    def produce(self, path, *extra, out='out'):
        return self.run_script('produce.py',path,'--output',self.dir/out,'--workers','1',*extra)

    def approve(self, out='out'):
        """Answer the form on offer with yes. This tests what the program lets through, not the pictures."""
        form = json.loads((self.dir/out/'review.json').read_text())
        for q in form['questions']:
            q.update(verdict='pass',note='Synthetic answer')
        path = self.dir/f'{out}-yes.json'
        path.write_text(json.dumps(form))
        return '--review',path

    def check(self, picture, model, *extra):
        done = subprocess.run([sys.executable,'-B',str(SCRIPTS/'qc.py'),str(picture),'--model',str(model),'--policy','cinematic','--output',
                               str(self.dir/f'check-{picture.parent.name}-{picture.name}'),*map(str,extra)],capture_output=True,text=True)
        self.assertEqual(done.returncode,0,done.stderr)
        return json.loads(done.stdout)

    def display(self, far, moving=False):
        """Four rims around a blue insert. The insert reaches 4.325 m, in a film only at the end of its one-second clip."""
        m = Maker()
        m.camera('Lens',60,near=.05,far=far)
        base = m.node('Display')
        for k,(x,y,w,h) in enumerate([(0,.88,2,.24),(0,-.88,2,.24),(.88,0,.24,1.52),(-.88,0,.24,1.52)]):
            m.box(f'Rim{k}',(w,h,.15),(x,y,-3),base,(.6,.28,.04))
        insert = m.box('Insert',(.9,.9,.15),(0,0,0) if moving else (0,0,-4.25),base,(.01,.2,.7))
        if moving:
            m.move(insert,'translation',[0,1],[[0,0,-2.9],[0,0,-4.25]])
        film = dict(motion='clips',seconds=1,fps=4,includeEnd=True,video=True) if moving else {}
        return m.save(self.dir/f'display-{far}.glb'),dict(view=dict(camera='Lens',clip=[.05,far],ground='off',framing=dict(subject='Display',margin=.04),**film))

    def test_b1_sheets_follow_the_selection(self):
        m = Maker()
        m.box('Body',(1,.6,.4))
        path = self.plan(m.save(self.dir/'a.glb'),dict(top=dict(azimuth=72,elevation=78,background='#7F4A13'),hero=dict(azimuth=10,elevation=10)))
        page = self.dir/'out/sheet.jpg'
        self.produce(path,'--only','top')
        top, saved = digest(page), self.approve()
        kept = self.dir/'top.json'
        shutil.copy(saved[1],kept)
        self.produce(path,'--only','hero')
        hero = digest(page)
        for only in (('--only','top'),()):
            answers = '--review',kept
            for _ in range(3):
                result = self.produce(path,*only,*answers)
                self.assertEqual(digest(page),hero)
                self.assertFalse(result['approval']['accepted'],'passed on a sheet that shows only hero')
                answers = self.approve()
        self.assertEqual(self.produce(path)['rendered'],0)
        with Image.open(page) as im:
            self.assertEqual(im.width,630)   # two pictures wide
        self.assertEqual(self.produce(path,*self.approve())['status'],'pass')
        self.assertEqual(self.produce(path,'--only','top')['rendered'],0)
        self.assertEqual(digest(page),top)
        self.assertEqual(self.produce(path,'--only','top','--review',kept)['status'],'pass')

    def test_b2_marked_up_copies_stay(self):
        m = Maker()
        m.box('Body',(1,.6,.4))
        path = self.plan(m.save(self.dir/'a.glb'),dict(front={}))
        self.produce(path)
        kept = {}
        for name in ('sheet.jpg','sheet-2.jpg','sheet-copy.jpg'):
            if name!='sheet.jpg':
                with Image.open(self.dir/'out/sheet.jpg') as im:
                    ImageDraw.Draw(im).text((20,60),f'Retouch this edge: {name}',fill='#ab2800')
                    im.save(self.dir/'out'/name)
            kept[name] = digest(self.dir/'out'/name)
        self.assertEqual(self.produce(path)['rendered'],0)
        self.assertEqual({p.name:digest(p) for p in (self.dir/'out').glob('sheet*')},kept)

    def test_b3_still_behind_the_far_plane(self):
        for far,cut in ((4.,True),(4.6,False)):
            with self.subTest(far):
                model,cameras = self.display(far)
                out = f'out-{far}'
                path = self.plan(model,cameras,f'job-{far}')
                first = self.produce(path,out=out)
                picture = self.dir/out/'view.png'
                self.assertEqual(blue(Image.open(picture).convert('RGB'))==0,cut)
                self.assertEqual([(f['check'],f['status']) for f in first['findings']],[('far plane','fail')]*cut)
                self.assertEqual(self.produce(path,*self.approve(out),out=out)['status'],'fail' if cut else 'pass')
                self.assertEqual(self.check(picture,model)['status'],'fail' if cut else 'review')

    def test_b4_film_that_loses_a_part_on_its_last_frame(self):
        for far,cut in ((4.,[4]),(4.6,[]),(3.7,[3,4])):
            with self.subTest(far):
                model,cameras = self.display(far,moving=True)
                out = f'out-{far}'
                path = self.plan(model,cameras,f'job-{far}')
                first = self.produce(path,out=out)
                folder, movie = self.dir/out/'view', self.dir/out/'view.mp4'
                frames = [np.asarray(Image.open(p).convert('RGB')) for p in sorted(folder.glob('frame_*.png'))]
                raw = subprocess.run(['ffmpeg','-v','error','-i',str(movie),'-f','rawvideo','-pix_fmt','rgb24','-'],capture_output=True,check=True).stdout
                for source in (frames,np.frombuffer(raw,np.uint8).reshape(-1,192,192,3)):
                    self.assertEqual([i for i,f in enumerate(source) if not blue(f)],cut)
                    self.assertEqual(len(source),5)
                found = [f['check'] for f in first['findings'] if f['status']=='fail']
                self.assertEqual(found,['far plane']*bool(cut))
                self.assertEqual(self.produce(path,*self.approve(out),out=out)['status'],'fail' if cut else 'pass')
                self.assertEqual(self.check(folder,model,'--video',movie)['status'],'fail' if cut else 'review')
                report = json.loads((self.dir/f'check-{out}-view/report.json').read_text())
                self.assertEqual([f['where'] for f in report['findings'] if f['check']=='far plane'],[cut]*bool(cut))

    def test_b5_floating_cap_with_shape_keys(self):
        for kind,cap,keys in (('rigid',1.,False),('animated',1.,True),('seated',.75,True)):
            with self.subTest(kind):
                m = Maker()
                i = m.box('Cap',(.35,.5,.35),(0,cap,0),color=(.08,.42,.62))
                m.box('Body',(.47,1,.47),color=(.12,.24,.34))
                if keys:
                    m.doc['meshes'][0]['weights'] = [0.]
                    m.doc['meshes'][0]['primitives'][0]['targets'] = [dict(POSITION=m.array(np.tile([0.,.075,0.],(36,1)),'VEC3',True))]
                    m.doc['animations'] = [dict(name='Lift',channels=[dict(sampler=0,target=dict(node=i,path='weights'))],
                        samplers=[dict(input=m.array([0.,1.],'SCALAR',True),output=m.array([0.,1.],'SCALAR'))])]
                path = self.plan(m.save(self.dir/f'{kind}.glb'),dict(front=dict(azimuth=45,elevation=6,framing=dict(center=True))),kind,'catalog',size=[240,320])
                first = self.produce(path,out=kind)
                strip = np.asarray(Image.open(self.dir/kind/'front.png').convert('RGB'),int)[:,100:140]
                rows = np.flatnonzero((strip[...,2]-strip[...,0]>25).any(1))
                self.assertEqual(np.diff(rows).max()>20,kind!='seated')   # the gap is there to see
                self.assertEqual([f['check'] for f in first['findings']],['floating']*(kind!='seated'))
                self.assertEqual(self.produce(path,*self.approve(kind),out=kind)['status'],'pass' if kind=='seated' else 'fail')

for name in [n for n in dir(test_browser.BrowserTests) if n.startswith('test_')]:
    setattr(RenderTests,name,None)   # they run in test_browser.py

if __name__=='__main__':
    unittest.main()
