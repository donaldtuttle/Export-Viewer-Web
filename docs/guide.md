# Export Viewer guide · v1.0.1

[Overview](../README.md) · [Touch controls](#touch-controls) · [Examples](#try-an-example) · [Import](#import-a-scene) · [Animation](#create-and-export-an-animation) · [Placement](#position-the-product) · [Screenshots](#save-a-screenshot) · [Glass](#compare-tinted-glass) · [HDRI](#hdri-controls) · [Ground](#ground-reflections) · [Shortcuts](#keyboard-shortcuts) · [Local setup](#run-locally-on-windows)

The viewer starts with the Locator and the Sci-Fi Courtyard Night environment. Phones use the 2K copy and desktop uses the 4K EXR. For the full reference, see [Hosting_the_WebGL_Viewer.txt](../Hosting_the_WebGL_Viewer.txt).

## Touch controls

[Open the phone layout](https://donaldtuttle.github.io/Export-Viewer-Web/gltf_viewer.html?mobile=1) · [Open the desktop layout](https://donaldtuttle.github.io/Export-Viewer-Web/gltf_viewer.html?mobile=0)

On a phone, the regular viewer link selects the touch layout automatically. Turn your phone sideways to move the controls beside the model. Tap **?** at the top for a gesture guide. Tap an active panel again or tap its close button to return to the full viewport.

- **Orbit, zoom and pan.** Drag one finger to orbit. Pinch to zoom. Drag two fingers together to pan. The corner brackets frame the selection or the scene. The expand icon hides the interface. Tap it again to restore the controls.
- **Open files.** Tap **Open** and browse Files. Choose a GLB or USDZ for a single-file import. For glTF, select the buffer and textures with the model. Opening another model from Files places it alongside the visible models and frames the group. To work without the Locator, select it in **Scene** and tap **Remove**.
- **Select and transform.** Tap an object or its name. Choose **Move** or **Rotate** and drag the handle. Tap **Select** to put the handles away. Tap empty space or **Deselect** to clear the selection.

| Panel | Controls |
| --- | --- |
| Scene | Reset a model to the origin, hold its position, set auto-drop and import scale, manage models and cameras, and view through cameras inside a GLB. |
| View | Frame, reset, narrow or widen the field of view, save a camera, change the background, cycle colors, toggle the HDR and show the grid, axes or bounds. |
| Motion | Create a turntable or camera orbit, record a drop, export the result, play clips and control physics. |
| Lights | Add a point, spot, area or sun light. Select a light for brightness, color, warmth, movement and aim. Switch between **Sci-Fi Courtyard Night 2K** and **Studio 2K**. |
| Ground | Expand HDRI to rotate the lighting and project the panorama. Choose Catcher, Lit floor or Off. Control size, falloff, occlusion, cast shadows, local light pools and reflections. Use Ground only to inspect the effects. |
| Render | Switch between real-time and path tracing, cycle tone mapping, compare eligible glass, tune bloom and adjust the firefly filter. |

Tap the rendering label over the viewport for a quick mode switch. Path tracing uses more power and memory. Pause playing animations and keep the camera still to let the image refine. Use real-time mode if tracing is too demanding for the device.

## Try an example

Choose **Examples** beside **Models** on desktop. On a phone, tap **Scene → Examples**. Each choice replaces the built-in example and keeps models you opened yourself. Export any recording of the current example before switching. Choose **Locator** to return to the startup model.

- **Locator drop** plays a 2.52-second drop. Hold position keeps gravity from acting twice. Use `Space` on desktop or **Motion** on a phone to pause or resume.
- **Cigar** is a textured KeyShot GLB assembly.
- **Turned driftwood** and **Stuffed toy** are two USDZ scans with embedded textures.

The [sample terms](../ASSET-TERMS.md) apply to all examples. On a phone, tap **Motion** for playback, recording and export. Transparent backgrounds use the desktop controls.

## Import a scene

Use a browser with WebGL 2 and a current operating system. The viewer loads Three.js r187, the path tracer and the physics library from jsDelivr, so local use also requires an internet connection. Path tracing needs a capable GPU.

Tap **Open** or press `O` to open the file dialog or drop files into the viewer. Each drop adds models to the scene. Drop several at once to arrange them in a row near the cursor.

| File | How to use it |
| --- | --- |
| GLB | Drop a `.glb` into the scene. Include any external resources the export references. |
| glTF | Drop the `.gltf`, its `.bin` and textures together, or drop the whole folder. Keep the relative paths intact. |
| USD | Drop a `.usd`, `.usda`, `.usdc` or `.usdz`. The viewer accounts for Z-up orientation and `metersPerUnit`. Use USDZ to carry textures in the package. |
| HDR or EXR | Drop an environment to replace the lighting. Export a KeyShot `.hdz` as `.hdr` first. |
| IES | Select a spotlight and drop its profile. The viewer can also create a new spot for the profile. Press `M` to see the beam pattern. |

**Large GLBs on phones.** The viewer loads embedded JPEG and PNG textures one at a time and uses smaller previews when needed to reduce memory use. Fine details can look softer on screen. [Scene GLB](#save-the-scene-as-a-glb) preserves the original embedded textures.

**Comparing dimensions?** Imports start in normalized mode. Check the import scale before adding either model. Use `N` to switch between normalized and real-world size. This setting affects new imports only. Normalization can hide a unit mismatch by fitting each model to a similar size.

### Position the product

Left-drag to orbit, middle-drag to pan and use the wheel to zoom. Right-drag leaves the camera in place. Click a model and press `F` to frame it. Press `Esc` followed by `F` to frame the whole scene.

In **Scene**, select a model, choose an anchor and press **Reset to origin** (`0`). If only one model is visible, you can leave the selection empty. Reset restores the whole model’s import orientation and activates **Move** and **Hold position**. The camera and global physics setting stay unchanged. If the model moves out of view, press `F` or tap the frame icon on the viewport.

| Anchor | What goes to world coordinates (0, 0, 0) |
| --- | --- |
| **Base** (default) | The bottom center of the model’s bounds, so it sits on the floor. |
| **Center** | The center of the model’s bounding box. Part of the model can sit below the floor. |
| **File origin** | The source coordinate origin. The viewer preserves the model’s offsets, import rotation and scale, including offsets below the floor. |

For separately exported parts that share a coordinate system, choose real-world scale with `N` **before** importing them. Reset each part with **File origin** to line up the assembly.

- **Hold position** lets you move and rotate a model without gravity or collisions. Other models can pass through it. Turn off the hold to restore physics, or select the model and choose **Drop** or **Tumble** to release it. With nothing selected, both commands skip held models.
- **Auto-drop new models** starts on. Turn it off to place future imports directly on the floor, held in their horizontal layout. The browser remembers this choice, including for the Locator on reload. Models with their own clips and scenes saved with **Scene GLB** always import held, so gravity cannot tip them during playback.
- **Physics** (`P`) pauses or resumes the simulation for the whole scene. Unheld models can fall and stack when you release the gizmo. Each uses a convex hull, so an object can rest across a recess. The solver damps slow rocking and gives flat sheets about 0.2% of their size in collision thickness.

## Scene panel and saved views

Click a name to select a model or light. Double-click to frame it. Expand a model to inspect its parts. Click a part to highlight its bounds or click the dot beside it to hide it. The tree lists the first 200 parts at each level.

Hiding a model removes it from physics, shadows and reflections. Hiding an individual part leaves the model’s collision shape intact. Changes to visible geometry can take a moment while the path tracer rebuilds the scene. The built-in key and ambient lights can be switched off. Ambient light affects only the interactive view.

Choose **+ Save view** to store only the camera position, target and field of view. Use the controls on a saved view to update, rename or delete it. Local and hosted copies keep separate saved views.

Perspective cameras inside a GLB, including KeyShot exports, are listed under the file's name in **Cameras**. Select one to look through it. If a clip moves a camera on its own path, the view follows it as soon as you open the file. A camera attached to a moving model is only listed, because the model looks still through it. Drag, frame or reset to take over. These cameras leave the list when you remove the model.

### Save a screenshot

Choose **Save screenshot** in the desktop Background row or tap the camera beside the expand icon on a phone. The PNG uses the current canvas resolution and excludes controls, helpers and gizmos.

On desktop, set **PNG background** to choose what sits behind the model.

| PNG background | Result |
| --- | --- |
| Visible | The image as shown in the viewer |
| Transparent: subject only | The models alone, ready for a slide, layout or video |
| Transparent: subject + ground | The models with their ground shadows and reflections |

The viewer keeps its normal background. **Export animation** uses the same choice, so its frames can be transparent too. Transparent PNGs need normal mode and leave out bloom and the HDRI backdrop. Clear glass stays see-through. Tinted glass matches the viewer on a white background and looks lighter on dark ones.

Each capture adds a numbered shot, starting with **Shot 001**, to **Scene → Cameras**. Select the shot to restore its camera and environment. Select **☀** to apply the environment to your current view.

The environment includes the HDRI file, rotation, projection, ground settings, background, built-in lights, tone mapping and bloom. Model state, lights you added and render progress stay with the current scene. The browser stores shots locally for this site. If it allows IndexedDB storage, it also caches custom HDR and EXR files. Otherwise those files last only for the current session.

## Compare tinted glass

The included Locator is opaque. Start with a separate KeyShot GLB containing colored glass. Find a view where you can see a bright edge or light-colored surface through the glass. Keep the camera and HDR fixed, then press `I` and watch that surface.

| Interpretation | What tints the transmitted light |
| --- | --- |
| KeyShot/OpenPBR, the default for eligible glass | The volume attenuation color supplies the tint. |
| Strict glTF | Both the base color and volume attenuation can tint the light. Matching colors in both fields can darken the result. |

The switch applies when the file identifies KeyShot as the exporter and the glass has a volume color. It changes the viewer’s interpretation. The exported file stays intact.

In the interactive view, the viewer caps glass thickness at the part’s thinnest dimension to limit excessive darkening. Path tracing follows the actual distance through the glass. When normalizing a model, the viewer also scales the attenuation distance to preserve the tint.

## Rendering differences

Press `M` to enable path tracing. Pause playing clips with `Space`, release the mouse and let physics settle. Once the scene is still, samples accumulate. Moving the camera or dragging a model temporarily restores the interactive view.

| Check | Interactive view | Path-traced view |
| --- | --- | --- |
| Brushed metal | Shows glTF anisotropy | Highlights lose their directional stretch |
| Dispersive glass | Can show colored fringes | Omits dispersion |
| Textures assigned to the second UV set | Uses the assigned coordinates | Uses the first UV set. The renderer computes occlusion itself. |
| Spot with an IES profile | Shows a standard spot | Uses the photometric profile |
| Glass and light patterns | Uses the thickness estimate | Traces refraction and caustics. Fine caustics can take many samples to resolve. |

### Lighting and image controls

- **Lights in the file.** The viewer imports GLB and glTF lights stored through `KHR_lights_punctual` in both modes. It adjusts point and spot lights when normalizing a model. It ignores embedded cameras.
- **Added lights.** Select a light to adjust color or brightness. The color panel includes warm (3200 K), neutral (6500 K) and cool (9000 K) presets, a 1800–12000 K slider and a color picker.
- **Shadows and caustics.** Aim a directional light with `E`. Its position only moves the helper. In path tracing it casts a sharp shadow. Use an area light, an HDR or emissive geometry for caustics. Point and directional lights cannot produce them in this build.
- **Firefly filter.** Isolated bright pixels can appear around glass and small lights. Press `X` to compare the filtered and unfiltered image. `Shift+X` cycles Light, Medium and Strong. Medium is the default. The filter preserves the accumulated samples.
- **Bloom.** Press `L` to toggle glow. The panel controls strength (0.25 by default), size (0.35) and threshold (1.5). Raise the threshold to limit glow to brighter highlights. Changes preserve the path-traced samples. With bloom on, the grid and axes also pass through tone mapping.
- **Background.** Choose a color or preset in the upper-left panel. The viewer remembers the last color and bloom settings. Choose **Catcher** to avoid the faint horizon a **Lit floor** can produce against near-white under a dim HDR.

## HDRI controls

Expand **HDRI** above **Ground** on desktop or inside **Ground** on a phone. Use **Show HDRI**, `V` or **View → Show HDR background** to toggle the backdrop. **Rotation** (−180° to +180°) turns the lighting, reflections and panorama together. Lighting and reflections still rotate with the backdrop hidden.

**Flatten ground** shows the panorama and projects its lower portion onto the physics plane at `y = 0`. It switches **Lit floor** to **Catcher** so ground effects appear over the image. Selecting **Lit floor** turns flattening off. **Reflect HDRI** remains optional. Projection changes only the backdrop and stays anchored as models move.

- **Size** sets the dome radius from 4× to 80× the scene radius, starting at 18×. The viewer enlarges the dome when needed to keep the camera inside.
- **Height** sets the projection height from 0.1× to 8× the same scene radius, starting at 2.5×. Moving either slider shows the panorama.
- **Reset HDRI** restores the defaults, turns flattening off and recenters the projection on the current visible scene. It preserves the backdrop’s visibility.

Try a panorama with distinct ground details. Use **Height** to align the scale of paving or floorboards with the model. The included studio environments focus on lighting.

## Ground reflections

Open **Ground** on desktop or tap **Ground** on a phone. **Catcher** starts active. Reflections start on for desktop and off for touch. **Reflect HDRI** starts off in both layouts. The HDRI continues to light the model.

| Mode | Result |
| --- | --- |
| **Catcher** | Leaves the background visible between effects. No diffuse floor picks up the HDRI. |
| **Lit floor** | Restores the physical, background-matched floor in path tracing. Real-time mode still previews the catcher. Use this for indirect light and caustics on a surface. |
| **Off** | Hides ground effects. Physics still uses the floor. |

### Tune the catcher

- **Size** adjusts the radius from 0.25× to 8× the visible scene radius, starting at 2.50×. The ground follows the models. **Falloff** fades the outer portion of that radius. At 0% the edge is hard, at 50% the fade starts halfway out, and at 100% it starts at the center. The temporary solid ring marks the edge and the dashed ring marks the start of the fade.
- **Cast shadows** (`S`) and **Cast strength** control shadows from scene lights. **Occlusion** adds soft contact darkening independently. **AO strength** controls darkness and **AO reach** sets the distance over which nearby geometry contributes. Real-time rendering estimates contact from the underside of the models. Path tracing samples nearby surfaces with rays.
- **Light pools** shows direct illumination from point, spot and area lights. Directional lights can cast shadows without brightening the whole floor. **Ground only** hides models from the camera while keeping their effects on the selected background. To see just the reflection, leave **Reflections** on and turn off **Cast shadows**, **Occlusion** and **Light pools**.
- **Reset ground** returns to Catcher with the model visible and restores the default controls.

### Adjust reflections

Toggle **Reflections** with `J`. **Next preset** (`Shift+J`) cycles 20%, 35%, 60% and 100% strength. Start with 35% strength and 0.15 roughness. Set **Roughness** to zero for a mirror. Higher values soften the reflection more as the reflected part rises above the ground.

**Reflect HDRI** (`K`) adds the environment to the reflection. **Show HDR background** (`V`) controls the backdrop separately. Leave both off for a plain studio background with model reflections.

In path tracing, Catcher uses a second, mirrored camera at half the main view’s dimensions. Its strength and roughness sliders preserve accumulated samples. In **Lit floor** with **Reflect HDRI** on, the physical floor reflects the scene directly. Changing its material restarts sampling.

## Keyboard shortcuts

### Camera and rendering

| Key | Action |
| --- | --- |
| `F` / `R` | Frame the selection or scene / reset the camera |
| `[` / `]` | Adjust field of view |
| `M` | Toggle path tracing |
| `T` | Cycle tone mapping, including AgX and Khronos PBR Neutral |
| `I` | Switch between KeyShot/OpenPBR and strict glTF glass |
| `V` | Show or hide the HDR background |
| `Z` / `Shift+Z` | Next / previous background color |
| `J` / `Shift+J` | Toggle ground reflections / change strength |
| `K` | Switch between models only and models + HDR on the floor |
| `X` / `Shift+X` | Toggle the path-traced firefly filter / change strength |
| `L` / `S` | Toggle bloom / cast shadows |
| `G` / `A` / `B` | Toggle grid / axes / bounding boxes |
| `H` | Show or hide help and the left-side panels |

### Models and animation

| Key | Action |
| --- | --- |
| `O` / `N` | Open files / switch the scale mode for future imports |
| `Esc` / `Q` | Deselect / use the selection tool without the gizmo |
| `W` / `E` | Move / rotate the selected model |
| `0` | Reset the model to the origin using the chosen anchor and hold it in place |
| `D` / `Shift+D` | Drop / tumble the selected model, or all unheld models with nothing selected |
| `P` | Pause or resume physics |
| `Space` | Pause or play all animations |
| `C` | Cycle through all clips together and individual clips on the selection, or on every animated model if none is selected |
| `Delete` | Remove the selected model or light |

Embedded animations start automatically. The physics hull uses the pose at import, so moving parts in an animation do not push other models.

### Create and export an animation

Use the **Animation** and **Export** rows in the desktop Background panel. On a phone, tap **Motion**.

1. Choose the motion and its length.
2. Choose **Preview**. Click the scene or press any key to stop.
3. Choose 15, 30 or 60 fps, or type a rate from 1 to 120.
4. Choose a format, then **Export animation**. Choose **Cancel export** to stop.

| Motion | Result |
| --- | --- |
| Model clips | Plays the animation stored in the models. Select a moving camera in **Scene** to export its view. |
| Turntable | Spins the models once around their shared center. Highlights and shadows travel across them. |
| Camera orbit | Moves the camera around its target once. The lighting stays fixed to the models. |
| Physics recording | Replays the last recorded drop. |
| No motion | For saving a still scene GLB. Available when no model has its own clips. |

| Format | Result |
| --- | --- |
| PNG frames | Numbered images in one ZIP. They follow **PNG background**, so they can be transparent. |
| MP4 video | H.264 video of the normal view. MP4 has no transparency. |
| PNG frames + MP4 | Both in one ZIP. |
| Scene GLB | One file with the visible models, your cameras and the motion. |

The viewer steps the motion to exact times, so a slow computer still saves every frame. Clips keep playing during a turntable or orbit. Match the length to a multiple of the clip for a clean loop.

MP4 needs a browser with H.264 encoding, and loads its writer from the web on the first export. If the browser cannot encode the window size, use a smaller window or export PNG frames. On a phone, exports use the size of the view beside the panel. Keep the panel open and the phone still until saving finishes.

### Save the scene as a GLB

Combine a self-contained GLB with a USDZ scan by opening both files. On a phone, tap **Motion**, choose a motion or **No motion**, then select **Scene GLB → Export scene**. On desktop, use the same controls in the animation panel.

**Try it on your phone.** Choose **Scene → Examples → Turned driftwood**. Use **Open** to add a GLB from Files. Choose **Turntable** and export. To check the result, reload the viewer, remove the Locator and open the downloaded GLB.

The scene file contains the following items.

- Every visible model, placed as shown. The viewer copies the original GLB materials, textures and clips. It converts USD models locally, one at a time, using the geometry, materials, textures and animation tracks it loaded.
- The current view and every saved camera, with their names and lenses. Save a camera or a screenshot for each angle you want to keep.
- The chosen motion as one clip. **Camera orbit** animates the current view. Turntables and physics recordings animate the models. Cameras that came with a model stay still, so each one shows the motion.

The file does not hold the HDRI, ground, lights you added or the glass reading, because glTF has no standard place for most of them. Hidden models are left out. Parts hidden inside a visible model come back. If a file contains several scenes, only the one on screen is saved.

The scene keeps the size shown in the viewer, with embedded lights and colored glass adjusted to match. For real-world scale, use **Scene → Import scale** or press `N` before importing.

USDZ packages keep textures together. When opening loose USD files, include their textures. USD features the viewer cannot read, such as unsupported shader networks, cannot carry over. A separate `.gltf` or a GLB with linked resources still requires a self-contained GLB for scene export.

Existing Draco-compressed GLB meshes keep their compression. The viewer does not apply Draco to converted USDZ geometry. A scene GLB can be larger than its source files. If your phone runs low on memory, hide models you can leave out and export again.

Open the file here again to replay it with its cameras, or use it in another application. A saved turntable or orbit starts at once.

### Record physics

1. Turn physics on with `P` if it is paused, then choose **Record physics**.
2. Select a model. Press `D` to drop it or `Shift+D` to tumble it. On a phone, tap **Drop** or **Tumble**. You can also move an unheld model with the gizmo and let go.
3. Recording starts at the first movement and stops when everything settles, or after 60 seconds.
4. Preview or export the **Physics recording**.

Each model moves as one solid piece. In a scene GLB, dropped models rest at their final pose until the clip plays.

The export uses the current camera, lighting and canvas size in normal mode. Keep the window size and models unchanged until it finishes. A loop's last key usually repeats its first, so the sequence stops one frame short of the end. A physics recording keeps its final frame. Import the numbered images into a video editor as an image sequence at the same frame rate.

### Lights

| Key | Action |
| --- | --- |
| `1` / `2` / `3` / `4` | Add a point / spot / area / directional light |
| `W` / `E` | Move / aim the selected light |
| `,` / `.` | Make the selected light warmer / cooler |
| `=` or `+` | Increase brightness |
| `-` | Reduce brightness |

## Run locally on Windows

Extract the repository ZIP. Keep `jpeg-preview.wasm` beside `gltf_viewer.html` for mobile JPEG previews. Open PowerShell in that folder. With Python installed, run the following command.

```powershell
python -m http.server 8000 --bind 127.0.0.1
```

Open [the local viewer](http://127.0.0.1:8000/gltf_viewer.html) in your browser. Leave PowerShell open while you work. Press `Ctrl+C` in PowerShell to stop the server.

The viewer looks for two optional files beside the HTML.

| Setting in `CONFIG` | Startup file |
| --- | --- |
| `defaultModel` | `Locator_OpenPBR.glb` |
| `defaultHDR` | First preset in `ENVIRONMENTS`: the 4K courtyard on desktop and 2K courtyard on touch |

Keep the capitalization and spaces intact, or change the two settings to match your files. Without either startup file, the viewer opens to an empty scene with neutral studio lighting.

On desktop, drop `Studio-Three-Point-4K.hdr` into the scene to try the alternate environment. Drop `Sci-Fi_Courtyard_Night_4K.exr` back in to restore the startup lighting. Older saved views that referred to a removed environment ask you to reopen its original file; the viewer does not silently substitute lighting. On a phone, **Lights → Studio 2K** loads `Studio-Three-Point-2K.hdr` from the same folder.

### Test on a phone

For the hosted version, [open Export Viewer in Safari or Chrome](https://donaldtuttle.github.io/Export-Viewer-Web/gltf_viewer.html?mobile=1). The steps below are only for testing a local copy.

On a trusted private Wi-Fi network, connect both devices to the same network. Stop the local server with `Ctrl+C`. In the extracted viewer folder, run `ipconfig` and find the computer’s Wi-Fi IPv4 address. Replace the example address in both the command and the phone URL.

```powershell
python -m http.server 8000 --bind 192.168.1.40
```

Open `http://192.168.1.40:8000/gltf_viewer.html?mobile=1` in Safari or Chrome on the phone. Other devices on that network can also access files in the served folder. Stop the server with `Ctrl+C` when finished.
