# Composable Brand and Media Profiles Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make approved brand identity a reusable Factory Artifact and let every Media Factory Line combine it with independent format, composition, and quality inputs.

**Architecture:** Add a Brand Factory that turns supplied brand materials into a versioned, reviewable `brand-profile` Artifact. Keep brand identity, delivery format, composition pattern, and quality policy as separate reusable inputs. The Media Factory resolves those inputs once into a run-scoped `resolved-media-profile` that its Skills consume.

**Tech Stack:** Python 3.10+, Atom Factory YAML and JSON definitions, JSON Schema, local Atom Skills, FFmpeg, Playwright, and Remotion.

## Global constraints

- Do not define a brand profile inside a media Line or its Atom binding.
- A Media Factory Run must consume an approved, versioned `brand-profile` Artifact.
- Keep brand identity, composition, output format, and quality policy as separate contracts.
- Keep the current GPU boundary. Image generation may use the connected image service. Do not add GPU video generation.
- Preserve CLI and server version independence.
- Keep generated brand profiles as candidates until an operator approves them.
- Record source Artifact IDs and SHA-256 values for every approved profile and resolved run profile.

---

## Current state and design decision

Atom CLI `0.5.36` offers three `--profile` values: `cinematic-editorial`, `data-newsroom`, and `cinematic-premium-v2`. The Factory binding maps those names directly to style files, effect recipes, and renderers. This ties visual selection to the `newsletter-to-video` Line.

The Line also requires a `brand-profile` JSON input with `colors`, `typography`, and `tone`, but the runner does not pass that input to the composition or image Skills. The input is archived with the Run and has no effect on its output.

The revised model separates four concepts:

1. **Brand profile:** The approved identity of an organization. It contains palette roles, typefaces and their licenses, logos and other assets, voice, image direction, and source evidence. The Brand Factory produces it once. Other Factories reuse the same version.
2. **Composition profile:** A reusable visual grammar such as editorial, data story, or product demonstration. It defines layout patterns, scene pacing, and motion patterns. It contains no brand colors or logos.
3. **Format profile:** A destination specification such as LinkedIn vertical. It defines dimensions, frame rate, safe areas, and caption bounds.
4. **Quality profile:** A quality tier such as premium. It defines measurable acceptance rules. It does not select a visual style.

The Media Factory combines the four inputs into a `resolved-media-profile` Artifact for one Run. `premium` becomes a quality policy, not a fifth visual preset.

## Composability rules

The Brand Factory owns identity extraction and profile approval. It does not know whether the profile will be used for a newsletter video, a product demo, a social post, or another media Line. Its output is a portable design system with named color roles, type roles and scale, approved assets, voice guidance, image direction, provenance, and an explicit approval version.

The Media Factory owns production. A Line declares the work and the order of its Stages, but it does not own brand values or bundle them into a single visual preset. Each Stage receives the resolved profile data it needs through its Artifact inputs. Skills do not select a brand style on their own.

Every Media Run selects four independent inputs:

- The approved Brand Profile answers, "What should this organization's work look and sound like?"
- The Composition Profile answers, "How should this piece be structured and animated?"
- The Format Profile answers, "What are the dimensions and delivery constraints?"
- The Quality Profile answers, "What must pass before this output is accepted?"

The `premium` Quality Profile sets measurable gates across all compositions. It can require readable typography, sufficient contrast, varied layouts, source fidelity, image coverage, clean audio, and valid video output. It does not pick colors, fonts, or a composition. A run fails its quality review when the chosen inputs cannot meet those gates, rather than silently weakening them.

The resolver compiles the four approved inputs into one immutable, run-scoped `resolved-media-profile`. Lines and Skills consume this resolved Artifact. They must not carry their own fallback palette, type scale, voice, or premium rules. This keeps one approved Brand Profile reusable across multiple Media Lines and makes a change to one input affect only the relevant decisions.

## Target interfaces

### Brand Factory

Add a `brand` Factory with an `identity-to-profile` Line:

```text
atom factory run brand/identity-to-profile \
  --brand-source brand-source/ \
  --brand-brief brand-brief.md
```

The source directory contains files supplied by the user, such as a brand guide, logos, approved images, and licensed font files with license records. The brief is optional. The Factory does not scrape a website or invent licenses.

The Line outputs a candidate `brand-profile` Artifact. It records each extracted value with its source and confidence. An operator reviews the candidate and approves a version before a Media Factory Run can use it.

### Media Factory

Change the newsletter Line to consume reusable profile Artifacts:

```text
atom factory run media/newsletter-to-video \
  --newsletter newsletter.md \
  --brand-profile approved-brand-profile.json \
  --composition editorial \
  --format linkedin-vertical \
  --quality premium
```

The exact IDs come from shared catalogs. They are not hard-coded into the Line's Atom binding. The first media Stage validates and resolves these inputs, then writes `resolved-media-profile.json`. Later Skills read that file rather than reconstructing visual settings independently. Newsletter, product-demo, and other Media Lines can consume the same approved Brand Profile while selecting their own composition and format.

The resolved Artifact contains the source profile IDs and versions, their content hashes, final palette and typography tokens, licensed asset references, format geometry, composition rules, and quality thresholds. A validator rejects conflicts such as a format whose safe area cannot contain the selected caption scale.

## Shared contracts

### `brand-profile`

Use a versioned JSON Artifact with these top-level fields:

```json
{
  "schema": "atom.brand-profile/v1",
  "brand": {"id": "example", "name": "Example", "version": "1.0.0"},
  "palette": {"background": "#101820", "foreground": "#F4F1E8", "accent": "#F0785A"},
  "typography": {
    "sans": {"family": "Example Sans", "weights": [400, 600, 700], "asset": "assets/example-sans.ttf", "license": "OFL-1.1"},
    "scale": {"hook": 96, "title": 72, "body": 42, "caption": 42, "minimum": 32}
  },
  "assets": [{"role": "logo", "path": "assets/logo.svg", "sha256": "...", "license": "user-provided"}],
  "voice": {"tone": "clear and conversational", "pace_wpm": 145},
  "imagery": {"style": "documentary editorial", "constraints": ["no invented logos"]},
  "evidence": [{"source_artifact": "brand-guide-...", "field": "palette.accent", "confidence": 0.96}],
  "approval": {"status": "approved", "approved_by": "operator", "approved_at": "..."}
}
```

Font files must come from supplied assets or the bundled licensed font catalog. Keep a license record with every font. A profile cannot claim a font file or license that the Brand Factory did not receive or verify.

### Other profile artifacts

- `composition-profile`: reusable layout components, motion components, pacing rules, and permitted transitions. It contains no brand-specific tokens.
- `format-profile`: width, height, fps, safe areas, caption bounds, and export requirements.
- `quality-profile`: acceptance thresholds for contrast, minimum type size, layout variety, asset coverage, source fidelity, audio, and video integrity. It does not select a visual style.
- `resolved-media-profile`: immutable references to the approved input versions plus the validated settings for one Run.

## File map

| Path | Responsibility |
|---|---|
| `factories/brand/factory.yaml` | Declares the reusable Brand Factory. |
| `factories/brand/lines/identity-to-profile.yaml` | Declares brand profile generation, review, and approval Stages. |
| `factories/brand/stages/` | Defines source inspection, extraction, profile assembly, validation, and approval. |
| `artifacts/brand-source/artifact.yaml` | Defines the source bundle accepted by the Brand Factory. |
| `artifacts/brand-profile/artifact.yaml` | Defines the approved reusable brand identity Artifact. |
| `artifacts/composition-profile/artifact.yaml` | Defines reusable composition rules. |
| `artifacts/format-profile/artifact.yaml` | Defines output geometry and delivery constraints. |
| `artifacts/quality-profile/artifact.yaml` | Defines measurable quality gates. |
| `artifacts/resolved-media-profile/artifact.yaml` | Defines the settings resolved for one Media Run. |
| `style_profiles/` | Migrate into shared composition, format, and quality catalogs. Remove the hard-coded profile-to-pipeline map after all consumers use the catalogs. |
| `factory_runtime/profile_resolver.py` | Validates profile contracts and produces one immutable resolved profile. |
| `factory_runtime/runner.py` | Resolves the Media inputs before executing composition Skills. |
| `factory_bindings/atom-local/newsletter-to-video.json` | Maps Skills to commands only. It must not own profile IDs or style choices. |
| `atom_client.py` | Adds Brand Factory commands and profile catalog options to the CLI and doctor. |
| `tests/test_brand_factory.py` | Tests source extraction, provenance, schema, and approval. |
| `tests/test_media_profile_resolver.py` | Tests composition of brand, format, composition, and quality inputs. |
| `tests/test_factory_runtime.py` | Tests that the same approved brand profile changes Media outputs and can be reused by another Line. |

## Implementation sequence

### Task 1: Define and validate shared profile Artifacts

**Files:** `artifacts/brand-source/artifact.yaml`, `artifacts/brand-profile/artifact.yaml`, `artifacts/composition-profile/artifact.yaml`, `artifacts/format-profile/artifact.yaml`, `artifacts/quality-profile/artifact.yaml`, `artifacts/resolved-media-profile/artifact.yaml`, `schemas/`, and Artifact contract tests.

- [ ] Add JSON Schemas for each Artifact and validate nested values, not only required top-level keys.
- [ ] Require provenance for extracted palette, typography, tone, and imagery values.
- [ ] Require an approved status and immutable version before a Media Run can consume a brand profile.
- [ ] Add fixtures for valid profiles, missing font licenses, invalid color values, unapproved profiles, and incompatible safe areas.
- [ ] Run the definition validator and Artifact tests.

### Task 2: Add the Brand Factory Line

**Files:** `factories/brand/`, `factory_bindings/atom-local/identity-to-profile.json`, `atom_skill_registry.py`, `atom_client.py`, and `tests/test_brand_factory.py`.

- [ ] Add a `brand` Factory and the `identity-to-profile` Line.
- [ ] Inspect supplied files and register each input as a source Artifact with a digest.
- [ ] Extract palette colors from supplied brand assets with deterministic color sampling.
- [ ] Extract typography and tone from supplied documents. Treat extracted font names as unverified until a font file or explicit catalog entry confirms them.
- [ ] Build a candidate profile with per-field source references and confidence values.
- [ ] Add a validation Stage for color contrast, font availability, missing license records, and incomplete evidence.
- [ ] Add an operator approval gate. Persist approved profiles outside a Run under the local profile store, keyed by brand ID and version.
- [ ] Test that an unapproved profile cannot be passed to the Media Factory.

### Task 3: Add reusable media catalogs and profile resolution

**Files:** `media_profiles/compositions/`, `media_profiles/formats/`, `media_profiles/quality/`, `factory_runtime/profile_resolver.py`, and `tests/test_media_profile_resolver.py`.

- [ ] Move editorial and data-newsroom layout rules into composition profiles.
- [ ] Add `linkedin-vertical` as a format profile with 1080 × 1920, 30 fps, safe areas, and caption bounds.
- [ ] Move the existing premium requirements into a generic `premium` quality profile. Keep image count, layout variety, typography, contrast, and media-integrity checks separate from composition.
- [ ] Implement `resolve_media_profile(brand_profile, composition_profile, format_profile, quality_profile) -> dict[str, object]`.
- [ ] Validate all input schemas and cross-profile constraints before writing the resolved Artifact.
- [ ] Store source versions and SHA-256 values in the resolved Artifact.
- [ ] Test the resolver with every current composition profile, the LinkedIn format, and both standard and premium quality policies.

### Task 4: Make the Media Line consume resolved profile data

**Files:** `factories/media/lines/newsletter-to-video.yaml`, `factories/media/stages/profile.resolve.yaml`, `factory_bindings/atom-local/newsletter-to-video.json`, `factory_runtime/runner.py`, the scene composition and rendering Skills, and `tests/test_factory_runtime.py`.

- [ ] Replace `production-profile` with `brand-profile`, `composition-profile`, `format-profile`, and `quality-profile` inputs.
- [ ] Add `profile.resolve` before content and scene composition. Register `resolved-media-profile` as its output.
- [ ] Pass the resolved Artifact path to storyboard, image, scene, narration, caption, thumbnail, and review Skills.
- [ ] Apply brand palette roles, bundled or licensed typefaces, type scale, tone, and imagery rules in the rendered project.
- [ ] Apply output dimensions and safe areas from the format profile.
- [ ] Apply premium requirements from the quality profile, regardless of composition choice.
- [ ] Remove `profiles` from the Atom Line binding. Keep the binding responsible only for command and Skill mappings.
- [ ] Bump the newsletter Line to version `3.0.0` and update its binding version.
- [ ] Test that changing a brand token changes the resulting project, that changing only the format changes geometry, and that premium quality gates apply to every composition.

### Task 5: Update the CLI, doctor, and migration documentation

**Files:** `atom_client.py`, `README.md`, `docs/newsletter-video-workflow.md`, CLI tests, and formula tests.

- [ ] Add profile catalog commands to inspect available composition, format, and quality profiles.
- [ ] Change `atom factory run` to accept `--brand-profile`, `--composition`, `--format`, and `--quality` rather than a pipeline-specific `--profile` choice.
- [ ] Add selected catalog ID, approved Brand Profile, inference, and renderer checks to the `factory run` preflight. Keep `atom factory doctor` scoped to Atom Server infrastructure and runtime health.
- [ ] Keep a migration alias for the three current profile names for one CLI release. Map each alias to a composition, format, and quality combination and print the equivalent explicit arguments.
- [ ] Document the two-run workflow: create and approve a Brand Profile, then reuse it in any Media Factory Line.
- [ ] Test CLI parsing, profile resolution, doctor failures, and the migration alias.
- [ ] Run `python3 scripts/validate_factory_definitions.py`, `python3 -m unittest discover -s tests -q`, the Remotion type check, and the CPU-only media check.

## Acceptance criteria

- A Brand Factory Run produces a candidate profile with source evidence and does not mark it approved automatically.
- An approved brand profile can be reused by at least two different Factory Lines without copying it into either Line definition.
- The Media Factory applies brand colors, fonts, type scale, voice, and imagery rules to generated project artifacts.
- Composition, format, and premium quality can be changed independently.
- A resolved profile records all source IDs, versions, and hashes.
- `factory run` reports the exact missing profile or runtime prerequisite before a Run starts. `atom factory doctor` reports Atom Server infrastructure without inspecting production definitions.
- No GPU video endpoint is called by the Brand or Media Factory Lines.
