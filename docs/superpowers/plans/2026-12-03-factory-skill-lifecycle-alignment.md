# Factory and Atom Skill Lifecycle Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Media Factory definition, Atom Skill implementations, bindings, Run records, and local CLI describe and execute the same lifecycle without hidden synthetic outputs or hard-coded Factory/Line identifiers.

**Architecture:** `factories/`, `artifacts/`, `skills/`, and `schemas/` remain declarative contracts in Atom. `factory_runtime/` executes a selected Factory and Line by resolving Stage dependencies, then invoking a registered Atom Skill implementation directly. `factory_bindings/` explicitly declares which Atom Skill implementation satisfies each Factory Skill required by a Stage; it does not hide that relationship behind a Stage-to-command shortcut.

**Tech Stack:** Python 3.10+, existing Atom CLI and local media modules, JSON bindings, standard-library JSON persistence, unittest.

## Global Constraints

- Keep `atom factory` as the normal complete-workflow command and `atom skill` as the individual-Skill command.
- Keep Factory definitions at Atom root: `factories/`, `artifacts/`, `skills/`, and `schemas/`.
- Do not create another CLI, service, queue, repository, or remote runtime.
- Do not place Atom command names, renderer names, or model names in Factory YAML.
- A Run must record lifecycle state for Run, Stage attempt, and each Atom Skill invocation.
- A Stage must produce only Artifact instances that satisfy its declared output contract.
- Preserve existing `atom skill` command arguments while refactoring their handlers into an internal registry.

---

## Current Audit Findings

1. `newsletter-to-video` is structurally valid and references ten active Stages, but `factories/media/stages/` also contains legacy Stage definitions not used by any Line.
2. The binding currently maps a Stage directly to commands such as `scene-compose`; Factory Skills declared by the Stage are not validated against that mapping.
3. `content.extract` writes a synthetic character-count object instead of a validated `content-brief`; `video.blueprint.design` writes a fallback narrative object; `subtitles.generate` expects `captions.json` that no prior Stage guarantees.
4. The runtime walks the YAML list order and does not execute a resolved dependency graph or verify declared Artifact inputs before a Stage begins.
5. The runtime invokes `atom_client.py` as a child process. This duplicates CLI dispatch and records command output, not the lifecycle of each executed Atom Skill.
6. `atom factory` hard-codes `media` and `newsletter-to-video`, which prevents a second Factory or Line from being discovered from the definitions.

## Task 1: Make active Factory definitions unambiguous

**Files:**
- Modify: `factories/media/factory.yaml`
- Modify: `factories/media/lines/newsletter-to-video.yaml`
- Move: unused files from `factories/media/stages/` to `docs/factory-legacy/media-stages/`
- Modify: `tests/test_factory_definitions.py`

**Interfaces:**
- Produces: one active Media Factory and one active Line whose Stage directory contains only Stages referenced by that Line.

- [ ] **Step 1: Write the failing active-stage test**

```python
def test_every_media_stage_definition_belongs_to_a_media_line(self) -> None:
    line = VALIDATOR.parse_yaml((ROOT / "factories/media/lines/newsletter-to-video.yaml").read_text())
    active = set(line["stages"])
    defined = {path.stem for path in (ROOT / "factories/media/stages").glob("*.yaml")}
    self.assertEqual(active, defined)
```

- [ ] **Step 2: Run the test and verify failure**

Run: `python3 -m unittest tests/test_factory_definitions.py -v`

Expected: failure listing legacy files such as `motion.generate.yaml`.

- [ ] **Step 3: Move only unused Stage definitions**

Move these files to `docs/factory-legacy/media-stages/`: `assets.generate.yaml`, `audio.generate.yaml`, `motion.generate.yaml`, `narrative.design.yaml`, `storyboard.design.yaml`, and `video.compose.yaml`. Do not move the ten IDs listed in `newsletter-to-video.yaml`.

- [ ] **Step 4: Run definition validation and the focused test**

Run: `python3 scripts/validate_factory_definitions.py && python3 -m unittest tests/test_factory_definitions.py -v`

Expected: validation passes and every active Stage is discoverable without ambiguity.

- [ ] **Step 5: Commit**

```bash
git add factories docs/factory-legacy tests/test_factory_definitions.py
git commit -m "refactor: isolate legacy media stage definitions"
```

## Task 2: Define explicit Factory-Skill-to-Atom-Skill bindings

**Files:**
- Modify: `factory_bindings/atom-local/newsletter-to-video.json`
- Modify: `factory_runtime/bindings.py`
- Modify: `tests/test_factory_runtime.py`

**Interfaces:**
- Consumes: `Stage.skills` from `factories/media/stages/*.yaml`.
- Produces: `AtomSkillBinding(factory_skill, atom_skill, arguments, collector)` and validates that each Stage Skill is implemented.

- [ ] **Step 1: Write a failing binding coverage test**

```python
def test_every_factory_skill_required_by_an_active_stage_has_an_atom_implementation(self) -> None:
    binding = AtomLocalBinding.load(BINDING)
    for stage_id in self.line.stages:
        stage = self.repository.stage(stage_id)
        for factory_skill in stage["skills"]:
            self.assertIn(factory_skill, binding.skill_implementations)
```

- [ ] **Step 2: Replace the binding shape**

Use this shape for one mapping:

```json
{
  "factory_skill": "video.render",
  "atom_skill": "scene-render",
  "collector": "video"
}
```

For composed implementations, name every Factory Skill explicitly. For example, the Atom Skill `scene-compose` may implement `text.extract`, `narrative.design`, `visual.storytelling`, and `brand.composition`, but the binding must list each relationship.

- [ ] **Step 3: Implement strict parser validation**

```python
@dataclass(frozen=True)
class AtomSkillBinding:
    factory_skill: str
    atom_skill: str
    collector: str | None
    arguments: tuple[str, ...]

class AtomLocalBinding:
    skill_implementations: dict[str, AtomSkillBinding]

    def implementations_for_stage(self, stage: dict[str, object]) -> tuple[AtomSkillBinding, ...]: ...
```

Reject an active Stage whose declared Factory Skill is missing from `skill_implementations`.

- [ ] **Step 4: Run focused tests**

Run: `python3 -m unittest tests/test_factory_runtime.py -v`

Expected: the test passes only when every declared Factory Skill is mapped.

- [ ] **Step 5: Commit**

```bash
git add factory_bindings factory_runtime/bindings.py tests/test_factory_runtime.py
git commit -m "feat: bind factory skills to Atom skills explicitly"
```

## Task 3: Replace child CLI calls with an internal Atom Skill registry

**Files:**
- Create: `atom_skill_registry.py`
- Modify: `atom_client.py`
- Modify: `factory_runtime/runner.py`
- Create: `tests/test_atom_skill_registry.py`

**Interfaces:**
- Produces: `invoke_atom_skill(name: str, request: SkillRequest) -> SkillResult` used by both `atom skill` and `atom factory`.

- [ ] **Step 1: Write the registry equivalence test**

```python
def test_registry_scene_effects_returns_the_same_project_output_as_the_cli_handler(tmp_path: Path) -> None:
    result = invoke_atom_skill("scene-effects", SkillRequest({"input_dir": tmp_path, "recipe": "premium-v2"}))
    self.assertEqual("succeeded", result.status)
    self.assertIn("scene.json", [path.name for path in result.outputs])
```

- [ ] **Step 2: Create the public registry types**

```python
@dataclass(frozen=True)
class SkillRequest:
    values: dict[str, object]

@dataclass(frozen=True)
class SkillResult:
    status: Literal["succeeded", "failed"]
    outputs: tuple[Path, ...]
    evidence: dict[str, object]

def invoke_atom_skill(name: str, request: SkillRequest) -> SkillResult: ...
```

- [ ] **Step 3: Register the ten Atom Skills needed by the Line**

Register `scene-compose`, `scene-assets`, `scene-effects`, `scene-review`, `scene-render`, `video-package`, and `script-to-captions`. The existing CLI remains responsible only for parsing arguments and building `SkillRequest`; handlers move into the registry without changing their current commands.

- [ ] **Step 4: Change `LocalRunner` to invoke the registry**

Remove `AtomExecutor` from `LocalRunner`. Persist each `SkillResult` as a child record of the active Stage attempt. Do not spawn `atom_client.py` from `atom factory`.

- [ ] **Step 5: Run tests**

Run: `python3 -m unittest tests/test_atom_skill_registry.py tests/test_factory_runtime.py -v`

Expected: Factory uses in-process skill invocations and standalone `atom skill` regression tests remain green.

- [ ] **Step 6: Commit**

```bash
git add atom_skill_registry.py atom_client.py factory_runtime tests
git commit -m "refactor: execute factory stages through Atom skill registry"
```

## Task 4: Make Artifact contracts and Stage outputs real

**Files:**
- Modify: `artifacts/content-brief/artifact.yaml`
- Modify: `artifacts/narrative/artifact.yaml`
- Modify: `artifacts/video-blueprint/artifact.yaml`
- Modify: `artifacts/quality-report/artifact.yaml`
- Modify: `factory_runtime/artifacts.py`
- Modify: `factory_runtime/runner.py`
- Create: `tests/test_factory_artifact_contracts.py`

**Interfaces:**
- Produces: `validate_artifact_payload(artifact_type: str, payload: dict[str, object]) -> None`.

- [ ] **Step 1: Write contract failures before implementation**

```python
def test_content_brief_rejects_a_character_count_placeholder(self) -> None:
    with self.assertRaises(ArtifactContractError):
        validate_artifact_payload("content-brief", {"source": "newsletter.md", "characters": 20})

def test_narrative_requires_spoken_script_and_scene_order(self) -> None:
    with self.assertRaises(ArtifactContractError):
        validate_artifact_payload("narrative", {"storyboard": "storyboard.json"})
```

- [ ] **Step 2: Define required fields**

`content-brief` requires `central_idea`, `evidence`, `audience`, and `source_references`. `narrative` requires `hook`, `spoken_script`, and `scene_order`. `video-blueprint` requires `production_profile`, `narrative`, `scenes`, and `quality_requirements`. `quality-report` requires `subject`, `checks`, and `result`.

- [ ] **Step 3: Replace synthetic output generation**

`content.extract` must return a structured brief from its registered Atom Skill result. `video.blueprint.design` must return a real narrative and blueprint from its Skill result. Remove the fallback character count object and fallback `{ "storyboard": "storyboard.json" }` narrative.

- [ ] **Step 4: Guarantee subtitle inputs**

Make `timeline.compose` produce a declared `caption-cues` Artifact, add it as an input to `subtitles.generate`, and make `script-to-captions` consume that registered Artifact instead of an undeclared `project/captions.json` path.

- [ ] **Step 5: Run artifact and runtime tests**

Run: `python3 -m unittest tests/test_factory_artifact_contracts.py tests/test_factory_runtime.py -v`

Expected: placeholder data is rejected and every registered Stage output satisfies its Artifact contract.

- [ ] **Step 6: Commit**

```bash
git add artifacts factories factory_runtime tests
git commit -m "feat: validate real factory artifact outputs"
```

## Task 5: Execute a dependency graph and record the full lifecycle

**Files:**
- Modify: `factory_runtime/contracts.py`
- Modify: `factory_runtime/definitions.py`
- Modify: `factory_runtime/run_store.py`
- Modify: `factory_runtime/runner.py`
- Modify: `tests/test_factory_runtime.py`

**Interfaces:**
- Produces: dependency-aware Stage selection and persisted SkillAttempt records.

- [ ] **Step 1: Write lifecycle tests**

```python
def test_runner_does_not_start_a_stage_until_all_declared_dependencies_are_done(self) -> None:
    run = self.runner.start(inputs=self.inputs)
    self.assertEqual("assets.review", self.runner.status(run.id)["next_stage"])
    self.assertFalse(self.runner.stage_attempt(run.id, "timeline.compose").started)

def test_stage_attempt_records_each_atom_skill_invocation(self) -> None:
    attempt = self.runner.stage_attempt(self.completed_run.id, "timeline.compose")
    self.assertEqual(["scene-compose", "scene-effects"], [item.atom_skill for item in attempt.skill_attempts])
```

- [ ] **Step 2: Add explicit lifecycle records**

```python
@dataclass(frozen=True)
class SkillAttempt:
    atom_skill: str
    status: Literal["pending", "running", "done", "failed"]
    started_at: str | None
    completed_at: str | None
    evidence: dict[str, object]
```

Persist `SkillAttempt` records inside the Stage attempt JSON. Keep Run states `requested`, `running`, `awaiting_asset_approval`, `awaiting_release_approval`, `done`, and `failed`.

- [ ] **Step 3: Resolve runnable Stages from `depends_on`**

Implement:

```python
def next_runnable_stage(self, run_id: str) -> str | None: ...
```

It returns only a Stage whose dependencies are done and whose declared Artifact input instances exist with `validation.status == "passed"`. Preserve Line order only as a deterministic tie-breaker for parallel-ready Stages.

- [ ] **Step 4: Move human gates into active Stage definitions**

Extend `schemas/stage.schema.json` with an optional `gate` object containing `kind: human_approval` and `evidence: asset-approval | release-approval`. Put the asset gate on `assets.review` and final release gate on `deliverables.package`. Remove gate ownership from the Atom binding.

- [ ] **Step 5: Run lifecycle tests and definition validation**

Run: `python3 scripts/validate_factory_definitions.py && python3 -m unittest tests/test_factory_runtime.py -v`

Expected: dependencies, required Artifacts, Skill attempts, and gates are all persisted and tested.

- [ ] **Step 6: Commit**

```bash
git add factories schemas factory_runtime factory_bindings tests
git commit -m "feat: execute factory stage and skill lifecycles"
```

## Task 6: Discover Factories and Lines from definitions

**Files:**
- Modify: `factory_runtime/definitions.py`
- Modify: `factory_runtime/runner.py`
- Modify: `atom_client.py`
- Modify: `tests/test_factory_cli.py`

**Interfaces:**
- Produces: `DefinitionRepository.factories()` and `DefinitionRepository.load_line(factory_id, line_id)`.

- [ ] **Step 1: Write dynamic discovery tests**

```python
def test_factory_list_uses_definition_files_not_hard_coded_choices(self) -> None:
    output = invoke_cli_json(["factory", "list"])
    self.assertEqual("media", output["factories"][0]["id"])
    self.assertIn("newsletter-to-video", output["factories"][0]["lines"])
```

- [ ] **Step 2: Change the CLI parser**

Replace `choices=("media",)` and `choices=("newsletter-to-video",)` with positional strings. Resolve and validate the requested pair after parsing from `factories/<factory>/factory.yaml` and `factories/<factory>/lines/<line>.yaml`.

- [ ] **Step 3: Run CLI tests**

Run: `python3 -m unittest tests/test_factory_cli.py -v`

Expected: the same command discovers Media today and accepts additional definition folders later without a CLI edit.

- [ ] **Step 4: Commit**

```bash
git add factory_runtime/definitions.py factory_runtime/runner.py atom_client.py tests/test_factory_cli.py
git commit -m "feat: discover factory lines from definitions"
```

## Task 7: Publish the single architecture and verify it end to end

**Files:**
- Modify: `README.md`
- Modify: `docs/newsletter-video-workflow.md`
- Modify: `docs/media-scenes.md`
- Modify: `docs/superpowers/plans/2026-12-03-atom-factory-subcommand.md`

- [ ] **Step 1: Update terminology**

Document this exact model:

```text
Factory contains Lines.
Line contains Stages.
Stage requires Factory Skills and consumes/produces Artifacts.
Atom implements Factory Skills as Atom Skills.
atom factory owns the Run, Stage attempts, Skill attempts, gates, evidence, and delivery.
atom skill executes one Atom Skill for diagnosis or repair.
```

- [ ] **Step 2: Remove stale workflow claims**

Remove statements that `scene-compose` alone owns extraction, narrative, and storyboard as separate unrecorded operations. Document the exact Artifacts and gates produced by the standard `atom factory` Run.

- [ ] **Step 3: Run the complete verification set**

Run:

```bash
python3 scripts/validate_factory_definitions.py
python3 -m unittest discover -s tests -v
python3 atom_client.py factory list
python3 atom_client.py factory doctor
git diff --check
```

Expected: definitions validate, all tests pass, CLI discovers Media from YAML, doctor reports the actual local readiness state, and no stale architectural language remains.

- [ ] **Step 4: Commit**

```bash
git add README.md docs tests
git commit -m "docs: align factory and Atom skill lifecycle"
```

## Self-Review

- Factory, Line, Stage, Artifact, Factory Skill, Atom Skill, binding, Run, Stage attempt, and Skill attempt have one distinct owner.
- The binding validates every Factory Skill declared by an active Stage.
- No stage fabricates a placeholder Artifact or consumes an undeclared filesystem path.
- Gates belong to the Stage contract and are enforced by Atom runtime.
- Adding a Factory or Line requires definitions and bindings, not editing CLI choices.
- The plan does not add a service, a second CLI, or a separate repository.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-03-factory-skill-lifecycle-alignment.md`. Two execution options:

1. **Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration.

2. **Inline Execution** - Execute tasks in this session using execution batches with checkpoints for review.

Which approach?
