import unittest
import json
import tempfile
from pathlib import Path

from media_render import RenderError, _timeline_filter, render


class MediaRenderTimelineTest(unittest.TestCase):
    def test_normalizes_each_scene_to_its_storyboard_duration(self):
        scenes = [{"id": "intro", "duration_seconds": 4}, {"id": "outro", "duration_seconds": 2}]
        marks = [
            {"scene_id": "intro", "index": 0, "elapsed_seconds": 0.1},
            {"scene_id": "outro", "index": 1, "elapsed_seconds": 5},
        ]
        filter_graph = _timeline_filter(scenes, marks, 6)
        self.assertIn("trim=start=0.000000:end=5.000000,setpts=(PTS-STARTPTS)*0.800000000,scale=1080:1920", filter_graph)
        self.assertIn("trim=start=5.000000:end=6.000000,setpts=(PTS-STARTPTS)*2.000000000,scale=1080:1920", filter_graph)
        self.assertIn("concat=n=2", filter_graph)
        self.assertIn("fps=30", filter_graph)

    def test_profile_transition_blends_complete_scenes_and_preserves_duration(self):
        scenes = [
            {"id": "intro", "duration_seconds": 4},
            {"id": "outro", "duration_seconds": 2, "effects": [{"type": "scene-transition", "mode": "dissolve", "duration_seconds": 0.4}]},
        ]
        marks = [
            {"scene_id": "intro", "index": 0, "elapsed_seconds": 0},
            {"scene_id": "outro", "index": 1, "elapsed_seconds": 4},
        ]
        graph = _timeline_filter(scenes, marks, 6)
        self.assertIn("tpad=stop_mode=clone:stop_duration=0.400000", graph)
        self.assertIn("xfade=transition=fade:duration=0.400000:offset=4.000000", graph)

    def test_rejects_unsupported_transition(self):
        scenes = [{"id": "a", "duration_seconds": 4}, {"id": "b", "duration_seconds": 2, "effects": [{"type": "scene-transition", "mode": "glitch"}]}]
        marks = [{"scene_id": "a", "index": 0, "elapsed_seconds": 0}, {"scene_id": "b", "index": 1, "elapsed_seconds": 4}]
        with self.assertRaisesRegex(RenderError, "Unsupported transition"):
            _timeline_filter(scenes, marks, 6)

    def test_rejects_missing_or_out_of_order_scene_marks(self):
        scenes = [{"id": "intro", "duration_seconds": 4}, {"id": "outro", "duration_seconds": 2}]
        with self.assertRaisesRegex(RenderError, "missing scene timing"):
            _timeline_filter(scenes, [], 6)
        marks = [
            {"scene_id": "outro", "index": 0, "elapsed_seconds": 0.1},
            {"scene_id": "intro", "index": 1, "elapsed_seconds": 5},
        ]
        with self.assertRaisesRegex(RenderError, "do not match"):
            _timeline_filter(scenes, marks, 6)

    def test_rejects_invalid_recording_duration(self):
        with self.assertRaisesRegex(RenderError, "invalid timeline"):
            _timeline_filter([{"id": "intro", "duration_seconds": 30}], [{"scene_id": "intro", "index": 0, "elapsed_seconds": 0}], 0)

    def test_renderer_refuses_a_premium_project_that_fails_quality(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary) / "project"
            bundle.mkdir()
            scenes = [{"id": "hook", "duration_seconds": 30, "layout": "evidence-card", "effects": []}]
            (bundle / "scene.json").write_text(json.dumps({
                "schema_version": "atom.media-scene/v1", "canvas": {"width": 1080, "height": 1920}, "fps": 30,
                "target_duration_seconds": 30, "style_profile": {"style_id": "cinematic-premium-v2"}, "scenes": scenes,
            }))
            (bundle / "storyboard.json").write_text(json.dumps({"scenes": []}))
            (bundle / "asset-plan.json").write_text(json.dumps({"assets": []}))
            (bundle / "manifest.json").write_text(json.dumps({}))
            (bundle / "index.html").write_text("<!doctype html>")
            with self.assertRaisesRegex(RenderError, "Premium quality failed"):
                render(bundle, bundle / "output.mp4")


if __name__ == "__main__":
    unittest.main()
