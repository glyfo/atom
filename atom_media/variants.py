"""More than one video of one production: the approved composition drawn again in each look of `layout.finishing`. Nothing is generated and no model of text or pictures is called."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Sequence

from atom_media import finishing
from atom_media.captions import align, heard_words
from atom_media.errors import MediaError
from atom_media.speech import narration_text, transcribe


def _newest(production: Path, pattern: str) -> Path:
    found = sorted(production.glob(pattern), key=lambda path: path.stat().st_mtime)
    if not found:
        raise finishing.FinishingError(f"The production '{production.name}' has no {pattern.split('/')[2].rstrip('-*')} yet: it must be finished first")
    return found[-1]


def make(production: Path, wanted: Sequence[str] = (), profile: Path | None = None, definitions: Path | None = None) -> dict[str, Any]:
    """Write `<production>/variants/<name>.mp4` for each variant."""
    timeline = _newest(production, "store/instances/approved-timeline-*/data/project")
    video = _newest(production, "store/instances/video-package-*/data/package/video.mp4")
    scene = json.loads((timeline / "scene.json").read_text(encoding="utf-8"))
    layout = json.loads(profile.read_text(encoding="utf-8"))["layout"] if profile else (scene.get("style_profile") or {}).get("layout")
    config = finishing.settings(layout)
    if config is None:
        raise finishing.FinishingError("The composition profile has no layout.finishing; name one that has it with --profile")
    setup = json.loads((production / "production.json").read_text(encoding="utf-8"))
    used = definitions or Path(setup["definitions"])
    if not used.is_dir():  # the version of Atom that made the production is gone: its set of definitions is found again by name
        used = Path(__file__).resolve().parents[1] / "definitions" / str(setup.get("definitions_name"))
    design = finishing.design_of(used)
    names = list(wanted) or list(config["variants"])
    folder = production / "variants"
    folder.mkdir(exist_ok=True)
    audio = folder / "speech.wav"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(audio)], check=True, timeout=300)
    narrative = json.loads((timeline / "narrative.json").read_text(encoding="utf-8"))
    words, _ = align(narration_text(narrative), heard_words(transcribe(audio, folder / "heard.srt")["segments"]))
    if not words:
        raise finishing.FinishingError("The narration could not be matched to the speech of the video")
    made = {}
    for name in names:
        project, _data = finishing.build(timeline, words, folder / "work", name, design, config=config)
        finishing.render(project, video, folder / f"{name}.mp4")
        made[name] = str(folder / f"{name}.mp4")
    return {"production": production.name, "variants": made}
