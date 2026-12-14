"""`atom test video`: the smallest text-to-video and image-to-video, checked, with the error of the node when one cannot be made."""

from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from atom_capabilities.atom_server import AtomClientError
from atom_cli import video_test

NEEDS_FFMPEG = unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg is needed")


def webm(path: Path, size: int = 256, frames: int = 9, source: str = "testsrc2") -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"{source}=size={size}x{size}:rate=8:duration={frames / 8}", "-c:v", "libvpx", "-b:v", "1M", str(path)], check=True)


class Client:
    def __init__(self, tasks: dict[str, str]) -> None:
        self.tasks = tasks

    def require(self, method: str, path: str, payload: object = None) -> dict:
        if path == "/video/status":
            return {"tasks": self.tasks}
        if path == "/system":
            return {"gpu": {"memory_total_mb": 8000, "memory_used_mb": 6000, "utilization_gpu_percent": 90}}
        raise AssertionError(path)


READY = {"text_to_video": "ready", "image_to_video": "ready"}


@NEEDS_FFMPEG
class VideoTestTests(unittest.TestCase):
    def run_test(self, client: Client, text_to_video, image_to_video=None) -> dict:  # type: ignore[no-untyped-def]
        def fake_image(_client, _prompt, output, *_a, **_k):  # type: ignore[no-untyped-def]
            output.write_bytes(b"\x89PNG\r\n\x1a\n")
            return {"file": str(output)}

        makers = iter([text_to_video, image_to_video or text_to_video])

        def dispatch(*args, **kwargs):  # type: ignore[no-untyped-def]
            return next(makers)(*args, **kwargs)

        with TemporaryDirectory() as directory, mock.patch.object(video_test, "generate_video", side_effect=dispatch) as video, mock.patch.object(video_test, "generate_image", fake_image):
            report = video_test.run_video_test(client, Path(directory))  # type: ignore[arg-type]
            self.video_calls = video.call_args_list
            return report

    @staticmethod
    def good(path_factory):  # type: ignore[no-untyped-def]
        def make(_client, _prompt, output, *_a, **_k):  # type: ignore[no-untyped-def]
            webm(output)
            return {"file": str(output), "profile": "wan21-test"}

        return make

    def test_both_videos_are_made_checked_and_measured(self) -> None:
        make = self.good(None)
        report = self.run_test(Client(READY), make, make)
        self.assertEqual("passed", report["result"])
        self.assertEqual(["text-to-video", "image-to-video"], [item["capability"] for item in report["tests"]])
        first = report["tests"][0]
        self.assertEqual((8000, 6000, 90), (first["gpu_memory_total_mb"], first["gpu_memory_peak_mb"], first["gpu_use_peak_percent"]))
        self.assertTrue(all(check["passed"] for item in report["tests"] for check in item["checks"]))
        self.assertIn("input_image", self.video_calls[1].kwargs)
        self.assertEqual((256, 256, 9, 8, 4), self.video_calls[0].args[3:8])

    def test_an_error_of_the_node_is_kept_and_the_other_capability_still_runs(self) -> None:
        def broken(*_a, **_k):  # type: ignore[no-untyped-def]
            raise AtomClientError("the GPU has no free memory for the video model")

        report = self.run_test(Client(READY), broken, self.good(None))
        by_name = {item["capability"]: item for item in report["tests"]}
        self.assertEqual("failed", report["result"])
        self.assertIn("no free memory", by_name["text-to-video"]["error"])
        self.assertEqual("passed", by_name["image-to-video"]["result"])

    def test_a_blank_or_wrong_video_fails_its_checks(self) -> None:
        def blank(_client, _prompt, output, *_a, **_k):  # type: ignore[no-untyped-def]
            webm(output, source="color")
            return {"file": str(output)}

        def small(_client, _prompt, output, *_a, **_k):  # type: ignore[no-untyped-def]
            webm(output, size=128)
            return {"file": str(output)}

        report = self.run_test(Client(READY), blank, small)
        failed = {item["capability"]: [check["check"] for check in item["checks"] if not check["passed"]] for item in report["tests"]}
        self.assertEqual(["frame is not blank"], failed["text-to-video"])
        self.assertEqual(["size"], failed["image-to-video"])

    def test_what_the_node_says_about_each_task_is_reported(self) -> None:
        make = self.good(None)
        report = self.run_test(Client({"text_to_video": "ready", "image_to_video": "blocked"}), make, make)
        self.assertEqual(["ready", "blocked"], [item["node_says"] for item in report["tests"]])
        text = video_test.summary(report)
        self.assertIn("text-to-video: passed", text)
        self.assertIn("GPU memory peak 6000 of 8000 MB", text)


if __name__ == "__main__":
    unittest.main()
