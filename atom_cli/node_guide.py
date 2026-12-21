"""`atom node`: what the Atom Server offers, which part of it the Lines use, and how busy it is, in words.

`atom status` answers with the raw state of the server. This answers the question that comes first: what can I take from the node, and am I taking it?
The guide of what the Lines use is written here, beside the CLI that runs them, and a test checks that it names every capability that the server reports."""
from __future__ import annotations

from typing import Any, Mapping

# capability -> (what it is, what in the Lines uses it today, how to call it alone)
GUIDE: Mapping[str, tuple[str, str, str]] = {
    "image": ("Draws pictures with stable-diffusion.cpp on the GPU (up to 30 steps, any size that fits 8 GB).",
              "USED. Stage assets.produce draws one picture per scene (1280x1920, 28 steps, about 156 s each). The pictures are drawn ahead, from the blueprint, while the treatment is approved.",
              "atom image \"a photograph of ...\" --width 1280 --height 1920 --steps 28"),
    "hyperframes": ("Renders a HyperFrames project to video with a headless browser on the GPU (WebGL, NVENC encoder).",
                    "USED, three times in a production: the scene previews (scenes.build), the draft that evaluates the composition (motion.design) and the master render (video.render).",
                    "set ATOM_RENDER_PROVIDER=remote.gpu; `atom test render` checks it"),
    "text": ("A language model that runs on the GPU of the node (all its layers offloaded).",
             "NOT USED. Every text task of the Lines (extraction, director) is done by Claude; the model of the node has not been compared with it.",
             "atom text \"...\""),
    "code": ("The same family of model, asked for code.", "NOT USED.", "atom code \"...\""),
    "decision": ("Typed questions about a state (System One): the model answers each with a value of its type.", "NOT USED. A candidate for cheap checks that today cost a call of Claude.", "atom decide STATE --questions '{...}'"),
    "extraction": ("Fills a template of fields from a document.", "NOT USED. The newsletter extraction (about USD 0.15-0.19 and 20-35 s with Claude) is the task that it matches; it has not been compared with Claude.", "atom extract DOCUMENT --template '{...}'"),
    "video": ("Video generation (Wan 2.1 VACE 1.3B, quantised).", "NOT USED. Tried on a hook still: 350 s for 2 s at 480x720 and the picture did not follow the still.", "atom video \"...\" --input-image still.png"),
    "text_to_video": ("Video from a text.", "NOT USED, never tried.", "atom video \"...\""),
    "image_to_video": ("Video that starts from a still.", "NOT USED (see video).", "atom video \"...\" --input-image still.png"),
}


def render(status: Mapping[str, Any]) -> str:
    server = status.get("server") or {}
    inference = (status.get("inference") or {}).get("text_acceleration") or {}
    lines = [f"Atom Server {server.get('version', '?')} at {server.get('address', '?')}: {server.get('status', '?')}",
             f"GPU: {inference.get('device', 'unknown')}, text model layers on it: {inference.get('offloaded_layers', '?')}"]
    gpu_now = status.get("gpu") or {}
    if gpu_now.get("temperature_c") is not None:
        slowed = ", ".join(gpu_now.get("throttle_reasons") or []) or "no"
        lines.append(f"GPU now: {gpu_now['temperature_c']:.0f} C, {gpu_now.get('power_w') or 0:.0f} W, clock {gpu_now.get('sm_clock_mhz') or 0:.0f} of {gpu_now.get('max_sm_clock_mhz') or 0:.0f} MHz, slowed by: {slowed}")
    elif status.get("server", {}).get("version", "") < "0.6.5":
        lines.append("GPU telemetry: not in this server (0.6.5 adds temperature, clock, power and the reasons for a slowdown)")
    power = status.get("power") or {}
    if power:
        lines.append(f"Keeps the computer awake: {'yes' if power.get('keep_awake') else 'NO (the node can sleep in the middle of a production)'}")
    activity = (status.get("activity") or {})
    gpu = activity.get("gpu") or {}
    jobs = activity.get("jobs") or []
    lines.append(f"Right now: {len(jobs)} job(s) running, {gpu.get('queued_images', 0)} picture(s) queued, {gpu.get('active_images', 0)} being drawn")
    for job in jobs[:5]:
        lines.append(f"  {job.get('kind')} {job.get('state')} {job.get('progress') or ''}")
    lines += ["", "What it offers and what the Lines take from it:", ""]
    capabilities = status.get("capabilities") or {}
    for name in sorted(set(GUIDE) | set(capabilities), key=lambda item: (not str(GUIDE.get(item, ("", "NOT", ""))[1]).startswith("USED"), item)):
        state = capabilities.get(name)
        if name == "hyperframes":
            state = ((status.get("services") or {}).get("hyperframes") or {}).get("status", state)
        what, used, call = GUIDE.get(name, ("(not described by this CLI)", "UNKNOWN: this version of the CLI does not know the capability.", ""))
        lines += [f"{name}  [{state or 'not reported'}]", f"  What: {what}", f"  Lines: {used}", f"  Alone: {call}", ""]
    unused = sorted(name for name, (_, used, _) in GUIDE.items() if used.startswith("NOT USED"))
    lines.append(f"Not used by any Line yet: {', '.join(unused)}. `atom factory usage PRODUCTION` shows how much of the node a production used.")
    return "\n".join(lines)
