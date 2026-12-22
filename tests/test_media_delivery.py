"""The Skills of the Line video-delivery on the real Atom commands, with a composition and a video made for the test."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from atom_skill import AtomSkillError
from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions
from atom_media.scene import compose
from atom_media.storyboard import validate_storyboard
from tests.skills import skill

ROOT = Path(__file__).resolve().parents[1]
DEFINITIONS = ROOT / "definitions" / "newsletter-video"
SOURCE = "A clear claim. A second clear claim. A third clear claim."


def storyboard():
    return validate_storyboard({
        "title": "A short story", "hook": "A clear hook", "narration": "Three supported claims make a short story.", "closing_cta": "Review the evidence",
        "scenes": [{"narration": f"{word} claim.", "source_quotes": [quote], "visual_mode": "typography"} for word, quote in zip(("First", "Second", "Third"), ("A clear claim.", "A second clear claim.", "A third clear claim."))],
    }, SOURCE, 30)


def make_video(path: Path, seconds: float, width: int = 1080, height: int = 1920) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x203040:s={width}x{height}:d={seconds}:r=30", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)


def request(workspace: Path, inputs: dict[str, Path], produced: dict[str, Path] | None = None) -> dict:
    return {"workspace": str(workspace), "inputs": [{"type": name, "path": str(path)} for name, path in inputs.items()], "produced": {k: str(v) for k, v in (produced or {}).items()}}


class DefinitionsTests(unittest.TestCase):
    def test_the_line_loads_and_every_skill_has_an_entrypoint(self) -> None:
        snapshot = load_definitions(DEFINITIONS, "newsletter-video", "video-delivery")
        self.assertEqual(5, len(snapshot.stages))
        for skill in snapshot.skills.values():
            self.assertTrue((skill.directory / "run.py").is_file(), skill.id)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg is needed")
class DeliverySkillsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        self.timeline = self.root / "timeline"
        compose(storyboard(), "hook-story-cta", self.timeline, source_text=SOURCE, style_id="data-newsroom")
        scenes = json.loads((self.timeline / "scene.json").read_text())["scenes"]
        self.video = self.root / "video.mp4"
        make_video(self.video, sum(float(scene["duration_seconds"]) for scene in scenes))
        self.profile = self.root / "profile.json"
        self.profile.write_text(json.dumps({"format_rules": {"canvas": {"width": 1080, "height": 1920}}}), encoding="utf-8")
        self.workspace = self.root / "work"
        self.workspace.mkdir()

    def test_validation_checks_the_format_against_the_profile(self) -> None:
        result = skill("video.validation").handle(request(self.workspace, {"captioned-video": self.video, "resolved-media-profile": self.profile}), self.workspace)
        self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)
        self.profile.write_text(json.dumps({"format_rules": {"canvas": {"width": 720, "height": 1280}}}), encoding="utf-8")
        failed = skill("video.validation").handle(request(self.workspace, {"captioned-video": self.video, "resolved-media-profile": self.profile}), self.workspace)
        self.assertFalse(failed["verdicts"]["format-matches-profile"]["passed"])

    def test_a_review_that_needs_a_person_does_not_pass_the_source_check(self) -> None:
        board = storyboard()
        board["scenes"][0]["narration"] = "In 2099, the claim changed."
        compose(board, "hook-story-cta", self.root / "changed", source_text=SOURCE, style_id="data-newsroom")
        result = skill("video.evaluation").handle(request(self.workspace, {"captioned-video": self.video, "approved-timeline": self.root / "changed", "resolved-media-profile": self.profile}), self.workspace)
        self.assertFalse(result["verdicts"]["source-backed-visuals"]["passed"])

    def test_a_profile_without_a_canvas_does_not_pass_the_format(self) -> None:
        self.profile.write_text("{}", encoding="utf-8")
        result = skill("video.validation").handle(request(self.workspace, {"captioned-video": self.video, "resolved-media-profile": self.profile}), self.workspace)
        self.assertFalse(result["verdicts"]["format-matches-profile"]["passed"])

    def test_the_thumbnail_is_a_png(self) -> None:
        result = skill("thumbnail.capture").handle(request(self.workspace, {"captioned-video": self.video}), self.workspace)
        self.assertTrue(result["verdicts"]["still-exists"]["passed"])
        self.assertEqual(b"\x89PNG", (self.workspace / "thumbnail.png").read_bytes()[:4])

    def test_captions_are_checked_against_the_subtitles_the_stage_produced(self) -> None:
        good = self.root / "good.srt"
        good.write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n", encoding="utf-8")
        result = skill("captions.verification").handle(request(self.workspace, {"video": self.video}, {"subtitles": good}), self.workspace)
        self.assertTrue(result["verdicts"]["captions-timed"]["passed"])
        late = self.root / "late.srt"
        late.write_text("1\n00:10:00,000 --> 00:10:01,000\nHello\n", encoding="utf-8")
        with self.assertRaises(AtomSkillError):
            skill("captions.verification").handle(request(self.workspace, {"video": self.video}, {"subtitles": late}), self.workspace)
        with self.assertRaises(AtomSkillError):
            skill("captions.verification").handle(request(self.workspace, {"video": self.video}), self.workspace)

    def review(self) -> Path:
        result = skill("video.evaluation").handle(request(self.workspace, {"captioned-video": self.video, "approved-timeline": self.timeline, "resolved-media-profile": self.profile}), self.workspace)
        self.assertEqual({"quality-policy-evaluated", "source-backed-visuals", "no-empty-frames", "visual-critique-recorded"}, set(result["verdicts"]))
        return self.workspace / result["outputs"]["review-report"]

    def test_the_review_binds_to_the_video_and_leaves_the_timeline_untouched(self) -> None:
        before = sorted(path.relative_to(self.timeline).as_posix() for path in self.timeline.rglob("*"))
        review = self.review()
        self.assertEqual([], contract_problems(load_definitions(DEFINITIONS, "newsletter-video", "video-finishing").artifacts["review-report"], review))
        self.assertEqual(hashlib.sha256(self.video.read_bytes()).hexdigest(), json.loads((review / "report.json").read_text())["final_video_sha256"])
        self.assertEqual(before, sorted(path.relative_to(self.timeline).as_posix() for path in self.timeline.rglob("*")))

    def test_the_package_holds_the_video_the_subtitles_and_the_evidence(self) -> None:
        review = self.review()
        subtitles = self.root / "subtitles.srt"
        subtitles.write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n", encoding="utf-8")
        reports = {}
        for name in ("validation-report", "audio-report", "motion-report"):
            reports[name] = self.root / f"{name}.json"
            reports[name].write_text("{}", encoding="utf-8")
        inputs = {"approved-video": self.video, "subtitles": subtitles, "review-report": review, **reports}
        package_workspace = self.root / "package-work"
        package_workspace.mkdir()
        result = skill("delivery.packaging").handle(request(package_workspace, inputs), package_workspace)
        package = package_workspace / result["outputs"]["video-package"]
        self.assertTrue(result["verdicts"]["package-complete"]["passed"], result)
        self.assertEqual([], contract_problems(load_definitions(DEFINITIONS, "newsletter-video", "video-delivery").artifacts["video-package"], package))
        self.assertTrue((package / "evidence" / "motion-report.json").is_file())
        other = self.root / "other.mp4"
        make_video(other, 3)
        with self.assertRaises(AtomSkillError):
            skill("delivery.packaging").handle(request(package_workspace, {**inputs, "approved-video": other}), package_workspace)


if __name__ == "__main__":
    unittest.main()
