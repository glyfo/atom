# Remotion premium renderer implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Render `cinematic-premium-v2` projects with a deterministic Remotion composition instead of recording a Python Playwright Canvas.

**Architecture:** Keep Atom's Python storyboard, asset, and quality contracts. Add a project-local Remotion workspace, then use a Python bridge to export premium scene data and invoke the local Remotion CLI. Preserve the Canvas renderer only for legacy styles.

**Tech stack:** Python 3, TypeScript, React 18, Remotion 4, Chromium, FFmpeg, JSON, `unittest`.

## Global constraints

- Premium video uses Remotion only.
- Output is 1080 × 1920, 30 fps, and 30 to 60 seconds.
- The premium quality policy runs before rendering.
- Keep source-quote, approved-asset, and layout validation.
- Animate with `useCurrentFrame`, `interpolate`, and Remotion easing. Do not use CSS animation.
- Python Playwright is not a premium-render dependency.
- Do not link to the separate Glyfo Remotion project at runtime.

---

## File structure

- Create: `remotion/package.json`, `remotion/tsconfig.json`, and `remotion/remotion.config.ts`.
- Create: `remotion/src/Root.tsx`, `types.ts`, `AtomPremiumV2.tsx`, `layouts.tsx`, `motion.ts`, and `theme.ts`.
- Create: `media_remotion.py` and `tests/test_media_remotion.py`.
- Modify: `media_render.py`, `media_review.py`, `atom_client.py`, `README.md`, `docs/newsletter-video-workflow.md`, `tests/test_media_render.py`, and `tests/test_media_review.py`.

### Task 1: Create the isolated Remotion renderer

**Files:**
- Create: `remotion/package.json`
- Create: `remotion/tsconfig.json`
- Create: `remotion/remotion.config.ts`
- Create: `remotion/src/Root.tsx`
- Create: `remotion/src/types.ts`
- Test: `remotion/src/Root.test.tsx`

**Interfaces:**
- `PremiumVideoProps` contains `title`, `theme`, `fps`, `scenes`, and `targetDurationSeconds`.
- Composition ID: `AtomPremiumV2`.
- `calculateAtomMetadata` returns 1080 × 1920, 30 fps, and the scene-frame total.

- [ ] **Step 1: Write the failing metadata test**

```tsx
it('uses the JSON timeline for the composition duration', async () => {
  const metadata = await calculateAtomMetadata({props: fixtureProps});
  expect(metadata.durationInFrames).toBe(900);
  expect(metadata.width).toBe(1080);
  expect(metadata.height).toBe(1920);
});
```

- [ ] **Step 2: Add the pinned project-local dependencies**

Pin `remotion`, `@remotion/cli`, `react`, and `react-dom` to one Remotion 4 version. Add `test`, `still`, and `render` scripts. Do not add Tailwind.

- [ ] **Step 3: Register the composition**

Convert each `durationSeconds` value to frames with `Math.round(durationSeconds * 30)`. Reject empty timelines and a mismatch between the declared duration and the scene sum.

- [ ] **Step 4: Run the unit test**

Run: `npm test -- --runInBand`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add remotion
git commit -m "feat: add isolated Remotion renderer"
```

### Task 2: Implement the five premium layouts

**Files:**
- Create: `remotion/src/layouts.tsx`
- Create: `remotion/src/motion.ts`
- Create: `remotion/src/theme.ts`
- Modify: `remotion/src/AtomPremiumV2.tsx`
- Test: `remotion/src/Root.test.tsx`

**Interfaces:**
- `PremiumScene` has `id`, `layout`, `headline`, `body`, `imagePath`, `sourceQuotes`, `diagramSteps`, `durationInFrames`, and `transition`.
- `PremiumSceneLayout` receives one scene and one theme and renders one layout.

- [ ] **Step 1: Write failing layout selection tests**

```tsx
it.each(['hero-image', 'split-editorial', 'process-flow', 'evidence-card', 'closing-frame'])(
  'selects %s without a generic quote-card fallback',
  (layout) => expect(selectLayout({...fixtureScene, layout})).toBeDefined(),
);
```

- [ ] **Step 2: Implement frame-driven layouts**

Use `<Img>` and `staticFile()` for assets. Build `hero-image`, `split-editorial`, `process-flow`, `evidence-card`, and `closing-frame`. Use crop drift, staged nodes, and text reveals through Remotion hooks.

- [ ] **Step 3: Implement transitions**

Support only `cut`, `push`, and `wipe`. The Python quality policy rejects repeated adjacent transitions before React receives props.

- [ ] **Step 4: Render a still**

Run: `npx remotion still src/index.ts AtomPremiumV2 --frame=30 out/layout-smoke.png --props=fixtures/premium.json`

Expected: a readable 1080 × 1920 PNG.

- [ ] **Step 5: Commit**

```bash
git add remotion/src
git commit -m "feat: add premium Remotion scene layouts"
```

### Task 3: Bridge Atom bundles to Remotion

**Files:**
- Create: `media_remotion.py`
- Modify: `media_render.py`
- Test: `tests/test_media_remotion.py`
- Test: `tests/test_media_render.py`

**Interfaces:**
- `remotion_requirements() -> dict[str, bool]` checks Node, the local CLI, Chromium, and FFmpeg.
- `build_remotion_props(bundle_dir: Path, workspace: Path) -> Path` writes `input.json` and copies approved assets to `workspace/public/assets/`.
- `render_premium(bundle_dir: Path, output_path: Path, progress: Callable[[str], None] | None) -> dict[str, Any]` returns normal Atom render metadata.

- [ ] **Step 1: Write failing bridge tests**

```python
def test_build_remotion_props_copies_only_approved_bundle_assets(self):
    props_path = build_remotion_props(project, workspace)
    props = json.loads(props_path.read_text())
    self.assertEqual(props['scenes'][0]['imagePath'], 'assets/editorial-desk.png')
    self.assertTrue((workspace / 'public/assets/editorial-desk.png').is_file())

def test_premium_render_uses_remotion_not_playwright(self):
    with patch('media_remotion.subprocess.run') as run:
        render(project, output)
    self.assertIn('remotion', run.call_args.args[0])
```

- [ ] **Step 2: Export trusted render props**

Read `scene.json` after `require_premium_quality`. Copy only bundle-contained approved assets. Replace data URLs with `staticFile` paths and calculate the scene frame spans.

- [ ] **Step 3: Invoke and verify Remotion**

Run `node_modules/.bin/remotion render src/index.ts AtomPremiumV2 <output> --props=<input.json> --codec=h264`. Reuse FFprobe to verify codec, dimensions, frames, and duration. Save `render.engine: "remotion"` in the manifest.

- [ ] **Step 4: Preserve legacy rendering**

Route only `cinematic-premium-v2` to `render_premium`. Keep the existing Canvas path for all other styles.

- [ ] **Step 5: Run bridge tests**

Run: `python3 -m unittest discover -s tests -p 'test_media_remotion.py' -v && python3 -m unittest discover -s tests -p 'test_media_render.py' -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add media_remotion.py media_render.py tests
git commit -m "feat: render premium Atom videos with Remotion"
```

### Task 4: Render premium review frames with Remotion

**Files:**
- Modify: `media_review.py`
- Modify: `atom_client.py`
- Modify: `README.md`
- Modify: `docs/newsletter-video-workflow.md`
- Test: `tests/test_media_review.py`

- [ ] **Step 1: Write the failing review test**

```python
def test_premium_scene_review_invokes_remotion_stills(self):
    with patch('media_review.subprocess.run') as run:
        scene_review(premium_project)
    self.assertTrue(any('remotion' in call.args[0] for call in run.call_args_list))
```

- [ ] **Step 2: Route premium reviews**

Use `remotion still` at each scene midpoint. Build `contact-sheet-final.png` from those images. Do not import `playwright` on the premium path.

- [ ] **Step 3: Update the CLI and docs**

State that premium rendering requires Node, project-local Remotion packages, Chromium, and FFmpeg. Python Playwright remains a legacy-renderer requirement only.

- [ ] **Step 4: Run the focused test**

Run: `python3 -m unittest discover -s tests -p 'test_media_review.py' -v`

Expected: PASS with the Remotion command mocked.

- [ ] **Step 5: Commit**

```bash
git add media_review.py atom_client.py README.md docs tests
git commit -m "feat: review premium scenes through Remotion"
```

### Task 5: Produce and inspect the reference MP4

**Files:**
- Modify: `atom-output/premium-v2/manifest.json`
- Create: `atom-output/premium-v2/review/premium-quality.json`
- Create: `atom-output/premium-v2/review/contact-sheet-final.png`
- Create: `atom-output/premium-v2/premium-v2.mp4`

- [ ] **Step 1: Install local dependencies**

Run: `cd remotion && npm ci`

Expected: `node_modules/.bin/remotion` exists.

- [ ] **Step 2: Render and inspect**

Run: `python3 atom_client.py skill scene-render --input-dir atom-output/premium-v2 --output atom-output/premium-v2/premium-v2.mp4`

Expected: a 900-frame H.264 MP4 with `render.engine` set to `remotion`.

- [ ] **Step 3: Generate review frames**

Run: `python3 atom_client.py skill scene-review --input-dir atom-output/premium-v2 --video atom-output/premium-v2/premium-v2.mp4`

Expected: a premium quality report, six scene frames, and a contact sheet with at least four visibly different compositions.

- [ ] **Step 4: Run regression tests and commit**

Run: `python3 -m unittest discover -s tests -v && cd remotion && npm test`

Expected: PASS. Mark any missing legacy Playwright dependency test as skipped, never passed.

```bash
git add remotion media_remotion.py media_render.py media_review.py atom-output/premium-v2 README.md docs tests
git commit -m "feat: use Remotion for premium Atom videos"
```

## Coverage review

- Premium rendering never imports Python Playwright.
- Legacy styles preserve their Canvas renderer.
- Quality failure stops before the Remotion command.
- The bridge copies only approved local assets.
- The reference video and frames meet the 1080 × 1920, 30 fps, 30-second contract.
