import {t, switchLocale} from "./i18n.js";
import {user, startSession, sessionRequest, lock, notifySessionChange, storageKey} from "./session.js";
import {initAccount, report, checkPassword} from "./account.js";
import {loadBrand, brandTitle} from "./branding.js";

const $ = selector => document.querySelector(selector);
const login = $("#login-form");
let workspace;

await loadBrand();
// Account forms in Settings are created on demand.
const accountInputs = "#login-form input, #accounts input, #members input";
document.addEventListener("invalid", ({target}) => {
  if (!target.matches(accountInputs)) return;
  if (target.validity.valueMissing) target.setCustomValidity(t("请填写此项。"));
  else if (target.validity.typeMismatch && target.name === "email") target.setCustomValidity(t("请输入有效的邮箱地址。"));
  else if (target.validity.patternMismatch && target.name === "code") target.setCustomValidity(t("请输入 6 位数字验证码。"));
}, true);
document.addEventListener("input", ({target}) => {
  if (target.matches(accountInputs)) target.setCustomValidity("");
});
document.addEventListener("reset", ({target}) => {
  for (const field of target.querySelectorAll(accountInputs)) field.setCustomValidity("");
});
for (const button of document.querySelectorAll(".language")) {
  button.onclick = () => {
    if (workspace) {
      if (!workspace.canSwitchLanguage()) {
        window.alert(t("请等当前操作完成后再切换语言。"));
        return;
      }
      try {
        workspace.saveView();
        sessionStorage.setItem(storageKey("damiao.draft"), $("#question").value);
      } catch {
        if ($("#question").value && !confirm(t("浏览器无法保留草稿，仍要切换语言吗？"))) return;
      }
    }
    switchLocale();
  };
}
$("#retry").onclick = () => location.reload();

const fields = login.elements;
const error = $("#login-error");
const submit = $("#login-submit");

function loginButton(id, label) {
  const button = document.createElement("button");
  button.id = id;
  button.textContent = label;
  button.type = "button";
  return button;
}

function extraField(name, type, autocomplete, label) {
  const line = document.createElement("label"), input = document.createElement("input");
  line.textContent = label;
  input.name = name;
  input.type = type;
  input.autocomplete = autocomplete;
  input.className = "field";
  line.append(input);
  return input;
}

const email = extraField("email", "email", "email", t("注册邮箱"));
email.maxLength = 254;
email.autocapitalize = "none";
email.spellcheck = false;
fields.username.parentElement.after(email.parentElement);
const code = extraField("code", "text", "one-time-code", t("邮箱验证码"));
code.maxLength = 6;
code.inputMode = "numeric";
code.pattern = "[0-9]{6}";
code.placeholder = t("6 位数字");
const resend = loginButton("resend-code", t("重新发送"));
const verifyRow = document.createElement("div");
verifyRow.className = "verify-row";
verifyRow.append(code.parentElement, resend);
error.before(verifyRow);

const links = document.createElement("div");
links.className = "login-links";
const register = loginButton("register-link", "");
const verify = loginButton("verify-link", t("已有验证码"));
links.append(register, verify);
login.append(links);

let registrationMode, resendTimer;
function countdown(seconds = 60) {
  clearInterval(resendTimer);
  const until = Date.now() + seconds * 1000;
  function update() {
    const left = Math.ceil((until - Date.now()) / 1000);
    resend.disabled = left > 0;
    resend.textContent = left > 0 ? t("{n} 秒后重发", {n:left}) : t("重新发送");
    if (left <= 0) clearInterval(resendTimer);
  }
  resendTimer = setInterval(update, 1000);
  update();
}

function showLogin(action, notice = "") {
  const signingIn = action === "login", registering = action === "register", verifying = action === "verify";
  const selfService = registrationMode === "email";
  const creating = registering;
  if (!verifying) fields.password.value = "";
  fields.repeat.value = code.value = "";
  for (const field of login.querySelectorAll("input")) field.setCustomValidity("");
  error.classList.remove("error");
  error.textContent = notice;
  error.hidden = !notice;
  $("#gate-title").textContent = {
    login:t("登录 {name}", {name:brandTitle()}), register:t("注册普通账号"),
    verify:t("验证邮箱")
  }[action];
  $("#gate-caption").hidden = signingIn;
  $("#gate-caption").textContent = {
    register:selfService ? t("提交后，请使用邮箱收到的验证码完成注册。") : t("提交申请后，管理员审核通过即可登录。"),
    verify:t("请输入注册邮箱、注册时的密码和 6 位验证码。验证码在 10 分钟内有效。")
  }[action] ?? "";
  submit.textContent = {
    login:t("登录"), verify:t("验证并完成注册"),
    register:selfService ? t("发送验证码") : t("提交注册申请")
  }[action];
  for (const [field, visible] of [[fields.username, !verifying], [email, registering || verifying],
          [fields.repeat, creating], [code, verifying]]) {
    field.parentElement.hidden = field.disabled = !visible;
    field.required = visible;
  }
  verifyRow.hidden = !verifying;
  fields.password.autocomplete = creating ? "new-password" : "current-password";
  fields.password.placeholder = creating ? t("至少 10 个字符") : "";
  fields.username.placeholder = signingIn ? "" : t("2 至 32 个字符");
  register.textContent = signingIn ? t("注册普通账号") : t("返回登录");
  verify.hidden = !selfService || verifying;
  register.onclick = () => {
    login.reset();
    showLogin(signingIn ? "register" : "login");
    fields.username.focus();
  };
  verify.onclick = () => {
    showLogin("verify");
    (email.value ? code : email).focus();
  };
  login.hidden = false;

  async function send(request) {
    if (login.inert) return;
    login.inert = true;
    error.hidden = true;
    try {
      const username = fields.username.value.trim();
      const data = {username, password:fields.password.value};
      const address = email.value.trim();
      if (creating) checkPassword(fields);
      if (request === "register") data.email = address;
      const body = verifying ? {email:address, password:fields.password.value} : data;
      if (request === "verify") body.code = code.value;
      const result = await sessionRequest("auth/" + request, body);
      if (result.status === "unverified") {
        registrationMode = "email";
        showLogin("verify", t("验证码已发送，请查收邮件。"));
        countdown();
      } else if (request === "verify" || request === "register") {
        login.reset();
        showLogin("login", request === "verify" ? t("邮箱验证通过，请登录。") : t("申请已提交，请等待管理员审核后再登录。"));
        fields.username.value = username;
      } else {
        notifySessionChange();
        lock();
      }
    } catch (err) {
      if (err.message === "already_initialized") showLogin("login");
      if (err.message === "unverified_email") showLogin("verify");
      if (request === "resend" && err.message === "too_many_attempts") countdown(err.retryAfter || 60);
      if (verifying && err.message === "invalid_credentials") err.message = "incorrect_registration";
      report(error, err);
    } finally { login.inert = false; }
  }
  resend.onclick = () => { if (email.reportValidity() && fields.password.reportValidity()) send("resend"); };
  login.onsubmit = event => {
    event.preventDefault();
    send(action);
  };
}

async function start() {
  const info = await sessionRequest("auth/session");
  if (!info.initialized) {
    const {onboard} = await import("./onboarding.js");
    return onboard();
  }
  startSession(info.user, info.initialized);
  registrationMode = info.registration_mode;
  if (!user) return showLogin("login");
  // Don't read chat history, credentials or request any library data on the login screen.
  workspace = await import("./app.js");
  initAccount();
  $("#footer-meta").append($("#blukatt-credit"));
  document.body.classList.remove("locked");
  $("#gate").remove();
  try {
    const name = storageKey("damiao.draft");
    const draft = sessionStorage.getItem(name);
    if (draft) {
      $("#question").value = draft;
      $("#question").dispatchEvent(new Event("input"));
    }
    sessionStorage.removeItem(name);
  } catch { /* Browser storage may be disabled. */ }
}

start().catch(error => {
  $("#gate-title").textContent = t("暂时无法打开知识库");
  report($("#gate-caption"), error);
  $("#retry").hidden = false;
});
