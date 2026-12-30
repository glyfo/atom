"""The design rules of the Media Factory model, checked on its definitions."""

from __future__ import annotations

from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from factory_core import yamlsubset
from factory_core.definitions import DefinitionError, Snapshot, load_definitions
from factory_core.recipe import load_recipe

ROOT = Path(__file__).resolve().parents[1] / "definitions" / "newsletter-video"
FACTORY = ROOT / "factories" / "newsletter-video"
EXTERNAL = {"newsletter", "brand-profile", "composition-profile", "format-profile", "quality-profile", "operator-narration", "music-audio", "deliverable-request"}
MOST_STAGES_IN_A_LINE = 7


def lines(root: Path = ROOT) -> dict[str, Snapshot]:
    return {path.stem: load_definitions(root, "newsletter-video", path.stem) for path in sorted((root / "factories" / "newsletter-video" / "lines").glob("*.yaml"))}


class MediaModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lines = lines()
        cls.stages = {stage_id: stage for snapshot in cls.lines.values() for stage_id, stage in snapshot.stages.items()}

    def test_every_line_loads_with_the_rules_of_core(self) -> None:
        self.assertEqual(sorted(self.lines), ["asset-production", "card-design", "card-render", "card-story", "content-adaptation", "editorial-development", "master-render", "narration-intake", "narration-synthesis", "newsletter-intake", "profile-resolution", "scene-assembly", "soundtrack-ambient", "soundtrack-music", "soundtrack-silence", "video-composition", "video-delivery", "video-finishing"])

    def test_no_line_is_long_and_the_stages_are_not_listed_twice(self) -> None:
        for name, snapshot in self.lines.items():
            self.assertLessEqual(len(snapshot.line.stages), MOST_STAGES_IN_A_LINE, name)
        listed = [stage for snapshot in self.lines.values() for stage in snapshot.line.stages]
        self.assertEqual(len(listed), len(set(listed)))

    def test_an_artifact_has_one_producer_unless_the_recipe_offers_the_producers_as_alternatives(self) -> None:
        producers: dict[str, list[tuple[str, str]]] = {}
        for name, snapshot in self.lines.items():
            for stage in snapshot.stages.values():
                for artifact in stage.outputs:
                    producers.setdefault(artifact, []).append((name, stage.id))
        recipe = load_recipe(FACTORY / "recipes" / "newsletter-video.yaml")
        offered = [set(lines) for options in recipe.slots.values() for lines in options.values()]
        for artifact, made_by in producers.items():
            lines_that_make = {line for line, _stage in made_by}
            self.assertEqual(len(lines_that_make), len(made_by), f"two Stages of one Line produce '{artifact}'")
            if len(made_by) > 1:
                alternatives = [{line for line in option if line in lines_that_make} for option in recipe.slots[next(slot for slot, options in recipe.slots.items() if any(lines_that_make & set(lines) for lines in options.values()))].values()]
                self.assertEqual(set().union(*alternatives), lines_that_make, f"'{artifact}' has producers that the recipe does not offer as alternatives")
                self.assertTrue(all(len(option) == 1 for option in alternatives))
        self.assertTrue(offered)

    def test_what_a_person_approves_has_the_contract_of_what_the_decision_carries(self) -> None:
        for stage in self.stages.values():
            if stage.executor == "human":
                snapshot = next(snap for snap in self.lines.values() if stage.id in snap.stages)
                before, after = snapshot.artifacts[stage.inputs[0]], snapshot.artifacts[stage.outputs[0]]
                self.assertEqual((before.format, before.required_fields), (after.format, after.required_fields), stage.id)

    def test_an_agent_is_given_every_artifact_that_the_instructions_of_its_skills_tell_it_to_read(self) -> None:
        import re

        artifacts = {path.parent.name for path in (ROOT / "artifacts").glob("*/artifact.yaml")}
        for snapshot in self.lines.values():
            for stage in snapshot.stages.values():
                if stage.executor != "agent":
                    continue
                for name in stage.skills:
                    mentioned = {item for item in re.findall(r"`([a-z][a-z-]+)`", snapshot.skills[name].instructions) if item in artifacts}
                    self.assertLessEqual(mentioned, set(stage.inputs) | set(stage.outputs), f"{stage.id} runs {name}, which names an Artifact that the Stage does not give the agent")

    def test_a_skill_id_means_one_thing_in_every_set_of_definitions(self) -> None:
        ids: dict[str, list[str]] = {}
        for root in sorted(ROOT.parent.iterdir()):
            for path in (root / "skills").glob("*/*/skill.yaml"):
                ids.setdefault(path.parent.name, []).append(root.name)
        self.assertEqual({}, {skill: roots for skill, roots in ids.items() if len(roots) > 1}, "the same id in two sets of definitions is two capabilities with one name")

    def test_no_executable_skill_is_a_placeholder(self) -> None:
        placeholders = {path.parent.name for path in (ROOT / "skills" / "media").glob("*/run.py") if "Placeholder" in path.read_text(encoding="utf-8")}
        self.assertEqual(set(), placeholders)

    def test_what_a_line_receives_is_either_external_or_delivered_by_another_line(self) -> None:
        delivered = {artifact for snapshot in self.lines.values() for artifact in snapshot.line.outputs}
        for name, snapshot in self.lines.items():
            for artifact in snapshot.line.inputs:
                self.assertTrue(artifact in EXTERNAL or artifact in delivered, f"{name} receives '{artifact}' from nobody")
                self.assertNotIn(artifact, snapshot.line.outputs)

    def test_a_skill_is_a_capability_and_never_has_the_id_of_a_stage(self) -> None:
        skills = {name for snapshot in self.lines.values() for name in snapshot.skills}
        self.assertEqual(skills & set(self.stages), set())
        self.assertGreaterEqual(len(skills), 25)

    def test_skills_are_shared_and_a_stage_may_use_several(self) -> None:
        uses: dict[str, list[str]] = {}
        for stage in self.stages.values():
            for skill in stage.skills:
                uses.setdefault(skill, []).append(stage.id)
        self.assertEqual({"content.adapt", "treatment.design"}, set(uses["brand.composition"]))
        self.assertEqual({skill for skill, stages in uses.items() if len(stages) > 1}, {"brand.composition"}, "a Skill that two Stages use does the same thing for both")
        self.assertGreaterEqual(len(self.stages["motion.design"].skills), 9)
        self.assertTrue(all(any(skill in stage.skills for stage in self.stages.values()) for snapshot in self.lines.values() for skill in snapshot.skills))

    def test_every_decision_of_a_person_is_a_human_stage_with_one_input_one_output_and_no_skill(self) -> None:
        humans = sorted(stage.id for stage in self.stages.values() if stage.executor == "human")
        self.assertEqual(humans, ["assets.approve", "cards.approve", "cards.review", "scenes.approve", "storyboard.approve", "timeline.approve", "treatment.approve", "video.approve"])
        for stage_id in humans:
            stage = self.stages[stage_id]
            self.assertEqual((len(stage.inputs), len(stage.outputs), stage.skills), (1, 1, ()))
            self.assertTrue(stage.outputs[0].startswith("approved-"))

    def test_checks_are_part_of_the_stage_that_produces_the_result(self) -> None:
        self.assertIn("motion.evaluation", self.stages["video.render"].skills)
        self.assertIn("mix.evaluation", self.stages["audio.mix"].skills)
        self.assertIn("captions.verification", self.stages["subtitles.generate"].skills)
        self.assertIn("composition.evaluation", self.stages["motion.design"].skills)
        for retired in ("motion.evaluate", "audio.evaluate", "captions.verify", "scene.preview", "sequence.preview", "release.approve"):
            self.assertNotIn(retired, self.stages)

    def test_independent_stages_are_free_to_run_together(self) -> None:
        delivery, finishing = self.lines["video-delivery"], self.lines["video-finishing"]
        # The stages of delivery do not wait for each other: the finished video and its review come from the Line before.
        produced_here = {artifact for stage in delivery.stages.values() for artifact in stage.outputs}
        for stage_id in ["subtitles.generate", "thumbnail.generate", "video.validate", "video.approve"]:
            self.assertEqual(set(delivery.stages[stage_id].inputs) & produced_here, set(), stage_id)
        self.assertEqual({"captioned-video", "finishing-report"}, set(finishing.stages["video.finish"].outputs))
        self.assertTrue({"captioned-video", "finishing-report"} <= set(finishing.stages["video.review"].inputs))  # nothing is reviewed before it is finished and measured
        editorial = self.lines["editorial-development"].stages
        narration = self.lines["narration-synthesis"].stages["narration.produce"]
        self.assertEqual(set(narration.inputs) & set(editorial["storyboard.plan"].outputs), set())

    def test_every_name_is_short_and_every_stage_says_what_it_checks(self) -> None:
        for stage in self.stages.values():
            self.assertLessEqual(len(str(stage.raw["name"])), 80)
            self.assertTrue(stage.acceptance, stage.id)

    def test_a_handover_that_is_removed_from_one_side_only_is_found(self) -> None:
        with TemporaryDirectory() as temporary:
            copy = Path(temporary) / "media"
            shutil.copytree(ROOT, copy)
            stage = copy / "factories/newsletter-video/stages/video.render.yaml"
            stage.write_text(stage.read_text(encoding="utf-8").replace("  - approved-timeline\n", "", 1), encoding="utf-8")
            with self.assertRaises(DefinitionError) as raised:
                load_definitions(copy, "newsletter-video", "master-render")
            self.assertTrue(any("approved-timeline" in problem and "not consumed" in problem for problem in raised.exception.problems), raised.exception.problems)
        with TemporaryDirectory() as temporary:
            copy = Path(temporary) / "media"
            shutil.copytree(ROOT, copy)
            line = copy / "factories/newsletter-video/lines/master-render.yaml"
            line.write_text(line.read_text(encoding="utf-8").replace("  - approved-timeline\n", "", 1), encoding="utf-8")
            with self.assertRaises(DefinitionError) as raised:
                load_definitions(copy, "newsletter-video", "master-render")
            self.assertTrue(any("approved-timeline" in problem and "no provider" in problem for problem in raised.exception.problems), raised.exception.problems)


if __name__ == "__main__":
    unittest.main()
