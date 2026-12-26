"use strict";
const remakeStageNames = {source:"待拆解", analyzed:"待选人物", board:"待确认分镜", complete:"已生成"};
const remakeCost = kind => S.boot.rules["remake_"+kind] ?? {analyze:5,board:8,render:24}[kind];
const remakeQuery = () => "?project_id="+encodeURIComponent(S.project);
const remakeURL = (id, suffix="") => "/api/remakes/"+encodeURIComponent(id)+suffix+remakeQuery();
const remakePhotoURL = id => "/api/remake-actors/"+encodeURIComponent(id)+"/photo"+remakeQuery();
const workActive = work => work?.task && !["SUCCEEDED","FAILED","CANCELLED","PARTIAL"].includes(work.task.state);
const timeMark = n => Number(Number(n).toFixed(1));
let remakeRequest = 0, remakeTimer;
function remakeState() {
  if (!S.remake || S.remake.key !== workspaceKey()) {
    S.remake = {key:workspaceKey(), library:null, work:null, selected:0, draft:null, actor:"", choosing:false, link:""};
  }
  return S.remake;
}
async function loadRemakes(id="", poll=false) {
  clearTimeout(remakeTimer);
  const state = remakeState(), request = ++remakeRequest, key = workspaceKey();
  const current = () => workspaceKey() === key && S.page === "remakes" && request === remakeRequest;
  const previous = state.work;
  try {
    const [library, work] = await Promise.all([
      poll && state.library ? state.library : api("/api/remakes"+remakeQuery()),
      id ? api(remakeURL(id)) : null
    ]);
    if (!current()) return;
    if (work?.id !== previous?.id || work?.revision !== previous?.revision) {
      state.selected = work ? restoreShot(work) : 0; state.draft = null; state.choosing = false;
      state.actor = work?.actor_id || ""; state.garment=work?.garment_asset_id || ""; state.variantKey="";
      state.sound = null; state.motion = false; state.editing = false;
    }
    state.error = ""; state.library = library; state.work = work;
    if (work) rememberWork(work.id);
    if (poll && workActive(previous) && !workActive(work)) {
      await refresh();
      if (!current()) return;
      state.library = await api("/api/remakes"+remakeQuery());
      if (!current()) return;
    }
    if (!poll || JSON.stringify(previous?.task) !== JSON.stringify(work?.task) || work?.revision !== previous?.revision) render();
    if (workActive(work)) remakeTimer = setTimeout(() => {
      if (current()) loadRemakes(id,true);
    }, 1600);
  } catch (err) {
    if (current()) {
      state.error = err.message; state.retryId = id; render();
    }
  }
}
async function openRemake(id) {
  S.page = "remakes";
  const hash = id ? "remakes/"+id : "remakes";
  if (location.hash.slice(1) !== hash) location.hash = hash;
  const s = remakeState();
  s.target = id;
  if (s.work?.id !== id) {s.work = null;s.draft=null;s.choosing=false;s.error="";}
  render();
  await loadRemakes(id);
  window.scrollTo({top:0});
}
function remakePlayer(w, slot, label, muted=false) {
  return `<figure class="rm-player"><figcaption>${esc(label)}</figcaption><video id="rm-${slot}" aria-label="${esc(label)}" controls playsinline preload="metadata" ${muted?"muted":""} src="${esc(remakeURL(w.id,"/media/"+slot))}"></video></figure>`;
}
function remakeLibrary(s) {
  const works = s.library?.works || [], demo = S.boot.mode === "demo";
  const first=remakeCost("analyze"), board=remakeCost("board"), final=remakeCost("render");
  return heading("视频复刻")+`<div class="wb-quote"><strong>完整生成一次约 ${first+board+final} 积分</strong>
    <span>拆解 ${first} ＋ 分镜 ${board} ＋ 合成 ${final}。按步扣分，可在 ${first+board} 分时下载分镜包。</span>
    <a href="/examples.html#movie">免费对照原片与样片 ↗</a></div>`+
    `<div class="rm-intake${demo?"":" rm-intake-live"}"><form id="rm-source-form" class="panel rm-source">
      <h2>导入参考原片</h2>
      <label class="field"><span>分享链接</span><input id="rm-link" type="text" maxlength="3000" value="${esc(s.link)}" placeholder="抖音、小红书分享链接或 MP4 直链"></label>
      <label class="field"><span>或上传本地 MP4 <small>最多 25 MB，最长 3 分钟</small></span><input type="file" id="rm-upload" accept="video/mp4,.mp4"></label>
      <details class="rm-more"><summary>补充口播或字幕</summary><label class="field"><span>原片文字</span><textarea id="rm-transcript" maxlength="12000" rows="3"></textarea></label></details>
      <button class="btn primary" type="submit">${icon("spark")}拆解原片 · ${remakeCost("analyze")} 积分</button>
    </form>${demo?`<section class="panel rm-example"><img src="${esc(remakePhotoURL("example"))}" alt="外套搭配示例中的插画人物"><div><h2>四个镜头看外套搭配</h2><p>16 秒 · 演示原片</p>${button("体验示例 · "+remakeCost("analyze")+" 积分","rm-sample","secondary small","arrow")}</div></section>`:""}</div>
    <div class="rm-section-title"><h2>复刻记录</h2></div>${works.length?`<div class="rm-history">${works.map(w=>`<button data-action="rm-open" data-id="${esc(w.id)}">${w.stage!=="source"?`<img loading="lazy" src="${esc(remakeURL(w.id,"/media/frame-0"))}" alt="">`:icon("video")}<span><strong>${esc(w.title)}</strong><small>${esc(date(w.updated_at))} · ${esc(remakeStageNames[w.stage])}${w.mode==="demo"?" · 演示":""}</small></span>${icon("arrow")}</button>`).join("")}</div>`:`<p class="muted">这个项目还没有复刻作品。</p>`}`;
}
function remakeSteps(w, choosing) {
  const active = w.stage==="source"?0:w.stage==="analyzed"?(choosing?1:0):w.stage==="complete"?3:choosing?1:2;
  return `<ol class="rm-steps" aria-label="复刻进度">${["原片拆解","出镜人物","分镜确认","视频成片"].map((label,i)=>`<li ${i===active?'aria-current="step"':""} class="${i<=active?"reached":""}">${i<active?icon("check"):""}${label}</li>`).join("")}</ol>`;
}
function rmMotionValue(result) {
  if (!result || result.status==="unavailable") return "未取得测量";
  if (result.status!=="measured") return "特征点跟踪不足";
  return Number(result.spanPercent).toLocaleString("zh-CN",{maximumFractionDigits:2})+"%";
}
function rmSourceMotion(shot) {
  const m=shot.source_motion;
  return m ? `<p>特征位移幅度 ${rmMotionValue(m)} · ${timeMark(m.start)}–${timeMark(m.end)} 秒${m.requestedWindow?"（连续跟踪片段）":""}</p>` : "";
}
function remakeStyle(work) {
  const fields = Object.entries(work.visual_style || {}).filter(([,value]) => value);
  if (!fields.length) return "";
  return `<details class="rm-more"><summary>全片视觉风格</summary><dl>${fields.map(([label,value]) =>
    `<dt>${esc(label)}</dt><dd>${esc(value)}</dd>`).join("")}</dl></details>`;
}
function remakeAnalysis(w) {
  return `<section class="panel rm-panel"><h2>原片怎么拍</h2><p class="rm-summary">${esc(w.summary)}</p><ol class="rm-shots">${w.shots.map((shot,i)=>`<li><button data-action="rm-seek" data-time="${Number(shot.at)}" aria-label="播放原片第 ${i+1} 镜"><img src="${esc(remakeURL(w.id,"/media/frame-"+i))}" alt=""><span>${timeMark(shot.start)}–${timeMark(shot.end)} 秒</span></button><div><h3>${esc(shot.title)}</h3><p>${esc(shot.purpose)}</p><details><summary>镜头与动作</summary><p>${esc(shot.camera)}。${esc(shot.action)}</p><p>${esc(shot.scene)}</p>${rmSourceMotion(shot)}</details></div></li>`).join("")}</ol>
    ${remakeStyle(w)}<details class="rm-more"><summary>口播依据 · ${esc(w.transcript_source)}</summary><p>${esc(w.transcript || "本次按画面拆解。")}</p></details>
    ${button("选择出镜人物","rm-choose","primary","user")}</section>`;
}
function remakeActors(s,w) {
  const saved=s.library?.actors||[], photos=[...(s.library?.photos||[])];
  if(w.garment_asset_id && !photos.some(p=>p.id===w.garment_asset_id))photos.push({id:w.garment_asset_id,name:w.garment_name});
  const actors = [{id:"source",name:"保留原片人物"},...(w.mode==="demo"?[{id:"example",name:"阿栗 · 示例角色",has_voice:false}]:[]),...saved];
  return `<section class="panel rm-panel"><div class="rm-section-title"><h2>出镜人物</h2>${button("添加人物","rm-add-actor","secondary small","plus")}</div>
    <form id="rm-actor-select"><fieldset class="rm-actors"><legend class="sr-only">选择出镜人物</legend>${actors.map(p=>`<label class="rm-actor"><input type="radio" required name="rm-person" value="${esc(p.id)}" ${(s.actor||"source")===p.id?"checked":""}><img src="${esc(p.id==="source"?remakeURL(w.id,"/media/frame-0"):remakePhotoURL(p.id))}" alt=""><span><strong>${esc(p.name)}</strong>${p.has_voice?"<small>含人物声音</small>":""}</span></label>`).join("")}</fieldset>
    <details class="rm-more" ${s.garment?"open":""}><summary>服装参考图（选填）</summary><label class="field"><span>项目商品图</span><select id="rm-garment-select"><option value="">沿用原片服装</option>${photos.map(p=>`<option value="${esc(p.id)}" ${s.garment===p.id?"selected":""}>${esc(p.name)}</option>`).join("")}</select></label>
      <label class="field"><span>或上传服装商品图 <small>JPG、PNG、WebP，最多 2 MB</small></span><input id="rm-garment-upload" type="file" accept="image/jpeg,image/png,image/webp"></label></details>
    <div class="actions"><button type="button" class="btn secondary" data-action="rm-back-review">返回</button><button class="btn primary" type="submit">生成分镜图与提示词 · ${remakeCost("board")} 积分</button></div></form>
    ${saved.length?`<details class="rm-more"><summary>管理人物</summary>${saved.map(p=>`<div class="rm-section-title"><span>${esc(p.name)}</span>${button("删除","rm-delete-actor","text-btn","trash",`data-id="${esc(p.id)}"`)}</div>`).join("")}</details>`:""}</section>`;
}
function remakeActorModal() {
  const photos = remakeState().library?.photos || [];
  modal("添加出镜人物",`<form id="rm-actor-form">${field("人物名称","rm-actor-name")}<label class="field"><span>项目人物照片</span><select id="rm-existing-photo"><option value="">选择照片</option>${photos.map(p=>`<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("")}</select></label>
    <label class="field"><span>或上传人物照片 <small>JPG、PNG、WebP，最多 2 MB</small></span><input type="file" accept="image/jpeg,image/png,image/webp" id="rm-new-photo"></label>
    <label class="field"><span>本人声音样本（选填）<small>2–15 秒 WAV 或 MP3，最多 2 MB</small></span><input type="file" accept=".wav,.mp3,audio/mpeg,audio/wav" id="rm-voice-file"></label>
    <details class="rm-more"><summary>方舟认证真人素材</summary><p>填写当前方舟账号有权使用的素材 ID。普通成员需在「我的模型平台」配置自己的视频平台。</p>${field("已认证人像 ID","rm-portrait-uri")}${field("已认证声音 ID（可替代声音样本）","rm-voice-uri")}</details>
    <button class="btn primary full" type="submit">保存人物</button></form>`);
}
function remakeBoard(s,w) {
  const shots=s.draft || w.shots, i=s.selected, shot=shots[i], seconds=shots.reduce((n,v)=>n+v.seconds,0);
  const demo=w.mode==="demo", sound=s.sound || (demo?"silent":w.has_voice?"actor":"native");
  return `<section class="panel rm-panel"><div class="rm-section-title"><h2>核对分镜</h2>${button("更换人物或服装","rm-choose","text-btn","user")}</div>
    <div class="rm-shot-nav" aria-label="选择分镜">${shots.map((v,n)=>`<button class="${i===n?"selected":""}" aria-pressed="${i===n}" data-action="rm-shot" data-index="${n}"><img alt="" src="${esc(remakeURL(w.id,"/media/board-"+n))}"><span>${n+1} · ${markLabels[w.marks?.[n]]||"待看"}</span></button>`).join("")}</div>
    <h3>${esc(shot.title)}</h3>${shotControls(w,i)}<div class="rm-pair">${[["frame","原片关键帧 · "+timeMark(shot.at)+" 秒"],["board","复刻参考图 · "+w.actor_name]].map(([slot,title])=>`<figure><figcaption>${esc(title)}</figcaption><img src="${esc(remakeURL(w.id,"/media/"+slot+"-"+i))}" alt="${esc(title)}"></figure>`).join("")}</div>
    ${w.garment_asset_id?`<details class="rm-more rm-wardrobe"><summary>服装参考 · ${esc(w.garment_name)}</summary><img alt="所选服装商品图" src="${esc(remakeURL(w.id,"/media/garment"))}"></details>`:""}
    <details class="rm-more rm-motion-review"><summary>查看原片动作参考</summary><video controls muted playsinline preload="none" aria-label="本镜无声动作参考" src="${esc(remakeURL(w.id,"/media/motion-"+i))}"></video>${rmSourceMotion(shot)}</details>
    <details class="rm-more" ${s.editing?"open":""} id="rm-edit-details"><summary>镜头提示词与台词</summary><p>${esc(shot.camera)} · ${esc(shot.action)}</p>
      <label class="field"><span>视频提示词</span><textarea id="rm-prompt" maxlength="1500" rows="3">${esc(shot.prompt)}</textarea></label>
      <label class="field"><span>台词</span><textarea id="rm-dialogue" maxlength="500" rows="2">${esc(shot.dialogue)}</textarea></label>
      <label class="field"><span>本镜时长（4–15 秒）</span><input id="rm-seconds" type="number" min="4" max="15" value="${shot.seconds}"></label>
      ${button("保存分镜","rm-save","secondary small","check")}</details>
    ${remakeStyle(w)}<div class="rm-generate"><label class="field"><span>成片声音</span><select id="rm-sound">${(demo?[["silent","演示样片 · 静音"]]:[...(w.has_voice?[["actor","所选人物的声音"]]:[]),["native","模型配音"],["silent","静音"]]).map(([v,l])=>`<option value="${v}" ${sound===v?"selected":""}>${l}</option>`).join("")}</select></label>
    ${demo?"":`<label class="check-row"><input id="rm-motion" type="checkbox" ${s.motion?"checked":""}>同时发送原片无声动作片段</label>${infoTip("动作参考说明","默认按已拆解的动作和分镜图生成。勾选后向视频模型发送本镜无声音轨的画面。方舟对含真人的参考视频有素材权限要求。")}`}
    <p class="hint" id="rm-runtime">${seconds} 秒 · 9:16 · ${shots.length} 镜</p><div class="actions">${button((demo?"生成分镜样片":"确认并生成成片")+" · "+remakeCost("render")+" 积分","rm-render","primary","video")}${button("下载分镜包","rm-pack","secondary","download")}${!w.pack_version?deliveryButton(w):""}</div></div></section>`;
}
function remakeCompleted(w) {
  const comparison=w.output_motion;
  const motion=comparison ? `<details class="rm-more rm-motion-results"><summary>逐镜运动对照</summary>
    <table><caption>同一镜头相对时段内的特征位移幅度，按画幅归一化。</caption><thead><tr><th scope="col">镜头</th><th scope="col">原片</th><th scope="col">成片</th></tr></thead><tbody>
    ${w.shots.map((s,i)=>`<tr><th scope="row"><button class="text-btn" data-action="rm-compare-shot" data-index="${i}" aria-label="播放对照第 ${i+1} 镜">第 ${i+1} 镜 ▷</button></th><td>${rmMotionValue(s.source_motion)}<small>${timeMark(s.source_motion.start)}–${timeMark(s.source_motion.end)} 秒</small></td><td>${rmMotionValue(comparison[i])}<small>${timeMark(comparison[i].start)}–${timeMark(comparison[i].end)} 秒</small>${comparison[i]?.possibleSuppressedMotion===true?"<small>动幅偏小，建议回看</small>":""}</td></tr>`).join("")}
    </tbody></table></details>` : "";
  return `<section class="panel rm-panel"><div class="rm-section-title"><h2>原片与成片</h2>${button("同步对照播放","rm-sync","secondary small","video")}</div>
    <div class="rm-comparison">${remakePlayer(w,"original","参考原片",true)}${remakePlayer(w,"final",w.mode==="demo"?"分镜样片 · 静音演示":"我的成片")}</div>
    <div class="wb-line wb-zoom">${["original","final"].map((slot,i)=>button(i?"放大成片":"放大原片","rm-zoom","text-btn","",`data-slot="${slot}"`)).join("")}</div>
    <div class="entry-kinds">${w.shots.map((shot,i)=>`<button data-action="rm-watch" class="chip ${i===remakeState().selected?"active":""}" data-index="${i}">第 ${i+1} 镜 · ${markLabels[w.marks?.[i]]||"待看"}</button>`).join("")}</div>
    ${shotControls(w,remakeState().selected)}${reviewNotes(w)}
    <p class="hint">${esc(w.actor_name)} · ${w.shots.reduce((n,s)=>n+s.seconds,0)} 秒 · ${w.shots.length} 镜 · 9:16</p>${motion}
    <div class="actions"><a class="btn primary" download="daolook-remake.mp4" href="${esc(remakeURL(w.id,"/media/final")+"&download=1")}">${icon("download")}下载 MP4</a>${button("下载分镜包","rm-pack","secondary","download")}${!w.pack_version?deliveryButton(w):""}${w.pack_version?"":button("送审成片","assign-movie","secondary","")}${button("用这套分镜做新版本","rm-variant","secondary","plus")}</div></section>`;
}
function remakePage() {
  const s=remakeState(), w=s.work;
  if (s.error) return heading("视频复刻")+`<div role="alert" class="notice">${esc(s.error)} ${button("重新读取","rm-reload","secondary small")}${button("返回复刻记录","rm-home","text-btn")}</div>`;
  if (!s.library || (s.target && !w)) return heading("视频复刻")+'<p class="loading-line"><span class="spinner"></span>读取作品中…</p>';
  if (!w) return remakeLibrary(s);
  const active=workActive(w), result=w.task?.result || {};
  const warning=w.task?.state==="FAILED"?`<p class="notice" role="alert">${esc(w.task.error)}。本次积分已退回。</p>`:"";
  const info=w.mode==="demo"?infoTip("演示作品说明","原片采样和 MP4 合成在本机执行。示例形象使用预制插画，自传照片生成构图样片。真实模式使用配置的模型生成新画面和声音。"):"";
  const title=`<div class="rm-section-title"><button class="back" data-action="rm-home">${icon("back")}复刻记录</button>${active?"":button("删除作品","rm-delete","text-btn","trash")}</div>`+heading(esc(w.title)+(info?" "+info:""))+remakeSteps(w,s.choosing)+remakeCharges(w);
  if(active) return title+`<section class="panel rm-progress" role="status"><span class="spinner"></span><h2>${esc(result.message || "任务已排队")}</h2>${result.total?`<progress max="${Number(result.total)}" value="${Number(result.done)}"></progress>`:"<progress></progress>"}<p class="muted">可以离开此页，稍后从复刻记录继续查看。</p></section>`;
  if(w.stage==="complete") return title+remakeCompleted(w);
  if(w.stage==="source") return title+warning+`<section class="panel rm-panel"><h2>原片已就绪</h2><label class="field"><span>补充口播或字幕（选填）</span><textarea id="rm-transcript" maxlength="12000" rows="3">${esc(w.transcript || "")}</textarea></label>${button("拆解原片 · "+remakeCost("analyze")+" 积分","rm-analyze","primary","spark")}</section>`;
  return title+warning+`<div class="rm-workspace"><aside class="panel rm-reference">${remakePlayer(w,"original","参考原片")}<p>${timeMark(w.duration)} 秒${w.mode==="demo"?" · 演示作品":""}</p>${w.url?`<a href="${esc(w.url)}" target="_blank" rel="noopener noreferrer">打开原片链接 ↗</a>`:""}</aside>${s.choosing?remakeActors(s,w):w.stage==="analyzed"?remakeAnalysis(w):remakeBoard(s,w)}</div>`;
}

async function rmBeginCreate(sample) {
  const s=remakeState(), key=workspaceKey(), project=S.project;
  if(s.creating) return;
  const upload=$("#rm-upload")?.files[0], url=$("#rm-link")?.value.trim() || "", transcript=$("#rm-transcript")?.value.trim() || "";
  if(!sample && Boolean(upload) === Boolean(url)) throw new Error("请选择本地 MP4，或填写一个原片链接");
  s.creating=true;
  try {
    let result;
    if(!sample && upload) {
      if(upload.size > 25*1024*1024) throw new Error("原片最多 25 MB");
      result=await api("/api/remakes/upload"+remakeQuery()+"&title="+encodeURIComponent(upload.name.replace(/\.mp4$/i,"").slice(0,130)),
                       {method:"POST",headers:{"Content-Type":"video/mp4"},body:upload});
    } else result=await post("/api/remakes",{project_id:project,sample,url,transcript});
    if(key!==workspaceKey())return;
    try { await post("/api/remakes/"+result.id+"/analyze",{project_id:project,revision:0,transcript}); }
    finally {if(key===workspaceKey() && S.page==="remakes")await openRemake(result.id);}
  } finally {s.creating=false;}
}
async function rmSubmit(stage, params={}) {
  const s=remakeState(), w=s.work, key=workspaceKey();
  if(!w || s.submitting) return;
  s.submitting=true;
  try {
    await post("/api/remakes/"+w.id+"/"+stage, body({revision:w.revision,...params}));
    if(key===workspaceKey() && s.work?.id===w.id && S.page==="remakes") await loadRemakes(w.id);
  } finally {s.submitting=false;}
}
async function rmSave(refreshView=false) {
  const s=remakeState(), w=s.work, key=workspaceKey();
  if(!s.draft)return;
  const next=await api(remakeURL(w.id),{method:"PATCH",body:JSON.stringify(body({revision:w.revision,shots:s.draft.map(({prompt,dialogue,seconds})=>({prompt,dialogue,seconds}))}))});
  if(key!==workspaceKey() || s.work?.id!==w.id || S.page!=="remakes") return;
  s.work=next;s.draft=null; rememberShot(next,s.selected);
  if(refreshView) {render();toast("分镜已保存");}
}
function rmReadFile(file, mime) {
  if(file.size>2*1024*1024) throw new Error("照片或声音样本最多 2 MB");
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(mime ? "data:"+mime+";base64,"+String(reader.result).split(",")[1] : reader.result);
    reader.onerror=()=>reject(new Error("文件读取失败"));reader.readAsDataURL(file);
  });
}
async function rmSaveActor() {
  const s=remakeState(), key=workspaceKey(), project=S.project, id=s.work?.id;
  const name=$("#rm-actor-name").value.trim(), photo=$("#rm-new-photo").files[0], voice=$("#rm-voice-file").files[0];
  let assetId=$("#rm-existing-photo").value;
  if(!name || (!assetId && !photo)) throw new Error("请填写人物名称并选择一张照片");
  if(photo && assetId) throw new Error("请选择一张项目照片，或单独上传新照片");
  const portrait_uri=$("#rm-portrait-uri").value.trim(),voice_uri=$("#rm-voice-uri").value.trim();
  if(voice && voice_uri) throw new Error("请选择一种人物声音来源");
  const clip=voice ? await rmReadFile(voice,/\.mp3$/i.test(voice.name)?"audio/mpeg":"audio/wav") : "";
  if(photo) {
    const selected=await post("/api/assets",{project_id:project,name:photo.name,kind:"图片",content:await rmReadFile(photo)});
    assetId=selected.id;
    if(key===workspaceKey() && $("#rm-new-photo")) {
      $("#rm-new-photo").value="";
      $("#rm-existing-photo").add(new Option(photo.name,assetId,true,true));
    }
  }
  const result=await post("/api/remake-actors",{project_id:project,name,asset_id:assetId,voice:clip,portrait_uri,voice_uri});
  if(key!==workspaceKey() || s.work?.id!==id || S.page!=="remakes")return;
  close();s.actor=result.id;await loadRemakes(id);toast("出镜人物已保存");
}
async function rmPrepareBoard() {
  const s=remakeState(), w=s.work, key=workspaceKey();
  if(s.preparing || s.submitting)return;
  s.preparing=true;
  try {
    const actor_id=$("input[name=rm-person]:checked")?.value;
    const file=$("#rm-garment-upload").files[0];
    let garment=$("#rm-garment-select").value;
    if(file) {
      const content=await rmReadFile(file);
      if(key!==workspaceKey() || s.work?.id!==w.id || S.page!=="remakes")return;
      const item=await post("/api/assets",body({kind:"图片",name:file.name,content}));
      if(key!==workspaceKey() || s.work?.id!==w.id || S.page!=="remakes")return;
      garment=item.id;
      s.garment=garment;
      $("#rm-garment-upload").value="";
      $("#rm-garment-select").add(new Option(file.name,garment,true,true));
      s.library.photos.unshift({id:garment,name:file.name});
    }
    await rmSubmit("board",{actor_id,garment_asset_id:garment});
  } finally {s.preparing=false;}
}
async function rmVariant() {
  const s=remakeState(), w=s.work, key=workspaceKey();
  if(s.copying)return;
  if(!confirm(`免费复制原片、人物分镜和需改标记，保留当前成片。新版本确认合成时将扣 ${remakeCost("render")} 积分。继续？`))return;
  s.copying=true;
  try {
    s.variantKey ||= crypto.randomUUID().replaceAll("-","");
    const created=await post("/api/remakes/"+w.id+"/variant",body({revision:w.revision,request_id:s.variantKey}));
    if(key===workspaceKey() && s.work?.id===w.id && S.page==="remakes") await openRemake(created.id);
  } finally {s.copying=false;}
}
function rmSync(buttonEl) {
  const source=$("#rm-original"), final=$("#rm-final"), shots=remakeState().work.shots;
  if(final.dataset.sync==="on" && !final.paused) {final.pause();return;}
  function align() {
    let left=final.currentTime;
    const shot=shots.find((shot,i)=>{if(left<shot.seconds || i===shots.length-1)return true;left-=shot.seconds;return false;});
    const rate=(shot.end-shot.start)/shot.seconds, at=shot.start+Math.min(left,shot.seconds)*rate;
    if(Math.abs(source.currentTime-at)>.24)source.currentTime=at;
    source.playbackRate=Math.min(4,Math.max(.25,rate*final.playbackRate));
  }
  const stop=()=>{source.pause();final.dataset.sync="";buttonEl.textContent="同步对照播放";final.ontimeupdate=final.onseeked=final.onpause=final.onended=null;};
  if(final.ended)final.currentTime=0;
  source.muted=true;align();final.dataset.sync="on";buttonEl.textContent="暂停对照";
  final.ontimeupdate=final.onseeked=align;final.onpause=final.onended=stop;
  return Promise.all([source.play(),final.play()]).catch(()=>{final.pause();stop();toast("请使用播放器播放");});
}
Object.assign(actions,{
  "rm-open":el=>openRemake(el.dataset.id), "rm-home":()=>openRemake(""),
  "rm-reload":()=>openRemake(remakeState().retryId || ""), "rm-sample":()=>rmBeginCreate(true),
  "rm-analyze":()=>rmSubmit("analyze",{transcript:$("#rm-transcript")?.value || ""}),
  "rm-choose":async()=>{const s=remakeState(), id=s.work.id;await rmSave();if(s===remakeState() && s.work?.id===id && S.page==="remakes"){s.choosing=true;render();}},
  "rm-back-review":()=>{remakeState().choosing=false;render();}, "rm-add-actor":remakeActorModal,
  "rm-save":()=>rmSave(true),
  "rm-seek":el=>{const v=$("#rm-original");v.currentTime=Number(el.dataset.time);return v.play();},
  "rm-shot":el=>{const s=remakeState();s.editing=$("#rm-edit-details")?.open;s.selected=Number(el.dataset.index);rememberShot(s.work,s.selected);render();},
  "rm-render":async()=>{
    const s=remakeState(), w=s.work;
    if(s.marking || s.submitting)return;
    const flagged=w.shots.flatMap((_,i)=>w.marks?.[i]==="changes"?[i+1]:[]);
    if(flagged.length && !confirm(`第 ${flagged.join("、")} 镜仍标为需改。继续生成将消耗 ${remakeCost("render")} 积分，确定继续？`))return;
    const sound=$("#rm-sound").value, motion=Boolean($("#rm-motion")?.checked);
    await rmSave();
    if(s.work?.id===w.id && s===remakeState() && S.page==="remakes") await rmSubmit("render",{sound,motion});
  },
  "rm-pack":async()=>{const s=remakeState(),id=s.work.id;await rmSave();if(s!==remakeState() || S.page!=="remakes" || s.work?.id!==id)return;const a=document.createElement("a");a.href=remakeURL(id,"/prompt-pack");a.download="daolook-storyboard.zip";a.click();},
  "rm-sync":rmSync, "rm-variant":rmVariant,
  "rm-compare-shot":el=>{
    const w=remakeState().work, i=Number(el.dataset.index), shot=w.shots[i], final=$("#rm-final");
    final.currentTime=w.output_motion[i].start;
    $("#rm-original").currentTime=shot.source_motion.start;
    if(final.paused || final.dataset.sync!=="on") return rmSync($('[data-action="rm-sync"]'));
  },
  "rm-delete":async()=>{const s=remakeState(), w=s.work;if(!confirm("删除这份复刻作品？原片、分镜和成片将永久移除。"))return;
    await api(remakeURL(w.id),{method:"DELETE",body:JSON.stringify(body({revision:w.revision}))});if(s===remakeState() && S.page==="remakes")await openRemake("");},
  "rm-delete-actor":async el=>{const s=remakeState();if(!confirm("删除这个项目人物？人物档案和声音样本将永久移除。"))return;await api("/api/remake-actors/"+el.dataset.id+remakeQuery(),{method:"DELETE"});if(s===remakeState() && S.page==="remakes")await loadRemakes(s.work.id);},
  "rm-reference":async el=>{const source=S.workspace.sources.find(x=>x.id===el.dataset.id);const s=remakeState();s.link=source?.url || "";await openRemake("");}
});
document.addEventListener("input",e=>{
  if(S.page!=="remakes")return;
  const s=remakeState();
  if(e.target.id==="rm-link")s.link=e.target.value;
  if(e.target.name==="rm-person")s.actor=e.target.value;
  if(e.target.id==="rm-garment-select"){s.garment=e.target.value;$("#rm-garment-upload").value="";}
  if(e.target.id==="rm-garment-upload" && e.target.files.length){s.garment="";$("#rm-garment-select").value="";}
  if(e.target.id==="rm-sound")s.sound=e.target.value;
  if(e.target.id==="rm-motion")s.motion=e.target.checked;
  const fieldById={"rm-prompt":"prompt","rm-dialogue":"dialogue","rm-seconds":"seconds"}, fieldName=fieldById[e.target.id];
  if(!fieldName || !s.work)return;
  if(!s.draft)s.draft=s.work.shots.map(shot=>({...shot}));
  s.draft[s.selected][fieldName]=fieldName==="seconds"?Number(e.target.value):e.target.value;
  if(fieldName==="seconds")$("#rm-runtime").textContent=s.draft.reduce((n,v)=>n+v.seconds,0)+" 秒 · 9:16 · "+s.draft.length+" 镜";
});

const markLabels={pending:"待看",approved:"已选",changes:"需改"};
function remakeCharges(w) {
  if(!w.costs?.length)return "";
  const lines=w.costs.map(t=>{
    const label=t.entries?.includes("REFUND")?"已退回":t.entries?.includes("SETTLE")?"已结算":t.entries?.includes("FREEZE")?"已冻结":"";
    return `<p>${date(t.created_at)} · ${taskLabels[t.kind]} · ${states[t.state]||t.state} · ${t.cost} 积分 ${label} · ${esc(t.id.slice(-6))}</p>`;
  });
  return `<details class="wb-options"><summary>本作品任务与积分 · ${lines.length} 笔</summary>${lines.join("")}</details>`;
}
const shotKey=w=>"daolook-shot:"+workspaceKey()+":"+w.id;
function rememberShot(w,i) {
  try {localStorage.setItem(shotKey(w),JSON.stringify([w.revision,i]));} catch {}
}
function restoreShot(w) {
  try {
    const [rev,i]=JSON.parse(localStorage.getItem(shotKey(w))||"[]");
    if (rev===w.revision && Number.isInteger(i) && w.shots?.[i])return i;
  }catch {}
  return Number(Object.keys(w.marks||{}).find(i=>w.marks[i]==="changes")||0);
}
function shotControls(w,i) {
  const shot=w.shots[i], final=w.stage==="complete";
  const indices=w.shots.map((_,j)=>(i+1+j)%w.shots.length);
  const changes=indices.filter(j=>w.marks?.[j]==="changes");
  const pending=indices.filter(j=>!w.marks?.[j] || w.marks[j]==="pending");
  const target=changes.find(j=>j!==i) ?? pending.find(j=>j!==i);
  const next=target===undefined?"":button(`查看第 ${target+1} 镜 · ${changes.includes(target)?"需改":"待看"}`,final?"rm-watch":"rm-shot","text-btn","arrow",`data-index="${target}"`);
  const task=[shot.camera,shot.action].filter(Boolean).join(" · ");
  const cues=[w.garment_asset_id?"服装款式":"主体特征","动作衔接",i===0?"首镜辨识度":i===w.shots.length-1?"结尾落点":"视线与方向"];
  return `<div class="wb-line"><span>${pending.length} 镜待看 · ${changes.length} 镜需改</span>${next}</div>
    ${task?`<p class="wb-shot"><b>${final?"分镜要求":"实拍动作"}</b>${esc(task)}</p>`:""}
    <div class="entry-kinds" aria-label="标记当前镜头"><strong>第 ${i+1} 镜</strong>${infoTip("逐镜核对",cues.join("、")+"。请对照画面判断，运动幅度仅供参考。")}${Object.entries(markLabels).map(([key,label])=>{
    const active=(w.marks?.[i]||"pending")===key;
    return `<button class="chip ${active?"active":""}" data-action="rm-mark" data-mark="${key}" aria-pressed="${active}">${label}</button>`;
  }).join("")}</div>`;
}
Object.assign(actions,{
  "rm-mark":async el=>{
    const s=remakeState(), w=s.work, shot=s.selected, status=el.dataset.mark;
    if(s.draft) return toast("请先保存分镜，再标记当前版本");
    if(s.marking)return;
    s.marking=true;
    try{
      await post("/api/workbench",body({action:"mark",id:w.id,revision:w.revision,shot,status}));
      if(s!==remakeState() || s.work!==w || S.page!=="remakes")return;
      (w.marks||={})[shot]=status;
      const item=desk().movies.find(m=>m.id===w.id);
      if(item && item.revision===w.revision)item.marks=w.marks;
      rememberShot(w,s.selected);
      const time=$("#rm-final")?.currentTime;
      render();
      if(time!=null){$("#rm-final").currentTime=time;$("#rm-original").currentTime=w.shots[s.selected].start;}
    }finally{s.marking=false;}
  },
  "rm-zoom":el=>{
    const video=$("#rm-"+el.dataset.slot);
    if(video.requestFullscreen)return video.requestFullscreen();
    if(video.webkitEnterFullscreen)return video.webkitEnterFullscreen();
    modal("单片预览",remakePlayer(remakeState().work,el.dataset.slot,"单片预览"));
  },
  "rm-watch":el=>{
    const s=remakeState(),i=Number(el.dataset.index);
    s.selected=i;rememberShot(s.work,i);
    render();
    $("#rm-final").currentTime=s.work.shots.slice(0,i).reduce((n,shot)=>n+shot.seconds,0);
    $("#rm-original").currentTime=s.work.shots[i].start;
    return rmSync($('[data-action="rm-sync"]'));
  }
});
