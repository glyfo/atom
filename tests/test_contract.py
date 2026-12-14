"""The contract of the Atom Server (contract/atom-server-api.v1.json), checked on both sides: the server answers it, the client asks only what it says."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import test_atom as base

CONTRACT = json.loads((Path(__file__).resolve().parents[1] / "contract" / "atom-server-api.v1.json").read_text(encoding="utf-8"))
ENDPOINTS = {item["id"]: item for item in CONTRACT["endpoints"]}


def pattern(path: str) -> re.Pattern[str]:
    return re.compile("^" + re.sub(r"\{[a-z]+\}", "[^/]+", path) + "$")


class ServerContract(unittest.TestCase):
    setUp, tearDown, start_server, raw, wait_for_job, png, generated = (getattr(base.AtomTestCase, name) for name in ("setUp", "tearDown", "start_server", "raw", "wait_for_job", "png", "generated"))

    def expect(self, endpoint: str, status: int, body: bytes) -> dict:
        item = ENDPOINTS[endpoint]
        self.assertIn(status, item["status"], endpoint)
        value = json.loads(body) if body[:1] == b"{" else {}
        for field in item.get("response_required", []):
            self.assertIn(field, value, f"{endpoint} lacks {field}")
        return value

    def test_every_endpoint_of_the_contract_answers_as_it_says(self) -> None:
        self.assertEqual("1", self.raw("GET", "/health")[2] and json.loads(self.raw("GET", "/health")[2])["api_version"])
        for name in ("health", "ready", "status"):
            status, _, body = self.raw("GET", ENDPOINTS[name]["path"])
            self.expect(name, status, body)
        with patch.object(base.atom.JobShim, "_generate_image", return_value=self.generated(self.png())):
            status, _, body = self.raw("POST", "/jobs", {"kind": "image", "input": {"prompt": "p"}, "idempotency_key": "contract"})
            job = self.expect("job-submit", status, body)
            self.wait_for_job(job["id"])
        status, _, body = self.raw("GET", f"/jobs/{job['id']}")
        self.expect("job-state", status, body)
        status, response, _ = self.raw("GET", f"/jobs/{job['id']}/result")
        self.assertIn(status, ENDPOINTS["job-result"]["status"])
        for header in ENDPOINTS["job-result"]["response_headers"]:
            self.assertIsNotNone(response.getheader(header), header)
        self.assertEqual(404, self.raw("GET", "/jobs/job-none")[0])
        status, _, _ = self.raw("DELETE", f"/jobs/{job['id']}")
        self.assertIn(status, ENDPOINTS["job-cancel"]["status"])

    def test_the_final_states_of_a_job_are_in_the_contract(self) -> None:
        from server_jobs import FINAL_STATES
        self.assertLessEqual(set(FINAL_STATES) | {"queued", "running"}, set(CONTRACT["job_states"]))
        self.assertLessEqual(set(FINAL_STATES), set(CONTRACT["job_states"]))

    def test_without_a_token_the_answer_is_the_one_of_the_contract(self) -> None:
        self.start_server()
        import http.client
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        connection.request("GET", "/status")
        self.assertEqual(CONTRACT["unauthenticated_status"], connection.getresponse().status)


class ClientContract(unittest.TestCase):
    def test_the_provider_asks_only_paths_that_the_contract_names(self) -> None:
        import tempfile
        from atom_capabilities.atom_server import AtomClient
        from atom_capabilities.providers import AtomServerImages
        from tests.test_providers import fake_server

        asked: list[tuple[str, str]] = []
        state = {"data": b"\x89PNG\r\n\x1a\n" + b"x" * 50}
        server = fake_server(state)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        client = AtomClient(f"http://127.0.0.1:{server.server_port}", "t")
        original = client.request

        def recording(method, path, payload=None):
            asked.append((method, path))
            return original(method, path, payload)

        client.request = recording  # type: ignore[method-assign]
        AtomServerImages(client, sleep=lambda s: None).generate("a", Path(tempfile.mkdtemp()) / "a.png", 64, 64, 4)
        allowed = [(item["method"], pattern(item["path"])) for item in CONTRACT["endpoints"]]
        for method, path in asked + [("GET", "/jobs/job-1/result")]:
            self.assertTrue(any(m == method and p.match(path) for m, p in allowed), f"{method} {path} is not in the contract")


if __name__ == "__main__":
    unittest.main()
