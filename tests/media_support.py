"""What the tests of the real Media Skills share: a sample brand, the profiles of the catalog, a resolved profile and small media files."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

from factory_adapters.media import profiles

ROOT = Path(__file__).resolve().parents[1]
DEFINITIONS = ROOT / "definitions"
BRAND = {
    "schema": "atom.brand-profile/v1", "brand": {"id": "test-brand", "version": "1.0.0"},
    "palette": {"background": "#10131E", "foreground": "#F7F0E4", "accent": "#FF7757"},
    "typography": {"fonts": {"sans": "Arial", "serif": "Georgia"}}, "voice": {"tone": "clear and conversational"},
}


def request(workspace: Path, inputs: dict[str, Path], produced: dict[str, Path] | None = None, outputs: tuple[str, ...] = ()) -> dict:
    return {"workspace": str(workspace), "inputs": [{"type": name, "path": str(path)} for name, path in inputs.items()], "outputs": list(outputs), "produced": {k: str(v) for k, v in (produced or {}).items()}}


def profile_inputs(directory: Path, composition: str = "editorial") -> dict[str, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "brand.json").write_text(json.dumps(BRAND), encoding="utf-8")
    return {
        "brand-profile": directory / "brand.json",
        "composition-profile": ROOT / "media_profiles/compositions" / f"{composition}.json",
        "format-profile": ROOT / "media_profiles/formats/linkedin-vertical.json",
        "quality-profile": ROOT / "media_profiles/quality/premium.json",
    }


def resolved_profile(directory: Path) -> Path:
    work = directory / "profile-work"
    work.mkdir(parents=True, exist_ok=True)
    profiles.profile_resolution(request(work, profile_inputs(directory / "profile-in")), work)
    return work / "resolved-media-profile.json"


def tone(path: Path, seconds: float, frequency: int = 440, volume: float = 0.3) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency={frequency}:duration={seconds}", "-af", f"volume={volume}", "-ac", "1", "-ar", "48000", str(path)], check=True)
    return path


def video(path: Path, seconds: float, width: int = 1080, height: int = 1920, audio: bool = True) -> Path:
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x203040:s={width}x{height}:d={seconds}:r=30"]
    if audio:
        command += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac", "-shortest"]
    subprocess.run([*command, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path
