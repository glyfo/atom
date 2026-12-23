"""The asset set of a video: no images when the storyboard asks for none, and every generated image recorded with its source."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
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


from tests.media_support import reviewer_instructions as _reviewer_instructions

_reviewer_instructions()  # the instructions that the reviewers are given in production, from the set of definitions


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

    def two_images(self) -> dict:
        blueprint = self.with_image()
        blueprint["scenes"][1].update({"visual_mode": "generated_image", "visual_direction": "a second picture", "image_prompt": "hands over a blank work order, warm lamp light", "asset_required": True})
        return blueprint

    def noise(self, path: Path, width: int, height: int, seed: int) -> None:
        """A picture that is not flat grey and that no OCR reads: a falling gradient (all 64 bits of its hash are set), a little different for each seed."""
        top = 200 + seed % 55
        rows = b"".join(bytes(max(0, top - round(top * (column + 2 * line) / (width + 2 * height))) for column in range(width)) for line in range(height))
        Image.frombytes("L", (width, height), rows).convert("RGB").save(path)

    def test_a_picture_that_almost_repeats_another_is_made_again_with_a_new_seed(self) -> None:
        calls: dict[str, int] = {}

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            calls[prompt] = calls.get(prompt, 0) + 1
            if calls[prompt] == 1:
                Image.new("RGB", (width, height), (90, 90, 90)).save(path)  # every first picture is the same flat grey
            else:
                self.noise(path, width, height, seed or 0)
            return {"profile": "fake-model"}

        result, work = self.produce(self.two_images(), generator)
        records = json.loads((work / result["outputs"]["asset-set"] / "asset-plan.json").read_text())["assets"]
        by_scene = {item["scene_id"]: item for item in records}
        self.assertEqual(1, len(by_scene["scene-1"]["attempts"]))  # the first picture of a Line is never a repeat
        second = by_scene["scene-2"]
        self.assertEqual("near-duplicate", second["attempts"][0]["defects"][0]["defect"])
        self.assertIsNotNone(second["attempts"][1]["seed"])
        self.assertEqual([], second["defects"])
        self.assertTrue(result["verdicts"]["images-are-clean"]["passed"], result["verdicts"])
        self.assertEqual(3, len(json.loads((work / result["outputs"]["asset-set"] / "trace-events.json").read_text())))

    def test_every_picture_is_made_with_a_known_seed_and_the_record_keeps_it(self) -> None:
        sent: list[int | None] = []

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            sent.append(seed)
            self.noise(path, width, height, seed or 0)
            return {"profile": "fake-model", "seed": -1}  # the server's own answer when it chose the seed: it says nothing

        result, work = self.produce(self.with_image(), generator)
        record = json.loads((work / result["outputs"]["asset-set"] / "asset-plan.json").read_text())["assets"][0]
        self.assertEqual(1, len(sent))
        self.assertIsInstance(sent[0], int)
        self.assertEqual(sent[0], record["seed"])
        self.assertEqual(sent[0], record["attempts"][0]["seed"])

    def test_a_picture_that_the_model_sees_as_two_photographs_is_made_again_and_the_review_is_paid_and_reported(self) -> None:
        from unittest import mock
        calls: list[int] = []

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            calls.append(1)
            self.noise(path, width, height, seed or 0)
            return {"profile": "fake-model"}

        def judge(path: Path, scene: dict | None = None) -> dict:
            first = len(calls) == 1
            return {"single_photograph": not first, "words_in_image": False, "flat_opaque_block": False, "notes": ["two stacked photographs"] if first else [],
                    "cost_usd": 0.07, "tokens": {"input": 1000, "output": 100}, "seconds": 4.0}

        with mock.patch("atom_media.image_review.review", side_effect=judge):
            result, work = self.produce(self.with_image(), generator)
        record = json.loads((work / result["outputs"]["asset-set"] / "asset-plan.json").read_text())["assets"][0]
        self.assertEqual(["stacked-frames"], [item["defect"] for item in record["attempts"][0]["defects"]])
        self.assertEqual(2, len(record["attempts"]))
        self.assertEqual([], record["defects"])
        self.assertAlmostEqual(0.14, record["cost_usd"], places=6)
        self.assertEqual({"amount": 0.14, "currency": "USD"}, result["cost"])
        self.assertEqual({"input": 2000, "output": 200}, result["tokens"])

    def test_the_cut_of_the_cheap_measure_only_proposes_and_the_model_that_looks_at_the_picture_decides(self) -> None:
        """Real runs refused good pictures of a hall, a shelf and a desk because they have one long straight edge: three attempts each, and the Line failed."""
        from PIL import Image
        from unittest import mock
        calls: list[int] = []

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            calls.append(1)
            self.noise(path, width, height, seed or 0)
            with Image.open(path) as picture:
                top = picture.crop((0, 0, width, height // 2))
                halves = picture.copy()
                halves.paste(top, (0, height // 2))  # both halves alike: the measure says "stacked"
                halves.save(path)
            return {"profile": "fake-model"}

        judge = {"single_photograph": True, "words_in_image": False, "flat_opaque_block": False, "subject_visible": True, "notes": [], "cost_usd": 0.05, "tokens": {"input": 10, "output": 5}, "seconds": 1.0}
        with mock.patch("atom_media.image_review.review", return_value=judge), mock.patch("atom_media.image_review.available", return_value=True):
            result, work = self.produce(self.with_image(), generator)
        record = json.loads((work / result["outputs"]["asset-set"] / "asset-plan.json").read_text())["assets"][0]
        self.assertEqual(1, len(calls))
        self.assertEqual([], record["defects"])
        self.assertIn("stacked_candidate", record["attempts"][0]["measured"])

    def test_the_pictures_of_several_scenes_are_asked_at_once_and_the_record_keeps_every_one_in_order(self) -> None:
        """The node keeps a queue: the scenes are asked for together, so that the GPU never waits for a picture to be looked at."""
        import threading
        from unittest import mock
        running, peak, lock = [0], [0], threading.Lock()

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
            __import__("time").sleep(0.3)
            self.noise(path, width, height, seed or 0)
            with lock:
                running[0] -= 1
            return {"profile": "fake-model"}

        with mock.patch.dict(os.environ, {"ATOM_IMAGE_WORKERS": "2"}):
            result, work = self.produce(self.two_images(), generator)
        folder = work / result["outputs"]["asset-set"]
        records = json.loads((folder / "asset-plan.json").read_text())["assets"]
        self.assertEqual(2, peak[0])  # both pictures were being asked for at the same time
        self.assertEqual({"scene-1", "scene-2"}, {item["scene_id"] for item in records})
        self.assertTrue(all((folder / item["path"]).is_file() for item in records))
        events = json.loads((folder / "trace-events.json").read_text())
        self.assertEqual(2, len([event for event in events if event["name"] == "image.attempt"]))  # no event of one thread was lost by the other
        self.assertTrue(result["verdicts"]["images-are-clean"]["passed"], result["verdicts"])

    def test_a_subject_that_gets_words_even_after_the_judges_own_proposals_is_replaced_by_one_that_cannot(self) -> None:
        from unittest import mock
        safe_subjects = json.loads(self.profile.read_text())["imagery"]["safe_subjects"]  # they are written in the composition profile
        prompts: list[str] = []

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            prompts.append(prompt)
            self.noise(path, width, height, seed or 0)
            return {"profile": "fake-model"}

        def judge(path: Path, scene: dict | None = None) -> dict:
            return {"single_photograph": True, "words_in_image": len(prompts) < 5, "flat_opaque_block": False, "subject_visible": True, "better_subject": "a hall full of machines with screens", "notes": [],
                    "cost_usd": 0.05, "tokens": {"input": 10, "output": 5}, "seconds": 1.0}

        with mock.patch("atom_media.image_review.review", side_effect=judge), mock.patch("atom_media.image_review.available", return_value=True):
            result, work = self.produce(self.with_image(), generator)
        self.assertEqual(5, len(prompts))
        self.assertTrue(any(subject in prompts[4] for subject in safe_subjects), prompts[4][:200])
        self.assertNotIn("machines with screens", prompts[4])
        self.assertTrue(result["verdicts"]["images-are-clean"]["passed"], result["verdicts"])

    def test_a_picture_made_ahead_of_time_is_taken_by_the_stage_and_not_drawn_again(self) -> None:
        import shutil
        import tempfile
        from unittest import mock
        from atom_media import image_cache
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"ATOM_IMAGE_CACHE": folder}):
            drawn: list[str] = []

            def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
                drawn.append(prompt)
                self.noise(path, width, height, seed or 0)
                return {"profile": "fake-model"}

            first, work = self.produce(self.with_image(), generator)
            self.assertEqual(1, len(drawn))  # drawn once, and kept under its key
            record = json.loads((work / first["outputs"]["asset-set"] / "asset-plan.json").read_text())["assets"][0]
            self.assertEqual(record["seed"], image_cache.first_seed(record["prompt"]))
            drawn.clear()
            shutil.rmtree(self.root / "assets")  # another production of the same video
            second, work_two = self.produce(self.with_image(), generator)
            self.assertEqual([], drawn)  # the same picture was there
            again = json.loads((work_two / second["outputs"]["asset-set"] / "asset-plan.json").read_text())["assets"][0]
            self.assertEqual("made ahead of time", again["model"])
            self.assertEqual(record["sha256"], again["sha256"])

    def test_a_picture_that_the_judge_calls_off_message_twice_is_kept_with_the_doubt_on_record(self) -> None:
        """A sentence about a statistic cannot be photographed: nl-20 made five pictures of a shelf for it and failed the Line."""
        from unittest import mock
        calls: list[int] = []

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            calls.append(1)
            self.noise(path, width, height, seed or 0)
            return {"profile": "fake-model"}

        judge = {"single_photograph": True, "words_in_image": False, "flat_opaque_block": False, "subject_visible": True, "supports_message": False, "better_subject": "an empty hall", "notes": ["no link"],
                 "cost_usd": 0.05, "tokens": {"input": 10, "output": 5}, "seconds": 1.0}
        with mock.patch("atom_media.image_review.review", return_value=judge), mock.patch("atom_media.image_review.available", return_value=True):
            result, work = self.produce(self.with_image(), generator)
        record = json.loads((work / result["outputs"]["asset-set"] / "asset-plan.json").read_text())["assets"][0]
        self.assertEqual(4, len(calls))  # the only scene is both the opening and the closing, and the profile gives those four tries before it keeps the doubt
        self.assertEqual([], record["defects"])
        self.assertEqual("off-message", record["attempts"][-1]["advisory"][0]["defect"])
        self.assertTrue(result["verdicts"]["images-are-clean"]["passed"])

    def test_a_subject_that_gets_writing_twice_is_replaced_by_the_one_the_judge_proposes(self) -> None:
        from unittest import mock
        prompts: list[str] = []

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            prompts.append(prompt)
            self.noise(path, width, height, seed or 0)
            return {"profile": "fake-model"}

        def judge(path: Path, scene: dict | None = None) -> dict:
            written = len(prompts) < 3  # the third picture is of the new subject and has no words
            return {"single_photograph": True, "words_in_image": written, "flat_opaque_block": False, "subject_visible": True, "better_subject": "a brass lamp over an empty desk", "notes": [],
                    "cost_usd": 0.05, "tokens": {"input": 10, "output": 5}, "seconds": 1.0}

        with mock.patch("atom_media.image_review.review", side_effect=judge), mock.patch("atom_media.image_review.available", return_value=True):
            result, work = self.produce(self.with_image(), generator)
        record = json.loads((work / result["outputs"]["asset-set"] / "asset-plan.json").read_text())["assets"][0]
        self.assertEqual(3, len(prompts))
        self.assertNotIn("brass lamp", prompts[1])  # the first time it is only a new seed
        self.assertIn("a brass lamp over an empty desk", prompts[2])
        self.assertEqual("text-in-image", record["prompt_rewrite"]["reason"])
        self.assertEqual([], record["defects"])

    def test_a_picture_that_does_not_support_its_scene_is_made_again_from_the_subject_the_judge_proposes(self) -> None:
        """The judge reads the scene (on-screen sentence, narration): a brass key over a sentence about agents is off-message, and a new seed would draw a key again, so the prompt changes."""
        from unittest import mock
        prompts: list[str] = []
        seen: list[dict | None] = []

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            prompts.append(prompt)
            self.noise(path, width, height, seed or 0)
            return {"profile": "fake-model"}

        def judge(path: Path, scene: dict | None = None) -> dict:
            seen.append(scene)
            first = len(prompts) == 1
            return {"single_photograph": True, "words_in_image": False, "flat_opaque_block": False, "supports_message": not first, "better_subject": "an empty chair at a boardroom table" if first else "",
                    "notes": ["a key is not about agents"] if first else [], "cost_usd": 0.07, "tokens": {"input": 1000, "output": 100}}

        with mock.patch("atom_media.image_review.review", side_effect=judge):
            result, work = self.produce(self.with_image(), generator)
        record = json.loads((work / result["outputs"]["asset-set"] / "asset-plan.json").read_text())["assets"][0]
        self.assertEqual(["off-message"], [item["defect"] for item in record["attempts"][0]["defects"]])
        self.assertEqual("an empty chair at a boardroom table", record["attempts"][0]["defects"][0]["better_subject"])
        self.assertEqual(2, len(prompts))
        self.assertIn("A photograph of an empty chair at a boardroom table", prompts[1])
        self.assertNotIn("A photograph of an empty chair", prompts[0])
        self.assertIn("No lettering, words", prompts[1])  # the negative rules stay
        self.assertEqual("off-message", record["prompt_rewrite"]["reason"])
        self.assertTrue(seen[0] and (seen[0].get("on_screen_text") or seen[0].get("narration")))
        self.assertAlmostEqual(0.14, record["cost_usd"], places=6)
        self.assertEqual([], record["defects"])

    def _near_duplicate_pair(self, repeated_answer: bool | None) -> tuple[dict, list[int]]:
        from unittest import mock
        calls: list[int] = []

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            calls.append(1)
            Image.new("RGB", (width, height), (90, 90, 80 + len(calls))).save(path)  # every picture is the same flat grey to the cheap measures
            return {"profile": "fake-model"}

        clean = {"single_photograph": True, "words_in_image": False, "flat_opaque_block": False, "notes": [], "cost_usd": 0.07, "tokens": {"input": 10, "output": 1}}
        answer = {"unavailable": "off"} if repeated_answer is None else {"repeated": repeated_answer, "why": "test", "cost_usd": 0.065, "tokens": {"input": 20, "output": 2}}
        with mock.patch("atom_media.image_review.available", return_value=repeated_answer is not None), mock.patch("atom_media.image_review.review", return_value=clean), \
                mock.patch("atom_media.image_review.repeated", return_value=answer):
            result, work = self.produce(self.two_images(), generator)
        return json.loads((work / result["outputs"]["asset-set"] / "asset-plan.json").read_text())["assets"], calls

    def test_two_pictures_that_look_alike_to_the_measures_but_differ_to_the_model_are_both_kept(self) -> None:
        """A dark hall and a dark conveyor of a real production were refused as a repeat three times: the cheap measures only propose, the model decides."""
        assets, calls = self._near_duplicate_pair(False)
        by_scene = {item["scene_id"]: item for item in assets}
        self.assertEqual(2, len(calls))
        self.assertEqual(1, len(by_scene["scene-2"]["attempts"]))
        self.assertEqual([], by_scene["scene-2"]["defects"])
        self.assertEqual("scene-1", by_scene["scene-2"]["attempts"][0]["measured"]["repeat_review"][0]["of"])
        self.assertAlmostEqual(0.07 + 0.065, by_scene["scene-2"]["cost_usd"], places=6)

    def test_two_pictures_that_the_model_calls_a_repeat_are_made_again(self) -> None:
        assets, calls = self._near_duplicate_pair(True)
        second = {item["scene_id"]: item for item in assets}["scene-2"]
        self.assertEqual(5, len(second["attempts"]))  # the five attempts of a scene
        self.assertEqual(["near-duplicate"], [item["defect"] for item in second["defects"]])

    def test_without_the_review_the_cheap_measure_decides_alone(self) -> None:
        assets, calls = self._near_duplicate_pair(None)
        second = {item["scene_id"]: item for item in assets}["scene-2"]
        self.assertEqual(["near-duplicate"], [item["defect"] for item in second["attempts"][0]["defects"]])

    def test_a_scene_that_is_hard_for_the_model_is_asked_for_a_simpler_picture_from_the_third_attempt(self) -> None:
        prompts: list[str] = []

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            prompts.append(prompt)
            Image.new("RGB", (width, height), (90, 90, 80 + len(prompts))).save(path)  # always the same picture to the cheap measures
            return {"profile": "fake-model"}

        self.produce(self.two_images(), generator)
        second_scene = [item for item in prompts if "hands over a blank work order" in item]
        self.assertEqual(5, len(second_scene))
        self.assertNotIn("Simple composition", second_scene[0])
        self.assertNotIn("Simple composition", second_scene[1])
        self.assertTrue(all("Simple composition" in item for item in second_scene[2:]))

    def test_a_scene_that_keeps_repeating_after_every_attempt_fails_the_criterion_and_says_why(self) -> None:
        calls: list[int] = []

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            calls.append(1)
            Image.new("RGB", (width, height), (90, 90, 80 + len(calls))).save(path)  # flat grey, never the same bytes, always the same picture to the eye
            return {"profile": "fake-model"}

        result, work = self.produce(self.two_images(), generator)
        self.assertFalse(result["verdicts"]["images-are-clean"]["passed"])
        self.assertIn("scene-2", result["verdicts"]["images-are-clean"]["reason"])

    @unittest.skipUnless(__import__("atom_media.image_checks", fromlist=["x"]).ocr_available(), "tesseract is not installed")
    def test_a_picture_with_words_drawn_in_it_is_made_again(self) -> None:
        from PIL import ImageDraw, ImageFont
        calls: list[int] = []

        def generator(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            self.noise(path, width, height, seed or 0)  # a background with relief, as a photograph has
            calls.append(1)
            if len(calls) == 1:
                image = Image.open(path).convert("RGB")
                ImageDraw.Draw(image).text((60, 200), "REMEMBER THE FACTORY", fill=(255, 255, 255), font=ImageFont.load_default(size=110))
                image.save(path)
            return {"profile": "fake-model"}

        result, work = self.produce(self.with_image(), generator)
        record = json.loads((work / result["outputs"]["asset-set"] / "asset-plan.json").read_text())["assets"][0]
        # The profile repairs words where they are (OCR boxes blurred, no model): one picture, no second attempt, and the repair is on record.
        self.assertEqual(1, len(calls))
        self.assertEqual([], record["defects"])
        self.assertIn("words_blurred", json.dumps(record))
        self.assertEqual(1, len(record["attempts"]))

    def test_a_generated_image_is_kept_with_its_source_and_the_storyboard_points_to_it(self) -> None:
        result, work = self.produce(self.with_image(), fake_image)
        self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)
        folder = work / result["outputs"]["asset-set"]
        record = json.loads((folder / "asset-plan.json").read_text())["assets"][0]
        self.assertEqual("model-generated", record["provenance"]["kind"])
        self.assertTrue((folder / record["path"]).is_file())
        scene = json.loads((folder / "storyboard.json").read_text())["scenes"][0]
        self.assertEqual(record["path"], scene["image_path"])

    def test_a_refused_picture_is_made_again_and_every_other_one_is_kept_byte_for_byte(self) -> None:
        from unittest import mock

        blueprint = self.with_image()
        second = blueprint["scenes"][1]
        second.update({"visual_mode": "generated_image", "visual_direction": "a closed gate", "image_prompt": "a closed gate on a farm track, morning light, open space at the top", "asset_required": True})
        calls: list[str] = []
        takes: list[int] = []

        def take(prompt: str, path: Path, width: int, height: int, steps: int) -> dict:
            calls.append(prompt)
            takes.append(1)
            shade = hashlib.sha256(f"{prompt}{len(takes)}".encode()).digest()  # another take of a prompt is another picture
            Image.new("RGB", (width, height), (shade[0], shade[1], shade[2])).save(path)
            return {"profile": "fake-model"}

        _result, work = self.produce(blueprint, take)
        before = self.root / "delivered"
        shutil.copytree(work / "asset-set", before / "asset-set")
        digests = {item["scene_id"]: item["sha256"] for item in json.loads((before / "asset-set" / "asset-plan.json").read_text())["assets"]}
        refused, kept = sorted(digests)[0], sorted(digests)[1]
        asked = self.root / "asked.json"
        asked.write_text(json.dumps({"findings": [{"target": refused, "defect": "picture", "note": "no"}], "delivered": {"approved-asset-set": str(before)}}), encoding="utf-8")
        shutil.rmtree(work)
        calls.clear()
        with mock.patch.dict(os.environ, {"ATOM_CORRECTION": str(asked)}):
            _result, work = self.produce(blueprint, take)
        after = {item["scene_id"]: item for item in json.loads((work / "asset-set" / "asset-plan.json").read_text())["assets"]}
        self.assertEqual(1, len(calls))
        self.assertEqual(digests[kept], after[kept]["sha256"])
        self.assertNotEqual(digests[refused], after[refused]["sha256"])
        self.assertTrue(after[kept]["reused"])

    def test_what_a_person_said_to_draw_is_not_replaced_by_the_judge(self) -> None:
        from unittest import mock

        from atom_media import image_review

        blueprint = self.with_image()
        drawn: list[str] = []

        def take(prompt: str, path: Path, width: int, height: int, steps: int) -> dict:
            drawn.append(prompt)
            shade = hashlib.sha256(f"{prompt}{len(drawn)}".encode()).digest()
            Image.new("RGB", (width, height), (shade[0], shade[1], shade[2])).save(path)
            return {"profile": "fake-model"}

        _result, work = self.produce(blueprint, take)
        shutil.copytree(work / "asset-set", self.root / "delivered" / "asset-set")
        scene_id = json.loads((work / "asset-set" / "asset-plan.json").read_text())["assets"][0]["scene_id"]
        asked = self.root / "asked.json"
        asked.write_text(json.dumps({"findings": [{"target": scene_id, "defect": "picture", "note": "no", "show": "a red gate across a lane"}], "delivered": {"approved-asset-set": str(self.root / "delivered")}}), encoding="utf-8")
        shutil.rmtree(work)
        drawn.clear()
        doubt = {"off_message": True, "better_subject": "a taped pipe"}
        with mock.patch.dict(os.environ, {"ATOM_CORRECTION": str(asked)}), mock.patch.object(image_review, "available", return_value=True), \
                mock.patch.object(image_review, "review", return_value=doubt), mock.patch.object(image_review, "defects_of", return_value=[{"defect": "off-message", "better_subject": "a taped pipe"}]):
            self.produce(blueprint, take)
        self.assertEqual(1, len(drawn), drawn)
        self.assertIn("a red gate across a lane", drawn[0])

    def test_with_several_takes_the_best_clean_picture_is_kept_and_a_wrong_body_is_refused(self) -> None:
        from unittest import mock

        from atom_media import image_review

        made: list[int] = []

        def take(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            made.append(1)
            shade = hashlib.sha256(f"{prompt}{len(made)}".encode()).digest()
            Image.new("RGB", (width, height), (shade[0], shade[1], shade[2])).save(path)
            return {"profile": "fake-model"}

        clean = {"single_photograph": True, "words_in_image": False, "flat_opaque_block": False, "subject_visible": True, "in_focus": True, "anatomy_ok": True, "cost_usd": 0.0}
        answers = [{**clean, "anatomy_ok": False}, {**clean, "quality": 3}, {**clean, "quality": 5}, {**clean, "quality": 4}]
        self.profile = resolved_profile(self.root)
        document = json.loads(self.profile.read_text(encoding="utf-8"))
        document["imagery"]["candidates"] = 3
        self.profile.write_text(json.dumps(document), encoding="utf-8")
        with mock.patch.object(image_review, "available", return_value=True), mock.patch.object(image_review, "review", side_effect=lambda *a, **k: answers[min(len(made), 4) - 1]):
            _result, work = self.produce(self.with_image(), take)
        asset = json.loads((work / "asset-set" / "asset-plan.json").read_text())["assets"][0]
        self.assertEqual(4, len(asset["attempts"]))
        self.assertEqual(5, asset["quality_checks"]["quality"])
        self.assertEqual(asset["attempts"][2]["sha256"], asset["sha256"])
        self.assertEqual(asset["attempts"][2]["seed"], asset["seed"])
        self.assertEqual([], list((work / "asset-set").rglob("*-take*.png")))

    def test_when_no_take_passes_the_best_one_goes_on_with_its_defect_on_record(self) -> None:
        from unittest import mock

        from atom_media import image_review

        made: list[int] = []

        def take(prompt: str, path: Path, width: int, height: int, steps: int, seed: int | None = None) -> dict:
            made.append(1)
            shade = hashlib.sha256(f"{prompt}{len(made)}".encode()).digest()
            Image.new("RGB", (width, height), (shade[0], shade[1], shade[2])).save(path)
            return {"profile": "fake-model"}

        wrong = {"single_photograph": True, "words_in_image": False, "flat_opaque_block": False, "subject_visible": True, "in_focus": True, "anatomy_ok": False, "cost_usd": 0.0}
        self.profile = resolved_profile(self.root)
        document = json.loads(self.profile.read_text(encoding="utf-8"))
        document["imagery"]["keep_best"] = True
        self.profile.write_text(json.dumps(document), encoding="utf-8")
        with mock.patch.object(image_review, "available", return_value=True), mock.patch.object(image_review, "review", side_effect=lambda *a, **k: {**wrong, "quality": 4 if len(made) == 2 else 2}):
            result, work = self.produce(self.with_image(), take)
        asset = json.loads((work / "asset-set" / "asset-plan.json").read_text())["assets"][0]
        self.assertTrue(result["verdicts"]["images-are-clean"]["passed"], result["verdicts"])
        self.assertEqual(asset["attempts"][1]["sha256"], asset["sha256"])
        self.assertEqual("bad-anatomy", asset["quality_checks"]["kept_although"][0]["defect"])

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
