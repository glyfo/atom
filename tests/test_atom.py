import base64
import http.client
import importlib.util
import io
import json
import socket
import shutil
import subprocess
import tempfile
import threading
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import ANY, Mock, patch

import atom_media.composition

import atom_cli.registry
import atom_capabilities.atom_server
import atom_cli.main
import atom_cli.server_tests
import atom_media.checks
import base64

class AtomTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()












    # -- the jobs of the server ----------------------------------------------------------------------------------------------














    def test_connect_only_validates_connection(self):
        client = Mock()
        connections = {"default": None, "nodes": {}}
        output = io.StringIO()
        with patch.object(atom_cli.main, "connection_url", return_value="http://192.168.1.50:9077"), patch.object(atom_cli.main, "pair_node", return_value="token"), patch.object(atom_cli.main, "AtomClient", return_value=client), patch.object(atom_cli.main, "keychain_store"), patch.object(atom_cli.main, "load_connections", return_value=connections), patch.object(atom_cli.main, "save_connections"), patch.object(atom_capabilities.atom_server, "check_image") as check_image, redirect_stdout(output):
            self.assertEqual(atom_cli.main.main(["connect", "alex-mac", "--code", "ABCDE-12345", "--host", "192.168.1.50"]), 0)
        self.assertEqual(output.getvalue(), "Connected to Atom server at http://192.168.1.50:9077.\nTest Atom Skills: atom test all\n")
        check_image.assert_not_called()

    def test_skill_test_waits_for_setup_before_validating(self):
        output = io.StringIO()
        client = Mock()
        with patch.object(atom_cli.main, "client_for", return_value=client), patch.object(atom_cli.main, "wait_until_ready") as wait, patch.object(atom_cli.main, "run_skill_test", return_value={"result": "passed"}), patch.object(atom_cli.main, "skill_test_summary", return_value="passed"), redirect_stdout(output):
            self.assertEqual(atom_cli.main.main(["test", "all", "--runs", "3"]), 0)
        wait.assert_called_once()
        self.assertEqual(wait.call_args.args, (client,))
        self.assertEqual(wait.call_args.kwargs["on_wait"], print)
        self.assertIn("Testing text, code, decision, extraction, and image inference with 3 quick runs.\n", output.getvalue())

    def test_client_uses_windows_ip_and_automatic_mac_name(self):
        with patch("builtins.input", return_value="192.168.1.50"):
            self.assertEqual(atom_capabilities.atom_server.connection_url(None, None, 9077), "http://192.168.1.50:9077")
        with patch.object(socket, "gethostname", return_value="alex-mac"):
            self.assertEqual(atom_capabilities.atom_server.default_client_name(), "alex-mac")

    def client_for_test(self):
        image = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 8).decode("ascii")

        def require(method, path, payload=None):
            if path == "/status":
                return {"server": {"version": "0.4.26"}, "capabilities": {name: "ready" for name in ("text", "code", "decision", "extraction", "image")}}
            if path == "/v1/chat/completions":
                prompt = payload["messages"][0]["content"]
                content = ("- Checkout was unavailable for 12 minutes.\n- 8% of payments were declined; retries recovered most orders.\n- No customer data was lost." if prompt.startswith("Summarize this incident") else 'from typing import Union\n\ndef square(number: Union[int, float]) -> int:\n    """Return the square of number."""\n    return number ** 2')
                return {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 19, "completion_tokens": 12, "total_tokens": 31, "source": "llama.cpp.usage"}}
            if path == "/decide":
                return {"model": "d1-3b", "status": "completed", "decisions": {"model": "d1-3b", "answers": {"refund": {"type": "noul", "noul": 0.55}}, "usage": {"input_tokens": 33, "output_tokens": 0, "source": "llama.cpp.systemone"}}}
            if path == "/extract":
                return {"model": "nuextract-2.0-2b", "status": "completed", "output": {"data": {"invoice_number": "1042", "vendor": "Acme", "total": 85.0}}}
            if path == "/skills/run" and payload.get("skill") == "image.generate":
                status, response = client.request("POST", path, payload)
                if status >= 300:
                    self.fail(f"Unexpected image skill failure: {response}")
                return response
            self.fail(f"Unexpected request: {method} {path}")

        client = Mock()
        client.require.side_effect = require
        def request(method, path, payload=None):
            if path == "/skills/run" and payload.get("skill") == "image.generate":
                return 200, {"profile": "z-image-turbo-q4", "data": [{"b64_json": image}], "execution": {"location": "windows-gpu"}}
            return self.fail(f"Unexpected request: {method} {path}")
        client.request.side_effect = request
        return client

    def test_skill_test_checks_five_paths_without_gpu_video(self):
        output_dir = self.workspace / "skill-test"
        client = self.client_for_test()
        progress = []
        report = atom_cli.server_tests.run_skill_test(client, output_dir, progress=progress.append)
        self.assertEqual(report["result"], "passed")
        self.assertEqual(report["profile"], "quick")
        self.assertEqual(report["runs"], 3)
        self.assertEqual(len(report["iterations"]), 3)
        for number, iteration in enumerate(report["iterations"], start=1):
            self.assertEqual(iteration["run"], number)
            self.assertEqual(list(iteration["checks"]), ["text", "code", "decision", "extraction", "image"])
            self.assertTrue((output_dir / f"run-{number}" / "image.png").is_file())
            self.assertFalse((output_dir / f"run-{number}" / "video-text.webm").exists())
            self.assertFalse((output_dir / f"run-{number}" / "video-image.webm").exists())
        manifest = json.loads((output_dir / "manifest.json").read_text())
        self.assertEqual(manifest["schema"], "atom.test.manifest/v1")
        self.assertEqual(manifest["result"], "passed")
        self.assertEqual(list(manifest["runs"][0]["artifacts"]), ["image"])
        self.assertTrue(manifest["runs"][0]["checks"]["text"]["checks"]["no_data_loss_preserved"])
        self.assertTrue(manifest["runs"][0]["checks"]["code"]["checks"]["square_examples"])
        self.assertTrue(manifest["runs"][0]["checks"]["extraction"]["checks"]["total"])
        trace = json.loads((output_dir / "trace.json").read_text())
        spans = trace["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.assertEqual(spans[0]["name"], "atom.test")
        self.assertEqual(spans[0]["status"]["code"], 1)
        self.assertEqual(len(spans), 16)
        self.assertTrue(all(span["traceId"] == report["trace_id"] for span in spans))
        self.assertTrue(all(span["status"]["code"] == 1 for span in spans[1:]))
        attributes = {item["key"]: item["value"] for item in spans[1]["attributes"]}
        self.assertEqual(attributes["atom.validation.status"]["stringValue"], "passed")
        self.assertEqual(attributes["gen_ai.usage.input_tokens"]["intValue"], "19")
        image_calls = [call for call in client.request.call_args_list if call.args[1] == "/skills/run"]
        self.assertEqual(len(image_calls), 3)
        self.assertFalse(any(call.args[1] == "/video" for call in client.require.call_args_list))
        self.assertTrue(all(call.args[2]["skill"] == "image.generate" for call in client.request.call_args_list))
        self.assertIn("Run 3/3", progress)
        self.assertIn("Inference validation passed", atom_cli.server_tests.skill_test_summary(report))

    def test_skill_test_command_prints_a_passing_report(self):
        output_dir = self.workspace / "skill-test-command"
        output = io.StringIO()
        with patch.object(atom_cli.main, "client_for", return_value=self.client_for_test()), patch.object(atom_cli.main, "wait_until_ready"), redirect_stdout(output):
            self.assertEqual(atom_cli.main.main(["test", "all", "--runs", "3", "--output-dir", str(output_dir)]), 0)
        self.assertIn("Testing text, code, decision, extraction, and image inference with 3 quick runs.", output.getvalue())
        self.assertIn("Inference validation passed", output.getvalue())
        self.assertIn(f"Test outputs: {output_dir}/run-1 through run-3", output.getvalue())
        self.assertIn(f"Manifest: {output_dir}/manifest.json", output.getvalue())

    def test_skill_test_command_uses_the_default_output_directory(self):
        client = self.client_for_test()
        with patch.object(atom_cli.main, "client_for", return_value=client), patch.object(atom_cli.main, "wait_until_ready"), patch.object(atom_cli.main, "run_skill_test", return_value={"result": "passed"}) as run:
            with patch.object(atom_cli.main, "skill_test_summary", return_value="passed"):
                self.assertEqual(atom_cli.main.main(["test", "all", "--runs", "3"]), 0)
        self.assertEqual(run.call_args.args, (client, Path("atom-skills-test"), 3))
        self.assertEqual(run.call_args.kwargs["progress"], print)
        self.assertEqual(run.call_args.kwargs["profile_name"], "quick")

    def test_prompt_to_motion_test_writes_a_pipeline_manifest(self):
        output_dir = self.workspace / "content-factory"
        run_dir = output_dir / "run-1"; run_dir.mkdir(parents=True)
        image_path, video_path = run_dir / "video.png", run_dir / "video.mp4"
        image_path.write_bytes(b"image"); video_path.write_bytes(b"video")
        video = {"path": str(video_path), "codec": "h264", "width": 1920, "height": 1080, "fps": 30, "sha256": "a" * 64}
        image = {"path": str(image_path), "sha256": "b" * 64}
        with patch.object(atom_cli.server_tests, "generate_image", return_value={"file": str(image_path), "profile": "z-image-turbo-q4"}), patch.object(atom_cli.server_tests, "generate_image_to_motion", return_value={"status": "succeeded", "skill": "image-to-motion", "image": image, "video": video, "provenance": {"motion_version": "0.1.1"}}):
            report = atom_cli.server_tests.run_prompt_to_motion_test(self.client_for_test(), output_dir)
        self.assertEqual(report["pipeline"], ["prompt-to-image", "image-to-motion"])
        self.assertEqual(json.loads((output_dir / "manifest.json").read_text())["schema"], "atom.skill.test/v1")

    def test_skills_status_combines_remote_and_local_requirements(self):
        client = Mock(); client.require.return_value = {"capabilities": {"image": "ready"}}
        with patch.object(atom_media.composition, "local_motion_skill_status", return_value={"status": "ready", "location": "mac", "requirements": {"ffmpeg": True, "ffprobe": True}}):
            report = atom_cli.main.skills_status(client)
        self.assertEqual(report["skills"]["prompt-to-image"]["status"], "ready")
        self.assertEqual(report["skills"]["script-to-captions"]["location"], "mac")

    def test_skills_test_runs_the_prompt_to_motion_sequence(self):
        output_dir = self.workspace / "skills-test"
        output = io.StringIO()
        report = {"result": "passed", "pipeline": ["prompt-to-image", "image-to-motion"]}
        with patch.object(atom_cli.main, "client_for", return_value=self.client_for_test()), patch.object(atom_cli.main, "wait_until_ready"), patch.object(atom_cli.main, "run_prompt_to_motion_test", return_value=report) as run, redirect_stdout(output):
            self.assertEqual(atom_cli.main.main(["test", "prompt-to-motion", "--output-dir", str(output_dir)]), 0)
        self.assertEqual(run.call_args.args, (ANY, output_dir))
        self.assertIn("prompt-to-image", output.getvalue())

    def test_local_caption_and_linkedin_plan_skills_write_contract_outputs(self):
        captions_input = self.workspace / "cues.json"
        captions_output = self.workspace / "captions.srt"
        captions_input.write_text(json.dumps({"cues": [
            {"start_seconds": 0, "end_seconds": 1.2, "text": "First line"},
            {"start_seconds": 1.2, "end_seconds": 2.5, "text": "Second line"},
        ]}))
        captions = atom_media.checks.script_to_captions(captions_input, captions_output)
        self.assertEqual(captions["cues"], 2)
        self.assertIn("00:00:00,000 --> 00:00:01,200", captions_output.read_text())

        plan_input = self.workspace / "scenes.json"
        plan_output = self.workspace / "render-plan.json"
        plan_input.write_text(json.dumps({"scenes": [
            {"video": "scene-01.mp4", "duration_seconds": 2.5},
        ], "captions": str(captions_output)}))
        plan = atom_media.checks.linkedin_render_plan(plan_input, plan_output)
        written_plan = json.loads(plan_output.read_text())
        self.assertEqual(plan["scenes"], 1)
        self.assertEqual(written_plan["format"], {"width": 1080, "height": 1920, "fps": 30})

    def test_local_skill_cli_runs_without_an_atom_connection(self):
        source = self.workspace / "cues.json"
        destination = self.workspace / "captions.srt"
        source.write_text(json.dumps({"cues": [
            {"start_seconds": 0, "end_seconds": 1, "text": "Local only"},
        ]}))
        output = io.StringIO()
        with patch.object(atom_cli.main, "client_for") as client_for, redirect_stdout(output):
            self.assertEqual(atom_cli.main.main([
                "skill", "script-to-captions", "--input", str(source), "--output", str(destination),
            ]), 0)
        client_for.assert_not_called()
        self.assertEqual(json.loads(output.getvalue())["skill"], "script-to-captions")

    def test_audio_mix_cli_dispatches_to_the_local_mixer(self):
        output = io.StringIO()
        report = {"status": "succeeded", "skill": "audio-mix", "output": "mixed.mp4"}
        with patch.object(atom_cli.main, "client_for") as client_for, patch.object(atom_cli.registry, "mix_audio", return_value=report) as mixer, redirect_stdout(output):
            self.assertEqual(atom_cli.main.main([
                "skill", "audio-mix", "--input", "silent.mp4", "--voice", "voice.wav", "--output", "mixed.mp4",
            ]), 0)
        client_for.assert_not_called()
        mixer.assert_called_once_with(Path("silent.mp4"), Path("voice.wav"), Path("mixed.mp4"), music=None, duration_policy="strict", music_gain=0.16)
        self.assertEqual(json.loads(output.getvalue()), report)

    def test_scene_compose_retries_once_after_source_validation_failure(self):
        source = "A study followed 120 teams. Written notes reduced unresolved tickets by 28%. The report recommends measuring shift overlap."
        newsletter = self.workspace / "newsletter.md"
        newsletter.write_text(source, encoding="utf-8")
        output_dir = self.workspace / "composed"
        invalid = json.dumps({
            "title": "A short story", "hook": "A useful finding", "narration": "A study found a useful change.", "closing_cta": "Review the data.",
            "scenes": [
                {"narration": "A study followed 120 teams.", "source_quotes": [], "visual_mode": "typography"},
                {"narration": "Written notes reduced unresolved tickets by 28%.", "source_quotes": ["Written notes reduced unresolved tickets by 28%."], "visual_mode": "typography"},
                {"narration": "The report recommends measuring shift overlap.", "source_quotes": ["The report recommends measuring shift overlap."], "visual_mode": "typography"},
            ],
        })
        valid = json.dumps({
            "title": "A short story", "hook": "A useful finding", "narration": "A study found a useful change.", "closing_cta": "Review the data.",
            "scenes": [
                {"narration": "A study followed 120 teams.", "source_quotes": ["A study followed 120 teams."], "visual_mode": "typography"},
                {"narration": "Written notes reduced unresolved tickets by 28%.", "source_quotes": ["Written notes reduced unresolved tickets by 28%."], "visual_mode": "typography"},
                {"narration": "The report recommends measuring shift overlap.", "source_quotes": ["The report recommends measuring shift overlap."], "visual_mode": "typography"},
            ],
        })
        output = io.StringIO()
        with patch.object(atom_cli.registry, "client_for", return_value=Mock()), patch.object(atom_media.composition, "generate_text", side_effect=[
            {"model": "lfm3-1.7b", "output": {"text": invalid}, "usage": {"total_tokens": 10}},
            {"model": "lfm3-1.7b", "output": {"text": valid}, "usage": {"total_tokens": 12}},
        ]) as generate, redirect_stdout(output):
            self.assertEqual(atom_cli.main.main([
                "skill", "scene-compose", "--newsletter", str(newsletter), "--style", "data-newsroom", "--duration", "30", "--output-dir", str(output_dir),
            ]), 0)
        self.assertEqual(generate.call_count, 2)
        self.assertIn("validator rejected", generate.call_args.args[1].lower())
        draft = json.loads((output_dir / "draft.json").read_text(encoding="utf-8"))
        self.assertEqual(len(draft["generation_attempts"]), 2)
        self.assertEqual(draft["generation_attempts"][0]["validation_error"], "Scene 1 requires exact supporting excerpts in source_quotes")
        self.assertIsNone(draft["generation_attempts"][1]["validation_error"])
        self.assertTrue((output_dir / "manifest.json").is_file())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg and ffprobe are required")
    def test_local_audio_and_video_skills_inspect_generated_media(self):
        media = self.workspace / "sample.mp4"
        command = [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=black:s=320x240:d=1",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-shortest",
            "-c:v", "libx264", "-c:a", "aac", str(media),
        ]
        subprocess.run(command, capture_output=True, text=True, check=True)
        audio = atom_media.checks.inspect_audio(media)
        video = atom_media.checks.validate_video(media)
        self.assertEqual(audio["channels"], 1)
        self.assertEqual(video["width"], 320)
        self.assertTrue(video["has_audio"])

    def test_skill_test_benchmark_is_image_focused_and_never_requests_gpu_video(self):
        client = self.client_for_test()
        report = atom_cli.server_tests.run_skill_test(client, self.workspace / "benchmark", runs=1, profile_name="benchmark")
        self.assertEqual(report["workloads"]["image"], "Himalayan expedition film still, 1024x576, 12 steps")
        self.assertEqual(set(report["workloads"]), {"text", "code", "decision", "extraction", "image"})
        image_call = next(call for call in client.request.call_args_list if call.args[1] == "/skills/run")
        image_input = image_call.args[2]["input"]
        self.assertEqual(image_input["width"], 1024)
        self.assertEqual(image_input["height"], 576)
        self.assertEqual(image_input["steps"], 12)
        self.assertFalse(any(call.args[1] == "/video" for call in client.require.call_args_list))
        summary = atom_cli.server_tests.skill_test_summary(report)
        self.assertIn("Single end-to-end measurement.", summary)
        self.assertNotIn("median", summary)

    def test_skill_test_check_rejects_an_invalid_run_count(self):
        with self.assertRaisesRegex(atom_capabilities.atom_server.AtomClientError, "between 1 and 10"):
            atom_cli.server_tests.run_skill_test(self.client_for_test(), self.workspace / "skill-test", 0)

    def test_skill_test_preflight_rejects_old_server_before_gpu_requests(self):
        client = self.client_for_test()
        client.require.side_effect = lambda method, path, payload=None: {"server": {"version": "0.4.21"}, "capabilities": {}} if path == "/status" else self.fail(f"Unexpected inference request: {path}")
        output_dir = self.workspace / "old-server"
        with self.assertRaisesRegex(atom_capabilities.atom_server.AtomClientError, "Install server 0.4.26"):
            atom_cli.server_tests.run_skill_test(client, output_dir, runs=1)
        self.assertFalse(any(call.args[1] in ("/image", "/video", "/decide", "/extract") for call in client.require.call_args_list))
        manifest = json.loads((output_dir / "manifest.json").read_text())
        self.assertEqual(manifest["result"], "failed")
        trace = json.loads((output_dir / "trace.json").read_text())
        self.assertEqual(trace["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["status"]["code"], 2)

    def test_the_preflight_accepts_an_idle_capability_and_still_refuses_a_blocked_one(self):
        def client_with(**capabilities):
            client = Mock()
            client.require.return_value = {"server": {"version": "0.6.2"}, "capabilities": {"text": "ready", "code": "ready", "decision": "ready", "extraction": "ready", "image": "ready", **capabilities}}
            return client

        atom_cli.server_tests.preflight_skill_test(client_with(text="idle", code="idle", decision="idle", extraction="idle"))
        with self.assertRaisesRegex(atom_capabilities.atom_server.AtomClientError, "not ready: image"):
            atom_cli.server_tests.preflight_skill_test(client_with(image="blocked"))

    def test_skill_test_evaluators_reject_incorrect_code_and_extraction(self):
        code = atom_cli.server_tests.evaluate_test_output("code", {"output": {"text": "def square(value):\n    return value + value"}})
        self.assertFalse(code["passed"])
        self.assertFalse(code["checks"]["square_examples"])
        fenced_code = atom_cli.server_tests.evaluate_test_output("code", {"output": {"text": '```python\nfrom typing import Union\n\ndef square(number: Union[int, float]) -> int:\n    """Return a square."""\n    return number ** 2\n```'}})
        self.assertTrue(fenced_code["passed"])
        extraction = atom_cli.server_tests.evaluate_test_output("extraction", {"status": "completed", "output": {"data": {"invoice_number": "1042", "vendor": "Acme", "total": 84}}})
        self.assertFalse(extraction["passed"])
        self.assertFalse(extraction["checks"]["total"])

    def test_text_evaluator_rejects_missing_incident_facts(self):
        result = atom_cli.server_tests.evaluate_test_output("text", {"output": {"text": "- Checkout was down.\n- Payments recovered.\n- Everything is okay."}})
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["duration_preserved"])
        self.assertFalse(result["checks"]["payment_impact_preserved"])
        localized_spacing = atom_cli.server_tests.evaluate_test_output("text", {"output": {"text": "- Checkout was down for 12 minutes.\n- 8\u202f% of payments were declined; retries recovered most orders.\n- No customer data was lost."}})
        self.assertTrue(localized_spacing["passed"])
        restored_orders = atom_cli.server_tests.evaluate_test_output("text", {"output": {"text": "- Checkout was down for 12 minutes.\n- 8% of payments failed.\n- Retries restored most orders; no customer data was lost."}})
        self.assertTrue(restored_orders["passed"])

    def test_newsletter_drafting_disables_lfm_thinking_and_sets_output_budget(self):
        client = Mock()
        client.require.return_value = {"choices": [{"message": {"content": "{}"}}], "usage": {}}
        atom_capabilities.atom_server.generate_text(client, "Draft storyboard", max_tokens=2048, chat_template_kwargs={"enable_thinking": False})
        payload = client.require.call_args.args[2]
        self.assertEqual(payload["max_tokens"], 2048)
        self.assertEqual(payload["chat_template_kwargs"], {"enable_thinking": False})

    def test_decision_evaluator_accepts_system_one_noul_probability(self):
        result = {"status": "completed", "decisions": {"model": "d1-3b", "answers": {"refund": {"type": "noul", "noul": 0.5499484318099588}}}}
        evaluation = atom_cli.server_tests.evaluate_test_output("decision", result)
        self.assertTrue(evaluation["passed"])
        self.assertTrue(evaluation["checks"]["refund_decision_present"])

    def test_skill_test_check_writes_a_trace_and_manifest_when_a_check_fails(self):
        output_dir = self.workspace / "failed-test"
        client = self.client_for_test()
        def fail_inference(method, path, payload=None):
            if path == "/status":
                return {"server": {"version": "0.4.26"}, "capabilities": {name: "ready" for name in ("text", "code", "decision", "extraction", "image")}}
            raise atom_capabilities.atom_server.AtomClientError("text runtime unavailable")
        client.require.side_effect = fail_inference
        with self.assertRaisesRegex(atom_capabilities.atom_server.AtomClientError, "text runtime unavailable"):
            atom_cli.server_tests.run_skill_test(client, output_dir, runs=1)
        manifest = json.loads((output_dir / "manifest.json").read_text())
        self.assertEqual(manifest["schema"], "atom.test.manifest/v1")
        self.assertEqual(manifest["result"], "failed")
        self.assertEqual(manifest["error"]["message"], "text runtime unavailable")
        trace = json.loads((output_dir / "trace.json").read_text())
        spans = trace["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.assertEqual(spans[0]["status"]["code"], 2)
        self.assertEqual(spans[1]["status"]["code"], 2)

    def test_skill_test_trace_keeps_model_output_when_quality_validation_fails(self):
        output_dir = self.workspace / "decision-failure"
        client = self.client_for_test()
        def require(method, path, payload=None):
            if path == "/status":
                return {"server": {"version": "0.4.26"}, "capabilities": {name: "ready" for name in ("text", "code", "decision", "extraction", "image")}}
            if path == "/v1/chat/completions":
                prompt = payload["messages"][0]["content"]
                content = ("- Checkout was unavailable for 12 minutes.\n- 8% of payments were declined; retries recovered most orders.\n- No customer data was lost." if prompt.startswith("Summarize this incident") else 'def square(number: int | float) -> int | float:\n    """Return the square of a number."""\n    return number * number')
                return {"choices": [{"message": {"content": content}}]}
            if path == "/decide":
                return {"model": "d1-3b", "status": "completed", "decisions": {"refund": "uncertain"}}
            return client.require(method, path, payload)
        client.require.side_effect = require
        with self.assertRaisesRegex(atom_capabilities.atom_server.AtomClientError, "refund_decision_present"):
            atom_cli.server_tests.run_skill_test(client, output_dir, runs=1)
        trace = json.loads((output_dir / "trace.json").read_text())
        spans = trace["resourceSpans"][0]["scopeSpans"][0]["spans"]
        decision_span = next(span for span in spans if span["name"] == "gen_ai.decision")
        attributes = {item["key"]: item["value"] for item in decision_span["attributes"]}
        self.assertIn('"refund": "uncertain"', attributes["gen_ai.output.messages"]["stringValue"])
        self.assertEqual(attributes["atom.validation.status"]["stringValue"], "failed")












































    def test_the_readme_and_the_homebrew_validation(self):
        root = Path(__file__).resolve().parents[1]
        readme = (root / "README.md").read_text()
        homebrew_validation = (root / "scripts" / "validate-homebrew-link.sh").read_text()
        self.assertIn("glyfo/atom-server", readme)
        self.assertNotIn("Atom 0.1", readme)
        self.assertIn("## Test Skills", readme)
        self.assertIn("homebrew-atom", readme)
        self.assertIn("atom test all", readme)
        self.assertIn("`atom-cli`", readme)
        self.assertIn("`atom-server`", readme)
        self.assertIn("Apache License 2.0", readme)
        self.assertIn('brew install "$formula"', homebrew_validation)
        self.assertIn('test "$binary" = "$expected_binary"', homebrew_validation)
        self.assertIn('test "$(atom --version)" = "atom-cli $expected_version"', homebrew_validation)











    def test_gpu_test_output_rejects_file_and_nonempty_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            file_path = root / "output"
            file_path.write_text("file")
            with self.assertRaises(atom_capabilities.atom_server.AtomClientError):
                atom_cli.server_tests._outside_atom_checkout(file_path)
            nonempty = root / "nonempty"
            nonempty.mkdir()
            (nonempty / "existing.txt").write_text("existing")
            with self.assertRaises(atom_capabilities.atom_server.AtomClientError):
                atom_cli.server_tests._outside_atom_checkout(nonempty)

    def test_gpu_snapshot_trace_does_not_encode_missing_measurements_as_zero(self):
        span = atom_cli.server_tests._snapshot_span("a" * 32, "b" * 16, 1, 2, "snapshot", {"gpu": {"available": False}, "bootstrap": {"status": "unknown"}})
        attributes = {item["key"]: item["value"] for item in span["attributes"]}
        self.assertEqual(attributes["atom.gpu.available"], {"boolValue": False})
        self.assertNotIn("atom.gpu.memory_total_mb", attributes)
        self.assertNotIn("atom.gpu.memory_free_mb", attributes)
        self.assertNotIn("atom.bootstrap.elapsed_ms", attributes)


if __name__ == "__main__":
    unittest.main()
