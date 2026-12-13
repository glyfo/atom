"""A slice of the Media delivery phase on the runtime core, with the real Atom Skills and a small generated video."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from factory_core.artifacts import FileArtifactStore
from factory_core.coordinator import Coordinator, Executors
from factory_core.definitions import load_definitions
from factory_core.executors.command import CommandSkillExecutor, commands_from_definitions
from factory_core.gates import FileHumanGate
from factory_core.records import RecordStore
from factory_core.trace import build_trace, minimum_problems

from tests.test_factory_core_scenarios import FakeClock

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "media_slice"


def make_video(path: Path, width: int = 1080, height: int = 1920) -> None:
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x203040:s={width}x{height}:d=2:r=30", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path),
    ], check=True)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg is needed")
class MediaSliceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        self.snapshot = load_definitions(FIXTURE, "media-slice", "finish-video")
        self.records = RecordStore(self.root / "records")
        self.artifacts = FileArtifactStore(self.root / "store")
        self.gate = FileHumanGate(self.root / "gates")
        logic = CommandSkillExecutor(commands_from_definitions(self.snapshot), self.artifacts, timeout_seconds=300, environment={"PYTHONPATH": str(ROOT)})
        self.coordinator = Coordinator(self.snapshot, self.records, self.artifacts, Executors(logic=logic, human=self.gate), FakeClock(), self.root / "work")
        self.inputs = self.make_inputs()

    def make_inputs(self, width: int = 1080, height: int = 1920) -> dict[str, Path]:
        inputs = self.root / f"inputs-{width}x{height}"
        (inputs / "review").mkdir(parents=True)
        make_video(inputs / "video.mp4", width, height)
        (inputs / "subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n", encoding="utf-8")
        digest = hashlib.sha256((inputs / "video.mp4").read_bytes()).hexdigest()
        (inputs / "review" / "report.json").write_text(json.dumps({"result": "passed", "final_video_sampled": str(inputs / "video.mp4"), "final_video_sha256": digest}), encoding="utf-8")
        return {"video": inputs / "video.mp4", "subtitles": inputs / "subtitles.srt", "review-evidence": inputs / "review"}

    def approve(self, run_id: str) -> None:
        video = self.artifacts.get(run_id, self.records.latest_run(run_id)["inputs"][0] if False else next(
            item for item in self.records.latest_run(run_id)["inputs"] if item.startswith("video-")))
        self.gate.record(run_id, "video.approve", video, True, "editor", "approved")

    def test_the_delivery_phase_runs_on_the_core_with_the_real_skills(self) -> None:
        run_id = self.coordinator.start(self.inputs, run_id="run-1")
        waiting = self.coordinator.advance(run_id)
        self.assertEqual(waiting["wait_reason"], "video.approve")
        self.approve(run_id)
        run = self.coordinator.advance(run_id)
        self.assertEqual(run["status"], "done")
        package = self.artifacts.get(run_id, self.records.attempts(run_id, "deliverables.package")[0]["outputs"][0])
        self.assertEqual({path.name for path in self.artifacts.resolve(package).iterdir()} >= {"video.mp4", "subtitles.srt", "manifest.json"}, True)
        report = json.loads(self.artifacts.resolve(self.artifacts.get(run_id, self.records.attempts(run_id, "video.validate")[0]["outputs"][0])).read_text(encoding="utf-8"))
        self.assertEqual((report["width"], report["height"], report["full_decode"]), (1080, 1920, True))

    def test_a_video_with_the_wrong_format_is_rejected_by_the_criterion_and_nothing_downstream_runs(self) -> None:
        self.inputs = self.make_inputs(640, 360)
        run_id = self.coordinator.start(self.inputs, run_id="run-1")
        self.assertEqual(self.coordinator.advance(run_id)["status"], "failed")
        attempt = self.records.attempts(run_id, "video.validate")[0]
        self.assertEqual(attempt["outcome"], "rejected")
        self.assertIn("vertical-format", attempt["executors"][-1]["reason"])
        self.assertEqual(self.records.stage_history(run_id, "deliverables.package"), [])

    def test_the_trace_of_the_slice_meets_the_minimum_and_links_the_video_to_every_stage_that_used_it(self) -> None:
        run_id = self.coordinator.start(self.inputs, run_id="run-1")
        self.coordinator.advance(run_id)
        self.approve(run_id)
        self.coordinator.advance(run_id)
        trace = build_trace(self.records, self.artifacts, run_id, list(self.snapshot.line.stages))
        self.assertEqual(minimum_problems(trace), [])

    def test_the_core_needed_no_change_for_media(self) -> None:
        core = ROOT / "factory_core"
        for path in core.rglob("*.py"):
            text = path.read_text(encoding="utf-8").lower()
            for word in ("ffmpeg", "thumbnail", "video", "atom_client"):
                self.assertNotIn(word, text.replace("video/", ""), f"{path.relative_to(ROOT)} names {word}")


if __name__ == "__main__":
    unittest.main()
