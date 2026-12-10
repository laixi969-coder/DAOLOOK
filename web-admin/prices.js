"use strict";
function remakePricesPanel(admin) {
  const prices = admin.config.studio_prices || {}, ops = new Set(["tikhub"]);
  const base = admin.config.provider;
  if (base.transcribe_model) ops.add("transcribe:"+base.transcribe_model);
  for(const p of admin.platforms||[]) {
    const picked=p.suggested||{};
    for(const kind of ["text","vision","image","wardrobe","video","speech"]) {
      if(!picked[kind])continue;
      const prefix={text:"model",vision:"model",image:"image",wardrobe:"image",video:"video",speech:"transcribe"}[kind];
      ops.add(prefix+":"+(kind==="speech"&&p.id==="default"?"":p.id+"/")+picked[kind]);
    }
  }
  for (const [kind,prefix] of [["remake_vision","model"],["remake_image","image"],["remake_video","video"]]) {
    for (const position of ["primary","backup"]) {
      const route = admin.routes[kind]?.[position] || {};
      const model = route.model || (kind==="remake_vision" ? base[position==="primary"?"model":"backup_model"] : "");
      if (model) ops.add(prefix+":"+(route.provider || "default")+"/"+model);
    }
  }
  const labels = {per_call:"每次调用",input_per_million:"每百万输入 token",output_per_million:"每百万输出 token",per_image:"每张输入图"};
  return `<section class="panel rm-price-panel"><form id="rm-prices-form"><h2>视频复刻的供应商费用上限</h2>
    <p class="muted">已同步模型自动使用目录价格或内置预算估值。这里可调整预留额，单位为微美元。环境中同名费率优先。</p>
    ${[...ops].map((op,i)=>`<fieldset data-rm-price="${esc(op)}"><legend>${esc(op)}</legend>${(op.startsWith("model:")?["input_per_million","output_per_million","per_image","per_call"]:["per_call"]).map(k=>`<label class="field"><span>${labels[k]}${k==="per_call"&&op.startsWith("model:")?"（选填）":""}</span><input type="number" id="rm-price-${i}-${k}" min="0" step="1" data-rate="${k}" value="${esc(prices[op]?.[k] ?? "")}"></label>`).join("")}</fieldset>`).join("")}
    <button type="submit" class="btn primary">保存费用上限</button></form></section>`;
}
async function saveRemakePrices() {
  const cfg = {...(S.admin.config.studio_prices || {})};
  for (const group of $$("#rm-prices-form fieldset")) {
    const price={};
    for(const el of group.querySelectorAll("input")) if(el.value.trim()) price[el.dataset.rate]=Number(el.value);
    if(Object.keys(price).length)cfg[group.dataset.rmPrice]=price;
    else delete cfg[group.dataset.rmPrice];
  }
  await post("/api/admin/config",{studio_prices:cfg});
  S.admin=await api("/api/admin");
  render();toast("费用上限已保存");
}
