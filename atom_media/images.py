"""Generated still images: ask the Atom Server for each one, with a total deadline and a new attempt when it does not answer."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from atom_media.errors import MediaError

Generator = Callable[[str, Path, int, int, int], dict]


IMAGE_DEADLINE_SECONDS = 240.0


IMAGE_ATTEMPTS = 3


def with_deadline(call: Callable[[], dict], seconds: float, attempts: int, what: str) -> dict:
    """Run a call that talks to the server and give up on it after `seconds` in all, and not after `seconds` of silence.

    A socket timeout only measures the silence between two reads, so a response that stalls half way never expires. Each attempt
    runs in a thread that is left behind when it is abandoned: the process of the Skill ends soon after.
    """
    import threading

    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        outcome: dict[str, object] = {}

        def work() -> None:
            try:
                outcome["value"] = call()
            except Exception as error:  # noqa: BLE001 - the thread reports it to the caller
                outcome["error"] = error

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        thread.join(seconds)
        if "value" in outcome:
            return outcome["value"]  # type: ignore[return-value]
        last = outcome.get("error") or TimeoutError(f"no answer in {seconds:.0f} s")  # type: ignore[assignment]
    raise MediaError(f"{what} failed after {attempts} attempts: {last}")


def server_generator() -> Generator:
    from atom_capabilities.atom_server import AtomClientError, client_for, generate_image

    try:
        client = client_for(None)
    except AtomClientError as error:
        raise MediaError(f"the storyboard asks for generated images and no Atom Server is configured: {error}") from error

    def generate(prompt: str, path: Path, width: int, height: int, steps: int) -> dict:
        return with_deadline(lambda: generate_image(client, prompt, path, width, height, steps), IMAGE_DEADLINE_SECONDS, IMAGE_ATTEMPTS, "the Atom Server image")

    return generate
