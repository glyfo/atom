"""Pictures made ahead of time: the GPU node draws while the rest of the production is still deciding."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from atom_media import assets, image_cache


class CacheCase(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        patcher = mock.patch.dict(os.environ, {"ATOM_IMAGE_CACHE": str(Path(self.directory.name) / "cache")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = Path(self.directory.name)

    def picture(self, name: str = "p.png") -> Path:
        path = self.root / name
        Image.new("RGB", (8, 8), (120, 30, 30)).save(path)
        return path


class ImageCacheTests(CacheCase):
    def test_the_first_seed_comes_from_the_prompt_and_the_key_from_everything_that_makes_the_picture(self) -> None:
        self.assertEqual(image_cache.first_seed("a hall"), image_cache.first_seed("a hall"))
        self.assertNotEqual(image_cache.first_seed("a hall"), image_cache.first_seed("a shelf"))
        base = image_cache.key("a hall", 1280, 1920, 28, 5)
        self.assertNotEqual(base, image_cache.key("a hall", 1280, 1920, 16, 5))
        self.assertNotEqual(base, image_cache.key("a hall", 1280, 1920, 28, 6))

    def test_a_picture_appears_whole_and_is_found_by_its_key(self) -> None:
        self.assertIsNone(image_cache.get("k"))
        image_cache.put("k", self.picture())
        self.assertTrue(image_cache.get("k").is_file())  # type: ignore[union-attr]

    def test_two_writers_of_the_same_picture_do_not_break_each_other_and_a_cache_that_cannot_write_does_not_fail(self) -> None:
        import threading
        source = self.picture()
        errors: list[BaseException] = []

        def keep() -> None:
            try:
                for _ in range(40):
                    image_cache.put("same", source)
            except BaseException as error:  # noqa: BLE001
                errors.append(error)

        threads = [threading.Thread(target=keep) for _ in range(4)]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        self.assertEqual([], errors)
        self.assertIsNotNone(image_cache.get("same"))
        with mock.patch.object(image_cache.shutil, "copyfile", side_effect=OSError("disk full")):
            image_cache.put("other", source)  # no exception
        self.assertIsNone(image_cache.get("other"))

    def test_what_the_node_said_about_the_gpu_is_kept_beside_the_picture_that_was_made_ahead(self) -> None:
        image_cache.put("warm", self.picture(), 150.0, {"gpu": {"peak_temperature_c": 81.0, "throttle_reasons_seen": ["software_power_cap"]}})
        self.assertEqual(150.0, image_cache.seconds_of("warm"))
        self.assertEqual(81.0, image_cache.meta_of("warm")["execution"]["gpu"]["peak_temperature_c"])
        self.assertEqual({}, image_cache.meta_of("never-made"))

    def test_a_picture_in_the_making_is_waited_for_and_one_that_nobody_makes_is_not(self) -> None:
        self.assertIsNone(image_cache.wait_for("nobody", 0.2))
        image_cache.directory().mkdir(parents=True)
        image_cache.pending("coming").write_text("1")
        image_cache.put("coming", self.picture())
        self.assertIsNotNone(image_cache.wait_for("coming", 0.2))
        image_cache.pending("later").write_text("1")
        self.assertIsNone(image_cache.wait_for("later", 0.1))  # waited, and it did not come: the Stage draws it

    def test_the_worker_is_started_only_for_pictures_that_are_neither_there_nor_in_the_making(self) -> None:
        items = [{"prompt": "one", "width": 8, "height": 8, "steps": 1, "seed": 1}, {"prompt": "two", "width": 8, "height": 8, "steps": 1, "seed": 2}]
        image_cache.put(image_cache.key("one", 8, 8, 1, 1), self.picture())
        with mock.patch.object(image_cache.subprocess, "Popen") as popen:
            self.assertIsNotNone(image_cache.start(items))
        self.assertEqual(1, popen.call_count)
        self.assertTrue(image_cache.in_the_making(image_cache.key("two", 8, 8, 1, 2)))
        with mock.patch.object(image_cache.subprocess, "Popen") as popen:
            self.assertIsNone(image_cache.start(items))  # everything is there or claimed: nothing to start
        popen.assert_not_called()

    def test_without_being_asked_nothing_is_cached(self) -> None:
        with mock.patch.dict(os.environ, {"ATOM_IMAGE_CACHE": "", "ATOM_IMAGE_PREFETCH": ""}):
            image_cache.put("k", self.picture())
            self.assertIsNone(image_cache.get("k"))
            self.assertIsNone(image_cache.start([{"prompt": "x", "width": 8, "height": 8, "steps": 1, "seed": 1}]))


class PrefetchItemsTests(unittest.TestCase):
    PROFILE = {"quality": {"id": "premium"}, "imagery": {"prompt_rules": ["motivated light"], "art_direction_prefix": "Art direction: ", "prompt_suffix": "No words."}}

    def test_the_pictures_to_make_ahead_are_those_of_the_scenes_that_need_one_and_of_the_bookends(self) -> None:
        blueprint = {"scenes": [{"id": "a", "visual_mode": "generated_image", "asset_required": True, "image_prompt": "a hall"}, {"id": "b", "visual_mode": "data_graphic"},
                                {"id": "c", "visual_mode": "generated_image", "asset_required": False, "image_prompt": "a shelf"}],
                     "bookend_assets": {"hook": {"image_prompt": "a wide hall"}, "cta": {"image_prompt": "a lamp"}}}
        items = assets.prefetch_items(blueprint, self.PROFILE)
        self.assertEqual(3, len(items))
        self.assertTrue(items[0]["prompt"].startswith("a hall\nArt direction: motivated light"))
        self.assertEqual((1088, 1920, 28), (items[0]["width"], items[0]["height"], items[0]["steps"]))
        profile = {**self.PROFILE, "quality_policy": {"image_width": 1024, "image_height": 1792, "image_steps": 20}}  # the quality profile decides
        self.assertEqual((1024, 1792, 20), tuple(assets.prefetch_items({"scenes": [{"id": "a", "visual_mode": "generated_image", "asset_required": True, "image_prompt": "a hall"}]}, profile)[0][key] for key in ("width", "height", "steps")))
        self.assertEqual(image_cache.first_seed(items[0]["prompt"]), items[0]["seed"])

    def test_only_the_premium_profile_is_drawn_ahead(self) -> None:
        self.assertEqual([], assets.prefetch_items({"scenes": [{"id": "a", "visual_mode": "generated_image", "asset_required": True, "image_prompt": "x"}]}, {"quality": {"id": "other"}}))


if __name__ == "__main__":
    unittest.main()
