import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[6]))
from factory_adapters.media.atom_skill import input_path, invoke, serve


def handle(request, workspace):
    result = invoke("thumbnail-generate", "--input", str(input_path(request, "video")), "--output", str(workspace / "thumbnail.png"), "--timestamp", "1.0", cwd=workspace)
    png = (workspace / "thumbnail.png").read_bytes()
    return {"outputs": {"thumbnail": "thumbnail.png"}, "verdicts": {"still-exists": {"passed": png[:8] == b"\x89PNG\r\n\x1a\n" and result.get("bytes", 0) > 0, "reason": f"{result.get('bytes')} bytes"}}}


raise SystemExit(serve(handle))
