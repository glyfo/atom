"""The composed project of a video, its components and a still of every scene, made locally."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from atom_skill import AtomSkillError

from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions

from tests.media_support import DEFINITIONS, Pipeline, request
from tests.skills import skill
from atom_media import render as rendering
from atom_media.project import bring_project


class SceneAssemblyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._directory = TemporaryDirectory()
        cls.pipeline = Pipeline(Path(cls._directory.name)).up_to_assets()
        cls.built = cls.pipeline.run(skill("scene.composition").handle, "components", {name: cls.pipeline.files[name] for name in ("approved-asset-set", "scene-plan", "video-blueprint", "resolved-media-profile")})

    @classmethod
    def tearDownClass(cls) -> None:
        cls._directory.cleanup()

    def test_the_project_is_composed_with_a_component_for_every_planned_scene(self) -> None:
        self.assertTrue(all(item["passed"] for item in self.built["verdicts"].values()), self.built)
        folder = self.pipeline.files["scene-components"]
        self.assertEqual([], contract_problems(load_definitions(DEFINITIONS, "newsletter-video", "scene-assembly").artifacts["scene-components"], folder))
        self.assertEqual(5, len(json.loads((folder / "scene-components" / "manifest.json").read_text())["components"]))

    def test_the_scenes_keep_the_time_that_the_plan_gave_them_when_the_voice_timed_it(self) -> None:
        """The voice moved the hook to 2.7 s in the plan, and the scene component refused it: the project was composed again with the estimate."""
        plan_path = self.pipeline.files["scene-plan"]
        plan = json.loads(plan_path.read_text())
        moved = json.loads(json.dumps(plan))
        moved["scenes"][0]["duration_seconds"] -= 1.0
        moved["scenes"][1]["duration_seconds"] += 1.0
        moved["scenes"][1]["start_seconds"] -= 1.0
        changed = self.pipeline.root / "scene-plan-moved.json"
        changed.write_text(json.dumps(moved))
        files = {name: self.pipeline.files[name] for name in ("approved-asset-set", "video-blueprint", "resolved-media-profile")}
        files["scene-plan"] = changed
        result = self.pipeline.run(skill("scene.composition").handle, "components-moved", files)
        self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)

    def test_the_sizes_of_the_scenes_and_the_call_to_action_reach_the_project_that_is_rendered(self) -> None:
        """The profile said them and the renderer never saw them: the project keeps only the parts of the style that it names."""
        folder = self.pipeline.files["scene-components"]
        project = json.loads((folder / "project" / "scene.json").read_text()) if (folder / "project" / "scene.json").is_file() else json.loads((folder / "scene.json").read_text())
        style = project["style_profile"]
        self.assertEqual(340, style["layout"]["metric"]["figure_px"])
        self.assertIn("call_to_action", style)

    def test_a_still_of_every_scene_is_made_from_a_local_render(self) -> None:
        work = self.pipeline.root / "previews"
        work.mkdir()
        result = skill("scene.previewing").handle(request(work, {"resolved-media-profile": self.pipeline.files["resolved-media-profile"]}, {"scene-components": self.pipeline.files["scene-components"]}), work)
        self.assertTrue(result["verdicts"]["every-scene-built"]["passed"], result)
        folder = work / "previews"
        self.assertEqual([], contract_problems(load_definitions(DEFINITIONS, "newsletter-video", "scene-assembly").artifacts["scene-previews"], folder))
        self.assertEqual(5, len(list(folder.glob("scene-*.png"))))
        self.assertTrue((self.pipeline.files["scene-components"] / "manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()


class PremiumWithImagesTests(unittest.TestCase):
    """A premium project with generated images: the opening and the closing borrow an image of the story when the storyboard has none for them."""

    def test_a_project_with_generated_images_and_the_premium_policy_composes_and_gets_its_components(self) -> None:
        import copy
        from PIL import Image

        from tests.media_support import profile_inputs, resolved_profile, sample_blueprint, sample_brief, sample_treatment

        def fake_image(prompt: str, path: Path, width: int, height: int, steps: int) -> dict:
            shade = __import__("hashlib").sha256(prompt.encode()).digest()
            Image.new("RGB", (width, height), (shade[0], shade[1], shade[2])).save(path)
            return {"profile": "fake-model"}

        with TemporaryDirectory() as directory:
            root = Path(directory)
            pipeline = Pipeline(root)
            profile_dir = root / "premium-profile"
            work = root / "profile-work"
            work.mkdir()

            skill("profile.resolution").handle(request(work, profile_inputs(profile_dir, quality="premium")), work)
            pipeline.files["resolved-media-profile"] = work / "resolved-media-profile.json"
            blueprint = copy.deepcopy(sample_blueprint())
            # The premium policy allows a scene 7 s at most: the 27 s between the hook and the closing are four scenes, not three.
            fourth = copy.deepcopy(blueprint["scenes"][2])
            fourth["id"] = "scene-4"
            blueprint["scenes"].append(fourth)
            blueprint["narrative"]["beats"].append(fourth["narration"])
            subjects = ("a soil sensor in a vine row", "a drip line between two vine rows", "a weathered gate at the end of a vine row", "a stone wall at the edge of a vineyard")
            for scene, layout, subject in zip(blueprint["scenes"], ("split-editorial", "evidence-card", "split-editorial", "evidence-card"), subjects):
                scene.update({"visual_mode": "generated_image", "visual_direction": subject, "image_prompt": f"{subject}, morning light, open space at the top", "asset_required": True, "layout": layout})
            pipeline.store("content-brief", sample_brief())
            pipeline.store("video-blueprint", blueprint)
            treatment = sample_treatment()
            treatment["narrative_progression"].insert(-1, {"beat_id": "scene-4", "role": "implication"})
            pipeline.store("approved-treatment", treatment)
            pipeline.run(skill("scene.planning").handle, "plan", {name: pipeline.files[name] for name in ("content-brief", "resolved-media-profile", "video-blueprint", "approved-treatment")})
            pipeline.files["approved-storyboard"] = pipeline.files["storyboard"]
            pipeline.run(skill("image.generation").handle, "assets", {name: pipeline.files[name] for name in ("approved-storyboard", "scene-plan", "resolved-media-profile")}, generate=fake_image)
            pipeline.files["approved-asset-set"] = pipeline.files["asset-set"]
            result = pipeline.run(skill("scene.composition").handle, "components", {name: pipeline.files[name] for name in ("approved-asset-set", "scene-plan", "video-blueprint", "resolved-media-profile")})
            self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)


class SceneLengthTests(unittest.TestCase):
    def test_a_scene_longer_than_the_premium_policy_allows_is_refused_before_any_picture_is_drawn(self) -> None:
        """A real video held one picture for 9.4 s. The premium policy allows 7 s a scene, and says to split the narration."""
        from tests.media_support import profile_inputs, sample_blueprint, sample_brief, sample_treatment

        with TemporaryDirectory() as directory:
            root = Path(directory)
            pipeline = Pipeline(root)
            work = root / "profile-work"
            work.mkdir()
            skill("profile.resolution").handle(request(work, profile_inputs(root / "premium-profile", quality="premium")), work)
            pipeline.files["resolved-media-profile"] = work / "resolved-media-profile.json"
            pipeline.store("content-brief", sample_brief())
            pipeline.store("video-blueprint", sample_blueprint())  # three scenes of 8.3 s
            pipeline.store("approved-treatment", sample_treatment())
            with self.assertRaises(AtomSkillError) as raised:
                pipeline.run(skill("scene.planning").handle, "plan", {name: pipeline.files[name] for name in ("content-brief", "resolved-media-profile", "video-blueprint", "approved-treatment")})
            self.assertIn("split its narration into two scenes", str(raised.exception))


class RenderRoutingTests(unittest.TestCase):
    def test_a_project_with_a_webgl_scene_is_rendered_on_the_gpu_and_any_other_here(self) -> None:
        import json
        from unittest import mock

        with TemporaryDirectory() as directory:
            project = Path(directory)
            self.assertFalse(rendering.needs_gpu(project))
            (project / "scene-plan.json").write_text(json.dumps({"scenes": [{"render_requirements": {"webgl": False}}]}), encoding="utf-8")
            self.assertFalse(rendering.needs_gpu(project))
            (project / "scene-plan.json").write_text(json.dumps({"scenes": [{"render_requirements": {"webgl": False}}, {"render_requirements": {"webgl": True}}]}), encoding="utf-8")
            self.assertTrue(rendering.needs_gpu(project))
            with mock.patch("atom_capabilities.atom_server.remote_hyperframes_render") as remote, mock.patch("atom_media.hyperframes.build_hyperframes_project", return_value=project), mock.patch.object(rendering, "render") as local:
                rendering.render_project(project, project / "out.mp4", "draft")
            remote.assert_called_once()
            self.assertEqual(("remote.gpu",), remote.call_args.args[2:3])
            self.assertEqual("draft", remote.call_args.kwargs["quality"])
            local.assert_not_called()


class StaleBuildTests(unittest.TestCase):
    def test_the_folder_that_an_earlier_render_built_is_gone_when_the_renderer_is_called(self) -> None:
        from unittest import mock

        with TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "hyperframes-project" / "assets").mkdir(parents=True)
            (project / "hyperframes-project" / "assets" / "old.png").write_bytes(b"x")
            seen = []
            with mock.patch.object(rendering, "render", side_effect=lambda *args, **kwargs: seen.append((project / "hyperframes-project").exists())):
                rendering.render_project(project, project / "out.mp4", "draft")
        self.assertEqual([False], seen)

