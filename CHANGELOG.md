# Export Viewer changelog

## v1.0.1 · Skill 1.1.2

The web viewer is unchanged.

### Fixed

- Measure the key light’s distance before changing its position. A `sun` without `reach` could land on its own target and lose both light and shadow. Replays of those shots can look different, including shots through embedded cameras. The pinned viewer and previous renderer revisions are unchanged.

### Added

- Directions for environments with a main view: `hdriRotation` 90 puts the panorama center behind the product.
- Read the shot file and test balls from ArtIfexia3D's `hdri_handoff.py`.
- ARM Linux note for `--browser` and `--software`.

## v1.0.1 · Skill 1.1.1

- Replace the browser startup environment with the supplied Sci-Fi Courtyard Night EXR (4K desktop, 2K touch). Presets and saved-view lookups share one catalog.
- The rendering skill uses a neutral three-point studio by default and routes custom HDR or EXR through a format-aware, asset-independent input. Archived pinned renderer revisions retain their original environment for reproducing old shots.
- Refresh the downloadable skill ZIP.

## Skill 1.1.0

The web viewer is unchanged and stays at v1.0.0.

### Added

- Look through a camera inside a GLB, for stills and animation, with fog, bloom and a sun whose shadows travel with the camera.
- Measure how the subject sits in the frame before rendering. Turn an embedded camera just enough to keep it there.
- Render a whole product line from one production JSON with `produce.py`, and share that file with ArtIfexia3D.
- Check stills, sequences and videos with `qc.py`. It writes a report with suggested fixes, contact sheets and questions for a visual review.
- `animate.py`: several browsers at once, verified resume, sound and video quality.
- An approval holds only for the production, jobs, settings, limits, questions, completed checks, file and sheet checksums it was given for.
- `produce.py` checks every expected frame, record and video in each run, and restores only what is missing or damaged.
- Output names that would collide are refused before rendering, also where capitals make no difference. Files of an earlier plan move only with `--replace`.
- Every frame in a log names its job. A resumed job refuses frames whose job or renderer is unknown.
- A contact sheet counts only for the jobs and the take that it shows. After another `--only` or a stop, a normal run draws it again without rendering.
- Only files that were drawn here and never changed are replaced or removed. Notes on or beside a contact sheet are kept.
- A finish is used only while the base model it was built from is still the file on disk.
- Framing follows skins and animated shape keys. It reports frame edges, near and far planes, and occlusion separately. Its limit counts both axes together.

### Fixed

- Animated GLB files stopped with "Failed to execute 'contains' on 'Node'". The AgX and neutral tone mappers failed the same way.
- Animations stopped after ten frames if they rendered faster than ten frames per second, because Chromium drops further downloads. This can affect any computer with a graphics card.
- Loading a large GLB could take several gigabytes in the Playwright driver, a different amount each time. Models now load from a temporary local server.
- An interrupted video encode could leave a partial file under the final name. Videos now appear only when complete.

### Compatibility

- Shots and animations without the new settings give the same pixels as before. Earlier records still replay.
- Embedded cameras and framing need NumPy. Automatic worker numbers need psutil.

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
