"""Pictures made ahead of time, so that the GPU node does not wait for the rest of the production.

The node draws one picture at a time and the pictures wait for a long chain: the treatment, its checks, the storyboard, and the people who approve them. The image prompts are known
when the director's blueprint passes its check, which is long before the Stage that draws them. A worker started then draws them in the background and keeps each picture under a key
(the whole prompt, the size, the steps and the seed); when the Stage asks for the same picture it is there, or in the making, and the Stage takes it instead of drawing it again.

The first attempt of a scene uses a seed that comes from its prompt (the same prompt gives the same picture); the attempts that follow a defect use random seeds, as before."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

REPOSITORY = Path(__file__).resolve().parents[1]
WAIT_SECONDS = 5400.0  # a picture in the making is waited for this long: several productions queue behind each other on the node (about 2 min a picture), and giving up early draws it twice
STALE_SECONDS = 5400.0


def off() -> bool:
    """The cache works only when it is asked for (ATOM_IMAGE_PREFETCH=on, as the set of definitions of the newsletter video says, or a folder in ATOM_IMAGE_CACHE): a picture of one test is never the picture of another."""
    return os.environ.get("ATOM_IMAGE_PREFETCH", "").lower() != "on" and not os.environ.get("ATOM_IMAGE_CACHE")


def directory() -> Path:
    return Path(os.environ.get("ATOM_IMAGE_CACHE") or Path.home() / ".cache" / "atom" / "images")


def key(prompt: str, width: int, height: int, steps: int, seed: int) -> str:
    return hashlib.sha256(json.dumps([prompt, width, height, steps, seed]).encode("utf-8")).hexdigest()[:32]


def first_seed(prompt: str) -> int:
    """The seed of the first attempt of a prompt: the prompt decides it, so that a picture made ahead of time is the one that the Stage asks for."""
    return int(hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:8], 16) % 2**31


def picture(name: str) -> Path:
    return directory() / f"{name}.png"


def pending(name: str) -> Path:
    return directory() / f"{name}.pending"


def get(name: str) -> Path | None:
    if off():
        return None
    found = picture(name)
    return found if found.is_file() and found.stat().st_size > 0 else None


def meta_of(name: str) -> dict[str, Any]:
    """What the worker wrote beside a picture that it made ahead: the seconds that the node took and what the node said about the GPU while it drew (`execution`)."""
    try:
        value = json.loads(picture(name).with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def seconds_of(name: str) -> float | None:
    seconds = meta_of(name).get("seconds")
    return float(seconds) if isinstance(seconds, (int, float)) else None


def put(name: str, source: Path, seconds: float | None = None, execution: Mapping[str, Any] | None = None) -> None:
    if off():
        return
    if seconds is not None:
        directory().mkdir(parents=True, exist_ok=True)
        picture(name).with_suffix(".json").write_text(json.dumps({"seconds": round(seconds, 1), **({"execution": dict(execution)} if execution else {})}), encoding="utf-8")
    directory().mkdir(parents=True, exist_ok=True)
    partial = directory() / f"{name}.{os.getpid()}.{threading.get_ident()}.partial"  # one file for each writer: the worker and the Stage may keep the same picture at the same time
    try:
        shutil.copyfile(source, partial)
        partial.replace(picture(name))  # the picture appears whole or not at all
    except OSError:
        partial.unlink(missing_ok=True)  # a cache that cannot keep a picture is a cache that does not help, never a Stage that fails


def discard(name: str) -> None:
    """A picture that the review refused is not kept: the next production of the same prompt would be given it again."""
    if not off():
        picture(name).unlink(missing_ok=True)


def _alive(process: int) -> bool:
    try:
        os.kill(process, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def in_the_making(name: str) -> bool:
    """A picture is in the making when a worker claimed it recently and the worker is still there: a marker of a worker that died is not waited for."""
    if off():
        return False
    marker = pending(name)
    try:
        if not marker.is_file() or time.time() - marker.stat().st_mtime >= STALE_SECONDS:
            return False
        owner = marker.read_text(encoding="utf-8").strip()
        return not owner.isdigit() or int(owner) == os.getpid() or _alive(int(owner))
    except OSError:
        return False


def wait_for(name: str, seconds: float = WAIT_SECONDS) -> Path | None:
    """The picture, when it is there or is being made by a worker (waited for), and None when nobody is making it."""
    deadline = time.monotonic() + seconds
    while True:
        found = get(name)
        if found is not None:
            return found
        if not in_the_making(name) or time.monotonic() > deadline:
            return None
        time.sleep(3.0)


def start(items: Sequence[Mapping[str, Any]], log: Path | None = None) -> subprocess.Popen[bytes] | None:
    """Start the worker that draws `items` (each `{"prompt", "width", "height", "steps", "seed"}`) in the background. Nothing runs for pictures that are there or already in the making."""
    wanted = []
    if off():
        return None
    for item in items:
        name = key(item["prompt"], item["width"], item["height"], item["steps"], item["seed"])
        if get(name) is None and not in_the_making(name):
            wanted.append({**item, "name": name})
            directory().mkdir(parents=True, exist_ok=True)
            pending(name).write_text(str(os.getpid()), encoding="utf-8")  # claimed now, so that the Stage waits for it and nobody draws it twice
    if not wanted:
        return None
    spec = directory() / f"spec-{wanted[0]['name']}.json"
    spec.write_text(json.dumps(wanted), encoding="utf-8")
    sink = open(log or directory() / "prefetch.log", "ab")
    try:
        worker = subprocess.Popen([sys.executable, "-m", "atom_media.image_cache", str(spec)], stdin=subprocess.DEVNULL, stdout=sink, stderr=sink, start_new_session=True, close_fds=True,
                                cwd=str(REPOSITORY), env={**os.environ, "PYTHONPATH": str(REPOSITORY)})
        for item in wanted:
            pending(item["name"]).write_text(str(worker.pid), encoding="utf-8")  # the marker says which process is making the picture
        return worker
    finally:
        sink.close()  # the worker has its own copy of the descriptor


def work(spec: Path) -> int:
    from atom_media import images

    generate = images.server_generator()
    items = json.loads(spec.read_text(encoding="utf-8"))
    for item in items:
        name = item["name"]
        try:
            target = directory() / f"{name}.work.png"
            started = time.monotonic()
            made = generate(item["prompt"], target, item["width"], item["height"], item["steps"], seed=item["seed"])
            put(name, target, float((made or {}).get("node_seconds") or time.monotonic() - started), (made or {}).get("execution"))
            target.unlink(missing_ok=True)
        except Exception as error:  # noqa: BLE001 - a picture that is not made ahead is simply made by the Stage
            print(f"{name}: {type(error).__name__}: {error}", flush=True)
        finally:
            pending(name).unlink(missing_ok=True)
    spec.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(work(Path(sys.argv[1])))
