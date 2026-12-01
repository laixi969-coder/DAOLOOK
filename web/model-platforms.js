"use strict";
const platformRoleNames={text:"文本",vision:"视觉理解",image:"封面图",wardrobe:"复刻分镜图",video:"复刻视频",speech:"语音转写"};
const routeRoles={analyze:"text",create:"text",cover:"image",remake_vision:"vision",remake_image:"wardrobe",remake_video:"video"};
const platformURL=scope=>scope==="admin"?"/api/admin/platforms":"/api/account/platforms";
const platformRows=scope=>scope==="admin"?S.admin?.platforms||[]:S.personalPlatforms||[];
function platformCards(list,scope) {
  const action=(label,name,item,cls="secondary small")=>button(label,"platform-"+name,cls,null,`data-scope="${scope}" data-id="${esc(item.id)}"`);
  const visible=list.filter(p=>p.id!=="default"||p.has_key);
  const cards=visible.map(p=>`<article class="platform-card"><div class="section-head"><h3>${esc(p.name)}</h3><small>${p.preferred?"首选 · ":""}${!p.has_key?"待配置":!p.enabled?"已停用":p.synced_at?"已同步 "+p.models.length+" 个模型":"待同步"}</small></div>
    <p class="hint">${esc(p.base_url)}</p><div class="actions">${action(p.has_key?"编辑":"配置 API","edit",p)}${p.has_key?action("测试连接","test",p)+action("同步最新模型","sync",p):""}</div>
    ${p.has_key?`<details class="platform-options"><summary>模型与选项</summary>${p.synced_at?`<p class="hint">上次同步 ${esc(date(p.synced_at))}</p>`:""}
    <dl>${Object.entries(p.suggested).map(([role,id])=>`<dt>${esc(platformRoleNames[role]||role)}</dt><dd>${esc(id)}</dd>`).join("")}</dl>
    ${p.models.length?`<label class="field"><span>平台返回的模型</span><select aria-label="${esc(p.name)}的模型目录">${p.models.map(m=>`<option>${esc(m.id)}</option>`).join("")}</select></label>`:""}
    <div class="actions">${!p.preferred&&p.enabled?action("设为首选","prefer",p,"text-btn"):""}${action(p.enabled?"停用":"启用","toggle",p,"text-btn")}${p.id!=="default"?action("删除平台","remove",p,"text-btn"):""}</div></details>`:""}</article>`).join("");
  const empty=scope==="admin"?"添加平台后，系统会同步模型并按任务选用。":"添加平台后，本账号的任务会优先使用它支持的模型。";
  return `<div class="section-head"><h2>${scope==="admin"?"平台 API":"我的模型平台"}</h2>${button("添加平台","platform-add","primary small","plus",`data-scope="${scope}"`)}</div>${cards||`<p class="muted">${empty}</p>`}`;
}
function routeChoices(admin,kind,pid) {
  const parent=(admin.platforms||[]).find(p=>p.id===pid);
  return (parent?.models||[]).filter(m=>m.roles.includes(routeRoles[kind])).map(m=>`<option value="${esc(m.id)}"></option>`).join("");
}
function modelAdminPanel(admin) {
  return `<section class="panel">${platformCards(admin.platforms||[],"admin")}
    <details class="platform-options"><summary>高级模型路由</summary><form id="routes-form">${Object.keys(modelRouteLabels).map(kind=>`<fieldset><legend>${esc(modelRouteLabels[kind])}</legend>${["primary","backup"].map(pos=>{
      const route=admin.routes[kind]?.[pos]||{provider:"default",model:""},id="route-"+kind+"-"+pos;
      return `<label class="field"><span>${pos==="primary"?"主":"备用"}平台</span><select class="platform-route" data-kind="${kind}" data-pos="${pos}" id="${id}-provider">${(admin.platforms||[]).map(p=>`<option value="${esc(p.id)}" ${p.id===route.provider?"selected":""}>${esc(p.name)}</option>`).join("")}</select></label><label class="field"><span>模型或接入点 ID</span><input id="${id}-model" list="${id}-choices" placeholder="自动选择" value="${esc(route.model||"")}"><datalist id="${id}-choices">${routeChoices(admin,kind,route.provider)}</datalist></label>`;
    }).join("")}</fieldset>`).join("")}<button class="btn secondary" type="submit">保存路由</button></form></details></section>`;
}
async function personalPlatforms() {
  const user=S.boot.user.id, data=await api(platformURL("personal"));
  if(S.boot?.user?.id!==user)return;
  S.personalPlatforms=data.platforms;
  modal("个人 API 设置",platformCards(data.platforms,"personal"),true);
}
function editModelPlatform(scope,id) {
  const item=platformRows(scope).find(p=>p.id===id);
  modal(item?"编辑模型平台":"添加模型平台",`<form id="platform-form" data-scope="${scope}" data-id="${esc(id||"")}">
    <label class="field"><span>Base URL</span><input id="platform-base" autocomplete="url" placeholder="https://api.example.com/v1" value="${esc(item?.base_url||"")}" required></label>
    <label class="field"><span>API Key</span><input id="platform-key" type="password" autocomplete="new-password" placeholder="${item?.has_key?"已保存，留空保留凭据":""}" ${item?.has_key?"":"required"}></label>
    <p id="platform-feedback" class="hint" role="status"></p><div class="actions"><button type="submit" class="btn primary">保存并同步模型</button><button type="button" class="btn secondary" data-action="platform-test-input">测试连接</button></div></form>`);
}
async function reloadPlatforms(scope) {
  if(scope==="personal")return personalPlatforms();
  const user=S.boot.user.id,data=await api("/api/admin");
  if(S.boot?.user?.id!==user)return;
  S.admin=data;close();render();
}
async function platformFormRequest(save) {
  const form=$("#platform-form");
  if(!form || !form.reportValidity() || form.dataset.busy)return;
  form.dataset.busy="1";
  const feedback=form.querySelector("#platform-feedback");
  feedback.textContent=save?"正在保存并同步模型…":"正在测试连接…";
  try {
    const scope=form.dataset.scope, result=await post(platformURL(scope)+(save?"/save":"/test"),
      {id:form.dataset.id||null,base_url:$("#platform-base").value,api_key:$("#platform-key").value});
    if(!form.isConnected)return;
    if(save){await reloadPlatforms(scope);toast("已保存，已同步 "+result.count+" 个模型");}
    else feedback.textContent="连接成功，平台返回 "+result.count+" 个模型";
  } catch(err){if(form.isConnected)feedback.textContent=err.message;}
  finally{delete form.dataset.busy;}
}
const saveModelPlatform=()=>platformFormRequest(true);
async function platformAction(el,action) {
  if(el.disabled)return;
  const {scope,id}=el.dataset;
  if(action==="remove"&&!confirm("删除这个模型平台及其目录？使用它的任务将失去此连接。"))return;
  el.disabled=true;
  try {
    const result=await post(platformURL(scope)+"/"+action,{id});
    if(!el.isConnected)return;
    if(action==="test"){toast("连接成功，平台返回 "+result.count+" 个模型");return;}
    await reloadPlatforms(scope);
    toast(action==="sync"?"已同步 "+result.count+" 个模型":"平台设置已更新");
  } finally{el.disabled=false;}
}
Object.assign(actions,{
  "test-tikhub-key":async el=>{
    el.disabled=true;
    try{await post("/api/admin/tikhub-test",{base_url:$("#tikhub-base").value,api_key:$("#tikhub-key").value});toast("TikHub 连接成功");}
    finally{el.disabled=false;}
  },
  "manage-model-platforms":()=>selectAdminTab("models"),
  "personal-model-platforms":personalPlatforms,
  "platform-add":el=>editModelPlatform(el.dataset.scope),
  "platform-edit":el=>editModelPlatform(el.dataset.scope,el.dataset.id),
  "platform-test-input":()=>platformFormRequest(false),
  ...Object.fromEntries(["prefer","toggle","remove","sync","test"].map(action=>["platform-"+action,el=>platformAction(el,action)]))
});
document.addEventListener("change",e=>{
  if(!e.target.matches(".platform-route"))return;
  const {kind,pos}=e.target.dataset,id="route-"+kind+"-"+pos;
  $("#"+id+"-model").value="";
  $("#"+id+"-choices").innerHTML=routeChoices(S.admin,kind,e.target.value);
});
