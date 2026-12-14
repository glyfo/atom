import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import atom_capabilities.atom_server
import atom_cli.server_tests



class GpuResponseArchiveTest(unittest.TestCase):
    def test_remote_gpu_render_requires_capture_fix_server_release(self):
        with self.assertRaisesRegex(atom_capabilities.atom_server.AtomClientError, "needs Atom Server 0.4.35"):
            atom_capabilities.atom_server.require_hyperframes_gpu_server({"server": {"version": "0.4.34"}})
        atom_capabilities.atom_server.require_hyperframes_gpu_server({"server": {"version": "0.4.35"}})

    def test_remote_cpu_render_requires_large_artifact_server_release(self):
        with self.assertRaisesRegex(atom_capabilities.atom_server.AtomClientError, "remote.cpu HyperFrames rendering needs Atom Server 0.4.35"):
            atom_capabilities.atom_server.require_hyperframes_render_server({"server": {"version": "0.4.34"}}, "remote.cpu")
        atom_capabilities.atom_server.require_hyperframes_render_server({"server": {"version": "0.4.35"}}, "remote.cpu")

    def test_response_record_preserves_text_and_usage(self):
        record = atom_cli.server_tests.gpu_response_record(
            Path("/tmp"), 1, "text-generation", "Summarize the incident.",
            {"model": "lfm3-1.7b", "status": "completed", "output": {"text": "Complete answer."},
             "usage": {"prompt_tokens": 7, "completion_tokens": 4, "total_tokens": 11}},
            "passed", 125,
        )
        self.assertEqual(record["input"]["messages"], "Summarize the incident.")
        self.assertEqual(record["output"]["output"]["text"], "Complete answer.")
        self.assertEqual(record["usage"]["status"], "reported")
        self.assertEqual(record["usage"]["reported"]["total_tokens"], 11)

    def test_decision_record_preserves_structured_response_and_partial_usage(self):
        response = {"model": "d1-3b", "status": "completed", "decisions": {
            "answers": {"refund": {"type": "noul", "noul": 0.98}},
            "usage": {"input_tokens": 44, "output_tokens": 0, "source": "llama.cpp.systemone"},
        }}
        record = atom_cli.server_tests.gpu_response_record(Path("/tmp"), 1, "decision", "refund question", response, "passed", 90)
        self.assertEqual(record["output"]["decisions"]["answers"]["refund"]["noul"], 0.98)
        self.assertEqual(record["usage"]["status"], "partial")
        self.assertEqual(record["usage"]["reported"]["output_tokens"], 0)

    def test_failed_request_record_keeps_error_without_fabricating_output(self):
        record = atom_cli.server_tests.gpu_response_record(Path("/tmp"), 1, "decision", "test input", None, "failed", 25, error="timeout")
        self.assertIsNone(record["output"])
        self.assertEqual(record["error"], "timeout")
        self.assertEqual(record["usage"]["status"], "unavailable")

    def test_image_record_uses_relative_artifact_path_and_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            output_dir = Path(temporary)
            image = output_dir / "run-1" / "image-01.png"
            image.parent.mkdir()
            image.write_bytes(b"\x89PNG\r\n\x1a\nsynthetic-image")
            record = atom_cli.server_tests.gpu_response_record(
                output_dir, 1, "image-01", "Editorial vineyard image.",
                {"profile": "z-image-turbo-q4", "file": str(image), "bytes": image.stat().st_size,
                 "execution": {"backend": "stable-diffusion.cpp/cuda"}}, "passed", 125,
                parameters={"atom.image.seed": 43001, "atom.image.width": 512, "atom.image.height": 512},
            )
            self.assertEqual(record["artifact"]["path"], "run-1/image-01.png")
            self.assertEqual(len(record["artifact"]["sha256"]), 64)
            self.assertEqual(record["output"]["file"], "run-1/image-01.png")
            self.assertEqual(record["parameters"]["atom.image.seed"], 43001)

    def test_run_gpu_test_writes_responses_and_links_them_from_manifest(self):
        class Client:
            base_url = "http://127.0.0.1:9077"

            def require(self, method, path):
                if path == "/status":
                    return {"server": {"version": "0.4.33"}}
                return {"gpu": {"available": True}, "software": {}, "bootstrap": {"status": "ready"}}

        def image_response(client, prompt, output, width, height, steps, seed=None):
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"\x89PNG\r\n\x1a\nsynthetic-image")
            return {"result": "saved", "profile": "z-image-turbo-q4", "file": str(output), "bytes": output.stat().st_size,
                    "seed": seed, "execution": {"backend": "stable-diffusion.cpp/cuda"}}

        text = "- 12 minutes of downtime.\n- 8% of payments were declined; retries recovered most orders.\n- No customer data was lost."
        code = "def square(number: int | float) -> int | float:\n    \"\"\"Return the square.\"\"\"\n    return number * number\n"
        scenes = json.dumps({"scenes": [{"beat": "a", "visual": "b", "narration": "c"}] * 3})
        with tempfile.TemporaryDirectory() as temporary:
            output_dir = Path(temporary) / "gpu-test"
            with patch.object(atom_cli.server_tests, "preflight_skill_test"), \
                 patch.object(atom_cli.server_tests, "generate_text", side_effect=[
                     {"model": "lfm3-1.7b", "output": {"text": text}, "usage": {"prompt_tokens": 20, "completion_tokens": 30, "total_tokens": 50}},
                     {"model": "lfm3-1.7b", "output": {"text": scenes}, "usage": {"prompt_tokens": 20, "completion_tokens": 30, "total_tokens": 50}},
                 ]), \
                 patch.object(atom_cli.server_tests, "generate_code", return_value={"model": "lfm3-1.7b", "output": {"text": code}, "usage": {"prompt_tokens": 20, "completion_tokens": 30, "total_tokens": 50}}), \
                 patch.object(atom_cli.server_tests, "decide", return_value={"model": "d1-3b", "status": "completed", "decisions": {"answers": {"refund": {"type": "noul", "noul": 0.9}}, "usage": {"input_tokens": 20, "output_tokens": 0}}}), \
                 patch.object(atom_cli.server_tests, "extract", return_value={"model": "nuextract-2.0-2b", "status": "completed", "output": {"data": {"invoice_number": "1042", "vendor": "Acme", "total": 85}}, "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30}}), \
                 patch.object(atom_cli.server_tests, "generate_image", side_effect=image_response):
                report = atom_cli.server_tests.run_gpu_test(Client(), output_dir, runs=1)

            archive = json.loads((output_dir / "responses.json").read_text())
            manifest = json.loads((output_dir / "manifest.json").read_text())
            self.assertEqual(report["result"], "passed", report["errors"])
            self.assertEqual(len(archive["records"]), 10)
            self.assertEqual(archive["trace_id"], manifest["trace"]["trace_id"])
            self.assertEqual(archive["records"][0]["output"]["output"]["text"], text)
            self.assertEqual(archive["records"][3]["output"]["decisions"]["answers"]["refund"]["noul"], 0.9)
            self.assertEqual(archive["records"][5]["artifact"]["path"], "run-1/image-01.png")
            self.assertEqual(manifest["responses"], {"path": "responses.json", "records": 10})


if __name__ == "__main__":
    unittest.main()
