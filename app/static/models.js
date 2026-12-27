import {personalKey, updatePersonalKey} from "./key-store.js";
import {t} from "./i18n.js";
import {storageKey, apiFetch, can} from "./session.js";

const $ = selector => document.querySelector(selector);
const PROFILE = storageKey("dawang.models");
const pair = item => item.provider + ":" + item.model;
const names = {
  "deepseek-v4-flash": "DeepSeek V4 Flash", "deepseek-flash": "DeepSeek Flash",
  "deepseek-v4-pro": "DeepSeek V4 Pro"
};

function node(tag, text = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

function message(field, text = "", error = false) {
  field.textContent = text;
  field.hidden = !text;
  field.classList.toggle("error", error);
}

// Keep the existing per-account model preferences and encrypted keys on upgrade.
function preferences() {
  try { return JSON.parse(localStorage.getItem(PROFILE)) || {}; }
  catch { return {}; }
}

// The shared model list is independent of each member's personal keys.
function modelManager(panel, providers, allowed, saved) {
  const description = node("p", t("所有成员只能选用下列模型。添加或移除立即生效，不会共享个人密钥。"));
  const add = node("form"), service = node("select"), model = $("#model-input"), submit = node("button", t("添加模型"));
  const hints = node("datalist"), status = node("p"), list = node("ul");
  const serviceLabel = node("label", t("模型服务")), modelLabel = $('label[for="model-input"]');
  const custom = node("div"), address = node("input"), updateAddress = node("button", t("更新地址"));
  const addressLabel = node("label", t("自定义服务地址"));
  let customBase = "";
  custom.id = "custom-endpoint";
  address.id = "custom-base-url";
  address.type = "url";
  address.maxLength = 2048;
  address.autocomplete = "off";
  address.spellcheck = false;
  addressLabel.append(address);
  updateAddress.type = "button";
  custom.append(addressLabel, updateAddress, node("small",
    t("填写兼容 OpenAI 的基础地址。修改后，所有自定义模型将使用新地址，原密钥不会转发。")));
  service.id = "allow-provider";
  add.id = "allow-form";
  list.id = "allowed-models";
  hints.id = "model-hints";
  status.id = "allow-status";
  status.setAttribute("role", "status");
  serviceLabel.append(service);
  modelLabel.textContent = t("模型名称");
  modelLabel.append(model);
  model.setAttribute("list", hints.id);
  model.placeholder = t("模型 ID");
  model.title = t("填写服务支持的模型名称");
  model.required = true;
  submit.className = "primary";
  add.append(serviceLabel, modelLabel, submit, hints, custom);
  panel.append(description, add, status, list);

  function propose() {
    const id = service.value, p = providers()[id], previous = preferences()[id];
    const choices = [previous?.endpoint === p.endpoint_id && previous.model, p.model];
    const suggestions = [...new Set(choices.filter(Boolean))];
    hints.replaceChildren(...suggestions.map(name => new Option(name, name)));
    model.value = suggestions.find(name => !allowed().some(m => m.provider === id && m.model === name)) || "";
    custom.hidden = address.disabled = id !== "custom";
    address.value = custom.hidden ? "" : customBase;
    address.placeholder = p.origin || "https://api.example.com/v1";
    updateAddress.hidden = !p.origin;
    submit.disabled = model.disabled = !p.origin && id !== "custom";
    message(status, submit.disabled ? t("模型服务尚未启用。") : "");
  }

  function draw() {
    const index = allowed();
    list.replaceChildren(...index.map(entry => {
      const row = node("li"), name = node("span", entry.model), provider = t(providers()[entry.provider].name);
      const remove = node("button", t("移除"));
      name.append(node("small", provider));
      remove.setAttribute("aria-label", t("移除 {name}", {name:provider + " · " + entry.model}));
      remove.disabled = index.length <= 1;
      if (remove.disabled) remove.title = t("至少保留一个可用模型。");
      remove.onclick = () => save(index.filter(item => item !== entry), t("已移除模型 {name}", {name:entry.model}));
      row.append(name, remove);
      return row;
    }));
  }

  async function save(next, success, setAddress = false) {
    if (panel.inert) return;
    const data = {allowed_models:next};
    if (setAddress) {
      const raw = address.value.trim();
      try {
        const url = new URL(raw);
        if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || /[?#\\]/.test(raw)) {
          throw new Error();
        }
      } catch {
        address.focus();
        return message(status, t("请输入有效的 HTTP 或 HTTPS 地址，不要包含密码、参数或密钥。"), true);
      }
      data.custom_base_url = raw;
    }
    panel.inert = true;
    message(status);
    try {
      const response = await apiFetch("/api/settings/models", {
        method:"PUT", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)
      });
      if (!response.ok) throw new Error();
      saved(await response.json());
      draw();
      propose();
      message(status, success);
    } catch {
      message(status, t("无法更新可用模型，请检查模型名称和权限后重试。"), true);
    } finally { panel.inert = false; }
  }

  service.onchange = propose;
  updateAddress.onclick = () => save(allowed(), t("已更新自定义服务地址。"), true);
  add.onsubmit = event => {
    event.preventDefault();
    const entry = {provider:service.value, model:model.value.trim()};
    if (!entry.model) return message(status, t("请填写模型名称。"), true);
    const setAddress = entry.provider === "custom" &&
      (!providers().custom.origin || (address.value && address.value !== customBase));
    if (allowed().some(m => pair(m) === pair(entry))) {
      if (setAddress) return save(allowed(), t("已更新自定义服务地址。"), true);
      return message(status, t("这个模型已在列表中。"), true);
    }
    if (allowed().length >= 50) return message(status, t("最多可添加 50 个模型。"), true);
    save([...allowed(), entry], t("已添加模型 {name}", {name:entry.model}), setAddress);
  };
  return {draw, setBase(url) { customBase = url; }, open(id) {
    service.replaceChildren(...Object.entries(providers()).map(([key,p]) => new Option(t(p.name), key)));
    if (id) service.value = id;
    propose();
    draw();
  }};
}

export function initModels({notify, icon, openSettings}) {
  const page = $("#config"), form = $("#key-form"), choice = $("#model-choice"), select = $("#provider");
  const key = $("#key"), reveal = $("#reveal"), forget = $("#forget"), submit = form.querySelector('[type="submit"]');
  const info = $("#key-error"), tabs = node("div"), personal = node("button", t("个人密钥"));
  const global = node("button", t("可用模型")), panel = node("div");
  const chat = can("chat"), manage = can("models");
  $("#model-picker").hidden = !chat;
  choice.disabled = true;
  if (!chat && !manage) return {update() {}, forChat:async () => null};

  let providers, serverKey, entries = [], revision = 0, editingEndpoint;
  let profile = preferences(), active = null;
  let keyState = {};
  const manager = manage ? modelManager(panel, () => providers, () => entries, update) : null;
  if (!manage) {
    $('label[for="model-input"]').remove();
    $("#model-input").remove();
  }
  tabs.className = "model-tabs";
  if (chat && manage) tabs.append(personal, global);
  page.prepend(tabs);
  page.append(panel);
  form.hidden = panel.hidden = true;
  $('label[for="provider"]').textContent = t("对话模型");
  submit.textContent = t("保存并选用");
  info.setAttribute("role", "status");
  const hasDefault = id => id === "deepseek" && serverKey;
  const changed = id => profile[id]?.endpoint && profile[id].endpoint !== providers[id].endpoint_id;
  const needsKey = id => providers[id].auth === "required" && !hasDefault(id);
  const find = value => entries.find(entry => pair(entry) === value);
  const label = ({provider,model}) => (provider === "deepseek" && Object.hasOwn(names,model))
    ? names[model] : t(providers[provider].name) + " · " + model;

  function options(element, selected) {
    element.replaceChildren(...entries.map(m => new Option(label(m), pair(m))));
    element.disabled = !entries.length;
    if (!selected) {
      const placeholder = new Option(entries.length ? t("选择模型") : t("暂无可用模型"), "");
      placeholder.disabled = true;
      element.prepend(placeholder);
    }
    element.value = selected || "";
    element.title = element.selectedOptions[0].text;
  }

  function replaceModels(models) {
    entries = models.filter(m => providers[m.provider]?.origin);
    const id = profile.selected;
    if (active === null) {
      const previous = id && find(pair({provider:id, model:profile[id]?.model}));
      const preferred = previous || entries.find(m => m.provider === id) || (!id && entries[0]);
      active = preferred ? pair(preferred) : "";
    } else if (!find(active)) {
      // Don't silently redirect a pending message to a different provider.
      active = "";
    }
    options(choice, active);
  }

  function remember(entry, confirmed = false) {
    const {provider:id, model} = entry;
    const endpoint = confirmed || !changed(id) ? providers[id].endpoint_id : profile[id].endpoint;
    profile = {...preferences(), selected:id, [id]:{model, endpoint}};
    active = pair(entry);
    choice.value = active;
    choice.title = label(entry);
    try { localStorage.setItem(PROFILE, JSON.stringify(profile)); }
    catch { return t("无法记住模型选择，刷新后需重新设置。"); }
    return "";
  }
  choice.onchange = () => {
    const entry = find(choice.value);
    if (!entry) return;
    const warning = remember(entry);
    if (warning) notify(warning);
  };

  function visible(show) {
    key.type = show ? "text" : "password";
    reveal.title = show ? t("隐藏密钥") : t("显示密钥");
    reveal.setAttribute("aria-label", reveal.title);
    icon(reveal, show ? "hide" : "eye");
  }

  function reset() {
    revision++;
    keyState = {};
    key.value = "";
    key.placeholder = "sk-…";
    $("#key-storage").textContent = "";
    key.disabled = submit.disabled = true;
    editingEndpoint = null;
    forget.hidden = true;
    visible(false);
    message(info);
  }

  function renderKey(state) {
    keyState = state;
    key.value = "";
    visible(false);
    key.placeholder = state.saved ? t("已保存，留空保留原密钥") : state.legacy ? t("可转存浏览器中的密钥") : "sk-…";
    forget.hidden = !(state.saved || state.different || state.legacy);
    $("#key-storage").textContent = state.saved ? t("密钥已加密保存到当前账号，换浏览器登录也能使用。") :
      state.legacy ? t("此浏览器有旧密钥。点击「保存并选用」将其加密保存到当前账号。") :
      state.different ? t("已保存的密钥属于其他服务地址，不会用于当前地址。") :
      t("密钥将加密保存在部署服务器上，仅供当前账号使用。");
    if (state.localError) message(info, t("无法访问浏览器中的旧密钥，请检查网站存储权限。"), true);
  }

  async function edit() {
    reset();
    const turn = revision, entry = find(select.value);
    if (!entry) return;
    const id = entry.provider, p = providers[id], noKey = p.auth === "none";
    select.title = label(entry);
    editingEndpoint = p.endpoint_id;
    $("#key-server").hidden = !hasDefault(id);
    $(".key-wrap").hidden = $("#key-storage").hidden = noKey;
    const field = $('label[for="key"]');
    field.hidden = noKey;
    field.textContent = t(p.name) + " API Key" + (needsKey(id) ? "" : t("（可选）"));
    $("#get-key").hidden = id !== "deepseek";
    $("#model-endpoint").textContent = p.origin + (noKey ? t(" · 使用已安装的模型，无需密钥。") : "");
    try {
      const state = noKey ? {} : await personalKey(id, p.endpoint_id);
      if (turn !== revision) return;
      renderKey(state);
    } catch {
      if (turn !== revision) return;
      return message(info, t("无法读取账号密钥状态，请重新打开模型设置。"), true);
    }
    if (changed(id)) message(info, t("服务地址已变更，请确认新地址后保存。"), true);
    key.disabled = noKey;
    submit.disabled = false;
  }

  function show(globalView) {
    reset();
    personal.setAttribute("aria-pressed", String(!globalView));
    global.setAttribute("aria-pressed", String(globalView));
    form.hidden = globalView;
    panel.hidden = !globalView;
    if (globalView) manager.open(find(active)?.provider);
    else {
      options(select, active || (entries[0] && pair(entries[0])));
      edit();
    }
  }

  function update(health) {
    if (!health?.providers || !health.allowed_models) return;
    const first = !providers;
    const changedList = JSON.stringify(health.allowed_models) !== JSON.stringify(entries);
    providers = health.providers;
    serverKey = health.key_configured ?? serverKey;
    manager?.setBase(health.custom_base_url || "");
    if (first || changedList) replaceModels(health.allowed_models);
    if (page.hidden) return;
    if (first) show(!chat);
    else if (!form.hidden) {
      const entry = find(select.value);
      if (!entry) show(!chat);
      else if (editingEndpoint && providers[entry.provider].endpoint_id !== editingEndpoint) {
        reset();
        message(info, t("服务地址已更改，请关闭后重新打开设置。"), true);
      } else if (changedList) options(select, select.value);
    } else if (changedList) manager?.draw();
  }

  async function available() {
    if (!providers) {
      try { update(await (await apiFetch("/api/health")).json()); } catch { /* Report below. */ }
    }
    if (!providers) notify(t("无法获取模型配置，请检查知识库服务。"));
    return Boolean(providers);
  }
  page.addEventListener("settingsopen", () => { if (providers) show(!chat); else available(); });
  page.addEventListener("settingsclose", () => { reset(); form.hidden = panel.hidden = true; });
  select.onchange = edit;
  personal.onclick = () => show(false);
  global.onclick = () => show(true);
  reveal.onclick = () => visible(key.type === "password");

  async function saveKey(clear) {
    const turn = revision, entry = find(select.value);
    if (!entry || form.inert || submit.disabled) return;
    const id = entry.provider, p = providers[id];
    const value = clear || p.auth === "none" ? "" : key.value.trim() || keyState.legacy || "";
    if (editingEndpoint !== p.endpoint_id) return message(info, t("请重新打开设置并确认服务地址。"), true);
    if (!clear && ((needsKey(id) && !value && !keyState.saved) || /[^!-~]/.test(value) || value.startsWith("dw_"))) {
      return message(info, t("请填写有效的 API Key。"), true);
    }
    form.inert = true;
    let next = keyState;
    try {
      if (clear || value) next = await updatePersonalKey(id, p.endpoint_id, clear ? null : value);
    } catch (error) {
      if (turn === revision) message(info,
        error.message === "model_endpoint_changed" ? t("请重新打开设置并确认服务地址。") :
        error.message === "invalid_model_key" ? t("请填写有效的 API Key。") :
        clear ? t("无法清除账号密钥，请稍后重试。") : t("无法保存账号密钥，请检查服务后重试。"), true);
      return;
    } finally { form.inert = false; }
    if (turn !== revision) return;
    message(info, clear ? t("已清除当前账号的 {provider} 密钥", {provider:t(p.name)}) :
      remember(entry, true) || t("已保存 {provider} 设置", {provider:t(p.name)}));
    renderKey(next);
  }
  forget.onclick = () => saveKey(true);
  form.onsubmit = event => { event.preventDefault(); saveKey(false); };

  async function forChat() {
    if (!chat || !await available()) return null;
    const entry = find(active);
    if (!entry) {
      notify(entries.length ? t("请先选择对话模型。") : t("暂无可用模型"));
      choice.focus();
      return null;
    }
    const id = entry.provider, endpoint = providers[id].endpoint_id;
    let state;
    try { state = providers[id].auth === "none" ? {} : await personalKey(id, endpoint); }
    catch { notify(t("无法读取账号密钥状态，请重新打开模型设置。")); return null; }
    if (active !== pair(entry) || endpoint !== providers[id].endpoint_id) return null;
    if (changed(id) || (state.different && profile[id]?.endpoint !== endpoint) ||
        (needsKey(id) && !state.saved && !state.legacy)) {
      openSettings("config");
      return null;
    }
    return {provider:id, endpoint_id:endpoint, model:entry.model, apiKey:state.legacy || ""};
  }

  return {update, forChat};
}
