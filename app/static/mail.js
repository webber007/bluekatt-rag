import {t} from "./i18n.js";
import {can, sessionRequest} from "./session.js";

const failures = {
  invalid_email:"请输入有效的邮箱地址。",
  mail_not_configured:"请填写 SMTP 服务器和发件邮箱。",
  mail_credentials:"请核对 SMTP 账号和密码。更改服务器、端口、加密方式或账号后，请重新输入密码。",
  email_send_failed:"发送失败，请检查 SMTP 连接、发件邮箱和授权信息。",
  permission_denied:"你没有执行此操作的权限。",
  invalid_request:"请检查输入内容后重试。"
};

function element(tag, text = "", id = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (id) node.id = "mail-" + id;
  return node;
}

function field(parent, name, label, options) {
  const wrapper = element("label", t(label));
  const control = element(Array.isArray(options) ? "select" : "input", "", name);
  if (Array.isArray(options)) {
    for (const [value, title] of options) control.add(new Option(t(title), value));
  } else {
    Object.assign(control, {autocomplete:"off", spellcheck:false, maxLength:254}, options);
  }
  wrapper.append(control);
  parent.append(wrapper);
  return control;
}

export function initMail() {
  if (!can("users")) return;
  const page = document.querySelector("#mail"), form = element("form", "", "form");
  const intro = element("p", "", "policy"), mode = field(form, "mode", "注册方式", [
    ["approval","管理员审核"], ["email","自由注册（邮箱验证）"]
  ]);
  form.append(intro, element("h3", t("SMTP 发信设置")));
  const server = element("div", "", "server"), login = element("div", "", "login");
  const host = field(server, "host", "SMTP 服务器", {maxLength:253, placeholder:"smtp.example.com"});
  const port = field(server, "port", "端口", {type:"number", min:1, max:65535, required:true});
  const security = field(server, "security", "加密方式", [["ssl","SSL/TLS"],["starttls","STARTTLS"]]);
  const sender = field(login, "sender", "发件邮箱", {type:"email", placeholder:"no-reply@example.com"});
  const username = field(login, "username", "SMTP 账号", {placeholder:t("无需认证时留空")});
  form.append(server, login);
  const password = field(form, "password", "SMTP 密码或授权码",
    {type:"password", maxLength:1024, autocomplete:"new-password"});
  const actions = element("div"), save = element("button", t("保存设置"), "save");
  save.className = "primary";
  actions.className = "actions";
  actions.append(save);
  const status = element("p", "", "status");
  status.setAttribute("role", "status");
  form.append(actions);
  // The test recipient is outside the settings form. Enter saves settings only.
  const testRow = element("div", "", "delivery");
  const recipient = field(testRow, "recipient", "测试收件人", {type:"email", required:true, placeholder:"you@example.com"});
  const test = element("button", t("发送测试邮件"), "test");
  test.type = "button";
  testRow.append(test);
  page.append(form, testRow, element("p", t("按上方填写的配置发送一封真实邮件，不会保存设置。")), status);

  let current, revision = 0;
  function message(text = "", error = false) {
    status.textContent = text;
    status.hidden = !text;
    status.classList.toggle("error", error);
  }
  function sync() {
    const free = mode.value === "email";
    intro.textContent = free
      ? t("新用户通过邮箱验证码验证后可直接登录，默认允许问答、检索原文和使用个人接口密钥。")
      : t("注册申请须由管理员审核通过，未配置邮件也可使用。");
    host.required = sender.required = free;
    const keep = current?.password_set && current.host === host.value.trim() &&
      current.port === port.valueAsNumber && current.security === security.value && current.username === username.value.trim();
    password.required = Boolean(username.value.trim()) && !keep;
    password.placeholder = keep ? t("密码已保存，留空保持不变") :
      password.required ? t("请填写对应账号的密码或授权码") : t("无需认证时留空");
  }
  function display(data) {
    current = data;
    for (const [name, control] of Object.entries({mode, host, port, security, sender, username})) {
      control.value = data[name];
    }
    password.value = "";
    sync();
  }
  function read() {
    return {mode:mode.value, host:host.value.trim(), port:port.valueAsNumber, security:security.value,
      sender:sender.value.trim(), username:username.value.trim(), password:password.value || null};
  }

  async function run(task, success = "", testing = false) {
    const turn = ++revision;
    form.inert = testRow.inert = true;
    if (testing) testRow.after(status);
    else actions.prepend(status);
    message(testing ? t("正在发送测试邮件…") : "");
    try {
      const result = await task();
      if (turn !== revision) return;
      if (result) display(result);
      message(success);
    } catch (error) {
      if (turn !== revision) return;
      const reason = Object.hasOwn(failures, error.message) ? failures[error.message] : "无法连接知识库，请稍后重试。";
      message(t(reason), true);
    } finally {
      if (turn === revision) form.inert = testRow.inert = !current;
    }
  }

  page.addEventListener("settingsopen", () => run(() => sessionRequest("settings/mail")));
  page.addEventListener("settingsclose", () => {
    revision++;
    current = null;
    form.reset();
    password.value = recipient.value = "";
    message();
  });
  security.onchange = () => {
    if ([465, 587].includes(port.valueAsNumber)) port.value = security.value === "ssl" ? 465 : 587;
    sync();
  };
  form.oninput = () => { message(); sync(); };
  form.onsubmit = event => {
    event.preventDefault();
    if (form.inert) return;
    run(() => sessionRequest("settings/mail", read(), "PUT"), t("注册和邮件设置已保存。"));
  };
  test.onclick = () => {
    if (testRow.inert || !form.reportValidity() || !recipient.reportValidity()) return;
    const settings = read(), to = recipient.value.trim();
    if (!settings.host || !settings.sender) return message(t(failures.mail_not_configured), true);
    if (!window.confirm(t("确认使用当前填写的 SMTP 设置向 {email} 发送一封测试邮件？", {email:to}))) return;
    run(() => sessionRequest("settings/mail/test", {recipient:to, settings}), t("测试邮件已发送，请检查收件箱。"), true);
  };
}
