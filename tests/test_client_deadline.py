"""A response that arrives a few bytes at a time is abandoned at the deadline, which the timeout of a socket would never do."""

from __future__ import annotations

import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import atom_capabilities.atom_server



class Dripping(BaseHTTPRequestHandler):
    def log_message(self, *args):  # type: ignore[no-untyped-def]
        return

    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Length", "100000")
        self.end_headers()
        try:
            for _ in range(1000):
                self.wfile.write(b"x" * 100)
                self.wfile.flush()
                time.sleep(0.05)
        except OSError:
            pass


class DeadlineTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            self.server = ThreadingHTTPServer(("127.0.0.1", 0), Dripping)
        except PermissionError:
            self.skipTest("the sandbox does not allow localhost sockets")
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)

    def test_a_response_that_drips_is_abandoned_at_the_deadline(self) -> None:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.server.server_port}/", timeout=5) as response:
            started = time.monotonic()
            with self.assertRaises(atom_capabilities.atom_server.AtomClientError) as caught:
                atom_capabilities.atom_server.read_with_deadline(response, 1_000_000, time.monotonic() + 0.6)
        self.assertLess(time.monotonic() - started, 3)
        self.assertIn("too slow", str(caught.exception))

    def test_a_response_that_arrives_in_time_is_read_whole(self) -> None:
        class Quick:
            def __init__(self) -> None:
                self.left = b"y" * 200_000

            def read(self, amount: int) -> bytes:
                chunk, self.left = self.left[:amount], self.left[amount:]
                return chunk

        self.assertEqual(200_000, len(atom_capabilities.atom_server.read_with_deadline(Quick(), 1_000_000, time.monotonic() + 5)))


if __name__ == "__main__":
    unittest.main()
