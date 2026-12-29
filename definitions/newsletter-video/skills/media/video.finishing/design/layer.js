// The finishing layer of a composition: captions, motion, the figure and process graphics and the end card. Every move is a tween of the one paused timeline,
// so a frame is always the same. What differs between videos comes in window.__finish (from the composition profile and the production), never from here.
(()=>{
const F=window.__finish, tl=window.__timelines["atom-newsletter-video"], root=document.getElementById('root'), V=F.variant, T=F.texts;
const esc=x=>String(x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const el=(tag,cls,html,parent)=>{const e=document.createElement(tag);e.className=cls;if(html)e.innerHTML=html;(parent||root).appendChild(e);return e;};
const ico=p=>`<svg viewBox="0 0 24 24"><path d="${p}"/></svg>`;
const scenes=[...document.querySelectorAll('.scene')];
// a look is a whole art direction of its own (style.css, `.look-<name>`); the colours of all of them are the brand's
if(V.look)root.classList.add('look','look-'+V.look);
let total=0; const starts=F.durations.map(d=>{const s=total;total+=d;return s;});
const norm=x=>String(x).toLowerCase().replace(/[^a-z0-9%áéíóúñü]/g,'');
const heard=(test,from,to,fallback)=>{const w=F.words.find(w=>w.start>=from-.3&&w.start<to&&test(norm(w.word)));return w?w.start:fallback;};
const blurIn={yPercent:70,opacity:0,filter:'blur(14px)'}, sharp={yPercent:0,opacity:1,filter:'blur(0px)',ease:'power3.out'};
const split=h=>{h.innerHTML=h.textContent.trim().split(/\s+/).map(w=>`<span class="w"><i>${esc(w)}</i></span>`).join(' ');return [...h.querySelectorAll('.w i')];};

scenes.forEach((s,i)=>{
  const a=starts[i], d=F.durations[i];
  const head=s.querySelector('.headline:not(.is-repeat)');
  if(head&&V.look){ // one move: the headline arrives whole, and is made to fit at the size of the look
    for(let px=parseFloat(getComputedStyle(head).fontSize);px>64&&(head.offsetHeight>px*4.6||head.scrollWidth>head.clientWidth+2);px-=6)head.style.setProperty('font-size',(px-6)+'px','important');
    tl.fromTo(head,{opacity:i===0?.9:0,y:36},{opacity:1,y:0,duration:.6,ease:'power3.out'},a+(i===0?0:.1));}
  else if(head){const w=split(head), said=w.map(x=>norm(x.textContent));let at=-1;
    for(let j=0;j+said.length<=F.words.length;j++){if(F.words[j].start>=a-.6&&F.words[j].start<a+d&&said.every((x,k)=>norm(F.words[j+k].word)===x)){at=j;break;}}
    if(at>=0&&i===0){ // the opening is readable in its first frame: each word lights up as it is said
      w.forEach((x,k)=>{tl.fromTo(x,{opacity:.85,scale:1},{opacity:1,scale:1.05,duration:.14},Math.max(0,F.words[at+k].start-.05));tl.to(x,{scale:1,duration:.2},F.words[at+k].end);});}
    else if(at>=0){w.forEach((x,k)=>tl.fromTo(x,blurIn,{...sharp,duration:.34},Math.max(a,F.words[at+k].start-.08)));}
    else tl.fromTo(w,blurIn,{...sharp,duration:.55,stagger:.07},a+.08);
    const key=[...w].sort((x,y)=>y.textContent.length-x.textContent.length)[0];key.parentNode.classList.add('key');
    tl.fromTo(key.parentNode,{'--mark':0},{'--mark':1,duration:.5,ease:'power2.inOut'},a+.75);}
  const img=s.querySelector('.scene-image:not(.backdrop)');
  if(img){const dir=i%2?1:-1;tl.fromTo(img,{scale:i===0?1.28:1.06,xPercent:-2.2*dir,yPercent:1},{scale:i===0?1.06:1.2,xPercent:2.2*dir,yPercent:-1,duration:d,ease:i===0?'power2.out':'sine.inOut',overwrite:'auto'},a);
    const sweep=el('div','sweep','',s.querySelector('.image-layer'));tl.fromTo(sweep,{xPercent:-160},{xPercent:260,duration:1.5,ease:'power1.inOut'},a+.3);}
  if(i&&V.transition==='wipe'){const band=el('div','wipe','<i></i><i></i>');tl.set(band.children,{visibility:'visible'},a-.25);
    tl.fromTo(band.children,{xPercent:-160,skewX:-14},{xPercent:340,skewX:-14,duration:.46,ease:'power3.inOut',stagger:.05,immediateRender:false},a-.25);tl.set(band.children,{visibility:'hidden'},a+.32);}
  else if(i&&V.transition==='push')tl.fromTo(s,{xPercent:100},{xPercent:0,duration:.45,ease:'power4.inOut',immediateRender:false},a-.02);
  else if(i&&V.transition==='cut'){}
  else if(i&&V.transition==='settle')tl.fromTo(s,{scale:1.025},{scale:1,duration:.9,ease:'power1.out',immediateRender:false},a);
  else if(i)tl.fromTo(s,{scale:1.06,filter:'blur(8px)'},{scale:1,filter:'blur(0px)',duration:.35,ease:'power3.out',immediateRender:false},a);
});

// in a look the scenes with a picture take turns in where the picture and the words are, so no two in a row are alike
if(V.look)scenes.filter(s=>s.matches('.split-editorial,.evidence-card')&&!s.querySelector('.metric,.nt')).forEach((s,k)=>{if(k%2)s.classList.add('alt');});

// a percentage that can be counted
scenes.forEach((s,i)=>{
  const metric=s.querySelector('.metric'), m=F.metrics[i]; if(!metric||!m)return;
  const found=String(m.value).trim().match(/^(\d{1,3})\s*%$/); if(!found||+found[1]>100)return; // another kind of figure keeps its card
  const value=+found[1], a=starts[i], d=F.durations[i], box=s.querySelector('.content');
  const hit=heard(w=>w===norm(m.value)||w===String(value),a,a+d,a+1.4);
  s.classList.add('g-figure');
  if(V.figure==='rule'){ // one numeral and one line that reaches as far as the share
    box.innerHTML=`<div class="fig"><div class="big"><b>${value}%</b></div><p class="label">${esc(m.label)}</p><div class="line"><u></u></div><p class="key"><span>${esc(T.of_every.replace('{n}',value))}</span></p></div>`;
    tl.fromTo(box.querySelector('.big'),{opacity:0,y:40},{opacity:1,y:0,duration:.7,ease:'power3.out'},a);
    tl.fromTo(box.querySelector('.line u'),{width:'0%'},{width:value+'%',duration:1.4,ease:'power2.inOut'},hit);
  }else if(V.figure==='column'){ // the share is a block of the whole height
    box.innerHTML=`<div class="fig"><div class="col"><u></u></div><div class="big"><b>${value}%</b></div><p class="label">${esc(m.label)}</p></div>`;
    tl.fromTo(box.querySelector('.col u'),{height:'0%'},{height:value+'%',duration:1.1,ease:'power4.out'},hit);
    tl.fromTo(box.querySelector('.big'),{opacity:0,x:-60},{opacity:1,x:0,duration:.35,ease:'power4.out'},a);
  }else if(V.figure==='ring'){
    box.innerHTML=`<div class="ringfig"><svg viewBox="0 0 100 100"><circle class="bg" cx="50" cy="50" r="44"/><circle class="fg" cx="50" cy="50" r="44" pathLength="100" stroke-dasharray="100" stroke-dashoffset="100"/></svg><b>${value}%</b></div><p class="ringlabel">${esc(m.label)}</p>`;
    tl.fromTo(box.querySelector('.fg'),{strokeDashoffset:100},{strokeDashoffset:100-value,duration:1.1,ease:'power2.out'},hit);
    tl.fromTo(box.querySelector('.ringfig'),{scale:V.look?.94:.8,opacity:V.look?1:0},{scale:1,opacity:1,duration:.55,ease:'back.out(1.6)'},a+.1);
    tl.fromTo(box.querySelector('.ringlabel'),{opacity:0,y:30},{opacity:1,y:0,duration:.45},a+.5);
  }else{
    box.innerHTML=`<div class="fig"><div class="big"><b>${value}%</b></div><p class="label">${esc(m.label)}</p><div class="grid">${'<i></i>'.repeat(100)}</div><p class="key"><i></i><span>${esc(T.of_every.replace('{n}',value))}</span></p></div>`;
    // a long label pushes the count below its zone: the cells of the grid give it the room
    const fig=box.querySelector('.fig'), count=fig.querySelector('.key');
    for(let h=40;h>=24&&count.offsetTop+count.offsetHeight>fig.clientHeight;h-=2)fig.style.setProperty('--cell',h+'px');
    const cells=[...box.querySelectorAll('.grid i')], lit=cells.slice(100-value), rest=cells.slice(0,100-value);
    lit.forEach(c=>c.classList.add('lit'));
    tl.fromTo(box.querySelector('.label'),{opacity:1,y:30},{opacity:1,y:0,duration:.4},a);
    tl.fromTo(cells,{opacity:.45,scale:.7},{opacity:1,scale:1,duration:.3,ease:'back.out(2)',stagger:.004},a);
    tl.to(rest,{opacity:.28,scale:.82,duration:.5,ease:'power2.inOut',stagger:{each:.004,from:'center'}},hit-.1);
    if(lit.length)tl.to(lit,{backgroundColor:F.accent,boxShadow:'0 0 34px '+F.accent,scale:1.18,duration:.35,ease:'back.out(3)',stagger:Math.min(.09,.6/lit.length)},hit);
    tl.fromTo(box.querySelector('.big'),{opacity:1,scale:.85},{opacity:1,scale:1,duration:.45,ease:'back.out(1.7)'},Math.max(a,hit-.5));
    tl.fromTo(box.querySelector('.key'),{opacity:0,y:24},{opacity:1,y:0,duration:.4},hit+.7);
  }
});

// a process that can be followed
scenes.forEach((s,i)=>{
  const steps=[...s.querySelectorAll('.steps li span')].map(x=>x.textContent); if(!steps.length)return;
  const a=starts[i], d=F.durations[i], box=s.querySelector('.content'), head=s.querySelector('.headline').textContent.trim();
  const icons=['M4 13l2-8h12l2 8v6H4zM4 13h5l1.5 2.5h3L15 13h5','M3 7l9-4 9 4v10l-9 4-9-4zM3 7l9 4 9-4M12 11v10','M5 5h14v15H5zM5 10h14M8 3v4M16 3v4','M4 20l4-1L19 8l-3-3L5 16zM14 7l3 3','M3 11l18-8-8 18-2-8z'];
  s.classList.add('g-flow'); s.querySelectorAll('.three-panel').forEach(e=>e.remove());
  box.innerHTML=`<div class="flow"><h2>${esc(head)}</h2><div class="rail"><u></u></div>${steps.map((n,k)=>`<div class="row"><span class="node">${ico(icons[k===steps.length-1?4:k%4])}</span><div class="card"><small>${esc(T.stage)} ${k+1}</small><b>${esc(n)}</b></div><span class="ok">${ico('M5 12.5l4.5 4.5L19 7')}</span></div>`).join('')}</div>`;
  const rows=[...box.querySelectorAll('.row')], fill=box.querySelector('.rail u');
  // a long step stays in its card: its size comes down until it fits, and only then does it take two lines
  rows.forEach(r=>{const b=r.querySelector('.card b'),over=()=>b.scrollWidth>b.clientWidth+1;
    for(let px=parseFloat(getComputedStyle(b).fontSize);px>40&&over();px-=2)b.style.fontSize=(px-2)+'px';
    if(over()){b.style.setProperty('white-space','normal','important');b.style.lineHeight='1.08';}});
  if(V.steps==='one'){ // one step is on the screen at a time, as it is said
    const each=(d-.6)/rows.length;
    rows.forEach((r,k)=>{const from=k?a+k*each:a;r.insertAdjacentHTML('afterbegin',`<i class="count">${k+1} / ${rows.length}</i>`);
      tl.fromTo(r,{opacity:k?0:1,y:k?50:0},{opacity:1,y:0,duration:.3,ease:'power3.out'},from);if(k+1<rows.length)tl.to(r,{opacity:0,duration:.15},a+(k+1)*each-.1);});
    return;}
  box.querySelector('.rail').style.height=(180*(rows.length-1))+'px';
  let last=a+.5; const at=steps.map(n=>{const wanted=n.split(/\s+/).map(norm).filter(w=>w.length>=3);const x=heard(w=>wanted.includes(w),last,a+d+.3,Math.min(a+d-.6,last+(d-1.4)/steps.length));last=x+.15;return x;});
  tl.fromTo(box.querySelector('h2'),{opacity:1,y:40},{opacity:1,y:0,duration:.45},a);
  tl.fromTo(rows,{opacity:.55,x:80},{opacity:1,x:0,duration:.45,ease:'power3.out',stagger:.07},a);
  rows.forEach((r,k)=>{const card=r.querySelector('.card'),node=r.querySelector('.node'),ok=r.querySelector('.ok'),x=at[k],end=k+1<rows.length?at[k+1]:Math.min(a+d-.25,x+.8);
    if(rows.length>1)tl.to(fill,{height:(k/(rows.length-1))*100+'%',duration:.3,ease:'power2.inOut'},x-.15);
    tl.to(node,{backgroundColor:F.accent,borderColor:F.accent,color:'#10131e',scale:1.16,duration:.22,ease:'back.out(3)'},x);
    tl.to(card,{borderColor:F.accent,backgroundColor:'#2a2230',scale:1.035,duration:.22},x);
    tl.to(card,{borderColor:'rgba(120,230,170,.55)',backgroundColor:'#15241f',scale:1,duration:.3},end);
    tl.to(node,{scale:1,backgroundColor:'#7ee6aa',borderColor:'#7ee6aa',duration:.3},end);
    tl.fromTo(ok,{scale:0},{scale:1,duration:.3,ease:'back.out(2.6)'},Math.min(end-.05,x+.28));
    tl.fromTo(ok.querySelector('path'),{strokeDashoffset:24},{strokeDashoffset:0,duration:.25},Math.min(end,x+.34));});
});

// the end card: says where the rest is, and (when the call to action points to the comments) shows it being opened. A generic interface, no platform brand.
scenes.forEach((s,i)=>{
  if(!s.classList.contains('closing-frame'))return;
  const a=starts[i], d=F.durations[i], box=s.querySelector('.content'), first=document.querySelector('.scene .scene-image'), hero=first?first.getAttribute('src'):'';
  const headline=(s.querySelector('.headline')||{textContent:F.title}).textContent.trim().replace(/[.]$/,''), words=headline.split(/\s+/);
  const tail=words.splice(Math.max(0,words.length-2)).join(' '), comments=V.end==='comments'&&/comment|coment/i.test(F.cta.detail||'');
  s.classList.add('g-end'); const old=s.querySelector('.scene-image'); if(old&&hero)old.setAttribute('src',hero);
  box.innerHTML=`<div class="end"><h2>${words.map(w=>`<span>${esc(w)}</span>`).join(' ')} <br><em><u></u><b>${esc(tail)}</b></em></h2>
   <div class="art">${hero?`<div class="thumb"><img src="${hero}" alt=""><i class="shine"></i></div>`:''}<div class="meta"><small>${esc(T.article)}</small><h3>${esc(F.title)}</h3></div><i class="ring"></i></div>
   ${comments?`<div class="post"><div class="bar"><span>${ico('M7 11v9H4v-9zM7 11l4-8c2 0 3 1 2.5 3L13 9h6c1.5 0 2 1 1.7 2.4l-1.6 7c-.3 1-1 1.6-2.1 1.6H7')}${esc(T.like)}</span>
      <span class="cbtn">${ico('M4 5h16v11H10l-5 4v-4H4z')}${esc(T.comment)}<i class="rip"></i></span><span>${ico('M17 3l4 4-4 4M21 7H8a4 4 0 0 0-4 4M7 21l-4-4 4-4M3 17h13a4 4 0 0 0 4-4')}${esc(T.repost)}</span></div>
    <div class="comment"><div class="av">${ico('M4 20h16M6 20V9l5 3V9l5 3V5h2v15')}</div><div class="bubble"><p><b>${esc(T.author)}</b><small>${esc(T.badge)}</small></p><q>${esc(F.cta.label)}</q><div class="link">${ico('M10 14l4-4M9 7l2-2a4 4 0 0 1 6 6l-2 2M15 17l-2 2a4 4 0 0 1-6-6l2-2')}<span>${esc(T.open)}</span><i class="rip"></i></div></div></div></div>
   <div class="down" data-overlay>${ico('M6 5l6 6 6-6M6 13l6 6 6-6')}</div><div class="cursor" data-overlay><svg viewBox="0 0 24 24"><path d="M5 3l14 9-6.2 1.2L16 20l-3.2 1.4-3-6.8L5 19z"/></svg></div>`
   :`<div class="cta solo"><b>${esc(F.cta.label)}</b><small>${esc(F.cta.detail)}</small></div>`}</div>`;
  const q=x=>box.querySelector(x), end=q('.end');
  // the last two words stay on one line, so their size comes down until they fit the width of the card
  const big=q('.end h2 em');
  for(let px=128;px>=72&&big.offsetWidth>end.clientWidth;px-=4)big.style.fontSize=px+'px';
  // the pieces are stacked, so none covers another; a headline that takes three lines makes the picture of the card shorter, down to none
  // the limit is the one that is measured: above the captions when this scene has them, and what the comment takes when it opens is read, not guessed
  const captioned=F.pages.some(p=>p.start<a+d&&p.end>a+.5), zone=parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--content-bottom'))||1320;
  const limit=captioned?zone:1540, opened=()=>comments?q('.comment').scrollHeight:0, over=()=>end.offsetTop+end.offsetHeight+opened()>limit;
  // first the headline gives a little room, then the picture of the card; a strip of picture says nothing, so under 120 px it goes away whole
  const title=px=>{q('.end h2').style.fontSize=px+'px';big.style.fontSize=Math.min(parseFloat(getComputedStyle(big).fontSize),Math.round(px*1.39))+'px';};
  for(let px=88;px>=76&&over();px-=4)title(px);
  for(let h=260;h>=120&&over();h-=20)end.style.setProperty('--thumb',h+'px');
  if(over()&&q('.thumb'))q('.thumb').style.display='none';
  for(let top=230;top>130&&over();top-=10)end.style.top=top+'px';
  for(let px=72;px>60&&over();px-=4)title(px);
  // a look has no comment to open under its card, so the card sits in the middle of the room it has
  if(V.look){const room=limit-(end.offsetTop+end.offsetHeight);if(room>0)end.style.top=(end.offsetTop+Math.round(room/2))+'px';}
  // where the cursor goes is read from the layout, before anything moves
  const centre=x=>{const r=q(x).getBoundingClientRect(), e=end.getBoundingClientRect();return {x:end.offsetLeft+r.left-e.left+r.width/2,y:end.offsetTop+r.top-e.top+r.height/2};};
  const onComment=comments?centre('.cbtn'):null, onLink=comments?centre('.link'):null;
  [...box.querySelectorAll('.end h2 span')].forEach((w,k)=>tl.fromTo(w,{yPercent:30,opacity:.85},{yPercent:0,opacity:1,duration:.3,ease:'power3.out'},a+k*.05));
  const key=a+.25;
  tl.fromTo(q('.end h2 em'),{scale:1.15,opacity:0,filter:'blur(18px)'},{scale:1,opacity:1,filter:'blur(0px)',duration:.45,ease:'back.out(1.8)'},key);
  tl.fromTo(q('.end h2 u'),{scaleX:0},{scaleX:1,duration:.5,ease:'power3.inOut'},key+.3);
  tl.fromTo(q('.art'),{y:120,opacity:0,rotationX:35,transformPerspective:1200},{y:0,opacity:1,rotationX:0,duration:.8,ease:'power4.out'},a+.35);
  if(q('.shine')&&q('.thumb').style.display!=='none'){tl.fromTo(q('.thumb img'),{scale:1.35},{scale:1.05,duration:d-.35,ease:'none'},a+.35);tl.fromTo(q('.shine'),{xPercent:-200},{xPercent:420,duration:1.1,ease:'power1.inOut'},a+2.1);}
  const o={p:0};tl.fromTo(o,{p:0},{p:360,duration:.9,ease:'power2.inOut',onUpdate:()=>q('.ring').style.setProperty('--p',o.p+'deg')},a+Math.min(5.8,d-1.5));
  if(!comments){tl.fromTo(q('.cta'),{y:50,autoAlpha:0},{y:0,autoAlpha:1,duration:.55,ease:'back.out(1.8)'},a+2.3);tl.to(q('.cta'),{scale:1.05,duration:.55,yoyo:true,repeat:5,ease:'sine.inOut'},a+3.2);return;}
  const cur=q('.cursor'); if(!V.cursor)cur.style.display='none';
  const press=(target,when)=>{tl.to(cur,{scale:.8,duration:.09,yoyo:true,repeat:1},when);tl.to(target,{scale:.95,duration:.09,yoyo:true,repeat:1},when);
    tl.fromTo(target.querySelector('.rip'),{scale:0,opacity:.7},{scale:3.4,opacity:0,duration:.6,ease:'power2.out'},when);};
  // the moves are spread over the seconds the scene has
  const k=Math.min(1,(d-.4)/7.6), at=x=>a+x*k;
  tl.fromTo(q('.post'),{y:160,opacity:0},{y:0,opacity:1,duration:.6,ease:'power4.out'},at(.9));
  tl.fromTo(cur,{x:900,y:1500,opacity:0},{x:onComment.x,y:onComment.y,opacity:1,duration:.8*k,ease:'power3.inOut'},at(1.6));
  press(q('.cbtn'),at(2.5)); tl.to(q('.cbtn'),{color:F.accent,duration:.15},at(2.55));
  tl.fromTo(q('.comment'),{height:0,opacity:0},{height:300,opacity:1,duration:.55,ease:'power3.out'},at(2.7));
  tl.to(cur,{x:onLink.x+190,y:onLink.y+18,duration:.8*k,ease:'power3.inOut'},at(3.6)); press(q('.link'),at(4.5));
  tl.to(q('.link'),{backgroundColor:F.accent,color:'#10131e',duration:.2},at(4.55)); tl.to(cur,{x:900,y:1600,opacity:0,duration:.6},at(5.4));
  tl.fromTo(q('.down'),{opacity:0,y:-24},{opacity:1,y:0,duration:.4},at(5.6)); tl.to(q('.down'),{y:22,duration:.42,yoyo:true,repeat:3,ease:'sine.inOut'},at(5.9));
});

// captions: the word being said sits on the accent
F.pages.forEach(p=>{const box=el('div','cap',p.words.map(w=>`<span>${esc(w.word)}</span>`).join(' ')), to=Math.min(total,p.end);
  for(let size=58;size>44&&box.offsetHeight>size*1.9;size-=2)box.style.fontSize=(size-2)+'px';
  tl.set(box,{visibility:'visible'},p.start);tl.fromTo(box,{scale:.94,y:14},{scale:1,y:0,duration:.18,ease:'power2.out'},p.start);tl.set(box,{visibility:'hidden'},to);
  [...box.children].forEach((x,k)=>{tl.set(x,{backgroundColor:F.accent,color:'#10131e'},p.words[k].start);tl.set(x,{backgroundColor:'rgba(0,0,0,0)',color:'#fff'},k+1<p.words.length?p.words[k+1].start:to);});});

const bar=el('div','total','<i></i>');tl.fromTo(bar.firstChild,{scaleX:0},{scaleX:1,duration:total,ease:'none'},0);
el('div','vignette');const grain=el('div','grain');if(!V.grain)root.classList.add('no-grain');
for(let f=0;f<total*12;f++)tl.set(grain,{x:((f*73)%97)-48,y:((f*151)%89)-44},f/12);
tl.seek(0);
})();
