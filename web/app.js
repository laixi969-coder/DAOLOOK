"use strict";
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const paths = {
  video: "M3 5h13v14H3zM16 10l5-3v10l-5-3",
  home: "M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z",
  spark: "m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z",
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  folder:
    "M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  edit: "m15 4 5 5M4 16 16 4a2 2 0 0 1 4 4L8 20H4z",
  clock: "M12 8v5l3 2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0",
  coin: "M12 7v10M15 8h-4a2 2 0 0 0 0 4h2a2 2 0 0 1 0 4H9M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0",
  link: "m10 13 4-4M8 15l-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0M16 9l1-1a4 4 0 0 1 6 6l-4 4a4 4 0 0 1-6 0",
  layers: "m12 3 10 5-10 5L2 8zm-9 9 9 5 9-5M3 16l9 5 9-5",
  user: "M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21v-2a8 8 0 0 1 16 0v2",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  back: "M20 12H4m6-6-6 6 6 6",
  heart: "M20 5c-3-3-6-1-8 1-2-2-5-4-8-1-5 5 3 11 8 15 5-4 13-10 8-15",
  star: "m12 2 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1z",
  chat: "M21 11a9 9 0 0 1-9 9H3l2-5a9 9 0 1 1 16-4",
  trend: "m3 17 6-6 4 4 8-10m-6 0h6v6",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
  plus: "M12 5v14M5 12h14",
  check: "m5 12 4 4L19 6",
  close: "m6 6 12 12M6 18 18 6",
  copy: "M9 9h12v12H9zM15 5V2H2v13h3",
  trash: "M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7",
  image: "M3 3h18v18H3zM3 17l6-6 4 4 3-3 5 5M16 7h.01",
  "cover-brand": "M4 2h16v20H4zM7 6h10M7 10h10v9H7z",
  "cover-method": "M4 2h16v20H4zM7 8h4M7 12h4M7 16h4M14 6h6v12h-6z",
  "cover-portrait": "M4 2h16v20H4zM4 14h16M7 18h8",
  help: "M9 8a3 3 0 0 1 6 0c0 2-3 2-3 5M12 17h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0",
  settings:
    "M12 8a4 4 0 1 1 0 8 4 4 0 0 1 0-8M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2",
  logout: "M10 4H4v16h6M10 12h12m-4-4 4 4-4 4",
  menu: "M3 6h18M3 12h18M3 18h18",
  shield: "M12 2 3 6v6q0 6 9 10 9-4 9-10V6zm-5 10 3 3 7-7",
  refresh: "M20 8a8 8 0 1 0 0 8M20 3v5h-5",
};
const icon = (n) =>
  `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[n] || paths.spark}"/></svg>`;
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const S = {
  boot: null,
  project: localStorage.getItem("daolook-project"),
  page: "discover",
  entry: "original",
  filter: "全部",
  contentFormat: "全部",
  sourceKind: "all",
  platform: "all",
  sort: "recent",
  search: "",
  workspace: { sources: [], creations: [], assets: [], images: [] },
  tasks: [],
  detail: null,
  adminTab: "overview",
  adminDays: 30,
  busy: false,
  entryText: "",
  requirements: "",
  goal: "leads",
  temporary: "",
  original: {
    goal: "leads",
    platform: "xhs",
    topic: "",
    keyword: "",
    assets: [],
    requirements: "",
    temporary: "",
  },
  selectedAssets: [],
  intakeSkipped: {},
};
const drafts = createDraftStore({
  getItem: key => sessionStorage.getItem(key), setItem: (key,value) => sessionStorage.setItem(key,value),
  removeItem: key => sessionStorage.removeItem(key), key: i => sessionStorage.key(i),
  get length() { return sessionStorage.length; },
});
const workspaceKey = () => S.boot ? `${S.boot.user.id}:${S.project}` : '';
const editStore = CreationTools.createEditStore({
  getItem: key => sessionStorage.getItem(key), setItem: (key, value) => sessionStorage.setItem(key, value),
  removeItem: key => sessionStorage.removeItem(key), key: i => sessionStorage.key(i),
  get length() { return sessionStorage.length; },
});
function saveDraft() { if (S.workspaceKey && S.workspaceKey === workspaceKey()) S.draftSaved = drafts.save(S.workspaceKey, S.original); }
function showFormError(form, message) {
  let error = form?.querySelector('.form-error');
  if (!error && form) { error=document.createElement('p');error.className='inline-error form-error';error.setAttribute('role','alert');form.prepend(error); }
  if(error) {error.textContent=message;error.tabIndex=-1;error.focus();} else toast(message);
}
const pageNames = {
  discover: "开始创作",
  remakes: "视频复刻",
  overseas: "海外创作",
  "overseas-ideas": "海外灵感",
  saved: "参考收藏",
  creations: "我的创作",
  assets: "项目资料",
  tasks: "任务记录",
  credits: "积分账本",
  admin: "管理后台",
  detail: "内容拆解",
};
async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  let result;
  try { result = await response.json(); } catch { throw new Error(response.status === 429 ? '操作太频繁，请稍后再试' : '服务暂时未响应，请稍后重试；已提交任务可在任务记录查看'); }
  if (!response.ok) throw new Error(result.error || (response.status === 429 ? '操作太频繁，请稍后再试' : '请求失败，请稍后重试'));
  return result;
}
const post = (path, data) =>
  api(path, { method: "POST", body: JSON.stringify(data) });
const body = (d) => ({ ...d, project_id: S.project });
function toast(message) {
  $("#toast").textContent = message;
  $("#toast").classList.add("show");
  clearTimeout(window.toastTimer);
  window.toastTimer = setTimeout(
    () => { $("#toast").classList.remove("show"); $("#toast").textContent = ""; },
    3600,
  );
}
function fmt(n) {
  return Number(n) >= 10000
    ? (Number(n) / 10000).toFixed(1) + "w"
    : Number(n) >= 1000
      ? (Number(n) / 1000).toFixed(1) + "k"
      : String(n ?? "—");
}
function date(d) {
  return new Date(d).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}
function art(s) {
  if (safeImage(s.data.cover_url)) return esc(s.data.cover_url);
  return `/art/${["slow", "home", "coffee", "travel", "food", "book"].includes(s.data.theme) ? s.data.theme : "book"}.svg`;
}
function empty(title, text, action = "") {
  return `<div class="empty">${icon("spark")}<h3>${title}</h3><p>${text}</p>${action}</div>`;
}
function button(label, action, style = "secondary", ic = "", attrs = "") {
  return `<button class="btn ${style}" data-action="${action}" ${attrs}>${ic ? icon(ic) : ""}${label}</button>`;
}
async function bootstrap() {
  S.boot = await api("/api/bootstrap");
  if (!S.boot.projects.some((p) => p.id === S.project))
    S.project = S.boot.projects[0]?.id;
  localStorage.setItem("daolook-project", S.project);
  await refresh();
}
let workspaceRequestSequence = 0;
const workspaceCollections = ['sources','briefs','creations','assets','images'];
function mergeWorkspace(target, next) {
  for (const name of workspaceCollections) {
    const rows = new Map((target[name] || []).map(row => [row.id,row]));
    for (const row of next[name] || []) rows.set(row.id,row);
    target[name] = [...rows.values()];
  }
  target.pagination = next.pagination;
  return target;
}
function selectedAssetIDs(name, previous = []) {
  const visible = $$("input[name=" + name + "]");
  const ids = new Set(visible.map(el => el.value));
  return [...new Set([...previous.filter(id => !ids.has(id)), ...visible.filter(el => el.checked).map(el => el.value)])];
}
async function refresh() {
  const key = workspaceKey(), request = ++workspaceRequestSequence;
  S.loadingWorkspace = false;
  if (S.workspaceKey !== key) {
    S.original = { goal: "leads", platform: "xhs", topic: "", keyword: "", assets: [], requirements: "", temporary: "", ...(drafts.read(key) || {}) };
    S.selectedAssets = [];
    S.feedbackAccount = "";
    S.observation = {};
    S.questionLibrary = S.questionEdit = S.resultsSession = null;
    S.requirements = S.temporary = S.entryText = S.transcript = "";
    S.creationSource = null;
    S.focusCreation = null;
    S.goal = "leads";
    S.busy = false;
    S.watching = null;
    S.backgroundWatching = new Set();
    S.workspace = { sources: [], creations: [], assets: [], images: [] };
    S.workspacePages = 1;
    S.tasksEnd = S.ledgerEnd = S.auditEnd = false;
    S.overseasForm = {...overseasDefaults(), ...(drafts.read(key+":overseas")||{})};
    S.overseasLibrary = null;
    S.overseasFilters = {query:"",category:"",platform:"all",scope:"today",saved:false};
    S.overseasMessage = ""; S.overseasSearching = false; S.overseasRefreshing = null; S.overseasLoadToken = 0;
  }
  S.workspaceKey = key;
  const project = S.project, pages = S.workspacePages || 1;
  const [workspace, tasks, boot] = await Promise.all([
    api("/api/workspace?project_id=" + project), api("/api/tasks"), api("/api/bootstrap"),
  ]);
  if (workspaceKey() !== key || request !== workspaceRequestSequence) return;
  // Replay only the pages the user explicitly loaded. A fresh project still
  // starts with one bounded page, while mutations keep the current coverage.
  let loaded = 1;
  while (loaded < pages && workspace.pagination?.cursor) {
    const next = await api('/api/workspace?project_id='+project+'&cursor='+encodeURIComponent(workspace.pagination.cursor));
    if (workspaceKey() !== key || request !== workspaceRequestSequence) return;
    mergeWorkspace(workspace,next); loaded++;
  }
  S.workspace = workspace; S.workspacePages = loaded; S.tasks = tasks; S.tasksEnd = tasks.length < 100; S.boot = boot; S.mail = !!boot.mail;
  if (!workspace.pagination?.more) {
    const exists = id => workspace.assets.some(a => a.id === id);
    S.original.assets = S.original.assets.filter(exists);
    S.overseasForm.assets = S.overseasForm.assets.filter(exists);
    S.selectedAssets = S.selectedAssets.filter(exists);
  }
  // A deep link or historical task can select an item outside the loaded pages.
  if (S.page === 'detail' && S.detail) await ensureWorkspaceItem('sources',S.detail);
  if (workspaceKey() !== key || request !== workspaceRequestSequence) return;
  if (S.editSession?.key === key) await ensureWorkspaceItem('creations',S.editSession.id);
}
function shell() {
  const project = S.boot.projects.find((p) => p.id === S.project);
  const user = S.boot.user;
  return `<div class="shell"><aside class="sidebar"><button class="close sidebar-mobile-close" data-action="menu" aria-label="关闭菜单">${icon("close")}</button><a class="brand" href="#discover">DAOLOOK<span class="brand-dot">✳</span></a><button class="project-switch" data-action="projects"><span class="project-symbol">${icon("folder")}</span><span>${esc(project?.name || "选择项目")}</span><span class="chevron">⌄</span></button><div class="nav-label">工作空间</div><nav class="nav" aria-label="工作空间">${[
    ["discover", "spark", "开始创作"],
    ["remakes", "video", "视频复刻"],
    ["overseas", "trend", "海外创作"],
    ["overseas-ideas", "grid", "海外灵感"],
    ["saved", "grid", "参考收藏"],
    ["creations", "edit", "我的创作"],
    ["assets", "folder", "项目资料"],
  ]
    .map(
      ([id, ic, label]) =>
        `<button class="${S.page === id || (S.page === "detail" && id === "discover") ? "active" : ""}" data-page="${id}">${icon(ic)}${label}${id === "creations" ? `<span class="count">${S.workspace.creations.length}</span>` : ""}</button>`,
    )
    .join(
      "",
    )}</nav><div class="nav-label">管理</div><nav class="nav">${[["tasks", "clock", "任务记录"], ["credits", "coin", "积分账本"], ...(user.role === "admin" ? [["admin", "settings", "管理后台"]] : [])].map(([id, ic, label]) => `<button class="${S.page === id ? "active" : ""}" data-page="${id}">${icon(ic)}${label}</button>`).join("")}</nav><div class="sidebar-bottom"><div class="credit-mini"><div class="top">${icon("coin")}创作积分</div><div class="balance">${S.boot.credits.balance.toLocaleString()}<small>可用积分</small></div><div class="credit-track"><span style="width:${Math.min(100, S.boot.credits.balance / 3)}%"></span></div><button data-page="credits">查看积分与消耗 ${icon("arrow")}</button></div><button class="profile" data-action="account"><span class="avatar">${user.email.startsWith("demo-") ? "D" : esc(user.email[0].toUpperCase())}</span><span>${user.email.startsWith("demo-") ? "登录 / 注册" : "账号与项目"}<small>${user.role === "admin" ? "超级管理员" : user.email.startsWith("demo-") ? "演示工作空间" : "个人创作者"}</small></span>${icon("settings")}</button></div></aside><main class="main"><header class="topbar"><div class="breadcrumb"><button class="mobile-menu" data-action="menu" aria-label="展开菜单">${icon("menu")}</button>${icon("home")}<span>/</span><span class="crumb-name">${esc(project?.name)}</span><span>/</span><strong>${pageNames[S.page]}</strong></div><div class="top-actions"><span class="mode">${S.boot.mode === "demo" ? "演示模式 · 仅体验模板" : "已连接服务"}</span><button class="text-btn" data-action="help">${icon("help")}使用指南</button><span class="avatar">${user.email.startsWith("demo-") ? "D" : esc(user.email[0].toUpperCase())}</span></div></header><div class="content" id="content">${pageContent()}</div></main></div>`;
}
// Secondary help is opt-in; native details supports keyboard and touch.
function infoTip(label, text) {
  return `<details class="info-tip"><summary aria-label="${esc(label)}"><span aria-hidden="true">ⓘ</span></summary><span class="info-tip-content">${esc(text)}</span></details>`;
}
function heading(title, description = "", right = "") {
  return `<div class="heading"><div><h1>${title}</h1>${description ? `<p>${description}</p>` : ""}</div>${right}</div>`;
}
function pageContent() {
  const user=S.boot.user;
  const pending=S.boot.mode==='live' && (user.live_access===false || user.live_access===0);
  const notice=pending?`<div class="notice">${user.demo_account?'演示账号不能使用真实服务，请登录或注册已验证的邮箱账号。':`当前账号需验证邮箱或由管理员开通后使用真实服务。${button('验证邮箱 / 查看开通方式','account','secondary small')}`}</div>`:'';
  const content=notice+pageBody();
  return content + (!["remakes", "admin"].includes(S.page) && S.workspace.pagination?.more ? `<div class="actions" style="margin-top:24px"><button class="btn secondary" data-action="load-workspace" ${S.loadingWorkspace?"disabled":""}>${S.loadingWorkspace?"正在读取…":"加载更早的内容与更多资料"}</button><span class="hint">当前为已加载内容；筛选与统计基于已加载记录。</span></div>` : "");
}
async function loadMoreWorkspace() {
  const key=workspaceKey(),cursor=S.workspace.pagination?.cursor,request=workspaceRequestSequence;
  if(!cursor || S.loadingWorkspace)return;
  const loading = {};
  S.loadingWorkspace=loading;render();
  try {
    const next=await api('/api/workspace?project_id='+S.project+'&cursor='+encodeURIComponent(cursor));
    if(key!==workspaceKey() || request!==workspaceRequestSequence)return;
    mergeWorkspace(S.workspace,next);
    S.workspacePages=(S.workspacePages||1)+1;
  } finally {
    if(S.loadingWorkspace===loading) {
      S.loadingWorkspace=false;
      if(key===workspaceKey() && request===workspaceRequestSequence)render();
    }
  }
}
async function ensureWorkspaceItem(kind,id,force=false) {
  const key=workspaceKey(),request=workspaceRequestSequence;
  const find=()=>[...(S.workspace[kind]||[]),...(kind==='sources'?S.workspace.briefs||[]:[])].find(row=>row.id===id);
  if(!force && find())return find();
  const row=await api('/api/'+kind+'/'+id+'?project_id='+S.project);
  if(key!==workspaceKey() || request!==workspaceRequestSequence)return;
  // A detail read may contain full image bytes. Keep workspace thumbnails lazy.
  if(kind==='assets' && row.kind==='图片')row.content='/api/media/assets/'+row.id+'?project_id='+S.project;
  const name=kind==='sources' && row.data.kind==='brief'?'briefs':kind;
  S.workspace[name]||=[];
  const old=S.workspace[name].findIndex(item=>item.id===id);
  if(old<0)S.workspace[name].push(row);else S.workspace[name][old]=row;
  return row;
}
async function ensureCreationContext(id,images=false,force=false) {
  const key=workspaceKey(),request=workspaceRequestSequence;
  const creation=await ensureWorkspaceItem('creations',id,force);
  if(!creation || key!==workspaceKey() || request!==workspaceRequestSequence)return;
  await ensureWorkspaceItem('sources',creation.source_id);
  if(key!==workspaceKey() || request!==workspaceRequestSequence)return;
  if(images) {
    const rows=await api('/api/creations/'+id+'/images?project_id='+S.project);
    if(key!==workspaceKey() || request!==workspaceRequestSequence)return;
    const images=new Map(S.workspace.images.map(row=>[row.id,row]));
    for(const row of rows)images.set(row.id,row);
    S.workspace.images=[...images.values()];
  }
  return creation;
}
function pageBody() {
  switch (S.page) {
    case "discover":
      return discover();
    case "remakes":
      return remakePage();
    case "overseas":
      return overseasPage();
    case "overseas-ideas":
      return overseasIdeasPage();
    case "saved":
      return saved();
    case "detail":
      return detail();
    case "creations":
      return creations();
    case "assets":
      return assets();
    case "tasks":
      return tasks()+(S.tasks.length>=100&&!S.tasksEnd?button("加载更早的任务","older-tasks"):"");
    case "credits":
      return credits()+(S.ledger?.length>=200&&!S.ledgerEnd?button("加载更早的流水","older-ledger"):"");
    case "admin":
      return admin();
    default:
      return discover();
  }
}
function shellKey() {
  const project = S.boot.projects.find((p) => p.id === S.project);
  return [
    S.project,
    project?.name,
    S.boot.user.email,
    S.boot.user.role,
    S.boot.mode,
    S.boot.credits.balance,
    S.boot.credits.frozen,
    S.workspace.creations.length,
    S.page,
  ].join("|");
}
function render() {
  const active = document.activeElement;
  const id = active?.id;
  const start = active?.selectionStart;
  const app = $("#app");
  const key = shellKey();
  if (app.dataset.shellKey === key && $("#content")) {
    $("#content").innerHTML = pageContent();
  } else {
    app.dataset.shellKey = key;
    app.innerHTML = shell();
  }
  if (id && $("#" + id)) {
    $("#" + id).focus();
    if (start !== null && start !== undefined)
      try {
        $("#" + id).setSelectionRange(start, start);
      } catch {}
  }
}
function discover() {
  return (
    heading("开始创作") +
    entryPanel() +
    `${S.entry === "original" ? '<details class="optional-references"><summary>想找一些写法参考？（可选）</summary>' : ""}<section><div class="section-head"><div><h2>${S.workspace.sources.length && S.workspace.sources.every((s) => s.data.demo) ? "拆解体验样本" : "项目参考内容"} <span>${S.workspace.sources.length} 条</span></h2></div><button class="text-btn" data-action="refresh">${icon("refresh")}刷新列表</button></div>${filters()}<div class="cards" id="source-cards">${sourceCards(false)}</div><div class="bottom-note">${icon("shield")}${S.boot.mode === "demo" ? "示例内容与互动数据仅供体验，不代表真实平台数据" : "仅分析公开内容，不长期保存完整原视频"}</div></section>${S.entry === "original" ? "</details>" : ""}`
  );
}
function entryPanel() {
  const tabs = [
    ["original", "spark", "用我的资料创作"],
    ["single", "link", S.entry === "original" ? "参考内容改写（可选）" : "单条链接"],
    ["batch", "layers", "批量链接"],
    ["creator", "user", "博主主页"],
    ["keyword", "search", "关键词 / 品类"],
  ];
  const placeholder = {
    single: "粘贴小红书 / 抖音分享链接",
    batch: "每行粘贴一条小红书或抖音链接，支持混合平台",
    creator: "粘贴博主主页链接",
    keyword: "输入关键词或品类，如：咖啡、家居、生活方式…",
  }[S.entry];
  return `<section class="entry-panel"><div class="entry-tabs" role="tablist" aria-label="参考入口">${tabs.filter(([id]) => S.entry !== "original" || ["original", "single"].includes(id)).map(([id, ic, label]) => `<button role="tab" aria-selected="${S.entry === id}" tabindex="${S.entry === id ? 0 : -1}" class="${S.entry === id ? "active" : ""}" data-entry="${id}">${icon(ic)}${label}</button>`).join("")}</div>${S.entry === "original" ? originalForm() : `<form id="analyze-form"><div class="input-row"><div class="reference-input">${icon(S.entry === "keyword" ? "search" : "link")}${S.entry === "batch" ? `<textarea id="reference" aria-label="参考内容" placeholder="${placeholder}">${esc(S.entryText)}</textarea>` : `<input id="reference" aria-label="参考内容" value="${esc(S.entryText)}" placeholder="${placeholder}" autocomplete="off">`}</div>${S.entry === "keyword" ? `<select id="keyword-platform" aria-label="搜索平台"><option value="xhs">小红书</option><option value="douyin">抖音</option></select>` : ""}<button type="submit" class="btn primary" ${S.busy ? "disabled" : ""}>${S.busy ? '<span class="spinner"></span>' : icon("spark")}${S.busy ? "正在提交" : "开始拆解"} ${!S.busy ? icon("arrow") : ""}</button></div>${S.entry === "single" ? `<details class="transcript-box"><summary>视频内容？可补充口播或字幕文字（可选）</summary><textarea id="transcript" rows="4" maxlength="20000" aria-label="视频口播或字幕文字" placeholder="粘贴这条视频的口播或字幕。没有时系统会尝试自动转写；都没有时，口播、镜头、节奏会标注无法判断。">${esc(S.transcript || "")}</textarea></details>` : ""}<div class="entry-bottom"><span class="platform-marks"><span class="xhs-mark">小红书</span><span class="dy-mark">♪</span>${S.entry === "keyword" ? (S.boot.mode === "demo" ? "演示搜索仅返回预置样本，不执行真实检索" : "按所选平台搜索，以结果中位数为赛道基线，按相对表现精选；评分未经校准，不保证为爆款") : "自动识别平台 · 使用对应平台的拆解方式"}</span><span id="entry-cost">${analyzeEstimate()}</span></div></form>`}</section>`;
}
function catalogItems() {
  return S.workspace.sources.filter(
    (s) =>
      (S.page !== "saved" || s.saved) &&
      (S.sourceKind === "all" ||
        (S.sourceKind === "demo" ? s.data.demo : !s.data.demo)) &&
      (S.platform === "all" || s.platform === S.platform),
  );
}
function filters() {
  const pool = catalogItems();
  const industries = [
    "全部",
    ...new Set(pool.map((s) => s.classification?.industry || "待分类")),
  ];
  const formats = [
    "全部",
    ...new Set(pool.map((s) => s.classification?.format || "待判断")),
  ];
  if (!industries.includes(S.filter)) S.filter = "全部";
  if (!formats.includes(S.contentFormat)) S.contentFormat = "全部";
  return `<div class="catalog-controls"><div class="filters"><div class="filter-group"><span class="muted">行业</span>${industries.map((f) => `<button class="chip ${S.filter === f ? "active" : ""}" data-filter="${esc(f)}">${esc(f)} · ${f === "全部" ? pool.length : pool.filter((s) => (s.classification?.industry || "待分类") === f).length}</button>`).join("")}</div></div><div class="filter-right catalog-selects"><label>内容来源<select id="source-kind-filter"><option value="all" ${S.sourceKind === "all" ? "selected" : ""}>全部来源</option><option value="real" ${S.sourceKind === "real" ? "selected" : ""}>真实参考</option><option value="demo" ${S.sourceKind === "demo" ? "selected" : ""}>演示样本</option></select></label><label>表达形式<select id="format-filter">${formats.map((f) => `<option ${S.contentFormat === f ? "selected" : ""}>${esc(f)}</option>`).join("")}</select></label><label>平台<select id="platform-filter" aria-label="筛选平台"><option value="all" ${S.platform === "all" ? "selected" : ""}>全部平台</option><option value="xhs" ${S.platform === "xhs" ? "selected" : ""}>小红书</option><option value="douyin" ${S.platform === "douyin" ? "selected" : ""}>抖音</option></select></label><label>排序<select id="sort-filter" aria-label="内容排序">${[
    ["recent", "最近拆解"],
    ["engagement", "点赞最多"],
    ["relative", "相对表现（未校准）"],
    ["efficiency", "粉丝效率"],
  ]
    .map(
      ([k, v]) =>
        `<option value="${k}" ${S.sort === k ? "selected" : ""}>${v}</option>`,
    )
    .join(
      "",
    )}</select></label></div><p class="catalog-explanation">${{ recent: "按加入项目的时间排序，没有自动评选“好内容”。", engagement: "按点赞数从高到低排序；缺少数据的内容排在最后。", relative: "有公开互动的参考优先；待核实候选排在同来源组末尾。", efficiency: "粉丝效率 =（点赞＋收藏）÷ 粉丝数，不是曝光互动率；缺少任一数据时不计算。" }[S.sort]} 分类为关键词建议，可在卡片查看依据。</p></div>`;
}
function sourceMetric(s, kind) {
  const d = s.data;
  if (kind === "relative") return s.ranking?.score ?? null;
  const numeric = (value) =>
    value !== null &&
    value !== undefined &&
    value !== "" &&
    Number.isFinite(Number(value)) &&
    Number(value) >= 0
      ? Number(value)
      : null;
  if (kind === "engagement") return numeric(d.likes);
  const likes = numeric(d.likes),
    saves = numeric(d.saves),
    followers = numeric(d.followers);
  return likes !== null && saves !== null && followers > 0
    ? (likes + saves) / followers
    : null;
}
function sourceCards(savedOnly) {
  let items = S.workspace.sources.filter(
    (s) =>
      (!savedOnly || s.saved) &&
      (S.filter === "全部" ||
        (s.classification?.industry || "待分类") === S.filter) &&
      (S.contentFormat === "全部" ||
        (s.classification?.format || "待判断") === S.contentFormat) &&
      (S.sourceKind === "all" ||
        (S.sourceKind === "demo" ? s.data.demo : !s.data.demo)) &&
      (S.platform === "all" || s.platform === S.platform) &&
      (!S.search || s.data.title.includes(S.search)),
  );
  if (S.sort !== "recent")
    items.sort((a, b) => {
      if (Boolean(a.data.demo) !== Boolean(b.data.demo))
        return a.data.demo ? 1 : -1;
      if (S.sort === "relative" && a.ranking?.evidence_status !== b.ranking?.evidence_status)
        return Number(a.ranking?.evidence_status === "needs_metrics") - Number(b.ranking?.evidence_status === "needs_metrics");
      const av = sourceMetric(a, S.sort),
        bv = sourceMetric(b, S.sort);
      return av === null ? (bv === null ? 0 : 1) : bv === null ? -1 : bv - av;
    });
  if (!items.length)
    return `<div style="grid-column:1/-1">${empty(S.sourceKind === "real" ? "当前筛选下没有真实参考" : "这里还没有参考内容", S.sourceKind === "real" && S.boot.mode === "demo" ? "当前为演示模式。配置数据源与模型并启用真实服务后，才能获取真实参考。" : "粘贴一条链接开始拆解，或试试其他筛选条件。")}</div>`;
  return items
    .map(
      (s, i) =>
        `<article class="source-card" style="animation-delay:${Math.min(i, 5) * 40}ms"><button class="art" data-source="${s.id}" aria-label="拆解 ${esc(s.data.title)}"><img src="${art(s)}" alt="${esc(s.data.category || "参考内容")}主题插画" loading="lazy"><span class="platform-badge ${s.platform === "douyin" ? "dy" : ""}">${s.platform === "xhs" ? "小红书" : "♪ 抖音"}</span>${s.data.demo ? '<span class="demo-stamp">示例</span>' : ""}<span class="outlier">${icon("trend")}${S.sort === "relative" && s.ranking?.evidence_status === "needs_metrics" ? "待核实 · 缺少互动" : sourceMetric(s, "efficiency") !== null ? `${sourceMetric(s, "efficiency").toFixed(1)}× 粉丝效率${s.data.demo ? " · 示例" : ""}` : "效率数据不完整"}</span></button><div class="source-body"><h3>${esc(s.data.title)}</h3><div class="author"><span class="author-avatar">${esc((s.data.author || "作")[0])}</span><span class="author-name">${esc(s.data.author || "未知作者")}</span><span class="author-followers">${fmt(s.data.followers)} 粉丝</span></div><div class="metrics"><span>${icon("heart")}${fmt(s.data.likes)}</span><span>${icon("star")}${fmt(s.data.saves)}</span><span>${icon("chat")}${fmt(s.data.comments)}</span></div><p class="source-format">形式 · ${esc(s.classification?.format || "待判断")} <span>建议分类</span></p><details class="source-evidence"><summary>来源与排序依据</summary><p>${esc(s.classification?.basis || "分类依据待补充")}</p>${(s.selection_reasons || []).map((r) => `<p>${esc(r)}</p>`).join("")}${s.data.url && /^https?:\/\//.test(s.data.url) && !s.data.demo ? `<a href="${esc(s.data.url)}" target="_blank" rel="noopener noreferrer">查看原始内容 ↗</a>` : ""}</details><div class="card-footer"><span class="category">行业 · ${esc(s.classification?.industry || "待分类")}</span><button data-source="${s.id}">拆解内容 ${icon("arrow")}</button></div></div></article>`,
    )
    .join("");
}
function saved() {
  return (
    heading(
      "参考收藏",
      "",
      button("寻找新灵感", "discover", "primary", "plus"),
    ) +
    filters() +
    `<div class="cards">${sourceCards(true)}</div>`
  );
}
function detail() {
  const s = S.workspace.sources.find((x) => x.id === S.detail);
  if (!s)
    return empty(
      "参考内容不存在",
      "请返回发现灵感页面重新选择。",
      button("返回", "discover", "primary"),
    );
  return `<button class="back" data-page="discover">${icon("back")}返回发现灵感</button>${heading(esc(s.data.title), "", button(s.saved ? "已保存参考" : "保存参考", "save-source", s.saved ? "secondary" : "primary", s.saved ? "check" : "plus", `data-id="${s.id}"`))}<div class="two-col"><section class="panel"><div class="detail-cover"><img src="${art(s)}" alt="参考主题插画"></div><div class="source-meta"><span>${esc(s.data.author || "未知作者")}</span><span>${fmt(s.data.likes)} 赞</span><span>${fmt(s.data.saves)} 收藏</span>${s.url && /^https?:/.test(s.url) ? `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">查看原文 ↗</a>` : ""}</div>${s.data.demo ? '<div class="notice">演示拆解：以下内容用于体验产品流程，不是真实平台抓取或模型分析。</div>' : ""}${s.data.transcript_source ? `<div class="hint">口播与字幕依据：${esc(s.data.transcript_source)}</div>` : s.data.transcript_note ? `<div class="notice">${esc(s.data.transcript_note)}；口播、镜头、节奏相关判断仅供参考。</div>` : ""}<h2>内容拆解</h2>${(s.analysis.sections || []).map((a, i) => `<div class="analysis-section"><span class="num">${String(i + 1).padStart(2, "0")}</span><div><h3>${esc(a.name)}</h3><p>${esc(a.text)}</p></div></div>`).join("")}</section><section class="panel composer"><h2>${icon("spark")} 创作我的版本</h2>${s.url && !s.data.demo && (s.platform==="douyin" || s.data.media_url) ? button("用这条原片复刻视频","rm-reference","secondary small","video",`data-id="${s.id}"`) : ""}<form id="create-form">${goalPicker("create-goal", S.goal)}${feedbackAccountPicker("create",S.feedbackAccount,s.platform,S.goal)}<label class="field"><span>本次创作要求 <small style="display:inline;font-weight:400">可选</small></span><textarea id="requirements" rows="5" placeholder="比如：改成适合独立咖啡店的日常分享，语气轻松，面向刚接触手冲的年轻人…">${esc(S.requirements)}</textarea></label><div class="field"><span>选择项目资料 <small style="display:inline;font-weight:400">可选，不会自动使用</small></span>${S.workspace.assets.length ? S.workspace.assets.map((a) => `<label class="check-row"><input type="checkbox" name="asset" value="${esc(a.id)}" ${S.selectedAssets.includes(a.id) ? "checked" : ""}>${a.kind === "图片" ? `<img class="asset-choice-thumb" src="${esc(safeImage(a.content))}" alt="">` : icon("folder")}${esc(a.name)}</label>`).join("") : '<p class="muted">还没有长期资料，去「项目资料」添加品牌或产品信息。</p>'}</div><div class="inline-photo-upload"><label class="field"><span>上传产品图 / 个人 IP 形象图</span><input type="file" id="creation-photo-file" accept="image/png,image/jpeg,image/webp" multiple></label>${infoTip("图片上传说明", "每张最多 2 MB，一次最多 6 张。上传后保存到当前项目并自动勾选；封面默认带入一张，可重新选择。") }</div><label class="field"><span>本次临时资料 <small style="display:inline;font-weight:400">可选</small></span><textarea id="temporary" rows="3" placeholder="补充本次需要的真实信息，不会自动存入项目">${esc(S.temporary)}</textarea></label><label class="text-btn" style="cursor:pointer">${icon("plus")}上传文本资料<input type="file" id="temporary-file" accept=".txt,.md,.csv,.docx,.pdf" hidden></label>${questionIntake("create", S.observation)}<div class="hint">预计消耗 ${S.boot.rules.create} 积分，失败自动退还</div><button class="btn primary full" type="submit" ${S.busy ? "disabled" : ""}>${S.busy ? '<span class="spinner"></span>' : icon("spark")}生成 6 到 8 条我的版本 ${icon("arrow")}</button></form><div class="actions" style="margin-top:16px">${button(`查看已有稿件 (${S.workspace.creations.filter((c) => c.source_id === s.id).length})`, "source-creations", "secondary small", "edit")}</div></section></div>`;
}
function creations() {
  let items = S.workspace.creations.filter(
    (c) => !S.creationSource || c.source_id === S.creationSource,
  );
  if (S.onlyFavorites) items = items.filter((c) => c.saved);
  const scoped = items;
  if (S.stage && S.stage !== "all")
    items = items.filter(
      (c) =>
        stageOf(c) === S.stage ||
        (S.stage === "published" && stageOf(c) === "firsthour"),
    );
  const overseasView = scoped.length > 0 && scoped.every(c => c.data.overseas);
  return (
    heading(
      overseasView ? "海外创意建议" : "我的创作",
      "",
      `<div class="actions">${button("导入效果", "results-import", "secondary", "folder")}${button("Excel 导出", "export-xlsx", "secondary", "download")}${button("CSV 导出", "export-csv", "secondary", "download")}${button("开始新创作", overseasView ? "overseas" : "discover", "primary", "plus")}</div>`,
    ) +
    (briefOf(S.creationSource)
      ? briefPanel(briefOf(S.creationSource))
      : sourceOf(S.creationSource)
        ? sourcePanel(sourceOf(S.creationSource))
        : "") +
    (overseasView && S.creationSource ? "" : productionBoard(scoped)) +
    `<div class="section-head"><h2>${S.onlyFavorites ? "收藏稿件" : overseasView ? "全部建议" : "全部稿件"} <span>${items.length} 条</span></h2><button class="chip ${S.onlyFavorites ? "active" : ""}" data-action="filter-favorites">${S.onlyFavorites ? "查看全部" : "仅看收藏"}</button>${S.creationSource ? button("查看全部稿件", "all-creations", "secondary small") : ""}</div>${items.length ? creationSelection(items) : empty("从你的业务资料开始", "选一个目标，粘贴或上传产品与服务资料，就能开始创作。", button("开始创作", "discover", "primary", "spark"))}`
  );
}
function creationSelection(items) {
  const domestic = items.filter(c => !c.data.overseas);
  const pick = CreationTools.shortlist(domestic, S.workspace);
  const ranked = pick ? [pick.main, ...pick.alternatives, ...pick.rest] : domestic;
  const numbers = new Map();
  let nextDomestic = 0;
  return `<div class="creation-grid">${items.map(item => {
    if (item.data.overseas) {
      const batch = item.task_id || item.source_id;
      numbers.set(batch, (numbers.get(batch) || 0) + 1);
      return overseasCard(item, numbers.get(batch));
    }
    const c = ranked[nextDomestic++];
    return draftCard(c, c === pick?.main ? pick.reasons : null, pick?.alternatives.includes(c));
  }).join("")}</div>`;
}
const REDTEAM_LABELS = [
  ["hook", "钩子拦截力"],
  ["emotion", "时代情绪"],
  ["meme", "模因二创"],
  ["sharpness", "去 AI 味"],
  ["fit", "载体契合"],
];
function redteamReviewBox(review, open = false) {
  if (!review || !review.scores) return "";
  const pills = REDTEAM_LABELS.filter(([k]) => typeof review.scores[k] === "number")
    .map(([k, label]) => {
      const score = review.scores[k];
      return `<span class="redteam-score${score < 8 ? " low" : ""}">${label} <strong>${score}/10</strong></span>`;
    })
    .join("");
  const issues = Array.isArray(review.fatal_issues) && review.fatal_issues.length
    ? `<ul>${review.fatal_issues.map((item) => `<li>${esc(item)}</li>`).join("")}</ul>`
    : "";
  const note = [review.edited_after ? "此后有新修改，仅供参考。" : "", review.note || ""].filter(Boolean).join(" ");
  return `<details class="transcript-box redteam-box"${open ? " open" : ""}><summary>红队爆款精修 · 2.0 终稿${review.demo ? " · 演示" : ""}</summary><div class="redteam-scores">${pills}</div>${issues}${review.summary ? `<p>${esc(review.summary)}</p>` : ""}${note ? `<p class="hint">${esc(note)}</p>` : ""}</details>`;
}
function draftCard(c, reasons = null, alternative = false) {
  const d = c.data;
  if (d.overseas) return overseasCard(c);
  const source =
    S.workspace.sources.find((s) => s.id === c.source_id) ||
    briefOf(c.source_id);
  const images = S.workspace.images.filter((i) => i.creation_id === c.id);
  const lineList = (label, values) => Array.isArray(values) && values.length
    ? `<section class="draft-output-section"><h4>${label}</h4><ul>${values.map(value => `<li>${esc(value)}</li>`).join("")}</ul></section>` : "";
  const textBlock = (label, value) => typeof value === "string" && value.trim()
    ? `<section class="draft-output-section"><h4>${label}</h4><p>${esc(value)}</p></section>` : "";
  const supplementary = `<div class="draft-output-grid">${textBlock("创意", d.concept || d.angle)}${lineList("画面描述", d.storyboard)}${textBlock("脚本", d.script || d.hook)}${textBlock("中文翻译", d.translation_zh)}${lineList("标题备选", d.titles)}</div>${d.quality?.hints?.length ? `<details class="methodology-hints"><summary>方法论自检 · ${d.quality.hints.length} 条建议</summary><ul>${d.quality.hints.map(h => `<li>${esc(h)}</li>`).join("")}</ul></details>` : ""}${redteamReviewBox(d.redteam_review, false)}`;
  const issues = d.quality?.issues || [];
  const check = issues.length ? `<details class="transcript-box"><summary>发布前需核对 · ${issues.length} 项</summary><ul>${issues.map(s => `<li>${esc(s)}</li>`).join("")}</ul>${button("补充资料重新创作","improve-draft","secondary small","edit",`data-id="${c.id}"`)}</details>` : "";
  const materials = lineList("配图建议", d.image_suggestions) + lineList("拍摄清单", d.shooting_list) + commentLayout(d.comment_layout);
  const role = reasons ? `<span class="direction-badge">${c.ready_at ? "已确认可发布" : "优先核对"}</span> ${infoTip("推荐依据", reasons.join("。"))}` : alternative ? '<span class="direction-badge">备选稿</span>' : "";
  const pack = source?.platform === "xhs" && c.ready_at ? button("图文发布包","publish-pack","secondary small","download",`data-id="${c.id}" data-revision="${c.revision || 0}"`) : "";
  return `<article class="draft ${reasons ? "draft-featured" : ""}"><div class="draft-top"><span>${platformLabel(source?.platform)}${d.demo?" · 演示":""}</span><span>${date(c.created_at)}</span></div>${role}<h3>${esc(d.title)}</h3><section class="draft-output-section"><h4>发布内容 / Tags</h4><div class="draft-body">${esc(d.body)}</div>${d.tags?.length ? `<div class="tags">${d.tags.map(t => "#" + esc(t)).join(" ")}</div>` : ""}</section>${check}${supplementary}${topicBasis(d)}${materials ? `<details class="transcript-box"><summary>拍摄与运营资料</summary>${materials}</details>` : ""}${images.map(coverCard).join("")}<details class="transcript-box"><summary>发布与反馈${c.tracking?.status === "published" ? " · 已发布" : ""}</summary>${pipeline(c,source)}${resultSummary(c)}</details><div class="actions">${button("编辑内容","edit-draft","secondary small","edit",`data-id="${c.id}"`)}${button(issues.length && !c.ready_at ? "复制待核对稿" : "复制内容","copy","secondary small","copy",`data-id="${c.id}"`)}${button(c.saved?"已收藏":"收藏","save-creation","secondary small",c.saved?"check":"star",`data-id="${c.id}"`)}${button("封面","cover","secondary small","image",`data-id="${c.id}"`)}${pack}${button("删除","delete-creation","secondary small","trash",`data-id="${c.id}"`)}</div></article>`;
}
const DIRECTION_TONE = { 测评: "trust", 建立信任: "trust", 钓鱼帖: "hook", 截流: "hook" };
function commentLines(layout) {
  if (!layout) return [];
  const p = layout.pinned || {};
  return [
    ...(layout.atmosphere || []).map((t) => "【气氛】" + t),
    ...(layout.knowledge || []).map((t) => "【知识】" + t),
    p.text ? "【置顶】" + p.text : "",
    p.goal ? "置顶目标：" + p.goal : "",
    p.keep_on_top ? "保持置顶：" + p.keep_on_top : "",
    layout.first_hour ? "发布后一小时：" + layout.first_hour : "",
  ].filter(Boolean);
}
function commentLayout(layout) {
  if (!layout) return "";
  const p = layout.pinned || {};
  const list = (label, items) =>
    items && items.length
      ? `<div class="comment-row"><strong>${label}</strong><ul>${items.map((t) => `<li>${esc(t)}</li>`).join("")}</ul></div>`
      : "";
  return `<section class="comment-layout"><h4>可用的评论回复</h4>${list("引导讨论", layout.atmosphere)}${list("补充说明", layout.knowledge)}${p.text ? `<div class="comment-row"><strong>置顶</strong><ul><li>${esc(p.text)}</li></ul><small>目标：${esc(p.goal || "")}<br>保持置顶：${esc(p.keep_on_top || "")}</small></div>` : ""}${layout.first_hour ? `<div class="comment-row"><strong>发布后一小时</strong><p>${esc(layout.first_hour)}</p></div>` : ""}</section>`;
}
function originalCost() {
  return S.boot.rules.original ?? S.boot.rules.create;
}
const GOAL_LABELS = { reach: "更多人看到", leads: "更多人咨询", sales: "更多人下单" };
function goalPicker(id, value) {
  return `<label class="field"><span>这次最想要什么？</span><select id="${id}">${Object.entries(GOAL_LABELS).map(([v, label]) => `<option value="${v}" ${value === v ? "selected" : ""}>${label}</option>`).join("")}</select></label>`;
}

const QUESTION_SOURCES = {
  merchant_record: "商家转述 / 经验记录", customer_quote: "客户咨询原话",
  field_observation: "服务现场观察", own_comment: "自己内容下的评论",
  market_comment: "同行评论 / 评价", search_record: "搜索记录",
  market_topic: "市场话题 / 热门标题", hypothesis: "待验证的想法",
};
function questionFields(prefix, value = {}) {
  value ||= {};
  return `<label class="field"><span>客户原话或发生的事</span><textarea id="${prefix}-question-text" rows="2" maxlength="2000" placeholder="例如：客户问，套餐之外还会有哪些费用？请去掉姓名和联系方式。">${esc(value.text || "")}</textarea></label><label class="field"><span>这条记录来自哪里？</span><select id="${prefix}-question-source">${Object.entries(QUESTION_SOURCES).map(([key,label])=>`<option value="${key}" ${(value.source || "merchant_record")===key ? "selected" : ""}>${label}</option>`).join("")}</select></label><details><summary>补充场景或出处（可选）</summary><label class="field"><span>谁在什么情况下遇到的</span><input id="${prefix}-question-context" maxlength="300" value="${esc(value.context || "")}" placeholder="例如：第一次拍写真的客户，正在比较套餐"></label><label class="field"><span>原始链接或记录位置</span><input id="${prefix}-question-reference" maxlength="500" value="${esc(value.reference || "")}" placeholder="评论链接、咨询记录位置等"></label><label class="field"><span>发生日期（不知道可留空）</span><input type="date" id="${prefix}-question-occurred_on" value="${esc(value.occurred_on || "")}"></label></details>`;
}
function questionValues(prefix) {
  const value = {};
  for (const key of ["text","source","context","reference","occurred_on"])
    value[key] = $(`#${prefix}-question-${key}`)?.value || (key === "source" ? "merchant_record" : "");
  return value;
}
function questionIntake(prefix, value) {
  return `<details class="transcript-box" ${value?.text ? "open" : ""}><summary>最近客户问过什么？（可选）</summary>${questionFields(prefix,value)}<p class="hint">提交创作时保存到当前项目，以后可自动参考。没有记录也能继续，探索选题会标明待验证。</p><button type="button" class="text-btn" data-action="question-library">查看已有记录与发布追问</button></details>`;
}
function topicBasis(d) {
  const b=d.topic_basis, p=d.topic_plan;
  if (!b || !p) return "";
  const label=b.status==='demo'?'演示选题':b.status==='sourced'?'有来源记录 · 适用性仍需核对':b.status==='clue'?'资料 / 市场线索 · 待验证':'根据资料探索 · 待验证';
  return `<details class="transcript-box topic-basis"><summary>为什么写这条 · ${esc(label)}</summary>${b.review_required?'<p class="notice">稿件已修改，以下是原始选题依据，请重新核对与当前正文是否一致。</p>':''}<p><strong>问题 / 主题：</strong>${esc(p.problem)}</p><p><strong>谁会关心：</strong>${esc(p.relevance)}</p><p><strong>核心答案：</strong>${esc(p.answer)}</p><p><strong>观众收获：</strong>${esc(p.takeaway)}</p><p><strong>切入方式：</strong>${esc(p.approach)}</p>${(b.sources||[]).map(o=>`<blockquote><p>${esc(o.quote)}</p><small>${esc(o.source_label)}${o.context?' · '+esc(o.context):''}${o.occurred_on?' · 发生于 '+esc(o.occurred_on):''}${o.recorded_at?' · 记录于 '+esc(date(o.recorded_at)):''}${o.reference?' · 出处：'+esc(o.reference):''}</small></blockquote>`).join('')}${!b.sources?.length?'<p class="hint">尚无被引用的问题记录，不能据此声称客户普遍有此需求。</p>':''}<p><strong>回答依据：</strong></p>${b.answer_sources?.length?`<ul>${b.answer_sources.map(e=>`<li>${esc(S.workspace.assets.find(a=>a.id===e.asset_id)?.name || (e.asset_id==='temporary'?'本次临时资料':e.asset_id))}：${esc(e.quote)}</li>`).join('')}</ul>`:'<p class="hint">没有可核对的业务文字引用，请补充资料或缩小回答范围。</p>'}<p class="hint">来源证明记录存在，不证明用户动机、普遍性或答案成立。</p></details>`;
}
async function questionLibrary(offset = 0) {
  const key=workspaceKey();
  const result=await api(`/api/questions?project_id=${encodeURIComponent(S.project)}&offset=${offset}`);
  if(key!==workspaceKey()) return;
  S.questionLibrary={...result,key,offset};
  modal("客户问题与发布追问", `<p class="subtext">相关记录会在创作时自动参考。这里保留原话和来源，不把记录条数当作人数或需求频率。来源、场景和因果解释请分别核对。</p><div class="question-records">${result.items.map(o=>`<section class="panel"><p>${esc(o.text)}</p><small>${esc(o.source_label)} · ${esc(date(o.recorded_at))}${o.context?' · '+esc(o.context):''}${o.reference?' · '+esc(o.reference):''}</small><div class="actions">${button('修改','question-edit','secondary small','edit',`data-id="${o.id}"`)}${button('删除','question-delete','secondary small','trash',`data-id="${o.id}"`)}</div></section>`).join('') || '<p class="hint">还没有保存的问题。可以先记录一句客户原话，也可以直接根据业务资料创作。</p>'}</div><div class="actions">${button('记录一个问题','question-new','secondary small','plus')}${offset?button('上一页','question-page','secondary small','back',`data-offset="${Math.max(0,offset-20)}"`):''}${result.more?button('下一页','question-page','secondary small','arrow',`data-offset="${offset+20}"`):''}</div>${offset===0?`<h3>发布后的追问</h3><p class="hint">仅使用已发布正式稿件的当前备注；修改或清空效果备注后自动更新。跨目标保留问题线索，效果比较仍限同平台同目标。</p>${result.feedback.map(o=>`<section class="panel"><p>${esc(o.text)}</p><small>来自「${esc(o.context)}」· 手动记录，未经平台验证</small><button class="text-btn" data-action="question-feedback" data-id="${o.creation_id}">修改这条效果记录</button></section>`).join('') || '<p class="hint">发布后，在稿件的「记录效果」里填一句客户追问即可回流。</p>'}`:''}`, true);
}
function editQuestion(value = {}) {
  S.questionEdit={id:value.id || null,key:workspaceKey()};
  modal(value.id?'修改问题记录':'记录一个问题',`<form id="question-form">${questionFields('question-edit',value)}<p class="hint">保存到当前项目。事实观察与原因推测请分开写；不填写客户身份和联系方式。</p><button class="btn primary" type="submit">保存记录</button></form>`);
}

function originalForm() {
  const o = S.original;
  const assets = S.workspace.assets.filter((a) => a.kind !== "账号");
  return `<form id="original-form" class="original-form">
    <div class="original-grid">${goalPicker("original-goal", o.goal)}
    <label class="field"><span>发布平台</span><select id="original-platform">${[["xhs", "小红书图文"], ["douyin", "抖音脚本"]].map(([v, l]) => `<option value="${v}" ${o.platform === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
    <label class="field original-topic"><span>创作主题</span><input id="original-topic" maxlength="200" value="${esc(o.topic)}" placeholder="例如：店里的冷萃挂耳咖啡" autocomplete="off" required></label></div>
    <label class="field"><span>业务资料（粘贴或勾选已有资料）</span><textarea id="original-temporary" rows="4" maxlength="100000" placeholder="直接粘贴产品介绍、客户常问的问题或服务说明。比如：卖给谁、能解决什么、有什么真实特点、怎么咨询或购买。">${esc(o.temporary)}</textarea></label>
    ${infoTip("资料使用说明", "粘贴或勾选至少一份业务资料。输入在当前标签页保留 24 小时，退出账号后清除。上传图片每张最多 2 MB，一次最多 6 张，保存到项目并自动勾选。") }<div class="actions"><label class="text-btn upload-label">${icon("plus")}上传业务文档<input type="file" id="original-file" accept=".txt,.md,.csv,.docx,.pdf" hidden></label><label class="text-btn upload-label">${icon("image")}添加产品 / 人物照片<input type="file" id="original-photo-file" accept="image/png,image/jpeg,image/webp" multiple hidden></label></div>
    ${assets.length ? `<details class="transcript-box" ${o.assets.length || !o.temporary.trim() ? "open" : ""}><summary>使用已保存的资料（共 ${assets.length} 份，已选 ${o.assets.length} 份）</summary><div class="original-assets">${assets.map((a) => `<label class="check-row"><input type="checkbox" name="original-asset" value="${esc(a.id)}" ${o.assets.includes(a.id) ? "checked" : ""}>${a.kind === "图片" ? `<img class="asset-choice-thumb" src="${esc(safeImage(a.content))}" alt="">` : icon("folder")}${esc(a.name)}</label>`).join("")}</div></details>` : ""}
    ${feedbackAccountPicker("original",o.feedback_account_id,o.platform,o.goal)}${questionIntake("original", o.observation)}
    <details class="transcript-box"><summary>还有想补充的？（可选）</summary><label class="field"><span>语气或特别要求</span><textarea id="original-requirements" rows="2" placeholder="比如：面向第一次买挂耳的上班族，语气轻松">${esc(o.requirements)}</textarea></label><label class="field"><span>参考内容的搜索词</span><input id="original-keyword" maxlength="60" value="${esc(o.keyword)}" placeholder="不用填，系统会根据主题查找"></label></details>
    <div class="entry-bottom"><span class="platform-marks">${S.boot.mode === "demo" ? "当前为演示模式，生成的是体验模板" : "生成标题、正文、配图建议和评论回复"}</span><span>预计 ${originalCost()} 积分 · 失败自动退还</span></div>
    <button type="submit" class="btn primary" ${S.busy || S.imageUploading ? "disabled" : ""}>${S.busy ? '<span class="spinner"></span>' : icon("spark")}${S.busy ? "正在准备内容" : "生成 6 到 8 条文案"} ${icon("arrow")}</button>
  </form>`;
}

function editorValues() {
  const result = {};
  $$("#draft-editor [data-edit-field]").forEach(el => {
    const key = el.dataset.editField;
    if (key === "tags") result.tags = el.value.split(/[\s#,，]+/).filter(Boolean);
    else if (key.startsWith("comment-")) (result.comments ||= {})[key.slice(8)] = el.value;
    else result[key] = el.value;
  });
  return result;
}
function editorFactChecks(quality) {
  const checks = quality?.claim_checks || [];
  if (!checks.length) return "";
  const pending = checks.filter(check => check.status === "review");
  const matched = checks.filter(check => check.status === "matched");
  const list = items => `<ul>${items.map(check => {
    const source = check.source;
    const name = source?.asset_id === "temporary" ? "临时资料" : S.workspace.assets.find(asset => asset.id === source?.asset_id)?.name || "所选资料";
    const quote = source?.quote ? `<div><strong>${esc(name)}</strong> · ${esc(source.quote)}</div>` : "";
    const reason = check.reason ? `<div>${esc(check.reason)}</div>` : "";
    return `<li><strong>${esc(check.sentence || check.value)}</strong>${reason}${quote}</li>`;
  }).join("")}</ul>`;
  const other = pending.length && matched.length ? `<details><summary>另有 ${matched.length} 项有出处</summary>${list(matched)}</details>` : "";
  const label = pending.length ? `${pending.length} 项待核对` : `${matched.length} 项有出处`;
  return `<details id="editor-facts" class="transcript-box" ${pending.length ? "open" : ""}><summary>事实核对 · ${label}</summary>${list(pending.length ? pending : matched)}${other}</details>`;
}
function editorPreview(values, imageURL = "") {
  return `<div class="post-preview">${imageURL ? `<img src="${esc(safeImage(imageURL))}" alt="已保存封面，文字修改后请核对图片">` : `<div class="preview-placeholder">${icon("image")}<span>正文准备好后，可用产品照片制作封面</span></div>`}<div class="post-preview-copy"><h3>${esc(values.title)}</h3><p>${esc(values.body)}</p><div class="tags">${(values.tags || []).map(t => "#" + esc(t)).join(" ")}</div></div></div>`;
}
function updateEditorPreview() {
  const session = S.editSession;
  if (!session || session.key !== workspaceKey() || !$("#draft-editor")) return;
  const values = editorValues();
  session.dirty = CreationTools.fingerprint(values) !== session.baseline;
  $("#editor-feedback").innerHTML = "";
  const facts = $("#editor-facts");
  if (facts) facts.hidden = session.dirty;
  $("#draft-live-preview").innerHTML = editorPreview(values, session.imageURL);
  $("#editor-length").textContent = `标题 ${[...values.title].length} 字 · 正文 ${[...values.body].length} 字`;
  const saved = session.readonly || !session.dirty || editStore.save(session.storageKey, session.revision, values);
  if (!session.dirty) editStore.remove(session.storageKey);
  $("#editor-save-status").textContent = session.readonly ? "已发布或已记录效果，原文只读" : session.dirty ? (saved ? "修改暂存在当前标签页，保存后同步到项目" : "浏览器无法暂存，请及时保存修改") : "当前显示已保存内容";
  $$("[data-action=restore-draft]").forEach(el => { el.disabled = session.readonly || session.dirty; });
}
async function openDraftEditor(id) {
  const contextKey=workspaceKey(),request=workspaceRequestSequence;
  const c = await ensureCreationContext(id,true,true);
  if(contextKey!==workspaceKey() || request!==workspaceRequestSequence)return;
  if (!c) throw new Error("稿件不存在，请刷新后再试");
  const key = workspaceKey();
  const storageKey = `${key}:${id}`;
  const readonly = c.tracking?.status === "published" || !!c.results?.recorded_at;
  const local = readonly ? null : editStore.read(storageKey);
  const values = local?.changes || CreationTools.editable(c.data);
  const image = S.workspace.images.filter(i => i.creation_id === id).sort((a,b) => b.created_at.localeCompare(a.created_at))[0];
  const input = (key, label, rows, max) => `<label class="field"><span>${label}</span><${rows ? "textarea" : "input"} id="edit-${key}" data-edit-field="${key}" maxlength="${max}" ${rows ? `rows="${rows}"` : `value="${esc(values[key] || "")}"`} ${["title", "body"].includes(key) ? "required" : ""}>${rows ? esc(values[key] || "") + "</textarea>" : ""}</label>`;
  const comments = values.comments;
  const source = [...(S.workspace.sources || []), ...(S.workspace.briefs || [])].find(s => s.id === c.source_id);
  const rewritable = !readonly && source && ["xhs", "douyin"].includes(source.platform);
  modal("编辑与发布准备", `${local ? `<div class="notice">已找回本标签页未保存的修改。${local.revision !== (c.revision || 0) ? "服务器已有更新；请先复制备份，再打开最新稿。" : ""}</div>` : ""}${readonly ? '<div class="notice">已发布或已记录效果的稿件保留原文，可复制与查看历史。</div>' : ""}<div class="draft-editor-layout"><form id="draft-editor"><div id="editor-feedback"></div><fieldset ${readonly ? "disabled" : ""}>${input("title", "标题", 0, 300)}${input("body", "正文", 12, 30000)}${editorFactChecks(c.data.quality)}${redteamReviewBox(c.data.redteam_review, true)}<label class="field"><span>话题（用空格分隔）</span><input id="edit-tags" data-edit-field="tags" maxlength="1220" value="${esc((values.tags || []).join(" "))}"></label><details class="editor-extra"><summary>更多编辑选项</summary>${input("cover_text", "封面文字", 2, 300)}${input("hook", "开头 / 口播钩子", 3, 2000)}${input("cta", "正文中的下一步行动", 2, 2000)}${comments ? Object.entries({atmosphere:"互动提问",knowledge:"补充说明",pinned:"置顶评论"}).map(([k,label])=>`<label class="field"><span>${label}</span><textarea id="edit-comment-${k}" data-edit-field="comment-${k}" rows="3" maxlength="4000">${esc(comments[k])}</textarea></label>`).join("") : ""}<label class="field"><span>本次手动编辑用时（分钟，可选）</span><input id="edit-minutes" type="number" min="0" max="1440" step="any"></label></details></fieldset>${rewritable ? `<details class="editor-rewrite"><summary>AI 重写与红队精修 · ${S.boot.rules.rewrite ?? 3} 积分/次</summary><label class="field"><span>修改指令或精修侧重</span><textarea id="rewrite-instruction" rows="2" maxlength="500" placeholder="按指令重写必填；红队爆款精修可留空，或写如：开头更锋利、强化对比场景"></textarea></label><div class="actions">${button("红队爆款精修（2.0）", "redteam-draft", "primary small", "spark")}${button("按指令重写", "rewrite-draft", "secondary small", "edit")}${infoTip("红队爆款精修说明", "按五维 10 分制审稿，任意项低于 8 分整段推翻重构为 2.0 终稿并列出改掉的致命问题。消耗与单条重写相同积分，不引入资料之外的新事实，可随时恢复旧版。")}</div></details>` : ""}<p class="hint" id="editor-save-status" aria-live="polite"></p><div class="editor-actions">${!readonly ? '<button class="btn primary" type="submit">保存修改</button>' : ""}<button class="btn secondary" type="button" data-action="copy-editor">复制当前正文</button><button class="text-btn" type="button" data-action="download-editor">下载正文 TXT</button></div><button class="text-btn editor-reload" type="button" data-action="latest-draft" ${local ? "" : "hidden"}>放弃本地修改，打开最新稿</button></form><aside class="draft-preview"><div class="preview-label"><span>正文预览</span><small id="editor-length"></small></div><div id="draft-live-preview"></div><p class="hint">预览用于检查内容与阅读顺序，实际排版以发布平台为准。${image ? "已保存封面不会随改稿自动更新。" : ""}</p>${image ? coverCard(image) : button("制作封面", "editor-cover", "secondary small", "image")}<details class="editor-history"><summary>已保存的历史版本</summary><p class="hint">恢复会新增一个版本。请先保存当前修改。</p><div id="editor-history-list">正在读取…</div></details></aside></div>`, true);
  $(".dialog").classList.add("draft-editor-dialog");
  const session = {id, key, project: S.project, storageKey, revision: local?.revision ?? c.revision ?? 0, readonly, imageURL: image?.data.url || "", savedFeedback: "", baseline: CreationTools.fingerprint(CreationTools.editable(c.data)), dirty: false};
  S.editSession = session;
  updateEditorPreview();
  try {
    const history = await api(`/api/creations/${id}/revisions?project_id=${session.project}`);
    if (S.editSession !== session || key !== workspaceKey()) return;
    $("#editor-history-list").innerHTML = history.map(v => `<details class="revision-item"><summary>版本 ${v.revision} · ${esc(v.reason)} · ${date(v.created_at)}</summary><h4>${esc(v.data.title)}</h4><p>${esc(v.data.body)}</p>${!readonly && v.revision !== session.revision ? `<button class="btn secondary small" type="button" data-action="restore-draft" data-revision="${v.revision}" ${session.dirty ? "disabled" : ""}>恢复此版本</button>` : ""}</details>`).join("");
  } catch (error) {
    if (S.editSession === session) $("#editor-history-list").textContent = error.message;
  }
}
async function saveDraftEdit(restoreRevision) {
  const session = S.editSession;
  if (!session || session.key !== workspaceKey() || session.saving) return;
  if (restoreRevision !== undefined && session.dirty) throw new Error("请先保存当前修改，再恢复历史版本");
  const form = $("#draft-editor");
  const changes = editorValues();
  const minutes = $("#edit-minutes")?.value;
  session.saving = true;
  form.querySelector("fieldset").disabled = true;
  $$(".draft-editor-dialog button").forEach(el => { el.disabled = true; });
  try {
    const result = await post(`/api/creations/${session.id}/${restoreRevision === undefined ? "edit" : "restore"}`, {project_id: session.project, revision: session.revision, ...(restoreRevision === undefined ? {changes, ...(minutes ? {edit_minutes:Number(minutes)} : {})} : {restore_revision: restoreRevision})});
    const cached = editStore.read(session.storageKey);
    if (!cached || (cached.revision === session.revision && CreationTools.fingerprint(cached.changes) === CreationTools.fingerprint(changes))) editStore.remove(session.storageKey);
    if (session.key !== workspaceKey()) return;
    const c = S.workspace.creations.find(x => x.id === session.id);
    if (c) { if (c.revision !== result.revision) c.ready_at = null; c.data = result.data; c.revision = result.revision; }
    render();
    if (S.editSession === session) await openDraftEditor(session.id);
    toast(restoreRevision === undefined ? "修改已保存，可继续复制或制作封面" : "历史版本已恢复，原有版本仍保留");
  } catch (error) {
    if (S.editSession === session) {
      showFormError(form, error.message);
      form.querySelector(".editor-reload").hidden = false;
    }
  } finally {
    session.saving = false;
    if (S.editSession === session) {
      form.querySelector("fieldset").disabled = session.readonly;
      $$(".draft-editor-dialog button").forEach(el => { el.disabled = false; });
      updateEditorPreview();
    }
  }
}

function resultSummary(c) {
  const r = c.results || {};
  const metrics = [["views", "浏览"], ["leads", "有效咨询"], ["orders", "订单"]];
  return `<div class="result-summary"><span>${metrics.map(([key, label]) => `${label} ${r[key] ?? "—"}`).join(" · ")}${Object.keys(r.windows || {}).length ? ` · 已填 ${Object.keys(r.windows).map(k => RESULT_WINDOWS[k]).join("、")}` : ""}</span><button class="text-btn" data-action="record-results" data-id="${c.id}">记录效果</button></div>`;
}

const TRAFFIC_LABELS = {unknown:"未区分流量", organic:"自然流量", paid:"含付费流量"};
function feedbackAccountPicker(prefix, selected, platform, goal) {
  const items = accounts();
  if (!items.length) return "";
  return `<label class="field"><span>参考哪个账号的发布效果</span><select id="${prefix}-feedback-account"><option value="">本项目全部账号</option>${items.map(a => `<option value="${esc(a.id)}" ${a.id === selected ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select><small id="${prefix}-feedback-count">${feedbackCount(selected,platform,goal)}</small></label>`;
}
function feedbackCount(selected, platform, goal) {
  if (!selected) return "";
  const counts = {};
  for (const g of S.workspace.feedback_accounts?.groups || []) {
    if (g.account_id === selected && (g.platform === platform || (platform === "overseas" && ["tiktok","instagram","youtube"].includes(g.platform))) && g.goal === goal)
      counts[g.traffic_type] = (counts[g.traffic_type] || 0) + g.posts;
  }
  const labels = Object.entries(counts).map(([traffic,n]) => `${TRAFFIC_LABELS[traffic]} ${n} 篇`);
  return labels.length ? "有目标指标的稿件 · " + labels.join("，") : "该账号暂无相同平台和目标的效果记录";
}
function resultImportModal() {
  const items = accounts();
  if (!items.length) {
    modal("导入发布效果", '<p>先在项目资料添加一个发布账号，再在稿件的发布信息中绑定作品 ID。</p>');
    return;
  }
  modal("导入发布效果", `<form id="results-import-form"><div class="original-grid"><label class="field"><span>发布账号</span><select id="import-account">${items.map(a => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join("")}</select></label><label class="field"><span>平台</span><select id="import-platform">${Object.entries({xhs:"小红书",douyin:"抖音",tiktok:"TikTok",instagram:"Instagram",youtube:"YouTube"}).map(([key,label])=>`<option value="${key}">${label}</option>`).join("")}</select></label></div><button type="button" class="text-btn" data-action="results-template">下载该账号的 CSV 模板</button><label class="field"><span>效果文件（UTF-8 CSV）</span><input id="import-file" type="file" accept=".csv,text/csv" required></label><div id="import-preview" aria-live="polite"></div><button class="btn primary" id="import-submit" type="submit">预览导入</button></form>`, true);
}
function resetImport(form) {
  delete form.importPlan;
  delete form.previewRequest;
  $("#import-preview").innerHTML = "";
  $("#import-submit").textContent = "预览导入";
  $("#import-submit").disabled = false;
}
async function submitResultImport(form) {
  const key = workspaceKey(), file = $("#import-file").files[0];
  if (!file || file.size > 512 * 1024) throw new Error("请选择不超过 512 KB 的 UTF-8 CSV 文件");
  const request = {};
  form.previewRequest = request;
  const current = () => form.isConnected && workspaceKey() === key && form.previewRequest === request;
  const submit = $("#import-submit");
  submit.disabled = true;
  try {
    if (form.importPlan) {
      await post("/api/results/import", form.importPlan);
      if (!current()) return;
      close();
      await refresh();
      if (key === workspaceKey()) { render(); toast("效果记录已导入"); }
      return;
    }
    const data = body({account_id:$("#import-account").value,platform:$("#import-platform").value});
    data.csv = new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer());
    if (!current()) return;
    const plan = await post("/api/results/preview", data);
    if (!current()) return;
    const updates = plan.rows.filter(row=>row.state==="update").length;
    $("#import-preview").innerHTML = `<ul>${plan.rows.map(row => {
      const changes = Object.entries(row.changes || {}).map(([k,v])=>`${RESULT_FIELDS[k]} ${v.old ?? "未填"} → ${v.new}`).join("，");
      return `<li><strong>第 ${row.line} 行 · ${esc(row.title || row.post_id)} · ${esc(RESULT_WINDOWS[row.window] || "未知观察期")}</strong><div>${esc(row.message || changes || "数值相同")}</div></li>`;
    }).join("")}</ul>`;
    if (plan.valid && updates) {
      form.importPlan = {...data, token:plan.token};
      submit.textContent = `确认导入 ${updates} 条记录`;
    } else {
      submit.textContent = plan.valid ? "数据已一致" : "请修正文件后重新选择";
      submit.disabled = true;
      return;
    }
  } catch (error) {
    if (current()) resetImport(form);
    throw error;
  }
  if (current()) submit.disabled = false;
}

function accounts() {
  return S.workspace.feedback_accounts?.accounts || S.workspace.assets.filter((a) => a.kind === "账号");
}
function firstHourLeft(t) {
  if (t.status !== "published" || !t.published_at) return null;
  return 60 - Math.floor((Date.now() - new Date(t.published_at).getTime()) / 60000);
}
function checklistDone(t) {
  const k = t.checklist || {};
  return k.pinned && k.knowledge && k.atmosphere;
}
function stageOf(c) {
  const t = c.tracking || {};
  if (t.status !== "published") return "draft";
  const left = firstHourLeft(t);
  if (c.data.comment_layout && left !== null && left > 0 && !checklistDone(t))
    return "firsthour";
  return "published";
}
function sameDay(value) {
  const d = new Date(value);
  const now = new Date();
  return d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
}
function directionMix(items) {
  // PRD 9.5 方向配比：优先用服务端全项目统计；旧响应回退到已加载稿件。
  const stats = S.workspace?.stats;
  const sourcePlatform = new Map([...(S.workspace?.sources || []), ...(S.workspace?.briefs || [])].map((s) => [s.id, s.platform]));
  const dirs = stats?.directions && Object.keys(stats.directions).length
    ? stats.directions
    : items.reduce((acc, c) => {
        const platform = sourcePlatform.get(c.source_id);
        const direction = String(c.data.direction || "").trim();
        if (platform && direction) {
          acc[platform] = acc[platform] || {};
          acc[platform][direction] = (acc[platform][direction] || 0) + 1;
        }
        return acc;
      }, {});
  const lines = Object.entries(dirs).map(([platform, mix]) =>
    `<span>${esc(platformLabel(platform) + " " + Object.entries(mix).map(([d, n]) => `${d} ${n}`).join(" · "))}</span>`);
  if (!lines.length) return { html: '<span class="hint">生成稿件后，这里按平台显示内容方向配比。</span>', warn: false };
  const warn = Object.values(dirs).some((mix) => {
    const counts = Object.values(mix);
    return counts.reduce((a, b) => a + b, 0) >= 6 && counts.length === 1;
  });
  return { html: lines.join(""), warn };
}
const RESULT_WINDOWS = {lifetime: "截至目前", "24h": "24 小时", "7d": "7 天", "30d": "30 天"};
const WINDOW_HOURS = {"24h":24, "7d":168, "30d":720};
const RESULT_FIELDS = {views:"浏览次数", leads:"有效咨询人数", orders:"订单数", spend:"推广花费（元）"};

function deliveryStats(d) {
  if (!d) return "";
  const seconds = d.first_ready_seconds;
  const duration = seconds == null ? "—" : seconds < 60 ? Math.round(seconds) + " 秒" : seconds < 3600 ? Math.round(seconds / 60) + " 分钟" : (seconds / 3600).toFixed(1) + " 小时";
  const rate = d.formal ? Math.round(d.published / d.formal * 100) + "%" : "—";
  return `<div><p>正式稿发布率</p><strong>${rate}<small> · ${d.published} / ${d.formal} 篇</small></strong></div><div><div class="board-stat-label">首篇确认耗时中位数 ${infoTip("耗时口径","从提交生成到本批首次人工确认可发布。只统计有确认记录的正式批次。")}</div><strong>${duration}<small> · ${d.confirmed_batches} 批</small></strong></div>`;
}
function cohortOverview(c) {
  if (!c) return "";
  const ratio = (hits, count) => count ? `${Math.round(100 * hits / count)}%（${hits}/${count}）` : "—（0/0）";
  const m = c.model;
  const usd = micro => micro == null ? "—" : "$" + (micro / 1000000).toFixed(4);
  const summary = [
    ["至少确认一篇的批次", ratio(c.confirmed_batches, c.batches)],
    ["至少发布一篇的批次", ratio(c.published_batches, c.batches)],
    ["7 天目标指标回填率", ratio(c.seven_day_filled, c.seven_day_posts)],
  ];
  const usage = [
    ["提交到首篇确认的中位数", c.first_confirm_minutes == null ? "—" : c.first_confirm_minutes.toFixed(1) + " 分钟"],
    ["手动改稿用时中位数", (c.median_edit_minutes == null ? "—" : c.median_edit_minutes + " 分钟") + `（已填 ${c.timed_revisions}/${c.manual_revisions} 次）`],
    ["模型请求 / 其中重试", `${m.calls} / ${m.retries} 次`],
    ["已报告输入 / 输出 token", `${m.input_tokens} / ${m.output_tokens}`],
    ["用量记录覆盖", `${m.usage_calls}/${m.calls} 次 · ${m.metered_tasks}/${m.tasks} 个任务已启用计量`],
    ["每篇已确认稿的估算模型费", `${usd(m.per_confirmed_microusd)}（确认 ${c.confirmed_drafts} 篇）`],
  ];
  const cells = rows => rows.map(([label, value]) => `<div><p>${label}</p><strong>${esc(String(value))}</strong></div>`).join("");
  return `<div class="section-head"><h3>满 7 天的正式批次</h3>${infoTip("统计口径","批次按提交时间计算，含失败或已删稿的批次。回填率按发布时间计算，只有对应目标的 7 天记录才计入。")}</div><div class="board-stats">${cells(summary)}</div><details><summary>改稿用时与模型费用</summary><div class="board-stats">${cells(usage)}</div>${infoTip("费用口径","生成、重试和定向改稿按原批次归属。费用按调用时配置的费率和返回用量估算；用量不全时单篇费用显示 —。用时为手动保存时选填。")}</details>${c.unknown_batches ? `<small>另有 ${c.unknown_batches} 个早期批次缺少运行模式记录。</small>` : ""}`;
}
function goalWindowTable(rows, byAccount = false) {
  if (!rows?.length) return "";
  const metrics = {reach:"浏览",leads:"咨询",sales:"订单"};
  const rate = row => row.goal === "reach" ? `${(row.total / row.posts).toFixed(1)} 浏览/篇` :
    row.paired_views ? `${(row.paired_actions * 1000 / row.paired_views).toFixed(1)} ${metrics[row.goal]}/千次浏览（${row.paired_posts} 篇）` : "—";
  const account = row => row.account_name || (row.account_id ? "历史账号 " + row.account_id.slice(-6) : "未绑定账号");
  return `<div class="section-head"><h3>同观察期效果</h3>${infoTip("比较口径","有相同发布账号、流量类型、平台、目标和观察期的稿件才一起比较。每千次浏览只使用同时填了目标数和正浏览量的稿件。")}</div><div class="table-wrap"><table><thead><tr>${byAccount ? "<th>账号 / 流量</th>" : ""}<th>平台 / 目标</th><th>发布后</th><th>已填篇数</th><th>目标合计</th><th>平均表现</th></tr></thead><tbody>${rows.map(r => `<tr>${byAccount ? `<td>${esc(account(r))} · ${esc(TRAFFIC_LABELS[r.traffic_type] || TRAFFIC_LABELS.unknown)}</td>` : ""}<td>${esc(platformLabel(r.platform))} · ${esc(GOAL_LABELS[r.goal])}</td><td>${RESULT_WINDOWS[r.window]}</td><td>${r.posts}</td><td>${r.total} ${metrics[r.goal]}</td><td>${rate(r)}</td></tr>`).join("")}</tbody></table></div>`;
}
function productionBoard(items) {
  const stats = S.workspace?.stats || {};
  if (!items.length && !stats.cohort?.batches && !stats.cohort?.unknown_batches) return "";
  const count = (st) => items.filter((c) => stageOf(c) === st).length;
  const published = stats.published != null ? stats.published : items.length - count("draft");
  const real = items.filter(c => !c.data.demo && c.tracking?.status === "published");
  const loadedRecorded = real.filter((c) => ["views", "leads", "orders"].some((key) => c.results?.[key] != null));
  const recorded = stats.results ? stats.results.recorded : loadedRecorded.length;
  const total = (key) => {
    if (stats.metric_counts) return stats.metric_counts[key] ? stats.results[key] : "—";
    if (stats.results?.[key] > 0) return stats.results[key];
    const known = loadedRecorded.filter((c) => c.results?.[key] != null);
    return known.length ? known.reduce((n, c) => n + c.results[key], 0) : "—";
  };
  const today = stats.today != null ? stats.today : items.filter((c) => sameDay(c.created_at)).length;
  const mix = directionMix(items);
  const accs = accounts();
  const chips = [
    ["all", "全部", items.length],
    ["draft", "待发布", count("draft")],
    ["published", "已发布", items.length - count("draft")],
    ["firsthour", "第一小时进行中", count("firsthour")],
  ];
  const stage = S.stage || "all";
  return `<section class="panel board"><details class="board-overview"><summary>发布与效果 · 已发布 ${published} 条 · ${recorded} 条已记录效果</summary><div class="board-stats"><div><p>今日产出</p><strong>${today}<small> 篇 · 节奏参考 6–8 篇/天</small></strong></div><div><p>已发布内容</p><strong>${published}<small> / ${stats.total != null ? stats.total : items.length}</small></strong></div><div><p>浏览次数</p><strong>${total("views")}</strong></div><div><p>有效咨询</p><strong>${total("leads")}</strong></div><div><p>订单数</p><strong>${total("orders")}</strong></div>${deliveryStats(stats.delivery)}<div><p>方向配比${mix.warn ? " · 提醒：不要整批只做一种岗位" : ""}</p><div class="mix">${mix.html}</div></div></div>${cohortOverview(stats.cohort)}${goalWindowTable(stats.account_goal_windows || stats.goal_windows, Boolean(stats.account_goal_windows))}${infoTip("看板口径","全项目统计，不受列表分页影响。浏览、咨询和订单取已发布正式稿的手动累计值，未填写显示 —。")}${accs.length ? `<div class="board-accounts"><span>账号矩阵</span>${accs.map((a) => { const mine = items.filter((c) => c.tracking?.account_id === a.id); return `<span class="acc">${esc(a.name)}<small>已发 ${stats.account_published?.[a.id] ?? mine.filter(c => c.tracking.status === "published").length}</small></span>`; }).join("")}</div>` : ""}</details><div class="stage-chips">${chips.map(([id, label, n]) => `<button class="chip ${stage === id ? "active" : ""}" data-action="stage" data-stage="${id}">${label} ${n}</button>`).join("")}</div></section>`;
}
function pipeline(c, source) {
  const t = c.tracking || { status: "draft" };
  const acc = accounts().find((a) => a.id === t.account_id);
  const confirm = button(c.readiness_stale ? "重新确认当前资料" : "确认可发布", "confirm-ready", "secondary small", "check", `data-id="${c.id}"`);
  if (t.status !== "published")
    return `<div class="pipeline"><div class="pipeline-head"><span class="stage-pill">${c.ready_at ? "已确认可发布" : "待发布"}</span>${c.ready_at ? "" : confirm}<button class="text-btn" data-action="publish" data-id="${c.id}">${icon("check")} 已在平台发布</button></div></div>`;
  const left = firstHourLeft(t);
  const k = t.checklist || {};
  const items = [
    ["pinned", "重要说明已置顶"],
    ["knowledge", "常见问题已回复"],
    ["atmosphere", "互动提问已回复"],
  ];
  return `<div class="pipeline"><div class="pipeline-head"><span class="stage-pill live">已发布${acc ? " · " + esc(acc.name) : ""} · ${date(t.published_at)}</span><span class="pipeline-actions">${c.readiness_stale ? confirm : ""}<button type="button" class="text-btn" data-action="publish" data-id="${esc(c.id)}">发布信息</button><button class="text-btn muted-btn" data-action="unpublish" data-id="${c.id}">撤回</button></span></div>${c.data.comment_layout ? `<div class="first-hour"><p><strong>第一小时评论</strong> ${left > 0 ? `还剩 ${left} 分钟` : "已过第一小时"}${checklistDone(t) ? " · 已完成" : ""}</p>${items.map(([key, label]) => `<label class="check-row"><input type="checkbox" data-action="check-item" data-id="${c.id}" data-key="${key}" ${k[key] ? "checked" : ""}>${label}</label>`).join("")}</div>` : ""}</div>`;
}
async function track(id, data) {
  const key = workspaceKey();
  const r = await post("/api/tracking/" + id, body(data));
  if (key !== workspaceKey()) return r;
  await refresh();
  if (key === workspaceKey()) render();
  return r;
}
function briefOf(id) {
  return (S.workspace.briefs || []).find((b) => b.id === id);
}
function sourceOf(id) {
  return id ? S.workspace.sources.find((s) => s.id === id) : null;
}
function sourcePanel(s) {
  return `<section class="panel brief-panel"><div class="brief-head"><div><p class="eyebrow">再创作 · ${s.platform === "douyin" ? "抖音" : "小红书"}</p><h2>${esc(s.data.title || "参考内容")}</h2></div><div class="actions">${button("再来一批", "create-again", "primary small", "spark", `data-id="${s.id}"`)}${button("回到拆解", "open-source", "secondary small", "back", `data-id="${s.id}"`)}</div></div><p class="muted">再来一批沿用上次的目标、资料与尚未过期的临时资料；想换资料或要求，回到拆解页填写。预计消耗 ${S.boot.rules.create} 积分，失败自动退还。</p></section>`;
}
function briefPanel(b) {
  if (["overseas","tiktok","instagram","youtube"].includes(b.platform))
    return `<section class="panel brief-panel"><div class="brief-head"><div><p class="eyebrow">海外创作 · ${platformLabel(b.platform)}</p><h2>${esc(b.data.topic)}</h2><p class="muted">${esc(b.data.market)} · ${b.data.duration} 秒</p></div>${button("再来三个创意","overseas-again","primary small","spark",`data-id="${b.id}"`)}</div><p class="hint">沿用目标、参考与尚未过期的资料，追加新方案。预计 ${originalCost()} 积分。</p></section>`;
  const bm = b.data.benchmark || {};
  const examples = (bm.examples || [])
    .map((e) => `<li>${esc(e.title || "（无标题）")}<small>${fmt(e.likes)} 赞 · ${fmt(e.saves)} 收藏</small></li>`)
    .join("");
  return `<section class="panel brief-panel"><div class="brief-head"><div><p class="eyebrow">自主创作 · ${b.platform === "douyin" ? "抖音" : "小红书"}</p><h2>${esc(b.data.topic)}</h2></div>${button("再来一批", "original-again", "primary small", "spark", `data-id="${b.id}"`)}</div><p class="muted">使用了本次提供的业务资料（其中 ${(b.data.assets || []).length} 份来自已保存资料）${b.data.requirements ? " · 有本次要求" : ""}。再来一批沿用目标、资料及尚未过期的临时资料。资料已过期时，请重新补充。</p>${bm.note ? `<div class="notice">${esc(bm.note)}</div>` : ""}${examples ? `<details class="brief-bench"><summary>赛道参考：「${esc(bm.keyword || "")}」候选 ${bm.pool} 条，互动中位数 ${bm.baseline != null ? fmt(Math.round(bm.baseline)) : "—"}；只用来看写法</summary><ul>${examples}</ul></details>` : ""}</section>`;
}
function intakeKey(id) {
  return `${workspaceKey()}:${id}`;
}
function finishIntake(decision) {
  const resolve = S.intakeResolve;
  S.intakeResolve = null;
  S.intakeAsk = null;
  close();
  resolve?.(decision);
}
function intakeDecision(ask) {
  // 单问题追问：一次只问一个；同账号+项目跳过过的问题不再重复打断。
  if (S.intakeSkipped[intakeKey(ask.id)]) return Promise.resolve({ skip: true });
  return new Promise((resolve) => {
    S.intakeResolve = resolve;
    S.intakeAsk = ask;
    modal(
      "补一个关键信息",
      `<div class="notice">${esc(ask.question)}</div><label class="field"><span>你的回答</span><textarea id="intake-answer" rows="3" maxlength="500" placeholder="直接写答案，例如：128 元，抖音小店下单"></textarea></label><div class="actions">${button("回答并继续", "intake-answer", "primary", "check")}${button("跳过，直接生成", "intake-skip", "secondary")}</div><p class="hint">回答会并入本次创作的临时资料；跳过则按现有资料生成，缺失信息会在稿件里标注待补充。</p>`,
    );
  });
}
async function submitWithIntake(bodyData, submit) {
  // 服务端命中追问时先问一次；回答后仍命中（如价格冲突未消除）则直接生成，不循环追问。
  let r = await submit(bodyData);
  if (!r?.ask) return r;
  const decision = await intakeDecision(r.ask);
  const resubmit = (d) => submit({ ...bodyData, ...(d.skip ? { skip_question: true } : { answer: d.answer }) });
  r = await resubmit(decision);
  return r?.ask ? resubmit({ skip: true }) : r;
}
async function startOriginal(briefId) {
  const operationKey = workspaceKey();
  if (S.busy) return;
  if (S.imageUploading) throw new Error("图片正在上传，请完成后再生成");
  const again = !!briefId;
  if (!again) {
    S.original = {
      goal: $("#original-goal").value,
      feedback_account_id: $("#original-feedback-account")?.value || "",
      platform: $("#original-platform").value,
      topic: $("#original-topic").value.trim(),
      keyword: $("#original-keyword").value.trim(),
      assets: selectedAssetIDs("original-asset",S.original.assets),
      requirements: $("#original-requirements").value,
      temporary: $("#original-temporary").value,
      observation: questionValues("original"),
    };
    saveDraft();
    if (S.original.topic.length < 2) throw new Error("请填写创作主题");
    if (!S.original.assets.length && !S.original.temporary.trim())
      throw new Error("请粘贴业务资料，或勾选一份已保存的资料");
  }
  S.busy = true;
  render();
  try {
    const r = await submitWithIntake(
      again
        ? { brief_id: briefId }
        : {
            goal: S.original.goal,
            feedback_account_id: S.original.feedback_account_id,
            platform: S.original.platform,
            topic: S.original.topic,
            keyword: S.original.keyword,
            assets: S.original.assets,
            requirements: S.original.requirements,
            temporary: S.original.temporary,
            observation: S.original.observation,
          },
      (d) => post("/api/original", body(d)),
    );
    toast("正在根据你的资料写内容，可在任务记录查看进度…");
    if (operationKey !== workspaceKey()) return;
    // Admission saved the observation transactionally. Do not re-submit an old
    // input after its saved record has subsequently been edited or deleted.
    S.original.observation = {};
    saveDraft();
    await poll(r.task_ids, async (success) => {
      S.creationSource = r.brief_id;
      S.page = "creations";
      location.hash = "creations";
      render();
      let count = "6 到 8";
      try {
        count = JSON.parse(success[0].result).creation_ids.length;
      } catch (err) {}
      toast(`${count} 条自主创作稿件已生成`);
      saveDraft();
    });
  } catch (e) {
    if (operationKey !== workspaceKey()) return;
    S.busy = false;
    render();
    toast(e.message);
  }
}
function analyzeEstimate() {
  const unit = S.boot.rules.analyze;
  if (S.entry === "batch") {
    const n = Math.max(1, S.entryText.split("\n").filter((x) => x.trim()).length);
    return `预计 ${unit * n} 积分 · 逐条结算 · 失败自动退还`;
  }
  if (S.entry === "creator" || S.entry === "keyword") {
    const n = S.boot.discover_pick || 3;
    return `最多 ${unit * n} 积分 · 按相对表现精选 ${n} 条，逐条结算，未完成的退还`;
  }
  return `预计 ${unit} 积分 · 失败自动退还`;
}
function safeImage(url) {
  return /^(https:\/\/|\/api\/media\/(assets|images)\/[a-f0-9]{32}\?project_id=[a-f0-9]+$|data:image\/(png|jpeg|webp|svg\+xml);base64,)/.test(
    url || "",
  )
    ? url
    : "";
}
function assetFacts(a) {
  // 结构化要点（第一优先）：保存资料后自动整理，创作时随资料一起引用
  if (a.kind === "图片") return "";
  const facts = a.facts || [];
  if (!facts.length)
    return `<details class="asset-facts"><summary>结构化要点</summary><p class="hint">保存这份资料后会自动整理「卖给谁、卖什么、可信证据、常见顾虑、购买路径」，创作时直接引用，减少每次补资料。</p></details>`;
  const demo = facts.some((f) => f.demo);
  return `<details class="asset-facts"${demo ? " open" : ""}><summary>结构化要点 ${facts.length} 条${demo ? " · 演示整理" : ""}</summary><ul>${facts.map((f) => `<li><span class="fact-cat">${esc(f.category)}</span><span>${esc(f.fact)}</span>${f.quote ? `<small>出处：${esc(f.quote)}</small>` : ""}</li>`).join("")}</ul><small class="hint">${date(facts[0].updated_at)} 整理 · 创作时自动随资料引用</small></details>`;
}
function assets() {
  return (
    heading(
      "项目资料",
      "",
      button("最近删除", "asset-trash", "secondary", "clock") + button("添加资料", "new-asset", "primary", "plus"),
    ) +
    (S.workspace.assets.length
      ? `<div class="asset-grid">${S.workspace.assets.map((a) => `<article class="asset-card"><span class="status">${esc(a.kind)}</span><h3>${esc(a.name)}</h3>${a.kind === "图片" ? `<img src="${esc(safeImage(a.content))}" alt="${esc(a.name)}">` : `<p>${esc(a.content)}</p>${a.content_truncated?'<small class="hint">仅显示内容预览，打开编辑可查看完整资料。</small>':""}`}${assetFacts(a)}<div class="actions">${button("编辑 / 替换", "edit-asset", "secondary small", "edit", `data-id="${a.id}"`)}${a.kind === "图片" ? "" : button("重新整理", "refine-asset", "secondary small", "refresh", `data-id="${a.id}"`)}${button("删除", "delete-asset", "small", "trash", `data-id="${a.id}"`)}</div></article>`).join("")}</div>`
      : empty(
          "把品牌资料放进来",
          "添加品牌介绍、产品卖点、受众画像或禁用词，<br>创作时选择使用，资料不会自动全选。",
          button("添加第一份资料", "new-asset", "primary", "plus"),
        ))
  );
}
const states = {
  PENDING: "排队中",
  FETCHING: "获取内容",
  PROCESSING: "处理中",
  ANALYZING: "拆解中",
  GENERATING: "生成中",
  SUCCEEDED: "已完成",
  FAILED: "失败 · 已退款",
  PARTIAL: "部分完成",
  CANCELLED: "已取消",
};
const skillStates = {
  Draft: "草稿",
  Test: "测试中",
  Published: "生效中",
  Archived: "已归档",
};
function tasks() {
  const items = S.tasks.filter((t) => t.project_id === S.project);
  return (
    heading(
      "任务记录",
      "失败或取消会退回积分。",
      button("刷新", "refresh", "secondary", "refresh"),
    ) +
    (items.length
      ? `<div class="table-wrap"><table><thead><tr><th>任务</th><th>状态</th><th>积分</th><th>时间</th><th>结果</th></tr></thead><tbody>${items.map((t) => `<tr><td>${{ analyze: "参考内容拆解", create: "再创作 · 6 到 8 条稿件", original: "内容创作", cover: "封面生成", search: "海外搜索", facts: "资料整理", rewrite: "稿件改写", remake_analyze: "原片逐镜拆解", remake_board: "复刻人物分镜", remake_render: "复刻视频合成" }[t.kind]}</td><td><span class="status ${t.state === "FAILED" ? "failed" : ["SUCCEEDED", "PARTIAL"].includes(t.state) ? "" : "pending"}" title="${esc(t.state === "PARTIAL" ? t.error || "" : "")}">${states[t.state] || t.state}</span></td><td>${t.cost}</td><td>${date(t.created_at)}</td><td>${t.error && t.state !== "PARTIAL" ? `<span title="${esc(t.error)}">${esc(t.error.slice(0, 40))}</span>` : ["SUCCEEDED", "PARTIAL"].includes(t.state) ? `<button class="text-btn" data-action="task-result" data-id="${t.id}">查看结果 ${icon("arrow")}</button>` : t.state === "CANCELLED" ? "—" : (S.boot.mode==="live"&&t.state!=="PENDING") ? "执行中，无法取消" : button("取消任务", "cancel-task", "secondary small", "close", `data-id="${t.id}"`)}</td></tr>`).join("")}</tbody></table></div>`
      : empty("还没有任务", "从一条参考链接开始，任务进度会显示在这里。"))
  );
}
function credits() {
  return (
    heading(
      "积分与使用记录",
      "生成前可查看费用；成功后扣除，失败或取消会退回。",
      "",
    ) +
    `<div class="summary-strip"><div><p>当前可用积分</p><strong>${S.boot.credits.balance}</strong></div><div><p>正在冻结</p><strong>${S.boot.credits.frozen}</strong></div><div><p>创作一批内容</p><strong>${originalCost()}<small style="font-size:12px"> 积分</small></strong></div></div><div class="notice">暂不支持在线充值，积分由管理员发放。已完成稿件的主动删除不会退还积分；封面生成单独计费，每次 ${S.boot.rules.cover} 积分。</div><p class="hint">提交时预留积分，成功后确认扣除；结算行显示 0 表示没有再次扣款。</p><div id="ledger">${S.ledger ? ledgerTable() : '<div class="loading-line"><span class="spinner"></span>读取积分流水…</div>'}</div>`
  );
}
function ledgerTable() {
  return `<div class="table-wrap"><table><thead><tr><th>流水说明</th><th>类型</th><th>可用积分变动</th><th>时间</th></tr></thead><tbody>${S.ledger.map((l) => `<tr><td>${esc(l.description.replace(/\b(original|create|analyze|cover)\b/g, key => ({original:"内容创作",create:"参考改写",analyze:"内容拆解",cover:"封面生成"})[key]))}</td><td>${{ GRANT: "发放", DEDUCT: "扣减", FREEZE: "冻结", REFUND: "退回", SETTLE: "结算" }[l.kind] || l.kind}</td><td style="color:${l.amount > 0 ? "#718d42" : "inherit"}">${l.amount > 0 ? "+" : ""}${l.amount}</td><td>${date(l.created_at)}</td></tr>`).join("")}</tbody></table></div>`;
}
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
function field(label, id, value = "", type = "text") {
  return `<label class="field"><span>${label}</span><input id="${id}" type="${type}" value="${esc(value)}" ${type === "number" ? 'min="0" step="any"' : ""}></label>`;
}
function skillModal(name = "xhs_analysis", prompt = "", title = "创建 Skill 草稿") {
  modal(
    title,
    `<p class="subtext">保存会生成新的 Draft 版本，不会改动当前生效版本。结构测试通过后发布，发布即替换生效版本。</p><form id="skill-form"><label class="field"><span>任务类型</span><select id="skill-name">${["xhs_analysis", "douyin_analysis", "xhs_creation", "douyin_creation", "xhs_original", "douyin_original", "xhs_rewrite", "douyin_rewrite", "xhs_redteam", "douyin_redteam", "tiktok_original", "instagram_original", "youtube_original", "overseas_original"].map((n) => `<option ${n === name ? "selected" : ""}>${n}</option>`).join("")}</select></label><label class="field"><span>Skill / Prompt</span><textarea id="skill-prompt" rows="12" required placeholder="输入平台拆解或创作规则…">${esc(prompt)}</textarea></label><button class="btn primary full" type="submit">保存草稿</button></form>`,
    true,
  );
}
async function coverStudio(id, saved) {
  const key=workspaceKey(),request=workspaceRequestSequence;
  await ensureCreationContext(id,true);
  if(key!==workspaceKey() || request!==workspaceRequestSequence)return;
  const plan = await post("/api/cover/plan", body({ creation_id: id }));
  if(key!==workspaceKey() || request!==workspaceRequestSequence)return;
  const selected=(saved || plan.brief).asset_id;
  if(selected)await ensureWorkspaceItem('assets',selected);
  if(key!==workspaceKey() || request!==workspaceRequestSequence)return;
  S.coverId = id;
  S.coverBrief = structuredClone(saved || plan.brief);
  S.coverPaletteSample = null;
  const b = S.coverBrief;
  const photos = plan.photos || S.workspace.assets.filter((a) => a.kind === "图片");
  modal(
    "封面工作台",
    `<div class="cover-studio"><div>
  <div class="cover-direction-label"><strong id="cover-direction-label">封面方向</strong>${infoTip("查看推荐依据", `${plan.reason} 当前标题切入点为${plan.hook}。`)}</div>
  <div class="cover-options" role="group" aria-labelledby="cover-direction-label">${plan.styles.map(s => `
    <button type="button" class="cover-option" aria-pressed="${b.style === s.id}" data-action="cover-style" data-style="${esc(s.id)}">
      ${icon("cover-" + s.id)}<strong>${esc(s.name)}</strong>${plan.recommended === s.id ? "<small>推荐</small>" : ""}
    </button>`).join("")}</div>
  <div class="cover-preview-pane"><div class="cover-preview-label"><span>免费预览</span><button type="button" class="text-btn" data-action="cover-thumbnail" aria-controls="cover-preview" aria-pressed="false">信息流缩略图</button></div>
  <div id="cover-preview" aria-live="polite">正在排版…</div><div id="cover-validation" aria-live="polite"></div></div>
  </div><div class="cover-controls">
  <label class="field"><span>主标题 <small>最多 36 字</small></span><textarea id="cover-title" rows="2" maxlength="36">${esc(b.title)}</textarea></label>
  <label class="field"><span>副标题 · 可选</span><textarea id="cover-subtitle" rows="2" maxlength="48">${esc(b.subtitle)}</textarea></label>
  <label class="field" id="cover-points-field" ${b.style !== "method" ? "hidden" : ""}><span>方法清单 · 可选，每行一项，最多 3 项</span><textarea id="cover-points" rows="3" placeholder="填写稿件里已经验证的方法">${esc((b.points || []).join("\n"))}</textarea></label>
  <label class="field"><span>品牌署名 · 可选</span><input id="cover-brand" maxlength="20" value="${esc(b.brand)}"></label>
  <div class="cover-photo-fields"><label class="field"><span>项目图片</span><select id="cover-asset"><option value="">不使用图片</option>${photos.map((a) => `<option value="${a.id}" ${b.asset_id === a.id ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select></label>
  <label class="field"><span>图片裁切</span><select id="cover-crop">${[
    ["center", "居中"],
    ["top", "保留上方"],
    ["bottom", "保留下方"],
  ]
    .map(
      ([k, v]) =>
        `<option value="${k}" ${b.crop === k ? "selected" : ""}>${v}</option>`,
    )
    .join("")}</select></label></div>
  <label class="field"><span>直接上传产品图 / 个人 IP 图</span><input type="file" id="cover-photo-file" accept="image/png,image/jpeg,image/webp"><small>上传后保存到项目并用于当前封面，每张最多 2 MB。</small></label>
  <details class="field" ${b.reference_colors?.length ? "open" : ""}><summary>参考图配色</summary>
    <label class="field"><span>取色来源</span><select id="cover-palette-source"><option value="">模板默认配色</option>${b.reference_colors?.length ? '<option value="saved" selected>已保存的封面配色</option>' : ""}${photos.map(a => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join("")}</select></label>
    <label class="field"><span>上传配色参考图到项目 <small>最多 2 MB</small></span><input type="file" id="cover-palette-file" accept="image/png,image/jpeg,image/webp"></label>
  </details>
  ${button(`保存新封面 · ${S.boot.rules.cover} 积分`, "generate-cover", "primary full", "image", "disabled")}</div></div>`,
    true,
  );
  $(".dialog").classList.add("cover-dialog");
  await previewCover();
}
async function readCoverBrief() {
  const brief = {
    ...S.coverBrief,
    title: $("#cover-title").value,
    subtitle: $("#cover-subtitle").value,
    points: $("#cover-points")
      .value.split("\n")
      .filter((p) => p.trim()),
    brand: $("#cover-brand").value,
    asset_id: $("#cover-asset").value,
    crop: $("#cover-crop").value,
  };
  const source = $("#cover-palette-source").value;
  if (!source || source === "saved") {
    brief.reference_colors = source ? S.coverBrief.reference_colors : [];
    return brief;
  }
  if (S.coverPaletteSample?.id !== source) {
    const url = "/api/media/assets/" + encodeURIComponent(source) + "?project_id=" + encodeURIComponent(S.project);
    S.coverPaletteSample = {id: source, colors: CoverPalette.fromImage(url)};
  }
  const sample = S.coverPaletteSample;
  try { brief.reference_colors = await sample.colors; }
  catch (error) {
    if (S.coverPaletteSample === sample) S.coverPaletteSample = null;
    throw error;
  }
  return brief;
}
let coverPreviewSequence = 0,
  coverPreviewTimer;
async function previewCover() {
  if (!$("#cover-preview")) return;
  const seq = ++coverPreviewSequence;
  const creation = S.coverId;
  const workspace = workspaceKey();
  const save = $('[data-action="generate-cover"]');
  const current = () => save.isConnected && seq === coverPreviewSequence && S.coverId === creation && workspaceKey() === workspace;
  save.disabled = true;
  try {
    const brief = await readCoverBrief();
    if (!current()) return;
    const p = await post(
      "/api/cover/preview",
      body({ creation_id: creation, brief }),
    );
    if (!current()) return;
    $("#cover-preview").innerHTML =
      `<img src="${esc(p.url)}" alt="封面预览：${esc(brief.title)}">`;
    $("#cover-validation").innerHTML =
      `<p class="cover-checks">${p.validation.checks.map(esc).join(" · ")}</p>${p.validation.warnings.map((w) => `<p class="muted">${esc(w)}</p>`).join("")}${p.demo ? '<p class="notice">当前使用演示稿件，请替换为真实内容后发布。</p>' : ""}`;
    save.disabled = !p.validation.ready;
  } catch (e) {
    if (current()) {
      $("#cover-preview").innerHTML =
        '<div class="cover-invalid">请调整后重新预览</div>';
      $("#cover-validation").innerHTML =
        `<p class="inline-error">${esc(e.message)}</p>`;
    }
  }
}
document.addEventListener("input", (e) => {
  if (e.target.matches?.("#draft-editor [data-edit-field]")) updateEditorPreview();
  if (!e.target.closest(".cover-controls")) return;
  ++coverPreviewSequence;
  const save = $('[data-action="generate-cover"]');
  if (save) save.disabled = true;
  clearTimeout(coverPreviewTimer);
  coverPreviewTimer = setTimeout(previewCover, 250);
});
async function rasterizeCover(url, format) {
  await document.fonts.ready;
  const image = new Image();
  image.src = url;
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = 1080;
  canvas.height = 1440;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, 1080, 1440);
  ctx.drawImage(image, 0, 0, 1080, 1440);
  const blob = await new Promise((resolve) =>
    canvas.toBlob(resolve, format === "jpg" ? "image/jpeg" : "image/png", 0.95),
  );
  if (!blob) throw new Error("图片导出失败，请重试");
  return blob;
}
async function exportCover(id, format) {
  const item = S.workspace.images.find((i) => i.id === id);
  if (!item) throw new Error("封面不存在");
  let url = safeImage(item.data.url);
  if(url.startsWith("/api/media/")) {
    const response=await fetch(url);if(!response.ok)throw new Error("封面读取失败，请重新登录或重试");
    const blob=await response.blob();
    url=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(blob);});
  }
  if (!url) throw new Error("封面图片不存在或已失效");
  if (!url.startsWith("data:")) {
    window.open(url, "_blank", "noopener");
    toast("已打开历史图片，请在图片页面下载");
    return;
  }
  const blob = await rasterizeCover(url, format);
  const link = document.createElement("a");
  const objectURL = URL.createObjectURL(blob);
  link.href = objectURL;
  link.download = `DAOLOOK-${id.slice(0, 8)}.${format}`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(objectURL), 60000);
  toast(`已导出 1080 × 1440 ${format.toUpperCase()}`);
}
function coverCard(i) {
  const d = i.data;
  return `<section class="generated-cover"><img src="${esc(safeImage(d.url))}" alt="${esc(d.brief?.title || "已生成封面")}"><p class="muted">${esc(d.brief ? { brand: "品牌杂志", method: "方法清单", portrait: "真人冲击" }[d.brief.style] : "历史封面")}${d.demo ? " · 基于演示稿件" : ""}</p><div class="actions">${button("PNG", "cover-png", "secondary small", "download", `data-id="${i.id}"`)}${button("JPG", "cover-jpg", "secondary small", "download", `data-id="${i.id}"`)}${d.brief ? button("编辑新版本", "edit-cover", "secondary small", "edit", `data-id="${i.id}"`) : ""}</div></section>`;
}

function modal(title, content, wide = false) {
  S.editSession = null;
  S.modalFocus = document.activeElement;
  $("#overlay").innerHTML =
    `<div class="overlay"><section class="dialog ${wide ? "wide" : ""}" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="dialog-head"><h2>${title}</h2><button class="close" data-action="close" aria-label="关闭">${icon("close")}</button></div>${content}</section></div>`;
  setTimeout(
    () =>
      $(
        ".dialog input:not([type=hidden]), .dialog textarea, .dialog button",
      )?.focus(),
    30,
  );
}
function close() {
  S.editSession = null;
  $("#overlay").innerHTML = "";
  S.modalFocus?.focus();
}
function projectsModal() {
  modal(
    "你的项目空间",
    `${S.boot.projects.map((p) => `<button class="project-option ${p.id === S.project ? "selected" : ""}" data-project="${p.id}">${icon("folder")}<span>${esc(p.name)}${p.description ? `<small>${esc(p.description)}</small>` : ""}</span></button>`).join("")}${button("修改当前项目", "project-settings", "secondary small", "settings")}<form id="project-form" style="margin-top:24px">${field("新项目名称", "project-name")}<button class="btn primary full" type="submit">${icon("plus")}创建新项目</button></form>`,
  );
}
function assetModal(id) {
  const a = S.workspace.assets.find((a) => a.id === id);
  S.editAsset = id;
  modal(
    a ? "编辑项目资料" : "添加项目资料",
    `<form id="asset-form">${field("资料名称", "asset-name", a?.name || "")}<label class="field"><span>资料类型</span><select id="asset-kind">${["品牌资料", "产品信息", "受众画像", "禁用词", "账号", "图片", "其他"].map((k) => `<option ${a?.kind === k ? "selected" : ""}>${k}</option>`).join("")}</select></label><label class="field"><span>资料内容</span><textarea id="asset-content" rows="7" placeholder="请输入真实的品牌、产品或受众信息">${esc(a?.content || "")}</textarea></label><label class="field"><span>上传文件 · 文本 / 图片</span><input type="file" id="asset-file" accept=".txt,.md,.csv,.docx,.pdf,image/png,image/jpeg,image/webp"><small>文本、Word（.docx）、PDF 自动提取文字；文件最大 2 MB。资料不会自动在创作中全选。</small></label><button class="btn primary full" type="submit">${icon("check")}保存资料</button></form>`,
  );
}
function login(register = false, reset = false) {
  S.loginRegister = register;
  S.loginReset = reset;
  const codeField = `<label class="field"><span>邮箱验证码</span><div class="code-row"><input id="code" inputmode="numeric" maxlength="6" autocomplete="one-time-code" placeholder="6 位数字"><button type="button" class="btn secondary small" data-action="send-code">发送验证码</button></div></label>`;
  const title = reset ? "找回密码" : register ? "注册 DAOLOOK" : "登录 DAOLOOK";
  const intro = reset
    ? "输入注册邮箱，用验证码设置新密码。"
    : register
      ? S.whitelist
        ? "目前仅限受邀邮箱注册；真实服务仍需邮箱验证码。"
        : S.publicMode==='live'?"注册需验证邮箱。":""
      : "";
  const fields =
    field("邮箱地址", "email", "", "email") +
    (reset || (register && S.mail) ? codeField : "") +
    field(reset ? "新密码（至少 8 位）" : "密码（至少 8 位）", "password", "", "password") +
    (!register && !reset ? `<label class="field"><span>管理员动态验证码（普通账号留空）</span><input id="totp" inputmode="numeric" maxlength="6" autocomplete="one-time-code"></label>` : "");
  const submit = reset ? "重置并登录" : register ? "创建账号" : "邮箱登录";
  const links = reset
    ? '<button class="text-btn" data-action="toggle-login">返回登录</button>'
    : `<button class="text-btn" data-action="toggle-login">${register ? "已有账号？去登录" : S.whitelist ? "受邀邮箱注册" : "还没有账号？免费注册"}</button>${register ? "" : '<button class="text-btn" data-action="forgot">忘记密码？</button>'}`;
  $("#app").innerHTML =
    `<div class="login"><section class="login-art"><div><div class="brand">DAOLOOK<span class="brand-dot">✳</span></div></div><div class="orb"></div></section><section class="login-form"><div><h2>${title}</h2>${intro ? `<p>${intro}</p>` : ""}<form id="login-form">${fields}<div id="login-error" class="inline-error"></div><button type="submit" class="btn primary full" ${(reset || (register && S.publicMode==='live')) && !S.mail ? "disabled" : ""}>${submit} ${icon("arrow")}</button></form>${(reset || (register && S.publicMode==='live')) && !S.mail ? '<p class="muted" style="margin-top:12px">管理员尚未配置邮件服务，请联系管理员开通邮件验证后继续。</p>' : ""}<div class="actions">${links}${S.publicMode === "demo" ? '<button class="text-btn" data-action="demo">体验演示空间 →</button>' : ""}</div><p><a href="/privacy.html" target="_blank" rel="noopener">数据使用说明</a></p></div></section></div>`;
}
async function loadPublic() {
  const pub = await api("/api/public");
  S.publicMode = pub.mode;
  S.whitelist = pub.whitelist;
  S.mail = !!pub.mail;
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
    S.adminError = error.message;
  }
  render();
  if (overview && S.adminOverview) await Promise.all([
    loadCostGroups(costRoute?.dimension || S.adminCostDimension || "user", costRoute || {}),
    loadFollowups()
  ]);
}
function adminHash(tab) {
  return tab === "overview" ? "admin" : "admin/" + tab;
}
async function selectAdminTab(tab) {
  if (!Object.hasOwn(adminTabs, tab)) return;
  S.adminTab = tab;
  history.replaceState(null, "", "#" + adminHash(tab));
  await loadAdminTab();
}
async function navigate(page, tab = "overview") {
  const key = workspaceKey();
  S.page = page;
  S.creationSource = null;
  S.focusCreation = null;
  if (page === "admin") S.adminTab = tab;
  location.hash = page === "admin" ? adminHash(tab) : page;
  render();
  if (page === "remakes") {remakeState().target=""; await loadRemakes("");}
  if (page === "overseas-ideas") await loadOverseasIdeas();
  if (page === "credits") {
    const ledger = await api("/api/credits");
    if (key !== workspaceKey() || S.page !== page) return;
    S.ledger = ledger; S.ledgerEnd = ledger.length < 200;
    render();
  }
  if (page === "admin") await loadAdminTab();
  window.scrollTo({ top: 0 });
}
async function openSource(id) {
  const key=workspaceKey();
  await ensureWorkspaceItem("sources",id);
  if(key!==workspaceKey())return;
  S.detail = id;
  S.requirements = "";
  S.temporary = "";
  S.selectedAssets = [];
  S.page = "detail";
  location.hash = "detail/" + id;
  render();
  window.scrollTo({ top: 0 });
}
async function poll(ids, done, background=false) {
  const key = workspaceKey();
  if(background) (S.backgroundWatching ||= new Set()).add(ids);
  else S.watching = ids;
  const active=()=>key===workspaceKey() && (background?S.backgroundWatching?.has(ids):S.watching===ids);
  const release=()=>{
    if(background)S.backgroundWatching?.delete(ids);
    else if(S.watching===ids){S.watching=null;S.busy=false;}
  };
  let attempts = 0;
  return new Promise(resolve=>{
    const check = async () => {
      try {
        if(!active())return resolve();
        const tasks = await api('/api/tasks');
        if(!active())return resolve();
        S.tasks = tasks; S.tasksEnd = tasks.length < 100;
        const relevant = tasks.filter(t=>ids.includes(t.id));
        if(relevant.length===ids.length && relevant.every(t=>['SUCCEEDED','PARTIAL','FAILED','CANCELLED'].includes(t.state))) {
          await refresh();
          if(!active())return resolve();
          release();render();
          const success=relevant.filter(t=>['SUCCEEDED','PARTIAL'].includes(t.state));
          if(success.length)await done(success);
          if(key!==workspaceKey())return resolve();
          const partial=relevant.filter(t=>t.state==='PARTIAL');
          if(partial.length)toast(`部分完成：${partial[0].error}`);
          const failed=relevant.filter(t=>t.state==='FAILED');
          if(failed.length)toast(`${failed.length} 个任务失败，积分已退回：${failed[0].error}`);
          return resolve();
        }
        if(S.page==='tasks')render();
        if(++attempts>180) {
          release();toast('任务仍在后台处理中，可在任务记录查看');render();return resolve();
        }
        setTimeout(check,1500);
      } catch(error) {
        if(active()) {
          release();toast('暂时无法查询进度；任务仍在后台，可到任务记录查看。');render();
        }
        resolve();
      }
    };
    setTimeout(check,500);
  });
}
function showReferenceCandidates(ids, candidates) {
  const complete = ids.map(id => {
    const source = S.workspace.sources.find(s => s.id === id);
    return `<li><button class="text-btn" data-action="open-source" data-id="${esc(id)}">${esc(source?.data.title || "查看已拆解参考")}</button></li>`;
  }).join("");
  const pending = candidates.filter(row => /^https:\/\/www\.(douyin\.com\/video|xiaohongshu\.com\/explore)\//.test(row.url)).map(row =>
    `<li><a href="${esc(row.url)}" target="_blank" rel="noopener noreferrer">${esc(row.title || "查看原片")} ↗</a> <button class="text-btn" data-action="prepare-reference" data-workspace="${esc(workspaceKey())}" data-url="${esc(row.url)}">带入单条拆解</button></li>`).join("");
  modal("参考筛选结果", `${complete ? "<h3>已拆解</h3><ul>"+complete+"</ul>" : ""}<h3>待核实 · 缺少公开互动</h3><ul>${pending}</ul>`);
}
async function startAnalyze() {
  const operationKey = workspaceKey();
  const text = $("#reference").value.trim();
  if (!text) {
    toast("请先输入参考链接或关键词");
    return;
  }
  S.entryText = text;
  const transcript = $("#transcript")?.value.trim() || "";
  S.transcript = transcript;
  S.busy = true;
  const platform = $("#keyword-platform")?.value || "xhs";
  render();
  try {
    const r = await post(
      "/api/analyze",
      body({
        entry: S.entry,
        text,
        platform,
        transcript,
      }),
    );
    toast("拆解已开始，可在任务记录查看进度");
    if (operationKey !== workspaceKey()) return;
    await poll(r.task_ids, async (tasks) => {
      const results = tasks.map(t => JSON.parse(t.result));
      const ids = results.flatMap(r => r.source_ids || []);
      const pending = results.flatMap(r => r.pending_references || []);
      S.entryText = "";
      if (pending.length) showReferenceCandidates(ids, pending);
      else if (ids.length === 1) await openSource(ids[0]);
      else {
        S.filter = "全部";
        S.platform = "all";
        await navigate("discover");
        toast(`已完成 ${ids.length} 条内容拆解，请浏览后按需保存`);
      }
    });
  } catch (e) {
    if (operationKey !== workspaceKey()) return;
    S.busy = false;
    render();
    toast(e.message);
  }
}
async function startCreate(againId) {
  const operationKey = workspaceKey();
  if (S.busy) return;
  const sourceId = againId || S.detail;
  if (!againId) {
    if (S.imageUploading) throw new Error("图片正在上传，请完成后再生成");
    S.observation = questionValues("create");
    S.requirements = $("#requirements").value;
    S.temporary = $("#temporary").value;
    S.selectedAssets = selectedAssetIDs("asset",S.selectedAssets);
  }
  S.busy = true;
  render();
  try {
    const r = await submitWithIntake(
      againId
        ? { source_id: againId, again: true }
        : {
            goal: S.goal,
            feedback_account_id: S.feedbackAccount || "",
            source_id: sourceId,
            requirements: S.requirements,
            temporary: S.temporary,
            assets: S.selectedAssets,
            observation: S.observation,
          },
      (d) => post("/api/create", body(d)),
    );
    toast("正在创作 6 到 8 条独立稿件…");
    if (operationKey !== workspaceKey()) return;
    S.observation = {};
    await poll(r.task_ids, async (success) => {
      S.creationSource = sourceId;
      S.page = "creations";
      location.hash = "creations";
      render();
      let count = "6 到 8";
      try {
        count = JSON.parse(success[0].result).creation_ids.length;
      } catch (err) {}
      toast(`${count} 条新稿件已追加，历史版本完整保留`);
      if (!againId && S.temporary.trim())
        modal(
          "保存本次临时资料？",
          `<p class="subtext">这份资料可以留作下一次创作的参考，也可以仅用于本次任务。</p>${field("资料名称", "temporary-name", "本次创作补充资料")}<div class="actions">${button("保存到项目", "save-temporary", "primary", "folder")}${button("仅本次使用", "close", "secondary")}</div>`,
        );
    });
  } catch (e) {
    if (operationKey !== workspaceKey()) return;
    S.busy = false;
    render();
    toast(e.message);
  }
}
async function mutate(path, method, data) {
  await api(path, { method, body: JSON.stringify(body(data)) });
  await refresh();
  render();
}
const actions = {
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
  "question-library": () => questionLibrary(),
  "question-page": (el) => questionLibrary(Number(el.dataset.offset)),
  "question-new": () => editQuestion(),
  "question-edit": (el) => {
    if(S.questionLibrary?.key !== workspaceKey()) return;
    const row=S.questionLibrary.items.find(o=>o.id===el.dataset.id);
    if(row)editQuestion(row);
  },
  "question-delete": async (el) => {
    const key=workspaceKey();
    await api(`/api/questions/${el.dataset.id}?project_id=${encodeURIComponent(S.project)}`, {method:"DELETE"});
    if(key!==workspaceKey())return;
    toast("记录已删除，后续创作不再引用；历史稿件保留原始依据");
    await questionLibrary(S.questionLibrary?.offset || 0);
  },
  "question-feedback": async (el) => {
    const key=workspaceKey();
    const c=await ensureCreationContext(el.dataset.id);
    if(c && key===workspaceKey()) actions["record-results"](el);
  },
  "confirm-ready": async el => {
    const key = workspaceKey(), c = S.workspace.creations.find(item => item.id === el.dataset.id);
    if (!c) return;
    const latest = await api(`/api/creations/${c.id}?project_id=${encodeURIComponent(S.project)}`);
    if (key !== workspaceKey()) return;
    if (latest.revision !== c.revision || latest.source_digest !== c.source_digest ||
        JSON.stringify(latest.data.quality?.issues || []) !== JSON.stringify(c.data.quality?.issues || [])) {
      Object.assign(c,latest);
      render();
      toast("稿件或核对结果已更新，请看过后再确认");
      return;
    }
    await post(`/api/creations/${c.id}/ready`, body({revision:c.revision ?? 0,source_digest:c.source_digest}));
    if (key !== workspaceKey()) return;
    await refresh();
    if (key === workspaceKey()) { render(); toast("当前版本已确认可发布"); }
  },
  "edit-draft": el => openDraftEditor(el.dataset.id),
  "rewrite-draft": async () => {
    const session = S.editSession;
    if (!session || session.readonly) return;
    if (session.dirty) {
      toast("请先保存当前手动修改，再发起 AI 重写");
      return;
    }
    const instruction = ($("#rewrite-instruction")?.value || "").trim();
    if (instruction.length < 2) {
      toast("请先用 2 到 500 字写清这次要改什么");
      return;
    }
    const key = workspaceKey();
    const r = await post(`/api/creations/${session.id}/rewrite`, body({ revision: session.revision, instruction }));
    if (key !== workspaceKey()) return;
    toast("正在按指令重写这一条…");
    await poll(r.task_ids, async () => {
      if (workspaceKey() !== key) return;
      await refresh();
      await openDraftEditor(session.id);
      toast("重写完成，已保存为新版本");
    });
  },
  "redteam-draft": async () => {
    const session = S.editSession;
    if (!session || session.readonly) return;
    if (session.dirty) {
      toast("请先保存当前手动修改，再发起红队爆款精修");
      return;
    }
    const instruction = ($("#rewrite-instruction")?.value || "").trim();
    if (instruction.length > 500) {
      toast("补充侧重最多 500 字");
      return;
    }
    const key = workspaceKey();
    const r = await post(`/api/creations/${session.id}/rewrite`, body({ revision: session.revision, mode: "redteam", instruction }));
    if (key !== workspaceKey()) return;
    toast("正在进行五维红队审稿与 2.0 重构…");
    await poll(r.task_ids, async () => {
      if (workspaceKey() !== key) return;
      await refresh();
      await openDraftEditor(session.id);
      toast("红队精修完成，已保存 2.0 终稿");
    });
  },
  "restore-draft": el => saveDraftEdit(Number(el.dataset.revision)),
  "copy-editor": async () => {
    await navigator.clipboard.writeText(CreationTools.publicCopy(editorValues()));
    toast("当前正文已复制，请核对业务信息后发布");
  },
  "download-editor": () => {
    const text = CreationTools.publicCopy(editorValues());
    const url = URL.createObjectURL(new Blob([text], {type:"text/plain;charset=utf-8"}));
    const link = document.createElement("a");
    link.href = url; link.download = "DAOLOOK-正文.txt"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast("正文已下载");
  },
  "latest-draft": async () => {
    const session = S.editSession;
    if (!session) return;
    await refresh();
    if (S.editSession !== session || workspaceKey() !== session.key) return;
    editStore.remove(session.storageKey);
    await openDraftEditor(session.id);
  },
  "editor-cover": async () => {
    const session = S.editSession;
    if (!session) return;
    if (session.dirty) {
      await saveDraftEdit();
      if (S.editSession?.dirty || S.editSession?.id !== session.id) return;
    }
    if (workspaceKey() !== session.key) return;
    await actions.cover({dataset:{id:session.id}});
  },
  "improve-draft": async (el) => {
    const key=workspaceKey();
    const c = await ensureCreationContext(el.dataset.id);
    if(!c || key!==workspaceKey())return;
    const brief = briefOf(c.source_id);
    if (brief) {
      if (["overseas","tiktok","instagram","youtube"].includes(brief.platform)) {
        S.overseasForm={...overseasDefaults(),...brief.data,topic:brief.data.topic,platform:brief.platform,assets:[...(brief.data.assets||[])],temporary:"",reference_id:""};
        await navigate("overseas");$("#overseas-temporary")?.focus();return;
      }
      S.original = { goal: c.data.goal || "leads", platform: brief.platform,
        topic: brief.data.topic, keyword: brief.data.keyword || "",
        assets: [...(brief.data.assets || [])],
        requirements: brief.data.requirements || "", temporary: "" };
      S.entry = "original";
      await navigate("discover");
      $("#original-temporary")?.focus();
    } else {
      await openSource(c.source_id);
      S.goal = c.data.goal || "leads";
      render();
      $("#temporary")?.focus();
    }
    toast("补充真实资料后重新生成，原稿会保留");
  },
  "record-results": el => {
    const c = S.workspace.creations.find(x => x.id === el.dataset.id);
    if (!c) return;
    const r = c.results || {};
    S.resultsSession = {id:c.id, key:workspaceKey(), period:"lifetime", published:c.tracking?.published_at ?? null, expected:r.recorded_at ?? null, snapshots:{...r.windows, lifetime:r}};
    const age = c.tracking?.status === "published" ? (Date.now() - Date.parse(c.tracking.published_at)) / 3600000 : -1;
    const periods = Object.entries(RESULT_WINDOWS).map(([key,label]) =>
      `<option value="${key}" ${key !== "lifetime" && !(age >= WINDOW_HOURS[key]) ? "disabled" : ""}>${key === "lifetime" ? label : "发布后 " + label}</option>`).join("");
    modal("记录发布效果", `<form id="results-form"><label class="field"><span>统计截至</span><select id="result-window">${periods}</select></label>${infoTip("如何填写观察期","按所选时点填写当时的累计值。发布满相应时长后可填固定观察期。未知留空，确实没有填 0。有效咨询指目标客户提出具体需求。")}<div class="result-fields">${Object.entries(RESULT_FIELDS).map(([key,label]) => `<label class="field"><span>${label}</span><input type="number" id="result-${key}" min="0" max="1000000000" step="${key === "spend" ? "0.01" : "1"}" value="${r[key] ?? ""}" placeholder="未记录"></label>`).join("")}</div><label class="field"><span>客户追问（这篇共用，可选）</span><textarea id="result-note" maxlength="1000" rows="2" placeholder="记录客户原话和场景，隐去联系方式。">${esc(r.note || "")}</textarea></label><button type="submit" class="btn primary full">保存本次记录</button></form>`);
  },
  "user-ledger": async (el) => {
    const rows = await api("/api/admin/ledger?user_id=" + el.dataset.id);
    modal(
      "用户积分流水",
      `<div class="table-wrap"><table><thead><tr><th>说明</th><th>变动</th><th>时间</th></tr></thead><tbody>${rows.map((r) => `<tr><td>${esc(r.description)}</td><td>${r.amount}</td><td>${date(r.created_at)}</td></tr>`).join("")}</tbody></table></div>`,
      true,
    );
  },
  "filter-favorites": () => {
    S.onlyFavorites = !S.onlyFavorites;
    render();
  },
  "cancel-task": async (el) => {
    await post("/api/tasks/cancel", { id: el.dataset.id });
    await refresh();
    render();
    toast("任务已取消，冻结积分已退回");
  },
  "intake-answer": () => {
    const value = ($("#intake-answer")?.value || "").trim();
    if (!value) {
      toast("请填写回答，或选择跳过");
      return;
    }
    finishIntake({ answer: value });
  },
  "intake-skip": () => {
    if (S.intakeAsk) S.intakeSkipped[intakeKey(S.intakeAsk.id)] = true;
    finishIntake({ skip: true });
  },
  close: () => {
    if (S.intakeResolve) {
      // 直接关闭追问弹窗视为跳过，同一问题不再重复打断
      if (S.intakeAsk) S.intakeSkipped[intakeKey(S.intakeAsk.id)] = true;
      finishIntake({ skip: true });
      return;
    }
    close();
  },
  menu: () => $(".sidebar").classList.toggle("open"),
  projects: projectsModal,
  discover: () => navigate("discover"),
  refresh: async () => {
    await refresh();
    if (S.page === "admin") S.admin = await api("/api/admin");
    if (S.page === "credits") S.ledger = await api("/api/credits");
    render();
    toast("内容已更新");
  },
  help: () =>
    modal(
      "从业务资料，到能用的文案",
      `<p class="subtext">1. 选这次想要的结果：更多人看到、咨询或下单。</p><p class="subtext">2. 粘贴或上传业务资料，点击「帮我写好」。</p><p class="subtext">3. 核对提示，复制正文发布；需要时打开配图建议和评论回复。</p><p class="subtext">4. 发布后记录浏览、有效咨询和订单，下次创作会参考你的真实结果。</p>`,
    ),
  account: () => {
    const user=S.boot.user;
    const pending=user.live_access===false || user.live_access===0;
    const access=user.demo_account?'<p class="notice">演示身份不能开通真实服务。请退出后使用自己的邮箱登录或注册。</p>':pending?
      `<p class="notice">开通真实服务时会清零此前未经验证的赠送积分，管理员可重新调整积分。</p>${S.mail?`<form id="verify-access-form"><label class="field"><span>邮箱验证码</span><div class="code-row"><input id="verify-access-code" inputmode="numeric" maxlength="6" autocomplete="one-time-code" required><button class="btn secondary small" type="button" data-action="send-access-code">发送验证码</button></div></label><button class="btn primary" type="submit">验证邮箱并开通</button></form>`:'<p class="hint">邮件服务尚未启用，请联系管理员开通真实服务。</p>'}`:'<p class="hint">账号已开通真实服务。</p>';
    modal("账号与工作空间",`<p class="subtext">${esc(user.email)}</p>${access}<div class="actions">${button("项目设置", "project-settings", "secondary", "settings")}${button("我的模型平台", "personal-model-platforms", "secondary", "settings")}${button("退出其他设备", "logout-others", "secondary", "logout")}${button(user.demo_account ? "登录 / 注册" : "退出账号", "logout", "secondary", "logout")}</div>`);
  },
  "logout-others": async () => {
    await post('/api/auth/logout-others', {});
    close(); toast('其他设备已退出');
  },
  "send-access-code": async el => {
    const key=workspaceKey(),email=S.boot.user.email;
    el.disabled=true;
    try {
      await post('/api/auth/code',{email,purpose:'verify'});
      if(key===workspaceKey())toast('验证码已发送，请查看账号邮箱');
    } finally {if(key===workspaceKey())el.disabled=false;}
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
  "project-settings": () => {
    const project=S.boot.projects.find(p=>p.id===S.project);
    modal("项目设置", `<form id="project-settings-form">${field("项目名称", "settings-project-name", project.name)}<label class="field"><span>项目介绍</span><textarea id="settings-project-description" maxlength="2000" rows="3">${esc(project.description || "")}</textarea></label><button class="btn primary full" type="submit">保存设置</button></form>`);
  },
  logout: async () => {
    await post("/api/auth/logout", {});
    close();
    drafts.clearUser(S.boot.user.id);
    editStore.clearUser(S.boot.user.id);
    S.watching = null; S.busy = false; S.workspaceKey = null;
    S.boot = null;
    location.hash = "login";
    S.ledger = null;
    S.admin = S.adminOverview = S.adminCostRoute = S.adminFinance = S.financeRange = null;
    S.adminError = "";
    S.adminTab = "overview";
    await loadPublic();
    login();
  },
  demo: async () => {
    await post("/api/auth/demo", {});
    await bootstrap();
    S.page = "discover"; location.hash = "discover";
    render();
  },
  "toggle-login": () => login(S.loginReset ? false : !S.loginRegister),
  forgot: () => login(false, true),
  "send-code": async (el) => {
    const email = $("#email").value.trim();
    if (!email) {
      $("#login-error").textContent = "请先填写邮箱";
      return;
    }
    el.disabled = true;
    try {
      await post("/api/auth/code", {
        email,
        purpose: S.loginReset ? "reset" : "register",
      });
      toast(
        S.loginReset
          ? "如果该邮箱已注册，验证码已发送，请查看邮箱"
          : "验证码已发送，请查看邮箱",
      );
      let left = 60;
      const tick = () => {
        if (!el.isConnected) return;
        el.textContent = left > 0 ? `${left} 秒后重发` : "重新发送";
        el.disabled = left > 0;
        if (left-- > 0) setTimeout(tick, 1000);
      };
      tick();
    } catch (e) {
      el.disabled = false;
      $("#login-error").textContent = e.message;
    }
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
  "save-source": async (el) => {
    const s = S.workspace.sources.find((s) => s.id === el.dataset.id);
    await mutate("/api/sources/" + s.id, "PATCH", { saved: !s.saved });
    toast(s.saved ? "已移出参考收藏" : "已保存到参考收藏");
  },
  "source-creations": () => {
    S.creationSource = S.detail;
    S.page = "creations";
    location.hash = "creations";
    render();
  },
  stage: (el) => {
    S.stage = el.dataset.stage;
    render();
  },
  "results-import": resultImportModal,
  "results-template": () => {
    const q = new URLSearchParams({project_id:S.project,account_id:$("#import-account").value,platform:$("#import-platform").value});
    const a = document.createElement("a"); a.href = "/api/results/template?" + q; a.download = "daolook-results.csv"; a.click();
  },
  publish: (el) => {
    S.trackId = el.dataset.id;
    const t = S.workspace.creations.find(c=>c.id===S.trackId)?.tracking || {};
    const stamp = t.published_at ? new Date(t.published_at) : new Date();
    const local = new Date(stamp.getTime() - stamp.getTimezoneOffset()*60000).toISOString().slice(0,16);
    S.publishSession = {key:workspaceKey(), original:t, local};
    const accs = accounts();
    modal(t.status === "published" ? "发布信息" : "标记为已发布",
      `<form id="publish-form">${accs.length ? `<label class="field"><span>发布账号</span><select id="publish-account"><option value="">不指定</option>${accs.map(a=>`<option value="${esc(a.id)}" ${a.id===t.account_id?"selected":""}>${esc(a.name)}</option>`).join("")}</select></label><label class="field"><span>平台作品 ID（导入效果时使用）</span><input id="publish-post" value="${esc(t.post_id || "")}" maxlength="128" pattern="[a-zA-Z0-9_\\-]+" autocomplete="off"></label><label class="field"><span>作品流量类型</span><select id="publish-traffic">${Object.entries(TRAFFIC_LABELS).map(([k,v])=>`<option value="${k}" ${k===(t.traffic_type || "unknown")?"selected":""}>${v}</option>`).join("")}</select></label>` : '<p class="hint">如需按账号导入效果，请先在项目资料中添加账号。</p>'}<label class="field"><span>发布时间</span><input type="datetime-local" id="publish-time" value="${local}"></label><button class="btn primary full" type="submit">${t.status==="published"?"保存发布信息":"确认已发布"}</button></form>`);
  },
  unpublish: async (el) => {
    await track(el.dataset.id, { status: "draft" });
    toast("已撤回为待发布");
  },
  "check-item": async (el) => {
    const c = S.workspace.creations.find((x) => x.id === el.dataset.id);
    const checklist = { ...(c.tracking.checklist || {}), [el.dataset.key]: el.checked };
    await track(el.dataset.id, { checklist });
  },
  "create-again": async (el) => {
    await startCreate(el.dataset.id);
  },
  "prepare-reference": async el => {
    if (el.dataset.workspace !== workspaceKey()) return;
    close();
    S.entry = "single";
    S.entryText = el.dataset.url;
    S.transcript = "";
    await navigate("discover");
    $("#reference")?.focus();
  },
  "open-source": async (el) => {
    if (el.closest?.(".dialog")) close();
    await openSource(el.dataset.id);
  },
  "original-again": async (el) => {
    await startOriginal(el.dataset.id);
  },
  "all-creations": () => {
    S.creationSource = null;
    render();
  },
  copy: async (el) => {
    const c = S.workspace.creations.find((c) => c.id === el.dataset.id);
    await navigator.clipboard.writeText(
      [c.data.title, c.data.body, (c.data.tags || []).map((t) => "#" + t).join(" ")].filter(Boolean).join("\n\n"),
    );
    toast("内容已复制");
  },
  "save-creation": async (el) => {
    const c = S.workspace.creations.find((c) => c.id === el.dataset.id);
    await mutate("/api/creations/" + c.id, "PATCH", { saved: !c.saved });
    toast(c.saved ? "已取消收藏" : "稿件已收藏");
  },
  "delete-creation": (el) => {
    S.deleteId = el.dataset.id;
    modal(
      "删除这条稿件？",
      '<p class="subtext">只删除当前稿件，同批其他稿件和参考拆解会保留。已完成任务的积分不退回。</p><div class="actions">' +
        button("删除稿件", "confirm-delete", "danger", "trash") +
        button("保留稿件", "close") +
        "</div>",
    );
  },
  "confirm-delete": async () => {
    await mutate("/api/creations/" + S.deleteId, "DELETE", {});
    close();
    toast("这条稿件已删除");
  },
  cover: (el) => coverStudio(el.dataset.id),
  "cover-style": async (el) => {
    S.coverBrief.style = el.dataset.style;
    $$(".cover-option").forEach(b => b.setAttribute("aria-pressed", String(b === el)));
    $("#cover-points-field").hidden = S.coverBrief.style !== "method";
    await previewCover();
  },
  "cover-thumbnail": el => {
    const small = $("#cover-preview").classList.toggle("thumbnail");
    el.setAttribute("aria-pressed", String(small));
  },
  "cover-png": (el) => exportCover(el.dataset.id, "png"),
  "cover-jpg": (el) => exportCover(el.dataset.id, "jpg"),
  "edit-cover": (el) => {
    const image = S.workspace.images.find((i) => i.id === el.dataset.id);
    return coverStudio(image.creation_id, image.data.brief);
  },
  "generate-cover": async (el) => {
    if (S.imageUploading) throw new Error("图片正在上传，请完成后再保存");
    el.disabled = true;
    try {
      const workspace = workspaceKey(), creation = S.coverId, seq = coverPreviewSequence;
      const brief = await readCoverBrief();
      if (!el.isConnected || workspace !== workspaceKey() || creation !== S.coverId || seq !== coverPreviewSequence) return;
      const r = await post(
        "/api/cover",
        body({ creation_id: creation, brief }),
      );
      close();
      toast("封面生成中…");
      await poll(r.task_ids, async () => {
        render();
        toast("封面已生成，显示在对应稿件下方");
      });
    } catch (e) {
      el.disabled = false;
      throw e;
    }
  },
  "export-csv": () => download("csv"),
  "export-xlsx": () => download("xlsx"),
  "new-asset": () => assetModal(),
  "edit-asset": async (el) => {
    const key=workspaceKey(),row=await api('/api/assets/'+el.dataset.id+'?project_id='+S.project);
    if(key!==workspaceKey())return;
    Object.assign(S.workspace.assets.find(a=>a.id===row.id),row);assetModal(row.id);
  },
  "load-workspace": loadMoreWorkspace,
  "refine-asset": async (el) => {
    const key = workspaceKey();
    const r = await post(`/api/assets/${el.dataset.id}/facts`, body({}));
    if (key !== workspaceKey()) return;
    toast("正在重新整理这份资料的要点…");
    await poll(r.task_ids, async () => {
      if (workspaceKey() !== key) return;
      await refresh();
      toast("结构化要点已更新");
    });
  },
  "older-tasks": async () => {
    const key=workspaceKey(),list=S.tasks,last=list[list.length-1];if(!last)return;
    const rows=await api('/api/tasks?before='+encodeURIComponent(last.created_at)+'&before_id='+last.id);
    if(key!==workspaceKey() || S.tasks!==list)return;
    const ids=new Set(list.map(row=>row.id));list.push(...rows.filter(row=>!ids.has(row.id)));S.tasksEnd=rows.length<100;render();
  },
  "older-ledger": async () => {
    const key=workspaceKey(),list=S.ledger,last=list[list.length-1];if(!last)return;
    const rows=await api('/api/credits?before='+encodeURIComponent(last.created_at)+'&before_id='+last.id);
    if(key!==workspaceKey() || S.ledger!==list)return;
    const ids=new Set(list.map(row=>row.id));list.push(...rows.filter(row=>!ids.has(row.id)));S.ledgerEnd=rows.length<200;render();
  },
  "older-audit": async () => {
    const key=workspaceKey(),list=S.admin.audit,last=list[list.length-1];if(!last)return;
    const rows=await api('/api/admin/audit?before='+encodeURIComponent(last.created_at)+'&before_id='+last.id);
    if(key!==workspaceKey() || S.admin?.audit!==list)return;
    const ids=new Set(list.map(row=>row.id));list.push(...rows.filter(row=>!ids.has(row.id)));S.auditEnd=rows.length<100;render();
  },
  "delete-asset": (el) => {
    S.deleteAsset = el.dataset.id;
    modal(
      "删除项目资料？",
      `<p class="subtext">后续创作将无法选择这份资料，已有稿件保持不变。删除后可在保留期内从「最近删除」恢复。</p><div class="actions">${button("删除资料", "confirm-delete-asset", "danger", "trash")}${button("取消", "close")}</div>`,
    );
  },
  "confirm-delete-asset": async () => {
    await mutate("/api/assets/" + S.deleteAsset, "DELETE", {});
    close();
    toast("资料已删除");
  },
  "asset-trash": async () => {
    const key = workspaceKey();
    const rows = await api('/api/assets/trash?project_id=' + encodeURIComponent(S.project));
    if (key !== workspaceKey()) return;
    modal('最近删除', `<p class="subtext">资料在临时资料保留期内可以恢复，并继续占用存储额度。</p>${rows.length ? rows.map(r => `<div class="asset-card"><strong>${esc(r.name)}</strong> <small>${date(r.deleted_at)}</small> ${button('恢复', 'restore-asset', 'secondary small', 'refresh', `data-id="${r.id}"`)}</div>`).join('') : '<p class="hint">没有可恢复的资料。</p>'}`);
  },
  "restore-asset": async el => {
    await mutate('/api/assets/' + el.dataset.id + '/restore', 'POST', {});
    close(); toast('资料已恢复');
  },
  "save-temporary": async () => {
    await post(
      "/api/assets",
      body({
        name: $("#temporary-name").value || "临时创作资料",
        kind: "其他",
        content: S.temporary,
      }),
    );
    S.temporary = "";
    close();
    await refresh();
    render();
    toast("临时资料已保存");
  },
  "task-result": async (el) => {
    const t = S.tasks.find((t) => t.id === el.dataset.id),
      r = JSON.parse(t.result);
    if (t.kind.startsWith("remake_") && r.remake_id) await openRemake(r.remake_id);
    else if (t.kind === "analyze" && r.pending_references?.length) showReferenceCandidates(r.source_ids || [], r.pending_references);
    else if (t.kind === "analyze" && r.source_ids?.length === 1)
      await openSource(r.source_ids[0]);
    else if(t.kind==="search") {await navigate("overseas-ideas");}
    else if (['original','create','cover'].includes(t.kind)) {
      const key=workspaceKey();
      let source=r.brief_id;
      let ids=r.creation_ids || (r.creation_id?[r.creation_id]:[]);
      if(t.kind==='cover' && r.image_id) {
        const image=await ensureWorkspaceItem('images',r.image_id);
        if(key!==workspaceKey())return;
        if(image)ids=[image.creation_id];
      }
      for(const id of ids) {
        const creation=await ensureCreationContext(id,true);
        if(key!==workspaceKey())return;
        source ||= creation?.source_id;
      }
      await navigate("creations");
      if(key!==workspaceKey())return;
      S.creationSource=source || null;render();
    }
    else await navigate(t.kind === "analyze" ? "discover" : "creations");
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
function download(format) {
  if (!S.workspace.creations.length) {
    toast("先生成稿件，再导出内容");
    return;
  }
  const a = document.createElement("a");
  a.href = "/api/export?project_id=" + S.project + "&format=" + format;
  a.download = "DAOLOOK." + format;
  a.click();
  toast("正在导出全部有效稿件");
}
document.addEventListener("click", async (e) => {
  const el = e.target.closest("button,a[data-action]");
  if (!el) return;
  try {
    if (el.dataset.action) {
      e.preventDefault();
      await actions[el.dataset.action]?.(el);
    } else if (el.dataset.page) await navigate(el.dataset.page);
    else if (el.dataset.entry) {
      S.entryText = $("#reference")?.value || "";
      S.entry = el.dataset.entry;
      render();
      $("#reference")?.focus();
    } else if (el.dataset.filter) {
      S.filter = el.dataset.filter;
      render();
    } else if (el.dataset.source) await openSource(el.dataset.source);
    else if (el.dataset.project) {
      S.project = el.dataset.project;
      localStorage.setItem("daolook-project", S.project);
      S.detail = null;
      S.ledger = null;
      close();
      await refresh();
      await navigate("discover");
    } else if (el.dataset.direction) {
      S.direction = el.dataset.direction;
      $$(".direction").forEach((b) => b.classList.toggle("active", b === el));
    } else if (el.dataset.adminTab) {
      await selectAdminTab(el.dataset.adminTab);
      if (S.page === "admin" && S.adminTab === el.dataset.adminTab) {
        $("#admin-nav-" + S.adminTab)?.focus();
      }
    }
  } catch (error) {
    toast(error.message);
    el.disabled = false;
  }
});
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const submit = e.target.querySelector("[type=submit]");
  try {
    if (e.target.id === "cost-search-form") {
      const search = e.target.elements.query.value.trim();
      return await reloadCostLevel({page:1, search, focusId:"cost-search-query"});
    }
    if (e.target.id === "draft-editor") return await saveDraftEdit();
    if (e.target.id === "analyze-form") return await startAnalyze();
    if (e.target.id === "create-form") return await startCreate();
    if (e.target.id === "original-form") return await startOriginal();
    if (submit) submit.disabled = true;
    switch (e.target.id) {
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
      case "rm-source-form": await rmBeginCreate(false); break;
      case "rm-actor-form": await rmSaveActor(); break;
      case "rm-actor-select": await rmPrepareBoard(); break;
      case "verify-access-form": {
        const key=workspaceKey();
        await post('/api/auth/verify',{code:$('#verify-access-code').value.trim()});
        if(key!==workspaceKey())return;
        close();await refresh();render();toast('邮箱已验证，真实服务已开通');break;
      }
      case "admin-access-form": {
        const key=workspaceKey();
        await post('/api/admin/access',{user_id:S.accessUser,preserve_balance:$('#preserve-live-balance').checked});
        if(key!==workspaceKey())return;
        close();await refresh();S.admin=await api('/api/admin');
        if(key!==workspaceKey())return;
        render();toast('真实服务已开通');break;
      }
      case "overseas-filter-form":
        readOverseasFilters();S.overseasMessage="";await loadOverseasIdeas();break;
      case "overseas-form":
        await startOverseas();break;
      case "overseas-collect-form": {
        const key=S.overseasCollectKey;
        await post("/api/overseas/ideas",body({url:$("#collect-overseas-url").value,title:$("#collect-overseas-title").value,category:$("#collect-overseas-category").value,summary:$("#collect-overseas-summary").value}));
        if(key!==workspaceKey())return;
        close();S.overseasFilters={query:"",category:"",platform:"all",saved:true};await loadOverseasIdeas();toast("已收集到当前项目的海外收藏");break;
      }
      case "question-form": {
        const session=S.questionEdit;
        if(!session || session.key!==workspaceKey())break;
        await post("/api/questions"+(session.id?"/"+session.id:""),body({observation:questionValues("question-edit")}));
        if(session.key!==workspaceKey())break;
        toast("问题记录已保存，后续创作自动参考相关记录");
        await questionLibrary();
        break;
      }
      case "results-form": {
        const session = S.resultsSession;
        if (!session || session.key !== workspaceKey()) break;
        const results = { note: $("#result-note").value };
        for (const key of Object.keys(RESULT_FIELDS)) {
          const value = $(`#result-${key}`).value;
          if (value !== "") results[key] = Number(value);
        }
        await post("/api/results/" + session.id, body({results, window:session.period, expected_updated_at:session.expected, expected_published_at:session.published}));
        if (session.key !== workspaceKey() || S.resultsSession !== session) break;
        S.resultsSession = null;
        close();
        await refresh();
        render();
        toast("效果已记录");
        break;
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
      case "login-form":
        const loginResult = await post(
          "/api/auth/" +
            (S.loginReset ? "reset" : S.loginRegister ? "register" : "login"),
          {
            email: $("#email").value,
            password: $("#password").value,
            code: $("#code")?.value.trim() || "",
            totp: $("#totp")?.value.trim() || "",
          },
        );
        if (loginResult.login_required) { login(false, false); toast("密码已重置，请使用动态验证码登录"); break; }
        S.loginReset = false;
        await bootstrap();
        S.page = "discover";
        location.hash = "discover";
        render();
        break;
      case "project-settings-form": {
        await api('/api/projects/'+S.project,{method:'PATCH',body:JSON.stringify({name:$('#settings-project-name').value,description:$('#settings-project-description').value})});
        close();await refresh();render();toast('项目设置已保存');break;
      }
      case "project-form": {
        const r = await post("/api/projects", {
          name: $("#project-name").value,
        });
        S.project = r.id;
        localStorage.setItem("daolook-project", S.project);
        close();
        await refresh();
        await navigate("discover");
        toast("新项目已创建");
        break;
      }
      case "asset-form": {
        const data = {
          name: $("#asset-name").value,
          kind: $("#asset-kind").value,
          content: $("#asset-content").value,
        };
        if (S.editAsset)
          await mutate("/api/assets/" + S.editAsset, "PATCH", data);
        else await post("/api/assets", body(data));
        close();
        await refresh();
        render();
        toast("项目资料已保存");
        break;
      }
      case "results-import-form":
        return await submitResultImport(e.target);
      case "publish-form": {
        const session = S.publishSession;
        if (!session || session.key !== workspaceKey()) return;
        const time = $("#publish-time").value;
        await track(S.trackId, {
          status: "published",
          account_id: $("#publish-account")?.value || "",
          post_id: $("#publish-post")?.value.trim() || "",
          traffic_type: $("#publish-traffic")?.value || "unknown",
          expected_tracking: session.original.updated_at ?? null,
          published_at: session.original.published_at && time===session.local ? session.original.published_at : time ? new Date(time).toISOString() : undefined,
        });
        close();
        toast("发布信息已保存");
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
        await refresh();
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
        await refresh();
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
    if ($("#login-error")) $("#login-error").textContent = error.message;
    else showFormError(e.target, error.message);
  } finally {
    if (submit) submit.disabled = false;
  }
});
document.addEventListener("input", (e) => {
  if (e.target.id === "reference") {
    S.entryText = e.target.value;
    const cost = $("#entry-cost");
    if (cost)
      cost.textContent = analyzeEstimate();
  }
  const observationField = /^(original|create)-question-(text|source|context|reference|occurred_on)$/.exec(e.target.id || "");
  if (observationField) {
    if(observationField[1]==="original") { (S.original.observation ||= {})[observationField[2]]=e.target.value; saveDraft(); }
    else (S.observation ||= {})[observationField[2]]=e.target.value;
  }
  if (e.target.id === "transcript") S.transcript = e.target.value;
  if (e.target.id === "create-feedback-account") S.feedbackAccount = e.target.value;
  if (e.target.id === "create-goal") S.goal = e.target.value;
  if (e.target.id === "requirements") S.requirements = e.target.value;
  if (e.target.id === "temporary") S.temporary = e.target.value;
  const originalField = {
    "original-goal": "goal",
    "original-feedback-account": "feedback_account_id",
    "original-platform": "platform",
    "original-topic": "topic",
    "original-keyword": "keyword",
    "original-requirements": "requirements",
    "original-temporary": "temporary",
  }[e.target.id];
  if (originalField) S.original[originalField] = e.target.value;
  if (e.target.name === "original-asset")
    S.original.assets = selectedAssetIDs("original-asset",S.original.assets);
  if (originalField || e.target.name === "original-asset") {
    saveDraft();
    const summary=$('.original-assets')?.previousElementSibling;
    if(summary) summary.textContent=`使用已保存的资料（已选 ${S.original.assets.length} 份）`;
  }
});
async function fileText(f) {
  if (!/\.(docx|pdf|doc)$/i.test(f.name)) return f.text();
  const data = await new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.onerror = () => reject(new Error("文件读取失败"));
    r.readAsDataURL(f);
  });
  toast("正在提取文件文字…");
  const r = await post("/api/extract", { name: f.name, data });
  toast("已提取文字，请核对后保存");
  return r.text;
}
async function uploadProjectPhotos(input) {
  const files = [...input.files];
  if (!files.length) return;
  if (S.imageUploading) throw new Error("图片正在上传，请稍后");
  if (files.length > 6) throw new Error("一次最多上传 6 张图片");
  for (const f of files) {
    if (!["image/png", "image/jpeg", "image/webp"].includes(f.type))
      throw new Error("只支持 PNG、JPEG 或 WebP 图片");
    if (f.size > 2 * 1024 * 1024) throw new Error("每张图片最大 2 MB");
  }
  const isOriginal = input.id === "original-photo-file";
  const forPalette = input.id === "cover-palette-file";
  const isCover = input.id === "cover-photo-file" || forPalette,
    project = S.project;
  const creation = S.coverId;
  if (!isCover && !isOriginal) {
    S.requirements = $("#requirements").value;
    S.temporary = $("#temporary").value;
    S.selectedAssets = selectedAssetIDs("asset",S.selectedAssets);
  }
  S.imageUploading = true;
  input.disabled = true;
  const submitted = [];
  try {
    toast("正在上传图片…");
    for (const f of files) {
      const content = await new Promise((resolve, reject) => {
        const r = new FileReader();
        r.onload = () => resolve(r.result);
        r.onerror = () => reject(new Error("无法读取图片"));
        r.readAsDataURL(f);
      });
      const img = new Image();
      img.src = content;
      try {
        await img.decode();
      } catch {
        throw new Error("图片损坏或无法解码，请重新选择");
      }
      const result = await post("/api/assets", {
        project_id: project,
        name: f.name,
        kind: "图片",
        content,
      });
      submitted.push({ ...result, name: f.name, kind: "图片", content });
    }
  } finally {
    S.imageUploading = false;
    input.disabled = false;
    input.value = "";
    if (project === S.project && submitted.length) {
      S.workspace.assets.push(...submitted);
      if (isCover && input.isConnected && S.coverId === creation) {
        for (const a of submitted) {
          for (const select of [$("#cover-asset"), $("#cover-palette-source")]) {
            select.append(new Option(a.name, a.id));
          }
        }
        $(forPalette ? "#cover-palette-source" : "#cover-asset").value = submitted.at(-1).id;
        await previewCover();
      } else if (isOriginal) {
        S.original.assets.push(...submitted.map((a) => a.id));
        saveDraft();
        render();
      } else if (!isCover) {
        S.selectedAssets.push(...submitted.map((a) => a.id));
        render();
      }
      toast(
        forPalette ? "配色参考图已保存到项目" : `已保存 ${submitted.length} 张图片到项目${isCover ? "并用于封面" : "，已选入本次创作"}`,
      );
    }
  }
}
document.addEventListener("change", async (e) => {
  const importForm = e.target.closest?.("#results-import-form");
  if (importForm) resetImport(importForm);
  const feedbackField = /^(original|create|overseas)-(feedback-account|platform|goal)$/.exec(e.target.id);
  if (feedbackField) {
    const prefix = feedbackField[1], label = $("#" + prefix + "-feedback-count");
    if (label) label.textContent = feedbackCount($("#" + prefix + "-feedback-account").value,
      $("#" + prefix + "-platform")?.value || sourceOf(S.detail)?.platform, $("#" + prefix + "-goal").value);
  }
  try {
    if (e.target.id === "result-window") {
      const session = S.resultsSession;
      if (!session || session.key !== workspaceKey()) return;
      const current = session.snapshots[session.period] || {};
      const keys = Object.keys(RESULT_FIELDS);
      if (keys.some(k => String(current[k] ?? "") !== $(`#result-${k}`).value)) {
        e.target.value = session.period;
        return toast("先保存已修改的数据，再切换观察期");
      }
      session.period = e.target.value;
      const snapshot = session.snapshots[session.period] || {};
      keys.forEach(k => { $(`#result-${k}`).value = snapshot[k] ?? ""; });
      return;
    }
    if (e.target.dataset.action === "check-item")
      return await actions["check-item"](e.target);
    if (["creation-photo-file", "cover-photo-file", "cover-palette-file", "original-photo-file"].includes(e.target.id))
      return await uploadProjectPhotos(e.target);
    if (e.target.id === "source-kind-filter") {
      S.sourceKind = e.target.value;
      render();
    }
    if (e.target.id === "format-filter") {
      S.contentFormat = e.target.value;
      render();
    }
    if (e.target.id === "platform-filter") {
      S.platform = e.target.value;
      render();
    }
    if (e.target.id === "sort-filter") {
      S.sort = e.target.value;
      render();
    }
    if (e.target.id === "original-file") {
      const f = e.target.files[0];
      if (!f) return;
      if (f.size > 2 * 1024 * 1024) throw new Error("文件最大支持 2 MB");
      const project = S.project;
      const text = await fileText(f);
      if (S.project !== project) return;
      S.original.temporary = [S.original.temporary, text].filter(Boolean).join("\n\n");
      saveDraft();
      render();
      toast("资料已读入，可直接生成");
      return;
    }
    if (e.target.id === "asset-file" || e.target.id === "temporary-file") {
      const f = e.target.files[0];
      if (!f) return;
      if (f.size > 2 * 1024 * 1024) throw new Error("文件最大支持 2 MB");
      if (e.target.id === "temporary-file") {
        const key=workspaceKey(); const text=await fileText(f);
        if(key !== workspaceKey() || !$('#temporary')) return;
        $("#temporary").value = text; S.temporary = text;
      } else {
        if (!$("#asset-name").value) $("#asset-name").value = f.name;
        if (f.type.startsWith("image/")) {
          const reader = new FileReader();
          reader.onload = () => {
            $("#asset-content").value = reader.result;
            $("#asset-kind").value = "图片";
          };
          reader.readAsDataURL(f);
        } else $("#asset-content").value = await fileText(f);
      }
    }
  } catch (error) {
    toast(error.message);
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    close();
    $(".sidebar")?.classList.remove("open");
  }
  if (e.key === "Tab" && $(".dialog")) {
    const nodes = $$(
      ".dialog button,.dialog input,.dialog select,.dialog textarea,.dialog a",
    ).filter((n) => !n.disabled && n.offsetParent !== null);
    if (!nodes.length) return;
    if (e.shiftKey && document.activeElement === nodes[0]) {
      nodes.at(-1).focus();
      e.preventDefault();
    } else if (!e.shiftKey && document.activeElement === nodes.at(-1)) {
      nodes[0].focus();
      e.preventDefault();
    }
  }
});
document.addEventListener("keydown", (e) => {
  const tab = e.target.closest?.("[role=tab]");
  if (!tab || !tab.closest(".entry-tabs")) return;
  if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
  e.preventDefault();
  const tabs = $$(".entry-tabs [role=tab]");
  const i = tabs.indexOf(tab);
  const next = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
  S.entryText = $("#reference")?.value || "";
  S.entry = next.dataset.entry;
  render();
  $(`.entry-tabs [data-entry="${next.dataset.entry}"]`)?.focus();
});
window.addEventListener("hashchange", () => {
  if (!S.boot) return;
  const hash = location.hash.slice(1);
  if (hash === "admin" || (hash.startsWith("admin/") && Object.hasOwn(adminTabs, hash.slice(6)))) {
    const tab = hash.slice(6) || "overview";
    if (S.page !== "admin" || S.adminTab !== tab) navigate("admin", tab).catch(error=>toast(error.message));
  } else if (/^remakes\/[a-f0-9]{32}$/.test(hash)) {
    const id = hash.slice(8);
    if (S.page !== "remakes" || remakeState().target !== id) openRemake(id);
  } else if (hash === "remakes" && S.page === "remakes" && remakeState().target) {
    openRemake("");
  } else if (hash.startsWith("detail/")) {
    openSource(hash.slice(7)).catch(error=>toast(error.message));
  } else if (pageNames[hash] && S.page !== hash) navigate(hash);
});
(async () => {
  try {
    await loadPublic();
    try {
      await bootstrap();
    } catch (error) {
      if (error.message !== "请先登录") throw error;
      if (S.publicMode === "demo" && location.hash !== "#login") {
        await post("/api/auth/demo", {});
        await bootstrap();
      } else {
        return login();
      }
    }
    const hash = location.hash.slice(1);
    if (hash.startsWith("admin/") && Object.hasOwn(adminTabs, hash.slice(6))) {
      S.page="admin";
      S.adminTab=hash.slice(6);
    } else if (/^remakes\/[a-f0-9]{32}$/.test(hash)) {
      await openRemake(hash.slice(8));
    } else if (hash.startsWith("detail/")) {
      await openSource(hash.slice(7));
    } else if (pageNames[hash]) S.page = hash;
    render();
    if (hash === "remakes") await openRemake("");
    if (["credits","admin","overseas-ideas"].includes(S.page)) await navigate(S.page, S.adminTab);
    const pending = S.tasks.filter(
      (t) => !["SUCCEEDED", "PARTIAL", "FAILED", "CANCELLED"].includes(t.state),
    );
    if (pending.length)
      poll(
        pending.map((t) => t.id),
        async () => toast("后台任务已完成"),
      );
  } catch (error) {
    $("#app").innerHTML =
      `<div class="boot"><span class="brand">DAOLOOK</span><p>${esc(error.message)}</p><a class="btn primary" href="/">重新连接</a></div>`;
  }
})();
