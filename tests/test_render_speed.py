"""`atom test render-speed`: the same project rendered with each number of workers and each way of capturing, and a check that the videos are the same."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atom_capabilities.atom_server import AtomClientError
from atom_cli import render_speed


def make_video(path: Path, seconds: float, colour: str = "0x203040") -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size=216x384:rate=30:duration={seconds}", "-vf", f"colorchannelmixer=rr=1,drawbox=0:0:216:384:{colour}@0.0:t=fill", "-pix_fmt", "yuv420p", str(path)], check=True)


class RenderSpeedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.project = self.root / "project"
        self.project.mkdir()
        (self.project / "scene.json").write_text("{}")

    def run_speed(self, render, workers=(1, 2), captures=("screenshot", "fast")):  # type: ignore[no-untyped-def]
        with mock.patch.object(render_speed, "client_for", side_effect=AtomClientError("no server")), mock.patch.object(render_speed, "build_hyperframes_project", side_effect=lambda bundle: bundle):
            return render_speed.run_render_speed(self.project, self.root / "out", list(workers), list(captures), render=render)

    def test_every_number_of_workers_is_rendered_and_the_speed_up_is_against_the_first(self) -> None:
        seconds = {1: 100_000, 2: 55_000}
        calls: list[tuple[int, str]] = []

        def render(project, target, provider, **keywords):  # type: ignore[no-untyped-def]
            calls.append((keywords["workers"], keywords["capture"]))
            make_video(Path(target), 4.0)
            return {"path": str(target), "render_elapsed_ms": seconds[keywords["workers"]], "execution": {"workers": keywords["workers"], "capture_mode_requested": keywords["capture"], "gpu_metrics": {"peak_temperature_c": 55.0}}}

        report = self.run_speed(render, captures=("screenshot",))
        self.assertEqual([(1, "screenshot"), (2, "screenshot")], calls)
        self.assertEqual([1.0, 1.82], [item["speedup"] for item in report["results"]])
        self.assertEqual(["passed", "passed"], [item["result"] for item in report["results"]])
        self.assertEqual({"peak_temperature_c": 55.0}, report["results"][1]["gpu"])
        self.assertIn("1.82", render_speed.summary(report))

    def test_a_capture_that_fails_is_reported_and_is_not_tried_again_with_other_numbers_of_workers(self) -> None:
        calls: list[tuple[int, str]] = []

        def render(project, target, provider, **keywords):  # type: ignore[no-untyped-def]
            calls.append((keywords["workers"], keywords["capture"]))
            if keywords["capture"] == "fast":
                raise AtomClientError("capture failed at frame 0")
            make_video(Path(target), 4.0)
            return {"path": str(target), "render_elapsed_ms": 90_000, "execution": {}}

        report = self.run_speed(render, workers=(1, 4))
        self.assertEqual([(1, "screenshot"), (4, "screenshot"), (1, "fast")], calls)  # the fast route failed once: 4 workers of it are not tried
        failed = [item for item in report["results"] if item["result"] == "failed"]
        self.assertEqual(1, len(failed))
        self.assertIn("frame 0", failed[0]["error"])
        self.assertIn("FAILED", render_speed.summary(report))

    def test_a_video_that_is_not_the_same_picture_is_marked_suspect(self) -> None:
        def render(project, target, provider, **keywords):  # type: ignore[no-untyped-def]
            if keywords["workers"] == 1:
                make_video(Path(target), 4.0)
            else:  # a black video of the same length: the capture of the other workers went wrong
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=white:s=216x384:r=30:d=4", "-pix_fmt", "yuv420p", str(target)], check=True)
            return {"path": str(target), "render_elapsed_ms": 50_000, "execution": {}}

        report = self.run_speed(render, captures=("screenshot",))
        self.assertEqual("passed", report["results"][0]["result"])
        self.assertEqual("suspect", report["results"][1]["result"])


if __name__ == "__main__":
    unittest.main()
