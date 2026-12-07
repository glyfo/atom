# Premium video v2 implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce a LinkedIn video only when its source-linked storyboard, generated assets, visual composition, and review evidence meet the `cinematic-premium-v2` standard.

**Architecture:** Add a premium style profile and a small quality-policy module. The storyboard chooses a renderable layout and asset requirement for each scene. The asset skill creates portrait images for the required scenes, and the compositor renders distinct layouts instead of reusing the quote-card layout. The render and review commands enforce the policy and write a machine-readable quality report.

**Tech stack:** Python 3, JSON scene bundles, local Chromium canvas rendering, FFmpeg, Atom image endpoint, `unittest`.

## Global constraints

- Keep the LinkedIn output at 1080 × 1920 pixels and 30 frames per second.
- Keep source quotes exact. The premium policy must not permit invented claims or numbers.
- Generate only still images. Do not add a GPU video dependency.
- Save every generated image inside the project bundle under `assets/generated/`.
- Require human approval of generated images before a final render.
- Keep `cinematic-editorial` and `data-newsroom` behavior compatible with existing projects.
- Reject a premium render that fails its quality policy. Do not silently substitute generic quote cards.

---

## File structure

- Create: `media_quality.py`. Defines `PremiumQualityError`, `premium_quality_report`, and `require_premium_quality`.
- Create: `style_profiles/cinematic-premium-v2.json`. Defines the visual system, image rules, motion limits, and quality thresholds.
- Modify: `newsletter_storyboard.py`. Adds scene `layout` and `asset_required` fields, writes premium storyboard instructions, and validates their allowed values.
- Modify: `scene_assets.py`. Generates portrait assets for required premium scenes and writes the prompt, dimensions, and approval state to `asset-plan.json`.
- Modify: `media_scene.py`. Renders the premium layouts `hero-image`, `split-editorial`, `process-flow`, `evidence-card`, and `closing-frame`.
- Modify: `media_effects.py`. Adds the `premium-v2` recipe and assigns layout-specific transitions and image motion without inserting a quote card into every content scene.
- Modify: `media_review.py`. Runs the premium quality policy, emits `premium-quality.json`, and labels the result as failed when the policy fails.
- Modify: `media_render.py`. Calls `require_premium_quality` before rendering a `cinematic-premium-v2` project.
- Modify: `atom_client.py`. Exposes `cinematic-premium-v2`, chooses portrait asset dimensions for it, and presents the quality report in command output.
- Modify: `README.md` and `docs/newsletter-video-workflow.md`. Document the premium v2 workflow and its rejection conditions.
- Modify: `tests/test_storyboard.py`, `tests/test_scene_assets.py`, `tests/test_media_skills.py`, `tests/test_media_review.py`, and `tests/test_media_render.py`. Cover the policy and each premium layout path.

## Premium standard

The policy applies only to `cinematic-premium-v2`.

- A 30-second project has six scenes. At least three content scenes must use approved image assets.
- No more than two scenes may use the `typography` visual mode.
- Every scene must use one of five layout types. No layout may occur more than twice.
- The project must use at least four layout types.
- The hook and closing scenes must use `hero-image` and `closing-frame` respectively.
- Every image scene must have image motion or parallax and an image treatment.
- Adjacent scenes must not use the same transition.
- A quote card may appear once at most. It must be an evidence scene, not a fallback for a missing asset.
- Every generated asset must be portrait, at least 1024 × 1536 pixels, and marked `approved_by_operator` before rendering.

### Task 1: Add the premium style profile and storyboard contract

**Files:**
- Create: `style_profiles/cinematic-premium-v2.json`
- Modify: `newsletter_storyboard.py:34-65, 160-205`
- Modify: `tests/test_storyboard.py`

**Interfaces:**
- Consumes: newsletter source text and the selected style ID.
- Produces: every scene has `layout: str` and `asset_required: bool`.
- Allowed layouts: `hero-image`, `split-editorial`, `process-flow`, `evidence-card`, `closing-frame`.

- [ ] **Step 1: Write the failing storyboard tests**

```python
def test_premium_storyboard_requires_layout_and_required_assets(self):
    with self.assertRaisesRegex(StoryboardError, "layout"):
        validate_storyboard(premium_storyboard_without_layout, SOURCE, 30,
                            style_id="cinematic-premium-v2")

def test_premium_storyboard_rejects_a_required_image_without_prompt(self):
    with self.assertRaisesRegex(StoryboardError, "image_prompt"):
        validate_storyboard(premium_storyboard_with_blank_prompt, SOURCE, 30,
                            style_id="cinematic-premium-v2")
```

- [ ] **Step 2: Run the focused test file**

Run: `python3 -m unittest tests.test_storyboard -v`

Expected: FAIL because `validate_storyboard` does not accept `style_id` or validate premium fields.

- [ ] **Step 3: Add `cinematic-premium-v2.json`**

Use a dark ink background, warm ivory type, saturated vermilion, electric blue, and chartreuse accents. Define portrait editorial photography, no embedded text or logos, a 12 percent maximum image scale change, and transitions `cut`, `push`, and `wipe`. Add a `quality_policy` object with the numeric limits in the Premium standard.

- [ ] **Step 4: Validate premium storyboard fields**

Change `validate_storyboard` to accept `style_id: str | None = None`. When `style_id == "cinematic-premium-v2"`, require `layout` and `asset_required`. Require `generated_image` plus a nonempty text-free `image_prompt` when `asset_required` is true. Store both fields in the normalized scene.

- [ ] **Step 5: Run the focused tests**

Run: `python3 -m unittest tests.test_storyboard -v`

Expected: PASS.

- [ ] **Step 6: Commit the contract**

```bash
git add style_profiles/cinematic-premium-v2.json newsletter_storyboard.py tests/test_storyboard.py
git commit -m "feat: add premium v2 storyboard contract"
```

### Task 2: Generate and track premium portrait assets

**Files:**
- Modify: `scene_assets.py:69-146`
- Modify: `atom_client.py:640-657, 1184-1193`
- Modify: `tests/test_scene_assets.py`

**Interfaces:**
- Consumes: premium storyboard scenes where `asset_required` is true.
- Produces: `assets/generated/<scene-id>-<hash>.png` and an asset-plan entry with `width`, `height`, `prompt`, and `approval_status`.

- [ ] **Step 1: Write the failing asset tests**

```python
def test_premium_assets_use_portrait_dimensions_and_required_scenes(self):
    result = build_scene_assets(project, generate_missing=True, scene_ids=None,
                                force=False, generate=fake_image,
                                style_id="cinematic-premium-v2")
    self.assertEqual(calls[0][1:3], (1024, 1536))
    self.assertEqual(result["generated"], 3)

def test_premium_assets_reject_landscape_asset_metadata(self):
    with self.assertRaisesRegex(SceneAssetError, "portrait"):
        mark_scene_assets_reviewed(project)
```

- [ ] **Step 2: Run the focused asset tests**

Run: `python3 -m unittest tests.test_scene_assets -v`

Expected: FAIL because the asset skill uses fixed landscape dimensions and does not inspect premium requirements.

- [ ] **Step 3: Select premium asset scenes and dimensions**

Add `style_id` to `build_scene_assets`. For the premium profile, select every scene with `asset_required: true`, use 1024 × 1536 pixels, and append the profile prompt rules. Reject an approval request if an asset is landscape or below the premium minimum.

- [ ] **Step 4: Update the CLI path**

Pass the project style ID to `build_scene_assets`. For a premium project, reject `--width` or `--height` values below 1024 × 1536 unless both dimensions remain portrait and meet the minimum.

- [ ] **Step 5: Run the focused tests**

Run: `python3 -m unittest tests.test_scene_assets -v`

Expected: PASS.

- [ ] **Step 6: Commit the asset gate**

```bash
git add scene_assets.py atom_client.py tests/test_scene_assets.py
git commit -m "feat: require portrait assets for premium scenes"
```

### Task 3: Add the premium quality policy

**Files:**
- Create: `media_quality.py`
- Modify: `media_review.py:60-110`
- Modify: `media_render.py:196-284`
- Modify: `tests/test_media_review.py`
- Modify: `tests/test_media_render.py`

**Interfaces:**
- `premium_quality_report(project_dir: Path) -> dict[str, Any]` returns `{ "result": "passed" | "failed", "checks": list[dict[str, Any]] }`.
- `require_premium_quality(project_dir: Path) -> None` raises `PremiumQualityError` when the report result is `failed`.

- [ ] **Step 1: Write failing policy tests**

```python
def test_premium_report_rejects_the_old_flat_project(self):
    result = premium_quality_report(flat_project)
    failed = {check["id"] for check in result["checks"] if not check["passed"]}
    self.assertSetEqual(failed, {"approved_image_assets", "layout_variety", "motion_and_transition_variety"})

def test_renderer_refuses_a_premium_project_that_fails_quality(self):
    with self.assertRaisesRegex(RenderError, "premium quality"):
        render(project, output)
```

- [ ] **Step 2: Run the focused policy tests**

Run: `python3 -m unittest tests.test_media_review tests.test_media_render -v`

Expected: FAIL because there is no premium policy module or pre-render gate.

- [ ] **Step 3: Implement `media_quality.py`**

Read the profile `quality_policy`, `scene.json`, `storyboard.json`, and `asset-plan.json`. Emit checks named `approved_image_assets`, `typography_limit`, `layout_variety`, `required_layouts`, `motion_and_transition_variety`, and `quote_card_limit`. Include the actual count, required count, and failing scene IDs in each check.

- [ ] **Step 4: Integrate the policy into review and render**

Write `review/premium-quality.json` during `scene_review`. Add its checks to the review output. In `render`, call `require_premium_quality` before Chromium starts when the style ID is premium. Convert `PremiumQualityError` to `RenderError` with the failed check IDs.

- [ ] **Step 5: Run the focused tests**

Run: `python3 -m unittest tests.test_media_review tests.test_media_render -v`

Expected: PASS.

- [ ] **Step 6: Commit the policy**

```bash
git add media_quality.py media_review.py media_render.py tests/test_media_review.py tests/test_media_render.py
git commit -m "feat: gate premium renders on visual quality"
```

### Task 4: Render distinct premium layouts and motion

**Files:**
- Modify: `media_scene.py:102-195`
- Modify: `media_effects.py:18-24, 300-357`
- Modify: `tests/test_media_skills.py`

**Interfaces:**
- Consumes: scene `layout`, `image`, and layout-specific effects.
- Produces: canvas output for five named layouts.
- Adds recipe name `premium-v2`.

- [ ] **Step 1: Write failing renderer tests**

```python
def test_premium_v2_recipe_assigns_distinct_layout_motion(self):
    result = apply_recipe(project, "premium-v2")
    scenes = {scene["id"]: scene for scene in result["scenes"]}
    self.assertEqual(scenes["hook"]["layout"], "hero-image")
    self.assertTrue(any(item["type"] == "image-motion" for item in scenes["hook"]["effects"]))
    self.assertNotIn("quote-card", {item["type"] for item in scenes["scene-1"]["effects"]})

def test_premium_html_contains_each_layout_renderer(self):
    html = _render_html(project_with_all_premium_layouts)
    self.assertIn("hero-image", html)
    self.assertIn("split-editorial", html)
```

- [ ] **Step 2: Run the focused renderer tests**

Run: `python3 -m unittest tests.test_media_skills -v`

Expected: FAIL because `premium-v2` and layout renderers do not exist.

- [ ] **Step 3: Add the recipe**

Set `hero-image` on the hook, `closing-frame` on the CTA, and cycle the content layouts. Assign a `push`, `wipe`, then `cut` transition sequence. Give image layouts `image-motion` plus `image-treatment`. Add one quote card only when the scene layout is `evidence-card`.

- [ ] **Step 4: Add layout-specific canvas renderers**

In `_render_html`, render:

```text
hero-image       full-bleed portrait image, dark gradient, headline in lower third
split-editorial  portrait image on one side, large headline and colored rule on the other
process-flow     high-contrast flow nodes with staged reveal, no quote card
evidence-card    cropped image background with one exact source quote and an attribution band
closing-frame    image-led closing card with CTA, mark, and progress finish
```

Use profile palette keys, not hard-coded colors. Preserve safe areas and direct text labels.

- [ ] **Step 5: Run the focused tests**

Run: `python3 -m unittest tests.test_media_skills -v`

Expected: PASS.

- [ ] **Step 6: Commit the renderer**

```bash
git add media_scene.py media_effects.py tests/test_media_skills.py
git commit -m "feat: render premium v2 scene layouts"
```

### Task 5: Document, run the full suite, and produce the reference video

**Files:**
- Modify: `README.md:17-87`
- Modify: `docs/newsletter-video-workflow.md`
- Modify: `tests/test_atom.py`

**Interfaces:**
- Consumes: the completed premium scene bundle.
- Produces: an approved reference project, `premium-quality.json`, a contact sheet, and an MP4.

- [ ] **Step 1: Document the premium v2 workflow**

Document these commands in this order:

```bash
atom skill scene-compose --newsletter newsletter.md --style cinematic-premium-v2 --output-dir premium-project
atom skill scene-assets --input-dir premium-project --generate-missing
open premium-project/asset-review.html
atom skill scene-assets --input-dir premium-project --mark-reviewed
atom skill scene-compose --storyboard premium-project/storyboard.json --style cinematic-premium-v2 --output-dir premium-project
atom skill scene-effects --input-dir premium-project --recipe premium-v2
atom skill scene-review --input-dir premium-project
atom skill scene-render --input-dir premium-project --output premium-video.mp4
```

State that `scene-render` rejects the project when `premium-quality.json` fails.

- [ ] **Step 2: Add a CLI regression test**

Assert that `atom skill list` reports `cinematic-premium-v2` and `premium-v2`. Assert that the render command surfaces the first failed policy check.

- [ ] **Step 3: Run the complete test suite**

Run: `python3 -m unittest discover -s tests -v`

Expected: PASS.

- [ ] **Step 4: Create the reference bundle**

Create a premium storyboard from the newsletter. Generate the required portrait assets through the configured Atom image endpoint. Inspect the asset review page, approve only the selected assets, recompose, apply `premium-v2`, run scene review, and render the MP4.

- [ ] **Step 5: Inspect the contact sheet and report**

Open `premium-project/review/contact-sheet-final.png` and `premium-project/review/premium-quality.json`. Confirm that the six frames contain at least four layouts, three approved portrait images, and no repeated generic quote-card composition.

- [ ] **Step 6: Commit the documentation and reference artifact metadata**

```bash
git add README.md docs/newsletter-video-workflow.md tests/test_atom.py
git commit -m "docs: document premium v2 video workflow"
```

## Review coverage

- The premium policy rejects the current no-asset video.
- The policy accepts a six-scene bundle with three approved portrait assets and four layouts.
- Asset generation uses portrait dimensions for every required scene.
- The renderer uses each premium layout path.
- The render command fails before Chromium when the quality report fails.
- Existing styles keep their current test coverage and do not invoke premium-only checks.
