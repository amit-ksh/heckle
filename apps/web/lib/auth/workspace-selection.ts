/** The workspace the user is working in, kept in localStorage so a reload and other tabs agree. */
export const WORKSPACE_KEY = "heckle.workspace";
export const WORKSPACE_HEADER = "X-Heckle-Workspace";
const EVENT = "heckle-workspace";

let memory: string | null = null;

/** The selected workspace id, or null for "my personal workspace" (the API's default with no header). */
export function getSelectedWorkspace(): string | null {
  try {
    const v = globalThis.localStorage?.getItem(WORKSPACE_KEY);
    if (v) return v;
    if (v === null && memory === null) return null;
  } catch {
    // storage blocked: fall back to memory
  }
  return memory;
}

export function setSelectedWorkspace(id: string | null): void {
  memory = id;
  try {
    if (id) globalThis.localStorage?.setItem(WORKSPACE_KEY, id);
    else globalThis.localStorage?.removeItem(WORKSPACE_KEY);
  } catch {
    // ignore
  }
  if (typeof window !== "undefined") window.dispatchEvent(new Event(EVENT));
}

export function subscribeSelectedWorkspace(cb: () => void): () => void {
  const onStorage = (e: StorageEvent) => {
    if (e.key === WORKSPACE_KEY || e.key === null) cb();
  };
  window.addEventListener(EVENT, cb);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(EVENT, cb);
    window.removeEventListener("storage", onStorage);
  };
}

/**
 * Which workspace is current, given what the API lists: the stored selection if it is still listed,
 * else the personal workspace (listed first), else the first one. `stale` means the stored id is gone
 * and should be cleared.
 */
export function resolveWorkspace<T extends { id: string; personal: boolean }>(options: T[], selected: string | null): { current: T | undefined; stale: boolean } {
  const hit = selected ? options.find((o) => o.id === selected) : undefined;
  if (hit) return { current: hit, stale: false };
  return { current: options.find((o) => o.personal) ?? options[0], stale: !!selected };
}
