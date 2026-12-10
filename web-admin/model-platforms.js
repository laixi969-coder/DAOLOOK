"use strict";
const platformURL = "/api/admin/platforms";
const platformTitle = "平台 API";
const platformEmpty = "添加平台后，系统会同步模型并按任务选用。";
const platformRows = () => S.admin?.platforms || [];
const routeRoles={analyze:"text",create:"text",cover:"image",remake_vision:"vision",remake_image:"wardrobe",remake_video:"video"};
function routeChoices(admin,kind,pid) {
  const parent=(admin.platforms||[]).find(p=>p.id===pid);
  return (parent?.models||[]).filter(m=>m.roles.includes(routeRoles[kind])).map(m=>`<option value="${esc(m.id)}"></option>`).join("");
}
function modelAdminPanel(admin) {
  return `<section class="panel">${platformCards(admin.platforms||[])}
    <details class="platform-options"><summary>高级模型路由</summary><form id="routes-form">${Object.keys(modelRouteLabels).map(kind=>`<fieldset><legend>${esc(modelRouteLabels[kind])}</legend>${["primary","backup"].map(pos=>{
      const route=admin.routes[kind]?.[pos]||{provider:"default",model:""},id="route-"+kind+"-"+pos;
      return `<label class="field"><span>${pos==="primary"?"主":"备用"}平台</span><select class="platform-route" data-kind="${kind}" data-pos="${pos}" id="${id}-provider">${(admin.platforms||[]).map(p=>`<option value="${esc(p.id)}" ${p.id===route.provider?"selected":""}>${esc(p.name)}</option>`).join("")}</select></label><label class="field"><span>模型或接入点 ID</span><input id="${id}-model" list="${id}-choices" placeholder="自动选择" value="${esc(route.model||"")}"><datalist id="${id}-choices">${routeChoices(admin,kind,route.provider)}</datalist></label>`;
    }).join("")}</fieldset>`).join("")}<button class="btn secondary" type="submit">保存路由</button></form></details></section>`;
}
async function reloadPlatforms() {
  const user=S.boot.user.id,data=await api("/api/admin");
  if(S.boot?.user?.id!==user)return;
  S.admin=data;close();render();
}
Object.assign(actions,{
  "test-tikhub-key":async el=>{
    el.disabled=true;
    try{await post("/api/admin/tikhub-test",{base_url:$("#tikhub-base").value,api_key:$("#tikhub-key").value});toast("TikHub 连接成功");}
    finally{el.disabled=false;}
  },
  "manage-model-platforms":()=>selectAdminTab("models"),
});
document.addEventListener("change",e=>{
  if(!e.target.matches(".platform-route"))return;
  const {kind,pos}=e.target.dataset,id="route-"+kind+"-"+pos;
  $("#"+id+"-model").value="";
  $("#"+id+"-choices").innerHTML=routeChoices(S.admin,kind,e.target.value);
});
