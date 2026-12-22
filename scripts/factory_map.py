#!/usr/bin/env python3
"""A page that shows the whole Factory: how the Lines and Stages connect and how each one behaved in one production.

usage: factory_map.py OUT.html PRODUCTION_DIR [DEFINITIONS_DIR]

Everything comes from the definitions and from the records of the production; nothing about the Factory is written here."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from factory_core.definitions import load_definitions  # noqa: E402
from factory_core.recipe import load_recipe, plan  # noqa: E402


def read(path: Path, fallback: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def moment(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").timestamp()


def collect(production: Path, definitions: Path | None) -> dict:
    setup = read(production / "production.json", {})
    definitions = definitions or Path(setup["definitions"])
    if not definitions.is_dir():  # an upgrade of the package removes the version the production was made with
        definitions = Path(__file__).resolve().parents[1] / "definitions" / definitions.name
    factory = setup.get("factory", "newsletter-video")
    base = definitions / "factories" / factory
    snapshots = {path.stem: load_definitions(definitions, factory, path.stem) for path in sorted((base / "lines").glob("*.yaml"))}
    order = list(plan(load_recipe(base / "recipes" / f"{setup.get('recipe', factory)}.yaml"), snapshots, {"voice": "synthesis", "soundtrack": "ambient", "content": "skip"}).lines)
    repair = read(definitions / "self-repair.json", {})
    models: dict[tuple[str, str], str] = {}
    journal = production / "agents.jsonl"
    for line in journal.read_text(encoding="utf-8").splitlines() if journal.is_file() else []:
        entry = json.loads(line)
        models[(entry["run"], entry["stage"])] = entry["agent_model"]
    runs: dict[str, list[str]] = {}
    for folder in sorted((production / "records").iterdir()):
        if "--" in folder.name and folder.is_dir():
            runs.setdefault(folder.name.split("--")[1], []).append(folder.name)
    attempts = []
    for name in order:
        for run in sorted(runs.get(name, []), key=len):
            for path in sorted((production / "records" / run / "records" / "attempt").glob("*/*.json")):
                record = read(path)
                stage = record["stage"]
                events = read(production / "records" / run / "events" / stage / f"{record['number']:03d}.json", [])
                entry = record["executors"][-1]
                attempts.append({"line": name, "run": run, "stage": stage, "number": record["number"], "outcome": record["outcome"], "start": moment(record["started_at"]),
                                 "seconds": max(0, moment(record.get("ended_at", record["started_at"])) - moment(record["started_at"])), "cost": (record.get("cost") or {}).get("amount"),
                                 "tokens": record.get("tokens"), "criteria": record.get("criteria", []), "reason": entry.get("reason"), "executor": entry.get("executor"),
                                 "model": models.get((run, stage)), "events": [{"name": item.get("name"), "attributes": item.get("attributes", {})} for item in events if item.get("name") != "claude.call"]})
    lines = []
    for name in order:
        snapshot = snapshots[name]
        lines.append({"id": name, "name": snapshot.line.raw.get("name", name), "description": snapshot.line.raw.get("description", ""), "inputs": list(snapshot.line.inputs),
                      "outputs": list(snapshot.line.outputs), "repair": repair.get(name, 0), "runs": len(runs.get(name, [])),
                      "stages": [{"id": stage.id, "name": stage.raw.get("name", stage.id), "objective": stage.objective, "mode": stage.mode, "executor": stage.executor,
                                  "inputs": list(stage.inputs), "outputs": list(stage.outputs), "acceptance": stage.acceptance,
                                  "skills": [{"id": skill, "kind": snapshot.skills[skill].kind, "description": snapshot.skills[skill].raw.get("description", "")} for skill in stage.skills]}
                                 for stage in (snapshot.stages[item] for item in snapshot.line.stages)]})
    start = min(item["start"] for item in attempts)
    for item in attempts:
        item["start"] -= start
    return {"production": production.name, "definitions": definitions.name, "factory": factory, "lines": lines, "attempts": attempts}


PAGE = r"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Mapa de la Factory</title>
<style>
:root{--bg:#0d1017;--panel:#161b26;--line:#2a3243;--text:#e8ecf4;--quiet:#98a3b8;--agent:#b58cff;--logic:#5cc8ff;--human:#ffc35c;--ok:#5fe0a0;--bad:#ff6b6b;--accent:#ff7757}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 -apple-system,Inter,Arial,sans-serif}
header{padding:22px 28px 0}h1{margin:0;font-size:24px}h2{font-size:17px;margin:26px 0 10px}p{color:var(--quiet);margin:6px 0}
.cards{display:flex;flex-wrap:wrap;gap:12px;margin:14px 0}.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:10px 16px;min-width:130px}.card b{display:block;font-size:22px}.card span{color:var(--quiet);font-size:12px}
nav{position:sticky;top:0;background:var(--bg);padding:10px 28px;border-bottom:1px solid var(--line);z-index:5;display:flex;gap:8px;flex-wrap:wrap}
nav button{background:var(--panel);color:var(--text);border:1px solid var(--line);border-radius:20px;padding:6px 14px;cursor:pointer}nav button.on{background:var(--accent);border-color:var(--accent);color:#10131e;font-weight:700}
main{padding:10px 28px 60px}section{display:none}section.on{display:block}
.legend{display:flex;gap:16px;flex-wrap:wrap;color:var(--quiet);font-size:12px;margin:8px 0}.dot{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px}
.map{display:grid;grid-template-columns:minmax(0,1fr) 380px;gap:18px}@media(max-width:1000px){.map{grid-template-columns:1fr}}
#flow{position:relative;padding-left:150px}#edges{position:absolute;left:0;top:0;width:150px;height:100%;overflow:visible}
.line{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:10px 12px;margin-bottom:14px;cursor:pointer;transition:.15s}
.line.sel{border-color:var(--accent);box-shadow:0 0 0 2px rgba(255,119,87,.35)}.line.up{border-color:var(--logic)}.line.down{border-color:var(--ok)}.line.dim{opacity:.35}
.head{display:flex;justify-content:space-between;gap:8px;align-items:baseline}.head b{font-size:15px}.head span{color:var(--quiet);font-size:12px}
.stages{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-top:8px}.arrow{color:var(--quiet)}
.st{border-radius:10px;border:1px solid;padding:6px 10px;background:#0f1420;cursor:pointer;font-size:12.5px}.st small{display:block;color:var(--quiet);font-size:11px}
.st.agent{border-color:var(--agent)}.st.logic{border-color:var(--logic)}.st.human{border-color:var(--human)}.st.sel{background:#2a2036;outline:2px solid var(--accent)}.st.bad{box-shadow:inset 0 -3px 0 var(--bad)}
.badge{display:inline-block;font-size:11px;border-radius:20px;padding:1px 8px;border:1px solid var(--line);color:var(--quiet);margin-left:6px}.badge.loop{border-color:var(--accent);color:var(--accent)}
aside{position:sticky;top:64px;align-self:start;max-height:calc(100vh - 80px);overflow:auto;background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px}
aside h3{margin:0 0 2px}aside h4{margin:14px 0 4px;font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--quiet)}
.chip{display:inline-block;background:#0f1420;border:1px solid var(--line);border-radius:6px;padding:1px 7px;margin:2px;font-size:12px}
.pass{color:var(--ok)}.fail{color:var(--bad)}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{border-bottom:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}th{color:var(--quiet);font-weight:600}
.row{display:grid;grid-template-columns:230px 1fr 90px;gap:10px;align-items:center;margin:3px 0;font-size:12.5px}.track{position:relative;height:16px;background:#0f1420;border-radius:5px}.bar{position:absolute;top:0;bottom:0;border-radius:5px;min-width:2px}
.flowsteps{display:flex;flex-wrap:wrap;gap:8px;align-items:stretch}.box{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:10px 14px;max-width:200px}.box b{display:block}.box span{color:var(--quiet);font-size:12px}
.sep{align-self:center;color:var(--quiet);font-size:20px}
</style></head><body>
<header><h1>Mapa de la Factory</h1><p id="sub"></p><div class="cards" id="cards"></div></header>
<nav id="nav"></nav><main>
<section id="s-map"><div class="legend"><span><i class="dot" style="background:var(--agent)"></i>agent (modelo)</span><span><i class="dot" style="background:var(--logic)"></i>logic (programa)</span><span><i class="dot" style="background:var(--human)"></i>human (aprobación)</span><span>Clic en una Line: azul = de quién recibe, verde = a quién entrega. Clic en un Stage: su contrato y cómo se comportó.</span></div>
<div class="map"><div id="flow"><svg id="edges"></svg></div><aside id="side"></aside></div></section>
<section id="s-time"><h2>Línea de tiempo de la producción</h2><p>Cada barra es un intento de un Stage. Los huecos son esperas de aprobación y trabajo entre Stages.</p><div id="gantt"></div><h2>Dónde se va el tiempo y el costo</h2><div id="tops"></div></section>
<section id="s-behave"><h2>Cómo se comporta cualquier Stage</h2><div class="flowsteps" id="life"></div><h2>El ciclo de auto-corrección</h2><p id="loopnote"></p><div class="flowsteps" id="loop"></div><h2>Los tres ejecutores</h2><table id="kinds"></table></section>
<section id="s-art"><h2>Artifacts: quién produce y quién consume</h2><p>Es lo único que pasa entre Stages y entre Lines.</p><table id="arts"></table></section>
<section id="s-stage"><h2>Todos los Stages</h2><table id="all"></table></section>
</main><script>
const D=__DATA__;
const $=s=>document.querySelector(s), esc=x=>String(x??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmt=s=>s>=60?Math.floor(s/60)+' min '+Math.round(s%60)+' s':Math.round(s)+' s', usd=c=>c==null?'—':c.toFixed(3)+' USD';
const color={agent:'var(--agent)',logic:'var(--logic)',human:'var(--human)'};
const stageOf={}, lineOf={}; D.lines.forEach(l=>l.stages.forEach(s=>{stageOf[s.id]=s;lineOf[s.id]=l;}));
const att=id=>D.attempts.filter(a=>a.stage===id), sum=(a,k)=>a.reduce((t,x)=>t+(x[k]||0),0);
const producer={}; D.lines.forEach(l=>l.outputs.forEach(o=>producer[o]=l.id));
const total=Math.max(...D.attempts.map(a=>a.start+a.seconds));
$('#sub').textContent=`Producción ${D.production} · Factory ${D.factory}. Datos leídos de las definiciones y de los registros.`;
const nStages=D.lines.reduce((t,l)=>t+l.stages.length,0);
$('#cards').innerHTML=[[D.lines.length,'Lines'],[nStages,'Stages'],[D.attempts.length,'intentos'],[D.attempts.filter(a=>a.outcome!=='accepted').length,'rechazados o fallidos'],[fmt(total),'de principio a fin'],[usd(sum(D.attempts,'cost')),'costo registrado'],[D.lines.reduce((t,l)=>t+Math.max(0,l.runs-1),0),'Lines rehechas']].map(([v,t])=>`<div class="card"><b>${v}</b><span>${t}</span></div>`).join('');
const tabs=[['map','Mapa'],['time','Tiempo y costo'],['behave','Comportamiento'],['art','Artifacts'],['stage','Stages']];
$('#nav').innerHTML=tabs.map(([k,n])=>`<button data-k="${k}">${n}</button>`).join('');
function tab(k){document.querySelectorAll('section').forEach(s=>s.classList.toggle('on',s.id==='s-'+k));document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('on',b.dataset.k===k));if(k==='map')edges();}
$('#nav').onclick=e=>e.target.dataset.k&&tab(e.target.dataset.k);
// map
D.lines.forEach((l,i)=>{const box=document.createElement('div');box.className='line';box.id='L-'+l.id;
 box.innerHTML=`<div class="head"><b>${i+1}. ${esc(l.name)} <span class="badge">${l.id}</span>${l.repair?`<span class="badge loop">↻ se rehace hasta ${l.repair} ${l.repair>1?'veces':'vez'}</span>`:''}</b><span>${fmt(sum(D.attempts.filter(a=>a.line===l.id),'seconds'))} · ${usd(sum(D.attempts.filter(a=>a.line===l.id),'cost'))}</span></div>
 <div class="stages">${l.stages.map(s=>{const a=att(s.id);return `<div class="st ${s.executor} ${a.some(x=>x.outcome!=='accepted')?'bad':''}" data-s="${s.id}">${esc(s.name)}<small>${s.id} · ${a.length?fmt(sum(a,'seconds')):'sin ejecutar'}</small></div>`}).join('<span class="arrow">→</span>')}</div>`;
 box.onclick=e=>{const s=e.target.closest('.st'); s?showStage(s.dataset.s):showLine(l.id);};$('#flow').appendChild(box);});
let selected=null;
function deps(l){return [...new Set(l.inputs.map(i=>producer[i]).filter(p=>p&&p!==l.id))];}
function edges(){const svg=$('#edges'),base=$('#flow').getBoundingClientRect();let out='';
 D.lines.forEach(l=>deps(l).forEach(p=>{const a=$('#L-'+p).getBoundingClientRect(),b=$('#L-'+l.id).getBoundingClientRect();const y1=a.top-base.top+a.height/2,y2=b.top-base.top+b.height/2;
  const x=150-Math.min(140,14+Math.abs(y2-y1)*.14);const hot=selected===p||selected===l.id;
  out+=`<path d="M150 ${y1} C ${x} ${y1}, ${x} ${y2}, 148 ${y2}" fill="none" stroke="${hot?(selected===p?'var(--ok)':'var(--logic)'):'var(--line)'}" stroke-width="${hot?2.5:1.2}" opacity="${selected&&!hot?.25:1}"/><circle cx="148" cy="${y2}" r="3" fill="${hot?'var(--accent)':'var(--line)'}"/>`;}));svg.innerHTML=out;}
function mark(id){selected=id;const l=D.lines.find(x=>x.id===id),up=deps(l);D.lines.forEach(o=>{const e=$('#L-'+o.id),down=deps(o).includes(id);e.className='line'+(o.id===id?' sel':up.includes(o.id)?' up':down?' down':' dim');});edges();}
const chips=a=>a.map(x=>`<span class="chip">${esc(x)}${producer[x]?` <small style="color:var(--quiet)">← ${producer[x]}</small>`:''}</span>`).join('');
function showLine(id){const l=D.lines.find(x=>x.id===id);mark(id);const out=l.outputs.map(o=>{const to=D.lines.filter(x=>x.inputs.includes(o)&&x.id!==id).map(x=>x.id);return `<div><span class="chip">${o}</span> → ${to.length?to.join(', '):'<span style="color:var(--quiet)">producto final o registro</span>'}</div>`}).join('');
 $('#side').innerHTML=`<h3>${esc(l.name)}</h3><p>${esc(l.description)}</p><h4>Recibe</h4>${chips(l.inputs)}<h4>Entrega</h4>${out}<h4>Si una regla falla</h4><p>${l.repair?`La Line se rehace como un Run nuevo, hasta ${l.repair} ${l.repair>1?'veces':'vez'}; el agente recibe el motivo.`:'La Line queda en failed y alguien tiene que intervenir.'}</p><h4>En esta producción</h4><p>${l.runs} Run(s) · ${fmt(sum(D.attempts.filter(a=>a.line===id),'seconds'))} · ${usd(sum(D.attempts.filter(a=>a.line===id),'cost'))}</p>`;}
function showStage(id){const s=stageOf[id],l=lineOf[id],a=att(id);mark(l.id);document.querySelectorAll('.st').forEach(e=>e.classList.toggle('sel',e.dataset.s===id));
 $('#side').innerHTML=`<h3>${esc(s.name)}</h3><span class="chip" style="border-color:${color[s.executor]}">${s.executor}</span><span class="chip">${s.mode}</span><span class="chip">${l.id}</span><p>${esc(s.objective)}</p>
 <h4>Lee</h4>${chips(s.inputs)}<h4>Produce</h4>${s.outputs.map(o=>`<span class="chip">${o}</span>`).join('')}
 <h4>Skills</h4>${s.skills.length?s.skills.map(k=>`<div><b>${k.id}</b> <span class="chip">${k.kind}</span><br><span style="color:var(--quiet)">${esc(k.description)}</span></div>`).join(''):'<p>Sin Skill: decide una persona.</p>'}
 <h4>Se acepta si</h4>${Object.entries(s.acceptance).map(([k,v])=>{const hit=a.flatMap(x=>x.criteria).filter(c=>c.id===k).pop();return `<div><b class="${hit?(hit.passed?'pass':'fail'):''}">${hit?(hit.passed?'✓':'✗'):'·'} ${k}</b><br><span style="color:var(--quiet)">${esc(v)}</span></div>`}).join('')}
 <h4>Cómo se comportó</h4>${a.length?a.map(x=>`<div><b class="${x.outcome==='accepted'?'pass':'fail'}">${x.outcome}</b> · intento ${x.number}${x.run.endsWith('--r2')||x.run.endsWith('--r3')?' · Line rehecha':''} · ${fmt(x.seconds)} · ${usd(x.cost)}${x.model?` · ${x.model}`:''}${x.tokens?` · ${x.tokens.input}/${x.tokens.output} tokens`:''}${x.reason?`<br><span class="fail">${esc(x.reason).slice(0,500)}</span>`:''}${x.events.filter(e=>e.name&&Object.keys(e.attributes).length).slice(0,6).map(e=>`<br><span style="color:var(--quiet)">${esc(e.name)}: ${esc(Object.entries(e.attributes).map(([k,v])=>k+'='+v).join(', ')).slice(0,240)}</span>`).join('')}</div>`).join(''):'<p>No se ejecutó en esta producción.</p>'}`;}
$('#side').innerHTML='<h3>Cómo leer el mapa</h3><p>Las Lines van en el orden en que se ejecutan. Las curvas de la izquierda son entregas de Artifacts entre Lines.</p><p>Elige una Line o un Stage para ver el detalle.</p>';
// time
$('#gantt').innerHTML=D.attempts.map(a=>`<div class="row"><span>${a.stage}${a.outcome!=='accepted'?' <b class="fail">✗</b>':''}</span><div class="track"><div class="bar" style="left:${a.start/total*100}%;width:${a.seconds/total*100}%;background:${color[stageOf[a.stage]?.executor]||'var(--quiet)'}"></div></div><span style="color:var(--quiet)">${fmt(a.seconds)}</span></div>`).join('');
const rank=(k,f)=>{const v=Object.keys(stageOf).map(id=>[id,sum(att(id),k)]).filter(x=>x[1]>0).sort((a,b)=>b[1]-a[1]).slice(0,7),all=sum(D.attempts,k);return v.map(([id,x])=>`<div class="row"><span>${id}</span><div class="track"><div class="bar" style="left:0;width:${x/v[0][1]*100}%;background:${color[stageOf[id].executor]}"></div></div><span style="color:var(--quiet)">${f(x)} · ${Math.round(x/all*100)}%</span></div>`).join('')};
$('#tops').innerHTML='<p>Tiempo de trabajo</p>'+rank('seconds',fmt)+'<p>Costo de modelos (USD)</p>'+rank('cost',usd);
// behaviour
const boxes=a=>a.map(([t,d,c])=>`<div class="box" style="border-color:${c||'var(--line)'}"><b>${t}</b><span>${d}</span></div>`).join('<span class="sep">→</span>');
$('#life').innerHTML=boxes([['1. Entradas','Los Artifacts que declara. Si falta uno o no cumple su contrato, el intento se rechaza sin ejecutar.'],['2. Ejecutor','agent, logic o human, usando solo sus Skills.'],['3. Salidas','Cada Artifact producido debe cumplir su contrato.'],['4. Aceptación','Cada criterio necesita un veredicto positivo.'],['5a. Aceptado','El Artifact queda guardado y sigue el próximo Stage.','var(--ok)'],['5b. Rechazado','Reintento si puede cambiar; si no, la Line queda failed.','var(--bad)']]);
const loop=D.lines.find(l=>l.id==='video-finishing');
if(loop){$('#loopnote').textContent=`En ${loop.id} la Line completa se rehace hasta ${loop.repair} veces. En esta producción se ejecutó ${loop.runs} vez(es).`;
 $('#loop').innerHTML=boxes([['finishing.plan (agent)','Elige el aspecto y acorta titulares. No puede inventar palabras.','var(--agent)'],['video.finish (logic)','Dibuja, renderiza y mide solapes, zonas, texto pequeño y pantallas vacías.','var(--logic)'],['video.review (logic)','Política de calidad y opinión del crítico.','var(--logic)'],['¿Alguna regla falla?','Se anota el motivo con la escena.','var(--accent)'],['Run nuevo','El agente recibe el motivo y su plan anterior, y cambia solo eso.','var(--accent)']]);}
$('#kinds').innerHTML='<tr><th>Ejecutor</th><th>Quién decide</th><th>Stages</th><th>¿Puede dar un resultado distinto al repetir?</th></tr>'+[['agent','Un modelo lee las entradas y escribe las salidas','Sí'],['logic','Un programa','No: mismas entradas, mismo resultado (salvo servicios externos)'],['human','Una persona aprueba o rechaza','Depende de la persona']].map(([k,w,r])=>`<tr><td style="color:${color[k]}">${k}</td><td>${w}</td><td>${Object.values(stageOf).filter(s=>s.executor===k).map(s=>s.id).join(', ')}</td><td>${r}</td></tr>`).join('');
const names=[...new Set(Object.values(stageOf).flatMap(s=>[...s.inputs,...s.outputs]))].sort();
$('#arts').innerHTML='<tr><th>Artifact</th><th>Lo produce</th><th>Lo consumen</th></tr>'+names.map(n=>`<tr><td><b>${n}</b></td><td>${Object.values(stageOf).filter(s=>s.outputs.includes(n)).map(s=>s.id).join(', ')||'<span style="color:var(--quiet)">lo trae el operador</span>'}</td><td>${Object.values(stageOf).filter(s=>s.inputs.includes(n)).map(s=>s.id).join(', ')||'<span style="color:var(--quiet)">producto final o registro</span>'}</td></tr>`).join('');
$('#all').innerHTML='<tr><th>Line</th><th>Stage</th><th>Ejecutor</th><th>Objetivo</th><th>Reglas</th><th>Tiempo</th><th>Costo</th></tr>'+D.lines.flatMap(l=>l.stages.map(s=>`<tr><td>${l.id}</td><td>${s.id}</td><td style="color:${color[s.executor]}">${s.executor}</td><td>${esc(s.objective)}</td><td>${Object.keys(s.acceptance).length}</td><td>${fmt(sum(att(s.id),'seconds'))}</td><td>${usd(sum(att(s.id),'cost')||null)}</td></tr>`)).join('');
tab('map');window.addEventListener('resize',edges);
</script></body></html>"""


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    data = collect(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else None)
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")), encoding="utf-8")
    print(out, len(data["lines"]), "Lines", len(data["attempts"]), "intentos")


if __name__ == "__main__":
    main()
