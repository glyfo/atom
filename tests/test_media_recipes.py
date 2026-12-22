"""Drawn scenes: the director's data is held to limits, travels to the composition and is drawn there."""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from atom_media import finishing, recipes
from atom_media.hyperframes import HYPERFRAMES_DIR

ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "media_profiles" / "compositions" / "editorial.json").read_text(encoding="utf-8"))
BROWSER = shutil.which("node") and all((HYPERFRAMES_DIR / "node_modules" / name).is_dir() for name in ("puppeteer", "gsap", "three"))
CARD = {"tag": "MESSAGE", "lines": ["Need 40 units"]}
NOTES = {"recipe": "accumulate", "object": "note", "count": 30, "reread": True, "kicker": "WHAT IS RE-READ", "items": [CARD, CARD, CARD], "flaw": {"tag": "MISTAKE", "lines": ["Discount", "is 40%"]},
         "counter": "notes re-read", "ending": {"type": "compress", "tag": "SUMMARY", "lines": ["40 units", "Discount is 40%"], "highlight": 1, "counter": "summary"}, "stamp": "Still there"}
MAIL = {**NOTES, "object": "mail", "ending": {"type": "bury"}}
ORDERS = {**NOTES, "object": "box", "count": 12, "ending": {"type": "pull"}}


class LimitsTest(unittest.TestCase):
    def test_the_three_stories_of_the_recipe_hold(self) -> None:
        for story in (NOTES, MAIL, ORDERS):
            self.assertEqual([], recipes.problems(story))

    def test_what_would_not_be_read_is_sent_back_saying_what_to_change(self) -> None:
        for change, word in (({"object": "car"}, "object"), ({"count": 80}, "count"), ({"items": [CARD]}, "items"), ({"stamp": "x" * 31}, "stamp"),
                             ({"flaw": {"tag": "M", "lines": ["x" * 19]}}, "flaw"), ({"ending": {"type": "explode"}}, "ending"),
                             ({"ending": {**NOTES["ending"], "highlight": 5}}, "highlight"), ({"recipe": "other"}, "recipe")):
            story = {**copy.deepcopy(NOTES), **change}
            self.assertTrue(any(word in problem for problem in recipes.problems(story)), (change, recipes.problems(story)))


class TravelTest(unittest.TestCase):
    def test_the_storyboard_keeps_a_drawn_scene_and_refuses_one_that_breaks_the_limits(self) -> None:
        from atom_media.storyboard import StoryboardError, validate_storyboard
        source = "Notes pile up and one is wrong. The pile is read again for every answer the model gives."
        scene = {"narration": "Notes pile up and one is wrong in the pile today", "on_screen_text": "Notes pile up", "visual_mode": "typography", "source_quotes": ["Notes pile up and one is wrong."]}
        raw = {"title": "t", "hook": "Notes pile up", "closing_cta": "Read the newsletter", "narration": " ".join([scene["narration"]] * 3), "scenes": [{**scene, "drawn": NOTES}, dict(scene), dict(scene)]}
        made = validate_storyboard(raw, source, 30, None, "cinematic-editorial", None)
        self.assertEqual(NOTES, made["scenes"][0]["drawn"])
        self.assertNotIn("drawn", made["scenes"][1])
        with self.assertRaisesRegex(StoryboardError, "count"):
            validate_storyboard({**raw, "scenes": [{**scene, "drawn": {**NOTES, "count": 99}}, dict(scene), dict(scene)]}, source, 30, None, "cinematic-editorial", None)


class DrawnSceneTest(unittest.TestCase):
    @unittest.skipUnless(BROWSER, "needs node, puppeteer, gsap and three of hyperframes")
    def test_each_story_is_drawn_in_the_composition_without_errors(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            timeline = root / "timeline"
            timeline.mkdir()
            scenes = [{"id": f"scene-{index}", "layout": "split-editorial", "headline": "A headline", "duration_seconds": 10, "effects": [], "drawn": story} for index, story in enumerate((NOTES, MAIL, ORDERS))]
            (timeline / "scene.json").write_text(json.dumps({"canvas": {"width": 1080, "height": 1920}, "fps": 30, "target_duration_seconds": 30, "title": "t", "style_profile": {"layout": PROFILE["layout"]}, "scenes": scenes}), encoding="utf-8")
            (timeline / "storyboard.json").write_text(json.dumps({"scenes": []}), encoding="utf-8")
            (timeline / "asset-plan.json").write_text(json.dumps({"approved_assets": []}), encoding="utf-8")
            with patch("atom_media.hyperframes.require_premium_quality"):
                project, data = finishing.build(timeline, [], root / "work", "signature", finishing.design_of(ROOT / "definitions" / "newsletter-video"), rules=PROFILE["captions"], config=PROFILE["layout"]["finishing"])
            self.assertEqual(3, sum(1 for item in data["drawn"] if item))
            script = root / "look.js"
            script.write_text(LOOK, encoding="utf-8")
            done = subprocess.run(["node", str(script), str(HYPERFRAMES_DIR / "node_modules" / "puppeteer"), str(project / "index.html")], capture_output=True, text=True, timeout=180, check=True)
        seen = json.loads(done.stdout)
        self.assertEqual([], seen["errors"])
        self.assertEqual(3, seen["canvases"])
        self.assertTrue(seen["drawn"], seen)


LOOK = """
const puppeteer=require(process.argv[2]);
(async()=>{const browser=await puppeteer.launch({headless:true,args:['--allow-file-access-from-files','--enable-unsafe-swiftshader']});
const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(String(e)));await page.setViewport({width:1080,height:1920});
await page.goto('file://'+process.argv[3],{waitUntil:'networkidle0'});
await page.evaluate(()=>{for(const t of [8,18,28])window.__timelines['atom-newsletter-video'].seek(t);});
const seen=await page.evaluate(()=>({canvases:document.querySelectorAll('.nt canvas').length,drawn:window.__drawn||0}));
console.log(JSON.stringify({...seen,errors}));await browser.close();})();
"""


if __name__ == "__main__":
    unittest.main()
