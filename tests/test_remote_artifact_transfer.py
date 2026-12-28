from __future__ import annotations

import hashlib
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from atom_capabilities.atom_server import AtomClient, remote_audio_mix, remote_speech_transcription, remote_voice_synthesis


class ArtifactHandler(BaseHTTPRequestHandler):
    payload = b""
    identifier = "a" * 32
    expected = ""

    def log_message(self, *_args) -> None:  # type: ignore[no-untyped-def]
        return

    def do_POST(self) -> None:
        self.payload = self.rfile.read(int(self.headers["Content-Length"]))
        self.__class__.payload = self.payload
        self.__class__.expected = hashlib.sha256(self.payload).hexdigest()
        body = json.dumps({"id": self.identifier, "bytes": len(self.payload), "sha256": self.expected}).encode()
        self.send_response(201)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.payload)))
        self.send_header("X-Artifact-SHA256", self.expected)
        self.end_headers()
        self.wfile.write(self.payload)


class RemoteArtifactTransferTests(unittest.TestCase):
    def test_remote_voice_downloads_verified_wav_and_cleans_server_artifact(self) -> None:
        class FakeClient:
            deleted: list[str] = []
            def require(self, _method: str, _path: str, payload: dict) -> dict:
                if payload.get("skill") != "voice.synthesis":
                    raise AssertionError(payload)
                return {"status": "completed", "output": {"artifact": {"id": "d" * 32, "sha256": "a" * 64, "extension": ".wav"}}, "execution": {"location": "windows-cpu"}, "metadata": {"duration_seconds": 4}}
            def download_artifact(self, _identifier: str, output: Path, *, expected_sha256: str) -> dict:
                with output.open("wb") as stream:
                    stream.write(b"RIFF" + b"\0" * 4 + b"WAVE" + b"\0" * 40)
                return {"bytes": 52, "sha256": expected_sha256}
            def delete_artifact(self, identifier: str) -> None:
                self.deleted.append(identifier)
        fake = FakeClient()
        with TemporaryDirectory() as directory, patch("atom_capabilities.atom_server.client_for", return_value=fake):
            result = remote_voice_synthesis("Hola", "es", 145, 5, Path(directory) / "voice.wav")
        self.assertEqual("windows-cpu", result["execution"]["location"])
        self.assertEqual(["d" * 32], fake.deleted)

    def test_remote_transcription_uploads_video_and_cleans_server_artifact(self) -> None:
        class FakeClient:
            deleted: list[str] = []
            def upload_artifact(self, _path: Path) -> dict[str, str]:
                return {"id": "e" * 32}
            def require(self, _method: str, _path: str, payload: dict) -> dict:
                expected = {"skill": "speech.transcription", "input": {"video_artifact": "e" * 32, "script": "Hola", "language": "es"}}
                if payload != expected:
                    raise AssertionError(payload)
                return {"status": "completed", "output": {"subtitles_srt": "1\n00:00:00,000 --> 00:00:01,000\nHola\n"}, "execution": {"location": "windows-cpu"}}
            def delete_artifact(self, identifier: str) -> None:
                self.deleted.append(identifier)
        fake = FakeClient()
        with TemporaryDirectory() as directory, patch("atom_capabilities.atom_server.client_for", return_value=fake):
            video = Path(directory) / "video.mp4"
            video.write_bytes(b"video")
            result = remote_speech_transcription(video, "Hola", "es")
        self.assertIn("Hola", result["subtitles_srt"])
        self.assertEqual(["e" * 32], fake.deleted)

    def test_upload_and_download_streams_and_verifies_large_media(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), ArtifactHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            data = bytes(range(256)) * 12000
            with TemporaryDirectory() as directory:
                root = Path(directory)
                source, output = root / "input.mp4", root / "output.mp4"
                source.write_bytes(data)
                client = AtomClient(f"http://127.0.0.1:{server.server_port}", "test-token")
                uploaded = client.upload_artifact(source)
                saved = client.download_artifact(uploaded["id"], output, expected_sha256=uploaded["sha256"])
                self.assertEqual(data, output.read_bytes())
                self.assertEqual(len(data), saved["bytes"])
                self.assertEqual(uploaded["sha256"], saved["sha256"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_remote_mix_uploads_three_sources_downloads_mp4_and_deletes_temporary_artifacts(self) -> None:
        class FakeClient:
            def __init__(self) -> None:
                self.uploaded: list[str] = []
                self.deleted: list[str] = []

            def upload_artifact(self, _path: Path) -> dict[str, str]:
                identifier = f"{len(self.uploaded) + 1:032x}"
                self.uploaded.append(identifier)
                return {"id": identifier}

            def require(self, _method: str, _path: str, _payload: dict) -> dict:
                return {"status": "completed", "output": {"artifact": {"id": "f" * 32, "sha256": "b" * 64, "extension": ".mp4"}}, "execution": {"location": "windows-cpu"}, "metadata": {"audio": {"measured_levels": {"integrated_lufs": -16}}}}

            def download_artifact(self, _artifact_id: str, output: Path, *, expected_sha256: str) -> dict:
                output.write_bytes(b"remote-mp4")
                return {"path": str(output), "bytes": 9, "sha256": expected_sha256}

            def delete_artifact(self, artifact_id: str) -> None:
                self.deleted.append(artifact_id)

        fake = FakeClient()
        with TemporaryDirectory() as directory, patch("atom_capabilities.atom_server.client_for", return_value=fake):
            root = Path(directory)
            inputs = [root / name for name in ("video.mp4", "voice.wav", "music.wav")]
            for path in inputs:
                path.write_bytes(b"input")
            result = remote_audio_mix(*inputs, root / "mixed.mp4")
            self.assertEqual(b"remote-mp4", (root / "mixed.mp4").read_bytes())
        self.assertEqual("windows-cpu", result["execution"]["location"])
        self.assertEqual(4, len(fake.deleted))


if __name__ == "__main__":
    unittest.main()
