import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from factory_adapters.media.atom_skill import local, serve
from factory_adapters.media.delivery import quality_evaluation
from factory_adapters.media.dispatch import by_output
from factory_adapters.media.motion import composition_evaluation

raise SystemExit(serve(local(by_output({"review-report": quality_evaluation, "sequence-preview": composition_evaluation}))))
