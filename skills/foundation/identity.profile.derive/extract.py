#!/usr/bin/env python3
"""Entrypoint of the Skill identity.profile.derive.

It follows the command protocol of the runtime core: one JSON request on standard input and one JSON result on standard
output. The work is done by brand_factory.create_candidate, and the verdicts are checks on the profile that it wrote.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from brand_factory import BrandFactoryError, create_candidate  # noqa: E402

HEX = re.compile(r"#[0-9a-fA-F]{6}")
SHA256 = re.compile(r"[0-9a-f]{64}")


def verdicts(profile: dict[str, object], source: Path) -> dict[str, dict[str, object]]:
    palette = profile.get("palette") if isinstance(profile.get("palette"), dict) else {}
    typography = profile.get("typography") if isinstance(profile.get("typography"), dict) else {}
    assets = profile.get("assets") if isinstance(profile.get("assets"), list) else []
    approval = profile.get("approval") if isinstance(profile.get("approval"), dict) else {}
    roles_ok = all(key in palette for key in ("background", "foreground", "accent")) and all(isinstance(v, str) and HEX.fullmatch(v) for v in palette.values()) and bool(typography)
    listed = {str(item.get("path")) for item in assets if isinstance(item, dict)}
    expected = {f"assets/{path.relative_to(source).as_posix()}" for path in source.rglob("*") if path.is_file()}
    hashed = expected <= listed and all(isinstance(item, dict) and SHA256.fullmatch(str(item.get("sha256", ""))) for item in assets)
    licensed = all(
        not (isinstance(role, dict) and role.get("file")) or bool(role.get("license")) or any(isinstance(a, dict) and a.get("path") == role["file"] and a.get("license") for a in assets)
        for role in typography.values()
    )
    return {
        "palette-and-type-roles-valid": {"passed": bool(roles_ok), "reason": "palette and typography roles checked"},
        "assets-hashed": {"passed": bool(hashed), "reason": f"{len(listed)} assets listed, {len(expected)} supplied"},
        "font-licenses-recorded": {"passed": bool(licensed), "reason": "every font file has a license"},
        "profile-remains-unapproved": {"passed": approval.get("status") == "candidate", "reason": f"approval status is {approval.get('status')!r}"},
    }


def main() -> int:
    request = json.load(sys.stdin)
    source = next((Path(item["path"]) for item in request["inputs"] if item["type"] == "brand-source"), None)
    if source is None:
        print("the request has no brand-source input", file=sys.stderr)
        return 2
    workspace = Path(request["workspace"]).resolve()
    try:
        candidate = create_candidate(source, source / "brand-brief.json", workspace / "candidate")
    except BrandFactoryError as error:
        print(str(error), file=sys.stderr)
        return 1
    profile = json.loads(candidate.read_text(encoding="utf-8"))
    print(json.dumps({"outputs": {"brand-profile": str(candidate.relative_to(workspace))}, "verdicts": verdicts(profile, source)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
