"use strict";

const sections = {
  discover: {discover:"国内创作",remakes:"视频复刻",overseas:"海外创作"},
  saved: {saved:"参考收藏","overseas-ideas":"海外灵感"},
  work: {work:"项目进度",creations:"作品库",assets:"项目资料",team:"团队审阅"},
};
const sectionOf = page => page==="draft" ? "work" : page==="detail" ? "discover" :
  Object.keys(sections).find(key=>Object.hasOwn(sections[key],page)) || page;
const desk = () => S.workspace.workbench || {movies:[],reviews:[],members:[]};
const creationById = id => S.workspace.creations.find(c=>c.id===id);
const homePage = () => S.workspace.creations.length || desk().movies.length ? "work" : "discover";
function sectionNav() {
  const section = sectionOf(S.page);
  if (!sections[section] || S.page==="draft") return "";
  const link = {discover:"start",overseas:"world",remakes:"movie"}[S.page];
  return `<nav class="wb-nav" aria-label="功能">${Object.entries(sections[section]).map(([page,name])=>
    `<button data-page="${page}" ${page===S.page?'aria-current="page"':""}>${name}</button>`).join("")}
    ${link?`<a href="/examples.html#${link}">免费示例 ↗</a>`:""}</nav>`;
}
function savePreferences() {
  const {platform, goal}=S.original;
  try {localStorage.setItem("daolook-prefs:"+workspaceKey(),JSON.stringify({platform,goal}));} catch {}
}
function usePreferences() {
  try {
    const settings = sessionStorage.getItem("daolook-example") || localStorage.getItem("daolook-prefs:"+workspaceKey());
    sessionStorage.removeItem("daolook-example");
    if (!settings || S.original.topic || S.original.temporary || S.original.assets.length) return;
    const {goal,platform}=JSON.parse(settings);
    if (["douyin","xhs"].includes(platform) && Object.hasOwn(GOAL_LABELS,goal)) Object.assign(S.original,{platform,goal});
  } catch {}
}
async function enterWorkspace() {
  usePreferences();
  const hash=location.hash.slice(1);
  if (/^draft\/[a-f0-9]{32}$/.test(hash)) return awaitDraft(hash.slice(6));
  if (/^remakes\/[a-f0-9]{32}$/.test(hash)) return openRemake(hash.slice(8));
  if (hash.startsWith("detail/")) return openSource(hash.slice(7));
  const page=Object.hasOwn(pageNames,hash) && !["draft","detail"].includes(hash) ? hash : homePage();
  await navigate(page);
}

// The URL identifies the draft being read. Only an explicit pick changes the team's selection.
const batchKey = c => c.task_id || c.id;
function preferred(items) {
  return items.find(c=>c.picked_at) || localTop(items)[0]
    || (!items[0]?.data.overseas && CreationTools.shortlist(items,S.workspace)?.main)
    || [...items].sort(CreationTools.priority)[0];
}
async function loadBatch(id) {
  const key=workspaceKey(), request=workspaceRequestSequence;
  const rows=await api("/api/batches/"+id+"?project_id="+S.project);
  if (key!==workspaceKey() || request!==workspaceRequestSequence) return;
  const fresh = new Map(rows.map(row=>[row.id,row]));
  S.workspace.creations=S.workspace.creations.filter(c=>batchKey(c)!==batchKey(rows[0]) || fresh.has(c.id))
    .map(c=>fresh.get(c.id)||c);
  const present = new Set(S.workspace.creations.map(c=>c.id));
  S.workspace.creations.push(...rows.filter(c=>!present.has(c.id)));
  return ensureCreationContext(id,true);
}
async function focusDraft(id,deep=S.workspace.pagination?.more) {
  const key=workspaceKey(), page=S.page, seq=++focusSequence;
  const c=deep ? await loadBatch(id) : await ensureCreationContext(id);
  if (key!==workspaceKey() || seq!==focusSequence || page!==S.page) return;
  if (!c) throw Error("找不到这份稿件");
  if(S.creationSource!==c.source_id)S.onePerson=null;
  S.page="draft"; S.creationSource=c.source_id; S.focusCreation=id;
  location.hash="draft/"+id;
  rememberWork(id);
  render();
  window.scrollTo({top:0});
}
let focusSequence=0;
async function awaitDraft(id) {
  const key=workspaceKey();
  try {await focusDraft(id,true);}
  catch (error) {
    if (key!==workspaceKey() || location.hash!=="#draft/"+id) return;
    await navigate("work");toast(error.message);
  }
}
async function showBatch(task,source,finished) {
  const key=workspaceKey(), page=S.page, seq=focusSequence;
  const batch=()=>(S.workspace.creations||[]).filter(c=>c.task_id===task);
  let items=batch();
  const ids=finished?.result ? JSON.parse(finished.result).creation_ids || [] : [];
  // Pick the landing draft from the entire batch, even at a pagination boundary.
  const id=items[0]?.id || ids[0];
  if (id && (items.length<ids.length || S.workspace.pagination?.more)) {
    await loadBatch(id);
    if (key!==workspaceKey() || page!==S.page || seq!==focusSequence) return;
    items=batch();
  }
  if (items.length) return focusDraft(preferred(items).id,false);
  await navigate("creations"); S.creationSource=source;render();
}
function ideaChoices(items,selected) {
  const requirements=briefOf(selected.source_id)?.data.requirements||"";
  const one=S.onePerson ?? /一人|单人|1\s*人|一个人/.test(requirements);
  const cards=[...items].sort(CreationTools.priority).map((c,i)=>{
    const d=c.data, setup=d.shoot_setup, shots=overseasShots(d);
    const conflict=one && setup?.people>1;
    const end=shots.at(-1)?.action || d.reveal;
    return `<button data-action="focus-draft" data-id="${c.id}" aria-pressed="${selected===c}" class="wb-choice">
      <small>${"拍法 "+(i+1)} · ${esc(platformLabel(d.overseas.platform))} · ${Number(d.overseas.duration)} 秒</small>
      <strong>${esc(d.first_second || shots[0]?.action || d.title)}</strong>
      ${end?`<span class="wb-reveal">收尾 · ${esc(end)}</span>`:""}
      <small>${esc(shootSetupText(setup)||"人数与道具待确认")}</small>
      ${conflict?`<b>需要多人 · ${esc(setup.simpler_take || "超出一人拍摄条件")}</b>`:""}${c.picked_at?"<em>已选用</em>":""}</button>`;
  }).join("");
  const d=selected.data;
  return `<div class="wb-line"><h2>比较开场与拍摄条件</h2><button class="chip ${one?"active":""}" aria-pressed="${one}" data-action="one-person">一人拍摄</button></div><div class="wb-ideas">${cards}</div>
    ${d.product_reveal?`<p class="wb-shot"><b>产品入镜</b> ${esc(d.product_reveal)}</p>`:""}`;
}

function coverSample(c,tone) {
  const saved=S.workspace.images.filter(i=>i.creation_id===c.id && safeImage(i.data?.url)).sort((a,b)=>String(b.created_at).localeCompare(String(a.created_at)))[0];
  if (saved) return `<img class="wb-poster" alt="已保存封面" loading="lazy" src="${esc(safeImage(saved.data.url))}">`;
  const text=c.data.cover_text?.trim() || c.data.title;
  const length=[...text].length;
  const size=length<=12?"short":length<=24?"medium":"long";
  const index=tone ?? S.workspace.creations.filter(x=>batchKey(x)===batchKey(c)).findIndex(x=>x.id===c.id);
  return `<span class="wb-poster wb-tone-${index%3}"><span>封面草图</span><b class="${size}">${esc(text)}</b><i aria-hidden="true"></i></span>`;
}
function batchChoices(items,current) {
  const rest=items.filter(c=>c.id!==current.id);
  const top=localTop(items);
  if (top.length) return [...new Set([...top.filter(c=>c!==current),...rest.sort(CreationTools.priority)])];
  const picks=CreationTools.contrasts(current,rest.filter(c=>c.tracking?.status!=="published"));
  return [...picks,...rest.filter(c=>!picks.includes(c))];
}
function alternatives(items,current) {
  const rest=batchChoices(items,current);
  const card=c=>{
    const d=c.data, meta=[d.direction,d.ad_idea?.idea || d.angle].filter(Boolean).join(" · ")||"候选";
    const {opening,shot}=CreationTools.decision(d);
    return `<button data-action="focus-draft" class="wb-choice" data-id="${c.id}">
      <small>${esc(meta)}${c.picked_at?" · 已选用":""}${c.tracking?.status==="published"?" · 已发布":""}</small>
      <span class="wb-mini">${coverSample(c)}<strong>${esc(d.title)}</strong></span>
      <span class="wb-lead">${esc(opening)}</span>${shot?`<small class="wb-lead">${esc(shot)}</small>`:""}</button>`;
  };
  return `<aside class="wb-aside"><h2>本批备选 · ${rest.length}</h2>${rest.slice(0,2).map(card).join("")}
    ${rest.length>2?`<details><summary>其余 ${rest.length-2} 篇</summary>${rest.slice(2).map(card).join("")}</details>`:""}</aside>`;
}

function compareDrafts(current,blind=false) {
  const items=S.workspace.creations.filter(c=>batchKey(c)===batchKey(current));
  const rows=[current,...batchChoices(items,current).slice(0,2)];
  if (blind) {
    for(let i=rows.length-1;i>0;i--){
      const j=Math.floor(Math.random()*(i+1));
      [rows[i],rows[j]]=[rows[j],rows[i]];
    }
  }
  const card=(c,i)=>{
    const d=c.data, letter=String.fromCharCode(65+i), {problem,opening,shot,last}=CreationTools.decision(d);
    const distinct=problem && ![d.title,d.cover_text,opening].includes(problem);
    const context=blind ? "" : `${distinct?`<p>${esc(problem)}</p>`:""}${shot?`<p><b>${last?"首镜":"实拍"}</b> ${esc(shot)}</p>`:""}${last?`<p><b>末镜</b> ${esc(last)}</p>`:""}`;
    const meta=blind ? [] : [c===current?"当前稿":"",d.ad_idea?.idea].filter(Boolean);
    return `<section><small>${esc([letter,...meta].join(" · "))}</small>
      ${coverSample(c,blind?0:i)}<h3>${esc(d.title)}</h3>
      ${opening && opening!==d.cover_text?`<p>${esc(opening)}</p>`:""}${context}
      <details><summary>读全文</summary><p>${esc(CreationTools.publicCopy(d))}</p></details>
      ${button("查看这篇","read-comparison","secondary small","arrow",`data-id="${c.id}"`)}</section>`;
  };
  modal(blind?"只看作品":"同批对照",`<div class="wb-line"><span>${esc(GOAL_LABELS[current.data.goal]||"")} · ${rows.length} 篇</span>
    ${button(blind?"显示创作依据":"打乱顺序盲看","compare-drafts","text-btn","",`data-blind="${!blind}"`)}</div>
    <div class="wb-compare">${rows.map(card).join("")}</div>`,true);
  $(".dialog").classList.add("wb-compare-dialog");
}
function draftFeature(c,platform,pick) {
  const d=c.data, q=d.quality, attrs=`data-id="${c.id}"`;
  const readonly=c.tracking?.status==="published" || c.results?.recorded_at;
  const review=q?.claim_checks?.find(x=>x.status==="review");
  const warning=review?.reason || q?.blockers?.[0];
  const {problem,shot,last}=CreationTools.decision(d);
  const action=readonly?"查看原文":warning?"核对冲突":"核对并编辑";
  const status=c.tracking?.status==="published"?"已发布":c.ready_at?"已确认可发布":c.readiness_stale?"需重新确认":q?.issues?.length?`${q.issues.length} 项待核对`:"待人工确认";
  return `<div class="wb-feature">
    <button class="wb-cover-link" data-action="cover" ${attrs} aria-label="打开封面工作台">${coverSample(c)}</button>
    <div><small>${platformLabel(platform)}${d.demo?" · 演示":""}${GOAL_LABELS[d.goal]?"　/　"+GOAL_LABELS[d.goal]:""}</small>
    <h3>${esc(d.title)}</h3>
    ${d.topic_plan && !d.topic_basis?.review_required && problem && problem!==d.title && problem!==d.cover_text?`<p>${esc(problem)}</p>`:""}</div></div>
    ${shot?`<p class="wb-shot"><b>${platform==="douyin"?"首镜":"实拍"}</b> ${esc(shot)}</p>`:""}
    ${last?`<p class="wb-shot"><b>末镜</b> ${esc(last)}</p>`:""}
    ${warning&&!readonly?`<div class="wb-alert">${review?`<strong>${esc(review.sentence)}</strong>`:""}${esc(warning)}</div>`:""}
    <div class="wb-controls">
      ${button(action,"edit-draft","primary small","edit",attrs+(warning?' data-checks="1"':""))}
      ${c.picked_at?"<strong>已选用</strong>":button("选用这篇","pick","secondary small","check",attrs)}
      <span class="wb-state">${status} ${reviewBadge(c) || (pick?.main===c?infoTip("选稿依据",pick.reasons.join("。")):"")}</span>
    </div>`;
}
// Use the stored batch ranks. Previewing or choosing a draft never changes this list.
function batchPanel(items,current,top) {
  const overseas=!!current.data.overseas;
  const one=S.onePerson ?? /一人|单人|1\s*人|一个人/.test(briefOf(current.source_id)?.data.requirements||"");
  const chosen=items.find(c=>c.picked_at);
  const others=items.filter(c=>!top.includes(c)).sort(CreationTools.priority);
  const card=c=>{
    const d=c.data, setup=d.shoot_setup, shots=overseas?overseasShots(d):[];
    const lead=overseas ? d.first_second || shots[0]?.action : CreationTools.decision(d).opening;
    const end=shots.at(-1)?.action || d.reveal;
    const attrs=`data-id="${esc(c.id)}"`, title=esc(d.title);
    const action=chosen?"改选这篇":"选用这篇";
    return `<section class="wb-nominee"${current===c?' aria-current="true"':""}>
      <div class="wb-rank">${reviewBadge(c)}${current===c?"<small>当前稿</small>":""}</div>
      <h3>${title}</h3>
      ${lead && lead!==d.title?`<p class="wb-lead">${esc(lead)}</p>`:""}
      ${overseas?`<small>${esc(platformLabel(d.overseas.platform))} · ${Number(d.overseas.duration)} 秒 · ${esc(shootSetupText(setup)||"人数与道具待确认")}</small>
        ${one && setup?.people>1?`<p class="wb-alert">需要多人 · ${esc(setup.simpler_take || "超出一人拍摄条件")}</p>`:""}
        ${end?`<details><summary>看收尾</summary>${esc(end)}</details>`:""}`:""}
      <div class="wb-controls">
        ${button("查看原稿","read-choice","text-btn","",attrs+` aria-label="查看原稿 · ${title}"`)}
        ${c.picked_at?"<strong>已选用</strong>":button(action,"pick","secondary small","check",attrs+` aria-label="${action} · ${title}"`)}
      </div></section>`;
  };
  const line=c=>`<button type="button" data-action="read-choice" data-id="${esc(c.id)}" class="wb-extra">
    ${esc(c.data.title)}${c.picked_at?" · 已选用":""}${c===current?" · 当前稿":""}</button>`;
  const heading=top.length===3?"本批前三":"本批候选";
  return `<section class="wb-shortlist" aria-label="${heading}">
    <div class="wb-line"><h2>${heading}</h2>
      ${overseas?`<button class="chip ${one?"active":""}" aria-pressed="${one}" data-action="one-person">一人拍摄</button>`:""}</div>
    <div class="wb-ideas">${top.map(card).join("")}</div>
    ${others.length?`<details class="wb-more"${others.includes(current)||others.includes(chosen)?" open":""}>
      <summary>其余 ${others.length} 篇</summary>${others.map(line).join("")}</details>`:""}
    ${overseas && current.data.product_reveal?`<p class="wb-shot"><b>产品入镜</b> ${esc(current.data.product_reveal)}</p>`:""}
  </section>`;
}
function focusPage() {
  const c=creationById(S.focusCreation);
  if (!c) return projectHome();
  const items=S.workspace.creations.filter(row=>batchKey(row)===batchKey(c));
  const overseas=!!c.data.overseas, top=localTop(items);
  const pick=top.length?null:CreationTools.shortlist(items,S.workspace);
  const brief=briefOf(c.source_id), source=sourceOf(c.source_id);
  const published=c.tracking?.status==="published", issues=c.data.quality?.issues||[];
  const attrs=`data-id="${c.id}"`;
  const status=c.ready_at?"已确认可发布":issues.length?`${issues.length} 项待核对`:"待人工确认";
  const review=button("送审","assign","secondary small","",attrs)+(c.ready_at?deliveryButton(c):"");
  const confirm=!published&&!c.ready_at&&!c.data.quality?.blockers?.length?button("确认可发布","confirm-ready","text-btn","",attrs):"";
  return `<div class="wb-line wb-back"><button class="back" data-page="work">${icon("back")}项目进度</button>
    <span>本批 ${items.length} ${overseas?"个拍法":"篇"} · 版本 ${c.revision||0}</span>
    ${!overseas && items.length>1?button("对比选稿","compare-drafts","secondary small","layers"):""}
    <button class="text-btn" data-page="creations">作品库</button></div>
    ${top.length?batchPanel(items,c,top):overseas?ideaChoices(items,c):""}
    <div class="wb-reading ${overseas||top.length||items.length===1?"wb-single":""}"><div>
      ${overseas?`<div class="wb-controls">
        ${button(published?"查看原文":"编辑文案","edit-draft","primary small","edit",attrs)}
        ${c.picked_at?"<strong>已选用</strong>":button("选用拍法","pick","secondary small","check",attrs)}
        ${review}${button("下载双语拍摄单","download-overseas-plan","secondary small","download",attrs)}
        ${button("记录拍摄条件","shoot-notes","text-btn","",attrs)}
        </div><div class="wb-line wb-status">${published?"已发布":status}${confirm}</div>`:""}
      ${draftCard(c,null,false,overseas?"":draftFeature(c,source?.platform||brief?.platform,pick))}
      ${overseas?"":`<div class="wb-controls wb-next">${review}${confirm}</div>`}
      ${reviewNotes(c)}
      <details class="wb-source"><summary>查看来源与再创作</summary>${brief?briefPanel(brief):source?sourcePanel(source):"原资料已移除"}</details>
    </div>${!overseas && !top.length && items.length>1?alternatives(items,c):""}</div>`;
}
function transferButton(to) {
  const from=to==="overseas"?S.original:S.overseasForm;
  if (!from) return "";
  return button(to==="overseas"?"带到海外创作":"带到国内创作","transfer","text-btn","",`type="button" data-to="${to}"`);
}
Object.assign(actions,{
  "shoot-notes":el=>{
    const c=creationById(el.dataset.id), d=c.data;
    assetModal(null,{name:("拍摄记录 · "+d.title).slice(0,80),kind:"其他",
      content:[`${d.title} · 版本 ${c.revision}`,shootSetupText(d.shoot_setup),"实际道具与场景","需返工的镜头","下次沿用的拍摄条件"].join("\n\n")});
  },
  "focus-draft":el=>focusDraft(el.dataset.id),
  "read-choice":async el=>{
    const id=el.dataset.id;
    if (id!==S.focusCreation) await focusDraft(id);
    if (S.page==="draft" && id===S.focusCreation) $(".wb-reading")?.scrollIntoView({block:"start"});
  },
  "compare-drafts":el=>compareDrafts(creationById(S.focusCreation),el.dataset.blind==="true"),
  "read-comparison":el=>{close();return focusDraft(el.dataset.id);},
  "jump-create":()=>{
    $("#create-goal").focus({preventScroll:true});
    $("#create-form").closest("section").scrollIntoView({block:"start"});
  },
  "one-person":()=>{S.onePerson=!(S.onePerson ?? /一人|单人|1\s*人|一个人/.test(briefOf(S.creationSource)?.data.requirements||"")); render();},
  pick:async el=>{
    const id=el.dataset.id, current=S.focusCreation, key=workspaceKey();
    await changeDesk({action:"pick",id,revision:creationById(id).revision},"已设为本批选稿");
    if (id!==current && key===workspaceKey() && S.page==="draft" && S.focusCreation===current && creationById(id)?.picked_at) await focusDraft(id);
  },
  "use-asset":el=>{
    const id=el.dataset.id;
    if(!S.workspace.assets.some(a=>a.id===id && a.kind!=="账号")) return;
    if (!S.original.assets.includes(id)) S.original.assets.push(id);
    S.entry="original"; saveDraft(); return navigate("discover");
  },
  transfer:el=>{
    const abroad=el.dataset.to==="overseas";
    const [from,to]=abroad?[S.original,S.overseasForm]:[S.overseasForm,S.original];
    if(!(from.topic || from.temporary || from.assets.length))return toast("请先填写主题或选择资料");
    if ((to.topic||to.temporary||to.assets.length) && !confirm("替换目标草稿的创作方式、主题、业务资料和已选素材？其他设置会保留。")) return;
    Object.assign(to,{creative_mode:from.creative_mode,topic:from.topic,temporary:from.temporary,assets:[...from.assets]});
    if (abroad) drafts.save(workspaceKey()+":overseas",to);
    else {S.entry="original";saveDraft();}
    navigate(el.dataset.to); toast("已带入同项目资料，请核对当地价格与适用条件");
  }
});

const reviewStates={pending:"待审",approved:"已通过",changes:"需修改"};
const isMovie=c=>!!c.stage;
const titleOf=c=>isMovie(c)?c.title:c.data.title;
function currentReviews(c) {
  return desk().reviews.filter(r=>(r.creation||r.movie)===c.id && r.revision===c.revision && r.digest===(c.source_digest||""));
}
function reviewNotes(c) {
  return currentReviews(c).map(r=>`<div class="wb-note"><strong>${esc(r.name)} · ${reviewStates[r.decision]}</strong> ${esc(r.note)}</div>`).join("");
}
const delivered = c => desk().deliveries?.some(row=>row.target===c.id && row.revision===c.revision && row.digest===(c.source_digest||""));
function deliveryButton(c) {
  if(delivered(c))return "<strong>已交付</strong>";
  return button("标记已交付","deliver","secondary small","",`type="button" data-id="${c.id}" data-kind="${isMovie(c)?"movie":"creation"}"`);
}
function workStatus(c) {
  if (c.tracking?.status==="published") return hasGoalResult(c) ? "已回填" : "待回填";
  const reviews=currentReviews(c);
  if(reviews.some(r=>r.decision==="changes") || Object.values(c.marks||{}).includes("changes")) return "需修改";
  if(reviews.some(r=>r.decision==="pending")) return "待审";
  if(delivered(c))return "已交付";
  if(c.ready_at || c.stage==="complete") return "可交付";
  if (reviews.length) return "审阅通过";
  if (isMovie(c)) return remakeStageNames[c.stage];
  return c.picked_at?"已选":localTop([c]).length?"本地第 "+c.platform_review.rank+" 名":"候选";
}
function rememberWork(id) {
  try {localStorage.setItem("daolook-last:"+workspaceKey(),id);} catch {}
}
function projectRows() {
  const groups=new Map();
  for(const c of S.workspace.creations) {
    const key=batchKey(c);
    if(!groups.has(key)) groups.set(key,[]);
    groups.get(key).push(c);
  }
  const rows=[...groups.values()].map(items=>({work:preferred(items),items,stamp:items[0].created_at}));
  for (const work of desk().movies) rows.push({work,stamp:work.updated_at});
  return rows.sort((a,b)=>b.stamp.localeCompare(a.stamp));
}
function resumeButton(c,label,style="secondary small") {
  return button(label,isMovie(c)?"continue-video":"focus-draft",style,"arrow",`data-id="${c.id}"`);
}
function projectHome() {
  const rows=projectRows();
  if(!rows.length) return heading("项目进度")+empty("还没有作品","从一份资料或一段视频开始。",button("开始创作","discover","primary","spark"));
  let id;
  try {id=localStorage.getItem("daolook-last:"+workspaceKey());} catch {}
  const open=c=>c && !c.ready_at && c.tracking?.status!=="published" && (c.stage!=="complete" || workStatus(c)==="需修改");
  const recent=creationById(id)||desk().movies.find(w=>w.id===id);
  const first=open(recent)?recent:rows.find(row=>open(row.work))?.work;
  return heading("项目进度","",button(S.workspace.pagination?.more?"交接清单（已加载）":"交接清单","handoff","secondary small","download")+button("新建创作","discover","primary small","plus"))+
    (first?`<section class="wb-resume"><div><small>继续上次工作 · ${workStatus(first)} · 版本 ${first.revision}</small><h2>${esc(titleOf(first))}</h2></div>
      ${isMovie(first)?resumeButton(first,"继续复刻","primary"):button("继续编辑","edit-draft","primary","edit",`data-id="${first.id}"`)}</section>`:"")+
    `<div class="wb-list">${rows.map(({work:c,items,stamp})=>{
      const video=isMovie(c), label=video?"视频复刻":c.data.overseas?"海外创作":"国内创作";
      const other=items?localTop(items).filter(row=>row!==c):[];
      const links=other.map(row=>`<button class="wb-extra" data-action="focus-draft" data-id="${esc(row.id)}">第 ${row.platform_review.rank} 名 · ${esc(titleOf(row))}</button>`).join("");
      return `<section class="wb-row"><div><small>${label} · ${date(stamp)} · ${items?items.length+" 份 · ":""}版本 ${c.revision}</small>
        <h3>${esc(titleOf(c))}</h3>${links}${reviewNotes(c)}</div><span class="stage-pill">${workStatus(c)}</span>
        ${resumeButton(c,video?"查看作品":"查看本批")}</section>`;
    }).join("")}</div>`;
}
function effectsPage() {
  const stage=S.stage||"all";
  const rows=S.workspace.creations.filter(c=>inStage(c,stage));
  const names = new Map(accounts().map(a=>[a.id,a.name]));
  const tools = names.size ? button("导入效果","results-import","secondary small","folder") : "";
  const listing = rows.map(c=>{
    const t=c.tracking || {}, published=t.status==="published";
    const platform=t.platform || c.data.target_platform || sourceOf(c.source_id)?.platform || briefOf(c.source_id)?.platform;
    const meta=[workStatus(c),platform && platformLabel(platform),names.get(t.account_id),date(t.published_at||c.created_at)];
    return `<div class="wb-row"><div><small>${esc(meta.filter(Boolean).join(" · "))}</small><h3>${esc(c.data.title)}</h3>
      ${published?resultSummary(c):""}</div><div class="actions">
      <button class="text-btn" data-action="publish" data-id="${esc(c.id)}">${published?"发布信息":"已在平台发布"}</button>
      ${resumeButton(c,"查看稿件")}</div></div>`;
  }).join("");
  const empty = S.workspace.pagination?.more ? "已加载的稿件中暂无匹配项。" : "暂无符合条件的稿件。";
  return heading("发布与效果","",tools)+productionBoard(S.workspace.creations)+
    `<div class="wb-list effects-list">${listing||`<p class="hint">${empty}</p>`}</div>`;
}
async function changeDesk(data,message) {
  const key=workspaceKey();
  await post("/api/workbench",body(data));
  if(key!==workspaceKey()) return;
  await refresh();
  if(key!==workspaceKey()) return;
  render(); if(message) toast(message);
}
async function loadInbox() {
  const key=workspaceKey(), rows=await api("/api/reviews");
  if (workspaceKey()===key && S.page==="team") {S.inbox=rows;render();}
}
function teamPage() {
  const {members,reviews,movies}=desk();
  const section=(title,content,action="")=>`<section class="wb-list"><div class="wb-line"><h2>${title}</h2>${action}</div>${content}</section>`;
  const row=(title,subtitle,action)=>`<div class="wb-row"><div><strong>${esc(title)}</strong><div class="wb-note">${esc(subtitle)}</div></div>${action}</div>`;
  return heading("团队审阅","",button("刷新","reload-team","secondary small","refresh"))+
    section("收到的审阅",S.inbox?S.inbox.map(r=>row(r.title,`${r.project_name} · 版本 ${r.revision} · ${reviewStates[r.decision]}`,
      button("打开审阅","open-review","secondary small","",`data-id="${r.id}"`))).join("")||"<p>还没有收到作品。</p>":"正在读取…")+
    section("项目审阅人",`<p>我的审阅编号　<code>${esc(S.boot.user.id)}</code>　${button("复制","copy-code","text-btn","copy")}</p>`+
      members.map(r=>row(r.name,r.reviewer,button("移除","remove-reviewer","text-btn","",`data-id="${r.reviewer}"`))).join(""),
      button("添加审阅人","add-reviewer","secondary small","plus"))+
    section("本项目送审记录",reviews.map(r=>{
      const c=r.creation?creationById(r.creation):movies.find(w=>w.id===r.movie);
      const status=c && !currentReviews(c).includes(r)?"旧版":reviewStates[r.decision];
      return row(c?titleOf(c):"历史作品",`${r.name} · 版本 ${r.revision} · ${status}　${r.note}`,
        `<div class="actions">${c?resumeButton(c,"查看当前版"):""}${button("撤回","revoke-review","text-btn","",`data-id="${r.id}"`)}</div>`);
    }).join("")||"<p>打开稿件或成片，选择「送审」。</p>");
}
function reviewerFields() {
  return `<label class="field"><span>对方的审阅编号</span><input id="wb-code" autocomplete="off" maxlength="64" placeholder="在对方的「团队审阅」页复制"></label>
    <label class="field"><span>称呼</span><input id="wb-name" maxlength="40"></label>${button("添加审阅人","save-reviewer","primary")}`;
}
function assignDialog(c) {
  const {members}=desk();
  S.reviewTarget={id:c.id,kind:isMovie(c)?"movie":"creation",revision:c.revision,digest:c.source_digest||"",key:workspaceKey()};
  modal("送审 · 版本 "+c.revision,`<h3>${esc(titleOf(c))}</h3><p>对方只能查看项目名和这版${isMovie(c)?"成片":"文案与脚本"}，可提交一次意见。修改后需重新送审。</p>
    ${members.length?`<label class="field"><span>审阅人</span><select id="wb-reviewer">${members.map(r=>`<option value="${r.reviewer}">${esc(r.name)}</option>`).join("")}</select></label>
    ${button("确认送审","send-review","primary")}`:reviewerFields()}`);
}
async function openReview(id) {
  const key=workspaceKey(), r=await api("/api/reviews/"+id);
  if(key!==workspaceKey() || S.page!=="team")return;
  const d=r.copy;
  const list=(label,items)=>Array.isArray(items)&&items.length?`<p><strong>${label}</strong><br>${items.map(s=>esc(s)).join("<br>")}</p>`:"";
  const line=(label,val)=>typeof val==="string"&&val.trim()?`<p><strong>${label}：</strong>${esc(val)}</p>`:"";
  const bm=d.brand_memory||{};
  const comments=d.comments?list("互动提问",d.comments.atmosphere)+list("补充说明",d.comments.knowledge)+line("置顶评论",d.comments.pinned):"";
  const content=r.video?`<video class="wb-video" controls playsinline src="/api/reviews/${id}/video"></video>`:
    line("岗位与切角",[d.direction,d.angle,d.role].filter(Boolean).join(" · "))+
    line("封面 / 首图",d.cover_text)+line("前三秒钩子",d.hook)+
    `<p>${esc(d.body)}</p><p>${esc((d.tags||[]).join(" "))}</p>`+
    line("品牌主张",bm.claim)+line("共用识别动作",bm.visual_anchor)+line("拍摄方式",bm.shoot_mode)+
    list("分镜",d.storyboard)+list("配图建议",d.image_suggestions)+list("拍摄清单",d.shooting_list)+comments+
    `<p>${esc(d.script||"")}</p><p>${esc(d.translation_zh||"")}</p>`+
    (d.shots||[]).map((s,i)=>`<p>${i+1}. ${esc([s.action,s.line,s.translation_zh,s.screen_text,s.screen_text_zh].filter(Boolean).join("\n"))}</p>`).join("");
  modal("作品审阅 · 版本 "+r.revision,`<h3>${esc(d.title)}</h3><div class="wb-review">${content}</div>
    ${r.decision!=="pending"?`<p>${reviewStates[r.decision]}　${esc(r.note)}</p>`:`<label class="field"><span>审阅意见 · 提交后不可修改</span><textarea id="wb-opinion" maxlength="1000"></textarea></label>
    <div class="actions">${["approved","changes"].map(status=>button(status==="approved"?"通过":"请修改","respond-review",status==="approved"?"primary":"secondary","",`data-id="${id}" data-status="${status}"`)).join("")}</div>`}`);
}
Object.assign(actions,{
  deliver:el=>{
    const {id,kind}=el.dataset, work=kind==="movie"?remakeState().work:creationById(id);
    if(work?.id!==id || !confirm("确认这版已交付？将记录交付时间，不会对外发送或发布。"))return;
    return changeDesk({action:"deliver",id,kind,revision:work.revision,digest:work.source_digest||""},"交付已记录");
  },
  "continue-video":el=>openRemake(el.dataset.id),
  "reload-team":async()=>{await refresh();await loadInbox();},
  "copy-code":async()=>{await navigator.clipboard.writeText(S.boot.user.id);toast("审阅编号已复制");},
  "add-reviewer":()=>{S.reviewTarget=null;modal("添加审阅人",reviewerFields());},
  "save-reviewer":async()=>{
    const target=S.reviewTarget, key=workspaceKey();
    await changeDesk({action:"member",id:$("#wb-code").value.trim(),name:$("#wb-name").value.trim()},"审阅人已添加");
    if (key!==workspaceKey() || !$("#wb-code")) return;
    close();
    if(target) {
      const work=target.kind==="movie"?remakeState().work:creationById(target.id);
      if(work?.id===target.id && work.revision===target.revision) assignDialog(work);
    }
  },
  "remove-reviewer":el=>confirm("移除此人会同时删除其在本项目的送审记录和意见，并收回访问权限。继续？") &&
    changeDesk({action:"remove",id:el.dataset.id},"已移除"),
  "revoke-review":el=>confirm("撤回会收回访问权限并删除这次审阅的意见，继续？") && changeDesk({action:"revoke",id:el.dataset.id},"已撤回"),
  assign:el=>assignDialog(creationById(el.dataset.id)),
  "assign-movie":()=>assignDialog(remakeState().work),
  "send-review":async()=>{
    const {key,...target}=S.reviewTarget;
    if(key!==workspaceKey())return;
    await changeDesk({action:"assign",...target,reviewer:$("#wb-reviewer").value},"已送到对方的团队审阅页");
    if (key===workspaceKey()) close();
  },
  "open-review":el=>openReview(el.dataset.id),
  "respond-review":async el=>{
    const key=workspaceKey();
    await post("/api/reviews/"+el.dataset.id,{decision:el.dataset.status,note:$("#wb-opinion").value});
    if(key!==workspaceKey())return;
    close();await loadInbox();toast("意见已提交");
  },
  handoff:()=>{
    const rows=projectRows().map(({work:c})=>[
      isMovie(c)?"视频复刻":c.data.overseas?"海外创作":"国内创作",
      S.boot.projects.find(p=>p.id===S.project)?.name||"",
      isMovie(c)?"":(briefOf(c.source_id)?.data.topic || sourceOf(c.source_id)?.data.title || ""),
      c.data?.demo || c.mode==="demo" ? "演示作品" : "",
      titleOf(c),`版本 ${c.revision} · ${workStatus(c)}`,
      ...(!c.ready_at ? (c.data?.quality?.issues||[]) : []),
      ...currentReviews(c).map(r=>`${r.name} · ${reviewStates[r.decision]}　${r.note}`),
      isMovie(c)?Object.entries(c.marks).map(([i,status])=>`第 ${Number(i)+1} 镜 · ${markLabels[status]}`).join("\n"):
        c.data.overseas?overseasPlanText(c.data):CreationTools.publicCopy(c.data),
    ].filter(Boolean).join("\n"));
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([rows.join("\n\n————\n\n")],{type:"text/plain;charset=utf-8"}));
    a.download="项目交接清单.txt"; a.click(); setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }
});

// Only offer a literal, unambiguous replacement in this exact draft body.
function canFix(check,body) {
  if(!check.suggestion || !check.value || !body || !check.sentence || !body.includes(check.sentence)) return false;
  const index=body.indexOf(check.value);
  return index!==-1 && index===body.lastIndexOf(check.value) && !/\d/.test(body[index-1]||"") &&
    !/\d/.test(body[index+check.value.length]||"");
}
function scheduleChecks(session,values) {
  const box=$("#editor-checks");
  if(!box || !session.domestic)return;
  clearTimeout(session.timer);
  session.body=values.body;
  const snapshot=CreationTools.fingerprint(values);
  const copy=$('[data-action="copy-editor"]');
  const show=(quality,message="")=>{
    session.checks=quality?.claim_checks||[];
    box.innerHTML=editorFactChecks(quality)||`<p class="hint">${esc(message||"没有识别出可核对的事实，请对照原资料检查。")}</p>`;
    if(copy)copy.textContent=message||!session.checks.length||quality?.issues?.length?"复制待核对稿":"复制当前正文";
  };
  if(!session.dirty) return show(session.quality);
  show(null,"正在对照资料…");
  const current=()=>session===S.editSession && session.key===workspaceKey() && !session.saving && snapshot===CreationTools.fingerprint(editorValues());
  session.timer=setTimeout(async()=>{
    if(!current())return;
    try {
      const quality=await post("/api/creations/"+session.id+"/check",{project_id:session.project,revision:session.revision,changes:values});
      if(current())show(quality);
    }catch(error){if(current())show(null,"暂未核对 · "+error.message);}
  },450);
}
actions["locate-claim"]=el=>{
  const session=S.editSession, input=$("#edit-body"), sentence=session?.checks?.[Number(el.dataset.index)]?.sentence;
  if(!sentence || session.key!==workspaceKey() || session.body!==input.value)return;
  const start=input.value.indexOf(sentence);
  if(start<0)return;
  input.focus();
  input.setSelectionRange(start,start+sentence.length);
  input.scrollIntoView({block:"center"});
};
actions["fix-claim"]=el=>{
  const session=S.editSession, input=$("#edit-body"), check=session?.checks?.[Number(el.dataset.index)];
  if(!check || session.readonly || session.saving || session.key!==workspaceKey() || session.body!==input.value || !canFix(check,input.value))return;
  const index=input.value.indexOf(check.value);
  input.setRangeText(check.suggestion,index,index+check.value.length,"select");
  input.focus();updateEditorPreview();
};
const taskLabels={original:"内容创作",create:"参考改写",analyze:"内容拆解",cover:"封面生成",search:"海外搜索",facts:"资料整理",rewrite:"稿件改写",
  remake_analyze:"原片逐镜拆解",remake_board:"复刻人物分镜",remake_render:"复刻视频合成",pack_note:"笔记提图",pack_image:"图文配图",pack_vision:"灵感分析",pack_motion:"微动视频"};
function ledgerDescription(row) {
  const description=esc(row.description.replace(/\b[a-z_]+\b/g,key=>Object.hasOwn(taskLabels,key)?taskLabels[key]:key));
  const task=S.tasks.find(t=>t.id===row.task_id && t.project_id===S.project);
  const link=task?.result && ["SUCCEEDED","PARTIAL"].includes(task.state)?button("查看作品","task-result","text-btn","",`data-id="${task.id}"`):"";
  return description+(row.task_id?`<small class="wb-task">${esc(taskLabels[row.task_kind]||"任务")} · ${esc(row.task_id.slice(-6))} ${link}</small>`:"");
}
