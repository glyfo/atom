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
            "source_quotes": item.get("source_quotes", []), "metric": item.get("metric"), "pattern": pattern,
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
const images={},layerImages={};
window.atomPrepare=async()=>{await document.fonts.ready;for(const scene of project.scenes){if(scene.image&&!images[scene.id]){const image=new Image();image.src=scene.image;await image.decode();images[scene.id]=image}for(const effect of scene.effects||[]){if(effect.type==='image-parallax'){layerImages[scene.id]={};for(const key of ['background','foreground']){const image=new Image();image.src=effect[key];await image.decode();layerImages[scene.id][key]=image}}}}};
const cover=(image,x,y,w,h,zoom=1,offsetX=0)=>{const scale=Math.max(w/image.width,h/image.height)*zoom,sw=w/scale,sh=h/scale,sx=(image.width-sw)/2+(image.width-sw)*offsetX,sy=(image.height-sh)/2;ctx.drawImage(image,Math.max(0,Math.min(image.width-sw,sx)),Math.max(0,Math.min(image.height-sh,sy)),sw,sh,x,y,w,h)};
const rounded=(x,y,w,h,r=20)=>{ctx.beginPath();ctx.roundRect(x,y,w,h,r);ctx.fill()};
const MIN_FONT_SIZE=32,TYPE_SCALE=Object.freeze({eyebrow:36,body:42,label:34,detail:32,caption:42,chartTitle:38,chartValue:34});
const fittedLabel=(value,maxWidth,size,weight=500)=>{let fontSize=Math.max(MIN_FONT_SIZE,size),text=String(value);ctx.font=weight+' '+fontSize+'px Inter,sans-serif';while(ctx.measureText(text).width>maxWidth&&fontSize>MIN_FONT_SIZE){fontSize--;ctx.font=weight+' '+fontSize+'px Inter,sans-serif'}if(ctx.measureText(text).width>maxWidth){const chars=Array.from(text);while(chars.length&&ctx.measureText(chars.join('')+'…').width>maxWidth)chars.pop();text=(chars.join('').trimEnd()||'')+'…'}return {text,font:weight+' '+fontSize+'px Inter,sans-serif'}};
const fitText=(value,x,y,maxWidth,size,weight,color,align='left')=>{const previousAlign=ctx.textAlign,previousFill=ctx.fillStyle,layout=fittedLabel(value,maxWidth,size,weight);ctx.font=layout.font;ctx.fillStyle=color;ctx.textAlign=align;ctx.fillText(layout.text,x,y);ctx.textAlign=previousAlign;ctx.fillStyle=previousFill};
const textLines=(value,maxWidth,font,maxLines=3)=>{ctx.font=font;const rows=[];let line='';for(const word of String(value).split(/\s+/)){const next=line?line+' '+word:word;if(ctx.measureText(next).width>maxWidth&&line){rows.push(line);line=word}else line=next}if(line)rows.push(line);return rows.slice(0,maxLines)};
const imageFilter=style=>style==='mono'?'grayscale(1) contrast(1.08)':style==='warm'?'sepia(.28) saturate(1.2)':style==='cool'?'hue-rotate(12deg) saturate(.9)':'contrast(1.08) saturate(1.12)';
window.atomDrawFrame=function(seconds){
 const scenes=project.scenes;let elapsed=0,index=scenes.length-1,local=0;
 for(let i=0;i<scenes.length;i++){if(seconds<elapsed+scenes[i].duration_seconds){index=i;local=seconds-elapsed;break}elapsed+=scenes[i].duration_seconds}
 const scene=scenes[index],progress=Math.max(0,Math.min(1,local/Math.max(.01,scene.duration_seconds))),effects=scene.effects||[],theme={background:'#111722',foreground:'#f5f3ee',accent:'#54d6bd',muted:'#b8c5d0',...(project.theme||{})},pace=effects.find(e=>e.type==='editorial-pacing')?.tempo||'balanced',duration=pace==='energetic' ? 0.45 : pace==='calm' ? 1.1 : 0.7,enter=Math.min(1,local/duration),eased=effects.length?1-Math.pow(1-enter,3):1-Math.pow(1-progress,3),W=canvas.width,H=canvas.height,pad=82,maxWidth=W-pad*2;
 const background=ctx.createLinearGradient(0,0,W,H);background.addColorStop(0,theme.background);background.addColorStop(1,'#202a36');ctx.fillStyle=background;ctx.fillRect(0,0,W,H);
 ctx.globalAlpha=.13;ctx.fillStyle=theme.accent;ctx.beginPath();ctx.arc(950,260+index*42,280,0,Math.PI*2);ctx.fill();ctx.globalAlpha=1;
 if(project.pattern==='insight-breakdown-cta'&&scene.kind==='content'){ctx.fillStyle='#17222c';ctx.beginPath();ctx.roundRect(54,390,W-108,1170,28);ctx.fill();ctx.fillStyle=theme.accent;ctx.fillRect(54,430,9,230)}
 ctx.fillStyle=theme.accent;ctx.fillRect(pad,102,54,8);ctx.font='600 28px Inter, sans-serif';ctx.fillStyle=theme.muted;ctx.fillText(String(index+1).padStart(2,'0')+'   /   '+String(scenes.length).padStart(2,'0'),pad,164);
 const section=effects.find(e=>e.type==='section-label');if(section)fitText(section.text.toUpperCase(),pad,310,maxWidth,TYPE_SCALE.eyebrow,700,theme.accent);
 let y=scene.kind==='hook'?500:scene.kind==='cta'?680:500;const headline=scene.headline||'';const fontSize=scene.kind==='hook'?82:scene.kind==='cta'?76:60;
 const type=effects.find(e=>e.type==='kinetic-type'),entrance=type?.entrance||'fade',emphasis=type?.emphasis||'none',offset=entrance==='rise' ? (1-eased)*42 : 0,scale=entrance==='pop' ? 0.88+0.12*eased : 1;ctx.font='700 '+fontSize+'px Inter, sans-serif';ctx.fillStyle=theme.foreground;const lines=[];
 for(const para of headline.split('\n')){let line='';for(const word of para.split(/\s+/)){const candidate=line?line+' '+word:word;if(ctx.measureText(candidate).width>maxWidth&&line){lines.push(line);line=word}else line=candidate}if(line)lines.push(line)}
 const titleAlpha=type?(type.entrance==='fade'?eased:1):Math.min(1,eased*1.4);ctx.save();ctx.globalAlpha=titleAlpha;ctx.translate(pad,y+offset);ctx.scale(scale,scale);let lineY=0;for(const line of lines.slice(0,7)){const width=Math.min(maxWidth,ctx.measureText(line).width);if(emphasis==='highlight'){ctx.globalAlpha=titleAlpha*.22;ctx.fillStyle=theme.accent;ctx.fillRect(0,lineY-fontSize*.78,width+18,fontSize*.92);ctx.globalAlpha=titleAlpha;ctx.fillStyle=theme.foreground}ctx.fillText(line,0,lineY,maxWidth);if(emphasis==='underline'){ctx.fillStyle=theme.accent;ctx.fillRect(0,lineY+8,Math.min(width,Math.max(28,width*eased)),5);ctx.fillStyle=theme.foreground}lineY+=fontSize*1.15;y+=fontSize*1.15}ctx.restore();ctx.globalAlpha=1;
 if(scene.body&&scene.kind!=='content'){ctx.font='400 '+TYPE_SCALE.body+'px Inter,sans-serif';ctx.fillStyle=theme.muted;ctx.fillText(scene.body,pad,y+34,maxWidth)}
 const boxY=Math.max(760,Math.min(900,y+110)),boxH=H-1160,layers=layerImages[scene.id],parallax=effects.find(e=>e.type==='image-parallax'),treatment=effects.find(e=>e.type==='image-treatment'),filter=treatment?imageFilter(treatment.style):'none';if(layers&&parallax){const drift=(progress-.5)*Math.min(1,parallax.intensity*8)*(parallax.direction==='left'?-1:1);ctx.save();ctx.globalAlpha=Math.min(1,eased*1.5);ctx.beginPath();ctx.roundRect(pad,boxY,maxWidth,boxH,22);ctx.clip();ctx.filter=filter;cover(layers.background,pad,boxY,maxWidth,boxH,1.16,drift);cover(layers.foreground,pad,boxY,maxWidth,boxH,1.16,drift*1.7);ctx.filter='none';ctx.restore()}else if(images[scene.id]){const image=images[scene.id],imageScale=Math.min(maxWidth/image.width,boxH/image.height),width=image.width*imageScale,height=image.height*imageScale;ctx.save();ctx.globalAlpha=Math.min(1,eased*1.5);ctx.beginPath();ctx.roundRect(pad,boxY,maxWidth,boxH,22);ctx.clip();ctx.filter=filter;ctx.drawImage(image,pad+(maxWidth-width)/2,boxY+(boxH-height)/2,width,height);ctx.filter='none';ctx.restore()}
 const callout=effects.find(e=>e.type==='stat-callout');if(callout){const hasImage=Boolean(images[scene.id]||layers),callY=hasImage?boxY+boxH-44:Math.max(y+100,1080);ctx.save();if(hasImage){ctx.fillStyle='rgba(12,19,27,.88)';rounded(pad+24,boxY+boxH-230,maxWidth-48,198,18)}ctx.globalAlpha=eased;ctx.fillStyle=theme.accent;ctx.font=hasImage?'700 68px Inter,sans-serif':'700 94px Inter,sans-serif';ctx.fillText(callout.value,hasImage?pad+48:pad,hasImage?callY-82:callY,maxWidth-96);fitText(callout.label,hasImage?pad+48:pad,hasImage?callY-42:callY+54,maxWidth-96,TYPE_SCALE.label,600,theme.foreground);if(callout.source)fitText(callout.source,hasImage?pad+48:pad,hasImage?callY-12:callY+88,maxWidth-96,TYPE_SCALE.detail,400,theme.muted);ctx.restore()}
 const quote=effects.find(e=>e.type==='quote-card');if(quote){const rows=textLines(quote.quote,maxWidth-112,'600 40px Inter,sans-serif',8),quotePanelH=Math.min(boxH,Math.max(420,260+rows.length*56)),quoteY=boxY+(boxH-quotePanelH)/2,quoteSize=Math.max(TYPE_SCALE.body,Math.min(40,(quotePanelH-230)/Math.max(1,rows.length)/1.24)),quoteLine=quoteSize*1.24;ctx.save();ctx.globalAlpha=.94;ctx.fillStyle='#111a25';rounded(pad,quoteY,maxWidth,quotePanelH,24);ctx.globalAlpha=1;ctx.fillStyle=theme.accent;ctx.font='700 92px Georgia,serif';ctx.fillText('“',pad+42,quoteY+112);ctx.font='600 '+quoteSize+'px Inter,sans-serif';ctx.fillStyle=theme.foreground;rows.forEach((line,i)=>ctx.fillText(line,pad+52,quoteY+178+i*quoteLine,maxWidth-104));if(quote.attribution)fitText(quote.attribution.toUpperCase(),pad+52,quoteY+quotePanelH-54,maxWidth-104,TYPE_SCALE.detail,700,theme.accent);ctx.restore()}
 const counter=effects.find(e=>e.type==='number-counter');if(counter){const fraction=Math.min(1,local/counter.duration_seconds),count=counter.value*(1-Math.pow(1-fraction,3)),formatted=count.toLocaleString('en-US',{minimumFractionDigits:counter.decimals,maximumFractionDigits:counter.decimals}),counterY=boxY+(boxH-360)/2;ctx.save();ctx.fillStyle='rgba(17,26,37,.88)';rounded(pad+90,counterY,maxWidth-180,360,24);ctx.fillStyle=theme.accent;ctx.fillRect(pad+124,counterY+40,8,260);ctx.textAlign='center';ctx.fillStyle=theme.foreground;ctx.font='700 112px Inter,sans-serif';ctx.fillText(counter.prefix+formatted+counter.suffix,W/2,counterY+192,maxWidth-250);ctx.fillStyle=theme.muted;ctx.font='600 32px Inter,sans-serif';ctx.fillText(counter.label,W/2,counterY+280,maxWidth-250);ctx.textAlign='left';ctx.restore()}
 const bars=effects.find(e=>e.type==='bar-chart');if(bars){const panelH=Math.min(boxH,210+bars.items.length*120),panelY=boxY+(boxH-panelH)/2;ctx.save();ctx.fillStyle='#111a25';rounded(pad,panelY,maxWidth,panelH,24);ctx.fillStyle=theme.foreground;ctx.font='700 '+TYPE_SCALE.chartTitle+'px Inter,sans-serif';ctx.fillText(bars.title,pad+36,panelY+68,maxWidth-72);const maxValue=Math.max(1,...bars.items.map(item=>item.value)),rowHeight=(panelH-120)/bars.items.length,labelWidth=210,valueWidth=92,barX=pad+36+labelWidth+18,barRight=pad+maxWidth-36-valueWidth-16,barMax=Math.max(40,barRight-barX);bars.items.forEach((item,i)=>{const rowY=panelY+96+i*rowHeight,barWidth=Math.max(0,barMax*Math.max(0,item.value)/maxValue*Math.min(1,eased));fitText(item.label,pad+36,rowY+28,labelWidth,TYPE_SCALE.label,500,theme.muted);ctx.fillStyle='#2a3644';rounded(barX,rowY+5,barMax,24,12);ctx.fillStyle=theme.accent;if(barWidth>0)rounded(barX,rowY+5,Math.min(barMax,barWidth),24,12);fitText(String(item.value),pad+maxWidth-36,rowY+28,valueWidth,TYPE_SCALE.chartValue,600,theme.foreground,'right')});ctx.restore()}
 const chart=effects.find(e=>e.type==='line-chart');if(chart){const panelH=Math.min(boxH,600),panelY=boxY+(boxH-panelH)/2;ctx.save();ctx.fillStyle='#111a25';rounded(pad,panelY,maxWidth,panelH,24);ctx.fillStyle=theme.foreground;ctx.font='700 '+TYPE_SCALE.chartTitle+'px Inter,sans-serif';ctx.fillText(chart.title,pad+36,panelY+68,maxWidth-72);const points=chart.points,values=points.map(point=>point.value),low=Math.min(0,...values),high=Math.max(1,...values),plot={x:pad+86,y:panelY+138,w:maxWidth-140,h:panelH-225};ctx.strokeStyle='#334252';ctx.lineWidth=2;for(let i=0;i<4;i++){const gy=plot.y+i*plot.h/3;ctx.beginPath();ctx.moveTo(plot.x,gy);ctx.lineTo(plot.x+plot.w,gy);ctx.stroke()}const coords=points.map((point,i)=>({x:plot.x+i*plot.w/(points.length-1),y:plot.y+plot.h-(point.value-low)/Math.max(1e-9,high-low)*plot.h})),segment=progress*(points.length-1),whole=Math.min(points.length-2,Math.floor(segment)),fraction=progress>=1?1:segment-whole;ctx.strokeStyle=theme.accent;ctx.lineWidth=7;ctx.lineCap='round';ctx.lineJoin='round';ctx.beginPath();ctx.moveTo(coords[0].x,coords[0].y);for(let i=1;i<=whole;i++)ctx.lineTo(coords[i].x,coords[i].y);if(progress<1){const next=coords[whole+1];ctx.lineTo(coords[whole].x+(next.x-coords[whole].x)*fraction,coords[whole].y+(next.y-coords[whole].y)*fraction)}else for(let i=whole+1;i<coords.length;i++)ctx.lineTo(coords[i].x,coords[i].y);ctx.stroke();coords.forEach((point,i)=>{ctx.fillStyle=(i<whole||progress>=1)?theme.accent:'#647384';ctx.beginPath();ctx.arc(point.x,point.y,8,0,Math.PI*2);ctx.fill();fitText(points[i].label,point.x,plot.y+plot.h+42,Math.min(112,plot.w/(points.length-1)-8),TYPE_SCALE.detail,500,theme.muted,'center')});ctx.restore()}
 const flow=effects.find(e=>e.type==='flow-diagram');if(flow){const panelH=540,panelY=boxY+(boxH-panelH)/2;ctx.save();ctx.fillStyle='#111a25';rounded(pad,panelY,maxWidth,panelH,24);const gap=20,nodeWidth=(maxWidth-72-gap*(flow.steps.length-1))/flow.steps.length,nodeHeight=270,nodeY=panelY+(panelH-nodeHeight)/2;flow.steps.forEach((step,i)=>{const x=pad+36+i*(nodeWidth+gap),shown=Math.min(1,Math.max(0,(progress*flow.steps.length-i)*1.4));if(i<flow.steps.length-1){ctx.strokeStyle='#526273';ctx.lineWidth=5;ctx.beginPath();ctx.moveTo(x+nodeWidth+5,nodeY+nodeHeight/2);ctx.lineTo(x+nodeWidth+gap-5,nodeY+nodeHeight/2);ctx.stroke();ctx.fillStyle=theme.accent;ctx.beginPath();ctx.moveTo(x+nodeWidth+gap-5,nodeY+nodeHeight/2);ctx.lineTo(x+nodeWidth+gap-17,nodeY+nodeHeight/2-9);ctx.lineTo(x+nodeWidth+gap-17,nodeY+nodeHeight/2+9);ctx.fill()}ctx.globalAlpha=.25+.75*shown;ctx.fillStyle='#202e3c';rounded(x,nodeY,nodeWidth,nodeHeight,20);fitText(String(i+1).padStart(2,'0'),x+18,nodeY+48,nodeWidth-36,TYPE_SCALE.detail,700,theme.accent);const rows=textLines(step,nodeWidth-32,'600 '+TYPE_SCALE.label+'px Inter,sans-serif',3);ctx.fillStyle=theme.foreground;ctx.font='600 '+TYPE_SCALE.label+'px Inter,sans-serif';rows.forEach((line,row)=>ctx.fillText(line,x+16,nodeY+132+row*40,nodeWidth-32))});ctx.globalAlpha=1;ctx.restore()}
 const lower=effects.find(e=>e.type==='lower-third');if(lower){ctx.save();ctx.fillStyle='#111a25';rounded(pad,1590,maxWidth,82,12);ctx.fillStyle=theme.accent;ctx.fillRect(pad,1590,8,82);fitText(lower.label.toUpperCase(),pad+26,1622,Math.min(500,maxWidth-52),TYPE_SCALE.label,700,theme.foreground);fitText(lower.detail||lower.source||'',pad+26,1654,maxWidth-52,TYPE_SCALE.detail,500,theme.muted);ctx.restore()}
 const captionEffect=effects.find(e=>e.type==='kinetic-captions'),activeCaption=captionEffect?.cues.find(cue=>local>=cue.start_seconds&&local<cue.end_seconds);if(activeCaption){ctx.save();ctx.fillStyle='rgba(10,16,23,.92)';rounded(pad,1684,maxWidth,96,12);const rows=textLines(activeCaption.text,maxWidth-64,'600 '+TYPE_SCALE.caption+'px Inter,sans-serif',2);ctx.fillStyle=theme.foreground;ctx.font='600 '+TYPE_SCALE.caption+'px Inter,sans-serif';ctx.textAlign='center';rows.forEach((line,i)=>ctx.fillText(line,W/2,1724+i*36,maxWidth-64));ctx.textAlign='left';ctx.restore()}
 fitText(project.title,pad,H-110,maxWidth,TYPE_SCALE.detail,500,theme.muted);ctx.fillStyle='#34414e';ctx.fillRect(pad,H-70,maxWidth,5);ctx.fillStyle=theme.accent;ctx.fillRect(pad,H-70,maxWidth*((index+progress)/scenes.length),5);
 const transition=effects.find(e=>e.type==='scene-transition');if(transition&&transition.mode!=='none'&&local<transition.duration_seconds){const t=Math.min(1,local/transition.duration_seconds),ease=1-Math.pow(1-t,3);ctx.save();if(transition.mode==='fade'){ctx.globalAlpha=1-ease;ctx.fillStyle='#090f16';ctx.fillRect(0,0,W,H)}else{const coverWidth=W*(1-ease);ctx.fillStyle=theme.background;ctx.fillRect(0,0,coverWidth,H);ctx.fillStyle=theme.accent;ctx.fillRect(Math.max(0,coverWidth-5),0,5,H)}ctx.restore()}
 return {scene:scene.id,index,progress}
};
window.atomDrawFrame(0);
window.atomRenderProgress={done:false,frame:0,frames:0,scene_index:-1,scene_id:null,scene_marks:[],error:null};
window.atomStartRender=()=>{window.atomRenderTask=(async()=>{let stream=null,recorder=null;try{await window.atomPrepare();const fps=project.fps,total=Math.ceil(project.target_duration_seconds*fps),renderStart=performance.now();stream=canvas.captureStream(0);const track=stream.getVideoTracks()[0],mime=MediaRecorder.isTypeSupported('video/webm;codecs=vp8')?'video/webm;codecs=vp8':'video/webm';recorder=new MediaRecorder(stream,{mimeType:mime,videoBitsPerSecond:8000000});const chunks=[];recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};const stopped=new Promise((resolve,reject)=>{recorder.onstop=resolve;recorder.onerror=e=>reject(e.error||new Error('MediaRecorder failed'))});recorder.start();let lastScene=-1;for(let frame=0;frame<total;frame++){const t=frame/fps,state=window.atomDrawFrame(t);track.requestFrame();if(state.index!==lastScene){lastScene=state.index;window.atomRenderProgress.scene_index=state.index;window.atomRenderProgress.scene_id=state.scene;window.atomRenderProgress.scene_marks.push({scene_id:state.scene,index:state.index,frame,elapsed_seconds:(performance.now()-renderStart)/1000})}window.atomRenderProgress.frame=frame+1;window.atomRenderProgress.frames=total;const waitUntil=renderStart+(frame+1)*1000/fps,wait=Math.max(0,waitUntil-performance.now());await new Promise(resolve=>setTimeout(resolve,wait))}recorder.stop();await stopped;stream.getTracks().forEach(track=>track.stop());const blob=new Blob(chunks,{type:mime}),url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='capture.webm';document.body.appendChild(link);link.click();link.remove();window.atomRenderProgress.bytes=blob.size;window.atomRenderProgress.mime=mime;window.atomRenderProgress.done=true;setTimeout(()=>URL.revokeObjectURL(url),60000)}catch(error){if(recorder&&recorder.state!=='inactive')recorder.stop();if(stream)stream.getTracks().forEach(track=>track.stop());window.atomRenderProgress.error=String(error);window.atomRenderProgress.done=true}})();return true};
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
