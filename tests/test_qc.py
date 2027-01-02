"""Prove that quality control catches faults. Every test breaks one thing and expects that finding."""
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
import qc
from animate import encode, find_ffmpeg
from glb import Glb
from render import DEFAULT
from samples import Maker, picture, png, tone

GOOD = dict(margins=[.2,.2,.12,.12],area=.3,blown=0,black=0,mean=.5)
COUNT, FPS = 48, 24

def found(report):
    return {f['check']:f['status'] for f in report.findings}

class StillTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def still(self, im=None, policy='catalog', limits=None, **facts):
        path = self.dir/'a.png'
        (im or picture(box=(10,8,50,40))).save(path)
        record = dict(settings={**DEFAULT,'size':[64,48]},observed=dict(subject={**GOOD,**facts}),
                      png=dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        report = qc.Report(policy,limits)
        qc.check_still(report,path,record)
        return report

    def test_a_good_picture_passes(self):
        self.assertEqual(found(self.still()),{})

    def test_cropped_product(self):
        report = self.still(margins=[.2,.2,-.1,.3])
        self.assertEqual(found(report),{'margin':'fail','center':'review'})
        fix = {k:v for f in report.findings for k,v in f['fix'].items()}
        self.assertLess(fix['fill'],DEFAULT['fill'])
        self.assertTrue(fix['framing.center'])

    def test_each_policy_has_its_own_view_of_cropping(self):
        self.assertEqual(found(self.still(policy='macro',margins=[-.2,-.2,-.2,-.2])),{})
        self.assertEqual(found(self.still(policy='cinematic',margins=[.1,.1,.1,-.2])),{'margin':'review'})
        self.assertEqual(found(self.still(policy='technical',margins=[.05,.05,.2,.2]))['margin'],'fail')
        self.assertEqual(found(self.still(limits={'margin':None},margins=[.1,.1,-.2,-.2])),{})

    def test_a_whole_scene_has_no_margins(self):
        report = qc.Report('cinematic')
        facts = {3:{**GOOD,'margins':[-.5]*4}}
        qc.check_subject(report,facts,{**DEFAULT,'camera':'Nose','framing':{}})
        self.assertEqual(found(report),{})
        qc.check_subject(report,facts,{**DEFAULT,'camera':'Nose','framing':dict(subject='Craft')})
        self.assertEqual(found(report),{'margin':'review'})
        # The correction allows for how finely the browser can measure it.
        report = qc.Report('cinematic',dict(margin=.05))
        qc.check_subject(report,facts,{**DEFAULT,'size':[1920,1080],'camera':'Nose','framing':dict(subject='Craft')})
        self.assertEqual(report.findings[0]['fix'],{'framing.margin':.0535})

    def test_exposure(self):
        report = self.still(blown=.2)
        self.assertEqual(found(report),{'blown':'fail'})
        self.assertLess(report.findings[0]['fix']['exposure'],DEFAULT['exposure'])
        report = self.still(mean=.03,black=.4)
        self.assertEqual(found(report),{'black':'review','mean':'review'})
        self.assertGreater(report.findings[1]['fix']['exposure'],DEFAULT['exposure'])

    def test_command_line_approval_is_for_this_picture(self):
        def judge(name, *extra):
            out = io.StringIO()
            with patch.object(sys,'argv',['qc.py',str(self.dir/name),'--output',str(self.dir/'check'),*map(str,extra)]),contextlib.redirect_stdout(out):
                qc.main()
            return json.loads(out.getvalue())
        for name,color in (('a',(120,90,60)),('b',(120,90,61))):
            picture(color=color,box=(10,8,50,40)).save(self.dir/f'{name}.png')
            (self.dir/f'{name}.json').write_text(json.dumps(dict(settings={**DEFAULT,'size':[64,48]},observed=dict(subject=GOOD),model=None,hdr=None,
                png=dict(sha256=hashlib.sha256((self.dir/f'{name}.png').read_bytes()).hexdigest()))))
        self.assertEqual(judge('a.png')['status'],'review')
        review = json.loads((self.dir/'check/review.json').read_text())
        for q in review['questions']:
            q['verdict'] = 'pass'
        (self.dir/'yes.json').write_text(json.dumps(review))
        yes = ('--review',self.dir/'yes.json')
        self.assertEqual(judge('a.png',*yes),{**judge('a.png',*yes),'status':'pass','approval':dict(accepted=True,matches=True,complete=True,problems=[])})
        for name,extra in (('b.png',()),('a.png',('--policy','macro')),('a.png',('--limits','{"margin":0.01}'))):
            result = judge(name,*yes,*extra)
            self.assertEqual((result['status'],result['approval']['accepted']),('review',False))
        picture(color=(1,2,3),box=(10,8,50,40)).save(self.dir/'a.png')
        self.assertEqual(judge('a.png',*yes)['status'],'fail')

    def test_hidden_subject(self):
        self.assertEqual(found(self.still(occluded=.4)),{})
        self.assertEqual(found(self.still(occluded=.8)),{'occluded':'review'})
        self.assertEqual(found(self.still(occluded=.8,limits=dict(occluded=None))),{})

    def test_small_or_absent_subject(self):
        self.assertEqual(found(self.still(margins=[.45,.45,.42,.42])),{'fill':'review'})
        self.assertEqual(found(self.still(margins=None)),{'visible':'fail'})

    def test_files(self):
        self.assertEqual(found(self.still(Image.new('RGB',(64,48),(9,9,9)))),{'blank':'fail'})
        self.assertEqual(found(self.still(picture((60,48),box=(5,5,20,20)))),{'file':'fail'})
        report, path = qc.Report('catalog'), self.dir/'b.png'
        raw = png(picture(box=(1,1,30,30)))
        path.write_bytes(raw[:len(raw)//2])
        qc.check_still(report,path,dict(settings={**DEFAULT,'size':[64,48]},observed={},png=dict(sha256='x')))
        self.assertEqual(found(report),{'file':'fail'})

    def test_variants_that_do_nothing_or_move(self):
        item = lambda variant,sha,margins: dict(variant=variant,place='hero',sha256=sha,margins=margins)
        report = qc.Report('catalog')
        qc.check_set(report,[item('red','a',[.1]*4),item('blue','a',[.1]*4),item('green','b',[.1,.1,.2,.1])])
        self.assertEqual(found(report),{'variants':'fail','consistency':'review'})
        self.assertIn('red = blue',report.findings[0]['where'][0])

    def test_visual_review_decides_open_questions(self):
        report = self.still(policy='cinematic',margins=[.1,.1,.1,-.2])
        self.assertEqual(report.status(),'review')
        qc.write(report,self.dir,['a.png'],[])
        review = json.loads((self.dir/'review.json').read_text())
        self.assertEqual(self.still(policy='cinematic',margins=[.1,.1,.1,-.2]).status(review),'review')   # nothing answered yet
        for q in review['questions']:
            q['verdict'] = 'pass'
        self.assertEqual(self.still(policy='cinematic',margins=[.1,.1,.1,-.2]).status(review),'pass')
        # An old answer must not cover a new problem.
        self.assertEqual(self.still(policy='cinematic',margins=[.1,.1,.1,-.4]).status(review),'review')
        review['questions'][-1]['verdict'] = 'fail'
        self.assertEqual(self.still(policy='cinematic',margins=[.1,.1,.1,-.2]).status(review),'fail')
        # A failed measurement stays failed, whatever the reviewer says.
        self.assertEqual(self.still(blown=.3).status(dict(questions=[])),'fail')

class SequenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.source, size = Path(cls.tmp.name)/'good', (160,90)
        cls.source.mkdir()
        x,y = np.meshgrid(np.arange(size[0]),np.arange(size[1]))
        for i in range(COUNT):   # a pattern that drifts once around, so the loop closes
            turn = 2*np.pi*i/COUNT
            a = np.stack([127+90*np.sin(x/9+turn),127+90*np.sin(y/7-turn),127+60*np.sin((x+y)/11+2*turn)],-1)
            Image.fromarray(a.astype(np.uint8)).save(cls.source/f'frame_{i:04d}.png')
        cls.record = dict(settings={**DEFAULT,'size':list(size)},model=dict(name='m.glb',sha256='x'),hdr=dict(name='h.hdr',sha256='x'),
                          animation=dict(motion='clips',seconds=COUNT/FPS,clipSeconds=COUNT/FPS,fps=FPS,frames=[0,COUNT],sequence=COUNT,
                                         includeEnd=False,cropped=[]))
        lines = [dict(job={})]+[dict(frame=i,sha256=qc.digest(cls.source/f'frame_{i:04d}.png'),subject=GOOD) for i in range(COUNT)]
        (cls.source/'frames.jsonl').write_text('\n'.join(map(json.dumps,lines))+'\n{"frame": 7, "sh')

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def check(self, spoil=None, **motion):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)/'frames'
            shutil.copytree(self.source,folder)
            if spoil:
                spoil(folder)
            report = qc.Report('cinematic')
            qc.check_sequence(report,folder,{**self.record,'animation':{**self.record['animation'],**motion}})
            return report

    def test_good_sequence(self):
        report = self.check()
        self.assertEqual(found(report),{})
        self.assertTrue({'missing','file','checksum','duplicate','jump','loop','margin'}<=set(report.passed))

    def test_missing_cut_short_and_swapped_frames(self):
        def spoil(folder):
            (folder/'frame_0005.png').unlink()
            cut = folder/'frame_0011.png'
            cut.write_bytes(cut.read_bytes()[:900])
            shutil.copy(folder/'frame_0030.png',folder/'frame_0020.png')
        report = self.check(spoil)
        where = {f['check']:f['where'] for f in report.findings}
        self.assertEqual((where['missing'],where['file'],where['checksum']),([5],[11],[20]))
        self.assertIn(20,where['jump'])
        self.assertEqual(report.findings[0]['fix'],{'resume':True})

    def test_frozen_frames(self):
        report = self.check(lambda f: shutil.copy(f/'frame_0014.png',f/'frame_0015.png'))
        self.assertEqual({f['check']:f['where'] for f in report.findings}['duplicate'],[15])

    def test_every_limit_can_be_switched_off(self):
        names = ('margin','center','fill','blown','black','mean','floating','clearance','jump','occluded','blank')
        report = qc.Report('cinematic',dict.fromkeys(names))
        self.assertEqual(report.limits,{})
        qc.check_sequence(report,self.source,self.record)
        self.assertNotIn('jump',[*report.passed,*found(report)])

    def test_open_loop(self):
        half = self.check(frames=[0,COUNT//3],sequence=COUNT//3)
        self.assertEqual(found(half),{'loop':'review'})
        self.assertEqual(found(self.check(frames=[0,COUNT//3],sequence=COUNT//3,seconds=.5)),{})   # not meant to loop

    def test_video(self):
        try:
            exe = find_ffmpeg()
        except ValueError:
            self.skipTest('ffmpeg is not installed')
        if not shutil.which('ffprobe'):
            self.skipTest('ffprobe is not installed')
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            tone(tmp/'long.wav',5)
            tone(tmp/'short.wav',.5)
            for name,span,audio,expected in (('whole',range(COUNT),'long.wav',{}),('padded',range(COUNT),'short.wav',{}),
                                             ('part',range(40),'long.wav',{'video timing':'fail'}),('silent',range(COUNT),None,{'sound':'fail'})):
                encode(exe,self.source,span,FPS,1,tmp/f'{name}.mp4',audio and tmp/audio)
                report = qc.Report('cinematic')
                qc.check_video(report,tmp/f'{name}.mp4',{**self.record,'audio':dict(name='x')})
                self.assertEqual(found(report).get('video timing'),expected.get('video timing'),name)
                self.assertEqual(found(report).get('sound') if name!='part' else None,expected.get('sound'),name)
            (tmp/'broken.mp4').write_bytes(b'not a video')
            report = qc.Report('cinematic')
            qc.check_video(report,tmp/'broken.mp4',self.record)
            self.assertEqual(found(report),{'video':'fail'})

    def test_sheet_shows_events_and_problems(self):
        report = qc.Report('cinematic')
        report.add('jump',[17],'x',[17],'review')
        m = Maker()
        m.move(m.box('Craft'),'translation',[0,2],[[0,0,0],[1,0,0]])
        m.doc['animations'][0]['extras'] = dict(events=[dict(name='Arch 1',kind='pass',at_s=.875)])
        items = qc.key_frames(self.source,self.record,report,list(range(COUNT)),{5:dict(subject=dict(margins=[0,0,0,-.1]))},
                              Glb(m.save(Path(self.tmp.name)/'m.glb')))
        labels = {label:state for _,label,state in items}
        self.assertIn('21 · 0.88 s · Arch 1',labels)
        self.assertEqual(labels['17 · 0.71 s'],'review')
        self.assertIn('5 · 0.21 s',labels)

class AssetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def asset(self, build, policy='catalog', **settings):
        m = Maker()
        build(m)
        report = qc.Report(policy)
        qc.check_asset(report,m.save(self.dir/'a.glb'),{**DEFAULT,**settings})
        return report

    def test_sound_model(self):
        self.assertEqual(found(self.asset(lambda m: (m.box('Body'),m.box('Cap',(.4,.3,.4),(0,.6,0))))),{})

    def test_floating_part(self):
        def build(m):
            m.box('Body')
            m.box('Crumb',(.01,.01,.01),(0,-.8,0))   # A stray crumb below lifts the product off the ground.
        report = self.asset(build)
        self.assertEqual(found(report),{'floating':'fail'})
        self.assertGreater(report.findings[0]['measured'],.1)
        # Lying on its side, the same gap is no longer vertical.
        self.assertEqual(found(self.asset(build,rotation=[90,0,0])),{})

    def test_textures(self):
        def broken(m, raw, uv):
            i = m.box('Label')
            m.doc['materials'][0]['pbrMetallicRoughness']['baseColorTexture'] = m.texture(raw)
            if uv:
                m.doc['meshes'][0]['primitives'][0]['attributes']['TEXCOORD_0'] = m.array(np.zeros((36,2)),'VEC2')
            return i
        good = png(picture())
        self.assertEqual(found(self.asset(lambda m: broken(m,good,True))),{})
        self.assertEqual(found(self.asset(lambda m: broken(m,good[:len(good)//2],True))),{'texture':'fail'})
        self.assertEqual(found(self.asset(lambda m: broken(m,good,False))),{'uv':'fail'})
        def dangling(m):
            broken(m,good,True)
            m.doc['textures'][0]['source'] = 9
        self.assertEqual(found(self.asset(dangling)),{'texture':'fail'})
        def bare(m):
            m.box('Body')
            del m.doc['meshes'][0]['primitives'][0]['material']
        self.assertEqual(found(self.asset(bare)),{'material':'review'})

    def test_cut_short_file(self):
        m = Maker()
        m.box('Body')
        path = m.save(self.dir/'a.glb')
        path.write_bytes(path.read_bytes()[:-40])
        with self.assertRaisesRegex(ValueError,'complete GLB'):
            Glb(path)

    def path_report(self, build, clip=None, **framing):
        m = Maker()
        craft = m.node('Craft')
        m.box('Body',parent=craft)
        m.move(craft,'translation',[0,2],[[-3,0,0],[3,0,0]])
        m.camera('Chase',translation=[0,0,6],near=.1)
        build(m)
        report = qc.Report('cinematic')
        record = dict(settings={**DEFAULT,'camera':'Chase','clip':clip,'framing':dict(subject='Craft',**framing)},
                      animation=dict(fps=30,sequence=60))
        qc.check_path(report,Glb(m.save(self.dir/'a.glb')),record)
        return report

    def test_clear_path(self):
        self.assertEqual(found(self.path_report(lambda m: m.box('Floor',(40,.1,40),(0,-3,0)))),{})

    def test_craft_grazes_an_obstacle(self):
        report = self.path_report(lambda m: m.box('Pillar',(.2,4,.2),(1,0,-.9)))
        self.assertEqual(found(report),{'clearance':'review'})
        self.assertIn('Pillar',report.findings[0]['message'])
        self.assertAlmostEqual(report.findings[0]['measured'],.3,1)

    def test_camera_inside_something(self):
        report = self.path_report(lambda m: m.box('Curtain',(9,9,.01),(0,0,5.95)))
        self.assertEqual(found(report),{'camera clearance':'fail'})

    def test_near_plane_cuts_the_subject(self):
        report = self.path_report(lambda m: None,clip=[5.8,50])
        self.assertEqual(found(report)['near plane'],'fail')
        self.assertLess(report.findings[0]['fix']['clip'][0],5.5)

    def test_far_plane_cuts_the_subject(self):
        report = self.path_report(lambda m: None,clip=[1,6])
        self.assertEqual(found(report),{'far plane':'fail'})
        self.assertGreater(report.findings[0]['fix']['clip'][1],6.5)

    def test_depth_follows_the_framing_correction(self):
        m = Maker()
        m.box('Craft',(.1,.1,.1),translation=[2,0,0])
        m.camera('Chase',translation=[0,0,2])
        g = Glb(m.save(self.dir/'a.glb'))
        record = dict(settings={**DEFAULT,'camera':'Chase','clip':[.1,2.3],'framing':dict(subject='Craft')},
                      observed=dict(framing=dict(framed=True,turn_deg=[0,-45])))
        for turned,expected in ((None,{}),(qc.turns(record),{'far plane':'fail'})):   # 2 m deep, or 2.8 m once the camera faces it
            report = qc.Report('cinematic')
            qc.check_path(report,g,record,turned)
            self.assertEqual(found(report),expected)
        record['observed']['framing']['framed'] = False
        report = qc.Report('cinematic')
        qc.check_path(report,g,record)
        self.assertEqual(found(report),{'correction':'review'})

    def test_sheet_shows_unreadable_pictures_too(self):
        good, bad = self.dir/'a.png', self.dir/'b.png'
        picture((64,48),mode='RGBA',color=(0,0,0,0),box=(5,5,30,30)).save(good)
        bad.write_bytes(b'x')
        pages = qc.sheet([(good,'one','pass'),(bad,'two','fail')]*30,self.dir/'sheet.jpg','Test',rows=5)
        self.assertEqual(len(pages),2)
        with Image.open(pages[0]) as im:
            self.assertGreater(im.width,1000)

if __name__=='__main__':
    unittest.main()
