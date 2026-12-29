import {initModelProxy} from "./model-proxy.js";
import {initUsage} from "./usage.js";
import {initModels} from "./models.js";
import {libraryDialogs} from "./library-ui.js";
import {initAccess} from "./api-access.js";
import {t, displayName, isEnglish, localError} from "./i18n.js";
import {brandImage, brandTitle} from "./branding.js";
import {initSettings} from "./settings.js";
import {initAccount} from "./account.js";
import {storageKey, apiFetch, can} from "./session.js";

const $ = selector => document.querySelector(selector);
const icons = {
  logout: '<path d="M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5M9 12h12m-5-5 5 5-5 5"/>',
  network: '<rect x="9" y="3" width="6" height="6" rx="1"/><rect x="2" y="16" width="6" height="5" rx="1"/><rect x="16" y="16" width="6" height="5" rx="1"/><path d="M12 9v3M5 16v-4h14v4"/>',
  chart: '<path d="M3 3v18h18M8 15v-4m5 4V5m5 10V8"/>',
  sliders: '<path d="M3 7h4m5 0h9M3 17h9m5 0h4"/><circle cx="9.5" cy="7" r="2.5"/><circle cx="14.5" cy="17" r="2.5"/>',
  gear: '<path d="M10 2h4l.6 2.6 1.9.9L19 4.4l2.4 3.3-1.8 2 .3 2.2 2.1 1.5-1.3 3.9-2.8-.2-1.6 1.5-.2 2.8-4 .6-1.3-2.5-2-.6-2.3 1.4-3-2.8 1.2-2.5-.7-2.1-2.4-1.1.7-4 2.7-.5 1.4-1.6.1-2.3Z" transform="rotate(10 12 12)"/><circle cx="12" cy="12" r="3.3"/>',
  palette: '<path d="M12 3a9 9 0 1 0 0 18c1 0 1.8-1 .9-2.4-1-1.7-.4-3.6 2.2-3.6h2.2c5 0 5.6-12-5.3-12Z"/><circle cx="7.5" cy="11" r=".7"/><circle cx="11" cy="7.5" r=".7"/><circle cx="16" cy="9" r=".7"/>',
  person: '<circle cx="12" cy="8" r="4"/><path d="M4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2"/>',
  layers: '<path d="m2 7 10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5"/>',
  group: '<circle cx="9" cy="8" r="3.6"/><path d="M2 20v-1a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v1M16 5a3.5 3.5 0 0 1 0 6.6M18 14a5 5 0 0 1 4 5v1"/>',
  mail: '<rect x="2.5" y="4.5" width="19" height="15" rx="3"/><path d="m4 7 8 6 8-6"/>',
  globe: '<circle cx="12" cy="12" r="9.5"/><ellipse cx="12" cy="12" rx="4.2" ry="9.5"/><path d="M3 12h18"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.8"/><path d="m16 16 5 5"/>',
  panel: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>',
  plus: '<path d="M5 12h14M12 5v14"/>',
  code: '<path d="m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16"/>',
  edit: '<path d="m15 5 4 4M4 20l4.5-1L21 6.5a2.8 2.8 0 0 0-4-4L4.5 15Z"/>',
  refresh: '<path d="M4 11a8 8 0 0 1 14-4l2 3M20 4v6h-6m6 3a8 8 0 0 1-14 4l-2-3m0 6v-6h6"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
  folder: '<path d="M3 8V6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 10h18"/>',
  upload: '<path d="M12 16V3m-5 5 5-5 5 5M4 14v4q0 2 2 2h12q2 0 2-2v-4"/>',
  history: '<path d="M3 11a9 9 0 1 1 2 7M3 5v6h5M12 7v5l3 2"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.6 2.6 0 1 1 4 2.2Q12 12 12 13.5m0 3.2h.01"/>',
  key: '<path d="M13 13a5.8 5.8 0 1 0-2-2l-8 8v2h4v-3h3v-2ZM16.7 7.3h.01" />',
  summary: '<path d="M14 20H6a2 2 0 0 1-2-2V5q0-2 2-2h8l5 5v3M14 3v5h5M8 9h2M8 13h4M18 13q.5 3.5 4 4-3.5.5-4 4-.5-3.5-4-4 3.5-.5 4-4Z"/>',
  list: '<path d="M10 6h10M10 12h10M10 18h10M4 5l1 1.3L7 4M4 12l1 1.3L7 11M4 19l1 1.3L7 18"/>',
  compare: '<rect x="3" y="4" width="7" height="16" rx="1.5"/><rect x="14" y="4" width="7" height="16" rx="1.5"/><path d="M5.7 8h1.6M16.7 8h1.6"/>',
  bookmark: '<path d="M6 3h12a1 1 0 0 1 1 1v17l-7-4-7 4V4a1 1 0 0 1 1-1ZM12 7v6m-3-3h6"/>',
  library: '<path d="M4 4v16M8 4v16M12 7v13m3-15 5 14"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  up: '<path d="M12 20V4m-7 7 7-7 7 7"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  eye: '<path d="M2 12C7 2 17 2 22 12 17 22 7 22 2 12Z"/><circle cx="12" cy="12" r="3"/>',
  hide: '<path d="m3 3 18 18M2 12q2-4 5-5m3-2q8-1 12 7l-2 3m-3 3Q8 22 2 12"/>',
  file: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9ZM14 3v6h6M8 13h8M8 17h6"/>',
  chat: '<path d="M20 5q1 1 1 3v8a3 3 0 0 1-3 3H9l-6 3V7q0-3 3-3h12q1 0 2 1Z"/>',
  trash: '<path d="M4 6h16M9 6V3h6v3m3 0-.7 13q-.1 2-2 2H8.7q-1.9 0-2-2L6 6m4 4v7m4-7v7"/>',
  check: '<path d="m5 12 5 5 10-10"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/>',
  copy: '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M15 5V4a1 1 0 0 0-1-1H5a2 2 0 0 0-2 2v9a1 1 0 0 0 1 1h1"/>'
};

function icon(element, name) {
  // Only static icon paths enter the HTML parser. All document and model text uses text nodes.
  element.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + icons[name] + '</svg>';
  return element;
}
document.querySelectorAll("[data-icon]").forEach(el => icon(el, el.dataset.icon));

function el(tag, cls = "", text = "") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}
function button(label, name, action, cls = "icon-btn") {
  const btn = icon(el("button", cls), name);
  btn.type = "button";
  btn.title = label;
  btn.setAttribute("aria-label", label);
  btn.onclick = action;
  return btn;
}
let toastTimer;
function notify(message) {
  const toast = $("#toast"), notice = $("#library-notice");
  const target = $("#preferences").open && !$("#libraries").hidden ? notice : toast;
  toast.hidden = notice.hidden = true;
  target.textContent = message;
  target.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => target.hidden = true, 5000);
}
function readStorage(store, key, fallback) {
  try { return JSON.parse(window[store].getItem(storageKey(key))) ?? fallback; }
  catch { return fallback; }
}

const input = $("#question");
const stage = $("#stage");
const smallScreen = matchMedia("(max-width: 800px)");
const openSettings = initSettings({$, dismissSide});
const closeAccountMenu = initAccount(openSettings);
const models = initModels({notify, icon, openSettings});
const listAllowed = ["search","edit","delete"].some(can);
const canCompose = listAllowed || can("chat") || can("upload");
$(".library").hidden = !listAllowed && !can("upload");
const upload = $("#upload");
upload.hidden = !can("upload");
$("#prompts").hidden = !can("chat");
$("#composer").hidden = !canCompose;
$("#composer-hint").hidden = !canCompose;
for (const control of document.querySelectorAll("#composer [data-allow]")) {
  control.hidden = !can(control.dataset.allow);
}
if (!can("upload")) input.placeholder = can("chat") ? t("输入问题") : t("输入检索内容");
if (!can("chat") && can("upload") && !can("search")) input.placeholder = t("输入笔记内容");
if (!canCompose) $("#welcome h1").textContent = t("欢迎使用知识库");
let threads = readStorage("localStorage", "zhiye.threads", []);
let docs = [], selected = null, current = null, running = null, uploading = false;
let savingNote = false;
const notePrefix = /^(?:记住|remember)[ \t　]*[：:]/i;
const managePrefix = /^(修改|忘掉|change|forget)[ \t　]*[：:]|^忘掉我的/i;
let libraries = [], libraryId = null, range = [], byLibrary = new Map();
const permits = action => libraries.find(lib => lib.id === libraryId)?.rights.includes(action);
const searchRange = () => selected ? [libraryId] : range;
let created;
try {
  created = sessionStorage.getItem("createdLibrary");
  sessionStorage.removeItem("createdLibrary");
} catch { /* Tab storage may be disabled. */ }
let defaultRange = !created;
let loadVersion = 0;
const threadLibrary = thread => thread.library_id || "default";
const archived = () => current && threadLibrary(current) !== libraryId;
const documentsUrl = id => "/api/documents?library_id=" + encodeURIComponent(id);

export function canSwitchLanguage() {
  return !running && !uploading && !savingNote;
}
export function saveView() {
  try {
    sessionStorage.setItem(storageKey("damiao.return"), JSON.stringify({
      libraryId, selected, threadIndex:threads.indexOf(current)
    }));
  } catch { /* Language changes can still work without tab storage. */ }
}

async function request(url, options) {
  let response;
  try { response = await apiFetch(url, options); }
  catch (error) {
    if (error instanceof TypeError) throw new Error(t("未能连接知识库，请稍后重试。"));
    throw error;
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    if (error.detail === "model_key_unavailable") throw new Error(t("无法解密账号密钥，请联系管理员检查服务器上的主密钥。"));
    const friendly = {quota_exhausted:"Token 余额不足，请联系管理员增加额度。", model_not_allowed:"当前模型已停用，请选择其他模型。", library_not_allowed:"当前知识库已切换，请刷新后重试。", permission_denied:"你没有执行此操作的权限。"};
    if (Object.hasOwn(friendly, error.detail)) throw new Error(t(friendly[error.detail]));
    throw new Error(typeof error.detail === "string" ? localError(error.detail) : t("请求失败，请检查输入或稍后再试。"));
  }
  return response;
}

function toggleSide(open) {
  if (!open) closeAccountMenu();
  document.body.classList.toggle("expanded", open && smallScreen.matches);
  document.body.classList.toggle("collapsed", !open && !smallScreen.matches);
}
$("#open-side").onclick = () => toggleSide(true);
$("#close-side").onclick = $("#scrim").onclick = () => toggleSide(false);
smallScreen.onchange = () => {
  closeAccountMenu();
  document.body.classList.remove("expanded", "collapsed");
};
function dismissSide() { if (smallScreen.matches) toggleSide(false); }
document.querySelectorAll("[data-close]").forEach(b => b.onclick = () => b.closest("dialog").close());


async function refreshStatus() {
  const label = $("#status");
  try {
    const health = await (await request("/api/health")).json();
    models.update(health);
    if (libraries.some(lib => lib.active && lib.id !== health.active_library) && canSwitchLanguage()) {
      await loadDocuments();
    }
    const info = {loading:t("正在加载向量模型"), indexing:t("正在建立语义索引"), ready:t("语义与关键词混合检索"), sparse:t("向量模型暂不可用，使用关键词检索")};
    $("#diagnostics").textContent = t("Qdrant 已连接 · {status}", {status:info[health.embedding]});
    if (health.skipped_files) $("#diagnostics").textContent += " · " + t("已跳过文件数 {count}，点「重建索引」可检查原因", {count:health.skipped_files});
    label.textContent = health.embedding === "indexing" ? t("正在建立语义索引") : t("知识库在线");
    $(".connection .light").className = "light ok";
    $(".connection").title = info[health.embedding];
  } catch {
    label.textContent = t("知识库离线");
    $(".connection .light").className = "light bad";
    $("#diagnostics").textContent = t("无法连接知识库，请检查 Docker 服务。");
  }
}
function confirmAction(title, message, action, label = t("删除")) {
  $("#confirm-title").textContent = title;
  $("#confirm-message").textContent = message;
  $("#remove").textContent = label;
  $("#remove").classList.toggle("neutral", label === t("重建索引"));
  $("#remove").onclick = async () => {
    $("#confirm").close();
    try { await action(); } catch (error) { notify(error.message); }
  };
  $("#confirm").showModal();
}
function row(name, symbol, active, open, remove, detail, edit) {
  const container = el("div", "row" + (active ? " active" : ""));
  const item = button(name, symbol, open, "item");
  item.disabled = !open;
  const text = el("span", "", name);
  if (detail) text.append(el("small", "", detail));
  item.append(text);
  container.append(item);
  if (edit) container.append(button(t("查看和编辑 {name}", {name}), "edit", edit, "icon-btn edit"));
  if (remove) container.append(button(t("删除 {name}", {name}), "trash", remove));
  return container;
}

function showScope(open) {
  $("#options").hidden = !open;
  $("#scope").setAttribute("aria-expanded", String(open));
}
$("#scope").onclick = () => showScope($("#options").hidden);
document.addEventListener("click", e => { if (!e.target.closest(".scope-control")) showScope(false); });
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !$("dialog[open]")) { showScope(false); dismissSide(); }
});

const {viewDocument, renderLibraries} = libraryDialogs({
  $, el, button, notify, request, confirmAction, refreshStatus,
  state: () => ({libraries, active:libraryId}), reload: loadDocuments, canSwitchLanguage
});
if ($("#model-proxy")) initModelProxy();
initUsage();
if (can("api") || can("personal_api")) initAccess({$, el, request, confirmAction, currentLibrary: () => libraryId});

function chooseScope(id) {
  selected = id;
  showScope(false);
  dismissSide();
  drawDocuments();
  input.focus();
}
function drawScope() {
  const lib = libraries.find(item => item.id === libraryId);
  $(".scope-control").hidden = !libraries.length;
  const doc = docs.find(item => item.id === selected);
  if (!doc && selected !== "chat") selected = null;
  const scopeName = selected === "chat" ? t("直接对话") : doc ? displayName(doc.filename) :
    range.length > 1 ? t("{count} 个知识库", {count:range.length}) : displayName(lib?.name || "默认知识库");
  $("#scope span").textContent = $("#scope").title = scopeName;
  icon($("#scope i"), doc ? "file" : selected === "chat" ? "chat" : "library");
  $("#search").hidden = !permits("search") || selected === "chat";
  $("#save-note").hidden = !permits(doc ? "edit" : "upload");
  $("#save-note").title = doc ? t("追加到 {name}", {name:scopeName}) : t("存入 {name}", {name:lib?.name || ""});
  upload.hidden = !permits("upload");
  const menu = $("#options"), filter = el("input", "field"), rows = el("div");
  filter.type = "search";
  filter.placeholder = t("搜索知识库或文档");
  filter.setAttribute("aria-label", filter.placeholder);
  menu.replaceChildren(filter, rows);
  function pick(item, id, ids = [item.id]) {
    if (running || savingNote || uploading) return;
    libraryId = item.id;
    defaultRange = false;
    range = ids;
    docs = byLibrary.get(item.id) || [];
    if (archived()) {
      const draft = input.value;
      showThread(null);
      input.value = draft;
    }
    chooseScope(id);
    syncSend();
  }
  function render() {
    rows.replaceChildren();
    const q = filter.value.trim().toLowerCase();
    for (const item of libraries) {
      const name = displayName(item.name);
      const matches = name.toLowerCase().includes(q);
      const children = (byLibrary.get(item.id) || []).filter(d => matches || d.filename.toLowerCase().includes(q));
      if (!matches && !children.length) continue;
      const line = el("div", "scope-line"), box = el("input");
      box.type = "checkbox";
      box.checked = !selected && range.includes(item.id);
      box.disabled = !item.rights.includes("search") || (box.checked && range.length === 1);
      box.setAttribute("aria-label", name);
      box.onchange = () => {
        const ids = selected ? [] : range.filter(id => id !== item.id && libraries.find(l => l.id === id)?.rights.includes("search"));
        if (box.checked) ids.push(item.id);
        pick(libraries.find(l => l.id === ids[0]), null, ids);
        showScope(true);
      };
      const label = button(name, "folder", () => pick(item, null), item.id === libraryId ? "active" : "");
      label.append(el("span", "", name));
      const expand = el("button", "scope-expand", "›");
      expand.type = "button";
      expand.setAttribute("aria-label", name);
      const group = el("div", "scope-docs");
      group.hidden = !q && item.id !== libraryId;
      expand.hidden = !children.length;
      expand.onclick = () => { group.hidden = !group.hidden; expand.setAttribute("aria-expanded", String(!group.hidden)); };
      expand.setAttribute("aria-expanded", String(!group.hidden));
      line.append(box, label, expand);
      rows.append(line, group);
      for (const d of children) {
        const child = button(d.filename, "file", () => pick(item, d.id), selected === d.id ? "active" : "");
        child.append(el("span", "", displayName(d.filename)));
        group.append(child);
      }
    }
    if (!rows.children.length) rows.append(el("div", "no-match", t("没有匹配的内容")));
    if (!q && can("chat")) {
      const chat = button(t("直接对话"), "chat", () => chooseScope("chat"));
      chat.append(el("span", "", t("直接对话")));
      rows.append(chat);
    }
  }
  filter.onkeydown = e => { if (e.key === "Enter") e.preventDefault(); };
  filter.oninput = render;
  render();
  return scopeName;
}
function drawDocuments() {
  const active = libraries.find(lib => lib.id === libraryId);
  if (active && ["search","edit","delete"].some(permits)) active.count = docs.length;
  $("#library-name").textContent = displayName(active?.name || "默认知识库");
  $("#count").textContent = docs.length;
  $("#count").hidden = !listAllowed;
  if (!$("#libraries").hidden && can("libraries")) renderLibraries();
  const scopeName = drawScope();
  $("#hint").textContent = selected === "chat" ? t("直接与模型对话，本轮不检索知识库") :
    !scopeName || !docs.length ? t("输入问题，基于当前知识库获取回答。") :
    selected ? t("提问时将检索《{name}》，点击引用可查看原文", {name:scopeName}) :
    t("回答会标注引用，点击引用可查看原文。");
  if (!selected && range.length > 1 && permits("upload")) $("#hint").textContent = $("#save-note").title;
  if (!canCompose) $("#hint").textContent = t("请联系管理员开通所需权限。");
  else if (!can("chat")) $("#hint").textContent = can("search") ? t("输入关键词，查找知识库中的原文。") : t("输入笔记内容");
  if (docs.length < 4) $("#doc-filter").value = "";
  $(".doc-filter").hidden = docs.length < 4;
  drawRows();
}
function passageCount(count) {
  return t(count === 1 ? "1 个片段" : "{count} 个片段", {count});
}
function drawRows() {
  const query = $("#doc-filter").value.trim().toLowerCase();
  const visible = docs.filter(d => displayName(d.filename).toLowerCase().includes(query));
  $("#documents").replaceChildren(...visible.map(d => row(displayName(d.filename), d.kind === "note" ? "list" : "file", false,
    permits("search") || permits("edit") ? () => viewDocument(d) : null,
    permits("delete") ? () => removeDocument(d) : null, (d.recovered ? t("旧版恢复") : d.size < 1024 ? d.size + " B" : (d.size / 1024).toFixed(1) + " KB") + " · " + passageCount(d.chunks),
    permits("edit") ? () => viewDocument(d) : null
  )));
  if (query && !visible.length) $("#documents").append(el("div", "no-match", t("没有匹配的内容")));
}
function removeDocument(doc) {
  confirmAction(t("删除这份内容？"), t("将删除「{name}」的本地源文件及其索引。历史对话中的回答和引用仍会保留。", {name:displayName(doc.filename)}), async () => {
    await request("/api/documents/" + doc.id + "?revision=" + encodeURIComponent(doc.revision), {method:"DELETE"});
    await loadDocuments();
    notify(t("已删除"));
  });
}
$("#doc-filter").oninput = drawRows;

async function loadDocuments(restore = null) {
  const version = ++loadVersion;
  const list = await (await request("/api/libraries")).json();
  const readable = list.filter(lib => lib.rights.includes("search")).map(lib => lib.id);
  const preferred = libraryId || created || restore?.libraryId;
  const next = range.filter(key => list.some(lib => lib.id === key));
  const id = list.find(lib => lib.id === preferred)?.id || list.find(lib => lib.active && readable.includes(lib.id))?.id || readable[0] || list[0]?.id;
  const groups = await Promise.all(list.map(async lib => [lib.id,
    lib.rights.some(p => ["search","edit","delete"].includes(p)) ? await (await request(documentsUrl(lib.id))).json() : []]));
  if (version !== loadVersion || savingNote) return;
  libraries = list;
  byLibrary = new Map(groups);
  if (defaultRange && readable.length) range = readable;
  else range = next.includes(id) ? next : id ? [id] : [];
  created = null;
  docs = byLibrary.get(id) || [];
  const changed = libraryId && id !== libraryId;
  libraryId = id;
  if (restore && restore.libraryId === id) {
    showThread(threads[restore.threadIndex] ?? null, restore);
  } else if (changed) {
    $("#doc-filter").value = "";
    const draft = input.value;
    showThread(null);
    input.value = draft;
  } else {
    drawDocuments();
    drawHistory();
  }
  syncSend();
}
function citation(source, i) {
  const node = el("div", "citation");
  node.append(el("b", "", "[" + (i + 1) + "] " + displayName(source.filename) + " · " + t("片段 {index}", {index:source.chunk_index})), source.text);
  return node;
}
$("#search").onclick = () => localSearch();
async function localSearch(action = "") {
  if (!permits("search")) return notify(t("你没有执行此操作的权限。"));
  if ($("#search").disabled) return;
  const draft = input.value.trim();
  const instruction = action ? draft.replace(managePrefix, "").trim() : draft;
  const editing = action === "修改" || action === "change";
  const change = editing && instruction.match(/^(.+?)(?:\s*(?:改为|改成|→)\s*|\s+to\s+)(.+)$/is);
  const question = change ? change[1] : instruction;
  if ([...question].length > 4000) return notify(t("检索内容不能超过 4000 字。"));
  if (!question) {
    input.focus();
    return notify(t("输入想查找的内容，无需 API Key 即可检索原文。"));
  }
  const library = libraryId, target = selected;
  $("#search").disabled = true;
  try {
    const result = await request("/api/search", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({question, library_id:library, library_ids:action ? [library] : searchRange(), document_ids:target && target !== "chat" ? [target] : null})
    });
    const matches = await result.json();
    if (libraryId !== library || target !== selected || input.value.trim() !== draft || $("dialog[open]")) return;
    const panel = $("#matches");
    panel.replaceChildren();
    if (action) {
      const seen = new Set();
      $("#searched").textContent = !matches.length ? t("当前范围内没有可操作的条目。") :
        editing ? t("选择要编辑的条目，确认后才会生效。") : t("选择要删除的条目，确认后才会生效。");
      for (const match of matches) {
        const doc = docs.find(d => d.id === match.document_id);
        if (!doc || seen.has(doc.id)) continue;
        seen.add(doc.id);
        const row = citation(match, seen.size - 1);
        const review = el("button", "review-action", editing ? t("查看并编辑") : t("检查删除项"));
        review.onclick = () => {
          $("#results").close();
          if (library !== libraryId) return;
          input.value = "";
          syncSend();
          if (editing) viewDocument(doc, change);
          else removeDocument(doc);
        };
        row.append(review);
        panel.append(row);
      }
    } else {
      $("#searched").textContent = t("「{question}」 · {count}", {question, count:passageCount(matches.length)});
      panel.append(...matches.map(citation));
    }
    $("#results").showModal();
    $("#results").scrollTop = 0;
  } catch (error) { notify(error.message); }
  finally { $("#search").disabled = false; }
};
function canUploadHere() {
  return permits("upload") && libraryId && !upload.disabled && $("#preferences").open && !$("#libraries").hidden && !$("#libraries").inert;
}
async function uploadFiles(files) {
  if (!canUploadHere() || !files.length) return;
  uploading = true;
  $("#library-notice").hidden = true;
  const library = libraryId;
  syncSend();
  const hint = $("#upload small");
  const initial = hint.textContent;
  let added = 0, dupes = 0;
  const errors = [];
  for (const [i, file] of files.entries()) {
    hint.textContent = t("正在导入 {index} / {count}", {index:i+1, count:files.length});
    try {
      if (!/^.+\.(txt|md|markdown)$/i.test(file.name.trim())) throw new Error(t("请上传 .txt、.md 或 .markdown 文件"));
      if (file.size > 5242880) throw new Error(t("文件不能超过 5 MB"));
      const data = new FormData();
      data.append("file", file);
      const doc = await (await request(documentsUrl(library), {method:"POST", body:data})).json();
      if (doc.duplicate) dupes++; else added++;
    } catch (e) { errors.push(file.name + " · " + e.message); }
  }
  uploading = false;
  syncSend();
  hint.textContent = initial;
  if ((added || dupes) && libraryId === library) { selected = null; $("#doc-filter").value = ""; }
  try { await loadDocuments(); } catch (error) { errors.push(error.message); }
  const stats = [added && t(added === 1 ? "已导入 1 份文档" : "已导入 {count} 份文档", {count:added}),
    dupes && t(dupes === 1 ? "已跳过 1 份重复文档" : "已跳过 {count} 份重复文档", {count:dupes}), errors[0]].filter(Boolean);
  notify(stats.join(isEnglish ? ", " : "，"));
  if (added) $("#documents").scrollTop = 0;
  refreshStatus();
}
$("#files").onchange = e => {
  const files = Array.from(e.target.files);
  e.target.value = "";
  uploadFiles(files);
};
upload.onclick = () => $("#files").click();
document.addEventListener("dragover", e => {
  if (!e.dataTransfer.types.includes("Files")) return;
  e.preventDefault();
  const allowed = upload.contains(e.target) && canUploadHere();
  e.dataTransfer.dropEffect = allowed ? "copy" : "none";
  upload.classList.toggle("dragging", allowed);
});
upload.addEventListener("dragleave", e => {
  if (!upload.contains(e.relatedTarget)) upload.classList.remove("dragging");
});
$("#libraries").addEventListener("settingsclose", () => {
  upload.classList.remove("dragging");
  $("#library-notice").hidden = true;
});
document.addEventListener("drop", e => {
  if (!e.dataTransfer.types.includes("Files")) return;
  e.preventDefault();
  upload.classList.remove("dragging");
  if (upload.contains(e.target)) uploadFiles([...e.dataTransfer.files]);
});

function saveHistory() {
  threads = threads.slice(0, 30);
  try { localStorage.setItem(storageKey("zhiye.threads"), JSON.stringify(threads)); }
  catch { notify(t("浏览器存储空间不足，最新对话仅在当前页面保留。")); }
  drawHistory();
}
function drawHistory() {
  $("#threads").replaceChildren(...threads.map(thread => row(thread.turns[0].question, "chat",
    thread === current, () => openThread(thread),
    () => confirmAction(t("删除这段对话？"), t("这会删除浏览器内保存的这段对话和引用，知识库中的文档不受影响。"), () => {
      threads = threads.filter(t => t !== thread);
      if (current === thread) openThread(null);
      saveHistory();
    }), threadLibrary(thread) === libraryId ? "" : displayName(libraries.find(lib => lib.id === threadLibrary(thread))?.name ||
      (can("libraries") ? t("原知识库已删除") : t("其他知识库")))
  )));
}
function openThread(thread) {
  showThread(thread);
}
function showThread(thread, restore = null) {
  if (running) running.abort();
  current = thread;
  selected = restore ? restore.selected : thread?.scope ?? null;
  $("#archived").hidden = !archived();
  $("#composer").hidden = !canCompose || !!archived();
  $("#chat-heading").textContent = thread ? thread.turns[0].question : t("新建对话");
  if (!restore) input.value = "";
  $("#conversation").replaceChildren();
  $("#welcome").hidden = !!thread;
  $("#conversation").hidden = !thread;
  for (const turn of thread?.turns || []) finishReply(addTurn(turn.question), turn);
  drawHistory();
  drawDocuments();
  syncSend();
  dismissSide();
  stage.scrollTop = stage.scrollHeight;
  if (!smallScreen.matches) input.focus();
}
$("#new").onclick = $("#resume-new").onclick = () => openThread(null);

function addTurn(question) {
  $("#welcome").hidden = true;
  $("#conversation").hidden = false;
  const answer = el("div", "answer");
  const mark = el("img");
  mark.alt = brandTitle();
  mark.src = brandImage();
  mark.classList.toggle("has-picture", mark.src.startsWith("data:"));
  const content = el("div");
  content.append(el("div", "waiting", t("正在检索…")));
  answer.append(mark, content);
  $("#conversation").append(el("div", "question", question), answer);
  return content;
}
function finishReply(content, turn) {
  const prose = el("div", "prose");
  const details = el("details");
  details.append(el("summary", "", t("检索原文") + " · " + passageCount(turn.sources.length)));
  const citations = turn.sources.map(citation);
  details.append(...citations);
  const pattern = /\[(\d{1,2})\]|\*\*([^*\n]+)\*\*|`([^`\n]+)`|^#{1,6} (.+)$/gm;
  let offset = 0;
  for (const match of turn.answer.matchAll(pattern)) {
    prose.append(turn.answer.slice(offset, match.index));
    const [, number, bold, code, title] = match;
    const source = citations[Number(number) - 1];
    if (number && source) {
      const link = el("button", "", number);
      link.title = t("查看引用 {number}", {number});
      link.onclick = () => {
        details.open = true;
        source.classList.add("flash");
        source.scrollIntoView({block:"center"});
        setTimeout(() => source.classList.remove("flash"), 1800);
      };
      prose.append(link);
    } else if (number) prose.append(match[0]);
    else prose.append(el(code ? "code" : "strong", "", bold || code || title));
    offset = match.index + match[0].length;
  }
  prose.append(turn.answer.slice(offset));
  content.replaceChildren(prose);
  if (citations.length) content.append(details);
  const actions = el("div", "reply-actions");
  actions.append(button(t("复制回答"), "copy", async () => {
    try { await navigator.clipboard.writeText(turn.answer); notify(t("已复制回答")); }
    catch { notify(t("无法访问剪贴板，请手动复制。")); }
  }, ""));
  content.append(actions);
}

async function saveNote() {
  const target = docs.find(d => d.id === selected);
  if (!permits(target ? "edit" : "upload")) return notify(t("你没有执行此操作的权限。"));
  if (running || uploading || savingNote) return;
  const draft = input.value;
  const text = draft.trim().replace(notePrefix, "").trim();
  if ([...text].length > 4000) return notify(t("每条笔记最多 4000 字，请分段保存或上传文档。"));
  if (!text) {
    if (!draft.trim()) input.value = t("记住：");
    syncSend();
    input.focus();
    return notify(t("请在「记住：」后输入要保存的内容。"));
  }

  const thread = current, library = libraryId;
  savingNote = true;
  syncSend();
  try {
    const url = target ? "/api/documents/" + target.id : "/api/notes";
    const body = {text, library_id:library};
    if (target) {
      const original = await (await request(url)).json();
      if (original.library_id !== library || original.revision !== target.revision) throw new Error(t("该文档已移动，请刷新知识库。"));
      Object.assign(body, {filename:original.filename, revision:original.revision, text:original.text + "\n\n" + text});
    }
    const response = await request(url, {
      method:target ? "PUT" : "POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)
    });
    const doc = await response.json();
    if (library !== libraryId) return notify(t("已保存到原知识库"));
    const unchanged = thread === current && input.value === draft;
    if (unchanged) input.value = "";
    if (["search","edit","delete"].some(permits)) docs = [doc, ...docs.filter(d => d.id !== doc.id)];
    byLibrary.set(library, docs);
    $("#doc-filter").value = "";
    drawDocuments();
    $("#documents").scrollTop = 0;
    notify(target ? t("已追加到 {name}", {name:target.filename}) : doc.duplicate ? t("知识库已有相同内容，已跳过重复保存") :
      selected ? t("已存入知识库，切换到「全部文档」即可检索") : t("已存入知识库，可在新对话中检索"));
    refreshStatus();
    if (unchanged) input.focus();
  } catch (error) {
    notify(error.message);
  } finally {
    savingNote = false;
    syncSend();
  }
}
$("#save-note").onclick = saveNote;

function syncSend() {
  const send = $("#send");
  const draft = input.value.trim();
  const command = !running && can("upload") && (notePrefix.test(draft) || (!can("chat") && !can("search")));
  const manage = !running && managePrefix.test(draft);
  $("#composer").classList.toggle("is-note", command || savingNote);
  $("#composer-hint").textContent = savingNote ? t("正在保存笔记…") :
    manage ? t("按 Enter 在本地查找候选项，确认后才会更改") :
    command ? t("按 Enter 存入知识库，保存时不调用模型") : t("回答由 AI 生成，请核对重要信息");
  if (!command && !savingNote && !manage && range.length > 1 && !selected && permits("upload")) {
    $("#composer-hint").textContent = $("#save-note").title;
  }
  $("#save-note").disabled = !!running || uploading || savingNote;
  upload.disabled = uploading || savingNote;
  $("#model-choice").disabled = !!running || !$("#model-choice").options.length;
  if (!can("chat") && permits("search") && !command && range.length <= 1) $("#composer-hint").textContent = t("按 Enter 查找原文");
  send.disabled = !running && (uploading || savingNote || !draft || !libraryId);
  send.title = running ? t("停止生成") : manage || (!can("chat") && !command) ? t("查找候选项") : command ? t("确认存入知识库") : t("发送");
  send.setAttribute("aria-label", send.title);
  icon(send, running ? "stop" : manage || (!can("chat") && !command) ? "search" : command ? "check" : "up");
}
input.oninput = syncSend;
input.onkeydown = e => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
    e.preventDefault();
    if (!running) $("#composer").requestSubmit();
  }
};
$("#prompts").onclick = e => {
  const choice = e.target.closest("button");
  const prompt = choice?.dataset.prompt;
  if (!prompt) return;
  input.value = prompt;
  if (selected === "chat" || choice.querySelector('[data-icon="compare"]')) chooseScope(null);
  syncSend();
  input.focus();
  if (!docs.length && can("upload") && listAllowed) notify(t("请先上传文档或保存笔记，再发送这个问题。"));
};

async function readReply(response, content, signal) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const turn = {sources:[], answer:""};
  let pending = "";
  try {
    while (true) {
      const {value, done} = await reader.read();
      if (done) throw new Error(t("连接提前结束，请重新发送。"));
      pending += value;
      const lines = pending.split("\n");
      pending = lines.pop();
      for (const line of lines) {
        if (!line) continue;
        signal.throwIfAborted();
        const data = JSON.parse(line);
        if (data.type === "error") throw new Error(localError(data.message));
        if (data.type === "sources") {
          turn.sources = data.sources;
          content.firstChild.textContent = t("正在生成回答…");
        } else if (data.type === "delta") {
          const nearBottom = stage.scrollHeight - stage.scrollTop - stage.clientHeight < 90;
          if (!turn.answer) content.replaceChildren(el("div", "prose"));
          turn.answer += data.text;
          content.firstChild.append(data.text);
          if (nearBottom) stage.scrollTop = stage.scrollHeight;
        } else if (data.type === "done") return turn;
      }
    }
  } finally { reader.releaseLock(); }
}
$("#composer").onsubmit = async e => {
  e.preventDefault();
  if (running) return running.abort();
  const question = input.value.trim();
  if (!libraryId || uploading || savingNote || archived() || !question) return;
  if (notePrefix.test(question)) return saveNote();
  const action = question.match(managePrefix);
  if (action) {
    const verb = action[1]?.toLowerCase() || "忘掉";
    if (!can(["修改","change"].includes(verb) ? "edit" : "delete")) return notify(t("你没有执行此操作的权限。"));
    return localSearch(verb);
  }
  if (!can("chat")) return permits("search") ? localSearch() : saveNote();
  if ([...question].length > 4000) return notify(t("每个问题不能超过 4000 字。"));
  const library = libraryId, thread = current;
  const settings = await models.forChat();
  if (running || uploading || savingNote || question !== input.value.trim() || library !== libraryId || thread !== current) return;
  if (!settings) return;
  const {apiKey, ...destination} = settings;
  const controller = new AbortController();
  running = controller;
  const scope = selected;
  const history = (current?.turns || []).slice(-6).flatMap(turn => [
    {role:"user", content:turn.question}, {role:"assistant", content:turn.answer.slice(0,12000)}
  ]);
  input.value = "";
  syncSend();
  const content = addTurn(question);
  stage.scrollTop = stage.scrollHeight;
  try {
    const headers = {"Content-Type":"application/json"};
    if (apiKey) headers.Authorization = "Bearer " + apiKey;
    const response = await request("/api/chat", {
      method:"POST", headers, signal:controller.signal,
      body:JSON.stringify({...destination,question,history,language:isEnglish ? "en" : "zh",library_id:library,library_ids:searchRange(),document_ids:scope === "chat" ? [] : scope ? [scope] : null})
    });
    const turn = await readReply(response, content, controller.signal);
    controller.signal.throwIfAborted();
    turn.question = question;
    finishReply(content, turn);
    current ||= {turns:[], library_id:library};
    current.turns.push(turn);
    $("#chat-heading").textContent = current.turns[0].question;
    current.scope = scope;
    threads = [current, ...threads.filter(t => t !== current)];
    saveHistory();
  } catch (error) {
    if (!content.isConnected) return;
    if (content.firstChild.classList.contains("waiting")) content.replaceChildren();
    const msg = controller.signal.aborted ? t("已停止生成") : error instanceof TypeError ? t("连接失败，请检查服务后重试。") : error.message;
    content.append(el("div", "error", msg));
    const actions = el("div", "reply-actions");
    const retry = el("button", "", t("重新编辑"));
    retry.onclick = () => { input.value = question; syncSend(); input.focus(); };
    actions.append(retry);
    content.append(actions);
    if (!input.value) input.value = question;
  } finally {
    if (running === controller) running = null;
    syncSend();
    if (content.isConnected && stage.scrollHeight - stage.scrollTop - stage.clientHeight < 180) stage.scrollTop = stage.scrollHeight;
  }
};
drawHistory();
drawDocuments();
syncSend();
refreshStatus();
const restore = readStorage("sessionStorage", "damiao.return", null);
try { sessionStorage.removeItem(storageKey("damiao.return")); } catch { /* Disabled storage */ }
loadDocuments(restore).catch(err => notify(err.message));
setInterval(() => { if (!document.hidden) refreshStatus(); }, 15000);
window.addEventListener("focus", () => {
  if (!uploading && !savingNote && !$("dialog[open]")) loadDocuments().catch(() => {});
});
