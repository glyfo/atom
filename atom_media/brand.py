#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Create reviewable Brand Profile candidates from supplied identity materials."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
import re
import shutil
from typing import Any


class BrandFactoryError(ValueError):
    pass


HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}\b")


def _extract_palette(source_dir: Path) -> tuple[dict[str, str], list[str]]:
    colors: Counter[str] = Counter()
    sources: list[str] = []
    for path in sorted(source_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() in {".svg", ".css", ".html", ".txt", ".md"}:
            try:
                found = [color.upper() for color in HEX_COLOR.findall(path.read_text(encoding="utf-8", errors="ignore"))]
            except OSError:
                continue
            if found:
                colors.update(found)
                sources.append(path.relative_to(source_dir).as_posix())
        elif path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            try:
                from PIL import Image
                with Image.open(path) as image:
                    image.thumbnail((256, 256))
                    quantized = image.convert("RGBA").quantize(colors=32)
                    palette = quantized.getpalette()
                    for index, count in quantized.getcolors(256 * 256) or []:
                        r, g, b = palette[index * 3:index * 3 + 3]
                        colors[f"#{r:02X}{g:02X}{b:02X}"] += count
                sources.append(path.relative_to(source_dir).as_posix())
            except ImportError:
                continue
            except OSError:
                continue
    if not colors:
        raise BrandFactoryError("Add palette roles to brand-brief.json or supply SVG/CSS colors or raster artwork with Pillow installed")

    def luminance(color: str) -> float:
        values = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4 for value in values]
        return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]

    def saturation(color: str) -> float:
        values = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        return max(values) - min(values)

    ranked = colors.most_common()
    neutrals = [color for color, _ in ranked if saturation(color) < .18]
    background = neutrals[0] if neutrals else ranked[0][0]
    foreground_candidates = [color for color, _ in ranked if color != background]
    if foreground_candidates:
        background_luminance = luminance(background)
        foreground = max(foreground_candidates, key=lambda color: abs(luminance(color) - background_luminance))
    else:
        foreground = "#FFFFFF" if luminance(background) < .5 else "#111111"
    accent_candidates = [color for color, _ in ranked if color not in {background, foreground}]
    if accent_candidates:
        accent = max(accent_candidates, key=lambda color: saturation(color) * (colors[color] ** .25))
    else:
        accent = foreground
    return {"background": background, "foreground": foreground, "accent": accent}, sources


def _read_brief(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise BrandFactoryError("Brand brief must be a readable JSON file") from error
    if not isinstance(value, dict):
        raise BrandFactoryError("Brand brief must be a JSON object")
    return value


def _contrast_ratio(first: str, second: str) -> float:
    def luminance(color: str) -> float:
        channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4 for value in channels]
        return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]
    bright, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (bright + .05) / (dark + .05)


def create_candidate(source_dir: Path, brief_path: Path, output_dir: Path) -> Path:
    source_dir = source_dir.expanduser().resolve()
    brief_path = brief_path.expanduser().resolve()
    if not source_dir.is_dir():
        raise BrandFactoryError(f"Brand source directory does not exist: {source_dir}")
    output_dir = output_dir.expanduser().resolve()
    try:
        output_dir.relative_to(source_dir)
    except ValueError:
        pass
    else:
        raise BrandFactoryError("Candidate output must not be inside the source directory")
    output_dir.mkdir(parents=True, exist_ok=True)
    brief = _read_brief(brief_path)
    brand = brief.get("brand")
    palette = brief.get("palette", brief.get("colors"))
    typography = brief.get("typography")
    voice = brief.get("voice")
    imagery = brief.get("imagery", {})
    if not isinstance(brand, dict) or not isinstance(brand.get("id"), str) or not isinstance(brand.get("name"), str):
        raise BrandFactoryError("Brand brief needs brand.id and brand.name")
    palette_sources: list[str] = []
    if palette is None:
        palette, palette_sources = _extract_palette(source_dir)
    if not isinstance(palette, dict) or not all(key in palette for key in ("background", "foreground", "accent")):
        raise BrandFactoryError("Brand brief palette needs background, foreground, and accent colors, or supply artwork to extract them")
    if any(not isinstance(value, str) or re.fullmatch(r"#[0-9a-fA-F]{6}", value) is None for value in palette.values()):
        raise BrandFactoryError("Every brand palette value must be a #RRGGBB color")
    if not isinstance(typography, dict) or not isinstance(voice, dict) or not isinstance(voice.get("tone"), str):
        raise BrandFactoryError("Brand brief needs typography and voice.tone")
    assets: list[dict[str, Any]] = []
    for path in source_dir.rglob("*"):
        if path.is_symlink():
            raise BrandFactoryError(f"Brand source cannot contain symbolic links: {path.relative_to(source_dir)}")
    copied_assets = output_dir / "assets"
    if copied_assets.exists():
        shutil.rmtree(copied_assets)
    shutil.copytree(source_dir, copied_assets)
    for path in sorted(source_dir.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source_dir).as_posix()
        if relative.startswith("../"):
            raise BrandFactoryError("Brand assets must stay inside the source directory")
        asset = {"path": f"assets/{relative}", "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        license_path = path.with_suffix(path.suffix + ".license")
        if license_path.is_file():
            asset["license"] = license_path.read_text(encoding="utf-8").strip()
        assets.append(asset)
    for role, item in typography.items():
        if not isinstance(item, dict) or not item.get("file"):
            continue
        font = (source_dir / str(item["file"])).resolve()
        try:
            font.relative_to(source_dir)
        except ValueError as error:
            raise BrandFactoryError(f"Font for typography.{role} escapes the supplied source directory") from error
        if not font.is_file():
            raise BrandFactoryError(f"Font file for typography.{role} does not exist: {item['file']}")
        if not item.get("license") and not font.with_suffix(font.suffix + ".license").is_file():
            raise BrandFactoryError(f"Font license is missing for typography.{role}")
        item["file"] = f"assets/{font.relative_to(source_dir).as_posix()}"
    profile = {
        "schema": "atom.brand-profile/v1",
        "brand": {"id": brand["id"], "name": brand["name"], "version": str(brand.get("version", "1.0.0"))},
        "palette": palette,
        "typography": typography,
        "voice": voice,
        "imagery": imagery if isinstance(imagery, dict) else {},
        "assets": assets,
        "evidence": [{"path": brief_path.name, "sha256": hashlib.sha256(brief_path.read_bytes()).hexdigest()}],
        "field_evidence": {
            field: {
                "source": palette_sources if field == "palette" and palette_sources else brief_path.name,
                "sha256": hashlib.sha256(brief_path.read_bytes()).hexdigest() if field != "palette" or not palette_sources else [hashlib.sha256((source_dir / item).read_bytes()).hexdigest() for item in palette_sources],
                "method": "deterministic-artwork-sampling" if field == "palette" and palette_sources else "operator-supplied",
            }
            for field in ("palette", "typography", "voice", "imagery")
        },
        "approval": {"status": "candidate"},
    }
    contrast = _contrast_ratio(palette["foreground"], palette["background"])
    profile["validation"] = {
        "result": "passed" if contrast >= 4.5 else "needs_review",
        "checks": [{"id": "text-contrast", "passed": contrast >= 4.5, "ratio": round(contrast, 2), "minimum": 4.5}],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "brand-profile.candidate.json"
    target.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def approve_candidate(candidate_path: Path, store_dir: Path) -> Path:
    candidate_path = candidate_path.expanduser().resolve()
    try:
        profile = json.loads(candidate_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise BrandFactoryError(f"Cannot read Brand Profile candidate: {candidate_path}") from error
    if not isinstance(profile, dict) or profile.get("schema") != "atom.brand-profile/v1":
        raise BrandFactoryError("Input is not an Atom Brand Profile candidate")
    approval = profile.get("approval")
    if not isinstance(approval, dict) or approval.get("status") != "candidate":
        raise BrandFactoryError("Only a candidate Brand Profile can be approved")
    brand = profile.get("brand")
    if not isinstance(brand, dict) or not isinstance(brand.get("id"), str) or not isinstance(brand.get("version"), str):
        raise BrandFactoryError("Brand Profile candidate has no brand id or version")
    validation = profile.get("validation")
    checks = validation.get("checks", []) if isinstance(validation, dict) else []
    failed = [check.get("id", "unknown") for check in checks if isinstance(check, dict) and check.get("passed") is False]
    if failed:
        raise BrandFactoryError("Brand Profile candidate fails validation: " + ", ".join(str(item) for item in failed))
    profile["approval"] = {"status": "approved", "approved_by": "local-operator"}
    safe_id = re.sub(r"[^a-z0-9-]+", "-", brand["id"].lower()).strip("-")
    target = store_dir.expanduser().resolve() / safe_id / brand["version"] / "brand-profile.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        existing = json.loads(target.read_text(encoding="utf-8"))
        if existing != profile:
            raise BrandFactoryError(f"Approved profile version already exists and is immutable: {target}")
        return target
    source_assets = candidate_path.parent / "assets"
    if source_assets.is_dir():
        shutil.copytree(source_assets, target.parent / "assets", dirs_exist_ok=True)
    target.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target
