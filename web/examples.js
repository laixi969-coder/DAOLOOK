
'use strict';
const el=id=>document.getElementById(id), all=q=>[...document.querySelectorAll(q)];
const tabs=['start','result','movie','world'];
const coffee='<img src="/art/coffee.svg" alt="项目内置的新手咖啡入门封面">';
const drafts=[
['新手提问','第一次手冲，要自己带壶吗？','不用。第一次来，先试试自己握壶、注水，再决定要不要添置器具。','新手第一次手冲，要先买壶吗？'],
['到店体验','周六，空着手来冲杯咖啡','没买器具，也没选好豆子？周六来南门店，两手空空也能开始。','周六来冲咖啡，带什么？带自己就好。'],
['费用说明','一堂手冲课，费用里有什么？','这次体验，器具和咖啡豆由店里准备。','一节手冲课，豆子和器具都算在里面吗？'],
['周末计划','这个周六，换你站在壶的这一边','平时在柜台前等咖啡，这次来试试亲手冲。第一次也可以。','平常等咖啡，今天换你来冲。'],
['拍摄开场','一只手冲壶，等一个新手','桌上的手冲壶、咖啡豆都备好了。还没冲过咖啡的人，正适合来。','看这把壶，今天等的是第一次手冲的你。'],
['准备清单','来上手冲课，需要自己带什么？','壶，店里有。豆子，店里也有。你只要先把周六的名额约好。','出门前看一眼，壶和豆子都不用装包。'],
['预约提醒','周六想试手冲，怎么约？','第一次冲咖啡也可以参加。先看看时间、地点和每人的费用。','第一次来体验手冲，怎么预约？'],
['场地信息','南门店周六开放手冲体验','周六在南门店，给第一次冲咖啡的新手留了一张体验桌。','周六，在南门店，来冲你的第一杯。']
];
const state={index:0,versions:new Map(),approved:false,shot:0,flags:new Set(),idea:0,adopted:null};
const getNum=id=>el(id).validity.valid?Number(el(id).value):null;
const optionText=id=>el(id).selectedOptions[0].text;
const type=()=>optionText('platform')+' · '+optionText('goal');
const dy=()=>el('platform').value==='dy', ask=()=>el('goal').value==='ask',sales=()=>el('goal').value==='sales';
const sourceText=()=> '周六在南门店办手冲体验课，只收 '+(getNum('sourceSeats')??'—')+' 人，每人 '+(getNum('sourcePrice')??'—')+' 元，提供器具和咖啡豆。适合第一次冲咖啡的新手。私信「手冲」预约。';
const preferredDraft=()=>drafts.findIndex(([label])=>label===(sales()?'预约提醒':ask()?'新手提问':'周末计划'));
function material(preview){
 const [label,title,first,talk]=drafts[preview?preferredDraft():state.index], cost=getNum(preview?'sourcePrice':'price')??'—', count=getNum(preview?'sourceSeats':'seats')??'—';
 const end=sales()?'私信「手冲」预约，先和店主确认名额。':ask()?'第一次手冲，你最想问哪一步？':'转给想亲手冲杯咖啡的朋友吧。';
 const body='周六南门店，限 '+count+' 人，每人 '+cost+' 元。器具和豆子都备好了。';
 const facts=body.replace(count+' 人','<mark>'+count+' 人</mark>').replace(cost+' 元','<mark>'+cost+' 元</mark>');
 const parts=dy()?[talk,facts,end]:[first,facts,end];
 const times=['0–3 秒','3–10 秒','10–15 秒'];
 const pics=['近景，放下空手冲壶','俯拍器具、咖啡豆和滤杯','推近，手把杯子递到镜头前'];
 const out=parts.map((x,i)=>dy()?'<div class="beat"><time>'+times[i]+'</time><div><small>'+pics[i]+'</small>'+x+'</div></div>':'<p>'+x+'</p>').join('');
 const tags=dy()?'':'<p class="hashtags note">#新手手冲　#周末去哪儿</p>';
 const text=parts.map((p,i)=>(dy()?times[i]+'　'+pics[i]+'\n':'')+p.replace(/<\/?mark>/g,'')).join('\n\n');
 return {label,title,first,parts,out,tags,text:title+'\n\n'+text+(dy()?'':'\n\n#新手手冲 #周末去哪儿')};
}
function preview(){
 const m=material(true);
 el('original').textContent=sourceText();
 el('kind').textContent=optionText('platform')+'预览';
 el('preview').innerHTML=dy()?'<h2>'+m.title+'</h2>'+m.out:'<div class="view">'+coffee+'<div><h2>'+m.title+'</h2><p>'+m.first+'</p></div></div><p class="previewbody">'+m.parts.slice(1).join('\n')+'</p>'+m.tags;
}
function restoreFacts(){
 el('price').value=el('sourcePrice').value; el('seats').value=el('sourceSeats').value; state.approved=false; result();
}
function result(){
 const m=material(false);
 el('outputKind').textContent=type();
 el('rank').textContent=state.approved?'已确认':state.index!==preferredDraft()?'备选 · '+m.label:'优先核对';
 el('source').textContent=sourceText();
 el('story').innerHTML='<h1>'+m.title+'</h1><div class="view">'+(dy()?'':coffee)+'<div class="copy">'+m.out+m.tags+'</div></div><p class="change">'+(sales()?'引导预约　·　说明预约方式和确认名额的步骤':ask()?'引导咨询　·　先答准备问题，再邀请新手提问':'让更多人看到　·　结尾请读者分享给新手朋友')+'</p>';
 const diffs=[];
 if(getNum('price')!==getNum('sourcePrice'))diffs.push('单价与资料不符，原文为 '+getNum('sourcePrice')+' 元。');
 if(getNum('seats')!==getNum('sourceSeats'))diffs.push('名额与资料不符，原文为 '+getNum('sourceSeats')+' 人。');
 const warning=diffs.length>0||getNum('price')===null||getNum('seats')===null;
 el('verdict').dataset.warn=String(warning);
 el('verdict').textContent=warning?diffs.join(' ')||'请先补全有效数字。':'单价、名额与资料一致。请人工确认日期、门店和预约方式。';
 if(warning){const fix=document.createElement('button');fix.textContent='按资料改回';fix.onclick=restoreFacts;el('verdict').append(fix)}
 el('approve').disabled=warning;
 el('approve').textContent=state.approved?'下载'+(dy()?'脚本':'正文')+' TXT':'确认这版';
 el('next').textContent=state.approved?'已确认示例稿。修改后需重新确认。':'';
 el('choices').value=String(state.index);
 el('otherPicks').replaceChildren();
 for(const i of [0,1,2].filter(i=>i!==state.index).slice(0,2)){
  const b=document.createElement('button'); b.textContent='换成'+drafts[i][0]; b.title=drafts[i][1]; b.onclick=()=>{pick(i);el('choices').focus({preventScroll:true});window.scrollTo(0,0)};el('otherPicks').append(b);
 }
 all('#editorial button').forEach((b,i)=>b.setAttribute('aria-pressed',i===state.index));
}
function download(filename,content){
 const url=URL.createObjectURL(new Blob(['\ufeff',content],{type:'text/plain;charset=utf-8'})), a=document.createElement('a');
 a.href=url; a.download=filename; a.click(); setTimeout(()=>URL.revokeObjectURL(url),2000);
}
function pick(i){
 if(i===state.index)return;
 state.versions.set(state.index,{price:el('price').value,seats:el('seats').value,approved:state.approved});
 state.index=i;
 const v=state.versions.get(i);
 if(!v){restoreFacts();return}
 el('price').value=v.price;el('seats').value=v.seats;state.approved=v.approved;result()
}
drafts.forEach(([angle,title],i)=>{
 el('choices').add(new Option((i+1)+' / 8　'+angle+' · '+title,i));
 const b=document.createElement('button');b.innerHTML='<small>'+angle+'</small>'+title;b.onclick=()=>{pick(i);el('more').open=false;el('choices').focus();window.scrollTo(0,0)};el('editorial').append(b)
});
el('choices').onchange=e=>pick(Number(e.target.value));
el('adjust').onclick=()=>{if(!el('begin').reportValidity())return;const box=el('sampleParams');box.hidden=!box.hidden;el('adjust').setAttribute('aria-expanded',!box.hidden);el('adjust').textContent=box.hidden?'改价格和名额':'收起';if(!box.hidden)el('sourcePrice').focus()};
for(const id of ['sourceSeats','sourcePrice','platform','goal'])el(id).oninput=()=>{preview();state.index=preferredDraft();state.versions.clear();restoreFacts()};
for(const id of ['price','seats'])el(id).oninput=()=>{state.approved=false;result()};
el('simulate').onclick=()=>{el('price').value=getNum('sourcePrice')===99?79:99;state.approved=false;result()};
el('approve').onclick=()=>{if(state.approved){download('南门咖啡店-'+optionText('platform')+'.txt',material(false).text);return}state.approved=true;result()};
el('begin').onsubmit=e=>{e.preventDefault();show('result')};

const vids=[el('movieA'),el('movieB')], shots=['亮相与提问','深色外套对照','拉近看细节','回到全身搭配'];
function highlightShot(){
 el('shotName').textContent='第 '+(state.shot+1)+' 镜 · '+shots[state.shot];
 all('#shots button').forEach((b,i)=>{
  b.setAttribute('aria-pressed',String(i===state.shot));b.querySelector('em').textContent=state.flags.has(i)?'需修改':i===state.shot?'对照中':'';
 });
 el('saveShot').textContent=state.flags.has(state.shot)?'取消本镜标记':'标记本镜需修改';
 el('shotSaved').textContent=state.flags.size?'本页已标记　·　第 '+[...state.flags].sort().map(i=>i+1).join('、')+' 镜需修改。':'';
}
function stop(){vids.forEach(v=>v.pause());el('switchPlay').textContent='同步播放'}
function track(t){
 el('scrub').value=t;el('time').textContent=t.toFixed(1)+' 秒';
 const j=Math.min(3,Math.floor(t/4));if(j!==state.shot){state.shot=j;highlightShot()}
}
function seek(t){stop();vids.forEach(v=>{v.currentTime=t});track(t)}
shots.forEach((title,i)=>{
 const b=document.createElement('button');b.innerHTML='<time>'+i*4+'–'+(i+1)*4+' 秒</time><span>'+title+'</span><em></em>';b.onclick=()=>seek(i*4+.12);el('shots').append(b)
});
el('scrub').oninput=e=>seek(Number(e.target.value));
vids[0].ontimeupdate=()=>{
 const t=vids[0].currentTime;track(t);
 if(!vids[0].paused&&Math.abs(t-vids[1].currentTime)>.12)vids[1].currentTime=t;
};
vids.forEach(v=>v.onended=stop);
el('switchPlay').onclick=async()=>{
 if(!vids[0].paused){stop();return}
 if(vids[0].currentTime>15.8)seek(0);
 vids[1].currentTime=vids[0].currentTime;
 try{await Promise.all(vids.map(v=>v.play()));el('switchPlay').textContent='暂停对照'}
 catch(e){stop();el('shotSaved').textContent='此浏览器未能播放 H.264 样片。请用 Chrome 或 Safari 打开本地文件。'}
};
el('saveShot').onclick=()=>{stop();const i=state.shot;if(state.flags.has(i))state.flags.delete(i);else state.flags.add(i);highlightShot()};
const ideas=[
 {name:'空手进店，转眼端起一杯',site:'TikTok',people:'1 人 · 手部 · 一只杯子、手冲壶',solo:true,shoot:[
 ['空手掠过镜头，停在空桌上。','No gear?','没带器具？'],
 ['手掌遮住画面再移开，杯子和壶已摆好。','We’ve got the gear.','器具，店里都备好了。'],
 ['拉近正在注水的壶，字幕留在画面上方。','DM us to book a spot.','私信预约体验。']]},
 {name:'镜头一转，两人都在学手冲',site:'Reels',people:'2 人 · 露脸 · 桌子、两只杯子',solo:false,shoot:[
 ['朋友看向镜头，举起一只空杯。','Coffee run?','出去买杯咖啡？'],
 ['镜头转向朋友，两个人一起举起手冲壶。','Let’s brew our own.','我们自己冲吧。'],
 ['两只杯子碰在一起。','Join us on Saturday.','周六一起来。']]},
 {name:'桌上的豆子排成一支箭头',site:'Shorts',people:'1 人 · 俯拍 · 咖啡豆、纸卡',solo:true,shoot:[
 ['俯拍一张反扣的纸卡，咖啡豆围住卡面。','Your first pour-over?','第一次手冲？'],
 ['翻开纸卡，豆子摆成的箭头指向手冲壶。','Start here.','从这儿开始。'],
 ['镜头不动，把写有时间的卡片推入画面。','Saturday. DM to book.','周六，私信预约。']]}
];
function worldUpdate(){
 const only=el('solo').checked;
 if(only&&!ideas[state.idea].solo)state.idea=0;
 const curr=ideas[state.idea];
 all('#ideas button').forEach((b,i)=>{
  const item=ideas[i];b.disabled=only&&!item.solo;b.setAttribute('aria-pressed',state.idea===i);
  b.querySelector('span:last-child').textContent=b.disabled?'需要两人':state.adopted===i?'已选用':item.site
 });
 el('worldPlatform').textContent=curr.site+' · '+curr.people;
 el('hook').textContent=curr.name;
 el('steps').innerHTML=curr.shoot.map(([action,en,cn],i)=>'<div class="beat"><time>'+['0–3 秒','3–8 秒','8–12 秒'][i]+'</time><div>'+action+'<i>'+en+'</i><small>'+cn+'</small></div></div>').join('');
 el('adopt').textContent=state.idea===state.adopted?'使用我的资料':'选用这条拍法';
 el('ideaStatus').textContent=only&&state.adopted!==null&&!ideas[state.adopted].solo?'先前选中的双人方案超出当前条件，可改选。':state.adopted===null?'':'已选用「'+ideas[state.adopted].name+'」';
}
ideas.forEach((item,i)=>{
 const b=document.createElement('button');b.innerHTML='<span><strong>'+item.name+'</strong><small>'+item.people+'</small></span><span></span>';
 b.onclick=()=>{state.idea=i;worldUpdate()};el('ideas').append(b);
});
el('solo').onchange=worldUpdate;
el('adopt').onclick=()=>{if(state.idea===state.adopted){el('enter').click();return}state.adopted=state.idea;worldUpdate()};
function shootText(i){const item=ideas[i];return item.name+' · '+item.site+'\n'+item.people+'\n'+item.shoot.map((p,n)=>['0–3 秒','3–8 秒','8–12 秒'][n]+'　'+p.join('\n')).join('\n\n')}
el('exportIdea').onclick=()=>download('南门咖啡店-海外拍摄单.txt',shootText(state.idea));
const laneFor=page=>page==="world"?"overseas":page==="movie"?"remakes":"discover";
function show(page){
 stop();
 if(page==='result'&&(!getNum('sourcePrice')||!getNum('sourceSeats'))){show('start');el('begin').reportValidity();return}
 tabs.forEach(id=>el(id).hidden=id!==page);
 trackExperience(laneFor(page),page==="result"?"try":"visit");
 all('nav [data-go]').forEach(b=>{
 if(b.dataset.go===(page==='result'?'start':page))b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')
 });
 el('enter').textContent=page==='world'?'创作海外短片':page==='movie'?'导入自己的原片':'用我的资料写';
 if(page==='result')result();
 if(page==='world')worldUpdate();
 if(location.hash!=='#'+page){try{history.pushState(null,'','#'+page)}catch{location.hash=page}}
 document.title='DAOLOOK · '+['国内创作','选稿与核对','视频复刻','海外创作'][tabs.indexOf(page)];
 window.scrollTo(0,0)
}
all('[data-go]').forEach(b=>b.onclick=()=>show(b.dataset.go));
window.onpopstate=()=>show(tabs.includes(location.hash.slice(1))?location.hash.slice(1):'start');
el('jumpcheck').onclick=()=>el('price').focus();
state.index=preferredDraft();preview();restoreFacts();worldUpdate();highlightShot();window.onpopstate();

el('enter').onclick=()=>{
 const page=location.hash.slice(1);
 const entry=laneFor(page);
 trackExperience(entry,"own");
 try { if(entry==='discover') sessionStorage.setItem('daolook-example',JSON.stringify({goal:sales()?'sales':ask()?'leads':'reach',platform:dy()?'douyin':'xhs'})); } catch {}
 location.assign('/#'+entry);
};

document.querySelector("main").addEventListener("click",e=>{
 if(e.target.closest("button,input,select")) trackExperience(laneFor(location.hash.slice(1)),"try");
});
