# Newsletter Scene Assets Implementation Plan

> **Goal:** Give every newsletter scene an intentional visual treatment and make selected still-image assets easy to generate, review, replace, and trace.

**Architecture:** Extend the storyboard with explicit visual intent and an image prompt. A new `scene-assets` CLI skill uses the existing authenticated `/image` endpoint only for scenes marked for generated imagery, stores the PNGs inside the project, and creates an HTML contact sheet. The user reviews generated images before rebuilding the scene bundle; CPU video rendering consumes only approved project assets.

**Tech Stack:** Python standard library, Atom authenticated image endpoint, existing storyboard and scene schemas, PNG files, self-contained HTML contact sheet, unittest mocks.

## Global constraints

- Keep image inference separate from all video rendering; do not request `/video`.
- Generate no writing, charts, numbers, logos, watermarks, or interface mockups inside images. Render those from scene data.
- Generate imagery for selected scenes only; retain typographic and data-led scenes when those communicate the story better.
- Keep each generated image and prompt traceable to exactly one scene and one source newsletter.
- Require a connected Atom server only for generated imagery; supplied-image workflows remain local.
- Limit generation to five scene images per invocation and keep the existing per-image and total-asset size limits.

## Files

- Modify `newsletter_storyboard.py` for visual-mode and image-prompt schema fields.
- Create `scene_assets.py` for image prompt construction, authenticated generation orchestration, image persistence, and contact-sheet output.
- Modify `media_scene.py` to consume approved `image_path` assets and include their provenance in the scene manifest.
- Modify `atom_client.py` to register and run `scene-assets`.
- Create `tests/test_scene_assets.py`; extend `tests/test_newsletter_storyboard.py`, `tests/test_media_scene.py`, and `tests/test_atom.py`.
- Update `README.md`, `docs/newsletter-video-workflow.md`, and `docs/media-scenes.md`.
- Add `scene_assets.py` to both Homebrew formula file lists when packaging.

## Interface contract

Each storyboard scene adds:

```json
{
  "visual_mode": "generated_image",
  "visual_direction": "Wide editorial view of a coastal wind farm at dusk",
  "image_prompt": "Photorealistic editorial image ... no text, numbers, logos, or watermark",
  "image_path": null
}
```

Allowed `visual_mode` values are `generated_image`, `supplied_image`, `data_graphic`, `diagram`, and `typography`. `image_path` is required for `supplied_image`, optional before generation for `generated_image`, and forbidden for the three non-image modes. `scene-assets` accepts `--input-dir PROJECT`, `--generate-missing`, optional repeatable `--scene ID`, and `--force` to regenerate only explicitly selected generated-image scenes; it writes PNG files under `assets/generated/`, updates only generated asset references in `storyboard.json`, and writes `asset-plan.json` plus `asset-review.html`.

## Tasks

### Task 1: Make visual intent part of the reviewed storyboard

**Files:** `newsletter_storyboard.py`, `tests/test_newsletter_storyboard.py`, `docs/newsletter-video-workflow.md`

- [ ] Update the storyboard prompt to request one allowed `visual_mode`, one concrete `visual_direction`, and a text-free `image_prompt` for each scene.
- [ ] Validate the allowed visual modes and require nonempty visual directions. Require image prompts only for generated-image scenes; reject image paths on data, diagram, and typography scenes.
- [ ] Preserve existing source-quote verification and `image_path` path safety. Keep `image_path: null` when an image has not been generated or supplied.
- [ ] Add passing-schema tests for every visual mode, and failing-schema tests for a missing direction, unsupported mode, missing supplied image, and image prompt that is empty.
- [ ] Document that the user reviews the storyboard before calling image inference.

### Task 2: Generate and record selected scene images

**Files:** `scene_assets.py`, `atom_client.py`, `tests/test_scene_assets.py`, `tests/test_atom.py`

- [ ] Implement `generate_scene_assets(client, project_dir, scene_ids=None, limit=5)`; find only `generated_image` scenes with no `image_path`, call the existing image endpoint once per selected scene, validate PNG signature and dimensions, and store each output at `assets/generated/<scene-id>.png`.
- [ ] Use the scene's reviewed `image_prompt`, with a deterministic suffix requiring one coherent editorial still framed for the renderer's image area and prohibiting letters, readable writing, logos, charts, and watermarks. Do not send source newsletter text wholesale to the image endpoint.
- [ ] Write `asset-plan.json` with the scene ID, exact submitted prompt, returned model/profile when supplied, width, height, byte count, SHA-256, and generation elapsed time. Preserve prior successful entries if a later image request fails.
- [ ] Update only the matching storyboard scene's `image_path` after validating the image. Never overwrite a user-supplied image or regenerate an existing image unless the user explicitly selects that scene with a separate `--force` option.
- [ ] Fail before making a request if the project, storyboard, asset cap, scene ID, or required image prompt is invalid. Return a direct message if no scenes need images.
- [ ] Mock image responses in unit tests; assert one `/image` request per eligible scene, no `/video` requests, valid PNG persistence, manifest hashes, and partial-failure preservation.

### Task 3: Provide an image review sheet and attach approved assets

**Files:** `scene_assets.py`, `media_scene.py`, `tests/test_scene_assets.py`, `tests/test_media_scene.py`, `docs/media-scenes.md`

- [ ] Generate `asset-review.html` with one scene-labeled thumbnail, scene headline, visual direction, asset type, and image prompt for every visual scene.
- [ ] Make generated thumbnails local and self-contained in the project review output; do not fetch remote images when opening the sheet.
- [ ] Rebuild `scene.json` through the existing `scene-compose --storyboard ...` step so only reviewed `image_path` values are embedded into the renderer bundle.
- [ ] Record source path and hash, generated asset path and hash, and scene association in `manifest.json`.
- [ ] Test supplied-image preservation, replacement of a generated asset, safe relative paths, and stable manifest hashes.
- [ ] Document the image-generation review and recompose sequence, including how to replace one image manually.

### Task 4: Ship the CLI Skill

**Files:** `atom_client.py`, `tests/test_atom.py`, `Formula/atom.rb`, Homebrew tap formula, `README.md`

- [ ] Register `atom skill scene-assets --input-dir PROJECT --generate-missing [--scene ID]` without changing current CLI command behavior.
- [ ] Show in `atom skill list` that scene asset generation calls the connected Atom image service and that review/scene rendering run locally.
- [ ] Print generated scene IDs, number of images, contact-sheet path, and manifest path; do not print raw image base64 or JSON payloads.
- [ ] Add the module to both formulas and verify the packaged CLI imports it.
- [ ] Run storyboard, scene-asset, CLI, and local CPU media tests. Run one explicit connected-node image-only check; do not generate a GPU video.

