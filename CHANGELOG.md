# Export Viewer changelog

## v1.0.0

First numbered release of the web viewer and its companion skill.

### Web viewer

- Save transparent PNGs, PNG sequences and H.264 video. Record a physics drop or animate a turntable or camera orbit.
- Export a single Scene GLB with visible GLB and USDZ models, cameras and motion. Open embedded cameras and control animation on phones.
- Use smaller phone previews for large embedded textures and 2K studio lighting. If the WebAssembly JPEG decoder cannot decode a large image, the browser retries it. Native GLB images stay intact in Scene GLB exports.
- Reduce shimmering highlights on rough ground reflections and preserve clearcoat highlights in the WebGL path tracer.
- Find the build in Keyboard shortcuts on desktop or the touch guide on phones.

### Skill

- Run the same viewer build as the web release. Prepare the original renderer for earlier shot records with `prepare.py --replay`.
- Replay a turntable, camera orbit or clip from `animation.json` with its motion, timing, frame range and final-pose choice. Command-line options override saved values.
- Use `--demo` for stills and animations after including the Locator during setup.

### Compatibility

The browser fallback may decode a full-size JPEG before resizing. Physical iPhone memory limits vary. For a model that still exceeds device memory, resize the source textures on a desktop. The phone preview leaves the source file unchanged.

The WebGL path tracer stays at 0.0.28. Its [successor removed the WebGL renderer](https://github.com/gkjohnson/three-gpu-pathtracer/releases/tag/v0.0.29).

See [asset terms](ASSET-TERMS.md) before redistributing sample models or environments.
