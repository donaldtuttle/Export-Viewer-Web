"""Exercise timeline replay without launching Chromium. Requires the skill's Python packages."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills' / 'export-viewer' / 'scripts'))
import animate


def options(**overrides):
    values = dict(motion=None, fps=None, duration=None, frames=None, include_end=None)
    return argparse.Namespace(**{**values, **overrides})


class ReplayTests(unittest.TestCase):
    def test_legacy_turntable_from_static_model(self):
        args = options()
        old = dict(motion='turntable', fps=2, seconds=1, frames=[0, 2], sequence=2)
        count, span, times = animate.sequence(args, old, 0)
        self.assertEqual((args.motion, args.fps, args.duration, args.include_end),
                         ('turntable', 2, 1, False))
        self.assertEqual((count, span, times), (2, range(2), [(0, 0), (1, .5)]))

    def test_legacy_partial_clip_with_last_pose(self):
        args = options()
        old = dict(motion='clips', fps=24, seconds=2, frames=[47, 49], sequence=49)
        count, span, times = animate.sequence(args, old, 2)
        self.assertTrue(args.include_end)
        self.assertEqual((count, span), (49, range(47, 49)))
        self.assertEqual(times, [(47, 47 / 24), (48, 2 * (1 - 1e-6))])

    def test_override_full_sequence_and_clear_partial_range(self):
        for selected, override in (([0, 61], None), ([40, 50], ':')):
            with self.subTest(selected=selected):
                old = dict(motion='orbit', fps=30, seconds=2, includeEnd=True,
                           frames=selected, sequence=61)
                args = options(fps=4, duration=1, include_end=False, frames=override)
                count, span, times = animate.sequence(args, old, 0)
                self.assertEqual((count, span, times[-1]), (4, range(4), (3, .75)))

    def test_still_or_new_shot_defaults(self):
        args = options()
        self.assertEqual(animate.sequence(args, {}, 2)[0], 30)
        self.assertEqual((args.motion, args.fps, args.duration), ('clips', 15, 2))
        with self.assertRaisesRegex(ValueError, 'no animation'):
            animate.sequence(options(), {}, 0)

    def test_invalid_timeline_is_rejected(self):
        for invalid in (None, {'fps': True}, {'fps': 0}, {'seconds': float('inf')},
                        {'motion': 'unknown'}, {'includeEnd': 'false'}, {'sequence': -1},
                        {'frames': [2, 1]}, {'frames': [0, 999]}, {'frames': [False, 2]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                animate.sequence(options(), invalid, 2)

    def test_demo_round_trip_and_explicit_overrides(self):
        # Use the real bundled model, HDR, CLI parser and JSON writer. Stub only the
        # browser so that this runs with no network or browser.
        def invoke(folder, *extra):
            command = ['animate.py', '--runtime', str(ROOT), '--demo', '--output', str(folder), *extra]
            with patch.object(sys, 'argv', command), contextlib.redirect_stdout(io.StringIO()):
                animate.main()
            return json.loads((folder / 'animation.json').read_text(encoding='utf-8'))

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(animate, 'run', return_value=({}, {}, [])) as render:
            root = Path(tmp)
            first = invoke(root / 'a', '--motion', 'turntable', '--fps', '8', '--duration', '2',
                           '--include-end', '--frames', '14:17', '--shot', '{"azimuth":45}')
            replay = ('--replay', str(root / 'a' / 'animation.json'))
            again = invoke(root / 'b', *replay)
            self.assertEqual(first, again)
            self.assertEqual(render.call_args.args[4], [(14, 1.75), (15, 1.875), (16, 2)])
            changed = invoke(root / 'c', *replay, '--motion', 'orbit', '--fps', '4', '--duration', '1',
                             '--no-include-end', '--frames', '1:3', '--shot', '{"exposure":2}')
            motion = changed['animation']
            self.assertEqual((motion['motion'], motion['fps'], motion['seconds'], motion['includeEnd'],
                              motion['frames'], motion['sequence']), ('orbit', 4, 1, False, [1, 3], 4))
            self.assertEqual(render.call_args.args[4], [(1, .25), (2, .5)])
            self.assertEqual((changed['settings']['azimuth'], changed['settings']['exposure']), (45, 2))


if __name__ == '__main__':
    unittest.main()
