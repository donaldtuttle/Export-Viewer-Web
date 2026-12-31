# Export Viewer

**[Open Export Viewer](https://donaldtuttle.github.io/Export-Viewer-Web/)** · **[Open phone viewer](https://donaldtuttle.github.io/Export-Viewer-Web/gltf_viewer.html?mobile=1)**

**By Don Tuttle** · [Download the viewer and samples](https://github.com/donaldtuttle/Export-Viewer-Web/archive/refs/heads/main.zip) · [Viewer guide](docs/guide.md) · [Keyboard shortcuts](docs/guide.md#keyboard-shortcuts)

## What it is

Export Viewer lets you inspect GLB, glTF and USD files in a browser. Drop two exports into the same scene, light them with one HDR environment and compare their scale, materials and animation. Switch between interactive rendering and path tracing without moving the camera.

## Why it’s cool

**You can see what changes when you swap just one thing.** Save a camera angle on the included Locator, switch from the original HDR to the three-point studio and watch the highlights move across the colored axes. Turn on ground reflections and compare the sharp detail at the contact point with the softer reflection of the upper arms.

For tinted glass, load a KeyShot GLB with a volume color and press `I`. If both the base color and the volume carry the same tint, the strict glTF interpretation can make the glass look darker. Switch back to the OpenPBR interpretation to see the difference on the same file.

## Who it is for

- **Product visualization artists** comparing a render with an exported model.
- **Designers and web developers** checking textures, lighting and scale before a handoff.
- **Webinar attendees** following the GLB and USD export exercises with the Locator or their own files.

## On your phone

Open the [touch viewer](https://donaldtuttle.github.io/Export-Viewer-Web/gltf_viewer.html?mobile=1) in Safari or Chrome. Drag with one finger to orbit, pinch to zoom and drag with two fingers to pan. Tap a model for Move and Rotate. Tap **Open** to add files from your device.

**Scene**, **View**, **Lights**, **Ground** and **Render** contain the keyboard commands as buttons. Use the corner brackets to frame your subject or the expand icon to hide the controls. The [touch guide](docs/guide.md#touch-controls) lists each panel.

Phones start with a lighter 2K copy of the studio lighting. Desktop keeps the original 8K environment and keyboard controls.

## Run it locally

Extract the ZIP and open a terminal in the folder containing [gltf_viewer.html](gltf_viewer.html). With Python installed, run the following command.

```sh
python -m http.server 8000 --bind 127.0.0.1
```

Open [Export Viewer on this computer](http://127.0.0.1:8000/) in Chrome or Edge with WebGL 2. Keep the terminal open. The viewer loads its libraries from jsDelivr, so it needs internet access. Path tracing requires a capable GPU.

## Try it with the Locator

1. Let the Locator settle. Orbit with the left mouse button, zoom with the wheel and choose **+ Save view** in the Scene panel.
2. Press `J` for ground reflections and `M` for path tracing. Stop moving the camera and watch the image refine.
3. In **Reflection**, move **Roughness** from 0 to 0.35. Watch the reflected tip touching the floor and the reflection of the opposite tip.
4. Press `K` to include the HDR in the floor. Drop the second HDR into the viewer and recall the saved camera to compare lighting.
5. For a scale check, press `N` to select real-world size **before** importing matching GLB and USDZ files. Press `Esc`, then `F`, to frame the scene.

The Locator has opaque materials. For the glass exercise, use a [KeyShot export with tinted glass](docs/guide.md#compare-tinted-glass). See the [full text guide](Hosting_the_WebGL_Viewer.txt) for the remaining controls.

## Included assets

| File | Use | Created by |
| --- | --- | --- |
| [Locator_OpenPBR.glb](Locator_OpenPBR.glb) | Startup model with colored X, Y and Z axes | Don Tuttle |
| [FlashLight_ENV.hdr](FlashLight_ENV.hdr) | Desktop startup environment, 8000 × 4000 | Don Tuttle |
| [FlashLight_ENV_2K.hdr](FlashLight_ENV_2K.hdr) | Touch startup environment, 2048 × 1024 | Downsampled from Don Tuttle’s original |
| [Studio-Three-Point-4K.hdr](Studio-Three-Point-4K.hdr) | Alternate three-point studio, 4096 × 2048 | AI-generated |

## License

The Export Viewer code and documentation are licensed under the [MIT License](LICENSE). Third-party libraries retain their own licenses, listed in the [credits](#credits).

The [sample GLB and three HDR files](#included-assets) are covered by [separate asset terms](ASSET-TERMS.md). You may use them only with Export Viewer and redistribute them only as part of the original or a modified version of Export Viewer.

## Credits

The viewer is built on these open-source projects. Thank you to their authors and contributors.
Versions are the ones the viewer loads from the jsDelivr CDN.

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
- jsDelivr: the free CDN all of the above is loaded from.
  <https://github.com/jsdelivr/jsdelivr>

### three.js add-ons used (same repository and licence as three.js, folder examples/jsm)

- OrbitControls, TransformControls (camera and move / rotate gizmo)
- GLTFLoader, DRACOLoader, KTX2Loader, USDLoader, HDRLoader, EXRLoader, IESLoader (importing)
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
