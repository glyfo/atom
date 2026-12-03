# Data newsroom style implementation plan

> **Goal:** Give newsletter videos a consistent, data-led editorial style across storyboard, generated images, charts, animation, narration, and final render.

**Architecture:** Store every visual and voice setting in the shared `atom.media-style/v1` profile. Each Skill reads the same project profile. The renderer applies exact colors, fonts, type sizes, and layout; image prompts use the profile's art direction only. Charts and captions use scene data, not image generation. A style-board command renders representative scenes before full image generation.

**Tech Stack:** Python JSON profile, IBM Plex Sans and IBM Plex Mono font files under the SIL Open Font License, Chromium canvas renderer, existing Atom still-image endpoint, FFmpeg, and unittest fixtures.

## Style specification

| Token | Value |
| --- | --- |
| Canvas | 1080 × 1920 px, 30 fps, 9:16 |
| Safe area | 90 px left/right, 140 px top, 240 px bottom |
| Background | Warm paper `#F7F5EF`; panels white `#FFFFFF` |
| Main type | Charcoal `#17212B` |
| Secondary type | Slate `#55616D` |
| Primary accent | Cobalt `#315FE8` |
| Secondary accent | Coral `#D9534A`; use only when the scene needs a second category |
| Display and body font | IBM Plex Sans, weights 400, 600, and 700 |
| Data and source font | IBM Plex Mono, weights 400 and 600 |
| Hook title | 92 px, maximum 3 lines |
| Scene title | 68 px, maximum 3 lines |
| Body text | 40 px |
| Captions | 42 px, maximum 2 lines |
| Labels | 32 px |
| Minimum text | 32 px |
| Numeric callouts | 64 px; use IBM Plex Mono for the value |
| Image treatment | Clean editorial photography with clear focal subject; one image per image-led scene, no text or logos |
| Graphic treatment | High-contrast data panels, restrained grid lines, direct labels, SVG diagrams |
| Motion | Short chart and number reveals; still-image drift is optional and limited to 5% scale change |
| Transitions | Hard cut by default; 0.3 s wipe only for a change in topic or data |
| Narration | Direct, clear explainer tone; state figures exactly as approved in the storyboard |
| Music | Optional user-supplied track, mixed below narration |

Do not render words, numbers, chart values, or logos inside generated images. Use the profile's palette and fonts for actual scene text and chart labels. Do not place project names or decorative progress bars in the final MP4. Keep the caption area clear of images and overlays.

## Shared profile contract

The project stores the selected profile in `style-profile.json` and copies its `style_id`, version, and SHA-256 into `manifest.json`. The profile contains `canvas`, `safe_area`, `palette`, `fonts`, `type_scale`, `imagery`, `charts`, `motion`, `transitions`, `captions`, and `narration` objects. Skills read these values instead of defining their own styles.

## Files

- Create `style_profiles/data-newsroom.json` and `style_profiles/fonts/`.
- Create `style_profile.py` to validate profiles, resolve font files, and hash profile contents.
- Modify `newsletter_storyboard.py` and `media_scene.py` to use data-newsroom type and scene-layout tokens.
- Modify `scene_assets.py` to add the profile's image direction to selected image-scene prompts.
- Modify `media_effects.py` to build chart and diagram styles from the profile.
- Modify `media_render.py` to apply profile motion, transition, chart, and caption tokens.
- Modify `media_audio.py` to pass the profile's narration direction to TTS and apply its optional music settings.
- Modify `atom_client.py`, both Homebrew formulas, `tests/test_atom.py`, and local media tests.
- Add `tests/test_style_profile.py` and `tests/fixtures/media/style-profile-newsletter.json`.
- Update `README.md`, `docs/media-scenes.md`, and `docs/newsletter-video-workflow.md`.

## Tasks

### Task 1: Add and validate the data-newsroom style profile

**Files:** `style_profiles/data-newsroom.json`, `style_profile.py`, `tests/test_style_profile.py`

- [ ] Encode every value in the style table in `style_profiles/data-newsroom.json` using the `atom.media-style/v1` schema.
- [ ] Reject missing palette roles, non-hex colors, nonpositive dimensions, invalid safe areas, font weights not supplied by the profile, and text sizes below 32 px.
- [ ] Resolve fonts only from the packaged font directory. Record font file hashes and family names in the resolved profile.
- [ ] Copy each selected font's OFL license into the package and include the font checksums in the profile validation output.
- [ ] Test the checked-in profile and invalid profile fixtures; assert the resolved profile hash is stable.

### Task 2: Apply the profile to newsletter scenes, charts, and generated images

**Files:** `newsletter_storyboard.py`, `media_scene.py`, `scene_assets.py`, `media_effects.py`, `tests/test_newsletter_storyboard.py`, `tests/test_media_scene.py`, `tests/test_scene_assets.py`, `tests/test_media_skills.py`

- [ ] Make the storyboard prompt use the profile's tone, language, headline limit, and visual direction. Keep the newsletter as the only source for facts.
- [ ] Apply the profile's type sizes, palette, and safe-area layout to hook, content, quote, chart, diagram, and CTA scenes.
- [ ] Use IBM Plex Mono for numbers, source notes, and chart labels. Keep chart values and labels in the scene JSON and renderer.
- [ ] Append the profile's photography direction to generated-image prompts without asking the image model to draw words, charts, logos, or numbers.
- [ ] Include profile version, hash, image prompts, source references, and asset hashes in each project manifest.
- [ ] Test that changing the style profile changes rendered colors and fonts without changing source quotes or chart values.

### Task 3: Apply newsroom motion, captions, and narration direction

**Files:** `media_effects.py`, `media_render.py`, `media_audio.py`, `tests/test_media_render.py`, `tests/test_media_audio.py`

- [ ] Make `premium-newsletter` resolve to this profile's hard cuts, topic-change wipes, 5% image movement limit, and short chart reveals.
- [ ] Keep captions inside the profile's safe area at 42 px and reject a layout that covers data labels or the chart focal area.
- [ ] Pass the profile's narration direction to TTS while preserving exact approved narration text and numeric values.
- [ ] Keep supplied voiceover support and let the profile set optional music guidance without choosing or bundling a track.
- [ ] Test chart motion, caption bounds, narration text preservation, and profile metadata in render/audio manifests.

### Task 4: Build a low-cost data-newsroom style board

**Files:** `media_render.py`, `atom_client.py`, `tests/test_media_render.py`, `tests/test_atom.py`

- [ ] Add `atom skill style-preview --style data-newsroom --output-dir STYLE-PREVIEW` to render one hook, one editorial photo, one chart, one quote, and one CTA as PNGs and one contact sheet.
- [ ] Use local fixtures and the local renderer only. Do not call image, text, audio, or video inference.
- [ ] Show font names, sizes, hex colors, safe areas, chart style, and caption layout on a separate style-board page.
- [ ] Measure text/background contrast and flag body, label, and caption pairs below 4.5:1; flag large display type below 3:1.
- [ ] Review the contact sheet at native size and at 360 px wide. Check chart labels, headline wrapping, image crops, and caption clearance.
- [ ] Test that the preview matches the profile hash and makes no network request.

### Task 5: Package and document the style

**Files:** `atom_client.py`, `Formula/atom.rb`, Homebrew tap formula, `README.md`, `docs/media-scenes.md`, `docs/newsletter-video-workflow.md`

- [ ] Package the font files and licenses with the CLI so Chromium does not substitute system fonts.
- [ ] Show the active style ID and profile hash in the project summary and manifest.
- [ ] Document how every Skill reads the same profile and how to inspect the style board before a full render.
- [ ] Render a 10–15 second CPU sample from the same newsletter used by the cinematic-editorial plan and review its screenshots before selecting this direction.

