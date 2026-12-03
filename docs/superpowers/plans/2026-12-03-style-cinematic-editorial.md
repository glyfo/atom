# Cinematic editorial style implementation plan

> **Goal:** Give newsletter videos a consistent, photo-led editorial style across storyboard, generated images, animation, narration, and final render.

**Architecture:** Store every visual and voice setting in the shared `atom.media-style/v1` profile. Each Skill reads the same project profile. The renderer applies exact colors, fonts, type sizes, and layout; image prompts use the profile's art direction only. A style-board command renders representative scenes before full image generation.

**Tech Stack:** Python JSON profile, Source Sans 3 and Source Serif 4 font files under the SIL Open Font License, Chromium canvas renderer, existing Atom still-image endpoint, FFmpeg, and unittest fixtures.

## Style specification

| Token | Value |
| --- | --- |
| Canvas | 1080 × 1920 px, 30 fps, 9:16 |
| Safe area | 90 px left/right, 140 px top, 240 px bottom |
| Background | Ink `#101820`; panels `#18232D` |
| Main type | Warm white `#F4F1E8` |
| Secondary type | Cool gray `#B9C4CC` |
| Primary accent | Coral `#F0785A` |
| Secondary accent | Teal `#5BC8B4`; use only when the scene needs a second category |
| Display and body font | Source Sans 3, weights 400, 600, and 700 |
| Quote font | Source Serif 4, weights 400 and 600 |
| Hook title | 96 px, maximum 3 lines |
| Scene title | 72 px, maximum 3 lines |
| Body and captions | 42 px; captions maximum 2 lines |
| Labels | 34 px |
| Minimum text | 32 px |
| Image treatment | Editorial photography, one clear subject, natural or motivated light, foreground/background depth, no text or logos |
| Motion | Slow push or drift, up to 8% scale change across the scene |
| Transitions | Hard cut by default; 0.4 s dissolve between related scenes |
| Narration | Warm, informed, conversational; do not add claims absent from the source |
| Music | Optional user-supplied track, mixed below narration |

Do not place generated words, numbers, charts, or logos inside an image. Draw those elements from the scene data. Do not place project names or decorative progress bars in the final MP4. Keep the caption area clear of images and overlays.

## Shared profile contract

The project stores the selected profile in `style-profile.json` and copies its `style_id`, version, and SHA-256 into `manifest.json`. The profile contains `canvas`, `safe_area`, `palette`, `fonts`, `type_scale`, `imagery`, `motion`, `transitions`, `captions`, and `narration` objects. Skills read these values instead of defining their own styles.

## Files

- Create `style_profiles/cinematic-editorial.json` and `style_profiles/fonts/`.
- Create `style_profile.py` to validate profiles, resolve font files, and hash profile contents.
- Modify `newsletter_storyboard.py` and `media_scene.py` to use editorial type and scene-layout tokens.
- Modify `scene_assets.py` to add the profile's image direction to each reviewed scene prompt.
- Modify `media_effects.py` and `media_render.py` to apply the selected motion, transition, and caption tokens.
- Modify `media_audio.py` to pass the profile's narration direction to TTS and apply its optional music settings.
- Modify `atom_client.py`, both Homebrew formulas, `tests/test_atom.py`, and local media tests.
- Add `tests/test_style_profile.py` and `tests/fixtures/media/style-profile-newsletter.json`.
- Update `README.md`, `docs/media-scenes.md`, and `docs/newsletter-video-workflow.md`.

## Tasks

### Task 1: Add and validate the cinematic style profile

**Files:** `style_profiles/cinematic-editorial.json`, `style_profile.py`, `tests/test_style_profile.py`

- [ ] Encode every value in the style table in `style_profiles/cinematic-editorial.json` using the `atom.media-style/v1` schema.
- [ ] Reject missing palette roles, non-hex colors, nonpositive dimensions, invalid safe areas, font weights not supplied by the profile, and text sizes below 32 px.
- [ ] Resolve fonts only from the packaged font directory. Record font file hashes and family names in the resolved profile.
- [ ] Copy each selected font's OFL license into the package and include the font checksums in the profile validation output.
- [ ] Test the checked-in profile and invalid profile fixtures; assert the resolved profile hash is stable.

### Task 2: Apply the profile to newsletter scenes and generated images

**Files:** `newsletter_storyboard.py`, `media_scene.py`, `scene_assets.py`, `tests/test_newsletter_storyboard.py`, `tests/test_media_scene.py`, `tests/test_scene_assets.py`

- [ ] Make the storyboard prompt use the profile's tone, language, headline limit, and visual direction. Keep the newsletter as the only source for facts.
- [ ] Apply the profile's type sizes, palette, and safe-area layout to hook, content, quote, chart, and CTA scenes.
- [ ] Append the profile's text-free photography direction to generated image prompts without requesting exact typography or logos from the image model.
- [ ] Include profile version, hash, image prompts, and asset hashes in each project manifest.
- [ ] Test the same scene with two profile values and verify that profile tokens change the render configuration without changing source quotes or numeric data.

### Task 3: Apply motion, captions, and narration direction

**Files:** `media_effects.py`, `media_render.py`, `media_audio.py`, `tests/test_media_render.py`, `tests/test_media_audio.py`

- [ ] Make `premium-newsletter` resolve to the selected profile's slow-push, drift, cut, and dissolve rules.
- [ ] Keep captions inside the profile's safe area at 42 px and reject a profile-render combination that places captions over the main subject or data labels.
- [ ] Pass the profile's narration direction to TTS while preserving exact approved narration text.
- [ ] Keep supplied voiceover support and allow the profile to set optional music guidance without selecting or bundling a track.
- [ ] Test motion values, caption bounds, narration text preservation, and profile metadata in render/audio manifests.

### Task 4: Build a low-cost cinematic style board

**Files:** `media_render.py`, `atom_client.py`, `tests/test_media_render.py`, `tests/test_atom.py`

- [ ] Add `atom skill style-preview --style cinematic-editorial --output-dir STYLE-PREVIEW` to render one hook, one photo scene, one quote, one metric, and one CTA as PNGs and one contact sheet.
- [ ] Use a local fixture image and local renderer only. Do not call image, text, audio, or video inference.
- [ ] Show font names, sizes, hex colors, safe areas, and caption layout on a separate style-board page.
- [ ] Measure text/background contrast and flag any body, label, or caption pair below 4.5:1; flag large display type below 3:1.
- [ ] Review the contact sheet at native size and at 360 px wide. Check title wrapping, mobile readability, image crops, and caption clearance.
- [ ] Test that the preview matches the profile hash and makes no network request.

### Task 5: Package and document the style

**Files:** `atom_client.py`, `Formula/atom.rb`, Homebrew tap formula, `README.md`, `docs/media-scenes.md`, `docs/newsletter-video-workflow.md`

- [ ] Package the font files and licenses with the CLI so Chromium does not substitute system fonts.
- [ ] Show the active style ID and profile hash in the project summary and manifest.
- [ ] Document how every Skill reads the same profile and how to inspect the style board before a full render.
- [ ] Render a 10–15 second CPU sample from the same newsletter used by the data-newsroom plan and review its screenshots before selecting this direction.

