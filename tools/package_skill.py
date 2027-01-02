"""Build the Claude upload from the public skill source, or check an existing ZIP."""
import argparse
import io
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "export-viewer"
OUTPUT = ROOT / "downloads" / "export-viewer.zip"
FILES = ("SKILL.md", "references/examples/film.json", "references/examples/product.json",
         "references/production.md", "references/production.schema.json", "references/shots.md", "requirements.txt",
         "scripts/animate.py", "scripts/direct.js", "scripts/framing.py", "scripts/glb.py", "scripts/jobs.py",
         "scripts/prepare.py", "scripts/produce.py", "scripts/qc.py", "scripts/render.py")


def package():
    # Explicit inputs keep user renders, models and local runtimes out of the upload.
    items = [(name, SKILL / name) for name in FILES] + [("LICENSE", ROOT / "LICENSE")]
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, source in items:
            entry = ZipInfo("export-viewer/" + name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            # Use normalized line endings and stored entries for byte-stable builds.
            data = source.read_bytes().replace(b"\r\n", b"\n")
            archive.writestr(entry, data)
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the download is stale")
    args = parser.parse_args()
    data = package()
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_bytes() != data:
            raise SystemExit("Run python tools/package_skill.py to rebuild the skill ZIP")
        print("Upload matches the skill source and license.")
    else:
        OUTPUT.parent.mkdir(exist_ok=True)
        OUTPUT.write_bytes(data)
        print(OUTPUT)


if __name__ == "__main__":
    main()
