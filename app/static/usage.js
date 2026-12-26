import {t, locale} from "./i18n.js";
import {can, sessionRequest, user} from "./session.js";

const number = value => Number(value).toLocaleString(locale);
const MAX_BALANCE = 1_000_000_000_000;
const failures = {
  invalid_usage:"请检查额度和输出上限，使用范围内的整数。",
  invalid_model:"可用模型已变化，请刷新后重试。",
  usage_busy:"成员有正在进行的请求，请稍后再修改余额。",
  admin_not_found:"找不到该成员，请刷新成员列表。",
  permission_denied:"你没有执行此操作的权限。"
};

function el(tag, text = "", cls = "") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}
function button(text, action, id) {
  const node = el("button", text);
  node.type = "button";
  if (id) node.id = id;
  node.onclick = action;
  return node;
}
function line(...items) {
  const row = el("div", "", "usage-line");
  row.append(...items);
  return row;
}
function label(title, detail) {
  const text = el("span", title, "usage-label");
  if (detail) text.append(el("small", detail));
  return text;
}
function checkbox(name, aria, checked = false, toggle = false) {
  const input = el("input", "", toggle ? "usage-switch" : "usage-check");
  input.type = "checkbox";
  input.name = name;
  input.checked = checked;
  if (toggle) input.setAttribute("role", "switch");
  input.setAttribute("aria-label", aria);
  return input;
}
function amount(name, aria, value, min = 0, max = MAX_BALANCE) {
  const input = el("input", "", "field usage-amount");
  Object.assign(input, {name, type:"number", min, max, step:1, required:true, inputMode:"numeric", value});
  input.setAttribute("aria-label", aria);
  return input;
}

function chart(daily, days, load) {
  const plot = el("div", "", "usage-chart");
  const filter = el("select", "", "field");
  filter.id = "usage-days";
  filter.setAttribute("aria-label", t("按日期查看"));
  for (const n of [7, 14, 30]) filter.add(new Option(t("近 {n} 天", {n}), String(n)));
  filter.value = days;
  filter.onchange = () => load(Number(filter.value));
  const heading = line(el("h3", t("每日 Token 消耗")), filter);
  const legend = line(el("span", t("输入 Token"), "usage-in"), el("span", t("输出 Token"), "usage-out"));
  legend.classList.add("usage-legend");
  const bars = el("div", "", "usage-bars");
  const detail = el("div", "", "usage-detail");
  const max = Math.max(0, ...daily.map(day => day.tokens));
  const axis = el("div", "", "usage-axis");
  axis.append(el("span", max ? number(max) : ""), el("span", max >= 2 ? number(Math.floor(max / 2)) : ""), el("span", "0"));
  bars.append(axis);
  if (!max) bars.append(el("span", t("此时段暂无 Token 消耗。"), "usage-empty"));
  function select(current, day) {
    bars.querySelector('[aria-pressed="true"]')?.setAttribute("aria-pressed", "false");
    current.setAttribute("aria-pressed", "true");
    detail.replaceChildren(el("span", day.date + " UTC"), el("strong", number(day.tokens) + " Token"),
      el("span", number(day.input_tokens), "usage-in"), el("span", number(day.output_tokens), "usage-out"));
  }
  const spacing = Math.ceil(days / 5);
  daily.forEach((day, index) => {
    const bar = button("", () => select(bar, day));
    const caption = day.date + " UTC · " + number(day.tokens) + " Token · " +
      t("输入 {input}，输出 {output}", {input:number(day.input_tokens), output:number(day.output_tokens)});
    bar.title = caption;
    bar.setAttribute("aria-label", caption);
    bar.setAttribute("aria-pressed", "false");
    bar.onmouseenter = bar.onfocus = () => select(bar, day);
    const stack = el("span", "", "usage-stack");
    stack.style.height = day.tokens ? Math.max(2, day.tokens / max * 100) + "%" : "0";
    const output = el("span");
    output.style.height = day.tokens ? day.output_tokens / day.tokens * 100 + "%" : "0";
    stack.append(output);
    bar.append(stack);
    if (index === 0 || index === days - 1 || (index % spacing === 0 && days - index > spacing)) {
      bar.append(el("small", day.date.slice(5).replace("-", "/")));
    }
    bars.append(bar);
    if (index === days - 1) select(bar, day);
  });
  plot.append(heading, legend, bars, detail);
  return plot;
}

function overview(data, days, load) {
  const summary = el("dl", "", "usage-stats");
  function item(title, value, hint) {
    const cell = el("div");
    cell.append(el("dt", title), el("dd", number(value)), el("small", hint));
    summary.append(cell);
  }
  item(t("可用余额"), data.balance, data.limited ? t("已预留 {n}", {n:number(data.reserved)}) : t("不限量"));
  item(t("累计 Token"), data.total.tokens, t("输入 {input}，输出 {output}",
    {input:number(data.total.input_tokens), output:number(data.total.output_tokens)}));
  item(t("累计调用"), data.total.calls, t("网页和接口"));
  return [summary, chart(data.daily, days, load), el("p", t("按 UTC 日期汇总。模型未返回用量时会计入估算值。"))];
}

function keyTotals(rows) {
  const groups = new Map();
  for (const row of rows) {
    if (!["api", "mcp"].includes(row.channel)) continue;
    const id = row.key_id || row.prefix || row.key_name;
    if (!groups.has(id)) groups.set(id, {name:row.key_name, prefix:row.prefix, api:0, mcp:0, tokens:0});
    const group = groups.get(id);
    group[row.channel] += row.calls;
    group.tokens += row.tokens;
  }
  if (!groups.size) return [el("p", t("暂无 API 或 MCP 密钥调用记录。"))];
  const table = el("div", "", "usage-keys");
  table.append(line(...[t("密钥名称"), "REST API", "MCP", "Token"].map(title => el("span", title))));
  for (const g of groups.values()) {
    table.append(line(label(g.name || t("已撤销的密钥"), g.prefix ? g.prefix + "…" : ""),
      el("span", number(g.api)), el("span", number(g.mcp)), el("strong", number(g.tokens))));
  }
  return [el("p", t("按密钥汇总 REST API 和 MCP 的调用次数，以及两者合计消耗的 Token。")), table];
}

function logs(data, load) {
  if (!data.total_logs) return [el("p", t("暂无调用记录。"))];
  const list = el("div", "", "usage-logs");
  const channel = {web:t("网页"), api:"REST API", mcp:"MCP"};
  for (const entry of data.logs) {
    const at = new Date(entry.created_at).toLocaleString(locale, {dateStyle:"short", timeStyle:"medium"});
    const source = [channel[entry.channel], entry.key_name, entry.prefix && entry.prefix + "…"].filter(Boolean);
    const title = entry.model ? entry.provider + " / " + entry.model : entry.action;
    const detail = t("输入 {input}，输出 {output}", {input:number(entry.input_tokens), output:number(entry.output_tokens)});
    const count = label((entry.estimated ? "≈ " : "") + number(entry.tokens) + " Token", detail);
    if (!entry.success) count.append(el("small", t("调用失败"), "error"));
    list.append(line(label(title, [at, ...source].join(" · ")), count));
  }
  const pages = Math.ceil(data.total_logs / data.page_size);
  const prev = button(t("上一页"), () => load(data.page - 1), "usage-prev");
  const next = button(t("下一页"), () => load(data.page + 1), "usage-next");
  prev.disabled = data.page <= 1;
  next.disabled = data.page >= pages;
  const pager = line(prev, t("第 {page} / {pages} 页", {page:data.page, pages}), next);
  pager.classList.add("usage-pager");
  return [el("p", t("时间按浏览器时区显示。≈ 表示估算的 Token 数。")), list, pager];
}

// Send only fields deliberately edited. Opening the page never overwrites new charges.
function accountControls(account) {
  const {username = ""} = account;
  const switches = {};
  for (const [name, title] of [["statistics","统计用量"], ["limited","限制额度"]]) {
    switches[name] = checkbox(name, username + " " + t(title), account[name], true);
  }
  const balance = amount("balance", username + " " + t("Token 余额"), account.balance);
  function changes() {
    const values = {balance:balance.valueAsNumber, statistics:switches.statistics.checked, limited:switches.limited.checked};
    return Object.fromEntries(Object.entries(values).filter(([field, value]) => value !== account[field]));
  }
  return {...switches, balance, changes};
}

function defaults(view, data, save) {
  const {balance, statistics, limited, changes} = accountControls(data.defaults);
  const apply = checkbox("apply_existing", t("同步至已有成员"));
  const sync = el("label", "", "usage-sync");
  sync.append(apply, t("将统计和限量开关同步到所有已有成员，保留各自余额。"));
  const form = el("form", "", "usage-defaults");
  form.append(el("p", t("以下设置适用于新注册和管理员添加的账号。")),
    line(label(t("统计用量"), t("关闭后不再新增统计和日志，历史记录保留。")), statistics),
    line(label(t("限制额度"), t("开启后按 Token 扣减余额，统计关闭时也会扣减。")), limited),
    line(label(t("初始 Token 余额")), balance), sync);
  save(form, () => {
    if (apply.checked && !confirm(t("确定覆盖所有已有成员的统计和限量开关吗？"))) return;
    return {defaults:{...data.defaults, ...changes()}, apply_existing:apply.checked};
  });
  view.append(form);
}

function models(view, data, save) {
  if (!data.models.length) return view.append(el("p", t("暂无可用模型")));
  const form = el("form", "", "usage-models");
  form.append(el("p", t("分别设置每次请求最多生成的 Token 数。关闭时不设置该模型的输出上限。")));
  const rows = data.models.map(({provider, model, max_tokens}) => {
    const name = provider + " / " + model;
    const limit = checkbox("max_enabled", name + " " + t("限制输出"), max_tokens != null, true);
    const value = amount("max_tokens", name + " " + t("输出上限"), max_tokens ?? 4096, 1, 1000000);
    const none = el("span", t("不限量"), "usage-none");
    const row = line(label(model, provider), none, value, limit);
    limit.onchange = () => {
      value.hidden = value.disabled = !limit.checked;
      none.hidden = limit.checked;
    };
    limit.onchange();
    form.append(row);
    return () => {
      const selected = limit.checked ? value.valueAsNumber : null;
      return selected === max_tokens ? [] : [{provider, model, max_tokens:selected}];
    };
  });
  save(form, () => ({models:rows.flatMap(read => read())}));
  view.append(form);
}

function accounts(view, data, save, grant) {
  const find = el("input", "", "field");
  find.id = "usage-filter";
  find.type = "search";
  find.placeholder = t("按用户名筛选");
  find.setAttribute("aria-label", find.placeholder);
  const all = checkbox("select_all", t("全选筛选结果"));
  all.title = all.getAttribute("aria-label");
  const each = amount("amount", t("每人赠送 Token 数"), "", 1);
  each.placeholder = t("每人 Token 数");
  const give = button(t("赠送"), () => {
    if (!each.reportValidity()) return;
    const selected = rows.filter(row => row.check.checked);
    const names = selected.slice(0, 3).map(row => row.person.username).join(", ") + (selected.length > 3 ? "…" : "");
    if (!confirm(t("确认给 {count} 名成员每人赠送 {amount} Token？\n{names}",
        {count:selected.length, amount:number(each.valueAsNumber), names}))) return;
    grant({user_ids:selected.map(row => row.person.id), amount:each.valueAsNumber});
  }, "usage-grant");
  give.className = "primary";
  const toolbar = line(find, each, give);
  toolbar.classList.add("usage-gift");
  const note = el("p", "", "usage-selected");
  const table = el("div", "", "usage-users");
  const heading = line(all, el("span", t("成员账号")), el("span", t("Token 余额")), el("span", t("统计")), el("span", t("限量")));
  table.append(heading);
  const form = el("form", "", "usage-user-form");
  const rows = data.users.map(person => {
    const {balance, statistics, limited, changes} = accountControls(person);
    const check = checkbox("user_ids", t("勾选 {name}", {name:person.username}));
    check.value = person.id;
    const hint = person.reserved ? t("已预留 {n}", {n:number(person.reserved)}) :
      person.id === user.id ? t("当前账号") : "";
    const mobile = el("label", t("Token 余额"), "usage-mobile-balance");
    mobile.append(balance);
    const row = line(check, label(person.username, hint), mobile, statistics, limited);
    table.append(row);
    return {row, person, check, changes};
  });
  const empty = el("p", t("没有匹配的成员。"));
  form.append(table, empty);
  function updates() {
    return rows.flatMap(({person, changes}) => {
      const patch = changes();
      return Object.keys(patch).length ? [{id:person.id, ...patch}] : [];
    });
  }
  function sync() {
    const selected = rows.filter(item => item.check.checked);
    const visible = rows.filter(item => !item.row.hidden);
    const visibleChecked = visible.filter(item => item.check.checked);
    all.disabled = !visible.length;
    empty.hidden = Boolean(visible.length);
    all.checked = visible.length > 0 && visibleChecked.length === visible.length;
    all.indeterminate = visibleChecked.length > 0 && !all.checked;
    const pending = updates().length > 0;
    give.disabled = pending || !selected.length || selected.length > 1000;
    note.textContent = pending ? t("请先保存修改，再赠送 Token。") : selected.length > 1000
      ? t("一次最多选择 1000 人。") : t("已选 {n} 人，筛选时保留已选成员。", {n:selected.length});
  }
  find.oninput = () => {
    const term = find.value.trim().toLowerCase();
    for (const {row, person} of rows) row.hidden = !person.username.toLowerCase().includes(term);
    sync();
  };
  all.onchange = () => {
    for (const {row, check} of rows) if (!row.hidden) check.checked = all.checked;
    sync();
  };
  form.addEventListener("input", event => { if (event.target !== all) sync(); });
  form.addEventListener("invalid", () => { find.value = ""; find.oninput(); }, true);
  save(form, () => ({users:updates()}));
  view.append(toolbar, note, form);
  sync();
}

const personalTabs = {overview:"用量概览", keys:"密钥统计", logs:"调用日志"};
const adminTabs = {users:"成员额度", defaults:"初始设置", models:"模型上限"};

function mount(panel, admin) {
  panel.addEventListener("settingsclose", () => panel.replaceChildren());
  panel.addEventListener("settingsopen", () => {
    // Requests update their original, detached DOM if the user switches sections.
    const tabs = el("div", "", "model-tabs usage-tabs");
    const view = el("div", "", "usage-view");
    const status = el("p", "", "usage-notice");
    status.setAttribute("role", "status");
    let tab = admin ? "users" : "overview", days = 14, dirty = false;
    const refresh = button(t("刷新"), () => reload(tab));
    for (const [key, title] of Object.entries(admin ? adminTabs : personalTabs)) {
      const item = button(t(title), () => reload(key));
      item.dataset.usageTab = key;
      tabs.append(item);
    }
    tabs.append(refresh);
    panel.replaceChildren(tabs, status, view);

    function message(text = "", error = false) {
      status.hidden = !text;
      status.classList.toggle("error", error);
      status.textContent = text;
    }
    function save(form, read) {
      const controls = el("div", "", "actions");
      const submit = el("button", t("保存更改"), "primary");
      submit.disabled = true;
      controls.append(submit);
      form.append(controls);
      form.oninput = event => {
        if (["user_ids", "select_all"].includes(event.target.name)) return;
        dirty = true;
        submit.disabled = false;
        message();
      };
      form.onsubmit = event => {
        event.preventDefault();
        const body = read();
        if (!body) return;
        if (body.users?.length === 0 || body.models?.length === 0) {
          dirty = false;
          submit.disabled = true;
          return;
        }
        run("usage/settings", body, "PUT", t("已保存额度设置。"));
      };
    }
    function grant(payload) {
      run("usage/grant", payload, "POST", t("已为 {n} 名成员增加余额。", {n:payload.user_ids.length}));
    }
    async function run(path, body, method, success) {
      if (view.inert) return;
      tabs.inert = view.inert = true;
      message(t("正在处理…"));
      try {
        const data = await sessionRequest(path, body, method);
        if (!view.isConnected) return;
        view.replaceChildren();
        dirty = false;
        for (const item of tabs.querySelectorAll("[data-usage-tab]")) {
          item.setAttribute("aria-pressed", String(item.dataset.usageTab === tab));
        }
        if (admin) {
          ({users:accounts, defaults, models})[tab](view, data, save, grant);
        } else {
          if (!data.statistics) view.append(el("p", t("统计已关闭，现有用量和日志将保留。")));
          if (tab === "overview") view.append(...overview(data, days, n => { days = n; reload(tab); }));
          if (tab === "keys") view.append(...keyTotals(data.keys));
          if (tab === "logs") view.append(...logs(data, n => reload(tab, n)));
        }
        message(success);
      } catch (error) {
        message(t(Object.hasOwn(failures, error.message) ? failures[error.message] : "无法读取或更新用量，请刷新后重试。"), true);
      } finally {
        view.inert = tabs.inert = false;
        if (view.isConnected) document.querySelector("#settings-body").scrollTop = 0;
      }
    }
    function reload(next, page = 1) {
      if (dirty && !confirm(t("放弃未保存的更改？"))) return;
      tab = next;
      run(admin ? "usage/admin" : "usage?days=" + days + "&page=" + page + "&page_size=6");
    }
    reload(tab);
  });
}

export function initUsage() {
  mount(document.querySelector("#usage"), false);
  if (can("usage")) mount(document.querySelector("#usage-admin"), true);
}
