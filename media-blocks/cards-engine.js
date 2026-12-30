// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 GLYFO LABS LLC
// One stage, one set of units. A scene card says which VERB lays them out; the engine moves them from the last layout to the next.
import * as THREE from './three.module.min.js';
import {RoundedBoxGeometry} from './RoundedBoxGeometry.js';
import {RoomEnvironment} from './RoomEnvironment.js';
const S=window.__cards, th=S.theme, scenes=S.scenes, N=S.units, stage=document.getElementById('root');
stage.style.background=th.bg;
const r=new THREE.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});r.setSize(1080,1920);r.toneMapping=THREE.ACESFilmicToneMapping;stage.prepend(r.domElement);
const s=new THREE.Scene();s.background=new THREE.Color(th.bg);s.environment=new THREE.PMREMGenerator(r).fromScene(new RoomEnvironment(),.04).texture;s.environmentIntensity=.25;
// Front-on camera in pixels: what is centred in the numbers is centred on the screen.
const cam=new THREE.OrthographicCamera(-540,540,960,-960,1,6000);cam.position.set(0,0,3000);
const key=new THREE.DirectionalLight(0xffffff,2.2);key.position.set(-5,8,10);s.add(key);
const rim=new THREE.DirectionalLight(new THREE.Color(th.rim),1.8);rim.position.set(-10,3,-4);s.add(rim);
// every unit is 1 px wide: a layout gives its size in pixels. A box keeps one slight turn so that it reads as a solid.
const BOX=th.shape!=='sphere', geo=BOX?new RoundedBoxGeometry(1,.76,.76,4,.09):new THREE.SphereGeometry(.5,40,28);
const U=Array.from({length:N},()=>{const m=new THREE.Mesh(geo,new THREE.MeshPhysicalMaterial({color:0xffffff,roughness:.28,metalness:.2,clearcoat:.8,transparent:true}));s.add(m);return m;});
let seed=9;const rnd=()=>(seed=(seed*16807)%2147483647)/2147483647;const J=U.map(()=>[rnd(),rnd(),rnd(),rnd()]);
const C=th.colors;
// ---- one stage for every layout, in screen pixels: centred at x=540, between the headline and the source note
const MID=1170, W=880, H=940;
const at=(x,y,z=0)=>[x-540,960-y,z];
const hide={p:at(540,2200),s:1,o:0,c:'base',e:0,r:[0,0,0]};
const tilt=BOX?[.22,-.26,0]:[0,0,0];
const unit=(p,s,c='base',o={})=>({p,c,s,o:o.o??1,e:o.e??0,r:o.r??tilt});
const grid=(i,n,cols)=>{const rows=Math.ceil(n/cols),cell=Math.min(W/cols,H/rows);return{p:at(540+(i%cols-(cols-1)/2)*cell,MID+(Math.floor(i/cols)-(rows-1)/2)*cell),s:cell*(BOX?.76:.72)};};
// a jittered lattice, dealt out in a random order: a pile that never puts one unit on another
const cells=Array.from({length:11*13},(_,k)=>k).sort((a,b)=>Math.sin(a*91.7)-Math.sin(b*91.7));
const QUEUE={cell:72,base:1440};
// ---- the verbs: what each one does with the units. `t` is the time since its scene began.
const VERBS={
  count:(c,i,t)=>{if(i>=c.n)return hide;const g=grid(i,c.n,c.cols);return unit(g.p,t>i*.008?g.s:1,'base',{o:t>i*.008?1:0});},
  gap:(c,i)=>{if(i>=c.n)return hide;const g=grid(i,c.n,c.cols);return i<c.have?unit(g.p,g.s):unit(g.p,g.s,'bad',{o:0});},
  flood:(c,i,t)=>{if(i>=c.n)return hide;const j=J[i],go=t>Math.pow(j[3],.8)*1.8;if(!go){const g=grid(i,c.n,c.cols);return unit(g.p,g.s);}
    const k=cells[i],cell=84;return unit(at(540+(k%11-5)*cell+(j[0]-.5)*14,MID+(Math.floor(k/11)-6)*79+(j[1]-.5)*14),34+j[2]*30,'bad',{r:[j[0]*3,j[1]*3+t*.3,j[2]*2]});},
  fill:(c,i,t)=>{if(i>=c.n)return hide;const g=grid(i,c.n,c.cols);if(i<c.have)return unit(g.p,g.s);const k=i-c.have;return t>.25+k*.06?unit(g.p,g.s,'good',{e:.3}):unit(at(1180,MID+(k%9-4)*70),g.s,'good',{o:0});},
  share:(c,i,t)=>{if(i>=c.n)return hide;const g=grid(i,c.n,10);if(i<c.lit&&t>.15+i*.012)return unit(g.p,g.s,'base',{e:.25});return i<(c.was??0)?unit(g.p,g.s,'bad',{e:.35,o:.75}):unit(g.p,g.s,'base',{o:.2});},
  // work waiting in front of each station: a neat block per station, all of one width, resting on its gate
  queue:(c,i,t)=>{if(i>=c.n)return hide;const st=i%c.stations,k=Math.floor(i/c.stations),per=c.n/c.stations,wide=per>18?3:2,col=W/c.stations,cell=Math.min(QUEUE.cell,col*.8/wide);
    const x=540+(st-(c.stations-1)/2)*col+(k%wide-(wide-1)/2)*cell,y=QUEUE.base-Math.floor(k/wide)*cell;return t>.1+k*.05+st*.04?unit(at(x,y),cell*.72,'bad',{e:.25}):unit(at(x,500),cell*.72,'bad',{o:0});},
  // the redesigned flow: one straight file through three gates, evenly spaced, never waiting
  line:(c,i,t)=>{const n=10,step=104;if(i>=n)return hide;const y=((i*step+t*200)%(n*step))+660,edge=Math.min(1,Math.max(0,Math.min(y-660,660+n*step-step-y)/step));return unit(at(540,y),68,'good',{e:.3,o:edge});},
  one:(c,i,t)=>i===0?unit(at(540,MID-60),c.size??300,'good',{e:.3,r:BOX?[.3,t*.45+.5,0]:[0,0,0]}):unit(at(540,MID-60),1,'good',{o:0}),
};
// marks: stations under the queues, checkpoints on the straight flow, empty outlines where units are missing
const bars=Array.from({length:600},()=>{const m=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),new THREE.MeshBasicMaterial({transparent:true,opacity:0}));m.visible=false;s.add(m);return m;});
const frame=(x,y,w,h,c,o,th=4)=>[{x,y:y-h/2,w,h:th,c,o},{x,y:y+h/2,w,h:th,c,o},{x:x-w/2,y,w:th,h,c,o},{x:x+w/2,y,w:th,h,c,o}];
const marks=(c,t)=>{
  if(c.verb==='queue')return Array.from({length:c.stations},(_,k)=>{const col=W/c.stations,x=540+(k-(c.stations-1)/2)*col;return frame(x,QUEUE.base+130,col*.78,96,'base',.6);}).flat();
  if(c.verb==='line')return [900,1210,1520].flatMap(y=>[{x:540-135,y,w:150,h:8,c:'base',o:.6},{x:540+135,y,w:150,h:8,c:'base',o:.6}]);
  if(c.verb==='gap'||c.verb==='fill'){const out=[];for(let i=c.have;i<c.n;i++){if(c.verb==='fill'&&t>.25+(i-c.have)*.06+.6)continue;const g=grid(i,c.n,c.cols);out.push(...frame(g.p[0]+540,960-g.p[1],g.s,g.s*.76,'bad',.95,3));}return out;}
  return [];};
const labels=Array.from({length:8},()=>{const d=document.createElement('div');d.style.cssText='position:absolute;width:160px;text-align:center;font-weight:700;font-size:44px;opacity:0';stage.appendChild(d);return d;});
const tags=c=>c.verb==='queue'?Array.from({length:c.stations},(_,k)=>({x:540+(k-(c.stations-1)/2)*(W/c.stations),y:QUEUE.base+104,text:String(k+1),color:C.base})):
  c.verb==='line'?[900,1210,1520].map(y=>({x:540+270,y:y-30,text:'✓',color:C.good})):[];
const cl=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)),out=x=>1-Math.pow(1-x,4),io=x=>x<.5?8*x*x*x*x:1-Math.pow(-2*x+2,4)/2,L=(a,b,x)=>a+(b-a)*x;
const texts=scenes.map(c=>{const d=document.createElement('div');d.className='t';const col=C[c.tone||'base'];
  d.innerHTML=(c.kicker?`<small style="color:${col}">${c.kicker}</small>`:'')+`<h1 style="font-size:${c.count!=null?360:(c.size_px??160)}px;color:${c.tone?col:'#f5f5f7'}">${c.count!=null?0:c.big}</h1>`+(c.sub?`<p>${c.sub}</p>`:'');stage.appendChild(d);return d;});
const ill=document.createElement('div');ill.className='ill';ill.textContent=S.note;stage.appendChild(ill);
const tmp=new THREE.Color();
const TEXT_BOTTOM=610; // the stage begins below this line
const fit=()=>texts.forEach(d=>{const h=d.querySelector('h1');for(let px=parseFloat(h.style.fontSize);px>70&&d.offsetTop+d.offsetHeight>TEXT_BOTTOM;px-=6)h.style.fontSize=(px-6)+'px';});
fit();document.fonts.ready.then(fit);
const state=(n,i,t)=>n<0?hide:VERBS[scenes[n].verb](scenes[n],i,Math.max(0,t-scenes[n].at)+(n?0:2));
// the agent stays in its own place above the pile: it pulses and never covers a unit
const orb=new THREE.Mesh(new THREE.SphereGeometry(1,48,48),new THREE.MeshStandardMaterial({color:C.accent,emissive:C.accent,emissiveIntensity:2.2}));
const halo=new THREE.Mesh(new THREE.SphereGeometry(1.7,48,48),new THREE.MeshBasicMaterial({color:C.accent,transparent:true,opacity:.18,blending:THREE.AdditiveBlending,depthWrite:false}));orb.add(halo);s.add(orb);
const cap=document.createElement('div');cap.style.cssText='position:absolute;left:80px;right:80px;top:1718px;text-align:center;font-size:46px;font-weight:600;line-height:1.2';stage.appendChild(cap);
const cta=document.createElement('div');cta.style.cssText=`position:absolute;left:0;right:0;top:1500px;text-align:center;opacity:0`;const last=scenes[scenes.length-1];
cta.innerHTML=`<span style="display:inline-block;padding:26px 48px;border-radius:99px;background:${C.base};color:#0b0b0f;font-size:40px;font-weight:700">${last.cta??''}</span>`;stage.appendChild(cta);
// a caption ends at punctuation, or else at a word a reader can stop on: never after an article or a preposition
const WEAK=new Set('a an the of to in on for with and or but can is are its per each before after than so as at by from that this your you it'.split(' '));
const split=say=>say.split(/(?<=[,.;:?!])\s+/).flatMap(clause=>{let w=clause.split(' ');const out=[];
  while(w.length>7){let n=Math.ceil(w.length/Math.ceil(w.length/6));while(n>2&&WEAK.has(w[n-1].toLowerCase()))n--;out.push(w.slice(0,n));w=w.slice(n);}out.push(w);return out;});
const pages=scenes.flatMap(q=>{const parts=split(q.say),total=parts.reduce((n,p)=>n+p.length,0),[from,len]=q.voice;let i=0;
  return parts.map(p=>{const page={a:from+len*i/total,b:from+len*(i+p.length)/total,text:p.join(' ')};i+=p.length;return page;});});
window.seek=t=>{
  const page=pages.find(p=>t>=p.a-.05&&t<p.b+.15);cap.textContent=page?page.text:'';
  cta.style.opacity=last.cta?out(cl((t-last.at-1.2)/.5)):0;
  let n=0;while(n<scenes.length-1&&t>=scenes[n+1].at)n++;const c=scenes[n],since=t-c.at;
  texts.forEach((d,k)=>{const q=scenes[k],end=k+1<scenes.length?scenes[k+1].at:1e9,i=k===n?out(cl((t-q.at+(k?0:.4))/.4)):0,o=cl((t-end+.22)/.22);d.style.opacity=i*(1-o);d.style.transform=`translateY(${(1-i)*55}px) scale(${L(1.07,1,i)})`;});
  if(c.count!=null)texts[n].querySelector('h1').textContent=Math.round(c.count*out(cl((since+(n?0:2))/1.4)))+(c.suffix||'');
  U.forEach((m,i)=>{const b=state(n,i,t),a=n?state(n-1,i,c.at):hide,p=n?io(cl((since-J[i][3]*.25)/.65)):1;
    const av=a.o>.05,bv=b.o>.05,from=av?a:b,to=bv?b:a; // a unit that appears or leaves does it in its place
    m.position.set(L(from.p[0],to.p[0],p),L(from.p[1],to.p[1],p),L(from.p[2],to.p[2],p));m.rotation.set(L(from.r[0],to.r[0],p),L(from.r[1],to.r[1],p),L(from.r[2],to.r[2],p));
    const sc=L(from.s,to.s,p),op=L(a.o,b.o,p);m.scale.setScalar(Math.max(sc,.001));m.material.opacity=op;m.visible=op>.02&&sc>1.5;m.material.depthWrite=op>.6;
    m.material.color.set(C[from.c]).lerp(tmp.set(C[to.c]),p);m.material.emissive.copy(m.material.color);m.material.emissiveIntensity=L(a.e,b.e,p);});
  const g=marks(c,since),on=out(cl(since/.5));bars.forEach((m,k)=>{const q=g[k];m.visible=!!q;if(q){m.position.set(q.x-540,960-q.y,0);m.scale.set(q.w,q.h,1);m.material.color.set(C[q.c]);m.material.opacity=q.o*on;}});
  const tg=tags(c);labels.forEach((d,k)=>{const q=tg[k];d.style.opacity=q?on:0;if(q){d.textContent=q.text;d.style.color=q.color;d.style.left=(q.x-80)+'px';d.style.top=q.y+'px';}});
  orb.visible=c.verb==='flood';if(orb.visible){const a=out(cl(since/.45));orb.position.set(0,960-590,0);orb.scale.setScalar(Math.max(.01,34*a*(1+.1*Math.sin(since*9))));}
  r.render(s,cam);};
// pairs of solid units that sit on each other, in pixels: the check of precision
window.overlaps=()=>{const v=U.filter(m=>m.visible&&m.material.opacity>.5);let found=0;
  for(let i=0;i<v.length;i++)for(let j=i+1;j<v.length;j++){const a=v[i],b=v[j],dx=Math.abs(a.position.x-b.position.x),dy=Math.abs(a.position.y-b.position.y),w=(a.scale.x+b.scale.x)/2;
    if(BOX?(dx<w*.98&&dy<w*.76*.98):Math.hypot(dx,dy)<w*.98)found++;}  // a headline that reaches the stage counts too
  for(const d of texts)if(+d.style.opacity>.5&&d.offsetTop+d.offsetHeight>TEXT_BOTTOM+20)found++;
  return found;};
window.seek(window.__timelines['atom-cards'].time());window.__cardsReady=true;
