# Export Viewer guide

[Overview](../README.md) · [Touch controls](#touch-controls) · [Import](#import-a-scene) · [Glass](#compare-tinted-glass) · [Ground](#ground-reflections) · [Shortcuts](#keyboard-shortcuts) · [Local setup](#run-locally-on-windows)

The viewer starts with the Locator and a studio HDR. Phones use a 2K copy and desktop uses the full 8K original. For the full reference, see [Hosting_the_WebGL_Viewer.txt](../Hosting_the_WebGL_Viewer.txt).

## Touch controls

[Open the phone layout](https://donaldtuttle.github.io/Export-Viewer-Web/gltf_viewer.html?mobile=1) · [Open the desktop layout](https://donaldtuttle.github.io/Export-Viewer-Web/gltf_viewer.html?mobile=0)

On a phone, the regular viewer link selects the touch layout automatically. Turn your phone sideways to move the controls beside the model. Tap **?** at the top for a gesture guide. Tap an active panel again or tap its close button to return to the full viewport.

- **Orbit, zoom and pan.** Drag one finger to orbit. Pinch to zoom. Drag two fingers together to pan. The corner brackets frame the selection or the scene. The expand icon hides the interface. Tap it again to restore the controls.
- **Open files.** Tap **Open** and browse Files. Choose a GLB or USDZ for a single-file import. For glTF, select the buffer and textures with the model. Opening another model from Files places it alongside the visible models and frames the group. To work without the Locator, select it in **Scene** and tap **Remove**.
- **Select and transform.** Tap an object or its name. Choose **Move** or **Rotate** and drag the handle. Tap **Select** to put the handles away. Tap empty space or **Deselect** to clear the selection.

| Panel | Controls |
| --- | --- |
| Scene | Select models, toggle visible parts, save or recall cameras, remove objects, pause physics, drop or tumble models, control animation and choose the scale for new imports. |
| View | Frame, reset, narrow or widen the field of view, save a camera, change the background, cycle colors, toggle the HDR and show the grid, axes or bounds. |
| Lights | Add a point, spot, area or sun light. Select a light for brightness, color, warmth, movement and aim. Switch between the two studio environments. |
| Ground | Enable reflections, include the HDR, cycle strength presets, adjust roughness and toggle shadows. |
| Render | Switch between real-time and path tracing, cycle tone mapping, compare eligible glass, tune bloom and adjust the firefly filter. |

Tap the rendering label over the viewport for a quick mode switch. Path tracing uses more power and memory. Pause playing animations and keep the camera still to let the image refine. Use real-time mode if tracing is too demanding for the device.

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

**Comparing dimensions?** Imports start in normalized mode. Check the import scale before adding either model. Use `N` to switch between normalized and real-world size. This setting affects new imports only. Normalization can hide a unit mismatch by fitting each model to a similar size.

### Position the product

Left-drag to orbit, middle-drag to pan and use the wheel to zoom. Right-drag leaves the camera in place. Click a model and press `F` to frame it. Press `Esc` followed by `F` to frame the whole scene.

With physics on, each model falls onto the floor or another model. A convex hull approximates its shape, so another object can rest across a recess. Dragging with the gizmo temporarily allows overlap. Release to restore collisions and let the part settle.

The solver damps persistent slow rocking. Flat sheets get a small collision thickness of about 0.2% of their size. Press `P` to pause physics when comparing poses.

## Scene panel and saved views

Click a name to select a model or light. Double-click to frame it. Expand a model to inspect its parts. Click a part to highlight its bounds or click the dot beside it to hide it. The tree lists the first 200 parts at each level.

Hiding a model removes it from physics, shadows and reflections. Hiding an individual part leaves the model’s collision shape intact. Changes to visible geometry can take a moment while the path tracer rebuilds the scene. The built-in key and ambient lights can be switched off. Ambient light affects only the interactive view.

Choose **+ Save view** to store the camera position, target and field of view. Use the controls on a saved view to update, rename or delete it. The browser keeps views for the current site across reloads, so you can recall the same camera with different models. Local and hosted copies have separate saved views.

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
- **Background.** Choose a color or preset in the upper-left panel. The viewer remembers the last color and bloom settings. A faint horizon can appear against a near-white background under a dim HDR.

## Ground reflections

Reflections start off. Press `J` to enable them. The initial settings are **Models only**, **35% strength** and **0.15 roughness**. Press `Shift+J` to cycle the 20%, 35%, 60% and 100% strength presets. Press `K` or use the **HDR** box to switch modes.

| Floor mode | How path tracing handles it |
| --- | --- |
| Models only | A second camera under the floor traces the reflected model at half the main view’s width and height. The reflection refines with the image. The HDR still lights the model while the floor keeps its background color. |
| Models + HDR | A glossy physical floor reflects the model, lights and environment. Changing the floor material restarts accumulation. Higher roughness can take more samples to resolve. |

**Roughness** controls the spread of the reflection. In models-only mode, start at 0 for a mirror and increase the slider toward 1. The reflection stays sharpest at contact and softens with height. The strength and roughness sliders adjust the result without discarding samples in this mode.

**Fresnel** describes how reflectance changes with viewing angle. To inspect the physical floor, use path tracing with **Models + HDR** and lower the camera toward the ground. The floor uses an index of refraction of 1.5 and a minimum roughness of 0.04. The models-only overlay uses strength and a distance fade, with no separate Fresnel control.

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
| `L` / `S` | Toggle bloom / shadows |
| `G` / `A` / `B` | Toggle grid / axes / bounding boxes |
| `H` | Show or hide help and the left-side panels |

### Models and animation

| Key | Action |
| --- | --- |
| `O` / `N` | Open files / switch the scale mode for future imports |
| `Esc` / `Q` | Deselect / use the selection tool without the gizmo |
| `W` / `E` | Move / rotate the selected model |
| `D` / `Shift+D` | Drop the selection or all models again / tumble with a random orientation |
| `P` | Pause or resume physics |
| `Space` | Pause or play all animations |
| `C` | Cycle through all clips together and individual clips on the selection, or on every animated model if none is selected |
| `Delete` | Remove the selected model or light |

Embedded animations start automatically. The physics hull uses the pose at import, so moving parts in an animation do not push other models.

### Lights

| Key | Action |
| --- | --- |
| `1` / `2` / `3` / `4` | Add a point / spot / area / directional light |
| `W` / `E` | Move / aim the selected light |
| `,` / `.` | Make the selected light warmer / cooler |
| `=` or `+` | Increase brightness |
| `-` | Reduce brightness |

## Run locally on Windows

Extract the repository ZIP and open PowerShell in the folder containing `gltf_viewer.html`. With Python installed, run the following command.

```powershell
python -m http.server 8000 --bind 127.0.0.1
```

Open [the local viewer](http://127.0.0.1:8000/gltf_viewer.html) in your browser. Leave PowerShell open while you work. Press `Ctrl+C` in PowerShell to stop the server.

The viewer looks for two optional files beside the HTML.

| Setting in `CONFIG` | Startup file |
| --- | --- |
| `defaultModel` | `Locator_OpenPBR.glb` |
| `defaultHDR` | `FlashLight_ENV.hdr` on desktop or `FlashLight_ENV_2K.hdr` in the touch layout |

Keep the capitalization and spaces intact, or change the two settings to match your files. Without either startup file, the viewer opens to an empty scene with neutral studio lighting.

To try the alternate environment, drop `Studio-Three-Point-4K.hdr` into the scene. Drop `FlashLight_ENV.hdr` back in to restore the original lighting.
