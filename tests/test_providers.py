from __future__ import annotations

import base64
import hashlib
import io
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from atom_capabilities.atom_server import AtomClient
from atom_capabilities.providers import AtomServerImages, CloudflareImages, Fallback, ProviderError, image_provider

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 100


def fake_server(state: dict):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def send(self, code, body, headers=None):
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state.setdefault("posts", []).append((self.path, body))
            if state.get("no_jobs"):
                return self.send(404, {"error": {"message": "no"}})
            self.send(202, {"id": "job-1", "created": True})

        def do_GET(self):
            if self.path.endswith("/result"):
                state["downloads"] = state.get("downloads", 0) + 1
                data = state["data"]
                start = int(self.headers["Range"][6:-1]) if self.headers.get("Range") else 0
                digest = hashlib.sha256(data).hexdigest()
                if state.get("cut") and state["downloads"] == 1:  # an interrupted first answer
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("X-Content-SHA256", digest)
                    self.end_headers()
                    self.wfile.write(data[:40])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                self.send(206 if start else 200, data[start:], {"X-Content-SHA256": digest})
            else:
                self.send(200, state.get("job", {"state": "succeeded", "profile": "sdxl"}))

        def do_DELETE(self):
            state["deleted"] = True
            self.send(200, {})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def atom(self, state):
        server = fake_server(state)
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        return AtomServerImages(AtomClient(f"http://127.0.0.1:{server.server_port}", "t"), sleep=lambda s: None)

    def test_the_atom_server_job_is_submitted_polled_and_downloaded(self):
        state = {"data": PNG}
        result = self.atom(state).generate("a cat", self.tmp / "a.png", 64, 64, 4)
        self.assertEqual((self.tmp / "a.png").read_bytes(), PNG)
        self.assertEqual((result["provider"], result["api"], result["job"]), ("atom-server", "jobs", "job-1"))
        self.assertEqual(state["posts"][0][0], "/jobs")
        self.assertTrue(state["posts"][0][1]["idempotency_key"])

    def test_an_interrupted_download_is_resumed_and_checked(self):
        state = {"data": PNG, "cut": True}
        self.atom(state).generate("a cat", self.tmp / "a.png", 64, 64, 4)
        self.assertEqual((self.tmp / "a.png").read_bytes(), PNG)
        self.assertGreaterEqual(state["downloads"], 2)

    def test_a_failed_job_says_why(self):
        with self.assertRaisesRegex(ProviderError, "failed.*boom"):
            self.atom({"data": PNG, "job": {"state": "failed", "error": "boom"}}).generate("a", self.tmp / "a.png", 64, 64, 4)

    def test_a_server_without_jobs_gets_the_synchronous_call(self):
        provider = self.atom({"data": PNG, "no_jobs": True})
        with mock.patch("atom_capabilities.providers.generate_image", return_value={"result": "saved", "profile": "p"}) as call:
            result = provider.generate("a", self.tmp / "a.png", 64, 64, 4)
        call.assert_called_once()
        self.assertEqual((result["provider"], result["api"]), ("atom-server", "synchronous"))

    def test_a_job_that_never_finishes_is_cancelled(self):
        state = {"data": PNG, "job": {"state": "running"}}
        provider = self.atom(state)
        provider.wait_seconds = 0.0
        with self.assertRaisesRegex(ProviderError, "did not finish"):
            provider.generate("a", self.tmp / "a.png", 64, 64, 4)
        self.assertTrue(state["deleted"])

    def test_cloudflare_makes_a_png_and_says_the_cost(self):
        from PIL import Image
        jpeg = io.BytesIO()
        Image.new("RGB", (32, 32), "red").save(jpeg, format="JPEG")
        seen = {}

        def post(url, headers, body):
            seen.update(url=url, headers=headers, body=body)
            return {"success": True, "result": {"image": base64.b64encode(jpeg.getvalue()).decode()}}

        result = CloudflareImages("acc", "tok", post=post).generate("a dog", self.tmp / "c.png", 64, 64, 20)
        self.assertTrue((self.tmp / "c.png").read_bytes().startswith(b"\x89PNG"))
        self.assertEqual(Image.open(self.tmp / "c.png").size, (64, 64))
        self.assertEqual(seen["body"]["steps"], 8)
        self.assertIn("/accounts/acc/ai/run/@cf/black-forest-labs/flux-1-schnell", seen["url"])
        self.assertEqual((result["provider"], result["cost_usd"]), ("cloudflare-workers-ai", round(0.000053 + 8 * 0.00011, 6)))

    def test_cloudflare_errors_are_provider_errors(self):
        with self.assertRaises(ProviderError):
            CloudflareImages("a", "t", post=lambda *a: {"success": False, "errors": [{"message": "no"}]}).generate("x", self.tmp / "c.png", 64, 64, 4)

    def test_the_fallback_tries_the_next_provider_and_the_answer_names_it(self):
        class Bad:
            name = "bad"
            def generate(self, *a): raise ProviderError("down")
        class Good:
            name = "good"
            def generate(self, *a): return {"provider": "good"}
        self.assertEqual(Fallback([Bad(), Good()]).generate("p", self.tmp / "x", 1, 1, 1)["provider"], "good")
        with self.assertRaisesRegex(ProviderError, "bad: down"):
            Fallback([Bad()]).generate("p", self.tmp / "x", 1, 1, 1)

    def test_the_provider_comes_from_the_configuration(self):
        with mock.patch.dict("os.environ", {"CLOUDFLARE_ACCOUNT_ID": "a", "CLOUDFLARE_API_TOKEN": "t"}):
            self.assertIsInstance(image_provider("cloudflare"), CloudflareImages)
        with self.assertRaises(ProviderError):
            image_provider("nope", client=mock.Mock())
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch("atom_capabilities.providers.keychain_read", side_effect=ProviderError("none")):
            with self.assertRaises(ProviderError):
                image_provider("cloudflare")


if __name__ == "__main__":
    unittest.main()
