from __future__ import annotations

import json
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID

from factory_runtime.artifacts import ArtifactContractError, ArtifactRegistry
from factory_runtime.contracts import Run
from factory_runtime.atom_executor import AtomCommandError, CommandResult
from factory_runtime.bindings import AtomLocalBinding
from factory_runtime.definitions import DefinitionRepository
from factory_runtime.run_store import RunStore
from factory_runtime.runner import LocalRunner


ROOT = Path(__file__).resolve().parents[1]
AI_FACTORY = ROOT
BINDING = ROOT / "factory_bindings/atom-local/newsletter-to-video.json"


class FakeAtom:
    def run(self, arguments: list[str], *, cwd: Path) -> CommandResult:
        command = arguments[1]
        project = cwd / "project"
        delivery = cwd / "delivery"
        project.mkdir(parents=True, exist_ok=True)
        if command == "content-extract":
            newsletter = Path(arguments[arguments.index("--newsletter") + 1])
            (project / "content-brief.json").write_text(json.dumps({
                "topic": "Atom", "key_points": ["Point"], "claims": [], "metrics": [], "entities": [],
                "source_sha256": hashlib.sha256(newsletter.read_bytes()).hexdigest(), "sources": ["Source"],
            }) + "\n", encoding="utf-8")
        elif command == "content-adapt":
            output_dir = Path(arguments[arguments.index("--output-dir") + 1])
            output_dir.mkdir(parents=True, exist_ok=True)
            (output_dir / "manifest.json").write_text(json.dumps({
                "schema": "atom.content-deliverables/v1", "source_sha256": "0" * 64,
                "directorial_thesis": "Atom story", "count": 0, "deliverables": [],
            }) + "\n", encoding="utf-8")
        elif command == "scene-compose" and "--factory-stage" in arguments:
            narrative = {"opening": "Open", "beats": ["Beat"], "closing": "Close"}
            treatment = {"thesis": "Atom story", "opening_promise": "Open", "narrative_progression": [], "conclusion": "Close", "visual_motifs": [], "pacing_curve": [], "audio_intent": "Clear", "constraints": []}
            (project / "narrative.json").write_text(json.dumps(narrative) + "\n", encoding="utf-8")
            (project / "directorial-treatment.json").write_text(json.dumps(treatment) + "\n", encoding="utf-8")
            (project / "video-blueprint.json").write_text(json.dumps({
                "source_content_brief": "content-brief.json", "resolved_media_profile": "resolved-media-profile.json",
                "narrative": narrative, "directorial_treatment": treatment, "scenes": [], "quality_requirements": ["quality"],
            }) + "\n", encoding="utf-8")
            (project / "storyboard.json").write_text(json.dumps({"scenes": [{"id": "hook"}], "visual_style": "editorial"}) + "\n", encoding="utf-8")
        elif command == "scene-plan":
            (project / "scene-plan.json").write_text(json.dumps({
                "schema": "atom.scene-plan/v1", "source_artifact": {"type": "content-brief", "sha256": "0" * 64},
                "profile_versions": {}, "duration_seconds": 35, "fps": 30, "scenes": [],
            }) + "\n", encoding="utf-8")
        elif command == "scene-compose":
            (project / "storyboard.json").write_text('{"scenes": [{"id": "hook"}], "visual_style": "editorial"}\n', encoding="utf-8")
        elif command == "scene-assets":
            approved = "--mark-reviewed" in arguments
            (project / "asset-plan.json").write_text(json.dumps({"blueprint": "video-blueprint.json", "assets": [{"id": "hero", "scene_id": "hook", "rights": {"status": "model-terms-not-verified"}, "rights_review_status": "reviewed_by_operator" if approved else "not_reviewed"}], "review_status": "approved_by_operator" if approved else "needs_review", "asset_set": "asset-plan.json", "approved_assets": [{"id": "hero"}], "reviewed_at": "2026-01-01T00:00:00Z"}) + "\n", encoding="utf-8")
        elif command == "scene-components":
            components = project / "scene-components"
            components.mkdir(parents=True, exist_ok=True)
            (components / "manifest.json").write_text(json.dumps({"schema": "atom.scene-components/v1", "plan_sha256": "0" * 64, "components": []}) + "\n", encoding="utf-8")
        elif command == "scene-preview":
            previews = project / "scene-previews"
            previews.mkdir(parents=True, exist_ok=True)
            (previews / "contact-sheet.png").write_bytes(b"png")
            (previews / "manifest.json").write_text(json.dumps({"render": {"sha256": "1" * 64}}) + "\n", encoding="utf-8")
            (previews / "review-template.json").write_text(json.dumps({"reviewer": "test", "decision": "passed", "preview_sha256": "1" * 64}) + "\n", encoding="utf-8")
        elif command == "voice-generate":
            (project / "voice.wav").write_bytes(b"wav")
        elif command == "scene-effects":
            (project / "scene.json").write_text('{"tracks": [], "duration_seconds": 30, "source_assets": "asset-plan.json"}\n', encoding="utf-8")
            (project / "caption-cues.json").write_text('{"cues": [{"start_seconds": 0, "end_seconds": 1, "text": "Caption"}]}\n', encoding="utf-8")
        elif command == "scene-review":
            (project / "review").mkdir(exist_ok=True)
            (project / "review" / "premium-quality.json").write_text('{"subject":"timeline","result":"passed","checks": []}\n', encoding="utf-8")
            if "--video" in arguments:
                video = Path(arguments[arguments.index("--video") + 1]).resolve()
                (project / "review" / "report.json").write_text(json.dumps({
                    "result": "passed", "checks": [{"id": "sampled", "passed": True}],
                    "final_video_sampled": str(video),
                    "final_video_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
                }) + "\n", encoding="utf-8")
        elif command == "scene-render":
            output = Path(arguments[arguments.index("--output") + 1])
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"silent mp4")
        elif command == "audio-mix":
            output = Path(arguments[arguments.index("--output") + 1])
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"final mp4")
        elif command == "thumbnail-generate":
            delivery.mkdir(parents=True, exist_ok=True)
            (delivery / "thumbnail.png").write_bytes(b"png")
        elif command in {"script-to-captions", "audio-transcribe"}:
            delivery.mkdir(parents=True, exist_ok=True)
            (delivery / "subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nCaption\n", encoding="utf-8")
            (delivery / "subtitles.json").write_text('{"language":"en","segments":[]}', encoding="utf-8")
        elif command == "video-package":
            package = delivery / "package"
            package.mkdir(parents=True, exist_ok=True)
            (package / "poster.png").write_bytes(b"png")
            (package / "video.mp4").write_bytes(b"mp4")
            (package / "subtitles.srt").write_text("Caption\n", encoding="utf-8")
            (package / "manifest.json").write_text("{}\n", encoding="utf-8")
        elif command == "video-validate":
            pass
        elif command == "audio-evaluate":
            (project / "review").mkdir(exist_ok=True)
            (project / "review" / "audio-report.json").write_text('{"result": "passed", "audio": {}}\n', encoding="utf-8")
        elif command == "captions-verify":
            (project / "review").mkdir(exist_ok=True)
            (project / "review" / "caption-report.json").write_text('{"result": "passed", "cues": 1, "video_duration_seconds": 30}\n', encoding="utf-8")
        elif command == "release-record":
            (project / "review").mkdir(exist_ok=True)
            (project / "review" / "release-evidence.json").write_text('{"approved": true, "package": "package"}\n', encoding="utf-8")
        else:
            raise AssertionError(f"unexpected Atom command: {command}")
        return CommandResult(tuple(arguments), 0, "ok\n", "")


def make_runner(root: Path) -> LocalRunner:
    definitions = DefinitionRepository(AI_FACTORY)
    line = definitions.load_line("newsletter-to-video")
    binding = AtomLocalBinding.load(BINDING)
    binding.validate_against_line(line, factory="media")
    store = RunStore(root / "runs")
    return LocalRunner(definitions, line, binding, store, ArtifactRegistry(store, definitions=definitions), FakeAtom())  # type: ignore[arg-type]


def make_storyboard_runner(root: Path) -> LocalRunner:
    definitions = DefinitionRepository(AI_FACTORY)
    line = definitions.load_line("media", "newsletter-to-storyboard")
    binding = AtomLocalBinding.load(ROOT / "factory_bindings/atom-local/newsletter-to-storyboard.json")
    binding.validate_against_line(line, factory="media")
    store = RunStore(root / "runs")
    return LocalRunner(definitions, line, binding, store, ArtifactRegistry(store, definitions=definitions), FakeAtom())  # type: ignore[arg-type]


def run_to_asset_review(runner: LocalRunner, inputs: dict[str, Path]) -> Run:
    run = runner.start(inputs=inputs)
    if run.status == "awaiting_treatment_approval":
        runner.approve_treatment(run.id)
        run = runner.resume(run.id)
    if run.status == "awaiting_storyboard_approval":
        runner.approve_storyboard(run.id)
        run = runner.resume(run.id)
    return run


def write_inputs(root: Path, profile_id: str = "editorial") -> dict[str, Path]:
    newsletter = root / "newsletter.md"
    brand = root / "brand.json"
    newsletter.write_text("A newsletter source", encoding="utf-8")
    brand.write_text(json.dumps({
        "schema": "atom.brand-profile/v1", "brand": {"id": "test-brand", "version": "1.0.0"},
        "palette": {"background": "#10131E", "foreground": "#F7F0E4", "accent": "#FF7757"},
        "typography": {"fonts": {"sans": "Arial", "serif": "Georgia"}},
        "voice": {"tone": "clear and conversational"},
    }) + "\n", encoding="utf-8")
    return {
        "newsletter": newsletter,
        "brand-profile": brand,
        "composition-profile": ROOT / "media_profiles/compositions" / f"{profile_id}.json",
        "format-profile": ROOT / "media_profiles/formats/linkedin-vertical.json",
        "quality-profile": ROOT / "media_profiles/quality/premium.json",
    }


class LocalRunnerTests(unittest.TestCase):
    def test_retry_stage_reuses_run_and_preserves_prior_attempt(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_runner(root)
            run = run_to_asset_review(runner, write_inputs(root))
            original_id = run.id
            retried = runner.retry_stage(run.id, "assets.produce", "Rejected: generated charts contained fabricated labels")
            self.assertEqual(original_id, retried.id)
            self.assertEqual("awaiting_asset_approval", retried.status)
            runtime = runner.store.runtime_dir(run.id)
            first = json.loads((runtime / "attempts" / "001-assets.produce.json").read_text())
            second = json.loads((runtime / "attempts" / "002-assets.produce.json").read_text())
            self.assertEqual("blocked", first["attempt"]["status"])
            self.assertEqual("done", second["attempt"]["status"])
            self.assertEqual("assets.produce", second["payload"]["retry_context"]["stage"])
            self.assertIn("fabricated labels", second["payload"]["retry_context"]["reason"])

    def test_factory_accepts_composable_profile_inputs(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_runner(root)
            for profile_id in ("editorial", "data-story", "product-demo"):
                inputs = write_inputs(root, profile_id)
                run = run_to_asset_review(runner, inputs)
                self.assertEqual("awaiting_asset_approval", run.status)

    def test_brand_profile_reuses_across_media_lines_and_composition_controls_pattern(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_storyboard_runner(root)
            run = runner.start(inputs=write_inputs(root, "data-story"))
            self.assertEqual("done", run.status)
            workspace = runner.store.runtime_dir(run.id) / "workspace"
            resolved = json.loads((workspace / "project" / "resolved-media-profile.json").read_text(encoding="utf-8"))
            style = json.loads((workspace / "project" / "render-style.json").read_text(encoding="utf-8"))
            self.assertEqual("test-brand", resolved["brand"]["id"])
            self.assertEqual("data-story", resolved["composition"]["id"])
            self.assertEqual("#10131E", style["palette"]["background"])
            blueprint_attempt = json.loads((runner.store.runtime_dir(run.id) / "attempts" / "001-video.blueprint.design.json").read_text(encoding="utf-8"))
            argv = blueprint_attempt["payload"]["commands"][0]["argv"]
            self.assertEqual("insight-breakdown-cta", argv[argv.index("--pattern") + 1])

    def test_custom_composition_profile_path_is_used_and_hashed(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            inputs = write_inputs(root)
            custom = root / "custom-composition.json"
            profile = json.loads((ROOT / "media_profiles/compositions/data-story.json").read_text(encoding="utf-8"))
            profile["id"] = "custom-data-story"
            profile["version"] = "2.0.0"
            custom.write_text(json.dumps(profile) + "\n", encoding="utf-8")
            inputs["composition-profile"] = custom
            runner = make_storyboard_runner(root)
            run = runner.start(inputs=inputs)
            resolved = json.loads((runner.store.runtime_dir(run.id) / "workspace/project/resolved-media-profile.json").read_text(encoding="utf-8"))
            self.assertEqual("custom-data-story", resolved["composition"]["id"])
            self.assertEqual("2.0.0", resolved["composition"]["version"])
            self.assertTrue(resolved["composition"]["sha256"])

    def test_runner_pauses_for_asset_then_release_approval(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_runner(root)
            run = run_to_asset_review(runner, write_inputs(root))
            self.assertEqual("awaiting_asset_approval", run.status)
            self.assertEqual("assets.review", runner.status(run.id)["next_stage"])

            runner.approve_assets(run.id)
            run = runner.resume(run.id)
            self.assertEqual("awaiting_scene_review", run.status)
            self.assertEqual("scene.review", runner.status(run.id)["next_stage"])
            self.assertFalse((runner.store.runtime_dir(run.id) / "workspace" / "delivery" / "video.mp4").exists())

    def test_supplied_narration_is_preserved_before_scene_review_gate(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            voice = root / "narration.wav"
            voice.write_bytes(b"wav")
            runner = make_runner(root)
            inputs = write_inputs(root)
            inputs["voice-audio"] = voice
            run = run_to_asset_review(runner, inputs)
            runner.approve_assets(run.id)
            run = runner.resume(run.id)
            self.assertEqual("awaiting_scene_review", run.status)
            workspace = runner.store.runtime_dir(run.id) / "workspace"
            self.assertTrue((workspace / "inputs" / "voice-audio-narration.wav").is_file())
            self.assertFalse((runner.store.runtime_dir(run.id) / "attempts" / "001-audio.mix.json").exists())
            self.assertFalse((workspace / "delivery" / "video.mp4").exists())

    def test_runner_generates_narration_before_scene_review_gate(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_runner(root)
            run = run_to_asset_review(runner, write_inputs(root))
            runner.approve_assets(run.id)
            run = runner.resume(run.id)
            self.assertEqual("awaiting_scene_review", run.status)
            workspace = runner.store.runtime_dir(run.id) / "workspace"
            self.assertTrue((workspace / "project" / "voice.wav").is_file())
            self.assertFalse((workspace / "delivery" / "video.mp4").exists())
            self.assertFalse((workspace / "intermediates" / "rendered-video.mp4").exists())
            self.assertTrue((workspace / "project" / "scene-previews" / "contact-sheet.png").is_file())

    def test_run_does_not_render_before_scene_review(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_runner(root)
            run = run_to_asset_review(runner, write_inputs(root))
            runner.approve_assets(run.id)
            result = runner.resume(run.id)
            self.assertEqual("awaiting_scene_review", result.status)
            self.assertFalse((runner.store.runtime_dir(run.id) / "workspace" / "delivery" / "video.mp4").exists())

    def test_failed_stage_updates_its_running_attempt(self) -> None:
        class FailingAtom(FakeAtom):
            def run(self, arguments: list[str], *, cwd: Path) -> CommandResult:
                raise AtomCommandError("text service unavailable")

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_runner(root)
            runner = LocalRunner(runner.definitions, runner.line, runner.binding, runner.store, runner.artifacts, FailingAtom())
            run = runner.start(inputs=write_inputs(root))
            attempts = list((runner.store.runtime_dir(run.id) / "attempts").glob("*.json"))
            self.assertEqual("failed", run.status)
            self.assertEqual(2, len(attempts))
            failed = [path for path in attempts if json.loads(path.read_text(encoding="utf-8"))["attempt"]["status"] == "failed"]
            self.assertEqual(1, len(failed))

    def test_an_unexpected_exception_in_a_stage_fails_the_run_and_records_the_attempt(self) -> None:
        class BrokenAtom(FakeAtom):
            def run(self, arguments: list[str], *, cwd: Path) -> CommandResult:
                raise KeyError("missing-key")

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = make_runner(root)
            runner = LocalRunner(base.definitions, base.line, base.binding, base.store, base.artifacts, BrokenAtom())
            run = runner.start(inputs=write_inputs(root))
            self.assertEqual("failed", run.status)
            self.assertEqual("failed", runner.store.load(run.id)["status"])
            attempts = sorted((runner.store.runtime_dir(run.id) / "attempts").glob("*-content.extract.json"))
            bodies = [json.loads(path.read_text(encoding="utf-8")) for path in attempts]
            self.assertEqual(["failed"], [body["attempt"]["status"] for body in bodies])
            self.assertIn("unexpected KeyError", json.dumps(bodies[0]["payload"]))

    def test_failed_run_can_retry_its_failed_stage_after_cause_is_fixed(self) -> None:
        class FailOnceAtom(FakeAtom):
            failed = False

            def run(self, arguments: list[str], *, cwd: Path) -> CommandResult:
                if not self.failed:
                    self.failed = True
                    raise AtomCommandError("temporary text service timeout")
                return super().run(arguments, cwd=cwd)

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = make_runner(root)
            atom = FailOnceAtom()
            runner = LocalRunner(base.definitions, base.line, base.binding, base.store, base.artifacts, atom)
            run = runner.start(inputs=write_inputs(root))
            self.assertEqual("failed", run.status)
            retried = runner.resume(run.id)
            self.assertEqual("awaiting_treatment_approval", retried.status)
            attempts = sorted((runner.store.runtime_dir(run.id) / "attempts").glob("*-content.extract.json"))
            self.assertEqual(2, len(attempts))
            self.assertEqual("failed", json.loads(attempts[0].read_text(encoding="utf-8"))["attempt"]["status"])
            self.assertEqual("done", json.loads(attempts[1].read_text(encoding="utf-8"))["attempt"]["status"])

    def test_stage_attempt_records_factory_and_atom_skill_evidence(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_runner(root)
            run = runner.start(inputs=write_inputs(root))
            attempt = json.loads(
                (runner.store.runtime_dir(run.id) / "attempts" / "001-content.extract.json").read_text(encoding="utf-8")
            )
            skill_attempts = attempt["payload"]["skill_attempts"]
            self.assertEqual("text.extract", skill_attempts[0]["factory_skill"])
            self.assertEqual("content-extract", skill_attempts[0]["atom_skill"])
            self.assertEqual("done", skill_attempts[0]["status"])
            self.assertIn("--newsletter", attempt["payload"]["commands"][0]["argv"])
            self.assertIn("--output", attempt["payload"]["commands"][0]["argv"])

    def test_gates_are_declared_by_stages_not_atom_bindings(self) -> None:
        with TemporaryDirectory() as temporary:
            runner = make_runner(Path(temporary))
            self.assertEqual(
                {"kind": "human-approval", "evidence": "asset-approval", "artifact": "asset-set"},
                runner._stage_gate("assets.review"),
            )

    def test_skill_registry_requests_use_line_duration_and_only_strict_for_supplied_voice(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_runner(root)
            run = runner.start(inputs=write_inputs(root))
            workspace = runner.store.runtime_dir(run.id) / "workspace"
            extract = runner._skill_request("scene-compose", "content.extract", workspace, "style", "recipe", ())
            compose = runner._skill_request("scene-compose", "video.blueprint.design", workspace, "style", "recipe", ())
            self.assertEqual(35, extract["duration"])
            self.assertEqual(35, compose["duration"])
            generated_mix = runner._skill_request("audio-mix", "audio.mix", workspace, "style", "recipe", ())
            self.assertEqual("fit", generated_mix["duration_policy"])
            self.assertEqual(workspace / "intermediates" / "rendered-video.mp4", generated_mix["input"])

            voice_inputs = workspace / "inputs"
            (voice_inputs / "voice-audio-approved.wav").write_bytes(b"approved")
            supplied_mix = runner._skill_request("audio-mix", "audio.mix", workspace, "style", "recipe", ())
            self.assertEqual("strict", supplied_mix["duration_policy"])
            final_review = runner._skill_request("scene-review", "video.review", workspace, "style", "recipe", ())
            self.assertEqual(workspace / "delivery" / "video.mp4", final_review["video"])
            package = runner._skill_request("video-package", "deliverables.package", workspace, "style", "recipe", ())
            self.assertEqual(1.0, package["thumbnail_at"])
            self.assertNotIn("gate", runner.binding.stages["assets.review"].__dict__)

    def test_channel_format_controls_editorial_audience_and_target_duration(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            inputs = write_inputs(root)
            inputs["format-profile"] = ROOT / "media_profiles/formats/youtube-shorts.json"
            runner = make_runner(root)
            run = run_to_asset_review(runner, inputs)
            run_dir = runner.store.run_dir(run.id)
            execution = json.loads((runner.store.runtime_dir(run.id) / "evidence/execution.json").read_text(encoding="utf-8"))
            resolved = json.loads((runner.store.runtime_dir(run.id) / "workspace/project/resolved-media-profile.json").read_text(encoding="utf-8"))
            blueprint_attempt = json.loads((runner.store.runtime_dir(run.id) / "attempts/001-video.blueprint.design.json").read_text(encoding="utf-8"))
            argv = blueprint_attempt["payload"]["commands"][0]["argv"]
            trace = json.loads((run_dir / "trace.json").read_text(encoding="utf-8"))
            run_span = trace["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
            trace_attributes = {
                item["key"]: next(iter(item["value"].values())) for item in run_span["attributes"]
            }
            workspace = runner.store.runtime_dir(run.id) / "workspace"
            request = runner._skill_request("scene-compose", "video.blueprint.design", workspace, "style", "recipe", ())

            self.assertEqual("youtube", execution["channel"]["id"])
            self.assertEqual(45, execution["target_duration_seconds"])
            self.assertEqual("youtube", resolved["format"]["channel"]["id"])
            self.assertEqual(45, resolved["format"]["target_duration_seconds"])
            self.assertEqual("45", argv[argv.index("--duration") + 1])
            self.assertEqual("Viewers watching short videos on YouTube.", request["audience"])
            self.assertEqual("youtube", trace_attributes["atom.channel.id"])
            self.assertEqual("youtube-shorts", trace_attributes["atom.format.profile.id"])
            self.assertEqual("45", trace_attributes["atom.format.target_duration_seconds"])

    def test_treatment_and_storyboard_approvals_bind_to_current_artifact_hashes(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_runner(root)
            run = runner.start(inputs=write_inputs(root))
            self.assertEqual("awaiting_treatment_approval", run.status)
            treatment = runner.artifacts.resolve(run.id, "directorial-treatment")
            runner.approve_treatment(run.id)
            approval = json.loads((runner.store.runtime_dir(run.id) / "evidence/treatment-approval.json").read_text())
            self.assertEqual(treatment.sha256, approval["artifact_sha256"])
            run = runner.resume(run.id)
            self.assertEqual("awaiting_storyboard_approval", run.status)
            storyboard = runner.artifacts.resolve(run.id, "storyboard")
            runner.approve_storyboard(run.id)
            approval = json.loads((runner.store.runtime_dir(run.id) / "evidence/storyboard-approval.json").read_text())
            self.assertEqual(storyboard.sha256, approval["artifact_sha256"])

    def test_run_exposes_numbered_stages_and_one_line_trace(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_runner(root)
            run = runner.start(inputs=write_inputs(root))
            run_root = runner.store.run_dir(run.id)
            line_root = run_root
            self.assertEqual(run_root, root / "runs" / "newsletter-to-video" / run.id)
            self.assertEqual(f"run-{UUID(run.id.removeprefix('run-'))}", run.id)
            usage = json.loads((runner.store.runtime_dir(run.id) / "evidence/remote-usage.json").read_text())
            self.assertNotIn("cost", json.dumps(usage).casefold())
            self.assertEqual({".runtime", "stages", "trace.json", "trace.html"}, {path.name for path in run_root.iterdir()})
            treatment_dir = line_root / "stages/03-video-blueprint-design"
            self.assertTrue((treatment_dir / "output/directorial-treatment/artifact.json").is_file())
            stage_record = json.loads((treatment_dir / "evidence/stage.json").read_text())
            self.assertEqual("video.blueprint.design", stage_record["stage"])


class ArtifactContractTests(unittest.TestCase):
    def _registry(self, root: Path) -> tuple[ArtifactRegistry, Run]:
        store = RunStore(root / "runs")
        definitions = DefinitionRepository(ROOT)
        registry = ArtifactRegistry(store, definitions=definitions)
        line = definitions.load_line("media", "newsletter-to-video")
        run = store.create(Run.create(line.factory, line.id, line.version))
        return registry, run

    def test_registry_rejects_json_that_misses_declared_fields(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            registry, run = self._registry(root)
            source = root / "brief.json"
            source.write_text('{"topic": "Atom"}\n', encoding="utf-8")
            with self.assertRaisesRegex(ArtifactContractError, "key_points"):
                registry.register_file(run, "content-brief", "0.1.0", "content.extract", source)

    def test_registry_records_a_contract_compliant_caption_cues_artifact(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            registry, run = self._registry(root)
            source = root / "caption-cues.json"
            source.write_text('{"cues": [{"start": 0, "end": 1, "text": "Hello"}]}\n', encoding="utf-8")
            instance = registry.register_file(run, "caption-cues", "1.0.0", "timeline.compose", source)
            self.assertEqual("caption-cues", instance.type)

    def test_registry_rejects_package_directory_without_declared_outputs(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            registry, run = self._registry(root)
            package = root / "package"
            package.mkdir()
            with self.assertRaisesRegex(ArtifactContractError, "video"):
                registry.register_directory(run, "video-package", "1.0.0", "deliverables.package", package)


if __name__ == "__main__":
    unittest.main()
