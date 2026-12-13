import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from factory_adapters.media.atom_skill import local, serve
from factory_adapters.media.dispatch import by_output
from factory_adapters.media.motion import timeline_composition
from factory_adapters.media.scenes import video_composition

raise SystemExit(serve(local(by_output({"scene-previews": video_composition, "timeline-draft": timeline_composition}))))
