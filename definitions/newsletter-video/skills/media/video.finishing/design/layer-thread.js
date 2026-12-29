// The story thread: one ticket that the viewer follows. It fails in the first second, waits while the work is redesigned and ends approved.
// Scenes that draw their own graphic (a figure, the steps, the notes) keep their space; in the steps the ticket is turned back once and then passes.
(()=>{
const F=window.__finish, T=F.thread, tl=window.__timelines["atom-newsletter-video"], root=document.getElementById('root');
if(!T)return;
const scenes=[...document.querySelectorAll('.scene')];
let total=0; const starts=F.durations.map(d=>{const s=total;total+=d;return s;});
const esc=x=>String(x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const card=document.createElement('div'); card.className='thread';
card.innerHTML=`<small>${esc(T.label)}<em>${esc(T.note)}</em></small><p class="v ok">${esc(T.right)}</p><p class="v bad">${esc(T.wrong)}</p><b class="stamp s-flawed">✕</b><b class="stamp s-checking">…</b><b class="stamp s-approved">✓</b>`;
root.appendChild(card);
const q=x=>card.querySelector(x);
tl.set(card,{opacity:0},0);
let shown=null;
scenes.forEach((s,i)=>{
  const a=starts[i], state=T.states[i]||shown, own=s.matches('.g-figure,.g-flow,.closing-frame')||!!F.drawn[i]||!!s.querySelector('.metric,.steps');
  if(own){tl.set(card,{opacity:0},a);return;}
  tl.fromTo(card,{opacity:0,y:-60,rotate:-4},{opacity:1,y:0,rotate:i%2?1.5:-1.5,duration:.4,ease:'back.out(1.8)',immediateRender:false},a+(i===0?0:.15));
  tl.set(card,{attr:{'data-state':state}},a+(i===0?.9:.2));
  if(i===0){ // yesterday's right answer, struck and replaced before the first second ends
    tl.set(q('.ok'),{display:'block'},0);tl.set(q('.bad'),{display:'none'},0);tl.set(card,{opacity:1},0);
    tl.set(q('.ok'),{display:'none'},.9);tl.set(q('.bad'),{display:'block'},.9);
    tl.fromTo(card,{x:-14},{x:0,duration:.35,ease:'elastic.out(1,.3)',immediateRender:false},.9);
  }else{const good=state==='approved';tl.set(q('.ok'),{display:good?'block':'none'},a);tl.set(q('.bad'),{display:good?'none':'block'},a);}
  tl.fromTo(q('.s-'+state),{scale:2.6,opacity:0},{scale:1,opacity:1,duration:.3,ease:'power4.in',immediateRender:false},a+(i===0?.9:.55));
  shown=state;
});
// in the steps, the second stage turns the ticket back: the flaw is caught where it happens, and the line goes on
scenes.forEach((s,i)=>{
  const rows=[...s.querySelectorAll('.flow .row')]; if(rows.length<3)return;
  const a=starts[i], d=F.durations[i], node=rows[1].querySelector('.card'), tag=document.createElement('i');
  tag.className='caught'; tag.textContent='✕ '+T.wrong; node.appendChild(tag);
  tl.fromTo(tag,{scale:2,opacity:0},{scale:1,opacity:1,duration:.25,ease:'power4.in',immediateRender:false},a+d*.42);
  const ok=rows[1].querySelector('.ok');tl.set(ok,{opacity:0},a+d*.42);tl.set(ok,{opacity:1},a+d*.92);
  tl.fromTo(node,{x:-18},{x:0,duration:.45,ease:'elastic.out(1,.3)',immediateRender:false},a+d*.42);
  tl.to(tag,{opacity:0,duration:.2},a+d*.92);
});
// the closing card carries the solved ticket on its picture
const thumb=root.querySelector('.closing-frame .thumb'), end=scenes.length-1;
if(thumb){const done=document.createElement('div');done.className='solved';done.textContent='✓ '+T.right;thumb.appendChild(done);
  tl.fromTo(done,{scale:2.2,opacity:0},{scale:1,opacity:1,duration:.35,ease:'power4.in',immediateRender:false},starts[end]+.7);}
tl.seek(0);
})();
