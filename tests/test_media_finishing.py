"""The finishing of a video in its composition: short captions, the variants of the profile and a layer that builds for each of them."""

from __future__ import annotations

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from atom_media import finishing
from atom_media.hyperframes import HYPERFRAMES_DIR

ROOT = Path(__file__).resolve().parents[1]
DESIGN = finishing.design_of(ROOT / "definitions" / "newsletter-video")
PROFILE = json.loads((ROOT / "media_profiles" / "compositions" / "editorial.json").read_text(encoding="utf-8"))


def words(text: str, start: float = 0.0) -> list[dict]:
    return [{"word": word, "start": start + index * 0.4, "end": start + index * 0.4 + 0.35} for index, word in enumerate(text.split())]


class CaptionPagesTest(unittest.TestCase):
    def test_pages_are_short_end_with_their_sentence_and_not_on_a_hanging_word(self) -> None:
        rules = PROFILE["captions"]
        pages = finishing.caption_pages(words("Your AI aces the demo, then forgets the rule of yesterday at work. MIT found only a few reach production."), [], rules, 28)
        texts = [" ".join(word["word"] for word in page["words"]) for page in pages]
        self.assertTrue(all(len(text) <= 44 for text in texts), texts)
        self.assertTrue(any(text.endswith("work.") for text in texts), texts)
        self.assertFalse(any(text.split()[-1].lower() in ("the", "of", "a") for text in texts), texts)
        self.assertEqual(sorted(page["start"] for page in pages), [page["start"] for page in pages])
        self.assertTrue(all(first["end"] <= second["start"] for first, second in zip(pages, pages[1:])))


    def test_a_long_sentence_is_cut_after_a_comma_and_before_the_word_that_opens_a_phrase(self) -> None:
        pages = finishing.caption_pages(words("The AI rereads everything before each answer, and the old mistakes stay inside."), [], PROFILE["captions"], 28)
        texts = [" ".join(word["word"] for word in page["words"]) for page in pages]
        self.assertIn("before each answer,", texts)


class CaptionsSeenTest(unittest.TestCase):
    def test_a_dark_word_on_the_accent_is_lettering_and_an_empty_band_is_not(self) -> None:
        def frame(*boxes: tuple[int, int, int, int, int]) -> bytes:
            pixels = bytearray([20]) * (270 * 480)
            for left, top, right, bottom, value in boxes:
                for row in range(top, bottom):
                    pixels[row * 270 + left:row * 270 + right] = bytes([value]) * (right - left)
            return bytes(pixels)

        top = finishing.caption_burn.top_of_band() // 4
        pill = frame((110, top + 4, 160, top + 22, 150), (118, top + 9, 124, top + 17, 25), (130, top + 9, 136, top + 17, 25), (142, top + 9, 148, top + 17, 25))
        page = [{"start": 0.0, "end": 1.0}]
        for drawn, expected in ((pill, 1), (frame(), 0)):
            with patch.object(finishing.caption_burn, "_frame_gray", return_value=drawn):
                self.assertEqual((1, expected), finishing.captions_seen(Path("v.mp4"), page))

    def test_no_page_is_left_with_one_word_of_a_sentence(self) -> None:
        pages = finishing.caption_pages(words("As its pile of notes grows and grows it only gets much worse."), [], PROFILE["captions"], 28)
        self.assertTrue(all(len(page["words"]) > 1 for page in pages), pages)


class VariantsTest(unittest.TestCase):
    def test_every_variant_of_the_profile_builds_its_composition(self) -> None:
        config = finishing.settings(PROFILE["layout"])
        self.assertIn(config["default"], config["variants"])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            timeline = root / "timeline"
            timeline.mkdir()
            (timeline / "source.md").write_text("# The real title\n\ntext\n", encoding="utf-8")
            (timeline / "scene.json").write_text(json.dumps({"title": "fallback", "target_duration_seconds": 30, "style_profile": {"layout": PROFILE["layout"], "call_to_action": {"label": "Read </script>", "detail": "Link in the first comment"}},
                                                              "scenes": [{"id": "a", "layout": "closing-frame", "headline": "See how", "duration_seconds": 30, "effects": []}]}), encoding="utf-8")

            def built(bundle: Path) -> Path:
                project = bundle / "hyperframes-project"
                project.mkdir()
                (project / "index.html").write_text("<html><head><style></style></head><body></body></html>", encoding="utf-8")
                return project

            for name in config["variants"]:
                with patch.object(finishing, "build_hyperframes_project", side_effect=built):
                    project, data = finishing.build(timeline, words("See how in the first comment."), root / "work", name, DESIGN, rules=PROFILE["captions"])
                page = (project / "index.html").read_text(encoding="utf-8")
                self.assertEqual("The real title", data["title"])
                self.assertEqual(config["variants"][name], data["variant"])
                self.assertIn('<script src="atom-finish.js"></script>', page)
                self.assertNotIn("Read </script>", page)  # a text of the brand cannot close the script
                self.assertTrue((project / "atom-finish.js").is_file())
            with self.assertRaises(finishing.FinishingError):
                finishing.build(timeline, [], root / "work", "no-such-variant", DESIGN, rules={})

BROWSER = shutil.which("node") and all((HYPERFRAMES_DIR / "node_modules" / name).is_dir() for name in ("puppeteer", "gsap"))


class MeasureTest(unittest.TestCase):
    """The measures that reject a finished video: what a design of the Factory gets wrong is found before anybody sees it."""

    def measured(self, extra_css: str, root: Path) -> dict:
        design = root / "design"
        shutil.copytree(DESIGN, design)
        with (design / "style.css").open("a", encoding="utf-8") as handle:
            handle.write(extra_css)
        timeline = root / "timeline"
        timeline.mkdir()
        (timeline / "scene.json").write_text(json.dumps({"canvas": {"width": 1080, "height": 1920}, "fps": 30, "target_duration_seconds": 30, "title": "t", "style_profile": {"layout": PROFILE["layout"]},
                                                          "scenes": [{"id": "a", "layout": "process-flow", "headline": "Three steps to follow", "diagram_steps": ["Read it", "Check it", "Send it"], "duration_seconds": 30, "effects": []}]}), encoding="utf-8")
        (timeline / "storyboard.json").write_text(json.dumps({"scenes": []}), encoding="utf-8")
        (timeline / "asset-plan.json").write_text(json.dumps({"approved_assets": []}), encoding="utf-8")
        with patch("atom_media.hyperframes.require_premium_quality"):
            project, data = finishing.build(timeline, words("Three steps and each one is checked before the next one starts."), root / "work", "signature", design, rules=PROFILE["captions"], config=PROFILE["layout"]["finishing"])
        return finishing.measure(project, data, 1320, 28)

    @unittest.skipUnless(BROWSER, "needs node, puppeteer and gsap of hyperframes")
    def test_the_design_of_the_factory_is_clean_and_a_broken_one_is_found(self) -> None:
        for css, broken in (("", False), (".flow .row{margin-top:-90px!important}.flow .card small{font-size:14px!important}.flow{top:1000px!important}", True)):
            with tempfile.TemporaryDirectory() as temporary:
                scene = self.measured(css, Path(temporary))["scenes"][0]
            for name in ("overlaps", "outside", "small_text"):
                self.assertEqual(broken, bool(scene[name]), (name, scene))

class PlanTest(unittest.TestCase):
    """What the planner may change: a look that the profile offers, and a headline shortened with its own words."""

    def applied(self, plan: dict, root: Path):  # type: ignore[no-untyped-def]
        spec = importlib.util.spec_from_file_location("video_finishing", ROOT / "definitions" / "newsletter-video" / "skills" / "media" / "video.finishing" / "run.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        source = root / "timeline"
        source.mkdir()
        (source / "scene.json").write_text(json.dumps({"scenes": [{"id": "scene-1", "headline": "The demo rarely becomes daily work"}]}), encoding="utf-8")
        target, config, name, wrong = module.apply_plan(source, plan, PROFILE["layout"]["finishing"], root / "w")
        return json.loads((target / "scene.json").read_text(encoding="utf-8"))["scenes"][0]["headline"], config["variants"][name], wrong

    def test_a_headline_is_only_shortened_and_the_look_is_one_of_the_catalog(self) -> None:
        for plan, headline, look, problems in (
            ({"variant": "signature", "scenes": [{"id": "scene-1", "headline": "Demo rarely becomes work"}], "transition": "push"}, "Demo rarely becomes work", "push", 0),
            ({"scenes": [{"id": "scene-1", "headline": "Demos always fail"}]}, "The demo rarely becomes daily work", "blur", 1),
            ({"variant": "neon", "transition": "explode", "scenes": [{"id": "scene-9", "headline": "x"}]}, "The demo rarely becomes daily work", "blur", 3),
        ):
            with tempfile.TemporaryDirectory() as temporary:
                found, chosen, wrong = self.applied(plan, Path(temporary))
            self.assertEqual((headline, look, problems), (found, chosen["transition"], len(wrong)), (plan, wrong))


class RepairLoopTest(unittest.TestCase):
    def test_a_rejected_video_is_planned_again_and_the_planner_is_told_why(self) -> None:
        from factory_adapters.produce import Workbench
        from factory_core.coordinator import Executors
        from factory_core.ports import CriterionVerdict, SkillResult
        from tests.test_factory_core_production import Rig

        with tempfile.TemporaryDirectory() as temporary:
            rig = Rig(Path(temporary))
            told: list[str] = []
            finishes: list[str] = []

            def executors(snapshot, artifacts, gate, notes_for=None):  # type: ignore[no-untyped-def]
                made = rig.executors_for(snapshot)
                stand_in = made.logic
                original = stand_in.execute

                def execute(request, instructions=None, allowed_skills=None):  # type: ignore[no-untyped-def]
                    if request.stage_id == "finishing.plan":
                        told.append(notes_for(request) if notes_for else "")
                    result = original(request, instructions, allowed_skills)
                    if request.stage_id == "video.finish":
                        finishes.append(request.run_id)
                        if len(finishes) == 1:
                            verdicts = [CriterionVerdict(item.criterion_id, item.criterion_id != "nothing-overlaps", "scene-2: a headline covers a card") for item in result.verdicts]
                            return SkillResult(result.outputs, verdicts)
                    return result

                stand_in.execute = execute  # type: ignore[method-assign]
                return Executors(logic=stand_in, agent=stand_in, human=gate)

            bench = Workbench(Path(temporary) / "productions", "p1", executors)
            state = bench.produce("newsletter-video", "newsletter-video", rig.inputs(), {})
            for _ in range(12):
                if state["status"] != "waiting":
                    break
                state = bench.decide(True, "editor", "ok", state["decisions_wanted"][0]["stage"])
        self.assertEqual("done", state["status"], state)
        self.assertEqual(2, len(finishes))
        self.assertNotEqual(finishes[0], finishes[1])  # the Line was made again as a new Run
        self.assertEqual("", told[0])
        self.assertIn("a headline covers a card", told[1])


if __name__ == "__main__":
    unittest.main()
