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

MODULE = Path(__file__).resolve().parents[1] / "atom.py"
SPEC = importlib.util.spec_from_file_location("atom", MODULE)
atom = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(atom)


class AtomTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name)
        atom.initialize_workspace(self.workspace)
        config = atom.load_config(self.workspace)
        config["host"] = "127.0.0.1"
        config["port"] = 0
        config["runtime"]["endpoint"] = "http://127.0.0.1:8080"
        atom.atomic_write(self.workspace / "atom.json", config)
        code, _ = atom.create_pairing(self.workspace)
        self.token, _ = atom.consume_pairing(self.workspace, code, "test-client", "127.0.0.1")
        self.server = None
        self.thread = None

    def start_server(self):
        if self.server:
            return
        try:
            self.server = atom.AtomHTTPServer(("127.0.0.1", 0), self.workspace)
        except PermissionError:
            self.skipTest("The execution sandbox does not allow localhost socket binding")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join()
        self.temp.cleanup()

    def request(self, method, path, body=None, token=True):
        self.start_server()
        headers = {}
        if token:
            headers["Authorization"] = "Bearer " + self.token
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, json.loads(data)

    def test_initializes_config_and_credentials_without_overwriting(self):
        config = atom.load_config(self.workspace)
        self.assertEqual(config["id"], "atom-01")
        self.assertEqual(atom.bundled_config()["host"], "0.0.0.0")
        self.assertEqual(atom.bundled_config()["port"], 9077)
        self.assertEqual(atom.bundled_config()["default_model"], "lfm3-1.7b")
        credentials = self.workspace / "credentials.json"
        before = credentials.read_text()
        atom.initialize_workspace(self.workspace)
        self.assertEqual(before, credentials.read_text())

    def test_server_message_shows_the_ip_requested_by_connect(self):
        config = atom.load_config(self.workspace)
        config["host"] = "0.0.0.0"
        config["port"] = 9077
        with patch.object(atom, "mac_connection_urls", return_value=["http://192.168.1.50:9077"]):
            message = atom.server_message(config, self.workspace)
        self.assertEqual(message, "Windows server IP: 192.168.1.50\nCreate a code: atom pair")
        self.assertIn("Create a code: atom pair", message)
        self.assertNotIn("Authentication:", message)
        self.assertNotIn("Glyfo", message)

    def test_remote_skill_catalog_reports_server_execution_locations(self):
        self.start_server()
        rendering = {"providers": {"remote.cpu": {"status": "ready"}, "remote.gpu": {"status": "ready"}}}
        with patch.object(atom, "image_probe", return_value={}), patch.object(self.server, "graphics_status", return_value={"status": "ready", "gpu_accelerated": True}), patch.object(self.server.hyperframes, "status", return_value=rendering):
            status, body = self.request("GET", "/skills")
        self.assertEqual(status, 200)
        catalog = {item["id"]: item for item in body["skills"]}
        self.assertEqual(catalog["image.generate"]["location"], "windows-gpu")
        self.assertEqual(catalog["motion.typography"]["location"], "windows-cpu")
        self.assertEqual(catalog["motion.image"]["location"], "windows-gpu")

    def test_capabilities_advertise_remote_skill_and_gpu_diagnostics(self):
        status, body = self.request("GET", "/capabilities")
        self.assertEqual(status, 200)
        endpoints = body["endpoints"]
        self.assertEqual(endpoints["skills"], "GET /skills")
        self.assertEqual(endpoints["skill_execution"], "POST /skills/run")
        self.assertEqual(endpoints["gpu_graphics_status"], "GET /graphics/status")
        self.assertEqual(body["remote_skills"]["execution_host"], "atom-server")

    def test_remote_motion_timeline_skill_runs_on_server(self):
        project = {"title": "Test", "fps": 30, "target_duration_seconds": 1, "scenes": [{"id": "s1", "duration_seconds": 1, "headline": "A clear title", "kind": "opening", "layout": "hero-image"}]}
        status, body = self.request("POST", "/skills/run", json.dumps({"skill": "motion.typography", "input": {"project": project, "config": {}}}))
        self.assertEqual(status, 200)
        self.assertEqual(body["execution"]["host"], "atom-server")
        self.assertEqual(body["execution"]["location"], "windows-cpu")
        self.assertEqual(body["output"]["motion_plan"]["schema"], "atom.motion-plan/v1")
        self.assertIn("motion.typography", body["output"]["motion_plan"]["components"])

    def test_remote_gpu_image_skill_reports_server_gpu_execution(self):
        image = {"status": "completed", "profile": "z-image-turbo-q4", "data": [{"b64_json": "encoded"}], "gpu_metrics": {"available": True, "samples": 2}, "resource_policy": {"text_runtime_release": {"stopped": True, "elapsed_ms": 50}, "free_memory_before_generation_mb": 3100}}
        with patch.object(atom.AtomHandler, "_generate_image", return_value=image):
            status, body = self.request("POST", "/skills/run", json.dumps({"skill": "image.generate", "input": {"prompt": "A test image"}}))
        self.assertEqual(status, 200)
        self.assertEqual(body["execution"]["location"], "windows-gpu")
        self.assertEqual(body["execution"]["backend"], "stable-diffusion.cpp/cuda")
        self.assertEqual(body["execution"]["gpu"]["samples"], 2)
        self.assertTrue(body["execution"]["resource_policy"]["text_runtime_release"]["stopped"])

    def test_remote_gpu_motion_skill_reports_hardware_backend(self):
        import server_graphics
        result = {"status": "completed", "artifact": {"name": "frames.zip", "data_b64": "eA=="}, "execution": {"location": "windows-gpu", "backend": "WebGL2/ANGLE-D3D11", "gpu_renderer": "NVIDIA RTX"}, "manifest": {"schema": "atom.graphics-motion/v1"}}
        with patch.object(server_graphics, "render_image_motion", return_value=result), patch.object(atom, "nvidia_info", return_value={"available": True, "name": "NVIDIA RTX", "memory_total_mb": 8000, "memory_free_mb": 7000, "driver_version": "1", "utilization_gpu_percent": 50, "memory_used_mb": 1000}):
            status, body = self.request("POST", "/skills/run", json.dumps({"skill": "motion.image", "input": {}}))
        self.assertEqual(status, 200)
        self.assertEqual(body["execution"]["backend"], "WebGL2/ANGLE-D3D11")
        self.assertEqual(body["execution"]["gpu_metrics"]["name"], "NVIDIA RTX")

    def test_a_large_response_is_delivered_whole_and_a_logged_line_says_so(self):
        image = {"status": "completed", "profile": "p", "data": [{"b64_json": "A" * (2 * 1024 * 1024)}], "gpu_metrics": {}, "resource_policy": {}}
        with patch.object(atom.AtomHandler, "_generate_image", return_value=image), patch.object(atom, "log_event") as log:
            status, body = self.request("POST", "/skills/run", json.dumps({"skill": "image.generate", "input": {"prompt": "A test image"}}))
        self.assertEqual(200, status)
        self.assertEqual(2 * 1024 * 1024, len(body["data"][0]["b64_json"]))
        delivered = [call for call in log.call_args_list if call.args and call.args[0] == "response delivered"]
        self.assertEqual(1, len(delivered))
        self.assertGreater(delivered[0].kwargs["bytes"], 2 * 1024 * 1024)

    def test_an_answer_that_cannot_be_delivered_is_logged_and_does_not_leave_the_thread_blocked(self):
        handler = atom.AtomHandler.__new__(atom.AtomHandler)
        handler.path, handler.close_connection = "/skills/run", False
        handler.send_response = lambda *args, **kwargs: None
        handler.send_header = lambda *args, **kwargs: None
        handler.end_headers = lambda: None

        class Broken:
            def write(self, body):
                raise BrokenPipeError("the client went away")

            def flush(self):
                pass

        handler.wfile = Broken()
        with patch.object(atom, "log_event") as log:
            handler._json(200, {"a": 1})
        self.assertTrue(handler.close_connection)
        self.assertEqual("response not delivered", log.call_args.args[0])
        self.assertEqual("BrokenPipeError", log.call_args.kwargs["reason"])

    def test_a_socket_that_says_nothing_is_dropped_and_not_held_for_ever(self):
        self.assertEqual(300, atom.AtomHandler.timeout)

    # -- the jobs of the server ----------------------------------------------------------------------------------------------
    def raw(self, method, path, body=None, headers=None):
        self.start_server()
        sent = {"Authorization": "Bearer " + self.token, **(headers or {})}
        if body is not None:
            sent["Content-Type"] = "application/json"
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=sent)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, response, data

    def wait_for_job(self, job_id, wanted=("succeeded", "failed", "cancelled")):
        import time as clock

        end = clock.monotonic() + 5
        while clock.monotonic() < end:
            status, _response, data = self.raw("GET", f"/jobs/{job_id}")
            state = json.loads(data)
            if state["state"] in wanted:
                return state
            clock.sleep(0.02)
        self.fail("the job did not finish")

    def png(self, size=4096):
        return b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * (size // 256)

    def generated(self, data):
        return {"status": "completed", "profile": "z-image-turbo-q4", "seed": -1, "resolved_seed": 7, "data": [{"b64_json": base64.b64encode(data).decode("ascii")}], "gpu_metrics": {"available": True, "samples": 2}, "resource_policy": {}}

    def test_an_image_job_answers_at_once_and_its_result_is_downloaded_whole_or_in_parts_and_checked(self):
        import hashlib

        data = self.png()
        with patch.object(atom.JobShim, "_generate_image", return_value=self.generated(data)):
            status, response, body = self.raw("POST", "/jobs", {"kind": "image", "input": {"prompt": "a vine row"}, "idempotency_key": "one"}, {"X-Request-Id": "req-123"})
            self.assertEqual(202, status)
            self.assertEqual("req-123", response.getheader("X-Request-Id"))
            created = json.loads(body)
            self.assertTrue(created["created"])
            done = self.wait_for_job(created["id"])
        self.assertEqual(("succeeded", len(data), hashlib.sha256(data).hexdigest(), "image/png"), (done["state"], done["result"]["bytes"], done["result"]["sha256"], done["result"]["media_type"]))
        status, response, whole = self.raw("GET", f"/jobs/{created['id']}/result")
        self.assertEqual((200, data, done["result"]["sha256"], "bytes"), (status, whole, response.getheader("X-Content-SHA256"), response.getheader("Accept-Ranges")))
        status, response, part = self.raw("GET", f"/jobs/{created['id']}/result", headers={"Range": "bytes=100-199"})
        self.assertEqual((206, data[100:200], f"bytes 100-199/{len(data)}"), (status, part, response.getheader("Content-Range")))
        status, _response, tail = self.raw("GET", f"/jobs/{created['id']}/result", headers={"Range": "bytes=-16"})
        self.assertEqual((206, data[-16:]), (status, tail))
        self.assertEqual(416, self.raw("GET", f"/jobs/{created['id']}/result", headers={"Range": f"bytes={len(data)}-"})[0])

    def test_a_retry_with_the_same_key_is_the_same_job(self):
        with patch.object(atom.JobShim, "_generate_image", return_value=self.generated(self.png())):
            first = json.loads(self.raw("POST", "/jobs", {"kind": "image", "input": {"prompt": "a"}, "idempotency_key": "same"})[2])
            status, _response, body = self.raw("POST", "/jobs", {"kind": "image", "input": {"prompt": "a"}, "idempotency_key": "same"})
            second = json.loads(body)
            self.wait_for_job(first["id"])
        self.assertEqual((200, first["id"], False), (status, second["id"], second["created"]))

    def test_a_job_that_fails_says_why_and_has_no_result(self):
        error = atom.AtomError("GPU memory is busy", 429, "gpu_busy")
        with patch.object(atom.JobShim, "_generate_image", side_effect=error):
            created = json.loads(self.raw("POST", "/jobs", {"kind": "image", "input": {"prompt": "a"}})[2])
            done = self.wait_for_job(created["id"])
        self.assertEqual(("failed", "gpu_busy"), (done["state"], done["error"]["code"]))
        self.assertEqual(409, self.raw("GET", f"/jobs/{created['id']}/result")[0])

    def test_a_job_that_is_asked_to_stop_is_cancelled(self):
        import threading as threads

        entered, release = threads.Event(), threads.Event()

        def slow(handler, body):
            entered.set()
            release.wait(5)
            handler.job.check_cancelled()
            return self.generated(self.png())

        with patch.object(atom.JobShim, "_generate_image", slow):
            created = json.loads(self.raw("POST", "/jobs", {"kind": "image", "input": {"prompt": "a"}})[2])
            entered.wait(3)
            status, _response, body = self.raw("DELETE", f"/jobs/{created['id']}")
            release.set()
            done = self.wait_for_job(created["id"])
        self.assertEqual(200, status)
        self.assertEqual("cancelled", done["state"])

    def test_what_is_running_and_who_waits_is_in_the_status_and_the_version_of_the_api(self):
        import threading as threads

        entered, release = threads.Event(), threads.Event()

        def slow(handler, body):
            entered.set()
            release.wait(5)
            return self.generated(self.png())

        with patch.object(atom.JobShim, "_generate_image", slow):
            created = json.loads(self.raw("POST", "/jobs", {"kind": "image", "input": {"prompt": "a"}})[2])
            entered.wait(3)
            report = json.loads(self.raw("GET", "/status")[2])
            release.set()
            self.wait_for_job(created["id"])
        self.assertEqual("1", report["api_version"])
        running = [job for job in report["activity"]["jobs"] if job["id"] == created["id"]]
        self.assertEqual(["running"], [job["state"] for job in running])
        self.assertEqual("image", report["activity"]["gpu"]["holders"][0]["kind"])
        self.assertEqual(created["id"], report["activity"]["gpu"]["holders"][0]["owner"])

    def test_bad_jobs_are_refused_and_an_unknown_one_is_not_found(self):
        self.assertEqual(400, self.raw("POST", "/jobs", {"kind": "video", "input": {}})[0])
        self.assertEqual(400, self.raw("POST", "/jobs", {"kind": "image", "input": "x"})[0])
        self.assertEqual(400, self.raw("POST", "/jobs", {"kind": "image", "input": {}, "idempotency_key": ""})[0])
        self.assertEqual(404, self.raw("GET", "/jobs/job-nope")[0])
        self.assertEqual(404, self.raw("DELETE", "/jobs/job-nope")[0])
        self.assertEqual(404, self.raw("DELETE", "/models/x")[0])
        self.assertEqual(401, self.request("GET", "/jobs/job-nope", token=False)[0])

    def test_a_request_gets_an_id_when_it_does_not_bring_one_and_health_and_ready_say_what_they_mean(self):
        status, response, body = self.raw("GET", "/health")
        self.assertEqual((200, "ok", "1"), (status, json.loads(body)["status"], json.loads(body)["api_version"]))
        self.assertGreaterEqual(len(response.getheader("X-Request-Id")), 8)
        ready = json.loads(self.raw("GET", "/ready")[2])
        self.assertEqual({"ready", "bootstrap", "capabilities_ready"}, set(ready))
        self.assertIsInstance(ready["ready"], bool)

    def test_a_deployment_job_is_still_read_where_it_was(self):
        state = atom.load_state(self.workspace)
        state["jobs"] = {"deploy-1": {"id": "deploy-1", "status": "completed"}}
        atom.save_state(self.workspace, state)
        status, _response, body = self.raw("GET", "/jobs/deploy-1")
        self.assertEqual((200, "completed"), (status, json.loads(body)["status"]))

    def test_pairing_issues_one_client_token(self):
        code, _ = atom.create_pairing(self.workspace)
        with patch.object(atom, "log_event") as log:
            status, body = self.request("POST", "/pair", json.dumps({"code": code, "name": "alex-mac"}), token=False)
        self.assertEqual(status, 201)
        self.assertGreaterEqual(len(body["token"]), 24)
        self.assertEqual(body["client"]["name"], "alex-mac")
        log.assert_called_once_with("client paired", client="alex-mac", address="127.0.0.1")
        self.assertEqual(self.request("GET", "/health", token=False)[0], 401)
        self.token = body["token"]
        self.assertEqual(self.request("GET", "/health")[0], 200)
        self.assertEqual(self.request("POST", "/pair", json.dumps({"code": code, "name": "other"}), token=False)[0], 401)

    def test_mac_client_exchanges_pairing_code(self):
        code, _ = atom.create_pairing(self.workspace)
        self.start_server()
        token = atom_capabilities.atom_server.pair_node(f"http://127.0.0.1:{self.server.server_port}", "alex-mac", code)
        self.assertTrue(atom.token_is_valid(atom.load_credentials(self.workspace), token))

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


    def test_revoke_client_invalidates_token(self):
        code, _ = atom.create_pairing(self.workspace)
        token, client = atom.consume_pairing(self.workspace, code, "alex-mac", "127.0.0.1")
        self.assertTrue(atom.token_is_valid(atom.load_credentials(self.workspace), token))
        revoked = atom.revoke_client(self.workspace, client["id"])
        self.assertEqual(revoked["name"], "alex-mac")
        self.assertFalse(atom.token_is_valid(atom.load_credentials(self.workspace), token))

    def test_migrates_legacy_token_to_hash(self):
        legacy = "legacy-token-value-that-is-long-enough"
        atom.atomic_write(self.workspace / "credentials.json", {"token": legacy, "created_at": 1})
        credentials = atom.load_credentials(self.workspace)
        self.assertNotIn("token", credentials)
        self.assertTrue(atom.token_is_valid(credentials, legacy))

    def test_health_authentication(self):
        self.assertEqual(self.request("GET", "/health", token=False)[0], 401)
        status, body = self.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["package"], "atom-server")
        self.assertEqual(body["version"], atom.SERVER_VERSION)

    def test_logs_requires_authentication_and_returns_tails(self):
        (self.workspace / "logs" / "bootstrap.log").write_text("\n".join(f"line {number}" for number in range(150)), encoding="utf-8")
        self.assertEqual(self.request("GET", "/logs", token=False)[0], 401)
        status, body = self.request("GET", "/logs")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["logs"]["bootstrap.log"]), 120)
        self.assertEqual(body["logs"]["bootstrap.log"][0], "line 30")

    def test_system_and_unknown_endpoint(self):
        with patch.object(atom, "runtime_connected", return_value=False):
            status, body = self.request("GET", "/system")
        self.assertEqual(status, 200)
        self.assertIn("gpu", body)
        self.assertIn("software", body)
        status, body = self.request("GET", "/status")
        self.assertEqual(status, 200)
        self.assertIn("server", body)
        self.assertIn("capabilities", body)
        self.assertEqual(self.request("GET", "/missing")[0], 404)

    def test_invalid_json_and_request_size(self):
        self.assertEqual(self.request("POST", "/run", b"{")[0], 400)
        self.start_server()
        with socket.create_connection(("127.0.0.1", self.server.server_port), timeout=3) as connection:
            request = (
                "POST /run HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{self.server.server_port}\r\n"
                f"Authorization: Bearer {self.token}\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {atom.MAX_BODY + 1}\r\n\r\n"
            )
            connection.sendall(request.encode("ascii"))
            response = http.client.HTTPResponse(connection)
            response.begin()
            self.assertEqual(response.status, 413)
            self.assertEqual(json.loads(response.read())["error"]["code"], "request_too_large")

    def test_models_uses_mocked_runtime(self):
        state = atom.load_state(self.workspace)
        state["models"] = {"local": {"path": "C:/model.gguf", "managed": True}}
        atom.save_state(self.workspace, state)
        with patch.object(atom, "runtime_request", return_value=(200, {"data": [{"id": "external"}]})):
            status, body = self.request("GET", "/models")
        self.assertEqual(status, 200)
        self.assertEqual(body["installed"][0]["id"], "local")
        self.assertEqual(body["available"][0]["id"], "external")

    def test_run_forwards_prompt_and_translates_response(self):
        state = atom.load_state(self.workspace)
        state["models"]["lfm3-1.7b"] = {"path": "C:/model.gguf", "managed": True}
        atom.save_state(self.workspace, state)
        response = {"choices": [{"message": {"content": "Hello from llama"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8}}
        with patch.object(atom.AtomHandler, "_load_registered_model"), patch.object(atom, "runtime_request", return_value=(200, response)) as request:
            status, body = self.request("POST", "/run", b'{"model":"lfm3-1.7b","input":{"prompt":"Hello","max_tokens":12}}')
        self.assertEqual(status, 200)
        self.assertEqual(body["output"]["text"], "Hello from llama")
        self.assertEqual({key: value for key, value in body["usage"].items() if key != "performance"}, {**response["usage"], "source": "llama.cpp.usage"})
        self.assertGreaterEqual(body["usage"]["performance"]["server_elapsed_ms"], 0)
        self.assertIn("gpu", body["usage"]["performance"])
        self.assertEqual(request.call_args.args[2], "/v1/chat/completions")

    def test_openai_chat_forwards_runtime_token_usage(self):
        response = {"choices": [{"message": {"content": "Hello"}}], "usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9}}
        with patch.object(atom.AtomHandler, "_load_registered_model"), patch.object(atom, "runtime_request", return_value=(200, response)) as request:
            status, body = self.request("POST", "/v1/chat/completions", json.dumps({"model": "lfm3-1.7b", "messages": [{"role": "system", "content": "Answer briefly."}, {"role": "user", "content": "Say hello"}], "max_tokens": 256, "chat_template_kwargs": {"enable_thinking": False}}))
        self.assertEqual(status, 200)
        self.assertEqual(body["usage"]["prompt_tokens"], response["usage"]["prompt_tokens"])
        self.assertEqual(body["usage"]["source"], "llama.cpp.usage")
        self.assertIn("performance", body["usage"])
        forwarded = request.call_args.args[3]
        self.assertEqual(forwarded["messages"][0]["role"], "system")
        self.assertEqual(forwarded["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(forwarded["max_tokens"], 256)

    def test_decision_and_extraction_forward_runtime_token_usage(self):
        decision_runtime = {"answers": {"refund": {"type": "noul", "noul": 0.8}}, "usage": {"input_tokens": 6, "output_tokens": 0}}
        with patch.object(atom.AtomHandler, "_load_registered_model"), patch.object(atom, "runtime_request", return_value=(200, decision_runtime)):
            status, decision = self.request("POST", "/decide", json.dumps({"model": "d1-3b", "state": "Refund the duplicate charge.", "questions": {"refund": {"type": "noul", "instructions": "Is a refund requested?"}}}))
        self.assertEqual(status, 200)
        self.assertEqual(decision["decisions"]["usage"]["input_tokens"], 6)
        self.assertIn("performance", decision["decisions"]["usage"])

        extraction_runtime = {"choices": [{"message": {"content": '{"invoice_number":"1042","vendor":"Acme","total":85}'}}], "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20}}
        with patch.object(atom.AtomHandler, "_load_registered_model"), patch.object(atom, "runtime_request", return_value=(200, extraction_runtime)):
            status, extraction = self.request("POST", "/extract", json.dumps({"document": "Invoice 1042 from Acme, total $85.", "template": {"invoice_number": "string", "vendor": "string", "total": "number"}}))
        self.assertEqual(status, 200)
        self.assertEqual(extraction["usage"]["prompt_tokens"], extraction_runtime["usage"]["prompt_tokens"])
        self.assertIn("performance", extraction["usage"])

    def test_run_reports_runtime_failure(self):
        with patch.object(atom, "runtime_connected", return_value=False):
            status, body = self.request("POST", "/run", b'{"model":"x","input":{"prompt":"Hello"}}')
        self.assertEqual(status, 503)
        self.assertEqual(body["error"]["code"], "runtime_unavailable")

    def test_video_request_supplies_a_motion_focused_negative_prompt(self):
        state = atom.load_state(self.workspace)
        state["video_profile"] = {"ready": True, "components": {}}
        state["video_profiles"] = {"wan21-vace-1.3b-q4km": {"ready": True, "components": {}}}
        atom.save_state(self.workspace, state)
        generated = {"result": {"b64_json": "encoded-video", "mime_type": "video/webm", "fps": 16, "frame_count": 49}}
        with patch.object(atom, "image_model_catalog_paths", return_value=set()), patch.object(atom, "video_profile_catalogued", return_value=True), patch.object(atom.AtomHandler, "_profile_model_files", return_value={"diffusion_model": "wan/model.gguf"}), patch.object(atom.AtomHandler, "_native_generation", return_value=generated) as generate:
            status, body = self.request("POST", "/video", json.dumps({"prompt": "A climber crosses a windy ridge.", "width": 768, "height": 432, "video_frames": 49, "fps": 16, "steps": 20}))
        self.assertEqual(status, 200)
        self.assertEqual(body["frame_count"], 49)
        payload = generate.call_args.args[1]
        self.assertIn("no visible motion", payload["negative_prompt"])
        self.assertEqual(payload["width"], 768)

    def test_image_conditioned_video_selects_vace_and_reports_its_profile(self):
        state = atom.load_state(self.workspace)
        state["video_profiles"] = {"wan21-vace-1.3b-q4km": {"ready": True, "components": {}}}
        atom.save_state(self.workspace, state)
        image = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 8).decode("ascii")
        generated = {"result": {"b64_json": "encoded-video", "mime_type": "video/webm", "fps": 16, "frame_count": 49}}
        with patch.object(atom, "image_model_catalog_paths", return_value=set()), patch.object(atom, "video_profile_catalogued", return_value=True), patch.object(atom.AtomHandler, "_profile_model_files", return_value={"diffusion_model": "vace/model.gguf"}), patch.object(atom.AtomHandler, "_native_generation", return_value=generated) as generate:
            status, body = self.request("POST", "/video", json.dumps({"prompt": "A mountaineer walks into the wind.", "init_image": image, "width": 768, "height": 432, "video_frames": 49, "fps": 16, "steps": 20}))
        self.assertEqual(status, 200)
        self.assertEqual(body["profile"], "wan21-vace-1.3b-q4km")
        payload = generate.call_args.args[1]
        self.assertEqual(payload["model"]["recipe"], "wan21-vace")
        self.assertEqual(payload["init_image"], image)

    def test_video_status_separates_text_and_image_conditioned_profiles(self):
        config = atom.load_config(self.workspace)
        text_model = self.workspace / "t2v.gguf"
        text_model.write_bytes(b"model")
        state = atom.load_state(self.workspace)
        state["video_profiles"] = {
            "wan21-t2v-1.3b-q4": {"ready": True, "components": {"model": str(text_model)}},
            "wan21-vace-1.3b-q4km": {"ready": True, "components": {"model": str(self.workspace / "missing.gguf")}},
        }
        atom.save_state(self.workspace, state)
        with patch.object(atom, "image_probe", return_value={"model_api": True, "models": ["z-image-turbo-q4"]}), patch.object(atom, "image_model_catalog_paths", return_value={"diffusion_models/model.gguf"}), patch.object(atom, "video_profile_catalogued", return_value=True):
            status, body = self.request("GET", "/video/status")
        self.assertEqual(status, 200)
        self.assertEqual(body["tasks"], {"text_to_video": "ready", "image_to_video": "blocked"})
        (self.workspace / "missing.gguf").write_bytes(b"model")
        with patch.object(atom, "image_probe", return_value={"model_api": True, "models": ["z-image-turbo-q4"]}), patch.object(atom, "image_model_catalog_paths", return_value={"diffusion_models/model.gguf"}), patch.object(atom, "video_profile_catalogued", return_value=True):
            _, body = self.request("GET", "/video/status")
        self.assertEqual(body["tasks"]["image_to_video"], "ready")
        with patch.object(atom, "image_probe", return_value={"model_api": False}):
            _, body = self.request("GET", "/video/status")
        self.assertEqual(body["tasks"], {"text_to_video": "blocked", "image_to_video": "blocked"})

    def test_image_request_forwards_negative_prompt_to_runtime(self):
        image = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 8).decode("ascii")
        generated = {"result": {"images": [{"b64_json": image}]}}
        with patch.object(atom.AtomHandler, "_profile_model_files", return_value={"diffusion_model": "z-image/model.gguf"}), patch.object(atom.AtomHandler, "_native_generation", return_value=generated) as generate:
            status, _ = self.request("POST", "/image", json.dumps({"prompt": "A cinematic mountain scene.", "width": 1024, "height": 576, "steps": 12}))
        self.assertEqual(status, 200)
        self.assertIn("text", generate.call_args.args[1]["negative_prompt"])

    def test_video_provisioning_refreshes_stable_diffusion_model_catalog(self):
        with patch.object(atom, "image_request", return_value=(200, {"errors": []})) as request:
            atom.refresh_image_model_catalog(atom.load_config(self.workspace))
        request.assert_called_once_with(atom.load_config(self.workspace), "POST", "/sdcpp/v1/models/refresh", {})

    def test_video_provisioning_fails_if_catalog_refresh_fails(self):
        with patch.object(atom, "image_request", return_value=(404, {"error": "not found"})):
            with self.assertRaisesRegex(atom.AtomError, "could not refresh its model catalog"):
                atom.refresh_image_model_catalog(atom.load_config(self.workspace))

    def test_video_readiness_requires_every_profile_file_in_runtime_catalog(self):
        config = atom.load_config(self.workspace)
        profile = config["video"]["profiles"]["wan21-vace-1.3b-q4km"]
        paths = {definition["destination"].removeprefix("models/") for definition in profile["components"].values()}
        self.assertTrue(atom.video_profile_catalogued(config, "wan21-vace-1.3b-q4km", paths))
        paths.remove(next(iter(paths)))
        self.assertFalse(atom.video_profile_catalogued(config, "wan21-vace-1.3b-q4km", paths))
        self.assertFalse(atom.video_profile_catalogued(config, "wan21-vace-1.3b-q4km", None))

    def test_deployment_target_validation_and_job_transition(self):
        self.assertEqual(self.request("POST", "/deploy", b'{"type":"model","target":"unknown"}')[0], 400)
        manager = atom.DeploymentManager(self.workspace, atom.load_config(self.workspace))
        state = atom.load_state(self.workspace)
        state["jobs"]["deploy-test"] = {"id": "deploy-test", "status": "pending"}
        atom.save_state(self.workspace, state)
        manager._update("deploy-test", status="running")
        self.assertEqual(atom.load_state(self.workspace)["jobs"]["deploy-test"]["status"], "running")
        manager._update("deploy-test", status="completed")
        self.assertEqual(atom.load_state(self.workspace)["jobs"]["deploy-test"]["status"], "completed")

    def test_checksum_and_unsafe_archive(self):
        file_path = self.workspace / "file"
        file_path.write_bytes(b"atom")
        good = atom.hashlib.sha256(b"atom").hexdigest()
        self.assertTrue(atom.verify_checksum(file_path, good))
        self.assertFalse(atom.verify_checksum(file_path, "0" * 64))
        archive = self.workspace / "unsafe.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("../outside.txt", "bad")
        self.assertFalse(atom.safe_extract_zip(archive, self.workspace / "out"))

    def test_image_runtime_installs_cuda_companion_dlls(self):
        runtime_dir = self.workspace / "runtimes" / "sd-test"
        runtime_dir.mkdir(parents=True)
        (runtime_dir / "sd-server.exe").write_bytes(b"server")
        definition = {
            "version": "sd-test",
            "companions": [{"destination": "runtimes/cudart.zip", "required_files": ["cublas64_12.dll", "cublasLt64_12.dll", "cudart64_12.dll"]}],
        }
        manager = atom.DeploymentManager(self.workspace, atom.load_config(self.workspace))

        def download(companion, destination):
            destination.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(destination, "w") as archive:
                for name in companion["required_files"]:
                    archive.writestr(name, b"dll")
            return destination

        with patch.object(manager, "_download", side_effect=download) as fetch:
            executable = manager._download_image_runtime(definition)
        self.assertEqual(executable, runtime_dir / "sd-server.exe")
        self.assertEqual(fetch.call_count, 1)
        for name in definition["companions"][0]["required_files"]:
            self.assertTrue((runtime_dir / name).is_file())

    def test_existing_llama_runtime_installs_missing_cuda_companion_dlls(self):
        config = atom.load_config(self.workspace)
        runtime_dir = self.workspace / "runtimes" / config["deployments"]["runtimes"]["llama.cpp"]["version"]
        runtime_dir.mkdir(parents=True)
        executable = runtime_dir / "llama-server.exe"
        executable.write_bytes(b"server")
        definition = config["deployments"]["runtimes"]["llama.cpp"]
        definition["companions"][0]["size"] = 0
        definition["companions"][0]["expanded_size"] = 0
        manager = atom.DeploymentManager(self.workspace, atom.load_config(self.workspace))

        def download(companion, destination):
            destination.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(destination, "w") as archive:
                for name in companion["required_files"]:
                    archive.writestr(name, b"dll")
            return destination

        with patch.object(manager, "_download", side_effect=download) as fetch:
            manager._install_runtime_companions(definition, executable)
        fetch.assert_called_once()
        self.assertTrue(all((runtime_dir / name).is_file() for name in definition["companions"][0]["required_files"]))

    def test_cuda_runtime_pin_does_not_reuse_legacy_llama_directory(self):
        config = atom.load_config(self.workspace)
        legacy = self.workspace / "runtimes" / "b12835" / "llama-server.exe"
        pinned = self.workspace / "runtimes" / config["deployments"]["runtimes"]["llama.cpp"]["version"] / "llama-server.exe"
        legacy.parent.mkdir(parents=True)
        pinned.parent.mkdir(parents=True)
        legacy.write_bytes(b"legacy")
        pinned.write_bytes(b"cuda")
        self.assertEqual(atom.find_llama_server(config, self.workspace), str(pinned))

    def test_text_acceleration_requires_current_cuda_layer_offload_evidence(self):
        log_path = self.workspace / "logs" / "llama-server.log"
        log_path.write_text("old run: offloaded 33/33 layers to GPU\n", encoding="utf-8")
        offset = log_path.stat().st_size
        with log_path.open("ab") as log:
            log.write(b"ggml_cuda_init: found 1 CUDA devices\n  Device 0: NVIDIA GeForce RTX 5060 Laptop GPU, compute capability 12.0\noffloaded 33/33 layers to GPU\n")
        state = atom.load_state(self.workspace)
        state["runtime_process"] = {"pid": 12, "model": "lfm3-1.7b", "log_offset": offset}
        atom.save_state(self.workspace, state)
        result = atom.llama_acceleration_status(atom.load_config(self.workspace), self.workspace)
        self.assertEqual(result["status"], "gpu")
        self.assertEqual(result["offloaded_layers"], "33/33")

    def test_text_acceleration_does_not_trust_old_gpu_log_entries(self):
        log_path = self.workspace / "logs" / "llama-server.log"
        log_path.write_text("ggml_cuda_init: found 1 CUDA devices\noffloaded 33/33 layers to GPU\n", encoding="utf-8")
        state = atom.load_state(self.workspace)
        state["runtime_process"] = {"pid": 12, "model": "lfm3-1.7b", "log_offset": log_path.stat().st_size}
        atom.save_state(self.workspace, state)
        with patch.object(atom, "nvidia_info", return_value={"available": True, "name": "NVIDIA GeForce RTX 5060 Laptop GPU"}):
            result = atom.llama_acceleration_status(atom.load_config(self.workspace), self.workspace)
        self.assertEqual(result["status"], "unknown")

    def test_process_ownership_requires_matching_command(self):
        record = {"pid": 77, "marker": "atom.py serve"}
        with patch.object(atom, "pid_alive", return_value=True), patch.object(atom, "command_line", return_value="python atom.py serve"):
            self.assertTrue(atom.is_owned_process(record, 77))
        with patch.object(atom, "pid_alive", return_value=True), patch.object(atom, "command_line", return_value="unrelated.exe"):
            self.assertFalse(atom.is_owned_process(record, 77))

    def test_windows_pid_check_distinguishes_exited_and_live_handles(self):
        class ApiFunction:
            def __init__(self, result):
                self.result = result
            def __call__(self, *args):
                return self.result

        class Kernel32:
            def __init__(self, wait_result):
                self.OpenProcess = ApiFunction(123)
                self.WaitForSingleObject = ApiFunction(wait_result)
                self.CloseHandle = ApiFunction(True)

        self.assertFalse(atom._windows_pid_alive(77, Kernel32(0), lambda: 0))
        self.assertTrue(atom._windows_pid_alive(77, Kernel32(258), lambda: 0))

        class MissingKernel32:
            OpenProcess = ApiFunction(0)

        self.assertFalse(atom._windows_pid_alive(77, MissingKernel32(), lambda: 87))
        self.assertTrue(atom._windows_pid_alive(77, MissingKernel32(), lambda: 5))

    def test_windows_force_stop_rechecks_marker_while_handle_is_open(self):
        class ApiFunction:
            def __init__(self, result):
                self.result = result
                self.calls = 0
            def __call__(self, *args):
                self.calls += 1
                return self.result

        class Kernel32:
            def __init__(self):
                self.OpenProcess = ApiFunction(123)
                self.TerminateProcess = ApiFunction(True)
                self.WaitForSingleObject = ApiFunction(0)
                self.CloseHandle = ApiFunction(True)

        kernel = Kernel32()
        with patch.object(atom.ctypes, "WinDLL", return_value=kernel, create=True), patch.object(atom, "command_line", return_value="node.exe -- atom-hyperframes-owned"):
            self.assertEqual(atom._windows_terminate_pid(77, "atom-hyperframes-owned"), (True, None))
        self.assertEqual(kernel.TerminateProcess.calls, 1)

        kernel = Kernel32()
        with patch.object(atom.ctypes, "WinDLL", return_value=kernel, create=True), patch.object(atom, "command_line", return_value="node.exe -- unrelated-script"):
            stopped, error = atom._windows_terminate_pid(77, "atom-hyperframes-owned")
        self.assertFalse(stopped)
        self.assertIn("marker could not be verified", error)
        self.assertEqual(kernel.TerminateProcess.calls, 0)

    def test_process_ownership_uses_executable_identity(self):
        record = {"pid": 77, "marker": "llama-server.exe", "executable": r"C:\\Atom\\llama-server.exe"}
        with patch.object(atom, "pid_alive", return_value=True), patch.object(atom, "command_line", return_value=None), patch.object(atom, "process_executable", return_value=r"C:\\Atom\\llama-server.exe"):
            self.assertTrue(atom.is_owned_process(record, 77))

    def test_process_marker_mismatch_rejects_same_executable(self):
        record = {"pid": 77, "marker": "atom-hyperframes-expected", "executable": r"C:\\Atom\\node.exe"}
        with patch.object(atom, "pid_alive", return_value=True), patch.object(atom, "command_line", return_value='"C:\\Atom\\node.exe" other-script.mjs'), patch.object(atom, "process_executable", return_value=r"C:\\Atom\\node.exe"):
            self.assertFalse(atom.is_owned_process(record, 77))

    def test_process_ownership_uses_registered_runtime_for_legacy_record(self):
        record = {"pid": 77, "marker": "llama-server.exe"}
        with patch.object(atom, "pid_alive", return_value=True), patch.object(atom, "command_line", return_value=None), patch.object(atom, "process_executable", return_value=r"C:\\Atom\\llama-server.exe"):
            self.assertTrue(atom.is_owned_process(record, 77, r"C:\\Atom\\llama-server.exe"))

    def test_runtime_start_keeps_readiness_error_when_cleanup_fails(self):
        state = atom.load_state(self.workspace)
        state["models"]["lfm3-1.7b"] = {"path": str(self.workspace / "model.gguf"), "managed": True}
        (self.workspace / "model.gguf").write_bytes(b"model")
        atom.save_state(self.workspace, state)

        class Process:
            pid = 77
            def poll(self): return None

        unavailable = {"endpoint": "127.0.0.1:8080", "port_open": False, "health": False, "models": False, "model_ids": [], "error": "connection refused"}
        with patch.object(atom, "find_llama_server", return_value=r"C:\\Atom\\llama-server.exe"), patch.object(atom, "runtime_help_text", return_value="--fit --fit-target --ctx-size --parallel --flash-attn --cache-type-k --cache-type-v -lv"), patch.object(atom, "nvidia_info", return_value={"available": False}), patch.object(atom.subprocess, "Popen", return_value=Process()), patch.object(atom, "runtime_probe", return_value=unavailable), patch.object(atom.time, "monotonic", side_effect=[0, 0, 91]), patch.object(atom, "stop_managed_runtime", side_effect=atom.AtomError("Cannot verify runtime process ownership")):
            with self.assertRaisesRegex(atom.AtomError, "did not become ready"):
                atom.start_managed_runtime(self.workspace, atom.load_config(self.workspace), "lfm3-1.7b")

    def test_runtime_start_reuses_healthy_runtime_for_same_model(self):
        state = atom.load_state(self.workspace)
        state["runtime_process"] = {"pid": 77, "marker": "llama-server.exe", "model": "lfm3-1.7b"}
        atom.save_state(self.workspace, state)
        probe = {"endpoint": "127.0.0.1:8080", "port_open": True, "health": True, "models": True, "model_ids": ["lfm3-1.7b"], "error": None}
        with patch.object(atom, "pid_alive", return_value=True), patch.object(atom, "runtime_probe", return_value=probe), patch.object(atom.subprocess, "Popen") as popen:
            runtime = atom.start_managed_runtime(self.workspace, atom.load_config(self.workspace), "lfm3-1.7b")
        self.assertEqual(runtime["pid"], 77)
        popen.assert_not_called()

    def test_runtime_reuses_healthy_endpoint_before_process_ownership(self):
        state = atom.load_state(self.workspace)
        state["runtime_process"] = {"pid": 77, "marker": "llama-server.exe", "model": "lfm3-1.7b"}
        atom.save_state(self.workspace, state)
        probe = {"endpoint": "127.0.0.1:8080", "port_open": True, "health": True, "models": True, "model_ids": ["lfm3-1.7b"], "error": None}
        with patch.object(atom, "pid_alive", return_value=True), patch.object(atom, "runtime_probe", return_value=probe), patch.object(atom, "stop_managed_runtime") as stop:
            runtime = atom.start_managed_runtime(self.workspace, atom.load_config(self.workspace), "lfm3-1.7b")
        self.assertTrue(runtime["reused"])
        stop.assert_not_called()

    def test_runtime_start_restarts_unhealthy_managed_runtime_for_same_model(self):
        model = self.workspace / "model.gguf"
        model.write_bytes(b"model")
        state = atom.load_state(self.workspace)
        state["models"]["lfm3-1.7b"] = {"path": str(model), "managed": True}
        state["runtime_process"] = {"pid": 77, "marker": "llama-server.exe", "model": "lfm3-1.7b"}
        atom.save_state(self.workspace, state)

        class Process:
            pid = 78
            def poll(self): return None

        unavailable = {"endpoint": "127.0.0.1:8080", "port_open": False, "health": False, "models": False, "model_ids": [], "error": "connection refused"}
        ready = {"endpoint": "127.0.0.1:8080", "port_open": True, "health": True, "models": True, "model_ids": ["lfm3-1.7b"], "error": None}
        with patch.object(atom, "pid_alive", return_value=True), patch.object(atom, "runtime_probe", side_effect=[unavailable, ready]), patch.object(atom, "find_llama_server", return_value=r"C:\\Atom\\llama-server.exe"), patch.object(atom, "runtime_help_text", return_value="--fit --fit-target --ctx-size --parallel --flash-attn --cache-type-k --cache-type-v -lv"), patch.object(atom, "stop_managed_runtime") as stop, patch.object(atom, "nvidia_info", return_value={"available": False}), patch.object(atom.subprocess, "Popen", return_value=Process()) as popen:
            runtime = atom.start_managed_runtime(self.workspace, atom.load_config(self.workspace), "lfm3-1.7b")
        stop.assert_not_called()
        popen.assert_called_once()
        self.assertEqual(runtime["pid"], 78)

    def test_status_reports_a_concise_capability_summary(self):
        probe = {"endpoint": "127.0.0.1:8080", "port_open": True, "health": True, "models": True, "model_ids": ["lfm3-1.7b"], "error": None}
        image = {"port_open": True, "model_api": True, "models": True}
        state = atom.load_state(self.workspace)
        state["video_profile"] = {"ready": True, "components": {}}
        state["video_profiles"] = {"wan21-vace-1.3b-q4km": {"ready": True, "components": {}}}
        state["bootstrap"] = {"status": "ready"}
        atom.save_state(self.workspace, state)
        output = io.StringIO()
        with patch.object(atom, "server_running", return_value=True), patch.object(atom, "runtime_probe", return_value=probe), patch.object(atom, "image_probe", return_value=image), patch.object(atom, "image_model_catalog_paths", return_value={"diffusion_models/model.gguf"}), patch.object(atom, "video_profile_catalogued", return_value=True), patch.object(atom, "mac_connection_urls", return_value=["http://192.168.1.50:9077"]), redirect_stdout(output):
            self.assertEqual(atom.cli_status(self.workspace), 0)
        status = json.loads(output.getvalue())
        self.assertEqual(status["server"], {"status": "running", "version": atom.SERVER_VERSION, "address": "http://192.168.1.50:9077"})
        self.assertEqual(status["capabilities"], {"text": "ready", "code": "ready", "decision": "ready", "extraction": "ready", "image": "ready", "video": "ready", "text_to_video": "ready", "image_to_video": "ready"})
        self.assertEqual(status["inference"]["text_acceleration"]["status"], "unknown")

    def test_status_blocks_capabilities_after_bootstrap_failure(self):
        state = atom.load_state(self.workspace)
        state["bootstrap"] = {"status": "failed", "detail": "Managed llama-server did not become ready", "log": "logs/bootstrap.log"}
        atom.save_state(self.workspace, state)
        stopped = {"port_open": False, "health": False, "models": False, "model_ids": [], "error": "connection refused"}
        image = {"port_open": False, "model_api": False, "models": False}
        output = io.StringIO()
        with patch.object(atom, "server_running", return_value=True), patch.object(atom, "runtime_probe", return_value=stopped), patch.object(atom, "image_probe", return_value=image), patch.object(atom, "mac_connection_urls", return_value=[]), redirect_stdout(output):
            self.assertEqual(atom.cli_status(self.workspace), 0)
        status = json.loads(output.getvalue())
        self.assertEqual(status["server"], {"status": "running", "version": atom.SERVER_VERSION, "address": None})
        self.assertEqual(status["capabilities"], {"text": "blocked", "code": "blocked", "decision": "blocked", "extraction": "blocked", "image": "blocked", "video": "blocked", "text_to_video": "blocked", "image_to_video": "blocked"})
        self.assertEqual(status["inference"]["text_acceleration"]["status"], "unknown")

    def test_load_config_falls_back_when_a_saved_profile_is_not_registered(self):
        config = atom.load_config(self.workspace)
        config["image"] = {"default_profile": "removed-profile", "endpoint": "http://127.0.0.1:7861", "profiles": {}}
        atom.atomic_write(self.workspace / "atom.json", config)
        loaded = atom.load_config(self.workspace)
        self.assertEqual(loaded["image"]["default_profile"], "z-image-turbo-q4")
        self.assertIn("z-image-turbo-q4", loaded["image"]["profiles"])

    def test_version_reports_the_node_version(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(atom.main(["--workspace", str(self.workspace), "version"]), 0)
        self.assertEqual(output.getvalue().strip(), f"atom-server {atom.SERVER_VERSION}")

    def test_version_flag_reports_the_node_version(self):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as result:
            atom.main(["--version"])
        self.assertEqual(result.exception.code, 0)
        self.assertEqual(output.getvalue().strip(), f"atom-server {atom.SERVER_VERSION}")

    def test_stop_removes_a_stale_server_record(self):
        state = atom.load_state(self.workspace)
        state["server"] = {"pid": 999, "marker": "atom-server-stale"}
        atom.save_state(self.workspace, state)
        output = io.StringIO()
        with patch.object(atom, "pid_alive", return_value=False), redirect_stdout(output):
            self.assertEqual(atom.cli_stop(self.workspace), 0)
        self.assertIsNone(atom.load_state(self.workspace)["server"])
        self.assertEqual(output.getvalue().strip(), "Atom was not running. Removed stale state.")

    def test_start_launches_background_preparation_when_model_is_installed(self):
        class Process:
            pid = 77
            def poll(self): return None

        output = io.StringIO()
        with patch.object(atom, "server_running", side_effect=[False, True, True]), patch.object(atom.subprocess, "Popen", return_value=Process()) as popen, patch.object(atom, "mac_connection_urls", return_value=["http://192.168.1.50:9077"]), redirect_stdout(output):
            self.assertEqual(atom.cli_start(self.workspace), 0)
        self.assertEqual(popen.call_count, 2)
        lines = output.getvalue().splitlines()
        self.assertEqual(lines[0], "Windows server IP: 192.168.1.50")
        self.assertRegex(lines[1], r"^Pairing code: [A-Z0-9-]+ \(expires in 10 minutes\)$")
        bootstrap = atom.load_state(self.workspace)["bootstrap"]
        self.assertEqual(bootstrap["status"], "starting")
        self.assertEqual(bootstrap["pid"], 77)

    def test_installer_safety_and_concise_readme(self):
        installer = (Path(__file__).resolve().parents[1] / "install.ps1").read_text()
        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text()
        homebrew_validation = (Path(__file__).resolve().parents[1] / "scripts" / "validate-homebrew-link.sh").read_text()
        self.assertIn('"User"', installer)
        self.assertIn("https://raw.githubusercontent.com/glyfo/atom", installer)
        self.assertIn(f'[string]$Version = "server-v{atom.SERVER_VERSION}"', installer)
        self.assertIn("function Clear-StaleAtomServerRecord", installer)
        self.assertIn('Join-Path $TargetWorkspace "hyperframes-processes.json"', installer)
        self.assertIn("Get-CimInstance Win32_Process", installer)
        self.assertIn("System.Text.UTF8Encoding]::new($false)", installer)
        self.assertIn("$identity.CommandLine.IndexOf($marker", installer)
        self.assertIn("function Stop-AtomServices", installer)
        self.assertIn('Join-Path $env:LOCALAPPDATA "Atom"', installer)
        self.assertIn('Join-Path $env:LOCALAPPDATA "GlyfoLabs\\Atom"', installer)
        self.assertNotIn('[string]$Version = "main"', installer)
        self.assertIn("Atom server $($Version -replace '^server-v', '') is installed.", installer)
        self.assertIn("if (-not (Test-Path $config))", installer)
        self.assertIn("$registryValue.port -eq 8090", installer)
        self.assertIn("$registryValue.port = 9077", installer)
        self.assertIn("$registryValue", installer)
        self.assertIn("Atom refreshes its managed model registry", installer)
        self.assertIn('"playwright==$graphicsVersion"', installer)
        self.assertIn("playwright install chromium", installer)
        self.assertIn("function Set-AtomHighPerformanceGpuPreference", installer)
        self.assertIn('HKCU:\\Software\\Microsoft\\DirectX\\UserGpuPreferences', installer)
        self.assertIn('"GpuPreference=2;"', installer)
        self.assertIn("Set-AtomHighPerformanceGpuPreference -BrowserRoots @($hyperframesCache)", installer)
        self.assertIn("Set-AtomHighPerformanceGpuPreference -BrowserRoots @($graphicsBrowsers)", installer)
        self.assertIn('"--force_high_performance_gpu"', installer)
        self.assertIn("$hyperframesBrowserManager", installer)
        self.assertIn("refusing to start without the high-performance GPU selector", installer)
        self.assertIn("--force_high_performance_gpu", (Path(__file__).resolve().parents[1] / "server_graphics.py").read_text())
        self.assertIn('if ($python.Name -eq "py") { "py -3" }', installer)
        self.assertIn("%PYTHONPATH%", installer)
        self.assertNotIn("function Stop-AtomServer", installer)
        self.assertIn('Write-Host "Run: atom start"', installer)
        self.assertNotIn("& $launcher doctor", installer)
        self.assertNotIn("ExecutionPolicy Bypass", installer)
        self.assertNotIn("Atom 0.1", readme)
        self.assertIn("## Test Skills", readme)
        self.assertIn("homebrew-atom", readme)
        self.assertIn("atom test all", readme)
        self.assertIn("tests five inference paths", readme)
        self.assertIn("script-to-captions", readme)
        self.assertIn("linkedin-render-plan", readme)
        self.assertIn("`atom-skills-test/run-N/`", readme)
        self.assertIn("`atom-cli`", readme)
        self.assertIn("`atom-server`", readme)
        self.assertIn("Apache License 2.0", readme)
        self.assertIn('brew install "$formula"', homebrew_validation)
        self.assertIn('test "$binary" = "$expected_binary"', homebrew_validation)
        self.assertIn('test "$(atom --version)" = "atom-cli $expected_version"', homebrew_validation)
        self.assertEqual((Path(__file__).resolve().parents[1] / "NOTICE").read_text().strip(), "Atom\nCopyright 2026 GLYFO LABS LLC")
        self.assertIn("Apache License", (Path(__file__).resolve().parents[1] / "LICENSE").read_text())

    def test_llama_tuning_only_uses_flags_supported_by_pinned_help(self):
        profile = {"context_size": 8192, "parallel": 1, "flash_attention": "on", "cache_type_k": "q8_0", "cache_type_v": "q8_0", "mmproj_offload": False}
        help_text = "--ctx-size --parallel --flash-attn --cache-type-k --cache-type-v --fit --fit-target --no-mmproj-offload -lv"
        args, evidence = atom.llama_tuning_args(profile, help_text, True, 2304)
        self.assertEqual(args, ["--ctx-size", "8192", "--parallel", "1", "--flash-attn", "on", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0", "--no-mmproj-offload", "--fit", "on", "--fit-target", "2304", "-lv", "4"])
        self.assertEqual(evidence["applied"]["fit_target_mb"], 2304)
        self.assertEqual(evidence["unsupported"], [])

    def test_llama_uses_cpu_fallback_when_fit_target_is_not_supported(self):
        args, evidence = atom.llama_tuning_args({}, "--fit --n-gpu-layers", True, 2304)
        self.assertEqual(args, ["--n-gpu-layers", "0"])
        self.assertIn("fit_target_mb", evidence["unsupported"])

    def test_image_generation_releases_managed_text_memory_and_uses_image_threshold(self):
        handler = Mock()
        handler.server.workspace = self.workspace
        handler.server.config = {"gpu": {"minimum_free_memory_mb": 1280}, "image": {"default_profile": "z-image-turbo-q4"}}
        handler._profile_model_files.return_value = {"diffusion_model": "model.gguf"}
        encoded = "iVBORw0KGgo="
        handler._native_generation.return_value = {"result": {"images": [{"b64_json": encoded, "source": {"seed": 431}}]}, "_atom_gpu_metrics": {"samples": 3}}
        with patch.object(atom, "release_managed_text_runtime_for_image", return_value={"stopped": True, "elapsed_ms": 80, "gpu_free_memory_mb": 4000}) as release, patch.object(atom, "nvidia_info", return_value={"available": True, "memory_free_mb": 1400}):
            response = atom.AtomHandler._generate_image(handler, {"prompt": "Vineyard at sunrise", "width": 512, "height": 512, "steps": 8, "seed": 431})
        release.assert_called_once_with(self.workspace)
        self.assertEqual(response["resolved_seed"], 431)
        self.assertEqual(response["resource_policy"]["minimum_free_memory_mb"], 1280)
        self.assertEqual(handler._native_generation.call_args.args[1]["seed"], 431)

    def test_image_seed_is_range_checked(self):
        handler = Mock()
        handler.server.workspace = self.workspace
        handler.server.config = {"gpu": {"minimum_free_memory_mb": 1280}, "image": {"default_profile": "z-image-turbo-q4"}}
        with self.assertRaises(atom.AtomError):
            atom.AtomHandler._generate_image(handler, {"prompt": "test", "seed": 4294967296})

    def test_image_runtime_release_stops_only_atom_managed_llama(self):
        state = atom.load_state(self.workspace)
        state["runtime_process"] = {"pid": 77, "managed": True, "model": "lfm3-1.7b"}
        atom.save_state(self.workspace, state)
        with patch.object(atom, "pid_alive", side_effect=[True, False, False]), patch.object(atom, "stop_managed_runtime") as stop, patch.object(atom, "nvidia_info", return_value={"memory_free_mb": 4000}):
            result = atom.release_managed_text_runtime_for_image(self.workspace)
        stop.assert_called_once_with(self.workspace)
        self.assertTrue(result["stopped"])
        self.assertEqual(result["gpu_free_memory_mb"], 4000)

    def test_image_runtime_release_leaves_unmanaged_process_alone(self):
        state = atom.load_state(self.workspace)
        state["runtime_process"] = {"pid": 77, "managed": False, "model": "external"}
        atom.save_state(self.workspace, state)
        with patch.object(atom, "stop_managed_runtime") as stop:
            result = atom.release_managed_text_runtime_for_image(self.workspace)
        stop.assert_not_called()
        self.assertEqual(result["reason"], "runtime_not_managed")

    def test_image_runtime_enables_only_memory_flags_reported_by_pinned_help(self):
        executable = self.workspace / "sd-server.exe"
        executable.write_bytes(b"runtime")
        state = atom.load_state(self.workspace)
        state["image_runtime"] = {"executable": str(executable)}
        atom.save_state(self.workspace, state)
        config = atom.load_config(self.workspace)
        config["gpu"]["enabled"] = True
        unavailable = {"endpoint": "127.0.0.1:7861", "port_open": False, "model_api": False, "models": [], "error": "connection refused"}
        ready = {"endpoint": "127.0.0.1:7861", "port_open": True, "model_api": True, "models": ["z-image-turbo-q4"], "error": None}

        class Process:
            pid = 88
            def poll(self): return None

        components = {"diffusion_model": self.workspace / "diffusion.gguf", "vae": self.workspace / "vae.safetensors", "llm": self.workspace / "encoder.gguf"}
        with patch.object(atom, "runtime_help_text", return_value="--max-vram --vae-tiling"), patch.object(atom, "image_probe", side_effect=[unavailable, ready]), patch.object(atom.subprocess, "Popen", return_value=Process()) as popen:
            result = atom.start_image_runtime(self.workspace, config, components)
        command = popen.call_args.args[0]
        self.assertIn("--max-vram", command)
        self.assertIn("0", command)
        self.assertIn("--vae-tiling", command)
        self.assertTrue(result["vae_tiling_available"])
        self.assertIn("startup_elapsed_ms", result)

    def test_image_runtime_skips_unavailable_optional_memory_flags(self):
        executable = self.workspace / "sd-server.exe"
        executable.write_bytes(b"runtime")
        state = atom.load_state(self.workspace)
        state["image_runtime"] = {"executable": str(executable)}
        atom.save_state(self.workspace, state)
        config = atom.load_config(self.workspace)
        unavailable = {"endpoint": "127.0.0.1:7861", "port_open": False, "model_api": False, "models": [], "error": "connection refused"}
        ready = {"endpoint": "127.0.0.1:7861", "port_open": True, "model_api": True, "models": ["z-image-turbo-q4"], "error": None}

        class Process:
            pid = 89
            def poll(self): return None

        with patch.object(atom, "runtime_help_text", return_value="--offload-to-cpu"), patch.object(atom, "image_probe", side_effect=[unavailable, ready]), patch.object(atom.subprocess, "Popen", return_value=Process()) as popen:
            result = atom.start_image_runtime(self.workspace, config, {"diffusion_model": self.workspace / "diffusion.gguf", "vae": self.workspace / "vae.safetensors", "llm": self.workspace / "encoder.gguf"})
        command = popen.call_args.args[0]
        self.assertNotIn("--max-vram", command)
        self.assertNotIn("--vae-tiling", command)
        self.assertFalse(result["vae_tiling_available"])

    def test_gpu_telemetry_aggregates_device_and_per_process_peaks(self):
        samples = [
            {"name": "RTX", "memory_used_mb": 3000, "memory_free_mb": 5000, "utilization_gpu_percent": 20, "process_attribution": "pid_match", "processes": [{"pid": 4, "name": "llama", "memory_used_mb": 1200, "atom": {"atom_service": "llama-server"}}]},
            {"name": "RTX", "memory_used_mb": 5000, "memory_free_mb": 3000, "utilization_gpu_percent": 90, "process_attribution": "pid_match", "processes": [{"pid": 4, "name": "llama", "memory_used_mb": 2100, "atom": {"atom_service": "llama-server"}}]},
        ]
        summary = atom.summarize_gpu_samples(samples)
        self.assertEqual(summary["peak_memory_used_mb"], 5000)
        self.assertEqual(summary["min_memory_free_mb"], 3000)
        self.assertEqual(summary["peak_utilization_gpu_percent"], 90)
        self.assertEqual(summary["processes"][0]["peak_memory_used_mb"], 2100)

    def test_gpu_admission_gives_queued_image_priority(self):
        import time
        gate = atom.GpuAdmissionGate()
        first_background_entered = threading.Event()
        release_first_background = threading.Event()
        image_entered = threading.Event()
        release_image = threading.Event()
        later_background_entered = threading.Event()

        def first_background():
            with gate.background():
                first_background_entered.set()
                release_first_background.wait(2)

        def image():
            with gate.image():
                image_entered.set()
                release_image.wait(2)

        def later_background():
            with gate.background():
                later_background_entered.set()

        first = threading.Thread(target=first_background)
        first.start()
        self.assertTrue(first_background_entered.wait(1))
        image_thread = threading.Thread(target=image)
        image_thread.start()
        deadline = time.monotonic() + 1
        while gate.status()["queued_images"] != 1 and time.monotonic() < deadline:
            time.sleep(0.01)
        later = threading.Thread(target=later_background)
        later.start()
        release_first_background.set()
        self.assertTrue(image_entered.wait(1))
        self.assertFalse(later_background_entered.is_set())
        release_image.set()
        self.assertTrue(later_background_entered.wait(1))
        for thread in (first, image_thread, later):
            thread.join(1)
            self.assertFalse(thread.is_alive())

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
