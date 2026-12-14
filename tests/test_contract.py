"""The client side of the contract of the Atom Server (contract/atom-server-api.v1.json, a copy pinned from glyfo/atom-server): the client asks only what it says."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

CONTRACT = json.loads((Path(__file__).resolve().parents[1] / "contract" / "atom-server-api.v1.json").read_text(encoding="utf-8"))
ENDPOINTS = {item["id"]: item for item in CONTRACT["endpoints"]}


def pattern(path: str) -> re.Pattern[str]:
    return re.compile("^" + re.sub(r"\{[a-z]+\}", "[^/]+", path) + "$")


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
