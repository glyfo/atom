#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Compose approved newsletter storyboards into portable vertical video projects."""
from __future__ import annotations

import hashlib
import base64
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any
from atom_media.style import StyleError, load_style_profile
from atom_media.blocks import CATALOG_PATH, resolve_line_blocks, resolve_scene_blocks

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
    assets: list[dict[str, Any]] = []
    image_uris: dict[str, str] = {}
    total_asset_bytes = 0
    for item in content:
        image_rel = item.get("image_path")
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
            image_uris[str(item["id"])] = f"data:{mime};base64,{base64.b64encode(asset_target.read_bytes()).decode('ascii')}"
            assets.append({"path": str(asset_target.relative_to(project_dir)), "source_path": str(image_rel), "bytes": asset_target.stat().st_size, "sha256": digest})

    bookend_assets = storyboard.get("bookend_assets", {})
    if isinstance(bookend_assets, dict):
        for scene_id in ("hook", "cta"):
            item = bookend_assets.get(scene_id)
            image_rel = item.get("image_path") if isinstance(item, dict) else None
            if not image_rel:
                continue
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
            image_uris[scene_id] = f"data:{mime};base64,{base64.b64encode(asset_target.read_bytes()).decode('ascii')}"
            assets.append({"scene_id": scene_id, "path": str(asset_target.relative_to(project_dir)), "source_path": str(image_rel), "bytes": asset_target.stat().st_size, "sha256": digest})

    # Use approved storyboard stills for the bookends. This keeps the opening
    # and close image-led without adding untracked generation outside the Line.
    first_image_scene = next(iter(image_uris), None)
    last_image_scene = next(reversed(image_uris), None) if image_uris else None
    first_image = image_uris.get("hook") or (image_uris.get(first_image_scene) if first_image_scene else None)
    last_image = image_uris.get("cta") or (image_uris.get(last_image_scene) if last_image_scene else None)
    scenes = [{
        "id": "hook", "kind": "hook", "duration_seconds": lead_seconds,
        "headline": storyboard["hook"], "body": "", "image": first_image,
        "image_source_scene_id": "hook" if "hook" in image_uris else first_image_scene,
    }]
    scenes[0]["design_blocks"] = resolve_scene_blocks(scenes[0], "hook", has_image=bool(first_image))
    for index, (item, weight) in enumerate(zip(content, weights), 1):
        scenes.append({
            "id": str(item["id"]), "kind": "content", "duration_seconds": remaining * weight / total_weight,
            "headline": item.get("on_screen_text") or item["narration"],
            # visual_direction and image_prompt guide asset production. They
            # are not editorial copy and must never appear on the rendered frame.
            "body": str(item.get("screen_support", "")).strip(), "visual_mode": item.get("visual_mode", "typography"),
            "image_prompt": item.get("image_prompt", ""), "diagram_steps": item.get("diagram_steps", []), "image": image_uris.get(str(item["id"])),
        "layout": item.get("layout"), "asset_required": item.get("asset_required", False),
            "source_quotes": item.get("source_quotes", []), "metric": item.get("metric"), "drawn": item.get("drawn"), "pattern": pattern,
        })
        scenes[-1]["design_blocks"] = resolve_scene_blocks(scenes[-1], "content", has_image=bool(scenes[-1].get("image")))
    scenes.append({
        "id": "cta", "kind": "cta", "duration_seconds": cta_seconds,
        "headline": storyboard["closing_cta"], "body": "", "image": last_image,
        "image_source_scene_id": "cta" if "cta" in image_uris else last_image_scene,
    })
    scenes[-1]["design_blocks"] = resolve_scene_blocks(scenes[-1], "cta", has_image=bool(last_image))
    return scenes, assets


def _render_html(project: dict[str, Any], asset_root: Path | None = None) -> str:
    data = json.dumps(project, ensure_ascii=False, separators=(",", ":"))
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    template = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Atom LinkedIn scene preview</title><style>
__FONT_FACES__
*{box-sizing:border-box}html,body{margin:0;width:100%;height:100%;background:__BG__;color:#fff;font-family:'__SANS__',sans-serif}
body{display:grid;place-items:center}canvas{width:min(56.25vh,100vw);height:min(100vh,177.78vw);background:__BG__}
</style></head><body><canvas id="video" width="1080" height="1920" aria-label="LinkedIn video scene preview"></canvas>
<script>window.ATOM_PROJECT=__PROJECT__;
const canvas=document.getElementById('video'),ctx=canvas.getContext('2d'),project=window.ATOM_PROJECT;
const images={},layerImages={};
window.atomPrepare=async()=>{await document.fonts.ready;for(const scene of project.scenes){if(scene.image&&!images[scene.id]){const image=new Image();image.src=scene.image;await image.decode();images[scene.id]=image}for(const effect of scene.effects||[]){if(effect.type==='image-parallax'){layerImages[scene.id]={};for(const key of ['background','foreground']){const image=new Image();image.src=effect[key];await image.decode();layerImages[scene.id][key]=image}}}}};
const cover=(image,x,y,w,h,zoom=1,offsetX=0)=>{const scale=Math.max(w/image.width,h/image.height)*zoom,sw=w/scale,sh=h/scale,sx=(image.width-sw)/2+(image.width-sw)*offsetX,sy=(image.height-sh)/2;ctx.drawImage(image,Math.max(0,Math.min(image.width-sw,sx)),Math.max(0,Math.min(image.height-sh,sy)),sw,sh,x,y,w,h)};
const rounded=(x,y,w,h,r=20)=>{ctx.beginPath();ctx.roundRect(x,y,w,h,r);ctx.fill()};
const styleScale=project.type_scale||{},MIN_FONT_SIZE=styleScale.minimum||32,TYPE_SCALE=Object.freeze({eyebrow:styleScale.label||36,body:styleScale.body||42,label:styleScale.label||34,detail:styleScale.detail||32,caption:styleScale.caption||42,chartTitle:styleScale.title||38,chartValue:styleScale.numeric||34});
const FONT_SANS='__SANS__',FONT_MONO='__MONO__';
const fittedLabel=(value,maxWidth,size,weight=500,family=FONT_SANS)=>{let fontSize=Math.max(MIN_FONT_SIZE,size),text=String(value);ctx.font=weight+' '+fontSize+'px "'+family+'",sans-serif';while(ctx.measureText(text).width>maxWidth&&fontSize>MIN_FONT_SIZE){fontSize--;ctx.font=weight+' '+fontSize+'px "'+family+'",sans-serif'}if(ctx.measureText(text).width>maxWidth){const chars=Array.from(text);while(chars.length&&ctx.measureText(chars.join('')+'…').width>maxWidth)chars.pop();text=(chars.join('').trimEnd()||'')+'…'}return {text,font:weight+' '+fontSize+'px "'+family+'",sans-serif'}};
const fitText=(value,x,y,maxWidth,size,weight,color,align='left',family=FONT_SANS)=>{const previousAlign=ctx.textAlign,previousFill=ctx.fillStyle,layout=fittedLabel(value,maxWidth,size,weight,family);ctx.font=layout.font;ctx.fillStyle=color;ctx.textAlign=align;ctx.fillText(layout.text,x,y);ctx.textAlign=previousAlign;ctx.fillStyle=previousFill};
const textLines=(value,maxWidth,font,maxLines=3)=>{ctx.font=font;const rows=[];let line='';for(const word of String(value).split(/\s+/)){const next=line?line+' '+word:word;if(ctx.measureText(next).width>maxWidth&&line){rows.push(line);line=word}else line=next}if(line)rows.push(line);return rows.slice(0,maxLines)};
const imageFilter=style=>style==='mono'?'grayscale(1) contrast(1.08)':style==='warm'?'sepia(.28) saturate(1.2)':style==='cool'?'hue-rotate(12deg) saturate(.9)':'contrast(1.08) saturate(1.12)';
const drawPremiumLines=(value,x,y,width,size,color,maxLines=4,lineHeight=1.08)=>{const rows=textLines(value,width,'700 '+size+'px "'+FONT_SANS+'",sans-serif',maxLines);ctx.font='700 '+size+'px "'+FONT_SANS+'",sans-serif';ctx.fillStyle=color;rows.forEach((row,rowIndex)=>ctx.fillText(row,x,y+rowIndex*size*lineHeight,width));return rows.length*size*lineHeight};
const drawPremiumLayout=(scene,layout,progress,eased,theme,W,H,pad,maxWidth,filter,motion)=>{const image=images[scene.id],motionLimit=project.style_profile?.motion?.max_scale_change||.08,zoom=motion?.mode==='slow-pull'?1+motionLimit*(1-progress):1+motionLimit*progress,drift=motion?.mode==='horizontal-drift'?(progress-.5)*.16*(motion?.direction==='left'?-1:1):0,headline=scene.headline||'',quote=(scene.source_quotes||[])[0]||headline;const drawImage=(x,y,w,h)=>{if(!image)return false;ctx.save();ctx.beginPath();ctx.rect(x,y,w,h);ctx.clip();ctx.filter=filter;cover(image,x,y,w,h,zoom,drift);ctx.filter='none';ctx.restore();return true};
 if(layout==='hero-image'){if(drawImage(0,0,W,H)){const shade=ctx.createLinearGradient(0,H*.35,0,H);shade.addColorStop(0,'rgba(16,19,30,0)');shade.addColorStop(1,'rgba(16,19,30,.94)');ctx.fillStyle=shade;ctx.fillRect(0,0,W,H)}else{ctx.fillStyle=theme.panel;ctx.fillRect(0,0,W,H)}ctx.fillStyle=theme.accent;ctx.fillRect(pad,H-690,104,10);drawPremiumLines(headline,pad,H-560,maxWidth,96,theme.foreground,4);if(scene.body)fitText(scene.body,pad,H-160,maxWidth,TYPE_SCALE.body,500,theme.muted);return}
 if(layout==='split-editorial'){ctx.fillStyle=theme.panel;ctx.fillRect(0,0,W,H);const imageWidth=Math.round(W*.54);drawImage(W-imageWidth,0,imageWidth,H);const shade=ctx.createLinearGradient(W-imageWidth,0,W,0);shade.addColorStop(0,theme.panel);shade.addColorStop(1,'rgba(16,19,30,0)');ctx.fillStyle=shade;ctx.fillRect(W-imageWidth,0,imageWidth,H);ctx.fillStyle=theme.secondary||theme.accent;ctx.fillRect(pad,260,12,280);drawPremiumLines(headline,pad,650,Math.min(570,maxWidth),82,theme.foreground,5);if(scene.body)fitText(scene.body,pad,1320,Math.min(560,maxWidth),TYPE_SCALE.body,500,theme.muted);return}
 if(layout==='metric-highlight'){ctx.fillStyle=theme.background;ctx.fillRect(0,0,W,H);ctx.fillStyle=theme.panel;rounded(pad,420,maxWidth,900,32);ctx.fillStyle=theme.accent;ctx.fillRect(pad+56,500,100,10);const metric=scene.metric||{};ctx.textAlign='center';ctx.fillStyle=theme.foreground;ctx.font='700 '+(project.type_scale?.numeric||168)+'px "'+FONT_MONO+'",sans-serif';fitText(metric.value||'—',W/2,900,maxWidth-120,project.type_scale?.numeric||168,700,theme.foreground,'center',FONT_MONO);ctx.font='600 '+TYPE_SCALE.title+'px "'+FONT_SANS+'",sans-serif';fitText(metric.label||headline,W/2,1080,maxWidth-120,TYPE_SCALE.title,600,theme.foreground,'center');ctx.textAlign='left';fitText(metric.source_quote||'SOURCE',pad+56,1260,maxWidth-112,TYPE_SCALE.detail,600,theme.muted);return}
 if(layout==='process-flow'){ctx.fillStyle=theme.background;ctx.fillRect(0,0,W,H);drawPremiumLines(headline,pad,320,maxWidth,70,theme.foreground,3);const steps=Array.isArray(scene.diagram_steps)?scene.diagram_steps:[],nodeW=maxWidth,stepH=170,startY=680;if(steps.length<2||steps.length>5){fitText('Diagram needs 2–5 defined steps',pad,startY,maxWidth,TYPE_SCALE.body,600,theme.muted);return}steps.forEach((step,i)=>{const shown=Math.max(0,Math.min(1,(progress*steps.length-i)*1.7));const y=startY+i*(stepH+54);ctx.globalAlpha=.2+.8*shown;ctx.fillStyle=i===steps.length-1?(theme.highlight||theme.accent):theme.panel;rounded(pad,y,nodeW,stepH,22);ctx.fillStyle=i===steps.length-1?theme.background:theme.foreground;fitText(step,pad+42,y+103,nodeW-84,TYPE_SCALE.body,700,ctx.fillStyle);if(i<steps.length-1){ctx.strokeStyle=theme.secondary||theme.accent;ctx.lineWidth=6;ctx.beginPath();ctx.moveTo(W/2,y+stepH+12);ctx.lineTo(W/2,y+stepH+42);ctx.stroke()}});ctx.globalAlpha=1;return}
 if(layout==='evidence-card'){drawImage(0,0,W,H);ctx.fillStyle='rgba(16,19,30,.84)';ctx.fillRect(0,0,W,H);ctx.fillStyle=theme.accent;ctx.fillRect(pad,300,12,630);ctx.font='600 46px "'+FONT_SANS+'",sans-serif';ctx.fillStyle=theme.foreground;const rows=textLines(quote,maxWidth-100,ctx.font,7);rows.forEach((row,i)=>ctx.fillText(row,pad+56,410+i*62,maxWidth-100));fitText('SOURCE',pad+56,1100,maxWidth-100,TYPE_SCALE.detail,700,theme.accent);drawPremiumLines(headline,pad,1420,maxWidth,62,theme.foreground,3);return}
 if(layout==='closing-frame'){ctx.fillStyle=theme.panel;ctx.fillRect(0,0,W,H);drawImage(0,0,W,H*.48);ctx.fillStyle='rgba(16,19,30,.42)';ctx.fillRect(0,0,W,H*.48);ctx.fillStyle=theme.highlight||theme.accent;ctx.fillRect(pad,H*.58,120,10);drawPremiumLines(headline,pad,H*.67,maxWidth,74,theme.foreground,4);if(scene.body)fitText(scene.body,pad,H-180,maxWidth,TYPE_SCALE.body,500,theme.muted);return}
 ctx.fillStyle=theme.panel;ctx.fillRect(0,0,W,H);drawPremiumLines(headline,pad,720,maxWidth,74,theme.foreground,4);
};
window.atomDrawFrame=function(seconds){
 const scenes=project.scenes;let elapsed=0,index=scenes.length-1,local=0;
 for(let i=0;i<scenes.length;i++){if(seconds<elapsed+scenes[i].duration_seconds){index=i;local=seconds-elapsed;break}elapsed+=scenes[i].duration_seconds}
 const scene=scenes[index],progress=Math.max(0,Math.min(1,local/Math.max(.01,scene.duration_seconds))),effects=scene.effects||[],theme={background:'#111722',panel:'#202a36',foreground:'#f5f3ee',accent:'#54d6bd',muted:'#b8c5d0',...(project.theme||{})},pace=effects.find(e=>e.type==='editorial-pacing')?.tempo||'balanced',duration=pace==='energetic' ? 0.45 : pace==='calm' ? 1.1 : 0.7,enter=Math.min(1,local/duration),eased=effects.length?1-Math.pow(1-enter,3):1-Math.pow(1-progress,3),W=canvas.width,H=canvas.height,pad=project.safe_area?.left||82,maxWidth=W-pad-(project.safe_area?.right||pad);
 const background=ctx.createLinearGradient(0,0,W,H);background.addColorStop(0,theme.background);background.addColorStop(1,theme.panel);ctx.fillStyle=background;ctx.fillRect(0,0,W,H);
 const layout=scene.layout;if(layout){const motion=effects.find(effect=>effect.type==='image-motion'),treatment=effects.find(effect=>effect.type==='image-treatment'),filter=treatment?imageFilter(treatment.style):'contrast(1.08) saturate(1.12)';drawPremiumLayout(scene,layout,progress,eased,theme,W,H,pad,maxWidth,filter,motion);ctx.fillStyle=theme.muted;ctx.fillRect(pad,H-70,maxWidth,5);ctx.fillStyle=theme.accent;ctx.fillRect(pad,H-70,maxWidth*((index+progress)/scenes.length),5);return {scene:scene.id,index,progress}}
 ctx.globalAlpha=.13;ctx.fillStyle=theme.accent;ctx.beginPath();ctx.arc(950,260+index*42,280,0,Math.PI*2);ctx.fill();ctx.globalAlpha=1;
 if(project.pattern==='insight-breakdown-cta'&&scene.kind==='content'){ctx.fillStyle=theme.panel;ctx.beginPath();ctx.roundRect(54,390,W-108,1170,28);ctx.fill();ctx.fillStyle=theme.accent;ctx.fillRect(54,430,9,230)}
 ctx.fillStyle=theme.accent;ctx.fillRect(pad,102,54,8);ctx.font='600 '+TYPE_SCALE.detail+'px Inter, sans-serif';ctx.fillStyle=theme.muted;ctx.fillText(String(index+1).padStart(2,'0')+'   /   '+String(scenes.length).padStart(2,'0'),pad,164);
 const section=effects.find(e=>e.type==='section-label');if(section)fitText(section.text.toUpperCase(),pad,310,maxWidth,TYPE_SCALE.eyebrow,700,theme.accent);
 let y=scene.kind==='hook'?500:scene.kind==='cta'?680:500;const headline=scene.headline||'';const fontSize=scene.kind==='hook'?(project.type_scale?.hook||96):(project.type_scale?.title||72);
 const type=effects.find(e=>e.type==='kinetic-type'),entrance=type?.entrance||'fade',emphasis=type?.emphasis||'none',offset=entrance==='rise' ? (1-eased)*42 : 0,scale=entrance==='pop' ? 0.88+0.12*eased : 1;ctx.font='700 '+fontSize+'px Inter, sans-serif';ctx.fillStyle=theme.foreground;const lines=[];
 for(const para of headline.split('\n')){let line='';for(const word of para.split(/\s+/)){const candidate=line?line+' '+word:word;if(ctx.measureText(candidate).width>maxWidth&&line){lines.push(line);line=word}else line=candidate}if(line)lines.push(line)}
 const titleAlpha=type?(type.entrance==='fade'?eased:1):Math.min(1,eased*1.4);ctx.save();ctx.globalAlpha=titleAlpha;ctx.translate(pad,y+offset);ctx.scale(scale,scale);let lineY=0;for(const line of lines.slice(0,7)){const width=Math.min(maxWidth,ctx.measureText(line).width);if(emphasis==='highlight'){ctx.globalAlpha=titleAlpha*.22;ctx.fillStyle=theme.accent;ctx.fillRect(0,lineY-fontSize*.78,width+18,fontSize*.92);ctx.globalAlpha=titleAlpha;ctx.fillStyle=theme.foreground}ctx.fillText(line,0,lineY,maxWidth);if(emphasis==='underline'){ctx.fillStyle=theme.accent;ctx.fillRect(0,lineY+8,Math.min(width,Math.max(28,width*eased)),5);ctx.fillStyle=theme.foreground}lineY+=fontSize*1.15;y+=fontSize*1.15}ctx.restore();ctx.globalAlpha=1;
 if(scene.body&&scene.kind!=='content'){ctx.font='400 '+TYPE_SCALE.body+'px Inter,sans-serif';ctx.fillStyle=theme.muted;ctx.fillText(scene.body,pad,y+34,maxWidth)}
 const boxY=Math.max(760,Math.min(900,y+110)),hasCaptions=effects.some(effect=>effect.type==='kinetic-captions'),hasLowerThird=effects.some(effect=>effect.type==='lower-third'),safeBottom=project.safe_area?.bottom||160,captionY=H-safeBottom-96,lowerY=captionY-(hasCaptions?96:0)-82,availableBottom=Math.min(H-safeBottom-80,hasCaptions?captionY-20:H-safeBottom-80,hasLowerThird?lowerY-24:H-safeBottom-80),boxH=Math.max(300,Math.min(H-1160,availableBottom-boxY)),layers=layerImages[scene.id],parallax=effects.find(e=>e.type==='image-parallax'),motion=effects.find(e=>e.type==='image-motion'),treatment=effects.find(e=>e.type==='image-treatment'),filter=treatment?imageFilter(treatment.style):'none',motionLimit=project.style_profile?.motion?.max_scale_change||.05,motionMode=motion?.mode||project.style_profile?.motion?.default_image_motion||'static',motionDirection=motion?.direction||'right',zoom=motionMode==='slow-push'?1+motionLimit*progress:motionMode==='slow-pull'?1+motionLimit*(1-progress):1,drift=motionMode==='horizontal-drift'?(progress-.5)*.18*(motionDirection==='left'?-1:1):0;if(layers&&parallax){const parallaxZoom=1+Math.min(motionLimit,parallax.intensity),parallaxDrift=(progress-.5)*Math.min(.18,parallax.intensity*2)*(parallax.direction==='left'?-1:1);ctx.save();ctx.globalAlpha=Math.min(1,eased*1.5);ctx.beginPath();ctx.roundRect(pad,boxY,maxWidth,boxH,22);ctx.clip();ctx.filter=filter;cover(layers.background,pad,boxY,maxWidth,boxH,parallaxZoom,parallaxDrift);cover(layers.foreground,pad,boxY,maxWidth,boxH,parallaxZoom,parallaxDrift*1.25);ctx.filter='none';ctx.restore()}else if(images[scene.id]){const image=images[scene.id];ctx.save();ctx.globalAlpha=Math.min(1,eased*1.5);ctx.beginPath();ctx.roundRect(pad,boxY,maxWidth,boxH,22);ctx.clip();ctx.filter=filter;cover(image,pad,boxY,maxWidth,boxH,zoom,drift);ctx.filter='none';ctx.restore()}
 const visualMode=scene.visual_mode||'typography',hasImage=Boolean(images[scene.id]||layers),hasGraphic=effects.some(effect=>['stat-callout','number-counter','bar-chart','line-chart','flow-diagram','quote-card'].includes(effect.type));if(!hasImage&&!hasGraphic){ctx.save();ctx.globalAlpha=eased;ctx.fillStyle=theme.panel;rounded(pad,boxY,maxWidth,boxH,24);if(visualMode==='data_graphic'&&scene.metric){ctx.fillStyle=theme.accent;ctx.font='700 '+(project.type_scale?.numeric||72)+'px "'+FONT_MONO+'",sans-serif';ctx.textAlign='center';ctx.fillText(scene.metric.value,W/2,boxY+boxH*.48,maxWidth-80);ctx.font='600 '+TYPE_SCALE.body+'px Inter,sans-serif';ctx.fillStyle=theme.foreground;ctx.fillText(scene.metric.label,W/2,boxY+boxH*.62,maxWidth-80);ctx.font='400 '+TYPE_SCALE.detail+'px "'+FONT_MONO+'",sans-serif';ctx.fillStyle=theme.muted;ctx.fillText('SOURCE-BACKED FIGURE',W/2,boxY+boxH*.74,maxWidth-80);ctx.textAlign='left'}else if(visualMode==='diagram'&&Array.isArray(scene.diagram_steps)&&scene.diagram_steps.length){const steps=scene.diagram_steps,rows=steps.length,nodeH=Math.min(112,(boxH-48-(rows-1)*18)/rows),startY=boxY+(boxH-(rows*nodeH+(rows-1)*18))/2;steps.forEach((step,i)=>{const nodeY=startY+i*(nodeH+18),nodeX=pad+52,nodeW=maxWidth-104;ctx.fillStyle=i===rows-1?theme.accent:theme.background;rounded(nodeX,nodeY,nodeW,nodeH,16);ctx.fillStyle=i===rows-1?theme.background:theme.foreground;const lines=textLines(step,nodeW-48,'600 '+TYPE_SCALE.label+'px Inter,sans-serif',2);ctx.font='600 '+TYPE_SCALE.label+'px Inter,sans-serif';ctx.textAlign='center';lines.forEach((line,lineIndex)=>ctx.fillText(line,W/2,nodeY+nodeH/2+(lineIndex-(lines.length-1)/2)*38+12,nodeW-48));if(i<rows-1){ctx.strokeStyle=theme.accent;ctx.lineWidth=4;ctx.beginPath();ctx.moveTo(W/2,nodeY+nodeH);ctx.lineTo(W/2,nodeY+nodeH+14);ctx.stroke()}});ctx.textAlign='left'}else{const quote=(scene.source_quotes||[])[0]||scene.headline||'';const lines=textLines(quote,maxWidth-100,'600 '+TYPE_SCALE.body+'px Inter,sans-serif',5),lineHeight=TYPE_SCALE.body*1.3,startY=boxY+(boxH-lines.length*lineHeight)/2;ctx.fillStyle=theme.accent;ctx.fillRect(pad+48,boxY+72,8,boxH-144);ctx.fillStyle=theme.foreground;ctx.font='600 '+TYPE_SCALE.body+'px Inter,sans-serif';lines.forEach((line,i)=>ctx.fillText(line,pad+88,startY+i*lineHeight,maxWidth-160))}ctx.restore()}
 const callout=effects.find(e=>e.type==='stat-callout');if(callout){const hasImage=Boolean(images[scene.id]||layers),callY=hasImage?boxY+boxH-44:Math.max(y+100,1080);ctx.save();if(hasImage){ctx.fillStyle=theme.panel;rounded(pad+24,boxY+boxH-230,maxWidth-48,198,18)}ctx.globalAlpha=eased;ctx.fillStyle=theme.accent;ctx.font='700 '+(project.type_scale?.numeric||72)+'px "'+FONT_MONO+'",sans-serif';ctx.fillText(callout.value,hasImage?pad+48:pad,hasImage?callY-82:callY,maxWidth-96);fitText(callout.label,hasImage?pad+48:pad,hasImage?callY-42:callY+54,maxWidth-96,TYPE_SCALE.label,600,theme.foreground);if(callout.source)fitText(callout.source,hasImage?pad+48:pad,hasImage?callY-12:callY+88,maxWidth-96,TYPE_SCALE.detail,400,theme.muted,'left',FONT_MONO);ctx.restore()}
 const quote=effects.find(e=>e.type==='quote-card');if(quote){const rows=textLines(quote.quote,maxWidth-112,'600 40px Inter,sans-serif',8),quotePanelH=Math.min(boxH,Math.max(420,260+rows.length*56)),quoteY=boxY+(boxH-quotePanelH)/2,quoteSize=Math.max(TYPE_SCALE.body,Math.min(40,(quotePanelH-230)/Math.max(1,rows.length)/1.24)),quoteLine=quoteSize*1.24;ctx.save();ctx.globalAlpha=.94;ctx.fillStyle=theme.panel;rounded(pad,quoteY,maxWidth,quotePanelH,24);ctx.globalAlpha=1;ctx.fillStyle=theme.accent;ctx.font='700 92px Georgia,serif';ctx.fillText('“',pad+42,quoteY+112);ctx.font='600 '+quoteSize+'px Inter,sans-serif';ctx.fillStyle=theme.foreground;rows.forEach((line,i)=>ctx.fillText(line,pad+52,quoteY+178+i*quoteLine,maxWidth-104));if(quote.attribution)fitText(quote.attribution.toUpperCase(),pad+52,quoteY+quotePanelH-54,maxWidth-104,TYPE_SCALE.detail,700,theme.accent,'left',FONT_MONO);ctx.restore()}
 const counter=effects.find(e=>e.type==='number-counter');if(counter){const fraction=Math.min(1,local/counter.duration_seconds),count=counter.value*(1-Math.pow(1-fraction,3)),formatted=count.toLocaleString('en-US',{minimumFractionDigits:counter.decimals,maximumFractionDigits:counter.decimals}),counterY=boxY+(boxH-360)/2;ctx.save();ctx.fillStyle=theme.panel;rounded(pad+90,counterY,maxWidth-180,360,24);ctx.fillStyle=theme.accent;ctx.fillRect(pad+124,counterY+40,8,260);ctx.textAlign='center';ctx.fillStyle=theme.foreground;ctx.font='700 '+(project.type_scale?.numeric||72)+'px "'+FONT_MONO+'",sans-serif';ctx.fillText(counter.prefix+formatted+counter.suffix,W/2,counterY+192,maxWidth-250);ctx.fillStyle=theme.muted;ctx.font='600 32px Inter,sans-serif';ctx.fillText(counter.label,W/2,counterY+280,maxWidth-250);ctx.textAlign='left';ctx.restore()}
 const bars=effects.find(e=>e.type==='bar-chart');if(bars){const panelH=Math.min(boxH,210+bars.items.length*120),panelY=boxY+(boxH-panelH)/2;ctx.save();ctx.fillStyle=theme.panel;rounded(pad,panelY,maxWidth,panelH,24);ctx.fillStyle=theme.foreground;ctx.font='700 '+TYPE_SCALE.chartTitle+'px Inter,sans-serif';ctx.fillText(bars.title,pad+36,panelY+68,maxWidth-72);const maxValue=Math.max(1,...bars.items.map(item=>item.value)),rowHeight=(panelH-120)/bars.items.length,labelWidth=210,valueWidth=92,barX=pad+36+labelWidth+18,barRight=pad+maxWidth-36-valueWidth-16,barMax=Math.max(40,barRight-barX);bars.items.forEach((item,i)=>{const rowY=panelY+96+i*rowHeight,barWidth=Math.max(0,barMax*Math.max(0,item.value)/maxValue*Math.min(1,eased));fitText(item.label,pad+36,rowY+28,labelWidth,TYPE_SCALE.label,500,theme.muted);ctx.fillStyle=theme.background;rounded(barX,rowY+5,barMax,24,12);ctx.fillStyle=theme.accent;if(barWidth>0)rounded(barX,rowY+5,Math.min(barMax,barWidth),24,12);fitText(String(item.value),pad+maxWidth-36,rowY+28,valueWidth,TYPE_SCALE.chartValue,600,theme.foreground,'right',FONT_MONO)});ctx.restore()}
 const chart=effects.find(e=>e.type==='line-chart');if(chart){const panelH=Math.min(boxH,600),panelY=boxY+(boxH-panelH)/2;ctx.save();ctx.fillStyle=theme.panel;rounded(pad,panelY,maxWidth,panelH,24);ctx.fillStyle=theme.foreground;ctx.font='700 '+TYPE_SCALE.chartTitle+'px Inter,sans-serif';ctx.fillText(chart.title,pad+36,panelY+68,maxWidth-72);const points=chart.points,values=points.map(point=>point.value),low=Math.min(0,...values),high=Math.max(1,...values),plot={x:pad+86,y:panelY+138,w:maxWidth-140,h:panelH-225};ctx.strokeStyle=theme.muted;ctx.lineWidth=2;for(let i=0;i<4;i++){const gy=plot.y+i*plot.h/3;ctx.beginPath();ctx.moveTo(plot.x,gy);ctx.lineTo(plot.x+plot.w,gy);ctx.stroke()}const coords=points.map((point,i)=>({x:plot.x+i*plot.w/(points.length-1),y:plot.y+plot.h-(point.value-low)/Math.max(1e-9,high-low)*plot.h})),segment=progress*(points.length-1),whole=Math.min(points.length-2,Math.floor(segment)),fraction=progress>=1?1:segment-whole;ctx.strokeStyle=theme.accent;ctx.lineWidth=7;ctx.lineCap='round';ctx.lineJoin='round';ctx.beginPath();ctx.moveTo(coords[0].x,coords[0].y);for(let i=1;i<=whole;i++)ctx.lineTo(coords[i].x,coords[i].y);if(progress<1){const next=coords[whole+1];ctx.lineTo(coords[whole].x+(next.x-coords[whole].x)*fraction,coords[whole].y+(next.y-coords[whole].y)*fraction)}else for(let i=whole+1;i<coords.length;i++)ctx.lineTo(coords[i].x,coords[i].y);ctx.stroke();coords.forEach((point,i)=>{ctx.fillStyle=(i<whole||progress>=1)?theme.accent:theme.muted;ctx.beginPath();ctx.arc(point.x,point.y,8,0,Math.PI*2);ctx.fill();fitText(points[i].label,point.x,plot.y+plot.h+42,Math.min(112,plot.w/(points.length-1)-8),TYPE_SCALE.detail,500,theme.muted,'center',FONT_MONO)});ctx.restore()}
 const flow=effects.find(e=>e.type==='flow-diagram');if(flow){const panelH=540,panelY=boxY+(boxH-panelH)/2;ctx.save();ctx.fillStyle=theme.panel;rounded(pad,panelY,maxWidth,panelH,24);const gap=20,nodeWidth=(maxWidth-72-gap*(flow.steps.length-1))/flow.steps.length,nodeHeight=270,nodeY=panelY+(panelH-nodeHeight)/2;flow.steps.forEach((step,i)=>{const x=pad+36+i*(nodeWidth+gap),shown=Math.min(1,Math.max(0,(progress*flow.steps.length-i)*1.4));if(i<flow.steps.length-1){ctx.strokeStyle=theme.muted;ctx.lineWidth=5;ctx.beginPath();ctx.moveTo(x+nodeWidth+5,nodeY+nodeHeight/2);ctx.lineTo(x+nodeWidth+gap-5,nodeY+nodeHeight/2);ctx.stroke();ctx.fillStyle=theme.accent;ctx.beginPath();ctx.moveTo(x+nodeWidth+gap-5,nodeY+nodeHeight/2);ctx.lineTo(x+nodeWidth+gap-17,nodeY+nodeHeight/2-9);ctx.lineTo(x+nodeWidth+gap-17,nodeY+nodeHeight/2+9);ctx.fill()}ctx.globalAlpha=.25+.75*shown;ctx.fillStyle=theme.background;rounded(x,nodeY,nodeWidth,nodeHeight,20);fitText(String(i+1).padStart(2,'0'),x+18,nodeY+48,nodeWidth-36,TYPE_SCALE.detail,700,theme.accent,'left',FONT_MONO);const rows=textLines(step,nodeWidth-32,'600 '+TYPE_SCALE.label+'px Inter,sans-serif',3);ctx.fillStyle=theme.foreground;ctx.font='600 '+TYPE_SCALE.label+'px Inter,sans-serif';rows.forEach((line,row)=>ctx.fillText(line,x+16,nodeY+132+row*40,nodeWidth-32))});ctx.globalAlpha=1;ctx.restore()}
 const lower=effects.find(e=>e.type==='lower-third');if(lower){ctx.save();ctx.fillStyle=theme.panel;rounded(pad,lowerY,maxWidth,82,12);ctx.fillStyle=theme.accent;ctx.fillRect(pad,lowerY,8,82);fitText(lower.label.toUpperCase(),pad+26,lowerY+32,Math.min(500,maxWidth-52),TYPE_SCALE.label,700,theme.foreground);fitText(lower.detail||lower.source||'',pad+26,lowerY+64,maxWidth-52,TYPE_SCALE.detail,500,theme.muted);ctx.restore()}
 const captionEffect=effects.find(e=>e.type==='kinetic-captions'),activeCaption=captionEffect?.cues.find(cue=>local>=cue.start_seconds&&local<cue.end_seconds);if(activeCaption){ctx.save();ctx.fillStyle=theme.panel;rounded(pad,captionY,maxWidth,96,12);const rows=textLines(activeCaption.text,maxWidth-64,'600 '+TYPE_SCALE.caption+'px Inter,sans-serif',2);ctx.fillStyle=theme.foreground;ctx.font='600 '+TYPE_SCALE.caption+'px Inter,sans-serif';ctx.textAlign='center';rows.forEach((line,i)=>ctx.fillText(line,W/2,captionY+40+i*36,maxWidth-64));ctx.textAlign='left';ctx.restore()}
 fitText(project.title,pad,H-110,maxWidth,TYPE_SCALE.detail,500,theme.muted);ctx.fillStyle=theme.muted;ctx.fillRect(pad,H-70,maxWidth,5);ctx.fillStyle=theme.accent;ctx.fillRect(pad,H-70,maxWidth*((index+progress)/scenes.length),5);
 return {scene:scene.id,index,progress}
};
window.atomDrawFrame(0);
window.atomRenderProgress={done:false,frame:0,frames:0,scene_index:-1,scene_id:null,scene_marks:[],error:null};
window.atomStartRender=()=>{window.atomRenderTask=(async()=>{let stream=null,recorder=null;try{await window.atomPrepare();const fps=project.fps,total=Math.ceil(project.target_duration_seconds*fps),renderStart=performance.now();stream=canvas.captureStream(0);const track=stream.getVideoTracks()[0],mime=MediaRecorder.isTypeSupported('video/webm;codecs=vp8')?'video/webm;codecs=vp8':'video/webm';recorder=new MediaRecorder(stream,{mimeType:mime,videoBitsPerSecond:8000000});const chunks=[];recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};const stopped=new Promise((resolve,reject)=>{recorder.onstop=resolve;recorder.onerror=e=>reject(e.error||new Error('MediaRecorder failed'))});recorder.start();let lastScene=-1;for(let frame=0;frame<total;frame++){const t=frame/fps,state=window.atomDrawFrame(t);track.requestFrame();if(state.index!==lastScene){lastScene=state.index;window.atomRenderProgress.scene_index=state.index;window.atomRenderProgress.scene_id=state.scene;window.atomRenderProgress.scene_marks.push({scene_id:state.scene,index:state.index,frame,elapsed_seconds:(performance.now()-renderStart)/1000})}window.atomRenderProgress.frame=frame+1;window.atomRenderProgress.frames=total;const waitUntil=renderStart+(frame+1)*1000/fps,wait=Math.max(0,waitUntil-performance.now());await new Promise(resolve=>setTimeout(resolve,wait))}recorder.stop();await stopped;stream.getTracks().forEach(track=>track.stop());const blob=new Blob(chunks,{type:mime}),url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='capture.webm';document.body.appendChild(link);link.click();link.remove();window.atomRenderProgress.bytes=blob.size;window.atomRenderProgress.mime=mime;window.atomRenderProgress.done=true;setTimeout(()=>URL.revokeObjectURL(url),60000)}catch(error){if(recorder&&recorder.state!=='inactive')recorder.stop();if(stream)stream.getTracks().forEach(track=>track.stop());window.atomRenderProgress.error=String(error);window.atomRenderProgress.done=true}})();return true};
</script></body></html>'''
    profile = project.get("style_profile") or {}
    fonts = profile.get("fonts", {})
    font_css = []
    profile_path = Path(profile.get("profile_path", ""))
    if asset_root is not None and not profile_path.is_absolute():
        profile_path = (asset_root / profile_path).resolve()
    for font in fonts.values():
        try:
            raw = (profile_path.parent / font["file"]).read_bytes()
            font_css.append(f"@font-face{{font-family:'{font['family']}';src:url(data:font/ttf;base64,{base64.b64encode(raw).decode('ascii')}) format('truetype');font-weight:{min(font['weights'])} {max(font['weights'])};font-display:block}}")
        except (KeyError, OSError, TypeError):
            continue
    sans = fonts.get("sans", {}).get("family", "Inter")
    serif = fonts.get("serif", {}).get("family", "Georgia")
    mono = fonts.get("mono", {}).get("family", sans)
    palette = project.get("theme", {})
    background = palette.get("background", "#101820")
    return template.replace("__PROJECT__", data).replace("__FONT_FACES__", "".join(font_css)).replace("__SANS__", sans).replace("__MONO__", mono).replace("__BG__", background).replace("Inter", sans).replace("Georgia", serif)


def compose(storyboard: dict[str, Any], pattern: str, output_dir: Path, *, source_text: str, source_path: Path | None = None, source_url: str | None = None, generation: dict[str, Any] | None = None, style_id: str = "cinematic-editorial") -> dict[str, Any]:
    if storyboard.get("schema_version") != "atom.newsletter-storyboard/v1":
        raise SceneError("Unsupported storyboard schema")
    try:
        style_profile = load_style_profile(style_id)
    except StyleError as error:
        raise SceneError(str(error)) from error
    output_dir.mkdir(parents=True, exist_ok=True)
    catalog_target = output_dir / "media-blocks" / "catalog.json"
    catalog_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(CATALOG_PATH, catalog_target)
    profile_source = Path(style_profile["profile_path"])
    project_profile_dir = output_dir / "style-profile"
    project_fonts_dir = project_profile_dir / "fonts"
    project_fonts_dir.mkdir(parents=True, exist_ok=True)
    profile_filename = f"{style_profile['style_id']}.json"
    project_profile_path = project_profile_dir / profile_filename
    if profile_source.resolve() != project_profile_path.resolve():
        shutil.copy2(profile_source, project_profile_path)
    for font in style_profile["fonts"].values():
        if not font.get("file"):
            continue
        source_font = profile_source.parent / font["file"]
        target_font = project_profile_dir / font["file"]
        target_font.parent.mkdir(parents=True, exist_ok=True)
        if source_font.resolve() != target_font.resolve():
            shutil.copy2(source_font, target_font)
    source_file = output_dir / "source.md"
    if source_path and source_path.resolve() != source_file.resolve():
        source_file.write_text(source_text, encoding="utf-8")
    elif not source_file.exists():
        source_file.write_text(source_text, encoding="utf-8")
    scenes, assets = _make_scenes(storyboard, pattern, output_dir)
    policy = style_profile.get("quality_policy", {})
    if policy.get("required_hook_layout") == "hero-image" and policy.get("required_closing_layout") == "closing-frame":
        scenes[0]["layout"] = "hero-image"
        scenes[-1]["layout"] = "closing-frame"
        image_scenes = [scene for scene in scenes if scene.get("kind") == "content" and scene.get("image")]
        bookend_assets = storyboard.get("bookend_assets", {})
        if image_scenes and not (isinstance(bookend_assets, dict) and bookend_assets.get("hook", {}).get("image_path")):
            scenes[0]["image"] = image_scenes[0]["image"]
        if image_scenes and not (isinstance(bookend_assets, dict) and bookend_assets.get("cta", {}).get("image_path")):
            scenes[-1]["image"] = image_scenes[-1]["image"]
    palette = style_profile["palette"]
    theme = {"background": palette.get("background", palette.get("paper")), "panel": palette.get("panel", palette.get("background", palette.get("paper"))), "foreground": palette.get("foreground", palette.get("ink")), "muted": palette.get("muted"), "accent": palette.get("accent"), "secondary": palette.get("secondary", palette.get("accent")), "highlight": palette.get("highlight", palette.get("accent"))}
    project = {
        "schema_version": SCHEMA,
        "pattern": pattern,
        "canvas": {"width": style_profile["canvas"]["width"], "height": style_profile["canvas"]["height"]},
        "fps": style_profile["canvas"]["fps"],
        "title": storyboard["title"],
        "design_blocks": resolve_line_blocks(),
        "theme": theme,
        "type_scale": style_profile["type_scale"],
        "safe_area": style_profile["safe_area"],
        "style_profile": {**{key: style_profile[key] for key in ("style_id", "version", "sha256", "font_hashes", "canvas", "safe_area", "palette", "fonts", "type_scale", "screen_text", "imagery", "graphics", "editorial_system", "layout", "call_to_action", "motion", "transitions", "captions", "narration", "quality_policy", "quality_profile", "brand_profile", "composition_profile", "format_profile") if key in style_profile}, "profile_path": str(project_profile_path.relative_to(output_dir))},
        "target_duration_seconds": storyboard["target_duration_seconds"],
        "scenes": scenes,
        "assets": assets,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    storyboard_path = output_dir / "storyboard.json"
    if not storyboard_path.exists() or storyboard.get("_replace_storyboard"):
        clean = {key: value for key, value in storyboard.items() if not key.startswith("_")}
        clean.setdefault("visual_style", style_profile["style_id"])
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
        "style": {"id": style_profile["style_id"], "version": style_profile["version"], "sha256": style_profile["sha256"], "font_hashes": style_profile["font_hashes"], "profile_path": str(project_profile_path.relative_to(output_dir))},
        "brand_profile": style_profile.get("brand_profile"),
        "composition_profile": style_profile.get("composition_profile"),
        "format_profile": style_profile.get("format_profile"),
        "quality_profile": style_profile.get("quality_profile"),
        "design_blocks": {"catalog": "media-blocks/catalog.json", "preset": "linkedin-editorial-premium", "version": "1.0.0"},
        "source": {"path": str(source_path) if source_path else str(source_file), "url": source_url, "bytes": len(source_text.encode()), "sha256": hashlib.sha256(source_text.encode()).hexdigest()},
        "generation": generation or previous.get("generation"),
        "storyboard": {"path": "storyboard.json", "sha256": _digest(storyboard_path)},
        "project": {"path": "scene.json", "duration_seconds": storyboard["target_duration_seconds"], "width": style_profile["canvas"]["width"], "height": style_profile["canvas"]["height"], "fps": style_profile["canvas"]["fps"]},
        "assets": assets,
        "render": previous.get("render"),
    }
    staged = tempfile.mkdtemp(prefix=".atom-scene-", dir=output_dir)
    try:
        (Path(staged) / "scene.json").write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (Path(staged) / "index.html").write_text(_render_html(project, output_dir), encoding="utf-8")
        (Path(staged) / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for filename in ("scene.json", "index.html", "manifest.json"):
            os.replace(Path(staged) / filename, output_dir / filename)
    finally:
        shutil.rmtree(staged, ignore_errors=True)
    return {"status": "succeeded", "skill": "scene-compose", "project_dir": str(output_dir), "pattern": pattern, "style": style_profile["style_id"], "style_sha256": style_profile["sha256"], "scenes": len(scenes), "duration_seconds": storyboard["target_duration_seconds"], "storyboard": str(storyboard_path), "manifest": str(manifest_path)}
