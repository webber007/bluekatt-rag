// Only the original administrator inherits the pre-login data on this browser.
// A newly created account always gets a fresh namespace, even if its name is reused.
export let user = null;

export function can(permission) {
  return user?.permissions.includes(permission) ?? false;
}

export function storageKey(name) {
  if (!user) throw new Error("login_required");
  return user.owner ? name : "damiao." + user.id + "." + name;
}

export async function apiFetch(url, options = {}) {
  const headers = new Headers(options.headers);
  if (user) headers.set("X-BlueKatt-User", user.id);
  const response = await fetch(url, {...options, headers, mode:"same-origin", cache:"no-store"});
  // A model can also return 401. Only an expired web login should lock the app.
  if (user && response.status === 401) {
    const error = await response.clone().json().catch(() => ({}));
    if (error.detail === "login_required") lock();
  }
  return response;
}

export async function sessionRequest(path, body, method = body ? "POST" : "GET") {
  const options = {method};
  if (body) {
    options.headers = {"Content-Type":"application/json"};
    options.body = JSON.stringify(body);
  }
  const response = await apiFetch("/api/" + path, options);
  if (response.status === 204) return;
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : "invalid_request");
    error.retryAfter = Number(response.headers.get("Retry-After"));
    throw error;
  }
  return data;
}

let locked = false;
export function lock() {
  if (locked) return;
  locked = true;
  document.querySelectorAll("dialog[open]").forEach(dialog => dialog.close());
  document.body.classList.add("locked");
  location.reload();
}

const channel = typeof BroadcastChannel === "function" ? new BroadcastChannel("damiao.auth") : null;
export function notifySessionChange() { channel?.postMessage("changed"); }

export function startSession(account, initialized) {
  user = account;
  async function check() {
    try {
      const result = await sessionRequest("auth/session");
      if (result.user?.id !== user?.id || (!user && result.initialized !== initialized)) lock();
    } catch { /* Offline health is handled by the workspace. */ }
  }
  if (channel) channel.onmessage = check;
  window.addEventListener("pageshow", e => { if (e.persisted) check(); });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && user) check(); });
}
