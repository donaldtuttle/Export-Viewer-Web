"""One test or more for each finding of the RC2 review that needs no browser. The number in each name is the finding's.

Findings 2, 7 and 19 are also rendered for real in test_browser.py. Finding 20 is tested in ArtIfexia3D too.
"""
import contextlib
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'skills/export-viewer/scripts'),str(ROOT/'tests')]
import animate
import framing
import produce
import qc
from glb import Glb
from jobs import loops, read_log, strict
from prepare import digest
from render import DEFAULT
from samples import Maker, picture
import test_delivery
from test_delivery import FINE

class Deliveries(test_delivery.DeliveryTests):
    """Uses the stand-in renderer of test_delivery.py, without repeating its tests."""

    def change(self, path, **values):
        path.write_text(json.dumps({**json.loads(path.read_text()),**values}))
        return path

    def sheet_of(self, folder):
        """Return the checksum of a sheet drawn from nothing but the frames in this folder."""
        frames = sorted(folder.glob('frame_*.png'))
        return digest(qc.sheet([(p,f'{i} · {i/8:.2f} s','review' if self.marked else 'pass') for i,p in enumerate(frames)],
                               self.dir/'fresh.jpg',f'{self.name} · cinematic')[0])

    def test_01_sheet_shows_the_delivered_attempt(self):
        self.facts, self.marked, self.name = (lambda s: {**FINE,'blown':.1}), True, 'turn'   # no exposure helps
        path = self.plan(corrections=dict(allow=['exposure'],retries=1))
        drawn,result = self.run_it(path)
        self.assertEqual((len(drawn),result['corrected']),(18,0))
        sheet, aside = self.out/'turn-sheet.jpg', next(p for p in (self.out/'rejected').iterdir() if p.is_dir())
        self.assertEqual(digest(sheet),self.sheet_of(self.out/'turn'))
        self.assertNotEqual(digest(sheet),self.sheet_of(aside))

    def test_01_damaged_or_foreign_sheets_stop_an_approval(self):
        path = self.plan()
        self.run_it(path)
        answers,_ = self.answered()
        for name in ('turn-sheet.jpg','sheet.jpg'):
            good = (self.out/name).read_bytes()
            other = io.BytesIO()
            Image.new('RGB',(20,20),(180,10,0)).save(other,'JPEG')
            for bad in (b'broken',other.getvalue(),None):
                with self.subTest(name,bad=bad and len(bad)):
                    (self.out/name).unlink() if bad is None else (self.out/name).write_bytes(bad)
                    _,result = self.run_it(path,'--review',answers)
                    self.assertEqual((result['status'],result['approval']['accepted']),('review',False))
                    self.assertIn('Contact sheets',result['approval']['problems'][0])
                    self.assertEqual(self.run_it(path)[0],[])                     # drawn again, without rendering
                    self.assertEqual((self.out/name).read_bytes(),good)
                    self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'pass')

    def test_03_frame_of_another_shot_is_drawn_again(self):
        path = self.plan(cameras=('turn','side'))
        self.run_it(path)
        a, b = self.out/'turn', self.out/'side'
        movie, frame = digest(self.out/'turn.mp4'), digest(a/'frame_0004.png')
        shutil.copy(b/'frame_0004.png',a/'frame_0004.png')
        row = lambda folder: next(e for e in read_log(folder/'frames.jsonl') if e.get('frame')==4)
        for name,of in (('as it is',None),('even with a forged job name',row(a)['of'])):
            with self.subTest(name):
                shutil.copy(b/'frame_0004.png',a/'frame_0004.png')
                with (a/'frames.jsonl').open('a') as f:
                    f.write(json.dumps({**row(b),**(dict(of=of) if of else {})})+'\n')
                drawn,result = self.run_it(path)
                self.assertEqual((drawn,result['status']),(['turn/frame_0004.png','turn.mp4'],'review'))
                self.assertEqual((digest(self.out/'turn.mp4'),digest(a/'frame_0004.png')),(movie,frame))

    def test_06_files_of_an_earlier_plan_stay(self):
        path = self.plan()
        self.run_it(path)
        movie = digest(self.out/'turn.mp4')
        self.plan(cameras=('turn.mp4',))
        with self.assertRaisesRegex(ValueError,'turn.mp4 of turn.*--replace'):
            self.run_it(path)
        self.assertEqual(digest(self.out/'turn.mp4'),movie)
        # Asked for, the whole earlier delivery moves, and nothing of it is lost.
        self.assertEqual(self.run_it(path,'--replace')[1]['status'],'review')
        self.assertTrue((self.out/'turn.mp4').is_dir() and (self.out/'turn.mp4.mp4').is_file())
        self.assertEqual(sorted(p.name for p in (self.out/'rejected').iterdir()),['turn-1','turn-1-sheet.jpg','turn-1.mp4'])
        self.assertEqual(digest(self.out/'rejected/turn-1.mp4'),movie)
        # And back again.
        self.plan()
        with self.assertRaisesRegex(ValueError,'belong to something else'):
            self.run_it(path)
        self.assertEqual((self.run_it(path,'--replace')[1]['status'],digest(self.out/'turn.mp4')),('review',movie))
        self.assertEqual(self.run_it(path)[0],[])

    def test_06_a_file_nobody_made_stays(self):
        path = self.plan()
        self.run_it(path)
        (self.out/'Side.mp4').write_bytes(b'mine')
        self.plan(cameras=('turn','side'))
        with self.assertRaisesRegex(ValueError,'belong to something else: Side.mp4'):
            self.run_it(path)
        self.assertEqual((self.out/'Side.mp4').read_bytes(),b'mine')

    def test_11_first_job_resumes_after_a_stop(self):
        path, real = self.plan(), animate.Log.add
        def stop(log, entry):
            real(log,entry)
            if entry.get('frame')==2:
                raise KeyboardInterrupt
        with patch.object(animate.Log,'add',stop),self.assertRaises(KeyboardInterrupt):
            self.run_it(path)
        self.assertFalse((self.out/'production.jsonl').exists())   # nothing is judged yet
        drawn,result = self.run_it(path)
        self.assertEqual((drawn,result['status']),([*(f'turn/frame_{i:04d}.png' for i in range(3,8)),'turn.mp4'],'review'))

    def test_12_damaged_logs_recover_or_start_over(self):
        path = self.plan()
        self.run_it(path)
        log, whole = self.out/'turn/frames.jsonl', {p.name:digest(p) for p in self.out.glob('turn/*.png')}
        lines = [l for l in log.read_bytes().split(b'\n') if l]
        self.assertIn(b'"renderer"',lines[1])
        for name,text,redrawn in (('an empty row',[*lines[:4],b'{}',*lines[5:]],1),('a broken end',[*lines[:-1],b'{"frame":\xff}'],1),
                                  ('no renderer',[lines[0],b'{',*lines[2:]],8),('no job',lines[1:],8),('nothing',[],8)):
            with self.subTest(name):
                log.write_bytes(b'\n'.join(text)+b'\n')
                drawn,result = self.run_it(path)
                self.assertEqual((len(drawn)-1,result['status']),(redrawn,'review'))
                self.assertEqual({p.name:digest(p) for p in self.out.glob('turn/*.png')},whole)
                lines = [l for l in log.read_bytes().split(b'\n') if l]

    def test_13_a_name_given_twice_is_refused(self):
        path = self.plan()
        self.run_it(path)
        answers,_ = self.answered()
        answers.write_text(answers.read_text().replace('"verdict": "pass"','"verdict": "fail", "verdict": "pass"',1))
        with self.assertRaisesRegex(ValueError,'verdict twice'):
            self.run_it(path,'--review',answers)
        path.write_text(path.read_text().replace('"outputs": {','"outputs": {"film": {}, ',1))
        with self.assertRaisesRegex(ValueError,'film twice'):
            produce.Production(path)

    def test_14_checks_that_did_not_run_need_a_yes(self):
        path = self.plan(cameras=('turn','side'))
        _,result = self.run_it(path)   # the tests hide FFprobe
        self.assertEqual([(s['check'],s['where']) for s in result['not_checked']],[('video',['turn','side'])])
        answers,review = self.answered()
        asked = next(q for q in review['questions'] if q['id']=='not-checked')
        self.assertIn('ffprobe',asked['message'])
        asked['verdict'] = None
        answers.write_text(json.dumps(review))
        self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'review')
        # An approval given while a check ran does not count once it cannot run.
        report = qc.Report('cinematic')
        report.add('video',False,'')
        full = report.approves()
        self.assertNotEqual(qc.Report('cinematic').approves(),full)

    def test_20_a_changed_finish_needs_a_new_file(self):
        path = self.plan()
        data, look = json.loads(path.read_text()), dict(materials=dict(Body=dict(color='#ff0000')))
        base = data['products']['box']
        mark = hashlib.sha256(json.dumps(look,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        red = {**base,**look,'baked':dict(look=mark,base=base['sha256'])}
        def jobs(variant):
            return produce.Production(self.change(path,products=dict(box={**base,'variants':dict(red=variant)}))).jobs
        self.assertEqual(len(jobs(red)),1)
        for name,change,message in (('color',dict(materials=dict(Body=dict(color='#0000ff'))),'changed after'),
                                    ('base',dict(baked=dict(look=mark,base='0'*64)),'changed after'),('unknown',dict(baked=None),'does not say')):
            with self.subTest(name),self.assertRaisesRegex(ValueError,message):
                jobs({**red,**change})

    def test_21_notes_without_a_verdict_are_kept(self):
        path = self.plan()
        self.run_it(path)
        review = json.loads((self.out/'review.json').read_text())
        review['questions'][0]['note'] = 'The side view needs another crop.'
        (self.out/'review.json').write_text(json.dumps(review))
        self.run_it(self.change(path,name='Take 2'))
        self.assertIn('another crop',(self.out/'rejected/review-1.json').read_text())

    def test_23_names_leave_room_for_every_extension(self):
        for count,fits in ((produce.LONGEST,True),(produce.LONGEST+1,False),(251,False)):
            path = self.plan(cameras=('a'*count,))
            if fits:
                name = max((p for film in (False,True) for p in produce.outputs('a'*count,film)),key=len)
                self.assertLess(len(f'.{name}-999-999'),255)
                produce.Production(path)
            else:
                with self.assertRaisesRegex(ValueError,f'{count} characters'):
                    produce.Production(path)

    def test_24_accepted_means_that_it_passes(self):
        path = self.plan()
        self.run_it(path)
        answers,review = self.answered()
        for verdict,status,complete in ((None,'review',False),('fail','fail',True),('pass','pass',True)):
            review['questions'][0]['verdict'] = verdict
            answers.write_text(json.dumps(review))
            _,result = self.run_it(path,'--review',answers)
            self.assertEqual((result['status'],result['approval']),
                             (status,dict(accepted=status=='pass',matches=True,complete=complete,problems=[])))

for name in [n for n in dir(test_delivery.DeliveryTests) if n.startswith('test_')]:
    setattr(Deliveries,name,None)   # they run in test_delivery.py

class Standalone(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def judge(self, picture, out, *extra):
        text = io.StringIO()
        with patch.object(sys,'argv',['qc.py',str(picture),'--output',str(out),'--policy','cinematic',*map(str,extra)]),contextlib.redirect_stdout(text):
            qc.main()
        return json.loads(text.getvalue())

    def approve(self, out):
        review = json.loads((out/'review.json').read_text())
        for q in review['questions']:
            q.update(verdict='pass',note='Looked')
        (self.dir/'yes.json').write_text(json.dumps(review))
        return '--review',self.dir/'yes.json'

    def still(self, name, color=90):
        path = self.dir/name
        path.parent.mkdir(exist_ok=True)
        picture((64,48),(color,90,60),(8,6,56,42)).save(path)
        path.with_suffix('.json').write_text(json.dumps(dict(settings={**DEFAULT,'size':[64,48]},png=dict(sha256=digest(path)),model=None,hdr=None,
                                                             observed=dict(subject=FINE))))
        return path

    def film(self, colors=range(8), fps=8, log=True, folder='take'):
        folder = self.dir/folder
        folder.mkdir(exist_ok=True)
        rows, settings = [], {**DEFAULT,'size':[64,48],'framing':{}}
        for i,c in enumerate(colors):
            path = folder/f'frame_{i:04d}.png'
            (Image.new('RGB',(64,48),(c,50,80)) if c>20 else picture((64,48),(60,90,60),(4+c,6,44+c,42))).save(path)
            rows.append(dict(frame=i,sha256=digest(path),subject=FINE))
        timing = dict(motion='turntable',fps=fps,seconds=len(rows)/fps,frames=[0,len(rows)],includeEnd=False)
        job = dict(timing,settings=settings)
        rows = [dict(r,of=animate.job_id(job)) for r in rows]
        (folder/'animation.json').write_text(json.dumps(dict(settings=settings,observed={},model=None,hdr=None,
                                                             animation=dict(timing,clipSeconds=0,sequence=len(rows),cropped=[]))))
        (folder/'frames.jsonl').unlink(missing_ok=True)
        if log:
            (folder/'frames.jsonl').write_text('\n'.join(map(json.dumps,[dict(job=job),*rows])))
        return folder

    def test_04_approval_holds_for_this_timing_and_coverage(self):
        out = self.dir/'check'
        self.judge(self.film(),out)
        yes = self.approve(out)
        self.assertEqual(self.judge(self.film(),out,*yes)['status'],'pass')
        for name,change,reason in (('speed',dict(fps=16),'Different record: animation'),('no log',dict(log=False),'Different checks')):
            with self.subTest(name):
                result = self.judge(self.film(**change),out,*yes)
                self.assertEqual((result['status'],result['approval']['accepted']),('review',False))
                self.assertIn(reason,str(result['approval']['problems']))
        record = self.dir/'take/animation.json'
        for key in ('model','hdr','video'):
            self.film()
            record.write_text(json.dumps({**json.loads(record.read_text()),key:dict(sha256='1'*64)}))
            self.assertIn(f'Different record: {key}',str(self.judge(self.dir/'take',out,*yes)['approval']['problems']))

    def test_05_inputs_are_never_overwritten(self):
        for name in ('report.png','review.png','Sheet.png'):
            path = self.still(name)
            before = digest(path.with_suffix('.json'))
            if name=='Sheet.png':
                self.judge(path,self.dir)   # its record is Sheet.json, which no report uses
            else:
                with self.assertRaisesRegex(ValueError,'Choose another --output'):
                    self.judge(path,self.dir)
            self.assertEqual(digest(path.with_suffix('.json')),before)
            for p in (path,path.with_suffix('.json'),self.dir/'report.json',self.dir/'review.json'):
                p.unlink(missing_ok=True)
        # The record of some other picture is none of its business either.
        self.still('report.png')
        before = digest(self.dir/'report.json')
        with self.assertRaisesRegex(ValueError,'not from a check'):
            self.judge(self.still('photo.png'),self.dir)
        self.assertEqual(digest(self.dir/'report.json'),before)
        self.still('elsewhere/report.png')
        self.assertEqual(self.judge(self.dir/'elsewhere/report.png',self.dir/'new')['status'],'review')

    def test_16_blank_frames_are_found(self):
        report = self.judge(self.film([150,151,152,153,154,153,152,151]),self.dir/'check')
        self.assertEqual([(f['check'],f['status']) for f in report['findings']],[('blank','fail')])
        one = self.judge(self.film([0,1,2,90,4,5,6,7]),self.dir/'check')
        self.assertIn(('blank','review'),[(f['check'],f['status']) for f in one['findings']])   # could be a slate
        allowed = self.judge(self.film([0,1,2,90,4,5,6,7]),self.dir/'check','--limits','{"blank":0.2}')
        self.assertNotIn('blank',[f['check'] for f in allowed['findings']])
        self.assertEqual(qc.Report('catalog').limits['blank'][1],'fail')

    def test_22_files_count_for_their_role(self):
        path, out = self.still('front.png'), self.dir/'check'
        odd = self.dir/'notes/front.png'
        odd.parent.mkdir()
        odd.write_text('{"warnings": []}')
        with self.assertRaisesRegex(ValueError,'should be a .json file'):
            self.judge(path,out,'--inspection',odd)
        notes = odd.with_suffix('.json')
        odd.rename(notes)
        self.judge(path,out,'--inspection',notes)
        yes = self.approve(out)
        self.assertEqual(self.judge(path,out,'--inspection',notes,*yes)['status'],'pass')
        self.still('front.png',40)
        self.assertEqual(self.judge(path,out,'--inspection',notes,*yes)['status'],'review')

class Camera(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'a.glb'

    def shot(self, size=(256,256), clip=None, **framed):
        return {**DEFAULT,'camera':'Lens','size':list(size),'clip':clip,'framing':dict(subject='Box',margin=.05,smooth=0,**framed)}

    def sliding(self, kind):
        """A box that leaves the view at 0.5 s and comes back, moved in one of four ways."""
        m = Maker()
        skin = kind=='skin'
        node = m.box('Box',(.5,)*3,at=(0,0,-4))
        m.camera('Lens',60)
        if kind=='node':
            m.move(node,'translation',[0,.5,1],[[0,0,0],[4,0,0],[0,0,0]])
        else:
            mesh = m.doc['meshes'][0]
            half = np.tile([2.,0.,0.],(36,1))
            mesh['weights'], mesh['primitives'][0]['targets'] = [0.,0.],[dict(POSITION=m.array(half,'VEC3',True)) for _ in range(2)]
            smooth = kind=='cubic'
            values = [[0,0],[1,1],[0,0]] if not smooth else [[[0,0],v,[0,0]] for v in ([0,0],[1,1],[0,0])]
            m.doc['animations'] = [dict(name='Slide',channels=[dict(sampler=0,target=dict(node=node,path='weights'))],samplers=[dict(
                input=m.array([0.,.5,1.],'SCALAR',True),output=m.array(np.ravel(values).astype(float),'SCALAR'),
                interpolation='CUBICSPLINE' if smooth else 'LINEAR')])]
            if skin:
                joint = m.node('Bone')
                n = len(half)
                part = mesh['primitives'][0]['attributes']
                part['JOINTS_0'] = m.array(np.zeros((n,4),np.uint32),'VEC4')
                part['WEIGHTS_0'] = m.array(np.tile([1.,0,0,0],(n,1)),'VEC4')
                m.doc['skins'] = [dict(joints=[joint])]
                m.doc['nodes'][node]['skin'] = 0
        return m.save(self.path)

    def test_07_animated_shape_keys_are_followed(self):
        found = {}
        for kind in ('node','keys','cubic','skin'):
            _,aim,report = framing.plan(self.shot(limit=30),self.sliding(kind),[0,.25,.5],4,False)
            found[kind] = report['margins'],aim['turn']
            self.assertTrue(report['fits'])
        for kind in ('keys','skin'):
            np.testing.assert_allclose(found[kind][0],found['node'][0],atol=1e-5)
            np.testing.assert_allclose(found[kind][1],found['node'][1],atol=1e-5)
        np.testing.assert_allclose(found['cubic'][1][2],found['node'][1][2],atol=1e-5)
        self.assertLess(found['node'][1][2][1],-20)

    def rim(self, tip):
        """A wide cone with a flat tip. Its outline is a circle of 5000 points, which hides the tip in between."""
        m, turn = Maker(), np.arange(5000)/5000*2*np.pi
        ring = np.stack([np.cos(turn),np.sin(turn),0*turn-3],1)
        m.box('Box')
        part = m.doc['meshes'][0]['primitives'][0]
        part['attributes'] = dict(POSITION=m.array(np.vstack([ring,[[0,0,-tip]]]),'VEC3',True))
        part['indices'] = m.array(np.stack([np.arange(5000),np.roll(np.arange(5000),-1),np.full(5000,5000)],1).ravel().astype(np.uint32),'SCALAR')
        m.camera('Lens',60)
        return m.save(self.path)

    def test_08_every_point_counts_near_a_clipping_plane(self):
        for tip,clip,key in ((2.98,[2.99,100],'nearest_m'),(3.02,[.01,3.01],'farthest_m')):
            _,_,report = framing.plan(self.shot(clip=clip),self.rim(tip))
            self.assertEqual((report['fits'],report['depth']['partly_clipped_frames'],report['depth'][key]),(False,1,tip))
        self.assertTrue(framing.plan(self.shot(clip=[2.9,100]),self.rim(2.98))[2]['fits'])

    def check_path(self, model, count=1, fps=1, **shot):
        report = qc.Report('cinematic')
        s = {**DEFAULT,'camera':'Lens','framing':{},**shot}
        qc.check_path(report,Glb(model),dict(settings=s,observed={},animation=dict(sequence=count,fps=fps)))
        return {f['check']:f for f in report.findings},report

    def test_09_one_bad_frame_is_found_in_a_film_of_any_length(self):
        m = Maker()
        lens = m.camera('Lens',near=.1)
        m.box('Wall')
        m.move(lens,'translation',[0,1/64,2/64,30],[[0,0,1.5],[0,0,.5625],[0,0,1.5],[0,0,1.5]])
        m.save(self.path)
        for count in (479,480,961):
            found,_ = self.check_path(self.path,count,64,framing=dict(subject='Wall'))
            self.assertEqual((found['near plane']['where'],found['camera clearance']['where']),([1],[1]))

    def test_10_uneven_scale_keeps_true_distances(self):
        for size,z,gap in (((8,8,.125),-.125,.0625),((.125,.125,4),-3,None)):
            for baked in (True,False):
                m = Maker()
                m.camera('Lens',near=.1)
                wall = m.box('Wall',size if baked else (1,1,1),translation=[0,0,z],scale=[1,1,1] if baked else list(size))
                for moving in (False,True):
                    if moving:
                        m.move(wall,'translation',[0,1],[[0,0,z],[0,0,z]])
                    found,_ = self.check_path(m.save(self.path),2,1)
                    hit = found.get('camera clearance')
                    self.assertEqual(hit and round(hit['measured'],3),gap and round(gap,3))

    def test_10_bending_parts_are_named_as_unmeasured(self):
        _,report = self.check_path(self.sliding('keys'),framing=None)
        self.assertEqual(report.skipped[0]['check'],'clearance of bending parts')

    def test_15_mirrored_cameras_match_the_viewer(self):
        turns = []
        for scale in ([1,1,1],[2,3,4],[-1,1,1],[1,-1,1],[-2,-3,-4]):
            m = Maker()
            m.box('Box',(.5,)*3,translation=[4,0,-4] if scale[1]>0 else [4,1,4 if scale[2]<0 else -4])
            m.camera('Lens',60,scale=scale)
            view = framing.View(g := Glb(m.save(self.path)),'Lens',g.find('Box'),[0.],[256,256])
            # three.js flips the x column of a mirrored matrix, then drops the scale.
            way = np.sign(np.array(scale,float))*(np.where(np.arange(3)==0,-1,1) if np.prod(scale)<0 else 1)
            np.testing.assert_allclose(view.parts[0][0][0][:3,:3],np.diag(way),atol=1e-9)
            turns.append(framing.plan(self.shot(limit=180),self.path)[1]['turn'][0][1])
        np.testing.assert_allclose(turns[1:3],turns[:1]*2,atol=1e-6)

    def test_15_a_skewed_camera_is_refused(self):
        m = Maker()
        m.box('Box',translation=[0,0,-4])
        top = m.node('Top',scale=[1,3,1])
        m.camera('Lens',60,parent=top,rotation=[0,0,np.sin(.3),np.cos(.3)])
        with self.assertRaisesRegex(ValueError,'skewed by an uneven scale'):
            framing.plan(self.shot(),m.save(self.path))

    def test_17_shorter_turns_along_a_curved_edge(self):
        m = Maker()
        m.camera('Lens',60)
        p,y = np.radians([22.,9.])
        m.box('Box',[2.12,.57,.96],translation=[-.04,1.73,-1.16],
              rotation=[np.cos(y)*np.sin(p),np.sin(y)*np.cos(p),-np.sin(y)*np.sin(p),np.cos(y)*np.cos(p)])
        m.save(self.path)
        for limit in (45.85,46.5,90):
            _,_,report = framing.plan(self.shot((1600,900),limit=limit),self.path)
            self.assertTrue(report['fits'],limit)
            self.assertLess(report['largest_turn_deg'],45.829)   # the review's own, better solution

    def test_17_frames_agree_with_a_search(self):
        rng, seen = np.random.default_rng(5), 0
        for _ in range(60):
            points = rng.normal(size=(6,3))*rng.uniform(.1,.6,3)+[*rng.uniform(-2.5,2.5,2),-2]
            view = framing.View.__new__(framing.View)
            view.fov, view.aspect, view.count, view.near, view.far, view.parts = np.radians(40),1.5,1,.01,1e6,[(np.eye(4)[None],points)]
            best, way = None, np.radians(np.arange(0,360,2.))
            for size in np.radians(np.arange(.5,70,.5)):
                many = framing.View.__new__(framing.View)
                many.__dict__.update(view.__dict__,count=len(way))
                if (many.margins(framing.unbend(np.stack([np.cos(way),np.sin(way)],1)*size))[0].min(1)>=.05).any():
                    best = np.degrees(size)
                    break
            if best is None:
                continue
            seen += 1
            still = np.zeros((1,2))
            turn = framing.nearest(view,view.fov,.05,still,still,np.radians(70))
            self.assertGreaterEqual(view.margins(framing.unbend(turn))[0].min(),.05-1e-5)
            self.assertLess(np.degrees(np.linalg.norm(turn)),best+.1)
        self.assertGreater(seen,40)

    def test_18_a_clip_played_twice_still_loops(self):
        m = Maker()
        box = m.box('Box',(.5,)*3,at=(0,0,-4))
        m.camera('Lens',60)
        m.move(box,'translation',[0,.0625,.125,1],[[0,0,0],[4,0,0],[0,0,0],[0,0,0]])
        m.save(self.path)
        seams = []
        for seconds in (1,2,3):
            shot = self.shot(limit=30)
            shot['framing']['smooth'] = .375
            _,aim,report = framing.plan(shot,self.path,np.arange(32*seconds)/32,32,loops(seconds,1))
            turn = np.array(aim['turn'])[:,1]
            self.assertLess(abs(turn[-1]-turn[0])*32,40)
            seams.append(report['loop_seam_deg_s'])
        self.assertEqual(seams,seams[:1]*3)
        self.assertEqual([loops(*x) for x in ((2,1),(1.5,1),(2,1,True),(2,0),(.1*3,.1))],[True,False,False,False,True])

class Logs(unittest.TestCase):
    def test_02_frames_need_a_job_and_a_renderer(self):
        job, other = dict(settings=dict(azimuth=30),fps=8), dict(settings=dict(azimuth=79),fps=8)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            log = animate.Log(folder,job,False)
            log.same_renderer(dict(chromium='1',gpu='test'))
            picture().save(folder/'frame_0000.png')
            log.add(dict(frame=0,sha256=digest(folder/'frame_0000.png')))
            lines = (folder/'frames.jsonl').read_text().splitlines()
            self.assertTrue(animate.Log(folder,job,True).verified(folder,0))
            for name,text,use,reason in (('no header',lines[1:],job,'which job'),('no header, other job',lines[1:],other,'which job'),
                                         ('other job',lines,other,'Changed: settings'),('no renderer',[lines[0],lines[2]],job,'which browser'),
                                         ('two jobs',[*lines,json.dumps(dict(job=other))],job,'Changed: settings'),
                                         ('a header cut short',[lines[0][:-9],*lines[1:]],job,'which job'),
                                         ('extra setting',[json.dumps(dict(job={**job,'x':1})),*lines[1:]],job,'Changed: x')):
                with self.subTest(name):
                    (folder/'frames.jsonl').write_text('\n'.join(text)+'\n')
                    with self.assertRaisesRegex(ValueError,reason):
                        animate.Log(folder,use,True)
                    self.assertEqual((folder/'frames.jsonl').read_text(),'\n'.join(text)+'\n')   # refused before any change

    def test_13_strict_reading(self):
        self.assertEqual(strict('{"a": {"b": 1}, "c": [{"b": 1}, {"b": 2}]}')['c'][1]['b'],2)
        with self.assertRaisesRegex(ValueError,'b twice'):
            strict('{"a": {"b": 1, "b": 2}}')

if __name__=='__main__':
    unittest.main()
