import {t, isEnglish, setLanguage} from "./i18n.js";
import {sessionRequest, startSession, notifySessionChange, storageKey} from "./session.js";
import {checkPassword} from "./account.js";
import {brandImage, renderAttribution} from "./branding.js";

const $ = selector => document.querySelector(selector);
const steps = [
  ["创建你的知识库", "设置在登录页和侧栏展示的名称与图标。"],
  ["创建首位管理员", "主管理员可以管理所有知识库、成员和系统设置。"],
  ["选择默认对话模型", "成员将使用此模型。你可以稍后在「模型设置」中添加更多模型。"]
];

const failures = {
  invalid_avatar:[1, "请选择不超过 2 MB 的 JPG、PNG 或 WebP 图片。"],
  invalid_title:[1, "知识库名称最多 48 个字符，不能包含控制字符。"],
  invalid_username:[2, "用户名需为 2 至 32 个字符，可使用文字、数字、点、下划线和连字符。"],
  invalid_password:[2, "密码需为 10 至 128 个字符，不能全为空格。"],
  mismatch:[2, "两次输入的密码不一致。"],
  insecure_setup:[2, "请用 HTTPS 打开已配置的域名，或在服务器本机使用 localhost 完成安装。"],
  local_setup_only:[2, "安装验证码有误，请核对服务器上的 BLUKATT_SETUP_TOKEN。"],
  invalid_model:[3, "请填写有效的模型名称。"],
  invalid_base_url:[3, "请输入有效的 HTTP 或 HTTPS 地址，不要包含密码、参数或密钥。"],
  invalid_key:[3, "请填写有效的 API Key。"],
  invalid_request:[3, "请检查输入内容后重试。"]
};

async function imageData(file) {
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 2 * 1024 * 1024) {
    throw new Error("invalid_avatar");
  }
  const src = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
  const image = new Image();
  image.src = src;
  await image.decode();
  if (image.naturalWidth * image.naturalHeight > 16_000_000) throw new Error("invalid_avatar");
  return src;
}

// The setup request has no API key field. Save credentials only after the server
// has confirmed the provider and its endpoint for the newly signed-in owner.
async function remember(model, key) {
  if (!model) return !key;
  const {provider, endpoint_id:endpoint} = model;
  try {
    const profile = storageKey("dawang.models");
    const previous = JSON.parse(localStorage.getItem(profile)) || {};
    localStorage.setItem(profile, JSON.stringify({...previous, selected:provider, [provider]:{model:model.model, endpoint}}));
  } catch { /* The configured model is first in the server list as well. */ }
  if (!key) return true;
  try {
    const {saveBrowserKey} = await import("./key-store.js");
    await saveBrowserKey(key, {provider, endpoint});
    return true;
  } catch { return false; }
}

export async function onboard() {
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
  const storage = Boolean(window.isSecureContext && globalThis.crypto?.subtle && "indexedDB" in window);
  const info = await sessionRequest("setup/providers").catch(() => null);
  const providers = info?.providers || {};
  const logo = brandImage();
  const panel = $(".gate-panel"), language = $(".gate-bar .language");
  const form = document.createElement("form");
  form.id = "onboarding";
  form.noValidate = true;
  form.method = "post";
  // Only this static template is parsed as HTML. Translations and user-provided
  // titles, images, and model names are applied through DOM properties.
  form.innerHTML = `
    <ol class="setup-progress">
      <li><b>1</b><span data-copy="外观与语言"></span></li>
      <li><b>2</b><span data-copy="主管理员"></span></li>
      <li><b>3</b><span data-copy="对话模型"></span></li>
    </ol>
    <h1 id="gate-title" tabindex="-1"></h1>
    <p id="gate-caption"></p>
    <section id="setup-brand">
      <div class="setup-logo">
        <img id="setup-preview" alt="" width="68" height="68">
        <div>
          <input type="file" id="setup-file" accept="image/png,image/jpeg,image/webp" hidden>
          <button id="setup-upload" type="button" data-copy="上传 Logo"></button>
          <button id="setup-reset" type="button" data-copy="恢复默认头像"></button>
          <small data-copy="支持 JPG、PNG 和 WebP，最大 2 MB。将自动裁剪为正方形。"></small>
        </div>
      </div>
      <label><span data-copy="知识库名称"></span>
        <input id="setup-title" class="field" autocomplete="off" maxlength="48">
      </label>
      <fieldset><legend data-copy="默认语言"></legend>
        <div class="setup-languages">
          <button id="setup-zh" type="button" lang="zh-CN">简体中文</button>
          <button id="setup-en" type="button" lang="en">English</button>
        </div>
      </fieldset>
    </section>
    <section id="setup-owner" hidden>
      <label><span data-copy="用户名"></span>
        <input id="setup-username" name="username" class="field" autocomplete="username" spellcheck="false" autocapitalize="none" data-hint="2 至 32 个字符" required>
      </label>
      <div class="setup-pair">
        <label><span data-copy="密码"></span>
          <input id="setup-password" name="password" class="field" type="password" autocomplete="new-password" data-hint="至少 10 个字符" required>
        </label>
        <label><span data-copy="确认密码"></span>
          <input id="setup-repeat" name="repeat" class="field" type="password" autocomplete="new-password" required>
        </label>
      </div>
      <label id="setup-token-label" hidden><span data-copy="安装验证码"></span>
        <input id="setup-token" class="field" type="password" autocomplete="off" spellcheck="false" maxlength="128">
        <small data-copy="请填写服务器 .deploy/setup.env 中的 BLUKATT_SETUP_TOKEN。"></small>
      </label>
    </section>
    <section id="setup-service" hidden>
      <label><span data-copy="模型服务"></span><select id="setup-provider" class="field"></select></label>
      <label id="setup-address-label" hidden><span data-copy="自定义服务地址"></span>
        <input id="setup-address" class="field" type="url" autocomplete="off" spellcheck="false" maxlength="2048">
      </label>
      <label><span data-copy="模型名称"></span>
        <input id="setup-model" class="field" autocomplete="off" spellcheck="false" maxlength="160" data-hint="模型 ID">
      </label>
      <label id="setup-key-label"><span data-copy="API Key（可选）"></span>
        <input id="setup-key" class="field" type="password" placeholder="sk-…" maxlength="512" autocomplete="off" spellcheck="false">
      </label>
      <small id="setup-key-help"></small>
    </section>
    <p class="account-status error" id="setup-error" role="alert" hidden></p>
    <div class="setup-actions">
      <button type="button" id="setup-back" data-copy="上一步"></button>
      <button type="button" id="setup-skip" data-copy="稍后设置"></button>
      <button type="submit" id="setup-next" class="primary"></button>
    </div>`;
  const mascot = $(".mascot");
  panel.classList.add("setup-panel");
  panel.replaceChildren(mascot, form, $("#retry"));
  $("#gate").classList.add("installing");
  const title = $("#setup-title"), file = $("#setup-file"), token = $("#setup-token");
  const provider = $("#setup-provider"), model = $("#setup-model"), address = $("#setup-address"), key = $("#setup-key");
  const next = $("#setup-next"), skip = $("#setup-skip"), back = $("#setup-back"), error = $("#setup-error");
  const sections = [$("#setup-brand"), $("#setup-owner"), $("#setup-service")];
  const gateBrand = $(".gate-bar [data-brand]"), gateLogo = $(".gate-bar .brand img");
  let step = 1, avatar = "", errorText = "", saving = false;
  $("#setup-token-label").hidden = local;
  token.disabled = local;
  for (const [id, item] of Object.entries(providers)) {
    const option = new Option(item.name, id);
    option.disabled = !item.origin && id !== "custom";
    provider.add(option);
  }
  if (providers.deepseek?.origin) provider.value = "deepseek";
  const hasProviders = Boolean(provider.value);

  function showError(text = "") {
    errorText = text;
    error.textContent = t(text);
    error.hidden = !text;
  }
  function preview() {
    const name = title.value.trim() || t("大蓝猫知识库");
    title.placeholder = t("大蓝猫知识库");
    gateBrand.textContent = gateBrand.title = name;
    document.title = name + t(" · 文档问答");
    gateLogo.src = $("#setup-preview").src = avatar || logo;
    gateLogo.classList.toggle("has-picture", Boolean(avatar));
    $("#setup-reset").hidden = !avatar;
  }
  function service() {
    if (!hasProviders) return;
    const p = providers[provider.value], custom = provider.value === "custom";
    $("#setup-address-label").hidden = address.disabled = !custom;
    address.placeholder = p.origin || "https://api.example.com/v1";
    $("#setup-key-label").hidden = p.auth === "none";
    key.disabled = p.auth === "none" || !storage;
    $("#setup-key-help").textContent = p.auth === "none" ? t("Ollama 使用本机安装的模型，无需 API Key。") :
      !storage ? t("此页面无法加密保存密钥。请稍后通过 HTTPS 或本机地址设置。") :
      provider.value === "deepseek" && info.key_configured ? t("服务端已配置默认密钥，网页填写的密钥优先。") :
      t("密钥只在此浏览器中加密保存，其他成员需自行配置。");
  }
  function draw() {
    form.dataset.step = String(step);
    const unavailable = step === 3 && !hasProviders;
    sections.forEach((section, i) => { section.hidden = step !== i + 1 || unavailable; });
    form.querySelectorAll("li").forEach((li, i) => {
      if (i === step - 1) li.setAttribute("aria-current", "step");
      else li.removeAttribute("aria-current");
      li.classList.toggle("done", i < step - 1);
    });
    $("#gate-title").textContent = t(steps[step-1][0]);
    $("#gate-caption").textContent = unavailable ? t("暂时无法读取模型服务，进入知识库后可在设置中配置。") : t(steps[step-1][1]);
    back.hidden = step === 1;
    skip.hidden = step !== 3 || unavailable;
    next.textContent = step === 3 ? t("完成设置") : t("下一步");
  }
  function translate(lang) {
    setLanguage(lang);
    renderAttribution();
    language.querySelector("span").textContent = isEnglish ? "简体中文" : "English";
    language.title = isEnglish ? "切换为简体中文" : "Switch to English";
    language.setAttribute("aria-label", language.title);
    $("#setup-zh").setAttribute("aria-pressed", String(!isEnglish));
    $("#setup-en").setAttribute("aria-pressed", String(isEnglish));
    for (const node of form.querySelectorAll("[data-copy]")) node.textContent = t(node.dataset.copy);
    for (const node of form.querySelectorAll("[data-hint]")) node.placeholder = t(node.dataset.hint);
    for (const option of provider.options) option.text = t(providers[option.value].name);
    preview();
    service();
    draw();
    showError(errorText);
  }
  function go(n) {
    step = n;
    showError();
    draw();
    $("#gate-title").focus({preventScroll:true});
    $("#gate").scrollTop = 0;
  }
  title.oninput = preview;
  form.oninput = () => { if (errorText) showError(); };
  language.onclick = () => translate(isEnglish ? "zh" : "en");
  $("#setup-zh").onclick = () => translate("zh");
  $("#setup-en").onclick = () => translate("en");
  $("#setup-upload").onclick = () => file.click();
  $("#setup-reset").onclick = () => { avatar = ""; showError(); preview(); };
  file.onchange = async () => {
    const selected = file.files[0];
    if (!selected) return;
    file.value = "";
    form.inert = true;
    try {
      avatar = await imageData(selected);
      preview();
      showError();
    } catch { showError(failures.invalid_avatar[1]); }
    finally { form.inert = false; }
  };
  provider.onchange = () => {
    key.value = "";
    model.value = providers[provider.value]?.model || "";
    showError();
    service();
  };
  address.oninput = () => { key.value = ""; };
  provider.onchange();
  translate(isEnglish ? "en" : "zh");
  back.onclick = () => go(step - 1);

  function validateOwner() {
    if (!local && location.protocol !== "https:") throw new Error("insecure_setup");
    if (!/^[\p{L}\p{Nd}._-]{2,32}$/u.test(form.elements.username.value.trim().normalize("NFKC"))) throw new Error("invalid_username");
    checkPassword(form.elements);
    if (!local && token.value.trim().length < 32) throw new Error("local_setup_only");
  }
  function selection() {
    const name = model.value.trim(), id = provider.value;
    if (!name || /[\x00-\x1f\x7f]/.test(name)) throw new Error("invalid_model");
    const result = {provider:id, model:name};
    if (id === "custom" && (address.value.trim() || !providers.custom.origin)) {
      const raw = address.value.trim();
      let url;
      try { url = new URL(raw); } catch { throw new Error("invalid_base_url"); }
      if (!/^https?:\/\//i.test(raw) || /[\\?#\s]/.test(raw) || url.username || url.password) throw new Error("invalid_base_url");
      result.custom_base_url = raw;
    }
    if (!key.disabled && (key.value.trim().startsWith("dw_") || /[^!-~]/.test(key.value.trim()))) throw new Error("invalid_key");
    return result;
  }
  function enter() {
    const url = new URL(location.href);
    const lang = isEnglish ? "en" : "zh";
    try {
      localStorage.setItem("damiao.language", lang);
      url.searchParams.delete("lang");
    } catch { url.searchParams.set("lang", lang); }
    notifySessionChange();
    if (location.href === url.href) location.reload();
    else location.replace(url.href);
  }
  async function finish(skipModel) {
    if (form.inert || saving) return;
    try {
      if (step === 1 && /[\x00-\x1f\x7f]/.test(title.value)) throw new Error("invalid_title");
      if (step >= 2) validateOwner();
      if (step < 3) return go(step + 1);
      const choice = skipModel || !hasProviders ? null : selection();
      const data = {
        username:form.elements.username.value.trim(), password:form.elements.password.value,
        workspace:{title:title.value.trim(), avatar, language:isEnglish ? "en" : "zh", model:choice}
      };
      if (!local) data.setup_token = token.value.trim();
      saving = form.inert = language.disabled = true;
      next.textContent = t("正在处理…");
      const result = await sessionRequest("auth/setup", data);
      startSession(result.user, true);
      const saved = await remember(result.setup_model, choice && !key.disabled ? key.value.trim() : "");
      form.reset();
      if (!saved) {
        window.alert(t("知识库已创建，但浏览器未能保存密钥。请在模型设置中重新填写。"));
      }
      enter();
    } catch (err) {
      if (err.message === "already_initialized") return location.reload();
      const [target, text] = Object.hasOwn(failures, err.message) ? failures[err.message]
        : [step, "无法连接知识库，请检查服务后重试。"];
      saving = form.inert = language.disabled = false;
      go(target);
      showError(text);
    }
  }
  form.onsubmit = event => { event.preventDefault(); finish(false); };
  skip.onclick = () => finish(true);
}
