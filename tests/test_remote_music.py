from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from atom_capabilities.atom_server import AtomClientError, remote_music_generate


class FakeClient:
    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.calls: list[tuple[str, str, dict]] = []

    def require(self, method: str, path: str, payload: dict) -> dict:
        self.calls.append((method, path, payload))
        return self.payload

    def download_artifact(self, artifact_id: str, output: Path, *, expected_sha256: str) -> dict:
        audio = self.payload["test_audio"]
        actual = hashlib.sha256(audio).hexdigest()
        if actual != expected_sha256:
            raise AtomClientError("Atom media artifact failed its SHA-256 check")
        output.write_bytes(audio)
        return {"bytes": len(audio), "sha256": actual}

    def delete_artifact(self, _artifact_id: str) -> None:
        return None


class RemoteMusicClientTests(unittest.TestCase):
    def test_saves_only_a_hash_verified_wav_and_reports_node_execution(self) -> None:
        data = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * 32
        response = {"status": "completed", "skill": "music.generate", "output": {"artifact": {"id": "a" * 32, "extension": ".wav", "sha256": hashlib.sha256(data).hexdigest()}}, "execution": {"location": "windows-cpu"}, "metadata": {"seconds": 6}, "test_audio": data}
        client = FakeClient(response)
        with tempfile.TemporaryDirectory() as directory, patch("atom_capabilities.atom_server.client_for", return_value=client):
            path = Path(directory) / "track.wav"
            result = remote_music_generate(6, path)
            self.assertEqual(data, path.read_bytes())
        self.assertEqual("windows-cpu", result["execution"]["location"])
        self.assertEqual(("POST", "/skills/run", {"skill": "music.generate", "input": {"seconds": 6, "seed": 7}}), client.calls[0])

    def test_rejects_an_artifact_with_a_bad_hash(self) -> None:
        response = {"output": {"artifact": {"id": "a" * 32, "extension": ".wav", "sha256": "0" * 64}}, "test_audio": b"RIFFxxxxWAVEpayload"}
        with patch("atom_capabilities.atom_server.client_for", return_value=FakeClient(response)), tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(AtomClientError, "SHA-256 check"):
                remote_music_generate(6, Path(directory) / "track.wav")


if __name__ == "__main__":
    unittest.main()
