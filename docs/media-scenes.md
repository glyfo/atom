# Media scene project reference

`scene-compose` writes a portable scene project. `scene-render` reads the project and writes an H.264 MP4. Both Skills run on macOS. `scene-compose` uses the Atom text service only when it drafts a storyboard from a newsletter.

The renderer uses one shared typography scale across visual components. It keeps labels at or above 32 px on the 1080 × 1920 canvas, uses 42 px captions, and truncates labels that do not fit instead of squeezing them to unreadable sizes.

## Project files

| File | Purpose |
| --- | --- |
| `source.md` | Newsletter text used as the source |
| `draft.json` | Prompt, raw text-model response, usage, and validated draft |
| `storyboard.json` | Editable script, scene text, visual notes, and source excerpts |
| `scene.json` | Normalized, render-ready scene timeline |
| `index.html` | Self-contained scene preview and browser renderer |
| `manifest.json` | Source and output hashes, pattern, settings, versions, and timings |
| `assets/` | Local media referenced by the storyboard |

## Scene project schema

`scene.json` uses `atom.media-scene/v1` and contains:

```json
{
  "schema_version": "atom.media-scene/v1",
  "pattern": "hook-story-cta",
  "canvas": { "width": 1080, "height": 1920 },
  "fps": 30,
  "title": "The newsletter headline",
  "target_duration_seconds": 45,
  "theme": { "background": "#111722", "foreground": "#f5f3ee", "accent": "#54d6bd", "muted": "#b8c5d0" },
  "scenes": [
    {
      "id": "hook",
      "kind": "hook",
      "duration_seconds": 4,
      "headline": "A short opening hook",
      "body": "The video title",
      "image": null,
      "effects": [
        { "type": "kinetic-type", "entrance": "rise", "emphasis": "underline" },
        { "type": "editorial-pacing", "tempo": "balanced" }
      ]
    }
  ],
  "assets": []
}
```

The `scenes` array contains one hook, three to five content scenes, and one closing call to action. The renderer assigns content-scene durations in proportion to their narration word counts. The total duration matches `target_duration_seconds`. The optional `theme` and per-scene `effects` fields control reusable visual components. Projects without these fields keep the default appearance.

Storyboard image paths must be relative to the project directory. The renderer rejects absolute paths, paths outside the project directory, missing files, and unsupported extensions. Supported images are PNG, JPEG, and WebP.

## Composition patterns

`hook-story-cta` opens with the main hook, presents the newsletter's points in order, and closes with a call to action. `insight-breakdown-cta` frames the main insight, breaks it into short scenes, and closes with a call to action.

Both patterns use the same vertical canvas, timeline schema, renderer, and manifest format. Pattern names determine composition rules, not independent rendering engines.

## Composable effects

Run `atom skill style-preview` to compare the bundled `cinematic-editorial` and `data-newsroom` profiles before composing. Each project stores its selected profile, fonts, profile checksum, and font checksums. `atom skill scene-effects --input-dir PROJECT --recipe newsletter-editorial`, `--recipe data-story`, or `--recipe premium-newsletter` applies reusable effects while preserving the selected profile palette. A recipe may add section labels, profile-allowed scene transitions, and source-backed quote cards. Run a component command to add one effect. Each command updates the scene project and keeps earlier components, so you can build a composition step by step. To select several components in one operation, use `scene-effects --effects effects.json`. The effects file uses `atom.media-effects/v1` and can set a global theme or select components by scene ID:

```json
{
  "schema_version": "atom.media-effects/v1",
  "theme": { "background": "#101722", "foreground": "#f5f3ee", "accent": "#ed7254", "muted": "#b8c5d0" },
  "scenes": {
    "hook": [
      { "type": "kinetic-type", "entrance": "pop", "emphasis": "highlight" },
      { "type": "editorial-pacing", "tempo": "energetic" }
    ],
    "market-shift": [
      { "type": "stat-callout", "value": "42%", "label": "year-over-year growth", "source": "Newsletter, April 2026" }
    ]
  }
}
```

The sixteen components are `kinetic-type` (rise, fade, or pop with an underline or highlight), `image-parallax`, `image-motion`, `stat-callout`, `brand-motion-kit` (project theme), `editorial-pacing`, `lower-third`, `quote-card`, `kinetic-captions`, `number-counter`, `bar-chart`, `line-chart`, `flow-diagram`, `section-label`, `image-treatment`, and `scene-transition`. A scene can combine components, with one main quote, chart, or flow panel, or one metric card. Add `brand-motion-kit` to the global `effects` array or set the top-level `theme` only for a deliberate project override. Add visual and data components under a specific scene ID. `image-parallax` needs two aligned local image layers, `background_path` and `foreground_path`, beneath the project directory. `image-motion` selects static, slow push, slow pull, or horizontal drift for a still; the renderer caps scale change at the selected profile's limit. It does not generate natural motion. `image-treatment` applies a CPU color filter to an existing image or parallax layers. `scene-transition` blends complete scene clips at their boundary using cuts, dissolves, wipes, or pushes.

`quote-card` text must exactly match an excerpt in that scene's `source_quotes`. Caption cues use local scene time and must fit inside the scene duration. The counter, chart, and flow diagram display the supplied values and labels; they do not calculate or verify the underlying data. Include the data source in the scene text or labels when the audience needs it.

The individual commands accept these inputs:

| Skill | Required arguments | Optional arguments |
| --- | --- | --- |
| `kinetic-type` | `--input-dir` | `--scene`, `--entrance rise\|fade\|pop`, `--emphasis none\|underline\|highlight` |
| `image-parallax` | `--input-dir`, `--scene`, `--background`, `--foreground` | `--direction left\|right`, `--intensity` |
| `image-motion` | `--input-dir`, `--scene`, `--mode static\|slow-push\|slow-pull\|horizontal-drift` | `--direction left\|right` |
| `stat-callout` | `--input-dir`, `--scene`, `--value`, `--label` | `--source` |
| `brand-motion-kit` | `--input-dir` | `--background`, `--foreground`, `--accent`, `--muted` |
| `editorial-pacing` | `--input-dir` | `--scene`, `--tempo calm\|balanced\|energetic` |
| `lower-third` | `--input-dir`, `--scene`, `--label` | `--detail`, `--source` |
| `quote-card` | `--input-dir`, `--scene`, `--quote` | `--attribution` |
| `kinetic-captions` | `--input-dir`, `--scene`, `--cues cues.json` | — |
| `number-counter` | `--input-dir`, `--scene`, `--value`, `--label` | `--prefix`, `--suffix`, `--decimals`, `--duration-seconds` |
| `bar-chart` | `--input-dir`, `--scene`, `--title`, `--data bars.json` | — |
| `line-chart` | `--input-dir`, `--scene`, `--title`, `--data series.json` | — |
| `flow-diagram` | `--input-dir`, `--scene`, `--steps '["Read","Review"]'` | — |
| `section-label` | `--input-dir`, `--scene`, `--text` | — |
| `image-treatment` | `--input-dir`, `--scene` | `--style cinematic\|warm\|cool\|mono` |
| `scene-transition` | `--input-dir`, `--scene` | `--mode cut\|dissolve\|wipe\|push\|none`, `--duration-seconds` |

`kinetic-captions --cues` reads a JSON object with a `cues` array, or a JSON array directly. A cue has `start_seconds`, `end_seconds`, and `text`. `bar-chart --data` reads an `items` array of `{ "label", "value" }` entries. `line-chart --data` reads a `points` array with the same fields. Keep charts to a few clear labels so they remain readable on mobile.

`newsletter-editorial` combines animated title entrances and balanced pacing. `data-story` emphasizes the hook and animates metric callouts where scene data includes a `metric`. `premium-newsletter` adds an editorial section label and scene transition, and places source-backed excerpts in quote cards. Apply effects before rendering. The effects use the local CPU with the existing Chromium and FFmpeg setup; they do not require the Atom node or a GPU.

## Render settings and limits

`scene-render --preset linkedin` renders at 1080 × 1920 and 30 fps. It uses Playwright-controlled Chromium for canvas capture and FFmpeg with H.264, `yuv420p`, and `+faststart` for MP4 output. Chromium disables GPU acceleration. The renderer creates silent clips from text, shapes, supplied images, and configured effects.

The renderer accepts projects up to 60 seconds. It writes to a temporary file, checks the codec, dimensions, duration, and frame count with ffprobe, and replaces the requested output only after those checks pass. It records tool versions and SHA-256 hashes in `manifest.json`.

`atom test cpu` renders a 30-second sample with all sixteen media components and writes `atom-cpu-test/run-1/cpu-skills-check.mp4` plus `report.json`. The report records MP4 properties, Chromium capture duration, and each scene's captured start time. The renderer normalizes scenes individually so CPU load does not shift the storyboard timing. Technical validation confirms container and stream properties, and the sample helps inspect visual treatment and animation. It does not score editorial accuracy, layout quality, visual appeal, or audience fit. Review the actual video manually before publishing.
