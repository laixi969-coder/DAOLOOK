"use strict";
const S = {page:"admin", boot:null, adminTab:"overview", adminDays:30};
const workspaceKey = () => S.boot?.user.id || "";
const skillStates = {
  Draft: "草稿",
  Test: "测试中",
  Published: "生效中",
  Archived: "已归档",
};

const adminTabs = {
  overview: "运营总览", finance: "财务对账", tasks: "任务管理", users: "用户与积分", usage: "费用预算",
  models: "模型平台", skills: "Skill 版本", audit: "操作审计", config: "服务配置",
};
function admin() {
  if (S.boot.user.role !== "admin")
    return empty("无管理权限", "请使用管理员邮箱登录。");
  const overview = S.adminTab === "overview";
  const finance = S.adminTab === "finance";
  const nav = Object.entries(adminTabs).map(([id,label]) =>
    `<button id="admin-nav-${id}" class="chip ${S.adminTab === id ? "active" : ""}"
      ${S.adminTab === id ? 'aria-current="page"' : ""} data-admin-tab="${id}">${label}</button>`).join("");
  let content;
  if (S.adminError) {
    content = `<div class="notice" role="alert">${esc(S.adminError)} ${button("重新加载", "admin-refresh", "secondary small")}</div>`;
  } else if (finance ? S.adminFinance : overview ? S.adminOverview : S.admin) {
    content = finance ? financeView(S.adminFinance) : overview ? renderAdminOverview(S.adminOverview) : adminBody();
  } else {
    content = '<div class="loading-line" role="status"><span class="spinner"></span>正在读取后台数据…</div>';
  }
  return `<div class="admin-shell">${heading(finance ? "财务对账" : overview ? "全站运营看板" : "DAOLOOK 管理后台", "",
    overview ? overviewControls() : "")}<nav class="admin-tabs" aria-label="后台版块">${nav}</nav>${content}</div>`;
}
const modelRouteLabels = {
  analyze: "内容拆解", create: "再创作", cover: "封面生成",
  remake_vision: "复刻画面拆解 · 支持图片输入的文本模型",
  remake_image: "复刻关键帧 · Seedream 多图生成",
  remake_video: "复刻有声视频 · Seedance 全模态参考",
};
function adminBody() {
  const a = S.admin,
    c = a.config;
  if(S.adminTab==='audit')return `<p class="hint">仅记录操作者、目标和脱敏变更摘要，不保存密码或密钥。</p><div class="table-wrap"><table><thead><tr><th>时间</th><th>操作者</th><th>操作</th><th>目标与摘要</th><th>参考编号</th></tr></thead><tbody>${(a.audit||[]).map(r=>`<tr><td>${date(r.created_at)}</td><td>${esc(r.actor_id)}</td><td>${esc(r.action)}</td><td>${esc(r.target)} ${esc(r.details)}</td><td>${esc(r.request_id)}</td></tr>`).join('')}</tbody></table></div>${a.audit?.length>=100&&!S.auditEnd?button('加载更早审计','older-audit'):''}`;
  if(S.adminTab==='usage')return remakePricesPanel(a)+`<p>系统按配置费率、目录价格或内置估值预留每次调用的预算，失败调用也计入。实际费用以平台账单为准。</p><div class="table-wrap"><table><thead><tr><th>UTC 日期</th><th>账号</th><th>请求数</th><th>预留美元</th></tr></thead><tbody>${(a.usage||[]).map(r=>`<tr><td>${esc(r.day)}</td><td>${esc(r.user_id)}</td><td>${r.calls}</td><td>${(r.reserved_microusd/1000000).toFixed(6)}</td></tr>`).join('')}</tbody></table></div>`;
  if (S.adminTab === "models") return modelAdminPanel(a);
  if (S.adminTab === "users")
    return `<div class="table-wrap"><table><thead><tr><th>邮箱</th><th>角色</th><th>可用 / 冻结</th><th>操作</th></tr></thead><tbody>${a.users.map((u) => `<tr><td>${esc(u.email)}</td><td>${u.role}</td><td>${u.balance} / ${u.frozen}</td><td>${button("调整积分", "grant", "secondary small", "coin", `data-id="${u.id}" data-balance="${u.balance}" data-email="${esc(u.email)}"`)} ${button("查看流水", "user-ledger", "secondary small", "clock", `data-id="${u.id}"`)} ${button("重置密码", "reset-password", "secondary small", "edit", `data-id="${u.id}"`)} ${u.role !== "admin" ? button("删除账号", "delete-user", "secondary small", "close", `data-id="${u.id}"`) : ""} ${u.demo_account?'<span class="hint">演示账号</span>':(u.live_access===false || u.live_access===0)?button("开通真实服务", "activate-access", "secondary small", "check", `data-id="${u.id}"`):'<span class="hint">已开通真实服务</span>'}</td></tr>`).join("")}</tbody></table></div>`;
  if (S.adminTab === "tasks")
    return `<div class="table-wrap"><table><thead><tr><th>任务 ID</th><th>类型</th><th>状态 / 错误</th><th>操作</th></tr></thead><tbody>${a.tasks.map((t) => `<tr><td>${t.id.slice(0, 10)}</td><td>${t.kind}</td><td>${states[t.state]} ${esc(t.error || "")}</td><td>${t.state === "FAILED" ? button("重试（重新计费）", "retry", "secondary small", "refresh", `data-id="${t.id}"`) : "—"}</td></tr>`).join("")}</tbody></table></div>`;
  if (S.adminTab === "skills")
    return `<div class="actions" style="margin-bottom:20px">${button("创建 Skill 草稿", "new-skill", "primary", "plus")}</div><div class="notice">每类任务只有一条「生效中」的 Prompt，真实拆解与创作只读它。要改 Prompt 就点「编辑为新版本」：保存草稿 → 测试 → 发布，发布即替换生效版本（旧版转为已归档）。</div><div class="asset-grid">${a.skills.map((s) => `<article class="asset-card"><span class="status">${skillStates[s.status] || s.status}</span><h3>${esc(s.name)} · v${s.version}</h3><details class="skill-prompt"><summary>查看完整 Prompt</summary><pre>${esc(s.prompt)}</pre></details><div class="actions">${button("编辑为新版本", "edit-skill", "secondary small", "edit", `data-id="${s.id}"`)}${button("复制", "copy-skill", "secondary small", "copy", `data-id="${s.id}"`)}${s.status === "Draft" ? button("测试", "test-skill", "secondary small", "check", `data-id="${s.id}"`) : s.status === "Test" ? button("发布", "publish-skill", "primary small", "check", `data-id="${s.id}"`) : s.status === "Archived" ? button("回滚至此版本", "publish-skill", "primary small", "check", `data-id="${s.id}"`) : ""}</div></article>`).join("")}</div>`;
  return `<form id="config-form"><div class="admin-grid"><section class="panel"><h2>模型平台</h2>${button("管理模型平台", "manage-model-platforms", "secondary", "settings")}</section><section class="panel"><h2>TikHub 数据源</h2>${field("Base URL", "tikhub-base", c.tikhub.base_url)}${field("API Key", "tikhub-key", c.tikhub.api_key, "password")}<div class="actions">${button("测试连接", "test-tikhub-key", "secondary small", "refresh")}</div><details class="platform-options"><summary>高级数据接口</summary><label class="field"><span>平台端点映射（JSON）</span><textarea id="endpoints" rows="8">${esc(JSON.stringify(c.tikhub.endpoints, null, 2))}</textarea></label>${button("测试参考链接", "test-tikhub", "secondary small", "link")}</details></section><section class="panel"><h2>积分与系统</h2><label class="field"><span>运行模式</span><select id="run-mode"><option value="demo" ${c.mode === "demo" ? "selected" : ""}>演示模式</option><option value="live" ${c.mode === "live" ? "selected" : ""}>真实服务</option></select></label>${field("拆解积分", "cost-analyze", c.rules.analyze, "number")}${field("再创作积分", "cost-create", c.rules.create, "number")}${field("封面积分", "cost-cover", c.rules.cover, "number")}${field("自主创作积分", "cost-original", c.rules.original ?? c.rules.create, "number")}${field("海外搜索积分（缓存命中退回）", "cost-search", c.rules.search ?? 1, "number")}${field("定向重写积分（单条稿件）", "cost-rewrite", c.rules.rewrite ?? 3, "number")}${field("资料整理积分（默认 0 不收费）", "cost-facts", c.rules.facts ?? 0, "number")}${field("原片逐镜拆解积分", "cost-remake-analyze", c.rules.remake_analyze ?? 5, "number")}${field("复刻人物分镜积分", "cost-remake-board", c.rules.remake_board ?? 8, "number")}${field("复刻视频合成积分", "cost-remake-render", c.rules.remake_render ?? 24, "number")}${field("批量上限", "batch-limit", c.limits.batch, "number")}${field("请求超时（秒）", "timeout", c.limits.timeout, "number")}${field("模型重试次数", "retries", c.limits.retries ?? 1, "number")}${field("临时资料保留时长（小时）", "temporary-ttl", c.limits.temporary_ttl_hours ?? 24, "number")}${field("博主/关键词精选条数", "discover-pick", c.limits.discover_pick ?? 3, "number")}</section><section class="panel"><h2>邮件服务（验证码）</h2><label class="check-row"><input type="checkbox" id="mail-enabled" ${c.mail?.enabled ? "checked" : ""}>启用：注册需验证邮箱，支持找回密码</label>${field("SMTP 地址", "mail-host", c.mail?.host || "")}${field("端口", "mail-port", c.mail?.port ?? 465, "number")}<label class="field"><span>加密方式</span><select id="mail-security"><option value="ssl" ${c.mail?.security !== "starttls" ? "selected" : ""}>SSL（通常 465）</option><option value="starttls" ${c.mail?.security === "starttls" ? "selected" : ""}>STARTTLS（通常 587）</option></select></label>${field("用户名", "mail-user", c.mail?.username || "")}${field("密码 / 授权码", "mail-password", c.mail?.password || "", "password")}${field("发件人", "mail-sender", c.mail?.sender || "")}<div class="actions" style="margin-top:15px">${button("发送测试邮件", "test-mail", "secondary small", "check")}</div><div class="hint">真实服务注册必须验证邮箱，需启用邮件；白名单只限制可注册邮箱。已有账号也可由管理员明确开通。</div></section><section class="panel"><h2>注册与白名单</h2><label class="check-row"><input type="checkbox" id="signup-whitelist" ${c.signup?.whitelist ? "checked" : ""}>开启注册白名单：只有名单内邮箱可以注册</label><label class="field"><span>白名单邮箱 <small style="display:inline;font-weight:400">每行一个，也可用逗号分隔</small></span><textarea id="signup-emails" rows="8" placeholder="name@example.com">${esc((c.signup?.emails || []).join("\n"))}</textarea></label>${field("新用户赠送积分", "signup-welcome", c.signup?.welcome_credits ?? 100, "number")}<div class="hint">白名单只限制新注册，已注册的用户不受影响；.env 管理员凭证仅用于首次引导，不会在重启时覆盖后台设置。赠送积分只对之后注册的新用户生效，设为 0 则不赠送。</div></section><section class="panel"><h2>内容排序权重</h2><label class="field"><span>评分权重（JSON）</span><textarea id="ranking" rows="10">${esc(JSON.stringify(c.ranking, null, 2))}</textarea></label><div class="hint">缺少真实账号近期样本和赛道中位数时，不展示未经验证的异常爆款结论。正式排序需用真实样本校准。</div></section></div><button class="btn primary" type="submit" style="margin-top:25px">${icon("check")}保存配置</button></form>`;
}

function skillModal(name = "xhs_analysis", prompt = "", title = "创建 Skill 草稿") {
  modal(
    title,
    `<p class="subtext">保存会生成新的 Draft 版本，不会改动当前生效版本。结构测试通过后发布，发布即替换生效版本。</p><form id="skill-form"><label class="field"><span>任务类型</span><select id="skill-name">${["xhs_analysis", "douyin_analysis", "xhs_creation", "douyin_creation", "xhs_original", "douyin_original", "xhs_rewrite", "douyin_rewrite", "xhs_redteam", "douyin_redteam", "tiktok_original", "instagram_original", "youtube_original", "overseas_original"].map((n) => `<option ${n === name ? "selected" : ""}>${n}</option>`).join("")}</select></label><label class="field"><span>Skill / Prompt</span><textarea id="skill-prompt" rows="12" required placeholder="输入平台拆解或创作规则…">${esc(prompt)}</textarea></label><button class="btn primary full" type="submit">保存草稿</button></form>`,
    true,
  );
}
let adminRequest = 0;
async function loadAdminTab(keepCostPath = false) {
  const costRoute = keepCostPath === true ? S.adminCostRoute : null;
  if (S.page !== "admin" || S.boot?.user.role !== "admin") return;
  const request = ++adminRequest, key = workspaceKey();
  const overview = S.adminTab === "overview";
  const finance = S.adminTab === "finance";
  S.adminFinance = null;
  if (overview) S.adminOverview = null;
  else S.admin = null;
  S.adminError = "";
  render();
  try {
    const data = await api(finance ? "/api/admin/finance?" + new URLSearchParams(S.financeRange||{})
      : overview ? "/api/admin/overview?days=" + S.adminDays : "/api/admin");
    if (request !== adminRequest || S.page !== "admin" || key !== workspaceKey()) return;
    if (finance) S.adminFinance = data;
    else if (overview) S.adminOverview = data;
    else {
      S.admin = data;
      S.auditEnd = (data.audit?.length || 0) < 100;
    }
  } catch (error) {
    if (request !== adminRequest || S.page !== "admin" || key !== workspaceKey()) return;
    if (error.status === 401 || error.status === 403) return showAdminLogin(error.message);
    S.adminError = error.message;
  }
  render();
  if (overview && S.adminOverview) await Promise.all([
    loadCostGroups(costRoute?.dimension || S.adminCostDimension || "user", costRoute || {}),
    loadFollowups()
  ]);
}
async function selectAdminTab(tab) {
  if (!Object.hasOwn(adminTabs, tab)) return;
  S.adminTab = tab;
  history.replaceState(null, "", "#" + tab);
  await loadAdminTab();
}

const actions = {
  close,
  "finance-import": () => financeImportDialog(),
  "finance-assign": el => financeAssignDialog(Number(el.dataset.index)),
  "finance-issues": () => openFinanceDetail({issues:true}),
  "finance-customer": el => {
    const user = S.adminFinance.customers.find(row=>row.id===el.dataset.key);
    return openFinanceDetail({user:user.id,name:user.name});
  },
  "finance-plan": el => openFinanceDetail({plan:el.dataset.key}),
  "finance-group": el => {
    Object.assign(S.adminFinance,{group:el.dataset.group,page:1,search:"",filter:"",detail:null}); render();
  },
  "finance-page": el => {
    S.adminFinance.page=Number(el.dataset.page); $("#finance-groups").innerHTML=financeGrouping(S.adminFinance);
  },
  "finance-back": () => { S.adminFinance.detail=null; $("#finance-detail").innerHTML=""; $("#finance-groups button")?.focus(); },
  "finance-detail-retry": () => openFinanceDetail(S.adminFinance.detail),
  "finance-detail-page": el => openFinanceDetail({...S.adminFinance.detail,page:Number(el.dataset.page)}),
  "admin-period": async (el) => {
    S.adminDays = Number(el.dataset.days);
    await loadAdminTab(true);
  },
  "admin-refresh": () => loadAdminTab(true),
  "cost-dimension": el => loadCostGroups(el.dataset.dimension, {focusId:el.id, period:S.adminOverview.costView?.period}),
  "cost-current": () => reloadCostLevel({period:"current", page:1, cursors:[null], summary:null,
    focusId:S.adminOverview.costView.trail.length ? "cost-view-title" : "cost-dim-" + S.adminCostDimension}),
  "followup-segment": el => loadFollowups(el.dataset.segment, 1, true),
  "followup-retry": () => loadFollowups(S.adminOverview.followup.segment, S.adminOverview.followup.page, true),
  "followup-page": el => loadFollowups(S.adminOverview.followup.segment, Number(el.dataset.page), true),
  "followup-cost": el => openFollowupCost(Number(el.dataset.index)),
  "followup-finance": el => {
    const list=S.adminOverview.followup, user=list.data.customers[Number(el.dataset.index)];
    return showCustomerFinance(user.id,user.email,list.segment==="quiet");
  },
  "cost-finance": () => {
    const view=S.adminOverview.costView, user=view.trail[0];
    return showCustomerFinance(user.id,user.name,view.period==="previous");
  },
  "cost-page": el => {
    const view = S.adminOverview.costView;
    return reloadCostLevel({page:Number(el.dataset.pageNumber), focusId:view.trail.length ? "cost-view-title" : "cost-dim-" + view.dimension});
  },
  "cost-clear": () => reloadCostLevel({page:1, search:"", focusId:"cost-search-query"}),
  "cost-retry": () => reloadCostLevel({focusId:"cost-dim-" + S.adminCostDimension}),
  "cost-open": el => openCostGroup(Number(el.dataset.index)),
  "cost-ancestor": el => openCostAncestor(Number(el.dataset.depth)),

  "user-ledger": async (el) => {
    const rows = await api("/api/admin/ledger?user_id=" + el.dataset.id);
    modal(
      "用户积分流水",
      `<div class="table-wrap"><table><thead><tr><th>说明</th><th>变动</th><th>时间</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${esc(r.description)}</td><td>${r.amount}</td><td>${date(r.created_at)}</td></tr>`).join("")}</tbody></table></div>`,
      true,
    );
  },

  "delete-user": async el => {
    const user = S.admin.users.find(row => row.id === el.dataset.id);
    if (!user || user.role === 'admin') return;
    if (!confirm(`永久删除账号 ${user.email} 及其项目、资料和积分？此操作无法撤销。`)) return;
    await post('/api/admin/user/delete', {user_id: user.id});
    S.admin = await api('/api/admin'); close(); render(); toast('账号已删除');
  },
  "activate-access": el => {
    const user=S.admin.users.find(row=>row.id===el.dataset.id);
    if(!user || user.demo_account)return;
    S.accessUser=user.id;
    modal('开通真实服务',`<form id="admin-access-form"><p class="subtext">为 ${esc(user.email)} 开通真实服务。默认清零未经验证的现有余额，之后可单独发放积分。</p><label class="check-row"><input id="preserve-live-balance" type="checkbox">确认保留现有余额 ${esc(user.balance)} 积分</label><button class="btn primary full" type="submit">确认开通</button></form>`);
  },

  "reset-password": (el) => {
    S.resetUser = el.dataset.id;
    modal(
      "重置用户密码",
      `<form id="admin-password-form">${field("新密码（至少 8 位）", "admin-new-password", "", "password")}<p class="muted">重置后该用户的登录会话全部失效。</p><button class="btn primary full" type="submit">确认重置</button></form>`,
    );
  },
  "test-mail": async (el) => {
    el.disabled = true;
    try {
      await post("/api/admin/mail-test", {});
      toast("测试邮件已发送到管理员邮箱");
    } catch (e) {
      toast(e.message);
    } finally {
      el.disabled = false;
    }
  },

  "older-audit": async () => {
    const key=workspaceKey(),list=S.admin.audit,last=list[list.length-1];if(!last)return;
    const rows=await api('/api/admin/audit?before='+encodeURIComponent(last.created_at)+'&before_id='+last.id);
    if(key!==workspaceKey() || S.admin?.audit!==list)return;
    const ids=new Set(list.map(row=>row.id));list.push(...rows.filter(row=>!ids.has(row.id)));S.auditEnd=rows.length<100;render();
  },

  grant: (el) => {
    S.grantUser = el.dataset.id;
    modal(
      "调整创作积分",
      `<p class="subtext">${esc(el.dataset.email || "")} · 当前可用 ${esc(el.dataset.balance || "0")} 积分。正数为发放，负数为扣减；扣减只动可用积分，不动任务冻结中的积分。</p><form id="grant-form"><label class="field"><span>调整数量</span><input id="grant-amount" type="number" step="1" min="-100000" max="100000" value="100" required></label>${field("备注（可选，记入流水）", "grant-note", "")}<button class="btn primary full" type="submit">确认调整</button></form>`,
    );
  },

  "test-tikhub": () =>
    modal(
      "测试 TikHub 连接",
      `<form id="tikhub-test-form">${field("公开内容分享链接", "tikhub-test-url")}<button class="btn primary full" type="submit">测试接口</button></form>`,
    ),
  retry: async (el) => {
    await post("/api/admin/retry", { id: el.dataset.id });
    toast("任务已重新提交");
    S.admin = await api("/api/admin");
    render();
  },
  "new-skill": () => skillModal(),
  "edit-skill": (el) => {
    const s = S.admin.skills.find((x) => x.id === el.dataset.id);
    if (s)
      skillModal(
        s.name,
        s.prompt,
        `编辑 Skill · ${s.name} v${s.version} → 保存为新草稿`,
      );
  },
  "copy-skill": async (el) => {
    const s = S.admin.skills.find((x) => x.id === el.dataset.id);
    if (!s) return;
    await navigator.clipboard.writeText(s.prompt);
    toast("Prompt 已复制");
  },
  "test-skill": async (el) => {
    el.disabled = true;
    await post("/api/admin/skills/state", {
      id: el.dataset.id,
      status: "Test",
    });
    S.admin = await api("/api/admin");
    render();
    toast("结构测试通过，可发布此版本");
  },
  "publish-skill": async (el) => {
    await post("/api/admin/skills/state", {
      id: el.dataset.id,
      status: "Published",
    });
    S.admin = await api("/api/admin");
    render();
    toast("版本已发布");
  },
};
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const submit = e.target.querySelector("[type=submit]");
  try {
    if (e.target.id === "cost-search-form") {
      const search = e.target.elements.query.value.trim();
      return await reloadCostLevel({page:1, search, focusId:"cost-search-query"});
    }
    if (submit) submit.disabled = true;
    switch (e.target.id) {
      case "admin-login": {
        const fields = new FormData(e.target);
        await post("/api/auth/login", Object.fromEntries(fields));
        await openConsole();
        break;
      }
      case "finance-import-form": await submitFinanceImport(e.target); break;
      case "finance-assign-form": await submitFinanceAssignment(e.target); break;
      case "finance-search":
        Object.assign(S.adminFinance,{search:e.target.elements.term.value,filter:e.target.elements.filter.value,page:1});
        $("#finance-groups").innerHTML=financeGrouping(S.adminFinance);
        break;
      case "finance-range":
        {
          const {start,end}=e.target.elements, days=(end.valueAsNumber-start.valueAsNumber)/86400000;
          if (!(days>=0 && days<366) || end.value>new Date().toISOString().slice(0,10)) throw Error("请选择截至今天、最长 366 天的日期范围");
          S.financeRange={start:start.value,end:end.value};
        }
        await loadAdminTab(); break;
      case "rm-prices-form": await saveRemakePrices(); break;

      case "admin-access-form": {
        const key=workspaceKey();
        await post('/api/admin/access',{user_id:S.accessUser,preserve_balance:$('#preserve-live-balance').checked});
        if(key!==workspaceKey())return;
        close();S.admin=await api('/api/admin');
        if(key!==workspaceKey())return;
        render();toast('真实服务已开通');break;

      }
      case "platform-form": await saveModelPlatform(); break;
      case "routes-form": {
        const routes = {};
        for (const kind of Object.keys(modelRouteLabels)) {
          routes[kind] = {};
          for (const pos of ["primary", "backup"])
            routes[kind][pos] = {
              provider: $(`#route-${kind}-${pos}-provider`).value,
              model: $(`#route-${kind}-${pos}-model`).value,
            };
        }
        await post("/api/admin/routes", routes);
        S.admin = await api("/api/admin");
        render();
        toast("主备模型路由已保存");
        break;
      }

      case "admin-password-form":
        await post("/api/admin/password", {
          user_id: S.resetUser,
          password: $("#admin-new-password").value,
        });
        close();
        toast("密码已重置");
        break;
      case "grant-form": {
        const amount = Number($("#grant-amount").value);
        if (!Number.isInteger(amount) || amount === 0)
          throw new Error("请输入非零整数，负数为扣减");
        await post("/api/admin/grant", {
          user_id: S.grantUser,
          amount,
          note: $("#grant-note").value,
        });
        close();
        S.admin = await api("/api/admin");
        render();
        toast(amount > 0 ? `已发放 ${amount} 积分` : `已扣减 ${-amount} 积分`);
        break;
      }
      case "config-form": {
        const c = S.admin.config;
        await post("/api/admin/config", {
          mode: $("#run-mode").value,
          mail: {
            enabled: $("#mail-enabled").checked,
            host: $("#mail-host").value.trim(),
            port: Number($("#mail-port").value),
            security: $("#mail-security").value,
            username: $("#mail-user").value.trim(),
            password: $("#mail-password").value,
            sender: $("#mail-sender").value.trim(),
          },
          tikhub: {
            ...c.tikhub,
            base_url: $("#tikhub-base").value,
            api_key: $("#tikhub-key").value,
            endpoints: JSON.parse($("#endpoints").value),
          },
          rules: {
            analyze: Number($("#cost-analyze").value),
            create: Number($("#cost-create").value),
            cover: Number($("#cost-cover").value),
            original: Number($("#cost-original").value),
            search: Number($("#cost-search").value),
            rewrite: Number($("#cost-rewrite").value),
            facts: Number($("#cost-facts").value),
            remake_analyze: Number($("#cost-remake-analyze").value),
            remake_board: Number($("#cost-remake-board").value),
            remake_render: Number($("#cost-remake-render").value),
          },
          limits: {
            ...c.limits,
            batch: Number($("#batch-limit").value),
            timeout: Number($("#timeout").value),
            retries: Number($("#retries").value),
            temporary_ttl_hours: Number($("#temporary-ttl").value),
            discover_pick: Number($("#discover-pick").value),
          },
          ranking: JSON.parse($("#ranking").value),
          signup: {
            whitelist: $("#signup-whitelist").checked,
            emails: $("#signup-emails")
              .value.split(/[\s,，;；]+/)
              .map((x) => x.trim())
              .filter(Boolean),
            welcome_credits: Number($("#signup-welcome").value),
          },
        });
        S.admin = await api("/api/admin");
        render();
        toast("配置已保存");
        break;
      }
      case "skill-form":
        await post("/api/admin/skills", {
          name: $("#skill-name").value,
          prompt: $("#skill-prompt").value,
        });
        close();
        S.admin = await api("/api/admin");
        render();
        toast("草稿已创建");
        break;
      case "tikhub-test-form":
        await post("/api/admin/tikhub-test", {
          url: $("#tikhub-test-url").value,
        });
        close();
        toast("TikHub 接口连接成功");
        break;
    }
  } catch (error) {
    showFormError(e.target, error.message);
  } finally {
    if (submit) submit.disabled = false;
  }
});

function render() {
  $("#app").innerHTML = `<header class="console-bar"><span class="brand">DAOLOOK</span><span>管理后台</span>
    <div class="account"><span>${esc(S.boot.user.email)}</span>${button("退出登录", "logout", "secondary small")}</div>
    </header><main class="console-main">${admin()}</main>`;
}

function showAdminLogin(message = "") {
  ++adminRequest;
  for (const key of Object.keys(S)) delete S[key];
  Object.assign(S, {page:"admin", adminTab:"overview", adminDays:30, boot:null});
  $("#overlay").replaceChildren();
  $("#app").innerHTML = `<main class="console-login panel"><span class="brand">DAOLOOK</span><h1>管理员登录</h1>
    <form id="admin-login">
      <label class="field"><span>管理员邮箱</span><input name="email" type="email" autocomplete="username" required></label>
      <label class="field"><span>密码</span><input name="password" type="password" autocomplete="current-password" required></label>
      <label class="field"><span>动态验证码（已启用时填写）</span><input name="totp" inputmode="numeric" maxlength="6" autocomplete="one-time-code"></label>
      <p class="form-error" role="alert">${esc(message)}</p><button class="btn primary" type="submit">登录后台</button>
    </form></main>`;
}

async function openConsole() {
  const session = await api("/api/admin/session");
  S.boot = session;
  const tab = location.hash.slice(1);
  S.adminTab = Object.hasOwn(adminTabs, tab) ? tab : "overview";
  await loadAdminTab();
}

actions.logout = async () => {
  await post("/api/auth/logout", {});
  showAdminLogin();
};

document.addEventListener("click", async event => {
  const el = event.target.closest("[data-action], [data-admin-tab]");
  if (!el) return;
  event.preventDefault();
  try {
    if (el.dataset.adminTab) {
      await selectAdminTab(el.dataset.adminTab);
      $("#admin-nav-" + S.adminTab)?.focus();
    } else {
      await actions[el.dataset.action]?.(el);
    }
  } catch (error) {
    toast(error.message);
    el.disabled = false;
  }
});

window.addEventListener("hashchange", () => {
  if (S.boot) selectAdminTab(location.hash.slice(1) || "overview");
});
window.addEventListener("DOMContentLoaded", async () => {
  try { await openConsole(); }
  catch (error) { showAdminLogin(error.status === 401 ? "" : error.message); }
});
