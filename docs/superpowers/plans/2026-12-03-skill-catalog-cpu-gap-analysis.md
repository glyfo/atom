# Newsletter video Skill catalog gap analysis

> This document compares the proposed Skill catalog with the CLI and renderer in the current repository. It prioritizes local CPU work and identifies existing node inference separately.

## Finding

The largest gap is a shared creative style contract. Atom now has a fixed renderer type scale and a `brand-motion-kit` color component, but each effect and the scene renderer still hold their own style values. No profile carries dimensions, safe areas, fonts, colors, image direction, motion, captions, and narration tone across the full workflow.

The next gaps are scene-level image planning and review, a sound pipeline, and quality checks beyond file validity. Adding more isolated effect Skills before these gaps are closed would create more controls without making the final video more coherent.

## Current inventory

The connected `atom skill list` currently reports `scene-compose`, `scene-render`, 15 CPU media components, `script-to-captions`, `linkedin-render-plan`, `audio-inspect`, `video-validate`, `image-to-motion`, and `prompt-to-image`. `prompt-to-image` runs on the Windows GPU node. Scene rendering and all media components run on the Mac CPU. `scene-compose` needs the connected Atom text service for newsletter drafting.

| Catalog area | Current state | Main gap |
| --- | --- | --- |
| `brand.analyze`, `brand.extract` | No identity-analysis Skills. A color-only `brand-motion-kit` exists. | Do not treat logo/brand extraction as the objective. Define the newsletter's shared creative style directly as tokens and rules. |
| `content.analyze`, `content.extract` | `scene-compose` drafts a script and checks exact source quotes; connected text and extraction requests also exist. | No consistent article brief with key idea, evidence, visual opportunity, risk, and audience. Semantic source support is not checked end to end. |
| `narrative.design`, `script.write` | Partly combined inside `scene-compose`. | No inspectable narrative decision or spoken-script quality report. Depends on the connected text model, not local CPU alone. |
| `creative.direct`, `scene.plan`, `visual.select` | Basic storyboard-to-scene conversion exists. | No explicit per-scene purpose, visual mode, image prompt, layout choice, or link to the selected style. |
| `palette.extract`, `palette.compose` | Missing. `brand-motion-kit` accepts colors supplied by a user. | No palette preview or automatic contrast check. Pixel sampling can run on CPU, but it cannot decide whether a palette fits the story by itself. |
| `image.generate` | One-image `prompt-to-image` runs on the Windows GPU node. | No per-scene image orchestration, prompt review, contact sheet, or regenerate-one-scene workflow. |
| `image.edit` | Missing as semantic image editing. `image-treatment` applies simple CPU filters. | No controlled crop, cleanup, or replacement workflow. Keep model-based image edits out of the CPU-only promise. |
| `image.compose` | `scene-render` places scene images and graphics; image treatment and parallax exist. | No shared layout rules or dependable scene asset review before render. |
| `graphics.chart`, `graphics.diagram`, `graphics.text` | CPU bar chart, line chart, flow diagram, titles, and labels exist. | Components are basic and do not share a profile for typography, color roles, grid, and safe areas. |
| `motion.image`, `motion.text`, `motion.chart`, `motion.diagram` | CPU image pan/zoom, kinetic type, counters, charts, diagrams, and parallax exist. | Current movement is basic. No profile-driven motion system or coordinated rhythm across scene types. |
| `motion.transition` | CPU `scene-transition` exists. | It is an overlay reveal, not a set of scene-to-scene transitions. `media_render.py` joins scenes with `concat`. |
| `video.generate` | Not supported for reliable use on the current node. | Keep deferred. Do not use it for newsletter video tests or mark it ready. |
| `scene.render` | CPU Chromium and FFmpeg render a silent 1080 × 1920 MP4. | No audio track, no style profile, no scene contact sheet, and limited transition handling. |
| `audio.voice`, `audio.music` | No TTS or music-selection Skill. A user may supply audio files to local tools. | First support a supplied narration recording; select TTS only after voice and runtime evaluation. Do not bundle unlicensed music. |
| `audio.normalize`, `audio.mix`, `video.compose` | Missing. `audio-inspect` reads file metadata. | Cannot normalize or mix narration and music, or put audio into the final MP4. FFmpeg can do this on CPU. |
| `video.captions` | `script-to-captions` writes SRT from supplied cue times; `kinetic-captions` draws supplied cues in a scene. | No speech timing, automatic script/audio alignment, or final burn-in/mux workflow. |
| `video.resize`, `video.thumbnail` | `linkedin-render-plan` writes a plan; `video-validate` checks a file. | No rendered alternate size or thumbnail asset. Both can use CPU after the master render. |
| Assurance Skills | `video-validate` checks technical video structure. Exact quote checks exist in the storyboard/effects path. | No shared style check, source-fidelity report, scene-level visual preview, audio measurements, or narrative continuity report. |

## Ranked gaps

| Priority | CPU-first capability | What it adds | Depends on |
| --- | --- | --- | --- |
| 1 | `style.profile` | One selected style defines canvas, safe areas, fonts, type sizes, palette roles, image direction, chart/diagram rules, captions, motion, and voice direction. All Skills read it. | Select one of the two visual plans in the roadmap. |
| 2 | `style.preview` | A profile-driven style board with sample hook, image, quote, chart, and CTA scenes. Shows exact colors/fonts, safe margins, and phone-width screenshots before a full render. | `style.profile`; local CPU renderer. |
| 3 | `scene.plan` + `visual.select` | Each scene gets a purpose, evidence, duration, visual mode, layout, and image prompt. They can be implemented inside `scene-compose` rather than as separate user commands. | Connected Atom text inference for drafting; deterministic CPU schema checks for validation. |
| 4 | `scene.assets` + `image.compose` | Store supplied or generated stills per selected scene, crop and color-treat them with CPU tools, and make an asset contact sheet. Existing still-image generation can supply missing photos; the video remains CPU-rendered. | Approved `scene.plan`; GPU only for optional new still images. |
| 5 | `motion.transition` refresh | Add cuts, dissolves, wipes, and pushes with scene-aware timing. Coordinate image, title, chart, and diagram movement under the selected profile. | `style.profile`; CPU renderer and FFmpeg. |
| 6 | `audio.mix` + `audio.normalize` | Accept a user-recorded voiceover and optional licensed music, balance levels, add fades, and mux them into the MP4. | CPU FFmpeg; no model required. |
| 7 | `video.captions` | Convert reviewed narration timing to SRT and burned-in captions that use the profile's font and safe area. Keep estimated timing visibly marked for review. | Approved script and voiceover; CPU timing or supplied cue marks. |
| 8 | `eval.source_fidelity` | Verify exact quotes, names, dates, figures, URLs, and storyboard source references. Report unsupported claims for review instead of claiming semantic proof from string matching. | Source and storyboard; deterministic CPU checks, optional text-model review. |
| 9 | `eval.visual_quality` + `eval.brand_alignment` | Check font availability, profile hash, color contrast, text bounds, image presence, safe areas, aspect ratio, and scene consistency. Produce screenshots and a contact sheet for human review. | `style.profile`, `style.preview`, CPU image/render checks. |
| 10 | `eval.audio_quality` + `eval.video_integrity` | Check audio stream, duration, silence/clipping indicators, loudness measurements, codec, frame size/rate, and full decode. | Mixed final MP4; CPU FFmpeg and ffprobe. |
| 11 | `video.resize` + `video.thumbnail` | Create CPU-rendered alternate aspect ratios and a chosen thumbnail from the approved timeline. | Validated master MP4 and scene profile. |

## Recommended structure

Keep user-visible Skills aligned to stages, not to every low-level effect:

1. `scene-compose` analyzes the newsletter, preserves source facts, writes the script, and produces a scene plan that names a visual mode for each scene.
2. `style-preview` renders a cheap CPU proof from the selected style before asset generation.
3. `scene-assets` gathers supplied images and optionally requests still images from the existing image model. It creates an asset contact sheet. It never calls video inference.
4. `scene-effects` applies profile-defined graphics and motion to the selected scenes.
5. `scene-render` renders the silent CPU master. `audio-mix` attaches a supplied voiceover and optional licensed music.
6. `scene-review` creates sampled PNGs and an evidence report. `video-validate` checks the final MP4. The owner reviews visual quality and listens to audio before publishing.

Keep `bar-chart`, `line-chart`, `kinetic-type`, `quote-card`, and similar components as reusable renderer components, not separate top-level user workflows. Combine `eval.visual_quality` and `eval.brand_alignment` into one style report, and combine technical checks into the existing `video-validate` command where that keeps CLI use simple.

## CPU support boundary

The Mac CPU can support style-profile validation, font and palette checks, SVG/canvas composition, charts and diagrams, image crop/treatment, image motion, text and chart animation, transitions, captions, preview frames, audio mixing/normalization, resizing, thumbnails, and media integrity checks.

Newsletter drafting uses the connected Atom text service. New photorealistic scene images use the existing Windows GPU image endpoint. TTS needs a separate local-model quality and speed check; do not make it a prerequisite for CPU audio mixing. AI video generation remains deferred.

## Sequence

1. Select one of the two concrete style plans and build its style profile and preview.
2. Add scene-level visual direction and asset planning. Verify source and layout before requesting images.
3. Improve CPU motion, transitions, graphics, and scene review.
4. Add audio mixing for supplied narration and licensed music. Evaluate local TTS as a separate optional capability.
5. Add evidence-based QA and distribution outputs after the master visual and audio path works.

