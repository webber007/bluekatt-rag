import {storageKey} from "./session.js";
// Commit the ciphertext and its non-exportable key in one transaction.
// Anyone with access to this browser profile can still use the saved key.
function transact(mode, action) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open(storageKey("zhiye.credentials"), 1);
    open.onupgradeneeded = () => open.result.createObjectStore("keys");
    open.onerror = () => reject(open.error);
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

export async function readBrowserKey(provider = "deepseek", endpoint = "") {
  const record = await transact("readonly", store => store.get(provider));
  if (!record) return "";
  if (provider === "custom" && record.endpoint !== endpoint) return "";
  const {key, iv, ciphertext} = record;
  const bytes = await crypto.subtle.decrypt({name: "AES-GCM", iv}, key, ciphertext);
  return new TextDecoder().decode(bytes);
}

export async function saveBrowserKey(value, {migrate = false, provider = "deepseek", endpoint = ""} = {}) {
  const key = await crypto.subtle.generateKey({name: "AES-GCM", length: 256}, false, ["encrypt", "decrypt"]);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ciphertext = await crypto.subtle.encrypt({name: "AES-GCM", iv}, key, new TextEncoder().encode(value));
  const record = {key, iv, ciphertext, endpoint};
  // An older tab must never overwrite a more recent save or undo a clear.
  try {
    await transact("readwrite", store => migrate ? store.add(record, provider) : store.put(record, provider));
  } catch (error) {
    if (!migrate || error?.name !== "ConstraintError") throw error;
  }
}

export function clearBrowserKey(provider = "deepseek") {
  // Keep only a null marker so an old sessionStorage entry cannot restore it.
  return transact("readwrite", store => store.put(null, provider));
}
