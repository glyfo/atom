import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from factory_adapters.media.atom_skill import serve
from factory_adapters.media.delivery import captions_verification

raise SystemExit(serve(captions_verification))
