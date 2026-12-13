from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from atom_media.brand import approve_candidate, create_candidate
from atom_media.profiles import MediaProfileError, _brand_palette, resolve_media_profile


ROOT = Path(__file__).resolve().parents[1]


class BrandFactoryTests(unittest.TestCase):
    def test_missing_palette_roles_resolve_to_distinct_readable_surfaces(self) -> None:
        palette = _brand_palette({"palette": {"background": "#10251D", "foreground": "#F7F4EA", "accent": "#F4A340"}})
        self.assertNotEqual(palette["panel"], palette["background"])
        self.assertNotEqual(palette["muted"], palette["foreground"])
        self.assertEqual(palette["accent"], "#F4A340")

    def test_explicit_panel_color_is_preserved(self) -> None:
        palette = _brand_palette({"palette": {"background": "#10251D", "foreground": "#F7F4EA", "accent": "#F4A340", "panel": "#244438"}})
        self.assertEqual(palette["panel"], "#244438")

    def test_flat_surface_roles_are_derived_to_preserve_visual_hierarchy(self) -> None:
        palette = _brand_palette({"palette": {"background": "#10251D", "foreground": "#F7F4EA", "accent": "#F4A340", "panel": "#10251D", "muted": "#F7F4EA"}})
        self.assertNotEqual(palette["panel"], palette["background"])
        self.assertNotEqual(palette["muted"], palette["foreground"])

    def test_palette_is_extracted_from_artwork_when_brief_leaves_it_open(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            (source / "logo.svg").write_text('<svg><rect fill="#10131E"/><path stroke="#F7F0E4"/><circle fill="#FF7757"/></svg>', encoding="utf-8")
            brief = source / "brand-brief.json"
            brief.write_text(json.dumps({
                "brand": {"id": "sample", "name": "Sample"},
                "typography": {"sans": "Arial"}, "voice": {"tone": "clear"},
            }) + "\n", encoding="utf-8")
            candidate = create_candidate(source, brief, root / "candidate")
            profile = json.loads(candidate.read_text(encoding="utf-8"))
            self.assertEqual("#10131E", profile["palette"]["background"])
            self.assertEqual("#F7F0E4", profile["palette"]["foreground"])
            self.assertEqual("deterministic-artwork-sampling", profile["field_evidence"]["palette"]["method"])

    def test_candidate_requires_operator_approval_and_is_reusable(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            brief = source / "brand-brief.json"
            brief.write_text(json.dumps({
                "brand": {"id": "sample", "name": "Sample", "version": "2.1.0"},
                "palette": {"background": "#10131E", "foreground": "#F7F0E4", "accent": "#FF7757"},
                "typography": {"sans": {"family": "Arial", "weights": [400, 700]}},
                "voice": {"tone": "direct and calm"},
                "imagery": {"style": "documentary"},
            }) + "\n", encoding="utf-8")
            candidate = create_candidate(source, brief, root / "candidate")
            with self.assertRaisesRegex(MediaProfileError, "must be approved"):
                resolve_media_profile(candidate, "editorial", "linkedin-vertical", "premium", root / "rejected")
            approved = approve_candidate(candidate, root / "profiles")
            resolved, style = resolve_media_profile(approved, "editorial", "linkedin-vertical", "premium", root / "run")
            self.assertEqual("approved", json.loads(approved.read_text(encoding="utf-8"))["approval"]["status"])
            self.assertEqual("sample", resolved["brand"]["id"])
            self.assertEqual("#FF7757", style["palette"]["accent"])
            self.assertEqual(56, style["screen_text"]["max_characters"])
            self.assertEqual(9, style["screen_text"]["max_words"])
            self.assertEqual("operator-supplied", json.loads(candidate.read_text(encoding="utf-8"))["field_evidence"]["palette"]["method"])

    def test_vertical_channel_profiles_resolve_with_their_own_constraints(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            brief = source / "brand-brief.json"
            brief.write_text(json.dumps({
                "brand": {"id": "sample", "name": "Sample", "version": "1.0.0"},
                "palette": {"background": "#10131E", "foreground": "#F7F0E4", "accent": "#FF7757"},
                "typography": {"sans": "Arial"}, "voice": {"tone": "clear"},
            }) + "\n", encoding="utf-8")
            approved = approve_candidate(create_candidate(source, brief, root / "candidate"), root / "profiles")
            expected = {"linkedin-vertical": ("linkedin", 35), "youtube-shorts": ("youtube", 45), "instagram-reels": ("instagram", 45)}
            for profile_id, (channel, duration) in expected.items():
                resolved, style = resolve_media_profile(
                    approved, "editorial", profile_id, "premium", root / "runs" / profile_id,
                )
                self.assertEqual(channel, resolved["format"]["channel"]["id"])
                self.assertEqual(duration, resolved["format"]["target_duration_seconds"])
                self.assertEqual((1080, 1920, 30), (style["canvas"]["width"], style["canvas"]["height"], style["canvas"]["fps"]))

    def test_licensed_font_asset_and_sidecar_are_carried_into_run_profile(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            (source / "display.ttf").write_bytes(b"font-bytes")
            (source / "display.ttf.license").write_text("OFL-1.1", encoding="utf-8")
            brief = source / "brand-brief.json"
            brief.write_text(json.dumps({
                "brand": {"id": "fonted", "name": "Fonted"},
                "palette": {"background": "#10131E", "foreground": "#F7F0E4", "accent": "#FF7757"},
                "typography": {"sans": {"family": "Display", "file": "display.ttf"}},
                "voice": {"tone": "clear"},
            }) + "\n", encoding="utf-8")
            candidate = create_candidate(source, brief, root / "candidate")
            approved = approve_candidate(candidate, root / "profiles")
            _, style = resolve_media_profile(approved, "editorial", "linkedin-vertical", "premium", root / "run")
            sans = style["fonts"]["sans"]
            self.assertEqual("OFL-1.1", sans["license"])
            self.assertTrue((root / "run" / sans["file"]).with_suffix(".ttf.license").is_file())


if __name__ == "__main__":
    unittest.main()
