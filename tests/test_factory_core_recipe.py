"""Recipes: choosing which Lines run, so that a variation needs no optional input."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_core.definitions import LineDefinition, Snapshot, load_definitions
from factory_core.recipe import Recipe, RecipeError, all_choices, infer_choices, load_recipe, plan

ROOT = Path(__file__).resolve().parents[1] / "definitions" / "newsletter-video"
RECIPE = ROOT / "factories" / "newsletter-video" / "recipes" / "newsletter-video.yaml"
BASE = {"newsletter", "brand-profile", "composition-profile", "format-profile", "quality-profile"}


def snapshots() -> dict[str, Snapshot]:
    return {path.stem: load_definitions(ROOT, "newsletter-video", path.stem) for path in sorted((ROOT / "factories" / "newsletter-video" / "lines").glob("*.yaml"))}


def recipe_with(**changes: object) -> Recipe:
    base = load_recipe(RECIPE)
    values = {"id": base.id, "name": base.name, "description": base.description, "always": base.always, "slots": base.slots, "default": base.default}
    values.update(changes)
    return Recipe(**values)  # type: ignore[arg-type]


class RecipeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lines = snapshots()
        cls.recipe = load_recipe(RECIPE)

    def test_a_recipe_names_its_slots_and_their_options(self) -> None:
        self.assertEqual(sorted(self.recipe.slots), ["content", "soundtrack", "voice"])
        self.assertEqual(sorted(self.recipe.slots["voice"]), ["own", "synthesis"])
        self.assertEqual(self.recipe.slots["content"]["skip"], ())
        self.assertEqual(self.recipe.default, {"voice": "synthesis", "soundtrack": "ambient", "content": "skip"})

    def test_a_slot_with_one_option_or_a_default_that_is_not_an_option_is_refused(self) -> None:
        with TemporaryDirectory() as temporary:
            for text, expected in (
                ("id: r\nname: R\ndescription: d\nlines:\n  - a\nslots:\n  s:\n    only:\n      - a\ndefault:\n  s: only\n", "at least two options"),
                ("id: r\nname: R\ndescription: d\nlines:\n  - a\nslots:\n  s:\n    x:\n      - a\n    y:\n      - b\ndefault:\n  s: z\n", "no valid default"),
                ("id: r\nname: R\ndescription: d\nlines:\n  - a\nslots:\n  s:\n    x:\n      - a\n    y:\n      - b\ndefault:\n  s: x\n  other: x\n", "unknown slot"),
                ("id: r\nname: R\nlines:\n  - a\n", "missing 'description'"),
            ):
                path = Path(temporary) / "r.yaml"
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(RecipeError) as raised:
                    load_recipe(path)
                self.assertIn(expected, " ".join(raised.exception.problems))

    def test_the_default_plan_runs_ten_lines_in_an_order_that_gives_each_what_it_receives(self) -> None:
        result = plan(self.recipe, self.lines)
        self.assertEqual(len(result.lines), 10)
        delivered = set(result.externals)
        for name in result.lines:
            self.assertTrue(set(self.lines[name].line.inputs) <= delivered, name)
            delivered |= set(self.lines[name].line.outputs)
        self.assertEqual(set(result.externals), BASE)
        self.assertNotIn("narration-intake", result.lines)

    def test_a_choice_changes_the_lines_and_what_the_operator_must_bring(self) -> None:
        own = plan(self.recipe, self.lines, {"voice": "own"})
        self.assertIn("narration-intake", own.lines)
        self.assertNotIn("narration-synthesis", own.lines)
        self.assertEqual(set(own.externals) - BASE, {"operator-narration"})
        both = plan(self.recipe, self.lines, {"soundtrack": "music", "content": "adapt"})
        self.assertEqual(set(both.externals) - BASE, {"music-audio", "deliverable-request"})

    def test_every_combination_is_a_complete_plan_with_one_deliverer_for_each_artifact(self) -> None:
        count = 0
        for choices in all_choices(self.recipe):
            result = plan(self.recipe, self.lines, choices)
            delivered = [artifact for name in result.lines for artifact in self.lines[name].line.outputs]
            self.assertEqual(len(delivered), len(set(delivered)), choices)
            self.assertIn("video-package", delivered)
            count += 1
        self.assertEqual(count, 12)

    def test_what_the_operator_brings_chooses_the_options(self) -> None:
        self.assertEqual(infer_choices(self.recipe, self.lines, BASE), self.recipe.default)
        self.assertEqual(infer_choices(self.recipe, self.lines, BASE | {"music-audio"})["soundtrack"], "music")
        self.assertEqual(infer_choices(self.recipe, self.lines, BASE | {"operator-narration"})["voice"], "own")
        everything = infer_choices(self.recipe, self.lines, BASE | {"operator-narration", "music-audio", "deliverable-request"})
        self.assertEqual(everything, {"voice": "own", "soundtrack": "music", "content": "adapt"})
        self.assertEqual(infer_choices(self.recipe, self.lines, BASE | {"unrelated-file"}), self.recipe.default)

    def test_an_option_that_needs_two_documents_is_not_chosen_when_only_one_is_provided(self) -> None:
        two = recipe_with(always=self.recipe.always, slots={"extras": {"none": ("narration-synthesis", "soundtrack-silence"), "recorded": ("narration-intake", "soundtrack-music")}}, default={"extras": "none"})
        self.assertEqual(infer_choices(two, self.lines, BASE | {"operator-narration"}), {"extras": "none"})
        self.assertEqual(infer_choices(two, self.lines, BASE | {"music-audio"}), {"extras": "none"})
        self.assertEqual(infer_choices(two, self.lines, BASE | {"operator-narration", "music-audio"}), {"extras": "recorded"})

    def test_something_that_fits_two_options_is_an_ambiguity_and_not_a_guess(self) -> None:
        ambiguous = recipe_with(slots={**self.recipe.slots, "voice": {"synthesis": ("narration-synthesis",), "own": ("narration-intake",), "recorded": ("narration-intake",)}})
        with self.assertRaises(RecipeError) as raised:
            infer_choices(ambiguous, self.lines, BASE | {"operator-narration"})
        self.assertIn("ambiguous", " ".join(raised.exception.problems))

    def test_a_wrong_choice_an_unknown_line_a_repeated_line_and_two_deliverers_are_refused(self) -> None:
        cases = (
            (self.recipe, {"voice": "singing"}, "no option 'singing'"),
            (self.recipe, {"tempo": "fast"}, "unknown slot"),
            (recipe_with(always=self.recipe.always + ("no-such-line",)), None, "unknown Line 'no-such-line'"),
            (recipe_with(always=self.recipe.always + ("profile-resolution",)), None, "listed twice"),
            (recipe_with(always=self.recipe.always + ("narration-synthesis",)), {"voice": "own"}, "is delivered by both"),
        )
        for recipe, choices, expected in cases:
            with self.assertRaises(RecipeError) as raised:
                plan(recipe, self.lines, choices)
            self.assertIn(expected, " ".join(raised.exception.problems))

    def test_two_lines_that_need_each_other_are_reported_as_a_deadlock(self) -> None:
        def line(name: str, needs: str, makes: str) -> Snapshot:
            definition = LineDefinition(name, "1.0.0", (needs,), (makes,), (), {})
            return Snapshot("f", "1.0.0", definition, {}, {}, {}, "0" * 64)

        recipe = Recipe("r", "R", "d", ("a", "b"), {}, {})
        with self.assertRaises(RecipeError) as raised:
            plan(recipe, {"a": line("a", "y", "x"), "b": line("b", "x", "y")})
        self.assertIn("wait for each other", " ".join(raised.exception.problems))

    def test_lines_that_wait_for_each_other_are_reported(self) -> None:
        lonely = recipe_with(always=("master-render", "video-delivery"), slots={}, default={})
        result = plan(lonely, self.lines)
        self.assertEqual(result.lines, ("master-render", "video-delivery"))
        self.assertIn("approved-timeline", result.externals)
        self.assertNotIn("newsletter", result.externals)
        self.assertNotIn("video", result.externals)


if __name__ == "__main__":
    unittest.main()
