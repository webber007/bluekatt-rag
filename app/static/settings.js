import {can} from "./session.js";
import {initBrand} from "./branding.js";
import {initMail} from "./mail.js";

export function initSettings({$, dismissSide}) {
  const dialog = $("#preferences"), nav = dialog.querySelector("nav");
  let current = null;
  function leave() {
    if (!current) return;
    current.hidden = true;
    current.dispatchEvent(new Event("settingsclose"));
    current = null;
  }
  function open(id = "general") {
    const target = [...nav.querySelectorAll("button")].find(item => item.dataset.page === id && !item.hidden);
    if (!target || current?.id === id) return;
    leave();
    dismissSide();
    for (const item of nav.querySelectorAll("button")) item.setAttribute("aria-current", String(item === target));
    $("#preference-title").textContent = target.textContent;
    current = document.getElementById(id);
    current.hidden = false;
    if (!dialog.open) dialog.showModal();
    $("#settings-body").scrollTop = 0;
    target.scrollIntoView({block:"nearest",inline:"nearest"});
    current.dispatchEvent(new Event("settingsopen"));
  }
  for (const item of nav.querySelectorAll("button")) {
    const allowed = item.dataset.allow;
    item.hidden = Boolean(allowed && !allowed.split(" ").some(can));
    item.onclick = () => open(item.dataset.page);
  }
  $("#settings").onclick = () => open();
  dialog.addEventListener("close", leave);
  window.addEventListener("resize", () => {
    if (dialog.open) nav.querySelector('[aria-current="true"]')?.scrollIntoView({block:"nearest", inline:"nearest"});
  });
  initBrand();
  if (can("users")) initMail();
  return open;
}
