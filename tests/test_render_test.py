"""`atom test render`: a render that comes back wrong, or blank, is a failure that names what is wrong."""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from atom_capabilities.atom_server import AtomClientError
from atom_cli import render_test

NEEDS_FFMPEG = unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg is needed")


def make_video(path: Path, size: str = "1080x1920", seconds: int = 4, source: str = "testsrc2") -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"{source}=size={size}:rate=30:duration={seconds}", "-pix_fmt", "yuv420p", "-c:v", "libx264", str(path)], check=True)


class Renderer:
    """A stand-in for the render of the node: it writes the video that it is told to."""

    def __init__(self, **videos: dict) -> None:
        self.videos, self.calls = videos, []

    def __call__(self, project, output, provider, **options):  # type: ignore[no-untyped-def]
        self.calls.append((provider, options))
        spec = self.videos.get(provider, {})
        if spec.get("error"):
            raise AtomClientError(spec["error"])
        make_video(output, **{key: value for key, value in spec.items() if key not in ("error", "browser")})
        browser = spec.get("browser", "hardware" if provider == "remote.gpu" else "software")
        return {"path": str(output), "execution": {"backend": "stand-in", "browser_gpu": browser, "gpu_encoding": True, "elapsed_ms": 1}}


@NEEDS_FFMPEG
class RenderTestTests(unittest.TestCase):
    def run_test(self, renderer: Renderer) -> dict:
        with TemporaryDirectory() as directory:
            return render_test.run_render_test(Path(directory), render=renderer)

    def test_a_good_video_on_each_provider_passes_and_the_render_asks_for_draft_quality(self) -> None:
        renderer = Renderer()
        report = self.run_test(renderer)
        self.assertEqual("passed", report["result"])
        self.assertEqual([("remote.cpu", "2d"), ("remote.gpu", "2d"), ("remote.gpu", "webgl")], [(item["provider"], item["scene"]) for item in report["renders"]])
        self.assertTrue(all(options["quality"] == "draft" for _provider, options in renderer.calls))
        self.assertTrue(all(check["passed"] for item in report["renders"] for check in item["checks"]))

    def test_a_provider_that_fails_is_reported_and_the_other_still_runs(self) -> None:
        report = self.run_test(Renderer(**{"remote.gpu": {"error": "GPU render needs a hardware browser"}}))
        self.assertEqual("failed", report["result"])
        by_provider = {item["provider"]: item for item in report["renders"]}
        self.assertEqual("passed", by_provider["remote.cpu"]["result"])
        self.assertIn("hardware browser", by_provider["remote.gpu"]["error"])
        self.assertEqual(["failed", "failed"], [item["result"] for item in report["renders"] if item["provider"] == "remote.gpu"])

    def test_a_video_of_the_wrong_size_or_length_fails(self) -> None:
        report = self.run_test(Renderer(**{"remote.cpu": {"size": "540x960"}, "remote.gpu": {"seconds": 9}}))
        failed = {item["provider"]: [check["check"] for check in item["checks"] if not check["passed"]] for item in report["renders"] if item["scene"] == "2d"}
        self.assertEqual(["size"], failed["remote.cpu"])
        self.assertEqual(["length"], failed["remote.gpu"])

    def test_a_blank_video_fails_even_when_everything_else_is_right(self) -> None:
        report = self.run_test(Renderer(**{"remote.gpu": {"source": "color"}}))
        gpu = next(item for item in report["renders"] if item["provider"] == "remote.gpu" and item["scene"] == "2d")
        self.assertEqual("failed", gpu["result"])
        self.assertIn("first scene is not blank", [check["check"] for check in gpu["checks"] if not check["passed"]])

    def test_a_gpu_render_that_used_the_software_browser_fails(self) -> None:
        report = self.run_test(Renderer(**{"remote.gpu": {"browser": "software"}}))
        gpu = next(item for item in report["renders"] if item["provider"] == "remote.gpu" and item["scene"] == "2d")
        self.assertEqual("failed", gpu["result"])
        self.assertEqual(["browser uses the GPU"], [check["check"] for check in gpu["checks"] if not check["passed"]])
        self.assertEqual("passed", next(item for item in report["renders"] if item["provider"] == "remote.cpu")["result"])

    def test_the_summary_says_what_failed(self) -> None:
        report = self.run_test(Renderer(**{"remote.gpu": {"error": "boom"}}))
        text = render_test.summary(report)
        self.assertIn("Render test failed", text)
        self.assertIn("remote.gpu [2d]: failed", text)
        self.assertIn("remote.gpu [webgl]: failed", text)
        self.assertIn("error: boom", text)

    def test_without_ffmpeg_it_says_so_before_it_renders(self) -> None:
        with mock.patch("shutil.which", return_value=None), TemporaryDirectory() as directory, self.assertRaisesRegex(AtomClientError, "ffmpeg is needed"):
            render_test.run_render_test(Path(directory), render=Renderer())


class ProjectTests(unittest.TestCase):
    def test_the_webgl_project_loads_three_and_draws_on_the_timeline(self) -> None:
        with TemporaryDirectory() as directory:
            project, seconds = render_test.build_project(Path(directory) / "w", "webgl")
            page = (project / "index.html").read_text(encoding="utf-8")
            self.assertEqual(4.0, seconds)
            self.assertIn("three.module.min.js", page)
            self.assertIn("WebGLRenderer", page)
            self.assertIn('tl.eventCallback("onUpdate", draw)', page)
            self.assertTrue((project / "assets" / "three.module.min.js").is_file() and (project / "assets" / "three.core.min.js").is_file())

    def test_the_project_is_a_portrait_composition_of_the_length_that_the_checks_expect(self) -> None:
        with TemporaryDirectory() as directory:
            project, seconds = render_test.build_project(Path(directory) / "p")
            self.assertEqual(4.0, seconds)
            self.assertTrue((project / "index.html").is_file())
            page = (project / "index.html").read_text(encoding="utf-8")
            self.assertIn('data-composition-id="render-check"', page)
            self.assertIn('data-duration="4"', page)
            self.assertIn('window.__timelines["render-check"]', page)
            self.assertTrue((project / "assets" / "gsap.min.js").is_file())
        self.assertEqual((1080, 1920), render_test.CANVAS)


if __name__ == "__main__":
    unittest.main()
