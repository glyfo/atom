// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 GLYFO LABS LLC
// One stage, one set of units. A scene card says which VERB lays them out; the engine moves them from the last layout to the next.
import * as THREE from './three.module.min.js';
import {RoundedBoxGeometry} from './RoundedBoxGeometry.js';
import {EffectComposer} from './jsm/postprocessing/EffectComposer.js';
import {RenderPass} from './jsm/postprocessing/RenderPass.js';
import {OutputPass} from './jsm/postprocessing/OutputPass.js';
import {createSets,SET_VERBS} from './cards-sets.js';
const S=window.__cards, th=S.theme, scenes=S.scenes, N=S.units, stage=document.getElementById('root');
stage.style.background=th.bg;
const r=new THREE.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});r.setSize(1080,1920);r.toneMapping=THREE.NoToneMapping;const world=document.createElement('div');world.style.cssText='position:absolute;inset:0;transform-origin:540px 620px;transform:scale(.9)';stage.prepend(world);world.appendChild(r.domElement);
const s=new THREE.Scene();s.background=new THREE.Color(th.bg);
// A long lens: the plane z=0 is still exact in screen pixels, and what has depth gets true perspective.
const FOV=20, DIST=960/Math.tan(FOV*Math.PI/360);
const cam=new THREE.PerspectiveCamera(FOV,1080/1920,200,12000);cam.position.set(0,0,DIST);
// every unit is 1 px wide: a layout gives its size in pixels. A box keeps one slight turn so that it reads as a solid.
const BOX=th.shape!=='sphere', geo=BOX?new RoundedBoxGeometry(1,.76,.76,6,.13):new THREE.SphereGeometry(.5,40,28);
const U=Array.from({length:N},()=>{const m=new THREE.Mesh(geo,new THREE.MeshBasicMaterial({color:0xffffff,transparent:true,toneMapped:false}));s.add(m);return m;});
let seed=9;const rnd=()=>(seed=(seed*16807)%2147483647)/2147483647;const J=U.map(()=>[rnd(),rnd(),rnd(),rnd()]);
const C={...th.colors};
// ---- one stage for every layout, in screen pixels: centred at x=540, between the headline and the source note
const MID=1170, W=880, H=940;
const at=(x,y,z=0)=>[x-540,960-y,z];
const hide={p:at(540,2200),s:1,o:0,c:'base',e:0,r:[0,0,0]};
const tilt=BOX?[.22,-.26,0]:[0,0,0];
const unit=(p,s,c='base',o={})=>({p,c,s,o:o.o??1,e:o.e??0,r:o.r??tilt});
const grid=(i,n,cols)=>{const rows=Math.ceil(n/cols),cell=Math.min(W/cols,H/rows,170);return{p:at(540+(i%cols-(cols-1)/2)*cell,MID+(Math.floor(i/cols)-(rows-1)/2)*cell),s:cell*(BOX?.76:.72)};};
// a jittered lattice, dealt out in a random order: a pile that never puts one unit on another
const cells=Array.from({length:11*13},(_,k)=>k).sort((a,b)=>Math.sin(a*91.7)-Math.sin(b*91.7));
const QUEUE={cell:72,base:1390};
// ---- the verbs: what each one does with the units. `t` is the time since its scene began.
const shareCols=c=>c.n<=12?Math.min(5,c.n):10;
const VERBS={
  ...Object.fromEntries(SET_VERBS.map(verb=>[verb,()=>hide])),
  count:(c,i,t)=>{if(i>=c.n)return hide;const g=grid(i,c.n,c.cols);return unit(g.p,t>i*.008?g.s:1,'base',{o:t>i*.008?1:0});},
  gap:(c,i)=>{if(i>=c.n)return hide;const g=grid(i,c.n,c.cols);return i<c.have?unit(g.p,g.s):unit(g.p,g.s,'bad',{o:0});},
  flood:(c,i,t)=>{if(c.tags){const n=c.tags.length,per=14,k=Math.floor(i/n),st=i%n;if(k>=per||i>=c.n)return hide;
      const u=((k/per)+t*.16+st*.03)%1,from=[540+(st-(n-1)/2)*330,800],to=[540,1430],bend=Math.sin(u*Math.PI)*(st-(n-1)/2)*60;
      return unit(at(L(from[0],to[0],Math.pow(u,1.6))+bend+(J[i][0]-.5)*46,L(from[1]+90,to[1]-90,u),(J[i][1]-.5)*60),46,st===n-1?'bad':'base',{o:Math.min(1,Math.min(u,1-u)*9),r:[.3+u*2,u*3+J[i][2],0]});}
    if(i>=c.n)return hide;const j=J[i],go=t>Math.pow(j[3],.9)*1.6;if(!go){const g=grid(i,c.n,c.cols);return unit(g.p,g.s);}
    const turn=t*(.34+j[1]*.22), ring=170+Math.sqrt(j[0])*470, a=j[2]*Math.PI*2+turn, y=-285+(j[1]-.5)*820+Math.sin(a*1.7+j[3]*6)*50;
    return unit([Math.cos(a)*ring,y,Math.sin(a)*ring*1.15-60],46+j[3]*40,'bad',{e:j[2]>.9?.7:0,r:[a*1.3+j[0]*6,a+j[1]*6,j[2]*3+turn]});},
  fill:(c,i,t)=>{if(i>=c.n)return hide;const g=grid(i,c.n,c.cols);if(i<c.have)return unit(g.p,g.s);const k=i-c.have;return t>.25+k*.06?unit(g.p,g.s,'good',{e:.3}):unit(at(1180,MID+(k%9-4)*70),g.s,'good',{o:0});},
  share:(c,i,t)=>{if(i>=c.n)return hide;const g=grid(i,c.n,shareCols(c));if(i<c.lit&&t>.15+i*.012)return unit(g.p,g.s,'good',{e:.25});return i<(c.was??0)?unit(g.p,g.s,'bad',{e:.35,o:.75}):unit(g.p,g.s,'base',{o:.2});},
  // work waiting in front of each station: a neat block per station, all of one width, resting on its gate
  queue:(c,i,t)=>{if(i>=c.n)return hide;const st=i%c.stations,k=Math.floor(i/c.stations),per=c.n/c.stations,wide=per>24?3:per>12?2:1,col=W/c.stations,cell=Math.min(110,col*.8/wide,720/Math.ceil(per/wide));
    const x=540+(st-(c.stations-1)/2)*col+(k%wide-(wide-1)/2)*cell,y=QUEUE.base-Math.floor(k/wide)*cell;return t>.1+k*.05+st*.04?unit(at(x,y),cell*.72,'bad',{e:.25}):unit(at(x,500),cell*.72,'bad',{o:0});},
  // the redesigned flow: one straight file through three gates, evenly spaced, never waiting
  line:(c,i,t)=>{if(c.stop!=null){if(i>=4)return hide;const y=gates(c)[c.stop]-70-i*104,u=out(cl((t-.3-i*.18)/.8));return unit(at(c.gates?230:540,L(y-60,y,u)),92,'bad',{o:u});}
    const n=10,step=92;if(i>=n)return hide;const y=((i*step+t*200)%(n*step))+660,edge=Math.min(1,Math.max(0,Math.min(y-660,660+n*step-step-y)/step));return unit(at(c.gates?230:540,y),c.gates?92:68,'good',{e:.3,o:edge});},
  one:(c,i,t)=>c.label?hide:i===0?unit(at(540,MID-60),c.size??300,'good',{e:.3,r:BOX?[.3,t*.45+.5,0]:[0,0,0]}):unit(at(540,MID-60),1,'good',{o:0}),
};
// marks: stations under the queues, checkpoints on the straight flow, empty outlines where units are missing
const bars=Array.from({length:600},()=>{const m=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),new THREE.MeshBasicMaterial({transparent:true,opacity:0}));m.visible=false;s.add(m);return m;});
const frame=(x,y,w,h,c,o,th=4)=>[{x,y:y-h/2,w,h:th,c,o},{x,y:y+h/2,w,h:th,c,o},{x:x-w/2,y,w:th,h,c,o},{x:x+w/2,y,w:th,h,c,o}];
const gates=c=>{const n=c.gates?.length??3;if(c.stop===0)return [1140,1300,1460].slice(0,Math.max(1,n));return n<3?[900+(c.stop?240:0),1300+(c.stop?140:0)].slice(0,Math.max(1,n)):[840,1140,1440].slice(0,n);};
const marks=(c,t)=>{
  if(c.verb==='queue')return Array.from({length:c.stations},(_,k)=>{const col=W/c.stations,x=540+(k-(c.stations-1)/2)*col;return {x,y:QUEUE.base+66,w:col*.7,h:3,c:'base',o:.7};});
  if(c.verb==='line')return gates(c).flatMap(y=>c.gates?[{x:135,y,w:90,h:10,c:'base',o:.6},{x:345,y,w:110,h:10,c:'base',o:.6}]:[{x:540-135,y,w:150,h:8,c:'base',o:.6},{x:540+135,y,w:150,h:8,c:'base',o:.6}]);
  if(c.verb==='gap'||c.verb==='fill'){const out=[];for(let i=c.have;i<c.n;i++){if(c.verb==='fill'&&t>.25+(i-c.have)*.06+.6)continue;const g=grid(i,c.n,c.cols);out.push(...frame(g.p[0]+540,960-g.p[1],g.s,g.s*.76,'bad',.95,3));}return out;}
  return [];};
const labels=Array.from({length:8},()=>{const d=document.createElement('div');d.style.cssText='position:absolute;width:160px;text-align:center;font-weight:600;font-size:44px;opacity:0';world.appendChild(d);return d;});
const tags=c=>c.verb==='flood'&&c.tags?[...c.tags.map((text,k)=>({x:540+(k-(c.tags.length-1)/2)*330,y:712,text,color:'#f5f5f7',pill:1})),...(c.hub?[{x:540,y:1560,text:c.hub,color:C.accent,pill:1}]:[])]:
  c.verb==='queue'?Array.from({length:c.stations},(_,k)=>({x:540+(k-(c.stations-1)/2)*(W/c.stations),y:QUEUE.base+104,text:c.gates?.[k]??String(k+1),color:C.base,line:1,wide:c.gates?W/c.stations*.74:0})):
  c.verb==='line'?gates(c).map((y,k)=>c.gates?{x:710,y:y-48,text:c.gates[k],color:c.stop==null?C.good:k===c.stop?'#f5f5f7':k<c.stop?C.good:'#6e6e73',pill:1,wide:600,big:1}:{x:810,y:y-30,text:'✓',color:C.good}):
  c.verb==='share'&&c.mark&&c.n<=5?Array.from({length:c.lit},(_,k)=>{const g=grid(k,c.n,shareCols(c));return{x:g.p[0]+540,y:960-g.p[1]+g.s*.55,text:c.mark,color:C.good};}):[];
const cl=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)),out=x=>1-Math.pow(1-x,4),io=x=>x<.5?8*x*x*x*x:1-Math.pow(-2*x+2,4)/2,L=(a,b,x)=>a+(b-a)*x;
const texts=scenes.map(c=>{const d=document.createElement('div');d.className='t';
  d.innerHTML=(c.kicker?`<small>${c.kicker}</small>`:'')+`<h1 style="font-size:${c.count!=null?340:(c.size_px??(c.verb==='statement'?148:128))}px">${c.count!=null?0:(c.big??'')}</h1>`+(c.sub?`<p>${c.sub}</p>`:'');stage.appendChild(d);return d;});
const ill=document.createElement('div');ill.className='ill';ill.textContent=S.note;stage.appendChild(ill);ill.style.whiteSpace='nowrap';for(let px=30;px>18&&(ill.style.fontSize=px+'px',ill.scrollWidth>ill.clientWidth+1);px--);
const tmp=new THREE.Color();
const chipRow=document.createElement('div');chipRow.style.cssText='position:absolute;left:40px;right:40px;top:1636px;display:flex;justify-content:center;gap:18px;flex-wrap:nowrap';world.appendChild(chipRow);
const chips=Array.from({length:3},()=>{const d=document.createElement('div');d.style.cssText=`padding:14px 26px;border-radius:40px;color:#86868b;font-weight:500;font-size:36px;white-space:nowrap;opacity:0`;chipRow.appendChild(d);return d;});
const sets=createSets({scene3d:s,stage:world,colors:C,at});sets.prepare(scenes);
const TEXT_BOTTOM=660; // the stage begins below this line
const bottomOf=k=>scenes[k].verb==='statement'?1500:TEXT_BOTTOM;
const bare=w=>w.toLowerCase().replace(/[^a-z0-9%$]/g,'');
const words=(h,q)=>{if(q.count!=null||!q.big)return;const phrase=String(q.accent??'').split(/\s+/).map(bare).filter(Boolean);
  const all=h.textContent.split(/\s+/).map(bare),from=phrase.length?all.findIndex((_,i)=>phrase.every((w,j)=>all[i+j]===w)):-1;let at_=0; // the phrase as it is written, not every word like its words
  h.innerHTML=h.textContent.split('\n').map(line=>line.split(' ').map(w=>{const k=at_++;return `<span class="w${from>=0&&k>=from&&k<from+phrase.length?' hl':''}">${w}</span>`;}).join(' ')).join('\n');};
const fit=()=>texts.forEach((d,k)=>{const h=d.querySelector('h1');if(scenes[k].count==null&&scenes[k].big)h.textContent=scenes[k].big;
  const asked=h.textContent.split('\n').length,drawn=Math.round(h.offsetHeight/parseFloat(h.style.fontSize));if(asked>1&&drawn>asked)h.textContent=h.textContent.replace(/\n/g,' ');for(let px=parseFloat(h.style.fontSize);px>70&&d.offsetTop+d.offsetHeight>bottomOf(k);px-=6)h.style.fontSize=(px-6)+'px';words(h,scenes[k]);if(scenes[k].verb==='statement')d.style.top=(930-d.offsetHeight/2)+'px';});
fit();document.fonts.ready.then(fit);
const state=(n,i,t)=>n<0?hide:VERBS[scenes[n].verb](scenes[n],i,Math.max(0,t-scenes[n].at)+(n?0:2));
// the thing everything piles into: one flat circle
const orb=new THREE.Group();s.add(orb);
const heart=new THREE.Mesh(new THREE.SphereGeometry(.8,48,32),new THREE.MeshBasicMaterial({color:C.accent,toneMapped:false}));orb.add(heart);
const composer=new EffectComposer(r);composer.setSize(1080,1920);composer.addPass(new RenderPass(s,cam));
composer.addPass(new OutputPass());
const veil=document.createElement('div');veil.style.cssText='position:absolute;inset:0;background:#000;z-index:5;opacity:0';stage.appendChild(veil);
const own=k=>k>=0&&k<scenes.length&&(SET_VERBS.includes(scenes[k].verb)||(scenes[k].verb==='one'&&!!scenes[k].label)||scenes[k].verb==='flood'); /* a pile with names is a picture of its own */const cut=k=>k>0&&k<scenes.length&&(own(k)||own(k-1));
const cap=document.createElement('div');cap.style.cssText='position:absolute;left:60px;right:60px;top:1590px;text-align:center;font-size:64px;font-weight:600;line-height:1.22;letter-spacing:-.015em;text-wrap:balance;z-index:6';stage.appendChild(cap);
// a bar of segments says how far the story is
const rail=document.createElement('div');rail.style.cssText='position:absolute;left:80px;right:80px;top:92px;display:flex;gap:12px;z-index:6';stage.appendChild(rail);
const segs=scenes.map(()=>{const d=document.createElement('div');d.style.cssText='flex:1;height:8px;border-radius:4px;background:#2c2c2e';rail.appendChild(d);return d;});
let shown=null;
const cta=document.createElement('div');cta.style.cssText=`position:absolute;left:0;right:0;top:1500px;text-align:center;opacity:0;z-index:6`;const last=scenes[scenes.length-1];
cta.dataset.k='cta';cta.innerHTML=`<span style="display:inline-block;padding:26px 48px;border-radius:99px;background:${C.accent};color:#fff;font-size:38px;font-weight:600">${last.cta??''}</span>`;world.appendChild(cta);
// a caption ends at punctuation, or else at a word a reader can stop on: never after an article or a preposition
const WEAK=new Set('a an the of to in on for with and or but can is are its per each before after than so as at by from that this your you it'.split(' '));
const split=say=>say.split(/(?<=[,.;:?!])\s+/).flatMap(clause=>{let w=clause.split(' ');const out=[];
  while(w.length>6){let n=Math.ceil(w.length/Math.ceil(w.length/5));while(n>3&&WEAK.has(w[n-1].toLowerCase()))n--;out.push(w.slice(0,n));w=w.slice(n);}out.push(w);return out;});
// where in time a share of a line is said: over its stretches of voice when the render measured them, else evenly
const when=(q,share)=>{const spans=q.speech?.length?q.speech:[[q.voice[0],q.voice[0]+q.voice[1]]];const all=spans.reduce((n,[a,b])=>n+b-a,0);let left=share*all;
  for(const [a,b] of spans){if(left<=b-a)return a+left;left-=b-a;}return spans[spans.length-1][1];};
const pages=scenes.flatMap(q=>{const parts=split(q.say),total=parts.reduce((n,p)=>n+p.join(' ').length+1,0);let i=0;
  return parts.map(p=>{const size=p.join(' ').length+1,page={a:when(q,i/total+1e-4),b:when(q,(i+size)/total),text:p.join(' '),scene:q,from:i/total,share:size/total};i+=size;return page;});});
let cloud=false;
window.seek=t=>{
  const page=pages.find(p=>t>=p.a-.05&&t<p.b+.15);
  if(page!==shown){shown=page;cap.innerHTML=page?page.text.split(' ').map(w=>`<span>${w}</span>`).join(' '):'';cap.style.fontSize='64px';for(let px=64;px>48&&cap.offsetHeight>px*2.6;px-=2)cap.style.fontSize=(px-2)+'px';}
  if(page){const list=page.text.split(' '),size=list.reduce((m,w)=>m+w.length+1,0);let seen=0;
    // the share of this page already said at this instant, measured in time of voice
    let lo=0,hi=1;for(let k=0;k<12;k++){const mid=(lo+hi)/2;if(when(page.scene,page.from+mid*page.share)<t)lo=mid;else hi=mid;}const spoken=lo*size;
    [...cap.children].forEach((el,i)=>{const from=seen;seen+=list[i].length+1;el.style.color=spoken>=seen?'#f5f5f7':spoken>=from?C.accent:'#6e6e73';});}
  cta.style.opacity=last.cta?out(cl((t-last.at-1.2)/.5)):0;
  let n=0;while(n<scenes.length-1&&t>=scenes[n+1].at)n++;const c=scenes[n],since=t-c.at;
  segs.forEach((d,k)=>{d.style.background=k<n?'#86868b':k===n?C.accent:'#2c2c2e';});
  texts.forEach((d,k)=>{const q=scenes[k],end=k+1<scenes.length?scenes[k+1].at:1e9,i=k===n?out(cl((t-q.at+(k?0:.4))/.4)):0,o=cl((t-end+.22)/.22);d.style.opacity=i*(1-o);d.style.transform=`translateY(${(1-i)*24}px)`;d.querySelectorAll('.w').forEach((w,j)=>{const u=out(cl((t-q.at-(k?.12:0)-j*.09)/.45));w.style.opacity=u;w.style.transform=`translateY(${(1-u)*34}px)`;});});
  if(c.count!=null)texts[n].querySelector('h1').textContent=Math.round(c.count*out(cl((since+(n?0:2))/1.4)))+(c.suffix||'');
  U.forEach((m,i)=>{const b=state(n,i,t),a=n?state(n-1,i,c.at):hide,p=n&&!cut(n)?io(cl((since-J[i][3]*.25)/.65)):1;
    const av=a.o>.05,bv=b.o>.05,from=av?a:b,to=bv?b:a; // a unit that appears or leaves does it in its place
    m.position.set(L(from.p[0],to.p[0],p),L(from.p[1],to.p[1],p),L(from.p[2],to.p[2],p));m.rotation.set(L(from.r[0],to.r[0],p),L(from.r[1],to.r[1],p),L(from.r[2],to.r[2],p));
    const sc=L(from.s,to.s,p),op=L(a.o,b.o,p);m.scale.setScalar(Math.max(sc,.001));m.material.opacity=op;m.visible=op>.02&&sc>1.5;m.material.depthWrite=op>.6;
    m.material.color.set(C[from.c]).lerp(tmp.set(C[to.c]),p);});
  const g=marks(c,since),on=out(cl(since/.5));const clear=c.verb==='gap'&&n&&scenes[n-1].verb==='flood'?out(cl((since-.75)/.4)):on;bars.forEach((m,k)=>{const q=g[k];m.visible=!!q;if(q){m.position.set(q.x-540,960-q.y,0);m.scale.set(q.w,q.h,1);m.material.color.set(C[q.c]);m.material.opacity=q.o*clear;}});
  const tg=tags(c);labels.forEach((d,k)=>{const q=tg[k];d.style.opacity=q?(c.verb==='share'?out(cl((since-.8)/.4)):on):0;if(q){d.textContent=q.text;d.style.color=q.color;d.style.left=(q.x-80)+'px';d.style.top=(q.line?QUEUE.base+108:q.y)+'px';d.style.cssText+=q.pill?';width:290px;margin-left:-65px;font-size:36px;padding:12px 0;border-radius:40px;background:#1c1c1e':';width:160px;margin-left:0;font-size:44px;padding:0;background:none';d.style.lineHeight=q.line?'44px':'';if(q.wide){d.style.fontSize=q.big?'52px':'34px';d.style.width=q.wide+'px';d.style.marginLeft=(160-q.wide)/2+'px';if(q.big){d.style.padding='20px 0';d.style.borderRadius='56px';d.style.border='';}else d.style.border='';}else d.style.border='';d.style.whiteSpace=q.wide?'nowrap':'normal';
    for(let px=parseFloat(d.style.fontSize);px>18&&d.scrollWidth>d.clientWidth+1;px-=2)d.style.fontSize=(px-2)+'px';}});
  cloud=c.verb==='flood';
  orb.visible=c.verb==='flood';
  if(orb.visible){const q=out(cl(since/.6));orb.position.set(0,c.tags?-470:-285,0);orb.scale.setScalar(Math.max(.01,(c.tags?64:92)*q));}
  const ends=n+1<scenes.length?scenes[n+1].at-t:9;veil.style.opacity=Math.max(cut(n)?1-cl(since/.28):0,cut(n+1)?1-cl(ends/.24):0);
  sets.seek(n,since);chipRow.style.top=c.verb==='line'?'1575px':'1632px';
  chips.forEach((d,k)=>{const text=(c.chips??[])[k],on=text?out(cl((since-.5-k*.22)/.35)):0;d.style.opacity=on;d.style.transform=`translateY(${(1-on)*24}px)`;if(text)d.textContent=text;});
  // one camera move a scene at most: a push in, a dolly zoom, or the focus that arrives
  let fov=FOV,far=DIST;
  // the words of these verbs are laid on the screen over the 3D objects: the camera stays, or they would come apart
  const move=['queue','line','stack','bars','chart','gap','fill','steps','one','versus','lanes','status','bento'].includes(c.verb)?null:c.camera;const length=(n+1<scenes.length?scenes[n+1].at:since+c.at+3)-c.at;
  if(move==='push')far=DIST*L(1.03,.98,io(cl(since/length)));
  cam.fov=fov;cam.position.z=far;cam.updateProjectionMatrix();
  composer.render();};
// pairs of solid units that sit on each other, in pixels: the check of precision
window.overlaps=()=>{if(cloud)return 0;const v=U.filter(m=>m.visible&&m.material.opacity>.5);let found=0;
  for(let i=0;i<v.length;i++)for(let j=i+1;j<v.length;j++){const a=v[i],b=v[j],dx=Math.abs(a.position.x-b.position.x),dy=Math.abs(a.position.y-b.position.y),w=(a.scale.x+b.scale.x)/2;
    if(BOX?(dx<w*.98&&dy<w*.76*.98):Math.hypot(dx,dy)<w*.98)found++;}  // a headline that reaches the stage counts too
  texts.forEach((d,k)=>{if(+d.style.opacity>.5&&d.offsetTop+d.offsetHeight>bottomOf(k)+20)found++;});
  return found;};
window.seek(window.__timelines['atom-cards'].time());window.__cardsReady=true;
