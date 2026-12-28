"""The HTTP client of an Atom Server: pairing, requests, images, text, video and the render on its GPU."""

from __future__ import annotations

import argparse
import http.client
import hashlib
import io
import json
import base64
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional, Tuple
from media_motion import MotionDesignError, apply_skill as apply_motion_skill


DEFAULT_MODEL = "lfm3-1.7b"


MIN_SERVER_VERSION = "0.4.26"


HYPERFRAMES_GPU_MIN_SERVER_VERSION = "0.4.35"


READY_TIMEOUT_SECONDS = 7200


MEDIA_RESPONSE_LIMIT = 384 * 1024 * 1024


HYPERFRAMES_OUTPUT_LIMIT = 256 * 1024 * 1024


class AtomClientError(Exception):
    pass


def client_home() -> Path:
    return Path(os.environ.get("ATOM_CLIENT_HOME", Path.home() / "Library" / "Application Support" / "Atom"))


def config_path() -> Path:
    return client_home() / "connections.json"


def load_connections() -> dict[str, Any]:
    path = config_path()
    if not path.exists():
        return {"default": None, "nodes": {}}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise AtomClientError("Connection configuration is invalid")
    if isinstance(value.get("nodes"), dict):
        return {"default": value.get("default"), "nodes": value["nodes"]}
    # Migrate the first client format, where node names were top-level keys.
    nodes = {name: item for name, item in value.items() if isinstance(item, dict) and isinstance(item.get("url"), str)}
    return {"default": next(iter(nodes), None), "nodes": nodes}


def save_connections(value: dict[str, Any]) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def keychain_store(name: str, token: str) -> None:
    try:
        subprocess.run(["security", "add-generic-password", "-U", "-s", "atom-cli", "-a", name, "-w", token], check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise AtomClientError("Cannot save the Atom token in the macOS Keychain") from error


def keychain_read(name: str) -> str:
    try:
        result = subprocess.run(["security", "find-generic-password", "-s", "atom-cli", "-a", name, "-w"], check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise AtomClientError(f"No token is saved for node: {name}") from error
    return result.stdout.strip()


def read_with_deadline(response: Any, limit: int, deadline: float, chunk: int = 65536) -> bytes:
    """Read a response in chunks and give up at the deadline.

    The timeout of a socket measures the silence between two reads, so a response that keeps arriving a few bytes at a time never
    expires by itself. The deadline bounds the whole transfer.
    """
    parts: list[bytes] = []
    size = 0
    while size < limit:
        if time.monotonic() > deadline:
            raise AtomClientError(f"Atom response was too slow: {size} bytes arrived before the deadline")
        # read1 returns what has arrived, so the deadline is checked after every packet and not after every chunk.
        data = getattr(response, "read1", response.read)(min(chunk, limit - size))
        if not data:
            break
        parts.append(data)
        size += len(data)
    return b"".join(parts)


class AtomClient:
    def __init__(self, base_url: str, token: str):
        self.base_url, self.token = base_url.rstrip("/"), token

    def request(self, method: str, path: str, payload: Optional[dict[str, Any]] = None) -> Tuple[int, dict[str, Any]]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(self.base_url + path, data=data, method=method, headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        try:
            hyperframes_render = path == "/skills/run" and isinstance(payload, dict) and payload.get("skill") == "hyperframes.render"
            long_media_skill = path == "/skills/run" and isinstance(payload, dict) and payload.get("skill") in {"music.generate", "audio.mix"}
            timeout = 14400 if path == "/video" or hyperframes_render else 1800 if long_media_skill else 300 if path in ("/image", "/skills/run", "/decide", "/run", "/v1/chat/completions") else 30
            deadline = time.monotonic() + (timeout if path == "/video" or hyperframes_render else 2 * timeout)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                limit = MEDIA_RESPONSE_LIMIT if path in ("/image", "/video", "/skills/run") else 32 * 1024 * 1024
                raw = read_with_deadline(response, limit + 1, deadline)
                if len(raw) > limit:
                    raise AtomClientError("Atom response exceeds the media limit")
                return response.status, json.loads(raw or b"{}")
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read() or b"{}")
            except json.JSONDecodeError as decode_error:
                raise AtomClientError(f"Atom returned HTTP {error.code} without JSON") from decode_error
        except (urllib.error.URLError, OSError) as error:
            raise AtomClientError(f"Cannot connect to Atom: {error}") from error

    def require(self, method: str, path: str, payload: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        status, body = self.request(method, path, payload)
        if not 200 <= status < 300:
            message = body.get("error", {}).get("message", f"HTTP {status}")
            raise AtomClientError(str(message))
        return body

    def _artifact_connection(self, timeout: float) -> tuple[http.client.HTTPConnection, str]:
        parsed = urllib.parse.urlsplit(self.base_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise AtomClientError("Atom node URL must use HTTP or HTTPS and include a host")
        connection_type = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        connection = connection_type(parsed.hostname, parsed.port, timeout=timeout)
        return connection, parsed.netloc

    def upload_artifact(self, path: Path) -> dict[str, Any]:
        """Stream one local media artifact to Atom Server without base64 or a second in-memory copy."""
        source_path = path.expanduser().resolve()
        if not source_path.is_file() or source_path.stat().st_size == 0:
            raise AtomClientError(f"Media artifact is missing or empty: {source_path}")
        size = source_path.stat().st_size
        digest = hashlib.sha256()
        with source_path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        expected = digest.hexdigest()
        connection, host = self._artifact_connection(1800)
        try:
            connection.putrequest("POST", "/media/artifacts", skip_host=True)
            connection.putheader("Host", host)
            connection.putheader("Authorization", "Bearer " + self.token)
            connection.putheader("Content-Type", "application/octet-stream")
            connection.putheader("Content-Length", str(size))
            connection.putheader("X-Artifact-SHA256", expected)
            connection.putheader("X-Artifact-Extension", source_path.suffix.lower() or ".bin")
            connection.putheader("X-Request-Id", uuid.uuid4().hex)
            connection.endheaders()
            with source_path.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    connection.send(chunk)
            response = connection.getresponse()
            raw = read_with_deadline(response, 1024 * 1024, time.monotonic() + 1800)
            body = json.loads(raw or b"{}")
            if response.status != 201:
                message = body.get("error", {}).get("message", f"HTTP {response.status}")
                raise AtomClientError(str(message))
            if body.get("bytes") != size or body.get("sha256") != expected or not isinstance(body.get("id"), str):
                raise AtomClientError("Atom Server returned invalid media artifact metadata")
            return body
        except (urllib.error.URLError, OSError, http.client.HTTPException, json.JSONDecodeError) as error:
            raise AtomClientError(f"Could not upload media artifact to Atom: {error}") from error
        finally:
            connection.close()

    def download_artifact(self, artifact_id: str, output: Path, *, expected_sha256: Optional[str] = None) -> dict[str, Any]:
        """Stream a remote media artifact to a temporary file, verify it, then atomically publish it locally."""
        if not re.fullmatch(r"[a-f0-9]{32}", artifact_id):
            raise AtomClientError("Atom media artifact id is invalid")
        connection, host = self._artifact_connection(1800)
        temporary = output.with_name(output.name + ".atom-tmp")
        output.parent.mkdir(parents=True, exist_ok=True)
        digest, received = hashlib.sha256(), 0
        try:
            connection.putrequest("GET", "/media/artifacts/" + artifact_id, skip_host=True)
            connection.putheader("Host", host)
            connection.putheader("Authorization", "Bearer " + self.token)
            connection.putheader("X-Request-Id", uuid.uuid4().hex)
            connection.endheaders()
            response = connection.getresponse()
            if response.status != 200:
                raw = read_with_deadline(response, 1024 * 1024, time.monotonic() + 60)
                try:
                    message = json.loads(raw or b"{}").get("error", {}).get("message", f"HTTP {response.status}")
                except json.JSONDecodeError:
                    message = f"HTTP {response.status}"
                raise AtomClientError(str(message))
            length_header = response.getheader("Content-Length")
            try:
                expected_length = int(length_header or "-1")
            except ValueError:
                raise AtomClientError("Atom media artifact response has an invalid Content-Length") from None
            if not 0 < expected_length <= HYPERFRAMES_OUTPUT_LIMIT:
                raise AtomClientError("Atom media artifact response is empty or exceeds the 256 MiB limit")
            with temporary.open("wb") as destination:
                deadline = time.monotonic() + 1800
                while received < expected_length:
                    if time.monotonic() > deadline:
                        raise AtomClientError(f"Atom media artifact download exceeded its deadline at {received} bytes")
                    chunk = response.read(min(1024 * 1024, expected_length - received))
                    if not chunk:
                        raise AtomClientError(f"Atom media artifact download ended at {received} of {expected_length} bytes")
                    destination.write(chunk)
                    digest.update(chunk)
                    received += len(chunk)
            actual = digest.hexdigest()
            server_hash = response.getheader("X-Artifact-SHA256")
            if (expected_sha256 and actual != expected_sha256) or (server_hash and actual != server_hash):
                raise AtomClientError("Atom media artifact failed its SHA-256 check")
            temporary.replace(output)
            return {"path": str(output), "bytes": received, "sha256": actual}
        except AtomClientError:
            temporary.unlink(missing_ok=True)
            raise
        except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
            temporary.unlink(missing_ok=True)
            raise AtomClientError(f"Could not download media artifact from Atom: {error}") from error
        finally:
            connection.close()

    def delete_artifact(self, artifact_id: str) -> None:
        self.require("DELETE", "/media/artifacts/" + artifact_id)


def apply_remote_motion_skill(args: argparse.Namespace, skill: str) -> dict[str, Any]:
    """Run a declarative motion Skill on Atom Server, then persist its returned artifacts locally."""
    root = Path(args.input_dir).expanduser().resolve()
    if getattr(args, "factory_execution", False):
        # Factory motion skills only construct deterministic frame-based plans.
        # Keep this CPU work beside the Line workspace; the actual HyperFrames
        # render remains explicitly remote.gpu. This also avoids relying on an
        # older server-side planner for timeline frame quantization.
        if skill == "motion.scene":
            (root / "motion-plan.json").unlink(missing_ok=True)
        try:
            result = apply_motion_skill(
                root, skill,
                config_path=Path(args.config).expanduser().resolve() if getattr(args, "config", None) else None,
                scene_id=getattr(args, "scene", None),
            )
        except MotionDesignError as error:
            raise AtomClientError(f"Local Factory motion planning failed: {error}") from error
        return {
            **result,
            "location": "local.cpu",
            "execution": {"provider": "local.cpu", "purpose": "deterministic motion planning"},
            "project_dir": str(root),
        }
    scene_file = root / "scene.json"
    if not scene_file.is_file():
        raise AtomClientError(f"Motion project not found: {scene_file}")
    plan_file = root / "motion-plan.json"
    previous_components: dict[str, Any] = {}
    if skill == "motion.scene":
        # Start a fresh design pass. A prior Run attempt may have left a partial
        # motion-plan in the project directory.
        plan_file.unlink(missing_ok=True)
    elif plan_file.is_file():
        try:
            prior_plan = json.loads(plan_file.read_text(encoding="utf-8"))
            if isinstance(prior_plan, dict) and isinstance(prior_plan.get("components"), dict):
                previous_components = prior_plan["components"]
        except (OSError, json.JSONDecodeError):
            previous_components = {}
    try:
        project = json.loads(scene_file.read_text(encoding="utf-8"))
        supplied_config = json.loads(Path(args.config).expanduser().read_text(encoding="utf-8")) if args.config else {}
        cues_file = root / "caption-cues.json"
        cues = json.loads(cues_file.read_text(encoding="utf-8")) if cues_file.is_file() else None
    except (OSError, json.JSONDecodeError) as error:
        raise AtomClientError(f"Could not read motion Skill inputs: {error}") from error
    if not isinstance(project, dict) or not isinstance(supplied_config, dict):
        raise AtomClientError("scene.json and motion config must contain JSON objects")
    if supplied_config:
        if supplied_config.get("schema") != "atom.motion-skill-config/v1":
            raise AtomClientError("Motion config must use schema atom.motion-skill-config/v1")
        if supplied_config.get("skill") not in (None, skill):
            raise AtomClientError(f"Motion config is for {supplied_config.get('skill')}, not {skill}")
        config = supplied_config.get("config", {})
    else:
        config = {}
    try:
        response = client_for(getattr(args, "name", None)).require("POST", "/skills/run", {
            "skill": skill,
            "input": {"project": project, "config": config, "scene_id": getattr(args, "scene", None), "caption_cues": cues},
        })
    except AtomClientError as error:
        if "HTTP 404" in str(error):
            raise AtomClientError("This Atom Server does not support remote motion Skills yet. Install server 0.4.26 on Windows, then run atom start.") from error
        raise
    output = response.get("output", {})
    updated_project, plan = output.get("project"), output.get("motion_plan")
    if not isinstance(updated_project, dict) or not isinstance(plan, dict):
        raise AtomClientError("Atom Server returned an invalid motion Skill artifact")
    if previous_components:
        current_components = plan.get("components", {})
        if not isinstance(current_components, dict):
            raise AtomClientError("Atom Server returned invalid motion component metadata")
        plan["components"] = {**previous_components, **current_components}
    temporary_scene, temporary_plan = scene_file.with_suffix(".json.atom-tmp"), plan_file.with_suffix(".json.atom-tmp")
    try:
        temporary_scene.write_text(json.dumps(updated_project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary_plan.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary_scene.replace(scene_file)
        temporary_plan.replace(plan_file)
    except OSError as error:
        temporary_scene.unlink(missing_ok=True)
        temporary_plan.unlink(missing_ok=True)
        raise AtomClientError(f"Could not save remote motion Skill artifacts: {error}") from error
    return {"status": "succeeded", "skill": skill, "location": response.get("execution", {}).get("location"), "execution": response.get("execution"), "project_dir": str(root), "motion_plan": str(plan_file), "schema": response.get("metadata", {}).get("schema")}


def pair_node(url: str, name: str, code: str) -> str:
    payload = json.dumps({"name": name, "code": code}).encode("utf-8")
    request = urllib.request.Request(url.rstrip("/") + "/pair", data=payload, method="POST", headers={"Content-Type": "application/json", "Cache-Control": "no-store"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read() or b"{}")
            message = body.get("error", {}).get("message", f"HTTP {error.code}")
        except json.JSONDecodeError:
            message = f"HTTP {error.code}"
        raise AtomClientError(str(message)) from error
    except (urllib.error.URLError, OSError) as error:
        raise AtomClientError(f"Cannot connect to Atom: {error}") from error
    token = body.get("token")
    if not isinstance(token, str) or len(token) < 24:
        raise AtomClientError("Atom returned no valid pairing token")
    return token


def connection_url(url: Optional[str], host: Optional[str], port: int) -> str:
    if url:
        return url.rstrip("/")
    if not 1 <= port <= 65535:
        raise AtomClientError("Atom server port must be between 1 and 65535")
    selected_host = host or input("Windows server IP: ").strip()
    if not selected_host:
        raise AtomClientError("Windows server IP is required")
    return f"http://{selected_host}:{port}"


def default_client_name() -> str:
    name = socket.gethostname().strip()
    return name[:64] if name else "mac"


def client_for(name: Optional[str]) -> AtomClient:
    connections = load_connections()
    selected = name or connections.get("default")
    connection = connections["nodes"].get(selected)
    if not connection or not isinstance(connection.get("url"), str):
        raise AtomClientError("No Atom node is configured. Run: atom connect")
    return AtomClient(connection["url"], keychain_read(str(selected)))


def remote_music_generate(seconds: float, output: Path, *, seed: int = 7, name: Optional[str] = None) -> dict[str, Any]:
    """Generate the soundtrack on Atom Server and atomically save its verified WAV artifact."""
    client = client_for(name)
    artifact_id: Optional[str] = None
    try:
        result = client.require("POST", "/skills/run", {"skill": "music.generate", "input": {"seconds": seconds, "seed": seed}})
    except AtomClientError as error:
        if "music.generate" in str(error) and ("not registered" in str(error) or "Unknown Skill" in str(error)):
            raise AtomClientError("Remote music generation needs Atom Server 0.6.27 or later. Update the Windows server, then reconnect.") from error
        raise
    artifact = result.get("output", {}).get("artifact", {}) if isinstance(result.get("output"), dict) else {}
    artifact_id = artifact.get("id") if isinstance(artifact.get("id"), str) else None
    expected = artifact.get("sha256")
    if not artifact_id or not isinstance(expected, str) or artifact.get("extension") != ".wav":
        if artifact_id:
            try:
                client.delete_artifact(artifact_id)
            except AtomClientError:
                pass
        raise AtomClientError("Atom Server returned an invalid music artifact")
    try:
        downloaded = client.download_artifact(artifact_id, output, expected_sha256=expected)
        with output.open("rb") as stream:
            header = stream.read(12)
        if downloaded["bytes"] < 44 or not header.startswith(b"RIFF") or header[8:12] != b"WAVE":
            output.unlink(missing_ok=True)
            raise AtomClientError("Atom Server returned an invalid WAV artifact")
        return {"status": result.get("status"), "skill": "music.generate", "execution": result.get("execution", {}), "metadata": result.get("metadata", {}), "path": str(output)}
    finally:
        if artifact_id:
            try:
                client.delete_artifact(artifact_id)
            except AtomClientError:
                pass


def remote_audio_mix(video: Path, voice: Path, music: Path, output: Path, *, name: Optional[str] = None) -> dict[str, Any]:
    """Upload inputs as bounded binary artifacts, mix them on Atom Server, and verify the downloaded MP4."""
    client = client_for(name)
    uploaded: list[str] = []
    output_id: Optional[str] = None
    try:
        inputs: dict[str, str] = {}
        for key, path in (("video_artifact", video), ("voice_artifact", voice), ("music_artifact", music)):
            artifact = client.upload_artifact(path)
            artifact_id = str(artifact["id"])
            uploaded.append(artifact_id)
            inputs[key] = artifact_id
        result = client.require("POST", "/skills/run", {"skill": "audio.mix", "input": inputs})
        artifact = result.get("output", {}).get("artifact", {}) if isinstance(result.get("output"), dict) else {}
        output_id = artifact.get("id") if isinstance(artifact.get("id"), str) else None
        expected_sha = artifact.get("sha256")
        if not output_id or not isinstance(expected_sha, str) or artifact.get("extension") != ".mp4":
            raise AtomClientError("Atom Server returned invalid metadata for the mixed MP4")
        downloaded = client.download_artifact(output_id, output, expected_sha256=expected_sha)
        return {"status": result.get("status"), "skill": "audio.mix", "execution": result.get("execution", {}), "metadata": result.get("metadata", {}), "path": str(output), "bytes": downloaded["bytes"], "sha256": downloaded["sha256"]}
    except AtomClientError as error:
        if "audio.mix" in str(error) and ("not registered" in str(error) or "Unknown Skill" in str(error)):
            raise AtomClientError("Remote audio mixing needs Atom Server 0.6.27 or later. Update the Windows server, then reconnect.") from error
        raise
    finally:
        for artifact_id in [*uploaded, *([output_id] if output_id else [])]:
            try:
                client.delete_artifact(artifact_id)
            except AtomClientError:
                pass


def remote_voice_synthesis(text: str, language: str, pace_wpm: int, target_seconds: float, output: Path, *, name: Optional[str] = None) -> dict[str, Any]:
    client = client_for(name)
    artifact_id: Optional[str] = None
    try:
        result = client.require("POST", "/skills/run", {"skill": "voice.synthesis", "input": {"text": text, "language": language, "pace_wpm": pace_wpm, "target_seconds": target_seconds}})
    except AtomClientError as error:
        if "voice.synthesis" in str(error) and ("not registered" in str(error) or "Unknown Skill" in str(error)):
            raise AtomClientError("Remote voice production needs Atom Server 0.6.27 or later. Update the Windows server, then reconnect.") from error
        raise
    artifact = result.get("output", {}).get("artifact", {}) if isinstance(result.get("output"), dict) else {}
    artifact_id = artifact.get("id") if isinstance(artifact.get("id"), str) else None
    expected = artifact.get("sha256")
    if not artifact_id or not isinstance(expected, str) or artifact.get("extension") != ".wav":
        if artifact_id:
            try:
                client.delete_artifact(artifact_id)
            except AtomClientError:
                pass
        raise AtomClientError("Atom Server returned invalid narration artifact metadata")
    try:
        downloaded = client.download_artifact(artifact_id, output, expected_sha256=expected)
        with output.open("rb") as audio:
            header = audio.read(12)
        if downloaded["bytes"] < 44 or not header.startswith(b"RIFF") or header[8:12] != b"WAVE":
            output.unlink(missing_ok=True)
            raise AtomClientError("Atom Server returned an invalid narration WAV")
        return {"status": result.get("status"), "skill": "voice.synthesis", "execution": result.get("execution", {}), "metadata": result.get("metadata", {}), "path": str(output)}
    finally:
        try:
            client.delete_artifact(artifact_id)
        except AtomClientError:
            pass


def remote_speech_transcription(video: Path, script: str, language: str, *, name: Optional[str] = None) -> dict[str, Any]:
    client = client_for(name)
    artifact_id: Optional[str] = None
    try:
        artifact = client.upload_artifact(video)
        artifact_id = str(artifact["id"])
        result = client.require("POST", "/skills/run", {"skill": "speech.transcription", "input": {"video_artifact": artifact_id, "script": script, "language": language}})
        output = result.get("output", {})
        subtitles = output.get("subtitles_srt") if isinstance(output, dict) else None
        if not isinstance(subtitles, str) or not subtitles.strip():
            raise AtomClientError("Atom Server returned no subtitle content")
        return {"status": result.get("status"), "skill": "speech.transcription", "execution": result.get("execution", {}), "metadata": result.get("metadata", {}), "subtitles_srt": subtitles}
    except AtomClientError as error:
        if "speech.transcription" in str(error) and ("not registered" in str(error) or "Unknown Skill" in str(error)):
            raise AtomClientError("Remote speech transcription needs Atom Server 0.6.27 or later. Update the Windows server, then reconnect.") from error
        raise
    finally:
        if artifact_id:
            try:
                client.delete_artifact(artifact_id)
            except AtomClientError:
                pass


def check_image(client: AtomClient) -> dict[str, Any]:
    started = time.monotonic()
    response = client.require("POST", "/image", {"prompt": "A simple blue square on a clean white background", "width": 256, "height": 256, "steps": 4})
    data = response.get("data")
    if not isinstance(data, list) or not data or not isinstance(data[0].get("b64_json"), str):
        raise AtomClientError("Atom returned no generated image")
    try:
        image = base64.b64decode(data[0]["b64_json"], validate=True)
    except (ValueError, TypeError) as error:
        raise AtomClientError("Atom returned invalid image data") from error
    if len(image) < 16 or not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AtomClientError("Atom did not return a valid PNG image")
    return {"result": "passed", "profile": response.get("profile"), "image_bytes": len(image), "latency_ms": round((time.monotonic() - started) * 1000)}


def generate_image(client: AtomClient, prompt: str, output: Path, width: int = 1024, height: int = 1024, steps: int = 8, seed: Optional[int] = None) -> dict[str, Any]:
    if not prompt.strip():
        raise AtomClientError("An image prompt is required")
    image_input = {"prompt": prompt, "width": width, "height": height, "steps": steps}
    if seed is not None:
        image_input["seed"] = seed
    status, response = client.request("POST", "/skills/run", {"skill": "image.generate", "input": image_input})
    if status == 404:
        response = client.require("POST", "/image", image_input)
    elif not 200 <= status < 300:
        message = response.get("error", {}).get("message", f"HTTP {status}")
        raise AtomClientError(str(message))
    try:
        image_data = base64.b64decode(response["data"][0]["b64_json"], validate=True)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise AtomClientError("Atom returned invalid image data") from error
    if not image_data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AtomClientError("Atom returned an invalid PNG")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(image_data)
    result = {"result": "saved", "profile": response.get("profile"), "file": str(output), "bytes": len(image_data), "execution": response.get("execution", {})}
    if isinstance(response.get("seed"), int): result["seed"] = response["seed"]
    if isinstance(response.get("resolved_seed"), int): result["resolved_seed"] = response["resolved_seed"]
    return result


def generate_remote_gpu_motion(args: argparse.Namespace) -> dict[str, Any]:
    """Render deterministic image-motion frames on the Windows GPU and retrieve the frame artifact."""
    source = Path(args.input).expanduser().resolve()
    if not source.is_file():
        raise AtomClientError(f"Input image does not exist: {source}")
    image_bytes = source.read_bytes()
    if not image_bytes or len(image_bytes) > 12 * 1024 * 1024:
        raise AtomClientError("Input image must be nonempty and at most 12 MB")
    import mimetypes
    mime = mimetypes.guess_type(source.name)[0]
    if mime not in {"image/png", "image/jpeg", "image/webp"}:
        raise AtomClientError("Input must be a PNG, JPEG, or WebP image")
    output_dir = Path(args.output_dir).expanduser().resolve()
    try:
        response = client_for(getattr(args, "name", None)).require("POST", "/skills/run", {
            "skill": "motion.image",
            "input": {"image": f"data:{mime};base64,{base64.b64encode(image_bytes).decode('ascii')}", "width": args.width, "height": args.height, "frames": args.frames, "fps": args.fps, "motion": args.motion},
        })
    except AtomClientError as error:
        if "HTTP 404" in str(error):
            raise AtomClientError("The Windows Atom Server needs server 0.4.26 before GPU motion is available. Install it, then run atom start.") from error
        raise
    artifact = response.get("artifact", {})
    encoded = artifact.get("data_b64")
    if not isinstance(encoded, str):
        raise AtomClientError("Atom Server returned no GPU frame archive")
    try:
        archive_bytes = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as error:
        raise AtomClientError("Atom Server returned an invalid frame archive") from error
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_dir / "frames.zip"
    archive_path.write_bytes(archive_bytes)
    frames_dir = output_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names = archive.namelist()
            if not names or any(Path(name).is_absolute() or ".." in Path(name).parts or not name.startswith("frames/frame-") or not name.endswith(".png") for name in names):
                raise AtomClientError("Atom Server returned an unsafe frame archive")
            archive.extractall(output_dir)
    except (OSError, zipfile.BadZipFile) as error:
        raise AtomClientError(f"Could not extract GPU frames: {error}") from error
    manifest = {key: value for key, value in response.items() if key != "artifact"}
    manifest["artifact"] = {key: value for key, value in artifact.items() if key != "data_b64"}
    manifest["artifact"]["archive"] = str(archive_path)
    manifest["artifact"]["frames_dir"] = str(frames_dir)
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "succeeded", "skill": "motion.image", "execution": response.get("execution"), "frames": artifact.get("frames"), "archive": str(archive_path), "frames_dir": str(frames_dir), "manifest": str(manifest_path)}


def generate_video(client: AtomClient, prompt: str, output: Path, width: int = 832, height: int = 480, frames: int = 33, fps: int = 16, steps: int = 20, announce: bool = True, input_image: Optional[Path] = None) -> dict[str, Any]:
    if not prompt.strip():
        raise AtomClientError("A video prompt is required")
    if announce:
        print("Generating video. This can take several minutes.", file=sys.stderr)
    request = {"prompt": prompt, "width": width, "height": height, "video_frames": frames, "fps": fps, "steps": steps}
    input_metadata = None
    if input_image is not None:
        if not input_image.is_file():
            raise AtomClientError(f"Input image does not exist: {input_image}")
        status, video_status = client.request("GET", "/video/status")
        if status == 404:
            raise AtomClientError("Image-to-video requires an updated Atom server. Update the Windows server, then run atom start.")
        if not 200 <= status < 300:
            message = video_status.get("error", {}).get("message", f"HTTP {status}")
            raise AtomClientError(f"Could not check image-to-video readiness: {message}")
        if video_status.get("tasks", {}).get("image_to_video") != "ready":
            raise AtomClientError("Image-to-video is not ready. Run atom start on the Windows server.")
        image_data = input_image.read_bytes()
        if len(image_data) > 12 * 1024 * 1024:
            raise AtomClientError("Input image must be no larger than 12 MB")
        if image_data.startswith(b"\x89PNG\r\n\x1a\n"):
            mime_type = "image/png"
        elif image_data.startswith(b"\xff\xd8\xff"):
            mime_type = "image/jpeg"
        else:
            raise AtomClientError("Input image must be a PNG or JPEG")
        request["init_image"] = base64.b64encode(image_data).decode("ascii")
        input_metadata = {
            "path": str(input_image), "bytes": len(image_data),
            "sha256": hashlib.sha256(image_data).hexdigest(), "mime_type": mime_type,
        }
    response = client.require("POST", "/video", request)
    try:
        video_data = base64.b64decode(response["b64_json"], validate=True)
    except (KeyError, TypeError, ValueError) as error:
        raise AtomClientError("Atom returned invalid video data") from error
    if len(video_data) < 16 or not video_data.startswith(b"\x1a\x45\xdf\xa3"):
        raise AtomClientError("Atom returned an invalid WebM video")
    output = output if output.suffix.lower() == ".webm" else output.with_suffix(".webm")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(video_data)
    result = {"result": "saved", "profile": response.get("profile"), "file": str(output), "bytes": len(video_data), "fps": response.get("fps", fps), "frames": response.get("frame_count", frames)}
    if input_metadata:
        result["input_image"] = input_metadata
    return result


def generate_text(
    client: AtomClient,
    prompt: str,
    model: str = DEFAULT_MODEL,
    max_tokens: int = 1024,
    chat_template_kwargs: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    if not prompt.strip():
        raise AtomClientError("A text prompt is required")
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": False, "max_tokens": max_tokens}
    if chat_template_kwargs:
        payload["chat_template_kwargs"] = chat_template_kwargs
    response = client.require("POST", "/v1/chat/completions", payload)
    try:
        text = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise AtomClientError("Atom returned an invalid text-generation response") from error
    return {"model": model, "output": {"text": text}, "status": "completed", "usage": response.get("usage")}


def _zip_hyperframes_project(project_dir: Path) -> bytes:
    root = project_dir.expanduser().resolve()
    if not root.is_dir() or not (root / "index.html").is_file():
        raise AtomClientError("HyperFrames project must be a directory with index.html at its root")
    archive_buffer = io.BytesIO()
    ignored = {".git", ".cache", ".hyperframes", "__pycache__"}
    try:
        with zipfile.ZipFile(archive_buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            count = 0
            for path in sorted(root.rglob("*")):
                if path.is_symlink() or not path.is_file() or any(part in ignored for part in path.relative_to(root).parts):
                    continue
                relative = path.relative_to(root).as_posix()
                archive.write(path, relative)
                count += 1
                if count > 512:
                    raise AtomClientError("HyperFrames project contains more than 512 files")
                if archive_buffer.tell() > 64 * 1024 * 1024:
                    raise AtomClientError("Compressed HyperFrames project exceeds the 64 MB transfer limit")
    except OSError as error:
        raise AtomClientError(f"Could not package HyperFrames project: {error}") from error
    payload = archive_buffer.getvalue()
    if len(payload) > 64 * 1024 * 1024:
        raise AtomClientError("Compressed HyperFrames project exceeds the 64 MB transfer limit")
    return payload


def require_hyperframes_gpu_server(status: dict[str, Any]) -> None:
    server_version = str((status.get("server") or {}).get("version", ""))
    try:
        installed = tuple(int(part) for part in server_version.split("."))
        required = tuple(int(part) for part in HYPERFRAMES_GPU_MIN_SERVER_VERSION.split("."))
    except ValueError as error:
        raise AtomClientError(f"Atom Server returned an invalid version: {server_version!r}") from error
    if installed < required:
        raise AtomClientError(
            f"Remote GPU rendering needs Atom Server {HYPERFRAMES_GPU_MIN_SERVER_VERSION} or later for large HyperFrames artifacts and the validated screenshot capture path; this node reports {server_version or 'unknown'}. Reinstall the server on Windows and run `atom start`."
        )


def require_hyperframes_render_server(status: dict[str, Any], provider: str) -> None:
    """Require the server release that supports production-sized render transfers."""
    server_version = str((status.get("server") or {}).get("version", ""))
    try:
        installed = tuple(int(part) for part in server_version.split("."))
        required = tuple(int(part) for part in HYPERFRAMES_GPU_MIN_SERVER_VERSION.split("."))
    except ValueError as error:
        raise AtomClientError(f"Atom Server returned an invalid version: {server_version!r}") from error
    if installed < required:
        raise AtomClientError(
            f"{provider} HyperFrames rendering needs Atom Server {HYPERFRAMES_GPU_MIN_SERVER_VERSION} or later for production-sized video transfers; this node reports {server_version or 'unknown'}. Reinstall the server on Windows and run `atom start`."
        )


TRANSIENT_RENDER_ERRORS = ("Producer is unavailable", "10054", "forcibly closed", "Se ha forzado", "Connection reset", "Remote end closed", "RemoteDisconnected", "Connection refused")
RENDER_RETRY_PAUSES = (8.0, 20.0)  # the render service of the node restarts after a render: the next request may arrive while it does


def _render_with_retries(client: "AtomClient", body: dict[str, Any], max_render_ms: int, sleep: Callable[[float], None] = time.sleep) -> tuple[dict[str, Any], bytes]:
    """The render, asked again (after a pause) when the service of the node is restarting, and not when it refused or failed to render: that would be the same."""
    attempt = 0
    while True:
        try:
            return _render_once(client, body, max_render_ms)
        except AtomClientError as error:
            if attempt >= len(RENDER_RETRY_PAUSES) or not any(text in str(error) for text in TRANSIENT_RENDER_ERRORS):
                raise
            sleep(RENDER_RETRY_PAUSES[attempt])
            attempt += 1


def _render_once(client: "AtomClient", body: dict[str, Any], max_render_ms: int) -> tuple[dict[str, Any], bytes]:
    """The video as a job of the server, which sends it in binary with a checksum and resumes a cut transfer; as the answer of a Skill (the video in base64 inside the JSON) for a server without jobs."""
    status, created = client.request("POST", "/jobs", {"kind": "render", "input": body, "idempotency_key": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:48] + uuid.uuid4().hex[:8]})
    if status in (404, 405) or (status == 400 and "kind" in json.dumps(created)):
        response = client.require("POST", "/skills/run", {"skill": "hyperframes.render", "input": body})
        artifact = response.get("artifact", {})
        encoded = artifact.get("data_b64") if isinstance(artifact, dict) else None
        if not isinstance(encoded, str):
            raise AtomClientError("Atom Server returned no rendered video artifact")
        try:
            return response, base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as error:
            raise AtomClientError("Atom Server returned an invalid video artifact") from error
    if status not in (200, 202):
        raise AtomClientError(str(created.get("error", {}).get("message", f"HTTP {status}")))
    from atom_capabilities.providers import JOB_POLL_SECONDS, AtomServerImages
    job_id, deadline = str(created["id"]), time.monotonic() + max_render_ms / 1000 + 180
    while True:
        state = client.require("GET", f"/jobs/{job_id}")
        if state.get("state") == "succeeded":
            break
        if state.get("state") in ("failed", "cancelled"):
            raise AtomClientError(f"the render job {job_id} {state['state']}: {(state.get('error') or {}).get('message', state.get('error') or '')}")
        if time.monotonic() > deadline:
            try:
                client.request("DELETE", f"/jobs/{job_id}")
            except AtomClientError:
                pass
            raise AtomClientError(f"the render job {job_id} did not finish in time")
        time.sleep(JOB_POLL_SECONDS)
    video_bytes = AtomServerImages(client).download(job_id)  # in parts, resumed, checked against the digest that the server announced
    record = dict(state.get("result") or {})
    response = {key: record[key] for key in ("video", "manifest", "execution") if key in record}
    response["artifact"] = dict(record.get("artifact") or {}) | {"transport": "job"}
    return response, video_bytes


def remote_hyperframes_render(
    project_dir: Path, output: Path, provider: str, *, name: Optional[str] = None,
    fps: int = 30, quality: str = "high", max_render_ms: int = 4 * 60 * 60 * 1000, workers: Optional[int] = None, capture: Optional[str] = None,
) -> dict[str, Any]:
    """Send a portable native HyperFrames project, receive its MP4, and persist only locally."""
    project_zip = _zip_hyperframes_project(project_dir)
    client = client_for(name)
    body = {
        "provider": provider, "project_zip_b64": base64.b64encode(project_zip).decode("ascii"),
        "entry_file": "index.html", "fps": fps, "quality": quality, "max_render_ms": max_render_ms,
        **({"workers": workers} if workers is not None else {}), **({"capture": capture} if capture else {}),  # a server before 0.6.6 does not know them and ignores them
    }
    try:
        require_hyperframes_render_server(client.require("GET", "/status"), provider)
        response, video_bytes = _render_with_retries(client, body, max_render_ms)
    except AtomClientError as error:
        raise AtomClientError(f"Remote HyperFrames render failed on {provider}: {error}") from error
    artifact = response.get("artifact", {})
    if not video_bytes:
        raise AtomClientError("Atom Server returned an empty rendered video")
    if len(video_bytes) > HYPERFRAMES_OUTPUT_LIMIT:
        actual_mib = len(video_bytes) / (1024 * 1024)
        limit_mib = HYPERFRAMES_OUTPUT_LIMIT / (1024 * 1024)
        raise AtomClientError(f"Rendered video is {actual_mib:.1f} MiB; the Atom HyperFrames transfer limit is {limit_mib:.0f} MiB")
    server_hash = response.get("manifest", {}).get("output_sha256") if isinstance(response.get("manifest"), dict) else None
    if isinstance(server_hash, str) and hashlib.sha256(video_bytes).hexdigest() != server_hash:
        raise AtomClientError("Rendered video failed its transfer checksum")
    destination = output.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".atom-transfer-" + uuid.uuid4().hex)
    try:
        temporary.write_bytes(video_bytes)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    manifest = {key: value for key, value in response.items() if key != "artifact"}
    manifest["artifact"] = {key: value for key, value in artifact.items() if key != "data_b64"}
    manifest["transfer"] = {"project_bytes": len(project_zip), "video_bytes": len(video_bytes), "server_retains_artifacts": False}
    manifest_path = destination.with_suffix(destination.suffix + ".manifest.json")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    video = response.get("video", {})
    return {"path": str(destination), "width": video.get("width"), "height": video.get("height"), "render_elapsed_ms": response.get("execution", {}).get("elapsed_ms"), "execution": response.get("execution", {}), "manifest": str(manifest_path), "video": video, "provider": provider}


def generate_code(client: AtomClient, prompt: str, model: str = DEFAULT_MODEL) -> dict[str, Any]:
    return generate_text(client, prompt, model)


def decide(client: AtomClient, state: str, questions: dict[str, Any], model: str = "d1-3b") -> dict[str, Any]:
    if not questions:
        raise AtomClientError("Decision questions must be a nonempty JSON object")
    return client.require("POST", "/decide", {"model": model, "state": state, "questions": questions})


def extract(client: AtomClient, document: str, template: dict[str, Any]) -> dict[str, Any]:
    if not document.strip():
        raise AtomClientError("An extraction document is required")
    if not template:
        raise AtomClientError("An extraction template is required")
    return client.require("POST", "/extract", {"document": document, "template": template})


def wait_until_ready(client: AtomClient, timeout_seconds: int = READY_TIMEOUT_SECONDS, on_wait: Optional[Callable[[str], None]] = None) -> None:
    deadline = time.monotonic() + timeout_seconds
    announced = False
    while time.monotonic() < deadline:
        ready = client.require("GET", "/ready")
        bootstrap = ready.get("bootstrap", {}) if isinstance(ready, dict) else {}
        status = bootstrap.get("status") if isinstance(bootstrap, dict) else None
        if status == "ready":
            return
        if status == "failed":
            raise AtomClientError("Atom setup failed. Run: atom logs")
        if on_wait and not announced:
            on_wait("Atom is preparing inference services. The test starts when the node is ready.")
            announced = True
        time.sleep(1)
    raise AtomClientError("Atom setup is taking longer than expected. Run: atom logs")
