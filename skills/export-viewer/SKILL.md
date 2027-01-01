---
name: export-viewer
description: Direct product photography in Don Tuttle’s Export Viewer Web. Use to open a GLB, frame a product, rotate HDR lighting, adjust camera, shadows and ground reflections, compare KeyShot glass, capture a clean or transparent PNG, render a turntable, camera orbit or animated GLB to frames and MP4, or revise a prior shot while locking other settings. Use for ArtIfexia3D-to-viewer handoffs and repeatable multi-angle or lighting studies.
---

# Export Viewer v1.0.0

Turn conversational art direction into a reproducible shot. Use the actual Export Viewer application, its WebGL renderer and its Save Screenshot action. Keep the original GLB and HDR intact. Run in a private local browser session separate from the user's live tabs.

## Plan the shot

1. Resolve the requested self-contained GLB and optional Radiance HDR. Use the Locator only for an explicit demo or a viewer test. For a requested procedural asset, use ArtIfexia3D when available, then pass its GLB here. Credit modeling and rendering separately.
2. For a revision, find the previous shot JSON and original assets. Reuse them. Read [Shot controls](references/shots.md) for exact units, presets, and limits. Translate the request into a small JSON object. If the user says “rotate the lighting,” change hdriRotation alone. For a camera orbit, change azimuth. For rotating the object, change rotation.
3. Run a small proof, inspect it visually, adjust, and render at the requested size. Keep a matching aspect ratio. Use the user's requested angle and lighting. If unspecified, start with a 3/4 view and a neutral studio. A 2000 × 2000 PNG is a useful square product final when resources permit. Prefer raster for fast interactive revisions. For slides, layouts or video compositing, set transparent to "subject" for the product alone or "ground" to keep its reflection and shadows. Request path tracing explicitly with samples when needed. Never silently substitute a different renderer or a demo asset.

## Operate locally

Use Python 3.10+, Playwright for Python, Pillow, Node 22+ and npm. Install missing Python packages with `python3 -m pip install playwright pillow` in an available environment. Run scripts from this skill directory. Keep dependencies and output in a private project work directory outside the skill. On Windows use the matching Python launcher.

Prepare once per workspace. Use the first command for Linux x64 software WebGL. On other platforms omit `--linux-shell` and install Chromium with `python3 -m playwright install chromium` or pass a trusted browser executable to render.py. Add `--demo` and/or `--three-point` to preparation only when using those samples.

```sh
python3 -B scripts/prepare.py /path/to/work/runtime --linux-shell
python3 -B scripts/render.py --runtime /path/to/work/runtime --model /path/to/product.glb --output /path/to/work/proof.png --shot '{"size":[512,512],"azimuth":35,"elevation":18}'
python3 -B scripts/render.py --runtime /path/to/work/runtime --model /path/to/product.glb --replay /path/to/work/proof.json --output /path/to/work/relit.png --shot '{"hdriRotation":45}'
```

For saved shots and animations, prepare a fresh runtime with `--replay /path/to/record.json` if the matching runtime is unavailable. Supply the same JSON to `render.py` or `animate.py`. Preserve the original GLB and custom HDR. Let the animation record restore timing and motion unless a change was requested. Use `--frames :` to expand a partial proof to its full timeline. Choose a new output folder and specify video options again if needed.

For an animated GLB, a turntable or a camera orbit, prove a few frames first, then render the sequence. One run can save transparent frames and an MP4. Read the Animation section of [Shot controls](references/shots.md).

```sh
python3 -B scripts/animate.py --runtime /path/to/work/runtime --model /path/to/animated.glb --output /path/to/work/frames --fps 15 --video /path/to/work/loop.mp4 --loops 4
python3 -B scripts/animate.py --runtime /path/to/work/runtime --model /path/to/product.glb --motion turntable --duration 4 --fps 30 --output /path/to/work/spin --video /path/to/work/spin.mp4 --shot '{"transparent":"ground"}'
```

Setup fetches the pinned viewer and its studio from donaldtuttle/Export-Viewer-Web, checks their hashes, then installs the app's versioned JS libraries. For a matching local source archive, append `--zip /path/to/source.zip` during setup. The standalone preview HTML and ZIP of an unrelated release are incompatible. After setup, reuse this runtime. Browser requests are served from local files with no web server. Do not send models or renders to third parties. Only use sample assets with Export Viewer.

## Check and deliver

- Check reported meshes, dimensions, clipping, HDR, pose and sample count. Open the actual PNG. Assess orientation, edge clearance, contact, glare, material response and whether any part disappeared. Reframe if a nominal front angle shows the back. Inspect any requested crop deliberately.
- Deliver the clean image and keep its same-basename JSON available for follow-ups. State raster or path-traced and any material limitations. For controlled comparisons, verify position, target, FOV, aspect and model transform in both records, and explain the changed parameter. Never claim pixel identity without comparing pixels.
- If the app fails to load, check pinned resources, browser and WebGL before changing the shot. On slow hardware reduce proof dimensions, run one frame at a time and raise the wait timeout. Report any unachieved size, renderer or sample count. A supplied model that fails to load needs a clear diagnosis.
