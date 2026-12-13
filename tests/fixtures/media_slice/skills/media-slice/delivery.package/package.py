import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[6]))
from factory_adapters.media.atom_skill import AtomSkillError, input_path, serve
from media_package import MediaPackageError, package_video


def handle(request, workspace):
    out = workspace / "package"
    try:
        package_video(input_path(request, "approved-video"), input_path(request, "review-evidence"), out, human_reviewed=True, subtitles_path=input_path(request, "subtitles"))
    except MediaPackageError as error:
        raise AtomSkillError(str(error)) from error
    names = {path.name for path in out.iterdir()}
    return {"outputs": {"video-package": "package"}, "verdicts": {"package-complete": {"passed": {"video.mp4", "subtitles.srt", "manifest.json"} <= names, "reason": ", ".join(sorted(names))}}}


raise SystemExit(serve(handle))
