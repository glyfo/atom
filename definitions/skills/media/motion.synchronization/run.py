import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from factory_adapters.media.atom_skill import local, serve
from factory_adapters.media.motion import motion_skill

raise SystemExit(serve(local(motion_skill("motion.synchronization"))))
