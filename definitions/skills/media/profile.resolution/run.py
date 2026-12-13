import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from factory_adapters.media.atom_skill import local, serve
from factory_adapters.media.profiles import profile_resolution

raise SystemExit(serve(local(profile_resolution)))
