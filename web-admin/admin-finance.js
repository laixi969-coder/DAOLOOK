"use strict";

const financeKinds = {receipt:"收款", refund:"退款", model_bill:"模型账单", service_bill:"其他账单"};
const statementColumns = ["类型","来源","单号","日期","客户","套餐","币种","金额","美元汇率","原收款单号","项目ID","调用ID"];
const ledgerFormat = new Intl.NumberFormat("zh-CN", {minimumFractionDigits:2,maximumFractionDigits:6});
const financeMoney = n => n == null ? "—" : (n<0?"−$":"$") + ledgerFormat.format(Math.abs(n)/1e6);
const financePercent = n => n == null ? "—" : n.toLocaleString("zh-CN",{maximumFractionDigits:2}) + "%";

function financeTable(heads, rows, emptyText) {
  if (!rows.length) return `<p class="ov-empty">${esc(emptyText)}</p>`;
  return `<div class="ov-data-scroll fin-scroll"><table><thead><tr>${heads.map(h=>`<th scope="col">${h}</th>`).join("")}</tr></thead>
    <tbody>${rows.map(cells=>`<tr>${cells.map((cell,i)=>i===0?`<th scope="row">${cell}</th>`:`<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function financePager(page,pages,action) {
  if (pages <= 1) return "";
  return `<div class="ov-cost-pager fin-pager"><button class="btn secondary small" data-action="${action}" data-page="${page-1}" ${page<=1?"disabled":""}>上一页</button>
    <span>${page} / ${pages}</span><button class="btn secondary small" data-action="${action}" data-page="${page+1}" ${page>=pages?"disabled":""}>下一页</button></div>`;
}
function financeGrouping(report) {
  const byPlan = report.group === "plans", source = byPlan ? report.plans : report.customers;
  const term = (report.search || "").trim().toLocaleLowerCase();
  const groups = source.filter(row=>(row.name.toLocaleLowerCase().includes(term) || row.id.toLocaleLowerCase().includes(term)) &&
    (!report.filter || report.filter==="loss" && row.gross != null && row.gross<0 || report.filter==="refund" && row.refunds>0 ||
      report.filter==="missing" && row.calls>0 && !row.model_bills));
  const pages = Math.max(1,Math.ceil(groups.length/12)), page = Math.min(report.page||1,pages);
  const rows = groups.slice((page-1)*12,page*12).map(row=>{
    const link = byPlan ? "finance-plan" : "finance-customer";
    return [`<button type="button" class="ov-drill-link" data-action="${link}" data-key="${esc(row.id)}">${esc(row.name)}${icon("arrow")}</button>`,
      financeMoney(row.received),financeMoney(row.refunds),financeMoney(row.net),financeMoney(row.bills ? row.cost : null),
      financeMoney(row.gross),financePercent(row.margin)];
  });
  const switches = `<div class="ov-period" aria-label="毛利维度" role="group">${[["customers","按客户"],["plans","按套餐"]].map(([key,label])=>
    `<button data-action="finance-group" data-group="${key}" aria-pressed="${(byPlan?"plans":"customers")===key}">${label}</button>`).join("")}</div>`;
  const filters = [["","全部"],["loss","账面负毛利"],["refund","有退款"],...(!byPlan?[["missing","有调用未见模型账单"]]:[])];
  return overviewHeader("收入与毛利", "按所选日期内已入账的收退款和供应商费用统计。套餐来自收款或账单行，退款沿用原收款套餐。同一客户可使用多个套餐。供应商费用尚未入账时留空。",switches)
    + `<form id="finance-search" class="ov-cost-search"><input type="search" aria-label="搜索客户或套餐" name="term" value="${esc(report.search||"")}" placeholder="搜索${byPlan?"套餐":"客户"}">
       <select aria-label="运营筛选" name="filter">${filters.map(([k,l])=>`<option value="${k}" ${report.filter===k?"selected":""}>${l}</option>`).join("")}</select>
       <button class="btn secondary small">筛选</button></form>`
    + financeTable([byPlan?"套餐":"客户","实收","退款","净收入","实际成本","账面毛利","毛利率"],rows,"所选期间和筛选条件下暂无记录")
    + financePager(page,pages,"finance-page");
}

function financeTrend(report) {
  if (!report.daily.length) return "";
  const dayMs=86400000, first=Date.parse(report.start), length=(Date.parse(report.end)-first)/dayMs+1;
  const step=Math.ceil(length/10), count=Math.ceil(length/step);
  const bins=Array.from({length:count},(_,i)=>({net:0,cost:0,bills:0,
    start:new Date(first+i*step*dayMs).toISOString().slice(5,10),
    end:new Date(first+Math.min((i+1)*step-1,length-1)*dayMs).toISOString().slice(5,10)}));
  for (const row of report.daily) {
    const bin=bins[Math.floor((Date.parse(row.day)-first)/dayMs/step)];
    bin.net+=row.net; bin.cost+=row.cost; bin.bills+=row.bills;
  }
  const high=Math.max(0,...bins.flatMap(b=>[b.net,b.cost])), low=Math.min(0,...bins.flatMap(b=>[b.net,b.cost]));
  const y=n=>2+96*(high-n)/(high-low || 1), zero=y(0), width=100/count;
  const bars=bins.map((b,i)=>{
    const bar=(n,x,cls)=>`<rect class="${cls}" x="${x}" y="${Math.min(zero,y(n))}" width="${width*0.26}" height="${Math.abs(y(n)-zero)}"/>`;
    return `<g><title>${b.start} 至 ${b.end} · 净收入 ${financeMoney(b.net)} · 已入账成本 ${financeMoney(b.bills?b.cost:null)}</title>
      ${bar(b.net,(i+0.17)*width,"fin-net")}${b.bills?bar(b.cost,(i+0.48)*width,"fin-cost"):""}</g>`;
  }).join("");
  return `<section class="ov-panel">${overviewHeader("净收入与成本趋势","按相同天数分段汇总，最后一段截至所选结束日期。净收入包含退款，成本仅包括已入账供应商账单。逐日金额可在每日收支中核对。")}
    <div class="ov-legend"><span><i class="fin-swatch fin-net"></i>净收入</span><span><i class="fin-swatch fin-cost"></i>已入账成本</span><span>每 ${step} 天汇总</span></div>
    <div class="ov-figure"><div class="ov-axis"><span>${financeMoney(high)}</span><span>${financeMoney(low)}</span></div>
    <div class="ov-plot"><svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label="净收入与入账成本趋势，金额详见每日收支">
    <line class="ov-gridline" x1="0" x2="100" y1="${zero}" y2="${zero}" vector-effect="non-scaling-stroke"/>${bars}</svg></div>
    <div class="ov-x-axis"><span>${report.start}</span><span>${report.end}</span></div></div></section>`;
}

function financeView(report) {
  const t = report.total, p = report.pending;
  const days = report.daily.map(r=>[esc(r.day),financeMoney(r.received),financeMoney(r.refunds),financeMoney(r.net),financeMoney(r.bills?r.cost:null)]);
  return `<div class="ov-board"><div class="fin-toolbar"><form id="finance-range" class="actions">
     <label>开始日期<input name="start" type="date" required value="${report.start}"></label><label>截止日期<input name="end" type="date" required value="${report.end}"></label>
     <button class="btn secondary small" type="submit">应用日期</button></form><button class="btn primary" data-action="finance-import">导入对账单</button></div>
     <div class="ov-kpis">${overviewKpi("净收入",financeMoney(t.net),`实收 ${financeMoney(t.received)} · 退款 ${financeMoney(t.refunds)}`,"coin")}
     ${overviewKpi("已入账实际成本",financeMoney(t.bills?t.cost:null),`${t.bills} 条供应商账单`,"layers")}
     ${overviewKpi("账面毛利",financeMoney(t.gross),"净收入减已入账供应商成本","coin")}
     ${overviewKpi("毛利率",financePercent(t.margin),"净收入为正时计算","check")}</div>
     <section class="ov-panel fin-reconcile">${overviewHeader("待归属账单","同一行可同时缺少客户、套餐或项目。补全归属后，原账单金额保持一致。项目仅对模型账单统计。",
       '<button class="ov-link" data-action="finance-issues">核对账单 →</button>')}
       <p>缺少客户 <b>${p.customer}</b><span>缺少套餐 <b>${p.plan}</b></span>缺少项目 <b>${p.project}</b></p></section>
     <section class="ov-panel" id="finance-groups">${financeGrouping(report)}</section>
     <div id="finance-detail">${financeDetail(report)}</div>${financeTrend(report)}
     <details class="ov-model-detail"><summary>每日收支 <span>按 UTC 日期 · 美元</span></summary>${financeTable(["日期","实收","退款","净收入","已入账成本"],days,"所选期间暂无财务流水")}</details></div>`;
}

function financeDetail(report) {
  const state = report.detail;
  if (!state) return "";
  const title = state.issues ? "待归属账单明细" : state.plan != null ? "套餐客户明细 · " + (state.plan || "待归属套餐") : "客户对账 · " + state.name;
  const back = '<button class="ov-link" data-action="finance-back">返回汇总 ↑</button>';
  const heading = `<header class="ov-section-head"><h2 id="finance-detail-title" tabindex="-1">${esc(title)}</h2>${back}</header>`;
  if (state.error) return `<section class="ov-panel">${heading}<p role="alert">${esc(state.error)} <button class="ov-link" data-action="finance-detail-retry">重新加载</button></p></section>`;
  if (!state.data) return `<section class="ov-panel">${heading}<p class="ov-empty" role="status">正在读取明细…</p></section>`;
  const data = state.data;
  if (state.plan != null) {
    const rows = data.customers.map(u=>[`<button class="ov-drill-link" data-action="finance-customer" data-key="${esc(u.id)}">${esc(u.name)}${icon("arrow")}</button>`,
      financeMoney(u.net),financeMoney(u.bills?u.cost:null),financeMoney(u.gross),financePercent(u.margin)]);
    return `<section class="ov-panel">${heading}${financeTable(["客户","套餐净收入","实际成本","账面毛利","毛利率"],rows,"暂无套餐流水")}</section>`;
  }
  const projects = (data.projects||[]).map(p=>[
    `${esc(p.name)}${p.id?`<small class="ov-call-id">${esc(p.id)}</small>`:""}`,financeMoney(p.estimated),
    financeMoney(p.actual),financeMoney(p.difference),`${p.measured} / ${p.calls}`,p.matched,financeMoney(p.matched_delta)]);
  const options = Object.entries(financeKinds).map(([key,label])=>`<option value="${key}" ${key===state.kind?"selected":""}>${label}</option>`).join("");
  const types = state.issues ? "" : `<select id="finance-kind" aria-label="流水类型"><option value="">全部流水</option>${options}</select>`;
  const entries = data.entries.map((r,i)=>[
    esc(r.day),financeKinds[r.kind],`${esc(r.source)}<small class="ov-call-id">${esc(r.ref)}</small>`,
    esc(r.email || (r.customer?"已注销客户":"待归属")),esc(r.plan||"待归属"),`${esc(r.currency)} ${ledgerFormat.format(r.amount/1e6)}`,
    esc(r.fx),financeMoney(r.usd), r.original ? `${esc(r.original)}<small class="ov-call-id">${esc(r.original_day)} · ${esc(r.currency)} ${ledgerFormat.format(r.original_amount/1e6)}</small>`
      : [r.project_name||r.project,r.call_id,r.provider_refs].filter(Boolean).map(esc).join("<br>") || "—",
    (r.kind.endsWith("_bill") && (!r.plan || !r.customer || r.kind==="model_bill" && !r.project))
      ? `<button class="ov-link" data-action="finance-assign" data-index="${i}">补归属</button>` : "—"]);
  return `<section class="ov-panel">${heading}${state.issues?"":overviewHeader("项目模型费用对账",
    "实际金额按供应商服务日期，预估金额按调用日期。项目账面差额等于已导入模型账单减估算费用，两边有记录且全部调用可估算时显示。逐次匹配差额只比较已关联调用 ID 且可估算的记录，同一调用的多条账单合计后比较。")}
    ${state.issues?"":financeTable(["项目","已知预估","实际模型账单","项目账面差额","可估算 / 调用","可比调用","逐次匹配差额"],projects,"该期间没有项目模型调用或模型账单")}
    ${overviewHeader("原始流水","收款和退款按资金发生日统计，供应商账单按服务日统计。单号为来源中的稳定流水或账单行号。原币金额与入账汇率均保留。",types)}
    ${financeTable(["日期","类型","来源 / 单号","客户","套餐","原币金额","美元汇率","折合美元","原收款 / 项目与调用","操作"],entries,"所选期间没有符合条件的流水")}
    ${financePager(data.page,data.pages,"finance-detail-page")}</section>`;
}

async function openFinanceDetail(selection, focus=true) {
  const report=S.adminFinance;
  if (!report) return;
  const state={...selection,data:null,error:""};
  report.detail=state;
  const paint=()=>{
    const el=document.querySelector("#finance-detail");
    if (!el || report!==S.adminFinance || state!==report.detail || S.adminTab!=="finance") return false;
    el.innerHTML=financeDetail(report);
    return true;
  };
  if (paint() && focus) document.querySelector("#finance-detail-title")?.focus();
  const params=new URLSearchParams({start:report.start,end:report.end,page:state.page||1,kind:state.kind||""});
  if (state.issues) params.set("issues","1");
  else if (state.plan != null) { params.set("by_plan","1"); params.set("plan",state.plan); }
  else if (state.user) params.set("customer",state.user);
  else params.set("unassigned","1");
  try { state.data=await api("/api/admin/finance?"+params); }
  catch (err) { state.error=err.message; }
  const active=document.activeElement?.id;
  if (paint() && active==="finance-detail-title") document.querySelector("#finance-detail-title")?.focus();
}

async function showCustomerFinance(id, name, previous) {
  const report=S.adminOverview, key=workspaceKey();
  S.financeRange=previous ? {start:report.previous_start,end:report.previous_end} : {start:report.start,end:report.end};
  await selectAdminTab("finance");
  if (key===workspaceKey() && S.adminTab==="finance" && S.adminFinance) await openFinanceDetail({user:id,name});
}

function financeImportDialog() {
  modal("导入财务对账单",`<form id="finance-import-form"><label class="field"><span>CSV 文件（UTF-8）</span><input type="file" name="file" accept=".csv,text/csv" required></label>
    <div class="actions"><a class="text-btn" href="/api/admin/finance/template" download>下载 CSV 模板</a></div>
    <details class="ov-values"><summary>字段与归属规则</summary><p>类型填写收款、退款、模型账单或其他账单。收款填写客户邮箱或 ID 和套餐。退款填写同来源的原收款单号。供应商账单使用唯一行号和服务日期。调用 ID 可填本地 ID 或当日唯一的已记录供应商请求号，也可用项目 ID 归属。跨客户、套餐或日期的汇总账单按已核实的分摊明细拆行。无法分摊时留空归属。</p><p>美元汇率为 1 单位原币折合的美元金额。供应商贷项填负数，免费账单填 0。相同来源和单号重复导入会跳过，已入账金额不能通过重复导入覆盖。</p></details>
    <p role="status" id="finance-import-result"></p><button class="btn primary" type="submit">校验文件</button></form>`);
}

async function submitFinanceImport(form) {
  const file=form.elements.file.files[0], status=form.querySelector('[role="status"]'), btn=form.querySelector('[type="submit"]');
  if (!file || file.size>1600000) throw Error("请选择不超过 1.6 MB 的 CSV 文件");
  const confirm=form.validatedFile===file;
  const csv=await file.text();
  if (!form.isConnected) return;
  try {
    const result=await post("/api/admin/finance/import",{csv,preview:!confirm});
    if (!form.isConnected) return;
    if (file!==form.elements.file.files[0]) return;
    const note=`新增 ${result.added} 条，补归属 ${result.assigned} 条，重复 ${result.duplicate} 条`;
    if (confirm) { close(); await loadAdminTab(); toast("已入账 · "+note); }
    else { form.validatedFile=file; status.textContent=`校验通过 · ${note}。本批新增实收 ${financeMoney(result.booked.received)}，退款 ${financeMoney(result.booked.refunds)}，成本 ${financeMoney(result.booked.cost)}。`; btn.textContent="确认入账"; }
  } catch (err) { if (form.isConnected) { form.validatedFile=null; status.textContent=err.message; btn.textContent="重新校验"; } }
}

function financeAssignDialog(index) {
  const row=S.adminFinance.detail.data.entries[index];
  modal("补全账单归属",`<form id="finance-assign-form"><p>${esc(row.source)} · ${esc(row.ref)} · ${financeMoney(row.usd)}</p>
    ${["客户","套餐",...(row.kind==="model_bill"?["项目ID","调用ID"]:[])].map((k,i)=>{
      const val=[row.email||row.customer,row.plan,row.project,row.call_id][i];
      return `<label class="field"><span>${k}</span><input name="${k}" value="${esc(val)}" ${val?"readonly":""}></label>`;
    }).join("")}<button type="submit" class="btn primary">保存归属</button></form>`);
  document.querySelector("#finance-assign-form").entry=row;
}
async function submitFinanceAssignment(form) {
  const r=form.entry;
  const values=[financeKinds[r.kind],r.source,r.ref,r.day,form.elements["客户"].value,form.elements["套餐"].value,r.currency,
    decimalMicros(r.amount),r.fx,"",form.elements["项目ID"]?.value||r.project,form.elements["调用ID"]?.value||r.call_id];
  const line=values.map(s=>'"'+String(s).replaceAll('"','""')+'"').join(",");
  const selection=S.adminFinance.detail;
  await post("/api/admin/finance/import",{csv:statementColumns.join(",")+"\n"+line,preview:false});
  close(); await loadAdminTab();
  if (S.adminFinance && S.adminTab==="finance") await openFinanceDetail(selection);
}
function decimalMicros(n) {
  const abs=Math.abs(n);
  return (n<0?"-":"")+Math.floor(abs/1e6)+"."+String(abs%1e6).padStart(6,"0");
}
document.addEventListener("change", event=>{
  if (event.target.id==="finance-kind") openFinanceDetail({...S.adminFinance.detail,kind:event.target.value,page:1});
  const form=event.target.form;
  if (form?.id==="finance-import-form" && event.target.name==="file") {
    form.validatedFile=null; form.querySelector('[role="status"]').textContent=""; form.querySelector('[type="submit"]').textContent="校验文件";
  }
});
