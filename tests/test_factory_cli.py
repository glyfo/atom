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
    def test_factory_runner_uses_the_in_process_atom_skill_registry(self) -> None:
        runner = atom_client.factory_runner()
        self.assertIsNotNone(runner.skill_registry)
        assert runner.skill_registry is not None
        self.assertIn("scene-compose", runner.skill_registry.names)

    def test_factory_doctor_checks_selected_renderer_and_all_bound_skills(self) -> None:
        runner = atom_client.factory_runner()
        local = {name: {"status": "ready"} for name in runner.skill_registry.names}
        render_requirements = {
            "legacy_canvas": {"playwright": True, "chromium": True, "ffmpeg": True, "ffprobe": True},
            "premium_remotion": {"node": True, "remotion": False, "chromium": True, "ffmpeg": True, "ffprobe": True},
        }
        local["scene-render"] = {"status": "ready", "requirements": render_requirements}
        local["scene-review"] = {"status": "ready", "requirements": render_requirements}
        client = Mock()
        client.require.return_value = {"capabilities": {"image": "ready"}}
        with patch("atom_client.local_skills_status", return_value=local), patch("atom_client.client_for", return_value=client):
            standard = atom_client.factory_doctor("cinematic-editorial")
            premium = atom_client.factory_doctor("cinematic-premium-v2")
        self.assertEqual("passed", standard["result"])
        self.assertEqual("blocked", premium["result"])
        self.assertTrue(standard["skills"]["audio-transcribe"])
        self.assertTrue(standard["skills"]["audio-evaluate"])

    def test_all_cli_profiles_have_a_factory_binding(self) -> None:
        runner = atom_client.factory_runner()
        self.assertEqual(set(atom_client.available_profiles()), set(runner.binding.profiles))

    def test_list_and_doctor_use_the_definitions_shipped_with_atom(self) -> None:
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

    def test_list_discovers_factories_and_lines_from_definition_files(self) -> None:
        with redirect_stdout(io.StringIO()) as captured:
            self.assertEqual(0, atom_client.main(["factory", "list"]))
        result = json.loads(captured.getvalue())
        self.assertEqual("media", result["factories"][0]["id"])
        self.assertEqual("newsletter-to-video", result["factories"][0]["lines"][0]["id"])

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
