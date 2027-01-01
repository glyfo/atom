"""The sets of definitions are Factories, and a Factory uses Atom through `atom_skill`. This keeps them from depending more on the inside of Atom.

KNOWN lists what the sets import today from the internal packages. It may only shrink: a new import fails, and so does an entry that is no longer used. When it is
empty, a set can live in its own repository. It reads imports only: a module loaded by a string or a program that is run is not seen.
"""

from __future__ import annotations

import ast
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INTERNAL = ("atom_media", "atom_capabilities", "atom_cli", "factory_adapters", "factory_core")

KNOWN: dict[str, list[str]] = {
    "definitions/brand/skills/foundation/identity.profile.derive/run.py": ["atom_media.brand"],
    "definitions/newsletter-video/skills/media/audio.mixing/run.py": ["atom_capabilities.atom_server"],
    "definitions/newsletter-video/skills/media/blueprint.verification/run.py": ["atom_media.assets", "atom_media.image_cache", "atom_media.project", "atom_media.recipes", "atom_media.spoken_length", "atom_media.storyboard", "atom_media.voice_timing"],
    "definitions/newsletter-video/skills/media/brief.verification/run.py": ["atom_media.tools"],
    "definitions/newsletter-video/skills/media/captions.verification/run.py": ["atom_media.checks"],
    "definitions/newsletter-video/skills/media/cards.boarding/run.py": ["atom_media.cards", "atom_media.library"],
    "definitions/newsletter-video/skills/media/cards.previewing/run.py": ["atom_media.cards"],
    "definitions/newsletter-video/skills/media/cards.rendering/run.py": ["atom_capabilities.atom_server", "atom_media.cards"],
    "definitions/newsletter-video/skills/media/cards.verification/run.py": ["atom_media.cards", "atom_media.library"],
    "definitions/newsletter-video/skills/media/composition.evaluation/run.py": ["atom_media.motion", "atom_media.project", "atom_media.quality", "atom_media.render", "atom_media.render_events", "atom_media.tools"],
    "definitions/newsletter-video/skills/media/content.verification/run.py": ["atom_media.deliverables", "atom_media.project"],
    "definitions/newsletter-video/skills/media/delivery.packaging/run.py": ["atom_media.packaging"],
    "definitions/newsletter-video/skills/media/image.generation/run.py": ["atom_media.animation", "atom_media.assets", "atom_media.image_review", "atom_media.images", "atom_media.project"],
    "definitions/newsletter-video/skills/media/mix.evaluation/run.py": ["atom_media.audio", "atom_media.tools"],
    "definitions/newsletter-video/skills/media/motion.evaluation/run.py": ["atom_media.project"],
    "definitions/newsletter-video/skills/media/music.generation/run.py": ["atom_capabilities.atom_server", "atom_media.music"],
    "definitions/newsletter-video/skills/media/music.preparation/run.py": ["atom_media.audio", "atom_media.tools"],
    "definitions/newsletter-video/skills/media/narration.evaluation/run.py": ["atom_media.audio", "atom_media.tools"],
    "definitions/newsletter-video/skills/media/narration.preparation/run.py": ["atom_media.audio"],
    "definitions/newsletter-video/skills/media/profile.resolution/run.py": ["atom_media.profiles", "atom_media.tools"],
    "definitions/newsletter-video/skills/media/scene.composition/run.py": ["atom_media.assets", "atom_media.compose", "atom_media.newsletter_stages", "atom_media.project"],
    "definitions/newsletter-video/skills/media/scene.planning/run.py": ["atom_media.compose", "atom_media.newsletter_stages", "atom_media.project", "atom_media.storyboard", "atom_media.voice_timing"],
    "definitions/newsletter-video/skills/media/scene.previewing/run.py": ["atom_media.effects", "atom_media.project", "atom_media.render", "atom_media.render_events"],
    "definitions/newsletter-video/skills/media/silence.generation/run.py": ["atom_media.tools"],
    "definitions/newsletter-video/skills/media/speech.transcription/run.py": ["atom_media.tools", "atom_capabilities.atom_server"],
    "definitions/newsletter-video/skills/media/thumbnail.capture/run.py": ["atom_media.packaging"],
    "definitions/newsletter-video/skills/media/timeline.composition/run.py": ["atom_media.effects", "atom_media.project", "atom_media.tools"],
    "definitions/newsletter-video/skills/media/video.evaluation/run.py": ["atom_media.frames", "atom_media.review", "atom_media.tools", "atom_media.video_critique"],
    "definitions/newsletter-video/skills/media/video.finishing/run.py": ["atom_media.caption_burn", "atom_media.captions", "atom_media.finishing", "atom_media.frames", "atom_media.speech", "atom_media.tools"],
    "definitions/newsletter-video/skills/media/video.rendering/run.py": ["atom_media.checks", "atom_media.project", "atom_media.render", "atom_media.render_events"],
    "definitions/newsletter-video/skills/media/video.validation/run.py": ["atom_media.checks"],
    "definitions/newsletter-video/skills/media/voice.synthesis/run.py": ["atom_media.tools", "atom_capabilities.atom_server"],
    "definitions/short-video/skills/media/overlay.rendering/run.py": ["atom_media.shortvideo", "atom_media.tools"],
    "definitions/short-video/skills/media/recording.transcription/run.py": ["atom_media.speech", "atom_media.tools"],
    "definitions/short-video/skills/media/script.narration/run.py": ["atom_media.shortvideo", "atom_media.speech", "atom_media.tools"],
    "definitions/short-video/skills/media/storyboard.rendering/run.py": ["atom_media.shortvideo", "atom_media.tools"],
    "definitions/short-video/skills/media/track.assembly/run.py": ["atom_media.shortvideo", "atom_media.tools"],
}


def internal_imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {name.name for name in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            # `from atom_media import review` depends on atom_media.review, not on the package
            found |= {f"{node.module}.{name.name}" for name in node.names} if node.module in INTERNAL else {node.module}
    return {module for module in found if module.split(".")[0] in INTERNAL}


def current() -> dict[str, set[str]]:
    files = sorted((ROOT / "definitions").rglob("*.py"))
    found = {path.relative_to(ROOT).as_posix(): internal_imports(path) for path in files}
    return {name: modules for name, modules in found.items() if modules}


class DefinitionDependencyTests(unittest.TestCase):
    def test_no_set_depends_on_more_of_the_inside_of_atom(self) -> None:
        new = {name: sorted(modules - set(KNOWN.get(name, []))) for name, modules in current().items() if modules - set(KNOWN.get(name, []))}
        self.assertEqual({}, new, "Use atom_skill. If atom_skill lacks what you need, add it there: a set must be able to live outside this repository")

    def test_what_was_removed_is_taken_out_of_the_list(self) -> None:
        found = current()
        stale = {name: sorted(set(modules) - found.get(name, set())) for name, modules in KNOWN.items() if set(modules) - found.get(name, set())}
        self.assertEqual({}, stale, "These imports are gone: remove them from KNOWN so that they cannot come back")

    def test_the_package_of_a_skill_loads_without_the_media_code(self) -> None:
        # a Factory that has nothing to do with media must not carry it: importing what every Skill imports loads none of it
        probe = "import sys, atom_skill, atom_skill.instructions, atom_skill.media; print(sorted(name for name in sys.modules if name.split('.')[0] in ('atom_media', 'media_motion')))"
        found = subprocess.run([sys.executable, "-c", probe], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual("[]", found.stdout.strip(), found.stderr)

    def test_the_package_of_a_skill_names_no_media_code_but_the_one_forwarder(self) -> None:
        named = {path.name: internal_imports(path) for path in (ROOT / "atom_skill").glob("*.py")}
        self.assertEqual({}, {name: modules for name, modules in named.items() if modules})
        self.assertEqual(["media.py"], sorted(path.name for path in (ROOT / "atom_skill").glob("*.py") if "atom_media.skill" in path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
