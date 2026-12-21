import unittest

import json

from atom_media.storyboard import StoryboardError, build_prompt, parse_response, source_quote_catalog, validate_storyboard


class StoryboardImagePathTest(unittest.TestCase):
    def make_storyboard(self, image_path=None):
        source = "A clear claim. A second clear claim. A third clear claim."
        return source, {
            "title": "A short story",
            "hook": "A clear hook",
            "narration": "Three supported claims make a short story.",
            "closing_cta": "Review the evidence",
            "scenes": [
                {"narration": "First claim.", "source_quotes": ["A clear claim."], "image_path": image_path},
                {"narration": "Second claim.", "source_quotes": ["A second clear claim."], "image_path": None},
                {"narration": "Third claim.", "source_quotes": ["A third clear claim."], "image_path": None},
            ],
        }

    def test_null_image_paths_remain_empty(self):
        source, storyboard = self.make_storyboard()
        normalized = validate_storyboard(storyboard, source, 30)
        self.assertIsNone(normalized["scenes"][0]["image_path"])
        self.assertIsNone(normalized["scenes"][1]["image_path"])
        self.assertEqual(normalized["visual_style"], "editorial")

    def test_what_the_director_meant_the_picture_to_show_is_kept(self):
        source, storyboard = self.make_storyboard()
        storyboard["scenes"][0].update({"scenario": " A chalk line half scuffed away on a factory floor. ", "visual_anchor": "a chalk line"})
        normalized = validate_storyboard(storyboard, source, 30)
        self.assertEqual("A chalk line half scuffed away on a factory floor.", normalized["scenes"][0]["scenario"])
        self.assertEqual("a chalk line", normalized["scenes"][0]["visual_anchor"])
        self.assertNotIn("scenario", normalized["scenes"][1])

    def test_relative_image_path_is_preserved(self):
        source, storyboard = self.make_storyboard(" assets/hero.png ")
        normalized = validate_storyboard(storyboard, source, 30)
        self.assertEqual(normalized["scenes"][0]["image_path"], "assets/hero.png")

    def test_non_string_image_path_is_rejected(self):
        source, storyboard = self.make_storyboard(123)
        with self.assertRaisesRegex(StoryboardError, "relative path or null"):
            validate_storyboard(storyboard, source, 30)

    def test_portrait_screen_copy_is_short_and_rejected_when_it_exceeds_profile_limits(self):
        source, storyboard = self.make_storyboard()
        storyboard["scenes"][0]["on_screen_text"] = "Soil sensors cut irrigation use"
        normalized = validate_storyboard(storyboard, source, 30, screen_text_policy={"max_characters": 56, "max_words": 9})
        self.assertEqual(normalized["scenes"][0]["on_screen_text"], "Soil sensors cut irrigation use")
        storyboard["scenes"][0]["on_screen_text"] = "A six-month vineyard trial used soil sensors to schedule irrigation based on root-zone moisture"
        with self.assertRaisesRegex(StoryboardError, "portrait format limit"):
            validate_storyboard(storyboard, source, 30, screen_text_policy={"max_characters": 56, "max_words": 9})

    def test_storyboard_prompt_distinguishes_overlay_copy_from_narration(self):
        prompt = build_prompt("A clear source claim.", 35, "LinkedIn professionals", "clear", None,
                              screen_text_policy={"max_characters": 52, "max_words": 8})
        self.assertIn("at most 52 characters and 8 words", prompt)
        self.assertIn("supporting clauses in narration", prompt)

    def test_storyboard_prompt_uses_exact_source_excerpt_ids(self):
        source = "# Vineyard trial\n\nThe pilot recorded 18% less water. The yield was unchanged."
        prompt = build_prompt(source, 35, "LinkedIn professionals", "clear", None)
        self.assertIn('"source_quote_ids":["Q001"]', prompt)
        self.assertIn('"id": "Q002", "text": "The pilot recorded 18% less water."', prompt)
        self.assertIn("Never write or paraphrase evidence yourself", prompt)

    def test_source_quote_catalog_splits_markdown_title_and_source_sentences(self):
        source = "# Vineyard trial\n\nThe pilot recorded 18% less water. The yield was unchanged.\n\nThe team changed its schedule."
        self.assertEqual(source_quote_catalog(source), [
            {"id": "Q001", "text": "Vineyard trial"},
            {"id": "Q002", "text": "The pilot recorded 18% less water."},
            {"id": "Q003", "text": "The yield was unchanged."},
            {"id": "Q004", "text": "The team changed its schedule."},
        ])

    def test_storyboard_resolves_quote_ids_to_exact_immutable_source_text(self):
        source, storyboard = self.make_storyboard()
        storyboard["scenes"][0].pop("source_quotes")
        storyboard["scenes"][0]["source_quote_ids"] = ["Q001"]
        normalized = validate_storyboard(storyboard, source, 30)
        self.assertEqual(normalized["scenes"][0]["source_quotes"], ["A clear claim."])
        self.assertNotIn("source_quote_ids", normalized["scenes"][0])
        storyboard["scenes"][0]["source_quote_ids"] = ["Q999"]
        with self.assertRaisesRegex(StoryboardError, "unknown source_quote_ids"):
            validate_storyboard(storyboard, source, 30)

    def test_verified_claim_aliases_resolve_to_exact_excerpts_and_are_recorded(self):
        source, storyboard = self.make_storyboard()
        storyboard["scenes"][0].pop("source_quotes")
        storyboard["scenes"][0]["source_quote_ids"] = ["C1"]
        normalized = validate_storyboard(storyboard, source, 30, source_quote_aliases={"C1": "Q001"})
        self.assertEqual(normalized["scenes"][0]["source_quotes"], ["A clear claim."])
        self.assertEqual(normalized["quality_notes"]["normalizations"][0], {
            "scene": 1, "type": "verified_claim_id_to_source_excerpt", "from": "C1", "to": "Q001",
        })

    def test_premium_storyboard_recovers_known_layout_visual_mode_swaps(self):
        source, storyboard = self.make_storyboard()
        for scene in storyboard["scenes"]:
            scene.update({"layout": "hero-image", "asset_required": True, "visual_mode": "generated_image",
                          "image_prompt": "Editorial vineyard photograph, no text."})
        storyboard["scenes"][0]["visual_mode"] = "hero-image"
        storyboard["scenes"][1]["layout"] = "typography"
        normalized = validate_storyboard(storyboard, source, 30, style_id="cinematic-premium-v2")
        self.assertEqual(normalized["scenes"][0]["visual_mode"], "generated_image")
        self.assertEqual(normalized["scenes"][1]["layout"], "split-editorial")
        self.assertEqual(len(normalized["quality_notes"]["normalizations"]), 2)

    def test_premium_prompt_keeps_visual_mode_separate_from_layout_and_requires_three_photos(self):
        prompt = build_prompt("A clear source claim.", 35, "LinkedIn professionals", "clear", None,
                              style_id="cinematic-premium-v2")
        self.assertIn("never put a layout value in \"visual_mode\"", prompt)
        self.assertIn("mark at least three scenes", prompt)

    def test_the_fallback_prompt_of_a_bookend_never_mentions_another_picture(self):
        """"different from this story image: <prompt>" made the image model draw both pictures one over the other, in three productions in a row."""
        source, storyboard = self.make_storyboard()
        for scene in storyboard["scenes"]:
            scene.update({"layout": "split-editorial", "asset_required": True, "visual_mode": "generated_image", "image_prompt": "A tall stack of paper notes on a wooden desk."})
        normalized = validate_storyboard(storyboard, source, 30, style_id="cinematic-premium-v2")
        for key in ("hook", "cta"):
            prompt = normalized["bookend_assets"][key]["image_prompt"]
            self.assertNotIn("stack of paper notes", prompt)
            self.assertNotIn("different", prompt.lower())
            self.assertIn("one continuous picture", prompt)

    def test_the_bookend_pictures_that_the_director_wrote_are_used(self):
        source, storyboard = self.make_storyboard()
        for scene in storyboard["scenes"]:
            scene.update({"layout": "split-editorial", "asset_required": True, "visual_mode": "generated_image", "image_prompt": "A tall stack of paper notes on a wooden desk."})
        storyboard["bookend_assets"] = {"hook": {"visual_direction": "wide", "image_prompt": "A wide empty workshop at dawn."}, "cta": {"visual_direction": "close", "image_prompt": "One tool on a clean bench."}}
        normalized = validate_storyboard(storyboard, source, 30, style_id="cinematic-premium-v2")
        self.assertEqual("A wide empty workshop at dawn.", normalized["bookend_assets"]["hook"]["image_prompt"])
        self.assertEqual("One tool on a clean bench.", normalized["bookend_assets"]["cta"]["image_prompt"])

    def test_scene_visual_modes_are_explicit_and_image_prompt_is_required(self):
        source, storyboard = self.make_storyboard()
        storyboard["scenes"][0].update({"visual_mode": "generated_image", "image_prompt": "Photorealistic still, one subject, natural light, no text."})
        normalized = validate_storyboard(storyboard, source, 30)
        self.assertEqual(normalized["scenes"][0]["visual_mode"], "generated_image")
        self.assertTrue(normalized["scenes"][0]["visual_direction"])
        storyboard["scenes"][1]["visual_mode"] = "generated_image"
        with self.assertRaisesRegex(StoryboardError, "requires an image_prompt"):
            validate_storyboard(storyboard, source, 30)

    def test_generated_image_prompt_falls_back_to_nonempty_visual_direction(self):
        source, storyboard = self.make_storyboard()
        storyboard["scenes"][0].update({"visual_mode": "generated_image", "visual_direction": "A worker checks a soil sensor between vineyard rows"})
        normalized = validate_storyboard(storyboard, source, 30)
        self.assertIn("A worker checks a soil sensor", normalized["scenes"][0]["image_prompt"])
        self.assertIn("No text", normalized["scenes"][0]["image_prompt"])

    def test_data_graphic_infers_its_single_metric_from_an_exact_quote(self):
        source, storyboard = self.make_storyboard()
        storyboard["scenes"][0].update({
            "visual_mode": "data_graphic",
            "on_screen_text": "18% less water use",
            "source_quotes": ["The pilot recorded 18% less water use."],
        })
        normalized = validate_storyboard(storyboard, source + " The pilot recorded 18% less water use.", 30)
        self.assertEqual("18%", normalized["scenes"][0]["metric"]["value"])

    def test_non_diagram_visual_discards_irrelevant_diagram_steps(self):
        source, storyboard = self.make_storyboard()
        storyboard["scenes"][0].update({
            "visual_mode": "data_graphic",
            "on_screen_text": "18% less water use",
            "source_quotes": ["The pilot recorded 18% less water use."],
            "diagram_steps": ["The pilot recorded 18% less water use."],
        })
        normalized = validate_storyboard(storyboard, source + " The pilot recorded 18% less water use.", 30)
        self.assertEqual(normalized["scenes"][0]["diagram_steps"], [])

    def test_typographic_hyphens_are_normalized_back_to_exact_source_quote(self):
        source = "The report found a six-month trend. A second clear claim. A third clear claim."
        storyboard = {
            "title": "A short story", "hook": "A clear hook", "narration": "Three claims.", "closing_cta": "Review the evidence",
            "scenes": [
                {"narration": "A six-month trend.", "source_quotes": ["The report found a six‑month trend."], "visual_mode": "typography"},
                {"narration": "Second claim.", "source_quotes": ["A second clear claim."], "visual_mode": "typography"},
                {"narration": "Third claim.", "source_quotes": ["A third clear claim."], "visual_mode": "typography"},
            ],
        }
        normalized = validate_storyboard(storyboard, source, 30)
        self.assertEqual(normalized["scenes"][0]["source_quotes"], ["The report found a six-month trend."])

    def test_quotation_marks_around_an_exact_excerpt_are_treated_as_wrappers(self):
        source, storyboard = self.make_storyboard()
        storyboard["scenes"][0]["source_quotes"] = ['"A clear claim."']
        normalized = validate_storyboard(storyboard, source, 30)
        self.assertEqual(normalized["scenes"][0]["source_quotes"], ["A clear claim."])

    def test_parser_selects_last_complete_storyboard_from_model_think_output(self):
        first = {"title": "Old", "hook": "Old", "narration": "Old", "closing_cta": "Old", "scenes": []}
        final = {"title": "Final", "hook": "Final", "narration": "Final", "closing_cta": "Final", "scenes": []}
        response = json.dumps(first) + "</think>" + json.dumps(final)
        self.assertEqual(parse_response(response)["title"], "Final")

    def test_parser_repairs_trailing_comma_without_changing_strings(self):
        response = '{"title":"A,}","hook":"Hook","narration":"Story","closing_cta":"Review","scenes":[],}'
        parsed = parse_response(response)
        self.assertEqual(parsed["title"], "A,}")

    def test_premium_storyboard_requires_layout_and_asset_requirement(self):
        source, storyboard = self.make_storyboard()
        with self.assertRaisesRegex(StoryboardError, "layout"):
            validate_storyboard(storyboard, source, 30, style_id="cinematic-premium-v2")

    def test_premium_storyboard_requires_a_prompt_for_a_required_asset(self):
        source, storyboard = self.make_storyboard()
        for index, scene in enumerate(storyboard["scenes"]):
            scene.update({"layout": "hero-image" if index == 0 else "split-editorial", "asset_required": True, "visual_mode": "generated_image"})
        with self.assertRaisesRegex(StoryboardError, "image_prompt"):
            validate_storyboard(storyboard, source, 30, style_id="cinematic-premium-v2")

    def test_premium_storyboard_preserves_layout_and_asset_requirement(self):
        source, storyboard = self.make_storyboard()
        layouts = ("hero-image", "split-editorial", "evidence-card")
        for index, scene in enumerate(storyboard["scenes"]):
            scene.update({
                "layout": layouts[index],
                "asset_required": True,
                "visual_mode": "generated_image",
                "image_prompt": "Portrait editorial still, one subject, natural light, no text or logo.",
            })
        normalized = validate_storyboard(storyboard, source, 30, style_id="cinematic-premium-v2")
        self.assertEqual(normalized["scenes"][0]["layout"], "hero-image")
        self.assertTrue(normalized["scenes"][0]["asset_required"])

    def test_premium_image_can_use_process_flow_composition(self):
        source, storyboard = self.make_storyboard()
        for index, scene in enumerate(storyboard["scenes"]):
            scene.update({"layout": "hero-image" if index == 0 else "split-editorial", "asset_required": True,
                          "visual_mode": "generated_image", "image_prompt": "Portrait vineyard photograph, no text."})
        scene = storyboard["scenes"][1]
        scene["layout"] = "process-flow"
        scene["diagram_steps"] = ["A clear claim.", "A second clear claim."]
        normalized = validate_storyboard(storyboard, source, 30, style_id="cinematic-premium-v2")
        self.assertEqual(normalized["scenes"][1]["diagram_steps"], scene["diagram_steps"])


if __name__ == "__main__":
    unittest.main()
