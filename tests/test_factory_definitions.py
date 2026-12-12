from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from factory_runtime.definitions import DefinitionError, DefinitionRepository

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("definition_validator", ROOT / "scripts" / "validate_factory_definitions.py")
assert SPEC and SPEC.loader
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


class DefinitionValidationTests(unittest.TestCase):
    def test_repository_discovers_factory_then_its_declared_line(self) -> None:
        repository = DefinitionRepository(ROOT)
        factory = repository.factory("media")
        self.assertEqual(("newsletter-to-video", "newsletter-to-storyboard"), factory.lines)
        line = repository.load_line(factory.id, "newsletter-to-video")
        self.assertEqual(factory.id, line.factory)
        self.assertEqual("newsletter-to-video", line.id)

    def test_repository_rejects_line_not_declared_by_factory(self) -> None:
        with self.assertRaises(DefinitionError):
            DefinitionRepository(ROOT).load_line("media", "does-not-exist")

    def copy_repository(self) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        temporary_directory = tempfile.TemporaryDirectory()
        destination = Path(temporary_directory.name) / "atom"
        destination.mkdir()
        for name in ("artifacts", "factories", "skills", "schemas"):
            shutil.copytree(ROOT / name, destination / name, ignore=shutil.ignore_patterns("__pycache__"))
        (destination / "scripts").mkdir()
        shutil.copy2(ROOT / "scripts" / "validate_factory_definitions.py", destination / "scripts" / "validate_factory_definitions.py")
        return temporary_directory, destination

    def test_media_factory_definitions_are_connected(self) -> None:
        result = subprocess.run([sys.executable, "scripts/validate_factory_definitions.py"], cwd=ROOT, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Definition validation passed.", result.stdout)

    def test_validator_rejects_an_unknown_stage_dependency(self) -> None:
        temporary_directory, repository = self.copy_repository()
        self.addCleanup(temporary_directory.cleanup)
        path = repository / "factories/media/stages/content.extract.yaml"
        path.write_text(path.read_text(encoding="utf-8") + "\ndepends_on:\n  - missing.stage\n", encoding="utf-8")
        self.assertIn("Line 'newsletter-to-video': unknown Stage dependency 'missing.stage'", VALIDATOR.validate(repository))

    def test_validator_rejects_a_stage_cycle(self) -> None:
        temporary_directory, repository = self.copy_repository()
        self.addCleanup(temporary_directory.cleanup)
        path = repository / "factories/media/stages/content.extract.yaml"
        path.write_text(path.read_text(encoding="utf-8") + "\ndepends_on:\n  - video.blueprint.design\n", encoding="utf-8")
        self.assertIn("Line 'newsletter-to-video': Stage dependencies contain a cycle", VALIDATOR.validate(repository))

    def test_validator_rejects_a_stage_input_without_an_upstream_producer(self) -> None:
        temporary_directory, repository = self.copy_repository()
        self.addCleanup(temporary_directory.cleanup)
        path = repository / "factories/media/stages/content.extract.yaml"
        path.write_text(
            path.read_text(encoding="utf-8").replace("  - newsletter\n", "  - video\n", 1),
            encoding="utf-8",
        )
        self.assertIn(
            "Line 'newsletter-to-video': Stage 'content.extract' input Artifact 'video' has no Line input or upstream producer",
            VALIDATOR.validate(repository),
        )

    def test_newsletter_to_video_is_one_profile_driven_production_line(self) -> None:
        line = VALIDATOR.parse_yaml((ROOT / "factories/media/lines/newsletter-to-video.yaml").read_text(encoding="utf-8"))
        self.assertEqual(line["version"], "4.5.0")
        self.assertEqual(line["target_duration_seconds"], 35)
        self.assertEqual(line["inputs"], ["newsletter", "brand-profile", "composition-profile", "format-profile", "quality-profile"])
        self.assertEqual(line["outputs"], ["video", "thumbnail", "subtitles", "video-package", "content-deliverables"])
        self.assertEqual(line["stages"], [
            "profile.resolve", "content.extract", "video.blueprint.design", "content.adapt", "voice.generate", "scene.plan",
            "assets.produce", "assets.review", "scene.component.build", "scene.preview", "scene.review",
            "timeline.compose", "motion.design", "quality.evaluate", "sequence.preview", "sequence.review",
            "video.render", "motion.evaluate", "audio.mix", "audio.evaluate", "thumbnail.generate",
            "subtitles.generate", "captions.verify", "video.validate", "video.review", "deliverables.package", "release.approve",
        ])

    def test_every_media_stage_definition_belongs_to_the_active_media_line(self) -> None:
        line = VALIDATOR.parse_yaml((ROOT / "factories/media/lines/newsletter-to-video.yaml").read_text(encoding="utf-8"))
        active = set(line["stages"])
        defined = {path.stem for path in (ROOT / "factories/media/stages").glob("*.yaml")}
        self.assertEqual(active, defined)

    def test_premium_artifact_contracts_are_defined(self) -> None:
        for artifact_id in (
            "production-profile", "video-blueprint", "asset-set", "approved-asset-set",
            "quality-report", "video-package", "content-deliverables", "deliverable-request",
        ):
            self.assertTrue((ROOT / "artifacts" / artifact_id / "artifact.yaml").is_file())

    def test_channel_format_profiles_share_the_vertical_production_line(self) -> None:
        expected = {
            "linkedin-vertical": ("linkedin", 35),
            "youtube-shorts": ("youtube", 45),
            "instagram-reels": ("instagram", 45),
        }
        for profile_id, (channel, duration) in expected.items():
            profile = json.loads((ROOT / "media_profiles/formats" / f"{profile_id}.json").read_text(encoding="utf-8"))
            self.assertEqual(channel, profile["channel"]["id"])
            self.assertEqual(duration, profile["target_duration_seconds"])
            self.assertEqual((1080, 1920), (profile["canvas"]["width"], profile["canvas"]["height"]))

    def test_validator_rejects_a_missing_stage_objective(self) -> None:
        temporary_directory, repository = self.copy_repository()
        self.addCleanup(temporary_directory.cleanup)
        path = repository / "factories/media/stages/content.extract.yaml"
        source = path.read_text(encoding="utf-8")
        source = re.sub(r"^objective:.*\n", "", source, count=1, flags=re.MULTILINE)
        path.write_text(source, encoding="utf-8")
        self.assertTrue(any("missing required field 'objective'" in error for error in VALIDATOR.validate(repository)))

    def test_validator_rejects_a_missing_skill_entrypoint(self) -> None:
        temporary_directory, repository = self.copy_repository()
        self.addCleanup(temporary_directory.cleanup)
        path = repository / "skills/media/motion.image/run.py"
        path.unlink()
        self.assertTrue(any("missing implementation entrypoint 'run.py'" in error for error in VALIDATOR.validate(repository)))


if __name__ == "__main__":
    unittest.main()
