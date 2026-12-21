"""`atom node` says what the server offers and what the Lines take from it; `atom factory usage` says how much of it a production took."""

import json
import tempfile
import unittest
from pathlib import Path

from atom_cli import node_guide
from factory_adapters import usage

STATUS = {"server": {"status": "running", "version": "0.6.4", "address": "http://node:9077"}, "power": {"keep_awake": True},
          "inference": {"text_acceleration": {"device": "RTX", "offloaded_layers": "25/25"}}, "activity": {"jobs": [], "gpu": {"queued_images": 0, "active_images": 1}},
          "capabilities": {"text": "idle", "code": "idle", "decision": "idle", "extraction": "idle", "image": "ready", "video": "ready", "text_to_video": "ready", "image_to_video": "ready"},
          "services": {"hyperframes": {"status": "ready"}}}


class NodeGuideTests(unittest.TestCase):
    def test_every_capability_that_the_server_reports_is_in_the_guide(self) -> None:
        self.assertEqual(set(), (set(STATUS["capabilities"]) | {"hyperframes"}) - set(node_guide.GUIDE))

    def test_the_report_puts_what_the_lines_use_first_and_names_what_they_do_not(self) -> None:
        text = node_guide.render(STATUS)
        self.assertLess(text.index("image  ["), text.index("text  ["))
        self.assertLess(text.index("hyperframes  ["), text.index("decision  ["))
        self.assertIn("Not used by any Line yet:", text)
        self.assertIn("1 being drawn", text)

    def test_a_capability_that_this_cli_does_not_know_is_said_to_be_unknown_and_not_hidden(self) -> None:
        text = node_guide.render({**STATUS, "capabilities": {**STATUS["capabilities"], "audio": "ready"}})
        self.assertIn("audio  [ready]", text)
        self.assertIn("does not know the capability", text)


class GpuHealthTests(unittest.TestCase):
    def test_the_seconds_of_the_node_are_the_ones_that_the_server_says_and_not_a_difference_of_two_clocks(self) -> None:
        from atom_capabilities.providers import _node_seconds
        self.assertEqual(204.3, _node_seconds({"run_seconds": 204.34, "started_at": 10.0, "finished_at": 12.0}))
        self.assertEqual(2.0, _node_seconds({"started_at": 10.0, "finished_at": 12.0}))  # a server before 0.6.5
        self.assertIsNone(_node_seconds({}))

    def test_how_the_gpu_was_is_written_in_the_event_of_the_picture_and_a_server_that_does_not_say_leaves_it_out(self) -> None:
        from atom_media.assets import _gpu_of
        said = _gpu_of({"execution": {"gpu": {"peak_temperature_c": 86.0, "mean_sm_clock_mhz": 1200, "max_sm_clock_mhz": 2100, "max_power_w": 95.0, "peak_utilization_gpu_percent": 99, "throttle_reasons_seen": ["software_thermal_slowdown"]}}})
        self.assertEqual({"gpu_peak_temperature_c": 86.0, "gpu_mean_clock_mhz": 1200, "gpu_max_clock_mhz": 2100, "gpu_max_power_w": 95.0, "gpu_peak_utilization": 99, "gpu_slowed_by": "software_thermal_slowdown"}, said)
        self.assertEqual({}, _gpu_of({}))

    def test_the_report_of_the_node_says_how_the_gpu_is_now_and_that_an_old_server_does_not_say(self) -> None:
        text = node_guide.render({**STATUS, "gpu": {"temperature_c": 83.0, "power_w": 70.0, "sm_clock_mhz": 1100.0, "max_sm_clock_mhz": 2100.0, "throttle_reasons": ["software_power_cap"]}})
        self.assertIn("GPU now: 83 C, 70 W, clock 1100 of 2100 MHz, slowed by: software_power_cap", text)
        self.assertIn("GPU telemetry: not in this server", node_guide.render(STATUS))


class UsageTests(unittest.TestCase):
    def test_the_seconds_of_the_node_and_the_calls_of_claude_are_counted_by_stage_and_purpose(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            production = Path(directory) / "p"
            events = production / "records" / "run-a" / "events" / "assets.produce"
            events.mkdir(parents=True)
            (events / "001.json").write_text(json.dumps([{"name": "image.attempt", "attributes": {"elapsed_ms": 150000}}, {"name": "image.attempt", "attributes": {"elapsed_ms": 50000}},
                                                         {"name": "claude.call", "attributes": {"purpose": "image.review", "cost_usd": 0.05, "seconds": 6.0}}]))
            render = production / "records" / "run-b" / "events" / "video.render"
            render.mkdir(parents=True)
            (render / "001.json").write_text(json.dumps([{"name": "render.provider", "attributes": {"provider": "remote.gpu", "purpose": "master", "render_elapsed_ms": 100000}},
                                                         {"name": "render.provider", "attributes": {"provider": "local.cpu", "purpose": "preview", "render_elapsed_ms": 9000}}]))
            attempt = production / "records" / "run-a" / "records" / "attempt" / "assets.produce"
            attempt.mkdir(parents=True)
            (attempt / "000001.json").write_text(json.dumps({"executors": [{"executor": "logic"}], "started_at": "2026-01-01T00:00:00Z", "ended_at": "2026-01-01T00:10:00Z"}))
            report = usage.usage(production)
        self.assertEqual({"pictures": 200.0}, report["node"]["assets.produce"])
        self.assertEqual({"render (master)": 100.0}, report["node"]["video.render"])  # a render on the Mac is not time of the node
        self.assertEqual(300, report["node_seconds"])
        self.assertEqual(600, report["work_seconds"])
        self.assertEqual(0.5, report["node_share"])
        self.assertEqual(1, report["claude_calls"]["image.review"]["calls"])
        self.assertIn("assets.produce: pictures 200 s", usage.render(report))


if __name__ == "__main__":
    unittest.main()
