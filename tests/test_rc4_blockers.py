"""The six merge blockers of the independent RC3 review, each with controls that must keep working. No browser.

Names with "control" pass on RC3 as well. Every other test fails there by showing the fault itself. test_rc4_render.py
holds the same blockers with real pictures.
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'skills/export-viewer/scripts'),str(ROOT/'tests')]
import animate
import produce
import qc
from glb import Glb
from prepare import digest
from render import DEFAULT
from samples import CORNERS, FACES, Maker, picture
import test_delivery
from test_delivery import FINE, FILM

STILL = dict(size=[128,96])

def note(path, text='Retouch this edge'):
    """Save a picture that a reviewer could have drawn on. Returns its bytes."""
    im = Image.new('RGB',(240,80),'#ffffff')
    ImageDraw.Draw(im).text((8,30),text,fill='#ab2800')
    im.save(path,'JPEG')
    return path.read_bytes()

def holders(folder, data):
    """Return every file below folder that holds exactly these bytes."""
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p.read_bytes()==data)

class Deliveries(test_delivery.DeliveryTests):
    """Uses the stand-in renderer of test_delivery.py. Jobs, files, checks, sheets and reviews are the real code."""

    def change(self, path, **values):
        path.write_text(json.dumps({**json.loads(path.read_text()),**values}))
        return path

    def fill(self, name='yes.json'):
        """Answer exactly the form that is on offer, as a careless reviewer would."""
        return self.answered(name=name)[0]

    def drawn_again(self, path, *only):
        """Return the overview that a normal run draws for this selection."""
        self.assertEqual(self.run_it(path,*only)[0],[])
        return (self.out/'sheet.jpg').read_bytes()

    # ----- B1: a sheet counts only for the jobs and the take that it shows -----
    def test_b1_another_selection_never_approves_this_one(self):
        path = self.plan(cameras=('top','hero'),outputs=dict(v=STILL))
        self.run_it(path,'--only','topv')
        top, saved = (self.out/'sheet.jpg').read_bytes(), self.fill('top.json')
        self.run_it(path,'--only','herov')
        hero = (self.out/'sheet.jpg').read_bytes()
        self.assertNotEqual(top,hero)
        for only in (('--only','topv'),()):
            answers = saved
            for _ in range(3):   # the saved answers, then whatever form comes back, filled in
                drawn,result = self.run_it(path,'--review',answers,*only)
                self.assertEqual((drawn,(self.out/'sheet.jpg').read_bytes()),([],hero))
                self.assertFalse(result['approval']['accepted'],f'approved {list(self.report()["pictures"])} on a sheet that shows only herov')
                self.assertNotEqual(result['status'],'pass')
                answers = self.fill('again.json')
        # A normal run draws the right page from the same pictures, and then the first answers count.
        self.assertEqual(self.drawn_again(path,'--only','topv'),top)
        self.assertEqual(self.run_it(path,'--review',saved,'--only','topv')[1]['status'],'pass')

    def test_b1_no_form_is_offered_for_a_page_that_shows_something_else(self):
        path = self.plan(cameras=('top','hero'),outputs=dict(v=STILL))
        self.run_it(path,'--only','topv')
        saved = self.fill('top.json')
        self.run_it(path,'--only','herov')
        hero = digest(self.out/'sheet.jpg')
        self.run_it(path,'--review',saved,'--only','topv')
        form = json.loads((self.out/'review.json').read_text())['approves']
        self.assertFalse('topv' in form['jobs'] and hero in form['sheets'].values(),'a form for topv comes with the page of herov')
        self.assertEqual(self.report()['sheets'],[])

    def stopped_replacement(self, **plan):
        """Approve a film, change camera and exposure, and stop after its frames but before its sheet. Returns (plan, checksum of the old page)."""
        path = self.plan(**plan)
        self.run_it(path)
        self.assertEqual(self.run_it(path,'--review',self.fill('first.json'))[1]['status'],'pass')
        page, frames = digest(self.out/'turn-sheet.jpg'), [digest(p) for p in sorted((self.out/'turn').glob('*.png'))]
        data = json.loads(path.read_text())
        data['cameras']['turn']['azimuth'], data['lighting']['day']['exposure'] = 112, 1.65
        path.write_text(json.dumps(data))
        with patch.object(produce.Studio,'sheet',side_effect=KeyboardInterrupt),self.assertRaises(KeyboardInterrupt):
            self.run_it(path,'--replace')
        self.assertFalse({digest(p) for p in (self.out/'turn').glob('*.png')}&set(frames))   # every frame changed
        self.assertEqual(digest(self.out/'turn-sheet.jpg'),page)
        return path,page

    def page_of(self, folder, name='turn', marks='pass'):
        """Return the checksum of a sheet drawn from nothing but the frames in this folder."""
        items = [(p,f'{i} · {i/8:.2f} s',marks) for i,p in enumerate(sorted(folder.glob('frame_*.png')))]
        return digest(qc.sheet(items,self.dir/'fresh.jpg',f'{name} · cinematic')[0])

    def test_b1_a_stop_before_the_sheet_never_pairs_the_new_film_with_the_old_page(self):
        path,page = self.stopped_replacement()
        drawn,result = self.run_it(path,'--review',self.dir/'first.json')   # no normal run in between
        self.assertEqual((drawn,result['approval']['accepted']),([],False))
        result = self.run_it(path,'--review',self.fill())[1]
        self.assertFalse(result['approval']['accepted'] and digest(self.out/'turn-sheet.jpg')==page,'the new film passed on the old page')
        drawn,_ = self.run_it(path,'--replace')
        self.assertEqual(drawn,[])
        self.assertNotEqual(digest(self.out/'turn-sheet.jpg'),page)
        self.assertEqual(digest(self.out/'turn-sheet.jpg'),self.page_of(self.out/'turn'))
        self.assertEqual(self.run_it(path,'--review',self.fill())[1]['status'],'pass')

    def retry(self, facts):
        """Render a film that is corrected once and stop before its sheet, with the sheet of an earlier film still there."""
        path = self.plan()
        self.run_it(path)
        old = digest(self.out/'turn-sheet.jpg')
        self.facts = facts
        data = json.loads(path.read_text())
        data['cameras']['turn']['azimuth'] = 90
        path.write_text(json.dumps({**data,'corrections':dict(allow=['exposure'],retries=1)}))
        with patch.object(produce.Studio,'sheet',side_effect=KeyboardInterrupt),self.assertRaises(KeyboardInterrupt):
            self.run_it(path,'--replace')
        drawn,result = self.run_it(path,'--replace')
        self.assertEqual(drawn,[])
        return old,digest(self.out/'turn-sheet.jpg'),result,sorted(p for p in (self.out/'rejected').iterdir() if p.is_dir())[-1]

    def test_b1_the_winning_retry_gets_its_own_page(self):
        old,page,result,lost = self.retry(lambda s: {**FINE,'blown':0 if s['exposure']<.9 else .1})
        self.assertEqual(result['corrected'],1)
        self.assertNotEqual(page,old)
        self.assertEqual(page,self.page_of(self.out/'turn'))
        self.assertNotEqual(page,self.page_of(lost))

    def test_b1_an_equal_score_keeps_the_first_take_and_its_page(self):
        old,page,result,lost = self.retry(lambda s: {**FINE,'blown':.1})   # no exposure helps
        self.assertEqual(result['corrected'],0)
        self.assertNotEqual(page,old)
        self.assertEqual(page,self.page_of(self.out/'turn',marks='review'))
        self.assertNotEqual(page,self.page_of(lost,marks='review'))

    def test_b1_control_valid_approvals_repeat(self):
        path = self.plan(cameras=('turn','side'))
        self.run_it(path)
        answers = self.fill()
        for _ in range(2):
            self.assertEqual(self.run_it(path,'--review',answers),([],{**self.run_it(path,'--review',answers)[1],'status':'pass'}))
            self.assertEqual(self.run_it(path)[0],[])

    def test_b1_control_a_lost_page_comes_back_the_same(self):
        path = self.plan()
        self.run_it(path)
        answers = self.fill()
        for name in ('turn-sheet.jpg','sheet.jpg'):
            good = (self.out/name).read_bytes()
            (self.out/name).unlink()
            self.assertFalse(self.run_it(path,'--review',answers)[1]['approval']['accepted'])
            self.assertEqual((self.run_it(path)[0],(self.out/name).read_bytes()),([],good))
            self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'pass')

    @unittest.skipUnless(hasattr(produce,'put'),'RC3 writes its pages in another way')
    def test_b1_control_a_stop_while_pages_are_written_recovers(self):
        path = self.plan(cameras=tuple(f'c{i}' for i in range(49)),outputs=dict(v=STILL))
        self.run_it(path)
        pages = lambda: {p.name:digest(p) for p in self.out.glob('sheet*.jpg')}
        whole, real = pages(), produce.put
        self.run_it(path,'--only','c0v')
        def stop(target, data):
            if target.name=='sheet-2.jpg':
                raise KeyboardInterrupt
            real(target,data)
        with patch.object(produce,'put',stop),self.assertRaises(KeyboardInterrupt):
            self.run_it(path)
        self.assertEqual(sorted(pages()),['sheet-1.jpg'])
        self.assertEqual((self.run_it(path)[0],pages()),([],whole))

    def test_b1_control_a_folder_without_a_register_goes_on(self):
        path = self.plan()
        self.run_it(path)
        answers, before = self.fill(), {p.name:digest(p) for p in self.out.glob('*.jpg')}
        (self.out/'files.jsonl').unlink()
        self.assertEqual(self.run_it(path)[0],[])
        self.assertEqual({p.name:digest(p) for p in self.out.glob('*.jpg')},before)
        self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'pass')

    # ----- B2: only what was drawn here, and is unchanged, may be replaced or removed -----
    def test_b2_notes_beside_a_sheet_stay(self):
        path = self.plan(cameras=('hero',))
        self.run_it(path)
        sheets = {n:(self.out/n).read_bytes() for n in ('sheet.jpg','hero-sheet.jpg')}
        mine = {n:note(self.out/n,n) for n in ('sheet-2.jpg','sheet-copy.jpg','hero-sheet-2.jpg','hero-sheet-copy.jpg')}
        for _ in range(2):
            drawn,result = self.run_it(path)
            self.assertEqual((drawn,result['sheets']),([],['sheet.jpg','hero-sheet.jpg']))
            for n,data in {**mine,**sheets}.items():
                self.assertEqual(holders(self.out,data),[n],f'{n} did not stay as it was')

    def test_b2_notes_on_a_sheet_are_kept(self):
        path = self.plan(cameras=('hero',))
        self.run_it(path)
        for n in ('sheet.jpg','hero-sheet.jpg'):
            good, mine = (self.out/n).read_bytes(), note(self.out/n,n)
            self.assertEqual(self.run_it(path)[0],[])
            self.assertEqual((self.out/n).read_bytes(),good)
            self.assertEqual(len(holders(self.out/'rejected',mine) if (self.out/'rejected').is_dir() else []),1,f'the notes on {n} are gone')

    def test_b2_a_second_page_never_replaces_a_strangers_file(self):
        path = self.plan(cameras=('a',),outputs=dict(v=STILL))
        self.run_it(path)
        mine = note(self.out/'sheet-2.jpg')
        many = self.plan(cameras=tuple(f'c{i}' for i in range(49)),outputs=dict(v=STILL))
        with self.assertRaisesRegex(ValueError,'sheet-2.jpg.*--replace'):
            self.run_it(many)
        self.assertEqual((holders(self.out,mine),self.drawn),(['sheet-2.jpg'],[]))   # refused before anything was drawn
        drawn,result = self.run_it(many,'--replace')
        self.assertEqual((len(drawn),result['sheets']),(49,['sheet-1.jpg','sheet-2.jpg']))
        self.assertEqual(len(holders(self.out/'rejected',mine)),1)
        # Back to one page: unchanged pages go, and one with notes on it stays.
        mine = note(self.out/'sheet-2.jpg','Second round')
        self.assertEqual(self.run_it(many,'--only','c0v')[1]['sheets'],['sheet.jpg'])
        self.assertFalse((self.out/'sheet-1.jpg').exists())
        self.assertEqual(len(holders(self.out,mine)),1)

    def test_b2_control_obsolete_pages_go_and_come_back(self):
        path = self.plan(cameras=tuple(f'c{i}' for i in range(49)),outputs=dict(v=STILL))
        self.run_it(path)
        two = [(self.out/f'sheet-{n}.jpg').read_bytes() for n in (1,2)]
        self.run_it(path,'--only','c0v')
        self.assertEqual(sorted(p.name for p in self.out.glob('sheet*')),['sheet.jpg'])
        self.assertEqual(self.run_it(path)[0],[])
        self.assertEqual([(self.out/f'sheet-{n}.jpg').read_bytes() for n in (1,2)],two)

    def test_b2_a_new_film_leaves_a_strangers_still(self):
        path = self.plan(cameras=('side',))
        self.run_it(path)
        mine = note(self.out/'hero.png'), (self.out/'hero.json')
        mine[1].write_text('{"customer": "original"}')
        self.run_it(self.plan(cameras=('side','hero')))
        self.assertEqual((holders(self.out,mine[0]),mine[1].is_file()),(['hero.png'],True))

    def test_b2_control_a_still_that_became_a_film_moves(self):
        path = self.plan(cameras=('hero',),outputs=dict(v=STILL))
        self.run_it(path)
        old = (self.out/'herov.png').read_bytes()
        path = self.plan(cameras=('hero',),outputs=dict(v=FILM))
        with self.assertRaisesRegex(ValueError,'--replace'):
            self.run_it(path)
        self.run_it(path,'--replace')
        self.assertIn('rejected/herov-1.png',holders(self.out,old))
        self.assertFalse((self.out/'herov.png').exists())

    def test_b2_a_single_check_stays_out_of_a_production(self):
        path = self.plan(cameras=('hero',),outputs=dict(v=STILL))
        self.run_it(path)
        before = {n:(self.out/n).read_bytes() for n in ('sheet.jpg','report.json','review.json')}
        with patch.object(sys,'argv',['qc.py',str(self.out/'herov.png'),'--output',str(self.out),'--policy','cinematic']), \
             contextlib.redirect_stdout(io.StringIO()),contextlib.suppress(ValueError):
            qc.main()
        self.assertEqual([n for n,data in before.items() if (self.out/n).read_bytes()!=data],[])

    # ----- B3: an embedded camera's depth counts for stills in a production too -----
    def framed(self, far, moving=False, **output):
        """Write a production with a frame of four rims around an insert that a far plane of 4 m cuts off."""
        m = Maker()
        m.camera('Lens',60,near=.05,far=far)
        base = m.node('Display')
        for k,(x,y,w,h) in enumerate([(0,.88,2,.24),(0,-.88,2,.24),(.88,0,.24,1.52),(-.88,0,.24,1.52)]):
            m.box(f'Rim{k}',(w,h,.15),(x,y,-3),base)
        insert = m.box('Insert',(.9,.9,.15),(0,0,0) if moving else (0,0,-4.25),base)
        if moving:
            m.move(insert,'translation',[0,1],[[0,0,-2.9],[0,0,-4.25]])
        m.save(self.dir/'box.glb')
        path = self.plan(cameras=('view',),outputs=dict(v={**STILL,**output}))
        data = json.loads(path.read_text())
        data['cameras']['view'] = dict(camera='Lens',clip=[.05,far],ground='off',framing=dict(subject='Display',margin=.04))
        path.write_text(json.dumps(data))
        return path

    def test_b3_a_cut_still_fails_and_no_review_overrides_it(self):
        path = self.framed(4.)
        self.assertEqual([(f['check'],f['status']) for f in self.run_it(path)[1]['findings']],[('far plane','fail')])
        result = self.run_it(path,'--review',self.fill())[1]
        self.assertEqual((result['status'],result['approval']['accepted']),('fail',False))

    def test_b3_control_a_clear_still_passes(self):
        path = self.framed(4.6)
        self.assertEqual(self.run_it(path)[1]['findings'],[])
        self.assertEqual(self.run_it(path,'--review',self.fill())[1]['status'],'pass')

    def test_b3_an_allowed_correction_repairs_the_cut(self):
        path = self.change(self.framed(4.),corrections=dict(allow=['clip']))
        drawn,result = self.run_it(path)
        self.assertEqual((drawn,result['corrected'],result['findings']),(['viewv.png']*2,1,[]))
        self.assertGreater(json.loads((self.out/'viewv.json').read_text())['settings']['clip'][1],4.325)

    # ----- B6: the master behind a baked finish is the file on disk -----
    def baked(self):
        """Write a production whose finish was built from box.glb, as variants.py records it."""
        self.plan()
        m = Maker()
        m.box('Body',color=(.9,.3,.2))
        m.save(self.dir/'box-coral.glb')
        m.box('Other',at=(2,0,0))
        m.save(self.dir/'other.glb')
        look = dict(materials=dict(Body=dict(color='#E45938',roughness=.28)))
        base = digest(self.dir/'box.glb')
        coral = dict(look,file='box-coral.glb',sha256=digest(self.dir/'box-coral.glb'),
                     baked=dict(look=hashlib.sha256(json.dumps(look,sort_keys=True,separators=(',',':')).encode()).hexdigest(),base=base))
        other = dict(file='other.glb',sha256=digest(self.dir/'other.glb'))
        path = self.plan(cameras=('front',),outputs=dict(v=STILL))
        return self.change(path,naming='{variant}',products=dict(box=dict(file='box.glb',sha256=base,variants=dict(coral=coral,other=other))))

    def variant(self, path, name, **values):
        data = json.loads(path.read_text())
        v = data['products']['box']['variants'][name]
        v.update(values)
        data['products']['box']['variants'][name] = {k:x for k,x in v.items() if x is not None}
        path.write_text(json.dumps(data))
        return path

    def test_b6_a_replaced_master_stops_everything(self):
        path = self.change(self.baked(),shots=[dict(variants=['coral'])])
        self.run_it(path)
        answers = self.fill()
        self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'pass')
        good = (self.dir/'box.glb').read_bytes()
        m = Maker()
        m.box('Body',(2,1,1))
        m.save(self.dir/'box.glb')
        fresh = self.out.with_name('fresh')
        for name,extra in dict(list=['--list'],resume=[],review=['--review',answers],fresh=['--output',fresh]).items():
            with self.subTest(name),self.assertRaisesRegex(ValueError,'box.glb'):
                result = self.run_it(path,*extra)
                self.fail(f'{name} went on with a stale part: {result}')
        self.assertFalse(fresh.exists())
        (self.dir/'box.glb').unlink()
        with self.assertRaisesRegex(ValueError,'box.glb is missing'):
            self.run_it(path)
        (self.dir/'box.glb').write_bytes(good)
        self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'pass')

    def test_b6_a_cleared_finish_is_still_a_built_file(self):
        path = self.variant(self.baked(),'coral',materials={})
        with self.assertRaisesRegex(ValueError,'built with'):
            produce.Production(path)

    def test_b6_control_a_changed_finish_or_file_is_refused(self):
        path = self.variant(self.baked(),'coral',materials=dict(Body=dict(color='#E45938',roughness=.89)))
        with self.assertRaisesRegex(ValueError,'changed after its GLB was built'):
            produce.Production(path)
        path = self.baked()
        shutil.copy(self.dir/'other.glb',self.dir/'box-coral.glb')
        with self.assertRaisesRegex(ValueError,'box-coral.glb is not the file'):
            produce.Production(path)

    def test_b6_control_a_file_of_its_own_does_not_follow_the_master(self):
        path = self.baked()
        data = json.loads(path.read_text())
        del data['products']['box']['variants']['coral']
        path.write_text(json.dumps(data))
        m = Maker()
        m.box('Body',(2,1,1))
        m.save(self.dir/'box.glb')
        self.assertEqual(list(produce.Production(path).jobs),['other'])
        # A built file that is kept on purpose, without its record, is one too.
        path = self.variant(self.baked(),'coral',materials=None,baked=None)
        self.assertEqual(list(produce.Production(path).jobs),['coral','other'])

    # ----- Coming from RC3 -----
    def test_control_rc3_folders_need_one_normal_run_and_keep_their_approvals(self):
        self.facts = lambda s: {**FINE,'blown':0 if s['exposure']<.9 else .1}
        path = self.plan(cameras=('a','b'),outputs=dict(x=FILM,y=STILL),corrections=dict(allow=['exposure']))
        self.run_it(path)
        answers, log = self.fill(), self.out/'production.jsonl'
        rows = [json.loads(l) for l in log.read_text().splitlines() if l]
        log.write_text('\n'.join(json.dumps({**{k:v for k,v in e.items() if k!='sheet'},'rules':e['rules'][:5]}) for e in rows)+'\n')
        self.assertEqual(self.run_it(path)[0],[])   # judged again, corrected ones too, and nothing is rendered
        self.assertEqual(self.run_it(path,'--review',answers)[1]['status'],'pass')

for name in [n for n in dir(test_delivery.DeliveryTests) if n.startswith('test_')]:
    setattr(Deliveries,name,None)   # they run in test_delivery.py

class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    # ----- B2: single checks -----
    def judge(self, source, out, *extra):
        printed = io.StringIO()
        with patch.object(sys,'argv',['qc.py',str(source),'--output',str(out),'--policy','cinematic',*map(str,extra)]), \
             contextlib.redirect_stdout(printed),contextlib.redirect_stderr(io.StringIO()):
            qc.main()
        return json.loads(printed.getvalue())

    def still(self, color=120, name='a'):
        path = self.dir/f'{name}.png'
        picture((64,48),(color,90,60),(8,6,56,42)).save(path)
        path.with_suffix('.json').write_text(json.dumps(dict(settings={**DEFAULT,'size':[64,48]},png=dict(sha256=digest(path)),model=None,hdr=None,
                                                             observed=dict(subject=FINE))))
        return path

    def test_b2_a_single_check_never_replaces_a_strangers_file(self):
        cases = dict(sheet=('sheet.jpg',lambda p: note(p,'Publication layout')),
                     report=('report.json',lambda p: p.write_text('{"notes": "Keep client feedback"}',encoding='utf-8-sig')),
                     temporary=('.review.json',lambda p: p.write_text('{"notes": "Mine"}')),
                     other_temporary=('.report.json',lambda p: p.write_text('{"notes": "Mine"}')))
        for name,(file,make) in cases.items():
            with self.subTest(name):
                out = self.dir/name
                out.mkdir()
                make(out/file)
                before = (out/file).read_bytes()
                with contextlib.suppress(ValueError):   # a refusal is fine, and so is another name
                    self.judge(self.still(),out)
                self.assertEqual(holders(out,before),[file])

    def test_b2_notes_on_the_sheet_of_a_single_check_are_kept(self):
        out = self.dir/'check'
        self.judge(self.still(),out)
        good, mine = (out/'sheet.jpg').read_bytes(), note(out/'sheet.jpg')
        self.judge(self.still(),out)
        self.assertEqual((out/'sheet.jpg').read_bytes(),good)
        self.assertEqual(len(holders(out,mine)),1,'the notes are gone')

    def test_b2_control_a_single_check_repeats(self):
        out = self.dir/'check'
        self.judge(self.still(),out)
        form = json.loads((out/'review.json').read_text())
        for q in form['questions']:
            q['verdict'] = 'pass'
        (self.dir/'yes.json').write_text(json.dumps(form))
        for _ in range(2):
            self.assertEqual(self.judge(self.still(),out,'--review',self.dir/'yes.json')['status'],'pass')
        self.assertEqual(self.judge(self.still(121),out,'--review',self.dir/'yes.json')['status'],'review')   # another picture, another sheet
        self.assertEqual(sorted(p.name for p in out.glob('*.jpg')),['sheet.jpg'])

    @unittest.skipUnless(shutil.which('ffmpeg'),'needs FFmpeg')
    def test_b2_a_video_never_replaces_a_strangers_hidden_file(self):
        folder = self.dir/'f'
        folder.mkdir()
        for i in range(3):
            picture((64,48),(40*i,90,60)).save(folder/f'frame_{i:04d}.png')
        (self.dir/'.film.mp4').write_bytes(b'mine')
        animate.encode(shutil.which('ffmpeg'),folder,range(3),3,1,self.dir/'film.mp4')
        self.assertEqual((self.dir/'.film.mp4').read_bytes() if (self.dir/'.film.mp4').exists() else None,b'mine')
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()),['.film.mp4','f','film.mp4'])

    # ----- B4: a film is checked at the times it was rendered -----
    def film(self, far, motion=(0,1), **options):
        """Check a film in which an insert recedes past 4 m at the end of a one-second clip. Returns (times, {check: frames})."""
        m = Maker()
        m.camera('Lens',60,near=.05,far=far)
        base = m.node('Display')
        m.box('Rim',(2,.24,.15),(0,.88,-3),base)
        m.move(m.box('Insert',(.9,.9,.15),parent=base),'translation',list(motion),[[0,0,-2.9],[0,0,-4.25]])
        g = Glb(m.save(self.dir/'a.glb'))
        args = SimpleNamespace(**{**dict(motion=None,fps=4,duration=None,include_end=None,frames=None),**options})
        clip = animate.clip_length(g.path)[0]
        count,span,times = animate.sequence(args,{},clip)   # what the renderer does
        record = dict(settings={**DEFAULT,'camera':'Lens','clip':[.05,far],'framing':dict(subject='Display')},
                      animation=dict(motion='clips',seconds=args.duration,clipSeconds=clip,fps=args.fps,frames=[span.start,span.stop],
                                     sequence=count,includeEnd=args.include_end))
        report = qc.Report('cinematic')
        qc.check_path(report,g,record)
        return [t for _,t in times],{f['check']:f.get('where') for f in report.findings}

    def test_b4_a_cut_on_the_included_end_pose_is_found(self):
        times,found = self.film(4.,include_end=True)
        self.assertEqual((len(times),.99<times[-1]<1),(5,True))
        self.assertEqual(found,{'far plane':[4]})

    def test_b4_an_end_pose_in_part_of_a_sequence(self):
        self.assertEqual(self.film(4.,include_end=True,frames='3:5')[1],{'far plane':[4]})

    def test_b4_control_earlier_cut_clear_film_and_ordinary_loop(self):
        self.assertEqual(self.film(3.7,include_end=True)[1]['far plane'][0],3)
        self.assertEqual(self.film(4.6,include_end=True)[1],{})
        self.assertEqual(self.film(4.)[1],{})                     # the end pose is not part of the film
        self.assertEqual(self.film(4.,duration=2)[1],{})
        self.assertEqual(self.film(3.7)[1],{'far plane':[3]})
        self.assertEqual(self.film(3.7,duration=2)[1],{'far plane':[3,7]})

    def test_b4_frames_that_are_not_delivered_do_not_count(self):
        self.assertEqual(self.film(3.7,include_end=True,frames='0:3')[1],{})

    def test_b4_every_length_is_checked_at_the_rendered_times(self):
        real = Glb.pose
        for options in (dict(include_end=True),dict(include_end=True,duration=.5),dict(include_end=True,duration=2),dict(include_end=True,fps=29.97),
                        dict(duration=2.5),dict(frames='1:3'),dict(include_end=True,frames='2:5')):
            with self.subTest(options):
                seen = []
                def pose(g, times):
                    seen.append([float(t) for t in times])
                    return real(g,times)
                with patch.object(Glb,'pose',pose):
                    times = self.film(4.6,**options)[0]
                self.assertTrue(seen)
                for used in seen:
                    self.assertEqual(used,times)

    # ----- B5: every visible part counts in the floating check -----
    def product(self, cap=1., shape=None, weight=0., keys=(0.,1.), body=True, skin=False, strip=False, lines=False, copies=None, **node):
        """Return the floating result of a 1 m body with a cap. At cap=.75 it sits, and at 1. it floats by 0.25 m."""
        m = Maker()
        i = m.box('Cap',(.35,.5,.35),(0,0 if skin or copies else cap,0),**node)
        if body:
            m.box('Body',(.47,1,.47))
        part = m.doc['meshes'][0]['primitives'][0]
        if shape is not None:
            part['targets'] = [dict(POSITION=m.array(np.tile([0.,shape,0.],(36,1)),'VEC3',True))]
            m.doc['meshes'][0]['weights'] = [weight]
            m.doc['animations'] = [dict(name='Lift',channels=[dict(sampler=0,target=dict(node=i,path='weights'))],
                samplers=[dict(input=m.array([0.,1.],'SCALAR',True),output=m.array(list(keys),'SCALAR'))])]
        if skin:
            joint = m.node('Joint',translation=[0,cap,0])
            part['attributes'].update(JOINTS_0=m.array(np.zeros((36,4),np.uint32),'VEC4'),WEIGHTS_0=m.array(np.tile([1.,0,0,0],(36,1)),'VEC4'))
            joints = m.doc['accessors'][part['attributes']['JOINTS_0']]
            joints.update(componentType=5123,bufferView=m.view(np.zeros((36,4),'<u2').tobytes()))
            m.doc['skins'] = [dict(joints=[joint])]
            m.doc['nodes'][i].update(skin=0,translation=[0,9,0])   # a skin ignores the place of its own node
        if strip:
            part['mode'], part['indices'] = 5, m.array(FACES.ravel(),'SCALAR')
            part['attributes'] = dict(POSITION=m.array((CORNERS*(.35,.5,.35)+(0,cap,0)).astype(np.float32),'VEC3',True))
        if lines:
            part['mode'] = 1
        if copies:
            m.doc['nodes'][i]['extensions'] = dict(EXT_mesh_gpu_instancing=dict(attributes=dict(TRANSLATION=m.array(np.array(copies,float),'VEC3'))))
        report = qc.Report('catalog')
        qc.check_asset(report,m.save(self.dir/'p.glb'),DEFAULT)
        gap = next((f['measured'] for f in report.findings if f['check']=='floating'),None)
        return gap,'floating' in report.passed,[s['check'] for s in report.skipped]

    def test_b5_an_animated_cap_floats_like_a_rigid_one(self):
        rigid = self.product()
        self.assertEqual(rigid,(.1429,False,[]))
        self.assertEqual(self.product(shape=.075),rigid)
        self.assertEqual(self.product(shape=.075,parent=None,translation=[0,0,0],scale=[1,1,1]),rigid)

    def test_b5_weights_count_as_the_still_shows_them(self):
        self.assertEqual(self.product(cap=.75,shape=.25,keys=(1.,0.)),(.1429,False,[]))   # the clip starts with the cap lifted
        self.assertEqual(self.product(cap=1.,shape=-.25,keys=(1.,0.)),(None,True,[]))      # and here with the cap on
        self.assertEqual(self.product(cap=.75,shape=.25,weight=1.),(None,True,[]))         # the clip, not the file's rest pose, decides

    def test_b5_skins_strips_and_instances_count(self):
        self.assertEqual(self.product(skin=True),(.1429,False,[]))
        self.assertEqual(self.product(cap=.75,skin=True),(None,True,[]))
        self.assertEqual(self.product(strip=True),(.1429,False,[]))
        self.assertEqual(self.product(copies=[[0,.75,0],[0,1.5,0]])[0],.1111)

    def test_b5_a_model_of_shape_keys_alone_is_measured(self):
        self.assertEqual(self.product(shape=.075,body=False),(None,True,[]))

    def test_b5_what_cannot_be_measured_never_passes(self):
        self.assertEqual(self.product(lines=True),(None,False,['floating']))
        self.assertEqual(self.product(lines=True,body=False),(None,False,['floating']))

    def test_b5_control_a_seated_cap_passes(self):
        for values in ({},dict(shape=.075),dict(strip=True)):
            self.assertEqual(self.product(cap=.75,**values),(None,True,[]))

    def test_b5_control_bending_scenery_stays_out_of_clearance(self):
        m = Maker()
        craft = m.node('Craft')
        m.box('Body',parent=craft)
        m.move(craft,'translation',[0,1],[[-1,0,0],[1,0,0]])
        m.camera('Chase',translation=[0,0,6],near=.1)
        flag = m.box('Flag',(.1,1,1),(0,0,-1.2))
        m.doc['meshes'][-1]['primitives'][0]['targets'] = [dict(POSITION=m.array(np.tile([0.,.1,0.],(36,1)),'VEC3',True))]
        m.doc['animations'].append(dict(name='Wave',channels=[dict(sampler=0,target=dict(node=flag,path='weights'))],
                                        samplers=[dict(input=m.array([0.,1.],'SCALAR',True),output=m.array([0.,1.],'SCALAR'))]))
        report = qc.Report('cinematic')
        qc.check_path(report,Glb(m.save(self.dir/'a.glb')),dict(settings={**DEFAULT,'camera':'Chase','framing':dict(subject='Craft')},
                      animation=dict(fps=8,sequence=8,frames=[0,8],seconds=1,clipSeconds=1,includeEnd=False,motion='clips')))
        self.assertEqual([s['check'] for s in report.skipped],['clearance of bending parts'])
        self.assertIn('Flag',report.skipped[0]['why'])

if __name__=='__main__':
    unittest.main()
