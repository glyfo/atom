from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import atom_client


ROOT = Path(__file__).resolve().parents[1]
class FactoryCliTests(unittest.TestCase):
    def test_factory_help_exposes_the_editorial_approval_steps(self) -> None:
        with redirect_stdout(io.StringIO()) as captured:
            with self.assertRaises(SystemExit) as exit_result:
                atom_client.main(["factory", "--help"])
        self.assertEqual(0, exit_result.exception.code)
        help_text = captured.getvalue()
        self.assertIn("approve-treatment", help_text)
        self.assertIn("approve-storyboard", help_text)
        self.assertIn("submit-scene-review", help_text)
        self.assertIn("submit-sequence-review", help_text)
        self.assertIn("retry-stage", help_text)

    def test_factory_runner_uses_the_in_process_atom_skill_registry(self) -> None:
        runner = atom_client.factory_runner()
        self.assertIsNotNone(runner.skill_registry)
        assert runner.skill_registry is not None
        self.assertIn("scene-compose", runner.skill_registry.names)

    def test_factory_preflight_checks_selected_renderer_and_all_bound_skills(self) -> None:
        runner = atom_client.factory_runner()
        local = {name: {"status": "ready"} for name in runner.skill_registry.names}
        render_requirements = {
            "legacy_canvas": {"playwright": True, "chromium": True, "ffmpeg": True, "ffprobe": True},
            "hyperframes": {"node": True, "hyperframes": True, "gsap": True, "ffmpeg": True, "ffprobe": True},
        }
        local["scene-render"] = {"status": "ready", "requirements": render_requirements}
        local["scene-review"] = {"status": "ready", "requirements": render_requirements}
        client = Mock()
        client.require.return_value = {
            "capabilities": {"text": "ready", "image": "ready"},
            "services": {"hyperframes": {"providers": {"remote.gpu": {"status": "ready"}}}},
            "skills": [{"id": name, "status": "ready"} for name in (
                "motion.typography", "motion.transition", "motion.camera", "motion.composition",
                "motion.graphics", "motion.effects", "motion.choreography", "motion.scene", "motion.synchronization",
            )],
        }
        with patch("atom_client.local_skills_status", return_value=local), patch("atom_client.client_for", return_value=client):
            legacy_alias = atom_client.factory_preflight("cinematic-editorial")
            premium = atom_client.factory_preflight(composition_id="missing-composition")
        self.assertEqual("passed", legacy_alias["result"])
        self.assertEqual("blocked", premium["result"])
        self.assertTrue(legacy_alias["skills"]["audio-transcribe"])
        self.assertTrue(legacy_alias["skills"]["audio-evaluate"])

    def test_media_profiles_are_independent_catalog_inputs(self) -> None:
        self.assertIn("editorial", atom_client.available_compositions())
        self.assertIn("linkedin-vertical", atom_client.available_formats())
        self.assertEqual(["premium", "standard"], atom_client.available_quality_profiles())

    def test_legacy_profile_aliases_use_the_only_quality_profile(self) -> None:
        runner = atom_client.factory_runner()
        local = {name: {"status": "ready"} for name in runner.skill_registry.names}
        requirements = {"legacy_canvas": {}, "hyperframes": {"node": True, "hyperframes": True, "gsap": True, "ffmpeg": True, "ffprobe": True}}
        local["scene-render"] = {"status": "ready", "requirements": requirements}
        local["scene-review"] = {"status": "ready", "requirements": requirements}
        client = Mock()
        client.require.return_value = {
            "capabilities": {"text": "ready", "image": "ready"},
            "services": {"hyperframes": {"providers": {"remote.gpu": {"status": "ready"}}}},
            "skills": [{"id": name, "status": "ready"} for name in (
                "motion.typography", "motion.transition", "motion.camera", "motion.composition",
                "motion.graphics", "motion.effects", "motion.choreography", "motion.scene", "motion.synchronization",
            )],
        }
        for alias in ("cinematic-editorial", "data-newsroom", "cinematic-premium-v2"):
            with self.subTest(alias=alias):
                with patch("atom_client.local_skills_status", return_value=local), patch("atom_client.client_for", return_value=client):
                    result = atom_client.factory_preflight(profile_id=alias)
                self.assertEqual("premium", result["selected_inputs"]["quality"])

    def test_custom_profile_json_can_be_selected_without_a_pipeline_preset(self) -> None:
        with TemporaryDirectory() as temporary:
            custom = Path(temporary) / "brand-editorial.json"
            custom.write_text('{"id":"custom-editorial","version":"1.0.0"}\n', encoding="utf-8")
            profile_id, profile_path = atom_client._profile_input(str(custom), atom_client.COMPOSITION_DIR, "editorial", "composition")
            self.assertEqual("custom-editorial", profile_id)
            self.assertEqual(custom.resolve(), profile_path)

    def test_factory_run_store_can_be_redirected_outside_definition_tree(self) -> None:
        with TemporaryDirectory() as temporary:
            output_root = Path(temporary) / "media-factory-output"
            runner = atom_client.factory_runner(runs_root=output_root)
            self.assertEqual(output_root.resolve(), runner.store.root.resolve())
        with self.assertRaisesRegex(atom_client.AtomClientError, "outside the Factory definitions directory"):
            atom_client.factory_runner(runs_root=ROOT / "temporary-output")

    def test_factory_list_uses_shipped_definitions_and_doctor_is_independent(self) -> None:
        with TemporaryDirectory() as temporary:
            previous = os.environ.get("ATOM_CLIENT_HOME")
            os.environ["ATOM_CLIENT_HOME"] = temporary
            try:
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(0, atom_client.main(["factory", "list"]))
                    self.assertEqual(0, atom_client.main(["factory", "doctor"]))
                self.assertEqual(ROOT, atom_client.factory_root())
            finally:
                if previous is None:
                    os.environ.pop("ATOM_CLIENT_HOME", None)
                else:
                    os.environ["ATOM_CLIENT_HOME"] = previous

    def test_factory_doctor_reports_server_infrastructure_without_loading_a_line(self) -> None:
        client = Mock()
        client.require.side_effect = [
            {"capabilities": {"text": "ready"}, "services": {"hyperframes": {"status": "ready"}}},
            {"gpu": {"name": "RTX", "vram_mb": 8192}},
            {"models": []},
            {"status": "ready", "gpu_accelerated": True},
            {"skills": []},
        ]
        with patch("atom_client.client_for", return_value=client), patch(
            "atom_client.factory_runner", side_effect=AssertionError("doctor must not load a Factory Line")
        ):
            result = atom_client.factory_doctor()
        self.assertEqual("passed", result["result"])
        self.assertEqual("Atom Server infrastructure and runtime", result["scope"])
        self.assertEqual("RTX", result["infrastructure"]["system"]["gpu"]["name"])
        self.assertNotIn("factory", result["infrastructure"])
        self.assertEqual(5, client.require.call_count)

    def test_list_discovers_factories_and_lines_from_definition_files(self) -> None:
        with redirect_stdout(io.StringIO()) as captured:
            self.assertEqual(0, atom_client.main(["factory", "list"]))
        result = json.loads(captured.getvalue())
        media = next(factory for factory in result["factories"] if factory["id"] == "media")
        self.assertEqual({"newsletter-to-video", "newsletter-to-storyboard"}, {line["id"] for line in media["lines"]})

    def test_factory_run_requires_doctor_to_pass_before_creating_a_run(self) -> None:
        with TemporaryDirectory() as temporary:
            previous = os.environ.get("ATOM_CLIENT_HOME")
            os.environ["ATOM_CLIENT_HOME"] = temporary
            newsletter = Path(temporary) / "newsletter.md"
            brand = Path(temporary) / "brand.json"
            newsletter.write_text("source", encoding="utf-8")
            brand.write_text("{}\n", encoding="utf-8")
            try:
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(2, atom_client.main([
                        "factory", "run", "media", "newsletter-to-video", "--newsletter", str(newsletter),
                        "--brand-profile", str(brand), "--profile", "cinematic-premium-v2",
                    ]))
                self.assertFalse((Path(temporary) / "runs").exists())
            finally:
                if previous is None:
                    os.environ.pop("ATOM_CLIENT_HOME", None)
                else:
                    os.environ["ATOM_CLIENT_HOME"] = previous


if __name__ == "__main__":
    unittest.main()
