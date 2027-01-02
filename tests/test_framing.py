"""Check the GLB sampler and the framing solver against known positions. Needs NumPy, not a browser."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'skills/export-viewer/scripts'),str(ROOT/'tests')]
import framing
from glb import Glb, outline
from samples import Maker, passing

def shot(**changes):
    return {**dict(size=[1600,900],camera='Chase',sun=None,framing=dict(subject='Craft',exclude='Flame')),**changes}

class FramingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.times = np.arange(60)/30

    def plan(self, path, loop=False, size=(1600,900), **settings):
        s = shot(size=list(size))
        s['framing'] = {**s['framing'],**settings}
        return framing.plan(s,path,self.times,30,loop)

    def test_pose_follows_parents_and_every_kind_of_key(self):
        m = Maker()
        top = m.node('Top',translation=[1,0,0])
        arm = m.node('Arm',top)
        m.box('Tip',at=(0,0,0),parent=arm,translation=[0,2,0])
        half = np.sin(np.pi/4)
        m.move(arm,'rotation',[0,1],[[0,0,0,1],[0,0,half,half]])           # a quarter turn about Z
        m.move(top,'translation',[0,1],[[1,0,0],[3,0,0]],'STEP')
        g = Glb(m.save(self.dir/'a.glb'))
        world = g.pose([0,.5,.999999])(g.find('tip')[0])
        self.assertTrue(np.allclose(world[0,:3,3],[1,2,0],atol=1e-5))
        self.assertTrue(np.allclose(world[1,:3,3],[1-2*half,2*half,0],atol=1e-5))
        self.assertTrue(np.allclose(world[2,:3,3],[-1,0,0],atol=1e-4))
        with self.assertRaisesRegex(ValueError,'No part is named'):
            g.find('Missing*')

    def test_cubic_keys_match_the_gltf_formula(self):
        m = Maker()
        box = m.box('Box')
        keys = [[[0]*3,[0]*3,[3,0,0]],[[0,0,0],[1,0,0],[0]*3]]   # in, value, out for two keys
        m.move(box,'translation',[0,1],np.array(keys).reshape(-1,3),'CUBICSPLINE')
        at = Glb(m.save(self.dir/'a.glb')).pose([.5])(0)[0,0,3]
        self.assertAlmostEqual(at,.5+.125*3,5)

    def test_outline_keeps_the_silhouette(self):
        v = np.random.default_rng(1).normal(size=(40000,3))
        v /= np.linalg.norm(v,axis=1,keepdims=True)
        few = outline(v)
        self.assertLess(len(few),2001)
        for way in np.random.default_rng(2).normal(size=(50,3)):
            way /= np.linalg.norm(way)
            self.assertGreater((few@way).max(),(v@way).max()-.002)

    def test_measures_known_margins(self):
        m = Maker()
        m.box('Craft',(2,1,1e-6))
        m.camera('Chase',90,translation=[0,0,4])
        path = m.save(self.dir/'a.glb')
        s = shot(size=[1000,1000],framing=dict(subject='Craft'))
        report = framing.plan(s,path)[2]
        self.assertTrue(np.allclose(report['margins'][0],[.375,.375,.4375,.4375],atol=1e-5))

    def test_correction_removes_cropping_with_the_least_turn(self):
        path = passing(self.dir/'a.glb',3)
        _,aim,report = self.plan(path,margin=.05,smooth=.5)
        self.assertGreater(report['before']['cropped_frames'],3)
        self.assertEqual(report['before']['side'],'bottom')
        self.assertTrue(report['fits'])
        self.assertEqual(report['after']['cropped_frames'],0)
        self.assertAlmostEqual(report['after']['margin'],.05,3)
        turn = np.array(aim['turn'])
        self.assertTrue((turn[:,0]<=1e-6).all())               # only ever downward, toward the subject
        self.assertEqual(np.abs(turn[:5]).max(),0)             # untouched where nothing was wrong
        self.assertIsNone(aim['fov'])
        # A wider window moves the camera more slowly and never further.
        slow = self.plan(path,margin=.05,smooth=1.5)[2]
        self.assertLess(slow['fastest_turn_deg_s'],report['fastest_turn_deg_s'])
        self.assertAlmostEqual(slow['largest_turn_deg'],report['largest_turn_deg'],2)

    def test_sideways_and_both_ways_at_once(self):
        m = Maker()
        m.box('Craft',(1,1,1),translation=[5,2.4,0])
        m.camera('Chase',40,translation=[0,0,8])
        _,aim,report = framing.plan(shot(framing=dict(subject='Craft',margin=.05)),m.save(self.dir/'a.glb'))
        self.assertTrue(report['fits'])
        self.assertGreaterEqual(report['after']['margin'],.0499)
        pitch,yaw = aim['turn'][0]
        self.assertGreater(pitch,0)
        self.assertLess(yaw,0)

    def test_limits_and_lens(self):
        path = passing(self.dir/'a.glb',3)
        _,aim,report = self.plan(path,margin=.05,limit=2)
        self.assertFalse(report['fits'])
        self.assertAlmostEqual(np.abs(aim['turn']).max(),2,4)
        m = Maker()
        m.box('Craft',(1,8,1))
        m.camera('Chase',40,translation=[0,0,8])
        big = m.save(self.dir/'b.glb')
        s = shot(framing=dict(subject='Craft',margin=.05))
        self.assertFalse(framing.plan(s,big)[2]['fits'])
        s['framing']['widen'] = 30
        _,aim,report = framing.plan(s,big)
        self.assertTrue(report['fits'])
        self.assertGreater(aim['fov'],40)
        self.assertLessEqual(aim['fov'],70)

    def test_loop_has_no_seam(self):
        path = passing(self.dir/'a.glb',3)
        g = Glb(path)
        need = np.zeros(60)
        need[[0,1,2,58,59]] = [5,4,2,2,4]
        eased = framing.ease(need,15,True)
        self.assertTrue((eased>=need-1e-9).all())
        self.assertLess(abs(eased[0]-eased[-1]),1)
        self.assertEqual(g.clips(),[('Clip 1',2.0)])

    # ----- Both axes, depth and motion. Most cases come from an independent review -----
    def cube(self, at, size=.02, fov=60, near=.1, far=100, clip=None, limit=20):
        """Return the plan for a still cube seen from the origin for two seconds, in a square frame."""
        m = Maker()
        m.box('Craft',(size,)*3,translation=list(at))
        m.camera('Chase',fov,near=near,far=far)
        s = shot(size=[1080,1080],clip=clip,framing=dict(subject='Craft',margin=.04,limit=limit))
        return framing.plan(s,m.save(self.dir/'cube.glb'),self.times,30,False)[1:]

    def test_limit_counts_both_axes_together(self):
        aim,report = self.cube([1,1,-1])
        pitch,yaw = np.radians(aim['turn']).T
        turn = np.degrees(np.arccos(np.cos(pitch)*np.cos(yaw))).max()
        self.assertTrue(report['fits'])
        self.assertLessEqual(turn,18.535)      # a known turn that fits. One axis after the other needs 20.7
        self.assertAlmostEqual(report['largest_turn_deg'],turn,2)
        self.assertEqual(report['method'],'both axes together')
        self.assertGreaterEqual(report['after']['margin'],.0399)
        # Below what it takes, it stops at the limit and says so.
        aim,report = self.cube([1,1,-1],limit=15)
        self.assertEqual((report['framed'],report['fits']),(False,False))
        self.assertLessEqual(report['largest_turn_deg'],15.001)

    def test_joint_turn_matches_a_search_over_all_turns(self):
        for at,size in (((1,1,-1),.02),((-1.1,.8,-1),.3),((.7,-1.2,-1.1),.25)):
            m = Maker()
            m.box('Craft',(size,)*3,translation=list(at))
            m.camera('Chase',60)
            g = Glb(m.save(self.dir/'a.glb'))
            one = framing.View(g,'Chase',g.find('Craft'),[0.],[1600,900])
            found = np.linalg.norm(framing.nearest(one,one.fov,.05,np.zeros((1,2)),np.zeros((1,2)),np.radians(60))[0])
            side = np.radians(np.linspace(-50,50,201))
            grid = np.stack(np.meshgrid(side,side),-1).reshape(-1,2)
            grid = grid[np.linalg.norm(grid,axis=1)<found-np.radians(.05)]   # every clearly smaller turn
            many = framing.View(g,'Chase',g.find('Craft'),np.zeros(len(grid)),[1600,900])
            self.assertLess(many.margins(framing.unbend(grid))[0].min(1).max(),.05)

    def test_one_axis_stays_one_axis(self):
        for at,still in (((0,1,-1),1),((1,0,-1),0)):
            aim,report = self.cube(at)
            self.assertTrue(report['fits'])
            self.assertEqual(np.abs(np.array(aim['turn'])[:,still]).max(),0)
            self.assertEqual(report['method'],'one axis after the other')

    def crossing(self, name='a.glb'):
        """A craft circles through two corners of the frame. The clip closes, and its worst point is at the seam."""
        m = Maker()
        craft = m.node('Craft')
        m.box('Body',(.8,.6,.8),parent=craft)
        m.camera('Chase',40,translation=[0,0,8])
        k = np.linspace(0,2,41)
        m.move(craft,'translation',k,np.stack([6.2*np.cos(np.pi*k),3.4*np.cos(np.pi*k),0*k],1))
        return m.save(self.dir/name)

    def test_speed_includes_the_loop_seam(self):
        _,aim,report = self.plan(self.crossing(),loop=True,margin=.05,smooth=.5,limit=40,exclude=None)
        self.assertTrue(report['fits'])
        p,y = np.radians(aim['turn']).T
        f = np.stack([-np.sin(y)*np.cos(p),np.sin(p),-np.cos(y)*np.cos(p)],1)
        step = np.degrees(np.arccos((f*np.roll(f,-1,0)).sum(1).clip(-1,1)))*30
        self.assertAlmostEqual(report['fastest_turn_deg_s'],step.max(),1)
        self.assertAlmostEqual(report['loop_seam_deg_s'],step[-1],1)
        self.assertLessEqual(step[-1],step.max())
        # Without a loop, a jump from the last turn to the first does not count.
        turn = np.zeros((10,2))
        turn[-1,0] = np.radians(3)
        turn[-2,0] = np.radians(2)
        self.assertEqual(framing.motion(turn,10,False)['loop_seam_deg_s'],None)
        self.assertAlmostEqual(framing.motion(turn,10,False)['fastest_turn_deg_s'],20,2)
        self.assertAlmostEqual(framing.motion(turn,10,True)['fastest_turn_deg_s'],30,2)
        self.assertAlmostEqual(framing.motion(turn,10,True)['loop_seam_deg_s'],30,2)

    def test_speed_is_an_angle_between_directions(self):
        # Yaw far up turns the view less than its number says, but rolls the picture.
        up = np.radians(60)
        facts = framing.motion(np.radians([[60,0],[60,10]]),1,False)
        flat = np.degrees(np.arccos(np.sin(up)**2+np.cos(up)**2*np.cos(np.radians(10))))
        self.assertAlmostEqual(facts['fastest_turn_deg_s'],flat,2)
        self.assertAlmostEqual(facts['fastest_rotation_deg_s'],10,2)

    def test_joint_path_is_smoother_than_one_axis_after_the_other(self):
        path = self.crossing()
        view = framing.View(Glb(path),'Chase',framing.subject(Glb(path),dict(subject='Craft')),self.times,[1600,900])
        a = framing.stepwise(view,.05,np.radians(40),15,0,True)
        b = framing.joint(view,.05,np.radians(40),15,0,True)
        self.assertTrue(b[3])
        self.assertEqual(b[2],15)   # the whole window that was asked for
        self.assertLess(framing.motion(b[0],30,True)['hardest_start_deg_s2'],framing.motion(a[0],30,True)['hardest_start_deg_s2'])

    def test_plane_vectors_and_turns_agree(self):
        turn = np.random.default_rng(3).uniform(-1,1,(200,2))
        self.assertTrue(np.allclose(framing.unbend(framing.bend(turn)),turn,atol=1e-9))
        self.assertTrue(np.allclose(np.linalg.norm(framing.bend(turn),axis=1),np.arccos(np.cos(turn[:,0])*np.cos(turn[:,1]))))
        self.assertTrue(np.allclose(framing.forward(turn),framing.turned(turn)[:,:3,:3]@[0,0,-1]))

    def test_depth_limits(self):
        whole = dict(clipped_frames=0,partly_clipped_frames=0)
        for name,at,args,expected in (
                ('inside',(0,0,-1),{},whole),
                ('before an explicit near plane',(0,0,-1),dict(clip=[1.5,100]),dict(clipped_frames=60,partly_clipped_frames=0)),
                ('beyond the GLB far plane',(0,0,-150),{},dict(clipped_frames=60,partly_clipped_frames=0)),
                ('the shot moves the far plane',(0,0,-150),dict(clip=[.1,200]),whole),
                ('before the GLB near plane',(0,0,-1),dict(near=2),dict(clipped_frames=60,partly_clipped_frames=0)),
                ('cut by the near plane',(0,0,-1),dict(clip=[1,100]),dict(clipped_frames=0,partly_clipped_frames=60)),
                ('cut by the far plane',(0,0,-1),dict(clip=[.1,1]),dict(clipped_frames=0,partly_clipped_frames=60))):
            with self.subTest(name):
                _,report = self.cube(at,**args)
                self.assertTrue(report['framed'])   # the edges are fine in every case
                self.assertEqual({k:report['depth'][k] for k in whole},expected)
                self.assertEqual(report['fits'],expected==whole)
                self.assertEqual(report['occlusion'],'not measured')

    def test_depth_counts_along_the_corrected_view(self):
        # Off axis the cube is 1 m deep. Once the camera faces it, it is 1.3 m away.
        _,report = self.cube([1,0,-1],clip=[1.1,100])
        self.assertTrue(report['fits'])
        self.assertGreater(report['depth']['nearest_m'],1.1)
        self.assertLess(report['nearest_m'],1.1)
        _,report = self.cube([1,0,-1],clip=[.1,1.1])
        self.assertEqual((report['framed'],report['fits'],report['depth']['clipped_frames']),(True,False,60))

    def test_camera_scale_does_not_change_depth(self):
        m = Maker()
        m.box('Craft',(1,1,1),translation=[0,0,-10])
        m.camera('Chase',60,scale=[2,2,2])
        report = framing.plan(shot(framing=dict(subject='Craft')),m.save(self.dir/'a.glb'))[2]
        self.assertAlmostEqual(report['depth']['nearest_m'],9.5,3)

    def test_ambiguous_names_are_refused(self):
        m = Maker()
        m.box('Same',translation=[0,0,0],parent=m.node('Craft'))
        m.box('Same',translation=[2,0,0])
        m.camera('Chase',translation=[0,0,8])
        with self.assertRaisesRegex(ValueError,'own names'):
            framing.plan(shot(framing=dict(subject='Craft')),m.save(self.dir/'a.glb'))

if __name__=='__main__':
    unittest.main()
