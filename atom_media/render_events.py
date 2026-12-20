"""What a render leaves in the trace: who drew the video, how long it took and how much travelled to the node and back."""
from __future__ import annotations

import json
from pathlib import Path


def write(workspace: Path, purpose: str, info: dict[str, object]) -> None:
    """The `render.provider` event of a render, with what it was for (preview, evaluation, master), in the trace-events of the attempt."""
    attributes = {key: value if not isinstance(value, dict) else json.dumps(value) for key, value in info.items() if value is not None}
    attributes["purpose"] = purpose
    target = workspace / "trace-events.json"
    events = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else []
    events.append({"name": "render.provider", "attributes": attributes})
    target.write_text(json.dumps(events), encoding="utf-8")
