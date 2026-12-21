"""What the tests of the real Media Skills share: a sample brand, the profiles of the catalog, a resolved profile and small media files."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from tests.skills import skill
from atom_media.motion import MOTION_SKILLS

os.environ.setdefault("ATOM_VOICE_TIMING", "off")  # the scenes are timed by the estimate: these tests never need the voice models

ROOT = Path(__file__).resolve().parents[1]
DEFINITIONS = ROOT / "definitions" / "newsletter-video"
BRAND = {
    "schema": "atom.brand-profile/v1", "brand": {"id": "test-brand", "version": "1.0.0"},
    "palette": {"background": "#10131E", "foreground": "#F7F0E4", "accent": "#FF7757"},
    "typography": {"fonts": {"sans": "Arial", "serif": "Georgia"}}, "voice": {"tone": "clear and conversational"},
}


def request(workspace: Path, inputs: dict[str, Path], produced: dict[str, Path] | None = None, outputs: tuple[str, ...] = ()) -> dict:
    return {"workspace": str(workspace), "inputs": [{"type": name, "path": str(path)} for name, path in inputs.items()], "outputs": list(outputs), "produced": {k: str(v) for k, v in (produced or {}).items()}}


# A policy that exists only for the tests of the engine: a storyboard with no image scene. Atom ships one Quality Profile, premium; this one is never in
# `media_profiles/` and no production can choose it.
FIXTURE_POLICY = {
    "id": "fixture-policy", "version": "1.0.0", "description": "Test-only policy that asks for no generated image.",
    "policy": {"minimum_approved_image_scenes": 0, "maximum_typography_scenes": 8, "minimum_distinct_layouts": 2, "maximum_layout_repetitions": 6, "maximum_quote_cards": 3,
               "required_hook_layout": "hero-image", "required_closing_layout": "closing-frame"},
}


def profile_inputs(directory: Path, composition: str = "editorial", quality: str = "fixture-policy") -> dict[str, Path]:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "brand.json").write_text(json.dumps(BRAND), encoding="utf-8")
    if quality == FIXTURE_POLICY["id"]:
        quality_path = directory / "quality.json"
        quality_path.write_text(json.dumps(FIXTURE_POLICY), encoding="utf-8")
    else:
        quality_path = ROOT / "media_profiles/quality" / f"{quality}.json"
    return {
        "brand-profile": directory / "brand.json",
        "composition-profile": ROOT / "media_profiles/compositions" / f"{composition}.json",
        "format-profile": ROOT / "media_profiles/formats/linkedin-vertical.json",
        "quality-profile": quality_path,
    }


def resolved_profile(directory: Path) -> Path:
    work = directory / "profile-work"
    work.mkdir(parents=True, exist_ok=True)
    skill("profile.resolution").handle(request(work, profile_inputs(directory / "profile-in")), work)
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


NEWSLETTER = (
    "A six-month test in a Chilean vineyard used soil sensors to schedule irrigation. "
    "The field team checked the sensors between vine rows every week. "
    "The pilot report recorded 18% less water use than the previous season. "
    "It also recorded no reduction in grape yield. "
    "The team replaced its weekly irrigation schedule with shorter, sensor-triggered cycles. "
    "Growers can now plan irrigation around root-zone moisture instead of the calendar."
)
QUOTES = [
    "A six-month test in a Chilean vineyard used soil sensors to schedule irrigation.",
    "The pilot report recorded 18% less water use than the previous season.",
    "The team replaced its weekly irrigation schedule with shorter, sensor-triggered cycles.",
]


def sample_brief() -> dict:
    import hashlib

    digest = hashlib.sha256(NEWSLETTER.encode()).hexdigest()
    return {
        "schema": "atom.content-brief/v1", "topic": "Soil sensors cut vineyard water use", "key_points": ["Sensors scheduled irrigation.", "Water use fell 18%.", "Yield held."],
        "claims": [{"id": "C1", "text": "Sensors scheduled irrigation.", "evidence_excerpt": QUOTES[0]}, {"id": "C2", "text": "Water use fell 18%.", "evidence_excerpt": QUOTES[1]},
                   {"id": "C3", "text": "Irrigation cycles became shorter.", "evidence_excerpt": QUOTES[2]}],
        "metrics": [{"id": "M1", "value": "18%", "label": "less water use", "evidence_excerpt": QUOTES[1]}], "entities": ["Chilean vineyard"],
        "source_sha256": digest, "sources": [{"path": "newsletter.md", "sha256": digest}], "source_text": NEWSLETTER, "extraction": {"discarded_incomplete_metrics": []},
    }


def sample_blueprint() -> dict:
    scenes = [
        {"id": "scene-1", "narration": "A six-month test in a Chilean vineyard used soil sensors to schedule irrigation instead of the calendar.", "on_screen_text": "Sensors scheduled irrigation", "visual_mode": "typography",
         "visual_direction": "calm typographic opener", "image_prompt": "", "diagram_steps": [], "source_quotes": [QUOTES[0]], "layout": "split-editorial", "asset_required": False},
        {"id": "scene-2", "narration": "The pilot report recorded eighteen percent less water use than the previous season, and no loss of grape yield.", "on_screen_text": "18% less water", "visual_mode": "typography",
         "visual_direction": "one large number", "image_prompt": "", "diagram_steps": [], "source_quotes": [QUOTES[1]], "layout": "evidence-card", "asset_required": False},
        {"id": "scene-3", "narration": "The team replaced its weekly irrigation schedule with shorter cycles that the sensors trigger when the roots need water.", "on_screen_text": "Shorter, sensor-triggered cycles", "visual_mode": "typography",
         "visual_direction": "a simple list", "image_prompt": "", "diagram_steps": [], "source_quotes": [QUOTES[2]], "layout": "split-editorial", "asset_required": False},
    ]
    narrative = {"language": "en", "opening": "18% less water, same grape yield", "beats": [scene["narration"] for scene in scenes], "closing": "See how sensor timing saves water"}
    return {"title": "Soil sensors cut vineyard water use", "narrative": narrative, "scenes": scenes, "quality_requirements": ["source-coverage", "brand-consistency", "scene-completeness"]}


def sample_treatment() -> dict:
    return {
        "schema": "atom.directorial-treatment/v1", "thesis": "Soil sensors cut vineyard water use", "opening_promise": "18% less water, same grape yield",
        "narrative_progression": [{"beat_id": "hook", "role": "opening"}, {"beat_id": "scene-1", "role": "evidence"}, {"beat_id": "scene-2", "role": "evidence"}, {"beat_id": "scene-3", "role": "implication"}, {"beat_id": "cta", "role": "conclusion"}],
        "conclusion": "See how sensor timing saves water", "visual_motifs": ["sensor", "vine row"], "pacing_curve": [3.5, 6, 6, 6, 4],
        "audio_intent": {"narration": "open with the result", "music": "stay under the voice"}, "constraints": ["Use only source-backed claims"], "source_claim_ids": ["C1", "C2", "C3"],
    }


class Pipeline:
    """The Artifacts of the first Lines of a video, made by the real Skills from the sample newsletter, one step at a time."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.files: dict[str, Path] = {}

    def store(self, name: str, value: dict) -> Path:
        path = self.root / f"{name}.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        self.files[name] = path
        return path

    def work(self, name: str) -> Path:
        path = self.root / f"work-{name}"
        path.mkdir(exist_ok=True)
        return path

    def run(self, handler, name: str, inputs: dict[str, Path], **keywords) -> dict:  # type: ignore[no-untyped-def]
        work = self.work(name)
        result = handler(request(work, inputs), work, **keywords)
        for artifact, relative in result["outputs"].items():
            self.files[artifact] = work / relative
        return result

    def up_to_assets(self) -> "Pipeline":

        self.files["resolved-media-profile"] = resolved_profile(self.root)
        self.store("content-brief", sample_brief())
        self.store("video-blueprint", sample_blueprint())
        self.store("approved-treatment", sample_treatment())
        self.run(skill("scene.planning").handle, "plan", {name: self.files[name] for name in ("content-brief", "resolved-media-profile", "video-blueprint", "approved-treatment")})
        self.files["approved-storyboard"] = self.files["storyboard"]
        self.run(skill("image.generation").handle, "assets", {name: self.files[name] for name in ("approved-storyboard", "scene-plan", "resolved-media-profile")})
        self.files["approved-asset-set"] = self.files["asset-set"]
        return self

    def up_to_components(self) -> "Pipeline":

        self.up_to_assets()
        self.run(skill("scene.composition").handle, "components", {name: self.files[name] for name in ("approved-asset-set", "scene-plan", "video-blueprint", "resolved-media-profile")})
        self.files["approved-scene-components"] = self.files["scene-components"]
        return self


def up_to_timeline(pipeline: Pipeline) -> Pipeline:
    """The motion of every scene, designed and judged, and the timeline that a person would approve."""

    pipeline.up_to_components()
    files = pipeline.files
    files["voice-audio"] = tone(pipeline.root / "voice.wav", 34.5, 220, 0.8)
    pipeline.run(skill("timeline.composition").handle, "timeline", {name: files[name] for name in ("approved-scene-components", "approved-asset-set", "voice-audio", "video-blueprint", "resolved-media-profile")})
    work, produced = pipeline.work("motion"), {}
    for name in MOTION_SKILLS:
        result = skill(name).handle(request(work, {"timeline-draft": files["timeline-draft"]}, produced, outputs=("motion-plan", "timeline", "sequence-preview")), work)
        produced["timeline"] = work / result["outputs"]["timeline"]
    result = skill("composition.evaluation").handle(request(work, {}, produced, outputs=("motion-plan", "timeline", "sequence-preview")), work)
    for artifact, relative in result["outputs"].items():
        files[artifact] = work / relative
    files["approved-timeline"] = files["timeline"]
    return pipeline


def reviewer_instructions() -> None:
    """The instructions that the reviewers are given in production: the `SKILL.md` of the Skills image.review and video.critique of the set of definitions (Atom holds none of its own)."""
    from atom_media import image_review, video_critique
    from atom_skill.instructions import sections_of
    media = DEFINITIONS / "skills" / "media"
    image_review.use_prompts(sections_of(media / "image.generation" / "run.py", "image.review"))
    video_critique.use_prompts(sections_of(media / "video.evaluation" / "run.py", "video.critique"))
