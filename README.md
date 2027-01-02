# Export Viewer v1.0.1

**Browser-based 3D viewer and [AI agent skill](skills/export-viewer/SKILL.md) for product visualization and animation.** Inspect GLB, glTF and USD models with HDR lighting and path tracing. Pair with [ArtIfexia3D](https://github.com/donaldtuttle/artifexia3d) to automate product photography, batch rendering and quality checks.

**[Open Export Viewer](https://donaldtuttle.github.io/Export-Viewer-Web/)** · **[Open phone viewer](https://donaldtuttle.github.io/Export-Viewer-Web/gltf_viewer.html?mobile=1)** · **[Install the AI skill for Claude](#use-with-claude)**

**By Don Tuttle** · [Download the viewer and samples](https://github.com/donaldtuttle/Export-Viewer-Web/archive/refs/heads/main.zip) · [Viewer guide](docs/guide.md) · [Keyboard shortcuts](docs/guide.md#keyboard-shortcuts) · [Changelog](CHANGELOG.md) · [Regression checks](.github/workflows/checks.yml)

## What it is

**In the browser**, drop two exports into the same scene, light them with one HDR environment and compare their scale, materials and animation. Switch between real-time rendering and path tracing without moving the camera. You can also record physics and export an MP4.

**With the [Export Viewer AI skill](skills/export-viewer/SKILL.md)**, direct a shoot in plain language. Start with your own self-contained GLB, ask for a camera angle and lighting setup, then revise the shot without losing the settings you want to keep. The [example prompts](#try-these-prompts) include a lighting study with the built-in Locator model.

## From ArtIfexia3D to Export Viewer

[ArtIfexia3D](https://github.com/donaldtuttle/artifexia3d) builds the model and its material variants. It writes a [production file](skills/export-viewer/references/production.md) called `ready.json` that tells the Export Viewer skill which GLBs, camera views and lighting setups to use. The skill renders each requested combination, checks the images and assembles a contact sheet for visual review.

Try this with both skills installed.

> Use ArtIfexia3D to create a bottle in two finishes, matte black and polished copper. In Export Viewer, preview the front and three-quarter views under the same studio lighting. Once I approve the previews, render all four images as 2000 × 2000 PNGs. Check the framing and show me the contact sheet.

## Why it’s cool

**Play a recorded drop.** Choose **Examples** next to **Models** on desktop or **Scene → Examples** on a phone. Pick **Locator drop** to see its built-in animation, or compare a KeyShot cigar assembly with two textured USDZ scans. [Switch examples](docs/guide.md#try-an-example) without removing files you opened.

**Combine USDZ scans and GLB models.** Open a scan alongside a GLB, choose a turntable, camera orbit or physics recording and save one [Scene GLB](docs/guide.md#save-the-scene-as-a-glb). Export Viewer converts the visible USDZ models in your browser when you export. Your original files stay unchanged.

**Record your own motion.** In real-time mode, choose **Record physics** and press `D` to drop a model. On a phone, tap **Motion**. Save the motion as a scene GLB with your cameras, a sequence of PNGs or H.264 video. You can also [spin a product or orbit the camera](docs/guide.md#create-and-export-an-animation) and [save transparent PNGs](docs/guide.md#save-a-screenshot) with or without ground effects.

**Position one model while the others settle.** Select a model and choose **Scene → Reset to origin** (`0`). This centers its base on the floor, restores its import orientation and turns on **Hold position**. Turn off **Auto-drop new models** to place future imports by hand. See [placement options](docs/guide.md#position-the-product) to align parts by their file origins.

**Keep the studio lighting and lose the floor horizon.** In **Ground → Catcher**, the HDRI lights the model while the background shows through between shadows, reflections and pools of light. Set the radius and soften the edge with **Falloff**. Choose **Ground only** to hide the model from the camera while keeping its effects visible.

**Place the model in a panorama.** Expand **HDRI** above **Ground** on desktop or open **Ground → HDRI** on a phone. Rotate the lighting, then choose **Flatten ground** to project the panorama onto the floor. Adjust [Size and Height](docs/guide.md#hdri-controls) to line up the surroundings. Try an HDRI with visible paving or floorboards for a clearer reference than the included studio lights.

**Return to the same shot.** Choose **Save screenshot** in the Background row or tap the camera beside the expand icon on a phone. Each clean PNG gets a matching [camera and environment](docs/guide.md#save-a-screenshot) in **Scene → Cameras**. Select the shot to restore both, or tap **☀** to reuse just the environment.

For tinted glass, load a KeyShot GLB with a volume color and press `I`. If both the base color and the volume carry the same tint, the strict glTF interpretation can make the glass look darker. Switch back to the OpenPBR interpretation to see the difference on the same file.

## Who it is for

- **Product visualization artists** comparing a render with an exported model.
- **Designers and web developers** checking textures, lighting and scale before a handoff.
- **3D artists** checking GLB and USD exports with the included Locator or their own files.

## On your phone

Open the [phone viewer](https://donaldtuttle.github.io/Export-Viewer-Web/gltf_viewer.html?mobile=1) in Safari or Chrome. Drag with one finger to orbit, pinch to zoom and drag with two fingers to pan. Tap a model for Move and Rotate. Tap **Open** to add files from your device.

**Scene**, **View**, **Motion**, **Lights**, **Ground** and **Render** give you touch controls for each keyboard command. Use the corner brackets to frame your subject or the expand icon to hide the controls. The [touch guide](docs/guide.md#touch-controls) lists each panel.

Phones start with **Sci-Fi Courtyard Night 2K**. Tap **Lights → Studio 2K** to switch environments. Ground reflections start off on phones. Tap **Ground → Reflections** to enable them. Desktop starts with the 4K courtyard environment and reflections on. **Reflect HDRI** starts off in both layouts.

To reduce memory use, phones load embedded JPEG and PNG textures one at a time and use smaller previews for large maps. **Scene GLB** keeps the original textures from your GLB. If the phone decoder cannot read a large JPEG, the browser retries it. That retry can briefly need more memory.

## Run it locally

Extract the ZIP. Keep `jpeg-preview.wasm` beside [gltf_viewer.html](gltf_viewer.html) for mobile JPEG previews. Open a terminal in that folder. With Python installed, run the following command.

```sh
python -m http.server 8000 --bind 127.0.0.1
```

Open [the local viewer](http://127.0.0.1:8000/gltf_viewer.html) or [its phone layout](http://127.0.0.1:8000/gltf_viewer.html?mobile=1) on this computer in Chrome or Edge with WebGL 2. Keep the terminal open. The viewer loads its libraries from jsDelivr, so it needs internet access. Path tracing requires a capable GPU.

## Try it with the Locator

1. Let the Locator settle. Orbit with the left mouse button, zoom with the wheel and choose **+ Save view** in the Scene panel.
2. Choose a light background and press `M` for path tracing. In **Ground**, compare **Lit floor** with **Catcher**. Let the image refine after each change.
3. In **Catcher**, adjust **Size** and **Falloff**. Turn off **Cast shadows** to tune **AO strength** and **AO reach** in isolation. Turn the shadows back on.
4. Press `2` to add a spot light. Turn on **Ground only**, then toggle **Light pools** and **Reflections** separately. **Reset ground** restores the default view of the model and its ground effects.
5. For a scale check, press `N` to select real-world size **before** importing matching GLB and USDZ files. Press `Esc`, then `F`, to frame the scene.

The Locator has opaque materials. For the glass exercise, use a [KeyShot export with tinted glass](docs/guide.md#compare-tinted-glass). See the [full text guide](Hosting_the_WebGL_Viewer.txt) for the remaining controls.

## Use with Claude

Ask Claude to photograph a GLB, then direct the next shot in plain language. The [Export Viewer skill](skills/export-viewer/SKILL.md) runs a pinned copy of this viewer in its own Chromium session. It uses **Save screenshot** to capture a clean PNG and writes a matching JSON record for revisions. Your open browser scene stays untouched.

### Install in Claude Code

Open a terminal in the project where you want to use the skill. With Git and Node.js 24 LTS installed, run the [skills CLI](https://github.com/vercel-labs/skills) once.

```sh
npx skills add donaldtuttle/Export-Viewer-Web --skill export-viewer --agent claude-code --copy
```

Start [Claude Code](https://code.claude.com/docs/en/skills) in that project and type `/export-viewer` followed by a prompt below. The command copies the skill into `.claude/skills/export-viewer/`. To install manually, copy the entire [export-viewer folder](skills/export-viewer) there, including `scripts` and `references`.

### Install in Claude on the web

1. Download **[export-viewer.zip](https://raw.githubusercontent.com/donaldtuttle/Export-Viewer-Web/main/downloads/export-viewer.zip)**. Keep it zipped. Use this small skill package for the upload. The full repository ZIP contains the viewer and samples.
2. Enable code execution and file creation in Claude’s settings. Under [Plugins](https://claude.ai/plugins), choose **Add → Upload plugin**, select the ZIP and enable the skill. If your sidebar shows **Customize**, use **Skills → + → Create skill → Upload a skill**. See [Claude’s installation guide](https://support.claude.com/en/articles/12512180-use-skills-in-claude).
3. Start a new chat and try the Locator prompt. If the environment blocks dependency downloads, Chromium or WebGL 2, use Claude Code on your computer.

### Try these prompts

**Animate a product.**

> Use the export-viewer skill to make a four-second turntable from my GLB at 15 fps. Keep the camera and studio fixed. Return the MP4 and animation JSON. Check the sequence for cropped frames.

For a product line:

> Use the export-viewer skill to shoot bottle.glb in teal and rust, from the front and a 3/4 angle, on light gray. Show me a preview first. Keep 8% free around the product and fix framing yourself. Ask before you change the lighting.

For a film through a camera inside the GLB:

> Use the export-viewer skill to render flight.glb through its chase camera at 1080p and 60 fps with flight.wav. Tell me first in which frames the craft leaves the picture.

One [production file](skills/export-viewer/references/production.md) describes products, finishes, cameras, lighting and outputs. The skill renders every combination, checks each picture and continues after a stop.

The local animation script uses FFmpeg for MP4 output. See [animation settings](skills/export-viewer/references/shots.md) for frame ranges and transparent PNGs.

**Start with the included Locator.** No model upload is needed.

> Use the export-viewer skill to render the Locator demo at 512 × 512. Use the default 2K studio, a charcoal background (#30343c) and a soft ground reflection. Set model rotation to [35, 0, 45] degrees, camera azimuth to −18°, elevation to 20° and key to 0.32. Keep the other defaults. Return locator.png and locator.json.

**Change one thing.** Continue in the same conversation.

> Replay locator.json with the same Locator. Rotate only the HDRI by +45°. Return locator-45.png and its JSON. Compare the camera and model transforms in both records and tell me what changed.

| Original lighting · 0° | Same camera · HDRI +45° |
| --- | --- |
| ![Locator under the default studio lighting](docs/locator.png) | ![Locator with the highlight shifted along the blue arm](docs/locator-45.png) |

These raster captures came from the packaged scripts. Look at the long highlight on the blue arm. The model, camera and floor stayed in place.

**Photograph your own product.** Supply one self-contained GLB 2.0 file and, optionally, a Radiance `.hdr` or OpenEXR `.exr` environment.

> Use export-viewer with my GLB and HDR. Show a three-quarter view on a warm gray background. Keep the model grounded, add a cool rim light and soften the reflections. Check a 512 px square proof for clipping, then render a 2000 × 2000 PNG and keep the shot JSON.

### First render and replay

The v1.1.2 skill uses the v1.0.1 web viewer. Automated shots default to the verified neutral 2K three-point studio, independently of the interactive viewer’s courtyard startup preset. Pass any HDR or EXR with `--hdr` to choose a different environment. To find the build, expand **Keyboard shortcuts** on desktop or open the touch guide on a phone.

**Custom HDR lighting.** Use the [ArtIfexia3D handoff](https://github.com/donaldtuttle/artifexia3d/blob/main/skills/artifexia3d/references/hdri-from-render.md#6-hand-over-to-export-viewer) with [shot controls](skills/export-viewer/references/shots.md#light-and-render) to preview lighting on three spheres and then render the product. Skill v1.1.2 restores light and shadow for `sun` without `reach`. To reproduce an older shot that depended on the missing light, keep its original skill version.

To repeat a saved shot or animation, add `--replay path/to/record.json` to setup in a new folder and again to the render command. Use the same GLB and supply any custom HDR. Setup selects the matching verified viewer, including the original pre-release build. For an animation, the JSON restores motion, FPS, duration, frame range and final pose. Add `--frames :` to expand a proof to the full timeline. See [replay examples](skills/export-viewer/references/shots.md#repeat-and-verify).

- **First run.** The skill needs Python 3.10+, Node.js, npm and the [Python packages](skills/export-viewer/requirements.txt) Pillow, Playwright, NumPy and psutil. Allow it to prepare a fresh work directory outside the skill. Setup downloads the [pinned viewer](https://github.com/donaldtuttle/Export-Viewer-Web/tree/3ba96fa27660d22b407861be8f4e1dabc79383f2), verifies its files and installs the rendering libraries. The [sample asset terms](ASSET-TERMS.md) apply.
- **Browser.** Linux x64 can use `--linux-shell` for software WebGL. On Windows or macOS, install Chromium with `python -m playwright install chromium` using the same Python environment as the skill. Include `--demo` during setup and rendering for the Locator.
- **Revisions.** Keep the original GLB, any custom HDR and the shot JSON together. The record stores camera settings, lighting, model placement, file names and hashes. It does not embed the assets. Use [shot controls](skills/export-viewer/references/shots.md) for exact parameter names and ranges.

<details>
<summary>Run the demo directly or verify the upload ZIP</summary>

From the repository root, use an active Python virtual environment and an unused output folder. On Windows or macOS, also run `python -m playwright install chromium` after installing the Python packages and remove `--linux-shell` from the setup command.

```sh
python -m pip install playwright pillow
python tools/package_skill.py --check
python -B skills/export-viewer/scripts/prepare.py work/runtime --demo --linux-shell
python -B skills/export-viewer/scripts/render.py --runtime work/runtime --demo --output work/demo.png
```

This quick check uses the default camera and writes `work/demo.png` and `work/demo.json`. To update the upload after editing the skill, run `python tools/package_skill.py` and commit the rebuilt ZIP alongside the source.

</details>

## Run the regression checks

Use Python 3.10 or newer and Node.js 24. From the repository root, run the same checks as GitHub Actions.

```sh
python -m pip install pillow playwright
python -B -m unittest discover -s tests -v
python -B tools/package_skill.py --check
node --test tests/phone-preview.mjs
```

These checks cover release metadata, viewer and asset hashes, JavaScript parsing, replay behavior, the upload ZIP and the JPEG decoder. They run without a GPU. Use the demo above for a rendering check.

## Included assets

The four models in `examples/` download individually when selected. Keep that folder next to `gltf_viewer.html` for local use.

| File | Use | Created by |
| --- | --- | --- |
| [Locator_OpenPBR.glb](Locator_OpenPBR.glb) | Startup model with colored X, Y and Z axes | Don Tuttle |
| [examples/locator_physics_drop.glb](examples/locator_physics_drop.glb) | Locator with a 2.52-second baked physics clip | Don Tuttle’s Locator, animated in Export Viewer |
| [examples/Cigar_ASM_KS2024.glb](examples/Cigar_ASM_KS2024.glb) | KeyShot assembly with embedded textures | Don Tuttle |
| [examples/TurnedDriftWood.usdz](examples/TurnedDriftWood.usdz) | Textured driftwood scan | Scanned by Don Tuttle |
| [examples/StuffedAnimalToy_Evil.usdz](examples/StuffedAnimalToy_Evil.usdz) | Textured stuffed toy scan | Scanned by Don Tuttle |
| [Sci-Fi_Courtyard_Night_4K.exr](Sci-Fi_Courtyard_Night_4K.exr) | Desktop startup environment, 4096 × 2048 | Supplied by Don Tuttle; compact linear EXR with reduced mantissa precision |
| [Sci-Fi_Courtyard_Night_2K.exr](Sci-Fi_Courtyard_Night_2K.exr) | Touch startup environment, 2048 × 1024 | Downsampled from the supplied 4K EXR |
| [Studio-Three-Point-4K.hdr](Studio-Three-Point-4K.hdr) | Alternate three-point studio, 4096 × 2048 | AI-generated |
| [Studio-Three-Point-2K.hdr](Studio-Three-Point-2K.hdr) | Alternate phone studio, 2048 × 1024 | Downsampled from the AI-generated 4K studio |

## License

The Export Viewer code and documentation are licensed under the [MIT License](LICENSE). Third-party libraries retain their own licenses, listed in the [credits](#credits).

The [sample GLB, USDZ and HDR files](#included-assets) are covered by [separate asset terms](ASSET-TERMS.md). You may use them only with Export Viewer and redistribute them only as part of the original or a modified version of Export Viewer.

## Credits

The viewer is built on these open-source projects. Thank you to their authors and contributors.

### Mobile JPEG previews

`jpeg-preview.wasm` is built from [libjpeg-turbo 3.2.2](https://github.com/libjpeg-turbo/libjpeg-turbo/tree/3.2.2). See the [libjpeg-turbo license](third-party/libjpeg-turbo/LICENSE.md).

This software is based in part on the work of the Independent JPEG Group.

### Libraries the viewer loads

- three.js r187 (0.187.0): the 3D engine. mrdoob and contributors. MIT licence.
  <https://github.com/mrdoob/three.js>
- three-gpu-pathtracer 0.0.28: path-traced mode (M). Garrett Johnson. MIT licence.
  <https://github.com/gkjohnson/three-gpu-pathtracer>
- three-mesh-bvh 0.9.18: fast ray tracing for the path tracer. Garrett Johnson. MIT licence.
  <https://github.com/gkjohnson/three-mesh-bvh>
- Rapier (@dimforge/rapier3d-compat 0.14.0, falls back to 0.12.0): physics. Dimforge. Apache 2.0 licence.
  JavaScript package: <https://github.com/dimforge/rapier.js>
  Physics engine:     <https://github.com/dimforge/rapier>
- Mediabunny 1.66.8 packages H.264 video on the first MP4 export. Vanilagy, MPL 2.0.
  <https://github.com/Vanilagy/mediabunny>
- jsDelivr: the free CDN all of the above is loaded from.
  <https://github.com/jsdelivr/jsdelivr>

### three.js add-ons used (same repository and licence as three.js, folder examples/jsm)

- OrbitControls, TransformControls (camera and move / rotate gizmo)
- GLTFLoader, DRACOLoader, KTX2Loader, USDLoader, HDRLoader, EXRLoader, IESLoader (importing)
- GLTFExporter (converting USD models for Scene GLB)
- Reflector (ground reflections in the normal view)
- BufferGeometryUtils (mergeGeometries, for the sun light's arrow)
- RectAreaLightUniformsLib (area lights in the normal view)
- Pass (FullScreenQuad), UnrealBloomPass, OutputPass (firefly filter, reflections, bloom)

### Libraries inside those add-ons

- Draco: compressed glTF meshes (DRACOLoader). Google. Apache 2.0 licence.
  <https://github.com/google/draco>
- Basis Universal: compressed KTX2 textures (KTX2Loader). Binomial. Apache 2.0 licence.
  <https://github.com/BinomialLLC/basis_universal>
- meshoptimizer: meshopt-compressed glTF (MeshoptDecoder). Arseny Kapoulkine. MIT licence.
  <https://github.com/zeux/meshoptimizer>
- fflate: unzips USDZ files (USDLoader). 101arrowz. MIT licence.
  <https://github.com/101arrowz/fflate>
- LTC area-light code: area-light shading in the normal view (RectAreaLightUniformsLib).
  Eric Heitz, Jonathan Dupuy, Stephen Hill and David Neubelt. BSD-style licence.
  <https://github.com/selfshadow/ltc_code>

### Standards and references

- glTF 2.0 and its KHR extensions (transmission, volume, lights_punctual and others).
  The Khronos Group. <https://github.com/KhronosGroup/glTF>
- OpenPBR: the reading of KeyShot glass in GLB exports (I). Academy Software Foundation. Apache 2.0 licence.
  <https://github.com/AcademySoftwareFoundation/OpenPBR>
- OpenUSD: the USD / USDZ format. Pixar Animation Studios.
  <https://github.com/PixarAnimationStudios/OpenUSD>
- Khronos PBR Neutral tone mapper: one of the tone mapping options (T), as implemented in three.js.
  The Khronos Group. Apache 2.0 licence. <https://github.com/KhronosGroup/ToneMapping>
- AgX: one of the tone mapping options (T). Troy Sobotka. <https://github.com/sobotka/AgX>
  The three.js version follows Filament's: <https://github.com/google/filament/pull/7236>
- KinoBloom: the soft-knee threshold idea behind the bloom bright-pass. Keijiro Takahashi. MIT licence.
  <https://github.com/keijiro/KinoBloom>

### References without a GitHub repository

- Light colour from kelvin: the Planckian-locus fit by Kim et al., "Design of Advanced Color Temperature
  Control System for HDTV Applications", Journal of the Korean Physical Society, 2002.
- Roughness blur: the 4-fetch cubic B-spline filter from Sigg and Hadwiger, "Fast Third-Order Texture
  Filtering", GPU Gems 2, chapter 20 (NVIDIA, 2005).
- UnrealBloomPass in three.js is based on the bloom described in Unreal Engine's documentation.

### Test models (used for testing, not part of the viewer)

- Khronos glTF Sample Assets: AlphaBlendModeTest, AnisotropyDiscTest, BoomBox, ClearCoatCarPaint,
  CompareAnisotropy, CompareIor, DirectionalLight, DragonDispersion, IridescenceLamp, Lantern,
  MultiUVTest, PotOfCoals, SheenWoodLeatherSofa, TransmissionTest.
  <https://github.com/KhronosGroup/glTF-Sample-Assets>
  Each model has its own licence and credits, in the metadata.json file in its folder.

### Written for this viewer

- Firefly filter, path-traced ground reflections with roughness, the background-matched floor,
  physics settle assist, KeyShot glass reading, light colour in kelvin, Scene panel and saved cameras.
