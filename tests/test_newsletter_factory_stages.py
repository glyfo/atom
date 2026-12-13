import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from atom_media.hyperframes import HyperFramesRenderError, build_hyperframes_project
from atom_media.newsletter_stages import build_scene_components, build_scene_plan


class NewsletterFactorySceneComponentsTest(unittest.TestCase):
    def _project(self, root: Path) -> Path:
        project = root / "project"
        project.mkdir()
        plan = {
            "schema": "atom.scene-plan/v1",
            "scenes": [{"scene_id": "hook", "duration_seconds": 5, "design_blocks": [{"layer": "layout", "id": "hero-image"}]}],
        }
        (project / "scene-plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (project / "scene.json").write_text(json.dumps({
            "target_duration_seconds": 30,
            "scenes": [{"id": "hook", "duration_seconds": 5, "headline": "A source-backed opening", "layout": "hero-image"}],
        }), encoding="utf-8")
        (project / "storyboard.json").write_text(json.dumps({"scenes": [{"id": "hook", "kind": "hook", "narration": "A source-backed opening."}]}), encoding="utf-8")
        (project / "manifest.json").write_text(json.dumps({"style": {"id": "premium"}}), encoding="utf-8")
        (project / "asset-plan.json").write_text(json.dumps({"assets": [], "review_status": "approved_by_operator"}), encoding="utf-8")
        (project / "source.md").write_text("A source.", encoding="utf-8")
        (project / "content-brief.json").write_text(json.dumps({"claims": []}), encoding="utf-8")
        return project

    def test_scene_plan_is_derived_from_directorial_progression_and_claims(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = self._project(Path(temporary))
            source = "The vineyard reduced water use by 18 percent with the same yield. Soil sensors changed irrigation timing. Sensor-triggered irrigation cycles replaced a weekly schedule."
            (project / "source.md").write_text(source, encoding="utf-8")
            (project / "content-brief.json").write_text(json.dumps({
                "source_sha256": hashlib.sha256(source.encode()).hexdigest(), "claims": [
                    {"id": "water-saving", "text": "Water use fell by 18 percent.", "evidence_excerpt": "reduced water use by 18 percent"},
                    {"id": "same-yield", "text": "Yield remained unchanged.", "evidence_excerpt": "same yield"},
                    {"id": "sensor-cycles", "text": "Sensors trigger irrigation cycles.", "evidence_excerpt": "sensor-triggered irrigation cycles"},
                ],
            }), encoding="utf-8")
            (project / "storyboard.json").write_text(json.dumps({
                "narration": "The vineyard reduced water use by 18 percent while keeping the same yield. Soil sensors changed irrigation timing. Sensor-triggered cycles replaced a fixed weekly schedule. The result is a more responsive way to manage water. What could better sensing change in your operation?",
                "hook": "Reduced water use by 18 percent",
                "closing_cta": "What could better sensing change?",
                "scenes": [
                    {"id": "scene-1", "narration": "Water use fell by 18 percent.", "on_screen_text": "18% less water", "source_quotes": ["reduced water use by 18 percent"], "layout": "split-editorial", "asset_required": True, "visual_mode": "generated_image", "visual_direction": "Sensor at the edge of a vineyard row.", "image_prompt": "Editorial vineyard photography, soil sensor in foreground, natural golden light."},
                    {"id": "scene-2", "narration": "Yield remained unchanged.", "on_screen_text": "Same yield", "source_quotes": ["same yield"], "layout": "metric-highlight", "asset_required": True, "visual_mode": "generated_image", "visual_direction": "Ripe grape clusters in a healthy vineyard.", "image_prompt": "Editorial vineyard photography, grape clusters, late afternoon light."},
                    {"id": "scene-3", "narration": "Sensor-triggered irrigation cycles replaced a fixed weekly schedule.", "on_screen_text": "Cycles follow soil conditions", "source_quotes": ["sensor-triggered irrigation cycles"], "layout": "editorial-copy", "asset_required": True, "visual_mode": "generated_image", "visual_direction": "Field team checking soil moisture equipment.", "image_prompt": "Editorial documentary photography of a field worker inspecting a soil sensor."},
                ],
            }), encoding="utf-8")
            (project / "scene.json").write_text(json.dumps({
                "fps": 30, "canvas": {"width": 1080, "height": 1920},
                "scenes": [
                    {"id": "hook", "duration_seconds": 4, "headline": "Reduced water use by 18 percent", "layout": "hero-image", "design_blocks": []},
                    {"id": "scene-1", "duration_seconds": 7, "headline": "Sensors guide irrigation", "layout": "hero-image", "design_blocks": []},
                    {"id": "scene-2", "duration_seconds": 7, "headline": "18% less water", "layout": "split-editorial", "design_blocks": []},
                    {"id": "scene-3", "duration_seconds": 7, "headline": "Cycles follow soil conditions", "layout": "editorial-copy", "design_blocks": []},
                    {"id": "cta", "duration_seconds": 10, "headline": "Learn how sensor timing saves water without hurting yield", "layout": "closing-frame", "design_blocks": []},
                ],
            }), encoding="utf-8")
            (project / "video-blueprint.json").write_text(json.dumps({"narrative": {"thesis": "Measured water savings"}}), encoding="utf-8")
            (project / "directorial-treatment.json").write_text(json.dumps({
                "thesis": "Measured water savings", "opening_promise": "Reduced water use by 18 percent", "conclusion": "What could better sensing change?",
                "narrative_progression": [
                    {"beat_id": "hook", "role": "opening"}, {"beat_id": "scene-1", "role": "evidence"},
                    {"beat_id": "scene-2", "role": "explanation"}, {"beat_id": "scene-3", "role": "implication"},
                    {"beat_id": "cta", "role": "conclusion"},
                ],
                "visual_motifs": ["water-line"],
            }), encoding="utf-8")
            (project / "render-style.json").write_text(json.dumps({
                "style_id": "brand-editorial", "palette": {"background": "#102820"}, "fonts": {"display": "Inter"},
                "type_scale": {"title": 76, "hook": 104, "body": 44, "label": 32, "numeric": 80},
                "safe_area": {"left": 72, "right": 72, "top": 128, "bottom": 224},
                "screen_text": {"max_characters": 56, "max_words": 9, "max_lines": 4},
                "quality_policy": {"minimum_approved_image_scenes": 3, "minimum_distinct_layouts": 4, "maximum_layout_repetitions": 2, "maximum_typography_scenes": 2, "required_hook_layout": "hero-image", "required_closing_layout": "closing-frame"},
                "narration": {"pace_wpm": 145}, "editorial_system": {
                    "narrative_roles": ["opening", "evidence", "explanation", "implication", "conclusion"],
                    "typography": {"max_headline_lines": 3},
                },
            }), encoding="utf-8")
            (project / "manifest.json").write_text(json.dumps({"style": {"id": "brand-editorial", "version": 1}}), encoding="utf-8")
            result = build_scene_plan(project, target_duration_seconds=35)
            plan = json.loads(Path(result["output"]).read_text())
            self.assertEqual(plan["scenes"][1]["source_refs"], ["water-saving"])
            self.assertEqual(plan["scenes"][0]["directorial_role"], "opening")
            self.assertEqual(plan["scenes"][1]["visual_motifs"], ["water-line"])
            self.assertEqual(plan["preflight"]["result"], "passed")
            self.assertEqual(plan["scenes"][1]["layout"], "split-editorial")
            self.assertEqual(plan["scenes"][2]["layout"], "evidence-card")
            self.assertTrue(plan["layout_normalizations"])
            self.assertEqual(json.loads((project / "storyboard.json").read_text())["visual_style"], "brand-editorial")
            cta = next(scene for scene in plan["scenes"] if scene["scene_id"] == "cta")
            self.assertEqual(cta["on_screen_text"], "Learn how sensor timing saves water")
            self.assertEqual(plan["headline_normalizations"][0]["reason"], "format text limits")

    def test_builds_hashed_scene_component_from_timeline(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = self._project(Path(temporary))
            result = build_scene_components(project)
            self.assertEqual(result["components"], 1)
            manifest_path = project / "scene-components/manifest.json"
            manifest = json.loads(manifest_path.read_text())
            component_path = project / "scene-components" / manifest["components"][0]["path"] / "component.json"
            component = json.loads(component_path.read_text())
            self.assertEqual(component["render_scene"]["headline"], "A source-backed opening")
            unsigned = {key: value for key, value in component.items() if key != "sha256"}
            digest = hashlib.sha256(json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            self.assertEqual(component["sha256"], digest)

    def test_scene_assembly_keeps_unverified_rights_visible_without_fabricating_clearance(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = self._project(Path(temporary))
            (project / "asset-plan.json").write_text(json.dumps({
                "blueprint": "video-blueprint.json", "review_status": "approved_by_operator",
                "assets": [{"scene_id": "hook", "path": "assets/generated/hook.png", "rights_review_status": "not_reviewed", "rights": {"status": "model-terms-not-verified"}}],
            }), encoding="utf-8")
            build_scene_components(project)
            manifest = json.loads((project / "scene-components/manifest.json").read_text())
            self.assertEqual("pending_rights_review", manifest["publication_clearance"])
            self.assertEqual(["hook"], manifest["rights_review_pending_scenes"])

    def test_hyperframes_renderer_rejects_tampered_component(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = self._project(Path(temporary))
            (project / "scene.json").write_text(json.dumps({
                "schema_version": "atom.media-scene/v1", "canvas": {"width": 1080, "height": 1920},
                "fps": 30, "target_duration_seconds": 30, "scenes": [
                    {"id": "hook", "layout": "hero-image", "headline": "A source-backed opening", "duration_seconds": 5},
                    {"id": "middle", "layout": "hero-image", "headline": "Middle", "duration_seconds": 20},
                    {"id": "cta", "layout": "closing-frame", "headline": "Close", "duration_seconds": 5},
                ], "assets": [], "theme": {},
            }), encoding="utf-8")
            plan = json.loads((project / "scene-plan.json").read_text())
            plan["scenes"] = [{"scene_id": item["id"], "duration_seconds": item["duration_seconds"], "design_blocks": []} for item in json.loads((project / "scene.json").read_text())["scenes"]]
            (project / "scene-plan.json").write_text(json.dumps(plan), encoding="utf-8")
            (project / "storyboard.json").write_text(json.dumps({"scenes": []}), encoding="utf-8")
            (project / "asset-plan.json").write_text(json.dumps({"approved_assets": [], "assets": [], "review_status": "approved_by_operator"}), encoding="utf-8")
            build_scene_components(project)
            manifest = json.loads((project / "scene-components/manifest.json").read_text())
            component_path = project / "scene-components" / manifest["components"][0]["path"] / "component.json"
            component = json.loads(component_path.read_text())
            component["render_scene"]["headline"] = "Tampered"
            component_path.write_text(json.dumps(component), encoding="utf-8")
            with patch("atom_media.hyperframes.require_premium_quality"):
                with self.assertRaisesRegex(HyperFramesRenderError, "hash is invalid"):
                    build_hyperframes_project(project)


if __name__ == "__main__":
    unittest.main()
