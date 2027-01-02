# Productions

A production file describes a whole job: products, finishes, cameras, lighting and outputs. Every combination is rendered, checked and, where you allow it, corrected.

ArtIfexia3D and Export Viewer read the same file:

1. **ArtIfexia3D** builds the finishes with `variants.py` and records a checksum for each GLB.
2. **Export Viewer** renders and checks them with `produce.py`.

Either skill works alone. Without ArtIfexia3D, list your own GLB for each variant.

## Run one

```sh
# In the ArtIfexia3D skill folder, if the file describes finishes:
python3 -B scripts/variants.py /path/to/job/plan.json /path/to/job/ready.json

# In this skill folder:
python3 -B scripts/produce.py /path/to/job/ready.json --list
python3 -B scripts/produce.py /path/to/job/ready.json --runtime /path/to/work/runtime --output /path/to/job/proofs --only "*_proof" --preview
python3 -B scripts/produce.py /path/to/job/ready.json --runtime /path/to/work/runtime --output /path/to/job/proofs --only "*_proof"
```

- `--list` checks the file and its assets and names every picture. It renders nothing.
- `--preview` picks the fewest pictures that still show every finish, camera and light. Show those to the user before the full matrix.
- `--only "*_hero_*"` renders matching names.
- `--lock new.json` fills in missing checksums. Use it if no finish needs building.
- Run the same command again after a stop. Finished pictures stay.
- A missing or damaged file is made again. A film redraws only the frames it lost, then its video. With `transparent`, a new video needs every frame's opaque view again.
- `--review` never renders. Restore lost files first by running without it. If they come back the same, the approval still holds.
- Changed limits only judge the pictures again. A picture that had been corrected starts over, in case it no longer needs the correction.
- Changed settings are refused until you add `--replace`. Only affected pictures are rendered again, and the old ones move to `rejected`.
- The same goes for a file that another plan made, or that nobody here made. With `--replace`, that whole earlier delivery moves to `rejected`.
- A file belongs to a job only if `files.jsonl` lists it. Your own files stay where they are, also with a name like `sheet-2.jpg`. If you drew on a sheet itself, your version moves to `rejected` and a clean one takes its place.
- Run one job at a time in an output folder.

## Write one

Start from [product.json](examples/product.json) or [film.json](examples/film.json). [production.schema.json](production.schema.json) defines every field.

| Part | Holds |
| --- | --- |
| products | One GLB each, with its variants |
| variants | Finishes by material name, or another GLB |
| cameras | Automatic product cameras, or a camera in the GLB. Add `motion` for a turntable, orbit or clip |
| lighting | HDR, lights, exposure, background, fog, sun |
| outputs | Size, samples, transparency, video and sound |
| shots | Which of them to combine. A list you leave out means all |
| naming | File names from {product}, {variant}, {camera}, {light}, {output}. Names that would share a file on any computer are refused, such as `Shot` and `shot`. 200 characters at most |
| qc | A policy, and limits that replace its own |
| corrections | What may be changed without asking, and how often |
| locked | Settings that no correction may touch |

- Cameras, lighting and outputs use the same settings as `--shot`. If two parts set the same one, the later part wins: camera, lighting, output, then the shot's own `settings`.
- A camera, light or output is a template. It works for any product, because products are fitted to the frame.
- Write paths relative to the production file. Absolute paths are refused, so the job runs on any computer.
- A GLB, HDR or sound that differs from its checksum is refused. Nothing is ever replaced by something similar.
- `variants.py` adds `baked` to each finish. If you change the finish or the base model later, the old GLB is refused, also by `--list` and `--review`. Move it away and run `variants.py` again. So keep the base model beside its finishes. To keep a built GLB as a model of its own, remove its `baked` entry.
- A name that appears twice in one place is refused, because JSON would silently keep only the last.

```json
"variants": {
  "teal": {"materials": {"Body": {"color": "#1F6F78", "roughness": 0.28}}},
  "brass-cap": {"materials": {"Brass": {"color": "#C9A35B", "metallic": 1, "roughness": 0.24}}, "parts": {"Lid": "Brass"}},
  "glass": {"file": "bottle-glass.glb"}
}
```

## Corrections

```json
"corrections": {"allow": ["framing", "exposure"], "max_stops": 1, "retries": 2},
"locked": ["azimuth", "fov"]
```

| Allow | May change |
| --- | --- |
| framing | `fill` and `framing.center` of a product camera, `framing.margin` of an embedded one |
| exposure | `exposure`, by `max_stops` at most |
| clip | The near and far limits of an embedded camera |

- Without `corrections`, nothing is changed. The report only suggests.
- It stops as soon as a correction does not help. Then it delivers the best attempt, usually the first, and reports the failure.
- Some faults need a decision. A light mirrored in metal stays white at any exposure. Move the light, then run again with `--replace`.

## Quality control

Two separate reviews have to agree.

**1. Measured.** `produce.py` does this by itself. For a single picture or frame folder:

```sh
python3 -B scripts/qc.py /path/to/frames --policy cinematic --model /path/to/flight.glb --video /path/to/flight.mp4 --output /path/to/check
```

| Policy | Margin | Centered | Burnt out | Also |
| --- | --- | --- | --- | --- |
| catalog | 5%, fails | 3% | 1%, fails | Floating parts fail. Product fills at least 55% |
| advertising | 3%, fails | | 3% | |
| technical | 6%, fails | 3% | 0.5%, fails | Product fills at least 50% |
| macro | any crop | | 3% | |
| cinematic | 0%, asks | | 3% | Subject closer than 0.5 m to the scene, and sudden jumps. Flat-colored frames ask, in case they are a fade. Elsewhere they fail |

*Fails* blocks delivery. Everything else asks someone to look. Change a limit with `"limits": {"margin": 0.08}`. `null` switches it off.

Flames, lamps and glow on the subject count as burnt out. Exclude those parts in `framing`, or accept them in the review.

It also checks for:

- missing, unreadable, changed, repeated or flat-colored pictures, and wrong sizes
- textures or UVs that are missing, and parts without a material
- a camera that passes through something, and near and far limits that cut the subject, in every still and every delivered frame, at the time it was rendered
- parts that float above the product in an automatic view, in the pose of a still, with skins and shape keys. What cannot be measured, such as lines or compressed geometry, never passes. The report asks about it
- a subject that other parts hide by more than half, if `framing` asks for `occlusion`
- every expected frame, record, video and sound of each job, by checksum, in every run
- loops that do not close, and the frame count, rate and sound of a video
- finishes that change nothing, and products that move from finish to finish

**2. Seen.** Open the sheets it names. Then open the listed pictures at full size. Fill in `review.json`:

- `verdict` is "pass" or "fail". Use `note` for the reason, and name the picture. It may stay empty for a pass.
- If a check could not run, such as a video check without FFprobe, a question asks whether to deliver without it.
- Answer from the pixels, never from the file name or the settings.
- Leave everything else as it is. An approval holds for the listed production, jobs, limits, settings, completed checks, file and sheet checksums, and for exactly these questions.
- If any of that changed, or an answer is missing, doubled or neither "pass" nor "fail", nothing is approved. `approval.problems` says why.
- If a contact sheet is missing or damaged, or shows another selection or take, there is no form to fill in. Run again without `--review` and look at the new sheet first. Nothing is rendered for that.
- Your answers and notes are never overwritten. A new review moves old ones to `rejected/`.
- The checksums tie an approval to files. They do not prove who gave it.

Run the same command with `--review /path/to/review.json`. The status is "pass" only if both reviews pass. Go by `status`. In `approval`, `matches` and `complete` only say how far the review got, and `accepted` repeats whether the status is "pass".

**Act on the report.** Each entry in `findings` has the measured value, the limit, where it happens and, if there is an obvious one, a `fix` with the setting to change.

**Not covered:** holes, flipped faces and parts that float sideways. Run `inspect_glb.py` from ArtIfexia3D on the model first. `qc.py --inspection` adds its warnings to the report. Parts that pass through each other are not checked. Distances to skinned or morphing scenery are not measured, and the report says so.

## Requests and what they become

| The user says | Do this |
| --- | --- |
| "Shoot all six colors from the front and the 3/4 angle on white" | 6 variants, 2 cameras, 1 light. Preview first |
| "Same shots for the new bottle" | Add a product. Keep cameras, lighting and outputs |
| "Everything a bit warmer, but don't touch the camera" | Change one lighting entry. Lock the camera settings. `--replace` |
| "Client crops tight, leave 10% all around" | `"limits": {"margin": 0.1}`, allow framing |
| "The wing leaves the picture in some frames" | `framing.py` first, then `framing.margin` on that camera |
| "Is it ready to send?" | Both reviews, then answer with the report |
