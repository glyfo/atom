# Newsletter Bookend Assets Implementation Plan

> **For agentic workers:** Execute inline under the active request; keep the existing Factory Line and stage contracts.

**Goal:** Give the newsletter video's opening and closing scenes dedicated, reviewable image assets instead of borrowing the first and last story stills.

**Architecture:** Store hook and CTA image briefs under optional `bookend_assets` in the storyboard. The existing asset Stage generates and records them with ordinary assets, the review Stage approves them, scene composition binds them to the matching bookend scenes, and the HyperFrames bundle transfers those same approved references.

**Tech Stack:** Python, existing Atom scene planner, scene asset generator, Canvas preview, HyperFrames renderer, Factory run trace.

## Global Constraints

- Keep the existing `newsletter-to-video` Line and stage sequence.
- Generate images and render through the paired Atom Server.
- Preserve asset provenance and keep publication rights explicitly unverified until reviewed.
- Use a fresh UUID Run under `/Users/alex/agents/atom-run`.

---

### Task 1: Plan and produce bookend assets

**Files:**
- Modify: `newsletter_factory_stages.py`
- Modify: `scene_assets.py`
- Modify: `media_scene.py`
- Modify: `media_hyperframes.py`
- Test: `tests/test_newsletter_factory_stages.py`
- Test: `tests/test_factory_skill_bindings.py`

- [ ] Add explicit `hook` and `cta` bookend image briefs to the storyboard and include their required-image checks in scene planning.
- [ ] Extend existing scene asset generation and asset review to create, show, record, and approve those two images using the current Atom Server image endpoint.
- [ ] Bind the explicit hook and CTA asset paths during local preview composition and remote HyperFrames rendering; retain legacy first/last fallback only when no bookend briefs are present.
- [ ] Run focused unit checks, then execute a clean full Factory Run with the previous run's source, brand, composition, format, deliverables, and premium quality inputs.
- [ ] Inspect the new trace, asset board, contact sheet, final MP4, and technical reports; report any review or rights state that remains open.
