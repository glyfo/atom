"""A render is asked as a job (the video comes in binary), again when the render service of the node is restarting, and as a Skill for a server that has no jobs."""

import base64
import hashlib
import unittest
from unittest import mock

from atom_capabilities import atom_server
from atom_capabilities.atom_server import AtomClientError

VIDEO = b"\x00\x00\x00\x18ftypmp42" + b"v" * 100


class FakeClient:
    def __init__(self, jobs: list[dict] | None = None, jobs_status: int = 202) -> None:
        self.jobs, self.jobs_status, self.calls = list(jobs or []), jobs_status, []

    def request(self, method, path, payload=None):  # type: ignore[no-untyped-def]
        self.calls.append((method, path))
        if (method, path) == ("POST", "/jobs"):
            return self.jobs_status, ({"id": f"job-{len(self.calls)}"} if self.jobs_status == 202 else {"error": {"message": "Endpoint not found"}})
        raise AssertionError((method, path))

    def require(self, method, path, payload=None):  # type: ignore[no-untyped-def]
        self.calls.append((method, path))
        if method == "GET" and path.startswith("/jobs/"):
            return self.jobs.pop(0)
        if (method, path) == ("POST", "/skills/run"):
            return {"artifact": {"name": "video.mp4", "data_b64": base64.b64encode(VIDEO).decode()}, "execution": {"render_elapsed_ms": 5}}
        raise AssertionError((method, path))


def done() -> dict:
    return {"state": "succeeded", "result": {"video": {"width": 1080}, "manifest": {"output_sha256": hashlib.sha256(VIDEO).hexdigest()}, "execution": {"render_elapsed_ms": 41000, "workers": 8}, "artifact": {"name": "video.mp4"}}}


def failed(message: str) -> dict:
    return {"state": "failed", "error": {"message": message}}


class RenderTransportTests(unittest.TestCase):
    def render(self, client: FakeClient, sleeps: list[float] | None = None):  # type: ignore[no-untyped-def]
        record = sleeps if sleeps is not None else []
        with mock.patch("atom_capabilities.providers.AtomServerImages.download", return_value=VIDEO):
            return atom_server._render_with_retries(client, {"fps": 30}, 60_000, sleep=record.append)  # type: ignore[arg-type]

    def test_the_video_comes_as_the_binary_result_of_a_job_with_what_the_node_says_of_the_render(self) -> None:
        response, data = self.render(FakeClient([done()]))
        self.assertEqual(VIDEO, data)
        self.assertEqual((41000, 8), (response["execution"]["render_elapsed_ms"], response["execution"]["workers"]))
        self.assertEqual("job", response["artifact"]["transport"])

    def test_a_server_without_jobs_is_asked_as_a_skill_and_the_video_comes_in_base64(self) -> None:
        client = FakeClient(jobs_status=404)
        response, data = self.render(client)
        self.assertEqual(VIDEO, data)
        self.assertIn(("POST", "/skills/run"), client.calls)

    def test_a_render_service_that_is_restarting_is_asked_again_after_a_pause(self) -> None:
        sleeps: list[float] = []
        client = FakeClient([failed("HyperFrames Producer is unavailable: [WinError 10054] connection closed"), done()])
        response, data = self.render(client, sleeps)
        self.assertEqual(VIDEO, data)
        self.assertEqual([8.0], sleeps)
        self.assertEqual(2, sum(1 for call in client.calls if call == ("POST", "/jobs")))

    def test_a_render_that_failed_to_render_is_not_asked_again(self) -> None:
        sleeps: list[float] = []
        client = FakeClient([failed("render_failed: the composition has no scene")])
        with self.assertRaises(AtomClientError):
            self.render(client, sleeps)
        self.assertEqual([], sleeps)
        self.assertEqual(1, sum(1 for call in client.calls if call == ("POST", "/jobs")))

    def test_the_pauses_are_two_and_after_them_the_error_is_the_error(self) -> None:
        sleeps: list[float] = []
        client = FakeClient([failed("HyperFrames Producer is unavailable")] * 3)
        with self.assertRaises(AtomClientError):
            self.render(client, sleeps)
        self.assertEqual([8.0, 20.0], sleeps)


if __name__ == "__main__":
    unittest.main()
