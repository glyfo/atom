#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Compose approved newsletter storyboards into portable vertical video projects."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

PATTERNS = ("hook-story-cta", "insight-breakdown-cta")
SCHEMA = "atom.media-scene/v1"
WIDTH, HEIGHT, FPS = 1080, 1920, 30


class SceneError(ValueError):
    pass


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_asset(project_dir: Path, relative: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute():
        raise SceneError("Storyboard image paths must be relative to the project directory")
    resolved = (project_dir / candidate).resolve()
    try:
        resolved.relative_to(project_dir.resolve())
    except ValueError as error:
        raise SceneError("Storyboard image path escapes the project directory") from error
    if not resolved.is_file():
        raise SceneError(f"Storyboard image does not exist: {relative}")
    if resolved.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        raise SceneError("Storyboard images must be PNG, JPEG, or WebP")
    if resolved.stat().st_size > 16 * 1024 * 1024:
        raise SceneError("Each storyboard image must be 16 MB or smaller")
    return resolved


def _word_count(text: str) -> int:
    return len(text.split())


def _make_scenes(storyboard: dict[str, Any], pattern: str, project_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if pattern not in PATTERNS:
        raise SceneError(f"Pattern must be one of: {', '.join(PATTERNS)}")
    target = int(storyboard["target_duration_seconds"])
    content = storyboard["scenes"]
    lead_seconds, cta_seconds = 4.0, 4.0
    remaining = max(1.0, target - lead_seconds - cta_seconds)
    weights = [max(1, _word_count(item["narration"])) for item in content]
    total_weight = sum(weights)
    scenes = [{
        "id": "hook", "kind": "hook", "duration_seconds": lead_seconds,
        "headline": storyboard["hook"], "body": storyboard["title"], "image": None,
    }]
    assets: list[dict[str, Any]] = []
    total_asset_bytes = 0
    for index, (item, weight) in enumerate(zip(content, weights), 1):
        image_rel = item.get("image_path")
        image_uri = None
        if image_rel:
            image = _safe_asset(project_dir, str(image_rel))
            total_asset_bytes += image.stat().st_size
            if total_asset_bytes > 32 * 1024 * 1024:
                raise SceneError("Combined storyboard images must be 32 MB or smaller")
            digest = _digest(image)
            asset_target = project_dir / "assets" / f"{digest[:12]}{image.suffix.lower()}"
            asset_target.parent.mkdir(parents=True, exist_ok=True)
            if image.resolve() != asset_target.resolve():
                shutil.copy2(image, asset_target)
            mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}[image.suffix.lower()]
            import base64
            image_uri = f"data:{mime};base64,{base64.b64encode(asset_target.read_bytes()).decode('ascii')}"
            assets.append({"path": str(asset_target.relative_to(project_dir)), "source_path": str(image_rel), "bytes": asset_target.stat().st_size, "sha256": digest})
        scenes.append({
            "id": str(item["id"]), "kind": "content", "duration_seconds": remaining * weight / total_weight,
            "headline": item.get("on_screen_text") or item["narration"],
            "body": item.get("visual_direction", ""), "image": image_uri,
            "source_quotes": item.get("source_quotes", []), "pattern": pattern,
        })
    scenes.append({
        "id": "cta", "kind": "cta", "duration_seconds": cta_seconds,
        "headline": storyboard["closing_cta"], "body": storyboard["title"], "image": None,
    })
    return scenes, assets


def _render_html(project: dict[str, Any]) -> str:
    data = json.dumps(project, ensure_ascii=False, separators=(",", ":"))
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    template = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Atom LinkedIn scene preview</title><style>
*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;background:#10151d;color:#fff;font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
body{display:grid;place-items:center}canvas{width:min(56.25vh,100vw);height:min(100vh,177.78vw);background:#10151d}
</style></head><body><canvas id="video" width="1080" height="1920" aria-label="LinkedIn video scene preview"></canvas>
<script>window.ATOM_PROJECT=__PROJECT__;
const canvas=document.getElementById('video'),ctx=canvas.getContext('2d'),project=window.ATOM_PROJECT;
const images={};
window.atomPrepare=async()=>{await document.fonts.ready;for(const scene of project.scenes){if(scene.image&&!images[scene.id]){const image=new Image();image.src=scene.image;await image.decode();images[scene.id]=image}}};
window.atomDrawFrame=function(seconds){
 const scenes=project.scenes;let elapsed=0,index=scenes.length-1,local=0;
 for(let i=0;i<scenes.length;i++){if(seconds<elapsed+scenes[i].duration_seconds){index=i;local=seconds-elapsed;break}elapsed+=scenes[i].duration_seconds}
 const scene=scenes[index],progress=Math.max(0,Math.min(1,local/Math.max(.01,scene.duration_seconds))),fade=1-Math.pow(1-progress,3),W=canvas.width,H=canvas.height,pad=82,maxWidth=W-pad*2;
 const background=ctx.createLinearGradient(0,0,W,H);background.addColorStop(0,'#111722');background.addColorStop(1,'#202a36');ctx.fillStyle=background;ctx.fillRect(0,0,W,H);
 ctx.globalAlpha=.13;ctx.fillStyle='#54d6bd';ctx.beginPath();ctx.arc(950,260+index*42,280,0,Math.PI*2);ctx.fill();ctx.globalAlpha=1;
 if(project.pattern==='insight-breakdown-cta'&&scene.kind==='content'){ctx.fillStyle='#17222c';ctx.beginPath();ctx.roundRect(54,390,W-108,1170,28);ctx.fill();ctx.fillStyle='#54d6bd';ctx.fillRect(54,430,9,230)}
 ctx.fillStyle='#54d6bd';ctx.fillRect(pad,102,54,8);ctx.font='600 28px Inter, sans-serif';ctx.fillStyle='#b8c5d0';ctx.fillText(String(index+1).padStart(2,'0')+'   /   '+String(scenes.length).padStart(2,'0'),pad,164);
 let y=scene.kind==='hook'?500:scene.kind==='cta'?680:500;const headline=scene.headline||'';const fontSize=scene.kind==='hook'?82:scene.kind==='cta'?76:60;
 ctx.font='700 '+fontSize+'px Inter, sans-serif';ctx.fillStyle='#f5f3ee';const lines=[];
 for(const para of headline.split('\n')){let line='';for(const word of para.split(/\s+/)){const candidate=line?line+' '+word:word;if(ctx.measureText(candidate).width>maxWidth&&line){lines.push(line);line=word}else line=candidate}if(line)lines.push(line)}
 for(const line of lines.slice(0,7)){ctx.globalAlpha=Math.min(1,fade*1.4);ctx.fillText(line,pad,y,maxWidth);y+=fontSize*1.15}ctx.globalAlpha=1;
 if(scene.body&&scene.kind!=='content'){ctx.font='400 34px Inter,sans-serif';ctx.fillStyle='#aebbc6';ctx.fillText(scene.body,pad,y+34,maxWidth)}
 if(images[scene.id]){const image=images[scene.id],boxY=980,boxH=H-1300,scale=Math.min(maxWidth/image.width,boxH/image.height),width=image.width*scale,height=image.height*scale;ctx.save();ctx.globalAlpha=Math.min(1,fade*1.5);ctx.beginPath();ctx.roundRect(pad,boxY,maxWidth,boxH,22);ctx.clip();ctx.drawImage(image,pad+(maxWidth-width)/2,boxY+(boxH-height)/2,width,height);ctx.restore()}
 ctx.fillStyle='#8998a7';ctx.font='500 24px Inter,sans-serif';ctx.fillText(project.title,pad,H-110,maxWidth);ctx.fillStyle='#34414e';ctx.fillRect(pad,H-70,maxWidth,5);ctx.fillStyle='#54d6bd';ctx.fillRect(pad,H-70,maxWidth*((index+progress)/scenes.length),5);
 return {scene:scene.id,index,progress}
};
window.atomDrawFrame(0);
window.atomRenderProgress={done:false,frame:0,frames:0,scene_index:-1,scene_id:null,error:null};
window.atomStartRender=()=>{window.atomRenderTask=(async()=>{let stream=null,recorder=null;try{await window.atomPrepare();const fps=project.fps,total=Math.ceil(project.target_duration_seconds*fps);stream=canvas.captureStream(0);const track=stream.getVideoTracks()[0],mime=MediaRecorder.isTypeSupported('video/webm;codecs=vp8')?'video/webm;codecs=vp8':'video/webm';recorder=new MediaRecorder(stream,{mimeType:mime,videoBitsPerSecond:8000000});const chunks=[];recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};const stopped=new Promise((resolve,reject)=>{recorder.onstop=resolve;recorder.onerror=e=>reject(e.error||new Error('MediaRecorder failed'))});recorder.start();let lastScene=-1;for(let frame=0;frame<total;frame++){const t=frame/fps,state=window.atomDrawFrame(t);track.requestFrame();if(state.index!==lastScene){lastScene=state.index;window.atomRenderProgress.scene_index=state.index;window.atomRenderProgress.scene_id=state.scene}window.atomRenderProgress.frame=frame+1;window.atomRenderProgress.frames=total;await new Promise(resolve=>setTimeout(resolve,1000/fps))}recorder.stop();await stopped;stream.getTracks().forEach(track=>track.stop());const blob=new Blob(chunks,{type:mime}),url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='capture.webm';document.body.appendChild(link);link.click();link.remove();window.atomRenderProgress.bytes=blob.size;window.atomRenderProgress.mime=mime;window.atomRenderProgress.done=true;setTimeout(()=>URL.revokeObjectURL(url),60000)}catch(error){if(recorder&&recorder.state!=='inactive')recorder.stop();if(stream)stream.getTracks().forEach(track=>track.stop());window.atomRenderProgress.error=String(error);window.atomRenderProgress.done=true}})();return true};
</script></body></html>'''
    return template.replace("__PROJECT__", data)


def compose(storyboard: dict[str, Any], pattern: str, output_dir: Path, *, source_text: str, source_path: Path | None = None, source_url: str | None = None, generation: dict[str, Any] | None = None) -> dict[str, Any]:
    if storyboard.get("schema_version") != "atom.newsletter-storyboard/v1":
        raise SceneError("Unsupported storyboard schema")
    output_dir.mkdir(parents=True, exist_ok=True)
    source_file = output_dir / "source.md"
    if source_path and source_path.resolve() != source_file.resolve():
        source_file.write_text(source_text, encoding="utf-8")
    elif not source_file.exists():
        source_file.write_text(source_text, encoding="utf-8")
    scenes, assets = _make_scenes(storyboard, pattern, output_dir)
    project = {
        "schema_version": SCHEMA,
        "pattern": pattern,
        "canvas": {"width": WIDTH, "height": HEIGHT},
        "fps": FPS,
        "title": storyboard["title"],
        "target_duration_seconds": storyboard["target_duration_seconds"],
        "scenes": scenes,
        "assets": assets,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    storyboard_path = output_dir / "storyboard.json"
    if not storyboard_path.exists() or storyboard.get("_replace_storyboard"):
        clean = {key: value for key, value in storyboard.items() if not key.startswith("_")}
        storyboard_path.write_text(json.dumps(clean, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest_path = output_dir / "manifest.json"
    previous = {}
    if manifest_path.is_file():
        try:
            previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            previous = {}
    manifest = {
        "schema": "atom.newsletter-video/v1",
        "status": "composed",
        "pattern": pattern,
        "source": {"path": str(source_path) if source_path else str(source_file), "url": source_url, "bytes": len(source_text.encode()), "sha256": hashlib.sha256(source_text.encode()).hexdigest()},
        "generation": generation or previous.get("generation"),
        "storyboard": {"path": "storyboard.json", "sha256": _digest(storyboard_path)},
        "project": {"path": "scene.json", "duration_seconds": storyboard["target_duration_seconds"], "width": WIDTH, "height": HEIGHT, "fps": FPS},
        "assets": assets,
        "render": previous.get("render"),
    }
    staged = tempfile.mkdtemp(prefix=".atom-scene-", dir=output_dir)
    try:
        (Path(staged) / "scene.json").write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (Path(staged) / "index.html").write_text(_render_html(project), encoding="utf-8")
        (Path(staged) / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for filename in ("scene.json", "index.html", "manifest.json"):
            os.replace(Path(staged) / filename, output_dir / filename)
    finally:
        shutil.rmtree(staged, ignore_errors=True)
    return {"status": "succeeded", "skill": "scene-compose", "project_dir": str(output_dir), "pattern": pattern, "scenes": len(scenes), "duration_seconds": storyboard["target_duration_seconds"], "storyboard": str(storyboard_path), "manifest": str(manifest_path)}
