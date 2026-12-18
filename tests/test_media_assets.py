"""The asset set of a video: no images when the storyboard asks for none, and every generated image recorded with its source."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from atom_skill import AtomSkillError
from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions

from tests.media_support import DEFINITIONS, request, resolved_profile, sample_blueprint, sample_brief, sample_treatment
from tests.skills import skill
from atom_media import images


def fake_image(prompt: str, path: Path, width: int, height: int, steps: int) -> dict:
    shade = hashlib.sha256(prompt.encode()).digest()  # one picture per prompt, as a model gives
    Image.new("RGB", (width, height), (shade[0], shade[1], shade[2])).save(path)
    return {"profile": "fake-model"}


class AssetTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        self.profile = resolved_profile(self.root)

    def planned(self, blueprint: dict) -> tuple[Path, Path]:
        work = self.root / "plan"
        work.mkdir(exist_ok=True)
        files = {}
        for name, value in (("brief", sample_brief()), ("blueprint", blueprint), ("treatment", sample_treatment())):
            files[name] = self.root / f"{name}.json"
            files[name].write_text(json.dumps(value), encoding="utf-8")
        result = skill("scene.planning").handle(request(work, {"content-brief": files["brief"], "resolved-media-profile": self.profile, "video-blueprint": files["blueprint"], "approved-treatment": files["treatment"]}), work)
        return work / result["outputs"]["storyboard"], work / result["outputs"]["scene-plan"]

    def produce(self, blueprint: dict, generate=None) -> tuple[dict, Path]:  # type: ignore[no-untyped-def]
        storyboard, plan = self.planned(blueprint)
        work = self.root / "assets"
        work.mkdir(exist_ok=True)
        inputs = {"approved-storyboard": storyboard, "scene-plan": plan, "resolved-media-profile": self.profile}
        return skill("image.generation").handle(request(work, inputs), work, generate), work

    def with_image(self) -> dict:
        blueprint = copy.deepcopy(sample_blueprint())
        scene = blueprint["scenes"][0]
        scene.update({"visual_mode": "generated_image", "visual_direction": "a sensor in a vine row", "image_prompt": "a soil sensor in a vine row, morning light, open space at the top", "asset_required": True, "layout": "hero-image"})
        return blueprint

    def test_a_storyboard_that_asks_for_no_image_gets_an_asset_set_with_no_image_and_needs_no_server(self) -> None:
        result, work = self.produce(sample_blueprint())
        self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)
        folder = work / result["outputs"]["asset-set"]
        self.assertEqual([], contract_problems(load_definitions(DEFINITIONS, "newsletter-video", "asset-production").artifacts["asset-set"], folder))
        self.assertEqual([], json.loads((folder / "asset-plan.json").read_text())["assets"])
        self.assertIn("source_text", json.loads((folder / "storyboard.json").read_text()))

    def test_the_prompt_of_the_agent_reaches_the_model_unchanged(self) -> None:
        """A prompt that says "no screens" is a rule of the style, not a request for a screen: nothing rewrites it (a hard-coded vineyard prompt once did)."""
        blueprint = self.with_image()
        prompt = "one tall stack of paper notes on a wooden desk, soft window light. No text, no letters, no screens, no logos."
        blueprint["scenes"][0]["image_prompt"] = prompt
        seen: list[str] = []

        def spy(text: str, path: Path, width: int, height: int, steps: int) -> dict:
            seen.append(text)
            return fake_image(text, path, width, height, steps)

        self.produce(blueprint, spy)
        self.assertEqual(1, len(seen))
        self.assertTrue(seen[0].startswith(prompt), seen[0])
        self.assertNotIn("vineyard", seen[0].lower())

    def test_two_scenes_that_receive_the_same_picture_are_refused(self) -> None:
        blueprint = self.with_image()
        second = blueprint["scenes"][1]
        second.update({"visual_mode": "generated_image", "visual_direction": "a second picture", "image_prompt": "hands over a blank work order, warm lamp light", "asset_required": True})

        def same(text: str, path: Path, width: int, height: int, steps: int) -> dict:
            Image.new("RGB", (width, height), (30, 60, 90)).save(path)
            return {"profile": "fake-model"}

        with self.assertRaises(AtomSkillError) as raised:
            self.produce(blueprint, same)
        self.assertIn("same image", str(raised.exception))

    def test_a_generated_image_is_kept_with_its_source_and_the_storyboard_points_to_it(self) -> None:
        result, work = self.produce(self.with_image(), fake_image)
        self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)
        folder = work / result["outputs"]["asset-set"]
        record = json.loads((folder / "asset-plan.json").read_text())["assets"][0]
        self.assertEqual("model-generated", record["provenance"]["kind"])
        self.assertTrue((folder / record["path"]).is_file())
        scene = json.loads((folder / "storyboard.json").read_text())["scenes"][0]
        self.assertEqual(record["path"], scene["image_path"])

    def test_without_a_server_a_storyboard_that_needs_an_image_is_refused_and_says_so(self) -> None:
        from unittest import mock

        with mock.patch.object(images, "server_generator", side_effect=AtomSkillError("no Atom Server is configured")):
            with self.assertRaises(AtomSkillError) as caught:
                self.produce(self.with_image())
        self.assertIn("Atom Server", str(caught.exception))


class DeadlineTests(unittest.TestCase):
    def test_a_call_that_never_answers_is_abandoned_and_asked_again(self) -> None:
        import threading

        calls = []

        def call() -> dict:
            calls.append(1)
            if len(calls) == 1:
                threading.Event().wait(5)  # the first answer never comes
            return {"ok": True}

        self.assertEqual({"ok": True}, images.with_deadline(call, 0.2, 3, "an image"))
        self.assertEqual(2, len(calls))

    def test_a_call_that_keeps_failing_is_reported_with_its_last_error(self) -> None:
        def call() -> dict:
            raise RuntimeError("the connection was reset")

        with self.assertRaises(AtomSkillError) as caught:
            images.with_deadline(call, 1, 2, "an image")
        self.assertIn("2 attempts", str(caught.exception))
        self.assertIn("connection was reset", str(caught.exception))

    def test_a_call_that_never_answers_gives_up_after_the_attempts(self) -> None:
        import threading

        with self.assertRaises(AtomSkillError):
            images.with_deadline(lambda: threading.Event().wait(5) or {}, 0.1, 2, "an image")


if __name__ == "__main__":
    unittest.main()
