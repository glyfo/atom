from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import atom_cli.main
import atom_media.profiles



class FactoryCliTests(unittest.TestCase):
    def run_cli(self, *arguments: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = atom_cli.main.main(["factory", *arguments])
        return code, out.getvalue(), err.getvalue()

    def test_factory_help_exposes_production_and_the_brand_factory_and_nothing_of_the_old_runner(self) -> None:
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()) as captured:
            atom_cli.main.main(["factory", "--help"])
        text = captured.getvalue()
        for command in ("produce", "decide", "progress", "cost", "doctor", "list", "profiles", "approve-brand-profile"):
            self.assertIn(command, text)
        for command in ("approve-treatment", "approve-storyboard", "approve-assets", "approve-release", "retry-stage", "annotate-stage", "export-case", "submit-scene-review"):
            self.assertNotIn(command, text)

    def test_the_old_media_run_points_to_produce(self) -> None:
        code, _out, err = self.run_cli("run", "media", "newsletter-to-video")
        self.assertEqual(2, code)
        self.assertIn("atom factory produce", err)

    def test_a_set_of_definitions_is_exported_to_a_folder_that_a_production_can_use_and_an_existing_folder_is_refused(self) -> None:
        from factory_adapters.produce import definitions_root
        with TemporaryDirectory() as directory:
            target = Path(directory) / "copy"
            out = io.StringIO()
            with redirect_stdout(out):
                code = atom_cli.main.main(["definitions", "export", "newsletter-video", str(target)])
            self.assertEqual(0, code)
            self.assertEqual(target.resolve(), definitions_root(str(target)).resolve())  # `produce --definitions FOLDER` takes it
            self.assertTrue((target / "skills" / "media" / "image.review" / "SKILL.md").is_file())
            self.assertFalse(list(target.rglob("__pycache__")))
            with redirect_stderr(io.StringIO()):
                self.assertNotEqual(0, atom_cli.main.main(["definitions", "export", "newsletter-video", str(target)]))

    def test_media_profiles_are_independent_catalog_inputs(self) -> None:
        self.assertIn("editorial", atom_media.profiles.available_compositions())
        self.assertIn("linkedin-vertical", atom_media.profiles.available_formats())
        self.assertEqual(["premium"], atom_media.profiles.available_quality_profiles())

    def test_list_names_the_factories_the_lines_and_the_recipes_of_every_set_of_definitions(self) -> None:
        code, out, _err = self.run_cli("list")
        self.assertEqual(0, code)
        sets = {item["definitions"]: item for item in json.loads(out)["sets"]}
        self.assertEqual({"brand", "newsletter-video", "short-video"}, set(sets))
        self.assertEqual(["identity-to-profile"], [line["id"] for line in sets["brand"]["factories"][0]["lines"]])
        newsletter = sets["newsletter-video"]["factories"][0]
        self.assertEqual(18, len(newsletter["lines"]))  # the video, its finishing and the alternatives of its slots
        self.assertEqual(["cards-video", "newsletter-video"], newsletter["recipes"])
        self.assertEqual(["short-video"], sets["short-video"]["factories"][0]["recipes"])

    def test_factory_doctor_reports_server_infrastructure(self) -> None:
        client = Mock()
        client.require.side_effect = [
            {"capabilities": {"text": "ready"}, "services": {"hyperframes": {"status": "ready"}}},
            {"gpu": {"name": "RTX", "vram_mb": 8192}},
            {"models": []},
            {"status": "ready", "gpu_accelerated": True},
            {"skills": []},
        ]
        with patch("atom_cli.main.client_for", return_value=client):
            result = atom_cli.main.factory_doctor()
        self.assertEqual("passed", result["result"])
        self.assertEqual("Atom Server infrastructure and runtime", result["scope"])
        self.assertEqual("RTX", result["infrastructure"]["system"]["gpu"]["name"])
        self.assertEqual(5, client.require.call_count)


if __name__ == "__main__":
    unittest.main()
