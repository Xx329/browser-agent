"use strict";

const $ = (id) => document.getElementById(id);
const goal = $("goal");
const entryUrl = $("entry-url");
const timeline = $("timeline");
const initialTimeline = timeline.cloneNode(true);
const terminal = new Set(["COMPLETED", "FAILED", "STOPPED", "TIMEOUT", "UNSAFE"]);
const statusNames = {
  CREATED: "准备中", RUNNING: "运行中", STOPPING: "正在停止", COMPLETED: "已完成",
  FAILED: "未完成", TIMEOUT: "已超时", STOPPED: "已停止", UNSAFE: "已暂停",
};
const errorMessages = {
  BROWSER_START_FAILED: "无法启动 Chromium。请先安装 Playwright 浏览器。",
  NAVIGATION_FAILED: "无法打开网页，请检查网址和网络连接。",
  NAVIGATION_TIMEOUT: "网页加载超时，请检查网址后重试。",
  BROWSER_CRASH: "浏览器会话中断，请重新运行任务。",
  MODEL_ERROR: "模型请求失败，请检查模型配置或服务状态。",
  PAGE_STATE_MISMATCH: "网页证据不足，暂时无法验证答案。",
  TASK_TIMEOUT: "任务超时，已结束运行。",
  AGENT_LOOP: "检测到重复浏览，已停止本次任务。",
  TASK_UNRESOLVED: "浏览步骤已用完，暂未找到答案。",
  UNSAFE_ACTION: "下一步操作超出了当前任务的授权范围。",
  INVALID_ARGUMENT: "请检查起始网址和任务内容。",
};
const actionNames = {
  NAVIGATE: "打开网页", CLICK: "点击控件", TYPE: "填写信息", SELECT: "选择选项",
  SCROLL: "滚动网页", BACK: "返回上一页", WAIT: "等待网页更新",
};

let config = {
  modelConfigured: false, demoGoal: goal.value, demoPath: "/demo/admissions",
};
let mode = "demo";
let liveDraft = { goal: "", url: "" };
let viewedTask = null;
let activeId = null;
let sending = false;
let pollTimer = null;
let historyRequest = 0;
let latestAnnouncement = "";

async function request(path, options = {}) {
  const response = await fetch(path, { cache: "no-store", ...options });
  const body = await response.json();
  if (!response.ok) {
    const error = new Error(body.error || "工作台请求失败，请重试。");
    error.status = response.status;
    throw error;
  }
  return body;
}

function newElement(tag, text, className = "") {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function safeUrl(raw) {
  if (!raw) return null;
  try {
    const url = new URL(raw, location.origin);
    return ["http:", "https:"].includes(url.protocol) ? url : null;
  } catch {
    return null;
  }
}

function setError(message = "") {
  $("form-error").textContent = message;
  $("form-error").hidden = !message;
}

function setNotice(text) {
  const dot = newElement("span", "", "status-dot");
  $("mode-note").replaceChildren(dot, document.createTextNode(text));
}

function updateComposer() {
  const busy = sending || Boolean(activeId);
  const ownRun = activeId && viewedTask?.id === activeId;
  goal.readOnly = mode === "demo" || busy;
  entryUrl.readOnly = mode === "demo" || busy;
  $("run-task").disabled = busy || (mode === "live" && !config.modelConfigured);
  $("run-label").textContent = busy ? "任务运行中" : mode === "demo" ? "运行示例" : "开始任务";
  $("stop-task").hidden = !ownRun;
  $("stop-task").disabled = viewedTask?.status === "STOPPING";
  $("stop-task").textContent = viewedTask?.status === "STOPPING" ? "正在停止" : "停止任务";
  for (const button of document.querySelectorAll("[data-mode]")) {
    button.disabled = busy;
    button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
  }
  $("load-demo").disabled = busy;
  setNotice(mode === "demo" ? "示例无需模型密钥" : config.modelConfigured
    ? "模型已配置，网页观察会发送给模型"
    : "自定义任务需要配置模型");
}

function switchMode(next, focus = false) {
  if (activeId || sending) return;
  if (mode === "live") liveDraft = { goal: goal.value, url: entryUrl.value };
  mode = next;
  viewedTask = null;
  goal.value = mode === "demo" ? config.demoGoal : liveDraft.goal;
  goal.placeholder = "例如：查找招生简章中的申请截止时间，并给出原文。";
  entryUrl.value = mode === "demo" ? new URL(config.demoPath, location.origin).href : liveDraft.url;
  setError();
  render(null);
  selectTab("log");
  if (focus) (mode === "demo" ? $("run-task") : goal).focus();
}

function selectTab(tab, focus = false) {
  for (const key of ["log", "result"]) {
    const selected = key === tab;
    const button = $("tab-" + key);
    button.setAttribute("aria-selected", String(selected));
    button.tabIndex = selected ? 0 : -1;
    $("panel-" + key).hidden = !selected;
    if (selected && focus) button.focus();
  }
}

function render(task) {
  const previous = viewedTask;
  viewedTask = task;
  updateComposer();
  renderStatus(task);
  renderPreview(task);
  renderTimeline(task);
  renderResult(task);
  if (task && terminal.has(task.status)
      && (task.id !== previous?.id || task.status !== previous?.status)) {
    selectTab(task.status === "COMPLETED" ? "result" : "log");
    if (previous?.id === task.id && matchMedia("(max-width: 670px)").matches) {
      document.querySelector(".activity-panel").scrollIntoView({
        behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
        block: "nearest",
      });
    }
  }
}

function renderStatus(task) {
  const name = statusNames[task?.status] || "待运行";
  const badge = $("task-status");
  badge.dataset.status = !task ? "idle" : task.status === "COMPLETED" ? "completed"
    : task.status === "STOPPED" ? "idle" : terminal.has(task.status) ? "failed" : "running";
  badge.replaceChildren(newElement("i"), document.createTextNode(name));
  if (latestAnnouncement !== name) {
    latestAnnouncement = name;
    $("status-announcement").textContent = "任务状态：" + name;
  }
}

function renderPreview(task) {
  const isDemo = !task && mode === "demo";
  const screenshot = task?.previewVersion ? "/api/tasks/" + task.id
    + "/preview?v=" + task.previewVersion : null;
  const image = $("page-preview");
  const demo = $("demo-preview");
  demo.hidden = !isDemo;
  image.hidden = !screenshot;
  $("browser-empty").hidden = Boolean(isDemo || screenshot);
  if (screenshot && image.getAttribute("src") !== screenshot) image.src = screenshot;
  if (!screenshot) image.removeAttribute("src");

  const pageUrl = safeUrl(task?.pageUrl || (isDemo ? config.demoPath : null));
  const link = $("open-page");
  link.hidden = !pageUrl;
  if (pageUrl) link.href = pageUrl.href;
  const caption = task?.pageTitle || (isDemo ? "栖山设计学院 · 招生首页" : "等待浏览器读取网页");
  $("browser-address").textContent = pageUrl ? pageUrl.href : caption;
  $("preview-kind").textContent = isDemo ? "示例站点" : "浏览截图";
  $("page-caption").textContent = caption;
  $("page-indicator").textContent = task?.previewVersion ? "第 " + task.previewVersion + " 次观察"
    : task ? statusNames[task.status] : "等待任务";
  $("browser-empty-label").textContent = task?.pageUrl ? "暂时无法显示本次网页截图。"
    : "浏览器启动后，页面预览会显示在这里。";
}

function mark(icon, title, detail, tone = "") {
  const item = newElement("li");
  item.dataset.tone = tone;
  const info = newElement("div");
  info.append(newElement("strong", title));
  if (detail) info.append(newElement("small", detail));
  item.append(newElement("span", icon, "timeline-mark"), info);
  return item;
}

function renderTimeline(task) {
  const caption = $("timeline-caption");
  const empty = $("timeline-empty");
  if (!task) {
    caption.hidden = mode !== "demo";
    caption.textContent = "示例任务将执行以下步骤";
    empty.hidden = mode === "demo";
    timeline.replaceChildren(...(mode === "demo" ? [...initialTimeline.cloneNode(true).children] : []));
    return;
  }
  empty.hidden = true;
  caption.hidden = false;
  caption.textContent = "已执行 " + task.steps + " 步浏览操作";
  const rows = [];
  for (const event of task.events || []) {
    if (event.event === "task_started") {
      rows.push(mark("·", "启动 Chromium", "已创建任务会话", "done"));
    } else if (event.event === "action") {
      const success = event.success;
      let title = actionNames[event.action] || "执行浏览操作";
      if (task.mode === "demo" && event.action === "NAVIGATE") {
        title = event.target?.endsWith("/graduate") ? "打开研究生招生简章" : "打开学院招生首页";
      }
      rows.push(mark(success ? "✓" : "!", title, success ? event.target
        : errorMessages[event.error] || "这一步暂未完成。", success ? "done" : "error"));
    } else if (event.event === "observation") {
      rows.push(mark("✓", "读取网页内容", "已采集 " + event.text_length + " 字及 "
        + event.control_count + " 个可交互控件", "done"));
    } else if (event.event === "origin_blocked" || event.event === "action_blocked") {
      rows.push(mark("!", "已暂停当前操作", errorMessages.UNSAFE_ACTION, "error"));
    }
  }
  if (task.status === "COMPLETED") {
    rows.push(mark("✓", "核对证据并返回答案", "可在任务结果中查看出处和原文", "done"));
  } else if (task.status === "STOPPED") {
    rows.push(mark("·", "任务已停止", "已结束浏览器会话"));
  } else if (terminal.has(task.status)) {
    rows.push(mark("!", statusNames[task.status], errorMessages[task.error] || "任务暂未完成，请检查后重试。", "error"));
  } else {
    rows.push(mark("", statusNames[task.status] || "正在准备", "正在等待浏览器返回"));
  }
  timeline.replaceChildren(...rows);
}

function renderResult(task) {
  const show = task?.status === "COMPLETED" && Boolean(task.answer);
  $("result-content").hidden = !show;
  $("result-empty").hidden = show;
  if (!show) {
    $("result-empty").textContent = task && terminal.has(task.status) && task.status !== "STOPPED"
      ? errorMessages[task.error] || "这次没有找到可验证的结果。"
      : task?.status === "STOPPED" ? "任务已停止。"
        : "任务完成后，答案和网页原文会显示在这里。";
    return;
  }
  $("answer").replaceChildren(...task.answer.split(/(（[^（）\n]{1,16}）)/u).map((part) =>
    part.startsWith("（") && part.endsWith("）")
      ? newElement("span", part, "answer-qualifier")
      : document.createTextNode(part)));
  $("sources").replaceChildren(...(task.sources || []).map((source) => {
    const article = newElement("article", "", "source-card");
    const url = safeUrl(source.url);
    const title = newElement(url ? "a" : "strong", (source.title || "查看原网页") + (url ? " ↗" : ""));
    if (url) {
      title.href = url.href;
      title.target = "_blank";
      title.rel = "noreferrer";
    }
    article.append(title, newElement("blockquote", source.excerpt));
    return article;
  }));
}

function schedulePoll(delay = 320) {
  clearTimeout(pollTimer);
  const id = activeId;
  if (!id) return;
  pollTimer = setTimeout(async () => {
    try {
      const task = await request("/api/tasks/" + id);
      if (activeId !== id) return;
      if (terminal.has(task.status)) activeId = null;
      if (viewedTask?.id === id) render(task);
      else updateComposer();
      if (activeId) schedulePoll();
    } catch (error) {
      if (activeId !== id) return;
      if (error.status === 404) {
        activeId = null;
        setError("没有找到正在运行的任务。");
        render(null);
      } else {
        schedulePoll(1200);
      }
    }
  }, delay);
}

async function startTask(event) {
  event.preventDefault();
  if (sending || activeId) return;
  sending = true;
  setError();
  updateComposer();
  try {
    const task = await request("/api/tasks", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode, goal: goal.value, url: entryUrl.value }),
    });
    activeId = task.id;
    render(task);
    selectTab("log");
    schedulePoll();
  } catch (error) {
    setError(error.message || "暂时无法启动任务，请重试。");
  } finally {
    sending = false;
    updateComposer();
  }
}

async function stopTask() {
  const id = activeId;
  if (!id) return;
  $("stop-task").disabled = true;
  try {
    const task = await request("/api/tasks/" + id + "/stop", { method: "POST" });
    if (activeId !== id) return;
    if (terminal.has(task.status)) activeId = null;
    if (viewedTask?.id === id) render(task);
    schedulePoll(90);
  } catch (error) {
    setError(error.message || "暂时无法停止任务。");
    updateComposer();
  }
}

async function loadHistory() {
  const list = $("history-list");
  const current = ++historyRequest;
  list.replaceChildren(newElement("p", "正在读取任务记录…", "detail-empty"));
  if (!$("history-dialog").open) $("history-dialog").showModal();
  try {
    const jobs = await request("/api/tasks");
    if (current !== historyRequest) return;
    if (!jobs.length) {
      list.replaceChildren(newElement("p", "运行过的任务会显示在这里。", "detail-empty"));
      return;
    }
    list.replaceChildren(...jobs.map((job) => {
      const item = newElement("button", "", "history-item");
      item.type = "button";
      const time = new Date(job.createdAt).toLocaleTimeString("zh-CN", { hour12: false });
      item.append(newElement("strong", job.goal), newElement("small", statusNames[job.status] + " · " + time));
      item.addEventListener("click", async () => {
        try {
          const task = await request("/api/tasks/" + job.id);
          $("history-dialog").close();
          render(task);
          if (!terminal.has(task.status) && !activeId) {
            activeId = task.id;
            updateComposer();
            schedulePoll();
          }
        } catch (error) {
          list.replaceChildren(newElement("p", error.message, "detail-empty"));
        }
      });
      return item;
    }));
  } catch (error) {
    list.replaceChildren(newElement("p", error.message, "detail-empty"));
  }
}

for (const button of document.querySelectorAll("[data-mode]")) {
  button.addEventListener("click", () => switchMode(button.dataset.mode, true));
}
for (const tab of ["log", "result"]) {
  const button = $("tab-" + tab);
  button.addEventListener("click", () => selectTab(tab));
  button.addEventListener("keydown", (event) => {
    if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      selectTab(event.key === "Home" ? "log" : event.key === "End" ? "result"
        : tab === "log" ? "result" : "log", true);
    }
  });
}
$("task-form").addEventListener("submit", startTask);
$("stop-task").addEventListener("click", stopTask);
$("load-demo").addEventListener("click", () => switchMode("demo", true));
$("workspace-nav").addEventListener("click", () => $("workspace").scrollIntoView());
$("history-nav").addEventListener("click", loadHistory);
$("help-nav").addEventListener("click", () => $("help-dialog").showModal());
$("copy-answer").addEventListener("click", async () => {
  const button = $("copy-answer");
  try {
    await navigator.clipboard.writeText($("answer").textContent);
    button.textContent = "已复制";
  } catch {
    button.textContent = "复制失败";
  }
  setTimeout(() => { button.textContent = "复制"; }, 1100);
});
$("page-preview").addEventListener("error", () => {
  $("page-preview").hidden = true;
  $("browser-empty").hidden = false;
});

switchMode("demo");
request("/api/config").then((data) => {
  config = data;
  if (mode === "demo" && !activeId && !sending && !viewedTask) switchMode("demo");
  else updateComposer();
}).catch(() => setError("无法连接本地服务，请确认工作台服务已启动。"));
request("/api/tasks").then(async (jobs) => {
  const running = jobs.find((job) => !terminal.has(job.status));
  if (!running || sending || activeId || viewedTask) return;
  const task = await request("/api/tasks/" + running.id);
  if (activeId || sending || viewedTask) return;
  if (!terminal.has(task.status)) activeId = task.id;
  render(task);
  schedulePoll();
}).catch(() => {});
