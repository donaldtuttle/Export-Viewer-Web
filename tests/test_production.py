"""Check the production file: matrix, asset checksums, allowed corrections and resuming. No browser."""
import argparse
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'skills/export-viewer/scripts'),str(ROOT/'tests')]
import produce
from prepare import digest
from samples import Maker, picture

REFERENCES = ROOT/'skills/export-viewer/references'

def plan():
    return dict(
        schema=produce.SCHEMA,name='Test',
        products=dict(box=dict(file='box.glb',variants=dict(red=dict(file='red.glb'),blue=dict(file='blue.glb')))),
        cameras=dict(hero=dict(azimuth=30,framing=dict(center=True)),top=dict(elevation=80),turn=dict(motion='turntable',seconds=1,fps=4)),
        lighting=dict(day=dict(exposure=1),night=dict(exposure=.8,background='#101010')),
        outputs=dict(proof=dict(size=[128,96])),
        shots=[dict(cameras=['hero','top'])],
        qc=dict(policy='catalog',limits=dict(fill=None)),
        corrections=dict(allow=['framing','exposure'],retries=2,max_stops=1))

class ProductionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name,color in (('box',(.5,.5,.5)),('red',(1,0,0)),('blue',(0,0,1))):
            m = Maker()
            m.box('Body',color=color)
            m.save(self.dir/f'{name}.glb')

    def write(self, data, name='plan.json', lock=True):
        path = self.dir/name
        if lock:
            for product in data['products'].values():
                for entry in (product,*product.get('variants',{}).values()):
                    if 'file' in entry and (self.dir/entry['file']).is_file():
                        entry.setdefault('sha256',digest(self.dir/entry['file']))
        path.write_text(json.dumps(data))
        return path

    def refused(self, message, **changes):
        with self.assertRaisesRegex(ValueError,message):
            produce.Production(self.write({**plan(),**changes}))

    def test_matrix(self):
        jobs = produce.Production(self.write(plan())).jobs
        self.assertEqual(len(jobs),2*2*2)
        job = jobs['box_red_hero_night_proof']
        self.assertEqual((job['settings']['azimuth'],job['settings']['exposure'],job['settings']['size'],job['model'].name),
                         (30,.8,[128,96],'red.glb'))
        few = produce.preview(list(jobs.values()))
        self.assertEqual(len(few),2)
        for key in ('variant','camera','light'):
            self.assertEqual(len({j[key] for j in few}),2)

    def test_refuses_doubtful_assets(self):
        data = plan()
        data['products']['box']['variants']['red']['sha256'] = '0'*64
        with self.assertRaisesRegex(ValueError,'not the file this production was made with'):
            produce.Production(self.write(data))
        with self.assertRaisesRegex(ValueError,'has no sha256'):
            produce.Production(self.write(plan(),lock=False))
        data = plan()
        data['products']['box']['variants']['red'] = dict(materials=dict(Body=dict(color='#ff0000')))
        with self.assertRaisesRegex(ValueError,'not baked yet'):
            produce.Production(self.write(data))
        for name,message in (('gone.glb','is missing'),('/tmp/box.glb','relative'),('C:\\box.glb','relative')):
            data = plan()
            data['products']['box']['variants']['red'] = dict(file=name,sha256='0')
            with self.assertRaisesRegex(ValueError,message):
                produce.Production(self.write(data))

    def test_refuses_mistakes(self):
        self.refused('reads productions',schema='artifexia-studio/9')
        self.refused('unknown entries: colour',colour=1)
        self.refused('no cameras match side',shots=[dict(cameras='side')])
        self.refused('Put more in "naming"',naming='{product}_{camera}')
        self.refused('unsafe file name',naming='../{product}_{variant}_{camera}_{light}')
        self.refused('naming can use',naming='{product.__class__}{nothing}')
        self.refused('fov must be',cameras=dict(hero=dict(fov=900)),shots=[{}])
        self.refused('unknown entries: zoom',cameras=dict(hero=dict(zoom=2)),shots=[{}])
        self.refused('add a motion',cameras=dict(hero=dict(fps=30)),shots=[{}])
        self.refused('corrections can allow',corrections=dict(allow=['everything']))
        self.refused('locked must list',locked=['camera_angle'])

    def test_lock_fills_in_checksums(self):
        path = self.write(plan(),lock=False)
        with patch.object(sys,'argv',['produce.py',str(path),'--lock',str(self.dir/'new.json')]),contextlib.redirect_stdout(io.StringIO()):
            produce.main()
        self.assertEqual(len(produce.Production(self.dir/'new.json').jobs),8)

    def test_corrections_respect_locks_and_limits(self):
        p = produce.Production(self.write({**plan(),'locked':['framing.center']}))
        job = p.jobs['box_red_hero_day_proof']
        bad = [dict(fix={'exposure':.2}),dict(fix={'fill':.6,'framing.center':True}),dict(fix={'resume':True}),dict(fix=None)]
        s,changes = produce.correct(p,job,job['settings'],bad)
        self.assertEqual(changes,{'exposure':[1,.5],'fill':[.78,.6]})   # one stop is the most exposure may change
        self.assertEqual((s['exposure'],s['fill'],s['framing']),(.5,.6,{'center':True}))
        self.assertEqual(job['settings']['exposure'],1)
        p = produce.Production(self.write({**plan(),'locked':['framing','fill'],'corrections':dict(allow=['framing'])},'b.json'))
        self.assertEqual(produce.correct(p,job,job['settings'],bad)[1],{})

    def run_studio(self, answer, *extra, data=None):
        """Run produce.py with a stand-in for the renderer. answer(settings) gives the measured facts."""
        calls, path = [], self.write(data or plan())
        def fake(studio, job, settings):
            calls.append((job['name'],settings))
            target = studio.target(job)
            facts = answer(settings)
            picture((128,96),(len(calls),90,60),(20,20,90,80)).save(target)
            target.with_suffix('.json').write_text(json.dumps(dict(
                settings=settings,observed=dict(subject=facts,chromium='1',gpu='test'),png=dict(sha256=digest(target)))))
        runtime = self.dir/'runtime'
        runtime.mkdir(exist_ok=True)
        for name in (produce.STUDIO,'gltf_viewer.html'):
            shutil.copy(ROOT/name,runtime/name)
        out = io.StringIO()
        with patch.object(produce.Studio,'render',fake),patch.object(sys,'argv',
                ['produce.py',str(path),'--runtime',str(runtime),'--output',str(self.dir/'out'),'--workers','1',*extra]), \
             contextlib.redirect_stdout(out),contextlib.redirect_stderr(io.StringIO()):
            produce.main()
        return calls,json.loads(out.getvalue()),json.loads((self.dir/'out/report.json').read_text())

    FINE = dict(margins=[.2,.2,.12,.12],area=.3,blown=0,black=0,mean=.5)

    def test_correct_resume_and_replace(self):
        # Too bright until the exposure comes down.
        answer = lambda s: {**self.FINE,'blown':0 if s['exposure']<.9 else .1}
        calls,_,report = self.run_studio(answer)
        self.assertEqual(len(calls),8+4)                           # the 4 day pictures needed a second try
        self.assertEqual(report['status'],'review')                # measured fine, still to be looked at
        self.assertEqual(report['pictures']['box_red_hero_day_proof']['corrected'],{'exposure':[1,.85]})
        self.assertEqual(len(list((self.dir/'out/rejected').glob('*.png'))),4)
        self.assertEqual(self.run_studio(answer)[0],[])            # nothing left to do
        (self.dir/'out/box_red_top_day_proof.png').write_bytes(b'damaged')
        self.assertEqual([c[0] for c in self.run_studio(answer)[0]],['box_red_top_day_proof']*2)
        # New limits need no new pictures, except where a correction could now be dropped.
        data = plan()
        data['qc']['limits'] = dict(fill=None,black=.5)
        self.assertEqual({c[0] for c in self.run_studio(answer,data=data)[0]},{n for n in report['pictures'] if '_day_' in n})
        self.assertEqual(self.run_studio(answer,data=data)[0],[])
        data['qc']['limits']['blown'] = .2
        calls,_,report = self.run_studio(answer,data=data)
        self.assertEqual(len(calls),4)
        self.assertEqual(report['pictures']['box_red_hero_day_proof']['corrected'],{})
        self.run_studio(answer)   # back to the first rules
        data = plan()
        data['lighting']['night']['exposure'] = .7
        with self.assertRaisesRegex(ValueError,'4 pictures here were made with other settings'):
            self.run_studio(answer,data=data)
        self.assertEqual(len(self.run_studio(answer,'--replace',data=data)[0]),4)

    def test_keeps_the_first_picture_if_corrections_do_not_help(self):
        calls,_,report = self.run_studio(lambda s: {**self.FINE,'blown':.2},'--only','box_red_hero_day_proof')
        self.assertEqual(len(calls),2)                             # it stops once a change has no effect
        entry = report['pictures']['box_red_hero_day_proof']
        self.assertEqual((entry['status'],entry['attempts'],entry['corrected']),('fail',2,{}))
        record = json.loads((self.dir/'out/box_red_hero_day_proof.json').read_text())
        self.assertEqual(record['settings']['exposure'],1)

    def test_review_finishes_the_report_without_rendering(self):
        self.run_studio(lambda s: self.FINE)
        review = json.loads((self.dir/'out/review.json').read_text())
        for q in review['questions']:
            q['verdict'] = 'pass'
        (self.dir/'answers.json').write_text(json.dumps(review))
        calls,result,_ = self.run_studio(lambda s: self.FINE,'--review',str(self.dir/'answers.json'))
        self.assertEqual((calls,result['status']),([],'pass'))

    def test_schema_and_examples_agree_with_the_code(self):
        schema = json.loads((REFERENCES/'production.schema.json').read_text())
        self.assertEqual(schema['properties']['schema']['const'],produce.SCHEMA)
        camera = schema['properties']['cameras']['additionalProperties']['properties']
        self.assertEqual(set(camera),{*produce.DEFAULT,*produce.TIMING,'notes'})
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest('jsonschema is not installed')
        check = Draft202012Validator(schema)
        examples = sorted((REFERENCES/'examples').glob('*.json'))
        self.assertTrue(examples)
        for path in (*examples,self.write(plan())):
            self.assertEqual([e.message for e in check.iter_errors(json.loads(path.read_text()))],[],path.name)
        for change in (dict(shots=[]),dict(colour=1),dict(corrections=dict(allow=['all']))):
            self.assertTrue(list(check.iter_errors({**plan(),**change})))

if __name__=='__main__':
    unittest.main()
