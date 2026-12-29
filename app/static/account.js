import {t, displayName} from "./i18n.js";
import {user, can, sessionRequest, notifySessionChange, lock} from "./session.js";

const labels = {
  invalid_username: "用户名需为 2 至 32 个字符，可使用文字、数字、点、下划线和连字符。",
  invalid_password: "密码需为 10 至 128 个字符，不能全为空格。",
  mismatch: "两次输入的密码不一致。",
  invalid_credentials: "用户名或密码错误。",
  incorrect_password: "当前密码错误。",
  username_taken: "该用户名已被使用。",
  too_many_attempts: "尝试次数过多，请稍等一分钟再试。",
  already_initialized: "首位管理员已创建，请登录。",
  setup_required: "请先创建首位管理员，再申请注册。",
  invalid_email: "请输入有效的邮箱地址。",
  email_taken: "该邮箱已被使用。",
  invalid_code: "验证码有误，请检查最新邮件中的验证码。",
  code_expired: "验证码已失效，请重新发送。",
  unverified_email: "邮箱尚未验证，请填写注册邮箱并完成验证。",
  incorrect_registration: "注册邮箱或密码有误。若申请已过期，请重新注册。",
  registration_mode_changed: "注册方式已更改，请刷新页面后重新注册。",
  email_send_failed: "验证码发送失败，请稍后重试或联系管理员。",
  mail_not_configured: "邮件服务尚未配置，请联系管理员。",
  pending_approval: "账号正在等待管理员审核，暂时无法登录。",
  registration_rejected: "注册申请未通过，请联系管理员。",
  invalid_request: "请检查输入内容后重试。",
  invalid_permissions: "请检查所选角色和权限。",
  permission_denied: "你没有执行此操作的权限。",
  protected_admin: "不能修改主管理员或自己的权限。",
  admin_not_found: "找不到该成员，请刷新成员列表。",
  login_required: "登录已失效，请重新登录。",
  auth_unavailable: "无法访问账号数据库，请检查本地数据目录。",
  local_setup_only: "请在本机打开知识库，创建首位管理员。"
};

export function report(node, error) {
  node.textContent = t(Object.hasOwn(labels, error.message) ? labels[error.message] : "无法连接知识库，请检查服务后重试。");
  node.classList.add("error");
  node.hidden = false;
}

export function checkPassword(fields) {
  const value = fields.password.value;
  if (!value.trim() || [...value].length < 10 || [...value].length > 128) throw new Error("invalid_password");
  if (fields.repeat.value !== value) throw new Error("mismatch");
}

const $ = selector => document.querySelector(selector);
const initial = name => [...name][0].toUpperCase();
const documentRights = {
  search:"检索、查看和下载原文",
  upload:"上传文档和添加笔记",
  edit:"编辑文档和笔记",
  delete:"删除文档和笔记"
};
const basicRights = {
  create_library:"创建知识库",
  chat:"模型问答和引用",
  ...documentRights,
  personal_api:"创建个人 API 和 MCP 密钥"
};
const adminRights = {
  libraries:"管理和发布知识库",
  models:"配置可用模型",
  branding:"修改知识库头像和标题",
  users:"管理成员、注册审核和邮件",
  usage:"管理成员用量和模型限额",
  api:"管理全库接口密钥"
};

function el(tag, text = "", cls = "") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}

function button(title, action, id = "") {
  const node = el("button", title);
  node.type = action ? "button" : "submit";
  if (id) node.id = id;
  if (action) node.onclick = action;
  else node.className = "primary";
  return node;
}

function accountRole(person) {
  return person.owner ? t("主管理员") : person.role === "admin" ? t("普通管理员") : t("普通用户");
}

function identity(person) {
  const row = el("div", "", "account-line");
  const avatar = el("span", initial(person.username), "person-icon");
  avatar.setAttribute("aria-hidden", "true");
  const name = el("span", person.username, "person-name");
  const status = person.status === "pending" ? t("待审核") : person.status === "rejected" ? t("已拒绝") : accountRole(person);
  name.append(el("span", status + (person.id === user.id ? t(" · 当前账号") : ""), "person-role"));
  if (person.email) name.append(el("span", person.email, "person-email"));
  row.append(avatar, name);
  return row;
}

// A new view is created on each visit. A late response can only update a detached view.
function makeView(panel, setup) {
  panel.addEventListener("settingsclose", () => panel.replaceChildren());
  panel.addEventListener("settingsopen", () => {
    const view = el("div"), body = el("div"), status = el("p", "", "account-status");
    status.setAttribute("role", "status");
    status.hidden = true;
    view.append(body, status);
    panel.replaceChildren(view);
    function message(text) {
      status.textContent = text;
      status.classList.remove("error");
      status.hidden = !text;
    }
    async function run(action) {
      if (body.inert) return;
      body.inert = true;
      message("");
      try { await action(); }
      catch (error) { report(status, error); }
      finally { body.inert = false; }
    }
    setup(body, message, run);
  });
}

function field(label, name, complete = "new-password") {
  const wrapper = el("label", label), input = el("input", "", "field");
  input.type = name === "username" ? "text" : "password";
  input.name = name;
  input.required = true;
  input.autocomplete = complete;
  input.autocapitalize = "none";
  input.spellcheck = false;
  if (name === "password") input.placeholder = t("至少 10 个字符");
  if (name === "username") input.placeholder = t("2 至 32 个字符");
  wrapper.append(input);
  return wrapper;
}

async function signOut() {
  await sessionRequest("auth/logout", null, "POST");
  notifySessionChange();
  lock();
}

function myAccount(body, message, run) {
  const profile = identity(user);
  profile.append(button(t("退出登录"), () => run(signOut), "logout"));
  const form = el("form");
  form.id = "account-form";
  form.method = "post";
  const actions = el("div", "", "actions");
  actions.append(button(t("保存更改"), null, "account-save"));
  form.append(el("h3", t("修改密码")), field(t("当前密码"), "current_password", "current-password"),
    field(t("新密码"), "password"), field(t("确认密码"), "repeat"), actions);
  body.append(profile, form);
  form.onsubmit = event => {
    event.preventDefault();
    run(async () => {
      const fields = form.elements;
      checkPassword(fields);
      await sessionRequest("auth/password", {current_password:fields.current_password.value, password:fields.password.value});
      form.reset();
      message(t("密码已修改，其他设备需要重新登录。"));
    });
  };
}

function permissions(title, entries, selected) {
  const group = el("fieldset", "", "member-rights");
  group.append(el("legend", title));
  for (const [value, label] of Object.entries(entries)) {
    const box = el("input");
    box.type = "checkbox";
    box.name = "permissions";
    box.value = value;
    box.disabled = !can(value);
    box.checked = !box.disabled && selected.includes(value);
    const item = el("label");
    item.append(box, t(label));
    group.append(item);
  }
  return group;
}

function members(body, message, run) {
  let people = [], libraries = [];

  function list(notice = "") {
    message(notice);
    const bar = el("div", "", "account-line member-toolbar");
    const peopleList = el("ul");
    peopleList.id = "admin-list";
    const pending = people.filter(person => person.status === "pending").length;
    bar.append(el("h3", pending ? t("待审核 {count} 人", {count:pending}) : t("成员列表")),
      button(t("刷新"), () => run(() => refresh()), "refresh-members"),
      button(t("添加成员"), () => edit(), "add-member"));
    const rank = {pending:0, active:1, rejected:2};
    for (const person of people.slice().sort((a, b) => rank[a.status] - rank[b.status])) {
      const item = el("li"), row = identity(person);
      item.dataset.status = person.status;
      if (!person.owner && person.id !== user.id && person.permissions.every(can)) {
        const review = person.status !== "active";
        const change = button(review ? t("审核") : t("编辑权限"), () => edit(person));
        change.setAttribute("aria-label", t(review ? "审核 {name}" : "编辑 {name} 的权限", {name:person.username}));
        row.append(change);
        if (person.status !== "pending") {
          const remove = button(t("移除"), () => confirmRemove(person));
          remove.className = "member-danger";
          remove.setAttribute("aria-label", t("移除 {name}", {name:person.username}));
          row.append(remove);
        }
      }
      item.append(row);
      peopleList.append(item);
    }
    body.replaceChildren(bar, peopleList);
  }

  async function refresh(notice = "") {
    [people, libraries] = await Promise.all([sessionRequest("admins"), sessionRequest("libraries")]);
    list(notice);
  }

  function confirmRemove(person) {
    message("");
    const actions = el("div", "", "actions");
    const cancel = button(t("取消"), () => list(), "cancel-remove");
    actions.append(cancel, button(t("移除"), () => run(async () => {
      await sessionRequest("admins/" + person.id, null, "DELETE");
      await refresh(t("已移除成员。"));
    }), "confirm-remove"));
    body.replaceChildren(identity(person), el("p", t("移除「{name}」后，该账号将立即退出登录。共享文档和接口密钥将保留。", {name:person.username})), actions);
    cancel.focus();
  }

  function edit(person) {
    message("");
    const review = person && person.status !== "active";
    const form = el("form"), details = el("div", "", "member-fields");
    form.id = "member-form";
    form.method = "post";
    form.append(person ? identity(person) : el("h3", t("添加成员")));
    const roleLabel = el("label", t("账号角色")), role = el("select", "", "field");
    role.name = "role";
    role.append(new Option(t("普通用户"), "user"), new Option(t("普通管理员"), "admin"));
    role.value = person?.role ?? "user";
    roleLabel.append(role);
    if (!person) details.append(field(t("用户名"), "username", "off"));
    details.append(roleLabel);
    if (!person) details.append(field(t("密码"), "password"), field(t("确认密码"), "repeat"));

    const selected = person?.status === "active" ? person.permissions : ["chat", "search", "personal_api"];
    const basic = permissions(t("知识库使用权限"), basicRights, selected);
    const admin = permissions(t("管理权限"), adminRights, selected);
    const note = el("p", "", "member-hint");
    const actions = el("div", "", "actions");
    if (person?.status === "pending") {
      actions.append(button(t("拒绝"), () => run(async () => {
        await sessionRequest("admins/" + person.id, {role:"user", permissions:[], status:"rejected"}, "PATCH");
        await refresh(t("已拒绝注册申请。"));
      }), "member-reject"));
    }
    actions.append(button(t("取消"), () => list(), "member-cancel"),
      button(review ? t("审核通过") : t("保存"), null, "member-save"));
    const custom = el("input");
    custom.type = "checkbox";
    custom.setAttribute("role", "switch");
    custom.checked = !!person?.library_grants;
    const toggle = el("label", "", "library-grant-toggle");
    toggle.append(custom, t("逐库分配权限"));
    const matrix = el("div");
    for (const lib of libraries) {
      const rights = person?.library_grants?.[lib.id] ?? (!person?.library_grants && lib.active ? selected : []);
      const group = permissions(displayName(lib.name), documentRights, rights);
      for (const box of group.querySelectorAll("input")) box.name = "lib-" + lib.id;
      matrix.append(group);
    }
    basic.append(toggle);
    form.append(details, basic, matrix, admin, note, actions);
    form.onchange = () => {
      toggle.hidden = role.value !== "user";
      const scoped = !toggle.hidden && custom.checked;
      matrix.hidden = !scoped;
      for (const box of basic.querySelectorAll('input[name="permissions"]')) {
        if (Object.hasOwn(documentRights, box.value)) {
          box.closest("label").hidden = scoped;
          box.disabled = scoped || !can(box.value);
        }
      }
      admin.hidden = admin.disabled = role.value !== "admin";
      const grants = new FormData(form).getAll("permissions");
      if (grants.includes("api")) note.textContent = t("接口密钥可读写所有知识库，包含删除资料的权限。");
      else if (grants.includes("personal_api")) note.textContent = t("个人密钥仅能在本人网页权限内调用 API 和 MCP。");
      else if (!grants.length) note.textContent = t("未选择权限，该账号只能登录和管理个人设置。");
      else if (person?.status === "active") note.textContent = t("保存后，该成员需要重新登录。");
      else note.textContent = "";
      note.hidden = !note.textContent;
    };
    form.onchange();
    form.onsubmit = event => {
      event.preventDefault();
      run(async () => {
        const fields = form.elements;
        const grants = new FormData(form).getAll("permissions");
        const library_grants = role.value === "user" && custom.checked
          ? Object.fromEntries(libraries.map(lib => [lib.id, new FormData(form).getAll("lib-" + lib.id)]).filter(([, rights]) => rights.length))
          : null;
        const data = {role:role.value, permissions:grants, library_grants};
        if (person) {
          await sessionRequest("admins/" + person.id, {...data, status:"active"}, "PATCH");
        } else {
          checkPassword(fields);
          await sessionRequest("admins", {...data, username:fields.username.value.trim(), password:fields.password.value});
        }
        form.reset();
        await refresh(review ? t("审核已通过，成员现在可以登录。") : person ? t("权限已更新。") : t("已添加成员。"));
      });
    };
    body.replaceChildren(form);
    (person ? role : form.elements.username).focus();
  }
  body.append(button(t("重试"), () => run(() => refresh())));
  run(() => refresh());
}

export function initAccount(openSettings) {
  $("#who").textContent = user.username;
  $("#avatar").textContent = initial(user.username);
  $("#account-role").textContent = accountRole(user);
  makeView($("#accounts"), myAccount);
  if (can("users")) makeView($("#members"), members);

  const trigger = $("#identity"), popup = $("#account-popup"), exit = $("#menu-logout");
  const items = [$("#settings"), exit];
  function close(restoreFocus = false) {
    if (popup.hidden) return;
    popup.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) trigger.focus();
  }
  function open(index = 0) {
    $("#menu-error").hidden = true;
    popup.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
    items[index].focus({preventScroll:true});
  }
  trigger.onclick = () => popup.hidden ? open() : close(true);
  $("#settings").onclick = () => {
    close(true);
    openSettings();
  };
  exit.onclick = async () => {
    if (exit.disabled) return;
    exit.disabled = true;
    try { await signOut(); }
    catch (error) { report($("#menu-error"), error); }
    finally { exit.disabled = false; }
  };
  const outside = event => {
    if (!popup.hidden && !popup.contains(event.target) && !trigger.contains(event.target)) close();
  };
  document.addEventListener("pointerdown", outside);
  document.addEventListener("focusin", outside);
  $(".sidebar-bottom").addEventListener("keydown", event => {
    const {key} = event;
    if (key === "Escape" && !popup.hidden) {
      event.preventDefault();
      event.stopPropagation();
      close(true);
    } else if (key === "Tab" && !popup.hidden) {
      close(true);
    } else if (key === "ArrowDown" || key === "ArrowUp") {
      event.preventDefault();
      const step = key === "ArrowDown" ? 1 : -1;
      if (popup.hidden) open(step === 1 ? 0 : items.length - 1);
      else items[(items.indexOf(event.target) + step + items.length) % items.length].focus();
    } else if (!popup.hidden && (key === "Home" || key === "End")) {
      event.preventDefault();
      items[key === "Home" ? 0 : items.length - 1].focus();
    }
  });
  return close;
}
