"""Nothing of a scene may reach the band of the captions. Measured in the real browser, on scenes that are filled more than a director should fill them."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from atom_media import caption_burn
from atom_media.hyperframes import HYPERFRAMES_DIR, build_hyperframes_project

ROOT = Path(__file__).resolve().parents[1]
PROFILES = (ROOT / "media_profiles" / "compositions" / "editorial.json", ROOT / "definitions" / "newsletter-video" / "examples" / "composition-profile.json")
BROWSER = shutil.which("node") and (HYPERFRAMES_DIR / "node_modules" / "puppeteer").is_dir() and (HYPERFRAMES_DIR / "node_modules" / "gsap").is_dir()

MEASURE = """
const puppeteer=require(process.argv[2]);
(async()=>{const browser=await puppeteer.launch({headless:true,args:['--allow-file-access-from-files']});
const page=await browser.newPage();await page.setViewport({width:1080,height:1920});
await page.goto('file://'+process.argv[3],{waitUntil:'networkidle0'});await page.evaluate(()=>document.fonts.ready);
console.log(JSON.stringify(await page.evaluate(()=>[...document.querySelectorAll('.scene')].map(scene=>{
scene.querySelectorAll('.content,.cta').forEach(e=>{e.style.transform='none';e.style.translate='none'});
const items=[...scene.querySelectorAll('.headline:not(.is-repeat),.body,.metric,.steps,.cta')].filter(e=>e.getBoundingClientRect().height>1);
return {id:scene.id,fits:scene.querySelector('.content').dataset.fits,bottom:Math.max(...items.map(e=>e.getBoundingClientRect().bottom))};}))));
await browser.close();})();
"""


class ZonesTests(unittest.TestCase):
    def test_the_captions_start_below_the_content_zone_of_every_profile(self) -> None:
        for path in PROFILES:
            profile = json.loads(path.read_text(encoding="utf-8"))
            caption_burn.use_band(profile["captions"]["band"])
            self.addCleanup(caption_burn.use_band, None)
            self.assertGreaterEqual(caption_burn.top_of_band() - profile["layout"]["zones"]["content_bottom_px"], 40, path.name)

    def test_the_band_of_the_captions_is_the_one_of_the_profile(self) -> None:
        self.addCleanup(caption_burn.use_band, None)
        caption_burn.use_band({"bottom_px": 1500, "sizes_px": [50]})
        self.assertEqual((1500, (50,)), (caption_burn.LOWER_BOTTOM, caption_burn.SIZES))
        caption_burn.use_band(None)
        self.assertEqual((1560, (64, 60, 58)), (caption_burn.LOWER_BOTTOM, caption_burn.SIZES))

    @unittest.skipUnless(BROWSER, "needs node, puppeteer and gsap of hyperframes")
    def test_an_overfilled_scene_of_every_layout_ends_above_the_captions(self) -> None:
        profile = json.loads(PROFILES[0].read_text(encoding="utf-8"))
        long = "A headline that says far too much for one frame of video"
        layout = {**profile["layout"], "metric": {**profile["layout"]["metric"], "min_height_px": 900, "show_source_quote": True}}
        scenes = [
            {"id": "a", "layout": "hero-image", "headline": long},
            {"id": "b", "layout": "metric-highlight", "headline": long, "metric": {"value": "5%", "label": "of custom enterprise AI tools reach production", "source_quote": "MIT's NANDA initiative found that only 5% of custom enterprise AI tools reach production"}},
            {"id": "c", "layout": "process-flow", "headline": long, "diagram_steps": ["Read the request carefully"] * 5},
            {"id": "d", "layout": "split-editorial", "headline": long},
            {"id": "e", "layout": "closing-frame", "headline": long},
        ]
        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary) / "bundle"
            bundle.mkdir()
            (bundle / "scene.json").write_text(json.dumps({"canvas": {"width": 1080, "height": 1920}, "fps": 30, "target_duration_seconds": 30, "title": "t",
                                                            "style_profile": {"layout": layout, "call_to_action": {"label": "Read the full newsletter", "detail": "Link in the first comment"}},
                                                            "scenes": [{**item, "duration_seconds": 6, "effects": []} for item in scenes]}), encoding="utf-8")
            (bundle / "storyboard.json").write_text(json.dumps({"scenes": []}), encoding="utf-8")
            (bundle / "asset-plan.json").write_text(json.dumps({"approved_assets": []}), encoding="utf-8")
            with patch("atom_media.hyperframes.require_premium_quality"):
                project = build_hyperframes_project(bundle)
            script = Path(temporary) / "measure.js"
            script.write_text(MEASURE, encoding="utf-8")
            done = subprocess.run(["node", str(script), str(HYPERFRAMES_DIR / "node_modules" / "puppeteer"), str(project / "index.html")], capture_output=True, text=True, timeout=120, check=True)
        for scene in json.loads(done.stdout):
            self.assertLessEqual(scene["bottom"], layout["zones"]["content_bottom_px"] + 2, scene)

    @unittest.skipUnless(BROWSER, "needs node, puppeteer and gsap of hyperframes")
    def test_the_pieces_of_the_end_card_never_cover_each_other(self) -> None:
        from atom_media import finishing
        profile = json.loads(PROFILES[0].read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            timeline = root / "timeline"
            timeline.mkdir()
            (timeline / "source.md").write_text("# A title of an article that is long enough to take two lines of the card\n", encoding="utf-8")
            (timeline / "scene.json").write_text(json.dumps({"canvas": {"width": 1080, "height": 1920}, "fps": 30, "target_duration_seconds": 30, "title": "t",
                                                              "style_profile": {"layout": profile["layout"], "call_to_action": {"label": "Read the full newsletter", "detail": "Link in the first comment"}},
                                                              "scenes": [{"id": "a", "layout": "closing-frame", "headline": "Read how a factory makes every answer of AI reliable", "duration_seconds": 30, "effects": []}]}), encoding="utf-8")
            (timeline / "storyboard.json").write_text(json.dumps({"scenes": []}), encoding="utf-8")
            (timeline / "asset-plan.json").write_text(json.dumps({"approved_assets": []}), encoding="utf-8")
            with patch("atom_media.hyperframes.require_premium_quality"):
                project, _data = finishing.build(timeline, [], root / "work", "signature", finishing.design_of(ROOT / "definitions" / "newsletter-video"), rules=profile["captions"], config=profile["layout"]["finishing"])
            script = root / "measure.js"
            script.write_text(END_CARD, encoding="utf-8")
            done = subprocess.run(["node", str(script), str(HYPERFRAMES_DIR / "node_modules" / "puppeteer"), str(project / "index.html")], capture_output=True, text=True, timeout=120, check=True)
        boxes = json.loads(done.stdout)
        self.assertLessEqual(boxes["h2"][1], boxes["art"][0], boxes)
        self.assertLessEqual(boxes["art"][1], boxes["post"][0], boxes)
        self.assertLessEqual(boxes["post"][1], 1560, boxes)


END_CARD = """
const puppeteer=require(process.argv[2]);
(async()=>{const browser=await puppeteer.launch({headless:true,args:['--allow-file-access-from-files']});
const page=await browser.newPage();await page.setViewport({width:1080,height:1920});
await page.goto('file://'+process.argv[3],{waitUntil:'networkidle0'});
console.log(JSON.stringify(await page.evaluate(()=>{window.__timelines['atom-newsletter-video'].seek(29);
const end=document.querySelector('.end'),base=end.offsetTop,out={};
for(const [name,q] of [['h2','h2'],['art','.art'],['post','.post']]){const e=end.querySelector(q);out[name]=[base+e.offsetTop,base+e.offsetTop+e.offsetHeight];}
return out;})));await browser.close();})();
"""


if __name__ == "__main__":
    unittest.main()
