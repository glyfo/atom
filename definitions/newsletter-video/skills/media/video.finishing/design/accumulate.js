// Recipe "accumulate": something piles up and carries a flaw. Everything about a story comes from the scene's `drawn`; nothing about a subject is written here.
import * as THREE from './three.module.min.js';
const F=window.__finish, tl=window.__timelines["atom-newsletter-video"], ACCENT=F.accent;
const clamp=x=>Math.max(0,Math.min(1,x)), out=x=>1-Math.pow(1-clamp(x),3), inout=x=>{x=clamp(x);return x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2;};
const esc=x=>String(x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function mount(S,section,start,D){
section.classList.remove('split-editorial','has-image','evidence-card','hero-image');section.classList.add('g-drawn');
const headline=(section.querySelector('.headline')||{textContent:''}).textContent.trim();
section.querySelector('.image-layer').innerHTML='';section.querySelector('.shade').style.display='none';
const box=section.querySelector('.content');
box.innerHTML=`<div class="nt"><p class="k">${esc(S.kicker)}</p><h2>${esc(headline)}</h2><canvas></canvas><div class="count"><b>0</b><span></span></div><div class="stamp" data-overlay>${esc(S.stamp)}</div><p class="note">Illustration</p></div>`;
// ---- objects: the shapes a director may choose
const OBJECTS={
  note:{w:4.2,h:2.8,t:.1,paper:'#f4f1ea',side:0xcfc9bb,ink:'#141a28',tag:'#8a93a8'},
  mail:{w:4.4,h:2.7,t:.14,paper:'#eef4ff',side:0xbfcbe0,ink:'#101a33',tag:'#5b77b8',flap:true},
  box:{w:3.6,h:2.8,t:.52,paper:'#c9975f',side:0xa97b48,ink:'#141a28',tag:'#6b6f7c',label:true}};
const O=OBJECTS[S.object];
function fit(g,text,size,max,weight){let s=size;do{g.font=`${weight} ${s}px Inter, Arial`;if(g.measureText(text).width<=max)break;s-=2;}while(s>20);}
function face(tag,lines,kind){const c=document.createElement('canvas'),W=768,H=Math.round(768*O.h/O.w);c.width=W;c.height=H;const g=c.getContext('2d');
  const bad=kind==='bad', sum=kind==='sum';
  g.fillStyle=bad?ACCENT:sum?'#fff3d6':O.paper;g.fillRect(0,0,W,H);
  let x=48,y=0,w=W-96;
  if(O.label&&!sum){g.strokeStyle='rgba(70,40,10,.35)';g.lineWidth=34;g.beginPath();g.moveTo(W/2,0);g.lineTo(W/2,H);g.stroke();g.fillStyle=bad?ACCENT:'#fbfaf6';g.fillRect(60,60,W-120,H-120);x=100;y=44;w=W-200;}
  if(O.flap&&!sum){g.strokeStyle=bad?'rgba(60,10,0,.35)':'rgba(60,90,160,.28)';g.lineWidth=6;g.beginPath();g.moveTo(0,0);g.lineTo(W/2,H*.34);g.lineTo(W,0);g.stroke();y=H*.2;}
  g.fillStyle=bad?'#3a0f05':O.tag;fit(g,tag,60,w,800);g.fillText(tag,x,y+86);
  g.fillStyle=bad?'#1a0601':O.ink;lines.forEach((line,i)=>{fit(g,line,88,w,800);g.fillText(line,x,y+200+i*104);});
  const tex=new THREE.CanvasTexture(c);tex.colorSpace=THREE.SRGBColorSpace;tex.anisotropy=8;return tex;}
function solid(tex,w,h,t){const side=new THREE.MeshStandardMaterial({color:O.side,roughness:.8}),top=new THREE.MeshStandardMaterial({map:tex,roughness:.7});
  const m=new THREE.Mesh(new THREE.BoxGeometry(w,t,h),[side,side,top,side,side,side]);m.castShadow=true;return m;}
// ---- the stage
const canvas=box.querySelector('canvas'),W=1080,H=780;
const r=new THREE.WebGLRenderer({canvas,antialias:true,alpha:true,preserveDrawingBuffer:true});r.setSize(W,H,false);r.outputColorSpace=THREE.SRGBColorSpace;r.shadowMap.enabled=true;r.shadowMap.type=THREE.PCFSoftShadowMap;
const scene=new THREE.Scene(),cam=new THREE.PerspectiveCamera(30,W/H,.1,200);
scene.add(new THREE.HemisphereLight(0xeef3ff,0x141a26,1.5));
const key=new THREE.DirectionalLight(0xffffff,2.4);key.position.set(-5,14,8);key.castShadow=true;key.shadow.mapSize.set(2048,2048);Object.assign(key.shadow.camera,{left:-12,right:12,top:12,bottom:-12});scene.add(key);
const floor=new THREE.Mesh(new THREE.PlaneGeometry(80,80),new THREE.ShadowMaterial({opacity:.5}));floor.rotation.x=-Math.PI/2;floor.receiveShadow=true;scene.add(floor);
const N=S.count, BAD=Math.round(N*.56), step=O.t+.008, height=N*step, pile=[];
for(let i=0;i<N;i++){const bad=i===BAD, it=bad?S.flaw:S.items[i%S.items.length];
  const m=solid(face(it.tag,it.lines,bad?'bad':''),O.w,O.h,O.t);const j=(i*137)%100/100-.5,k=(i*71)%100/100-.5;
  m.userData={x:j*.9,z:k*.6,y:O.t/2+i*step,turn:(j+k)*.5,bad};scene.add(m);pile.push(m);}
let summary=null,mark=null;
if(S.ending.type==='compress'){summary=solid(face(S.ending.tag,S.ending.lines,'sum'),O.w*1.3,O.h*1.3,.1);scene.add(summary);
  mark=new THREE.Mesh(new THREE.PlaneGeometry(O.w*1.1,O.h*.22),new THREE.MeshBasicMaterial({color:ACCENT,transparent:true,opacity:0,depthWrite:false}));mark.rotation.x=-Math.PI/2;scene.add(mark);}
const scan=new THREE.Mesh(new THREE.BoxGeometry(O.w*1.2,.05,O.h*1.3),new THREE.MeshBasicMaterial({color:0x7fc4ff,transparent:true,opacity:0,blending:THREE.AdditiveBlending,depthWrite:false}));scene.add(scan);
const counter=box.querySelector('.count b'), label=box.querySelector('.count span'), stamp=box.querySelector('.stamp');
function draw(){const time=tl.time();if(time<start-.5||time>start+D+.5)return;const p=clamp((time-start)/D), end=S.ending.type;
  const press=end==='compress'?inout((p-.66)/.13):0, pull=end==='pull'?inout((p-.64)/.16):0, bury=end==='bury'?1:0;
  let landed=0,top=0;
  // when the flaw gets buried the pile keeps growing until late; otherwise it is complete at 55%
  const span=bury?.74:.52;
  pile.forEach((m,i)=>{const at=.02+Math.pow(i/N,.82)*span,fall=clamp((p-at)/.09),u=m.userData;if(fall>0)landed++;
    m.visible=fall>0&&press<.98;
    const show=u.bad?out((p-(.02+Math.pow(BAD/N,.82)*span)-.09)/.07):0, lift=u.bad?show*(1-press)*(bury?1-inout((p-.55)/.14):1):0;
    const bounce=(1-out(fall))*1.6;
    m.position.set(u.x*(1-press)*(1-lift)+lift*.6,(u.y+bounce)*(1-press*.93)+lift*height*.45,u.z*(1-press)*(1-lift)+lift*O.h*.8);
    m.rotation.set((1-out(fall))*.6+lift*.35,u.turn*(1-press)*(1-lift),(1-out(fall))*-.35);m.scale.setScalar(1+lift*.12);
    if(u.bad&&pull){m.position.lerp(new THREE.Vector3(0,height+1.6,O.h*.7),pull);m.rotation.set(.35+pull*.75,0,0);m.scale.setScalar(1.12+pull*.45);}
    if(bury&&u.bad){const inside=inout((p-.72)/.15);m.material[2].emissive.set(ACCENT).multiplyScalar(inside*.35);m.position.x+=inside*O.w*.55;m.position.z+=inside*O.h*.45;}
    if(fall>=1&&press<.5)top=Math.max(top,u.y);});
  const reading=S.reread&&p>.14&&p<.56, cycle=((p-.14)/.11)%1;scan.visible=reading;scan.position.y=cycle*(top+.2);scan.material.opacity=reading?.55*Math.sin(Math.PI*cycle):0;
  if(summary){const s=out((p-.72)/.12);summary.visible=s>0;summary.position.set(0,.3+(1-s)*3,0);summary.rotation.set((1-s)*-.6,-.06,0);summary.scale.setScalar(.6+.4*s);
    const hl=out((p-.83)/.08);mark.position.set(0,summary.position.y+.06,O.h*1.3*((200+S.ending.highlight*104-30)/(768*O.h/O.w)-.5));mark.rotation.z=.06;mark.material.opacity=hl*.5;mark.scale.x=Math.max(.001,hl);}
  counter.textContent=press>.5?'1':String(landed);label.textContent=press>.5?S.ending.counter:S.counter;
  const st=out((p-.85)/.07);stamp.style.opacity=st;stamp.style.transform=`translateX(-50%) rotate(-4deg) scale(${1.5-.5*st})`;window.__drawn=(window.__drawn||0)+1;
  // the camera frames what there is: the pile, and the card that matters wherever it is. No size is written for any object
  const points=[];
  const corners=(x,y,z,w,h)=>{for(const sx of [-.5,.5])for(const sz of [-.5,.5])points.push(new THREE.Vector3(x+sx*w,y,z+sz*h));};
  const rest=press>.5;
  if(!rest){corners(0,0,0,O.w*1.15,O.h*1.15);corners(0,Math.max(top,step*5),0,O.w*1.15,O.h*1.15);const room=1.7*(1-out((p-span-.06)/.1));if(room>0)corners(0,Math.max(top,step*5)+room,0,O.w*1.15,O.h*1.15);}
  const flaw=pile[BAD];
  if(flaw.visible&&!rest){flaw.updateMatrixWorld();for(const sx of [-.5,.5])for(const sz of [-.5,.5])points.push(new THREE.Vector3(sx*O.w,0,sz*O.h).applyMatrix4(flaw.matrixWorld));}
  if(summary&&summary.visible)corners(0,summary.position.y,0,O.w*1.3*1.08,O.h*1.3*1.08);
  const box=new THREE.Box3().setFromPoints(points), centre=box.getCenter(new THREE.Vector3());
  const az=-.28+p*.42, el=.72, dir=new THREE.Vector3(Math.sin(az)*Math.cos(el),Math.sin(el),Math.cos(az)*Math.cos(el));
  let near=2, far=120;
  for(let n=0;n<22;n++){const dist=(near+far)/2;cam.position.copy(centre).addScaledVector(dir,dist);cam.lookAt(centre);cam.updateMatrixWorld();
    const fits=points.every(v=>{const q=v.clone().project(cam);return Math.abs(q.x)<.82&&q.y<.50&&q.y>-.82;});if(fits)far=dist;else near=dist;}
  cam.position.copy(centre).addScaledVector(dir,far);cam.lookAt(centre);
  r.render(scene,cam);}
const previous=tl.eventCallback('onUpdate');tl.eventCallback('onUpdate',()=>{if(previous)previous();draw();});draw();
}
let total=0;
const sections=[...document.querySelectorAll('.scene')];
F.durations.forEach((d,i)=>{if(F.drawn[i])mount(F.drawn[i],sections[i],total,d);total+=d;});
