# Newsletter to video: preflight and premium gates

## Objective

Make a newsletter production fail before expensive image or video work when its source, story plan, editorial profile, assets, or remote renderer are not ready. Keep each Run inspectable by agents and operators. Route text and image inference plus every preview/master render through the paired Atom Server; do not silently fall back to local generation or rendering. Keep lightweight deterministic scene and motion planning in the local Run.

## Production sequence

1. **Preflight the node and selected profiles.** Before creating a Run, require Atom Server text inference, image generation, and every HyperFrames provider bound to this Line. The current Line requires `remote.gpu` for scene previews, the sequence preview, and the final master. Reject missing providers up front.
2. **Extract source evidence.** Call the remote text service to create a content brief with exact source excerpts and a source hash. Stop if the newsletter hash changes or any factual item lacks a source excerpt.
3. **Direct the story.** Call the remote text service for a thesis, opening promise, beat progression, visual motifs, and conclusion. Preserve the distinction between narrative roles, factual copy, and image direction.
4. **Plan and validate scenes before production.** Build a deterministic scene plan. Require unique scene IDs, complete director coverage, an opening and conclusion, source evidence for factual scenes, target-duration pacing, title-fit limits, approved blocks, explicit GPU needs, the premium image minimum, and layout variety. Save a machine-readable preflight result and measurements.
5. **Produce and review image assets.** Generate required still images on the Atom Server. Preserve prompt, profile, model, seed, server/provider metadata, hashes, and rights information where available. Stop for asset review if a required image is absent or unapproved.
6. **Build scene components and inspect scene previews.** Compile content-addressed HyperFrames components from the plan and render scene previews remotely. Record a decision and concrete revision for every scene. Rebuild only scenes that changed.
7. **Compose the sequence and run deterministic premium checks.** Assemble the approved components and motion plan. Before a full-sequence render, evaluate profile thresholds for image coverage, layout repetition, text-only scenes, source-backed visuals, and required bookend layouts.
8. **Review the sequence preview.** Render one low-quality sequence preview on the Atom Server. Review story progression, pacing, continuity, voice alignment, text fit, and opening/close. Require explicit approval or structured scene patches.
9. **Render and validate the master.** Only after all gates pass, render the final master with the required remote provider. Run media integrity, caption, audio, and human release checks before packaging.

## Profile responsibilities

- **Brand Profile:** colors, licensed typefaces, voice tone, image constraints, and reusable brand assets.
- **Composition Profile:** narrative roles, opening/closing treatment, editorial typography hierarchy, image direction, continuity, motion, and transitions.
- **Format Profile:** canvas, platform safe areas, text length/word/line limits, and export format.
- **Quality Profile:** measurable acceptance thresholds such as minimum image-led scenes, layout variety, layout repetition, and required bookend layouts.

The composition resolves these inputs into immutable Run-scoped tokens. Scene planning and HyperFrames consume the resolved tokens; neither stage invents its own colors, font sizes, or safe areas. The premium profile remains a measurable gate, not a claim that automated checks can judge taste.

## Execution placement

| Work | Location |
|---|---|
| Text extraction, director treatment, image generation | Paired Atom Server |
| Scene/sequence previews and final HyperFrames render | Atom Server `remote.gpu` |
| Scene and motion planning, Artifact/trace management, deterministic profile checks | Atom CLI / Factory Run |
| Voice synthesis, transcription, audio mix, captions, package/release records | Currently local CPU |

Text, image, and rendering requests fail closed when the paired server or required provider is not ready. Motion planning stays local because it deterministically builds small timeline artifacts; the expensive graphics and render work is remote. The current Atom Server does not expose TTS or transcription endpoints, so voice and ASR remain explicitly local; moving those operations server-side requires server capability support and is not represented as remotely accelerated.

## Validation strategy

- Fail before model or GPU work for source/hash mismatch, invalid profile tokens, incomplete director arc, source-unbacked factual scenes, narration-duration mismatch, title overflow estimates, missing image prompts, insufficient asset count, layout repetition, or invalid scene timing.
- Fail before sequence preview if the deterministic quality report does not pass.
- Fail before the final master if scene or sequence review is missing or marked for revision.
- For every remote call, preserve host, provider, renderer, GPU evidence when reported, elapsed time, request/artifact hashes, and outcome in the Run trace.
- Keep review templates tied to the exact preview hash. A review of a superseded preview cannot approve the current Run.
- Keep automated evidence and human visual judgment separate. Successful decoding proves technical integrity, not editorial quality.

## Implemented in Line 4.1.0

- Early scene-plan checks for source hash, director coverage and bookends, narration pacing, evidence mapping, headline limits, premium image/layout thresholds, and resolved style tokens.
- Resolved composition tokens for editorial hierarchy and Run-scoped `scene-plan.preflight` evidence.
- Premium deterministic evaluation before the full-sequence review render.
- `factory run` checks that remote text, image, and each bound HyperFrames provider are ready before creating a Run; no local render fallback for this Line.
- `factory doctor` checks Atom Server infrastructure and runtime only. It does not inspect Factory definitions or production inputs.

## Known boundary

The current remote Atom Server has no TTS or ASR capability. Those CPU stages still execute locally. The workflow must show that boundary accurately until a server release adds and verifies those services.
