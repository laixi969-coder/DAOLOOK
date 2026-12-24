"use strict";

const overviewCharts = {
  traffic: { title: "任务运行趋势", series: [["tasks", "提交任务"], ["failed", "当前失败"]],
    note: "按任务提交日分组。失败曲线表示当天提交、当前状态为失败的任务数。" },
  members: { title: "用户增长与活跃", series: [["members", "新注册"], ["active", "提交任务的用户"]],
    note: "排除管理员和自动创建的演示账号。同一用户每天提交多次任务只计一次。" },
  model: { title: "模型成本趋势", series: [["model_reserved", "预算预留"], ["model_estimated", "按用量估算"]],
    note: "按保留的模型调用记录汇总美元金额。估算使用当次费率、固定费用及返回的 Token。有调用但均缺少估算依据的日期留空。实际支出以供应商账单为准。" },
  modelCalls: { title: "模型调用趋势", series: [["model_calls", "调用次数"], ["model_failed", "请求失败"]],
    note: "每日统计文本、图像、视频和转写请求。每次重试单独计数，失败指请求记录的失败状态。" },
  modelTokens: { title: "模型 Token 用量", series: [["input_tokens", "输入 Token"], ["output_tokens", "输出 Token"]],
    note: "按调用日累计成功响应中已返回的 Token。有调用但未返回用量时留空，部分返回时展示已知用量。" },
  budget: { title: "外部服务预算", series: [["reserved", "预留美元"]],
    note: "汇总外部调用按费率预留的金额，包含失败调用。实际支出以供应商账单为准。" },
  credits: { title: "积分结算与退回", series: [["charged", "结算积分"], ["refunded", "退回积分"]],
    note: "结算按任务完成日汇总最终扣费。退回按退款流水日期汇总，包括部分退款和取消任务退款。" },
};
const overviewKinds = {
  analyze: "参考拆解", create: "再创作", original: "自主创作", cover: "封面生成",
  search: "海外搜索", facts: "资料整理", rewrite: "定向重写",
  remake_analyze: "原片拆解", remake_board: "复刻分镜", remake_render: "视频合成",
};
const overviewNumber = new Intl.NumberFormat("zh-CN", {maximumFractionDigits: 6});
function overviewValue(key, n) {
  if (n == null) return "—";
  if (["reserved", "model_reserved", "model_estimated"].includes(key)) return "$" + overviewNumber.format(n / 1000000);
  return overviewNumber.format(n);
}
function overviewControls() {
  return `<div class="ov-controls"><div role="group" aria-label="统计周期" class="ov-period">${[7,30,90].map(days =>
    `<button id="admin-days-${days}" aria-pressed="${S.adminDays === days}" data-action="admin-period" data-days="${days}">近 ${days} 天</button>`
  ).join("")}</div><button class="ov-refresh" id="admin-refresh" data-action="admin-refresh" aria-label="刷新看板" title="刷新看板">${icon("refresh")}</button></div>`;
}
function overviewLink(tab, label) {
  return `<button class="ov-link" data-admin-tab="${tab}">${label}${icon("arrow")}</button>`;
}
function overviewHeader(title, note, action = "") {
  return `<header class="ov-section-head"><div><h2>${title}</h2>${infoTip(title + "统计说明", note)}</div>${action}</header>`;
}
function overviewKpi(label, value, context, glyph) {
  return `<div class="ov-kpi"><div class="ov-kpi-name">${icon(glyph)}${label}</div><strong>${value}</strong><small>${context}</small></div>`;
}
function overviewChart(daily, chart, action = "") {
  const {title, note, series} = overviewCharts[chart];
  const maximum = Math.max(...daily.flatMap(row => series.map(([key]) => row[key])));
  const hasModelCalls = chart.startsWith("model") && daily.some(row => row.model_calls);
  if (maximum === 0 && !hasModelCalls) {
    const noData = {traffic:"没有提交任务", members:"没有注册或提交任务的用户", budget:"没有外部服务调用", model:"没有模型调用", modelCalls:"没有模型调用", modelTokens:"没有模型调用", credits:"没有积分结算或退回"};
    return `<section class="ov-panel ov-chart ov-${chart}">${overviewHeader(title, note, action)}
      <div class="ov-chart-empty">所选周期内${noData[chart]}</div></section>`;
  }
  if (chart === "modelTokens" && hasModelCalls && !daily.some(row =>
      row.model_calls && (row.input_tokens != null || row.output_tokens != null))) {
    return `<section class="ov-panel ov-chart">${overviewHeader(title, note, action)}
      <div class="ov-chart-empty">本期调用未返回 Token 用量</div></section>`;
  }
  const magnitude = 10 ** Math.floor(Math.log10(Math.max(1, maximum) / 2));
  const step = Math.max(1, [1, 2, 2.5, 5, 10].map(n => n * magnitude).find(n => n * 2 >= maximum) || magnitude * 10);
  const tick = Math.ceil(step), top = tick * 2;
  const x = i => (i * 100 / (daily.length - 1)).toFixed(2);
  const y = n => (98 - n / top * 96).toFixed(2);
  const isBudget = chart === "budget";
  const legend = series.map(([, label], i) => `<span><i class="ov-key ov-key-${i}"></i>${label}</span>`).join("");
  const lines = series.map(([key], i) => {
    if (isBudget) {
      return daily.map((row, j) => {
        const width = 66 / daily.length, left = (j + .5) * 100 / daily.length - width / 2;
        return `<rect class="ov-column" x="${left}" y="${y(row[key])}" width="${width}" height="${98 - Number(y(row[key]))}"/>`;
      }).join("");
    }
    // Missing usage leaves a gap rather than implying a zero-cost day.
    const segments = [];
    daily.forEach((row, j) => {
      if (row[key] == null) return;
      if (!j || daily[j - 1][key] == null) segments.push([]);
      segments.at(-1).push(x(j) + "," + y(row[key]));
    });
    return segments.map(segment => {
      const points = segment.join(" ");
      if (segment.length === 1) {
        const [cx,cy] = segment[0].split(",");
        return `<line class="ov-line ov-line-${i}" x1="${cx}" y1="${cy}" x2="${cx}" y2="${cy}" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`;
      }
      const firstX = segment[0].split(",")[0], lastX = segment.at(-1).split(",")[0];
      return (i === 0 ? `<polygon class="ov-area" points="${firstX},98 ${points} ${lastX},98"/>` : "")
        + `<polyline class="ov-line ov-line-${i}" points="${points}" vector-effect="non-scaling-stroke"/>`;
    }).join("");
  }).join("");
  const ticks = [0, Math.floor((daily.length - 1) / 2), daily.length - 1]
    .map(j => `<span>${daily[j].day.slice(5).replace("-", "/")}</span>`).join("");
  const unit = series[0][0];
  const rows = daily.map(row => `<tr><th scope="row">${row.day}</th>${series.map(([key]) =>
    `<td>${overviewValue(key,row[key])}</td>`).join("")}</tr>`).join("");
  return `<section class="ov-panel ov-chart ov-${chart}">
    ${overviewHeader(title, note, action)}
    <div class="ov-legend">${legend}</div>
    <div class="ov-figure"><div class="ov-axis">${[top,tick,0].map(n => `<span>${overviewValue(unit,n)}</span>`).join("")}</div>
      <div class="ov-plot" data-overview-chart="${chart}">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label="${title}，逐日数值见下方数据表">
          ${[2,50,98].map(v => `<line class="ov-gridline" x1="0" x2="100" y1="${v}" y2="${v}" vector-effect="non-scaling-stroke"/>`).join("")}
          ${lines}</svg><output class="ov-tooltip" hidden></output>
      </div><div class="ov-x-axis">${ticks}</div></div>
    <details class="ov-values"><summary>逐日数据</summary><div class="ov-data-scroll"><table><thead><tr><th>日期（UTC）</th>${series.map(([, label]) => `<th>${label}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div></details>
  </section>`;
}
function overviewStatus(report, total) {
  const s = report.states;
  const ended = (s.SUCCEEDED || 0) + (s.PARTIAL || 0) + (s.FAILED || 0) + (s.CANCELLED || 0);
  const items = [
    ["已完成", s.SUCCEEDED || 0, "#456d50"], ["部分完成", s.PARTIAL || 0, "#c5a54b"],
    ["失败", s.FAILED || 0, "#bf6c53"], ["已取消", s.CANCELLED || 0, "#a7afa5"],
    ["进行中", total - ended, "#93ac60"],
  ];
  let from = 0;
  const segments = items.filter(([,n]) => n).map(([,n,color]) => {
    const start = from; from += n * 100 / total;
    return color + " " + start + "% " + from + "%";
  });
  return `<section class="ov-panel ov-status">
    ${overviewHeader("任务状态分布", "按提交日期选取任务，展示它们当前的状态。进行中包括排队和执行中的任务。")}
    <div class="ov-status-body"><div class="ov-ring" style="${total ? "background: conic-gradient(" + segments.join(",") + ")" : ""}"><div><small>任务总数</small><strong>${overviewNumber.format(total)}</strong></div></div>
    <ul>${items.map(([label,n,color]) => `<li><i style="background:${color}"></i><span>${label}</span><b>${overviewNumber.format(n)}</b></li>`).join("")}</ul></div>
  </section>`;
}
function overviewTypes(kinds, total) {
  const sorted = Object.entries(kinds).sort((a,b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const list = sorted.map(([key,n]) => `<li><div><span>${esc(overviewKinds[key] || key)}</span><b>${overviewNumber.format(n)} · ${(n * 100 / total).toLocaleString("zh-CN", {maximumFractionDigits:1})}%</b></div>
    <div class="ov-bar-track"><i style="width:${n / total * 100}%"></i></div></li>`).join("");
  return `<section class="ov-panel ov-types">${overviewHeader("任务类型占比", "按各类型提交数占周期内全部任务的比例绘制，按提交数从高到低排列。")}
    ${list ? `<ul class="ov-bars">${list}</ul>` : '<p class="ov-empty">所选周期内暂无任务</p>'}</section>`;
}
function overviewOutputs(outputs) {
  const items = [["拆解报告", outputs.analyses, "份"], ["创作稿件", outputs.drafts, "篇"], ["生成封面", outputs.covers, "张"]];
  const max = Math.max(1,...items.map(([,n]) => n));
  return `<section class="ov-panel ov-outputs">${overviewHeader("内容产出", "按产出记录的创建日统计各类任务生成的内容，含演示任务及软删除稿件，排除新演示账号的预置样本。")}
    <div class="ov-output-grid">${items.map(([label,n,unit]) => `<div><span>${label}</span><p><b>${overviewNumber.format(n)}</b> ${unit}</p><div class="ov-bar-track"><i style="width:${n / max * 100}%"></i></div></div>`).join("")}</div></section>`;
}
function overviewModelLabel(operation) {
  const split = operation.indexOf(":"), type = operation.slice(0, split), path = operation.slice(split + 1);
  const slash = path.indexOf("/");
  const model = slash < 0 ? path : path.slice(slash + 1);
  const provider = slash < 0 ? "default" : path.slice(0,slash);
  const typeName = {model:"文本 / 视觉", image:"图像", video:"视频", transcribe:"转写"}[type] || type;
  return `<span class="ov-model-name">${esc(model)}<small>${typeName} · ${provider === "default" ? "默认平台" : esc(provider)}</small></span>`;
}
function overviewModelRank(models, basis) {
  const sorted = models.filter(m => m[basis] != null).sort((a,b) => b[basis] - a[basis]);
  if (!sorted.length) return `<p class="ov-empty">${models.length ? "所选周期内暂无估算费用" : "所选周期内暂无模型调用"}</p>`;
  const max = sorted[0][basis] || 1;
  return `<ol class="ov-bars ov-model-bars">${sorted.slice(0,5).map(m =>
    `<li><div>${overviewModelLabel(m.operation)}<b>${overviewValue("reserved",m[basis])}</b></div>
      <div class="ov-bar-track"><i style="width:${m[basis] / max * 100}%"></i></div></li>`).join("")}</ol>`;
}
function overviewModelChart(daily) {
  const chart = S.adminCostChart || "model";
  const options = [["model","费用"], ["modelCalls","调用量"], ["modelTokens","Token"]];
  const selector = `<select id="admin-model-chart" aria-label="模型趋势指标">${options.map(([key,label]) =>
    `<option value="${key}"${key === chart ? " selected" : ""}>${label}</option>`).join("")}</select>`;
  return overviewChart(daily,chart,selector);
}
function overviewModelTable(models, groupEstimate) {
  function estimateCell(model) {
    const value = overviewValue("reserved", model.estimated);
    if (!groupEstimate || model.estimated == null) return value;
    const share = 100 * model.estimated / groupEstimate;
    return `${value}<span class="ov-model-share">
      <i aria-hidden="true"><i style="width:${share}%"></i></i>${share.toLocaleString("zh-CN",{maximumFractionDigits:1})}%</span>`;
  }
  const rows = models.map(m => `<tr><th scope="row">${overviewModelLabel(m.operation)}</th><td>${m.calls}</td><td>${m.failed}</td>
    <td>${overviewValue("tokens", m.input_tokens)}</td><td>${overviewValue("tokens", m.output_tokens)}</td>
    <td>${overviewValue("reserved",m.reserved)}</td><td>${estimateCell(m)}</td><td>${overviewValue("reserved",m.measured ? m.estimated / m.measured : null)}</td><td>${m.measured} / ${m.calls}</td></tr>`).join("");
  return rows ? `<div class="ov-data-scroll"><table><thead><tr><th>模型与平台</th><th>调用次数</th><th>失败次数</th><th>输入 Token</th><th>输出 Token</th><th>预算预留</th><th>${groupEstimate > 0 ? "估算费用 / 占比" : "估算费用"}</th><th>单次估算均价</th><th>可估算 / 总调用</th></tr></thead><tbody>${rows}</tbody></table></div>` : '<p class="ov-empty">所选周期内暂无模型调用</p>';
}
function overviewModelCosts(report) {
  const {models, daily} = report;
  const basis = S.adminCostBasis || "reserved";
  const calls = models.reduce((n,m) => n + m.calls, 0), measured = models.reduce((n,m) => n + m.measured, 0);
  return `<div class="ov-pair ov-costs"><div id="admin-model-trend">${overviewModelChart(daily)}</div>
    <section class="ov-panel ov-ranking">${overviewHeader("模型费用排行", "展示金额最高的 5 个模型，平台和调用类型分别计数。图像、视频、转写及缺少历史费率或用量的调用展示预算预留。明细中的 Token 为平台已返回的数量。单次均价只计入可估算调用。")}
    <label class="ov-sort">排序依据<select id="admin-model-basis"><option value="reserved"${basis === "reserved" ? " selected" : ""}>预算预留</option><option value="estimated"${basis === "estimated" ? " selected" : ""}>估算费用</option></select></label>
    <div id="admin-model-ranks">${overviewModelRank(models,basis)}</div></section></div>
    <details class="ov-model-detail"><summary>模型调用明细 <span>${models.length} 个模型 · ${measured} / ${calls} 次可估算</span></summary>
    ${overviewModelTable(models)}
    </details>`;
}

function customerAnalysis(report) {
  const c = report.customers;
  const percent = (n, total) => total ? (100 * n / total).toLocaleString("zh-CN", {maximumFractionDigits:1}) + "%" : "—";
  const steps = [["完成注册", c.registered], ["提交过任务", c.tried], ["完整成功过", c.activated]];
  return `<section class="ov-panel ov-customers">${overviewHeader("客户激活与持续使用",
    "按账号去重，排除管理员与自动演示账号。激活指本期注册后在本期提交并完整成功至少一个任务。持续使用率为上期提交任务的客户中本期再次提交的比例。本期含今日，临近截止日注册的客户观察时间较短。")}
    <div class="ov-customer-rates"><div><span>新客激活率</span><strong>${percent(c.activated,c.registered)}</strong><small>${c.activated} / ${c.registered} 位新客</small></div>
    <div><span>跨期持续使用率</span><strong>${percent(c.repeat,c.previous_active)}</strong><small>上期 ${c.previous_active} 位中，本期仍活跃 ${c.repeat} 位</small></div></div>
    <h3>本期新客使用漏斗</h3><ol class="ov-bars">${steps.map(([name,n]) =>
      `<li><div><span>${name}</span><b>${overviewNumber.format(n)} 人</b></div><div class="ov-bar-track"><i style="width:${c.registered ? 100 * n / c.registered : 0}%"></i></div></li>`).join("")}</ol>
    <footer class="ov-cost-foot">本期活跃客户 ${overviewNumber.format(c.active)} 人 · 按账号去重</footer></section>`;
}

const followupLabels = {onboarding:"新客待激活", quiet:"上期活跃、本期未用", failures:"本期有失败任务"};
function followupPanel(report) {
  const c = report.customers, state = report.followup;
  const segment = state?.segment || Object.keys(followupLabels).find(key => c[key]) || "onboarding";
  const tabs = Object.entries(followupLabels).map(([key,label]) =>
    `<button id="follow-${key}" type="button" data-action="followup-segment" data-segment="${key}" aria-pressed="${key === segment}">${label} · ${overviewNumber.format(c[key])}</button>`).join("");
  let content;
  if (state?.error) {
    content = `<p class="ov-empty" role="alert">${esc(state.error)} <button class="ov-link" data-action="followup-retry">重新加载</button></p>`;
  } else if (!c[segment] || state?.data && !state.data.customers.length) {
    content = '<p class="ov-empty">当前分组暂无待跟进客户</p>';
  } else if (!state?.data) {
    content = '<p class="ov-empty" role="status">正在读取客户清单…</p>';
  } else {
    const rows = state.data.customers.map((u,i) => `<tr><th scope="row"><button class="ov-drill-link" data-action="followup-finance" data-index="${i}" aria-label="核对 ${esc(u.email)} 的财务流水">${esc(u.email)}${icon("arrow")}</button></th><td>${esc(u.registered.slice(0,10))}</td>
      <td>${esc(u.last_task?.slice(0,10) || "—")}</td><td>${u.prior}</td><td>${u.submitted}</td><td>${u.succeeded}</td><td>${u.failed}</td>
      <td><button class="ov-drill-link" data-action="followup-cost" data-index="${i}">${segment === "quiet" ? "上期项目费用" : "本期项目费用"}${icon("arrow")}</button></td></tr>`).join("");
    content = `<div class="ov-data-scroll"><table><thead><tr><th>客户邮箱</th><th>注册日期</th><th>最近提交</th><th>上期提交</th><th>本期提交</th><th>完整成功</th><th>失败</th><th>费用明细</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }
  const page = state?.page || 1;
  const pager = page > 1 || state?.data?.more ? `<div class="ov-cost-pager">
    <button class="btn secondary small" data-action="followup-page" data-page="${page-1}" ${page <= 1 ? "disabled" : ""}>上一页</button><span>第 ${page} 页</span>
    <button class="btn secondary small" data-action="followup-page" data-page="${page+1}" ${state?.data?.more ? "" : "disabled"}>下一页</button></div>` : "";
  return overviewHeader("客户跟进清单", "新客待激活按注册时间从早到晚排列。上期活跃、本期未用按上期任务量排列。本期有失败任务按失败次数排列。客户可以同时属于多个分组。日期为 UTC，最近提交取这两个周期内的最后一次提交。")
    + `<div class="ov-follow-tabs ov-period" role="group" aria-label="选择跟进客户">${tabs}</div>${content}${pager}`;
}

async function loadFollowups(segment, page = 1, focus = false) {
  const report = S.adminOverview;
  if (!report || S.page !== "admin" || S.adminTab !== "overview") return;
  segment ||= Object.keys(followupLabels).find(key => report.customers[key]) || "onboarding";
  const state = {segment, page};
  report.followup = state;
  const paint = () => {
    const panel = document.querySelector("#admin-followups");
    if (report !== S.adminOverview || state !== report.followup || !panel) return;
    panel.innerHTML = followupPanel(report);
    if (focus) panel.querySelector("#follow-" + segment)?.focus();
  };
  paint();
  if (!report.customers[segment]) return;
  const params = new URLSearchParams({segment, page, days:report.daily.length, end:report.end});
  try { state.data = await api("/api/admin/customer-followups?" + params); }
  catch (error) { state.error = error.message; }
  focus = document.activeElement?.id === "follow-" + segment;
  paint();
}

function openFollowupCost(index) {
  const {segment, data} = S.adminOverview.followup;
  const user = data.customers[index];
  const trail = [{dimension:"user", id:user.id, name:user.email, page:1, search:""}];
  return loadCostGroups("project", {trail, period:segment === "quiet" ? "previous" : "current", focusId:"cost-view-title"});
}

const comparisonLabels = {estimated:"估算费用", calls:"调用次数", average:"可估算调用均价", reserved:"预算预留"};
function modelComparison(report) {
  const basis = S.adminCompareBasis || "estimated";
  const previous = new Map(report.previous_models.map(m => [m.operation,m]));
  const current = new Map(report.models.map(m => [m.operation,m]));
  const value = m => !m ? null : basis === "average" ? (m.measured ? m.estimated / m.measured : null) : m[basis];
  const format = n => overviewValue(basis === "calls" ? "count" : "reserved", n);
  const coverage = m => m ? `${m.measured}/${m.calls}` : "—";
  const models = [...new Set([...current.keys(),...previous.keys()])].map(operation => {
    const a = previous.get(operation), b = current.get(operation), before = value(a), after = value(b);
    let reason = "";
    if (!a || !b) reason = a ? "本期无记录" : "上期无记录";
    else if (before == null || after == null || basis === "estimated" && (a.measured < a.calls || b.measured < b.calls)) reason = "估算覆盖不足";
    return {operation,a,b,before,after,reason,delta:reason ? null : after - before};
  }).sort((a,b) => Number(a.delta == null) - Number(b.delta == null) || Math.abs(b.delta) - Math.abs(a.delta)
    || (b.after ?? b.before ?? 0) - (a.after ?? a.before ?? 0) || a.operation.localeCompare(b.operation));
  const rows = models.map(m => `<tr><th scope="row">${overviewModelLabel(m.operation)}</th><td>${format(m.before)}</td><td>${format(m.after)}</td>
    <td>${m.reason || ((m.delta > 0 ? "+" : m.delta < 0 ? "−" : "") + format(Math.abs(m.delta)))}</td><td>${coverage(m.a)} → ${coverage(m.b)}</td></tr>`).join("");
  const selector = `<select id="admin-model-compare" aria-label="模型环比指标">${Object.entries(comparisonLabels).map(([key,label]) =>
    `<option value="${key}"${key === basis ? " selected" : ""}>${label}</option>`).join("")}</select>`;
  return overviewHeader("模型成本环比", "比较相邻两个等长 UTC 自然日区间，本期含尚未结束的今天。统计以保留的调用记录为准，美元金额按调用时费率估算。仅在两期都有记录且估算覆盖完整时计算总估算费用差额。均价只比较两期可估算的调用。按变化绝对值排序。", selector)
    + `<p class="ov-compare-dates">上期 ${report.previous_start} — ${report.previous_end} · 本期 ${report.start} — ${report.end}</p>`
    + (rows ? `<div class="ov-data-scroll"><table><thead><tr><th>模型与平台</th><th>上期</th><th>本期</th><th>变化额</th><th>可估算 / 总调用（上期 → 本期）</th></tr></thead><tbody>${rows}</tbody></table></div>` : '<p class="ov-empty">两个周期内均无模型调用记录</p>');
}
document.addEventListener("change", event => {
  if (!S.adminOverview) return;
  if (event.target.id === "admin-model-compare") {
    S.adminCompareBasis = event.target.value;
    document.querySelector("#admin-model-comparison").innerHTML = modelComparison(S.adminOverview);
    document.querySelector("#admin-model-compare").focus();
    return;
  }
  if (event.target.id === "admin-model-chart") {
    S.adminCostChart = event.target.value;
    document.querySelector("#admin-model-trend").innerHTML = overviewModelChart(S.adminOverview.daily);
    document.querySelector("#admin-model-chart").focus();
    return;
  }
  if (event.target.id !== "admin-model-basis") return;
  S.adminCostBasis = event.target.value;
  document.querySelector("#admin-model-ranks").innerHTML = overviewModelRank(S.adminOverview.models, S.adminCostBasis);
});
function adoptionPanel(report) {
  if (!report.experience) return "";
  const {visits,reuse}=report.experience;
  const names={discover:"国内创作",remakes:"视频复刻",overseas:"海外创作"};
  const rate=(n,d)=>d?`${(n*100/d).toFixed(1)}%（${n}/${d}）`:"—";
  const rows=visits.map(r=>`<tr><th scope="row">${names[r.lane]} · ${r.cohort==="member"?"已登录":"匿名"}</th>
    <td>${r.visits}</td><td>${r.trials}</td><td>${r.starts}</td><td>${rate(r.converted,r.mature)}</td></tr>`).join("");
  return `<section class="ov-panel">${overviewHeader("首次使用与七日复用","按期内首次访问去重，匿名按浏览器，已登录按账号，两组可能重叠。转化和复用仅统计已观察满七天的正式环境记录。")}
    <div class="table-wrap"><table><thead><tr><th>业务线</th><th>首次访问</th><th>操作示例</th><th>转入创作</th><th>七日内提交任务</th></tr></thead>
    <tbody>${rows||'<tr><td colspan="5">暂无访问记录</td></tr>'}</tbody></table></div>
    <p>七日复用率　${reuse.map(r=>names[r.lane]+" "+rate(r.reused,r.mature)).join("　")||"—"}</p>
    <small>从用户首次标记交付起，七日内在同项目沿用资料、来源或分镜新版本提交任务。各项括号内为人数和分母。</small></section>`;
}
function renderAdminOverview(report) {
  const {daily, states} = report;
  const sum = key => daily.reduce((n,row) => n + row[key], 0);
  const tasks = sum("tasks"), success = states.SUCCEEDED || 0;
  const finished = success + (states.PARTIAL || 0) + (states.FAILED || 0);
  const rate = finished ? (success * 100 / finished).toLocaleString("zh-CN", {maximumFractionDigits: 1}) + "%" : "—";
  const measured = sum("measured"), calls = sum("model_calls");
  const fees = measured || !calls ? sum("model_estimated") : null;
  return `<div class="ov-board">
    <div class="ov-dateline"><span>全站 · 全部项目</span><time>${report.start} — ${report.end} UTC</time></div>
    <div class="ov-kpis">
      ${overviewKpi("提交任务", overviewNumber.format(tasks), "日均 " + (tasks / daily.length).toLocaleString("zh-CN",{maximumFractionDigits:1}) + " 个", "layers")}
      ${overviewKpi("任务成功率", rate, `完整成功 ${success} / 已出结果 ${finished}`, "check")}
      ${overviewKpi("新增注册用户", overviewNumber.format(sum("members")), "排除管理员与演示账号", "user")}
      ${overviewKpi("模型估算费用", overviewValue("reserved", fees), `${measured} / ${calls} 次调用可估算`, "coin")}
    </div>
    <div class="ov-pair ov-lead">${overviewChart(daily,"traffic",overviewLink("tasks","最近任务"))}${overviewStatus(report,tasks)}</div>
    <div class="ov-pair">${customerAnalysis(report)}${overviewChart(daily,"members",overviewLink("users","用户明细"))}</div>
    <section class="ov-panel" id="admin-followups">${followupPanel(report)}</section>
    ${adoptionPanel(report)}
    ${overviewModelCosts(report)}
    <section class="ov-panel" id="admin-model-comparison">${modelComparison(report)}</section>
    <section class="ov-panel ov-attribution" id="admin-cost-attribution">${costAttributionPanel(report)}</section>
    <div class="ov-pair">${overviewTypes(report.kinds,tasks)}${overviewOutputs(report.outputs)}</div>
    <div class="ov-pair">${overviewChart(daily,"budget",overviewLink("usage","费用明细"))}${overviewChart(daily,"credits")}</div>
  </div>`;
}

// Pointer inspection complements the native, keyboard-accessible daily tables.
function inspectOverviewDay(event) {
  const plot = event.target.closest?.("[data-overview-chart]");
  if (!plot || !S.adminOverview) return;
  const daily = S.adminOverview.daily, chart = plot.dataset.overviewChart;
  const rect = plot.getBoundingClientRect();
  const position = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
  const i = chart === "budget" ? Math.min(daily.length - 1, Math.floor(position * daily.length)) : Math.round(position * (daily.length - 1));
  const row = daily[i], output = plot.querySelector("output");
  output.textContent = [row.day, ...overviewCharts[chart].series.map(([key,label]) => label + " " + overviewValue(key,row[key]))].join(" · ");
  output.hidden = false;
}
document.addEventListener("pointermove", inspectOverviewDay);
document.addEventListener("pointerdown", inspectOverviewDay);
document.addEventListener("pointerout", event => {
  const plot = event.target.closest?.("[data-overview-chart]");
  if (plot && !plot.contains(event.relatedTarget)) plot.querySelector("output").hidden = true;
});

const costDimensions = {user: "用户", project: "项目", kind: "任务类型"};

function costGroupLabel(group, dimension) {
  const name = dimension === "kind" ? overviewKinds[group.id] || group.name : group.name;
  const context = dimension === "project" && group.id
    ? `<small>${esc(group.owner || "")} · ${esc(group.id.slice(0,8))}</small>` : "";
  return `<span class="ov-group-name">${esc(name)}${context}</span>`;
}

const nextCostLevel = {user:"project", project:"kind", kind:"calls"};
const costLevelTitles = {project:"项目费用", kind:"任务类型费用", calls:"逐次调用明细"};

function costBreadcrumbs(state) {
  const {trail} = state;
  if (!trail.length) return "";
  const names = [costDimensions[trail[0].dimension] + "列表", ...trail.map(step =>
    step.dimension === "kind" ? overviewKinds[step.id] || step.name : step.name)];
  return `<nav class="ov-cost-path" aria-label="费用明细路径">${names.map((label, depth) => {
    const item = depth === trail.length
      ? `<span aria-current="page">${esc(label)}</span>`
      : `<button type="button" data-action="cost-ancestor" data-depth="${depth}">${esc(label)}</button>`;
    return (depth ? '<span aria-hidden="true">/</span>' : "") + item;
  }).join("")}</nav><div class="ov-scope-head"><h3 id="cost-view-title" tabindex="-1">${costLevelTitles[state.dimension]}</h3>
    ${trail[0].dimension === "user" && trail[0].id ? '<button class="ov-link" data-action="cost-finance">核对客户收支 →</button>' : ""}
    ${state.summary ? `<p class="ov-detail-total">估算费用 <strong>${overviewValue("reserved",state.summary.estimated)}</strong>
      <span>${state.summary.measured} / ${state.summary.calls} 次可估算</span></p>` : ""}</div>`;
}

function costPager(page, previous, next, pages) {
  if (!previous && !next) return "";
  return `<div class="ov-cost-pager">
    <button id="cost-prev" type="button" class="btn secondary small" data-action="cost-page" data-page-number="${page - 1}" ${previous ? "" : "disabled"}>上一页</button>
    <span>${pages ? page + " / " + pages : "第 " + page + " 页"}</span>
    <button id="cost-next" type="button" class="btn secondary small" data-action="cost-page" data-page-number="${page + 1}" ${next ? "" : "disabled"}>下一页</button></div>`;
}

function costCallTime(value) {
  if (value.length <= 10) return esc(value);
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value);
  const time = new Date(hasZone ? value : value.replace(" ", "T") + "Z");
  return Number.isNaN(time.getTime()) ? esc(value) : time.toISOString().slice(0,19).replace("T"," ");
}

function costCallList(state) {
  const {data, page} = state;
  if (!data.records.length) {
    return `<p class="ov-empty">${page === 1 ? "所选周期内暂无调用记录" : "暂无更早的调用记录"}</p>`
      + costPager(page, page > 1, false);
  }
  const labels = {started:"进行中", responded:"已响应", failed:"请求失败"};
  const rows = data.records.map(row => `<tr><td><time datetime="${esc(row.created_at)}">${costCallTime(row.created_at)}</time>
      <small class="ov-call-id" title="${esc(row.id)}">#${esc(row.id.slice(0,8))}</small></td>
    <th scope="row">${overviewModelLabel(row.operation)}</th>
    <td>${overviewValue("tokens", row.input_tokens)}</td><td>${overviewValue("tokens", row.output_tokens)}</td>
    <td class="ov-estimate">${overviewValue("reserved", row.estimated)}</td><td>${esc(labels[row.state] || row.state)}</td></tr>`).join("");
  return `<div class="ov-data-scroll ov-call-list"><table><thead><tr><th aria-sort="descending">调用时间（UTC）↓</th><th>模型与平台</th>
    <th>输入 Token</th><th>输出 Token</th><th>估算费用（美元）</th><th>请求状态</th></tr></thead><tbody>${rows}</tbody></table></div>
    <footer class="ov-cost-foot"><span>本页 ${data.records.length} 次调用</span>${costPager(page, page > 1, !!data.next_cursor)}</footer>`;
}

function costGroupList(state) {
  const {data, dimension, search} = state;
  const label = costDimensions[dimension];
  const form = !["user","project"].includes(dimension) ? "" : `<form id="cost-search-form" class="ov-cost-search">
    <input type="search" name="query" id="cost-search-query" maxlength="250" value="${esc(search)}"
      aria-label="搜索${label}" placeholder="${dimension === "user" ? "输入用户邮箱" : "输入项目名称或所属邮箱"}">
    <button class="btn secondary small" type="submit">搜索</button>
    ${search ? '<button class="ov-link" type="button" data-action="cost-clear">清除</button>' : ""}</form>`;
  if (state.error) return form + `<p class="ov-empty" role="alert">${esc(state.error)} <button type="button" class="ov-link" data-action="cost-retry">重新加载</button></p>`;
  if (!data) return form + '<p class="ov-empty" role="status">正在读取费用归属…</p>';
  if (dimension === "calls") return costCallList(state);
  if (!data.groups.length) return form + `<p class="ov-empty">${search ? "未找到匹配的" + label : "所选周期内暂无模型调用"}</p>`;
  const rows = data.groups.map((group, i) => `<tr>
    <th scope="row"><button id="cost-group-${i}" type="button" data-action="cost-open" data-index="${i}" class="ov-drill-link">
      ${costGroupLabel(group,dimension)}${icon("arrow")}</button></th>
    <td>${overviewValue("count",group.calls)}</td><td>${overviewValue("tokens",group.input_tokens)}</td>
    <td>${overviewValue("tokens",group.output_tokens)}</td><td class="ov-estimate">${overviewValue("reserved",group.estimated)}</td>
    <td>${group.measured} / ${group.calls}</td></tr>`).join("");
  const pager = costPager(data.page, data.page > 1, data.page < data.pages, data.pages);
  return form + `<div class="ov-data-scroll ov-group-list"><table>
    <thead><tr><th>${label}</th><th>调用次数</th><th>输入 Token</th><th>输出 Token</th><th aria-sort="descending">估算费用（美元）↓</th><th>可估算 / 总调用</th></tr></thead>
    <tbody>${rows}</tbody></table></div><footer class="ov-cost-foot"><span>共 ${data.total} 个${label}</span>${pager}</footer>`;
}

function costAttributionPanel(report) {
  const state = report.costView || {dimension:S.adminCostDimension || "user", search:"", trail:[]};
  const root = state.trail[0]?.dimension || state.dimension;
  const tabs = `<div class="ov-period" role="group" aria-label="模型成本归属维度">${Object.entries(costDimensions).map(([key,label]) =>
    `<button id="cost-dim-${key}" data-action="cost-dimension" data-dimension="${key}" aria-pressed="${root === key}">按${label}</button>`).join("")}</div>`;
  const models = state.summary?.models || [];
  const modelTable = models.length ? `<details class="ov-values"><summary>按模型汇总（${models.length}）</summary>
    ${overviewModelTable(models, state.summary.estimated)}</details>` : "";
  const period = state.period === "previous" ? `<div class="ov-cost-foot"><span>上期 · ${report.previous_start} — ${report.previous_end} UTC</span>
    <button class="ov-link" data-action="cost-current">查看本期</button></div>` : "";
  return overviewHeader("模型成本归属", "点击用户查看项目费用，点击项目查看任务类型，再点击类型查看逐次调用。缺少关联的记录计入未关联分组。估算费用按调用当时的费率和已返回用量计算。", tabs)
    + period + costBreadcrumbs(state) + costGroupList(state) + modelTable;
}

function updateCostPanel(report, focusId) {
  const panel = document.querySelector("#admin-cost-attribution");
  if (!panel || report !== S.adminOverview || S.page !== "admin" || S.adminTab !== "overview") return;
  panel.innerHTML = costAttributionPanel(report);
  if (focusId) panel.querySelector("#" + focusId)?.focus();
}

async function loadCostGroups(dimension, options = {}) {
  const report = S.adminOverview;
  if (!report || S.boot?.user.role !== "admin") return;
  const {trail = [], search = "", page = 1, focusId = "", cursors = [null], summary = null, restoreId, period = "current"} = options;
  const state = {dimension, trail, search, page, cursors:[...cursors], summary, period};
  S.adminCostDimension = trail[0]?.dimension || dimension;
  S.adminCostRoute = {dimension, trail, search, period};
  report.costView = state;
  updateCostPanel(report, focusId);
  const scope = Object.fromEntries(trail.map(step => [step.dimension, step.id]));
  const params = new URLSearchParams({days:report.daily.length, end:period === "previous" ? report.previous_end : report.end, dimension, page, search, scope:JSON.stringify(scope)});
  if (dimension === "calls" && cursors[page - 1]) params.set("cursor", JSON.stringify(cursors[page - 1]));
  try {
    state.data = await api("/api/admin/model-costs?" + params);
    state.summary = state.data.summary || summary;
    state.page = state.data.page || page;
    if (state.data.next_cursor) state.cursors[page] = state.data.next_cursor;
  } catch (error) {
    state.error = error.message;
  }
  if (report.costView !== state || report !== S.adminOverview) return;
  const panel = document.querySelector("#admin-cost-attribution");
  let active = panel?.contains(document.activeElement) ? document.activeElement.id : "";
  const draft = panel?.querySelector("#cost-search-query")?.value;
  if (restoreId !== undefined && active === focusId) {
    const index = state.data?.groups?.findIndex(group => group.id === restoreId);
    if (index >= 0) active = "cost-group-" + index;
  }
  updateCostPanel(report, active);
  const input = panel?.querySelector("#cost-search-query");
  if (input && draft !== undefined) input.value = draft;
}

function reloadCostLevel(changes) {
  const view = S.adminOverview.costView;
  return loadCostGroups(view.dimension, {...view, ...changes});
}

function openCostGroup(index) {
  const view = S.adminOverview.costView, group = view.data.groups[index];
  const {id, name} = group;
  const step = {dimension:view.dimension, id, name, page:view.page, search:view.search};
  return loadCostGroups(nextCostLevel[view.dimension], {trail:[...view.trail, step], period:view.period, focusId:"cost-view-title"});
}

function openCostAncestor(depth) {
  const {trail, period} = S.adminOverview.costView, step = trail[depth];
  return loadCostGroups(step.dimension, {trail:trail.slice(0,depth), page:step.page, search:step.search, period,
    focusId:depth ? "cost-view-title" : "cost-dim-" + step.dimension, restoreId:step.id});
}
