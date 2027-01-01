"""Run with EXPORT_VIEWER_RUNTIME set to a directory made by prepare.py."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ANIMATE = ROOT / 'skills' / 'export-viewer' / 'scripts' / 'animate.py'
RUNTIME = os.environ.get('EXPORT_VIEWER_RUNTIME')


def triangle(path):
    """A tiny asymmetric mesh keeps frame rendering faster than the download limit."""
    data = struct.pack('<9f', -1, 0, 0, 1, 0, 0, -.5, 1, .5)
    model = dict(asset={'version': '2.0'}, scene=0, scenes=[{'nodes': [0]}],
                 nodes=[{'mesh': 0}], meshes=[{'primitives': [{'attributes': {'POSITION': 0}}]}],
                 buffers=[{'byteLength': len(data)}], bufferViews=[{'buffer': 0, 'byteLength': len(data)}],
                 accessors=[dict(bufferView=0, componentType=5126, count=3, type='VEC3',
                                 min=[-1, 0, 0], max=[1, 1, .5])])
    doc = json.dumps(model).encode()
    doc += b' ' * (-len(doc) % 4)
    path.write_bytes(struct.pack('<4sIII4s', b'glTF', 2, 28 + len(doc) + len(data), len(doc), b'JSON')
                     + doc + struct.pack('<I4s', len(data), b'BIN\0') + data)


@unittest.skipUnless(RUNTIME, 'Set EXPORT_VIEWER_RUNTIME to run Chromium rendering tests')
class AnimationCaptureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def render_frames(self, model, shot, count, *args):
        out = self.work / 'frames'
        run = subprocess.run([sys.executable, '-B', str(ANIMATE), '--runtime', RUNTIME,
                              '--software', '--model', str(model), '--output', str(out),
                              '--shot', json.dumps(shot), '--timeout', '60', *args],
                             capture_output=True, text=True, timeout=240)
        self.assertEqual(run.returncode, 0, run.stderr[-1200:])
        frames = sorted(out.glob('frame_*.png'))
        self.assertEqual([p.name for p in frames], [f'frame_{i:04d}.png' for i in range(count)])
        for path in frames:
            with Image.open(path) as im:
                self.assertEqual(im.size, tuple(shot['size']))
                im.verify()
        return frames

    def test_clip_and_neutral_tone(self):
        # Both actions issue key events. The viewer needs a DOM node as the event target.
        frames = self.render_frames(ROOT / 'examples' / 'locator_physics_drop.glb',
                                    dict(size=[320, 180], tone='neutral'), 5, '--fps', '2')
        self.assertEqual(len({p.read_bytes() for p in frames}), 5)

    def test_fast_turntable_delivers_every_frame(self):
        # A burst of more than ten PNG downloads used to stall while waiting for frame 11.
        model = self.work / 'triangle.glb'
        triangle(model)
        self.render_frames(model, dict(size=[120, 120], ground='off'), 40,
                           '--motion', 'turntable', '--duration', '1', '--fps', '40')
