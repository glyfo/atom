import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[6]))
from factory_adapters.media.atom_skill import AtomSkillError, input_path, serve
from local_skills import LocalSkillError, validate_video


def handle(request, workspace):
    try:
        report = validate_video(input_path(request, "video"))
    except LocalSkillError as error:
        raise AtomSkillError(str(error)) from error
    (workspace / "validation-report.json").write_text(json.dumps(report), encoding="utf-8")
    audio = report.get("audio") or {}
    return {"outputs": {"validation-report": "validation-report.json"}, "verdicts": {
        "decodes-completely": {"passed": report.get("full_decode") is True, "reason": f"{report.get('frames')} frames"},
        "has-audio": {"passed": bool(report.get("has_audio")) and audio.get("decoded") is True, "reason": f"codec {audio.get('codec')}"},
        "vertical-format": {"passed": (report.get("width"), report.get("height")) == (1080, 1920), "reason": f"{report.get('width')}x{report.get('height')}"},
    }}


raise SystemExit(serve(handle))
