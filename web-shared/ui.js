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
  "cover-overlay": "M4 2h16v20H4zM4 13h16M7 16h10M7 19h6",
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

function showFormError(form, message) {
  let error = form?.querySelector('.form-error');
  if (!error && form) { error=document.createElement('p');error.className='inline-error form-error';error.setAttribute('role','alert');form.prepend(error); }
  if(error) {error.textContent=message;error.tabIndex=-1;error.focus();} else toast(message);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  let result;
  try { result = await response.json(); } catch { throw new Error(response.status === 429 ? '操作太频繁，请稍后再试' : '服务暂时未响应，请稍后重试；已提交任务可在任务记录查看'); }
  if (!response.ok) {
    const error = new Error(result.error || (response.status === 429 ? "操作太频繁，请稍后再试" : "请求失败，请稍后重试"));
    error.status = response.status;
    throw error;
  }
  return result;
}
const post = (path, data) =>
  api(path, { method: "POST", body: JSON.stringify(data) });

function toast(message) {
  $("#toast").textContent = message;
  $("#toast").classList.add("show");
  clearTimeout(window.toastTimer);
  window.toastTimer = setTimeout(
    () => { $("#toast").classList.remove("show"); $("#toast").textContent = ""; },
    3600,
  );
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

function empty(title, text, action = "") {
  return `<div class="empty">${icon("spark")}<h3>${title}</h3><p>${text}</p>${action}</div>`;
}
function button(label, action, style = "secondary", ic = "", attrs = "") {
  return `<button class="btn ${style}" data-action="${action}" ${attrs}>${ic ? icon(ic) : ""}${label}</button>`;
}

// Secondary help is opt-in; native details supports keyboard and touch.
function infoTip(label, text) {
  return `<details class="info-tip"><summary aria-label="${esc(label)}"><span aria-hidden="true">ⓘ</span></summary><span class="info-tip-content">${esc(text)}</span></details>`;
}
function heading(title, description = "", right = "") {
  return `<div class="heading"><div><h1>${title}</h1>${description ? `<p>${description}</p>` : ""}</div>${right}</div>`;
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

function field(label, id, value = "", type = "text") {
  return `<label class="field"><span>${label}</span><input id="${id}" type="${type}" value="${esc(value)}" ${type === "number" ? 'min="0" step="any"' : ""}></label>`;
}

function modal(title, content, wide = false) {
  S.editSession = null;
  S.modalFocus = document.activeElement;
  $("#overlay").innerHTML =
    `<div class="overlay"><section class="dialog ${wide ? "wide" : ""}" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="dialog-head"><h2>${title}</h2><button class="close" data-action="close" aria-label="关闭">${icon("close")}</button></div>${content}</section></div>`;
  const dialog = $(".dialog");
  setTimeout(() => {
    if (dialog?.isConnected && !dialog.contains(document.activeElement)) {
      dialog.querySelector("input:not([type=hidden]), textarea, button")?.focus();
    }
  }, 30);
}
function close() {
  S.editSession = null;
  $("#overlay").innerHTML = "";
  S.modalFocus?.focus();
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    close();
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
