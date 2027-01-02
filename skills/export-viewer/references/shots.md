# Shot controls

Use `--shot` with a JSON object or a file containing that object. Each run writes one clean PNG and one replay JSON under a fresh basename. A prior output JSON belongs in `--replay`. It supplies the baseline settings. Pass only changes via `--shot`. Preserve the prior file on every revision.

## Camera and placement

| Field | Default | Meaning |
| --- | --- | --- |
| size | [1000,1000] | Width and height in pixels, each 96–4096 |
| azimuth | 32 | Camera orbit in degrees from viewer +Z towards +X |
| elevation | 20 | Degrees above horizontal, −89.95 to 89.95 |
| fov | 32 | Vertical field of view in degrees, 15–100 |
| fill | 0.78 | Maximum extent from target as a fraction of the limiting half-frame, 0.05–1 |
| rotation | [0,0,0] | Model [pitch X, yaw Y, roll Z] in degrees, YXZ order, after the viewer's +90° import yaw |
| offset | [0,0,0] | Camera target shift from the bounding center in viewer XYZ units |
| distance | null | Automatic fit. Specify a positive camera distance in viewer units for an intentional crop |

Use one embedded GLB 2.0. Viewer imports normalize the longest dimension to 1. The controller pauses animation at time zero, holds placement, grounds the rotated surface and fits the camera to projected mesh vertices. File +Z faces viewer +X on default import. To face source +Z straight on, use azimuth 90 and elevation 0. For an XY swatch also use ground off. Verify the front visually. For top view use elevation 89.95. For a focal length in mm and a known sensor height in mm, use vertical FOV = 2 atan(sensor height / (2 × focal length)) converted to degrees.

## Light and render

| Field | Default | Meaning |
| --- | --- | --- |
| background | "#e5e6e8" | Solid sRGB hex |
| hdriRotation | 0 | Absolute environment yaw in degrees |
| showHDR, reflectHDR | false, false | Show the panorama, include the environment in ground reflections |
| environment, key | 1, 0.55 | HDR lighting multiplier and original directional light multiplier |
| exposure, tone | 1.1, "aces" | Exposure multiplier and tone mapper, aces, agx or neutral |
| lights | [] | Additional viewer lights. See example below |
| ground | "catcher" | catcher, off, only (hide product for a ground effects pass), lit (path tracing only) |
| reflection, roughness | 0.24, 0.2 | Ground reflection strength and blur, each 0–1 |
| shadow, ao | 0.35, 0.6 | Ground cast-shadow and contact occlusion controls, each 0–1 |
| glass | "openpbr" | Use strict for a comparison with eligible KeyShot exports containing volume glass |
| transparent | "off" | "subject" saves the product alone on a transparent background. "ground" keeps its reflection and shadows. Raster only |
| samples | 0 | 0 for raster, 4 or more for path tracing. Use low samples only as proofs |

Set `--hdr /path/to/environment.hdr` or `--hdr /path/to/environment.exr` for a custom environment. Omit for the verified neutral three-point 2K studio. For its 4K version, prepare with `--three-point` then pass the runtime's Studio-Three-Point-4K.hdr explicitly. Re-pass custom paths at replay. The record includes file names and hashes, without file contents. A deliberate HDR replacement is allowed. Replay enforces model identity. To compare two models, copy the settings into independent runs, and check each fit.

**Environments with a main view.** At `azimuth` 0 and `hdriRotation` 0, the camera looks 90 degrees left of the panorama's center column. Set `hdriRotation` to 90 to put the center behind the product. To orbit and keep the same background, add the same number of degrees to both. Keep `elevation` low, about 2 to 8, or the product appears to float over the panorama's floor.

The ground shadow follows the built-in key light, even with `key` 0. To match the panorama, set `sun` with a `direction` toward its strongest light and an `intensity` of 0.01. Turn that direction along with an orbit. Shots with `sun` require NumPy and raster mode (`samples: 0`). For path tracing, omit `sun` and use the HDR for illumination.

ArtIfexia3D's `hdri_handoff.py` writes `NAME-shot.json` with these values and `NAME-spheres.glb` with gloss black, chrome and 50% grey balls. Pass the shot file via `--shot`, the spheres via `--model` and the matching environment via `--hdr`. To render the product, reuse the shot and environment with the product GLB. A sphere render's `--replay` record is tied to the sphere model. `NAME-handoff.json` lists the light direction. If `directionality` is below about 0.2, add an area light for matte products.

Transparent PNGs ignore `background` and `showHDR`. Every other setting works as usual, so approve the look on a solid background first. Check the result over a light and a dark color. Clear glass stays see-through. Tinted glass matches the render on white and looks lighter on dark colors. For an animation, the frames are transparent PNGs. MP4 cannot store transparency.

Add lights in normalized world coordinates relative to the product center. Lights aim at the center. Area requires size [width,height] in viewer units. Point and spot use candela, directional uses lux, area uses nits. For a studio shot with a cool rim, use the following as a starting point.

```json
{
  "rotation": [0, 0, 0],
  "background": "#20242b",
  "hdriRotation": 35,
  "key": 0.25,
  "shadow": 0.14,
  "reflection": 0.36,
  "lights": [
    {"type":"area", "position":[-1,1,-0.8], "size":[0.45,1.2], "intensity":18, "color":"#c6e4ff"}
  ]
}
```

## Film settings

These settings are off by default and need raster rendering (`samples` 0). Only `camera` and `framing` without `margin` also work with path tracing.

| Field | Example | Meaning |
| --- | --- | --- |
| camera | "Chase camera" | Look through this camera in the GLB. It replaces azimuth, elevation, fov, fill, rotation, offset and distance. Case and underscores do not matter |
| clip | [1.5, 9000] | Near and far limits in meters. Default is the camera's own. Raise the near limit if distant surfaces flicker |
| fog | {"color":"#c9b39a","density":0.0004} | Haze that thickens with distance, per meter of the model. The color can also be three linear numbers |
| bloom | {"strength":0.35,"radius":0.45,"threshold":2.2} | Glow around bright parts. {} uses the viewer's defaults |
| sun | {"direction":[0.9,0.45,0.1],"intensity":5} | Replaces the built-in key light. The direction points toward the sun in viewer XYZ. `space_sky.py` from ArtIfexia3D prints a matching one |
| framing | {"subject":"Spacecraft"} | What must stay in frame. See below |

**Sunlight over a landscape.** Add `"reach": 620` to carry a shadow area of ±620 meters along with the camera. Smaller is sharper. `"map": 4096` adds detail. Name open surfaces such as terrain in `"sheets": ["Canyon","Arch*"]`, or light can leak through them. Glowing parts never cast a shadow. `depth` is the length of the shadow volume, 6 × reach by default.

**For a film,** set `ground` to "off" and `showHDR` to true. With the ground off, each frame is drawn once and takes half the time.

```json
{
  "size": [1920, 1080],
  "camera": "Chase camera",
  "showHDR": true,
  "ground": "off",
  "fog": {"color": "#e8b99f", "density": 0.00042},
  "bloom": {"strength": 0.35, "radius": 0.45, "threshold": 2.2},
  "sun": {"direction": [0.885, 0.454, 0.105], "color": "#ffc48a", "intensity": 5, "reach": 620, "map": 4096, "sheets": ["Canyon", "Arch*"]},
  "framing": {"subject": "Spacecraft", "exclude": "Plume*"}
}
```

## Framing

`framing` names the subject and measures it in every picture: the gap to each edge, and how much of it is burnt out or black. `{}` measures the whole model. Names can use `*`.

**Product shots** (automatic camera)

- `subject` fits the camera to some parts only, such as the cap of a bottle.
- `exclude` leaves parts out, such as a cable.
- `"center": true` centers the visible outline. Without it, the middle of the product's box is centered, and perspective shifts the outline.

**Embedded cameras**

| Field | Default | Meaning |
| --- | --- | --- |
| margin | none | Smallest gap to keep, as a share of the frame. Without it, nothing is corrected |
| limit | 20 | Most degrees between the original and the corrected viewing direction, up and sideways together |
| smooth | 1 | Seconds to ease in and out of a correction |
| widen | 0 | Most degrees to open the lens, if the subject is too large to fit |
| occlusion | false | Also measure how much of the subject other solid parts hide. Needs `subject`. Works for product shots too |

The correction only turns the camera. Its path, and the lens unless `widen` is set, stay as they are. It makes small, smooth turns, leaves good passages alone and closes loops. If only pitch or only yaw is needed, it stays with that axis, so a level camera stays level. A turn in both directions can sometimes be slightly smaller. If both are needed, it solves them together and searches for a shorter turn. That search is a good heuristic. It does not prove that none is shorter. An action shot can look better with a cropped wing, so ask before you correct a film that someone has approved.

Check before you render. This takes a second or two and needs no browser.

```sh
python3 -B scripts/framing.py --model /path/to/flight.glb --fps 60 --shot '{"size":[1920,1080],"camera":"Chase camera","framing":{"subject":"Spacecraft","exclude":"Plume*","margin":0.04}}'
```

`before` and `after` give the smallest margin, its side and frame, and the number of cropped frames. A negative margin is outside the frame. Large meshes are reduced to their outline, which can hide about 0.1% of their size from the margins. Near a clipping plane, every point counts.

- Skins and animated shape keys are followed in every frame.
- A clip loops if the length is a whole number of passes and the end pose is left out. Then the correction closes too.
- A camera under an uneven, rotated scale is refused. Apply that scale before exporting.

Three questions have separate answers:

| Question | Answer in the report |
| --- | --- |
| Is it inside the frame edges? | `before`, `after` and `framed`, from geometry |
| Is it between the near and far planes? | `depth`, along the corrected view. It counts frames where the subject is clipped away and where it is partly cut. `clip` replaces the camera's own planes |
| Does something hide it? | Only the picture can tell. Set `"occlusion": true` and read `subject.occluded` in the record. Glass, flames, cutout leaves and faces that point away do not count as hiding |

`fits` is true only if the first two are fine and `limit` was kept.

`largest_turn_deg` is the angle between the two viewing directions. `fastest_turn_deg_s` is that angle from frame to frame, and includes the step from the last frame to the first of a loop. `largest_rotation_deg` and `fastest_rotation_deg_s` also count roll.

## Animation

`animate.py` takes the same `--shot`, `--replay` and `--hdr` options as `render.py`. Choose the motion with `--motion`.

| `--motion` | Result | Default length |
| --- | --- | --- |
| `clips` | Plays the clips in the GLB. This is the default. | Longest clip |
| `turntable` | Spins the model once. Highlights and shadows travel across it. | Longest clip, or 4 seconds |
| `orbit` | Moves the camera around the model once. The lighting stays fixed to it. | Longest clip, or 4 seconds |

```sh
python3 -B scripts/animate.py --runtime /path/to/work/runtime --model /path/to/product.glb --motion turntable --duration 4 --fps 30 --output /path/to/work/frames --video /path/to/work/turntable.mp4 --shot '{"size":[1080,1080],"transparent":"ground"}'
```

It pauses the viewer, steps the motion to exact frame times and saves `frame_0000.png` onward with an `animation.json` record. Hardware speed never drops frames. Clips keep playing during a turntable or orbit. Use a multiple of the clip length for a clean loop.

- `--fps` defaults to 15. Use 15, 30 or 60 for most video. For clips, match the source keys for a frame-accurate result.
- Loops stop one frame short because the last key repeats the first. Add `--include-end` for a one-shot animation that needs its final pose, such as a physics drop recorded in the web app.
- `--frames 0:3` renders part of the sequence. Use it for proofs, or to split a long job into separate output folders and processes. Frame numbers stay global, so the parts combine without renaming.
- `--workers auto` renders with several browsers at once, as many as fit in free memory. The default is 1. Every frame comes out the same.
- `--resume` finishes a stopped job. `frames.jsonl` lists each frame with its checksum, and only matching files are kept. Use the same command and hardware.
- `--audio sound.wav` adds sound to the video. It starts at frame 0, also for a partial range, and is cut or padded to the picture. `soundMinusPicture` in the result shows the difference in seconds.
- `--crf` sets the video quality. Default is 16. Use about 20 for a smaller file.
- `--video` also writes an H.264 MP4 in the same run and needs ffmpeg on the PATH or `pip install imageio-ffmpeg`. `--loops` repeats the frames in the video only. MP4 has no transparency, so with `transparent` the frames keep their alpha and the video shows the normal view with its `background` and ground.
- The model is grounded and framed over 25 samples of the whole motion. If `cropped` in the result lists any frames, lower `fill` or set `distance` and render again.
- Path tracing restarts for every frame. Prove one frame at the intended sample count before committing to a sequence.

## Repeat and verify

**Sun replay in skill 1.1.2.** Earlier versions could collapse the light onto its target when `sun` had no `reach`. For an exact recreation of that look, use the original skill version recorded in `skillVersion` along with its matching viewer.

To reproduce a shot or animation on another computer, prepare its matching viewer in a new folder. The scripts recognize the original pre-release renderer, v1.0.0 and v1.0.1 by their verified hashes; older records retain their original bundled environment instead of silently using the new default. For an existing matching runtime, skip setup. On Linux x64 add `--linux-shell` to setup for software rendering. Supply the original custom HDR with `--hdr` when applicable.

```sh
python3 -B scripts/prepare.py /path/to/replay-runtime --replay /path/to/animation.json
python3 -B scripts/animate.py --runtime /path/to/replay-runtime --model /path/to/product.glb --replay /path/to/animation.json --output /path/to/new-frames
```

For a still, use its shot JSON for both commands and replace `animate.py` with `render.py` and the output folder with a new PNG path. Animation replay restores motion, duration, FPS, the saved frame range and the final pose setting. Use `--frames :` for the whole timeline or `--no-include-end` for a seamless loop. Explicit options override saved values. Specify `--video` and `--loops` again for video encoding.

Use `--demo` instead of `--model` for the viewer's Locator if included during preparation. A camera-only change preserves product orientation and lighting. To make a strict A/B, start from the same replay record for each variant. The path tracer works in tiles and reports fractional samples. Report the number of complete samples rounded down. A zoom or aspect change can alter the automatic distance. Preserve distance explicitly for a tighter crop from the same camera. Relative requests add to previous settings. One stop brighter doubles exposure.

Compare the records' camera position, target, fov and observed root quaternion and position. Check observed.clipped and the rendered pixels. The JSON controls this skill. The web app does not directly import it, and this local job does not update the user's open scene. Sampled renders can differ between runs and hardware. On software WebGL, path tracing can be slow. Try a small proof with `--timeout 300` and inspect the reported sample count. Avoid simultaneous heavy renders.
