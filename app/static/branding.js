import {t, translatePage, applyDefaultLanguage} from "./i18n.js";
import {can, sessionRequest} from "./session.js";

const $ = selector => document.querySelector(selector);
const original = new URL("./mark.svg", import.meta.url).href;
let brand = {title:"",avatar:""};
export const brandTitle = () => brand.title || t("大蓝猫知识库");
export const brandImage = () => brand.avatar || original;

export function renderAttribution() {
  const link = $("#bluekatt-credit");
  link.querySelector("span").textContent = t("基于 BlueKatt-Rag 搭建");
  link.title = t("在新标签页打开 BlueKatt-Rag 的 GitHub 仓库");
  link.hidden = brand.show_attribution !== true;
}

function apply(saved) {
  brand = saved;
  renderAttribution();
  const title = brandTitle();
  document.title = brand.title ? title + t(" · 文档问答") : t("大蓝猫知识库 · 文档问答");
  document.querySelectorAll("[data-brand]").forEach(label => {
    label.textContent = label.title = title;
  });
  document.querySelectorAll(".brand img,.answer img").forEach(img => {
    img.src = brandImage();
    img.classList.toggle("has-picture", Boolean(brand.avatar));
    if (img.closest(".answer")) img.alt = title;
  });
  $('link[rel="icon"]').href = brandImage();
}

export async function loadBrand() {
  try { brand = await sessionRequest("branding"); }
  catch { /* The default logo remains available while offline. */ }
  applyDefaultLanguage(brand.language);
  translatePage();
  apply(brand);
}

export function initBrand() {
  if (!can("branding")) return;
  const form = $("#brand-form"), title = $("#brand-title"), file = $("#brand-file");
  const preview = $("#brand-preview"), feedback = $("#brand-feedback");
  const attribution = $("#brand-attribution");
  let avatar, turn = 0;
  form.hidden = false;
  function status(text, error = false) {
    feedback.textContent = text;
    feedback.classList.toggle("error", error);
    feedback.hidden = !text;
  }
  function setPicture(src) {
    avatar = src;
    preview.src = src || original;
    $("#clear-picture").disabled = !src;
  }
  function reset() {
    turn++;
    title.value = brand.title;
    $("#brand-language").value = brand.language || "zh";
    attribution.checked = brand.show_attribution !== false;
    title.placeholder = t("大蓝猫知识库");
    file.value = "";
    setPicture(brand.avatar);
    status("");
  }
  $("#general").addEventListener("settingsopen", reset);
  $("#general").addEventListener("settingsclose", reset);
  $("#change-picture").onclick = () => file.click();
  $("#clear-picture").onclick = () => { turn++; setPicture(""); status(""); };
  file.onchange = async () => {
    const selected = file.files[0], current = ++turn;
    if (!selected) return;
    file.value = "";
    const invalid = () => status(t("请选择不超过 2 MB 的 JPG、PNG 或 WebP 图片。"), true);
    if (selected.size > 2097152 || !["image/jpeg","image/png","image/webp"].includes(selected.type)) return invalid();
    const reader = new FileReader();
    reader.onload = async () => {
      const img = new Image();
      img.src = reader.result;
      try {
        await img.decode();
        if (current !== turn) return;
        if (img.naturalHeight * img.naturalWidth > 16000000) return invalid();
        setPicture(img.src);
        status("");
      } catch { if (current === turn) invalid(); }
    };
    reader.onerror = invalid;
    reader.readAsDataURL(selected);
  };
  form.onsubmit = async event => {
    event.preventDefault();
    if (form.inert) return;
    form.inert = true;
    try {
      const result = await sessionRequest("settings/branding", {
        title:title.value.trim(), avatar, language:$("#brand-language").value, show_attribution:attribution.checked
      }, "PUT");
      apply(result);
      reset();
      status(t("已更新知识库外观。"));
    } catch { status(t("保存失败，请检查标题和图片后重试。"), true); }
    finally { form.inert = false; }
  };
}
