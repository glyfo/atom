# Advanced motion Skills

Atom composes reusable motion tracks and renders premium scenes through HyperFrames. The current implementation uses deterministic CPU rendering with HTML, CSS, SVG, GSAP, and 2D image transforms. WebGL and 3D remain pending in the Atom renderer.

## How composition works

Every motion Skill reads and updates the same `atom.motion-plan/v1` artifact. Skills add typed scene tracks, visual elements, and persistent elements. `motion.choreography` finalizes the frame timeline and stable seed. The Line compiles the plan into a new `timeline` Artifact before quality review and render.

The shared artifact lets a single Skill work on its own and lets a Stage combine several Skills. Each Skill accepts a JSON configuration with this shape:

```json
{
  "schema": "atom.motion-skill-config/v1",
  "skill": "motion.camera",
  "config": {
    "default": "slow-push",
    "intensity": 0.035
  }
}
```

Configuration fields and bounds are defined in `media_motion.py` and described by `schemas/motion-skill-config.schema.json`. The generated plan follows `schemas/motion-plan.schema.json`. An invalid field fails before the Skill writes a plan.

## Skills

| Atom Skill | Responsibility | Example CLI command |
|---|---|---|
| `motion.scene` | Assign scene roles and persistent element IDs | `atom skill motion-scene --input-dir PROJECT` |
| `motion.composition` | Set safe margins, text width, and grid | `atom skill motion-composition --input-dir PROJECT` |
| `motion.typography` | Animate title lines or stagger title words | `atom skill motion-typography --input-dir PROJECT` |
| `motion.camera` | Add bounded image push, pull, or drift | `atom skill motion-camera --input-dir PROJECT` |
| `motion.transition` | Vary reveal, match-cut, mask, dissolve, and resolution | `atom skill motion-transition --input-dir PROJECT` |
| `motion.graphics` | Set chart and diagram reveal behavior | `atom skill motion-graphics --input-dir PROJECT` |
| `motion.effects` | Configure grain, vignette, light sweep, and particles | `atom skill motion-effects --input-dir PROJECT` |
| `motion.synchronization` | Bind narration/caption cue frames to scene tracks | `atom skill motion-synchronization --input-dir PROJECT` |
| `motion.choreography` | Compile scene timing and element tracks to frames | `atom skill motion-choreography --input-dir PROJECT` |
| `motion.evaluate` | Sample the rendered video and report technical evidence | `atom skill motion-evaluate --input-dir PROJECT --video FILE.mp4` |

Each design command also accepts `--scene ID` to target one scene and `--config FILE` to provide a validated override. The newsletter Line invokes the nine design Skills in this order: scene, composition, typography, camera, transition, graphics, effects, synchronization, choreography. It then runs `motion.evaluate` on the silent HyperFrames render before audio mixing.

## Stage outputs

`motion.design` consumes the composed scene timeline, approved assets, resolved profile, and narration. It writes `motion-plan.json` and a compiled `scene.json` timeline. Both files appear under that Stage's `output/`; the Run-level Artifact registry records immutable copies and SHA-256 checksums.

`motion.evaluate` checks the H.264 stream, dimensions, frame count, timeline coverage, transition bounds, and sampled frame availability. It saves `motion-evaluation.json`, the contact sheet, and sampled PNG frames under `review/motion/`. The report lists what a person must review: type hierarchy, clipping, image relevance, transition continuity, and narration sync.

The Run's `trace.json` includes a Stage span and a child span for each Atom Skill invocation. The Skill spans include start/end timestamps, Skill IDs, result status, and response previews. Artifact hashes and paths are attached to their producing Stage.

## Current limits

- The title renderer maps compiled motion tracks to seekable HyperFrames and GSAP timelines. It does not generate framework source per video.
- The camera uses bounded 2D transforms. It does not track objects inside an image or simulate optical depth of field.
- The motion evaluator can detect technical and timeline faults. It cannot decide whether the visual story feels premium; inspect the contact sheet and full video.
- Cue timing uses the available scene and caption boundaries. It does not provide word-level voice alignment without word-timed transcription.
- CPU effects are limited to a seeded grain overlay, vignette, light sweep, and small particle fields. Their settings and platform performance still need measurement on each target machine.
- WebGL and 3D are not installed, registered, or used by this release.
