import {can} from "./session.js";
import {t, locale} from "./i18n.js";

// A credential is only shown in the creation response. Don't keep it in the list,
// browser storage or the example command.
export function initAccess({$, el, request, confirmAction, currentLibrary}) {
  const dialog = $("#access-dialog"), list = $("#access-list"), form = $("#access-form");
  const secret = $("#access-secret"), scope = $("#access-scope"), name = $("#access-name");
  const labels = {read:t("只读"), chat:t("问答"), write:t("全部")};
  const endpoint = "/api/access-keys";
  const headers = {"X-BlueKatt-UI":"1"};
  const base = location.origin + "/api/v1";
  const mcp = location.origin + "/mcp";
  const client = $("#mcp-client");
  $("#api-base").textContent = base;
  $("#mcp-url").textContent = mcp;
  if (!can("api")) {
    $("#rest-connection p").textContent = t("个人密钥仅可访问当前知识库，权限不超过你的账号。用量按密钥分别统计。");
    $("#mcp-connection p").textContent = t("MCP 需要原文检索权限。写入笔记还需上传权限和写入密钥。");
    const rights = {read:can("search"), chat:can("chat"), write:["upload","edit","delete"].some(can)};
    labels.write = t("读写 · 仅限已获授权的操作");
    for (const option of [...scope.options]) {
      if (!rights[option.value]) option.remove();
      else if (option.value === "write") option.textContent = labels.write;
      else if (option.value === "chat") option.textContent = t("问答 · 遵循账号权限");
    }
    if (!scope.options.length) $("#access-create").disabled = true;
    $("#access-mcp").hidden = !can("search");
  }
  let session = 0, keys = [], shownId = null;

  // Examples only contain references to the client's environment variable.
  function showMcpConfig() {
    $("#mcp-config").textContent = client.value === "claude"
      ? JSON.stringify({mcpServers:{bluekatt:{
          type:"http", url:mcp, headers:{Authorization:"Bearer ${BLUEKATT_API_KEY}"}
        }}}, null, 2)
      : [
        "[mcp_servers.bluekatt]",
        "url = " + JSON.stringify(mcp),
        'bearer_token_env_var = "BLUEKATT_API_KEY"'
      ].join("\n");
  }
  function showMode(useMcp) {
    $("#access-rest").setAttribute("aria-pressed", String(!useMcp));
    $("#access-mcp").setAttribute("aria-pressed", String(useMcp));
    $("#rest-connection").hidden = $("#rest-setup").hidden = useMcp;
    $("#mcp-connection").hidden = $("#mcp-setup").hidden = !useMcp;
    if (useMcp) showMcpConfig();
  }
  $("#access-rest").onclick = () => showMode(false);
  $("#access-mcp").onclick = () => showMode(true);
  client.onchange = showMcpConfig;

  function message(value = "", error = false) {
    $("#access-info").hidden = !value;
    $("#access-info").classList.toggle("error", error);
    $("#access-info").textContent = value;
  }
  function clearSecret() {
    shownId = null;
    secret.textContent = "";
    $("#access-once").hidden = true;
    form.hidden = false;
  }
  function draw() {
    list.replaceChildren();
    if (!keys.length) list.append(el("p", "", t("尚未创建接口密钥")));
    for (const item of keys) {
      const row = el("div", "access-row"), summary = el("div");
      const created = new Date(item.created_at).toLocaleDateString(locale);
      summary.append(el("b", "", item.name), el("small", "", item.prefix + "… · " + labels[item.scope] + " · " + created));
      const revoke = el("button", "", t("撤销"));
      revoke.setAttribute("aria-label", t("撤销 {name}", {name:item.name}));
      revoke.onclick = () => confirmAction(t("撤销密钥？"), t("使用「{name}」的程序将失去访问权限。", {name:item.name}), () => {
        return run(async () => {
          await request(endpoint + "/" + encodeURIComponent(item.id), {method:"DELETE", headers});
          return () => {
            if (shownId === item.id) clearSecret();
            keys = keys.filter(k => k.id !== item.id);
            draw();
            message(t("密钥已撤销。"));
          };
        });
      }, t("撤销"));
      row.append(summary, revoke);
      list.append(row);
    }
  }
  // Ignore late results if the dialog was closed or another session opened.
  async function run(action) {
    if (dialog.hasAttribute("aria-busy")) return;
    const token = session;
    dialog.setAttribute("aria-busy", "true");
    form.inert = list.inert = true;
    message();
    try {
      const apply = await action();
      if (token === session && !dialog.hidden) apply();
    } catch (e) {
      if (token === session) message(e instanceof TypeError ? t("连接失败，请稍后重试。") : e.message, true);
    } finally {
      if (token === session) {
        dialog.removeAttribute("aria-busy");
        form.inert = list.inert = false;
      }
    }
  }
  dialog.addEventListener("settingsopen", () => {
    const body = JSON.stringify({question:t("请介绍一下当前知识库"), library_id:currentLibrary()});
    $("#access-example").textContent = [
      'curl -fsS "' + base + '/search"',
      '  -H "Authorization: Bearer $BLUEKATT_API_KEY"',
      '  -H "Content-Type: application/json"',
      "  -d '" + body.replaceAll("'", "'\\''") + "'"
    ].join(" \\" + "\n");
    dialog.scrollTop = 0;
    run(async () => {
      const result = await (await request(endpoint, {headers})).json();
      return () => { keys = result; draw(); };
    });
  });
  scope.onchange = () => { $("#access-billing").hidden = scope.value === "read"; };
  form.onsubmit = e => {
    e.preventDefault();
    if (!name.value.trim()) return message(t("请填写密钥名称。"), true);
    if (shownId) return;
    run(async () => {
      const result = await (await request(endpoint, {
        method:"POST", headers:{...headers, "Content-Type":"application/json"},
        body:JSON.stringify({name:name.value.trim(), scope:scope.value})
      })).json();
      return () => {
        const {key, ...metadata} = result;
        shownId = metadata.id;
        secret.textContent = key;
        $("#access-once").hidden = false;
        form.reset();
        scope.onchange();
        form.hidden = true;
        keys.unshift(metadata);
        draw();
        $("#copy-secret").focus();
      };
    });
  };
  async function copy(node) {
    const token = session;
    try {
      await navigator.clipboard.writeText(node.textContent);
      if (token === session) message(t("已复制。"));
    } catch {
      if (token === session) message(t("无法访问剪贴板，请手动复制。"), true);
    }
  }
  $("#copy-secret").onclick = () => copy(secret);
  $("#copy-example").onclick = () => copy($("#access-example"));
  $("#copy-mcp-url").onclick = () => copy($("#mcp-url"));
  $("#copy-mcp-config").onclick = () => copy($("#mcp-config"));
  $("#hide-secret").onclick = () => { clearSecret(); message(); name.focus(); };
  function reset() {
    session++;
    clearSecret();
    keys = [];
    list.replaceChildren();
    client.value = "codex";
    showMode(false);
    form.reset();
    scope.onchange();
    dialog.removeAttribute("aria-busy");
    form.inert = list.inert = false;
    message();
  }
  dialog.addEventListener("settingsclose", reset);
  window.addEventListener("pagehide", reset);
}
