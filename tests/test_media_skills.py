import copy
import unittest
from pathlib import Path

from media_effects import COMPONENTS, MediaEffectsError, apply_config, apply_recipe, normalize_effects
from media_scene import _render_html


class MediaSkillsTest(unittest.TestCase):
    def setUp(self):
        self.project = {
            "schema_version": "atom.media-scene/v1",
            "pattern": "hook-story-cta",
            "title": "CPU skills check",
            "target_duration_seconds": 30,
            "theme": {},
            "scenes": [
                {"id": "scene-1", "kind": "content", "duration_seconds": 30, "headline": "Review the source", "image": "data:image/png;base64,AA==", "source_quotes": ["Exact source quote."], "effects": []},
            ],
        }

    def test_ten_new_components_validate(self):
        effects = [
            {"type": "lower-third", "label": "Editor", "detail": "News desk"},
            {"type": "quote-card", "quote": "Exact source quote."},
            {"type": "kinetic-captions", "cues": [{"start_seconds": 0, "end_seconds": 2, "text": "Caption text."}]},
            {"type": "number-counter", "value": 42, "suffix": "%", "label": "Less time"},
            {"type": "bar-chart", "title": "By quarter", "items": [{"label": "Q1", "value": 10}, {"label": "Q2", "value": 8}]},
            {"type": "line-chart", "title": "Trend", "points": [{"label": "Jan", "value": 10}, {"label": "Feb", "value": 8}]},
            {"type": "flow-diagram", "steps": ["Read", "Review", "Publish"]},
            {"type": "section-label", "text": "INSIGHT 01"},
            {"type": "image-treatment", "style": "cinematic"},
            {"type": "scene-transition", "mode": "wipe"},
        ]
        self.assertEqual(len(normalize_effects(effects)), 10)
        self.assertEqual(len(COMPONENTS), 15)

    def test_quote_card_must_match_an_exact_scene_source(self):
        with self.assertRaisesRegex(MediaEffectsError, "exact source quote"):
            apply_config(copy.deepcopy(self.project), {"schema_version": "atom.media-effects/v1", "scenes": {"scene-1": [{"type": "quote-card", "quote": "Unsourced sentence."}]}}, Path("."))

    def test_caption_timing_must_fit_scene(self):
        with self.assertRaisesRegex(MediaEffectsError, "within the scene duration"):
            apply_config(copy.deepcopy(self.project), {"schema_version": "atom.media-effects/v1", "scenes": {"scene-1": [{"type": "kinetic-captions", "cues": [{"start_seconds": 0, "end_seconds": 31, "text": "Too long."}]}]}}, Path("."))

    def test_panel_effects_cannot_overlap(self):
        with self.assertRaisesRegex(MediaEffectsError, "one main content panel"):
            apply_config(copy.deepcopy(self.project), {"schema_version": "atom.media-effects/v1", "scenes": {"scene-1": [{"type": "quote-card", "quote": "Exact source quote."}, {"type": "flow-diagram", "steps": ["Read", "Review"]}]}}, Path("."))

    def test_metric_card_cannot_overlap_a_chart_or_quote_panel(self):
        for second in (
            {"type": "line-chart", "title": "Trend", "points": [{"label": "Jan", "value": 1}, {"label": "Feb", "value": 2}]},
            {"type": "quote-card", "quote": "Exact source quote."},
        ):
            with self.subTest(effect=second["type"]):
                config = {"schema_version": "atom.media-effects/v1", "scenes": {"scene-1": [{"type": "number-counter", "value": 42, "label": "Change"}, second]}}
                with self.assertRaisesRegex(MediaEffectsError, "one main content panel"):
                    apply_config(copy.deepcopy(self.project), config, Path("."))

    def test_image_treatment_needs_an_image(self):
        project = copy.deepcopy(self.project)
        project["scenes"][0]["image"] = None
        with self.assertRaisesRegex(MediaEffectsError, "needs an image"):
            apply_config(project, {"schema_version": "atom.media-effects/v1", "scenes": {"scene-1": [{"type": "image-treatment", "style": "mono"}]}}, Path("."))

    def test_premium_recipe_adds_source_quotes_and_transitions(self):
        source_only = copy.deepcopy(self.project)
        source_only["scenes"][0]["image"] = None
        project = apply_recipe(source_only, "premium-newsletter")
        effects = project["scenes"][0]["effects"]
        types = {effect["type"] for effect in effects}
        self.assertTrue({"quote-card", "section-label", "scene-transition", "kinetic-type"}.issubset(types))
        quote = next(effect for effect in effects if effect["type"] == "quote-card")
        self.assertEqual(quote["quote"], "Exact source quote.")

    def test_premium_recipe_keeps_supplied_image_visible(self):
        effects = apply_recipe(copy.deepcopy(self.project), "premium-newsletter")["scenes"][0]["effects"]
        self.assertNotIn("quote-card", {effect["type"] for effect in effects})

    def test_premium_recipe_preserves_existing_metric_without_overlapping_quote(self):
        project = copy.deepcopy(self.project)
        project["scenes"][0]["effects"] = [{"type": "stat-callout", "value": "42%", "label": "Growth"}]
        effects = apply_recipe(project, "premium-newsletter")["scenes"][0]["effects"]
        types = {effect["type"] for effect in effects}
        self.assertIn("stat-callout", types)
        self.assertNotIn("quote-card", types)

    def test_renderer_template_contains_component_data_and_draw_paths(self):
        project = copy.deepcopy(self.project)
        project["scenes"][0]["effects"] = normalize_effects([
            {"type": "lower-third", "label": "Editor"},
            {"type": "quote-card", "quote": "Exact source quote."},
            {"type": "kinetic-captions", "cues": [{"start_seconds": 0, "end_seconds": 2, "text": "Caption."}]},
            {"type": "number-counter", "value": 42, "label": "Less time"},
            {"type": "bar-chart", "title": "By quarter", "items": [{"label": "Q1", "value": 10}, {"label": "Q2", "value": 8}]},
            {"type": "line-chart", "title": "Trend", "points": [{"label": "Jan", "value": 10}, {"label": "Feb", "value": 8}]},
            {"type": "flow-diagram", "steps": ["Read", "Review"]},
            {"type": "section-label", "text": "INSIGHT"},
            {"type": "image-treatment", "style": "mono"},
            {"type": "scene-transition", "mode": "wipe"},
        ])
        html = _render_html(project)
        for effect in ("lower-third", "quote-card", "kinetic-captions", "number-counter", "bar-chart", "line-chart", "flow-diagram", "section-label", "image-treatment", "scene-transition"):
            self.assertIn(effect, html)
        self.assertIn("Exact source quote.", html)
        self.assertIn("MIN_FONT_SIZE=32", html)
        self.assertIn("TYPE_SCALE=Object.freeze", html)
        self.assertIn("fitText(points[i].label", html)


if __name__ == "__main__":
    unittest.main()
