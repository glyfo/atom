"""Capability ports: who makes an image, and how a production chooses and records it.

An `ImageProvider` turns a prompt into a PNG file and says who made it and what it cost. The Atom Server (through its jobs API,
and through the old synchronous endpoints for a server that has none) and Cloudflare Workers AI are two adapters of one port.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Optional, Protocol

from atom_capabilities.atom_server import AtomClient, AtomClientError, client_for, generate_image, keychain_read

PNG = b"\x89PNG\r\n\x1a\n"
JOB_POLL_SECONDS = 2.0
JOB_WAIT_SECONDS = 1800.0
DOWNLOAD_ATTEMPTS = 4


class ProviderError(AtomClientError):
    pass


class ImageProvider(Protocol):
    name: str

    def generate(self, prompt: str, output: Path, width: int, height: int, steps: int) -> dict[str, Any]:
        """Write a PNG to `output` and return {provider, profile, cost_usd, ...}."""


def _to_png(data: bytes, width: int, height: int) -> bytes:
    if data.startswith(PNG):
        return data
    try:
        from PIL import Image
    except ImportError as error:
        raise ProviderError("the provider answered an image that is not a PNG and Pillow is not installed to convert it") from error
    image = Image.open(io.BytesIO(data)).convert("RGB")
    if image.size != (width, height):
        image = image.resize((width, height))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


class AtomServerImages:
    """The Atom Server. It uses the jobs API (submit, poll, download in parts, check the SHA-256) and falls back to the synchronous call."""

    name = "atom-server"

    def __init__(self, client: AtomClient, sleep: Callable[[float], None] = time.sleep, wait_seconds: float = JOB_WAIT_SECONDS):
        self.client, self.sleep, self.wait_seconds = client, sleep, wait_seconds

    def generate(self, prompt: str, output: Path, width: int, height: int, steps: int) -> dict[str, Any]:
        if not prompt.strip():
            raise ProviderError("An image prompt is required")
        key = hashlib.sha256(json.dumps([prompt, width, height, steps], sort_keys=True).encode()).hexdigest()[:48]
        status, body = self.client.request("POST", "/jobs", {"kind": "image", "input": {"prompt": prompt, "width": width, "height": height, "steps": steps}, "idempotency_key": key})
        if status in (404, 405):  # a server without the jobs API
            return {**generate_image(self.client, prompt, output, width, height, steps), "provider": self.name, "cost_usd": 0.0, "api": "synchronous"}
        if status not in (200, 202):
            raise ProviderError(str(body.get("error", {}).get("message", f"HTTP {status}")))
        job_id = str(body["id"])
        deadline = time.monotonic() + self.wait_seconds
        try:
            while True:
                state = self.client.require("GET", f"/jobs/{job_id}")
                if state.get("state") == "succeeded":
                    break
                if state.get("state") in ("failed", "cancelled"):
                    raise ProviderError(f"the Atom Server job {job_id} {state['state']}: {state.get('error') or ''}".strip())
                if time.monotonic() > deadline:
                    raise ProviderError(f"the Atom Server job {job_id} did not finish in {self.wait_seconds:.0f} s")
                self.sleep(JOB_POLL_SECONDS)
        except BaseException:
            try:
                self.client.request("DELETE", f"/jobs/{job_id}")
            except AtomClientError:
                pass
            raise
        data = self.download(job_id)
        if not data.startswith(PNG):
            raise ProviderError("the Atom Server did not return a PNG")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(data)
        return {"result": "saved", "provider": self.name, "profile": state.get("profile") or (state.get("result") or {}).get("profile"), "file": str(output), "bytes": len(data), "cost_usd": 0.0, "job": job_id, "api": "jobs"}

    def download(self, job_id: str) -> bytes:
        """Fetch the result in parts, resuming from the bytes that arrived, and check the digest the server announced."""
        got = bytearray()
        total: Optional[int] = None
        digest = ""
        for attempt in range(DOWNLOAD_ATTEMPTS):
            request = urllib.request.Request(self.client.base_url + f"/jobs/{job_id}/result", headers={"Authorization": "Bearer " + self.client.token, "X-Request-Id": uuid.uuid4().hex[:16], **({"Range": f"bytes={len(got)}-"} if got else {})})
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    if response.status == 200 and got:
                        got.clear()
                    digest = digest or response.headers.get("X-Content-SHA256", "")
                    total = total or int(response.headers.get("Content-Length", "0")) + len(got)
                    while chunk := response.read(65536):
                        got.extend(chunk)
            except urllib.error.HTTPError as error:
                if error.code == 416 and total is not None and len(got) >= total:
                    break
                raise ProviderError(f"the result of job {job_id} cannot be downloaded: HTTP {error.code}") from error
            except (urllib.error.URLError, OSError):
                self.sleep(min(2 ** attempt, 8))
                continue
            if total is None or len(got) >= total:
                break
        if total is not None and len(got) != total:
            raise ProviderError(f"the result of job {job_id} arrived with {len(got)} of {total} bytes")
        if digest and hashlib.sha256(got).hexdigest() != digest:
            raise ProviderError(f"the result of job {job_id} does not match its SHA-256")
        return bytes(got)


class CloudflareImages:
    """Cloudflare Workers AI, FLUX.1 schnell, over its REST API. The model answers a JPEG at its own size: it is converted to a PNG of the size asked."""

    name = "cloudflare-workers-ai"
    model = "@cf/black-forest-labs/flux-1-schnell"
    # Per the Cloudflare price list: a 512x512 tile and a step. The size and step limits are not verified against the live service.
    tile_usd, step_usd, max_steps = 0.000053, 0.00011, 8

    def __init__(self, account: str, token: str, post: Optional[Callable[[str, dict[str, str], dict[str, Any]], dict[str, Any]]] = None):
        self.account, self.token, self.post = account, token, post or self._post

    @classmethod
    def from_environment(cls) -> "CloudflareImages":
        account, token = os.environ.get("CLOUDFLARE_ACCOUNT_ID", ""), os.environ.get("CLOUDFLARE_API_TOKEN", "")
        if not token:
            try:
                token = keychain_read("cloudflare-workers-ai")
            except AtomClientError:
                token = ""
        if not account or not token:
            raise ProviderError("Cloudflare Workers AI needs CLOUDFLARE_ACCOUNT_ID and a token in CLOUDFLARE_API_TOKEN or the Keychain item cloudflare-workers-ai")
        return cls(account, token)

    @staticmethod
    def _post(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(url, data=json.dumps(body).encode(), headers={**headers, "Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            raise ProviderError(f"Cloudflare answered HTTP {error.code}: {error.read()[:300].decode('utf-8', 'replace')}") from error
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as error:
            raise ProviderError(f"Cannot reach Cloudflare: {error}") from error

    def cost(self, width: int, height: int, steps: int) -> float:
        tiles = -(-width // 512) * -(-height // 512)
        return round(tiles * self.tile_usd + steps * self.step_usd, 6)

    def generate(self, prompt: str, output: Path, width: int, height: int, steps: int) -> dict[str, Any]:
        if not prompt.strip():
            raise ProviderError("An image prompt is required")
        steps = max(1, min(steps, self.max_steps))
        url = f"https://api.cloudflare.com/client/v4/accounts/{self.account}/ai/run/{self.model}"
        body = self.post(url, {"Authorization": "Bearer " + self.token}, {"prompt": prompt, "steps": steps})
        encoded = (body.get("result") or {}).get("image") if body.get("success", True) else None
        if not isinstance(encoded, str):
            raise ProviderError("Cloudflare returned no image: " + json.dumps(body.get("errors") or body)[:300])
        try:
            data = _to_png(base64.b64decode(encoded, validate=True), width, height)
        except ValueError as error:
            raise ProviderError("Cloudflare returned invalid image data") from error
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(data)
        return {"result": "saved", "provider": self.name, "profile": self.model, "file": str(output), "bytes": len(data), "cost_usd": self.cost(width, height, steps)}


class Fallback:
    """Try the providers in order; the answer says which one made the image."""

    def __init__(self, providers: list[ImageProvider]):
        self.providers = providers
        self.name = "+".join(p.name for p in providers)

    def generate(self, prompt: str, output: Path, width: int, height: int, steps: int) -> dict[str, Any]:
        failures = []
        for provider in self.providers:
            try:
                return provider.generate(prompt, output, width, height, steps)
            except AtomClientError as error:
                failures.append(f"{provider.name}: {error}")
        raise ProviderError("no image provider could make the image: " + "; ".join(failures))


def image_provider(spec: Optional[str] = None, client: Optional[AtomClient] = None) -> ImageProvider:
    """`spec` is a comma list in order of preference (`atom-server`, `cloudflare`); the default is ATOM_IMAGE_PROVIDERS or `atom-server`."""
    names = [n.strip() for n in (spec or os.environ.get("ATOM_IMAGE_PROVIDERS", "atom-server")).split(",") if n.strip()]
    made: list[ImageProvider] = []
    for name in names:
        if name == "atom-server":
            made.append(AtomServerImages(client or client_for(None)))
        elif name == "cloudflare":
            made.append(CloudflareImages.from_environment())
        else:
            raise ProviderError(f"unknown image provider: {name}")
    if not made:
        raise ProviderError("no image provider is configured")
    return made[0] if len(made) == 1 else Fallback(made)
