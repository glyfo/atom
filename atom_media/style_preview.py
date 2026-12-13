#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Render CPU style boards without contacting Atom inference services."""
from __future__ import annotations

import base64
import html
import json
from pathlib import Path
from typing import Any

from atom_media.style import StyleError, available_profiles, load_style_profile


def _font_css(profile: dict[str, Any]) -> str:
    rules = []
    for item in profile["fonts"].values():
        raw = (Path(profile["profile_path"]).parent / item["file"]).read_bytes()
        weights = item["weights"]
        rules.append(f"@font-face{{font-family:'{item['family']}';src:url(data:font/ttf;base64,{base64.b64encode(raw).decode()}) format('truetype');font-weight:{min(weights)} {max(weights)};font-style:normal;font-display:block}}")
    return "".join(rules)


def _preview_html(profile: dict[str, Any], sample: dict[str, str], index: int) -> str:
    palette = profile["palette"]
    bg = palette.get("background", palette.get("paper"))
    fg = palette.get("foreground", palette.get("ink"))
    sans = profile["fonts"]["sans"]["family"]
    serif = profile["fonts"].get("serif", {}).get("family", sans)
    title_size = profile["type_scale"]["hook"]
    return f'''<!doctype html><html><head><meta charset="utf-8"><style>
{_font_css(profile)}
*{{box-sizing:border-box}}html,body{{margin:0;width:100%;height:100%;background:#20252b;font-family:'{sans}',sans-serif}}body{{display:grid;place-items:center}}.frame{{width:360px;height:640px;position:relative;overflow:hidden;background:{bg};color:{fg};padding:46px 30px 48px}}.accent{{height:4px;width:40px;background:{palette['accent']};margin:0 0 20px}}.kicker{{font:600 12px '{sans}',sans-serif;letter-spacing:1.3px;color:{palette['accent']};text-transform:uppercase}}h1{{font:700 {max(32, round(title_size*.38))}px '{sans}',sans-serif;line-height:1.02;margin:34px 0 18px}}.copy{{font:400 {max(32, round(profile['type_scale']['body']*.72))}px '{sans}',sans-serif;line-height:1.18;color:{palette.get('muted', fg)}}}.photo{{height:196px;border-radius:{profile['graphics']['panel_radius']}px;background:linear-gradient(145deg,{palette['accent']},{palette.get('secondary',palette['accent'])} 48%,{palette.get('panel',bg)});margin-top:24px;position:relative;overflow:hidden}}.photo:after{{content:'PHOTO / IMAGE AREA';position:absolute;left:14px;bottom:12px;font:600 10px '{sans}',sans-serif;letter-spacing:1px;color:{fg}}}.quote{{font:600 26px '{serif}',serif;line-height:1.16;border-left:4px solid {palette['accent']};padding-left:18px;margin-top:44px}}.chart{{height:156px;background:{palette.get('panel',bg)};border-radius:16px;margin-top:25px;padding:20px;display:flex;align-items:end;gap:10px}}.bar{{flex:1;background:{palette['accent']};border-radius:5px 5px 0 0}}.footer{{position:absolute;left:30px;right:30px;bottom:34px;border-top:1px solid {palette.get('muted',fg)};padding-top:11px;font:500 11px '{sans}',sans-serif;color:{palette.get('muted',fg)}}}.spec{{position:absolute;top:18px;right:18px;font:500 9px monospace;color:{palette.get('muted',fg)}}}
</style></head><body><main class="frame"><div class="spec">{html.escape(profile['style_id'])} · {index+1}/5</div><div class="accent"></div><div class="kicker">{html.escape(sample['kicker'])}</div><h1>{html.escape(sample['title'])}</h1><div class="copy">{html.escape(sample['copy'])}</div>{'<div class="photo"></div>' if index == 1 else ''}{'<div class="quote">“A concise source quote gives this story a human voice.”</div>' if index == 2 else ''}{'<div class="chart"><div class="bar" style="height:38%"></div><div class="bar" style="height:67%"></div><div class="bar" style="height:52%"></div><div class="bar" style="height:92%"></div></div>' if index == 3 else ''}<div class="footer">1080 × 1920 · 30 fps · safe area 90 / 140 / 240 px</div></main></body></html>'''


def render_style_preview(style_ids: list[str] | None, output_dir: Path) -> dict[str, Any]:
    ids = style_ids or available_profiles()
    if not ids:
        raise StyleError("No style profiles are installed")
    samples = [
        {"kicker": "Newsletter / opening hook", "title": "A new signal is changing the story", "copy": "One clear idea, framed for a fast mobile read."},
        {"kicker": "Scene / editorial image", "title": "Show the human context", "copy": "Photography supports the point without competing with the headline."},
        {"kicker": "Scene / source quote", "title": "Let the source speak", "copy": "The source excerpt remains separate from narration and decoration."},
        {"kicker": "Scene / data graphic", "title": "Make the change visible", "copy": "Direct labels and restrained color keep the comparison legible."},
        {"kicker": "Closing / call to action", "title": "What changes next?", "copy": "A specific closing line gives the viewer a useful next step."},
    ]
    output_dir = output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise StyleError("Style preview requires Playwright. Install it with `python3 -m pip install playwright` and `python3 -m playwright install chromium`.") from error
    manifests = []
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True, args=["--disable-gpu", "--no-sandbox"])
        except Exception as error:
            raise StyleError("Style preview requires Chromium. Run `python3 -m playwright install chromium`.") from error
        try:
            for style_id in ids:
                profile = load_style_profile(style_id)
                style_dir = output_dir / style_id
                style_dir.mkdir(parents=True, exist_ok=True)
                cards = []
                context = browser.new_context(viewport={"width": 360, "height": 640}, device_scale_factor=1)
                page = context.new_page()
                for index, sample in enumerate(samples):
                    page.set_content(_preview_html(profile, sample, index), wait_until="load")
                    page.evaluate("document.fonts.ready")
                    name = f"scene-{index+1}.png"
                    page.locator(".frame").screenshot(path=str(style_dir / name))
                    image_data = base64.b64encode((style_dir / name).read_bytes()).decode("ascii")
                    cards.append(f"<figure><img src='data:image/png;base64,{image_data}' alt='{html.escape(sample['kicker'])}'><figcaption>{html.escape(sample['kicker'])}</figcaption></figure>")
                context.close()
                metadata = {"style_id": style_id, "version": profile["version"], "sha256": profile["sha256"], "contrast_ratio": profile["contrast_ratio"], "canvas": profile["canvas"], "safe_area": profile["safe_area"], "palette": profile["palette"], "type_scale": profile["type_scale"], "font_hashes": profile["font_hashes"], "preview_width": 360, "preview_height": 640, "scene_count": len(samples)}
                (style_dir / "profile-summary.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                board = f"<!doctype html><meta charset='utf-8'><title>{style_id} style board</title><style>body{{font:16px system-ui;background:#e7e9ec;margin:24px}}h1{{font-size:24px}}section{{display:flex;gap:16px;flex-wrap:wrap}}figure{{margin:0;width:180px}}img{{width:180px;height:320px;object-fit:cover;box-shadow:0 3px 14px #0003}}figcaption{{padding:8px 0}}pre{{white-space:pre-wrap;background:white;padding:16px}}</style><h1>{style_id} · mobile style board</h1><p>Profile {profile['version']} · SHA-256 {profile['sha256']} · text contrast {profile['contrast_ratio']}:1</p><section>{''.join(cards)}</section><pre>{html.escape(json.dumps(metadata,ensure_ascii=False,indent=2))}</pre>"
                (style_dir / "index.html").write_text(board, encoding="utf-8")
                page = browser.new_page(viewport={"width": 1440, "height": 960}, device_scale_factor=1)
                page.set_content(board, wait_until="load")
                page.screenshot(path=str(style_dir / "contact-sheet.png"), full_page=True)
                page.close()
                manifests.append({"style_id": style_id, "path": str(style_dir), **metadata})
        finally:
            browser.close()
    return {"status": "succeeded", "skill": "style-preview", "output_dir": str(output_dir), "styles": manifests, "network_requests": 0, "inference_requests": 0}
