"""Prepare a private, reusable Export Viewer runtime outside the skill folder."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

VERSION = '1.0.1'        # the web viewer these scripts drive
SKILL_VERSION = '1.1.1'  # the scripts themselves
SCHEMA = 'export-viewer/1'
REV = '3ba96fa27660d22b407861be8f4e1dabc79383f2'
PREVIOUS_REV = '0768a5af3ebb8ef335dee48f6f098a24c9996262'
LEGACY_REV = 'b3ffeb27d3f085339c5fd5967f4e0324b6da815d'
APP = 'gltf_viewer.html'
DEMO = 'Locator_OpenPBR.glb'
STUDIO = 'Studio-Three-Point-2K.hdr'
# Archived v1.0.0/pre-release renderer data, used only for exact replay.
LEGACY_STUDIO = 'FlashLight_ENV_2K.hdr'
LEGACY_STARTUP = 'FlashLight_ENV.hdr'
LEGACY_STUDIO_SHA = 'ed54d3351db1352796740dc4664196e37040d53b4042267267301ab88710e501'
THREE_POINT = 'Studio-Three-Point-4K.hdr'
CHECKS = {
    APP: '5580563c562b4a4ec546251fd5497fa91abe3c2673b5b1b90edf41bf404718de',
    DEMO: '5fdc21c7593071f319b6bc6c4cb34ed2a111ade823f5d05474bc731705416d3a',
    STUDIO: '19122059ef7584c7f3b17de8887279b3571689e253a46a52a8d04ae0f3e900f7',
    THREE_POINT: '208076e1523c24d8fb73e7e115f086436f53caeebca921c611df89de4c357018',
}
# A record only selects a known build. Never fetch a URL or a revision from user data.
VIEWERS = {
    REV: CHECKS[APP],
    PREVIOUS_REV: 'c5809b6df7a57e5968f1606199855f04ba22cf3714576b8f52c31fb5faffd777',
    LEGACY_REV: 'faed86c1ca1df829d6cdbc5e38075e10d8057ed87875cfe1700a7535b0534ddd',
}
PACKAGES = {'three':'0.187.0', 'three-mesh-bvh':'0.9.18',
            'three-gpu-pathtracer':'0.0.28', '@dimforge/rapier3d-compat':'0.14.0'}

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()

def record_revision(record):
    if not isinstance(record, dict) or record.get('schema') != SCHEMA:
        raise ValueError('Unsupported Export Viewer shot format')
    revision = record.get('viewer')
    if not isinstance(revision, str) or revision not in VIEWERS:
        raise ValueError('Unknown viewer revision. Use the skill that created this record.')
    return revision

def viewer_revision(folder):
    path = folder / APP
    actual = digest(path) if path.is_file() else None
    for revision, expected in VIEWERS.items():
        if actual == expected:
            return revision
    raise ValueError('Viewer missing or modified. Prepare a fresh runtime.')

def verified(folder, name):
    f = folder / name
    if name == APP:
        viewer_revision(folder)
    elif not f.is_file() or digest(f) != (LEGACY_STUDIO_SHA if name == LEGACY_STUDIO else CHECKS[name]):
        raise ValueError(f'Need the verified {name}. Prepare a fresh runtime.')
    return f

def studio_path(folder):
    # Fresh runtimes use neutral three-point lighting; archived records keep their original bytes.
    return verified(folder, STUDIO if viewer_revision(folder) == REV else LEGACY_STUDIO)

def environment_slot(folder, hdr):
    if viewer_revision(folder) == REV:
        suffix = hdr.suffix.lower()
        if suffix not in ('.hdr', '.exr'):
            raise ValueError('Supply a Radiance HDR or OpenEXR file')
        return 'render-input' + suffix, True
    if hdr.suffix.lower() != '.hdr':
        raise ValueError('The archived renderer needs a Radiance HDR; use a current runtime for EXR')
    return LEGACY_STARTUP, False

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('runtime', type=Path, help='New private directory for viewer and dependencies')
    p.add_argument('--replay',type=Path,help='Prepare the verified runtime used by this shot or animation JSON')
    p.add_argument('--zip', type=Path, help='Use a matching Export Viewer source ZIP instead of GitHub')
    p.add_argument('--demo', action='store_true', help='Include Locator, exclusively for use in Export Viewer')
    p.add_argument('--three-point', action='store_true', help='Include the 4K three-point HDR')
    p.add_argument('--linux-shell', action='store_true', help='Install a headless Chromium with software WebGL on Linux x64')
    args = p.parse_args()
    revision = record_revision(json.loads(args.replay.read_text(encoding='utf-8'))) if args.replay else REV
    checks = {**CHECKS, APP: VIEWERS[revision]}
    studio = STUDIO if revision == REV else LEGACY_STUDIO
    if revision != REV:
        checks[studio] = LEGACY_STUDIO_SHA
    root = args.runtime.resolve()
    if root.exists() and any(root.iterdir()):
        raise ValueError('Choose a new empty runtime directory.')
    root.mkdir(parents=True, exist_ok=True)
    names = [APP, studio] + ([DEMO] if args.demo else []) + ([THREE_POINT] if args.three_point else [])
    for name in names:
        if args.zip:
            with zipfile.ZipFile(args.zip) as z:
                matches = [s for s in z.namelist() if s.split('/')[-1] == name]
                if len(matches) != 1 or z.getinfo(matches[0]).file_size > 16_000_000:
                    raise ValueError('Missing or ambiguous viewer asset: '+name)
                data = z.read(matches[0])
        else:
            url = f'https://raw.githubusercontent.com/donaldtuttle/Export-Viewer-Web/{revision}/{name}'
            with urllib.request.urlopen(url, timeout=60) as response:
                data = response.read(16_000_001)
        if hashlib.sha256(data).hexdigest() != checks[name]:
            raise ValueError(f'Unexpected bytes for {name}. Use matching source ZIP or refresh the integration.')
        (root/name).write_bytes(data)
        print(f'Verified {name}', flush=True)
    npm = shutil.which('npm')
    if not npm:
        raise ValueError('Node.js and npm are required for setup.')
    packages = [f'{key}@{version}' for key, version in PACKAGES.items()]
    if args.linux_shell:
        packages.append('@sparticuz/chromium@149.0.0')
    (root/'package.json').write_text('{"name":"export-viewer-local","private":true}\n')
    subprocess.run([npm, 'install','--save-exact','--ignore-scripts','--no-audit','--no-fund',
                    '--fetch-retries=2', *packages],cwd=root, check=True)
    print('Ready:', root, 'viewer', revision)

if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        sys.exit(f'Export Viewer setup failed: {exc}')
