"""The preflight of the blueprint: the director's mistakes are found before a person approves the treatment."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from atom_skill import AtomSkillError
from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions

from tests.media_support import DEFINITIONS, request, resolved_profile, sample_brief, sample_treatment
from tests.skills import skill

SOURCE = (
    "A bakery in Lima threw away a fifth of its flour. The weekly report said 20% of the weekly flour order ends up in the bin. "
    "The owner changed the routine. The bakery counts at closing, orders at night and bakes the next morning from what is left. "
    "Stage | Done by\nCount at closing | Baker\nOrder at night | Owner\nBake from what is left | Team\n"
    "Now the owner can plan each morning from the real stock instead of from a guess."
)
Q = ["A bakery in Lima threw away a fifth of its flour.", "The weekly report said 20% of the weekly flour order ends up in the bin.",
     "The bakery counts at closing, orders at night and bakes the next morning from what is left.", "Now the owner can plan each morning from the real stock instead of from a guess."]
STEPS = ["Count at closing", "Order at night", "Bake from what is left"]
PICTURE = ("A tray of fresh bread in sharp focus on an empty bakery counter at dawn, with a flour-dusted wooden peel leaning in the foreground and a row of shuttered shelves and a pale window in the background, "
           "wide eye-level view with a 35 mm lens, soft low window light from the left, warm amber highlights over muted steel grey shadows, clean negative space across the upper third.")
SCENARIO = "A bakery counter at dawn before the shop opens, one tray of bread ready and the shelves behind it still shuttered, so the day starts from what is left."


def scene(number: int, quote: str, **extra: object) -> dict:
    base = {"id": f"scene-{number}", "narration": "The owner saw that the flour was bought three days too early every single week.", "on_screen_text": "Flour bought too early",
            "visual_mode": "generated_image", "visual_direction": "a flour sack", "image_prompt": PICTURE.replace("bakery counter", f"flour sack {number}"), "visual_anchor": "a flour sack", "scenario": SCENARIO, "diagram_steps": [], "source_quotes": [quote],
            "layout": "split-editorial", "asset_required": True}
    return {**base, **extra}


def blueprint() -> dict:
    scenes = [
        scene(1, Q[0]),
        scene(2, Q[1], visual_mode="data_graphic", layout="evidence-card", image_prompt="", asset_required=False, metric={"value": "20%", "label": "of the flour is wasted", "source_quote": Q[1]}),
        scene(3, Q[2], visual_mode="diagram", layout="process-flow", image_prompt="", asset_required=False, diagram_steps=STEPS),
        scene(4, Q[3], layout="evidence-card", visual_mode="generated_image"),
    ]
    thread = {"label": "Flour order", "right": "Order 80 kg", "wrong": "Order 100 kg",
              "states": {"hook": "flawed", "scene-1": "flawed", "scene-2": "checking", "scene-3": "checking", "scene-4": "approved", "cta": "approved"}}
    return {"thread": thread, "title": "A bakery stops wasting flour", "narrative": {"language": "en", "opening": "A fifth of the flour was wasted", "beats": [s["narration"] for s in scenes], "closing": "Plan from the real stock"}, "scenes": scenes,
            "bookend_assets": {"hook": {"visual_direction": "wide", "scenario": SCENARIO, "image_prompt": PICTURE.replace("tray of fresh bread", "shop front lit and sharp")},
                               "cta": {"visual_direction": "close", "scenario": SCENARIO, "image_prompt": PICTURE.replace("tray of fresh bread", "single loaf")}}}


def brief() -> dict:
    base = sample_brief()
    return {**base, "source_text": SOURCE, "metrics": [{"id": "M1", "value": "20%", "label": "of the flour is wasted", "evidence_excerpt": Q[1]}], "processes": [{"name": "The new routine", "steps": STEPS}]}


class BlueprintVerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        self.profile = resolved_profile(self.root)
        self.work = self.root / "work"
        self.work.mkdir()
        self.skill = skill("blueprint.verification")

    def problems(self, draft: dict, content: dict | None = None) -> list[str]:
        return self.skill.blueprint_problems(draft, content or brief(), json.loads(self.profile.read_text()), sample_treatment())

    def run_stage(self, draft: dict) -> dict:
        files = {"content-brief": brief(), "video-blueprint-draft": draft, "directorial-treatment": sample_treatment()}
        inputs = {"resolved-media-profile": self.profile}
        for name, value in files.items():
            inputs[name] = self.root / f"{name}.json"
            inputs[name].write_text(json.dumps(value), encoding="utf-8")
        return self.skill.handle(request(self.work, inputs), self.work)

    def test_a_blueprint_that_follows_the_arc_passes_and_becomes_the_video_blueprint(self) -> None:
        self.assertEqual([], self.problems(blueprint()))
        result = self.run_stage(blueprint())
        self.assertTrue(result["verdicts"]["blueprint-holds"]["passed"])
        snapshot = load_definitions(DEFINITIONS, "newsletter-video", "editorial-development")
        self.assertEqual([], contract_problems(snapshot.artifacts["video-blueprint"], self.work / "video-blueprint.json"))
        self.assertEqual(blueprint(), json.loads((self.work / "video-blueprint.json").read_text()))

    def test_a_process_of_the_brief_that_no_scene_draws_is_refused_with_its_steps(self) -> None:
        draft = blueprint()
        draft["scenes"][2] = scene(3, Q[2])
        found = self.problems(draft)
        self.assertEqual(1, len(found), found)
        self.assertIn("process-flow", found[0])
        self.assertIn("Count at closing | Order at night | Bake from what is left", found[0])
        with self.assertRaises(AtomSkillError) as caught:
            self.run_stage(draft)
        self.assertIn("Write it again", str(caught.exception))

    def test_the_profile_of_the_factory_asks_every_picture_scene_for_an_anchor_that_its_prompt_shows(self) -> None:
        profile = json.loads(self.profile.read_text())
        self.assertTrue(profile["imagery"].get("require_visual_anchor"), "the editorial profile asks for it")
        draft = blueprint()
        del draft["scenes"][0]["visual_anchor"]
        found = self.problems(draft)
        self.assertTrue(any("scene-1" in item and "visual_anchor" in item for item in found), found)
        draft["scenes"][0]["visual_anchor"] = "a hammer on a steel anvil"
        found = self.problems(draft)
        self.assertTrue(any("scene-1" in item and "does not show" in item for item in found), found)
        profile["imagery"]["require_visual_anchor"] = False  # a profile that does not ask for it gets nothing
        self.assertEqual([], self.skill.blueprint_problems(draft, brief(), profile, sample_treatment()))

    def test_every_picture_needs_a_scenario_and_a_prompt_that_is_a_brief_of_a_photograph(self) -> None:
        self.assertTrue(json.loads(self.profile.read_text())["imagery"].get("require_scenario"), "the editorial profile asks for it")
        draft = blueprint()
        del draft["scenes"][0]["scenario"]
        draft["scenes"][3]["image_prompt"] = "A flour sack 4 on a counter."
        draft["bookend_assets"]["hook"]["scenario"] = "A street."
        found = self.problems(draft)
        self.assertTrue(any("scene-1" in item and "`scenario`" in item for item in found), found)
        self.assertTrue(any("scene-4" in item and "words: write at least 40" in item for item in found), found)
        self.assertTrue(any("bookend_assets.hook" in item and "`scenario`" in item for item in found), found)

    def test_diagram_steps_that_are_not_steps_of_a_process_are_refused(self) -> None:
        draft = blueprint()
        draft["scenes"][2]["diagram_steps"] = ["Count at closing", "Order at night", "Sell the bread"]
        self.assertTrue(any("scene-3" in item and "diagram_steps" in item for item in self.problems(draft)))
        draft["scenes"][2]["diagram_steps"] = ["Order at night", "Bake from what is left"]  # a verbatim subset of one process is fine
        self.assertEqual([], self.problems(draft))

    def test_a_brief_without_a_process_does_not_ask_for_one(self) -> None:
        draft = blueprint()
        draft["scenes"][2] = scene(3, Q[2])
        self.assertEqual([], self.problems(draft, {**brief(), "processes": []}))

    def test_the_figures_of_the_brief_need_a_data_graphic_with_one_of_them(self) -> None:
        draft = blueprint()
        draft["scenes"][1] = scene(2, Q[1], layout="evidence-card")
        found = self.problems(draft)
        self.assertEqual(1, len(found), found)
        self.assertIn("data_graphic", found[0])
        self.assertIn("20%", found[0])

    def test_the_number_and_length_of_the_scenes_are_checked(self) -> None:
        draft = blueprint()
        draft["scenes"][0]["narration"] = "Too short to say anything."
        draft["scenes"][3]["narration"] = " ".join(["word"] * 20)
        found = self.problems(draft)
        self.assertTrue(any("scene-1" in item and "5 words" in item for item in found), found)
        self.assertTrue(any("scene-4" in item and "20 words" in item and "split" in item for item in found), found)
        draft["scenes"] = draft["scenes"][:3]
        self.assertTrue(any("3 scenes" in item for item in self.problems(draft)))

    def test_a_narration_whose_figures_make_the_voice_take_too_long_is_refused_before_the_approval(self) -> None:
        """Thirteen words with "2027" and "40%" lasted 7.8 s on the real voice, and the production stopped after the person approved."""
        draft = blueprint()
        draft["scenes"][1]["narration"] = "By 2027, 40% of enterprises will demote or decommission autonomous agents, Gartner predicts."
        found = self.problems(draft)
        self.assertTrue(any("the voice will take about" in item and "split it into two scenes" in item for item in found), found)

    def test_the_time_the_voice_took_decides_when_it_was_measured(self) -> None:
        """The estimate said 5.4 s for a scene that the voice took 7.2 s to say: when the voice was heard, its seconds are the ones that count."""
        draft = blueprint()
        count = len(draft["scenes"])
        heard = [5.0] * count
        heard[0] = 7.2
        def heard_problems(seconds: list[float]) -> list[str]:
            return self.skill.blueprint_problems(draft, brief(), json.loads(self.profile.read_text()), sample_treatment(), seconds)
        found = heard_problems(heard)
        self.assertTrue(any("the voice takes 7.2 s" in item for item in found), found)
        self.assertFalse(any("the voice takes" in item or "will take about" in item for item in heard_problems([5.0] * count)))

    def test_a_picture_of_something_that_carries_writing_is_refused_before_any_picture_is_drawn(self) -> None:
        """Five attempts in a row failed on "a single signed paper document": the image model writes on it every time."""
        draft = blueprint()
        draft["scenes"][0]["image_prompt"] = "A single signed paper document on a dark table, lamp light, empty space above"
        self.assertTrue(any("carries writing" in item for item in self.problems(draft)))
        draft["scenes"][0]["image_prompt"] = "A tall metal shelf of closed plain archive boxes in a quiet records room, daylight"
        self.assertTrue(any("carries writing" in item for item in self.problems(draft)), "the boxes of an archive get pseudo-text on their labels even when they are closed and plain")
        draft["scenes"][0]["image_prompt"] = "A stack of blank paper on a dark table, lamp light, empty space above"
        self.assertTrue(any("carries writing" in item for item in self.problems(draft)), "a blank sheet reads as a picture that did not load")
        draft["scenes"][0]["image_prompt"] = "A long empty concrete hall with tall skylights and a polished floor, morning light"
        self.assertFalse(any("carries writing" in item for item in self.problems(draft)))

    def test_the_limits_and_the_refused_subjects_are_those_of_the_profile_that_the_production_was_given(self) -> None:
        """What the rules are is data of the profiles, not of Atom: another profile, other rules, and no release."""
        draft = blueprint()
        words = "word " * 18
        draft["scenes"][0]["narration"] = words
        profile = json.loads(self.profile.read_text())
        found = self.skill.blueprint_problems(draft, brief(), profile, sample_treatment())
        self.assertTrue(any("18 words" in item for item in found), found)
        profile["quality_policy"] = {**(profile.get("quality_policy") or {}), "blueprint_maximum_words": 20}
        self.assertFalse(any("18 words" in item for item in self.skill.blueprint_problems(draft, brief(), profile, sample_treatment())))
        draft["scenes"][1]["image_prompt"] = "A tall lighthouse on a cliff, dusk"
        self.assertFalse(any("carries writing" in item for item in self.skill.blueprint_problems(draft, brief(), profile, sample_treatment())))
        profile["imagery"] = {**(profile.get("imagery") or {}), "refuse_subject_patterns": ["lighthouse"]}
        self.assertTrue(any("carries writing" in item for item in self.skill.blueprint_problems(draft, brief(), profile, sample_treatment())))

    def test_evidence_and_bookends_are_checked(self) -> None:
        draft = blueprint()
        draft["scenes"][0]["source_quotes"] = ["The bakery lost half of its flour."]
        del draft["bookend_assets"]["cta"]
        draft["bookend_assets"]["hook"]["image_prompt"] = "A wide street at dawn, different from the picture of scene-1, with a long shop front in sharp focus."
        found = "\n".join(self.problems(draft))
        for word in ("scene-1", "bookend_assets.cta", "bookend_assets.hook", "stand alone"):
            self.assertIn(word, found)

    def test_the_storyboard_check_runs_on_the_draft_and_its_error_is_surfaced(self) -> None:
        draft = blueprint()
        draft["scenes"][0]["on_screen_text"] = "A headline that is far too long for the portrait frame of the video"
        found = "\n".join(self.problems(draft))
        self.assertIn("storyboard check refuses", found)


if __name__ == "__main__":
    unittest.main()
