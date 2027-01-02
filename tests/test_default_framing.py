"""An empty framing object measures the whole model, including clipping planes."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'skills/export-viewer/scripts'), str(ROOT/'tests')]
import qc
from glb import Glb
from render import DEFAULT
from samples import Maker


class WholeModelDepth(unittest.TestCase):
    def test_default_subject_for_stills_and_included_endpoints(self):
        with tempfile.TemporaryDirectory() as folder:
            model = Maker()
            model.camera('Lens', 60, near=.05, far=4)
            part = model.box('Insert', (.9, .9, .15))
            model.move(part, 'translation', [0, 1], [[0, 0, -4.25], [0, 0, -3.25]])
            scene = Glb(model.save(Path(folder) / 'part.glb'))
            settings = {**DEFAULT, 'camera': 'Lens', 'framing': {}}
            film = dict(motion='clips', seconds=1, clipSeconds=1, fps=4, sequence=5, includeEnd=True)
            for animation, expected in ((None, [0]), (film, [0, 1])):
                with self.subTest(animation=animation):
                    report = qc.Report('cinematic')
                    qc.check_path(report, scene, dict(settings=settings, animation=animation))
                    self.assertEqual([f['where'] for f in report.findings if f['check']=='far plane'], [expected])
