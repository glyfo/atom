#!/usr/bin/env python3
"""Mac client for an Atom server."""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional, Tuple

DEFAULT_PORT = 9077
DEFAULT_RUNTIME = "llama.cpp"
DEFAULT_MODEL = "lfm3-1.7b"
CLIENT_VERSION = "0.1.7"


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


class AtomClient:
    def __init__(self, base_url: str, token: str):
        self.base_url, self.token = base_url.rstrip("/"), token

    def request(self, method: str, path: str, payload: Optional[dict[str, Any]] = None) -> Tuple[int, dict[str, Any]]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(self.base_url + path, data=data, method=method, headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read() or b"{}")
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


def wait_for_job(client: AtomClient, job_id: str) -> dict[str, Any]:
    while True:
        job = client.require("GET", "/jobs/" + job_id)
        if job.get("status") == "completed":
            return job
        if job.get("status") == "failed":
            raise AtomClientError(str(job.get("error", "Atom deployment failed")))
        time.sleep(1)


def setup(client: AtomClient, runtime: str, model: str) -> dict[str, Any]:
    print("atom: checking Atom server", file=sys.stderr)
    client.require("GET", "/health")
    available: dict[str, str] = {}
    for kind, target in (("runtime", runtime), ("model", model)):
        print(f"atom: ensuring {kind} is available: {target}", file=sys.stderr)
        job = client.require("POST", "/deploy", {"type": kind, "target": target})
        wait_for_job(client, str(job["job_id"]))
        available[kind] = target
    print(f"atom: asking Atom to verify or start local llama-server for: {model}", file=sys.stderr)
    runtime_status = client.require("POST", "/runtime", {"action": "start", "model": model})
    print("atom: sending an inference check through Atom to local llama-server", file=sys.stderr)
    validation = check(client, model)
    return {
        "setup": {
            "runtime": f"available: {available['runtime']}",
            "model": f"available: {available['model']}",
            "llama_server": "already running" if runtime_status.get("runtime", {}).get("reused") else "started",
            "local_api": "verified",
        },
        "validation": validation,
    }


def check(client: AtomClient, model: str) -> dict[str, Any]:
    started = time.monotonic()
    client.require("GET", "/health")
    models = client.require("GET", "/models")
    available = {item.get("id") for item in models.get("available", []) if isinstance(item, dict)}
    installed = {item.get("id") for item in models.get("installed", []) if isinstance(item, dict)}
    if model not in available | installed:
        raise AtomClientError(f"Model is unavailable: {model}")
    response = client.require("POST", "/run", {"model": model, "input": {"prompt": "Reply with pong", "max_tokens": 16}})
    text = response.get("output", {}).get("text")
    if not isinstance(text, str) or not text:
        raise AtomClientError("Atom returned no output text")
    return {"result": "passed", "model": model, "latency_ms": round((time.monotonic() - started) * 1000), "text_length": len(text)}


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="atom")
    parser.add_argument("--version", action="version", version=f"%(prog)s {CLIENT_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)
    connect = sub.add_parser("connect"); connect.add_argument("name", nargs="?"); connect.add_argument("--url"); connect.add_argument("--host"); connect.add_argument("--port", type=int, default=DEFAULT_PORT); connect.add_argument("--code")
    setup_parser = sub.add_parser("setup"); setup_parser.add_argument("name", nargs="?"); setup_parser.add_argument("--runtime", default=DEFAULT_RUNTIME); setup_parser.add_argument("--model", default=DEFAULT_MODEL)
    status = sub.add_parser("status"); status.add_argument("name", nargs="?")
    check_parser = sub.add_parser("check"); check_parser.add_argument("name", nargs="?"); check_parser.add_argument("--model", default=DEFAULT_MODEL)
    sub.add_parser("version")
    args = parser.parse_args(argv)
    try:
        if args.command == "connect":
            name = args.name or default_client_name()
            url = connection_url(args.url, args.host, args.port)
            code = args.code or input("Pairing code: ").strip()
            token = pair_node(url, name, code)
            client = AtomClient(url, token); client.require("GET", "/health")
            keychain_store(name, token); connections = load_connections(); connections["nodes"][name] = {"url": url.rstrip("/")}; connections["default"] = name; save_connections(connections)
            output: dict[str, Any] = {"connected": name, "url": url.rstrip("/"), "default": name}
        elif args.command == "version":
            print(f"atom {CLIENT_VERSION}"); return 0
        else:
            client = client_for(args.name)
            output = setup(client, args.runtime, args.model) if args.command == "setup" else (client.require("GET", "/system") if args.command == "status" else check(client, args.model))
        print(json.dumps(output, indent=2)); return 0
    except AtomClientError as error:
        print(f"atom: {error}", file=sys.stderr); return 2


if __name__ == "__main__":
    raise SystemExit(main())
