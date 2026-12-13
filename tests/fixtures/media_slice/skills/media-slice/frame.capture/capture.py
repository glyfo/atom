import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[6]))
from factory_adapters.media.atom_skill import AtomSkillError, input_path, serve
from media_package import MediaPackageError, generate_thumbnail


def handle(request, workspace):
    try:
        result = generate_thumbnail(input_path(request, "video"), workspace / "thumbnail.png", timestamp_seconds=1.0)
    except MediaPackageError as error:
        raise AtomSkillError(str(error)) from error
    png = (workspace / "thumbnail.png").read_bytes()
    return {"outputs": {"thumbnail": "thumbnail.png"}, "verdicts": {"still-exists": {"passed": png[:8] == b"\x89PNG\r\n\x1a\n" and result.get("bytes", 0) > 0, "reason": f"{result.get('bytes')} bytes"}}}


raise SystemExit(serve(handle))
