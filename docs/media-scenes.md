# Media scene project reference

`scene-compose` writes a portable scene project. `scene-render` reads the project and writes an H.264 MP4. Both Skills run on macOS. `scene-compose` uses the Atom text service only when it drafts a storyboard from a newsletter.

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

Run `atom skill scene-effects --input-dir PROJECT --recipe newsletter-editorial` or `--recipe data-story` to apply a named composition to an existing project. Run `kinetic-type`, `image-parallax`, `stat-callout`, `brand-motion-kit`, or `editorial-pacing` to apply one component by itself. Each component command updates the scene project and keeps earlier components, so you can build a composition step by step. To select several components in one operation, use `scene-effects --effects effects.json`. The effects file uses `atom.media-effects/v1` and can set a global theme, apply components to every scene, or select components by scene ID:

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

The base components are `kinetic-type` (rise, fade, or pop with an underline or highlight), `image-parallax`, `stat-callout`, `brand-motion-kit` (project theme), and `editorial-pacing` (calm, balanced, or energetic entrances). A scene can combine components. Add `brand-motion-kit` to the global `effects` array or set the top-level `theme`; both change the project's colors. Add `image-parallax` and `stat-callout` under a specific scene ID. `image-parallax` needs two aligned local image layers, `background_path` and `foreground_path`, beneath the project directory. It moves those supplied layers at different rates; it does not separate an image or generate natural motion. Add a `metric` object with `value`, `label`, and `source_quote` to a content scene. The value must appear verbatim in the quote, and the quote must match one of that scene's exact newsletter excerpts. The `data-story` recipe uses that metric to create a callout.

The individual commands accept these inputs:

| Skill | Required arguments | Optional arguments |
| --- | --- | --- |
| `kinetic-type` | `--input-dir` | `--scene`, `--entrance rise\|fade\|pop`, `--emphasis none\|underline\|highlight` |
| `image-parallax` | `--input-dir`, `--scene`, `--background`, `--foreground` | `--direction left\|right`, `--intensity` |
| `stat-callout` | `--input-dir`, `--scene`, `--value`, `--label` | `--source` |
| `brand-motion-kit` | `--input-dir` | `--background`, `--foreground`, `--accent`, `--muted` |
| `editorial-pacing` | `--input-dir` | `--scene`, `--tempo calm\|balanced\|energetic` |

`newsletter-editorial` combines branded colors, animated title entrances, and balanced pacing. `data-story` emphasizes the hook and animates metric callouts where scene data includes a `metric`. Apply effects before rendering. They run on the local CPU with the existing Chromium and FFmpeg setup.

## Render settings and limits

`scene-render --preset linkedin` renders at 1080 × 1920 and 30 fps. It uses Playwright-controlled Chromium for canvas capture and FFmpeg with H.264, `yuv420p`, and `+faststart` for MP4 output. Chromium disables GPU acceleration. The renderer creates silent clips from text, shapes, supplied images, and configured effects.

The renderer accepts projects up to 60 seconds. It writes to a temporary file, checks the codec, dimensions, duration, and frame count with ffprobe, and replaces the requested output only after those checks pass. It records tool versions and SHA-256 hashes in `manifest.json`.

Technical validation confirms the container and stream properties. It does not score editorial accuracy, layout quality, visual appeal, or whether the video suits a particular audience. Review the MP4 manually before publishing.
