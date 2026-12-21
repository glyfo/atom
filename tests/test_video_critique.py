"""A reviewer that looks at the frames of the finished video; its findings are advisory and its cost is counted."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atom_media import video_critique


def make_video(path: Path, seconds: float) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size=540x960:rate=10:duration={seconds}", "-pix_fmt", "yuv420p", str(path)], check=True)


from tests.media_support import reviewer_instructions as _reviewer_instructions

_reviewer_instructions()  # the instructions that the reviewers are given in production, from the set of definitions


class VideoCritiqueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.video = self.root / "video.mp4"
        make_video(self.video, 16.0)

    def test_a_frame_every_two_and_a_half_seconds_is_laid_in_sheets_of_six(self) -> None:
        sheets = video_critique.sample_sheets(self.video, self.root, 16.0)
        self.assertEqual([6, 1], [len(seconds) for _, seconds in sheets])
        self.assertEqual(0.5, sheets[0][1][0])
        self.assertTrue(all(path.is_file() for path, _ in sheets))

    def test_the_findings_scores_and_cost_of_the_reviewer_are_kept(self) -> None:
        answer = {"findings": [{"second": 12.5, "kind": "caption-overlaps-text", "severity": "blocker", "note": "the caption sits on the headline"}, {"second": 3.0, "kind": "x", "severity": "whatever", "note": "n"}],
                  "scores": {"hook": 3, "legibility": 9, "imagery": 4}, "summary": "ok"}
        account = {"cost_usd": 0.08, "tokens": {"input": 100, "output": 5}, "token_detail": {"input": 4, "cache_creation": 90, "cache_read": 6, "output": 5}, "model": "m", "seconds": 20.0}
        with mock.patch.object(video_critique.claude_cli, "available", return_value=True), mock.patch.object(video_critique.claude_cli, "run_json", return_value=(account, answer)) as call:
            result = video_critique.critique(self.video, 16.0)
        self.assertEqual(["blocker", "minor"], [item["severity"] for item in result["findings"]])  # anything that is not a blocker is minor
        self.assertEqual({"hook": 3, "imagery": 4}, result["scores"])  # a score out of 1-5 is not believed
        self.assertEqual(7, result["frames"])
        self.assertEqual(0.08, result["cost_usd"])
        self.assertIn("Read", call.call_args.args[0])
        event = video_critique.event(result)
        self.assertEqual(("claude.call", "video.critique", 0.08, 90), (event["name"], event["attributes"]["purpose"], event["attributes"]["cost_usd"], event["attributes"]["tokens_cache_creation"]))

    def test_a_reviewer_that_does_not_answer_says_so_and_still_reports_what_it_spent(self) -> None:
        with mock.patch.object(video_critique.claude_cli, "available", return_value=True), mock.patch.object(video_critique.claude_cli, "run_json", return_value=({"unavailable": "timeout", "cost_usd": 0.02}, None)):
            result = video_critique.critique(self.video, 16.0)
        self.assertEqual("timeout", result["unavailable"])
        self.assertEqual("claude.call", video_critique.event(result)["name"])
        self.assertFalse(video_critique.event(result)["attributes"]["answered"])

    def test_an_answer_that_cannot_be_read_is_asked_for_once_more_and_both_calls_are_paid(self) -> None:
        unread = {"unavailable": "JSONDecodeError", "cost_usd": 0.02, "tokens": {"input": 10, "output": 1}, "seconds": 5.0}
        read = ({"cost_usd": 0.03, "tokens": {"input": 10, "output": 2}, "seconds": 6.0}, {"findings": [], "scores": {}, "summary": "ok"})
        with mock.patch.object(video_critique.claude_cli, "available", return_value=True), mock.patch.object(video_critique.claude_cli, "run_json", side_effect=[(unread, None), read]):
            result = video_critique.critique(self.video, 16.0)
        self.assertNotIn("unavailable", result)
        self.assertEqual((0.05, 2, 3), (result["cost_usd"], result["calls"], result["tokens"]["output"]))


class LeanCommandTests(unittest.TestCase):
    def test_the_call_carries_no_more_than_what_the_reviewer_needs(self) -> None:
        from atom_media import claude_cli
        argv = claude_cli.command("question", system="s", tools=("Read",))
        for flag in ("--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "--system-prompt"):
            self.assertIn(flag, argv)
        self.assertEqual("Read", argv[argv.index("--tools") + 1])
        self.assertEqual("", claude_cli.command("q", system="s")[claude_cli.command("q", system="s").index("--tools") + 1])


if __name__ == "__main__":
    unittest.main()
