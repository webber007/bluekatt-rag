import {sessionRequest, storageKey} from "./session.js";

// Legacy keys stay local until the owner explicitly selects Save and use.
function legacyStore(mode, action) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open(storageKey("zhiye.credentials"), 1);
    open.onupgradeneeded = () => open.result.createObjectStore("keys");
    open.onerror = () => reject(open.error);
    open.onblocked = () => reject(new Error("storage_blocked"));
    open.onsuccess = () => {
      const db = open.result;
      try {
        const tx = db.transaction("keys", mode);
        const request = action(tx.objectStore("keys"));
        tx.oncomplete = () => resolve(request.result);
        tx.onabort = () => reject(tx.error);
      } catch (error) {
        reject(error);
      } finally {
        db.close();
      }
    };
  });
}

async function readLegacy(provider, endpoint) {
  if (!globalThis.indexedDB) return "";
  const record = await legacyStore("readonly", store => store.get(provider));
  // A null entry marks an explicit clear on an older version.
  if (record === undefined && provider === "deepseek") {
    const old = JSON.parse(sessionStorage.getItem(storageKey("zhiye.key")));
    return typeof old === "string" ? old : "";
  }
  if (!record || ((provider === "custom" || record.endpoint) && record.endpoint !== endpoint)) return "";
  const {key, iv, ciphertext} = record;
  const bytes = await crypto.subtle.decrypt({name:"AES-GCM", iv}, key, ciphertext);
  return new TextDecoder().decode(bytes);
}

export async function personalKey(provider, endpoint) {
  const states = await sessionRequest("settings/model-keys");
  const state = states[provider];
  // A server-side clear takes precedence over old copies on other devices.
  if (state) {
    return {saved:state.saved && state.endpoint_id === endpoint,
            different:state.saved && state.endpoint_id !== endpoint};
  }
  try { return {legacy:await readLegacy(provider, endpoint)}; }
  catch { return {localError:true}; }
}

export async function updatePersonalKey(provider, endpoint, value) {
  const clear = value === null;
  const state = await sessionRequest("settings/model-keys/" + encodeURIComponent(provider),
    clear ? null : {endpoint_id:endpoint, api_key:value}, clear ? "DELETE" : "PUT");
  // Remove a browser copy only after the server has committed the change.
  if (provider === "deepseek") {
    try { sessionStorage.removeItem(storageKey("zhiye.key")); } catch { /* Storage disabled. */ }
  }
  try {
    if (globalThis.indexedDB) await legacyStore("readwrite", store => store.put(null, provider));
  } catch { return {...state, localError:true}; }
  return state;
}
