import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from factory_adapters.media.atom_skill import local, serve
from factory_adapters.media.short_video import overlay_rendering

raise SystemExit(serve(local(overlay_rendering)))
