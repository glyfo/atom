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


class HeadlineRunsTests(unittest.TestCase):
    def test_the_words_that_say_what_the_headline_says_are_taken_out_and_what_the_voice_adds_stays(self) -> None:
        text = "The AI never learns. The factory does. The demo impresses. Then comes the part where a person approved it. Ask where each mistake gets caught.".split()
        words = [{"word": word, "start": index * 0.4, "end": index * 0.4 + 0.3} for index, word in enumerate(text)]
        scenes = [{"layout": "hero-image", "headline": "The AI never learns. The factory does.", "duration_seconds": 3.6},
                  {"layout": "split-editorial", "headline": "Something else", "duration_seconds": 3.0},
                  {"layout": "closing-frame", "headline": "Ask where each mistake gets caught.", "duration_seconds": 4.0}]
        runs = caption_burn.headline_runs(scenes)
        kept = [item["word"] for item in caption_burn.without_headlines(words, runs)]
        self.assertEqual("The demo impresses. Then comes the part where a person approved it.", " ".join(kept))
        self.assertEqual(text, [item["word"] for item in caption_burn.without_headlines(words, [])])  # nothing to take out
        figures = caption_burn.headline_runs([{"layout": "metric-highlight", "headline": "Only 5% reach production", "duration_seconds": 5.0}])
        self.assertEqual([], figures)  # the headline of a figure is not drawn


class BreaksTests(unittest.TestCase):
    def test_a_page_never_ends_on_a_word_that_cannot_end_a_phrase_and_a_short_page_is_joined(self) -> None:
        text = "The caption breaks mid phrase at what its owner said and leaves a dangling fragment on the screen for nothing".split()
        words = [{"word": word, "start": index * 0.3, "end": index * 0.3 + 0.25} for index, word in enumerate(text)]
        never = ["the", "a", "of", "what", "its", "and", "on", "for"]
        plain = caption_burn.paginate(words)
        careful = caption_burn.paginate(words, never, 3)
        ends = [str(page["words"][-1]["word"]).strip(",.").lower() for page in careful[:-1]]
        self.assertFalse(set(ends) & set(never), ends)
        self.assertEqual(text, [str(item["word"]) for page in careful for item in page["words"]])  # no word is lost or repeated
        self.assertTrue(all(len(page["lines"]) <= caption_burn.MAX_LINES for page in careful))
        self.assertGreaterEqual(len(plain), 1)


class RepeatsTests(unittest.TestCase):
    def test_a_caption_that_repeats_the_headline_on_the_screen_is_not_burned_and_the_others_are(self) -> None:
        scenes = [{"layout": "hero-image", "headline": "The AI never learns. The factory does.", "duration_seconds": 5.0},
                  {"layout": "metric-highlight", "headline": "MIT found only 5%", "duration_seconds": 5.0},
                  {"layout": "split-editorial", "headline": "Every answer starts from zero", "duration_seconds": 5.0}]
        spans = caption_burn.headline_spans(scenes)
        self.assertEqual(2, len(spans))  # the headline of a card of a figure is not drawn
        pages = [{"start": 1.0, "end": 3.0, "words": [{"word": "The"}, {"word": "AI"}, {"word": "never"}, {"word": "learns."}]},
                 {"start": 6.0, "end": 8.0, "words": [{"word": "MIT"}, {"word": "found"}, {"word": "only"}, {"word": "5%"}]},
                 {"start": 11.0, "end": 13.0, "words": [{"word": "An"}, {"word": "AI"}, {"word": "model"}, {"word": "has"}, {"word": "no"}, {"word": "memory"}]}]
        kept = caption_burn.without_repeats(pages, spans)
        self.assertEqual([pages[1], pages[2]], kept)
        self.assertEqual(pages[:1], caption_burn.without_repeats(pages[:1], spans))  # when every caption repeats, they stay: they follow the voice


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
