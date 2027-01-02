"""Check that only whole, unchanged and matching deliveries pass: files, names and approvals. No browser.

Most cases come from an independent review of the first version, which accepted each of these faults.
"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'skills/export-viewer/scripts'),str(ROOT/'tests')]
import animate
import produce
import qc
from prepare import SKILL_VERSION, digest
from samples import Maker, picture, tone

FINE = dict(margins=[.2,.2,.12,.12],area=.3,blown=0,black=0,mean=.5)
FILM = dict(size=[128,96],motion='turntable',fps=8,seconds=1,video=True)

class DeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.out, self.runtime = self.dir/'out', self.dir/'runtime'
        m = Maker()
        m.box('Body')
        m.save(self.dir/'box.glb')
        self.runtime.mkdir()
        for name in (produce.STUDIO,'gltf_viewer.html'):
            shutil.copy(ROOT/name,self.runtime/name)
        self.facts, self.drawn, self.crash = (lambda s: FINE), [], None

    def plan(self, cameras=('turn',), outputs=None, **more):
        """Write a production with one job per camera and output."""
        data = dict(schema=produce.SCHEMA,name='Test',naming='{camera}' if outputs is None else '{camera}{output}',
                    products=dict(box=dict(file='box.glb',sha256=digest(self.dir/'box.glb'))),
                    cameras={c:dict(azimuth=10*n) for n,c in enumerate(cameras)},lighting=dict(day=dict(exposure=1)),
                    outputs=outputs or dict(film=FILM),shots=[{}],qc=dict(policy='cinematic'),**more)
        path = self.dir/'job.json'
        path.write_text(json.dumps(data))
        return path

    def start(self, studio, command, job, limit):
        """Stand in for render.py and animate.py. Frames are kept or drawn by animate.py's own log."""
        value = lambda flag: command[command.index(flag)+1]
        target, settings = Path(value('--output')), json.loads(value('--shot'))
        if self.crash:
            raise ValueError(self.crash)
        production = studio.production
        made = dict(settings=settings,observed=dict(subject=self.facts(settings),chromium='1',gpu='test'),
                    model=dict(sha256=production.hashes[job['model']]),hdr=dict(sha256=digest(Path(value('--hdr')))))
        color = lambda i: (40+i*3,round(settings['exposure']*60),60+settings['azimuth'])
        if not job['timing']:
            picture((128,96),color(0),(20,20,90,80)).save(target)
            self.drawn.append(target.name)
            target.with_suffix('.json').write_text(json.dumps(dict(made,png=dict(sha256=digest(target)))))
            return
        timing = job['timing']
        seconds,count = production.timeline(job)
        target.mkdir(exist_ok=True)
        log = animate.Log(target,dict(skill=SKILL_VERSION,viewer=studio.base[1],model=made['model']['sha256'],hdr=made['hdr']['sha256'],
                                      settings=settings,motion=timing['motion'],fps=float(timing['fps']),seconds=float(seconds),includeEnd=False,   # as argparse makes them
                                      frames=[0,count]),True)
        log.same_renderer(dict(chromium='1',gpu='test'))
        for i in range(count):
            if not log.verified(target,i):
                name = f'frame_{i:04d}.png'
                picture((128,96),color(i),(20+i,20,90+i,80)).save(target/name)
                self.drawn.append(f'{target.name}/{name}')
                log.add(dict(frame=i,sha256=digest(target/name),subject=self.facts(settings),seconds=len(self.drawn)))
        if timing.get('video'):
            movie = Path(value('--video'))
            self.assertFalse(movie.exists())
            movie.write_bytes(b'movie of '+b''.join(digest(p).encode() for p in sorted(target.glob('*.png'))))
            made['video'] = dict(sha256=digest(movie))
            self.drawn.append(movie.name)
        if job['audio']:
            made['audio'] = dict(sha256=digest(Path(value('--audio'))))
        (target/'animation.json').write_text(json.dumps(dict(made,animation=dict(
            motion=timing['motion'],seconds=seconds,clipSeconds=0,fps=timing['fps'],frames=[0,count],sequence=count,includeEnd=False,cropped=[]))))

    def run_it(self, path, *extra):
        """Run produce.py. Returns (files drawn in this run, what it prints)."""
        self.drawn, out = [], io.StringIO()
        test = self
        with patch.object(produce.Studio,'start',lambda studio,*a: test.start(studio,*a)),patch.object(qc.shutil,'which',lambda _: None), \
             patch.object(sys,'argv',['produce.py',str(path),'--runtime',str(self.runtime),'--output',str(self.out),'--workers','1',*map(str,extra)]), \
             contextlib.redirect_stdout(out),contextlib.redirect_stderr(io.StringIO()):
            produce.main()
        return self.drawn,json.loads(out.getvalue())

    def answered(self, verdict='pass', name='answers.json', source=None):
        review = json.loads((source or self.out/'review.json').read_text())
        for q in review['questions']:
            q.update(verdict=verdict,note='Looked at every sheet')
        (self.dir/name).write_text(json.dumps(review))
        return self.dir/name,review

    def report(self):
        return json.loads((self.out/'report.json').read_text())

    # ----- Recovery -----
    def test_lost_and_damaged_files_come_back_without_redrawing_the_rest(self):
        path = self.plan()
        drawn,result = self.run_it(path)
        self.assertEqual((len(drawn),result['rendered'],result['status']),(9,1,'review'))
        whole = {p.relative_to(self.out):digest(p) for p in (*self.out.glob('turn/*.png'),self.out/'turn.mp4')}
        frame, movie = self.out/'turn/frame_0003.png', self.out/'turn.mp4'
        for name,harm,expected in (('nothing',lambda: None,[]),
                ('a frame is gone',frame.unlink,['turn/frame_0003.png','turn.mp4']),
                ('a frame is damaged',lambda: frame.write_bytes(b'no picture'),['turn/frame_0003.png','turn.mp4']),
                ('the video is gone',movie.unlink,['turn.mp4']),
                ('the video is damaged',lambda: movie.write_bytes(b'x'),['turn.mp4']),
                ('the record is gone',(self.out/'turn/animation.json').unlink,['turn.mp4']),
                ('the record is damaged',lambda: (self.out/'turn/animation.json').write_text('{'),['turn.mp4'])):
            with self.subTest(name):
                harm()
                drawn,result = self.run_it(path)
                self.assertEqual((drawn,result['rendered'],result['status']),(expected,int(bool(expected)),'review'))
                self.assertEqual({p:digest(self.out/p) for p in whole},whole)
                self.assertEqual(self.run_it(path)[0],[])
        # Only the damaged video was worth keeping aside.
        self.assertEqual([p.read_bytes() for p in (self.out/'rejected').glob('*.mp4')],[b'x'])

    def test_failed_recovery_keeps_the_video_that_was_there(self):
        path = self.plan()
        self.run_it(path)
        before = digest(self.out/'turn.mp4')
        (self.out/'turn/frame_0000.png').unlink()
        self.crash = 'no browser today'
        self.assertEqual(self.run_it(path)[1]['status'],'fail')
        self.assertEqual(digest(self.out/'turn.mp4'),before)
        self.crash = None
        self.assertEqual(self.run_it(path)[0],['turn/frame_0000.png','turn.mp4'])

    def test_corrected_film_is_completed_with_its_corrections(self):
        self.facts = lambda s: {**FINE,'blown':0 if s['exposure']<.9 else .1}
        path = self.plan(corrections=dict(allow=['exposure']))
        drawn,result = self.run_it(path)
        self.assertEqual((len(drawn),result['corrected']),(18,1))
        (self.out/'turn/frame_0005.png').unlink()
        drawn,result = self.run_it(path)
        self.assertEqual((drawn,result['corrected']),(['turn/frame_0005.png','turn.mp4'],1))
        self.assertEqual(self.report()['pictures']['turn']['corrected'],{'exposure':[1,.85]})

    def test_changed_timing_starts_a_new_film(self):
        self.run_it(self.plan())
        data = json.loads(self.plan().read_text())
        data['outputs']['film']['fps'] = 4
        path = self.dir/'job.json'
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError,'made with other settings'):
            self.run_it(path)
        drawn,result = self.run_it(path,'--replace')
        self.assertEqual((len(drawn),result['status'],len(list((self.out/'turn').glob('*.png')))),(5,'review',4))

    def test_lost_sheet_is_made_again(self):
        path = self.plan()
        self.run_it(path)
        (self.out/'turn-sheet.jpg').unlink()
        drawn,result = self.run_it(path)
        self.assertEqual((drawn,result['sheets']),([],['sheet.jpg','turn-sheet.jpg']))

    def test_log_from_before_files_were_listed(self):
        path = self.plan(cameras=('a',),outputs=dict(x=dict(size=[128,96]),y=FILM))
        self.run_it(path)
        log = self.out/'production.jsonl'
        entries = [json.loads(l) for l in log.read_text().splitlines() if l]
        for e in entries:
            del e['files']
        log.write_text('\n'.join(map(json.dumps,entries)))
        self.assertEqual(self.run_it(path)[0],['ay.mp4'])   # the frames and the picture are still good
        self.assertEqual(self.run_it(path)[0],[])

    def test_sound_is_required_once_asked_for(self):
        tone(self.dir/'a.wav',1)
        sound = dict(file='a.wav',sha256=digest(self.dir/'a.wav'))
        with self.assertRaisesRegex(ValueError,'audio needs "video"'):
            produce.Production(self.plan(outputs=dict(film={**FILM,'video':False,'audio':sound})))
        path = self.plan(outputs=dict(film={**FILM,'audio':sound}))
        self.assertEqual(self.run_it(path)[1]['status'],'review')
        # A record without the sound cannot pass, even if a log line vouches for it.
        studio = produce.Studio(type('A',(),dict(output=self.out,runtime=self.runtime)),produce.Production(path))
        job = studio.production.jobs['turnfilm']
        record = studio.record(job)
        self.assertEqual(studio.mismatch(job,record),[])
        del record['audio']
        self.assertEqual(studio.mismatch(job,record),['audio'])

    # ----- Approval -----
    def test_matching_approval_passes_and_survives_an_identical_recovery(self):
        path = self.plan()
        self.run_it(path)
        answers,_ = self.answered()
        drawn,result = self.run_it(path,'--review',answers)
        self.assertEqual((drawn,result['status'],result['approval']),([],'pass',dict(accepted=True,matches=True,complete=True,problems=[])))
        self.assertEqual(self.report()['approval']['answers'][0]['note'],'Looked at every sheet')
        (self.out/'turn.mp4').unlink()
        drawn,result = self.run_it(path,'--review',answers)
        self.assertEqual((drawn,result['status']),([],'fail'))
        self.assertEqual(result['findings'][0]['check'],'delivery')
        self.assertEqual(self.run_it(path)[0],['turn.mp4'])
        self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'pass')

    def test_a_rejecting_review_fails(self):
        path = self.plan()
        self.run_it(path)
        self.assertEqual(self.run_it(path,'--review',self.answered('fail')[0])[1]['status'],'fail')

    def test_damage_blocks_approval(self):
        path = self.plan()
        self.run_it(path)
        answers,_ = self.answered()
        for name in ('turn/frame_0000.png','turn.mp4','turn/animation.json','turn/frames.jsonl'):
            with self.subTest(name):
                good = (self.out/name).read_bytes()
                for bad in (b'x',None):
                    (self.out/name).unlink() if bad is None else (self.out/name).write_bytes(bad)
                    drawn,result = self.run_it(path,'--review',answers)
                    self.assertEqual((drawn,result['status']),([],'fail'))
                    (self.out/name).write_bytes(good)
        shutil.rmtree(self.out/'turn')
        self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'fail')

    def test_unusable_reviews_never_approve(self):
        path = self.plan(cameras=('turn','side'))
        self.run_it(path)
        _,good = self.answered()
        q = good['questions']
        cases = dict(empty=({**good,'questions':[]},'is missing'),
                     one_left_out=({**good,'questions':q[1:]},'is missing'),
                     twice=({**good,'questions':[*q,q[0]]},'answered twice'),
                     extra=({**good,'questions':[*q,{**q[0],'id':'look-99'}]},'was not asked'),
                     unknown_verdict=({**good,'questions':[{**x,'verdict':'unchecked'} for x in q]},'needs the verdict'),
                     true_is_no_verdict=({**good,'questions':[{**x,'verdict':True} for x in q]},'needs the verdict'),
                     no_verdict=({**good,'questions':[{k:v for k,v in x.items() if k!='verdict'} for x in q]},'needs the verdict'),
                     other_question=({**good,'questions':[{**q[0],'ask':'Is it blue?'},*q[1:]]},'something else'),
                     other_policy=({**good,'policy':'catalog'},'Different policy'),
                     other_production=({**good,'approves':{**good['approves'],'production':dict(name='Bottle',sha256='0'*64)}},'Different production'),
                     other_job=({**good,'approves':{**good['approves'],'jobs':{**good['approves']['jobs'],'side':'0'*64}}},'Different jobs: side'),
                     other_limits=({**good,'approves':{**good['approves'],'limits':{}}},'Different limits'),
                     unbound=({k:v for k,v in good.items() if k!='approves'},'Different'),
                     earlier_version=({**good,'schema':'artifexia-studio/review/1'},'earlier versions'),
                     nothing=(None,'earlier versions'),a_list=([],'earlier versions'),no_list=({**good,'questions':'yes'},'damaged'))
        for name,(review,reason) in cases.items():
            with self.subTest(name):
                (self.dir/'r.json').write_text(json.dumps(review))
                _,result = self.run_it(path,'--review',self.dir/'r.json')
                self.assertEqual((result['status'],result['approval']['accepted']),('review',False))
                self.assertIn(reason,' '.join(result['approval']['problems']))
                self.assertEqual(self.report()['status'],'review')
        # Not every question answered yet: a proper review that is not finished.
        (self.dir/'r.json').write_text(json.dumps({**good,'questions':[*q[1:],{**q[0],'verdict':None}]}))
        _,result = self.run_it(path,'--review',self.dir/'r.json')
        self.assertEqual((result['status'],result['approval']),('review',dict(accepted=False,matches=True,complete=False,problems=[])))
        # The same answers in another order are fine.
        (self.dir/'r.json').write_text(json.dumps({**good,'questions':q[::-1]}))
        self.assertEqual(self.run_it(path,'--review',self.dir/'r.json')[1]['status'],'pass')

    def test_approval_is_for_these_jobs_settings_and_limits(self):
        path = self.plan(cameras=('turn','side'))
        self.run_it(path)
        answers,_ = self.answered()
        self.assertIn('Different jobs: side',str(self.run_it(path,'--review',answers,'--only','turn')[1]['approval']['problems']))
        data = json.loads(path.read_text())
        path.write_text(json.dumps({**data,'qc':dict(policy='cinematic',limits=dict(blown=.5))}))
        _,result = self.run_it(path,'--review',answers)
        self.assertEqual(result['status'],'fail')   # judged by other limits
        self.assertIn('Different limits: blown',str(result['approval']['problems']))
        self.run_it(path)
        self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'review')
        path.write_text(json.dumps({**data,'lighting':dict(day=dict(exposure=.9))}))
        self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'fail')   # pictures of other settings
        self.run_it(path,'--replace')
        self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'review')

    def test_answers_are_never_overwritten(self):
        path = self.plan()
        self.run_it(path)
        self.answered(source=self.out/'review.json',name='out/review.json')
        mine = (self.out/'review.json').read_text()
        self.run_it(path)                                          # running again keeps answers that still count
        self.assertEqual((self.out/'review.json').read_text(),mine)
        self.assertEqual(self.run_it(path,'--review',self.out/'review.json')[1]['status'],'pass')
        data = json.loads(path.read_text())
        path.write_text(json.dumps({**data,'qc':dict(policy='cinematic',limits=dict(blown=.5))}))
        self.run_it(path)                                          # others move aside
        self.assertEqual((self.out/'rejected/review-1.json').read_text(),mine)
        self.assertIsNone(json.loads((self.out/'review.json').read_text())['questions'][0]['verdict'])

    # ----- Names -----
    def test_dotted_names_keep_their_own_files(self):
        path = self.plan(cameras=('shot.front','shot.side','shot'))
        drawn,result = self.run_it(path)
        self.assertEqual({d for d in drawn if d.endswith('.mp4')},{'shot.front.mp4','shot.side.mp4','shot.mp4'})
        self.assertEqual((len(drawn),result['pictures'],result['status']),(27,3,'review'))
        self.assertEqual(len({digest(p) for p in self.out.glob('*.mp4')}),3)
        self.assertEqual(list((self.out/'rejected').iterdir()),[])
        (self.out/'shot.front.mp4').unlink()
        self.assertEqual(self.run_it(path)[0],['shot.front.mp4'])
        # A new version of one shot leaves the others alone.
        data = json.loads(path.read_text())
        data['cameras']['shot']['azimuth'] = 77
        path.write_text(json.dumps(data))
        drawn,_ = self.run_it(path,'--replace')
        self.assertEqual({d.split('/')[0] for d in drawn},{'shot','shot.mp4'})
        self.assertEqual(sorted(p.name for p in (self.out/'rejected').iterdir()),['shot-1','shot-1.mp4'])
        self.assertEqual(self.run_it(path)[0],[])

    def test_colliding_names_are_refused_before_rendering(self):
        still = dict(size=[128,96])
        for cameras,out,message in ((('Shot','shot'),None,'would both write'),
                                    (('a',),{'x':FILM,'x.mp4':FILM},'ax.mp4'),
                                    (('a',),{'x':still,'x.png':FILM},'ax.png'),
                                    (('a',),{'x':FILM,'x-sheet-2.jpg':FILM},'would both write'),
                                    (('rejected',),None,'the production itself'),(('nul',),None,'Windows cannot use'),
                                    (('com1.front',),None,'Windows cannot use'),(('shot.',),None,'Windows cannot use')):
            with self.subTest(cameras=cameras,out=out and list(out)):
                path = self.plan(cameras=cameras,outputs=out)
                with self.assertRaisesRegex(ValueError,message):
                    produce.Production(path)
        path = self.plan(cameras=('report',))
        data = json.loads(path.read_text())
        data['outputs'] = dict(x=still)
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError,'the production itself'):   # report.json
            produce.Production(path)

    def test_film_settings_are_checked_before_rendering(self):
        for key,value in (('fps',0),('fps','30'),('seconds',0),('motion','spin'),('loops',1.5),('crf',99),('includeEnd','no'),('video',1)):
            with self.subTest(key), self.assertRaisesRegex(ValueError,key):
                produce.Production(self.plan(outputs=dict(film={**FILM,key:value})))

    def test_sheet_without_any_readable_picture(self):
        (self.dir/'bad.png').write_bytes(b'x')
        good = self.dir/'good.png'
        picture((128,96)).save(good)
        for items in ([self.dir/'gone.png',good],[self.dir/'gone.png',self.dir/'bad.png']):
            self.assertEqual(len(qc.sheet([(p,p.name,'fail') for p in items],self.dir/'s.jpg','x')),1)

if __name__=='__main__':
    unittest.main()
