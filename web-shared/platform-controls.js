"use strict";
const platformRoleNames={text:"文本",vision:"视觉理解",image:"封面图",wardrobe:"复刻分镜图",video:"复刻视频",speech:"语音转写"};
function platformCards(list) {
  const action=(label,name,item,cls="secondary small")=>button(label,"platform-"+name,cls,null,`data-id="${esc(item.id)}"`);
  const visible=list.filter(p=>p.id!=="default"||p.has_key);
  const cards=visible.map(p=>`<article class="platform-card"><div class="section-head"><h3>${esc(p.name)}</h3><small>${p.preferred?"首选 · ":""}${!p.has_key?"待配置":!p.enabled?"已停用":p.synced_at?"已同步 "+p.models.length+" 个模型":"待同步"}</small></div>
    <p class="hint">${esc(p.base_url)}</p><div class="actions">${action(p.has_key?"编辑":"配置 API","edit",p)}${p.has_key?action("测试连接","test",p)+action("同步最新模型","sync",p):""}</div>
    ${p.has_key?`<details class="platform-options"><summary>模型与选项</summary>${p.synced_at?`<p class="hint">上次同步 ${esc(date(p.synced_at))}</p>`:""}
    <dl>${Object.entries(p.suggested).map(([role,id])=>`<dt>${esc(platformRoleNames[role]||role)}</dt><dd>${esc(id)}</dd>`).join("")}</dl>
    ${p.models.length?`<label class="field"><span>平台返回的模型</span><select aria-label="${esc(p.name)}的模型目录">${p.models.map(m=>`<option>${esc(m.id)}</option>`).join("")}</select></label>`:""}
    <div class="actions">${!p.preferred&&p.enabled?action("设为首选","prefer",p,"text-btn"):""}${action(p.enabled?"停用":"启用","toggle",p,"text-btn")}${p.id!=="default"?action("删除平台","remove",p,"text-btn"):""}</div></details>`:""}</article>`).join("");
  return `<div class="section-head"><h2>${platformTitle}</h2>${button("添加平台","platform-add","primary small","plus")}</div>${cards||`<p class="muted">${platformEmpty}</p>`}`;
}
function editModelPlatform(id) {
  const item=platformRows().find(p=>p.id===id);
  modal(item?"编辑模型平台":"添加模型平台",`<form id="platform-form" data-id="${esc(id||"")}">
    <label class="field"><span>Base URL</span><input id="platform-base" autocomplete="url" placeholder="https://api.example.com/v1" value="${esc(item?.base_url||"")}" required></label>
    <label class="field"><span>API Key</span><input id="platform-key" type="password" autocomplete="new-password" placeholder="${item?.has_key?"已保存，留空保留凭据":""}" ${item?.has_key?"":"required"}></label>
    <p id="platform-feedback" class="hint" role="status"></p><div class="actions"><button type="submit" class="btn primary">保存并同步模型</button><button type="button" class="btn secondary" data-action="platform-test-input">测试连接</button></div></form>`);
}
async function platformFormRequest(save) {
  const form=$("#platform-form");
  if(!form || !form.reportValidity() || form.dataset.busy)return;
  form.dataset.busy="1";
  const feedback=form.querySelector("#platform-feedback");
  feedback.textContent=save?"正在保存并同步模型…":"正在测试连接…";
  try {
    const result=await post(platformURL+(save?"/save":"/test"),
      {id:form.dataset.id||null,base_url:$("#platform-base").value,api_key:$("#platform-key").value});
    if(!form.isConnected)return;
    if(save){await reloadPlatforms();toast("已保存，已同步 "+result.count+" 个模型");}
    else feedback.textContent="连接成功，平台返回 "+result.count+" 个模型";
  } catch(err){if(form.isConnected)feedback.textContent=err.message;}
  finally{delete form.dataset.busy;}
}
const saveModelPlatform=()=>platformFormRequest(true);
async function platformAction(el,action) {
  if(el.disabled)return;
  const {id}=el.dataset;
  if(action==="remove"&&!confirm("删除这个模型平台及其目录？使用它的任务将失去此连接。"))return;
  el.disabled=true;
  try {
    const result=await post(platformURL+"/"+action,{id});
    if(!el.isConnected)return;
    if(action==="test"){toast("连接成功，平台返回 "+result.count+" 个模型");return;}
    await reloadPlatforms();
    toast(action==="sync"?"已同步 "+result.count+" 个模型":"平台设置已更新");
  } finally{el.disabled=false;}
}
Object.assign(actions,{
  "platform-add":()=>editModelPlatform(),
  "platform-edit":el=>editModelPlatform(el.dataset.id),
  "platform-test-input":()=>platformFormRequest(false),
  ...Object.fromEntries(["prefer","toggle","remove","sync","test"].map(action=>["platform-"+action,el=>platformAction(el,action)]))
});
