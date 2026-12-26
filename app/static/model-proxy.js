import {t} from "./i18n.js";
import {can, sessionRequest} from "./session.js";

function element(tag, text = "", id = "") {
  const node = document.createElement(tag);
  if (id) node.id = "proxy-" + id;
  node.textContent = text;
  return node;
}

function field(parent, name, label, options) {
  const box = element("label", label);
  const input = element(options ? "input" : "select", "", name);
  if (options) Object.assign(input, {autocomplete:"off", spellcheck:false, autocapitalize:"none"}, options);
  box.append(input);
  parent.append(box);
  return input;
}

export function initModelProxy() {
  if (!can("models")) return;
  const page = document.querySelector("#model-proxy");
  const form = element("form", "", "form");
  const provider = field(form, "provider", t("模型服务"));
  const toggle = element("label", "", "toggle");
  const enabled = element("input", "", "enabled");
  enabled.type = "checkbox";
  toggle.append(enabled, t("为此模型服务启用代理"));
  form.append(toggle);
  const url = field(form, "url", t("代理服务器地址"), {
    type:"url", maxLength:2048, placeholder:"http://host.docker.internal:7890"
  });
  form.append(element("small", t("支持 HTTP、HTTPS 和 SOCKS5。请填写 Docker 容器可访问的地址，不要在地址中包含账号或密码。")));
  const credentials = element("div", "", "credentials");
  const username = field(credentials, "username", t("代理账号"), {
    type:"text", maxLength:255, placeholder:t("无需认证时留空")
  });
  const password = field(credentials, "password", t("代理密码"), {
    type:"password", maxLength:255, autocomplete:"new-password"
  });
  const detail = element("small", t("停用后保留配置。仅使用可信代理，代理可能读取明文 HTTP 请求中的密钥和文档片段。"));
  const status = element("p", "", "status");
  status.setAttribute("role", "status");
  const actions = element("div");
  actions.className = "actions";
  const clear = element("button", t("清除代理配置"), "clear");
  clear.type = "button";
  const save = element("button", t("保存设置"), "save");
  save.className = "primary";
  actions.append(clear, save);
  form.append(credentials, detail, actions);
  page.append(element("p", t("仅代理所选服务的模型对话请求，不影响知识库检索、邮件或其他服务。")), form, status);

  const endpoint = "settings/model-proxy";
  let revision = 0;
  const settings = new Map();
  function message(text = "", error = false) {
    status.textContent = text;
    status.hidden = !text;
    status.classList.toggle("error", error);
  }
  function sync() {
    const item = settings.get(provider.value);
    const keep = item?.password_set && item.url === url.value.trim() && item.username === username.value.trim();
    url.required = enabled.checked || !!username.value.trim() || !!password.value;
    password.required = !!username.value.trim() && !keep;
    password.placeholder = keep ? t("密码已保存，留空保持不变") :
      password.required ? t("请填写代理密码") : t("无需认证时留空");
    clear.hidden = !item?.url;
  }
  function show(id) {
    const item = settings.get(id);
    enabled.checked = item.enabled;
    url.value = item.url;
    username.value = item.username;
    password.value = "";
    sync();
    message();
  }
  function label(item) {
    const name = t(item.name);
    return item.enabled ? t("{name}（已启用代理）", {name}) : name;
  }
  async function run(task) {
    const turn = ++revision;
    form.inert = true;
    message();
    try {
      const update = await task();
      if (turn === revision) update();
    } catch (error) {
      if (turn !== revision) return;
      const messages = {
        invalid_proxy_url:t("请填写有效的代理地址。SOCKS5 需要端口，地址中不能带路径、参数或凭证。"),
        invalid_proxy_credentials:t("请核对代理账号和密码。更换代理地址或账号后，请重新输入密码。"),
        permission_denied:t("你没有执行此操作的权限。")
      };
      message(Object.hasOwn(messages, error.message) ? messages[error.message] :
        t("无法读取或保存代理设置，请稍后重试。"), true);
    } finally {
      if (turn === revision) form.inert = !settings.size;
    }
  }
  function submit(payload) {
    const id = provider.value;
    run(async () => {
      const item = await sessionRequest(endpoint + "/" + encodeURIComponent(id), payload, "PUT");
      return () => {
        settings.set(id, item);
        provider.selectedOptions[0].text = label(item);
        show(id);
        message(item.url ? t("代理设置已保存。") : t("代理配置已清除。"));
      };
    });
  }
  page.addEventListener("settingsopen", () => run(async () => {
    const {providers} = await sessionRequest(endpoint);
    return () => {
      for (const item of providers) settings.set(item.id, item);
      provider.replaceChildren(...providers.map(item => new Option(label(item), item.id)));
      show(provider.value);
    };
  }));
  page.addEventListener("settingsclose", () => {
    revision++;
    form.reset();
    password.value = "";
    provider.replaceChildren();
    settings.clear();
    message();
  });
  provider.onchange = () => show(provider.value);
  url.oninput = username.oninput = () => { password.value = ""; };
  form.oninput = () => { message(); sync(); };
  form.onsubmit = event => {
    event.preventDefault();
    if (!form.inert) submit({enabled:enabled.checked, url:url.value.trim(),
      username:username.value.trim(), password:password.value || null});
  };
  clear.onclick = () => {
    const name = t(settings.get(provider.value).name);
    if (window.confirm(t("确认清除 {name} 的代理地址和账号密码？", {name}))) {
      submit({enabled:false, url:"", username:"", password:""});
    }
  };
}
