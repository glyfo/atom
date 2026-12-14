from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atom_cli import skills

ROOT = Path(__file__).resolve().parents[1]


class SkillCliTests(unittest.TestCase):
    def test_the_real_definitions_pass_the_check(self) -> None:
        result = skills.check_skills()
        self.assertEqual([], result["problems"])
        self.assertGreater(result["skills"], 40)

    def test_the_list_says_kind_and_stages(self) -> None:
        by_id = {item["id"]: item for item in skills.list_skills()["skills"]}
        self.assertEqual("executable", by_id["audio.mixing"]["kind"])
        self.assertIn("newsletter-video/master-render:audio.mix", by_id["audio.mixing"]["stages"])

    def test_a_new_skill_is_written_checked_and_run_alone(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        shutil.copytree(ROOT / "definitions" / "short-video", tmp / "defs" / "short-video")
        (tmp / "tests").mkdir()
        with mock.patch.object(skills, "REPOSITORY", tmp), mock.patch.dict(skills.DEFINITION_SETS, {"short-video": tmp / "defs" / "short-video"}, clear=True), \
                mock.patch.object(skills, "definitions_root", lambda name: tmp / "defs" / name):
            made = skills.new_skill("util/echo.thing", "executable")
            self.assertEqual(2, len(made["created"]))
            self.assertEqual([], skills.check_skills()["problems"])
            with self.assertRaisesRegex(ValueError, "already exists"):
                skills.new_skill("util/echo.thing", "executable")
            with mock.patch.object(skills, "REPOSITORY", ROOT), self.assertRaisesRegex(ValueError, "not implemented yet"):
                skills.run_skill("echo.thing", {}, {})
            (tmp / "defs/short-video/skills/util/echo.thing/run.py").write_text(
                "from atom_skill import local, serve\ndef handle(request, workspace):\n    return {'outputs': {}, 'verdicts': {'ok': {'passed': True, 'reason': 'x'}}}\nif __name__ == '__main__':\n    raise SystemExit(serve(local(handle)))\n")
            with mock.patch.object(skills, "REPOSITORY", ROOT):
                result = skills.run_skill("echo.thing", {}, {})
            self.assertTrue(result["verdicts"]["ok"]["passed"])
            self.assertEqual(0.0, result["cost"]["amount"])

    def test_instructional_skills_cannot_run_alone_and_bad_names_are_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "instructional"):
            skills.run_skill("hook.writing", {}, {})
        with self.assertRaises(ValueError):
            skills.new_skill("Bad/Name", "executable")
        with self.assertRaises(ValueError):
            skills.run_skill("no.such.skill", {}, {})


if __name__ == "__main__":
    unittest.main()


class DeprecationTests(unittest.TestCase):
    def test_a_replaced_command_says_which_skill_replaced_it(self) -> None:
        self.assertIn("image.generation", skills.deprecation("scene-assets"))
        self.assertIsNone(skills.deprecation("list"))
