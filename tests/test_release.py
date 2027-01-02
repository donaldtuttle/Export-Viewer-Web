"""Guard the public package, current viewer and archived replay contract."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'export-viewer'
sys.path.insert(0, str(SKILL / 'scripts'))
import prepare
from render import read_replay


class ReleaseTests(unittest.TestCase):
    def test_version_agreement(self):
        version = (ROOT / 'VERSION').read_text().strip()
        self.assertRegex(version, r'^\d+\.\d+\.\d+$')
        self.assertEqual(prepare.VERSION, version)
        for path in (ROOT / 'index.html', ROOT / prepare.APP):
            data = path.read_text(encoding='utf-8')
            self.assertIn(f'<title>Export Viewer v{version}</title>', data)
            self.assertIn(f'<meta name="application-version" content="{version}">', data)
        for name in ('README.md', 'CHANGELOG.md', 'docs/guide.md', 'Hosting_the_WebGL_Viewer.txt',
                     'skills/export-viewer/SKILL.md'):
            self.assertIn('v' + version, (ROOT / name).read_text(encoding='utf-8'), name)
        self.assertIn('/tree/' + prepare.REV, (ROOT / 'README.md').read_text(encoding='utf-8'))
        for name in ('CHANGELOG.md', 'skills/export-viewer/SKILL.md'):
            self.assertIn('kill ' + prepare.SKILL_VERSION, (ROOT / name).read_text(encoding='utf-8'), name)

    def test_upload_holds_every_file_of_the_skill(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        from package_skill import FILES
        here = {p.relative_to(SKILL).as_posix() for p in SKILL.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
        self.assertEqual(here, set(FILES))

    def test_viewer_and_assets_match_the_skill(self):
        self.assertEqual(prepare.viewer_revision(ROOT), prepare.REV)
        for name, checksum in prepare.CHECKS.items():
            self.assertEqual(prepare.digest(ROOT / name), checksum, name)
        source = (ROOT / prepare.APP).read_text(encoding='utf-8')
        for package, version in prepare.PACKAGES.items():
            self.assertIn('/npm/' + package + '@' + version + '/', source)

    def test_javascript_parses(self):
        source = (ROOT / prepare.APP).read_text(encoding='utf-8')
        module = source.split('<script type="module">', 1)[1].split('</script>', 1)[0]
        subprocess.run(['node', '--input-type=module', '--check'], input=module.encode(), check=True)
        subprocess.run(['node', '--check', str(SKILL / 'scripts/direct.js')], check=True)

    def test_pinned_replay_only(self):
        for revision in (prepare.REV, prepare.LEGACY_REV):
            record = dict(schema=prepare.SCHEMA, viewer=revision)
            self.assertEqual(prepare.record_revision(record), revision)
        for bad in (None, {}, {'schema': 'unknown', 'viewer': prepare.REV},
                    {'schema': prepare.SCHEMA, 'viewer': 'main'},
                    {'schema': prepare.SCHEMA, 'viewer': []}):
            with self.assertRaises(ValueError):
                prepare.record_revision(bad)

    def test_reject_unverified_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp)
            (runtime / prepare.APP).write_bytes(b'<html>unexpected</html>')
            with self.assertRaisesRegex(ValueError, 'modified'):
                prepare.verified(runtime, prepare.APP)

    def test_replay_requires_matching_renderer_and_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = Namespace(replay=Path(tmp) / 'record.json', hdr=None)
            record = dict(schema=prepare.SCHEMA, viewer=prepare.LEGACY_REV,
                          model={'sha256': 'wrong'}, hdr={'sha256': prepare.CHECKS[prepare.STUDIO]})
            args.replay.write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError, 'Viewer mismatch'):
                read_replay(args, prepare.REV, ROOT / prepare.DEMO, ROOT / prepare.STUDIO)
            with self.assertRaisesRegex(ValueError, 'same GLB'):
                read_replay(args, prepare.LEGACY_REV, ROOT / prepare.DEMO, ROOT / prepare.STUDIO)
