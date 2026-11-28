#!/usr/bin/env python3
"""Atom v0.1.2, a user-scope llama.cpp management and inference server."""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import hmac
import json
import os
import platform
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

VERSION = "0.2.0"
MAX_BODY = 1024 * 1024
RUNTIME_TIMEOUT = 30
PAIRING_TTL_SECONDS = 600
PAIRING_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
DEFAULT_CONFIG = {
    "id": "atom-01", "host": "0.0.0.0", "port": 9077, "default_model": "lfm3-1.7b",
    "runtime": {"type": "llama.cpp", "executable": "auto", "endpoint": "http://127.0.0.1:8080", "managed": False},
    "image": {"default_profile": "z-image-turbo-q4", "endpoint": "http://127.0.0.1:7861", "profiles": {}},
    "gpu": {"enabled": True, "max_active_runtimes": 1},
    "deployments": {"runtimes": {}, "models": {}},
}


class AtomError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "invalid_request"):
        super().__init__(message)
        self.status, self.code = status, code


def log_event(event: str, **fields: object) -> None:
    """Write an operational event without exposing credentials or request data."""
    details = " ".join(f"{key}={value}" for key, value in fields.items())
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {event}" + (f" {details}" if details else ""), flush=True)


def default_workspace() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "GlyfoLabs" / "Atom"
    return Path(os.environ.get("ATOM_HOME", Path.home() / ".atom"))


def atomic_write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def merge_defaults(value: dict, defaults: dict) -> dict:
    output = defaults.copy()
    for key, item in value.items():
        output[key] = merge_defaults(item, output[key]) if isinstance(item, dict) and isinstance(output.get(key), dict) else item
    return output


def bundled_config() -> dict:
    path = Path(__file__).with_name("atom.json")
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return DEFAULT_CONFIG.copy()


def initialize_workspace(workspace: Path) -> None:
    for name in ("runtimes", "models", "logs"):
        (workspace / name).mkdir(parents=True, exist_ok=True)
    config = workspace / "atom.json"
    if not config.exists():
        atomic_write(config, bundled_config())
    credentials = workspace / "credentials.json"
    if not credentials.exists():
        atomic_write(credentials, {"tokens": {}, "pairing": None, "created_at": int(time.time())})
        if os.name == "nt":
            subprocess.run(["icacls", str(credentials), "/inheritance:r", "/grant:r", f"{os.environ.get('USERNAME', '')}:R"], capture_output=True)
    if not (workspace / "state.json").exists():
        atomic_write(workspace / "state.json", {"server": None, "runtime": None, "models": {}, "jobs": {}})


def load_config(workspace: Path) -> dict:
    initialize_workspace(workspace)
    try:
        return merge_defaults(json.loads((workspace / "atom.json").read_text(encoding="utf-8")), DEFAULT_CONFIG)
    except (OSError, json.JSONDecodeError) as error:
        raise AtomError(f"Cannot read atom.json: {error}", 500, "configuration_error") from error


def credentials_path(workspace: Path) -> Path:
    return workspace / "credentials.json"


def secret_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def save_credentials(workspace: Path, credentials: dict) -> None:
    atomic_write(credentials_path(workspace), credentials)


def load_credentials(workspace: Path) -> dict:
    initialize_workspace(workspace)
    try:
        value = json.loads(credentials_path(workspace).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise AtomError(f"Cannot read credentials: {error}", 500, "credentials_error") from error
    if isinstance(value.get("token"), str) and len(value["token"]) >= 24:
        token = value.pop("token")
        value["tokens"] = {"legacy": {"name": "legacy", "token_hash": secret_hash(token), "created_at": value.get("created_at", int(time.time()))}}
        value["pairing"] = None
        save_credentials(workspace, value)
    if not isinstance(value.get("tokens"), dict):
        raise AtomError("Credentials contain no valid client tokens", 500, "credentials_error")
    if "pairing" not in value:
        value["pairing"] = None
        save_credentials(workspace, value)
    return value


def token_is_valid(credentials: dict, token: str) -> bool:
    if len(token) < 24:
        return False
    digest = secret_hash(token)
    return any(hmac.compare_digest(digest, str(item.get("token_hash", ""))) for item in credentials["tokens"].values() if isinstance(item, dict))


def create_pairing(workspace: Path) -> tuple[str, int]:
    credentials = load_credentials(workspace)
    code = "".join(secrets.choice(PAIRING_ALPHABET) for _ in range(10))
    expires_at = int(time.time()) + PAIRING_TTL_SECONDS
    credentials["pairing"] = {"code_hash": secret_hash(code), "expires_at": expires_at, "created_at": int(time.time())}
    save_credentials(workspace, credentials)
    return f"{code[:5]}-{code[5:]}", expires_at


def consume_pairing(workspace: Path, code: str, name: str, address: str) -> tuple[str, dict]:
    credentials = load_credentials(workspace)
    pairing = credentials.get("pairing")
    normalized_code = code.replace("-", "").upper()
    if not isinstance(pairing, dict) or not isinstance(pairing.get("expires_at"), int):
        raise AtomError("No active pairing code", 401, "pairing_unavailable")
    if pairing["expires_at"] < int(time.time()):
        credentials["pairing"] = None
        save_credentials(workspace, credentials)
        raise AtomError("Pairing code has expired", 401, "pairing_expired")
    if not hmac.compare_digest(secret_hash(normalized_code), str(pairing.get("code_hash", ""))):
        raise AtomError("Pairing code is invalid", 401, "pairing_invalid")
    client_name = name.strip()
    if not 1 <= len(client_name) <= 64 or any(char.isspace() and char in "\r\n" for char in client_name):
        raise AtomError("Client name must contain 1 to 64 characters")
    token = secrets.token_urlsafe(32)
    client_id = "client-" + uuid.uuid4().hex[:12]
    client = {"id": client_id, "name": client_name, "token_hash": secret_hash(token), "created_at": int(time.time()), "address": address}
    credentials["tokens"][client_id] = client
    credentials["pairing"] = None
    save_credentials(workspace, credentials)
    return token, {key: value for key, value in client.items() if key != "token_hash"}


def revoke_client(workspace: Path, identifier: str) -> dict:
    credentials = load_credentials(workspace)
    matches = [(client_id, client) for client_id, client in credentials["tokens"].items() if client_id == identifier or client.get("name") == identifier]
    if not matches:
        raise AtomError("Client was not found", 404, "client_not_found")
    if len(matches) > 1:
        raise AtomError("More than one client uses that name. Use its client ID.", 409, "client_ambiguous")
    client_id, client = matches[0]
    del credentials["tokens"][client_id]
    save_credentials(workspace, credentials)
    return {key: value for key, value in client.items() if key != "token_hash"}


def load_state(workspace: Path) -> dict:
    initialize_workspace(workspace)
    try:
        return json.loads((workspace / "state.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"server": None, "runtime": None, "models": {}, "jobs": {}}


def save_state(workspace: Path, state: dict) -> None:
    atomic_write(workspace / "state.json", state)


def run_command(command: list[str], timeout: int = 5) -> tuple[int, str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
        return result.returncode, (result.stdout or result.stderr).strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def nvidia_info() -> dict:
    code, output = run_command(["nvidia-smi", "--query-gpu=name,memory.total,memory.free,driver_version", "--format=csv,noheader,nounits"])
    if code or not output:
        return {"available": False, "name": None, "memory_total_mb": None, "memory_free_mb": None, "driver_version": None}
    fields = [item.strip() for item in output.splitlines()[0].split(",")]
    try:
        return {"available": True, "name": fields[0], "memory_total_mb": int(fields[1]), "memory_free_mb": int(fields[2]), "driver_version": fields[3]}
    except (IndexError, ValueError):
        return {"available": False, "name": None, "memory_total_mb": None, "memory_free_mb": None, "driver_version": None}


def find_llama_server(config: dict, workspace: Path) -> str | None:
    candidate = config["runtime"].get("executable", "auto")
    if candidate != "auto" and Path(candidate).is_file():
        return str(Path(candidate))
    registered = load_state(workspace).get("runtime", {}) or {}
    path = registered.get("executable")
    if path and Path(path).is_file():
        return path
    for name in ("llama-server.exe", "llama-server"):
        located = shutil.which(name)
        if located:
            return located
    return None


def runtime_request(config: dict, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
    endpoint = config["runtime"]["endpoint"].rstrip("/") + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(endpoint, data=data, method=method, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(request, timeout=RUNTIME_TIMEOUT) as response:
            body = response.read(MAX_BODY + 1)
            if len(body) > MAX_BODY:
                raise AtomError("Runtime response exceeds limit", 502, "runtime_response_too_large")
            return response.status, json.loads(body or b"{}")
    except urllib.error.HTTPError as error:
        try:
            details = json.loads(error.read(MAX_BODY))
        except (json.JSONDecodeError, OSError):
            details = {"error": {"message": str(error)}}
        return error.code, details
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise AtomError(f"llama-server is unavailable: {error}", 503, "runtime_unavailable") from error


def runtime_probe(config: dict) -> dict[str, Any]:
    endpoint = urllib.parse.urlparse(str(config["runtime"]["endpoint"]))
    host = endpoint.hostname or "127.0.0.1"
    port = endpoint.port or (443 if endpoint.scheme == "https" else 80)
    result: dict[str, Any] = {"endpoint": f"{host}:{port}", "port_open": False, "health": False, "models": False, "model_ids": [], "error": None}
    try:
        with socket.create_connection((host, port), timeout=2):
            result["port_open"] = True
    except OSError as error:
        result["error"] = str(error)
        return result
    try:
        status, _ = runtime_request(config, "GET", "/health")
        result["health"] = 200 <= status < 300
    except (AtomError, OSError) as error:
        result["error"] = str(error)
    try:
        status, body = runtime_request(config, "GET", "/v1/models")
        result["models"] = 200 <= status < 500
        if result["models"]:
            result["model_ids"] = [str(item.get("id")) for item in body.get("data", []) if isinstance(item, dict) and isinstance(item.get("id"), str)]
    except (AtomError, OSError) as error:
        result["error"] = str(error)
    return result


def runtime_connected(config: dict) -> bool:
    """The model API is the readiness check used for inference requests."""
    return bool(runtime_probe(config)["models"])


def runtime_ready_for_model(probe: dict[str, Any], model: str) -> bool:
    return bool(probe.get("port_open") and probe.get("health") and model in probe.get("model_ids", []))


def image_request(config: dict, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
    endpoint = str(config["image"]["endpoint"]).rstrip("/") + path
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(endpoint, data=data, method=method, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            raw = response.read(32 * 1024 * 1024)
            return response.status, json.loads(raw or b"{}")
    except urllib.error.HTTPError as error:
        try: return error.code, json.loads(error.read(1024 * 1024) or b"{}")
        except (json.JSONDecodeError, OSError): return error.code, {"error": str(error)}
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise AtomError(f"stable-diffusion.cpp is unavailable: {error}", 503, "image_runtime_unavailable") from error


def image_probe(config: dict) -> dict[str, Any]:
    parsed = urllib.parse.urlparse(str(config["image"]["endpoint"]))
    host, port = parsed.hostname or "127.0.0.1", parsed.port or 80
    result = {"endpoint": f"{host}:{port}", "port_open": False, "model_api": False, "models": [], "error": None}
    try:
        with socket.create_connection((host, port), timeout=2): result["port_open"] = True
        status, body = image_request(config, "GET", "/v1/models")
        result["model_api"] = 200 <= status < 300
        result["models"] = [str(item.get("id")) for item in body.get("data", []) if isinstance(item, dict) and item.get("id")]
    except (AtomError, OSError) as error:
        result["error"] = str(error)
    return result


def start_image_runtime(workspace: Path, config: dict, components: dict[str, Path]) -> dict:
    probe = image_probe(config)
    if probe["model_api"] and probe["models"]:
        return {"reused": True, "probe": probe}
    state = load_state(workspace)
    runtime = state.get("image_runtime") or {}
    executable = runtime.get("executable")
    if not executable or not Path(executable).is_file():
        raise AtomError("sd-server.exe is not installed", 503, "image_runtime_unavailable")
    endpoint = urllib.parse.urlparse(config["image"]["endpoint"])
    command = [executable, "--diffusion-model", str(components["diffusion_model"]), "--vae", str(components["vae"]), "--llm", str(components["llm"]), "--listen-ip", "127.0.0.1", "--listen-port", str(endpoint.port or 7861), "--cfg-scale", "1.0", "--steps", "8", "--offload-to-cpu", "--diffusion-fa"]
    log_path = workspace / "logs" / "stable-diffusion.log"; log_path.parent.mkdir(exist_ok=True)
    with log_path.open("ab") as log:
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0) if os.name == "nt" else 0
        process = subprocess.Popen(command, cwd=str(workspace), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags)
    state["image_process"] = {"pid": process.pid, "marker": Path(executable).name, "executable": str(Path(executable).resolve()), "profile": config["image"]["default_profile"], "log": "logs/stable-diffusion.log", "started_at": int(time.time())}; save_state(workspace, state)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        probe = image_probe(config)
        if probe["model_api"] and probe["models"]:
            return {**state["image_process"], "probe": probe}
        if process.poll() is not None: break
        time.sleep(1)
    raise AtomError("stable-diffusion.cpp did not load the image profile. See logs/stable-diffusion.log.", 503, "image_runtime_unavailable")


def discover_system(config: dict, workspace: Path) -> dict:
    usage = shutil.disk_usage(workspace)
    gpu = nvidia_info()
    llama = find_llama_server(config, workspace)
    return {
        "id": config["id"], "version": VERSION, "platform": "windows" if os.name == "nt" else sys.platform,
        "windows_version": platform.version() if os.name == "nt" else None,
        "python_version": platform.python_version(), "cpu": platform.processor() or platform.machine(),
        "ram_mb": _ram_mb(), "disk_free_mb": usage.free // 1024 // 1024, "gpu": gpu,
        "software": {"python": {"available": sys.version_info >= (3, 10)}, "llama-server": {"available": bool(llama), "path": llama}, "runtime": {"connected": runtime_connected(config)}},
    }


def _ram_mb() -> int | None:
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        status = MemoryStatus(); status.dwLength = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.ullTotalPhys // 1024 // 1024
    return None


def verify_checksum(path: Path, expected: str) -> bool:
    if len(expected) != 64 or any(char not in "0123456789abcdef" for char in expected.lower()):
        return False
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return hmac.compare_digest(digest.hexdigest(), expected.lower())


def safe_extract_zip(archive: Path, destination: Path) -> bool:
    destination = destination.resolve()
    try:
        with zipfile.ZipFile(archive) as bundle:
            for member in bundle.infolist():
                target = (destination / member.filename).resolve()
                if target != destination and destination not in target.parents:
                    return False
            bundle.extractall(destination)
    except (OSError, zipfile.BadZipFile):
        return False
    return True


def valid_model_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 4 and path.open("rb").read(4) == b"GGUF"
    except OSError:
        return False


class DeploymentManager:
    def __init__(self, workspace: Path, config: dict):
        self.workspace, self.config, self.lock = workspace, config, threading.Lock()

    def start(self, kind: str, target: str) -> dict:
        if kind not in ("runtime", "model"):
            raise AtomError("type must be runtime or model")
        group = "runtimes" if kind == "runtime" else "models"
        definition = self.config.get("deployments", {}).get(group, {}).get(target)
        if kind == "runtime" and target == "llama.cpp" and find_llama_server(self.config, self.workspace):
            definition = {}
        if not isinstance(definition, dict):
            raise AtomError("Deployment target is not approved", 400, "unknown_deployment")
        with self.lock:
            state = load_state(self.workspace)
            if any(job.get("status") in ("pending", "running") for job in state.get("jobs", {}).values()):
                raise AtomError("Another deployment is active", 409, "deployment_busy")
            job_id = "deploy-" + uuid.uuid4().hex[:12]
            state.setdefault("jobs", {})[job_id] = {"id": job_id, "type": kind, "target": target, "status": "pending", "created_at": int(time.time())}
            save_state(self.workspace, state)
            threading.Thread(target=self._run, args=(job_id, kind, target, definition), daemon=True).start()
            return state["jobs"][job_id]

    def _update(self, job_id: str, **changes: Any) -> None:
        state = load_state(self.workspace); state["jobs"][job_id].update(changes); save_state(self.workspace, state)

    def _run(self, job_id: str, kind: str, target: str, definition: dict) -> None:
        self._update(job_id, status="running", started_at=int(time.time()))
        log_event("deployment started", type=kind, target=target)
        try:
            if kind == "runtime":
                found = find_llama_server(self.config, self.workspace)
                if found:
                    state = load_state(self.workspace); state["runtime"] = {"executable": found, "managed": False}; save_state(self.workspace, state)
                else:
                    self._download_runtime(definition)
            else:
                self._download_model(target, definition)
            self._update(job_id, status="completed", completed_at=int(time.time()))
            log_event("deployment completed", type=kind, target=target)
        except Exception as error:
            self._update(job_id, status="failed", completed_at=int(time.time()), error=str(error))
            log_event("deployment failed", type=kind, target=target, reason=str(error))

    def _download(self, definition: dict, target: Path) -> Path:
        url, expected = definition.get("url"), definition.get("sha256")
        if not isinstance(url, str) or not url.startswith("https://") or not isinstance(expected, str):
            raise AtomError("Deployment lacks a verified HTTPS artifact", 500, "deployment_registry_error")
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".part")
        try:
            with urllib.request.urlopen(url, timeout=RUNTIME_TIMEOUT) as source, temporary.open("wb") as output:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk: break
                    output.write(chunk)
            if not verify_checksum(temporary, expected):
                raise AtomError("Artifact checksum does not match", 502, "checksum_mismatch")
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        return target

    def _download_model(self, target: str, definition: dict) -> None:
        destination = (self.workspace / definition["destination"]).resolve()
        models = (self.workspace / "models").resolve()
        if models not in destination.parents:
            raise AtomError("Model destination is outside workspace", 500, "deployment_registry_error")
        if destination.exists() and verify_checksum(destination, definition["sha256"]):
            pass
        else:
            if shutil.disk_usage(models).free < 2 * 1024 * 1024 * 1024:
                raise AtomError("Less than 2 GB of free storage", 507, "insufficient_storage")
            self._download(definition, destination)
        if definition.get("validation") == "gguf" and not valid_model_file(destination):
            raise AtomError("Downloaded model failed GGUF validation", 502, "artifact_invalid")
        state = load_state(self.workspace); state.setdefault("models", {})[target] = {"path": str(destination), "version": definition["version"], "managed": True}; save_state(self.workspace, state)

    def _download_runtime(self, definition: dict) -> None:
        destination = self.workspace / definition.get("destination", "runtimes/runtime.zip")
        archive = self._download(definition, destination)
        runtime_dir = self.workspace / "runtimes" / definition.get("version", "runtime")
        if not safe_extract_zip(archive, runtime_dir):
            raise AtomError("Runtime archive contains an unsafe path", 502, "unsafe_archive")
        executable = next(runtime_dir.rglob("llama-server.exe"), None)
        if executable is None:
            raise AtomError("Runtime archive contains no llama-server.exe", 502, "artifact_invalid")
        state = load_state(self.workspace); state["runtime"] = {"executable": str(executable), "managed": True}; save_state(self.workspace, state)

    def deploy_image_stack(self) -> dict[str, Path]:
        image = self.config.get("image", {})
        profile_id = str(image.get("default_profile", ""))
        profile = image.get("profiles", {}).get(profile_id)
        if not isinstance(profile, dict):
            raise AtomError("Configured image profile is not registered", 500, "image_registry_error")
        runtime = self.config["deployments"]["runtimes"].get("stable-diffusion.cpp")
        if not isinstance(runtime, dict):
            raise AtomError("stable-diffusion.cpp runtime is not registered", 500, "image_registry_error")
        self._download_image_runtime(runtime)
        found = {}
        for slot, definition in profile.get("components", {}).items():
            destination = (self.workspace / definition["destination"]).resolve()
            if (self.workspace / "models").resolve() not in destination.parents:
                raise AtomError("Image artifact destination is outside models", 500, "image_registry_error")
            if not destination.is_file() or not verify_checksum(destination, definition["sha256"]):
                if shutil.disk_usage(destination.parent if destination.parent.exists() else self.workspace).free < definition.get("size", 0) + 1024**3:
                    raise AtomError("Not enough free disk space for image profile", 507, "insufficient_storage")
                self._download(definition, destination)
            if definition.get("size") and destination.stat().st_size != definition["size"]:
                raise AtomError(f"Image component size mismatch: {slot}", 502, "artifact_invalid")
            if definition.get("validation") == "gguf" and not valid_model_file(destination):
                raise AtomError(f"Image component is not valid GGUF: {slot}", 502, "artifact_invalid")
            found[slot] = destination
        if set(found) != {"diffusion_model", "llm", "vae"}:
            raise AtomError("Image profile must contain diffusion_model, llm, and vae", 500, "image_registry_error")
        return found

    def _download_image_runtime(self, definition: dict) -> Path:
        runtime_dir = self.workspace / "runtimes" / definition["version"]
        executable = next(runtime_dir.rglob("sd-server.exe"), None) if runtime_dir.exists() else None
        if executable:
            return executable
        archive = self._download(definition, self.workspace / definition["destination"])
        if not safe_extract_zip(archive, runtime_dir):
            raise AtomError("stable-diffusion.cpp archive contains an unsafe path", 502, "unsafe_archive")
        executable = next(runtime_dir.rglob("sd-server.exe"), None)
        if not executable:
            raise AtomError("Runtime archive contains no sd-server.exe", 502, "artifact_invalid")
        state = load_state(self.workspace); state["image_runtime"] = {"executable": str(executable), "version": definition["version"]}; save_state(self.workspace, state)
        return executable


def wait_for_deployment(workspace: Path, job_id: str) -> dict:
    while True:
        job = load_state(workspace).get("jobs", {}).get(job_id)
        if not isinstance(job, dict):
            raise AtomError("Deployment job was lost", 500, "deployment_error")
        if job.get("status") == "completed":
            return job
        if job.get("status") == "failed":
            raise AtomError(str(job.get("error", "Deployment failed")), 502, "deployment_error")
        time.sleep(.25)


def prepare_default_runtime(workspace: Path, config: dict) -> dict:
    manager = DeploymentManager(workspace, config)
    for kind, target in (("runtime", "llama.cpp"), ("model", str(config["default_model"]))):
        job = manager.start(kind, target)
        wait_for_deployment(workspace, str(job["id"]))
    return start_managed_runtime(workspace, config, str(config["default_model"]))


def prepare_services(workspace: Path) -> None:
    """Provision local services from a detached worker and persist its result."""
    config = load_config(workspace)
    state = load_state(workspace)
    state["bootstrap"] = {"status": "running", "started_at": int(time.time())}
    save_state(workspace, state)
    try:
        prepare_default_runtime(workspace, config)
        profile = DeploymentManager(workspace, config).deploy_image_stack()
        start_image_runtime(workspace, config, profile)
    except AtomError as error:
        state = load_state(workspace)
        state["bootstrap"] = {"status": "failed", "completed_at": int(time.time()), "detail": str(error), "log": "logs/bootstrap.log"}
        save_state(workspace, state)
        log_event("service preparation failed", reason=str(error))
        return
    state = load_state(workspace)
    state["bootstrap"] = {"status": "ready", "completed_at": int(time.time())}
    save_state(workspace, state)
    log_event("service preparation completed")


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def command_line(pid: int) -> str | None:
    if os.name != "nt": return None
    code, output = run_command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", f"(Get-CimInstance Win32_Process -Filter 'ProcessId = {pid}').CommandLine"])
    if code == 0 and output:
        return output.strip()
    code, output = run_command(["wmic", "process", "where", f"processid={pid}", "get", "CommandLine", "/value"])
    if code == 0 and "CommandLine=" in output: return output.split("CommandLine=", 1)[1].strip()
    return None


def process_executable(pid: int) -> str | None:
    """Return the Windows executable path for a process owned by this user."""
    if os.name != "nt":
        return None
    process = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if process:
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            size = ctypes.c_ulong(len(buffer))
            if ctypes.windll.kernel32.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
                return buffer.value
        finally:
            ctypes.windll.kernel32.CloseHandle(process)
    code, output = run_command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", f"(Get-Process -Id {pid}).Path"])
    if code == 0 and output:
        return output.strip()
    code, output = run_command(["wmic", "process", "where", f"processid={pid}", "get", "ExecutablePath", "/value"])
    if code == 0 and "ExecutablePath=" in output:
        return output.split("ExecutablePath=", 1)[1].strip()
    return None


def same_path(left: str, right: str) -> bool:
    return os.path.normcase(os.path.normpath(left)) == os.path.normcase(os.path.normpath(right))


def is_owned_process(record: dict | None, pid: int, expected_executable: str | None = None) -> bool:
    if not record or record.get("pid") != pid or not record.get("marker") or not pid_alive(pid): return False
    line = command_line(pid)
    if line and record["marker"].lower() in line.lower():
        return True
    executable = record.get("executable") or expected_executable
    observed_executable = process_executable(pid)
    return isinstance(executable, str) and bool(observed_executable) and same_path(executable, observed_executable)


def start_managed_runtime(workspace: Path, config: dict, model: str) -> dict:
    state = load_state(workspace)
    active = state.get("runtime_process")
    probe = runtime_probe(config)
    log_event("llama-server local probe", model=model, endpoint=probe["endpoint"], port_open=probe["port_open"], health=probe["health"], models=probe["models"], model_available=model in probe["model_ids"])
    if runtime_ready_for_model(probe, model):
        log_event("llama-server ready", model=model, action="reused")
        return {**(active if isinstance(active, dict) else {}), "managed": bool(active), "reused": True, "probe": probe}
    if isinstance(active, dict) and pid_alive(active.get("pid", -1)):
        if not probe["port_open"]:
            # A live PID with no listener cannot prevent recovery. Leave it alone and replace the stale Atom record.
            state["runtime_process"] = None
            save_state(workspace, state)
            log_event("stale runtime record ignored", pid=active.get("pid"), model=active.get("model"), reason="local port is closed")
        else:
            if active.get("model") != model:
                raise AtomError(f"Managed llama-server is already serving model: {active.get('model', 'unknown')}", 409, "runtime_busy")
            try:
                stop_managed_runtime(workspace)
                log_event("llama-server API unavailable", model=model, action="restarting")
            except AtomError as error:
                log_event("llama-server restart blocked", model=model, pid=active.get("pid"), reason=str(error))
                raise AtomError(f"llama-server listens on {probe['endpoint']} but did not pass its health check, and Atom could not restart it: {error}. See logs/llama-server.log.", 503, "runtime_unavailable") from error
    registered = state.get("models", {}).get(model)
    executable = find_llama_server(config, workspace)
    if not registered or not Path(registered.get("path", "")).is_file(): raise AtomError("Model is not installed", 404, "model_not_found")
    if not executable: raise AtomError("llama-server is not installed", 503, "runtime_unavailable")
    command = [executable, "-m", registered["path"], "--host", "127.0.0.1", "--port", "8080", "--no-webui", "--name", model]
    if config.get("gpu", {}).get("enabled"):
        command.extend(["--n-gpu-layers", "99"])
    logs = workspace / "logs"; logs.mkdir(exist_ok=True)
    log = (logs / "llama-server.log").open("ab")
    creation = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    log_event("starting llama-server", model=model, endpoint=config["runtime"]["endpoint"])
    try:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, creationflags=creation, cwd=str(workspace))
    finally:
        log.close()
    state["runtime_process"] = {"pid": process.pid, "marker": Path(executable).name, "executable": str(Path(executable).resolve()), "managed": True, "model": model, "started_at": int(time.time())}; save_state(workspace, state)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        probe = runtime_probe(config)
        if runtime_ready_for_model(probe, model):
            log_event("llama-server ready", model=model, action="started")
            return {**state["runtime_process"], "probe": probe}
        if process.poll() is not None: break
        time.sleep(.25)
    try:
        stop_managed_runtime(workspace)
    except AtomError as error:
        log_event("runtime cleanup skipped", reason=str(error))
    log_event("llama-server API did not become ready", model=model, log=str(workspace / "logs" / "llama-server.log"))
    raise AtomError("Managed llama-server did not become ready", 503, "runtime_unavailable")


def stop_managed_runtime(workspace: Path) -> bool:
    state = load_state(workspace); record = state.get("runtime_process")
    if not record: return False
    pid = record.get("pid")
    runtime = state.get("runtime") if isinstance(state.get("runtime"), dict) else {}
    expected_executable = runtime.get("executable") if isinstance(runtime.get("executable"), str) else None
    # Older Atom records did not store an executable path. Compare the live process to the registered runtime before stopping it.
    observed_executable = process_executable(pid) if isinstance(pid, int) else None
    if not is_owned_process(record, pid, expected_executable):
        log_event("runtime ownership verification failed", pid=pid, expected=expected_executable or "unknown", observed=observed_executable or "unavailable")
        raise AtomError("Cannot verify runtime process ownership", 409, "process_not_owned")
    if os.name == "nt": subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else: os.kill(pid, signal.SIGTERM)
    state["runtime_process"] = None; save_state(workspace, state); return True


class AtomHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address: tuple[str, int], workspace: Path):
        self.workspace = workspace; self.config = load_config(workspace); self.credentials = load_credentials(workspace)
        self.pairing_lock = threading.Lock()
        self.deployments = DeploymentManager(workspace, self.config)
        super().__init__(address, AtomHandler)


class AtomHandler(BaseHTTPRequestHandler):
    server: AtomHTTPServer
    protocol_version = "HTTP/1.1"
    def log_message(self, format: str, *args: Any) -> None: return
    def _json(self, status: int, value: dict, no_store: bool = False) -> None:
        body = json.dumps(value).encode("utf-8"); self.send_response(status); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body)))
        if no_store: self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(body)
    def _error(self, error: AtomError) -> None: self._json(error.status, {"error": {"code": error.code, "message": str(error)}})
    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", ""); prefix = "Bearer "
        return header.startswith(prefix) and token_is_valid(load_credentials(self.server.workspace), header[len(prefix):])
    def _body(self) -> dict:
        raw_length = self.headers.get("Content-Length")
        try: length = int(raw_length or "-1")
        except ValueError: raise AtomError("Content-Length is invalid", 400)
        if length < 0: raise AtomError("Content-Length is required", 411)
        if length > MAX_BODY: raise AtomError("Request body exceeds limit", 413, "request_too_large")
        try: value = json.loads(self.rfile.read(length))
        except (UnicodeDecodeError, json.JSONDecodeError): raise AtomError("Request body must be JSON", 400, "invalid_json")
        if not isinstance(value, dict): raise AtomError("Request body must be a JSON object")
        return value
    def _guard(self) -> bool:
        if not self._authorized(): self._json(401, {"error": {"code": "unauthorized", "message": "Bearer token required"}}); return False
        return True
    def do_GET(self) -> None:
        if not self._guard(): return
        try:
            if self.path == "/health": self._json(200, {"status": "ok", "id": self.server.config["id"], "version": VERSION})
            elif self.path == "/system": self._json(200, discover_system(self.server.config, self.server.workspace))
            elif self.path == "/ready": self._json(200, {"bootstrap": load_state(self.server.workspace).get("bootstrap", {"status": "not_started"})})
            elif self.path == "/image/status": self._json(200, image_probe(self.server.config))
            elif self.path == "/models": self._models()
            elif self.path.startswith("/jobs/"):
                job = load_state(self.server.workspace).get("jobs", {}).get(self.path[6:])
                if not job: raise AtomError("Job not found", 404, "job_not_found")
                self._json(200, job)
            else: raise AtomError("Endpoint not found", 404, "not_found")
        except AtomError as error: self._error(error)
    def _models(self) -> None:
        state = load_state(self.server.workspace); external: list[Any] = []
        try:
            status, response = runtime_request(self.server.config, "GET", "/v1/models")
            if status < 300: external = response.get("data", [])
        except AtomError: pass
        self._json(200, {"installed": [{"id": key, **value} for key, value in state.get("models", {}).items()], "available": external, "external": bool(external)})
    def do_POST(self) -> None:
        try:
            body = self._body()
            if self.path == "/pair":
                self._pair(body)
            elif not self._guard():
                return
            elif self.path == "/deploy":
                job = self.server.deployments.start(body.get("type"), body.get("target")); self._json(202, {"job_id": job["id"], "status": job["status"]})
            elif self.path == "/runtime": self._runtime(body)
            elif self.path == "/run": self._run(body)
            elif self.path == "/image": self._image(body)
            else: raise AtomError("Endpoint not found", 404, "not_found")
        except AtomError as error: self._error(error)
    def _pair(self, body: dict) -> None:
        code, name = body.get("code"), body.get("name")
        if not isinstance(code, str) or not isinstance(name, str):
            raise AtomError("code and name are required")
        with self.server.pairing_lock:
            token, client = consume_pairing(self.server.workspace, code, name, self.client_address[0])
        log_event("client paired", client=client["name"], address=self.client_address[0])
        self._json(201, {"token": token, "client": client}, no_store=True)
    def _runtime(self, body: dict) -> None:
        action = body.get("action")
        if action == "start": self._json(200, {"status": "running", "runtime": start_managed_runtime(self.server.workspace, self.server.config, body.get("model"))})
        elif action == "stop": self._json(200, {"status": "stopped", "stopped": stop_managed_runtime(self.server.workspace)})
        else: raise AtomError("action must be start or stop")
    def _run(self, body: dict) -> None:
        model, input_value = body.get("model"), body.get("input")
        if not isinstance(model, str) or not isinstance(input_value, dict) or not isinstance(input_value.get("prompt"), str): raise AtomError("model and input.prompt are required")
        if not runtime_connected(self.server.config): raise AtomError("llama-server is unavailable", 503, "runtime_unavailable")
        installed = load_state(self.server.workspace).get("models", {})
        status, models = runtime_request(self.server.config, "GET", "/v1/models")
        external_ids = {item.get("id") for item in models.get("data", []) if isinstance(item, dict)} if status < 400 else set()
        if model not in installed and model not in external_ids:
            raise AtomError("Model is not installed or available from llama-server", 404, "model_not_found")
        payload = {"model": model, "messages": [{"role": "user", "content": input_value["prompt"]}], "stream": False}
        if isinstance(input_value.get("max_tokens"), int) and 1 <= input_value["max_tokens"] <= 8192: payload["max_tokens"] = input_value["max_tokens"]
        log_event("llama-server inference requested", model=model)
        status, response = runtime_request(self.server.config, "POST", "/v1/chat/completions", payload)
        if status >= 400: self._json(status, response); return
        try: text = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError): raise AtomError("Runtime returned an invalid completion", 502, "runtime_response_invalid")
        log_event("llama-server inference completed", model=model)
        self._json(200, {"model": model, "output": {"text": text}, "status": "completed", "metadata": {"runtime": response}})
    def _image(self, body: dict) -> None:
        prompt = body.get("prompt")
        width, height, steps = body.get("width", 1024), body.get("height", 1024), body.get("steps", 8)
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 2000:
            raise AtomError("prompt must contain 1 to 2000 characters")
        if any(not isinstance(value, int) or value < 256 or value > 2048 or value % 64 for value in (width, height)):
            raise AtomError("width and height must be multiples of 64 between 256 and 2048")
        if not isinstance(steps, int) or not 1 <= steps <= 30:
            raise AtomError("steps must be between 1 and 30")
        probe = image_probe(self.server.config)
        if not probe["model_api"] or not probe["models"]:
            raise AtomError("Image service is not ready. Check atom status and logs/stable-diffusion.log.", 503, "image_runtime_unavailable")
        status, response = image_request(self.server.config, "POST", "/sdapi/v1/txt2img", {"prompt": prompt.strip(), "width": width, "height": height, "steps": steps, "batch_size": 1, "cfg_scale": 1.0})
        if status >= 400:
            raise AtomError(f"stable-diffusion.cpp image request failed: {response}", 502, "image_generation_failed")
        images = response.get("images")
        if not isinstance(images, list) or not images or not isinstance(images[0], str):
            raise AtomError("stable-diffusion.cpp returned no image", 502, "image_response_invalid")
        self._json(200, {"status": "completed", "profile": self.server.config["image"]["default_profile"], "data": [{"b64_json": images[0]}]})


def server_running(config: dict) -> bool:
    try:
        health_host = "127.0.0.1" if config["host"] in ("0.0.0.0", "::") else config["host"]
        request = urllib.request.Request(f"http://{health_host}:{config['port']}/health", headers={"Authorization": "Bearer invalid"})
        urllib.request.urlopen(request, timeout=1)
    except urllib.error.HTTPError as error: return error.code == 401
    except OSError: return False
    return True


def mac_connection_urls(config: dict) -> list[str]:
    host, port = str(config["host"]), int(config["port"])
    if host not in ("0.0.0.0", "::"):
        return [f"http://{host}:{port}"]
    addresses = set()
    try:
        for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM):
            address = item[4][0]
            if not address.startswith("127."):
                addresses.add(address)
    except OSError:
        pass
    if not addresses:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                probe.connect(("8.8.8.8", 80))
                address = probe.getsockname()[0]
                if not address.startswith("127."):
                    addresses.add(address)
        except OSError:
            pass
    return [f"http://{address}:{port}" for address in sorted(addresses)]


def server_message(config: dict, workspace: Path, pairing_code: str | None = None) -> str:
    host, port = str(config["host"]), int(config["port"])
    lines = [
        f"Atom {VERSION} ready",
        f"Listening: http://{host}:{port}",
        "",
        "Connect from your Mac:",
    ]
    urls = mac_connection_urls(config)
    if urls:
        lines.extend(f"  {url}" for url in urls)
    else:
        lines.append(f"  Run ipconfig and use an IPv4 address with port {port}.")
    lines.append("")
    if pairing_code:
        lines.extend([f"Pairing code: {pairing_code}", "The code expires in 10 minutes and works once."])
    else:
        lines.append("Create a code: atom pair")
    lines.append("On your Mac: atom connect")
    return "\n".join(lines)


def serve(workspace: Path, pairing_code: str | None = None, marker: str | None = None) -> None:
    config = load_config(workspace)
    pairing_code = pairing_code or os.environ.pop("ATOM_PAIRING_CODE", None)
    if not pairing_code:
        pairing_code, _ = create_pairing(workspace)
    state = load_state(workspace)
    state["server"] = {"pid": os.getpid(), "marker": marker or str(Path(__file__).resolve()), "started_at": int(time.time())}
    save_state(workspace, state)
    server = AtomHTTPServer((config["host"], int(config["port"])), workspace)
    print(server_message(config, workspace, pairing_code))
    try:
        server.serve_forever()
    finally:
        server.server_close()
        state = load_state(workspace)
        if state.get("server", {}).get("pid") == os.getpid():
            state["server"] = None
            save_state(workspace, state)


def cli_start(workspace: Path) -> int:
    config = load_config(workspace)
    pairing_code, _ = create_pairing(workspace)
    if not server_running(config):
        marker = "atom-server-" + uuid.uuid4().hex; logs = workspace / "logs"; logs.mkdir(exist_ok=True)
        log = (logs / "atom.log").open("ab")
        creation = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        environment = os.environ.copy(); environment["ATOM_PAIRING_CODE"] = pairing_code
        try:
            process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--workspace", str(workspace), "--marker", marker, "__serve"], stdout=log, stderr=subprocess.STDOUT, creationflags=creation, env=environment)
        finally:
            log.close()
        state = load_state(workspace); state["server"] = {"pid": process.pid, "marker": marker, "started_at": int(time.time())}; save_state(workspace, state)
        for _ in range(40):
            if server_running(config): break
            if process.poll() is not None: break
            time.sleep(.25)
    if not server_running(config):
        print("Atom did not become ready. See logs/atom.log.", file=sys.stderr)
        return 1
    state = load_state(workspace)
    bootstrap = state.get("bootstrap") if isinstance(state.get("bootstrap"), dict) else {}
    bootstrap_active = bootstrap.get("status") in ("starting", "running") and isinstance(bootstrap.get("pid"), int) and is_owned_process(bootstrap, bootstrap["pid"])
    if not bootstrap_active:
        logs = workspace / "logs"; logs.mkdir(exist_ok=True)
        log = (logs / "bootstrap.log").open("ab")
        marker = "atom-bootstrap-" + uuid.uuid4().hex
        creation = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        try:
            process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--workspace", str(workspace), "--marker", marker, "__prepare"], stdout=log, stderr=subprocess.STDOUT, creationflags=creation)
        finally:
            log.close()
        state = load_state(workspace); state["bootstrap"] = {"status": "starting", "pid": process.pid, "marker": marker, "started_at": int(time.time()), "log": "logs/bootstrap.log"}; save_state(workspace, state)
    print(f"Pairing code: {pairing_code}\nThe code expires in 10 minutes and works once.")
    return cli_status(workspace)


def cli_stop(workspace: Path) -> int:
    state = load_state(workspace); record = state.get("server")
    if not record: print("Atom is not running."); return 0
    pid = record.get("pid")
    if not is_owned_process(record, pid): print("Cannot verify Atom process ownership. No process was stopped.", file=sys.stderr); return 1
    try: stop_managed_runtime(workspace)
    except AtomError: pass
    image_process = state.get("image_process") if isinstance(state.get("image_process"), dict) else None
    if image_process and isinstance(image_process.get("pid"), int) and is_owned_process(image_process, image_process["pid"], (state.get("image_runtime") or {}).get("executable")):
        if os.name == "nt": subprocess.run(["taskkill", "/PID", str(image_process["pid"]), "/T", "/F"], capture_output=True)
        else: os.kill(image_process["pid"], signal.SIGTERM)
    bootstrap = state.get("bootstrap") if isinstance(state.get("bootstrap"), dict) else None
    if bootstrap and isinstance(bootstrap.get("pid"), int) and is_owned_process(bootstrap, bootstrap["pid"]):
        if os.name == "nt": subprocess.run(["taskkill", "/PID", str(bootstrap["pid"]), "/T", "/F"], capture_output=True)
        else: os.kill(bootstrap["pid"], signal.SIGTERM)
    if os.name == "nt": subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else: os.kill(pid, signal.SIGTERM)
    state["server"] = None; save_state(workspace, state); print("Atom stopped."); return 0


def cli_status(workspace: Path) -> int:
    config = load_config(workspace); state = load_state(workspace)
    probe = runtime_probe(config)
    model = str(config["default_model"])
    llama_status = "ready" if runtime_ready_for_model(probe, model) else ("unhealthy" if probe["port_open"] else "stopped")
    image = image_probe(config)
    image["status"] = "ready" if image["model_api"] and image["models"] else ("unhealthy" if image["port_open"] else "stopped")
    image["profile"] = config["image"]["default_profile"]
    report = {
        "atom": {"status": "running" if server_running(config) else "stopped", "listening": f"http://{config['host']}:{config['port']}", "mac_connection_urls": mac_connection_urls(config)},
        "llama_server": {"status": llama_status, "endpoint": probe["endpoint"], "port_open": probe["port_open"], "health": probe["health"], "model_api": probe["models"], "models": probe["model_ids"], "default_model": model},
        "bootstrap": state.get("bootstrap", {"status": "not_started"}),
        "image_server": image,
    }
    print(json.dumps(report, indent=2)); return 0


def cli_doctor(workspace: Path) -> int:
    config = load_config(workspace)
    state = load_state(workspace)
    system = discover_system(config, workspace)
    gpu, software = system["gpu"], system["software"]
    server_is_running = server_running(config)
    runtime = state.get("runtime_process") if isinstance(state.get("runtime_process"), dict) else None
    runtime_is_running = bool(runtime and isinstance(runtime.get("pid"), int) and is_owned_process(runtime, runtime["pid"]))
    default_model = str(config["default_model"])
    model = state.get("models", {}).get(default_model)
    model_is_installed = isinstance(model, dict) and Path(str(model.get("path", ""))).is_file()
    urls = mac_connection_urls(config)

    print(f"Atom {VERSION} doctor\n")
    print("Server")
    print(f"  state: {'running' if server_is_running else 'stopped'}")
    print(f"  listening: http://{config['host']}:{config['port']}")
    if urls:
        print(f"  Mac address: {urls[0]}")
    print("\nRuntime")
    executable = software["llama-server"].get("path")
    print(f"  llama-server: {'installed' if executable else 'not installed'}" + (f" ({executable})" if executable else ""))
    print(f"  managed process: {'running' if runtime_is_running else 'not running'}" + (f" (PID {runtime['pid']})" if runtime_is_running else ""))
    print(f"  Runtime API: {'reachable' if software['runtime']['connected'] else 'not reachable'}")
    print("\nModels")
    print(f"  Default model ({default_model}): {'installed' if model_is_installed else 'not installed'}" + (f" ({model['path']})" if model_is_installed else ""))
    print(f"  installed models: {sum(1 for value in state.get('models', {}).values() if isinstance(value, dict) and Path(str(value.get('path', ''))).is_file())}")
    print("\nSystem")
    print(f"  Python 3.10+: {'ready' if software['python']['available'] else 'missing'}")
    print(f"  workspace: {workspace}")
    print(f"  NVIDIA GPU: {gpu['name'] if gpu['available'] else 'not detected'}")
    print(f"  free disk: {system.get('disk_free_mb', 'unknown')} MB")

    if not server_is_running:
        next_step = "Start Atom: atom start"
    elif not executable or not model_is_installed or not software["runtime"]["connected"]:
        next_step = "Restart services: atom stop; atom start"
    else:
        next_step = "Ready. On the Mac, run: atom check"
    print(f"\n{next_step}")
    return 0


def cli_pair(workspace: Path) -> int:
    code, _ = create_pairing(workspace)
    print(f"Pairing code: {code}\nThe code expires in 10 minutes and works once.\nOn the Mac: atom connect")
    return 0


def cli_revoke(workspace: Path, identifier: str) -> int:
    client = revoke_client(workspace, identifier)
    print(json.dumps({"revoked": client}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="atom"); parser.add_argument("--workspace", type=Path, default=default_workspace()); parser.add_argument("--marker", help=argparse.SUPPRESS)
    parser.add_argument("command", metavar="COMMAND", help="doctor, pair, revoke, start, stop, or status"); parser.add_argument("identifier", nargs="?"); args = parser.parse_args(argv)
    initialize_workspace(args.workspace)
    if args.command not in {"doctor", "pair", "revoke", "start", "stop", "status", "__serve", "__prepare"}:
        parser.error(f"unknown command: {args.command}")
    if args.command == "revoke":
        if not args.identifier: parser.error("revoke requires a client name or ID")
        return cli_revoke(args.workspace, args.identifier)
    if args.command == "__serve": return serve(args.workspace, marker=args.marker)
    if args.command == "__prepare": prepare_services(args.workspace); return 0
    return {"doctor": cli_doctor, "pair": cli_pair, "start": cli_start, "stop": cli_stop, "status": cli_status}[args.command](args.workspace)


if __name__ == "__main__":
    raise SystemExit(main())
