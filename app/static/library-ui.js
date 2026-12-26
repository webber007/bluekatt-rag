import {can} from "./session.js";
import {t, displayName} from "./i18n.js";

// Only insert user filenames, library names and source text through text/value APIs.
export function libraryDialogs({$, el, button, notify, request, confirmAction, state, reload, refreshStatus, canSwitchLanguage}) {
  const picker = $("#libraries"), editor = $("#document-editor"), naming = $("#name-library");
  const title = $("#edit-name"), text = $("#edit-text"), destination = $("#edit-library");
  let editing = null, renaming = null, loading = false;

  function showError(field, message = "") {
    field.hidden = !message;
    field.textContent = message;
  }

  async function run(dialog, errorField, action) {
    if (loading) return;
    loading = true;
    dialog.inert = true;
    showError(errorField);
    try {
      await action();
    } catch (error) {
      const reason = error instanceof TypeError ? t("无法连接知识库，请稍后重试。") : error.message;
      if (dialog.open || (dialog === picker && !picker.hidden)) showError(errorField, reason);
      else notify(reason);
    } finally {
      loading = false;
      dialog.inert = false;
    }
  }
  for (const dialog of [naming, picker]) {
    dialog.oncancel = e => { if (loading) e.preventDefault(); };
  }

  function nameLibrary(library = null) {
    renaming = library;
    $("#name-title").textContent = library ? t("重命名知识库") : t("新建知识库");
    $("#new-name").value = library ? displayName(library.name) : "";
    $("#save-name").textContent = library ? t("保存") : t("创建");
    showError($("#name-error"));
    naming.showModal();
    $("#new-name").select();
  }
  $("#add-library").onclick = () => nameLibrary();
  $("#name-form").onsubmit = e => {
    e.preventDefault();
    const entered = $("#new-name").value.trim();
    const name = renaming && entered === displayName(renaming.name) ? renaming.name : entered;
    if (!name || [...name].length > 48) return showError($("#name-error"), t("请输入 1 至 48 字的知识库名称。"));
    run(naming, $("#name-error"), async () => {
      await request("/api/libraries" + (renaming ? "/" + renaming.id : ""), {
        method:renaming ? "PUT" : "POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({name})
      });
      naming.close();
      await reload();
      renderLibraries();
    });
  };

  function removeLibrary(library) {
    confirmAction(t("删除空知识库？"), t("将删除「{name}」。此库中的历史对话仍可查看。", {name:displayName(library.name)}), () => {
      run(picker, $("#library-error"), async () => {
        await request("/api/libraries/" + library.id, {method:"DELETE"});
        await reload();
        renderLibraries();
      });
    });
  }
  function renderLibraries() {
    const {libraries, active} = state();
    $("#library-list").replaceChildren(...libraries.map(lib => {
      const current = lib.id === active;
      const row = el("div", "row" + (current ? " active" : ""));
      const name = displayName(lib.name);
      const choose = button(t("切换到 {name}", {name}), current ? "check" : "folder", () => {
        run(picker, $("#library-error"), async () => {
          if (!canSwitchLanguage()) throw new Error(t("请等待当前操作完成。"));
          await request("/api/settings/library", {method:"PUT", headers:{"Content-Type":"application/json"},
            body:JSON.stringify({library_id:lib.id})});
          await reload();
          renderLibraries();
        });
      }, "item");
      choose.disabled = current;
      choose.setAttribute("aria-pressed", String(current));
      const label = el("span", "", name);
      const items = t(lib.count === 1 ? "1 份内容" : "{count} 份内容", {count:lib.count});
      label.append(el("small", "", items + (current ? t(" · 当前知识库") : "")));
      choose.append(label);
      row.append(choose, button(t("重命名 {name}", {name}), "edit", () => nameLibrary(lib), "icon-btn edit"));
      if (!current && lib.id !== "default") {
        const remove = button(t("删除 {name}", {name}), "trash", () => removeLibrary(lib));
        remove.disabled = lib.count !== 0;
        if (remove.disabled) remove.title = t("只能删除空知识库，请先移走或删除所有内容");
        row.append(remove);
      }
      return row;
    }));
    const {docs} = state();
    $("#managed-files").hidden = !docs.length || !(can("search") || can("edit"));
    $("#managed-list").replaceChildren(...docs.map(doc => {
      const row = el("div", "row");
      const name = displayName(doc.filename);
      const open = button(name, doc.kind === "note" ? "list" : "file", () => viewDocument(doc), "item");
      open.append(el("span", "", name));
      row.append(open);
      if (can("edit")) row.append(button(t("查看和编辑 {name}",{name}), "edit", () => viewDocument(doc), "icon-btn edit"));
      return row;
    }));
  }
  picker.addEventListener("settingsopen", () => {
    renderLibraries();
    run(picker, $("#library-error"), async () => {
      await reload();
      renderLibraries();
    });
  });
  $("#reindex").onclick = () => {
    confirmAction(t("重建全部知识库索引？"), t("将重新扫描磁盘上的源文件。已从磁盘移除的内容也会从检索结果中移除。"), () => {
      run(picker, $("#library-error"), async () => {
        const label = $("#reindex");
        const original = label.textContent;
        label.lastChild.textContent = t("扫描中…");
        try {
          const result = await (await request("/api/reindex", {method:"POST"})).json();
          await reload();
          renderLibraries();
          $("#preferences").close();
          notify(t("索引已重建，共 {items}", {items:t(result.indexed === 1 ? "1 份内容" : "{count} 份内容", {count:result.indexed})}));
          refreshStatus();
        } finally {
          label.lastChild.textContent = original;
        }
      });
    }, t("重建索引"));
  };

  function changed() {
    return editing && (title.value !== displayName(editing.filename) || destination.value !== editing.library_id || text.value !== editing.text);
  }
  function updateSaveButton() {
    $("#save-doc").disabled = !changed();
    $("#edit-count").textContent = editing.kind === "note"
      ? t("{count} / 4000 字", {count:[...text.value].length})
      : (text.value !== editing.text ? t("修改后的正文将保存为 UTF-8") : t(editing.chunks === 1 ? "1 个检索片段" : "{count} 个检索片段", {count:editing.chunks}));
  }
  $("#edit-form").oninput = updateSaveButton;
  function dismissEditor() {
    if (loading) return;
    if (changed()) confirmAction(t("放弃未保存的更改？"), t("关闭后，本次修改的内容将丢失。"), () => editor.close(), t("放弃更改"));
    else editor.close();
  }
  $("#close-editor").onclick = $("#cancel-editor").onclick = dismissEditor;
  editor.oncancel = e => { e.preventDefault(); dismissEditor(); };
  editor.onclose = () => {
    text.value = "";
    title.value = "";
    $("#download-doc").removeAttribute("href");
    editing = null;
  };

  async function viewDocument(doc, change = null) {
    await run(editor, $("#edit-error"), async () => {
      const entry = await (await request("/api/documents/" + doc.id)).json();
      if (entry.library_id !== state().active) throw new Error(t("该文档已移动，请刷新知识库。"));
      const note = entry.kind === "note";
      editing = entry;
      $("#editor-title").textContent = note ? t("查看和编辑笔记") : t("查看和编辑文档");
      $("#edit-label").textContent = note ? t("笔记标题") : t("文件名");
      $("#recovered").hidden = !entry.recovered;
      title.value = displayName(entry.filename);
      const editable = can("edit");
      title.readOnly = text.readOnly = !editable;
      $("#save-doc").hidden = !editable;
      $("#download-doc").hidden = !can("search");
      $("#edit-destination").hidden = !editable || picker.hidden || !can("libraries");
      if (!editable) $("#editor-title").textContent = t("查看原文");
      destination.replaceChildren(...state().libraries.map(lib => new Option(displayName(lib.name), lib.id)));
      destination.value = entry.library_id;
      text.value = entry.text;
      if (change) {
        const [, from, to] = change;
        const pos = entry.text.indexOf(from);
        if (pos >= 0 && entry.text.lastIndexOf(from) === pos) {
          text.value = entry.text.slice(0, pos) + to + entry.text.slice(pos + from.length);
          $("#editor-title").textContent = t("预览修改 · 保存后生效");
          text.setSelectionRange(pos, pos + to.length);
        } else {
          showError($("#edit-error"), t("未找到唯一匹配的原文，未自动替换。请核对后手动编辑。"));
        }
      }
      text.scrollTop = 0;
      $("#download-doc").href = "/api/documents/" + doc.id + "/download";
      updateSaveButton();
      editor.showModal();
      if (change) text.focus();
    });
  }
  $("#edit-form").onsubmit = e => {
    e.preventDefault();
    if (!can("edit") || !changed()) return;
    run(editor, $("#edit-error"), async () => {
      // Translating a generated title must never rename the stored file on a move or edit.
      const entered = title.value.trim();
      const filename = entered === displayName(editing.filename) ? editing.filename : entered;
      if (!filename || !text.value.trim()) throw new Error(t("名称和正文均不能为空。"));
      if (editing.kind === "note" && [...filename].length > 60) throw new Error(t("笔记标题最多 60 字。"));
      if (editing.kind === "note" && [...text.value].length > 4000) throw new Error(t("笔记最多 4000 字。"));
      if (editing.kind === "file" && !/^.+\.(md|markdown|txt)$/i.test(filename)) throw new Error(t("请保留 .txt、.md 或 .markdown 后缀。"));
      const moved = destination.value !== editing.library_id;
      const target = destination.selectedOptions[0].textContent;
      await request("/api/documents/" + editing.id, {
        method:"PUT", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({filename, text:text.value, library_id:destination.value, revision:editing.revision})
      });
      editor.close();
      await reload();
      if (!picker.hidden) renderLibraries();
      notify(moved ? t("已移至「{name}」", {name:target}) : t("更改已保存，索引已更新"));
      refreshStatus();
    });
  };
  return viewDocument;
}
