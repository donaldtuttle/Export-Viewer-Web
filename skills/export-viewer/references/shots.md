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

Set `--hdr /path/to/environment.hdr` for a custom Radiance HDR. Omit for the 2K FlashLight studio. To use the viewer's alternate studio, prepare with `--three-point` then pass the runtime's Studio-Three-Point-4K.hdr explicitly. Re-pass custom paths at replay. The record includes file names and hashes, without file contents. A deliberate HDR replacement is allowed. Replay enforces model identity. To compare two models, copy the settings into independent runs, and check each fit.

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
- `--video` also writes an H.264 MP4 in the same run and needs ffmpeg on the PATH or `pip install imageio-ffmpeg`. `--loops` repeats the frames in the video only. MP4 has no transparency, so with `transparent` the frames keep their alpha and the video shows the normal view with its `background` and ground.
- The model is grounded and framed over 25 samples of the whole motion. If `cropped` in the result lists any frames, lower `fill` or set `distance` and render again.
- Path tracing restarts for every frame. Prove one frame at the intended sample count before committing to a sequence.

## Repeat and verify

To reproduce a shot or animation on another computer, prepare its matching viewer in a new folder. The scripts recognize the original pre-release renderer and the v1.0.0 renderer by their verified hashes. For an existing matching runtime, skip setup. On Linux x64 add `--linux-shell` to setup for software rendering. Supply the original custom HDR with `--hdr` when applicable.

```sh
python3 -B scripts/prepare.py /path/to/replay-runtime --replay /path/to/animation.json
python3 -B scripts/animate.py --runtime /path/to/replay-runtime --model /path/to/product.glb --replay /path/to/animation.json --output /path/to/new-frames
```

For a still, use its shot JSON for both commands and replace `animate.py` with `render.py` and the output folder with a new PNG path. Animation replay restores motion, duration, FPS, the saved frame range and the final pose setting. Use `--frames :` for the whole timeline or `--no-include-end` for a seamless loop. Explicit options override saved values. Specify `--video` and `--loops` again for video encoding.

Use `--demo` instead of `--model` for the viewer's Locator if included during preparation. A camera-only change preserves product orientation and lighting. To make a strict A/B, start from the same replay record for each variant. The path tracer works in tiles and reports fractional samples. Report the number of complete samples rounded down. A zoom or aspect change can alter the automatic distance. Preserve distance explicitly for a tighter crop from the same camera. Relative requests add to previous settings. One stop brighter doubles exposure.

Compare the records' camera position, target, fov and observed root quaternion and position. Check observed.clipped and the rendered pixels. The JSON controls this skill. The web app does not directly import it, and this local job does not update the user's open scene. Sampled renders can differ between runs and hardware. On software WebGL, path tracing can be slow. Try a small proof with `--timeout 300` and inspect the reported sample count. Avoid simultaneous heavy renders.
