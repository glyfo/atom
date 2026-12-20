"""Captions burned into a video: where they go, that they are seen, and that nothing else of the video changes."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from atom_media import caption_burn
from tests.skills import skill

WORDS = "Most people watch the video without any sound so the words must be on the picture".split()


def timed(words: list[str], step: float = 0.4, start: float = 0.5) -> list[dict[str, object]]:
    return [{"word": word, "start": start + index * step, "end": start + (index + 1) * step - 0.05} for index, word in enumerate(words)]


def make_video(path: Path, seconds: float, filter_graph: str = "") -> None:
    source = f"color=c=0x203040:s=1080x1920:d={seconds}:r=30" + (("," + filter_graph) if filter_graph else "")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", source, "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)


class PagesTests(unittest.TestCase):
    def test_a_page_has_at_most_two_lines_and_fits_the_width(self) -> None:
        long = timed("Gartner predicts forty percent of enterprises will demote or decommission autonomous agents over governance gaps".split())
        pages = caption_burn.paginate(long)
        self.assertTrue(pages)
        for page in pages:
            self.assertLessEqual(len(page["lines"]), 2, page)
            self.assertIn(page["size"], caption_burn.SIZES)
            font = caption_burn.load_font(page["size"])
            for line in page["lines"]:
                self.assertLessEqual(font.getlength(" ".join(str(page["words"][i]["word"]) for i in line)), caption_burn.MAX_TEXT_WIDTH)
        self.assertEqual([item["word"] for item in long], [item["word"] for page in pages for item in page["words"]])

    def test_a_page_is_shown_from_its_first_word_to_the_next_page(self) -> None:
        pages = caption_burn.paginate(timed(WORDS))
        self.assertAlmostEqual(0.5, pages[0]["start"], places=2)
        for before, after in zip(pages, pages[1:]):
            self.assertLessEqual(before["end"], after["start"] + 1e-6)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg is needed")
class BurnTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        self.video = self.root / "video.mp4"
        make_video(self.video, 6.0)

    def burn(self, video: Path | None = None) -> dict:
        work = self.root / "work"
        work.mkdir(exist_ok=True)
        return skill("captions.burning").burn_words(video or self.video, timed(WORDS), work, "#ff7757")

    def test_the_captions_are_burned_and_the_rest_of_the_video_is_the_same(self) -> None:
        result = self.burn()
        self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)
        self.assertEqual({"captions-visible", "captions-inside-frame", "video-unchanged"}, set(result["verdicts"]))
        output = self.root / "work" / result["outputs"]["captioned-video"]
        self.assertEqual(caption_burn.audio_digest(self.video), caption_burn.audio_digest(output))
        self.assertAlmostEqual(caption_burn.duration_of(self.video), caption_burn.duration_of(output), delta=0.05)
        stream = caption_burn.probe_stream(output, "v")
        self.assertEqual((1080, 1920), (stream["width"], stream["height"]))

    def test_the_active_word_has_the_accent_colour(self) -> None:
        pages = caption_burn.paginate(timed(WORDS))
        image, box = caption_burn.render_page(pages[0], 0, caption_burn.LOWER_BOTTOM, "#ff7757")
        pixels = image.convert("RGBA").getdata()
        self.assertTrue(any(p[3] == 255 and abs(p[0] - 255) < 6 and abs(p[1] - 119) < 6 and abs(p[2] - 87) < 6 for p in pixels))
        none, _ = caption_burn.render_page(pages[0], None, caption_burn.LOWER_BOTTOM, "#ff7757")
        self.assertFalse(any(p[3] == 255 and abs(p[1] - 119) < 6 and abs(p[2] - 87) < 6 for p in none.getdata()))
        self.assertGreaterEqual(box[0], caption_burn.SIDE_MARGIN / 2)
        self.assertLessEqual(box[2], caption_burn.WIDTH - caption_burn.SIDE_MARGIN / 2)
        self.assertLessEqual(box[3], caption_burn.HEIGHT - caption_burn.PLATFORM_BOTTOM)

    def test_the_caption_stays_in_the_band_that_the_layouts_keep_free_and_a_crowded_band_is_reported(self) -> None:
        busy = self.root / "busy.mp4"
        make_video(busy, 6.0, "geq=lum='if(between(Y,1300,1580),if(mod(floor(X/8),2),255,0),40)':cb=128:cr=128")
        pages = caption_burn.paginate(timed(WORDS))
        self.assertEqual({caption_burn.LOWER_BOTTOM}, set(caption_burn.choose_bottoms(busy, pages)))
        self.assertGreater(pages[0]["hard_edges"]["lower"], 0.1)  # the layout that crowds the band is visible in the report
        self.assertEqual({caption_burn.LOWER_BOTTOM}, set(caption_burn.choose_bottoms(self.video, pages)))

    def test_a_video_whose_captions_did_not_change_it_does_not_pass(self) -> None:
        output = self.root / "same.mp4"
        shutil.copyfile(self.video, output)
        report = {"boxes": [{"box": (200, 1400, 880, 1560), "start": 1.0, "end": 2.0, "text": "nothing"}]}
        checks = caption_burn.verify(self.video, output, report)
        self.assertEqual(1, len(checks["pixels"]["unchanged"]))

    def test_text_beyond_the_frame_is_found(self) -> None:
        output = self.root / "same.mp4"
        shutil.copyfile(self.video, output)
        checks = caption_burn.verify(self.video, output, {"boxes": [{"box": (10, 1400, 1075, 1560), "start": 1.0, "end": 2.0, "text": "too wide"}]})
        self.assertEqual(1, len(checks["frame"]["outside"]))


if __name__ == "__main__":
    unittest.main()
